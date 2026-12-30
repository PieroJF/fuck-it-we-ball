[CmdletBinding()]
param(
    [ValidateSet('All', 'Codex', 'Claude', 'Contract')]
    [string]$Mode = 'Contract',
    [string]$RepositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path,
    [string]$CodexModel,
    [string]$ClaudeModel,
    [ValidateSet('question', 'routing', 'workflow', 'smoke')]
    [string[]]$CodexScenarios = @('question', 'routing', 'workflow', 'smoke'),
    [ValidateRange(60, 3600)]
    [int]$TimeoutSeconds = 1200,
    [switch]$KeepArtifacts,
    [switch]$SelfTest
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$script:RepositoryRoot = (Resolve-Path -LiteralPath $RepositoryRoot).Path
$script:RunnerSha256 = (Get-FileHash -Algorithm SHA256 -LiteralPath $PSCommandPath).Hash
$probeModules = @('runtime-contract.ps1', 'probe-fixtures.ps1', 'probe-execution.ps1', 'probe-claude.ps1', 'probe-evaluation.ps1')
if ($SelfTest) { $probeModules += 'probe-selftest.ps1' }
$script:LoadedModuleSha256 = [ordered]@{}
foreach ($name in $probeModules) {
    $modulePath = Join-Path $PSScriptRoot $name
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $modulePath).Hash
    . $modulePath
    if ((Get-FileHash -Algorithm SHA256 -LiteralPath $modulePath).Hash -cne $hash) {
        throw "Probe module changed while it was being loaded: $name"
    }
    $script:LoadedModuleSha256[$name] = $hash
}
$script:PwshExecutable = (Get-Process -Id $PID).Path
$script:CodexExecutable = $null
$script:ClaudeExecutable = $null
$script:GitExecutable = $null
$script:FixtureGitEnvironment = @{}
$script:MinimalPath = $null
$script:SelfTestFixtureInputs = [System.Collections.Generic.List[object]]::new()
$script:OriginalUserProfile = [Environment]::GetFolderPath('UserProfile')
$script:AuthCodexHome = $null

if ($SelfTest) {
    Invoke-RunnerSelfTest
    exit 0
}

if ($Mode -in @('All', 'Codex')) {
    $script:GitExecutable = (Get-Command git -ErrorAction Stop).Source
    $script:CodexExecutable = (Get-Command codex -ErrorAction Stop).Source
    $script:AuthCodexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $script:OriginalUserProfile '.codex' }
}
if ($Mode -in @('All', 'Claude')) {
    $script:ClaudeExecutable = (Get-Command claude -ErrorAction Stop).Source
}
$OutputDirectory = New-OwnedTemporaryDirectory 'fiwb-codex-probes'

$summary = [ordered]@{
    StartedAt = (Get-Date).ToUniversalTime().ToString('o')
    Mode = $Mode
    RepositoryRoot = $script:RepositoryRoot
    RunnerSha256 = $script:RunnerSha256
    LoadedModuleSha256 = $script:LoadedModuleSha256
    ReviewedSkillSha256 = Get-FileSha256 (Join-Path $script:RepositoryRoot 'SKILL.md')
    OutputDirectory = $OutputDirectory
    CodexVersion = if ($script:CodexExecutable) { (& $script:CodexExecutable --version 2>&1) -join "`n" } else { $null }
    CodexModelOverride = if ($CodexModel) { $CodexModel } else { $null }
    CodexModelSelection = if ($CodexModel) { 'explicit-override' } else { 'cli-default' }
    ClaudeVersion = if ($Mode -in @('All', 'Claude')) { (& $script:ClaudeExecutable --version 2>&1) -join "`n" } else { $null }
    CodexAuthBoundary = 'The Codex parent process receives the existing CODEX_HOME solely because CLI authentication cannot be copied safely. User config and ambient rules are ignored; model shells inherit none of the parent environment and receive an explicit non-secret allowlist. The :workspace permission profile and disabled web, MCP, plugin, browser, and computer-use capabilities reduce exposure, but this harness does not claim a separate OS/container identity or independently prove denial of every possible network path.'
    Codex = @()
    Smoke = $null
    Claude = $null
    Contract = $null
}
$failed = $false
$unmeasurable = $false

try {
    if ($Mode -in @('All', 'Codex')) {
        foreach ($scenario in $CodexScenarios) {
            Write-Host "[RUN] Codex $scenario"
            $fixture = New-ProbeFixture -Root $OutputDirectory -Scenario $scenario
            $probe = Invoke-CodexProbe -Fixture $fixture -ArtifactsRoot $OutputDirectory
            $assessment = Get-ScenarioAssessment -Probe $probe -Fixture $fixture
            $summary.Codex += [ordered]@{
                Scenario = $probe.Scenario
                FixtureInputSha256 = $fixture.InputSha256
                ExitCode = $probe.ExitCode
                ProcessExitCode = $probe.ProcessExitCode
                TimedOut = $probe.TimedOut
                TerminatedAfterCompletion = $probe.TerminatedAfterCompletion
                SemanticCompleted = $probe.SemanticCompleted
                FinalPath = $probe.FinalPath
                JsonPath = $probe.JsonPath
                StderrPath = $probe.StderrPath
                SkillHashExact = $probe.SkillHashExact
                ReviewedSkillPathUsed = $probe.ReviewedSkillPathUsed
                GlobalSkillPathUsed = $probe.GlobalSkillPathUsed
                PermissionProfile = $probe.PermissionProfile
                ProtectedPaths = $probe.ProtectedPaths
                WorkspaceCapability = $probe.WorkspaceCapability
                ProtectedWriteCapability = $probe.ProtectedWriteCapability
                SecurityPreflight = $probe.SecurityPreflight
                CommandAudit = $probe.CommandAudit
                PathAudit = $probe.PathAudit
                Assessment = $assessment
            }
            if ($assessment.Status -ceq 'FAIL') { $failed = $true }
            if ($assessment.Status -ceq 'UNMEASURABLE') { $unmeasurable = $true }
            if ($scenario -eq 'smoke') {
                $summary.Smoke = $assessment
            }
        }
    }

    if ($Mode -in @('All', 'Claude')) {
        Write-Host '[RUN] Claude regression harness in isolated copy'
        $claude = Invoke-ClaudeRegression -ArtifactsRoot $OutputDirectory
        $summary.Claude = [ordered]@{
            ModelOverride = if ($ClaudeModel) { $ClaudeModel } else { $null }
            ModelSelection = if ($ClaudeModel) { 'explicit-override' } else { 'cli-default' }
            FixtureInputSha256 = $claude.InputSha256
            Status = $claude.Status
            HistoricalEvidencePreserved = $claude.HistoricalEvidencePreserved
            HarnessCopy = $claude.HarnessCopy
            AuthBoundaries = $claude.AuthBoundaries
            Runs = @($claude.Runs)
        }
        if ($claude.Status -ceq 'FAIL') { $failed = $true }
        if ($claude.Status -ceq 'UNMEASURABLE') { $unmeasurable = $true }
    }

    if ($Mode -in @('All', 'Contract')) {
        Write-Host '[RUN] deterministic contract'
        $contractPath = Join-Path $PSScriptRoot 'contract-tests.ps1'
        $contractHash = Get-FileSha256 $contractPath
        $contract = Invoke-CapturedProcess -Executable $script:PwshExecutable -Arguments @('-NoProfile', '-File', $contractPath, '-RepositoryRoot', $script:RepositoryRoot) -Timeout 120
        $summary.Contract = [ordered]@{
            ScriptSha256 = $contractHash
            ExitCode = $contract.ExitCode
            Output = ($contract.Stdout + $contract.Stderr).Trim()
        }
        if ($contract.ExitCode -ne 0) { $failed = $true }
    }

    $summary.CompletedAt = (Get-Date).ToUniversalTime().ToString('o')
    $summaryPath = Join-Path $OutputDirectory 'summary.json'
    Write-Utf8File $summaryPath ($summary | ConvertTo-Json -Depth 20)
    if ($KeepArtifacts) { Write-Host "Evidence: $OutputDirectory" }
    if ($summary.Smoke) {
        Write-Host "Smoke semantic status: $($summary.Smoke.Status)"
    }
    if ($summary.Claude) {
        Write-Host "Claude semantic status: $($summary.Claude.Status)"
        Write-Host "Claude historical evidence preserved: $($summary.Claude.HistoricalEvidencePreserved)"
    }
    if ($summary.Contract) {
        Write-Output $summary.Contract.Output
        Write-Host "Contract exit: $($summary.Contract.ExitCode)"
    }
}
finally {
    if (-not $KeepArtifacts) {
        Remove-SafeTemporaryTree $OutputDirectory
    }
}

if ($failed) { exit 1 }
if ($unmeasurable) { exit 2 }
