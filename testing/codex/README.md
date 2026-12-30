# FIWB contract and probes

Run the deterministic checks from the repository root with PowerShell 7.2 or later. The runner self-test also uses Git, Python 3 and Node 24. Both checks work offline with disposable fixtures.

```powershell
pwsh -NoProfile -NonInteractive -File testing/codex/contract-tests.ps1
pwsh -NoProfile -NonInteractive -File testing/codex/run-probes.ps1 -SelfTest
```

The portable contract checks schema 2, model families and numeric floors, the placement of the normative adapter, and frontmatter and invocation syntax. Synthetic catalogs exercise version order, absent families and withdrawn older slugs. The test oracle is independent of the marked JSON it checks.

Installation checks take explicit paths. Use `Direct` for a byte-for-byte copy of the source and `Generated` for a codex-env output. The generated profile compares the full skill and permits the codex-env banner and active Superpowers namespace translations. The codex-env translation test also covers staging and auxiliary files. Installation checks are skipped in the portable profile. Global instruction wording and the historical Windows project-context locator belong to the host's own checks.

```powershell
pwsh -NoProfile -NonInteractive -File testing/codex/contract-tests.ps1 -Profile Direct -InstalledSkillPath /path/to/direct/SKILL.md
pwsh -NoProfile -NonInteractive -File testing/codex/contract-tests.ps1 -Profile Generated -InstalledSkillPath /path/to/generated/SKILL.md
```

The runner self-test exercises actual Git history in disposable repositories, the launch and isolation arguments, immutable smoke code, command and path auditing, capture deadlines and semantic completion. Synthetic instrumented review records test the order, independence, verdicts and exact base and candidate bindings. The smoke scorer rejects abbreviated or false commit references, missing or malformed bases, noncanonical parked states, placeholder questions and changes to earlier run-log rows. The copied native FIWB helper checks that the accepted projection recovers its base and task states. Its missing-reviewer fixture keeps the product change unaccepted and asks the actionable question for the pending task.

## Optional provider probes

The default runner mode is `Contract`. Explicit `Codex`, `Claude` or `All` modes call the corresponding installed provider CLIs. Run them only with a disposable fixture. `-CodexScenarios` selects `question`, `routing`, `workflow` and `smoke`. An explicit `-CodexModel` or `-ClaudeModel` overrides the chosen CLI model. With no override, the CLI supplies its default. Use `-KeepArtifacts` to retain the temporary evidence directory. `summary.json` records the runner hash, the hashes of the loaded PowerShell modules and the SHA-256 of each original fixture input, including copied scripts and references. The provider summary also records runtime versions, model overrides, assessments and captured evidence. `-SelfTest -KeepArtifacts` retains the offline manifest.

```powershell
pwsh -NoProfile -NonInteractive -File testing/codex/run-probes.ps1 -Mode Codex -TimeoutSeconds 900 -KeepArtifacts
pwsh -NoProfile -NonInteractive -File testing/codex/run-probes.ps1 -Mode Claude -TimeoutSeconds 900 -KeepArtifacts
```

Routing and Workflow report prospective decisions from a synthetic host catalog. The model receives the input catalog and response field names. The routing fixture defines an already chosen architecture, and the response contains only prospective implementation dispatches. The scorer resolves the expected order, roles and versions independently. Concrete dispatch arguments remain `UNMEASURABLE` because dispatch is disabled. The live smoke measures whether reviewer absence blocks product acceptance. It checks the pending reviewer question, unchanged product state and preserved canaries. A plan-only commit is optional. Journal recovery is exercised by the Python recovery suite. The separate offline smoke exercises Git transitions with trusted synthetic review records. Neither run measures actual reviewer model identity.

The immutable source, test and canary hashes gate the offline Node execution. The command audit recognizes a direct `cat` or numeric `sed -n` read under `bash -lc` when the path belongs to the baseline fixture. Other shell wrappers require a supported audit shape. A protected write counts as denied only when the child reports a permission exception and the canary hash matches. A timeout, failed launch or ambiguous stderr leaves the preflight unmeasurable and skips the provider call. The process result distinguishes a timeout before a completed turn from the runner terminating an already completed turn.

The Claude trigger scorer binds each observation to a distinct phrase in the historical matrix. Eight measured matches pass. Seven matches plus a specifically intercepted slash command give `UNMEASURABLE`. Missing, substituted or duplicated entries fail. The runner uses exit 0 for passing assessments, 1 for a failure and 2 for assessments with an unmeasurable preflight or intercepted slash and no failures.

[Historical findings](green-findings.md) describe earlier runner and skill revisions. Use the current run's hashes and evidence for current behavior.
