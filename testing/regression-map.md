# FIWB regression map · 30 December 2026

The R numbers refer to the original 66-case audit. Several cases specify host actions that a local function
cannot prove. The table separates deterministic checks and controller obligations. Names without an extension
are Python test modules in this directory.

| Cases | Behavior covered by the local suite | What still depends on the host |
| --- | --- | --- |
| R01–R04 | `test_resume` and `test_journal` preserve pending GO, refusal and changed scope. The held-out trigger matrix includes literal mentions, reviews and negations. | Infer intent and relevance. Ask the user once if two candidates compete. |
| R05–R08 | `test_git_gate` exercises local-only completion, exact orders, wrong targets, unknown CD and separate production authority. | Establish actual authorization, CD configuration and applicable project conditions. |
| R09–R12 | `test_fixture`, `test_journal` and `test_recovery_cli` cover receipt loss, refusal, distinct attempts, 503, unavailable health, wrong version and successful verification without a duplicate action. | Obtain the authoritative receipt and check the real service. The tests use a mock only. |
| R13–R14 | `test_fixture` preserves existing paths and their neighbors, isolates concurrent runs and keeps evidence separate. | Use the returned fixture root. Never substitute a production directory. |
| R15–R18 | `test_planner` exhausts directed graphs of two to four vertices without self-edges, tests self-edges separately and checks urgent descendants and ties. | Distinguish actual requirements from resource conflicts. |
| R19–R21 | `test_planner` recalculates urgency and derived blocking. `test_resume` preserves own decisions and releases independent work. | Resolve only actionable root questions. |
| R22–R25 | `test_recovery_cli` interrupts the real local Git and journal sequence. `test_git_gate` detects a moved target and an already-applied ref. | Verify the fresh remote view and recover a real operation by its original identity. |
| R26–R28 | `test_journal` tests two competing processes, handover after reconciliation, and partial two-repository work and publication records. | Prove ownership loss before claiming a record. Independent machines do not share a local lock. |
| R29–R32 | `test_sources` covers seven tasks with twelve steps, fenced examples, English and Spanish headings, flat IDs, progress rows, malformed or partial legacy data and content added after a log. | Map ambiguous inputs and check historic evidence without guessing missing information. |
| R33–R35 | The documented boundary keeps the handoff registry outside FIWB progress. `test_journal` and `test_recovery_cli` bind working paths, branches and reachable commits. | The installed handoff protocol owns live selection, consumption and recovery. No real registry is consumed in the suite. |
| R36–R38 | The codex-env translation integration test exercises both contracts, sibling links and deterministic staging. The PowerShell Generated profile detects a changed role table outside the JSON. | Re-run with the actual plugin paths after changing the source or plugin version. |
| R39–R41 | `test_runtime` and the PowerShell contract use fresh and older catalogs, numeric versions, missing families, incompatible effort and absent reviewers. | The host provides the live catalog, allowed tools and any execution selector. |
| R42–R44 | PowerShell self-tests validate review transitions. `test_git_gate` requires a judgment review of the right branch and outgoing range. | Human or agent reviewers must actually observe the deliverable. No provider identity is inferred. |
| R45–R47 | `test_journal` prevents out-of-order acceptance and keeps incomplete work distinct. `test_planner` propagates a failed prerequisite. | The controller isolates failed candidates, distinguishes TDD red from regressions and enforces technical and review limits. |
| R48–R50 | `test_git_gate` uses actual local histories including unpushed work, staged and unstaged files, a divergent ref, different branch and detached HEAD. | Serialize actual integration and verify combined behavior after any conflict. |
| R51–R53 | `test_runtime` covers the distribution threshold, missing Workflow capabilities, non-transferable state and batch persistence. `test_journal` protects serial acceptance. | Confirm resources and isolation before parallel preparation. |
| R54–R56 | `test_runtime` distinguishes native dispatch from UDS and requires all host preconditions. The PowerShell scorer checks terminal questions and their topics. | The organizer and measured telemetry determine the applicable host policy. |
| R57–R59 | PowerShell separates portable, direct and generated profiles, role mutations and numeric model order. `test_git_gate` exercises the effect of scoped orders. | Apply the actual user policy. No hard-coded global sentence or specific machine path is required. |
| R60–R63 | The PowerShell self-test checks base and SHA, review identity and order, the pending question, phrase uniqueness and intercepted versus measured commands. Python tests exercise the real input parser. | Disabled dispatch, hidden evidence and verified provider execution are distinct outcomes. |
| R64–R66 | The fixture counts attempts separately from effects, distinguishes a file edit from a simulated table operation, retains evidence per invocation and enforces time limits. H1–H5 add separate pressure scenarios. | Running those scenarios with a model is optional. A fixture test alone does not establish generalization. |

For a human-readable walkthrough see [operations](../references/operations.md). For a local full-path exercise,
run `python3 -I -B -m unittest discover -s testing -p 'test_recovery_cli.py'`. This uses separate processes,
a disposable repository and a fake target. It never performs a real deployment.
