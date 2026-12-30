# fuck-it-we-ball

Execute an approved plan or handoff backlog in Claude Code or Codex. FIWB orders work under its actual dependencies, keeps independent tasks moving and records the evidence needed to recover an interrupted run.

Claude Code: invoke `/fuck-it-we-ball [plan-or-work]`.
Codex: invoke `$fuck-it-we-ball [plan-or-work]`.

You can also explicitly ask to execute work with “fuck it we ball” or “FIWB”. Asking to review the skill, quoting its name or saying “go ahead” without invoking it does not start a run.

## What you should see

The agent identifies the authorized work, shows an ordered table in Spanish and marks inferred values with `~`. A plan you already approved can start immediately. A plan created by FIWB needs your GO on the actual plan. Finding an open file after a restart does not bypass a pending GO.

```text
Modo FIWB activo — fuente: docs/plans/notifications.md · 3 tasks · modo inicial: INLINE

| # | tarea                    | tier | deps | desbloquea | gravedad | modo               | modelo |
| 1 | T1 Corrección de nombres | ~1   | —    | T2         | ~med     | INLINE             | main   |
| 2 | T2 Validación urgente    | 2    | T1   | —          | high     | INLINE             | main   |
| 3 | T3 Despliegue            | 3    | T2   | —          | ~high    | parked: hard-stop  | —      |
Fuentes descartadas: ninguna
```

T1 inherits urgency because T2 needs it. A deployment has its own stop. You get one precise question at a time for decisions that remain once the independent tasks are exhausted.

## Rules you can rely on

- An instruction to run a plan does not authorize a publication, deployment, deletion, payment or message. Host and project rules decide how an explicit order for the particular action applies.
- Work stays local by default. Authorized delivery requires a reviewed candidate, a verified outgoing range and known deployment behavior. A push that triggers production needs the corresponding production decision.
- A checked task means a verified result. A successful script, a pending remote receipt or a health check on a different release does not meet that condition.
- The plan records progress. A private local journal covers interruption before the first row, in-flight effects and an unfinished close. A missing acknowledgement calls for reconciliation before retrying.
- A direct stop remains pending until resolved. A blocked dependent can become ready when its last requirement is accepted. Independent work does not wait for a broken component.
- A hard dependency cycle never licenses a dispatch. You get the affected IDs and the specific decision needed. Shared files by themselves require serialized writes.
- Reviews are independent. A helper's ledger, provisional commit or implementation report is not a final verdict. FIWB does not open pull requests or silently delete workspaces.

## Runtime contract

Read [SKILL.md](SKILL.md) for the complete rules, [operations](references/operations.md) for recovery examples and [the helper interface](references/cli.md) for JSON inputs. The marked schema-2 block carries the Claude aliases and minimum Codex versions. Resolve the latest compatible numeric version advertised by the host.

| Role | Claude | Codex family | Use |
| --- | --- | --- | --- |
| Implementation | `sonnet` | `sol` | Complete specifications and routine changes |
| Judgment | `opus` | `astra` | Contracts, security and authorization, complex decisions and final review |
| Trivial | `haiku` | `terra` | Literal transcription and lookups |

Select only callable tools. A Workflow without the necessary model and effort controls falls back to sequential SDD. An unavailable independent reviewer prevents accepting the affected work. A host-provided organizer may control delegation, quota and approval separately.

## Installation and updates

Install the entire package, including `references/` and `scripts/`. Python 3.10+ and Git provide the local helper runtime. No package installation or always-on service is required. The host supplies model execution, reviews and any permitted project actions.

For a direct installation use a clean skill directory for your host, backed by your own checkout. In a managed installation, edit the canonical Claude skill and regenerate the Codex copy with codex-env. Its banner and Superpowers reference names may differ. Never copy an installed translation over the source. Verify adapter decisions on the generated output.

The skill uses the installed Superpowers task implementation, verification and debugging capabilities. Forging and writing-plans apply to new work. Handoff owns the registry. Host-specific backup, interaction and context policies remain in force. A missing mandatory prerequisite leaves the affected operation pending.

## Evidence

See [the current results](testing/verification-2026-12-30.md) and [testing](testing/README.md) for portable verification,
isolated fixtures and what the historical tests actually measured.
The 2026-08 and 2026-09 reports describe earlier versions. Read the [current design](docs/superpowers/specs/2026-12-30-reliable-runs-design.md) and [delivery plan](docs/superpowers/plans/2026-12-30-reliable-runs.md) for the rationale and acceptance boundaries.

[MIT license](LICENSE)
