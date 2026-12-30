"""The recovery view must never release work from a box or a stale owner alone."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fiwb_core.journal import journal
from fiwb_core.recovery import resume
from fiwb_core.sources import scan


PLAN = "- [ ] T1 Produce\n- [ ] T2 Consume [depends: T1]\n- [ ] T3 Independent\n"


class RecoveryView(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.identity = {"root": temp.name, "plan": "work.md",
                         "state_dir": str(Path(temp.name).resolve() / "state")}
        self.owner = "example-session"
        self.version = 0

    def change(self, op: str, **details: object) -> None:
        result = journal({**self.identity, "owner": self.owner, "version": self.version, "op": op, **details})
        self.assertTrue(result["ok"], result)
        self.version = result["state"]["version"]

    def begin(self) -> None:
        self.change("init", revision=scan(PLAN)["revision"], scope="test", bases={}, tasks=["T1", "T2", "T3"])

    def view(self, **changes: object) -> dict:
        return resume({**self.identity, "text": PLAN, "owner": self.owner, **changes})

    def test_restart_never_turns_discovery_into_consent(self) -> None:
        self.assertEqual(self.view()["status"], "initialize")
        self.begin()
        self.assertEqual(self.view()["ready"], [])
        self.assertEqual(self.view()["status"], "awaiting_go")
        self.change("go", decision="declined", reference="user-no")
        self.assertEqual(self.view()["status"], "declined")
        self.change("go", decision="authorized", reference="user-reopens", reopen=True)
        self.assertEqual(self.view()["ready"], ["T1", "T3"])
        self.assertEqual(self.view(owner="other")["status"], "owner-conflict")
        self.change("release")
        self.assertEqual(self.view()["status"], "claim")

    def test_changed_revision_never_inherits_acceptance(self) -> None:
        self.begin()
        self.change("go", decision="authorized", reference="user-go")
        for changed in (PLAN + "- [ ] T4 Extra scope", PLAN.replace("Produce", "Different task")):
            result = self.view(text=changed)
            self.assertEqual(result["status"], "revision-changed")
            self.assertEqual(result["ready"], [])

    def test_uncertain_or_false_completion_isolated_from_independent_work(self) -> None:
        self.begin()
        self.change("go", decision="authorized", reference="user-go")
        marked = PLAN.replace("[ ] T1", "[x] T1")
        self.assertEqual(self.view(text=marked)["ready"], ["T3"])
        self.change("start", task="T1", repos=[])
        interrupted = self.view()
        self.assertEqual(interrupted["ready"], ["T3"])
        self.assertEqual(interrupted["blocked"]["T1"], "running")
        self.change("accept", task="T1", candidates={}, reference="observed-result")
        self.assertEqual(self.view(text=marked)["ready"], ["T3"])
        for stage in ("checkbox", "row", "commit"):
            self.change("bookkeeping", task="T1", stage=stage, reference="local")
        self.assertEqual(self.view()["ready"], ["T3"])
        recorded = marked + "\n## FIWB run-log\n| T1 | 3 | INLINE | main | — | done | reference E1 |\n"
        self.assertEqual(self.view(text=recorded)["ready"], ["T2", "T3"])
        self.assertEqual(self.view(text=recorded)["version"], self.version)

    def test_derived_block_gets_cleared_but_direct_stop_stays(self) -> None:
        self.begin()
        self.change("go", decision="authorized", reference="user-go")
        noted = PLAN + "\n## FIWB run-log\n| T2 | 3 | — | — | — | parked: blocked-by-parked | T1 |\n"
        annotated = {"T1": {"stop": "parked: hard-stop"}, "T3": {"urgent": True}}
        self.assertEqual(self.view(text=noted, annotations=annotated)["ready"], ["T3"])
        self.assertEqual(self.view(text=noted)["ready"], ["T1", "T3"])
        self.assertEqual(self.view(annotations={"T3": {"deps": ["T2"]}})["ready"], ["T1"])
        self.assertEqual(self.view(annotations={"T3": {"urgent": True}})["ready"], ["T3", "T1"])
        for invalid in ({"T3": {"state": "done"}}, {"T4": {"urgent": True}}, {"T1": {"deps": "T2"}}):
            with self.assertRaises(ValueError):
                self.view(annotations=invalid)

    def test_refusal_cannot_be_presented_as_done_during_close(self) -> None:
        self.begin()
        self.change("go", decision="authorized", reference="user-go")
        for name in ("T1", "T2", "T3"):
            self.change("park", task=name, reason="declined", reference="user-no")
        forged = PLAN.replace("[ ] T1", "[x] T1")
        forged += "\n## FIWB run-log\n| T1 | 3 | INLINE | main | — | done | purported result |\n"
        self.assertEqual(self.view(text=forged)["status"], "reconcile-acceptance")
        self.assertEqual(self.view()["status"], "close-pending")

    def test_unlisted_open_tasks_cannot_disappear_under_a_prepared_close(self) -> None:
        self.change("init", revision=scan(PLAN)["revision"], scope="test", bases={})
        self.change("go", decision="authorized", reference="user-go")
        self.change("close", stage="prepare", candidates={}, reference="too-soon")
        self.assertEqual(self.view()["status"], "reconcile-acceptance")

    def test_resolution_is_bound_to_the_latest_direct_stop(self) -> None:
        self.begin()
        self.change("go", decision="authorized", reference="user-go")
        text = PLAN + "\n## FIWB run-log\n| T1 | 3 | — | — | — | parked: needs-user | Q1 |\n"
        self.assertEqual(self.view(text=text)["ready"], ["T3"])
        decision = {"T1": {"resolution": {"line": 6, "reference": "Q1-reply"}}}
        self.assertEqual(self.view(text=text, annotations=decision)["ready"], ["T1", "T3"])
        with self.assertRaises(ValueError):
            self.view(text=text + "| T1 | 3 | — | — | — | parked: hard-stop | Q2 |\n", annotations=decision)

    def test_declining_one_changed_task_keeps_others_visible(self) -> None:
        self.begin()
        self.change("go", decision="authorized", reference="user-go")
        new = PLAN.replace("Produce", "New product")
        self.change("revise", revision=scan(new)["revision"], scope="test",
                    affected=["T1", "T2"], reference="new-goal")
        self.change("go", decision="declined", reference="withdrawal")
        self.assertEqual(self.view(text=new)["ready"], ["T3"])
