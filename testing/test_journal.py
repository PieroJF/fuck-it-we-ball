import json
import multiprocessing
import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from fiwb_core.journal import journal


BASE = "a" * 40
API = "b" * 40
CLIENT = "c" * 40
OTHER = "d" * 40


def compete(request, gate, results):
    gate.wait()
    results.put(journal(request))


class JournalTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.temp = Path(temporary.name)
        self.root = self.temp / "project"
        self.root.mkdir()
        self.state_dir = self.temp / "state"
        self.arguments = {
            "root": str(self.root),
            "plan": "docs/plan.md",
            "state_dir": str(self.state_dir),
        }
        self.owner = "session-a"
        self.version = 0

    def call(self, op, **fields):
        request = {**self.arguments, "op": op, **fields}
        if op == "discover":
            request.pop("plan")
        return journal(request)

    def mutate(self, op, **fields):
        result = self.call(op, owner=self.owner, version=self.version, **fields)
        self.assertTrue(result["ok"], result)
        self.version = result["state"]["version"]
        return result

    def reject(self, op, error, **fields):
        result = self.call(op, owner=self.owner, version=self.version, **fields)
        self.assertEqual(result, {"ok": False, "error": error})
        self.assertEqual(self.call("read")["state"]["version"], self.version)

    def initialize(self, repos=("api",), tasks=("T1",)):
        return self.mutate("init", revision="r1", scope="delivery", tasks=list(tasks), bases={
            repo: {"branch": "main", "sha": BASE, "worktree": str(self.root / repo)} for repo in repos
        })["state"]

    def authorize(self):
        self.mutate("go", decision="authorized", reference="user-go")

    def switch_owner(self, owner):
        self.mutate("release")
        self.owner = owner
        self.mutate("claim")

    @staticmethod
    def effect(action="deploy", repo="api", candidate=API):
        return {"task": "T1", "repo": repo, "action": action, "target": f"local:{repo}", "candidate": candidate}

    def start(self, *effects, repos=("api",)):
        self.mutate("start", task="T1", repos=list(repos), effects=[
            {key: value for key, value in effect.items() if key in {"repo", "action", "target"}}
            for effect in effects
        ])

    def candidate(self, repo="api", sha=API):
        self.mutate("candidate", task="T1", repo=repo, sha=sha, reference="observed-commit")

    def approve_effect(self, effect):
        self.mutate("decision", effect=effect, decision="authorized", reference="explicit-order")

    def observe(self, effect, result, operation_id):
        self.mutate("reconcile", effect=effect, result=result, operation_id=operation_id,
                    observed_target=effect["target"], observed_candidate=effect["candidate"],
                    authoritative=True, reference="destination-lookup")

    def verify(self, effect, status="verified", http_status=200):
        self.mutate("evidence", effect=effect, status=status, http_status=http_status,
                    observed_target=effect["target"], observed_candidate=effect["candidate"],
                    reference="destination-check")

    def bookkeeping(self):
        for stage in ("checkbox", "row", "commit"):
            self.mutate("bookkeeping", task="T1", stage=stage, reference=f"observed-{stage}")

    def test_before_go(self):
        original = self.initialize()
        self.reject("start", "go_required", task="T1", repos=["api"])
        self.switch_owner("session-b")
        self.mutate("go", decision="declined", reference="user-no")
        self.switch_owner("session-c")
        self.reject("start", "go_required", task="T1", repos=["api"])
        self.reject("go", "reopen_required", decision="authorized", reference="old-yes")
        updated = self.call("read")["state"]
        self.assertEqual(updated["run_id"], original["run_id"])
        self.assertEqual(updated["approval"], "declined")
        self.assertEqual(self.call("discover")["states"], [])
        self.mutate("go", decision="authorized", reference="new-direct-yes", reopen=True)
        self.start()

    def test_full_scope_decline_revokes_previous_grant(self):
        self.initialize(tasks=("T1", "T2"))
        self.authorize()
        self.mutate("go", decision="declined", reference="withdraw-all")
        self.reject("start", "go_required", task="T1", repos=["api"])

    def test_scope_revision_retains_authority_for_unchanged_tasks(self):
        self.initialize(tasks=("T1", "T2"))
        self.authorize()
        self.mutate("revise", revision="r2", scope="delivery", affected=["T2"], reference="new-T2-criteria")
        self.mutate("go", decision="declined", reference="decline-new-T2-criteria")
        self.assertEqual(len(self.call("discover")["states"]), 1)
        self.reject("branch", "go_required", task="T2", repo="api", branch="work", stage="intent", reference="T2")
        self.mutate("branch", task="T1", repo="api", branch="work", stage="intent", reference="T1")
        self.mutate("branch", repo="api", branch="work", stage="observed", reference="observed")
        self.start()
        self.reject("start", "go_required", task="T2", repos=["api"])

    def test_stale_writer(self):
        self.initialize()
        stale_version = self.version
        self.authorize()
        stale = self.call("start", owner=self.owner, version=stale_version, task="T1", repos=["api"])
        self.assertEqual(stale, {"ok": False, "error": "version_conflict"})
        foreign = self.call("claim", owner="session-b", version=self.version)
        self.assertEqual(foreign, {"ok": False, "error": "owner_conflict"})
        refused = self.call("recover", owner="session-b", version=self.version,
                            previous_owner=self.owner, inactive_ref="timeout")
        self.assertEqual(refused, {"ok": False, "error": "invalid_request"})
        self.start()
        self.owner = "session-b"
        result = self.mutate("recover", previous_owner="session-a", inactive_ref="inactive-session",
                             observation_ref="worktree-and-operations-checked")
        self.assertIn({"step": "observe_task", "task": "T1", "repo": "api"}, result["recovery"])
        self.reject("start", "task_exists", task="T1", repos=["api"])

    def test_competing_processes_claim_one_reservation(self):
        self.initialize()
        self.mutate("release")
        context = multiprocessing.get_context("spawn")
        gate = context.Event()
        queue = context.Queue()
        workers = [context.Process(target=compete, args=(
            {**self.arguments, "op": "claim", "owner": owner, "version": self.version}, gate, queue
        )) for owner in ("worker-1", "worker-2")]
        try:
            for worker in workers:
                worker.start()
            gate.set()
            results = [queue.get(timeout=10) for _ in workers]
            self.assertEqual(sum(result["ok"] for result in results), 1)
            self.assertIn({"ok": False, "error": "version_conflict"}, results)
        finally:
            for worker in workers:
                if worker.pid is not None:
                    worker.join(timeout=2)
                    if worker.is_alive():
                        worker.kill()
                        worker.join()
            queue.close()
        self.assertEqual([worker.exitcode for worker in workers], [0, 0])

    def test_ack_lost(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="deploy-1", reference="recorded-intent")
        destination = self.temp / "fake-destination.json"
        destination.write_text(json.dumps({"operation_id": "deploy-1", "candidate": API, "calls": 1}))
        self.switch_owner("session-b")
        self.reject("intent", "effect_reconciliation_required", effect=effect, operation_id="deploy-2",
                    reference="retry")
        self.observe(effect, "unknown", "deploy-1")
        self.reject("accept", "verification_required", task="T1", candidates={"api": API},
                    reference="review")
        observed = json.loads(destination.read_text())
        self.assertEqual(observed["candidate"], effect["candidate"])
        self.observe(effect, "applied", observed["operation_id"])
        self.verify(effect, "failed", 503)
        self.reject("accept", "verification_required", task="T1", candidates={"api": API},
                    reference="review")
        self.switch_owner("session-c")
        self.verify(effect)
        outcome = self.mutate("accept", task="T1", candidates={"api": API}, reference="review")
        self.assertEqual(outcome["state"]["effects"][0]["result"], "applied")
        self.assertEqual(outcome["state"]["effects"][0]["verification"], "verified")
        self.assertEqual(json.loads(destination.read_text())["calls"], 1)

    def test_wrong_candidate_and_target(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.approve_effect(effect)
        self.reject("intent", "candidate_mismatch", effect={**effect, "candidate": OTHER},
                    operation_id="wrong", reference="old-order")
        self.mutate("intent", effect=effect, operation_id="deploy-1", reference="intent")
        self.reject("reconcile", "target_mismatch", effect=effect, result="applied", operation_id="deploy-1",
                    observed_target="local:other", observed_candidate=API, reference="different-server")
        self.observe(effect, "applied", "deploy-1")
        self.reject("evidence", "candidate_mismatch", effect=effect, status="verified", http_status=200,
                    observed_target=effect["target"], observed_candidate=OTHER, reference="wrong-release")

    def test_declined_effect_and_already_done_only_verify(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.mutate("decision", effect=effect, decision="declined", reference="no-publish")
        self.switch_owner("session-b")
        self.reject("intent", "effect_not_authorized", effect=effect, operation_id="deploy-1", reference="intent")
        self.mutate("decision", effect=effect, decision="verify", reference="user-did-it", reopen=True)
        self.reject("intent", "effect_not_authorized", effect=effect, operation_id="deploy-1", reference="intent")
        self.observe(effect, "applied", None)
        self.verify(effect)

    def test_definitive_decline_allows_local_close_with_independent_task(self):
        self.initialize(tasks=("T1", "T2"))
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.mutate("decision", effect=effect, decision="declined", reference="user-refused-release")
        self.mutate("park", task="T1", reason="declined", reference="record-open-checkbox")
        self.mutate("start", task="T2", repos=[])
        self.mutate("accept", task="T2", candidates={}, reference="independent-result")
        for stage in ("checkbox", "row", "commit"):
            self.mutate("bookkeeping", task="T2", stage=stage, reference=f"T2-{stage}")
        self.mutate("close", stage="prepare", candidates={}, reference="local-only")
        self.mutate("close", stage="review", candidates={}, reference="local-scope-review")
        result = self.mutate("close", stage="complete", candidates={}, reference="local-finish")
        self.assertIsNone(result["state"]["tasks"]["T1"]["acceptance"])
        self.assertEqual(result["state"]["tasks"]["T1"]["bookkeeping"], {})
        self.assertEqual(result["state"]["phase"], "closed")

    def test_reopen_preserves_parked_candidate_and_effect_refusal(self):
        original = self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.mutate("decision", effect=effect, decision="declined", reference="no-deployment")
        self.mutate("park", task="T1", reason="declined", reference="record-refusal")
        for stage in ("prepare", "review", "complete"):
            self.mutate("close", stage=stage, candidates={}, reference=f"local-{stage}")
        reopened = self.mutate("reopen", task="T1", reference="explicit-reopen")
        self.assertEqual(reopened["state"]["run_id"], original["run_id"])
        self.assertEqual(reopened["state"]["tasks"]["T1"]["candidates"]["api"]["sha"], API)
        self.assertIsNone(reopened["state"]["tasks"]["T1"]["parked"])
        self.assertEqual(reopened["state"]["effects"][0]["decision"], "declined")
        self.assertEqual(reopened["state"]["effects"][0]["attempts"], [])
        self.reject("intent", "effect_not_authorized", effect=effect, operation_id="not-authorized", reference="intent")

    def test_reopen_before_start_requires_actual_dispatch(self):
        self.initialize()
        self.authorize()
        self.mutate("park", task="T1", reason="declined", reference="before-dispatch")
        self.mutate("reopen", task="T1", reference="explicit-reopen")
        self.reject("accept", "unknown_task", task="T1", candidates={}, reference="not-dispatched")
        self.start()

    def test_close_cannot_hide_earlier_effect_ack_loss_or_block_independent_work(self):
        self.initialize(tasks=("T1", "T2"))
        self.authorize()
        self.start()
        self.candidate()
        self.mutate("accept", task="T1", candidates={"api": API}, reference="T1-reviewed")
        self.bookkeeping()
        self.mutate("start", task="T2", repos=[])
        self.mutate("accept", task="T2", candidates={}, reference="T2-reviewed")
        for stage in ("checkbox", "row", "commit"):
            self.mutate("bookkeeping", task="T2", stage=stage, reference=f"T2-{stage}")
        effect = {**self.effect("publish"), "task": "close"}
        requirement = {key: effect[key] for key in ("repo", "action", "target")}
        self.mutate("close", stage="prepare", candidates={"api": API}, effects=[requirement], reference="range-a")
        self.mutate("close", stage="review", candidates={"api": API}, reference="review-a")
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="push-a", reference="will-push")
        self.mutate("revise", revision="r2", scope="delivery", affected=[], reference="incidental-change")
        self.reject("close", "effect_reconciliation_required", stage="prepare", candidates={"api": API},
                    reference="local-finish")
        self.mutate("go", decision="declined", reference="withdraw-rest")
        self.reject("new_run", "run_not_reconciled", revision="r3", scope="different-task", bases={})
        stored = self.call("read")
        self.assertIn({"step": "reconcile_effect", "effect": effect, "operation_id": "push-a"}, stored["recovery"])
        self.observe(effect, "not_applied", "push-a")
        self.mutate("new_run", revision="r3", scope="different-task", bases={})
        self.assertEqual(len(self.call("read")["state"]["past_runs"]), 1)

    def test_close_cannot_hide_an_applied_effect_pending_verification(self):
        self.initialize(tasks=())
        self.authorize()
        effect = {**self.effect(), "task": "close"}
        requirement = {key: effect[key] for key in ("repo", "action", "target")}
        self.mutate("close", stage="prepare", candidates={"api": API}, effects=[requirement], reference="range-a")
        self.mutate("close", stage="review", candidates={"api": API}, reference="review-a")
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="deploy-a", reference="will-deploy")
        self.observe(effect, "applied", "deploy-a")
        self.verify(effect, "failed", 503)
        self.reject("close", "effect_reconciliation_required", stage="prepare", candidates={"api": API},
                    reference="omit-deployment")
        self.verify(effect)
        result = self.mutate("close", stage="complete", candidates={"api": API}, reference="closed-with-receipt")
        self.assertEqual(result["state"]["phase"], "closed")

    def test_revised_scope_cannot_retire_or_replace_an_unverified_effect(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="before-scope-change", reference="will-deploy")
        self.observe(effect, "applied", "before-scope-change")
        self.verify(effect, "failed", 503)
        revised = self.mutate("revise", revision="r2", scope="delivery", affected=["T1"], tasks=[],
                              reference="remove-task")
        self.assertIn({"step": "verify_effect", "effect": effect}, revised["recovery"])
        for outcome in ("replace", "retire"):
            self.reject("revalidate", "effect_reconciliation_required", task="T1", outcome=outcome,
                        candidates={"api": API}, reference="new-scope")
        self.verify(effect)
        self.reject("revalidate", "task_out_of_scope", task="T1", outcome="reuse", candidates={"api": API},
                    reference="cannot-reuse-removed-task")
        self.mutate("revalidate", task="T1", outcome="retire", candidates={"api": API}, reference="verified-old-effect")
        self.assertEqual(self.call("read")["state"]["effects"][0]["receipt"]["operation_id"], "before-scope-change")

    def test_candidate_with_unverified_effect_cannot_be_replaced_or_accepted(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="before-candidate-change", reference="will-deploy")
        self.observe(effect, "applied", "before-candidate-change")
        self.verify(effect, "failed", 503)
        self.reject("candidate", "effect_reconciliation_required", task="T1", repo="api", sha=OTHER,
                    supersedes=API, reference="replacement")
        self.reject("accept", "verification_required", task="T1", candidates={"api": API}, reference="review")
        self.assertIn({"step": "verify_effect", "effect": effect}, self.call("read")["recovery"])

    def test_revision_of_same_effect_identity_keeps_explicit_refusal(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.mutate("decision", effect=effect, decision="declined", reference="no-deployment")
        self.mutate("revise", revision="r2", scope="delivery", affected=["T1"], reference="change-test")
        self.authorize()
        self.mutate("revalidate", task="T1", outcome="reuse", candidates={"api": API}, reference="same-candidate")
        self.reject("decision", "reopen_required", effect=effect, decision="authorized", reference="no-reopening")
        self.mutate("decision", effect=effect, decision="authorized", reopen=True, reference="explicit-reopening")

    def test_acceptance_waits_for_previous_bookkeeping_but_preparation_does_not(self):
        self.initialize(tasks=("T1", "T2"))
        self.authorize()
        self.mutate("start", task="T1", repos=[])
        self.mutate("accept", task="T1", candidates={}, reference="T1-reviewed")
        self.mutate("start", task="T2", repos=[])
        self.reject("accept", "bookkeeping_pending", task="T2", candidates={}, reference="T2-reviewed")
        self.bookkeeping()
        self.mutate("accept", task="T2", candidates={}, reference="T2-reviewed")

    def test_unresolved_task_effect_allows_independent_progress(self):
        self.initialize(tasks=("T1", "T2"))
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="interrupted", reference="will-deploy")
        self.reject("park", "effect_reconciliation_required", task="T1", reason="declined", reference="declined")
        self.mutate("start", task="T2", repos=[])
        self.mutate("accept", task="T2", candidates={}, reference="independent-result")
        self.assertIsNotNone(self.call("read")["state"]["tasks"]["T2"]["acceptance"])

    def test_accepted_evidence_is_frozen_until_revalidation(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="deploy-1", reference="will-deploy")
        self.observe(effect, "applied", "deploy-1")
        self.verify(effect)
        self.mutate("accept", task="T1", candidates={"api": API}, reference="review")
        self.reject("evidence", "acceptance_locked", effect=effect, status="failed", http_status=503,
                    observed_target=effect["target"], observed_candidate=API, reference="post-acceptance-failure")

    def test_retry_requires_authoritative_absence_and_fresh_operation(self):
        self.initialize()
        self.authorize()
        effect = self.effect()
        self.start(effect)
        self.candidate()
        self.approve_effect(effect)
        self.mutate("intent", effect=effect, operation_id="old", reference="intent")
        self.reject("reconcile", "absence_unconfirmed", effect=effect, result="not_applied", operation_id="old",
                    observed_target=effect["target"], observed_candidate=API, reference="transient-missing")
        self.observe(effect, "not_applied", "old")
        self.reject("intent", "duplicate_operation", effect=effect, operation_id="old", reference="retry")
        self.mutate("intent", effect=effect, operation_id="new", reference="retry")

    def test_close_without_open_boxes(self):
        initial = self.initialize()
        self.authorize()
        self.start()
        self.candidate()
        self.mutate("accept", task="T1", candidates={"api": API}, reference="independent-review")
        self.mutate("bookkeeping", task="T1", stage="checkbox", reference="read-checked-box")
        self.switch_owner("session-b")
        self.reject("bookkeeping", "bookkeeping_order", task="T1", stage="commit", reference="skipping-row")
        self.mutate("bookkeeping", task="T1", stage="row", reference="read-last-row")
        self.switch_owner("session-c")
        self.mutate("bookkeeping", task="T1", stage="commit", reference="read-log-commit")
        pending = self.call("discover")["states"]
        self.assertEqual([(state["run_id"], state["phase"]) for state in pending],
                         [(initial["run_id"], "close_pending")])
        self.mutate("close", stage="prepare", candidates={"api": API}, reference="captured-range")
        self.reject("close", "candidate_mismatch", stage="review", candidates={"api": OTHER}, reference="old-review")
        self.mutate("close", stage="review", candidates={"api": API}, reference="reviewed-outgoing-range")
        self.mutate("close", stage="complete", candidates={"api": API}, reference="local-complete")
        self.assertEqual(self.call("discover")["states"], [])

    def test_multi_repo_cut_keeps_first_candidate_and_publication(self):
        original = self.initialize(repos=("api", "client"))
        self.authorize()
        for repo in ("api", "client"):
            self.mutate("branch", repo=repo, branch="work", stage="intent", reference="branch-intent")
            self.switch_owner(f"resume-{repo}")
            self.mutate("branch", repo=repo, branch="work", stage="observed", reference="branch-readback")
        effects = self.effect("publish"), self.effect("publish", "client", CLIENT)
        self.start(*effects, repos=("api", "client"))
        self.candidate()
        self.switch_owner("after-api-commit")
        read = self.call("read")
        self.assertEqual(read["state"]["bases"], original["bases"])
        self.assertIn({"step": "observe_task", "task": "T1", "repo": "client"}, read["recovery"])
        self.assertNotIn({"step": "observe_task", "task": "T1", "repo": "api"}, read["recovery"])
        self.candidate("client", CLIENT)
        for effect in effects:
            self.approve_effect(effect)
            operation = f"push-{effect['repo']}"
            self.mutate("intent", effect=effect, operation_id=operation, reference="will-push")
            self.switch_owner(f"after-{operation}")
            self.observe(effect, "applied", operation)
            self.verify(effect, http_status=None)
            if effect["repo"] == "api":
                self.reject("accept", "verification_required", task="T1", candidates={"api": API, "client": CLIENT},
                            reference="both-repos-needed")
        self.mutate("accept", task="T1", candidates={"api": API, "client": CLIENT}, reference="both-reviewed")
        self.bookkeeping()

    def test_candidate_change_keeps_other_repos_effect_decision(self):
        self.initialize(repos=("api", "client"))
        self.authorize()
        api, client = self.effect("publish"), self.effect("publish", "client", CLIENT)
        self.start(api, client, repos=("api", "client"))
        self.candidate()
        self.candidate("client", CLIENT)
        self.approve_effect(api)
        self.approve_effect(client)
        self.mutate("candidate", task="T1", repo="api", sha=OTHER, supersedes=API, reference="new-api-candidate")
        self.reject("intent", "effect_not_authorized", effect=self.effect("publish", candidate=OTHER),
                    operation_id="api-new", reference="needs-new-order")
        self.mutate("intent", effect=client, operation_id="client", reference="unchanged-client-order")

    def test_branch_record_binds_worktree(self):
        self.initialize()
        self.authorize()
        dedicated = str(self.root / "worktrees" / "api")
        self.mutate("branch", repo="api", branch="work", worktree=dedicated, stage="intent", reference="will-create")
        self.mutate("go", decision="declined", reference="withdraw-scope")
        self.reject("branch", "branch_mismatch", repo="api", branch="work", worktree=str(self.root),
                    stage="observed", reference="different-worktree")
        self.mutate("branch", repo="api", branch="work", worktree=dedicated, stage="observed", reference="readback")
        self.assertEqual(self.call("read")["state"]["branches"]["api"]["worktree"], dedicated)

    def test_close_waits_for_outstanding_branch_intent(self):
        self.initialize(tasks=())
        self.authorize()
        self.mutate("branch", repo="api", branch="work", stage="intent", reference="will-create")
        self.reject("close", "branch_unreconciled", stage="prepare", candidates={}, reference="local-finish")
        self.mutate("branch", repo="api", branch="work", stage="observed", reference="readback")
        self.mutate("close", stage="prepare", candidates={}, reference="local-finish")

    def test_revision_preserves_unchanged_tasks_and_evidence(self):
        self.initialize(tasks=("T1", "T2"))
        self.authorize()
        self.start()
        self.candidate()
        self.mutate("accept", task="T1", candidates={"api": API}, reference="prior-review")
        self.bookkeeping()
        self.mutate("revise", revision="r2", scope="delivery", affected=["T2"], reference="changed-T2")
        self.assertEqual(self.call("read")["state"]["tasks"]["T1"]["acceptance"]["reference"], "prior-review")
        self.reject("start", "go_required", task="T2", repos=["api"])
        self.authorize()
        self.mutate("start", task="T2", repos=["api"])
        self.mutate("revise", revision="r3", scope="delivery", affected=["T1", "T2"], reference="changed-T1-and-T2")
        self.authorize()
        self.reject("start", "task_exists", task="T1", repos=["api"])
        self.reject("accept", "revalidation_required", task="T1", candidates={"api": API}, reference="review")
        self.mutate("revalidate", task="T1", outcome="reuse", candidates={"api": API}, reference="reachability-and-contract")
        self.mutate("accept", task="T1", candidates={"api": API}, reference="revised-review")

    def test_state_identity_privacy_and_bad_generations(self):
        original = self.initialize()
        self.assertEqual(self.call("release", owner=self.owner, version=True),
                         {"ok": False, "error": "invalid_request"})
        other = self.temp / "other-project"
        other.mkdir()
        self.assertEqual(self.call("read", root=str(other)), {"ok": True, "state": None, "recovery": []})
        result = self.call("read", plan="docs/../docs/plan.md")
        self.assertEqual(result["state"]["run_id"], original["run_id"])
        self.assertEqual(self.call("read", plan="../plan.md"), {"ok": False, "error": "invalid_request"})
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(self.state_dir.stat().st_mode), 0o700)
            for path in self.state_dir.iterdir():
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        result = self.call("go", owner=self.owner, version=self.version, decision="authorized",
                           reference="safe-reference", token="should-stay-out")
        self.assertEqual(result, {"ok": False, "error": "invalid_request"})
        record = next(self.state_dir.glob("*.json"))
        self.assertNotIn("should-stay-out", record.read_text())
        self.assertNotIn("should-stay-out", json.dumps(result))

    @unittest.skipUnless(os.name == "posix", "POSIX symlink permission control")
    def test_symlink_record_is_rejected(self):
        self.initialize()
        record = next(self.state_dir.glob("*.json"))
        original_bytes = record.read_bytes()
        record.unlink()
        outside = self.temp / "outside"
        outside.write_bytes(original_bytes)
        os.chmod(outside, 0o600)
        record.symlink_to(outside)
        self.assertEqual(self.call("read"), {"ok": False, "error": "storage_error"})
        self.assertEqual(outside.read_bytes(), original_bytes)

    def test_corrupt_state_is_preserved(self):
        self.initialize()
        record = next(self.state_dir.glob("*.json"))
        record.write_text("not JSON")
        self.assertEqual(self.call("read"), {"ok": False, "error": "corrupt_state"})
        self.assertEqual(self.call("claim", owner=self.owner, version=self.version),
                         {"ok": False, "error": "corrupt_state"})
        self.assertEqual(record.read_text(), "not JSON")
        record.write_text("null")
        self.assertEqual(self.call("read"), {"ok": False, "error": "corrupt_state"})
        self.assertEqual(record.read_text(), "null")

    @unittest.skipUnless(os.name == "posix", "POSIX file and directory fsync injection")
    def test_interrupted_atomic_write_requires_read_before_retry(self):
        self.initialize()
        record = next(self.state_dir.glob("*.json"))
        before = record.read_bytes()
        with patch("fiwb_core.journal_store.os.replace", side_effect=OSError("before replacement")):
            result = self.call("go", owner=self.owner, version=self.version, decision="authorized", reference="go")
        self.assertEqual(result, {"ok": False, "error": "storage_error"})
        self.assertEqual(record.read_bytes(), before)
        self.assertEqual(list(self.state_dir.glob("*.tmp")), [])
        original_fsync = os.fsync

        def cut_after_replacement(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("after replacement")
            return original_fsync(fd)

        with patch("fiwb_core.journal_store.os.fsync", side_effect=cut_after_replacement):
            result = self.call("go", owner=self.owner, version=self.version, decision="authorized", reference="go")
        self.assertEqual(result, {"ok": False, "error": "storage_error"})
        stored = self.call("read")["state"]
        self.assertEqual((stored["approval"], stored["version"]), ("authorized", self.version + 1))
        result = self.call("go", owner=self.owner, version=self.version, decision="authorized", reference="go")
        self.assertEqual(result, {"ok": False, "error": "version_conflict"})


if __name__ == "__main__":
    unittest.main()
