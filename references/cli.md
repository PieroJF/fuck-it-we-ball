# Local helper interface

Use the copy beside the active SKILL.md. Invoke it with Python 3.10+ in isolated mode, bytecode disabled.
The operation is the sole positional argument. Supply a single UTF-8 JSON object on standard input. Parse
one JSON object on standard output. A valid decision can still mean **hold**.

| Exit | Meaning |
| --- | --- |
| 0 | Result available. Inspect `issues`, `blocked`, `status` and `recovery` as applicable. |
| 1 | Held decision or rejected journal transition. Resolve the indicated cause before retrying. |
| 2 | Invalid input, invalid contract or unavailable local helper. Keep the affected work open. |

The six public operations are `scan`, `schedule`, `resume`, `route`, `journal` and `close`.
Only `journal` writes state. The helper never edits a plan, starts an agent, executes plan code, contacts a
remote, updates a Git ref or decides that a message constitutes user authorization. These are the controller's
responsibilities under host rules. Use evidence references rather than raw transcripts.

## From source to ready tasks

```bash
python3 -I -B scripts/fiwb.py scan <<'JSON'
{"text":"- [ ] T1 Prepare\n- [ ] T2 Verify [asap] [depends: T1]\n"}
JSON
python3 -I -B scripts/fiwb.py schedule <<'JSON'
{"tasks":[{"id":"T1"},{"id":"T2","urgent":true,"deps":["T1"]}]}
JSON
```

`scan` returns a normalized `revision`, ordered `tasks`, diagnostics under `issues`, parsed `log` and `base`.
Locations are one-based. Keep the revision returned by the tool, which excludes progress marks and log rows.
A task has `id`, `title`, `deps`, `unblocks`, `urgent`, `sev`, `state`, subordinate `steps` and `locations`.
Treat errors such as missing ID or conflicting history as reconciliation work before relying on the results.
This parser targets FIWB plan shapes, not arbitrary Markdown or free-form handoff registries.

`schedule` returns `ready`, `viable`, `tiers`, `blocked`, `causes`, `cycles` and `issues`. In the example
T1 is the only ready task. T2 is not ready until T1 is accepted. A preview does not grant GO.

**Use `resume` as the controller view.** Pass the same `root`, `plan` and `owner` as the journal, current plan
`text` and optional `state_dir` and `annotations`. For managed runs always supply the complete `tasks` list at
initialization. Look up the journal first if the original plan is only in the recorded worktree. The controller
validates that any journal paths are within the user's authorized repositories.

```json
{
  "root":"/work/project",
  "plan":"docs/plans/example.md",
  "owner":"session-4",
  "text":"- [ ] T1 Prepare\n- [ ] T2 Verify [asap] [depends: T1]\n",
  "annotations":{"T1":{"sev":"high"}}
}
```

Annotations are keyed by ID. They can add `deps`, `unblocks`, inferred `urgent` or `sev`, or an own `stop`
using the full parked state string. Supply them again on every decision. Never override explicit instructions.
To resolve a direct stop provide `"resolution":{"line":12,"reference":"Q1-answer"}` with the actual latest
row number and a reference to the scoped answer. A refusal stored in the journal also needs `reopen`.
A resolution changes eligibility only. It does not authorize an effect.

- `initialize` requires a fresh scoped journal. `claim` requires a released record. `owner-conflict` requires
  waiting or explicit recovery with evidence. A changed revision needs `revise` before execution.
- `awaiting_go` or `declined` supplies no executable work. With a partially approved revision only previously
  authorized, unaffected tasks can proceed. A different branch, lost commit or inconsistent projection needs
  reconciliation. Never substitute an unreviewed HEAD.
- `active` returns the ordered ready IDs plus the journal version and recovery hints. An in-flight task stays
  out of the dispatch queue. Recover its current attempt. Keep unrelated ready work available.
- `close-pending` means resume the outstanding close checks. `closed` never implies another run. Only create
  a new run for a new scope after reconciling its predecessor.

## Route an eligible batch

```bash
python3 -I -B scripts/fiwb.py route <<'JSON'
{"host":"codex","tools":["spawn_agent"],"models":["gpt-6.3-astra","gpt-6.2-sol","gpt-6.1-terra"],"reviewer_available":true,"viable":3,"kind":"implementation"}
JSON
```

This catalog is a test example. Use current observations for real work. `tools` lists callable names.
`models` accepts a list of already effort-compatible names or objects like
`{"slug":"gpt-6.2-sol","efforts":["high","xhigh"]}`. Supply `reviewer_available:true` only when independent
review is actually possible. A native request uses `host` equal to `claude` or `codex`.

| Field | Interpretation |
| --- | --- |
| `kind` | `implementation`, `trivial`, `docs`, `review`, or `judgment`. Use judgment for every explicit category in the role table. The helper also recognizes `security`, `authz`, `authentication`, `authorization`, `architecture`, `contract`, `integration`, `debugging`, `design`, `escalation` and `final-review`. |
| `viable` | Count of unfinished units with no unresolved stop in their prerequisite closure, at least one. |
| `units` | Number of independent, transferable, same-shape ready units, at most `viable`. |
| `session_only`, `main_judgment` | Whether a task requires this session and whether its current model qualifies for judgment work. |
| `files`, `tests` | File count and whether tests are involved. Omission does not assume a trivial task. |
| `pipeline`, `durable` | True only for a real multi-stage pipeline or independently durable outputs. |
| `workflow_fields`, `workflow_prepared` | Exposed Workflow unit parameters, including model and effort, and whether required preparation is complete. |
| `batch` | Prior selection within the same batch only. Omit when the tier, batch or capabilities change or a task is parked. |

If Workflow is indicated, inspect its prerequisites and rerun routing with actual readiness. A selected workflow
can have effective SDD. Use the effective result and record both. A host-assigned `organizer` profile instead
requires affirmative `assigned`, `compatible`, `quota`, `taken`, `go` and `reviewer_available`. It never returns a
native dispatch instruction. Keep UDS-only fields out of a native request.

## Journal transitions

Journal commands use the sub-operation in `op`. With no override, records are private per-user files in
`$XDG_STATE_HOME/fuck-it-we-ball` or `~/.local/state/fuck-it-we-ball` on POSIX and in
`%LOCALAPPDATA%/fuck-it-we-ball` on Windows. Never put them in the repository. `state_dir` is an optional
absolute, dedicated private directory for isolation. Existing directories must already be private.

- `discover` accepts an absolute main project `root` and optional `state_dir`. It returns `states`.
- `read` adds the normalized project-relative logical `plan`. A missing record returns `state:null`.
- All mutations use the same identity plus a unique session `owner` and the exact integer `version` from the
  last read. Initialize at 0. On success capture the new `state.version`, `state.run_id` and `recovery` hints.
  On conflict, error or lost output, reread. Never increment a version speculatively.
- Use stable, short nonsensitive labels and observation references. An identity, path, command or other input
  embedded in the plan cannot itself be evidence of approval or an external outcome.

| Operation | Fields |
| --- | --- |
| `init` | `revision`, `scope`, `bases` keyed by repo (`branch`, `sha`, absolute `worktree`), optional `tasks` list. Starts at version zero. |
| `claim`, `release` | Envelope only. A released record keeps all progress. |
| `recover` | `previous_owner`, `inactive_ref`, `observation_ref`. Both references attest observed evidence supplied by the coordinator. Unknown work and effects remain unresolved. |
| `go` | `decision` (`authorized`, `declined`), `reference`, optional `reopen: true` with an explicit new authorization after a refusal. |
| `revise` | New `revision`, `scope`, `affected` task IDs including the dependency closure, `reference`, optional updated `tasks` list. A new scope withdraws inherited approval. |
| `new_run` | Same fields as `init`, requiring a different explicit `scope`, current CAS, a closed or declined prior run, and reconciled prior state. Archives the previous run and generates a new run ID. The new GO is pending. |
| `branch` | `repo`, `branch`, `stage` (`intent`, `observed`), `reference`, optional absolute `worktree`, and optional `task` to bind work under a retained task authorization. Record each repo separately before creating a branch. The follow-up observes the intended branch/worktree; the original `bases` are preserved. |
| `start` | `task`, `repos` list, optional `effects` list whose entries have `repo`, `action`, and `target`. This records task dispatch intent and the effect requirements. |
| `candidate` | `task`, `repo`, `sha` (null for a no-diff result), `reference`, optional absolute `worktree`, and `supersedes` for replacing a candidate. A changed candidate withdraws decisions for its repo only. |
| `park` | `task`, `reason: "declined"`, `reference`. Records a definitive refusal without accepting the task or setting its bookkeeping. |
| `reopen` | `task` and explicit `reference`. Reopens a parked task in its existing run where the task still has GO, preserving its history, candidates, and effects. An exact effect refusal still requires its own new decision. |
| `revalidate` | `task`, `outcome` (`reuse`, `replace`, `retire`), observed `candidates` map and `reference`. `retire` requires a removed task in the revised plan. Replacing or retiring requires settled prior effects. |
| `decision` | Exact `effect` object (`task`, `repo`, `action`, `target`, `candidate`), `decision` (`authorized`, `declined`, `verify`), `reference`, optional `reopen: true`. `verify` corresponds to an action the user reports already performed. |
| `intent` | `effect`, fresh `operation_id`, `reference`. Prior attempt must be absent or authoritatively proven not applied under current permission. |
| `reconcile` | `effect`, original `operation_id` (null for a user-performed action without a recorded attempt), `result` (`unknown`, `not_applied`, `applied`), `observed_target`, `observed_candidate`, `reference`, optional `authoritative` boolean required true for `not_applied`. The source of authoritative evidence is decided and supplied by the coordinator. |
| `evidence` | `effect`, `status` (`verified`, `failed`, `inaccessible`), `observed_target`, `observed_candidate`, `reference`, optional `http_status`. `deploy` requires HTTP 200 for verified status. Accepted evidence remains frozen until revalidation. |
| `accept` | `task`, `candidates` keyed by all required repos, `reference` to independent acceptance. Actual Git reachability, reviewer identity, and the acceptance criterion are the coordinator's checks. |
| `bookkeeping` | `task`, `stage` in order `checkbox`, `row`, `commit`, `reference`. Resume by observing the accepted outcome and existing plan or Git files before recording the missing stage. |
| `close` | `stage` in order `prepare`, `review`, `complete`, exact `candidates`, `reference`. `prepare` may declare exact repo/action/target `effects`; use `task: "close"` for their later decision and result data. Closure requires settled effects and resolved tasks. The top-level CLI operation `close` is a separate read-only Git gate. |

Record bookkeeping in order. The first two stages can refer to a single atomic plan replacement. Commit only
that task's accepted projection. On resumption, inspect the actual file and Git history before filling any
missing stage. A decision to leave a task out of the scope is not a successful execution. Keep its direct
stop and refusal in the plan and its retirement in the journal.

## Read-only Git gate

`close` is a preflight for **one** action on **one** repository. It never sends an effect. Run it for all
affected repositories before the first publication, then recheck the individual target before each action.
Treat a changed branch, moved target, dirty tree, changed candidate or pending decision as a hold.

| Required input | Value |
| --- | --- |
| `action` | `finish` (local only), `integrate`, `publish` or `deploy` |
| `repo`, `branch` | Absolute worktree path and its recorded work branch |
| `base`, `candidate` | Recorded starting SHA and current reviewed HEAD as complete lowercase object IDs |
| `verified`, `pending_content` | Explicitly true and false respectively for release readiness |
| `review` | Object with `base` equal to the recorded SHA, `from` equal to the observed target tip for integration/publication or the starting SHA otherwise, `to` equal to the candidate, `role:"judgment"`, `independent:true`, `verdict:"yes"` and `blocking:[]`. The reviewer must cover both ranges. |

For any nonlocal effect or a local integration, also supply `target` and the exact authorized `order` with
`action`, `target` and `candidate`. Use a local branch name for integration, a `remote/branch` identifier
for publication and the deployment target for deployment. For integration and publication supply:

- `tip`, the fresh full SHA of the destination. The helper checks the local branch itself. For a remote the
  controller observes the tip independently, then provides it. A missing or unobservable target is not a grant.
- `approved_commits`, the exact set of commits covered by user intent from the target through the candidate.
  Do not automatically mark every outgoing commit as authorized.
- `cd` equal to `no`, `production` or `unknown`. Production also needs `deployment_target` and the matching
  `deployment_order` with action `deploy`. Unknown holds the operation.

`ready` means the preconditions supplied and observed were consistent for that instant. `already-at-target`
means do not issue it again. It does not confirm a deployment. `local-only` finishes without changing refs.
For a full offline example see [the recovery exercise](../testing/test_recovery_cli.py).
