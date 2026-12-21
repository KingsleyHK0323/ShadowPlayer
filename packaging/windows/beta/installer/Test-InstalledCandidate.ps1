#Requires -Version 7.2
# OpenAI-Codex
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ArtifactDirectory,
    [Parameter(Mandatory = $true)][ValidateSet('msi','exe')][string]$Kind,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$MsiSha256,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$SetupSha256
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Import-Module ([IO.Path]::Combine($PSScriptRoot, 'WindowsCandidate.MsiTools.psm1')) -Force -ErrorAction Stop
$expectedProductCode = '{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}'
$expectedUpgradeCode = '{4A5315AC-1648-50E0-A775-EA9B27AE5C70}'
$registrationInteropSource = @'
using System;
using System.Runtime.InteropServices;
using System.Text;

namespace ShadowPlayerBeta {
    public sealed class MsiProductQueryResult {
        public uint ErrorCode { get; private set; }
        public string Value { get; private set; }

        public MsiProductQueryResult(uint errorCode, string value) {
            ErrorCode = errorCode;
            Value = value;
        }
    }

    public static class CurrentUserMsiRegistration {
        private const string ProductCode = "{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}";
        private const uint UserUnmanagedContext = 2;
        private const uint ErrorSuccess = 0;
        private const uint ErrorUnknownProduct = 1605;
        private const int BufferCapacity = 256;

        [DllImport("msi.dll", EntryPoint = "MsiGetProductInfoExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint MsiGetProductInfoExW(
            string productCode,
            string userSid,
            uint context,
            string property,
            StringBuilder valueBuffer,
            ref uint valueLength);

        public static MsiProductQueryResult Query(string property) {
            if (!String.Equals(property, "State", StringComparison.Ordinal) &&
                !String.Equals(property, "InstalledProductName", StringComparison.Ordinal) &&
                !String.Equals(property, "VersionString", StringComparison.Ordinal) &&
                !String.Equals(property, "Publisher", StringComparison.Ordinal)) {
                throw new InvalidOperationException("The requested Windows Installer property is not allowlisted.");
            }

            StringBuilder valueBuffer = new StringBuilder(BufferCapacity);
            uint valueLength = (uint)BufferCapacity;
            uint errorCode = MsiGetProductInfoExW(ProductCode, null, UserUnmanagedContext, property, valueBuffer, ref valueLength);
            if (errorCode == ErrorUnknownProduct) {
                return new MsiProductQueryResult(errorCode, null);
            }
            if (errorCode != ErrorSuccess || valueLength >= BufferCapacity || valueLength != (uint)valueBuffer.Length) {
                throw new InvalidOperationException("Windows Installer returned an invalid or unavailable product property.");
            }

            return new MsiProductQueryResult(errorCode, valueBuffer.ToString());
        }
    }
}
'@

function Get-PositiveInvocationScriptLine {
    param([Parameter(Mandatory = $true)]$ErrorRecord)
    try {
        if ($null -eq $ErrorRecord.InvocationInfo) { return $null }
        $lineNumber = 0
        if ([int]::TryParse([string]$ErrorRecord.InvocationInfo.ScriptLineNumber, [ref]$lineNumber) -and $lineNumber -gt 0) {
            return $lineNumber
        }
    }
    catch { return $null }
    return $null
}

function Get-MsiFailureSummary {
    param([Parameter(Mandatory = $true)][string]$Path)
    try {
        if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path -PathType Leaf -ErrorAction Stop)) {
            return 'diagnostics-unavailable'
        }

        $allowedActions = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($actionName in @(
            'INSTALL','AppSearch','LaunchConditions','CostInitialize','FileCost','CostFinalize','InstallValidate','InstallInitialize',
            'ProcessComponents','UnpublishComponents','UnpublishFeatures','RemoveRegistryValues','RemoveShortcuts','RemoveFiles',
            'RemoveFolders','CreateFolders','InstallFiles','CreateShortcuts','WriteRegistryValues','RegisterUser','RegisterProduct',
            'PublishFeatures','PublishProduct','InstallFinalize','WelcomeDlg','MaintenanceDlg','ProgressDlg','ExecuteAction',
            'FatalErrorDlg','UserExitDlg','ExitDialog'
        )) { [void]$allowedActions.Add($actionName) }

        $allowedOperations = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($operationName in @(
            'ActionStart','ActionEnd','FileCopy','FileMove','FileRemove','CreateFolder','RemoveFolder','CreateShortcut',
            'RemoveShortcut','WriteRegistryValues','RemoveRegistryValues','InstallFiles','ProcessComponents','PatchFiles',
            'SelfRegModules','RegisterProduct','CreateShortcuts','RemoveFiles','RemoveShortcuts'
        )) { [void]$allowedOperations.Add($operationName) }

        $prefixPattern = '(?:MSI\s*\(\s*[sc]\s*\)\s*(?:\(\s*[0-9A-F]{1,8}\s*[:;,]\s*[0-9A-F]{1,8}\s*\)\s*)?(?:\[[0-9:.,]+\]\s*)?:\s*)?'
        $regexOptions = [Text.RegularExpressions.RegexOptions]::IgnoreCase
        $actionEndedPattern = '^\s*' + $prefixPattern + 'Action\s+ended\b.*?:\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\.\s+Return\s+value\s+(?<return>[0-9]+)\.\s*$'
        $actionStartPattern = '^\s*' + $prefixPattern + 'Action\s+start\b.*?:\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\.\s*$'
        $doingActionPattern = '^\s*' + $prefixPattern + 'Doing\s+action:\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\s*$'
        $actionStartOpPattern = '^\s*' + $prefixPattern + 'Executing\s+op:\s*ActionStart\s*\(\s*Name\s*=\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\b'
        $operationPattern = '^\s*' + $prefixPattern + 'Executing\s+op:\s*(?<operation>[A-Za-z][A-Za-z0-9_]*)\s*\('
        $rollbackPattern = '^\s*' + $prefixPattern + '(?:RollbackInfo\b|Rollback(?:\s+script)?\b|Executing\s+rollback\s+script\b|Doing\s+action:\s*Rollback(?:Info)?\b|Executing\s+op:\s*Rollback(?:Info)?\b|Executing\s+op:\s*ActionStart\s*\(\s*Name\s*=\s*Rollback(?:Info)?\b|Action\s+start\b.*?:\s*Rollback(?:Info)?\.)'
        $errorCodePattern = '^\s*' + $prefixPattern + '(?:DEBUG:\s*)?Error\s+(?<code>[0-9]{4})(?:\.|:|\s|$)'
        $noteCodePattern = '^\s*' + $prefixPattern + 'Note:\s*1:\s*(?<code>[0-9]{4})(?:\s|$)'
        $propertyPattern = '^\s*' + $prefixPattern + 'Property\s*\(\s*[sc]\s*\)\s*:\s*(?<name>SPWINDOWSBUILD|VersionNT64)\s*=\s*(?<value>\S*)\s*$'
        $fatalPattern = '^\s*' + $prefixPattern + '(?:Fatal\s+error\s+during\s+installation\.?|MainEngineThread\s+is\s+returning\s+1603\.?)\s*$'

        $recentCodeEvents = [Collections.Generic.List[object]]::new()
        $failureCodeEvents = @()
        $rollbackCodeEvents = @()
        $failureChain = [Collections.Generic.List[string]]::new()
        $failureChainTruncated = $false
        $firstFailureAction = $null
        $previousSuccessfulAction = $null
        $lastSuccessfulAction = $null
        $lastStartedAction = $null
        $activeAction = $null
        $lastOperation = $null
        $lastActionBeforeRollback = $null
        $lastOperationBeforeRollback = $null
        $lastActionAtFirstFailure = $null
        $lastOperationAtFirstFailure = $null
        $rollbackObserved = $false
        $launchConditionState = 'NOT_REACHED'
        $spWindowsBuildState = 'NOT_LOGGED'
        $versionNt64State = 'NOT_LOGGED'
        $fatalObserved = $false
        $stream = $null
        $reader = $null

        try {
            $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
            $reader = [IO.StreamReader]::new($stream, [Text.Encoding]::UTF8, $true)
            while ($null -ne ($line = $reader.ReadLine())) {
                $codeMatch = [regex]::Match($line, $errorCodePattern, $regexOptions)
                $codeKind = 'Error'
                if (-not $codeMatch.Success) {
                    $codeMatch = [regex]::Match($line, $noteCodePattern, $regexOptions)
                    $codeKind = 'Note'
                }
                if ($codeMatch.Success) {
                    $codeAction = if ($null -ne $activeAction) { $activeAction } else { $lastStartedAction }
                    $storageDeniedMarker = $line -match '(?i)(?:\b3\s*:\s*-2147287035\b|\b0x80030005\b)'
                    [void]$recentCodeEvents.Add([pscustomobject]@{
                        Kind = $codeKind
                        Code = $codeMatch.Groups['code'].Value
                        Action = $codeAction
                        StorageAccessDenied = [bool]$storageDeniedMarker
                    })
                    if ($recentCodeEvents.Count -gt 16) { $recentCodeEvents.RemoveAt(0) }
                }

                if ([regex]::IsMatch($line, $propertyPattern, $regexOptions)) {
                    $propertyMatch = [regex]::Match($line, $propertyPattern, $regexOptions)
                    $propertyValue = $propertyMatch.Groups['value'].Value
                    $numericPropertyValue = [long]0
                    $propertyIsPositiveInteger = [long]::TryParse($propertyValue, [ref]$numericPropertyValue) -and $numericPropertyValue -gt 0
                    if ($propertyMatch.Groups['name'].Value -ieq 'VersionNT64') {
                        $versionNt64State = if ($propertyIsPositiveInteger) { 'PRESENT_VALID' } else { 'INVALID' }
                    }
                    else {
                        $spWindowsBuildState = if (-not $propertyIsPositiveInteger) { 'INVALID' } elseif ($numericPropertyValue -ge 10240) { 'MEETS_MINIMUM' } else { 'BELOW_MINIMUM' }
                    }
                }
                if ([regex]::IsMatch($line, $fatalPattern, $regexOptions)) { $fatalObserved = $true }

                if (-not $rollbackObserved -and [regex]::IsMatch($line, $rollbackPattern, $regexOptions)) {
                    $rollbackObserved = $true
                    $lastActionBeforeRollback = if ($null -ne $activeAction) { $activeAction } else { $lastStartedAction }
                    $lastOperationBeforeRollback = $lastOperation
                    $rollbackCodeEvents = $recentCodeEvents.ToArray()
                }

                $actionEnd = [regex]::Match($line, $actionEndedPattern, $regexOptions)
                if ($actionEnd.Success) {
                    $actionName = $actionEnd.Groups['action'].Value
                    $returnValue = $actionEnd.Groups['return'].Value
                    $actionIsKnown = $allowedActions.Contains($actionName)
                    if ($actionName -ieq 'LaunchConditions') {
                        if ($returnValue -eq '1') { $launchConditionState = 'PASSED' }
                        elseif ($returnValue -eq '3') { $launchConditionState = 'FAILED' }
                    }
                    if ($returnValue -eq '1' -and $actionIsKnown -and $null -eq $firstFailureAction) {
                        $lastSuccessfulAction = $actionName
                    }
                    if ($returnValue -eq '3') {
                        if ($null -eq $firstFailureAction) {
                            $firstFailureAction = if ($actionIsKnown) { $actionName } else { 'UNKNOWN' }
                            $previousSuccessfulAction = $lastSuccessfulAction
                            $lastActionAtFirstFailure = if ($null -ne $activeAction) { $activeAction } else { $lastStartedAction }
                            $lastOperationAtFirstFailure = $lastOperation
                            if ($actionIsKnown) {
                                $actionCodes = @($recentCodeEvents.ToArray() | Where-Object { $_.Action -ieq $actionName })
                            }
                            else { $actionCodes = @() }
                            if ($actionCodes.Count -gt 0) { $failureCodeEvents = @($actionCodes) }
                            else { $failureCodeEvents = @($recentCodeEvents.ToArray()) }
                        }
                        if ($failureChain.Count -lt 8) {
                            [void]$failureChain.Add($(if ($actionIsKnown) { $actionName } else { 'UNKNOWN' }))
                        }
                        else { $failureChainTruncated = $true }
                    }
                    if ($null -ne $activeAction -and $activeAction -ieq $actionName) { $activeAction = $null }
                }

                $actionStart = [regex]::Match($line, $actionStartPattern, $regexOptions)
                if (-not $actionStart.Success) { $actionStart = [regex]::Match($line, $doingActionPattern, $regexOptions) }
                if (-not $actionStart.Success) { $actionStart = [regex]::Match($line, $actionStartOpPattern, $regexOptions) }
                if ($actionStart.Success) {
                    $actionName = $actionStart.Groups['action'].Value
                    if ($allowedActions.Contains($actionName)) {
                        $activeAction = $actionName
                        $lastStartedAction = $actionName
                    }
                }

                $operationMatch = [regex]::Match($line, $operationPattern, $regexOptions)
                if ($operationMatch.Success) {
                    $operationName = $operationMatch.Groups['operation'].Value
                    $lastOperation = if ($allowedOperations.Contains($operationName)) { $operationName } else { 'OTHER' }
                }
            }
        }
        finally {
            if ($null -ne $reader) { $reader.Dispose() }
            elseif ($null -ne $stream) { $stream.Dispose() }
        }

        $formatCodeEvents = {
            param([object[]]$Events, [switch]$Nearest)
            if ($null -eq $Events -or $Events.Count -eq 0) { return 'Error:none;Note:none' }
            $errorCodes = [Collections.Generic.List[string]]::new()
            $noteCodes = [Collections.Generic.List[string]]::new()
            $eventItems = @($Events)
            if ($Nearest -and $eventItems.Count -gt 1) { [Array]::Reverse($eventItems) }
            foreach ($event in $eventItems) {
                if ($event.Kind -ceq 'Error') { $target = $errorCodes }
                else { $target = $noteCodes }
                if (-not $target.Contains([string]$event.Code) -and $target.Count -lt 4) { [void]$target.Add([string]$event.Code) }
            }
            $errorText = if ($errorCodes.Count -gt 0) { $errorCodes -join ',' } else { 'none' }
            $noteText = if ($noteCodes.Count -gt 0) { $noteCodes -join ',' } else { 'none' }
            return ('Error:{0};Note:{1}' -f $errorText,$noteText)
        }
        $failureCodeText = & $formatCodeEvents -Events $failureCodeEvents
        $rollbackCodeText = & $formatCodeEvents -Events $rollbackCodeEvents -Nearest

        $has2265 = $false
        $storageAccessDenied = $false
        $relevantCodeEvents = [Collections.Generic.List[object]]::new()
        foreach ($event in $failureCodeEvents) { if ($null -ne $event) { [void]$relevantCodeEvents.Add($event) } }
        foreach ($event in $rollbackCodeEvents) { if ($null -ne $event) { [void]$relevantCodeEvents.Add($event) } }
        foreach ($event in $relevantCodeEvents) {
            if ($event.Code -ceq '2265') {
                $has2265 = $true
                if ($event.StorageAccessDenied) { $storageAccessDenied = $true }
            }
        }
        $storageAccessDeniedText = if (-not $has2265) { 'unknown' } elseif ($storageAccessDenied) { 'true' } else { 'false' }
        $firstFailureText = if ($null -ne $firstFailureAction) { $firstFailureAction } else { 'NOT_FOUND' }
        $previousSuccessText = if ($null -ne $previousSuccessfulAction) { $previousSuccessfulAction } else { 'NONE' }
        $failureChainText = if ($failureChain.Count -gt 0) { $failureChain -join '>' } else { 'NONE' }
        $failureChainTruncatedText = if ($failureChainTruncated) { 'YES' } else { 'NO' }
        $actionContextSource = if ($rollbackObserved) { 'ROLLBACK' } elseif ($null -ne $firstFailureAction) { 'FIRST_FAILURE' } else { 'NONE' }
        $actionContextText = if ($rollbackObserved) { $lastActionBeforeRollback } else { $lastActionAtFirstFailure }
        $operationContextText = if ($rollbackObserved) { $lastOperationBeforeRollback } else { $lastOperationAtFirstFailure }
        if ($null -eq $actionContextText) { $actionContextText = 'NONE' }
        if ($null -eq $operationContextText) { $operationContextText = 'NONE' }
        $rollbackSeenText = if ($rollbackObserved) { 'YES' } else { 'NO' }
        $fatalText = if ($fatalObserved) { 'YES' } else { 'NO' }
        return ('firstFailureAction={0};previousSuccessfulAction={1};failureChain={2};failureChainTruncated={3};actionContextSource={4};lastExecutingAction={5};lastExecutingOperation={6};rollbackSeen={7};launchConditions={8};SPWINDOWSBUILD={9};VersionNT64={10};fatal={11};codesNearFailure=[{12}];codesNearRollback=[{13}];isStorageAccessDenied={14}' -f `
            $firstFailureText,$previousSuccessText,$failureChainText,$failureChainTruncatedText,$actionContextSource,$actionContextText,$operationContextText,$rollbackSeenText,
            $launchConditionState,$spWindowsBuildState,$versionNt64State,$fatalText,$failureCodeText,$rollbackCodeText,$storageAccessDeniedText)
    }
    catch { return 'diagnostics-unavailable' }
}

function Assert-HostedCandidateTestEnvironment {
    if ($env:GITHUB_ACTIONS -cne 'true' -or $env:RUNNER_ENVIRONMENT -cne 'github-hosted' -or
        $env:GITHUB_REPOSITORY -cne 'KingsleyHK0323/ShadowPlayer' -or $env:GITHUB_REF -cne 'refs/heads/Source_Code' -or
        $env:RUNNER_OS -cne 'Windows' -or $env:ImageOS -cnotin @('win25','win25-vs2026')) {
        throw 'Installed-candidate tests are restricted to GitHub-hosted windows-2025 Source_Code jobs.'
    }
    if ([string]::IsNullOrWhiteSpace($env:RUNNER_TEMP) -or -not (Test-Path -LiteralPath $env:RUNNER_TEMP -PathType Container)) {
        throw 'The GitHub-hosted runner temporary directory is unavailable.'
    }
}

function Get-MsiPropertyMap {
    param([Parameter(Mandatory = $true)]$Database)
    $map = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    foreach ($row in @(Read-MsiRows -Database $Database -Table 'Property' -Columns @('Property','Value'))) {
        $map.Add([string]$row.Property,[string]$row.Value)
    }
    return ,$map
}

function Get-ProductState {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    $com = New-WindowsInstallerCom
    try { return [int]$com.ProductState($ProductCode) }
    finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($com) }
}

function Get-CurrentUserMsiProductQuery {
    param([Parameter(Mandatory = $true)][ValidateSet('State','InstalledProductName','VersionString','Publisher')][string]$Property)
    try { return [ShadowPlayerBeta.CurrentUserMsiRegistration]::Query($Property) }
    catch { throw 'Windows Installer current-user registration query failed.' }
}

function Assert-CurrentUserMsiProductAbsent {
    $query = Get-CurrentUserMsiProductQuery -Property 'State'
    if ([uint32]$query.ErrorCode -ne [uint32]1605) {
        throw 'The candidate ProductCode is present for this user or its absence could not be verified; refusing to change an existing product.'
    }
}

function Get-CurrentUserMsiProductValue {
    param([Parameter(Mandatory = $true)][ValidateSet('State','InstalledProductName','VersionString','Publisher')][string]$Property)
    $query = Get-CurrentUserMsiProductQuery -Property $Property
    if ([uint32]$query.ErrorCode -ne [uint32]0) { throw 'Windows Installer did not return the required current-user product identity.' }
    return [string]$query.Value
}

function Set-MinimalWindowsChildEnvironment {
    param([Parameter(Mandatory = $true)][Diagnostics.ProcessStartInfo]$StartInfo, [Parameter(Mandatory = $true)][string]$TemporaryDirectory)
    $environment = $StartInfo.Environment
    $environment.Clear()
    $allowedNames = @(
        'ALLUSERSPROFILE','APPDATA','COMSPEC','HOMEDRIVE','HOMEPATH','LOCALAPPDATA','LOGONSERVER','NUMBER_OF_PROCESSORS',
        'OS','PROCESSOR_ARCHITECTURE','PROCESSOR_IDENTIFIER','PROCESSOR_LEVEL','PROCESSOR_REVISION','ProgramData',
        'ProgramFiles','ProgramFiles(x86)','PUBLIC','SystemDrive','SystemRoot','TEMP','TMP','USERDOMAIN','USERDNSDOMAIN',
        'USERNAME','USERPROFILE','WINDIR','PATHEXT'
    )
    foreach ($name in $allowedNames) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if (-not [string]::IsNullOrWhiteSpace($value)) { $environment[$name] = $value }
    }
    $windowsDirectory = [Environment]::GetFolderPath([Environment+SpecialFolder]::Windows)
    $systemDirectory = [Environment]::GetFolderPath([Environment+SpecialFolder]::System)
    if ([string]::IsNullOrWhiteSpace($windowsDirectory) -or [string]::IsNullOrWhiteSpace($systemDirectory)) { throw 'The Windows system directories are unavailable.' }
    $environment['SystemRoot'] = $windowsDirectory
    $environment['WINDIR'] = $windowsDirectory
    $environment['PATH'] = $systemDirectory + [IO.Path]::PathSeparator + $windowsDirectory
    $environment['TEMP'] = $TemporaryDirectory
    $environment['TMP'] = $TemporaryDirectory
}

function Test-InstalledFirstRunNotice {
    param(
        [Parameter(Mandatory = $true)][string]$ExecutablePath,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    $profileRoot = Get-CanonicalPath (Join-Path $WorkingDirectory ('ShadowPlayer-first-run-' + [Guid]::NewGuid().ToString('N')))
    if (Test-Path -LiteralPath $profileRoot) { throw 'The isolated first-run profile path is not fresh.' }
    Assert-NoReparseAncestors -Path $profileRoot
    [void][IO.Directory]::CreateDirectory($profileRoot)
    $localAppData = Join-Path $profileRoot 'LocalAppData'
    $roamingAppData = Join-Path $profileRoot 'RoamingAppData'
    $temporaryDirectory = Join-Path $profileRoot 'Temp'
    foreach ($directory in @($localAppData,$roamingAppData,$temporaryDirectory)) {
        [void][IO.Directory]::CreateDirectory($directory)
    }
    $noticeAcceptancePath = Join-Path $localAppData 'ShadowPlayer\notice-acceptance.json'
    if (Test-Path -LiteralPath $noticeAcceptancePath) { throw 'The isolated first-run profile already contains a notice decision.' }

    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $ExecutablePath
    $startInfo.WorkingDirectory = $WorkingDirectory
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $false
    $startInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
    Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $temporaryDirectory
    $driveRoot = [IO.Path]::GetPathRoot($profileRoot)
    $startInfo.Environment['USERPROFILE'] = $profileRoot
    $startInfo.Environment['HOMEDRIVE'] = $driveRoot.TrimEnd([IO.Path]::DirectorySeparatorChar)
    $startInfo.Environment['HOMEPATH'] = $profileRoot.Substring($driveRoot.TrimEnd([IO.Path]::DirectorySeparatorChar).Length)
    $startInfo.Environment['HOME'] = $profileRoot
    $startInfo.Environment['APPDATA'] = $roamingAppData
    $startInfo.Environment['LOCALAPPDATA'] = $localAppData

    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    $started = $false
    $expectedTitle = 'ShadowPlayer 1.0.0 Public Beta — Terms, privacy and data use'
    $noticeWindow = $null
    try {
        if (-not $process.Start()) { throw 'The installed GUI process did not start.' }
        $started = $true
        $deadline = [Diagnostics.Stopwatch]::StartNew()
        while ($deadline.ElapsedMilliseconds -lt 60000) {
            if ($process.HasExited) {
                $script:uiExitCode = [int]$process.ExitCode
                throw 'The installed GUI exited before its first-run notice became visible.'
            }
            $windows = @([ShadowPlayerFirstRunUi.NativeWindow]::GetVisibleOwnedWindows([uint32]$process.Id))
            $matchingWindows = @($windows | Where-Object {
                $_.ProcessId -eq [uint32]$process.Id -and $_.Visible -and -not $_.Minimized -and
                $_.Width -gt 0 -and $_.Height -gt 0 -and $_.Title -ceq $expectedTitle
            })
            if ($matchingWindows.Count -gt 1) { throw 'The installed GUI exposed an ambiguous first-run notice window.' }
            if ($matchingWindows.Count -eq 1) {
                $noticeWindow = $matchingWindows[0]
                if (-not [ShadowPlayerFirstRunUi.NativeWindow]::IsResponsive($noticeWindow.Handle, 3000)) {
                    throw 'The first-run notice window did not respond to a bounded window message.'
                }
                break
            }
            Start-Sleep -Milliseconds 200
        }
        if ($null -eq $noticeWindow) { throw 'The visible first-run notice window did not appear before the bounded deadline.' }

        $confirmedWindow = @([ShadowPlayerFirstRunUi.NativeWindow]::GetVisibleOwnedWindows([uint32]$process.Id) | Where-Object {
            $_.Handle -eq $noticeWindow.Handle -and $_.ProcessId -eq [uint32]$process.Id -and $_.Visible -and
            -not $_.Minimized -and $_.Width -gt 0 -and $_.Height -gt 0 -and $_.Title -ceq $expectedTitle
        })
        if ($confirmedWindow.Count -ne 1 -or
            -not [ShadowPlayerFirstRunUi.NativeWindow]::IsResponsive($noticeWindow.Handle, 3000)) {
            throw 'The same visible first-run notice window could not be confirmed as responsive.'
        }
        if (-not [ShadowPlayerFirstRunUi.NativeWindow]::CloseWithWmClose($noticeWindow.Handle, 5000)) {
            throw 'The first-run notice window did not accept a bounded close message.'
        }
        if (-not $process.WaitForExit(15000)) {
            try { $process.Kill() } catch { }
            [void]$process.WaitForExit(5000)
            throw 'The installed GUI did not exit after the first-run notice close request.'
        }
        $script:uiExitCode = [int]$process.ExitCode
        if ($script:uiExitCode -ne 0) { throw 'The installed GUI did not exit normally after the first-run notice close request.' }
        if (Test-Path -LiteralPath $noticeAcceptancePath) {
            throw 'The first-run notice Cancel path unexpectedly persisted a notice decision.'
        }
        return $script:uiExitCode
    }
    finally {
        if ($started -and -not $process.HasExited) {
            try { $process.Kill(); [void]$process.WaitForExit(5000) } catch { }
        }
        $process.Dispose()
    }
}

function Get-InstallerReturnCode {
    param([Parameter(Mandatory = $true)][string]$Executable, [Parameter(Mandatory = $true)][string[]]$Arguments, [Parameter(Mandatory = $true)][string]$WorkingDirectory)
    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $Executable
    $startInfo.WorkingDirectory = $WorkingDirectory
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $WorkingDirectory
    foreach ($argument in $Arguments) { $startInfo.ArgumentList.Add($argument) }
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    try {
        if (-not $process.Start()) { throw 'process start failed' }
        [void]$process.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
        [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        if (-not $process.WaitForExit(180000)) {
            try { $process.Kill($true) } catch { }

            throw 'process timed out after 180 seconds'
        }
        return [int]$process.ExitCode
    }
    finally { $process.Dispose() }
}

function Get-UserUninstallKey {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    $keyPath = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + $ProductCode
    return [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($keyPath, $false)
}

function Assert-Registration {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    if ((Get-ProductState -ProductCode $ProductCode) -ne 5) { throw 'Windows Installer did not register the product for the current user' }
    $state = Get-CurrentUserMsiProductValue -Property 'State'
    $name = Get-CurrentUserMsiProductValue -Property 'InstalledProductName'
    $version = Get-CurrentUserMsiProductValue -Property 'VersionString'
    $publisher = Get-CurrentUserMsiProductValue -Property 'Publisher'
    if (-not [StringComparer]::Ordinal.Equals($state,'5') -or
        -not [StringComparer]::Ordinal.Equals($name,'ShadowPlayer 1.0.0 Public Beta') -or
        -not [StringComparer]::Ordinal.Equals($version,'1.0.0') -or
        -not [StringComparer]::Ordinal.Equals($publisher,'KingsleyHK0323')) {
        throw 'Windows Installer current-user product identity does not match the candidate.'
    }
    $key = Get-UserUninstallKey -ProductCode $ProductCode
    if ($null -ne $key) {
        try {
            if ([string]$key.GetValue('DisplayName') -cne 'ShadowPlayer 1.0.0 Public Beta' -or
                [string]$key.GetValue('DisplayVersion') -cne '1.0.0' -or
                [string]$key.GetValue('Publisher') -cne 'KingsleyHK0323') {
                throw 'the optional current-user uninstall display identity does not match the candidate'
            }
        }
        finally { $key.Dispose() }
    }
}

function Assert-Shortcut {
    param([Parameter(Mandatory = $true)][string]$ShortcutPath, [Parameter(Mandatory = $true)][string]$ExpectedTarget)
    if (-not (Test-Path -LiteralPath $ShortcutPath -PathType Leaf)) { throw 'the per-user Start Menu shortcut is missing' }
    Assert-NoReparseAncestors -Path $ShortcutPath
    $shellType = [Type]::GetTypeFromProgID('WScript.Shell')
    if ($null -eq $shellType) { throw 'Windows Script Host shortcut inspection is unavailable' }
    $shell = [Activator]::CreateInstance($shellType)
    try {
        $shortcut = $shell.CreateShortcut($ShortcutPath)
        try {
            if (-not [IO.Path]::GetFullPath([string]$shortcut.TargetPath).Equals([IO.Path]::GetFullPath($ExpectedTarget),[StringComparison]::OrdinalIgnoreCase)) {
                throw 'the Start Menu shortcut does not target the GUI application'
            }
        }
        finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shortcut) }
    }
    finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell) }
}

function Resolve-InstalledDirectory {
    param([Parameter(Mandatory = $true)][string]$DirectoryId, [Parameter(Mandatory = $true)]$DirectoryMap)
    $segments = [Collections.Generic.List[string]]::new()
    $current = $DirectoryId
    $visited = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    while ($current -cne 'APPROOT') {
        if (-not $visited.Add($current) -or -not $DirectoryMap.ContainsKey($current)) { throw 'MSI directory map is cyclic or incomplete' }
        $row = $DirectoryMap[$current]
        if ($null -eq $row.Directory_Parent) { throw 'MSI payload directory does not descend from APPROOT' }
        $name = [string]$row.DefaultDir
        $separator = $name.IndexOf('|')
        if ($separator -lt 0 -or $separator -eq ($name.Length - 1)) { throw 'MSI directory name mapping is invalid' }
        $segments.Add($name.Substring($separator + 1))
        $current = [string]$row.Directory_Parent
    }
    $segments.Reverse()
    return ($segments -join '/')
}

function Get-InstalledPayloadMapFromMsi {
    param([Parameter(Mandatory = $true)][string]$MsiPath, [Parameter(Mandatory = $true)][string]$TemporaryRoot)
    $work = Join-Path $TemporaryRoot ('ShadowPlayerMsiPayload-' + [Guid]::NewGuid().ToString('N'))
    [void][IO.Directory]::CreateDirectory($work)
    $com = New-WindowsInstallerCom
    $database = $null
    try {
        $database = $com.OpenDatabase($MsiPath, 0)
        $directories = @(Read-MsiRows -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir'))
        $directoryMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($directory in $directories) { $directoryMap.Add([string]$directory.Directory,$directory) }
        $components = @(Read-MsiRows -Database $database -Table 'Component' -Columns @('Component','Directory_','Attributes','KeyPath'))
        $componentMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($component in $components) { $componentMap.Add([string]$component.Component,$component) }
        $registryRows = @(Read-MsiRows -Database $database -Table 'Registry' -Columns @('Registry','Root','Key','Name','Value','Component_'))
        $registryMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($registry in $registryRows) { $registryMap.Add([string]$registry.Registry,$registry) }
        $files = @(Read-MsiRows -Database $database -Table 'File' -Columns @('File','Component_','FileName','FileSize'))
        $media = @(Read-MsiRows -Database $database -Table 'Media' -Columns @('Cabinet'))
        if ($media.Count -ne 1 -or ([string]$media[0].Cabinet) -notmatch '^#[-A-Za-z0-9_.]+$') { throw 'MSI media table is not a single embedded cabinet' }
        $cabName = ([string]$media[0].Cabinet).Substring(1)
        $cabPath = Join-Path $work 'payload.cab'
        Export-MsiStream -Installer $com -Database $database -Name $cabName -Destination $cabPath
        $extract = Join-Path $work 'files'
        [void][IO.Directory]::CreateDirectory($extract)
        $expand = Join-Path $env:WINDIR 'System32\expand.exe'
        & $expand '-F:*' $cabPath $extract | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'MSI cabinet extraction failed' }
        $cabFiles = @(Get-ChildItem -LiteralPath $extract -File -Force)
        if ($cabFiles.Count -ne $files.Count) { throw 'MSI cabinet file count differs from the File table' }
        $cabByKey = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($cabFile in $cabFiles) { $cabByKey.Add([string]$cabFile.Name,$cabFile) }
        $expected = [Collections.Generic.List[object]]::new()
        foreach ($file in $files) {
            $fileId = [string]$file.File
            if (-not $cabByKey.ContainsKey($fileId) -or -not $componentMap.ContainsKey([string]$file.Component_)) { throw 'MSI File table does not match its cabinet or Component table' }
            $component = $componentMap[[string]$file.Component_]
            $registryId = [string]$component.KeyPath
            if ($registryId -ceq $fileId -or (([int]$component.Attributes -band 256) -eq 0) -or (([int]$component.Attributes -band 4) -eq 0) -or
                -not $registryMap.ContainsKey($registryId)) { throw 'MSI file component key path or x64 registry flags are inconsistent' }
            $registry = $registryMap[$registryId]
            if ([int]$registry.Root -ne 1 -or [string]$registry.Component_ -cne [string]$component.Component -or
                [string]$registry.Key -cne 'Software\KingsleyHK0323\ShadowPlayer\1.0.0\Components' -or [string]$registry.Name -cne $registryId -or [string]$registry.Value -cne '1') {
                throw 'MSI file component does not use its owned per-user HKCU registry key path'
            }
            $fileName = [string]$file.FileName
            $separator = $fileName.IndexOf('|')
            if ($separator -le 0 -or $separator -eq ($fileName.Length - 1)) { throw 'MSI filename mapping is invalid' }
            $relativeDirectory = Resolve-InstalledDirectory -DirectoryId ([string]$component.Directory_) -DirectoryMap $directoryMap
            $relativePath = if ($relativeDirectory.Length -eq 0) { $fileName.Substring($separator + 1) } else { $relativeDirectory + '/' + $fileName.Substring($separator + 1) }
            $cab = $cabByKey[$fileId]
            if ([long]$cab.Length -ne [long]$file.FileSize) { throw 'MSI cabinet file size does not match the File table' }
            [void]$expected.Add([pscustomobject]@{ Path = $relativePath; Size = [long]$file.FileSize; Sha256 = (Get-Sha256Hex -Path $cab.FullName) })
        }
        return $expected.ToArray()
    }
    finally {
        if ($null -ne $database) { Release-ComReference $database }
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($com)
        if (Test-Path -LiteralPath $work -PathType Container) { [IO.Directory]::Delete($work,$true) }
    }
}

function Assert-InstalledPayloadMatchesMsi {
    param([Parameter(Mandatory = $true)][string]$InstallRoot, [Parameter(Mandatory = $true)][object[]]$PayloadMap)
    foreach ($entry in $PayloadMap) {
        $relative = $entry.Path.Replace('/',[IO.Path]::DirectorySeparatorChar)
        $installed = Join-Path $InstallRoot $relative
        if (-not (Test-Path -LiteralPath $installed -PathType Leaf)) { throw 'an MSI payload file is missing after installation' }
        Assert-NoReparseAncestors -Path $installed
        if ([long](Get-Item -LiteralPath $installed).Length -ne [long]$entry.Size -or (Get-Sha256Hex -Path $installed) -cne [string]$entry.Sha256) {
            throw 'an installed file differs from the verified MSI payload'
        }
    }
}

Assert-HostedCandidateTestEnvironment
Add-Type -TypeDefinition $registrationInteropSource -Language CSharp -ErrorAction Stop
$firstRunWindowInteropSource = @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

namespace ShadowPlayerFirstRunUi {
    public sealed class WindowSnapshot {
        public IntPtr Handle { get; set; }
        public uint ProcessId { get; set; }
        public string Title { get; set; }
        public int Width { get; set; }
        public int Height { get; set; }
        public bool Visible { get; set; }
        public bool Minimized { get; set; }
    }

    public static class NativeWindow {
        private delegate bool EnumWindowsCallback(IntPtr hWnd, IntPtr lParam);

        [StructLayout(LayoutKind.Sequential)]
        private struct RECT {
            public int Left;
            public int Top;
            public int Right;
            public int Bottom;
        }

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool EnumWindows(EnumWindowsCallback callback, IntPtr lParam);
        [DllImport("user32.dll", SetLastError = true)]
        private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool IsWindowVisible(IntPtr hWnd);
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool IsIconic(IntPtr hWnd);
        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int maxCount);
        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern int GetWindowTextLength(IntPtr hWnd);
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
        [DllImport("user32.dll", SetLastError = true)]
        private static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint message, UIntPtr wParam,
            IntPtr lParam, uint flags, uint timeoutMilliseconds, out UIntPtr result);

        private const uint WmNull = 0x0000;
        private const uint WmClose = 0x0010;
        private const uint SmtoAbortIfHung = 0x0002;

        public static WindowSnapshot[] GetVisibleOwnedWindows(uint targetProcessId) {
            var results = new List<WindowSnapshot>();
            EnumWindowsCallback callback = delegate(IntPtr hWnd, IntPtr lParam) {
                uint processId;
                GetWindowThreadProcessId(hWnd, out processId);
                if (processId != targetProcessId || !IsWindowVisible(hWnd)) return true;

                int titleLength = GetWindowTextLength(hWnd);
                var title = new StringBuilder(Math.Min(Math.Max(titleLength + 1, 1), 512));
                GetWindowText(hWnd, title, title.Capacity);
                RECT rect;
                bool hasRect = GetWindowRect(hWnd, out rect);
                results.Add(new WindowSnapshot {
                    Handle = hWnd,
                    ProcessId = processId,
                    Title = title.ToString(),
                    Width = hasRect ? rect.Right - rect.Left : 0,
                    Height = hasRect ? rect.Bottom - rect.Top : 0,
                    Visible = true,
                    Minimized = IsIconic(hWnd)
                });
                return true;
            };
            if (!EnumWindows(callback, IntPtr.Zero)) {
                throw new InvalidOperationException("Visible windows could not be enumerated.");
            }
            GC.KeepAlive(callback);
            return results.ToArray();
        }

        public static bool IsResponsive(IntPtr hWnd, uint timeoutMilliseconds) {
            UIntPtr result;
            return SendMessageTimeout(hWnd, WmNull, UIntPtr.Zero, IntPtr.Zero,
                SmtoAbortIfHung, timeoutMilliseconds, out result) != IntPtr.Zero;
        }

        public static bool CloseWithWmClose(IntPtr hWnd, uint timeoutMilliseconds) {
            UIntPtr result;
            return SendMessageTimeout(hWnd, WmClose, UIntPtr.Zero, IntPtr.Zero,
                SmtoAbortIfHung, timeoutMilliseconds, out result) != IntPtr.Zero;
        }
    }
}
'@
Add-Type -TypeDefinition $firstRunWindowInteropSource -Language CSharp -ErrorAction Stop
if ($MsiSha256 -cnotmatch '^[0-9A-Fa-f]{64}$' -or $SetupSha256 -cnotmatch '^[0-9A-Fa-f]{64}$') { throw 'Artifact SHA-256 parameters must be 64 hexadecimal characters.' }
$artifactRoot = Get-CanonicalPath $ArtifactDirectory
if (-not (Test-Path -LiteralPath $artifactRoot -PathType Container)) { throw 'ArtifactDirectory does not exist.' }
Assert-NoReparseAncestors -Path $artifactRoot
$artifactItems = @(Get-ChildItem -LiteralPath $artifactRoot -Force)
if ($artifactItems.Count -ne 3) { throw 'ArtifactDirectory must contain exactly the MSI, Setup EXE, and SHA256SUMS.txt.' }
$msiName = 'ShadowPlayer_1.0.0_x64_en-US.msi'
$setupName = 'ShadowPlayer_1.0.0_x64-setup.exe'
$checksumsName = 'SHA256SUMS.txt'
foreach ($name in @($msiName,$setupName,$checksumsName)) {
    $matches = @($artifactItems | Where-Object { $_.Name -ceq $name })
    if ($matches.Count -ne 1 -or $matches[0].PSIsContainer -or (($matches[0].Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
        throw "ArtifactDirectory is missing an ordinary file: $name"
    }
}
$msiPath = Join-Path $artifactRoot $msiName
$setupPath = Join-Path $artifactRoot $setupName
$checksumsPath = Join-Path $artifactRoot $checksumsName
Assert-NoReparseAncestors -Path $msiPath
Assert-NoReparseAncestors -Path $setupPath
Assert-NoReparseAncestors -Path $checksumsPath
if ((Get-Sha256Hex -Path $msiPath) -cne $MsiSha256.ToLowerInvariant() -or (Get-Sha256Hex -Path $setupPath) -cne $SetupSha256.ToLowerInvariant()) {
    throw 'Artifact SHA-256 does not match the supplied checksum parameters.'
}
$checksumLines = [IO.File]::ReadAllLines($checksumsPath, [Text.Encoding]::UTF8)
$expectedChecksumLines = @(
    ($MsiSha256.ToLowerInvariant() + '  ' + $msiName),
    ($SetupSha256.ToLowerInvariant() + '  ' + $setupName)
)
if ($checksumLines.Count -ne 2 -or $checksumLines[0] -cne $expectedChecksumLines[0] -or $checksumLines[1] -cne $expectedChecksumLines[1]) {
    throw 'SHA256SUMS.txt does not match the two supplied artifact hashes and names.'
}

$com = New-WindowsInstallerCom
$database = $null
$summary = $null
try {
    $database = $com.OpenDatabase($msiPath, 0)
    $properties = Get-MsiPropertyMap -Database $database
    $summary = $database.SummaryInformation(0)
    $packageCode = [string]$summary.Property(9)
}
finally {
    if ($null -ne $summary) { Release-ComReference $summary }
    if ($null -ne $database) { Release-ComReference $database }
    [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($com)
}
foreach ($pair in @(@('ProductName','ShadowPlayer 1.0.0 Public Beta'),@('ProductVersion','1.0.0'),@('Manufacturer','KingsleyHK0323'),
    @('ProductCode',$expectedProductCode),@('UpgradeCode',$expectedUpgradeCode))) {
    if (-not $properties.ContainsKey($pair[0]) -or $properties[$pair[0]] -cne $pair[1]) { throw "MSI identity check failed for $($pair[0])." }
}
$productCode = $expectedProductCode
if ($packageCode -cnotmatch '^\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$' -or
    $packageCode -ceq $expectedProductCode -or $packageCode -ceq $expectedUpgradeCode) {
    throw 'MSI PackageCode must be an uppercase braced GUID distinct from ProductCode and UpgradeCode.'
}
if ((Get-ProductState -ProductCode $productCode) -ne -1) { throw 'The candidate ProductCode is already registered; refusing to modify or remove an existing installation.' }
Assert-CurrentUserMsiProductAbsent

$installRoot = Join-Path (Join-Path $env:LOCALAPPDATA 'Programs') 'ShadowPlayer'
$guiPath = Join-Path $installRoot 'ShadowPlayer.exe'
$practicePath = Join-Path $installRoot 'ShadowPlayerPractice.exe'
$startMenuRoot = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
$shortcutFolder = Join-Path $startMenuRoot 'ShadowPlayer 1.0.0 Public Beta'
$shortcutPath = Join-Path $shortcutFolder 'ShadowPlayer 1.0.0 Public Beta.lnk'
$runnerTemp = Get-CanonicalPath $env:RUNNER_TEMP
Assert-NoReparseAncestors -Path $runnerTemp
$systemPath = [Environment]::GetFolderPath([Environment+SpecialFolder]::System)
$msiexecPath = Join-Path $systemPath 'msiexec.exe'
if (-not (Test-Path -LiteralPath $msiexecPath -PathType Leaf)) { throw 'Windows Installer executable is unavailable.' }
$logPath = Join-Path $runnerTemp ('ShadowPlayer-' + $Kind + '-' + [Guid]::NewGuid().ToString('N') + '.msi.log')
$failure = $null
$cleanupFailure = $null
$failureStage = $null
$failureScriptLine = $null
$cleanupFailureStage = $null
$cleanupFailureScriptLine = $null
$failureMsiSummary = $null
$currentStep = 'pre-install state check'
$installReturnCode = $null
$selfCheckExitCode = $null
$uiExitCode = $null
$uninstallCode = $null
$installedByThisTest = $false

try {
    $currentStep = 'artifact install'
    if ($Kind -eq 'exe') {
        $startInfo = [Diagnostics.ProcessStartInfo]::new()
        $startInfo.FileName = $setupPath
        $startInfo.WorkingDirectory = $runnerTemp
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $runnerTemp
        $startInfo.ArgumentList.Add('--ci-silent')
        $process = [Diagnostics.Process]::new()
        $process.StartInfo = $startInfo
        try {
            if (-not $process.Start()) { throw 'Setup EXE process did not start' }
            [void]$process.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
            [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
            if (-not $process.WaitForExit(180000)) {
                try { $process.Kill($true) } catch { }

                throw 'Setup EXE timed out after 180 seconds'
            }

            $installReturnCode = [int]$process.ExitCode
        }
        finally { $process.Dispose() }
    }
    else {
        $installReturnCode = Get-InstallerReturnCode -Executable $msiexecPath -Arguments @('/i',$msiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$logPath) -WorkingDirectory $runnerTemp
    }
    $stateAfterInstall = Get-ProductState -ProductCode $productCode
    if ($stateAfterInstall -ne -1) { $installedByThisTest = $true }
    if ($installReturnCode -notin @(0,3010)) { throw "installer returned code $installReturnCode" }

    $currentStep = 'per-user registration check'
    Assert-Registration -ProductCode $productCode
    $currentStep = 'installed directory and dependency check'
    if (-not (Test-Path -LiteralPath $guiPath -PathType Leaf) -or -not (Test-Path -LiteralPath $practicePath -PathType Leaf) -or
        -not (Test-Path -LiteralPath (Join-Path $installRoot '_internal') -PathType Container) -or
        -not (Test-Path -LiteralPath (Join-Path $installRoot 'ThirdPartyNotices') -PathType Container) -or
        -not (Test-Path -LiteralPath (Join-Path $installRoot 'LICENSE') -PathType Leaf)) {
        throw 'one or more required per-user installation entries are missing'
    }
    Assert-NoReparseAncestors -Path $installRoot
    $currentStep = 'MSI payload extraction'
    $payloadMap = @(Get-InstalledPayloadMapFromMsi -MsiPath $msiPath -TemporaryRoot $runnerTemp)
    Assert-InstalledPayloadMatchesMsi -InstallRoot $installRoot -PayloadMap $payloadMap
    $currentStep = 'Start Menu shortcut check'
    Assert-Shortcut -ShortcutPath $shortcutPath -ExpectedTarget $guiPath

    foreach ($application in @(@('GUI',$guiPath),@('Practice',$practicePath))) {
        $currentStep = "$($application[0]) executable self-check"
        $selfCheckExitCode = $null
        $selfCheck = [Diagnostics.ProcessStartInfo]::new()
        $selfCheck.FileName = [string]$application[1]
        $selfCheck.Arguments = '--self-check'
        $selfCheck.WorkingDirectory = $runnerTemp
        $selfCheck.UseShellExecute = $false
        $selfCheck.CreateNoWindow = $true
        $selfCheck.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
        $selfCheck.RedirectStandardOutput = $true
        $selfCheck.RedirectStandardError = $true
        Set-MinimalWindowsChildEnvironment -StartInfo $selfCheck -TemporaryDirectory $runnerTemp
        $appProcess = [Diagnostics.Process]::new()
        $appProcess.StartInfo = $selfCheck
        try {
            if (-not $appProcess.Start()) { throw "$($application[0]) self-check process did not start" }
            [void]$appProcess.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
            [void]$appProcess.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
            if (-not $appProcess.WaitForExit(120000)) {
                try { $appProcess.Kill($true) } catch { }
                throw "$($application[0]) self-check timed out after 120 seconds"
            }

            $selfCheckExitCode = [int]$appProcess.ExitCode
            if ($selfCheckExitCode -ne 0) { throw "$($application[0]) self-check returned code $selfCheckExitCode" }
        }
        finally { $appProcess.Dispose() }
    }

    $currentStep = 'GUI first-run terms and privacy notice check'
    $uiExitCode = Test-InstalledFirstRunNotice -ExecutablePath $guiPath -WorkingDirectory $runnerTemp
}
catch {
    $failureStage = $currentStep
    $failureScriptLine = Get-PositiveInvocationScriptLine -ErrorRecord $_
    $failure = "Candidate $Kind validation failed at $failureStage."
    if ($null -ne $failureScriptLine) { $failure += " InvocationInfo.ScriptLineNumber=$failureScriptLine." }
    if ($installReturnCode -is [int]) { $failure += " Installer exit code=$installReturnCode." }
    if ($failureStage -match ' executable self-check$' -and $selfCheckExitCode -is [int]) {
        $failure += " Self-check exit code=$selfCheckExitCode."
    }
    if ($failureStage -ceq 'GUI first-run terms and privacy notice check' -and $uiExitCode -is [int]) {
        $failure += " GUI process exit code=$uiExitCode."
    }
    if ($Kind -eq 'msi' -and $failureStage -ceq 'artifact install' -and $installReturnCode -is [int] -and $installReturnCode -notin @(0,3010)) {
        try { $failureMsiSummary = Get-MsiFailureSummary -Path $logPath }
        catch { $failureMsiSummary = 'diagnostics-unavailable' }
        if (-not [string]::IsNullOrWhiteSpace($failureMsiSummary)) { $failure += " MSI diagnostics: $failureMsiSummary." }
    }
}
finally {
    if ($installedByThisTest) {
        try {
            $currentStep = 'candidate uninstall'
            $uninstallCode = Get-InstallerReturnCode -Executable $msiexecPath -Arguments @('/x',$productCode,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$logPath) -WorkingDirectory $runnerTemp
            if ($uninstallCode -notin @(0,3010)) { throw "uninstaller returned code $uninstallCode" }
            if ((Get-ProductState -ProductCode $productCode) -ne -1) { throw 'product registration remains after uninstall' }
            Assert-CurrentUserMsiProductAbsent
            $arp = Get-UserUninstallKey -ProductCode $productCode
            if ($null -ne $arp) { $arp.Dispose(); throw 'current-user product registration remains after uninstall' }
            if (Test-Path -LiteralPath $guiPath -PathType Leaf) { throw 'GUI executable remains after uninstall' }
            if (Test-Path -LiteralPath $shortcutPath -PathType Leaf) { throw 'Start Menu shortcut remains after uninstall' }
            if (Test-Path -LiteralPath $installRoot -PathType Container) { throw 'application directory remains after uninstall' }
        }
        catch {
            $cleanupFailureStage = $currentStep
            $cleanupFailureScriptLine = Get-PositiveInvocationScriptLine -ErrorRecord $_
            $cleanupFailure = 'Candidate cleanup failed; no manual file deletion was attempted.'
        }
    }
}

if ($null -ne $failure) {
    if ($null -ne $cleanupFailure) {
        $cleanupSummary = "Cleanup failed at $cleanupFailureStage."
        if ($null -ne $cleanupFailureScriptLine) { $cleanupSummary += " InvocationInfo.ScriptLineNumber=$cleanupFailureScriptLine." }
        if ($uninstallCode -is [int]) { $cleanupSummary += " Uninstall exit code=$uninstallCode." }
        Write-Output $failure
        Write-Output ($cleanupSummary + ' No manual file deletion was attempted.')
        exit 1
    }
    if ($uninstallCode -is [int]) { $failure += " Uninstall exit code=$uninstallCode." }
    Write-Output $failure
    exit 1
}
if ($null -ne $cleanupFailure) {
    $cleanupSummary = "Candidate cleanup failed at $cleanupFailureStage."
    if ($null -ne $cleanupFailureScriptLine) { $cleanupSummary += " InvocationInfo.ScriptLineNumber=$cleanupFailureScriptLine." }
    if ($uninstallCode -is [int]) { $cleanupSummary += " Uninstall exit code=$uninstallCode." }
    Write-Output ($cleanupSummary + ' No manual file deletion was attempted.')
    exit 1
}
Write-Output 'SHADOWPLAYER_HOSTED_FIRST_RUN_UI_CANCEL_PASS'
Write-Output ("Hosted {0} install, self-check, first-run UI Cancel-close, and identity-scoped uninstall passed (MSI return code {1})." -f $Kind,$installReturnCode)
