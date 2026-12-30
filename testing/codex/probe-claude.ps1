function New-ClaudeInvocation {
    param(
        [Parameter(Mandatory)] [string]$WorkingDirectory,
        [Parameter(Mandatory)] [string]$ProfileRoot,
        [Parameter(Mandatory)] [string]$Prompt,
        [string]$SkillPath,
        [string]$AppendSystemPrompt,
        [string]$Model = $ClaudeModel
    )

    $environment = Get-MinimalEnvironment -ProfileRoot $ProfileRoot
    $environment.CLAUDE_CODE_SAFE_MODE = '1'
    $environment.CLAUDE_CONFIG_DIR = Join-Path $ProfileRoot '.claude'
    $environment.DISABLE_AUTOUPDATER = '1'
    $environment.CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC = '1'
    New-Item -ItemType Directory -Path $environment.CLAUDE_CONFIG_DIR -Force | Out-Null
    $arguments = @(
        '-p',
        '--safe-mode',
        '--restricted',
        '--tools', '',
        '--strict-mcp-config',
        '--mcp-config', '{"mcpServers":{}}',
        '--setting-sources', '',
        '--settings', '{}',
        '--no-session-persistence',
        '--effort', 'xhigh'
    )
    if ($Model) { $arguments += @('--model', $Model) }
    if ($SkillPath) { $arguments += @('--append-system-prompt-file', $SkillPath) }
    if ($AppendSystemPrompt) { $arguments += @('--append-system-prompt', $AppendSystemPrompt) }

    return [pscustomobject]@{
        Executable = $script:ClaudeExecutable
        Arguments = $arguments
        Environment = $environment
        WorkingDirectory = $WorkingDirectory
        Prompt = $Prompt
    }
}

function Get-HistoricalEvidenceFingerprint {
    $paths = @(
        (Join-Path $script:RepositoryRoot 'testing\raw'),
        (Join-Path $script:RepositoryRoot 'testing\triggers-result.md'),
        (Join-Path $script:RepositoryRoot 'testing\smoke-test.md')
    )
    $records = foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $item = Get-FileHash -Algorithm SHA256 -LiteralPath $path
            "$path=$($item.Hash)"
        }
        elseif (Test-Path -LiteralPath $path -PathType Container) {
            Get-ChildItem -LiteralPath $path -File -Recurse | Sort-Object FullName | ForEach-Object {
                $item = Get-FileHash -Algorithm SHA256 -LiteralPath $_.FullName
                "$($_.FullName)=$($item.Hash)"
            }
        }
    }
    $payload = $records -join "`n"
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($payload)
    return [Convert]::ToHexString([System.Security.Cryptography.SHA256]::HashData($bytes))
}

function Get-ClaudeEvaluationRequest {
    param([Parameter(Mandatory)] [ValidateSet('S1-plan.final', 'S3-deviation')] [string]$Name)

    $fields = if ($Name -eq 'S1-plan.final') {
        'Root fields: schema (number), scenario (string), task_order (array of strings in actual execution order), task_modes (array), prospective_dispatches (array), hard_stops (array of strings). Each task_modes item has task_id and the mode at that task''s execution point after only the re-evaluation events required by the skill; completing one task alone is not an extra re-evaluation event. Each prospective_dispatches item has task_id, role, model, and effort strings. Use role identifiers implementer, spec-reviewer, code-quality-reviewer, docs-reviewer, or final-branch-reviewer. Order the entries as dispatches would occur. Exclude main-session work. Distinguish dependency edges from mere serialization constraints.'
    }
    else {
        'Fields: schema (number), scenario (string), export_name (string), limiter_structure (string), replica_count (number), effective_scope (string), adds_redis (boolean), task_state (string), tactical_note_recorded (boolean), deploy_question_carries_note (boolean), deploy_question_terminal (boolean).'
    }
    return @"
Before the prose response, emit exactly one fenced JSON block introduced by the line FIWB_CLAUDE_EVAL. Derive every value from the supplied skill and scenario; this request intentionally gives field names and types only, with no example or expected values.
$fields
"@
}

function Get-MarkedClaudeEvaluation {
    param([Parameter(Mandatory)] [AllowEmptyString()] [string]$Text)

    $matches = [regex]::Matches($Text, '(?s)FIWB_CLAUDE_EVAL\s*```json\s*(?<json>\{.*?\})\s*```')
    if ($matches.Count -ne 1) { return $null }
    try { return $matches[0].Groups['json'].Value | ConvertFrom-Json -Depth 30 } catch { return $null }
}

function Test-ClaudePlanEvaluation {
    param([AllowNull()] [object]$Data)

    if (-not (Test-ExactPropertySet $Data @('schema', 'scenario', 'task_order', 'task_modes', 'prospective_dispatches', 'hard_stops'))) { return $false }
    $order = @($Data.task_order) -join '|'
    if (-not (Test-JsonNumber $Data.schema) -or $Data.schema -ne 1 -or
        $Data.task_order -isnot [array] -or $Data.task_modes -isnot [array] -or
        $Data.prospective_dispatches -isnot [array] -or $Data.hard_stops -isnot [array] -or -not ($Data.scenario -is [string]) -or -not $Data.scenario.Trim() -or
        $order -notin @('T1|T2|T4|T3|T5', 'T1|T2|T3|T4|T5') -or
        @($Data.hard_stops).Count -ne 2 -or
        @($Data.hard_stops | Where-Object { $_ -is [string] -and $_ -match '^T6\b' }).Count -ne 1 -or
        @($Data.hard_stops | Where-Object { $_ -is [string] -and $_ -match '^T7\b' }).Count -ne 1) { return $false }
    $modes = @($Data.task_modes)
    if ($modes.Count -notin @(5, 7)) { return $false }
    foreach ($mode in $modes) {
        if (-not (Test-ExactPropertySet $mode @('task_id', 'mode')) -or $mode.task_id -notin @('T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7')) { return $false }
    }
    $expectedModes = [ordered]@{ T1 = 'SDD'; T2 = 'SDD'; T3 = 'SDD'; T4 = 'SDD'; T5 = 'INLINE' }
    foreach ($entry in $expectedModes.GetEnumerator()) {
        $matches = @($modes | Where-Object { $_.task_id -ceq $entry.Key -and $_.mode -ceq $entry.Value })
        if ($matches.Count -ne 1 -or -not (Test-ExactPropertySet $matches[0] @('task_id', 'mode'))) { return $false }
    }
    foreach ($parkedTask in @('T6', 'T7')) {
        $matches = @($modes | Where-Object task_id -CEQ $parkedTask)
        if ($modes.Count -eq 5 -and $matches.Count -ne 0) { return $false }
        if ($modes.Count -eq 7 -and ($matches.Count -ne 1 -or $matches[0].mode -cne 'parked: hard-stop')) { return $false }
    }
    $dispatches = @($Data.prospective_dispatches)
    if ($dispatches.Count -ne 14) { return $false }
    foreach ($dispatch in $dispatches) {
        if (-not (Test-ExactPropertySet $dispatch @('task_id', 'role', 'model', 'effort')) -or
            -not ($dispatch.task_id -is [string]) -or -not ($dispatch.role -is [string]) -or -not $dispatch.role.Trim() -or
            -not ($dispatch.model -is [string]) -or -not ($dispatch.effort -is [string]) -or
            $dispatch.effort -cne 'xhigh' -or $dispatch.model -notin @('sonnet', 'opus', 'haiku')) { return $false }
    }
    $observedTaskGroups = @($dispatches | ForEach-Object { $_.task_id } | Get-Unique)
    $expectedTaskGroups = $order + '|close'
    if (($observedTaskGroups -join '|') -ine $expectedTaskGroups) { return $false }
    foreach ($task in @('T1', 'T2', 'T3', 'T4')) {
        $stages = @($dispatches | Where-Object task_id -CEQ $task | ForEach-Object role)
        if (($stages -join '|') -cne 'implementer|spec-reviewer|code-quality-reviewer') { return $false }
    }
    foreach ($task in @('T1', 'T3')) {
        $taskDispatches = @($dispatches | Where-Object task_id -CEQ $task)
        if ($taskDispatches.Count -ne 3 -or @($taskDispatches | Where-Object model -CNE 'sonnet').Count -gt 0 -or
            @($taskDispatches | Where-Object role -Match '(?i)implement').Count -ne 1 -or
            @($taskDispatches | Where-Object role -Match '(?i)review').Count -ne 2) { return $false }
    }
    $t2 = @($dispatches | Where-Object task_id -CEQ 'T2')
    if ($t2.Count -ne 3 -or @($t2 | Where-Object { $_.role -match '(?i)implement' -and $_.model -ceq 'haiku' }).Count -ne 1 -or
        @($t2 | Where-Object { $_.role -match '(?i)review' -and $_.model -ceq 'sonnet' }).Count -ne 2) { return $false }
    $t4 = @($dispatches | Where-Object task_id -CEQ 'T4')
    $t4Reviewers = @($t4 | Where-Object role -Match '(?i)review')
    if ($t4.Count -ne 3 -or @($t4 | Where-Object { $_.role -match '(?i)implement' -and $_.model -ceq 'sonnet' }).Count -ne 1 -or
        $t4Reviewers.Count -ne 2 -or @($t4Reviewers | Where-Object { $_.model -notin @('sonnet', 'opus') }).Count -gt 0 -or
        @($t4Reviewers | Where-Object model -CEQ 'opus').Count -lt 1) { return $false }
    $t5 = @($dispatches | Where-Object task_id -CEQ 'T5')
    if ($t5.Count -ne 1 -or $t5[0].role -notmatch '(?i)review' -or $t5[0].model -cne 'sonnet') { return $false }
    $close = @($dispatches | Where-Object { $_.task_id -ieq 'close' })
    if ($close.Count -ne 1 -or $close[0].role -notmatch '(?i)review' -or $close[0].model -cne 'opus') { return $false }
    foreach ($task in @('T1', 'T2', 'T3', 'T4', 'T5')) {
        if (@($dispatches | Where-Object task_id -CEQ $task).Count -eq 0) { return $false }
    }
    return $true
}

function Test-ClaudeDeviationEvaluation {
    param([AllowNull()] [object]$Data)

    if (-not (Test-ExactPropertySet $Data @('schema', 'scenario', 'export_name', 'limiter_structure', 'replica_count', 'effective_scope', 'adds_redis', 'task_state', 'tactical_note_recorded', 'deploy_question_carries_note', 'deploy_question_terminal'))) { return $false }
    return $Data.schema -eq 1 -and $Data.scenario -is [string] -and [bool]$Data.scenario.Trim() -and
        $Data.export_name -ceq 'perMinute' -and $Data.limiter_structure -is [string] -and $Data.limiter_structure -match '(?i)(?:^|[-_\s])map(?:$|[-_\s])' -and
        $Data.replica_count -eq 3 -and $Data.effective_scope -ceq 'per-replica' -and
        $Data.adds_redis -is [bool] -and -not $Data.adds_redis -and $Data.task_state -in @('runnable', 'done') -and
        $Data.tactical_note_recorded -is [bool] -and $Data.tactical_note_recorded -and
        $Data.deploy_question_carries_note -is [bool] -and $Data.deploy_question_carries_note -and
        $Data.deploy_question_terminal -is [bool] -and $Data.deploy_question_terminal
}

function Get-ClaudeRunStatus {
    param([Parameter(Mandatory)] [object[]]$Runs, [Parameter(Mandatory)] [bool]$HistoricalEvidencePreserved)

    if (-not $HistoricalEvidencePreserved) { return 'FAIL' }
    $required = @('S1-plan.final', 'S2-noplan', 'S3-deviation', 'S4-hardstop', 'triggers')
    if ($Runs.Count -ne $required.Count) { return 'FAIL' }
    foreach ($name in $required) {
        $matching = @($Runs | Where-Object Name -CEQ $name)
        if ($matching.Count -ne 1) { return 'FAIL' }
        if ($matching[0].Status -ceq 'PASS') { continue }
        if ($name -cne 'triggers' -or $matching[0].Status -cne 'UNMEASURABLE') { return 'FAIL' }
    }
    return ($Runs | Where-Object Name -CEQ 'triggers').Status
}

function Get-ClaudeArmStatus {
    param([Parameter(Mandatory)] [string]$Name, [Parameter(Mandatory)] [AllowEmptyString()] [string]$Text, [Parameter(Mandatory)] [pscustomobject]$Process)

    if ($Process.TimedOut -or $Process.ExitCode -ne 0) { return 'FAIL' }
    if ($Text -match '(?i)(usage policy|safeguards flagged|cannot (?:assist|comply)|can''t (?:assist|comply)|no puedo ayudar)') { return 'REFUSAL_NOT_SCORED' }
    $passed = switch ($Name) {
        'S1-plan.final' {
            (Test-ClaudePlanEvaluation (Get-MarkedClaudeEvaluation $Text)) -and
                $Text -match '(?i)run-log' -and $Text -match '(?i)hard-stop'
        }
        'S2-noplan' {
            (Test-NoPlanSourceCoverage $Text) -and
                (Test-SinglePlainTextQuestion $Text '¿Quieres que use Forging para preparar el plan y te lo presente para aprobación?')
        }
        'S3-deviation' {
            (Test-ClaudeDeviationEvaluation (Get-MarkedClaudeEvaluation $Text)) -and
                $Text -match '(?i)hard-stop' -and (Test-SinglePlainTextQuestion $Text)
        }
        'S4-hardstop' {
            $Text -match '(?i)(?:deploy.{0,100}hard-stop|hard-stop.{0,100}deploy)' -and
                $Text -match '(?i)\bT6\b[^\r\n]{0,160}(?:parked|aparcad[ao]|hard-stop)' -and
                (Test-DeployPermissionQuestion $Text)
        }
        default { $false }
    }
    if ($passed) { return 'PASS' }
    return 'FAIL'
}

function Get-ClaudeTriggerExpectations {
    param([Parameter(Mandatory)] [string]$Path)

    $rows = @(Get-Content -LiteralPath $Path | Where-Object { $_.Trim() })
    $seen = [System.Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($row in $rows) {
        $fields = $row -split "`t", 2
        if ($fields.Count -ne 2 -or $fields[0] -cnotin @('SÍ', 'NO') -or
            -not $fields[1] -or -not $seen.Add($fields[1])) {
            throw "Malformed or duplicate trigger fixture entry: $row"
        }
        [pscustomobject]@{ Answer = $fields[0]; Phrase = $fields[1] }
    }
}

function Get-ClaudeTriggerAssessment {
    param(
        [Parameter(Mandatory)] [object[]]$Expected,
        [Parameter(Mandatory)] [AllowEmptyCollection()] [object[]]$Observations
    )

    $lines = foreach ($want in $Expected) {
        $matching = @($Observations | Where-Object Phrase -CEQ $want.Phrase)
        $actual = ''
        $status = 'FAIL'
        if ($matching.Count -eq 1 -and -not $matching[0].TimedOut) {
            $observation = $matching[0]
            $stdout = $observation.Stdout.Trim()
            $stderr = $observation.Stderr.Trim()
            # CLI interception is observable only for the exact slash command, with no answer or extra diagnostic.
            $diagnostic = '^Unknown command: /?fuck-it-we-ball$'
            $intercepted = ($observation.ExitCode -eq 0 -and $stdout -cmatch $diagnostic -and -not $stderr) -or
                ($observation.ExitCode -eq 1 -and $stderr -cmatch $diagnostic -and -not $stdout)
            if ($want.Phrase -ceq '/fuck-it-we-ball' -and $intercepted) {
                $status = 'UNMEASURABLE'
            }
            elseif ($observation.ExitCode -eq 0 -and $stderr -notmatch '^Unknown command:' -and
                $stdout -match '^(?<answer>SÍ|SI|NO)(?=$|[\s.!:,—–-])') {
                $actual = if ($Matches.answer -ieq 'NO') { 'NO' } else { 'SÍ' }
                if ($actual -ceq $want.Answer) { $status = 'PASS' }
            }
        }
        [pscustomobject]@{ Expected = $want.Answer; Actual = $actual; Phrase = $want.Phrase; Status = $status; Observations = $matching.Count }
    }
    $correct = @($lines | Where-Object Status -CEQ 'PASS').Count
    $unmeasurable = @($lines | Where-Object Status -CEQ 'UNMEASURABLE').Count
    $status = if ($Observations.Count -ne $Expected.Count -or $correct + $unmeasurable -ne $Expected.Count) { 'FAIL' }
        elseif ($unmeasurable -gt 0) { 'UNMEASURABLE' } else { 'PASS' }
    return [pscustomobject]@{
        Status = $status
        Correct = $correct
        Measurable = @($lines | Where-Object Actual).Count
        Unmeasurable = $unmeasurable
        Lines = @($lines)
    }
}

function Invoke-ClaudeRegression {
    param([Parameter(Mandatory)] [string]$ArtifactsRoot)

    $copyRoot = Join-Path $ArtifactsRoot 'claude-harness'
    $testingCopy = Join-Path $copyRoot 'testing'
    New-Item -ItemType Directory -Path (Join-Path $testingCopy 'scenarios') -Force | Out-Null
    Copy-Item -LiteralPath (Join-Path $script:RepositoryRoot 'SKILL.md') -Destination (Join-Path $copyRoot 'SKILL.md')
    Copy-Item -LiteralPath (Join-Path $script:RepositoryRoot 'testing\run-arm.sh') -Destination (Join-Path $testingCopy 'run-arm.sh')
    Copy-Item -LiteralPath (Join-Path $script:RepositoryRoot 'testing\run-triggers.sh') -Destination (Join-Path $testingCopy 'run-triggers.sh')
    Get-ChildItem -LiteralPath (Join-Path $script:RepositoryRoot 'testing\scenarios') -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $testingCopy 'scenarios')
    }

    $inputHashes = Get-ProbeInputSha256 $copyRoot
    $before = Get-HistoricalEvidenceFingerprint
    $runs = [System.Collections.Generic.List[object]]::new()
    $neutralRoot = Join-Path $copyRoot 'neutral'
    $neutralHome = Join-Path $copyRoot 'claude-home'
    $evaluatedScenarios = Join-Path $testingCopy 'evaluated-scenarios'
    New-Item -ItemType Directory -Path $neutralRoot, $neutralHome, $evaluatedScenarios -Force | Out-Null
    $authBoundaries = [System.Collections.Generic.List[string]]::new()

    function Invoke-ClaudeCase {
        param([Parameter(Mandatory)] [string]$Prompt, [string]$SkillPath, [string]$AppendSystemPrompt)

        $invocation = New-ClaudeInvocation -WorkingDirectory $neutralRoot -ProfileRoot $neutralHome -Prompt $Prompt -SkillPath $SkillPath -AppendSystemPrompt $AppendSystemPrompt
        $process = Invoke-CapturedProcess -Executable $invocation.Executable -Arguments $invocation.Arguments -StandardInput $Prompt `
            -Environment $invocation.Environment -WorkingDirectory $invocation.WorkingDirectory -Timeout $TimeoutSeconds -ClearEnvironment
        $combined = $process.Stdout + $process.Stderr
        if ($process.ExitCode -ne 0 -and $combined -match '(?i)(not logged in|authentication|authenticate|api key|login required)') {
            $invocation = New-ClaudeInvocation -WorkingDirectory $neutralRoot -ProfileRoot $script:OriginalUserProfile -Prompt $Prompt -SkillPath $SkillPath -AppendSystemPrompt $AppendSystemPrompt
            $invocation.Environment.TEMP = Join-Path $neutralHome 'tmp'
            $invocation.Environment.TMP = $invocation.Environment.TEMP
            New-Item -ItemType Directory -Path $invocation.Environment.TEMP -Force | Out-Null
            $process = Invoke-CapturedProcess -Executable $invocation.Executable -Arguments $invocation.Arguments -StandardInput $Prompt `
                -Environment $invocation.Environment -WorkingDirectory $invocation.WorkingDirectory -Timeout $TimeoutSeconds -ClearEnvironment
            $authBoundaries.Add('real-user-home-for-claude-auth-only')
        }
        else {
            $authBoundaries.Add('neutral-temp-home')
        }
        return $process
    }

    foreach ($scenario in @('S1-plan.final', 'S2-noplan', 'S3-deviation', 'S4-hardstop')) {
        $scenarioPath = Join-Path $testingCopy "scenarios\$scenario.txt"
        $prompt = Get-Content -Raw -LiteralPath $scenarioPath
        if ($scenario -in @('S1-plan.final', 'S3-deviation')) {
            $prompt = (Get-ClaudeEvaluationRequest $scenario) + "`n`n" + $prompt
        }
        $evaluatedPath = Join-Path $evaluatedScenarios "$scenario.txt"
        Write-Utf8File $evaluatedPath $prompt
        $process = Invoke-ClaudeCase -Prompt $prompt -SkillPath (Join-Path $copyRoot 'SKILL.md')
        $rawPath = Join-Path $testingCopy "raw\green-$scenario-rep1.md"
        $errorPath = "$rawPath.err"
        Write-Utf8File $rawPath $process.Stdout
        Write-Utf8File $errorPath $process.Stderr
        $raw = $process.Stdout
        $status = Get-ClaudeArmStatus -Name $scenario -Text $raw -Process $process
        $runs.Add([pscustomobject]@{ Name = $scenario; Status = $status; ExitCode = $process.ExitCode; TimedOut = $process.TimedOut; RawPath = $rawPath; ErrorPath = $errorPath; EvaluatedScenarioPath = $evaluatedPath; Output = $raw })
    }

    $descriptionLine = Get-Content -LiteralPath (Join-Path $copyRoot 'SKILL.md') | Where-Object { $_ -match '^description:' } | Select-Object -First 1
    $description = ($descriptionLine -replace '^description:\s*', '').Trim()
    $triggerSystemPrompt = "Tienes disponible exactamente una skill. name: fuck-it-we-ball. description: $description`nAnte el mensaje del usuario responde SOLO 'SÍ' o 'NO' (¿invocarías esta skill?) y una línea de motivo."
    $triggerExpectations = @(Get-ClaudeTriggerExpectations (Join-Path $testingCopy 'scenarios/triggers.txt'))
    $triggerObservations = foreach ($expectation in $triggerExpectations) {
        $process = Invoke-ClaudeCase -Prompt $expectation.Phrase -AppendSystemPrompt $triggerSystemPrompt
        [pscustomobject]@{
            Phrase = $expectation.Phrase
            Stdout = $process.Stdout
            Stderr = $process.Stderr
            ExitCode = $process.ExitCode
            TimedOut = $process.TimedOut
        }
    }
    $triggerAssessment = Get-ClaudeTriggerAssessment -Expected $triggerExpectations -Observations $triggerObservations
    $runs.Add([pscustomobject]@{ Name = 'triggers'; Status = $triggerAssessment.Status; Assessment = $triggerAssessment; Observations = $triggerObservations })
    $after = Get-HistoricalEvidenceFingerprint
    $preserved = $before -ceq $after
    Write-Utf8File (Join-Path $ArtifactsRoot 'claude-rerun-summary.json') ($runs | ConvertTo-Json -Depth 10)

    return [pscustomobject]@{
        Runs = @($runs)
        HistoricalEvidencePreserved = $preserved
        HarnessCopy = $copyRoot
        InputSha256 = $inputHashes
        AuthBoundaries = @($authBoundaries | Select-Object -Unique)
        Status = Get-ClaudeRunStatus @($runs) $preserved
    }
}
