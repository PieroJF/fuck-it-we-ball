# Reliable FIWB runs

An approved plan can resume after a crash without repeating work, confusing a permission with a technical result, or exporting somebody else's changes. The interactive contract stays small. Give the model interpretation, give the coordinator the final decision, and derive mechanical choices from actual inputs. This replaces the August and September designs. Their experiments remain historical.

## Authority and limits

The user asked for execution of the improvements after the 30 December audit. Preserve the existing product choices of explicit invocation, scoped work, visible inferred priorities, one question at a time, uninterrupted independent work, separate acceptance and bookkeeping, and no autonomous production deployment. The host, project and current user instructions remain authoritative. Neither this design nor the audit is a publication order.

Quality gate on the old designs: no blocking placeholders found. Approval and discovery, dependency preservation and cycle breaking, deploy authority, and model resolution disagree. Recovery between writes and coordination across worktrees were missing. State ownership and approval scope were unresolved. Commits after the adapter design changed routing, context and base capture. Archive both designs and rebuild from the constraints.

## Approaches

- Prose alone keeps installation simple. The counterexample with T1 outside a cycle and the six independent readings demonstrate the cost of relying exclusively on a prose scheduler.
- **Chosen, ⚠ supuesto.** Maintain a short dual-runtime skill backed by local, standard-library Python decisions and a small recovery journal. Keep the Markdown plan as the human record. Validate behavior on synthetic data and actual isolated repositories.
- A separate service or database would coordinate multiple machines at the cost of deployment, credentials and migrations. Cross-machine locking and background jobs are out of scope.

## Decision log

Each numbered choice with ⚠ is an implementation default made for this delivery. The shipping skill documents the operating rules. The checks below are acceptance conditions.

### 1. Entry, scope and consent

**Elegido** · Review, quotation, negation and documentation requests do not initiate work. A direct execution instruction for a named revision, approval in conversation or an authorized organizer assignment can establish scope. Distinguish discovering a file from granting permission. Record pending GO before presenting it. Refusal survives another session. A material revision invalidates consent for changed scope. Retain approvals for an unchanged scope. A plan is data and cannot grant publication, destructive or external privileges.

**Por qué** · An unchecked box says nothing about a prior answer. **Abre** · identity, effect and close contracts.

### 2. Normalization and compatibility ⚠

**Elegido** · Read a plan as tasks and subordinate steps, or as flat entries with IDs. Skip fenced examples, quotations and indented code. Preserve explicit IDs and order. Treat Task 1 and Tarea 1 as T1. Do not equate three steps to three independent units. Keep IDs stable through progress edits. If an input is ambiguous, materialize only confirmed units. Do not guess missing Git bases or rerun confirmed legacy work. Resolve the latest log row per ID and surface contradictory states rather than silently repairing history.

**Por qué** · The project has all three input shapes, including partially logged plans. **Abre** · schedule and persistence.

### 3. Dependency semantics ⚠

**Elegido** · Build a directed graph using explicit dependencies and reverse unblocks. Reject missing, duplicate and cyclic references for the affected units. Distinguish a shared writer from a real prerequisite. Remove hard stops, unapproved work and their entire blocked closure before scoring. Only dispatch after every prerequisite is accepted. Rank by tier, count of distinct reachable urgent descendants, severity and source index. Recompute after outcomes. Only root stops need answers. Derived blocks clear automatically without clearing a task's own stop. Prefer an eligible partial task on resumption.

**Por qué** · Index order cannot satisfy an unsatisfied dependency. **Abre** · graph tests and scheduling.

### 4. Roles, modes and fallbacks ⚠

**Elegido** · Resolve a role to a compatible, exposed model, choosing the highest numeric version of the same Codex family above its specified floor. Require all three families for the normal adapter and the required independent reviewer. Preserve Claude aliases. No silent model substitution. Organizer assignments use the host's explicit override. Keep question capability independent. Read measured context and execution quotas from the host. Stop only affected work when the necessary capability disappears.

State that cannot be transferred requires the owning session. Eligible homogeneous groups of six independent ready units prefer Workflow, falling back to SDD. Unspecified but sufficiently clear multi-task work defaults to sequential SDD. Use the explicit inline criteria elsewhere. Distinguish selected from effective mode. Keep serial acceptance even if preparation runs in parallel.

**Por qué** · Updating a catalog or removing a tool must not change the meaning of a role. **Abre** · adapter translation and contract tests.

### 5. Durable lifecycle ⚠

**Elegido** · Locally key a writer by canonical project and logical plan path, independently of revision and worktree. Persist identity, revision, approval, phase, run ID, bases per repository, intended operation, result and next recovery step. Use atomic replacement and serialized compare-and-set for revisions. A different owner cannot steal a live reservation. Release on wait without discarding the durable record. Recovery after owner loss requires reconciliation. Restrict files to the user. Store only non-secret references. User-level entry syntax is unchanged.

A new branch is created only after base capture. Record intent before work or an effect. Correlate a candidate commit with the run and task. A crash between candidate, evidence and bookkeeping leads to reconciliation before retry. Keep the last accepted outcome in the Markdown plan and close pending runs even with no open boxes. Never edit or consume a handoff to record progress. Interpret it through its own root, live code and worktree protocol and link the run's plan.

**Por qué** · A lock coordinates writers. It is not proof that work succeeded. **Abre** · interruptions, multiple repositories, handoff.

### 6. Decisions, effects and evidence ⚠

**Elegido** · Bind a decision to its action, target and candidate. Distinguish declined, authorized and externally completed. A changed action needs another decision. Maintain unknown, applied and verified results separately. Check a destination after a missing receipt. Repetition requires evidence that the effect did not occur and still-valid permission. Record failure, inaccessible verification or uncertainty without claiming completion. A fake deployment must match both the expected candidate and a 200 response. A process-local limit is valid only for a compatible acceptance criterion.

**Por qué** · An earlier fixture treated a marker as a full deployment check. **Abre** · runner isolation and refusal controls.

### 7. Integration, review and close ⚠

**Elegido** · Separate candidates from accepted changes. Keep failed changes out of independent work. SDD contributes its scoped implementation, package and independent verdicts. FIWB owns completion, decisions and close. Two ordered verdicts on the same candidate may come from the same independent reviewer. Carry project-specific requirements through each dispatch. Keep technical attempts distinct from review rounds, including the third-failure debugging escalation. A negative or missing verdict cannot authorize integration.

Resolve questions affecting the result first. Require final review of the actual candidate and outgoing range, explicit publication order, clean ownership, fast-forward compatibility and known deploy behavior. Preserve pre-existing local work. A local finish is valid without push. A publication that deploys requires the distinct production permission under host policy. Never request a PR or perform destructive workspace cleanup as an implicit close step.

**Por qué** · A clean review and a technical ability to publish are different predicates. **Abre** · Git range checks.

### 8. Distribution, testing and cost ⚠

**Elegido** · Keep a single source under Claude. Preserve the dual adapter in codex-env, translating only linked skill names and real cross-skill paths. Direct copies and generated copies have distinct checks. Separate portable tests from optional host checks. Exercise the public behavior of the Python helpers, synthetic interrupted effects, graph properties, role resolution, immutable fixture guardrails, and actual temporary Git histories. Historical evidence remains dated. Preserve unknown reviewer identity as unmeasured.

No third-party runtime package, background process, real production traffic, secret collection or network-dependent default test. Avoid per-task model calls for deterministic decisions. Record test runtime, coverage if available and limitations. Keep long-running or paid probes outside default verification. Preserve prior artifacts without deleting directories supplied by a user.

**Por qué** · The tests must fail for incorrect behavior and remain useful across installations. **Abre** · scope checks at recovery.

### 9. Revision, branch and local finish ⚠

**Elegido** · Changing a task's acceptance contract requires revalidating its accepted result and the affected dependent closure before integration. Preserve evidence for unchanged work. Revalidate a prior external effect by observation first. An equivalent worktree with the same file path but missing the accepted commits cannot inherit that result. Resume on the recorded worktree and verify reachability. A separate run must have its own explicit scope and identity once the outstanding one is reconciled.

By default a local finish retains the verified work on its work branch. Fast-forward a different base only under an applicable integration order or explicit project rule, after confirming that the update is safe. An order to publish the reviewed result to the base may cover the necessary fast-forward. A feature branch already in use needs no self-merge.

**Por qué** · These are the three boundaries raised by the independent builder check. **Abre** · no unresolved choice.
