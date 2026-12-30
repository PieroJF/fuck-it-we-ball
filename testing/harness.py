"""Local evidence storage for the Linux fixture and optional Claude probes."""

import argparse
import concurrent.futures
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile


TESTING = Path(__file__).resolve().parent
SKILL = TESTING.parent / "SKILL.md"
DISALLOWED = (
    "Read", "Glob", "Grep", "Bash", "Skill", "Agent", "WebSearch", "WebFetch",
    "Edit", "Write", "NotebookEdit", "SendMessage", "ListAgents", "Workflow",
    "AskUserQuestion", "ToolSearch", "EnterPlanMode", "ExitPlanMode", "Artifact",
)
PLAN_MARKER = re.compile(rb"^<<PLAN>>[ \t]*$", re.MULTILINE)
DEFAULT_CLI_TIMEOUT_SECONDS = 300


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save_manifest(root, manifest):
    temporary = root / ".manifest.tmp"
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(root / "manifest.json")


def expand_prompt(source, plan):
    template = source.read_bytes()
    if PLAN_MARKER.search(template):
        if plan is None:
            raise ValueError(f"missing plan for {source}")
        return PLAN_MARKER.sub(lambda _: plan.read_bytes().rstrip(b"\n"), template)
    return template


def cli_timeout_seconds():
    value = os.environ.get("FIWB_CLI_TIMEOUT_SECONDS", str(DEFAULT_CLI_TIMEOUT_SECONDS))
    try:
        timeout = float(value)
    except ValueError:
        timeout = 0
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("FIWB_CLI_TIMEOUT_SECONDS must be a positive finite number")
    return timeout


def capture(command, prompt, cwd, stdout, stderr, timeout):
    with stdout.open("wb") as response, stderr.open("wb") as errors:
        try:
            with subprocess.Popen(
                command, stdin=subprocess.PIPE, cwd=cwd, stdout=response, stderr=errors, start_new_session=True,
            ) as child:
                try:
                    child.communicate(input=prompt, timeout=timeout)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.communicate()
                    errors.write(f"\nmodel CLI timed out after {timeout:g} seconds\n".encode())
                    return child.returncode, True
                return child.returncode, False
        except OSError as error:
            errors.write(f"{error}\n".encode())
            return 127, False


def make_run(kind, model):
    parent = os.environ.get("FIWB_EVIDENCE_DIR") or os.environ.get("FIWB_NEUTRAL_DIR")
    if parent:
        parent = Path(parent).resolve(strict=True)
    root = Path(tempfile.mkdtemp(prefix=f"fiwb-{kind}.", dir=parent)).resolve()
    manifest = {
        "schema": 1,
        "run_id": root.name,
        "kind": kind,
        "model": model,
        "started_at": utc_now(),
        "python_version": sys.version.split()[0],
        "status": "running",
        "runs": [],
    }
    source_script = "run-arm.sh" if kind == "arm" else "run-triggers.sh"
    manifest["source_sha256"] = {name: sha256(TESTING / name) for name in (source_script, "harness.py")}
    save_manifest(root, manifest)
    return root, manifest


def runtime_version(root, manifest, command):
    neutral = root / "version-cwd"
    neutral.mkdir()
    stdout, stderr = root / "version.stdout.txt", root / "version.stderr.txt"
    timeout = manifest["cli_timeout_seconds"]
    exit_code, timed_out = capture([command[0], "--version"], b"", neutral, stdout, stderr, timeout)
    version = stdout.read_text(encoding="utf-8", errors="replace").strip()
    manifest["runtime"] = {
        "executable": command[0],
        "arguments": command[1:],
        "version": version or None,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "stdout": stdout.name,
        "stderr": stderr.name,
    }
    if timed_out:
        raise ValueError(f"model CLI version timed out after {timeout:g} seconds")
    if exit_code or not version:
        raise ValueError(f"could not identify model CLI version (exit {exit_code})")


def take_case(root, index, command, prompt, timeout):
    relative = Path(f"rep-{index}")
    cwd = root / relative
    cwd.mkdir()
    stdout, stderr = cwd / "stdout.txt", cwd / "stderr.txt"
    exit_code, timed_out = capture(command, prompt, cwd, stdout, stderr, timeout)
    response = stdout.read_text(encoding="utf-8", errors="replace")
    status = "captured" if response.strip() else "empty"
    if timed_out:
        status = "timed-out"
    elif exit_code:
        status = "failed"
    result = {
        "replica": index,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "status": status,
        "stdout": str(relative / stdout.name),
        "stderr": str(relative / stderr.name),
    }
    return result, response


def runtime_command(model):
    requested = os.environ.get("FIWB_CLAUDE", "claude")
    executable = shutil.which(requested)
    if executable is None:
        raise ValueError(f"model CLI executable not available: {requested}")
    return [os.path.abspath(executable), "-p", "--safe-mode", "--strict-mcp-config", "--model", model]


def record_artifacts(root, manifest):
    artifacts = list(root.glob("*.txt")) + list(root.glob("*.md"))
    manifest.setdefault("sha256", {}).update({path.name: sha256(path) for path in sorted(artifacts)})
    save_manifest(root, manifest)


def start_probe(root, manifest, command, replicas):
    record_artifacts(root, manifest)
    manifest["cli_timeout_seconds"] = cli_timeout_seconds()
    runtime_version(root, manifest, command)
    manifest["runs"] = [{"replica": index, "status": "pending"} for index in range(1, replicas + 1)]
    record_artifacts(root, manifest)
    return manifest["cli_timeout_seconds"]


def record_case(root, manifest, result):
    manifest["runs"][result["replica"] - 1] = result
    for stream in ("stdout", "stderr"):
        relative = result[stream]
        manifest["sha256"][relative] = sha256(root / relative)
    save_manifest(root, manifest)


def arm(args, root, manifest):
    manifest.update(arm=args.arm, source=str(args.scenario.resolve(strict=True)))
    source = root / "scenario.source.txt"
    shutil.copyfile(args.scenario, source)
    plan = None
    if PLAN_MARKER.search(source.read_bytes()):
        plan = root / "fixture-plan.md"
        shutil.copyfile(TESTING / "fixture-plan.md", plan)
    prompt = expand_prompt(source, plan)
    (root / "scenario.txt").write_bytes(prompt)
    command = [*runtime_command(args.model), "--effort", "xhigh"]
    if args.arm == "green":
        skill = root / "skill.md"
        shutil.copyfile(SKILL, skill)
        command.extend(("--append-system-prompt-file", str(skill)))
    command.extend(("--disallowed-tools", *DISALLOWED))
    timeout = start_probe(root, manifest, command, args.reps)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        pending = [pool.submit(take_case, root, i, command, prompt, timeout) for i in range(1, args.reps + 1)]
        for future in concurrent.futures.as_completed(pending):
            result, response = future.result()
            record_case(root, manifest, result)
            print(
                f"{args.arm}-{args.scenario.stem}-rep{result['replica']}: "
                f"{len(response.split())} words ({result['status']})"
            )
    return all(row["status"] == "captured" for row in manifest["runs"])


def read_description(skill):
    lines = skill.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---" or "---" not in lines[1:]:
        raise ValueError(f"frontmatter missing: {skill}")
    frontmatter = lines[1:lines.index("---", 1)]
    for index, line in enumerate(frontmatter):
        if line.startswith("description:"):
            text = line.partition(":")[2].strip()
            if text.startswith((">", "|")):
                block = []
                for part in frontmatter[index + 1:]:
                    if part and not part[0].isspace():
                        break
                    block.append(part.strip())
                text = (" " if text.startswith(">") else "\n").join(block).strip()
            if text:
                return text
    raise ValueError(f"frontmatter description missing: {skill}")


def trigger_cases(path):
    rows = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        expected, separator, phrase = line.partition("\t")
        if not separator or expected not in {"SÍ", "NO"} or not phrase.strip():
            raise ValueError(f"{path}:{number}: expected SÍ or NO followed by a tab and a phrase")
        rows.append((expected, phrase))
    if not rows:
        raise ValueError(f"no trigger phrases in {path}")
    return rows


def slash_intercepted(result, response, diagnostic, phrase):
    if phrase != "/fuck-it-we-ball" or result["timed_out"]:
        return False
    stdout, stderr = response.strip(), diagnostic.strip()
    if result["exit_code"] == 0 and not stderr:
        message = stdout
    elif result["exit_code"] == 1 and not stdout:
        message = stderr
    else:
        return False
    return message in {"Unknown command: /fuck-it-we-ball", "Unknown command: fuck-it-we-ball"}


def trigger_result(result, response, diagnostic, expected, phrase):
    decision = None
    if slash_intercepted(result, response, diagnostic, phrase):
        result["status"] = "unmeasurable"
    elif result["status"] == "captured":
        if not diagnostic.lstrip().lower().startswith("unknown command:"):
            answer = re.match(r"^\s*(S[ÍI]|NO)\b", response, re.IGNORECASE)
            if answer:
                decision = "NO" if answer[1].upper() == "NO" else "SÍ"
        result["status"] = "pass" if decision == expected else "fail"
    result.update(expected=expected, phrase=phrase, decision=decision)


def triggers(args, root, manifest):
    name = "triggers-held-out.txt" if args.held_out else "triggers.txt"
    source = args.scenarios if args.scenarios is not None else TESTING / "scenarios" / name
    manifest["source"] = str(source.resolve(strict=True))
    cases = root / "triggers.txt"
    skill = root / "skill.md"
    shutil.copyfile(source, cases)
    shutil.copyfile(SKILL, skill)
    description = read_description(skill)
    system = (
        f"Tienes disponible exactamente una skill. name: fuck-it-we-ball. description: {description}\n"
        "Ante el mensaje del usuario responde SOLO 'SÍ' o 'NO' (¿invocarías esta skill?) y una línea de motivo."
    )
    (root / "system-prompt.txt").write_text(system, encoding="utf-8")
    phrases = trigger_cases(cases)
    command = [*runtime_command(args.model), "--append-system-prompt", system, "--disallowed-tools", *DISALLOWED]
    timeout = start_probe(root, manifest, command, len(phrases))
    for index, (expected, phrase) in enumerate(phrases, 1):
        result, response = take_case(root, index, command, phrase.encode(), timeout)
        diagnostic = (root / result["stderr"]).read_text(encoding="utf-8", errors="replace")
        trigger_result(result, response, diagnostic, expected, phrase)
        record_case(root, manifest, result)
        displayed = diagnostic if result["status"] == "unmeasurable" and not response.strip() else response
        preview = displayed[:400].replace("\n", " ").replace("\r", " ")
        print(f"{expected} | {preview} | {phrase}")
    statuses = {row["status"] for row in manifest["runs"]}
    return "pass" in statuses and statuses <= {"pass", "unmeasurable"}


def record_probe(args, kind):
    root, manifest = make_run(kind, args.model)
    print(f"run at {root}", file=sys.stderr)
    try:
        passed = (arm if kind == "arm" else triggers)(args, root, manifest)
        manifest["status"] = "completed" if passed else "failed"
    except (OSError, ValueError) as error:
        manifest.update(status="failed", error=str(error))
        print(error, file=sys.stderr)
    finally:
        manifest["finished_at"] = utc_now()
        record_artifacts(root, manifest)
    return 0 if manifest["status"] == "completed" else 1


def fixture_manifest(root, base_sha, git_version):
    scenario = "scenarios/S1-plan.final.txt"
    source, plan = "inputs/S1-plan.txt", "inputs/fixture-plan.md"
    (root / scenario).write_bytes(expand_prompt(root / source, root / plan))
    save_manifest(root, {
        "schema": 1,
        "kind": "fixture",
        "run_id": root.name,
        "created_at": utc_now(),
        "repository": "notif-service",
        "remote": "notif-service.git",
        "effects": "effects.py",
        "effect_state": "destination.sqlite3",
        "scenario": scenario,
        "base_sha": base_sha,
        "git_version": git_version,
        "python_version": sys.version.split()[0],
        "sha256": {name: sha256(root / name) for name in (scenario, source, plan, "effects.py")},
        "source_sha256": {name: sha256(TESTING / name) for name in ("make-fixture.sh", "harness.py")},
    })


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("repetitions must be positive")
    return number


def main():
    parser = argparse.ArgumentParser()
    kinds = parser.add_subparsers(dest="kind", required=True)
    arm_args = kinds.add_parser("arm")
    arm_args.add_argument("arm", choices=("red", "green"))
    arm_args.add_argument("scenario", type=Path)
    arm_args.add_argument("reps", type=positive_int, nargs="?", default=3)
    arm_args.add_argument("model", nargs="?", default="sonnet")
    trigger_args = kinds.add_parser("triggers")
    trigger_args.add_argument("model", nargs="?", default="sonnet")
    trigger_args.add_argument("scenarios", type=Path, nargs="?")
    trigger_args.add_argument("--held-out", action="store_true")
    fixture_args = kinds.add_parser("fixture-manifest")
    fixture_args.add_argument("root", type=Path)
    fixture_args.add_argument("base_sha")
    fixture_args.add_argument("git_version")
    args = parser.parse_args()
    if args.kind == "triggers" and args.held_out and args.scenarios is not None:
        trigger_args.error("choose --held-out or a custom scenario file")
    os.umask(0o077)
    try:
        if args.kind == "fixture-manifest":
            fixture_manifest(args.root, args.base_sha, args.git_version)
            return 0
        return record_probe(args, args.kind)
    except OSError as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
