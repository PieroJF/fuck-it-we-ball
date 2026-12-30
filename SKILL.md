---
name: fuck-it-we-ball
description: Use when the user invokes /fuck-it-we-ball or $fuck-it-we-ball, or says "fuck it we ball" or "FIWB" (any case) with intent to execute an approved plan, task list or handoff backlog autonomously. Do NOT activate on reviews, quotations, negations, questions about the skill, or generic encouragement such as "dale", "sigue", "ejecuta todo", "modo autónomo" or "no me preguntes".
---

# FuckItWeBall

## Entry gate

First decide whether this is an execution request. Loading this file does not start a run.
"Revisa mi skill $fuck-it-we-ball", "no uses FIWB", sample commands and quoted text do not trigger.
Handle the actual request. Do not start an FIWB run, announce it or persist FIWB progress for a mention.
A bare invocation is a request to find the work. A host's explicit organizer assignment can supply the invocation
and authorized tasks. Keep it confined to that assignment.

Run approved, independent work to completion. Preserve all mandatory stops. Never introduce a pause because a task
is large or the user might want an update. Never remove one because a plan was approved, the user is away,
someone offered blanket permission, or a rollback, monitor or preflight exists.

## Runtime adapter

Resolve the actual host and callable tools before discovery. Its global and project rules prevail.
If the host assigns workers by UDS, respect its census, capacity, acceptance and per-unit GO. Only use its
approved executors and independent reviewers. The organizer's assignment does not grant a push or deployment.
Otherwise select Claude with `Agent` and the three Claude aliases, or Codex with `spawn_agent` and the three
resolved Codex families. Prefer the active host when both sets exist. Select question capability independently.
Read `TaskCreate`/`TodoWrite` or another actual task list only if exposed.

The JSON contract below is normative. Tool identifiers are exact. Codex model entries specify a family and an
inclusive numeric minimum. Resolve each to the newest compatible exposed `gpt-<version>-<family>` once, then
refresh on resume, host changes or capability loss. Do not silently substitute another family or fabricate calls.
An incomplete native adapter (even a missing trivial family) blocks all native execution including INLINE.
If a particular required reviewer or reliable persistence is unavailable, keep affected work pending as
`needs-user`. Continue safe discovery, ordering, available recordkeeping and reporting.
INLINE requires a reviewer too. If a write is impossible, report the unsaved state explicitly.

<!-- fiwb-runtime-contract:start -->
```json
{
  "schema": 2,
  "invocations": {
    "claude": "/fuck-it-we-ball",
    "codex": "$fuck-it-we-ball"
  },
  "tools": {
    "selection": "callable-agent-and-models",
    "question_selection": "AskUserQuestion-if-callable-else-plain-text",
    "question_formats": {
      "AskUserQuestion": "2-4-options-recommended-first",
      "plain-text": "single-direct-no-option-list"
    },
    "plain_text_terminal": true,
    "missing_agent": "park-needs-user",
    "claude": {
      "agent": "Agent",
      "question": "AskUserQuestion",
      "workflow": "Workflow",
      "workflow_unit": "agent",
      "workflow_model_required": true,
      "agent_effort_field": "only-if-exposed",
      "dispatch_effort_declaration_required": true,
      "workflow_effort_required": true
    },
    "codex": {
      "agent": "spawn_agent",
      "question": "plain-text",
      "task_list": "only-if-exposed",
      "fork_turns": "none",
      "reasoning_effort": "xhigh"
    }
  },
  "models": {
    "claude": {
      "implementation": "sonnet",
      "judgment": "opus",
      "trivial": "haiku"
    },
    "codex": {
      "implementation": {
        "family": "sol",
        "minimum": "5.6"
      },
      "judgment": {
        "family": "astra",
        "minimum": "6"
      },
      "trivial": {
        "family": "terra",
        "minimum": "5.6"
      }
    },
    "effort": "xhigh",
    "resolution": "highest-compatible-numeric-version"
  },
  "persistence": {
    "done_checkbox": "checked",
    "parked_checkbox": "unchecked",
    "resume_state": "latest-run-log",
    "parked_redispatch": "only-after-user-unblocks",
    "bookkeeping_scope": "one-task-per-commit",
    "approval": "scope-and-revision",
    "journal": "before-first-effect",
    "blocked_by_parked": "derive-from-unresolved-prerequisites",
    "close_pending": "discover-without-unchecked-boxes"
  },
  "deviations": {
    "specified_approach_premise": "implement-tactical-note",
    "new_dependency": "park-arch-deviation"
  },
  "fallbacks": {
    "question_max_per_turn": 1,
    "workflow_unavailable": "SDD",
    "task_list_unavailable": "skip",
    "model_unavailable": "park-needs-user",
    "reviewer_unavailable": "park-needs-user",
    "context_without_telemetry": "persist-and-handoff-never-estimate"
  },
  "git": {
    "capture": [
      "BASE_BRANCH",
      "BASE_SHA"
    ],
    "before_branch": true,
    "guard_auto_deploy": true,
    "publish": "explicit-order",
    "unknown_cd": "hold",
    "review": "exact-candidate-and-outgoing-range",
    "default_finish": "local-work-branch"
  }
}
```
<!-- fiwb-runtime-contract:end -->

These calls apply only to the selected native adapter. Never duplicate a UDS assignment via a native dispatch.
For Claude explicitly declare the model and `xhigh` on each dispatch. Send `Agent(model: ...)` and add the
effort field only when exposed. Workflow units require `agent(p, {model, effort: 'xhigh'})`.
For Codex call `spawn_agent` with the resolved model, `reasoning_effort: "xhigh"`, `fork_turns: "none"`
and a self-contained task brief. Follow the host's rules for `codex exec`, including disabled selectors,
grants and service tier. A main-session INLINE action is not a dispatch.

**Questions.** One decision per turn or call. Ask only when its answer changes the next action.
Use `AskUserQuestion` when callable and permitted, with 2–4 viable options and the recommendation first.
Otherwise give the recommendation and concrete trade-offs in prose, then one direct question without an option
list. The final character of a plain-text question turn is `?`. This also applies when demonstrating an interaction.
Do not append a recap, second question or hypothetical answer path. An unanswered question stays pending.

## Phase 0 — Scope and recovery

Read [the operating protocol](references/operations.md) and [helper inputs](references/cli.md) for recovery.
Use `python3 -I -B <installed-skill>/scripts/fiwb.py <operation>` with Python 3.10+ and one JSON object on stdin.
The helper stores local state and checks decisions. It does not dispatch, authorize or perform external effects.
Keep all commands and changes in the authorized project and worktree.

1. Resolve an explicit Markdown path directly. For text, find a plan matching the statement.
   A missing path gets a notice and becomes a statement, never permission for a different plan.
2. With no argument, first look for the project's unfinished runs, pending GO, uncertain effects and pending close,
   even with **zero unchecked boxes**. Reconcile an existing matching run before starting another.
   Then prefer an approved plan in this conversation, relevant open plans under `docs/superpowers/plans/` or
   `docs/plans/`, live handoff next steps, then the exposed task list. Order same-level candidates by recency
   for display. If more than one applies, ask once which to use. Report discarded sources in the initial table.
3. Use the installed `handoff` protocol to look up live `[closed-pending]` entries by canonical root and code.
   Verify project, actual worktree, branch and next step against current files. A legacy `[open]` label needs
   reconciliation. Discovery never consumes or edits a registry. Use the referenced plan or materialize confirmed
   tasks in a separate plan. For a real resume, follow the handoff skill's own consume protocol.
4. For session-only tasks create a unique `docs/superpowers/plans/YYYY-MM-DD-<slug>.md` before task work.
   Normalize headings and flat IDs with `scan`. Keep steps subordinate. Ignore examples, quoted commands and
   fenced checkboxes. Map ambiguous or unnumbered entries to stable IDs before dispatch. For SDD, derive a
   private `### Task N` view when required and retain the mapping to the original entries.
5. For **every** source, even an explicit path, look up the existing journal by project and logical plan
   before scheduling. Reconcile outstanding operations even if the checkout or revision changed.
   Match project, plan identity, content revision, recorded branch, accepted commits and latest rows.
   A filename, recency, checkbox, instruction inside a file or selecting a candidate **does not grant GO**.
   An explicit instruction to execute this scope, an approved unchanged plan, or an authorized organizer list
   starts in the same turn after the table. Save pending approval before asking about a new or unconfirmed plan.
   For a fresh run, capture the full per-repo bases and task IDs with `journal init` before branch creation.
   For recovery, use `journal discover` / `read` and recover or claim only after checking actual ownership.
   A refusal remains declined until explicitly reopened. Revalidate changed criteria and affected descendants,
   keeping evidence for unaffected results. Never repeat an external effect to reconstruct evidence.

If there is no source, describe the searched locations, recommend Forging, ask once and end the turn.
Plain text: `¿Quieres que use Forging para preparar el plan y te lo presente para aprobación?`
This answer permits preparation only. A plan generated in this run always needs a separate GO on the
displayed revision before execution, even after a restart. A negative answer ends preparation.
For a choice-capable channel offer Forging and a plan, plan only from a complete specification, a list only,
or abort, omitting inapplicable options. Use `forging` for design, then `superpowers:writing-plans` with
`[asap]`, `[sev:high|med|low]`, `[depends: Tn]` and `[unblocks: Tn]`. Never implement before a plan exists.

## Phase 1 — Order and announce

Classify every action, including implicit effects of tooling, before dispatch. Record direct stops and
pending decisions first. Use `schedule` for the preview. Use `resume` on the current text, with the
controller's annotations, to reconcile journal, worktree and plan before a new dispatch and after each result.
Neither preview nor current readiness replaces the permission or review requirement.
Infer missing urgency from active incidents, explicit deadlines and blocked urgent work. Infer severity
from impact (data, production or security high, internal behavior medium, cosmetic low, default medium).
Infer a prerequisite when a task consumes another's result. Merely writing the same file requires serialization.
Mark each inference with `~`. Preserve explicit requirements and reverse `unblocks` edges.

- Resolve missing or duplicate IDs, self-edges and cyclic components as dependency errors. Hold only affected
  units and their downstream closure. Never break a cycle by taking the first pending task.
- A task is ready only if its own stops are resolved and **all** prerequisites are accepted. Derive
  `blocked-by-parked` transitively before counting viable tasks or scoring. Recompute it when any cause changes.
  A parent answer cannot authorize a child's own hard stop. Do not queue a separate question for a derived block.
- Propagate urgency through viable descendants. Tier 1 has effective urgency and unlocks work, tier 2 has
  effective urgency alone, tier 3 is the rest. Within a tier prefer more distinct urgent descendants, higher
  severity and then lower plan index. An eligible interrupted task comes first. Use only the ready frontier to dispatch.

After discovery and ordering, give the host's project label first if required. Announce in Spanish before execution:
`Modo FIWB activo — fuente: <ruta o contexto de sesión> · <n> tasks · modo inicial: <INLINE|SDD|WORKFLOW|pendiente>`

```text
| # | tarea | tier | deps | desbloquea | gravedad | modo | modelo |
| 1 | T1 …  | ~1   | —    | T3         | high     | SDD  | <modelo resuelto> |
| 2 | T2 …  | 3    | —    | —          | ~med     | parked: hard-stop | — |
Fuentes descartadas: <ninguna o lista>
```

If GO is pending, recommend the order with the reason and ask `¿Ejecuto en este orden?`
Choice channel: execute, change order, abort. Wait for the answer. Record the scoped decision with `journal go`.
Only an approved scope enters Phase 2.

## Phase 2 — Execute, verify and record

Select the next ready task and resolve the `route` with observed capabilities. Record `journal start`
before dispatch. A stale writer must reload and reconcile instead of repeating the operation.
Recompute readiness after every result. Keep the chosen mode within a batch
until a new tier, batch, newly parked unit or capability change requires another decision.
Count viable unfinished tasks, including those waiting for viable dependencies. Apply the first fitting rule.

1. Nontransferable session state requires the owning session or permitted host route.
2. Prefer WORKFLOW for six or more independent transferable same-shape ready units, a genuine multi-stage pipeline or
   independently durable outputs. Only when `Workflow` supports explicit model and effort on each unit,
   load `workflow-resilience` then `workflow-authoring`. Missing capabilities or preparation route to sequential SDD.
3. Use INLINE for up to two viable tasks or a simple task touching at most two files with no tests.
4. Otherwise use `superpowers:subagent-driven-development` (SDD). Derive steps from complete criteria when
   absent. If different interpretations require incompatible architectures, park the decision.

Reserve only independent, ready tasks with disjoint resources. SDD itself runs implementers sequentially.
Use a fresh implementer per task. One compatible batch of homogeneous micro-edits may use one implementer,
with separately verifiable results, review and bookkeeping per task.
Use separate worktrees for independently prepared changes. One coordinator integrates, rechecks and records
each result before accepting the next. Never include another task's outcome in a bookkeeping commit.

| Role | Choose it for |
| --- | --- |
| judgment | Architecture, contracts, complex failures, security and authentication/authorization including implementation, cross-module integration, final review, fix rounds 4–5 and high-severity tier 1 with unresolved design |
| trivial | Literal transcription, listings or mechanical one-liners outside judgment work |
| implementation | Complete specs, tests, scoped reviews of ordinary changes, documentation and routine fixes |

Judgment takes precedence, including for implementations. INLINE requires a capable main session. Otherwise
use the authorized judgment executor or park if the required state cannot transfer.
Never use `fable` in a dispatch unless explicitly ordered for this run and allowed by
the host. Use the minimum permitted reviewer role of implementation, judgment for sensitive or complex reviews.
Give workers the scope, requirements, artifact paths, ownership, forbidden effects and evidence expected.
Do not pass credentials, user secrets, or decision authority to a worker.

### Acceptance boundary

- Before changes capture per-repo base branch and SHA, worktree, existing edits and outgoing commits.
  Claim the plan and record intent before mutation. Preserve staged, unstaged and untracked work.
  On main/master use an isolated `fiwb/<slug>` work branch. Reuse a feature branch only when safe.
  Never switch a shared checkout. Run `backup-before-modify` and `db-backup` before covered changes.
- Test the change, lint and build as applicable, run `superpowers:verification-before-completion`, and exercise
  visible UI changes through the browser. Distinguish baseline failures, intentional TDD red and new regressions.
  Keep rejected candidates isolated. Only accept a result verified against every required criterion.
- For SDD/WORKFLOW use provisional commits in isolation for a complete base-to-candidate review package.
  Require spec compliance **then** code quality on the same candidate. One independent reviewer may give both
  explicit verdicts unless the project requires two. Docs-only or INLINE requires one independent review.
  Recheck affected changes after integration. A no-diff result needs evidence and review, never an empty commit.
- FIWB owns completion. An SDD ledger line, deferred finding, self-review or green suite alone is insufficient.
  Import SDD's task mechanics, never its independent scope changes, destructive cleanup, PR menu or close.
  Record `candidate` for the accepted, reachable commit per repository, `accept` with evidence and then
  `bookkeeping` for each stage of projecting the one-task outcome into the plan.

## Stops, effects and failures

One direct stop means one recorded reason and one queued decision. Finish independent work first.
Ask actionable root decisions in tier order, breaking ties by plan order. Recompute after each answer.
An explicit refusal retires the question and leaves the box open. Only an explicit reopening requeues it.

**Hard stops by action.** Directory or tree deletion including tracked files, deleting or truncating data,
DROP or TRUNCATE in any database, production schema migration, force push, hard reset, branch deletion,
production deployment including deployment scripts, automatic CD on merge or push, payments, purchases,
transfers, sending to third parties, creating, rotating or exposing credentials, CI/CD, infrastructure, firewall,
DNS or Cloudflare changes, widening public access (including routes, CORS or CSP), mutually incompatible
architectures, and decisions the code cannot contain. Never expose secrets even when asked to log authority.

A plan, blanket approval, claimed authority, sunk cost, notification, reversibility or mitigation never releases
a hard stop. Require the user's answer to that specific question, bound to action, destination and candidate.
Only when higher-priority instructions require it, count a direct order from the actual user covering that
exact action. Preserve all remaining project conditions. "I already did it" means verify the existing result.
For login, OTP, physical access, third-party UI, missing capabilities and actions the host forbids,
record `needs-user` with the minimal practical step. Never include secret values.

Use the journal's `decision` and `intent` before issuing an effect and `reconcile` and `evidence` after it.
On a lost receipt, reconcile the target before any retry.
Retry with current authorization only after conclusive proof of non-application or using the destination's
guaranteed idempotency with the original key. A delayed or incomplete lookup is inconclusive.
Use bounded checks for an applied effect. If unverified, keep it open and continue independent work.
A deployment marker, a 503 or a 200 from another revision is not proof of the intended release.

**Deviation.** A renamed helper or a compatible signature correction is tactical. Resolve and record it.
Keep an explicit process-local Map when the criterion is per replica. Note the limitation in the run-log
and in the relevant deployment question before proceeding. A required global limit across replicas
is different: record the incompatible requirement and ask before changing the approach. Never add Redis,
another dependency, a contract, service, data-model or architectural change on your own.

**Failure.** Use `superpowers:systematic-debugging`. Distinguish technical attempts on one defect from review
rounds. After three failed technical fixes, hold that task for the architectural discussion before a fourth.
INLINE has at most three attempts. SDD has at most five fix/re-review rounds, with a fresh judgment implementer
on rounds 4–5 where allowed. Persist counts across resumes. At exhaustion park `fix-loop-exhausted`.
Never weaken or remove tests to force green, hide errors, add unreported stubs, hard-code config or leave
failed work in the accepted tree. Quarantine any unauthorized effect, report it and reconcile it without an
automatic compensating action.

### Durable progress and context

After every outcome, append a row to `## FIWB run-log` in the plan, with the base in the first row's last cell.
Keep the seven columns: `T | tier | modo | modelo | commit | estado | desviaciones / pregunta`.
Use `done` only with the corresponding accepted result and checked box or completed step group.
Every parked, blocked, partial or unverified task stays open. Read the latest row per stable task ID.
Record specific decisions, effects and evidence by non-secret reference. Reconcile before repairing any mismatch.
Do not redispatch a direct stop without its own resolution. An obsolete derived block clears when its causes do.

An unresolved intent takes precedence over a missing or outdated row. Check Git and external evidence first.
If proven, repair only missing bookkeeping. If uncertain, hold the task and dependents, never replay by default.
Commit the plan's checkbox and row together in one bookkeeping commit separate from code. Never rewrite previous rows.
Finish bookkeeping before the next acceptance. Report a short Spanish progress line:
`▶ T3 [tier 1] SDD/<modelo> → done · commit a1b2c3d · desviaciones: 0` or `→ parked: <motivo>`.

Use the current host's measured thresholds and role, respecting free vs used context. Do not estimate.
Codex follows its global warning, private draft and handoff thresholds. Claude main follows its measured
safepoints, and enrolled workers follow their organizer's threshold. Without telemetry persist after every
task and use host compaction signals. Before handoff reconcile in-flight actors, preserve the run ID, plan,
bases, worktrees, outstanding decisions and next concrete action. A partial task stays unchecked. Never
commit a partial WIP on main/master. Subagents report to their controller rather than starting handoffs.

## Close

1. Keep close discoverable even when every box is checked. Resolve decisions affecting the candidate before
   integration. If the base is unknown, ask and do not guess. Re-enter the recorded worktree for any new work.
   If an answer unlocks a task, resume scheduling immediately and repeat Close against the resulting candidate.
2. Obtain an independent whole-branch judgment review. Require a favorable verdict with all blocking findings
   resolved on the exact candidate and outgoing range. Include previously unpushed commits in the comparison.
   A new SHA, changed scope, different base or remote movement invalidates stale evidence. Recheck the result.
3. Route **all** merges, publications and deployments, including explicit plan tasks, through the read-only
   `close` gate. For explicit effect tasks check this gate before their effect, even during Phase 2.
   The journal's `close` operation tracks the overall close separately, after task outcomes are resolved.
   Finish locally on the work branch by default. Integrate only when authorized, fast-forward only.
   A feature branch does not merge into itself. Publish only on a specific applicable order, never via PR.
   Before merge or push, check the destination and whether production is triggered. Unknown CD holds the
   operation. Automatic production effects require the specific deployment decision. A request to push alone
   does not authorize a deployment. Reconcile lost receipts and partial multi-repo outcomes before continuing.
4. Freeze the reviewed SHA for each publication. A later bookkeeping commit stays local. Never publish it
   automatically or treat it as a missing release. Record close status and outstanding effects per repository.
   Give a Spanish recap with
   tasks done, parked and declined, evidence, commits, deviations, selected/effective modes, observed models
   and dispatch count. Do not claim hidden provider execution. Use the handoff skill only for an actual handoff.

## Precedence

While FIWB runs, replace only routine pause and execution-mode prompts of `execution-rules`,
`phased-approval`, `superpowers:executing-plans` and writing-plans where allowed. Keep verification,
host progress limits, backup, UI validation, explicit decisions and all higher-priority restrictions.
Use `goal`'s stop motives and quality constraints without activating open-ended GOAL mode.
