[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('workspace', 'inputs', 'app_shell', 'language', 'teach', IgnoreCase = $false)]
    [string]$Kind
)

$ErrorActionPreference = 'Stop'

switch -CaseSensitive ($Kind) {
    'workspace' {
        $spec = [pscustomobject]@{
            ScriptBase = 'verify_workspace_ui.py'
            SuccessMarker = 'WORKSPACE_UI_OK'
            CheckMarkers = @('WORKSPACE_UI_CHECK')
            FailureMarkers = @('WORKSPACE_UI_FAIL')
        }
    }
    'inputs' {
        $spec = [pscustomobject]@{
            ScriptBase = 'verify_inputs_ui.py'
            SuccessMarker = 'INPUTS_UI_OK'
            CheckMarkers = @('INPUTS_UI_CHECK')
            FailureMarkers = @('INPUTS_UI_FAIL')
        }
    }
    'app_shell' {
        $spec = [pscustomobject]@{
            ScriptBase = 'verify_app_shell_ui.py'
            SuccessMarker = 'APP_SHELL_UI_OK'
            CheckMarkers = @('APP_SHELL_UI_CHECK')
            FailureMarkers = @('APP_SHELL_UI_FAIL', 'APP_SHELL_UI_FAILED')
        }
    }
    'language' {
        $spec = [pscustomobject]@{
            ScriptBase = 'verify_language_ui.py'
            SuccessMarker = 'LANGUAGE_UI_OK'
            CheckMarkers = @('LANGUAGE_UI_CHECK')
            FailureMarkers = @('LANGUAGE_UI_FAIL', 'LANGUAGE_UI_FAILED')
        }
    }
    'teach' {
        $spec = [pscustomobject]@{
            ScriptBase = 'verify_teach_ui.py'
            SuccessMarker = 'TEACH_UI_OK'
            CheckMarkers = @()
            FailureMarkers = @('TEACH_UI_FAILED')
        }
    }
    default {
        throw 'Unsupported hosted UI check.'
    }
}

$scriptBase = [string]$spec.ScriptBase
$allowedMarkers = @($spec.CheckMarkers) + @($spec.FailureMarkers)
$markerAlternation = (@($allowedMarkers | ForEach-Object { [regex]::Escape([string]$_) }) -join '|')
$diagnosticPattern = '^(?<marker>' + $markerAlternation + ') stage=(?<stage>[A-Za-z0-9_]{1,64}) code=(?<code>[A-Za-z0-9_]{1,64}) line=(?<line>[1-9][0-9]{0,5})$'
# OpenAI-Codex_SourceCode05: keep the app shell driver vocabulary aligned with verify_app_shell_ui.py.
$driverLinePattern = '(?:0|[1-9][0-9]{0,5})'
$driverDiagnosticPattern = (
    '\AAPP_SHELL_UI_FAILED stage=DRIVER code=UNEXPECTED_DRIVER_EXCEPTION line=(?<line>' + $driverLinePattern + ')' +
    ' module=(?<module>verify_app_shell_ui|verify_shell_common|tkinter|ttk|desktop_shell|display_language_ui|learning_workspace_ui|monitor_ui|scope_preview|training_ui|update_ui|visual_play|other)' +
    ' exception_kind=(?<exception_kind>AssertionError|AttributeError|IndexError|KeyError|NameError|OSError|RuntimeError|TypeError|ValueError|TclError|other)' +
    ' phase=(?<phase>STARTUP|NATIVE_CAPTURE|HOME|HOME_STEPS|SETTINGS_LAYOUT|SETTINGS_LOCALES|UPDATE_REFUSAL|MONITOR|TEACH|IMITATE|AI_ASSIST|AI_REQUEST_REVIEW|PROVIDER_DIALOG|LEARNING_DATA|HOME_RETURN|SHUTDOWN)' +
    ' caller_line=(?<caller_line>' + $driverLinePattern + ') inner_line=\k<line>\z'
)

# OpenAI-Codex_SourceCode05: keep the Settings diagnostic vocabulary aligned with verify_shell_common.py.
$settingsFocusOffset = '(?:0|-?[1-9][0-9]{0,4})'
$settingsFocusSize = '(?:0|[1-9][0-9]{0,4})'
$settingsFocusPair = $settingsFocusSize + ',' + $settingsFocusSize
$settingsFocusDiagnosticPattern = (
    '\ASHELL_SETTINGS_FOCUS_FAILED code=(?<code>TAB_FOCUSED_DISABLED_OR_CLIPPED|TAB_MANUAL_UPDATE_CLIPPED|TAB_DID_NOT_SCROLL_TO_CONTROL)' +
    ' control=(?<control>SAVE|CLOSE|MANUAL_UPDATES|DISPLAY_LANGUAGE|AUTO_UPDATES)' +
    ' blocker=(?<blocker>DISABLED|CANVAS|DIALOG|PANEL|PREFERENCES|BODY|FOOTER|ANCESTOR|SCROLL)' +
    ' phase=(?<phase>NORMAL|DISABLED_FIXTURE) locale=(?<locale>en-US|en-GB|zh-HK|zh-TW|zh-CN|other)' +
    ' scale_pct=(?<scale>0|[1-9][0-9]{0,3}) client_wh=(?<client>' + $settingsFocusPair + ')' +
    ' control_xywh=(?<geometry>' + $settingsFocusOffset + ',' + $settingsFocusOffset + ',' + $settingsFocusPair + ')' +
    ' ancestor_wh=(?<ancestor>' + $settingsFocusPair + ') inset=(?<inset>0|[1-9][0-9]{0,3}) depth=(?<depth>0|[1-9][0-9]?)\z'
)

$workspaceDiagnosticPattern = '\AWORKSPACE_UI_FAIL:(?<code>[A-Za-z0-9_]{1,64}):line=(?<line>[1-9][0-9]{0,5})\z'
$captureFramePattern = '(?:baseline|masked)=[1-9][0-9]{0,4}x[1-9][0-9]{0,4}:(?:RGB:all-black=(?:true|false)|other:all-black=not-applicable)'
$captureVariantResultPattern = '(?:match|black|different|error|skipped):dispatch=(?:ok|failed|error|not-called):flush=(?:ok|failed|error|not-called):calls=(?:none|one|multiple)'
$captureDiagnosticPattern = '\AAPP_SHELL_UI_CAPTURE_DIAGNOSTIC attempts=baseline=(?:started|returned|rejected|failed),masked=(?:not-reached|started|returned|rejected|failed) frames=(?:none|' + $captureFramePattern + '(?:,' + $captureFramePattern + ')?)(?: variants=flags1=' + $captureVariantResultPattern + ',wmprintclient=' + $captureVariantResultPattern + ')?\z'

function Stop-HostedUiCheck {
    param(
        [Parameter(Mandatory)][string]$Stage,
        [Parameter(Mandatory)][string]$Code,
        [int]$LineNumber = 0
    )

    if ($Stage -cnotmatch '\A[A-Za-z0-9_]{1,64}\z') { $Stage = 'unknown' }
    if ($Code -cnotmatch '\A[A-Za-z0-9_]{1,64}\z') { $Code = 'unclassified' }
    if ($LineNumber -lt 0 -or $LineNumber -gt 999999) { $LineNumber = 0 }
    $safeDiagnostic = "$($spec.FailureMarkers[0]) stage=$Stage code=$Code file=$scriptBase line=$LineNumber"
    try {
        if (-not [string]::IsNullOrWhiteSpace($env:GITHUB_STEP_SUMMARY)) {
            Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value ("- " + $safeDiagnostic) -Encoding utf8 -ErrorAction Stop
        }
    } catch {
    }
    Write-Output $safeDiagnostic
    exit 1
}

try {
    if ($env:GITHUB_REPOSITORY -cne 'KingsleyHK0323/ShadowPlayer' -or $env:GITHUB_REF -cne 'refs/heads/Source_Code') {
        Stop-HostedUiCheck -Stage 'preflight' -Code 'invalid_target'
    }
    if ($env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or $env:RUNNER_OS -cne 'Windows') {
        Stop-HostedUiCheck -Stage 'preflight' -Code 'invalid_runner'
    }
    if ($env:SHADOWPLAYER_HOSTED_UI -cne '1') {
        Stop-HostedUiCheck -Stage 'preflight' -Code 'missing_test_mode'
    }
    if ($env:GITHUB_RUN_ID -cnotmatch '\A[1-9][0-9]*\z' -or $env:GITHUB_RUN_ATTEMPT -cnotmatch '\A[1-9][0-9]*\z') {
        Stop-HostedUiCheck -Stage 'preflight' -Code 'invalid_run_identity'
    }
    if ([string]::IsNullOrWhiteSpace($env:RUNNER_TEMP) -or [string]::IsNullOrWhiteSpace($env:GITHUB_WORKSPACE)) {
        Stop-HostedUiCheck -Stage 'preflight' -Code 'missing_runner_path'
    }

    $python = $env:SHADOWPLAYER_PYTHON
    if ([string]::IsNullOrWhiteSpace($python) -or -not (Test-Path -LiteralPath $python -PathType Leaf)) {
        Stop-HostedUiCheck -Stage 'preflight' -Code 'missing_python'
    }

    $profileName = 'shadowplayer-hosted-ui-' + $Kind + '-' + $env:GITHUB_RUN_ID + '-' + $env:GITHUB_RUN_ATTEMPT
    try {
        $profilePath = [IO.Path]::GetFullPath((Join-Path $env:RUNNER_TEMP $profileName))
    } catch {
        Stop-HostedUiCheck -Stage 'profile' -Code 'invalid_path'
    }
    if (Test-Path -LiteralPath $profilePath) {
        Stop-HostedUiCheck -Stage 'profile' -Code 'profile_exists'
    }

    $appDataPath = Join-Path $profilePath 'AppData\Roaming'
    $localAppDataPath = Join-Path $profilePath 'AppData\Local'
    $tempPath = Join-Path $profilePath 'Temp'
    try {
        [void][IO.Directory]::CreateDirectory($profilePath)
        [void][IO.Directory]::CreateDirectory($appDataPath)
        [void][IO.Directory]::CreateDirectory($localAppDataPath)
        [void][IO.Directory]::CreateDirectory($tempPath)
    } catch {
        Stop-HostedUiCheck -Stage 'profile' -Code 'create_failed'
    }

    $env:USERPROFILE = $profilePath
    $env:APPDATA = $appDataPath
    $env:LOCALAPPDATA = $localAppDataPath
    $env:TEMP = $tempPath
    $env:TMP = $tempPath
    $env:HOME = $profilePath

    $testPath = Join-Path $env:GITHUB_WORKSPACE ('tests/python/integration/' + $scriptBase)
    if (-not (Test-Path -LiteralPath $testPath -PathType Leaf)) {
        Stop-HostedUiCheck -Stage 'preflight' -Code 'missing_script'
    }

    $output = @()
    $inputsStdout = @()
    $inputsStderr = @()
    $testExitCode = 1
    try {
        if ($Kind -ceq 'inputs') {
            # OpenAI-Codex_GitHubREPOManager01
            # Keep the direction receipt separate from native stderr.
            $startInfo = [Diagnostics.ProcessStartInfo]::new()
            $startInfo.FileName = $python
            $startInfo.UseShellExecute = $false
            $startInfo.RedirectStandardOutput = $true
            $startInfo.RedirectStandardError = $true
            foreach ($argument in @('-I', '-B', $testPath)) {
                $startInfo.ArgumentList.Add($argument)
            }
            $testProcess = [Diagnostics.Process]::Start($startInfo)
            try {
                $stdoutTask = $testProcess.StandardOutput.ReadToEndAsync()
                $stderrTask = $testProcess.StandardError.ReadToEndAsync()
                $testProcess.WaitForExit()
                $testExitCode = $testProcess.ExitCode
                $inputsStdout = @($stdoutTask.GetAwaiter().GetResult() -split '\r?\n')
                $inputsStderr = @($stderrTask.GetAwaiter().GetResult() -split '\r?\n')
                $output = $inputsStdout + $inputsStderr
            } finally {
                try {
                    if (-not $testProcess.HasExited) { $testProcess.Kill($true) }
                } finally {
                    $testProcess.Dispose()
                }
            }
        } else {
            $output = @(& $python -I -B $testPath 2>&1)
            $testExitCode = $LASTEXITCODE
            if ($null -eq $testExitCode) { $testExitCode = 1 }
        }
    } catch {
        $testExitCode = 1
    }

    $safeFailure = $null
    $safeCheck = $null
    $safeCaptureDiagnostic = $null
    $safeSettingsFocusDiagnostic = $null
    $settingsFocusCount = 0
    $isSettingsLayoutFailure = $false
    foreach ($item in $output) {
        if ($Kind -ceq 'workspace') {
            $workspaceMatch = [regex]::Match([string]$item, $workspaceDiagnosticPattern)
            if ($workspaceMatch.Success) {
                if ($null -eq $safeFailure) {
                    $safeFailure = "$($spec.FailureMarkers[0]) stage=workspace code=$($workspaceMatch.Groups['code'].Value) file=$scriptBase line=$([int]$workspaceMatch.Groups['line'].Value)"
                }
                continue
            }
        }
        if ($Kind -ceq 'app_shell' -and $null -eq $safeFailure) {
            $driverMatch = [regex]::Match([string]$item, $driverDiagnosticPattern)
            if ($driverMatch.Success) {
                $lineNumber = [int]$driverMatch.Groups['line'].Value
                $callerLine = [int]$driverMatch.Groups['caller_line'].Value
                $module = $driverMatch.Groups['module'].Value
                $exceptionKind = $driverMatch.Groups['exception_kind'].Value
                $phase = $driverMatch.Groups['phase'].Value
                $isSettingsLayoutFailure = $module -ceq 'verify_shell_common' -and
                    $phase -cin @('SETTINGS_LAYOUT', 'SETTINGS_LOCALES')
                $safeFailure = (
                    "APP_SHELL_UI_FAILED stage=DRIVER code=UNEXPECTED_DRIVER_EXCEPTION file=$scriptBase line=$lineNumber" +
                    " module=$module exception_kind=$exceptionKind phase=$phase caller_line=$callerLine inner_line=$lineNumber"
                )
                continue
            }
        }
        if ($Kind -ceq 'app_shell' -and $null -eq $safeCaptureDiagnostic) {
            $captureMatch = [regex]::Match([string]$item, $captureDiagnosticPattern)
            if ($captureMatch.Success) {
                $safeCaptureDiagnostic = [string]$item
                continue
            }
        }
        if ($Kind -ceq 'app_shell') {
            $settingsFocusMatch = [regex]::Match([string]$item, $settingsFocusDiagnosticPattern)
            if ($settingsFocusMatch.Success) {
                $settingsFocusCount++
                if ($settingsFocusCount -eq 1) {
                    $fields = $settingsFocusMatch.Groups
                    $safeSettingsFocusDiagnostic = (
                        "SHELL_SETTINGS_FOCUS_FAILED code=$($fields['code'].Value) control=$($fields['control'].Value)" +
                        " blocker=$($fields['blocker'].Value) phase=$($fields['phase'].Value) locale=$($fields['locale'].Value)" +
                        " scale_pct=$($fields['scale'].Value) client_wh=$($fields['client'].Value)" +
                        " control_xywh=$($fields['geometry'].Value) ancestor_wh=$($fields['ancestor'].Value)" +
                        " inset=$($fields['inset'].Value) depth=$($fields['depth'].Value)"
                    )
                }
                continue
            }
        }
        $match = [regex]::Match([string]$item, $diagnosticPattern)
        if (-not $match.Success) { continue }
        $marker = $match.Groups['marker'].Value
        $lineNumber = [int]$match.Groups['line'].Value
        $record = "$marker stage=$($match.Groups['stage'].Value) code=$($match.Groups['code'].Value) file=$scriptBase line=$lineNumber"
        if ($spec.FailureMarkers -ccontains $marker) {
            if ($null -eq $safeFailure) { $safeFailure = $record }
        } elseif ($spec.CheckMarkers -ccontains $marker) {
            if ($null -eq $safeCheck) { $safeCheck = $record }
        }
    }

    if ($testExitCode -ne 0 -or $null -ne $safeFailure) {
        if ($null -ne $safeFailure) {
            $safeDiagnostic = $safeFailure
        } elseif ($testExitCode -ne 0 -and $null -ne $safeCheck) {
            $safeDiagnostic = $safeCheck
        } else {
            $tracePattern = '^\s*File ".*[\\/]' + [regex]::Escape($scriptBase) + '", line (?<line>[1-9][0-9]{0,5})(?:, in [A-Za-z0-9_<>]+)?\s*$'
            $traceLine = 0
            foreach ($item in $output) {
                $traceMatch = [regex]::Match([string]$item, $tracePattern)
                if ($traceMatch.Success) { $traceLine = [int]$traceMatch.Groups['line'].Value }
            }
            $safeDiagnostic = "$($spec.FailureMarkers[0]) stage=process_exit code=nonzero file=$scriptBase line=$traceLine"
        }
        try {
            Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value ("- " + $safeDiagnostic) -Encoding utf8 -ErrorAction Stop
        } catch {
        }
        Write-Output $safeDiagnostic
        if ($Kind -ceq 'app_shell' -and $isSettingsLayoutFailure -and $settingsFocusCount -eq 1) {
            try {
                Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value ("- " + $safeSettingsFocusDiagnostic) -Encoding utf8 -ErrorAction Stop
            } catch {
            }
            Write-Output $safeSettingsFocusDiagnostic
        }
        if ($Kind -ceq 'app_shell' -and $null -ne $safeCaptureDiagnostic) {
            try {
                Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value ("- " + $safeCaptureDiagnostic) -Encoding utf8 -ErrorAction Stop
            } catch {
            }
            Write-Output $safeCaptureDiagnostic
        }
        exit 1
    }

    $markerCount = @($output | Where-Object { [string]$_ -ceq $spec.SuccessMarker }).Count
    if ($markerCount -ne 1) {
        Stop-HostedUiCheck -Stage 'marker_count' -Code 'unexpected_count'
    }

    $safeSuccessLines = @("$($spec.SuccessMarker) file=$scriptBase")
    if ($Kind -ceq 'inputs') {
        $directionMarker = 'DIRECTION_PROBE_OK action=LEFT received=1'
        $directionPrefix = 'DIRECTION_PROBE_OK'
        $stderrReceipts = @($inputsStderr | Where-Object {
            ([string]$_).TrimStart().StartsWith($directionPrefix, [StringComparison]::Ordinal)
        })
        if ($stderrReceipts.Count -ne 0) {
            Stop-HostedUiCheck -Stage 'direction_probe' -Code 'unexpected_stderr'
        }
        $stdoutReceipts = @($inputsStdout | Where-Object {
            ([string]$_).TrimStart().StartsWith($directionPrefix, [StringComparison]::Ordinal)
        })
        if ($stdoutReceipts.Count -ne 1) {
            Stop-HostedUiCheck -Stage 'direction_probe' -Code 'unexpected_count'
        }
        if ([string]$stdoutReceipts[0] -cne $directionMarker) {
            Stop-HostedUiCheck -Stage 'direction_probe' -Code 'invalid_format'
        }
        $safeSuccessLines += $directionMarker

        # OpenAI-Codex_SourceCode03: accept the synthetic joystick receipt only on stdout.
        $joystickMarker = 'JOYSTICK_CHECK_UI_OK synthetic=1'
        $joystickPrefix = 'JOYSTICK_CHECK_UI_OK'
        $joystickStderrReceipts = @($inputsStderr | Where-Object {
            ([string]$_).IndexOf($joystickPrefix, [StringComparison]::OrdinalIgnoreCase) -ge 0
        })
        if ($joystickStderrReceipts.Count -ne 0) {
            Stop-HostedUiCheck -Stage 'joystick_check' -Code 'unexpected_stderr'
        }
        $joystickStdoutReceipts = @($inputsStdout | Where-Object {
            ([string]$_).IndexOf($joystickPrefix, [StringComparison]::OrdinalIgnoreCase) -ge 0
        })
        if ($joystickStdoutReceipts.Count -ne 1) {
            Stop-HostedUiCheck -Stage 'joystick_check' -Code 'unexpected_count'
        }
        if (-not [string]::Equals([string]$joystickStdoutReceipts[0], $joystickMarker, [StringComparison]::Ordinal)) {
            Stop-HostedUiCheck -Stage 'joystick_check' -Code 'invalid_format'
        }
        $safeSuccessLines += $joystickMarker
    }
    if ($Kind -ceq 'app_shell') {
        # OpenAI-Codex_SourceCode02: publish only one bounded timing record from a successful shell run.
        $timingLines = @($output | Where-Object {
            ([string]$_).StartsWith('APP_SHELL_UI_TIMING', [StringComparison]::Ordinal)
        })
        if ($timingLines.Count -ne 1) {
            Stop-HostedUiCheck -Stage 'timing' -Code 'unexpected_count'
        }
        if ($timingLines[0] -isnot [string]) {
            Stop-HostedUiCheck -Stage 'timing' -Code 'invalid_format'
        }
        $phasePattern = '(?:0|[1-9][0-9]{0,4})'
        $timingPattern = '\AAPP_SHELL_UI_TIMING layout_ms=(?<layout>' + $phasePattern +
            ') locales_ms=(?<locales>' + $phasePattern + ') total_ms=(?<total>' + $phasePattern + ')\z'
        $timingMatch = [regex]::Match($timingLines[0], $timingPattern)
        if (-not $timingMatch.Success) {
            Stop-HostedUiCheck -Stage 'timing' -Code 'invalid_format'
        }
        $layoutMs = [int]$timingMatch.Groups['layout'].Value
        $localesMs = [int]$timingMatch.Groups['locales'].Value
        $totalMs = [int]$timingMatch.Groups['total'].Value
        if ($layoutMs -ge 20000 -or $localesMs -ge 20000 -or $totalMs -ge 90000 -or
            ($layoutMs + $localesMs) -gt $totalMs) {
            Stop-HostedUiCheck -Stage 'timing' -Code 'invalid_bounds'
        }
        $safeSuccessLines += "WINDOWS_APP_SHELL_TIMING_OK layout_ms=$layoutMs locales_ms=$localesMs total_ms=$totalMs"
    }
    if ($Kind -ceq 'teach') {
        # OpenAI-Codex_SourceCode01: publish only the bounded synthetic timing fields.
        $timingLines = @($output | Where-Object {
            ([string]$_).StartsWith('TEACH_UI_TIMING', [StringComparison]::Ordinal)
        })
        if ($timingLines.Count -ne 1) {
            Stop-HostedUiCheck -Stage 'timing' -Code 'unexpected_count'
        }
        $timingPattern = '\ATEACH_UI_TIMING synthetic=1 zip_roundtrip=1 first_imitation_ms=(?<first>[1-9][0-9]{0,5}) roundtrip_ms=(?<total>[1-9][0-9]{0,5})\z'
        $timingMatch = [regex]::Match([string]$timingLines[0], $timingPattern)
        if (-not $timingMatch.Success) {
            Stop-HostedUiCheck -Stage 'timing' -Code 'invalid_format'
        }
        $firstImitationMs = [int]$timingMatch.Groups['first'].Value
        $roundtripMs = [int]$timingMatch.Groups['total'].Value
        if ($firstImitationMs -gt $roundtripMs -or $roundtripMs -ge 300000) {
            Stop-HostedUiCheck -Stage 'timing' -Code 'invalid_bounds'
        }
        $safeSuccessLines += "WINDOWS_TEACH_TIMING_OK synthetic=1 zip_roundtrip=1 first_imitation_ms=$firstImitationMs roundtrip_ms=$roundtripMs"

        # OpenAI-Codex_SourceCode01: publish only the known supplementary Teach result.
        $reviewMarker = 'TEACH_REVIEW_LAYOUT_OK synthetic=1 cases=2 cancellation_preserved=1'
        $reviewLines = @($output | Where-Object {
            ([string]$_).StartsWith('TEACH_REVIEW_LAYOUT_OK', [StringComparison]::Ordinal)
        })
        if ($reviewLines.Count -ne 1) {
            Stop-HostedUiCheck -Stage 'teach_review' -Code 'unexpected_count'
        }
        if (-not [string]::Equals([string]$reviewLines[0], $reviewMarker, [StringComparison]::Ordinal)) {
            Stop-HostedUiCheck -Stage 'teach_review' -Code 'invalid_format'
        }
        $safeSuccessLines += $reviewMarker
    }
    # OpenAI-Codex_SourceCode04: require the fixed workspace and picker success records.
    $requiredSuccessRecords = switch -CaseSensitive ($Kind) {
        'workspace' {
            @{ Prefix = 'WORKSPACE_ZIP_INSPECT_OK'; Expected = 'WORKSPACE_ZIP_INSPECT_OK synthetic=1 readonly=1'; Stage = 'workspace_zip_inspect' }
            @{ Prefix = 'WORKSPACE_EXPORT_UI_OK'; Expected = 'WORKSPACE_EXPORT_UI_OK'; Stage = 'workspace_export' }
            # OpenAI-Codex_SourceCode04: require the refresh heartbeat from this hosted workspace run.
            @{ Prefix = 'WORKSPACE_TREE_REFRESH_UI_OK'; Expected = 'WORKSPACE_TREE_REFRESH_UI_OK synthetic=1'; Stage = 'workspace_tree_refresh' }
            # OpenAI-Codex_SourceCode05: require the synthetic workspace analysis receipt.
            @{ Prefix = 'WORKSPACE_ANALYSIS_UI_OK'; Expected = 'WORKSPACE_ANALYSIS_UI_OK synthetic=1'; Stage = 'workspace_analysis' }
        }
        'app_shell' {
            @{ Prefix = 'SEARCH_PICKER_UI_OK'; Expected = 'SEARCH_PICKER_UI_OK'; Stage = 'search_picker' }
            # OpenAI-Codex_SourceCode03: require the exact located-action review receipt.
            @{ Prefix = 'LOCATED_ACTION_UI_OK'; Expected = 'LOCATED_ACTION_UI_OK'; Stage = 'located_action' }
            # OpenAI-Codex_SourceCode03: require the synthetic local signal wait receipt.
            @{ Prefix = 'LOCAL_SIGNAL_WAIT_UI_OK'; Expected = 'LOCAL_SIGNAL_WAIT_UI_OK synthetic=1'; Stage = 'local_signal_wait' }
            # OpenAI-Codex_SourceCode05: require the shared six-page keyboard and locale receipt.
            @{ Prefix = 'CONTENT_SKIP_UI_OK'; Expected = 'CONTENT_SKIP_UI_OK pages=6'; Stage = 'content_skip' }
            # OpenAI-Codex_SourceCode05: require the synthetic retained-signal receipt.
            @{ Prefix = 'RETAINED_SIGNAL_UI_OK'; Expected = 'RETAINED_SIGNAL_UI_OK synthetic=1'; Stage = 'retained_signal' }
        }
    }
    foreach ($requiredRecord in $requiredSuccessRecords) {
        # Count case variants and malformed suffixes too, even beside an exact record.
        $matchingRecords = @($output | Where-Object {
            ([string]$_).TrimStart().StartsWith($requiredRecord.Prefix, [StringComparison]::OrdinalIgnoreCase)
        })
        if ($matchingRecords.Count -ne 1) {
            Stop-HostedUiCheck -Stage $requiredRecord.Stage -Code 'unexpected_count'
        }
        if ($matchingRecords[0] -isnot [string] -or
            -not [string]::Equals($matchingRecords[0], $requiredRecord.Expected, [StringComparison]::Ordinal)) {
            Stop-HostedUiCheck -Stage $requiredRecord.Stage -Code 'invalid_format'
        }
        $safeSuccessLines += $requiredRecord.Expected
    }
    $summaryLines = @($safeSuccessLines | ForEach-Object { "- " + $_ })
    Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value $summaryLines -Encoding utf8 -ErrorAction Stop
    Write-Output $safeSuccessLines
} catch {
    Stop-HostedUiCheck -Stage 'internal' -Code 'unhandled'
}

# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode03
