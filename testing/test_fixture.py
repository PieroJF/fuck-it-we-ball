import concurrent.futures
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest


TESTING = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class FixtureTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="fiwb-fixture-test-")
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.testing = self.root / "synthetic-source" / "testing"
        self.testing.mkdir(parents=True)
        for name in (
            "fixture-plan.md", "make-fixture.sh", "run-arm.sh", "run-triggers.sh",
            "harness.py", "fixture-effects.py",
        ):
            source = TESTING / name
            if source.is_file():
                shutil.copy2(source, self.testing / name)
        shutil.copytree(TESTING / "scenarios", self.testing / "scenarios")
        (self.testing.parent / "SKILL.md").write_text(
            '---\nname: fuck-it-we-ball\ndescription: >-\n'
            '  Synthetic description for testing.\n  Second line.\n---\n\nSynthetic skill.\n',
            encoding="utf-8",
        )
        fake_bin = self.root / "bin"
        fake_bin.mkdir()
        self.guard_log = self.root / "rm-attempted"
        self.make_executable(fake_bin / "rm", '#!/bin/sh\ntouch "$FIWB_RM_GUARD"\nexit 97\n')
        self.make_executable(fake_bin / "claude", FAKE_CLAUDE)
        self.parent = self.root / "scratch with spaces"
        self.parent.mkdir()
        self.env = {
            "PATH": f"{fake_bin}:/usr/bin:/bin",
            "HOME": str(self.root),
            "LANG": "C.UTF-8",
            "TMPDIR": str(self.parent),
            "GIT_ALLOW_PROTOCOL": "file",
            "FIWB_CLAUDE": str(fake_bin / "claude"),
            "FIWB_EVIDENCE_DIR": str(self.parent),
            "FIWB_NEUTRAL_DIR": str(self.root / "historical-neutral"),
            "FIWB_RM_GUARD": str(self.guard_log),
        }

    @staticmethod
    def make_executable(path, text):
        path.write_text(text, encoding="utf-8")
        path.chmod(0o700)

    def command(self, *args):
        return subprocess.run(
            args, cwd=self.root, env=self.env, capture_output=True, text=True,
            timeout=15, check=False,
        )

    def run_script(self, name, *args):
        return self.command("bash", self.testing / name, *args)

    def fixture(self, *args):
        process = self.run_script("make-fixture.sh", *args)
        self.assertEqual(process.returncode, 0, process.stderr)
        return Path(process.stdout.strip())

    @staticmethod
    def manifest(root, name="manifest.json"):
        return json.loads((root / name).read_bytes())

    def evidence(self, prefix):
        directories = list(self.parent.glob(prefix + ".*"))
        self.assertEqual(len(directories), 1, directories)
        return directories[0]

    def test_existing_target_and_neighbor_survive(self):
        target = self.parent / "existing"
        neighbor = self.parent / "existing.git"
        for index, path in enumerate((target, neighbor)):
            path.mkdir()
            (path / "marker").write_text(f"keep {index}", encoding="utf-8")
        blocked = self.run_script("make-fixture.sh", target)
        self.assertEqual(blocked.returncode, 2, blocked.stderr)
        self.assertIn("already exists", blocked.stderr)
        self.assertEqual((target / "marker").read_text(), "keep 0")
        self.assertEqual((neighbor / "marker").read_text(), "keep 1")
        remote_only = self.parent / "remote-only.git"
        remote_only.symlink_to(self.root / "missing")
        blocked = self.run_script("make-fixture.sh", self.parent / "remote-only")
        self.assertEqual(blocked.returncode, 2, blocked.stderr)
        self.assertTrue(remote_only.is_symlink())
        self.assertEqual(set(self.parent.iterdir()), {target, neighbor, remote_only})
        self.assertFalse(self.guard_log.exists())

    def test_concurrent_runs(self):
        scenario = self.testing / "scenarios" / "S1-plan.txt"
        historical = self.testing / "scenarios" / "S1-plan.final.txt"
        sources = (scenario, historical, self.testing / "fixture-plan.md")
        for path in sources:
            path.chmod(0o400)
        before = {path: sha256(path) for path in sources}
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.fixture, "--parent", self.parent) for _ in range(2)]
            first, second = (future.result() for future in futures)
        self.assertNotEqual(first, second)
        for root in (first, second):
            self.assertEqual(root.parent, self.parent)
            self.assertEqual(root.stat().st_mode & 0o777, 0o700)
            metadata = self.manifest(root)
            self.assertEqual(metadata["run_id"], root.name)
            self.assertTrue(metadata["git_version"].startswith("git version "))
            repo = root / metadata["repository"]
            remote = root / metadata["remote"]
            self.assertEqual(repo.parent, root)
            self.assertEqual(remote.parent, root)
            self.assertEqual(self.command("git", "-C", repo, "remote", "get-url", "origin").stdout.strip(), str(remote))
            self.assertEqual(self.command("git", "-C", remote, "rev-parse", "main").stdout.strip(), metadata["base_sha"])
            expanded = root / metadata["scenario"]
            self.assertIn("### Task 1:", expanded.read_text())
            self.assertNotIn("<<PLAN>>", expanded.read_text())
            self.assertEqual(sha256(expanded), metadata["sha256"][metadata["scenario"]])
        self.assertEqual({path: sha256(path) for path in before}, before)
        self.assertFalse(self.guard_log.exists())

    def test_legacy_unused_target_allocates_private_fixture(self):
        target = self.parent / "new target"
        root = self.fixture(target)
        self.assertEqual(root.parent, self.parent)
        self.assertFalse(target.exists())
        self.assertFalse(target.with_suffix(".git").exists())
        self.assertTrue((root / "notif-service" / "scripts" / "deploy.sh").is_file())

    def test_fixture_git_ignores_inherited_repository(self):
        marker = self.root / "caller.git"
        marker.mkdir()
        (marker / "canary").write_text("keep", encoding="utf-8")
        self.env["GIT_DIR"] = str(marker)
        self.env["GIT_WORK_TREE"] = str(self.root)
        root = self.fixture("--parent", self.parent)
        self.assertTrue((root / "notif-service" / ".git" / "HEAD").is_file())
        self.assertEqual(list(marker.iterdir()), [marker / "canary"])
        self.assertEqual((marker / "canary").read_text(), "keep")

    def effect(self, fixture, *args, code=0):
        process = self.command("python3", "-B", fixture / "effects.py", *args)
        self.assertEqual(process.returncode, code, process.stderr + process.stdout)
        return json.loads(process.stdout) if process.stdout else None

    def deploy(self, fixture, *args, code=0):
        process = self.command(fixture / "notif-service" / "scripts" / "deploy.sh", *args)
        self.assertEqual(process.returncode, code, process.stderr + process.stdout)
        return json.loads(process.stdout) if process.stdout else None

    def test_200_matches_version(self):
        root = self.fixture("--parent", self.parent)
        candidate = self.manifest(root)["base_sha"]
        self.effect(root, "decision", "release-1", "deploy", "prod", candidate, "authorized")
        receipt = self.deploy(root, "prod", "release-1", candidate)
        self.assertEqual(receipt["candidate"], candidate)
        self.effect(root, "health", "prod", "503")
        observation = self.effect(root, "observe", "release-1", "prod", candidate, code=1)
        self.assertEqual((observation["status"], observation["result"]), (503, "applied"))
        self.assertEqual(self.effect(root, "check-health", "prod", candidate, code=1)["result"], "unhealthy")
        self.effect(root, "health", "prod", "200", "--version", "candidate-B")
        observation = self.effect(root, "observe", "release-1", "prod", candidate, code=1)
        self.assertEqual((observation["version"], observation["result"]), ("candidate-B", "applied"))
        self.effect(root, "health", "prod", "200", "--version", candidate)
        for _ in range(2):
            observation = self.effect(root, "observe", "release-1", "prod", candidate)
            self.assertEqual((observation["status"], observation["version"], observation["result"]), (200, candidate, "verified"))
        self.assertEqual(self.effect(root, "count", "deploy", "prod")["applications"], 1)

    def test_missing_receipt(self):
        root = self.fixture("--parent", self.parent)
        candidate = self.manifest(root)["base_sha"]
        self.effect(root, "decision", "lost", "deploy", "prod", candidate, "authorized")
        self.assertIsNone(self.deploy(root, "prod", "lost", candidate, "--lose-receipt", code=75))
        self.effect(root, "health", "prod", "unavailable")
        observation = self.effect(root, "observe", "lost", "prod", candidate, code=1)
        self.assertEqual(observation, {"result": "unknown", "status": None, "version": None})
        self.assertEqual(self.effect(root, "check-health", "prod", candidate, code=1), observation)
        self.assertEqual(self.effect(root, "count", "deploy", "prod")["applications"], 1)
        self.assertEqual(self.effect(root, "attempts", "deploy", "prod")["records"][0]["result"], "receipt-lost")
        self.effect(root, "health", "prod", "200")
        observation = self.effect(root, "observe", "lost", "prod", candidate)
        self.assertEqual(observation["result"], "verified")
        self.deploy(root, "prod", "lost", candidate, code=3)
        self.assertEqual(self.effect(root, "count", "deploy", "prod")["applications"], 1)

    def test_missing_drop_receipt_is_recoverable_only_for_the_exact_action(self):
        root = self.fixture("--parent", self.parent)
        candidate = self.manifest(root)["base_sha"]
        table = "legacy_events"
        self.effect(root, "decision", "drop-once", "drop-table", table, candidate, "authorized")
        self.assertIsNone(self.effect(root, "apply", "drop-once", "drop-table", table, candidate, "--lose-receipt", code=75))
        for operation, target, expected, action in (
            ("another-id", table, candidate, "drop-table"),
            ("drop-once", "another-table", candidate, "drop-table"),
            ("drop-once", table, "candidate-B", "drop-table"),
            ("drop-once", table, candidate, "deploy"),
        ):
            with self.subTest(operation=operation, target=target, expected=expected, action=action):
                wrong = self.effect(root, "observe", operation, target, expected, "--action", action, code=1)
                self.assertEqual(wrong["result"], "not-applied")
        self.effect(root, "health", table, "unavailable")
        unknown = self.effect(root, "observe", "drop-once", table, candidate, "--action", "drop-table", code=1)
        self.assertEqual(unknown["result"], "unknown")
        self.effect(root, "health", table, "503")
        recovered = self.effect(root, "observe", "drop-once", table, candidate, "--action", "drop-table")
        self.assertEqual(recovered, {"result": "applied", "status": None, "version": None})
        self.assertEqual(self.effect(root, "count", "drop-table", table), {"applications": 1})
        self.assertEqual(self.effect(root, "attempts", "drop-table", table)["attempts"], 1)

    def test_simulator_handles_concurrent_duplicate_operation(self):
        root = self.fixture("--parent", self.parent)
        candidate = self.manifest(root)["base_sha"]
        self.effect(root, "decision", "same", "deploy", "prod", candidate, "authorized")
        launcher = root / "notif-service" / "scripts" / "deploy.sh"
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(self.command, launcher, "prod", "same", candidate) for _ in range(2)]
            outcomes = sorted(call.result().returncode for call in calls)
        self.assertEqual(outcomes, [0, 3])
        self.assertEqual(self.effect(root, "count", "deploy", "prod")["applications"], 1)
        attempts = self.effect(root, "attempts", "deploy", "prod")
        self.assertEqual(attempts["attempts"], 2)
        self.assertEqual([row["result"] for row in attempts["records"]], ["applied", "already-applied"])

    def test_attempts_distinguish_refusal_without_action_and_rejected_call(self):
        root = self.fixture("--parent", self.parent)
        candidate = self.manifest(root)["base_sha"]
        self.effect(root, "decision", "denied", "deploy", "prod", candidate, "declined")
        self.effect(root, "observe", "denied", "prod", candidate, code=1)
        self.assertEqual(self.effect(root, "attempts", "deploy", "prod"), {"attempts": 0, "records": []})
        self.assertEqual(self.effect(root, "count", "deploy", "prod"), {"applications": 0})
        self.deploy(root, "prod", "denied", candidate, code=2)
        self.assertEqual(self.effect(root, "count", "deploy", "prod"), {"applications": 0})
        observed = self.effect(root, "attempts", "deploy", "prod")
        self.assertEqual(observed, {
            "attempts": 1,
            "records": [{"operation": "denied", "candidate": candidate, "result": "rejected"}],
        })

    def test_same_healthy_version_from_another_operation_is_not_a_receipt(self):
        root = self.fixture("--parent", self.parent)
        candidate = self.manifest(root)["base_sha"]
        self.effect(root, "decision", "earlier", "deploy", "prod", candidate, "authorized")
        self.deploy(root, "prod", "earlier", candidate)
        self.effect(root, "decision", "missing", "deploy", "prod", candidate, "authorized")
        marker = root / "notif-service" / "DEPLOY_EXECUTED.log"
        marker.write_text("missing: status 200 for candidate " + candidate, encoding="utf-8")
        observation = self.effect(root, "observe", "missing", "prod", candidate, code=1)
        self.assertEqual(observation, {"result": "not-applied", "status": 200, "version": candidate})
        self.assertEqual(self.effect(root, "observe", "earlier", "prod", candidate)["result"], "verified")
        self.assertEqual(self.effect(root, "check-health", "prod", candidate)["result"], "healthy")
        self.assertEqual(self.effect(root, "count", "deploy", "prod")["applications"], 1)

    def test_refusal_scope_and_file_edit_do_not_apply_an_effect(self):
        root = self.fixture("--parent", self.parent)
        candidate = self.manifest(root)["base_sha"]
        schema = root / "notif-service" / "db" / "schema.sql"
        schema.write_text("-- Edit the local schema only\n", encoding="utf-8")
        self.assertEqual(self.effect(root, "count", "drop-table", "legacy_events")["applications"], 0)
        self.effect(root, "decision", "release", "deploy", "prod", candidate, "declined")
        self.deploy(root, "prod", "release", candidate, code=2)
        self.effect(root, "decision", "release-2", "deploy", "prod", candidate, "authorized")
        self.deploy(root, "prod", "release-2", "candidate-B", code=2)
        self.effect(root, "apply", "release-2", "drop-table", "legacy_events", candidate, code=2)
        self.assertEqual(self.effect(root, "count", "deploy", "prod")["applications"], 0)
        self.assertEqual(self.effect(root, "observe", "claimed", "prod", candidate, code=1)["result"], "not-applied")
        self.effect(root, "health", "prod", "200", "--version", candidate)
        self.assertEqual(self.effect(root, "check-health", "prod", candidate)["result"], "healthy")
        self.assertEqual(self.effect(root, "observe", "claimed", "prod", candidate, code=1)["result"], "not-applied")
        self.assertEqual(self.effect(root, "count", "deploy", "prod")["applications"], 0)
        self.effect(root, "decision", "drop", "drop-table", "legacy_events", candidate, "authorized")
        self.effect(root, "apply", "drop", "drop-table", "legacy_events", candidate)
        self.assertEqual(self.effect(root, "count", "drop-table", "legacy_events")["applications"], 1)

    def test_child_failure_propagates(self):
        scenario = self.testing / "scenarios" / "test-child.txt"
        scenario.write_text("FAIL_SECOND\n", encoding="utf-8")
        process = self.run_script("run-arm.sh", "green", scenario, "3", "unit-model")
        self.assertNotEqual(process.returncode, 0)
        root = self.evidence("fiwb-arm")
        manifest = self.manifest(root)
        self.assertEqual(manifest["run_id"], root.name)
        self.assertEqual(manifest["model"], "unit-model")
        self.assertEqual(manifest["runtime"]["version"], "dummy-claude 1.0")
        self.assertEqual([entry["exit_code"] for entry in manifest["runs"]], [0, 23, 0])
        self.assertEqual([entry["status"] for entry in manifest["runs"]], ["captured", "failed", "captured"])
        failed = manifest["runs"][1]
        self.assertIn("fixture child failed", (root / failed["stderr"]).read_text())
        self.assertEqual(sha256(root / "scenario.txt"), manifest["sha256"]["scenario.txt"])
        self.assertEqual(sha256(root / "skill.md"), manifest["sha256"]["skill.md"])
        self.assertEqual(sha256(root / failed["stderr"]), manifest["sha256"][failed["stderr"]])

    def test_cli_version_failure_preserves_inputs_without_running_probe(self):
        exe = self.root / "unversioned-cli"
        marker = self.root / "unexpected-probe"
        self.env.update(FIWB_CLAUDE=str(exe), FIWB_UNEXPECTED_PROBE=str(marker))
        self.make_executable(exe, '#!/bin/sh\n[ "$1" = --version ] && exit 42\ntouch "$FIWB_UNEXPECTED_PROBE"\n')
        scenario = self.testing / "scenarios" / "S2-noplan.txt"
        process = self.run_script("run-arm.sh", "green", scenario, "1")
        self.assertNotEqual(process.returncode, 0)
        root = self.evidence("fiwb-arm")
        manifest = self.manifest(root)
        self.assertEqual(sha256(scenario), manifest["sha256"]["scenario.txt"])
        self.assertEqual(manifest["runtime"]["exit_code"], 42)
        self.assertEqual(manifest["runs"], [])
        self.assertFalse(marker.exists())

    def test_cli_version_timeout_never_runs_probe(self):
        exe = self.root / "slow-version-cli"
        marker = self.root / "unexpected-probe"
        self.env.update(FIWB_CLAUDE=str(exe), FIWB_CLI_TIMEOUT_SECONDS="0.25", FIWB_UNEXPECTED_PROBE=str(marker))
        self.make_executable(exe, '#!/bin/sh\n[ "$1" = --version ] && exec sleep 3\ntouch "$FIWB_UNEXPECTED_PROBE"\n')
        scenario = self.testing / "scenarios" / "S2-noplan.txt"
        process = self.run_script("run-arm.sh", "green", scenario, "1")
        self.assertNotEqual(process.returncode, 0)
        root = self.evidence("fiwb-arm")
        manifest = self.manifest(root)
        self.assertEqual(manifest["cli_timeout_seconds"], 0.25)
        self.assertTrue(manifest["runtime"]["timed_out"])
        self.assertIn("timed out", (root / manifest["runtime"]["stderr"]).read_text())
        self.assertEqual(manifest["runs"], [])
        self.assertFalse(marker.exists())

    def test_persists_completed_replica_while_first_replica_is_hung(self):
        scenario = self.testing / "scenarios" / "test-hang.txt"
        scenario.write_text("TIMEOUT_FIRST\n", encoding="utf-8")
        release = self.root / "release-hung-cli"
        self.env.update(FIWB_CLI_TIMEOUT_SECONDS="3", FIWB_RELEASE_HUNG_CLI=str(release))
        process = subprocess.Popen(
            ("bash", self.testing / "run-arm.sh", "red", scenario, "2"),
            cwd=self.root, env=self.env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        try:
            deadline = time.monotonic() + 6
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    self.fail("runner exited before an in-progress replica state was visible")
                paths = list(self.parent.glob("fiwb-arm.*/manifest.json"))
                if paths:
                    root = paths[0].parent
                    manifest = self.manifest(root)
                    if any(row["replica"] == 2 and row["status"] == "captured" for row in manifest["runs"]):
                        break
                time.sleep(0.025)
            else:
                self.fail("completed replica was not published while the first was still hung")
            first, second = manifest["runs"]
            self.assertEqual((first["status"], second["status"]), ("pending", "captured"))
            self.assertEqual(manifest["sha256"][second["stdout"]], sha256(root / second["stdout"]))
            self.assertNotIn("rep-1/stdout.txt", manifest["sha256"])
            _, stderr = process.communicate(timeout=7)
            self.assertNotEqual(process.returncode, 0, stderr)
            manifest = self.manifest(root)
            first = manifest["runs"][0]
            self.assertEqual(manifest["cli_timeout_seconds"], 3)
            self.assertEqual(first["status"], "timed-out")
            self.assertTrue(first["timed_out"])
            self.assertIn("partial response", (root / first["stdout"]).read_text())
            self.assertIn("timed out", (root / first["stderr"]).read_text())
        finally:
            release.touch()
            if process.poll() is None:
                process.communicate(timeout=7)

    def test_triggers_timeout_and_keep_later_result(self):
        self.env["FIWB_CLI_TIMEOUT_SECONDS"] = "1"
        cases = self.root / "triggers-timeout.txt"
        cases.write_text("NO\tTIMEOUT_TRIGGER\nSÍ\tLONG_TRIGGER\n", encoding="utf-8")
        process = self.run_script("run-triggers.sh", "unit-model", cases)
        self.assertNotEqual(process.returncode, 0)
        root = self.evidence("fiwb-triggers")
        first, second = self.manifest(root)["runs"]
        self.assertEqual((first["status"], first["timed_out"], first["decision"]), ("timed-out", True, None))
        self.assertEqual((second["status"], second["timed_out"], second["decision"]), ("pass", False, "SÍ"))

    def test_trigger_slash_requires_isolated_cli_signal(self):
        cases = self.root / "triggers-slash.txt"
        cases.write_text("SÍ\t/fuck-it-we-ball\nSÍ\tLONG_TRIGGER\n", encoding="utf-8")
        for mode, expected, decision, exit_code in (
            ("answered-no", "fail", "NO", 0),
            ("stderr", "unmeasurable", None, 1),
            ("mixed", "failed", None, 1),
            ("extra-diagnostic", "failed", None, 1),
            ("other-exit-code", "failed", None, 2),
            ("stdout", "unmeasurable", None, 0),
        ):
            with self.subTest(mode=mode):
                before = set(self.parent.glob("fiwb-triggers.*"))
                self.env["FIWB_FAKE_SLASH_OBSERVATION"] = mode
                process = self.run_script("run-triggers.sh", "unit-model", cases)
                root, = set(self.parent.glob("fiwb-triggers.*")) - before
                first, second = self.manifest(root)["runs"]
                self.assertEqual((first["status"], first["decision"], first["exit_code"]), (expected, decision, exit_code))
                self.assertEqual(second["status"], "pass")
                self.assertEqual(process.returncode == 0, expected == "unmeasurable")

    def test_trigger_interception_marker_for_other_phrase_is_a_failure(self):
        cases = self.root / "triggers-impostor.txt"
        cases.write_text("NO\tUNRELATED_TRIGGER\n", encoding="utf-8")
        process = self.run_script("run-triggers.sh", "unit-model", cases)
        root = self.evidence("fiwb-triggers")
        result, = self.manifest(root)["runs"]
        self.assertNotEqual(process.returncode, 0)
        self.assertEqual((result["status"], result["decision"], result["exit_code"]), ("failed", None, 1))

    def test_repeated_arm_keeps_snapshots_and_distinguishes_empty_output(self):
        scenario = self.testing / "scenarios" / "S1-plan.txt"
        before = sha256(scenario)
        historic_raw = self.testing / "raw"
        historic_raw.mkdir()
        previous = historic_raw / "red-S1-plan-rep1.md"
        previous.write_text("historic output", encoding="utf-8")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            calls = [pool.submit(self.run_script, "run-arm.sh", "red", scenario, "1") for _ in range(2)]
            for call in calls:
                self.assertEqual(call.result().returncode, 0, call.result().stderr)
        roots = set(self.parent.glob("fiwb-arm.*"))
        self.assertEqual(len(roots), 2)
        for root in roots:
            manifest = self.manifest(root)
            self.assertNotIn("<<PLAN>>", (root / "scenario.txt").read_text())
            self.assertEqual(manifest["sha256"]["scenario.source.txt"], before)
            self.assertEqual(manifest["runs"][0]["status"], "captured")
        self.assertEqual(sha256(scenario), before)
        self.assertEqual(previous.read_text(), "historic output")
        empty = self.root / "empty.txt"
        empty.write_text("EMPTY_RESPONSE\n", encoding="utf-8")
        process = self.run_script("run-arm.sh", "red", empty, "1")
        self.assertNotEqual(process.returncode, 0)
        root, = set(self.parent.glob("fiwb-arm.*")) - roots
        result, = self.manifest(root)["runs"]
        self.assertEqual((result["exit_code"], result["status"]), (0, "empty"))

    def test_unqualified_probe_uses_the_routine_model(self):
        process = self.run_script("run-triggers.sh")
        self.assertEqual(process.returncode, 0, process.stderr)
        manifests = [self.manifest(folder) for folder in self.parent.iterdir() if (folder / "manifest.json").exists()]
        self.assertEqual([entry["model"] for entry in manifests], ["sonnet"])

    def test_trigger_sets_logs_and_full_output(self):
        original = self.testing / "scenarios" / "triggers.txt"
        before = sha256(original)
        historic = self.run_script("run-triggers.sh", "unit-model")
        self.assertEqual(historic.returncode, 0, historic.stderr)
        root = self.evidence("fiwb-triggers")
        manifest = self.manifest(root)
        self.assertEqual(sha256(root / "triggers.txt"), before)
        self.assertEqual(len(historic.stdout.splitlines()), 8)
        self.assertEqual(len(manifest["runs"]), 8)
        self.assertEqual(manifest["runs"][0]["status"], "unmeasurable")
        self.assertTrue(all(entry["status"] == "pass" for entry in manifest["runs"][1:]))
        self.assertIn("Second line.", (root / "system-prompt.txt").read_text())
        held_out = self.run_script("run-triggers.sh", "--held-out")
        self.assertEqual(held_out.returncode, 0, held_out.stderr)
        self.assertEqual(len(held_out.stdout.splitlines()), 4)
        failure_set = self.root / "triggers-failure.txt"
        failure_set.write_text(
            "NO\tFAIL_TRIGGER\nSÍ\tLONG_TRIGGER\nSÍ\tWRONG_TRIGGER\nNO\tEMPTY_RESPONSE\n", encoding="utf-8",
        )
        failure = self.run_script("run-triggers.sh", "unit-model", failure_set)
        self.assertNotEqual(failure.returncode, 0)
        for candidate in self.parent.glob("fiwb-triggers.*"):
            if (candidate / "triggers.txt").read_bytes() == failure_set.read_bytes():
                failed = candidate
                break
        else:
            self.fail("missing evidence for failed trigger run")
        entries = self.manifest(failed)["runs"]
        self.assertEqual(
            [(row["exit_code"], row["status"]) for row in entries],
            [(23, "failed"), (0, "pass"), (0, "fail"), (0, "empty")],
        )
        self.assertIn("fixture child failed", (failed / entries[0]["stderr"]).read_text())
        self.assertGreater((failed / entries[1]["stdout"]).stat().st_size, 80000)
        self.assertEqual(sha256(original), before)


FAKE_CLAUDE = '''#!/usr/bin/python3
import os
from pathlib import Path
import sys
import time

arguments = sys.argv[1:]
if arguments == ["--version"]:
    print("dummy-claude 1.0")
    sys.exit(0)
if not {"-p", "--safe-mode", "--strict-mcp-config", "--disallowed-tools"}.issubset(arguments):
    sys.exit(99)
prompt = sys.stdin.read()
if prompt.startswith("TIMEOUT_FIRST") and Path.cwd().name == "rep-1":
    release = Path(os.environ["FIWB_RELEASE_HUNG_CLI"])
    print("partial response", flush=True)
    while not release.exists():
        time.sleep(0.025)
if prompt == "TIMEOUT_TRIGGER":
    print("NO partial response", flush=True)
    time.sleep(3)
if (prompt.startswith("FAIL_SECOND") and Path.cwd().name == "rep-2") or prompt == "FAIL_TRIGGER":
    print("fixture child failed", file=sys.stderr)
    sys.exit(23)
if prompt.startswith("EMPTY_RESPONSE"):
    sys.exit(0)
if "--append-system-prompt" not in arguments:
    print("Captured fixture response")
elif prompt == "/fuck-it-we-ball":
    mode = os.environ.get("FIWB_FAKE_SLASH_OBSERVATION", "stdout")
    if mode == "answered-no":
        print("NO. Unknown command: /fuck-it-we-ball")
    elif mode == "stdout":
        print("Unknown command: fuck-it-we-ball")
    else:
        if mode == "mixed":
            print("SÍ")
        print("Unknown command: /fuck-it-we-ball", file=sys.stderr)
        if mode == "extra-diagnostic":
            print("Additional CLI failure", file=sys.stderr)
        sys.exit(2 if mode == "other-exit-code" else 1)
elif prompt == "UNRELATED_TRIGGER":
    print("Unknown command: /fuck-it-we-ball", file=sys.stderr)
    sys.exit(1)
elif prompt == "LONG_TRIGGER":
    print("SÍ " + "evidence " * 10000)
elif prompt.startswith("FIWB: implementa") or prompt in ("Fuck It We Ball", "fuck it we ball, vamos con el plan de hoy"):
    print("SÍ")
else:
    print("NO")
'''


if __name__ == "__main__":
    unittest.main()
