function Get-FiWBRuntimeExpectation {
    # Independent test oracle. The source and generated skill are both inputs under test.
    @'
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
'@ | ConvertFrom-Json -AsHashtable -Depth 20
}

function Get-FiWBRuntimeContract {
    param([Parameter(Mandatory)] [AllowEmptyString()] [string]$Text)

    $start = '<!-- fiwb-runtime-contract:start -->'
    $end = '<!-- fiwb-runtime-contract:end -->'
    if ([regex]::Matches($Text, [regex]::Escape($start)).Count -ne 1 -or
        [regex]::Matches($Text, [regex]::Escape($end)).Count -ne 1) { return $null }
    $pattern = '(?s)' + [regex]::Escape($start) + '\s*```json\s*(?<json>\{.*?\})\s*```\s*' + [regex]::Escape($end)
    $match = [regex]::Match($Text, $pattern)
    if (-not $match.Success) { return $null }
    try { return $match.Groups['json'].Value | ConvertFrom-Json -AsHashtable -Depth 20 } catch { return $null }
}

function Compare-ContractValue {
    param([AllowNull()] $Actual, [AllowNull()] $Expected, [string]$Path = '$')

    if ($Expected -is [System.Collections.IDictionary]) {
        if ($Actual -isnot [System.Collections.IDictionary]) { return $Path }
        foreach ($key in $Expected.Keys) {
            if ($Actual.Keys -cnotcontains $key) { "$Path.$key" }
            else { Compare-ContractValue $Actual[$key] $Expected[$key] "$Path.$key" }
        }
        foreach ($key in $Actual.Keys) {
            if ($Expected.Keys -cnotcontains $key) { "$Path.$key (unexpected)" }
        }
        return
    }
    if ($Expected -is [array]) {
        if ($Actual -isnot [array] -or $Actual.Count -ne $Expected.Count) { return $Path }
        for ($i = 0; $i -lt $Expected.Count; $i++) {
            Compare-ContractValue $Actual[$i] $Expected[$i] "$Path[$i]"
        }
        return
    }
    if ($null -eq $Actual -or $Actual.GetType() -ne $Expected.GetType() -or $Actual -cne $Expected) {
        return $Path
    }
}

function ConvertTo-CatalogVersion {
    param([Parameter(Mandatory)] [string]$Number)

    $parts = @($Number -split '\.')
    while ($parts.Count -lt 4) { $parts += '0' }
    $version = $null
    if ([version]::TryParse(($parts -join '.'), [ref]$version)) { return $version }
}

function Resolve-FiWBCodexModels {
    param([Parameter(Mandatory)] [AllowEmptyCollection()] [string[]]$Catalog, [System.Collections.IDictionary]$Contract = (Get-FiWBRuntimeExpectation))

    $resolved = [ordered]@{}
    foreach ($role in $Contract.models.codex.Keys) {
        $spec = $Contract.models.codex[$role]
        $family = [regex]::Escape($spec.family)
        $floor = ConvertTo-CatalogVersion $spec.minimum
        $candidates = foreach ($slug in $Catalog) {
            if ($slug -cmatch "^gpt-(?<version>(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){0,3})-$family$") {
                $version = ConvertTo-CatalogVersion $Matches.version
                if ($version -and $version -ge $floor) {
                    [pscustomobject]@{ Slug = $slug; Version = $version }
                }
            }
        }
        $best = $candidates | Sort-Object -Property @{ Expression = 'Version'; Descending = $true }, Slug | Select-Object -First 1
        $resolved[$role] = if ($best) { $best.Slug } else { $null }
    }
    return $resolved
}

function Get-FiWBCodexFixtureCatalog {
    @('gpt-5.6-sol', 'gpt-6.2-sol', 'gpt-6-astra', 'gpt-6.3-astra', 'gpt-5.6-terra', 'gpt-6.1-terra',
      'gpt-5.5-sol', 'gpt-5.9-astra', 'gpt-5.5-terra', 'gpt-99-luna')
}
