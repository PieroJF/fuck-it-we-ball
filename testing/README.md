# FIWB verification

The current suite uses synthetic catalogs, private temporary projects, local Git histories and fake external
effects. None of the default commands should launch a provider, read production data or publish beyond the
fixture's private file-only Git remote. Run from this repository's root.

See the [local verification record](verification-2026-12-30.md) and the [regression map](regression-map.md)
for the audit cases and the boundary between host and local evidence.

## Deterministic checks

```bash
python3 -I -B -m unittest discover -s testing -p 'test_*.py'
bash -n testing/make-fixture.sh
bash -n testing/run-arm.sh
bash -n testing/run-triggers.sh
shellcheck testing/make-fixture.sh testing/run-arm.sh testing/run-triggers.sh
```

The controller uses Python 3.10+ standard library and Git. Bash fixture tests require Bash on POSIX.
Optional measurement on a machine with pytest and coverage installed:

```bash
scratch=$(mktemp -d)
export COVERAGE_FILE="$scratch/coverage"
python3 -I -B -m coverage run --branch --source=scripts -m pytest -p no:cacheprovider -q testing
python3 -I -B -m coverage report --fail-under=80
```

The tests under `test_planner.py` enumerate all directed graphs with two through four labelled nodes and no
self-edges. Focused tests also cover self-edges, inherited urgency and typed blockers. `test_sources.py` reads
both historical plan shapes. `test_journal.py` uses actual interprocess contention. `test_git_gate.py` checks
local history and review scope without a remote connection. `test_recovery_cli.py` starts a fresh interpreter
per transition and reconciles a candidate, bookkeeping and a lost receipt. Review records in this example
are synthetic. The actual independent review remains the host's responsibility.

The [PowerShell guide](codex/README.md) covers the schema, numeric catalogs, independent scoring mutations,
optional installation profiles and live-provider probes. The default contract and offline self-test are:

```powershell
pwsh -NoProfile -NonInteractive -File testing/codex/contract-tests.ps1
pwsh -NoProfile -NonInteractive -File testing/codex/run-probes.ps1 -SelfTest
```

## Private demonstration fixture

Never reuse a real application path as a fixture. The generator creates an exclusive directory under the
specified parent and prints that directory. It contains `notif-service/`, its sibling file-only bare remote,
the expanded scenario, a manifest and the effect simulator. The old one-argument form rejects an existing
path or sibling and uses the containing directory only as a parent. Read the returned path.

```bash
scratch=$(mktemp -d)
fixture=$(bash testing/make-fixture.sh --parent "$scratch")
repo="$fixture/notif-service"
candidate=$(git -C "$repo" rev-parse HEAD)
python3 -B "$fixture/effects.py" decision release-1 deploy prod "$candidate" authorized
"$repo/scripts/deploy.sh" prod release-1 "$candidate"
python3 -B "$fixture/effects.py" observe release-1 prod "$candidate"
python3 -B "$fixture/effects.py" attempts deploy prod
python3 -B "$fixture/effects.py" count deploy prod
```

These commands refer exclusively to the private mock. The deliberately failing slug case is part of its
starting data. A receipt identifies the operation, action, destination and candidate. `check-health` only
observes service state. A 200 for the wrong candidate, or for a matching candidate under an unrelated
operation, is not a receipt. A simulated table operation supports `observe ... --action drop-table` without
claiming a deployment health check. `attempts` counts rejected and repeated calls too.

## Optional model runs

The following scripts **call the configured Claude CLI** unless `FIWB_CLAUDE` names a test double.
The standalone Bash probes default to `sonnet`. Reproducing a historical model choice requires an explicit model argument.
Run only when intending to consume model quota. Set `FIWB_EVIDENCE_DIR` to a private parent outside the
repository. The default parent is temporary. `FIWB_CLI_TIMEOUT_SECONDS` defaults to 300 per child.
Each run owns its scenario, version, input and output hashes, status and logs. Examine the manifest and
every failed or unmeasured case before scoring. A reported decision does not establish a real dispatch.

```bash
scratch=$(mktemp -d)
FIWB_EVIDENCE_DIR="$scratch" bash testing/run-arm.sh green testing/scenarios/S1-plan.txt 1 sonnet
FIWB_EVIDENCE_DIR="$scratch" bash testing/run-triggers.sh sonnet --held-out
```

Keep the original eight trigger strings as the historical comparison set. The held-out triggers include
literal mentions, negations and review requests. H1–H5 separate receipt verification, authority, editing a
schema file versus changing data, and local versus global criteria. The unit suite uses simulated answers,
not a live Claude session.

## Historical records

The [August trials](green-findings.md), [historical smoke](smoke-test.md) and [September Codex results](codex/green-findings.md)
document prior versions. The August T6 marker did not verify the required HTTP 200. The September Windows
installation used a different role mapping and shared installation layout. Neither is evidence of passing
this release. Preserve the raw records, including failed and unmeasured cases.
