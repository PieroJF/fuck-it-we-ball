"""Read-only release decisions against real local commit graphs, with no remotes."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from fiwb_core.git_gate import check_close  # noqa: E402


def review(base: str, candidate: str) -> dict:
    return {"base": base, "from": base, "to": candidate, "role": "judgment",
            "independent": True, "verdict": "yes", "blocking": []}


class ReleaseGate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                         "HOME": str(self.repo), "GIT_TERMINAL_PROMPT": "0"})
        self.git("init", "-q", "-b", "main")
        self.first = self.commit("A")
        self.base = self.commit("B")
        self.git("switch", "-q", "-c", "fiwb/demo")
        self.candidate = self.commit("C")
        self.finish = {"action": "finish", "repo": str(self.repo), "base": self.base, "branch": "fiwb/demo",
                       "candidate": self.candidate, "verified": True, "pending_content": False,
                       "review": review(self.base, self.candidate)}
        self.target = "origin/main"
        self.publish = {**self.finish, "action": "publish", "target": self.target, "tip": self.first,
                        "approved_commits": [self.base, self.candidate],
                        "order": self.order("publish", self.target), "cd": "no",
                        "review": {**review(self.base, self.candidate), "from": self.first}}

    def git(self, *args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(self.repo), "-c", "user.name=test", "-c", "user.email=test@example.invalid",
             *args], env=self.env, text=True, stderr=subprocess.PIPE, timeout=10).strip()

    def commit(self, value: str) -> str:
        (self.repo / "product.txt").write_text(value, encoding="utf-8")
        self.git("add", "product.txt")
        self.git("commit", "-qm", "test: " + value)
        return self.git("rev-parse", "HEAD")

    def order(self, action: str, target: str) -> dict:
        return {"action": action, "target": target, "candidate": self.candidate}

    def assert_held(self, payload: dict, reason: str) -> None:
        decision = check_close(payload)
        self.assertFalse(decision["ok"])
        self.assertEqual(decision["reason"], reason)

    def test_finish_stays_on_work_branch_without_publication(self):
        self.assertEqual(check_close(self.finish)["status"], "local-only")
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assertEqual(self.git("branch", "--show-current"), "fiwb/demo")
        self.assertEqual(self.git("remote"), "")

    def test_no_permission_from_empty_review_or_wrong_sha(self):
        for key, value in (("verdict", "with fixes"), ("verdict", "no"), ("to", self.first),
                           ("independent", False), ("independent", 1), ("blocking", ["Important"])):
            with self.subTest(key=key, value=value):
                self.assert_held({**self.finish, "review": {**self.finish["review"], key: value}},
                                 "review-incomplete")
        self.assert_held({**self.finish, "review": None}, "review-incomplete")
        self.assert_held({**self.finish, "pending_content": True}, "pending-content")
        self.assert_held({**self.finish, "verified": False}, "unverified")
        self.assert_held({**self.finish, "candidate": self.base}, "candidate-changed")
        self.assert_held({**self.finish, "base": "0" * 40}, "unknown-base")

    def test_outgoing_range_includes_preexisting_local_commits(self):
        self.assert_held({**self.publish, "review": review(self.base, self.candidate)}, "review-incomplete")
        self.assert_held({**self.publish, "approved_commits": [self.candidate]}, "unscoped-range")
        self.assert_held({**self.publish, "tip": self.base}, "review-incomplete")
        result = check_close(self.publish)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["outgoing"], [self.base, self.candidate])
        self.assertFalse(result["executed"])
        self.assertEqual(self.git("remote"), "")

    def test_specific_permission_and_cd_required(self):
        for invalid in (None, True, {}, self.order("publish", "origin/other"),
                        self.order("deploy", "origin/main"), {**self.publish["order"], "candidate": self.base}):
            self.assert_held({**self.publish, "order": invalid}, "authorization-required")
        self.assert_held({**self.publish, "cd": "unknown"}, "unknown-cd")
        effect = {**self.publish, "cd": "production", "deployment_target": "service-prod"}
        self.assert_held(effect, "deployment-authorization-required")
        self.assert_held({**effect, "deployment_order": self.order("deploy", "staging")},
                         "deployment-authorization-required")
        self.assertTrue(check_close({**effect, "deployment_order": self.order("deploy", "service-prod")})["ok"])

    def test_direct_deployment_uses_exact_same_candidate(self):
        req = {**self.finish, "action": "deploy", "target": "prod", "order": self.order("deploy", "prod")}
        self.assertEqual(check_close(req)["status"], "ready")
        self.assert_held({**req, "target": "other"}, "authorization-required")

    def test_unknown_tip_non_fast_forward_and_already_published(self):
        self.assert_held({**self.publish, "tip": "0" * 40}, "unknown-target")
        self.git("switch", "-q", "main")
        diverged = self.commit("divergent")
        self.git("switch", "-q", "fiwb/demo")
        self.assert_held({**self.publish, "tip": diverged}, "non-fast-forward")
        duplicate = check_close({**self.publish, "tip": self.candidate})
        self.assertEqual(duplicate["status"], "already-at-target")
        self.assertFalse(duplicate["executed"])

    def test_local_integration_checks_the_branch_itself(self):
        merge = {**self.finish, "action": "integrate", "target": "main", "tip": self.base, "cd": "no",
                 "order": self.order("integrate", "main"), "approved_commits": [self.candidate]}
        self.assertTrue(check_close(merge)["ok"])
        self.assertEqual(self.git("rev-parse", "main"), self.base)
        self.assert_held({**merge, "tip": self.first}, "target-changed")
        self.assert_held({**merge, "target": "-bad"}, "unknown-target")
        self.assert_held({**merge, "cd": "unknown"}, "unknown-cd")

    def test_dirty_tree_is_preserved(self):
        (self.repo / "other.txt").write_text("user work", encoding="utf-8")
        self.git("add", "other.txt")
        (self.repo / "product.txt").write_text("local edit", encoding="utf-8")
        before = self.git("status", "--porcelain")
        self.assert_held(self.publish, "uncommitted-work")
        self.assertEqual(self.git("status", "--porcelain"), before)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.candidate)

    def test_close_public_cli_is_read_only(self):
        proc = subprocess.run([sys.executable, "-I", "-B", str(ROOT / "scripts/fiwb.py"), "close"],
                              input=json.dumps(self.publish), capture_output=True, env=self.env,
                              timeout=20, text=True, check=True)
        self.assertFalse(json.loads(proc.stdout)["executed"])
        self.assertEqual(self.git("branch", "--show-current"), "fiwb/demo")

    def test_wrong_branch_or_detached_head_at_same_sha_is_held(self):
        self.git("switch", "-q", "-c", "fiwb/other")
        self.assert_held(self.finish, "work-branch-changed")
        self.git("switch", "-q", "--detach")
        self.assert_held(self.finish, "work-branch-changed")

    def test_review_covers_whole_branch_and_outgoing_range(self):
        new = self.commit("D")
        case = {**self.publish, "candidate": new, "tip": self.candidate,
                "approved_commits": [new], "order": {**self.publish["order"], "candidate": new}}
        partial = review(self.candidate, new)
        self.assert_held({**case, "review": partial}, "review-incomplete")
        complete = {**partial, "base": self.base}
        self.assertTrue(check_close({**case, "review": complete})["ok"])
        self.assert_held({**case, "review": complete, "base": self.first}, "review-incomplete")
        self.assert_held({**case, "review": {**complete, "role": "implementation"}}, "review-incomplete")

    @unittest.skipIf(os.name == "nt", "Windows may require symlink privileges")
    def test_invalid_worktree_link_loop_gives_structured_decision(self):
        loop = self.repo / "loop"
        loop.symlink_to(loop)
        self.assert_held({**self.finish, "repo": str(loop)}, "unknown-worktree")
