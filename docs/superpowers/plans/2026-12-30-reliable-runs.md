# Reliable FIWB Runs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use $sp-subagent-driven-development (recommended) or $sp-executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver the 20 improvements from the FIWB audit with recoverable progress, evidence-based acceptance, safe local fixtures and coherent host adaptation.

**Architecture:** The model understands the user's goals and classifies actions. Local Python helpers derive decisions, preserve run identity and reconcile results. FIWB coordinates acceptance, Git and human questions. The one-way codex-env generator preserves the same contract.

**Tech Stack:** Markdown, Python 3.10+ standard library, Bash, Git, PowerShell 7, existing Node fixture. No external service for deterministic validation.

**Spec:** [Reliable FIWB runs](../specs/2026-12-30-reliable-runs-design.md)

## Global Constraints

- The user-level syntax stays unchanged. No automatic production or publication operations. Test any effect with a fake target.
- Keep the controller as single writer. Explicitly delegated work has exclusive file ownership. Never overwrite pre-existing edits.
- Use the installed host's policies for reviewers, backups, effort, model availability and measured context.
- The source is the Claude skill repository. The external paths starting with `codex-env/` refer to the environment repository. Regenerate via its sync. No hand edits to installed Codex skills.
- Pre-existing history is evidence, not a passing test of this revision. Use private scratch directories and local Git with synthetic identity and no live remotes. Preserve the original failing signal before each fix.
- Each unit needs an independently reviewed, scoped diff. Keep local changes uncommitted where a shared index or other work makes isolation uncertain. No push.

## Review Focus

- A plan kept just before GO, or changed after a partial run, needs scoped consent and revalidation of affected descendants.
- A nonmember downstream of a cycle cannot be selected even if it appears first in the document.
- Two owners cannot both advance the same revision after a crash or a lease change.
- A missing remote receipt or a 200 from the previous candidate never licenses a new effect or confirms the expected release.
- An installer or runtime with extra local configuration must preserve it and select valid roles and paths without inventing a capability.

---

### Task 1: Normalize the actual input and compute the ready frontier [asap] [sev:high]

**Files:** Create `scripts/fiwb_core/sources.py`, `scripts/fiwb_core/planner.py`, `testing/test_sources.py`, `testing/test_planner.py`.

**Interfaces:** Consume UTF-8 Markdown or explicit task objects. Produce `scan(text: str) -> dict` with `revision`, `tasks`, `issues`, and `schedule(tasks: list[dict]) -> dict` with `ready` (ordered IDs), `blocked` (ID to reason), `tiers`, and `issues`. Tasks carry `id`, `deps`, `unblocks`, `urgent`, `sev` and `state`. Plan index comes from list order. Preserve title and source locations. State strings use the existing log vocabulary.

- [x] **Step 1:** Add cases `test_fixture_has_seven_tasks`, `test_fenced_plan_has_no_open_tasks`, `test_legacy_reconciliation`, `test_all_four_node_graphs`, and `test_transitive_release`. Assert seven IDs, 12 child steps, zero actionable examples, 543 DAGs, no unresolved dispatch, and independent release.
- [x] **Step 2:** Run `python3 -B -m unittest discover -s testing -p 'test_planner.py'` and the equivalent for sources. Record the missing behavior.
- [x] **Step 3:** Implement task extraction, stable revision, duplicate/missing ID diagnostics, direct and indirect blocking, distinct urgent descendants and ordered ready IDs. Preserve the original fixture order T1,T2,T4,T3,T5 with the explicit inferences in the test.
- [x] **Step 4:** Repeat both commands. Require successful cases, including the T1 outside T2↔T3 counterexample, the parked diamond and a task with its own stop.
- [x] **Step 5:** Review and isolate the task diff, including evidence for R15–R21 and R29–R32.

### Task 2: Make recovery and acceptance durable [asap] [sev:high]

**Files:** Create `scripts/fiwb_core/journal.py`, optional focused persistence module in that directory, and `testing/test_journal.py`.

**Interfaces:** Produce `journal(request: dict) -> dict` accepting JSON objects. Include an explicit operation, project root and logical plan ID. Provide read/discovery, initialization with pending GO and per-repository base data, owner claim/release, revision-checked mutations, decision, intent, reconciliation, evidence, acceptance and close states. Use a private user state directory with an isolated test override. Never perform deployment, Git writes or network I/O in the journal.

- [x] **Step 1:** Write `test_before_go`, `test_stale_writer`, `test_ack_lost`, `test_wrong_candidate`, `test_close_without_open_boxes`, and multi-repo interruption cases. Assert refusal survives a restart, only one writer succeeds, uncertain effects cannot replay and the successful receipt is tied to the exact target.
- [x] **Step 2:** Run `python3 -B -m unittest discover -s testing -p 'test_journal.py'` before implementing and record the failing cases.
- [x] **Step 3:** Implement atomic local records, stable owner-independent identity, run generation and scoped decisions. Maintain separate acceptance, bookkeeping and close progress. Reject stale or incoherent transitions. Preserve unknown results and prior evidence.
- [x] **Step 4:** Re-run through two resumptions and competing processes using separate temporary state roots. Check non-disclosure and access permissions on supported platforms.
- [x] **Step 5:** Review the isolated diff and recovery transcripts against R03, R09–R12 and R22–R28.

### Task 3: Preserve the dual runtime through codex-env [asap] [sev:high]

**Files:** Modify `codex-env/scripts/translate.py` and `codex-env/scripts/sync-codex-env.sh`. Add `codex-env/tests/contract/c46_fiwb_translation.sh` or the next free number.

**Interfaces:** Consume the existing markers `fiwb-runtime-contract:start/end` for the own FIWB skill and the names of installed Superpowers siblings. Preserve the JSON and adapter prose. Generate Codex skill names and the correct relative links inside the staged output, including auxiliary files.

- [x] **Step 1:** Create an isolated dual fixture and assert that both tool names, all Claude aliases, question syntax and model roles survive. Verify `sp-` destinations and an unaffected ordinary skill in the same run.
- [x] **Step 2:** Run the new contract test under a synthetic HOME. Record the failing translation.
- [x] **Step 3:** Adjust the translator and staging call only. Preserve unrelated organizer adaptation, code examples and plain relative paths. Keep conversion idempotent.
- [x] **Step 4:** Run the new test and applicable neighboring translation/installation contracts under their isolated test roots. Require matching second-run hashes.
- [x] **Step 5:** Compare the diff to the saved pre-edit working files and review R36–R38. Reserve live synchronization for the integration gate.

### Task 4: Isolate the Bash harness and its evidence [asap] [sev:high]

**Files:** Modify `testing/make-fixture.sh`, `testing/run-arm.sh`, `testing/run-triggers.sh`. Add focused test fixtures, held-out prompts and `testing/test_fixture.py`. Preserve old raw evidence.

**Interfaces:** The fixture creator allocates a fresh private directory under a test-owned parent, keeps both the synthetic repository and any bare test remote there, and exposes the location unambiguously. Each run owns all expanded scenarios and outputs. Use a fake deployment counter and an independently observed version and status.

- [x] **Step 1:** Add `test_existing_target_and_neighbor_survive`, `test_concurrent_runs`, `test_200_matches_version`, `test_missing_receipt`, and `test_child_failure_propagates`. Protect markers under an isolated temporary root. Never run the old generator against an existing destination.
- [x] **Step 2:** Capture the failing behavior with a non-destructive test double or an absent fresh temporary path.
- [x] **Step 3:** Remove arbitrary deletion and shared fixture writes. Collect child exit statuses, unique paths and per-run metadata. Add explicit refusal, unavailable check, 503, wrong version, real-action versus file-edit and literal-mention controls.
- [x] **Step 4:** Run `python3 -B -m unittest discover -s testing -p 'test_fixture.py'` and shell syntax checks. Use only dummy model commands in deterministic tests.
- [x] **Step 5:** Review the test boundary and compare R01, R09–R14 and R64–R66 with the evidence.

### Task 5: Repair contract and behavior evaluators [sev:high]

**Files:** Modify `testing/codex/contract-tests.ps1`, `testing/codex/run-probes.ps1` and `testing/codex/README.md`. Extract coherent PowerShell functions as needed. Leave historic results intact.

**Interfaces:** Consume the skill's marked JSON schema 2. Codex role values are objects with `family` and `minimum` (version strings). Other mandatory tool and fallback names stay stable. The portable test has no implicit dependency on the operator's Windows home. Generated and direct installs are separate profiles.

- [x] **Step 1:** Add negative controls for role swaps, inadequate model versions, missing base, false SHA, wrong question, duplicate or out-of-order review, missing reviewer, missing trigger and substituted trigger. Accept a measured 8/8 and distinguish a specifically intercepted slash.
- [x] **Step 2:** Run the local evaluator before changes or demonstrate the incompatible fixture comparisons when PowerShell is not installed.
- [x] **Step 3:** Fix the contract, positive and negative fixtures, and scorer. Separate absent-reviewer expectations from integration with actual review. Do not supply the expected hard-stop decisions to the agent being measured.
- [x] **Step 4:** Run the portable contract and offline self-test with PowerShell 7 where available. Keep optional external model probes opt-in and report any unobservable result.
- [x] **Step 5:** Review R39–R44 and R57–R63 and preserve all unaffected assertions.

### Task 6: Connect the host, acceptance rules and operating instructions [depends: T1, T2] [sev:high]

**Files:** Update `SKILL.md`, `README.md`, `testing/README.md` and `.gitignore`. Create `scripts/fiwb.py`, `scripts/fiwb_core/runtime.py`, `testing/test_runtime.py` and focused reference documentation.

**Interfaces:** `python3 -I -B scripts/fiwb.py OP` reads one JSON object on stdin and writes a JSON result. Support scan, schedule, journal, model selection, mode and close decisions. A diagnostic is never permission to execute a side effect.

- [x] **Step 1:** Pin model floors, numeric selection, missing reviewer, Workflow fallback, blocked output on known/unknown deploy without authority, absent permission, different outgoing range, unreviewed SHA and failed verdict in tests.
- [x] **Step 2:** Run `python3 -B -m unittest discover -s testing -p 'test_runtime.py'` to observe the missing decisions.
- [x] **Step 3:** Implement the small JSON dispatcher and policy decisions. Write the short dual skill, exact host boundaries, stop reasons, recovery sequence and minimal examples. Honor the handoff helper's ownership.
- [x] **Step 4:** Exercise the actual entrypoint with isolated state and Git histories. Check role, mode, close, organizer, failure accounting and no-output-without-order cases R01–R12, R33–R35, R39–R56.
- [x] **Step 5:** Independently review runtime, references and executable examples against the accepted scope.

### Task 7: Verify and regenerate the local installation [depends: T3, T4, T5, T6] [sev:high]

**Files:** Add a dated verification record under `testing/`. Update this plan with verified outcomes. Regenerate the managed Codex installation using codex-env, never edit its output manually.

**Interfaces:** Previous task outputs, private backup of prior environment and clean temporary roots. Preserve pre-existing changes in both repositories.

- [x] **Step 1:** Run `python3 -B -m unittest discover -s testing -p 'test_*.py'`, the isolated translation test, shell syntax, available PowerShell checks and `git diff --check` for each touched source.
- [x] **Step 2:** Review the whole final diff with a fresh independent reviewer. Fix verified faults and repeat the relevant checks after any resulting edit.
- [x] **Step 3:** Exercise the generated package in a temporary HOME, compare the prior deployment to the source and install only scoped generator changes. Verify actual installed outputs and consistency across a second generation.
- [x] **Step 4:** Document what actually ran, measured limits and any unavailable optional provider evidence. No external publication.

## Delivery evidence

See [the recorded checks](../../../testing/verification-2026-12-30.md) and [regression map](../../../testing/regression-map.md).
The implementation split the Git gate and the controller's recovery view into focused modules alongside runtime routing.
The owner selected local Codex workers for this implementation as a scoped exception to UDS. No publication was ordered.
All changes were kept in the local worktrees. This plan records that delivery, without claiming an FIWB production run.
