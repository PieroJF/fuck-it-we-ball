[CmdletBinding()]
param(
    [string]$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path,
    [ValidateSet('Portable', 'Direct', 'Generated')]
    [string]$Profile = 'Portable',
    [string[]]$InstalledSkillPath = @()
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
. (Join-Path $PSScriptRoot 'runtime-contract.ps1')

$skillPath = Join-Path $RepositoryRoot 'SKILL.md'
$readmePath = Join-Path $RepositoryRoot 'README.md'
$skill = Get-Content -Raw -LiteralPath $skillPath
$readme = Get-Content -Raw -LiteralPath $readmePath
$results = [System.Collections.Generic.List[object]]::new()

function Add-ContractResult {
    param([string]$Name, [bool]$Passed, [string]$Requirement)

    $results.Add([pscustomobject]@{ Name = $Name; Passed = $Passed; Requirement = $Requirement })
}

function Test-StrictFrontmatter {
    param([string]$Text)

    $pattern = '\A---\r?\nname: fuck-it-we-ball\r?\ndescription: (?<value>Use when (?![^\r\n]*(?:: | #|\t))[^\r\n]{1,491})\r?\n---\r?\n'
    return [regex]::IsMatch($Text, $pattern)
}

function Test-ReadmeInvocation {
    param([string]$Text)

    return ($Text -cmatch '(?m)^Claude Code: invoke `/fuck-it-we-ball \[plan-or-work\]`\.\r?$') -and
        ($Text -cmatch '(?m)^Codex: invoke `\$fuck-it-we-ball \[plan-or-work\]`\.\r?$')
}

function Get-RuntimeAdapterText {
    param([string]$Text)

    $pattern = '(?ms)^## Runtime adapter\r?\n.*?(?=^## Phase 0\b)'
    $match = [regex]::Match($Text, $pattern)
    if ($match.Success) { return ($match.Value -replace '\r\n', "`n").TrimEnd() }
}

function Test-GeneratedSkillCopy {
    param([string]$Source, [string]$Installed)

    $frontmatter = '(?<front>---\n.*?\n---\n)'
    $canonical = [regex]::Match(($Source -replace '\r\n', "`n"), '(?s)\A' + $frontmatter + '\n?(?<body>.*)\z')
    $banner = '> Runtime: Codex — copia generada desde [^\n]+\. No editar aquí; se regenera\.\n\n'
    $generated = [regex]::Match(($Installed -replace '\r\n', "`n"), '(?s)\A' + $frontmatter + '\n' + $banner + '(?<body>.*)\z')
    if (-not $canonical.Success -or -not $generated.Success -or
        $generated.Groups['front'].Value -cne $canonical.Groups['front'].Value) { return $false }

    # The official generator inserts its banner and translates active Superpowers references.
    # Contract JSON, fenced examples, link targets and all remaining prose stay literal.
    $protected = '(?ms)^<!-- fiwb-runtime-contract:start -->$.*?^<!-- fiwb-runtime-contract:end -->$' +
        '|^ {0,3}(?<fence>(?<marker>`|~)\k<marker>{2,})[^\n]*\n.*?(?:^ {0,3}\k<fence>\k<marker>*[ \t]*$|\z)'
    $activeReference = '(?<![\w./:$<-])(?<!\]\()superpowers:(?<skill>[a-z0-9][a-z0-9-]*)(?![\w/:-]|\.\w)'
    $expectedBody = [regex]::Replace($canonical.Groups['body'].Value, $protected + '|' + $activeReference, {
        param([System.Text.RegularExpressions.Match]$Match)
        if ($Match.Groups['skill'].Success) { return '$sp-' + $Match.Groups['skill'].Value }
        return $Match.Value
    })
    return $generated.Groups['body'].Value -ceq $expectedBody
}

$expected = Get-FiWBRuntimeExpectation
$adapterText = Get-RuntimeAdapterText $skill
$differences = @(Compare-ContractValue (Get-FiWBRuntimeContract $skill) $expected)
Add-ContractResult 'runtime-contract-v2' ($differences.Count -eq 0) "Schema, key types, families, numeric floors, fallbacks and Git controls. Differences: $($differences -join ', ')"
Add-ContractResult 'runtime-contract-order' ($null -ne $adapterText -and $null -ne (Get-FiWBRuntimeContract $adapterText)) 'The sole marked contract is inside the runtime adapter before Phase 0.'

$mutations = [ordered]@{
    'tool-negated' = { param($c) $c.tools.codex.agent = 'never spawn_agent' }
    'tool-case' = { param($c) $c.tools.codex.agent = 'SPAWN_AGENT' }
    'fork' = { param($c) $c.tools.codex.fork_turns = 'all' }
    'workflow-fallback' = { param($c) $c.fallbacks.workflow_unavailable = 'never SDD' }
    'workflow-model' = { param($c) $c.tools.claude.workflow_model_required = $false }
    'agent-effort-field' = { param($c) $c.tools.claude.agent_effort_field = 'always-pass' }
    'capture-order' = { param($c) [array]::Reverse($c.git.capture) }
    'before-branch' = { param($c) $c.git.before_branch = $false }
    'auto-deploy' = { param($c) $c.git.guard_auto_deploy = $false }
    'publish-order' = { param($c) $c.git.publish = 'automatic' }
    'swap-roles' = { param($c) $c.models.codex.implementation.family = 'terra'; $c.models.codex.trivial.family = 'sol' }
    'wrong-floor' = { param($c) $c.models.codex.implementation.minimum = '5.5' }
    'floor-type' = { param($c) $c.models.codex.implementation.minimum = 5.6 }
    'parked-checkbox' = { param($c) $c.persistence.parked_checkbox = 'checked' }
    'bookkeeping' = { param($c) $c.persistence.bookkeeping_scope = 'batch-parked-tasks' }
    'deviation' = { param($c) $c.deviations.specified_approach_premise = 'park-arch-deviation' }
    'plain-question' = { param($c) $c.tools.question_formats.'plain-text' = '2-4-options' }
    'terminal' = { param($c) $c.tools.plain_text_terminal = $false }
    'missing-reviewer' = { param($c) $c.fallbacks.reviewer_unavailable = 'continue-inline' }
    'schema-type' = { param($c) $c.schema = '2' }
    'boolean-type' = { param($c) $c.git.guard_auto_deploy = 1 }
}
foreach ($name in $mutations.Keys) {
    $candidate = Get-FiWBRuntimeExpectation
    & $mutations[$name] $candidate
    Add-ContractResult "reject-$name" (@(Compare-ContractValue $candidate $expected).Count -gt 0) 'An isolated semantic mutation is rejected.'
}
$duplicateContract = $skill + "`n" + $skill
Add-ContractResult 'reject-duplicate-contract' ($null -eq (Get-FiWBRuntimeContract $duplicateContract)) 'Duplicate marked blocks cannot satisfy the contract.'

$catalog = Get-FiWBCodexFixtureCatalog
$models = Resolve-FiWBCodexModels $catalog
$newOnly = Resolve-FiWBCodexModels @('gpt-6.2-sol', 'gpt-6.3-astra', 'gpt-6.1-terra')
$numeric = Resolve-FiWBCodexModels @('gpt-5.10-sol', 'gpt-5.6-sol', 'gpt-6.10-astra', 'gpt-6.3-astra', 'gpt-5.6-terra')
$belowFloors = Resolve-FiWBCodexModels @('gpt-5.5-sol', 'gpt-5.99-astra', 'gpt-5.5-terra', 'gpt-99-luna')
$missingRole = Resolve-FiWBCodexModels @('gpt-5.6-sol', 'gpt-6-astra', 'gpt-99-luna')
Add-ContractResult 'catalog-latest-family' ($models.implementation -ceq 'gpt-6.2-sol' -and $models.judgment -ceq 'gpt-6.3-astra' -and $models.trivial -ceq 'gpt-6.1-terra') 'The latest offered model is chosen for all three roles.'
Add-ContractResult 'catalog-deprecated-floors-absent' ($newOnly.implementation -ceq $models.implementation -and $newOnly.judgment -ceq $models.judgment -and $newOnly.trivial -ceq $models.trivial) 'Old model slugs may leave the catalog.'
Add-ContractResult 'catalog-numeric-versions' ($numeric.implementation -ceq 'gpt-5.10-sol' -and $numeric.judgment -ceq 'gpt-6.10-astra' -and $numeric.trivial -ceq 'gpt-5.6-terra') 'Version components compare numerically and a model at the floor is valid.'
Add-ContractResult 'catalog-no-substitution' ($null -eq $belowFloors.implementation -and $null -eq $belowFloors.judgment -and $null -eq $belowFloors.trivial -and $missingRole.implementation -ceq 'gpt-5.6-sol' -and $missingRole.judgment -ceq 'gpt-6-astra' -and $null -eq $missingRole.trivial) 'Missing families and below-floor models remain unavailable.'

$frontmatterFixture = "---`nname: fuck-it-we-ball`ndescription: Use when an approved plan should run autonomously.`n---`n# Body"
$badFrontmatterFixture = $frontmatterFixture.Replace('name:', 'name')
Add-ContractResult 'frontmatter-valid' ((Test-StrictFrontmatter $skill) -and (Test-StrictFrontmatter $frontmatterFixture) -and -not (Test-StrictFrontmatter $badFrontmatterFixture)) 'The two-line frontmatter is valid and rejects malformed syntax.'
$badReadmeFixture = 'Do not use /fuck-it-we-ball or $fuck-it-we-ball; both are unsupported.'
Add-ContractResult 'readme-dual-invocation' ((Test-ReadmeInvocation $readme) -and -not (Test-ReadmeInvocation $badReadmeFixture)) 'The README documents both invocation tokens.'

$generatedFixtureBody = @'
## Runtime adapter
`Agent` and `spawn_agent` are available where exposed.

## Phase 0
Use `superpowers:writing-plans`.
[Reference](superpowers:docs/task.md)

~~~
superpowers:systematic-debugging
~~~

| Role | Choose it for |
| --- | --- |
| judgment | Architecture |
| implementation | Routine work |
'@
$fixtureFront = "---`nname: fuck-it-we-ball`ndescription: Use when running an approved plan.`n---`n"
$canonicalFixture = "$fixtureFront`n$generatedFixtureBody"
$fixtureBanner = '> Runtime: Codex — copia generada desde /verified/source/SKILL.md. No editar aquí; se regenera.'
$generatedBody = $generatedFixtureBody.Replace('superpowers:writing-plans', '$sp-writing-plans')
$installedFixture = "$fixtureFront`n$fixtureBanner`n`n$generatedBody"
$changedRoleFixture = $installedFixture.Replace('| judgment | Architecture |', '| implementation | Architecture |')
$changedLiteralFixture = $installedFixture.Replace('superpowers:systematic-debugging', '$sp-systematic-debugging')
$untranslatedFixture = $installedFixture.Replace('$sp-writing-plans', 'superpowers:writing-plans')
Add-ContractResult 'generated-allowed-changes' (Test-GeneratedSkillCopy $canonicalFixture $installedFixture) 'The generated banner and active namespace translation are supported.'
Add-ContractResult 'reject-generated-role-mutation' (-not (Test-GeneratedSkillCopy $canonicalFixture $changedRoleFixture)) 'The real role table after Phase 0 cannot change.'
Add-ContractResult 'reject-generated-example-mutation' (-not (Test-GeneratedSkillCopy $canonicalFixture $changedLiteralFixture)) 'A fenced example stays literal.'
Add-ContractResult 'reject-generated-missing-translation' (-not (Test-GeneratedSkillCopy $canonicalFixture $untranslatedFixture)) 'An active namespace must be translated.'

if ($Profile -eq 'Portable') {
    '[SKIP] installation checks (select Direct or Generated with explicit installed paths)'
}
else {
    if ($InstalledSkillPath.Count -eq 0) { throw '-InstalledSkillPath is required for Direct and Generated profiles.' }
    foreach ($path in $InstalledSkillPath) {
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
            Add-ContractResult "installed-$Profile" $false "Missing skill: $path"
            continue
        }
        if ($Profile -eq 'Direct') {
            $sameHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $path).Hash -ceq (Get-FileHash -Algorithm SHA256 -LiteralPath $skillPath).Hash
            Add-ContractResult 'installed-direct-parity' $sameHash "Direct copy must match source bytes: $path"
        }
        else {
            $installed = Get-Content -Raw -LiteralPath $path
            $installedContract = @(Compare-ContractValue (Get-FiWBRuntimeContract $installed) $expected)
            $matchesGenerated = $installedContract.Count -eq 0 -and (Test-GeneratedSkillCopy $skill $installed)
            Add-ContractResult 'installed-generated-document' $matchesGenerated "Generated copy differs only by the banner and active Superpowers translations: $path"
        }
    }
}

foreach ($result in $results) {
    $status = if ($result.Passed) { 'PASS' } else { 'FAIL' }
    "[$status] $($result.Name) - $($result.Requirement)"
}
$failed = @($results | Where-Object { -not $_.Passed })
"Summary: $($results.Count - $failed.Count) passed, $($failed.Count) failed, $($results.Count) total"
if ($failed.Count -gt 0) { exit 1 }
