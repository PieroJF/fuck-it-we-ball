"""End-to-end FIWB controller simulation. Each transition is a fresh process."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "scripts" / "fiwb.py"
TESTING = ROOT / "testing"


@unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "POSIX Bash fixture")
class RecoveryCLI(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory(prefix="fiwb-recovery-")
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.env = {
            "PATH": os.environ["PATH"], "HOME": str(self.temp), "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_ALLOW_PROTOCOL": "file", "LC_ALL": "C",
            "GIT_TERMINAL_PROMPT": "0", "PYTHONDONTWRITEBYTECODE": "1",
        }
        root = self.call("bash", TESTING / "make-fixture.sh", "--parent", self.temp)
        self.fixture = Path(root)
        self.repo = self.fixture / "notif-service"
        self.plan = self.repo / "plan.md"
        self.scope = {"root": str(self.repo), "plan": self.plan.name}
        self.owner, self.version = "controller-a", 0
        self.branch = "fiwb/recovery"

    def call(self, *args: str | Path, payload: dict | None = None, expected: int = 0) -> str:
        proc = subprocess.run(args, input=json.dumps(payload) if payload is not None else None,
                              text=True, encoding="utf-8", capture_output=True, timeout=20,
                              env=self.env, cwd=self.temp)
        self.assertEqual(proc.returncode, expected, (args, proc.stdout, proc.stderr))
        return proc.stdout.strip()

    def git(self, *args: str) -> str:
        return self.call("git", "-C", self.repo, "-c", "user.name=fixture",
                         "-c", "user.email=fixture@example.invalid", *args)

    def cli(self, command: str, expected: int = 0, **fields: object) -> dict:
        return json.loads(self.call(sys.executable, "-I", "-B", CLI, command,
                                    payload=fields, expected=expected))

    def transition(self, name: str, *, rejected: bool = False, **fields: object) -> dict:
        result = self.cli("journal", int(rejected), op=name, **self.scope,
                          owner=self.owner, version=self.version, **fields)
        self.assertEqual(result["ok"], not rejected)
        if result["ok"]:
            self.version = result["state"]["version"]
        return result

    def frontier(self, status: str, *, text: str | None = None) -> dict:
        result = self.cli("resume", int(status != "active"), text=text or self.plan.read_text(encoding="utf-8"),
                          owner=self.owner, **self.scope)
        self.assertEqual(result["status"], status, result)
        return result

    def resume(self, owner: str) -> dict:
        snapshot = self.cli("journal", op="read", **self.scope)
        old_owner = snapshot["state"]["owner"]
        self.owner, self.version = owner, snapshot["state"]["version"]
        return self.transition("recover", previous_owner=old_owner, inactive_ref="worker-exited",
                               observation_ref="checked-local-destination")

    def fake(self, *args: str, expected: int = 0) -> dict:
        answer = self.call(sys.executable, "-I", "-B", self.fixture / "effects.py",
                           *args, expected=expected)
        return json.loads(answer) if answer else {}

    def commit(self, path: str, message: str) -> str:
        self.git("add", "--", path)
        self.git("commit", "-qm", message, "--", path)
        return self.git("rev-parse", "HEAD")

    def begin(self) -> tuple[str, str]:
        self.plan.write_text("- [ ] T1 Produce local evidence\n", encoding="utf-8")
        base = self.commit(self.plan.name, "docs: test scope")
        scan = self.cli("scan", text=self.plan.read_text(encoding="utf-8"))
        self.assertEqual(self.cli("schedule", tasks=scan["tasks"])["ready"], ["T1"])
        self.transition("init", revision=scan["revision"], scope="recovery-demo", tasks=["T1"],
                        bases={"app": {"worktree": str(self.repo), "sha": base, "branch": "main"}})
        self.assertEqual(self.frontier("awaiting_go")["ready"], [])
        self.assertEqual(self.transition("start", task="T1", repos=["app"], rejected=True)["error"],
                         "go_required")
        self.transition("go", decision="authorized", reference="fixture-scope-order")
        self.transition("branch", repo="app", branch=self.branch, stage="intent", reference="work-ref")
        self.frontier("branch-unreconciled")
        self.git("switch", "-qc", self.branch)
        self.transition("branch", repo="app", branch=self.branch, stage="observed", reference="work-ref")
        self.assertEqual(self.frontier("active")["ready"], ["T1"])
        return base, scan["revision"]

    def recover_product_commit(self) -> str:
        intent = self.transition("start", task="T1", repos=["app"])
        run_id = intent["state"]["run_id"]
        (self.repo / "result.txt").write_text("accepted\n", encoding="utf-8")
        candidate = self.commit("result.txt", f"feat: one local result\n\nFIWB-Run: {run_id}\nFIWB-Task: T1")
        # Simulate a crash before the first candidate receipt and before any Markdown outcome.
        resumed = self.resume("controller-b")
        self.assertEqual(self.frontier("active")["blocked"]["T1"], "running")
        self.assertIn({"step": "observe_task", "task": "T1", "repo": "app"}, resumed["recovery"])
        self.assertEqual(self.git("log", "--format=%H", "--grep=FIWB-Run: " + run_id), candidate)
        self.assertEqual(self.git("show", candidate + ":result.txt"), "accepted")
        self.transition("candidate", task="T1", repo="app", sha=candidate,
                        worktree=str(self.repo), reference="fixture-commit")
        self.transition("accept", task="T1", candidates={"app": candidate}, reference="fixture-review")
        return candidate

    def finish_bookkeeping(self, base: str, product: str, revision: str) -> str:
        checked = self.plan.read_text(encoding="utf-8").replace("- [ ]", "- [x]")
        self.plan.write_text(checked + "\n## FIWB run-log\n\n"
                             "| T | tier | modo | modelo | commit | estado | desviaciones / pregunta |\n"
                             "|---|---|---|---|---|---|---|\n"
                             f"| T1 | 3 | INLINE | main | {product} | done | base: main@{base} |\n",
                             encoding="utf-8")
        self.transition("bookkeeping", task="T1", stage="checkbox", reference="box:T1")
        self.transition("bookkeeping", task="T1", stage="row", reference="row:T1")
        candidate = self.commit(self.plan.name, "chore: record T1")
        resumed = self.resume("controller-c")
        self.assertEqual(resumed["recovery"][0]["stage"], "commit")
        scan = self.cli("scan", text=self.plan.read_text(encoding="utf-8"))
        self.assertEqual(scan["revision"], revision)
        self.assertEqual(scan["base"], "main@" + base)
        self.assertEqual(self.cli("schedule", tasks=scan["tasks"])["ready"], [])
        self.transition("bookkeeping", task="T1", stage="commit", reference=candidate)
        self.frontier("close-pending")
        body = self.plan.read_text(encoding="utf-8")
        self.frontier("base-mismatch", text=body.replace("main@" + base, "main@" + product))
        self.frontier("reconcile-acceptance", text=body.replace("| " + product + " |", "| " + base + " |"))
        self.git("switch", "-q", "main")
        self.frontier("work-branch-changed")
        self.git("switch", "-q", self.branch)
        open_runs = self.cli("journal", op="discover", root=str(self.repo))["states"]
        self.assertEqual([run["phase"] for run in open_runs], ["close_pending"])
        return candidate

    def begin_effect(self, base: str, candidate: str) -> dict:
        descriptor = {"repo": "app", "action": "deploy", "target": "simulated"}
        self.transition("close", stage="prepare", candidates={"app": candidate},
                        reference="frozen-commit", effects=[descriptor])
        gate = self.cli("close", action="deploy", repo=str(self.repo), branch=self.branch, base=base,
                        candidate=candidate, verified=True, pending_content=False, target="simulated",
                        order={"action": "deploy", "target": "simulated", "candidate": candidate},
                        review={"from": base, "to": candidate, "base": base, "role": "judgment",
                                "verdict": "yes", "independent": True, "blocking": []})
        self.assertEqual(gate["status"], "ready")
        self.assertFalse(gate["executed"])
        self.transition("close", stage="review", candidates={"app": candidate}, reference="test-verdict")
        effect = {"task": "close", **descriptor, "candidate": candidate}
        self.transition("decision", effect=effect, decision="authorized", reference="specific-fixture-order")
        self.transition("intent", effect=effect, operation_id="operation-1", reference="fixture-intent")
        self.fake("decision", "operation-1", "deploy", "simulated", candidate, "authorized")
        self.fake("apply", "operation-1", "deploy", "simulated", candidate, "--lose-receipt", expected=75)
        return effect

    def test_reconcile_commit_bookkeeping_and_lost_effect_without_replay(self) -> None:
        base, revision = self.begin()
        product = self.recover_product_commit()
        candidate = self.finish_bookkeeping(base, product, revision)
        effect = self.begin_effect(base, candidate)
        self.assertEqual(self.resume("controller-d")["recovery"][0]["step"], "reconcile_effect")
        self.transition("intent", effect=effect, operation_id="operation-2", rejected=True,
                        reference="must-not-repeat")
        observations = {"effect": effect, "observed_target": "simulated"}
        self.fake("health", "simulated", "503")
        obs = self.fake("observe", "operation-1", "simulated", candidate, expected=1)
        self.assertEqual(obs["result"], "applied")
        self.transition("reconcile", **observations, result="applied", observed_candidate=obs["version"],
                        operation_id="operation-1", reference="local-receipt")
        self.transition("evidence", **observations, status="failed", observed_candidate=obs["version"],
                        http_status=obs["status"], reference="http-503")
        self.transition("close", stage="complete", candidates={"app": candidate},
                        reference="premature-close", rejected=True)
        self.fake("health", "simulated", "200", "--version", product)
        old = self.fake("observe", "operation-1", "simulated", candidate, expected=1)
        self.transition("evidence", **observations, status="verified", observed_candidate=old["version"],
                        http_status=old["status"], reference="old-version", rejected=True)
        self.assertEqual(self.resume("controller-e")["recovery"][0]["step"], "verify_effect")
        self.fake("health", "simulated", "200", "--version", candidate)
        new = self.fake("observe", "operation-1", "simulated", candidate)
        self.transition("evidence", **observations, status="verified", observed_candidate=new["version"],
                        http_status=new["status"], reference="expected-200")
        final = self.transition("close", stage="complete", candidates={"app": candidate}, reference="done")
        self.assertEqual(final["state"]["phase"], "closed")
        self.frontier("closed")
        self.assertEqual(self.cli("journal", op="discover", root=str(self.repo))["states"], [])
        self.assertEqual(self.fake("count", "deploy", "simulated")["applications"], 1)
        self.assertEqual(self.fake("attempts", "deploy", "simulated")["attempts"], 1)
        self.assertEqual(self.git("rev-list", "--count", base + "..HEAD"), "2")
        self.assertEqual(self.git("rev-parse", "main"), base)
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_close_can_only_resume_with_frozen_commit_present(self) -> None:
        base, revision = self.begin()
        product = self.recover_product_commit()
        accepted = self.finish_bookkeeping(base, product, revision)
        self.git("switch", "-q", "-c", "unrelated")
        (self.repo / "elsewhere").write_text("not incorporated", encoding="utf-8")
        missing = self.commit("elsewhere", "test: candidate exists only on a sibling")
        self.git("switch", "-q", self.branch)
        self.assertNotEqual(accepted, missing)
        self.transition("close", stage="prepare", candidates={"app": missing}, reference="wrong-record")
        self.frontier("accepted-commit-missing")
