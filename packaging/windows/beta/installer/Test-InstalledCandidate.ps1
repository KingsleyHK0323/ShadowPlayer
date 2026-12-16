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

function Get-MsiLogErrorCodeSummary {
    param([Parameter(Mandatory = $true)][string]$Path)
    try {
        if ([string]::IsNullOrWhiteSpace($Path) -or -not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $null }
        $codes = [Collections.Generic.List[string]]::new()
        $pattern = '^\s*(?:(?:MSI \([sc]\) \([0-9A-Fa-f]+:[0-9A-Fa-f]+\) \[[0-9:.]+\]:)\s*)?(?:Note:\s*1:\s*([0-9]{4})(?:\s|$)|Error\s+([0-9]{4})\.)'
        foreach ($line in @(Get-Content -LiteralPath $Path -Tail 500 -ErrorAction Stop)) {
            $regexResult = [regex]::Match([string]$line, $pattern, [Text.RegularExpressions.RegexOptions]::IgnoreCase)
            if ($regexResult.Success) {
                $code = if ($regexResult.Groups[1].Success) { $regexResult.Groups[1].Value } else { $regexResult.Groups[2].Value }
                if (-not $codes.Contains($code)) { $codes.Add($code) }
                if ($codes.Count -ge 5) { break }
            }
        }
        if ($codes.Count -eq 0) { return $null }
        return ($codes -join ',')
    }
    catch { return $null }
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
    $key = Get-UserUninstallKey -ProductCode $ProductCode
    if ($null -eq $key) { throw 'the current-user uninstall registration is missing' }
    try {
        if ([string]$key.GetValue('DisplayName') -cne 'ShadowPlayer 1.0.0 Public Beta' -or
            [string]$key.GetValue('DisplayVersion') -cne '1.0.0' -or
            [string]$key.GetValue('Publisher') -cne 'KingsleyHK0323') {
            throw 'current-user product registration has incorrect display identity'
        }
    }
    finally { $key.Dispose() }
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
$failureMsiErrorCodes = $null
$currentStep = 'pre-install state check'
$installReturnCode = $null
$selfCheckExitCode = $null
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
    if ($Kind -eq 'msi' -and $failureStage -ceq 'artifact install' -and $installReturnCode -is [int] -and $installReturnCode -notin @(0,3010)) {
        $failureMsiErrorCodes = Get-MsiLogErrorCodeSummary -Path $logPath
        if ($null -ne $failureMsiErrorCodes) { $failure += " MSI log numeric error codes=$failureMsiErrorCodes." }
    }
}
finally {
    if ($installedByThisTest) {
        try {
            $currentStep = 'candidate uninstall'
            $uninstallCode = Get-InstallerReturnCode -Executable $msiexecPath -Arguments @('/x',$productCode,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$logPath) -WorkingDirectory $runnerTemp
            if ($uninstallCode -notin @(0,3010)) { throw "uninstaller returned code $uninstallCode" }
            if ((Get-ProductState -ProductCode $productCode) -ne -1) { throw 'product registration remains after uninstall' }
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
Write-Output ("Hosted {0} install, self-check, and identity-scoped uninstall passed (MSI return code {1})." -f $Kind,$installReturnCode)
