#Requires -Version 7.2
# OpenAI-Codex_SourceCode05
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidateSet('v1.0.0','Snapshot-v1.0.1')][string]$Tag,
    [Parameter(Mandatory = $true)][ValidateSet('setup','msi')][string]$Kind,
    [Parameter(Mandatory = $true)][string]$InstallerDirectory,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$MsiSha256,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$SetupSha256,
    [Parameter(Mandatory = $true)][string]$OutFile
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$script:failureStage = 'runner-preflight'
$script:productCodeV100 = '{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}'
$script:productCodeSnapshot = '{88286D65-1B19-4DE5-9623-CD172180311A}'
$script:upgradeCode = '{4A5315AC-1648-50E0-A775-EA9B27AE5C70}'
$script:footerMagic = 'SPSETUPMSI000001'
$script:footerSize = 56

$helperPath = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\beta\installer\WindowsCandidate.MsiTools.psm1'))
if (-not (Test-Path -LiteralPath $helperPath -PathType Leaf)) { throw 'The approved Windows Installer helper module is unavailable.' }
Import-Module -Name $helperPath -Force -ErrorAction Stop
Assert-GitHubHostedWindows

if ($Tag -cnotin @('v1.0.0','Snapshot-v1.0.1') -or $Kind -cnotin @('setup','msi')) {
    throw 'The inventory case tag or installer kind is not allowlisted.'
}

$release = if ($Tag -ceq 'v1.0.0') {
    [pscustomobject]@{
        Tag = 'v1.0.0'
        ProductName = 'ShadowPlayer 1.0.0 Public Beta'
        ProductVersion = '1.0.0'
        ProductCode = $script:productCodeV100
        MsiName = 'ShadowPlayer_1.0.0_x64_en-US.msi'
        SetupName = 'ShadowPlayer_1.0.0_x64-setup.exe'
        StartMenuFolder = 'ShadowPlayer 1.0.0 Public Beta'
        ShortcutName = 'ShadowPlayer 1.0.0 Public Beta.lnk'
        NoticeTitle = 'ShadowPlayer 1.0.0 Public Beta — Terms, privacy and data use'
    }
}
else {
    [pscustomobject]@{
        Tag = 'Snapshot-v1.0.1'
        ProductName = 'ShadowPlayer'
        ProductVersion = '1.0.1'
        ProductCode = $script:productCodeSnapshot
        MsiName = 'ShadowPlayer_1.0.1_x64_en-US.msi'
        SetupName = 'ShadowPlayer_1.0.1_x64-setup.exe'
        StartMenuFolder = 'ShadowPlayer'
        ShortcutName = 'ShadowPlayer.lnk'
        NoticeTitle = 'ShadowPlayer Snapshot v1.0.1 — Terms, privacy and data use'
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

function Get-MsiLongName {
    param([Parameter(Mandatory = $true)][string]$MsiName)
    $separator = $MsiName.IndexOf('|')
    if ($separator -le 0 -or $separator -ne $MsiName.LastIndexOf('|') -or $separator -eq ($MsiName.Length - 1)) {
        throw 'An MSI short and long name mapping is malformed.'
    }
    $shortName = $MsiName.Substring(0,$separator)
    if ($shortName -cnotmatch '^[A-Z0-9~]{1,8}(?:\.[A-Z0-9]{1,3})?$') { throw 'An MSI short name is invalid.' }
    return $MsiName.Substring($separator + 1)
}

function Resolve-MsiAppRelativeDirectory {
    param(
        [Parameter(Mandatory = $true)][string]$DirectoryId,
        [Parameter(Mandatory = $true)]$DirectoryMap
    )
    $segments = [Collections.Generic.List[string]]::new()
    $visited = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $current = $DirectoryId
    while ($current -cne 'APPROOT') {
        if (-not $visited.Add($current) -or -not $DirectoryMap.ContainsKey($current)) {
            throw 'The MSI app directory tree is cyclic or incomplete.'
        }
        $row = $DirectoryMap[$current]
        if ([string]::IsNullOrWhiteSpace([string]$row.Directory_Parent)) { throw 'An MSI payload path is outside APPROOT.' }
        $segments.Add((Get-MsiLongName -MsiName ([string]$row.DefaultDir)))
        $current = [string]$row.Directory_Parent
    }
    $segments.Reverse()
    return ($segments -join '/')
}

function Get-ValidatedMsiPayloadMap {
    param(
        [Parameter(Mandatory = $true)][string]$MsiPath,
        [Parameter(Mandatory = $true)][string]$WorkRoot,
        [Parameter(Mandatory = $true)]$Release
    )
    $installer = $null
    $database = $null
    $summary = $null
    try {
        $installer = New-WindowsInstallerCom
        $database = $installer.OpenDatabase($MsiPath,0)
        $properties = Get-MsiPropertyMap -Database $database
        foreach ($pair in @(
            @('ProductName',$Release.ProductName),
            @('ProductVersion',$Release.ProductVersion),
            @('ProductCode',$Release.ProductCode),
            @('UpgradeCode',$script:upgradeCode),
            @('Manufacturer','KingsleyHK0323')
        )) {
            if (-not $properties.ContainsKey([string]$pair[0]) -or $properties[[string]$pair[0]] -cne [string]$pair[1]) {
                throw 'The MSI identity does not match the selected public release.'
            }
        }
        if ($properties.ContainsKey('ALLUSERS') -or $properties.ContainsKey('MSIINSTALLPERUSER')) {
            throw 'The MSI is not fixed to the expected per-user installation contract.'
        }
        $summary = $database.SummaryInformation(0)
        if ([int]$summary.Property(1) -ne 0 -or [string]$summary.Property(7) -cne 'x64;1033' -or [int]$summary.Property(14) -lt 500) {
            throw 'The MSI summary does not declare the expected Unicode x64 package.'
        }
        $packageCode = [string]$summary.Property(9)
        if ($packageCode -cnotmatch '^\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$' -or
            $packageCode -ceq [string]$Release.ProductCode -or $packageCode -ceq $script:upgradeCode) {
            throw 'The MSI PackageCode is malformed or collides with a product identity.'
        }
        Release-ComReference $summary
        $summary = $null

        $tables = @(
            Read-MsiRows -Database $database -Table '_Tables' -Columns @('Name') |
                ForEach-Object { [string]$_.Name }
        )
        if ($tables -ccontains 'CustomAction') { throw 'Custom actions are outside the installed-file inventory contract.' }

        $directoryRows = @(Read-MsiRows -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir'))
        $directoryMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($row in $directoryRows) { $directoryMap.Add([string]$row.Directory,$row) }
        foreach ($requiredId in @('TARGETDIR','LocalAppDataFolder','ProgramMenuFolder','USERPROGRAMS','APPROOT','STARTMENUDIR')) {
            if (-not $directoryMap.ContainsKey($requiredId)) { throw 'The MSI is missing a required install directory row.' }
        }
        if ([string]$directoryMap['USERPROGRAMS'].Directory_Parent -cne 'LocalAppDataFolder' -or
            [string]$directoryMap['USERPROGRAMS'].DefaultDir -cne 'PROGRA~1|Programs' -or
            [string]$directoryMap['APPROOT'].Directory_Parent -cne 'USERPROGRAMS' -or
            (Get-MsiLongName -MsiName ([string]$directoryMap['APPROOT'].DefaultDir)) -cne 'ShadowPlayer' -or
            [string]$directoryMap['STARTMENUDIR'].Directory_Parent -cne 'ProgramMenuFolder' -or
            (Get-MsiLongName -MsiName ([string]$directoryMap['STARTMENUDIR'].DefaultDir)) -cne [string]$Release.StartMenuFolder) {
            throw 'The MSI app or Start Menu destination differs from the approved per-user layout.'
        }

        $componentRows = @(Read-MsiRows -Database $database -Table 'Component' -Columns @('Component','Directory_'))
        $componentMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($row in $componentRows) { $componentMap.Add([string]$row.Component,$row) }
        $fileRows = @(Read-MsiRows -Database $database -Table 'File' -Columns @('File','Component_','FileName','FileSize'))
        if ($fileRows.Count -lt 1 -or $fileRows.Count -gt 30000) { throw 'The MSI File table count is outside the bounded inventory limit.' }
        $mediaRows = @(Read-MsiRows -Database $database -Table 'Media' -Columns @('Cabinet'))
        if ($mediaRows.Count -ne 1 -or [string]$mediaRows[0].Cabinet -cnotmatch '^#[-A-Za-z0-9_.]+$') {
            throw 'The MSI must use exactly one embedded payload cabinet.'
        }
        $cabinetName = ([string]$mediaRows[0].Cabinet).Substring(1)

        $shortcutRows = @(Read-MsiRows -Database $database -Table 'Shortcut' -Columns @('Directory_','Name','Target','Arguments','Description','WkDir'))
        $expectedShortcutMapping = 'SHAD1~1.LNK|' + [string]$Release.ShortcutName
        if ($shortcutRows.Count -ne 1 -or [string]$shortcutRows[0].Directory_ -cne 'STARTMENUDIR' -or
            [string]$shortcutRows[0].Name -cne $expectedShortcutMapping -or
            (Get-MsiLongName -MsiName ([string]$shortcutRows[0].Name)) -cne [string]$Release.ShortcutName -or
            [string]$shortcutRows[0].Target -cne '[APPROOT]ShadowPlayer.exe' -or
            -not [string]::IsNullOrEmpty([string]$shortcutRows[0].Arguments) -or
            [string]$shortcutRows[0].Description -cne [string]$Release.ProductName -or
            [string]$shortcutRows[0].WkDir -cne 'APPROOT') {
            throw 'The MSI Start Menu shortcut differs from the release identity.'
        }

        $cabinetPath = Join-Path $WorkRoot 'payload.cab'
        Export-MsiStream -Installer $installer -Database $database -Name $cabinetName -Destination $cabinetPath
        $extractRoot = Join-Path $WorkRoot 'payload'
        if (Test-Path -LiteralPath $extractRoot) { throw 'The private MSI extraction directory is not fresh.' }
        [void][IO.Directory]::CreateDirectory($extractRoot)
        Assert-NoReparseAncestors -Path $extractRoot
        $expandPath = Join-Path $env:WINDIR 'System32\expand.exe'
        if (-not (Test-Path -LiteralPath $expandPath -PathType Leaf)) { throw 'The Windows cabinet expansion utility is unavailable.' }
        Assert-NoReparseAncestors -Path $expandPath
        $expandInfo = [Diagnostics.ProcessStartInfo]::new()
        $expandInfo.FileName = $expandPath
        $expandInfo.UseShellExecute = $false
        $expandInfo.CreateNoWindow = $true
        $expandInfo.RedirectStandardOutput = $true
        $expandInfo.RedirectStandardError = $true
        $expandInfo.ArgumentList.Add('-F:*')
        $expandInfo.ArgumentList.Add($cabinetPath)
        $expandInfo.ArgumentList.Add($extractRoot)
        $expandProcess = [Diagnostics.Process]::new()
        $expandProcess.StartInfo = $expandInfo
        try {
            if (-not $expandProcess.Start()) { throw 'The embedded MSI cabinet could not be expanded.' }
            $stdoutTask = $expandProcess.StandardOutput.ReadToEndAsync()
            $stderrTask = $expandProcess.StandardError.ReadToEndAsync()
            if (-not $expandProcess.WaitForExit(60000)) {
                try { $expandProcess.Kill() } catch { }
                [void]$expandProcess.WaitForExit(5000)
                throw 'The bounded embedded MSI cabinet expansion timed out.'
            }
            [void]$stdoutTask.GetAwaiter().GetResult()
            [void]$stderrTask.GetAwaiter().GetResult()
            if ([int]$expandProcess.ExitCode -ne 0) { throw 'The embedded MSI cabinet expansion failed.' }
        }
        finally { $expandProcess.Dispose() }

        $cabinetItems = @(Get-ChildItem -LiteralPath $extractRoot -Force)
        if ($cabinetItems.Count -ne $fileRows.Count -or @($cabinetItems | Where-Object { $_.PSIsContainer }).Count -ne 0) {
            throw 'The embedded cabinet entries do not match the MSI File table count.'
        }
        $cabinetById = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($item in $cabinetItems) {
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or $item.Length -lt 0) {
                throw 'An embedded cabinet entry is not an ordinary file.'
            }
            Assert-NoReparseAncestors -Path $item.FullName
            $cabinetById.Add([string]$item.Name,$item)
        }

        $payload = [Collections.Generic.List[object]]::new()
        $seenFileIds = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        $seenPayloadPaths = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
        foreach ($file in $fileRows) {
            $fileId = [string]$file.File
            if (-not $seenFileIds.Add($fileId) -or -not $cabinetById.ContainsKey($fileId) -or
                -not $componentMap.ContainsKey([string]$file.Component_)) {
                throw 'The MSI File, Component, and cabinet mappings are incomplete or duplicated.'
            }
            [long]$size = 0
            if (-not [long]::TryParse([string]$file.FileSize,[ref]$size) -or $size -lt 0) { throw 'An MSI payload file size is invalid.' }
            $component = $componentMap[[string]$file.Component_]
            $relativeDirectory = Resolve-MsiAppRelativeDirectory -DirectoryId ([string]$component.Directory_) -DirectoryMap $directoryMap
            $longName = Get-MsiLongName -MsiName ([string]$file.FileName)
            $relativePath = if ($relativeDirectory.Length -eq 0) { $longName } else { $relativeDirectory + '/' + $longName }
            Assert-SafeRelativePayloadPath -RelativePath $relativePath
            if (-not $seenPayloadPaths.Add($relativePath)) { throw 'The MSI contains case-insensitive duplicate app payload paths.' }
            $cabinetFile = $cabinetById[$fileId]
            if ([long]$cabinetFile.Length -ne $size) { throw 'An embedded cabinet file size differs from the MSI File table.' }
            $payload.Add([pscustomobject]@{
                Path = $relativePath
                Size = $size
                Sha256 = (Get-Sha256Hex -Path $cabinetFile.FullName)
            })
        }
        if ($cabinetById.Count -ne $seenFileIds.Count) { throw 'The embedded cabinet contains an unreferenced payload file.' }
        return $payload.ToArray()
    }
    finally {
        if ($null -ne $summary) { Release-ComReference $summary }
        if ($null -ne $database) { Release-ComReference $database }
        if ($null -ne $installer) { Release-ComReference $installer }
    }
}

function Assert-SetupEmbeddedMsi {
    param(
        [Parameter(Mandatory = $true)][string]$SetupPath,
        [Parameter(Mandatory = $true)][string]$MsiPath,
        [Parameter(Mandatory = $true)][string]$ExpectedMsiSha256,
        [Parameter(Mandatory = $true)][string]$TemporaryPath
    )
    $setup = [IO.File]::OpenRead($SetupPath)
    try {
        if ($setup.Length -le $script:footerSize) { throw 'Setup executable is too short to contain its embedded MSI footer.' }
        [void]$setup.Seek(-$script:footerSize,[IO.SeekOrigin]::End)
        $footer = [byte[]]::new($script:footerSize)
        if ($setup.Read($footer,0,$footer.Length) -ne $footer.Length) { throw 'Setup executable footer is truncated.' }
        [long]$embeddedLength = [BitConverter]::ToInt64($footer,0)
        $footerHash = [Convert]::ToHexString($footer[8..39]).ToLowerInvariant()
        $magic = [Text.Encoding]::ASCII.GetString($footer[40..55])
        if ($magic -cne $script:footerMagic -or $embeddedLength -le 0 -or $embeddedLength -gt 1500000000) {
            throw 'Setup executable embedded-MSI footer is invalid.'
        }
        [long]$offset = $setup.Length - $script:footerSize - $embeddedLength
        if ($offset -le 0) { throw 'Setup executable embedded-MSI boundary is invalid.' }
        if ($footerHash -cne $ExpectedMsiSha256 -or $footerHash -cne (Get-Sha256Hex -Path $MsiPath)) {
            throw 'Setup executable footer does not match the standalone MSI SHA-256.'
        }
        if ((Get-Item -LiteralPath $MsiPath).Length -ne $embeddedLength) {
            throw 'Setup executable embedded MSI length differs from the standalone MSI.'
        }
        if (Test-Path -LiteralPath $TemporaryPath) { throw 'The private embedded-MSI path is not fresh.' }
        $setup.Position = $offset
        $output = [IO.File]::Open($TemporaryPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try {
            [long]$remaining = $embeddedLength
            $buffer = [byte[]]::new(65536)
            while ($remaining -gt 0) {
                $wanted = [int][Math]::Min($buffer.Length,$remaining)
                $count = $setup.Read($buffer,0,$wanted)
                if ($count -le 0) { throw 'Setup executable embedded MSI ended early.' }
                $output.Write($buffer,0,$count)
                $remaining -= $count
            }
            $output.Flush($true)
        }
        finally { $output.Dispose() }
    }
    finally { $setup.Dispose() }
    if ((Get-Sha256Hex -Path $TemporaryPath) -cne $ExpectedMsiSha256) {
        throw 'Setup executable embedded bytes do not equal the standalone MSI.'
    }
}

function Get-ProductState {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    $installer = New-WindowsInstallerCom
    try { return [int]$installer.ProductState($ProductCode) }
    finally { Release-ComReference $installer }
}

$registrationInteropSource = @'
using System;
using System.Runtime.InteropServices;
using System.Text;

namespace ShadowPlayerInstalledInventory {
    public sealed class ProductQueryResult {
        public uint ErrorCode { get; private set; }
        public string Value { get; private set; }

        public ProductQueryResult(uint errorCode, string value) {
            ErrorCode = errorCode;
            Value = value;
        }
    }

    public static class CurrentUserProduct {
        private const string ProductV100 = "{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}";
        private const string ProductSnapshot = "{88286D65-1B19-4DE5-9623-CD172180311A}";
        private const uint UserUnmanagedContext = 2;
        private const uint ErrorSuccess = 0;
        private const uint ErrorUnknownProduct = 1605;
        private const int BufferCapacity = 512;

        [DllImport("msi.dll", EntryPoint = "MsiGetProductInfoExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint MsiGetProductInfoExW(
            string productCode, string userSid, uint context, string property,
            StringBuilder valueBuffer, ref uint valueLength);

        public static ProductQueryResult Query(string productCode, string property) {
            if ((!String.Equals(productCode, ProductV100, StringComparison.Ordinal) &&
                 !String.Equals(productCode, ProductSnapshot, StringComparison.Ordinal)) ||
                (!String.Equals(property, "State", StringComparison.Ordinal) &&
                 !String.Equals(property, "InstalledProductName", StringComparison.Ordinal) &&
                 !String.Equals(property, "VersionString", StringComparison.Ordinal) &&
                 !String.Equals(property, "Publisher", StringComparison.Ordinal))) {
                throw new InvalidOperationException("The requested installer identity is not allowlisted.");
            }
            StringBuilder valueBuffer = new StringBuilder(BufferCapacity);
            uint valueLength = (uint)BufferCapacity;
            uint errorCode = MsiGetProductInfoExW(productCode, null, UserUnmanagedContext, property, valueBuffer, ref valueLength);
            if (errorCode == ErrorUnknownProduct) return new ProductQueryResult(errorCode, null);
            if (errorCode != ErrorSuccess || valueLength >= BufferCapacity || valueLength != (uint)valueBuffer.Length) {
                throw new InvalidOperationException("Windows Installer did not return a complete identity value.");
            }
            return new ProductQueryResult(errorCode, valueBuffer.ToString());
        }
    }
}
'@
Add-Type -TypeDefinition $registrationInteropSource -Language CSharp -ErrorAction Stop

function Get-CurrentUserProductValue {
    param(
        [Parameter(Mandatory = $true)][string]$ProductCode,
        [Parameter(Mandatory = $true)][ValidateSet('State','InstalledProductName','VersionString','Publisher')][string]$Property
    )
    return [ShadowPlayerInstalledInventory.CurrentUserProduct]::Query($ProductCode,$Property)
}

function Get-UserUninstallKeyPath {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    return 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + $ProductCode
}

function Assert-ProductAbsent {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    if ((Get-ProductState -ProductCode $ProductCode) -ne -1) { throw 'A guarded product is already registered for this user.' }
    $query = Get-CurrentUserProductValue -ProductCode $ProductCode -Property 'State'
    if ([uint32]$query.ErrorCode -ne [uint32]1605) { throw 'The guarded product could not be proven absent for this user.' }
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey((Get-UserUninstallKeyPath -ProductCode $ProductCode),$false)
    if ($null -ne $key) { $key.Dispose(); throw 'A guarded product uninstall entry already exists for this user.' }
}

function Assert-ProductRegistered {
    param([Parameter(Mandatory = $true)]$Release)
    if ((Get-ProductState -ProductCode $Release.ProductCode) -ne 5) { throw 'The expected product was not registered after installation.' }
    foreach ($pair in @(
        @('State','5'),
        @('InstalledProductName',[string]$Release.ProductName),
        @('VersionString',[string]$Release.ProductVersion),
        @('Publisher','KingsleyHK0323')
    )) {
        $query = Get-CurrentUserProductValue -ProductCode $Release.ProductCode -Property ([string]$pair[0])
        if ([uint32]$query.ErrorCode -ne 0 -or [string]$query.Value -cne [string]$pair[1]) {
            throw 'The registered product identity differs from the selected release.'
        }
    }
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey((Get-UserUninstallKeyPath -ProductCode $Release.ProductCode),$false)
    if ($null -ne $key) {
        try {
            if ([string]$key.GetValue('DisplayName') -cne [string]$Release.ProductName -or
                [string]$key.GetValue('DisplayVersion') -cne [string]$Release.ProductVersion -or
                [string]$key.GetValue('Publisher') -cne 'KingsleyHK0323') {
                throw 'The current-user uninstall display identity differs from the selected release.'
            }
        }
        finally { $key.Dispose() }
    }
}

function Assert-AllGuardedProductsAbsent {
    param([Parameter(Mandatory = $true)][string]$ExceptProductCode)
    foreach ($code in @($script:productCodeV100,$script:productCodeSnapshot)) {
        if ($code -cne $ExceptProductCode) { Assert-ProductAbsent -ProductCode $code }
    }
}

function Invoke-BoundedProcess {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory,
        [Parameter(Mandatory = $true)][int]$TimeoutMilliseconds
    )
    $info = [Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $Executable
    $info.WorkingDirectory = $WorkingDirectory
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    foreach ($argument in $Arguments) { $info.ArgumentList.Add($argument) }
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $info
    try {
        if (-not $process.Start()) { throw 'The bounded installer process did not start.' }
        if (-not $process.WaitForExit($TimeoutMilliseconds)) {
            try { $process.Kill() } catch { }
            [void]$process.WaitForExit(5000)
            throw 'The bounded installer process timed out.'
        }
        return [int]$process.ExitCode
    }
    finally { $process.Dispose() }
}

function Get-RunnerChildPath {
    param(
        [Parameter(Mandatory = $true)][string]$RunnerRoot,
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$Description,
        [switch]$File
    )
    if (-not [IO.Path]::IsPathRooted($Path)) { throw "$Description must be an absolute RUNNER_TEMP path." }
    $full = Get-CanonicalPath $Path
    $containingDirectory = if ($File) { Get-CanonicalPath ([IO.Path]::GetDirectoryName($full)) } else { $full }
    $parent = Get-CanonicalPath ([IO.Path]::GetDirectoryName($containingDirectory))
    if ($parent -cne $RunnerRoot -or -not (Test-PathWithin -Parent $RunnerRoot -Child $full)) {
        throw "$Description must be in a direct child of RUNNER_TEMP."
    }
    Assert-NoReparseAncestors -Path $full
    return $full
}

function Assert-InventoryPortablePath {
    param([Parameter(Mandatory = $true)][string]$Path)
    if ($Path -cnotmatch '^%(?:LOCALAPPDATA|APPDATA|PROGRAMDATA|USERPROFILE|TEMP|WINDIR|PROGRAMS)%\\') {
        throw 'An inventory path is outside the approved environment-prefix allowlist.'
    }
    $separator = $Path.IndexOf([char]92)
    if ($separator -lt 0 -or $separator -eq ($Path.Length - 1) -or $Path.Contains(':')) {
        throw 'An inventory path is empty or contains a drive or stream component.'
    }
    $relative = $Path.Substring($separator + 1)
    $segments = $relative.Split([char[]]@([char]92))
    foreach ($segment in $segments) {
        if ([string]::IsNullOrWhiteSpace($segment) -or $segment -in @('.','..') -or
            $segment.EndsWith('.') -or $segment.EndsWith(' ') -or $segment -match '[<>:"|?*\x00-\x1F]') {
            throw 'An inventory path contains an unsafe Windows path segment.'
        }
    }
    Assert-SafeRelativePayloadPath -RelativePath $relative.Replace([string][char]92,'/')
}

function ConvertTo-PortableInventoryPath {
    param([Parameter(Mandatory = $true)][string]$FullPath)
    $full = Get-CanonicalPath $FullPath
    $roots = [Collections.Generic.List[object]]::new()
    foreach ($item in @(
        @('%LOCALAPPDATA%',$env:LOCALAPPDATA),
        @('%APPDATA%',$env:APPDATA),
        @('%PROGRAMDATA%',$env:PROGRAMDATA),
        @('%USERPROFILE%',$env:USERPROFILE),
        @('%TEMP%',$env:TEMP),
        @('%WINDIR%',$env:WINDIR)
    )) {
        if (-not [string]::IsNullOrWhiteSpace([string]$item[1])) {
            $roots.Add([pscustomobject]@{ Token=[string]$item[0]; Root=(Get-CanonicalPath ([string]$item[1])) })
        }
    }
    $programs = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
    if ([string]::IsNullOrWhiteSpace($programs)) { throw 'The current-user Programs known folder is unavailable.' }
    $programsRoot = Get-CanonicalPath $programs
    $appDataRoot = Get-CanonicalPath $env:APPDATA
    $appDataPrograms = Get-CanonicalPath (Join-Path $appDataRoot 'Microsoft\Windows\Start Menu\Programs')
    if (-not $programsRoot.Equals($appDataPrograms,[StringComparison]::OrdinalIgnoreCase)) {
        $roots.Insert(0,[pscustomobject]@{ Token='%PROGRAMS%'; Root=$programsRoot })
    }
    foreach ($root in $roots) {
        if ($full.Equals([string]$root.Root,[StringComparison]::OrdinalIgnoreCase)) { return [string]$root.Token }
        $prefix = ([string]$root.Root) + [IO.Path]::DirectorySeparatorChar
        if ($full.StartsWith($prefix,[StringComparison]::OrdinalIgnoreCase)) {
            $suffix = $full.Substring($prefix.Length).Replace('/','\')
            $portable = [string]$root.Token + '\' + $suffix
            Assert-InventoryPortablePath -Path $portable
            return $portable
        }
    }
    throw 'An observed install path cannot be represented by an approved environment prefix.'
}

function Get-DirectChildSignature {
    param([Parameter(Mandatory = $true)][string]$DirectoryPath)
    $names = [Collections.Generic.List[string]]::new()
    $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($childPath in [IO.Directory]::EnumerateFileSystemEntries($DirectoryPath)) {
        $attributes = [IO.File]::GetAttributes($childPath)
        if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'A scoped app directory contains a reparse point.' }
        $name = [IO.Path]::GetFileName($childPath)
        if (-not $seen.Add($name)) { throw 'A scoped app directory contains a case-insensitive name collision.' }
        $kind = if (($attributes -band [IO.FileAttributes]::Directory) -ne 0) { 'directory' } else { 'file' }
        $names.Add($kind + ':' + $name)
    }
    $sorted = [string[]]$names.ToArray()
    [Array]::Sort($sorted,[StringComparer]::OrdinalIgnoreCase)
    return ($sorted -join "`n")
}

function Get-ScopedTree {
    param([Parameter(Mandatory = $true)][string]$RootPath)
    $root = Get-CanonicalPath $RootPath
    if (-not (Test-Path -LiteralPath $root -PathType Container)) { throw 'A required scoped application directory is missing.' }
    Assert-NoReparseAncestors -Path $root
    $entries = [Collections.Generic.List[object]]::new()
    $stack = [Collections.Generic.Stack[string]]::new()
    $stack.Push($root)
    while ($stack.Count -gt 0) {
        $directory = $stack.Pop()
        $directoryAttributes = [IO.File]::GetAttributes($directory)
        if (($directoryAttributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
            ($directoryAttributes -band [IO.FileAttributes]::Directory) -eq 0) {
            throw 'A scoped app directory changed type or became a reparse point.'
        }
        $relativeDirectory = if ($directory.Equals($root,[StringComparison]::OrdinalIgnoreCase)) {
            ''
        } else {
            $directory.Substring($root.Length).TrimStart([char[]]@([char]92,[char]47)).Replace([string][char]92,'/')
        }
        $entries.Add([pscustomobject]@{ FullPath=$directory; RelativePath=$relativeDirectory; Kind='directory' })
        foreach ($childPath in [IO.Directory]::EnumerateFileSystemEntries($directory)) {
            $attributes = [IO.File]::GetAttributes($childPath)
            if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'A scoped app tree contains a reparse point.' }
            if (($attributes -band [IO.FileAttributes]::Directory) -ne 0) {
                $stack.Push($childPath)
            }
            else {
                $relativeFile = $childPath.Substring($root.Length).TrimStart([char[]]@([char]92,[char]47)).Replace([string][char]92,'/')
                Assert-SafeRelativePayloadPath -RelativePath $relativeFile
                $entries.Add([pscustomobject]@{ FullPath=$childPath; RelativePath=$relativeFile; Kind='file' })
            }
            if ($entries.Count -gt 35000) { throw 'The scoped app tree exceeds the bounded inventory limit.' }
        }
    }
    return $entries.ToArray()
}

function New-InventoryRecord {
    param(
        [Parameter(Mandatory = $true)][string]$FullPath,
        [Parameter(Mandatory = $true)][ValidateSet('file','directory','shortcut')][string]$Kind,
        [Parameter(Mandatory = $true)][ValidateSet('installed','firstRun')][string]$Stage,
        [Parameter(Mandatory = $true)]$SeenPaths
    )
    $portablePath = ConvertTo-PortableInventoryPath -FullPath $FullPath
    if (-not $SeenPaths.Add($portablePath)) { throw 'The inventory contains a case-insensitive duplicate path.' }
    $attributes = [IO.File]::GetAttributes($FullPath)
    if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'An inventory path is a reparse point.' }
    $hidden = (($attributes -band [IO.FileAttributes]::Hidden) -ne 0)
    $system = (($attributes -band [IO.FileAttributes]::System) -ne 0)
    $length = $null
    $sha256 = $null
    $childSignature = $null
    if ($Kind -eq 'directory') {
        if (($attributes -band [IO.FileAttributes]::Directory) -eq 0) { throw 'An inventory directory changed type.' }
        $childSignature = Get-DirectChildSignature -DirectoryPath $FullPath
    }
    else {
        if (($attributes -band [IO.FileAttributes]::Directory) -ne 0) { throw 'An inventory file changed type.' }
        $length = [long]([IO.FileInfo]::new($FullPath).Length)
        $sha256 = Get-Sha256Hex -Path $FullPath
    }
    return [pscustomobject]@{
        Path = $portablePath
        Kind = $Kind
        Hidden = [bool]$hidden
        System = [bool]$system
        Stage = $Stage
        FullPath = $FullPath
        SnapshotAttributes = [int]$attributes
        SnapshotLength = $length
        SnapshotSha256 = $sha256
        SnapshotChildSignature = $childSignature
    }
}

function Get-AfterRemovalStatus {
    param([Parameter(Mandatory = $true)]$Record)
    try {
        $attributes = [IO.File]::GetAttributes([string]$Record.FullPath)
    }
    catch [IO.FileNotFoundException] { return 'removed' }
    catch [IO.DirectoryNotFoundException] { return 'removed' }
    catch { return 'unknown' }
    if (($attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { return 'unknown' }
    $hidden = (($attributes -band [IO.FileAttributes]::Hidden) -ne 0)
    $system = (($attributes -band [IO.FileAttributes]::System) -ne 0)
    if ($hidden -ne [bool]$Record.Hidden -or $system -ne [bool]$Record.System) { return 'changed' }
    if ([string]$Record.Kind -eq 'directory') {
        if (($attributes -band [IO.FileAttributes]::Directory) -eq 0) { return 'changed' }
        try {
            $signature = Get-DirectChildSignature -DirectoryPath ([string]$Record.FullPath)
            if ($signature -ceq [string]$Record.SnapshotChildSignature) { return 'retained' }
            return 'changed'
        }
        catch { return 'unknown' }
    }
    if (($attributes -band [IO.FileAttributes]::Directory) -ne 0) { return 'changed' }
    try {
        $length = [long]([IO.FileInfo]::new([string]$Record.FullPath).Length)
        if ($length -eq [long]$Record.SnapshotLength -and
            (Get-Sha256Hex -Path ([string]$Record.FullPath)) -ceq [string]$Record.SnapshotSha256) { return 'retained' }
        return 'changed'
    }
    catch { return 'unknown' }
}

function Get-VerifiedShortcutPath {
    param(
        [Parameter(Mandatory = $true)][string]$ShortcutPath,
        [Parameter(Mandatory = $true)][string]$ExpectedTarget,
        [Parameter(Mandatory = $true)][string]$ExpectedDescription,
        [Parameter(Mandatory = $true)][string]$ExpectedWorkingDirectory
    )
    if (-not (Test-Path -LiteralPath $ShortcutPath -PathType Leaf)) { throw 'The selected product Start Menu shortcut is missing.' }
    Assert-NoReparseAncestors -Path $ShortcutPath
    $shellType = [Type]::GetTypeFromProgID('WScript.Shell')
    if ($null -eq $shellType) { throw 'The Windows shortcut inspection API is unavailable.' }
    $shell = [Activator]::CreateInstance($shellType)
    $shortcut = $null
    try {
        $shortcut = $shell.CreateShortcut($ShortcutPath)
        $target = Get-CanonicalPath ([string]$shortcut.TargetPath)
        $working = Get-CanonicalPath ([string]$shortcut.WorkingDirectory)
        if (-not $target.Equals((Get-CanonicalPath $ExpectedTarget),[StringComparison]::OrdinalIgnoreCase) -or
            -not $working.Equals((Get-CanonicalPath $ExpectedWorkingDirectory),[StringComparison]::OrdinalIgnoreCase) -or
            [string]$shortcut.Description -cne $ExpectedDescription -or [string]$shortcut.Arguments -cne '') {
            throw 'The selected product Start Menu shortcut identity is invalid.'
        }
    }
    finally {
        if ($null -ne $shortcut) { Release-ComReference $shortcut }
        Release-ComReference $shell
    }
}

$firstRunWindowInteropSource = @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

namespace ShadowPlayerInstalledInventory {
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
        private struct RECT { public int Left; public int Top; public int Right; public int Bottom; }
        [DllImport("user32.dll", SetLastError = true)] private static extern bool EnumWindows(EnumWindowsCallback callback, IntPtr lParam);
        [DllImport("user32.dll", SetLastError = true)] private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
        [DllImport("user32.dll", SetLastError = true)] private static extern bool IsWindowVisible(IntPtr hWnd);
        [DllImport("user32.dll", SetLastError = true)] private static extern bool IsIconic(IntPtr hWnd);
        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)] private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int maxCount);
        [DllImport("user32.dll", SetLastError = true)] private static extern bool GetWindowRect(IntPtr hWnd, out RECT rect);
        [DllImport("user32.dll", SetLastError = true)] private static extern IntPtr SendMessageTimeout(IntPtr hWnd, uint message, UIntPtr wParam, IntPtr lParam, uint flags, uint timeoutMilliseconds, out UIntPtr result);
        private const uint WmNull = 0x0000;
        private const uint WmClose = 0x0010;
        private const uint SmtoAbortIfHung = 0x0002;

        public static WindowSnapshot[] GetVisibleOwnedWindows(uint targetProcessId) {
            var results = new List<WindowSnapshot>();
            EnumWindowsCallback callback = delegate(IntPtr hWnd, IntPtr lParam) {
                uint processId;
                GetWindowThreadProcessId(hWnd, out processId);
                if (processId != targetProcessId || !IsWindowVisible(hWnd)) return true;
                var title = new StringBuilder(512);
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
            if (!EnumWindows(callback, IntPtr.Zero)) throw new InvalidOperationException("Owned windows could not be inspected.");
            GC.KeepAlive(callback);
            return results.ToArray();
        }

        public static bool IsResponsive(IntPtr hWnd, uint targetProcessId, string expectedTitle, uint timeoutMilliseconds) {
            uint processId;
            GetWindowThreadProcessId(hWnd, out processId);
            if (processId != targetProcessId || !IsWindowVisible(hWnd) || IsIconic(hWnd)) return false;
            var title = new StringBuilder(512);
            GetWindowText(hWnd, title, title.Capacity);
            if (!String.Equals(title.ToString(), expectedTitle, StringComparison.Ordinal)) return false;
            UIntPtr result;
            return SendMessageTimeout(hWnd, WmNull, UIntPtr.Zero, IntPtr.Zero, SmtoAbortIfHung, timeoutMilliseconds, out result) != IntPtr.Zero;
        }

        public static bool CloseWithWmClose(IntPtr hWnd, uint targetProcessId, string expectedTitle, uint timeoutMilliseconds) {
            if (!IsResponsive(hWnd, targetProcessId, expectedTitle, timeoutMilliseconds)) return false;
            UIntPtr result;
            return SendMessageTimeout(hWnd, WmClose, UIntPtr.Zero, IntPtr.Zero, SmtoAbortIfHung, timeoutMilliseconds, out result) != IntPtr.Zero;
        }
    }
}
'@
Add-Type -TypeDefinition $firstRunWindowInteropSource -Language CSharp -ErrorAction Stop

function Set-IsolatedChildEnvironment {
    param(
        [Parameter(Mandatory = $true)][Diagnostics.ProcessStartInfo]$StartInfo,
        [Parameter(Mandatory = $true)][string]$ProfileRoot
    )
    $localAppData = Join-Path $ProfileRoot 'LocalAppData'
    $roamingAppData = Join-Path $ProfileRoot 'RoamingAppData'
    $temporaryDirectory = Join-Path $ProfileRoot 'Temp'
    foreach ($directory in @($localAppData,$roamingAppData,$temporaryDirectory)) {
        [void][IO.Directory]::CreateDirectory($directory)
        Assert-NoReparseAncestors -Path $directory
    }
    $environment = $StartInfo.Environment
    $environment.Clear()
    $windowsDirectory = [Environment]::GetFolderPath([Environment+SpecialFolder]::Windows)
    $systemDirectory = [Environment]::GetFolderPath([Environment+SpecialFolder]::System)
    if ([string]::IsNullOrWhiteSpace($windowsDirectory) -or [string]::IsNullOrWhiteSpace($systemDirectory)) {
        throw 'The Windows system directories are unavailable for the isolated application launch.'
    }
    foreach ($name in @(
        'COMSPEC','NUMBER_OF_PROCESSORS','OS','PROCESSOR_ARCHITECTURE','PROCESSOR_IDENTIFIER','PROCESSOR_LEVEL',
        'PROCESSOR_REVISION','ProgramData','ProgramFiles','ProgramFiles(x86)','PUBLIC','SystemDrive','PATHEXT'
    )) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if (-not [string]::IsNullOrWhiteSpace($value)) { $environment[$name] = $value }
    }
    $driveRoot = [IO.Path]::GetPathRoot($ProfileRoot)
    $drive = $driveRoot.TrimEnd([IO.Path]::DirectorySeparatorChar,[IO.Path]::AltDirectorySeparatorChar)
    $homePath = $ProfileRoot.Substring($drive.Length)
    $environment['SystemRoot'] = $windowsDirectory
    $environment['WINDIR'] = $windowsDirectory
    $environment['PATH'] = $systemDirectory + [IO.Path]::PathSeparator + $windowsDirectory
    $environment['USERPROFILE'] = $ProfileRoot
    $environment['HOME'] = $ProfileRoot
    $environment['HOMEDRIVE'] = $drive
    $environment['HOMEPATH'] = $homePath
    $environment['APPDATA'] = $roamingAppData
    $environment['LOCALAPPDATA'] = $localAppData
    $environment['TEMP'] = $temporaryDirectory
    $environment['TMP'] = $temporaryDirectory
}

function Test-InstalledFirstRunNotice {
    param(
        [Parameter(Mandatory = $true)][string]$ExecutablePath,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory,
        [Parameter(Mandatory = $true)][string]$ProfileRoot,
        [Parameter(Mandatory = $true)][string]$ExpectedTitle
    )
    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $ExecutablePath
    $startInfo.WorkingDirectory = $WorkingDirectory
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $false
    $startInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
    Set-IsolatedChildEnvironment -StartInfo $startInfo -ProfileRoot $ProfileRoot
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    $started = $false
    try {
        if (-not $process.Start()) { throw 'The installed GUI process did not start.' }
        $started = $true
        $deadline = [Diagnostics.Stopwatch]::StartNew()
        $notice = $null
        while ($deadline.ElapsedMilliseconds -lt 60000) {
            if ($process.HasExited) { throw 'The installed GUI exited before its first-run notice appeared.' }
            $windows = @([ShadowPlayerInstalledInventory.NativeWindow]::GetVisibleOwnedWindows([uint32]$process.Id))
            $matching = @($windows | Where-Object {
                $_.ProcessId -eq [uint32]$process.Id -and $_.Visible -and -not $_.Minimized -and
                $_.Width -gt 0 -and $_.Height -gt 0 -and $_.Title -ceq $ExpectedTitle
            })
            if ($matching.Count -gt 1) { throw 'The installed GUI exposed an ambiguous first-run notice window.' }
            if ($matching.Count -eq 1) { $notice = $matching[0]; break }
            Start-Sleep -Milliseconds 200
        }
        if ($null -eq $notice) { throw 'The bounded first-run notice window did not appear.' }
        $confirmed = @([ShadowPlayerInstalledInventory.NativeWindow]::GetVisibleOwnedWindows([uint32]$process.Id) | Where-Object {
            $_.Handle -eq $notice.Handle -and $_.ProcessId -eq [uint32]$process.Id -and $_.Visible -and
            -not $_.Minimized -and $_.Width -gt 0 -and $_.Height -gt 0 -and $_.Title -ceq $ExpectedTitle
        })
        if ($confirmed.Count -ne 1 -or
            -not [ShadowPlayerInstalledInventory.NativeWindow]::IsResponsive($notice.Handle,[uint32]$process.Id,$ExpectedTitle,3000)) {
            throw 'The same first-run notice window could not be confirmed as responsive.'
        }
        if (-not [ShadowPlayerInstalledInventory.NativeWindow]::CloseWithWmClose($notice.Handle,[uint32]$process.Id,$ExpectedTitle,5000)) {
            throw 'The same first-run notice window did not accept WM_CLOSE.'
        }
        if (-not $process.WaitForExit(15000)) { throw 'The installed GUI did not exit after the notice was closed.' }
        if ([int]$process.ExitCode -ne 0) { throw 'The installed GUI returned a non-zero exit code after notice cancellation.' }
        $noticeAcceptancePath = Join-Path (Join-Path (Join-Path $ProfileRoot 'LocalAppData') 'ShadowPlayer') 'notice-acceptance.json'
        if (Test-Path -LiteralPath $noticeAcceptancePath) { throw 'The Cancel-close path unexpectedly persisted notice acceptance.' }
    }
    finally {
        if ($started -and -not $process.HasExited) {
            try { $process.Kill() } catch { }
            [void]$process.WaitForExit(5000)
        }
        $process.Dispose()
    }
}

function Get-ExpectedAndActualDirectories {
    param([Parameter(Mandatory = $true)][object[]]$Payload)
    $expected = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $expectedIgnoreCase = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($file in $Payload) {
        $relative = [string]$file.Path
        $separator = $relative.LastIndexOf('/')
        while ($separator -gt 0) {
            $directory = $relative.Substring(0,$separator)
            if (-not $expectedIgnoreCase.Add($directory)) {
                if (-not $expected.Contains($directory)) { throw 'The MSI payload has a case-insensitive directory collision.' }
            }
            [void]$expected.Add($directory)
            $relative = $directory
            $separator = $relative.LastIndexOf('/')
        }
    }
    return ,$expected
}

function Assert-InstalledPayloadMatchesMsi {
    param([Parameter(Mandatory = $true)][string]$InstallRoot,[Parameter(Mandatory = $true)][object[]]$Payload)
    $physicalFiles = @(Get-PhysicalPayloadFiles -PayloadRoot $InstallRoot)
    if ($physicalFiles.Count -ne $Payload.Count) { throw 'The installed file count differs from the selected MSI payload.' }
    $expectedByPath = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    foreach ($file in $Payload) { $expectedByPath.Add([string]$file.Path,$file) }
    foreach ($file in $physicalFiles) {
        $relative = [string]$file.RelativePath
        if (-not $expectedByPath.ContainsKey($relative)) { throw 'The installed tree contains an unlisted file.' }
        $expected = $expectedByPath[$relative]
        if ([long]$file.Size -ne [long]$expected.Size -or (Get-Sha256Hex -Path ([string]$file.FullPath)) -cne [string]$expected.Sha256) {
            throw 'An installed file differs from the exact MSI cabinet payload.'
        }
    }
    $expectedDirectories = Get-ExpectedAndActualDirectories -Payload $Payload
    $tree = @(Get-ScopedTree -RootPath $InstallRoot)
    $actualDirectories = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $actualIgnoreCase = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($entry in $tree) {
        if ([string]$entry.Kind -ne 'directory' -or [string]::IsNullOrEmpty([string]$entry.RelativePath)) { continue }
        $relative = [string]$entry.RelativePath
        if (-not $actualIgnoreCase.Add($relative) -or -not $actualDirectories.Add($relative)) {
            throw 'The installed directory tree contains a duplicate or case-insensitive collision.'
        }
    }
    if ($actualDirectories.Count -ne $expectedDirectories.Count) { throw 'The installed directory count differs from the selected MSI payload.' }
    foreach ($path in $expectedDirectories) { if (-not $actualDirectories.Contains($path)) { throw 'An MSI payload directory is missing after installation.' } }
}

function Get-InventoryTreeRecords {
    param(
        [Parameter(Mandatory = $true)][string]$InstallRoot,
        [Parameter(Mandatory = $true)][string]$ShortcutFolder,
        [Parameter(Mandatory = $true)][string]$ShortcutPath
    )
    $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    $records = [Collections.Generic.List[object]]::new()
    foreach ($tree in @(Get-ScopedTree -RootPath $InstallRoot)) {
        $kind = if ([string]$tree.Kind -eq 'directory') { 'directory' } else { 'file' }
        $records.Add((New-InventoryRecord -FullPath ([string]$tree.FullPath) -Kind $kind -Stage 'installed' -SeenPaths $seen))
    }
    foreach ($tree in @(Get-ScopedTree -RootPath $ShortcutFolder)) {
        $full = [string]$tree.FullPath
        if ([string]$tree.Kind -eq 'directory') {
            if (-not $full.Equals($ShortcutFolder,[StringComparison]::OrdinalIgnoreCase)) {
                throw 'The selected Start Menu tree contains an unsupported nested directory.'
            }
            $records.Add((New-InventoryRecord -FullPath $full -Kind 'directory' -Stage 'installed' -SeenPaths $seen))
        }
        elseif ($full.Equals($ShortcutPath,[StringComparison]::OrdinalIgnoreCase)) {
            $records.Add((New-InventoryRecord -FullPath $full -Kind 'shortcut' -Stage 'installed' -SeenPaths $seen))
        }
        else {
            throw 'The selected Start Menu tree contains an unsupported file.'
        }
    }
    return $records.ToArray()
}

function Compare-FirstRunInventorySnapshots {
    param(
        [Parameter(Mandatory = $true)][object[]]$BeforeSnapshot,
        [Parameter(Mandatory = $true)][object[]]$AfterSnapshot
    )
    if ($BeforeSnapshot.Count -lt 1 -or $AfterSnapshot.Count -lt $BeforeSnapshot.Count) {
        throw 'The scoped inventory snapshots are empty or the post-notice snapshot is incomplete.'
    }
    if ($AfterSnapshot.Count -gt 2048) {
        throw 'The scoped inventory exceeds the aggregator schema entry limit.'
    }
    $beforeByPath = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::OrdinalIgnoreCase)
    $afterByPath = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($record in $BeforeSnapshot) {
        $path = [string]$record.Path
        if ([string]::IsNullOrWhiteSpace($path) -or $beforeByPath.ContainsKey($path)) {
            throw 'The pre-notice inventory contains a duplicate or invalid path.'
        }
        $beforeByPath.Add($path,$record)
    }
    foreach ($record in $AfterSnapshot) {
        $path = [string]$record.Path
        if ([string]::IsNullOrWhiteSpace($path) -or $afterByPath.ContainsKey($path)) {
            throw 'The post-notice inventory contains a duplicate or invalid path.'
        }
        $afterByPath.Add($path,$record)
    }
    foreach ($path in $beforeByPath.Keys) {
        if (-not $afterByPath.ContainsKey($path)) {
            throw 'A pre-notice scoped inventory path disappeared before the post-notice snapshot.'
        }
        $before = $beforeByPath[$path]
        $after = $afterByPath[$path]
        if ([string]$before.Path -cne [string]$after.Path -or
            [string]$before.Kind -cne [string]$after.Kind -or
            [bool]$before.Hidden -ne [bool]$after.Hidden -or
            [bool]$before.System -ne [bool]$after.System -or
            [int]$before.SnapshotAttributes -ne [int]$after.SnapshotAttributes) {
            throw 'A pre-notice scoped inventory path changed its name, type, or attributes.'
        }
        if ([string]$before.Kind -ne 'directory' -and
            ([long]$before.SnapshotLength -ne [long]$after.SnapshotLength -or
             [string]$before.SnapshotSha256 -cne [string]$after.SnapshotSha256)) {
            throw 'A pre-notice scoped file changed its length or SHA-256 before the post-notice snapshot.'
        }
    }
    foreach ($record in $AfterSnapshot) {
        if ($beforeByPath.ContainsKey([string]$record.Path)) {
            $record.Stage = 'installed'
        }
        else {
            $record.Stage = 'firstRun'
        }
    }
    return $AfterSnapshot
}

$runnerRoot = Get-CanonicalPath $env:RUNNER_TEMP
Assert-NoReparseAncestors -Path $runnerRoot
$installerRoot = Get-RunnerChildPath -RunnerRoot $runnerRoot -Path $InstallerDirectory -Description 'InstallerDirectory'
$outputPath = Get-RunnerChildPath -RunnerRoot $runnerRoot -Path $OutFile -Description 'OutFile' -File
if ([IO.Path]::GetFileName($outputPath) -cne 'case.json') { throw 'OutFile must use the fixed case.json filename.' }
$outputDirectory = Get-CanonicalPath ([IO.Path]::GetDirectoryName($outputPath))
if ($installerRoot -ceq $outputDirectory) { throw 'InstallerDirectory and the case output directory must be separate.' }
if (-not (Test-Path -LiteralPath $installerRoot -PathType Container) -or
    -not (Test-Path -LiteralPath $outputDirectory -PathType Container)) { throw 'Both fresh RUNNER_TEMP child directories must already exist.' }
if (Test-Path -LiteralPath $outputPath) { throw 'The case output file already exists; overwriting is not allowed.' }
if (@(Get-ChildItem -LiteralPath $outputDirectory -Force).Count -ne 0) { throw 'The case output directory must be empty.' }

$msiHash = $MsiSha256.ToLowerInvariant()
$setupHash = $SetupSha256.ToLowerInvariant()
$expectedNames = [string[]]@([string]$release.MsiName,[string]$release.SetupName,'SHA256SUMS.txt')
$installerEntries = @(Get-ChildItem -LiteralPath $installerRoot -Force)
if ($installerEntries.Count -ne 3 -or @($installerEntries | Where-Object { $_.PSIsContainer }).Count -ne 0) {
    throw 'InstallerDirectory must contain exactly three ordinary files and no subdirectories.'
}
$physicalInstallerFiles = @(Get-PhysicalPayloadFiles -PayloadRoot $installerRoot)
if ($physicalInstallerFiles.Count -ne 3) { throw 'InstallerDirectory must contain only the MSI, Setup EXE, and SHA256SUMS.txt.' }
$actualNames = [string[]]@($physicalInstallerFiles | ForEach-Object { [IO.Path]::GetFileName([string]$_.FullPath) })
[Array]::Sort($actualNames,[StringComparer]::Ordinal)
[Array]::Sort($expectedNames,[StringComparer]::Ordinal)
if (($actualNames -join '|') -cne ($expectedNames -join '|')) { throw 'InstallerDirectory contains an unexpected package file set.' }
$msiPath = Join-Path $installerRoot ([string]$release.MsiName)
$setupPath = Join-Path $installerRoot ([string]$release.SetupName)
$sumsPath = Join-Path $installerRoot 'SHA256SUMS.txt'
if ((Get-Sha256Hex -Path $msiPath) -cne $msiHash -or (Get-Sha256Hex -Path $setupPath) -cne $setupHash) {
    throw 'The installer bytes differ from the supplied release hashes.'
}
$sumFile = Get-Item -LiteralPath $sumsPath
if ($sumFile.Length -lt 1 -or $sumFile.Length -gt 512) { throw 'SHA256SUMS.txt is outside the bounded size limit.' }
$sumBytes = [IO.File]::ReadAllBytes($sumsPath)
if ($sumBytes.Length -ge 3 -and $sumBytes[0] -eq 0xEF -and $sumBytes[1] -eq 0xBB -and $sumBytes[2] -eq 0xBF) {
    throw 'SHA256SUMS.txt must be non-empty UTF-8 without a byte-order mark.'
}
try { $sumText = [IO.File]::ReadAllText($sumsPath,[Text.UTF8Encoding]::new($false,$true)) }
catch { throw 'SHA256SUMS.txt is not valid UTF-8.' }
$lf = [string][char]10
$expectedSums = "$msiHash  $($release.MsiName)$lf$setupHash  $($release.SetupName)$lf"
if ($sumText -cne $expectedSums) { throw 'SHA256SUMS.txt does not match the two supplied release hashes and exact filenames.' }

$runId = [long]0
if (-not [long]::TryParse($env:GITHUB_RUN_ID,[Globalization.NumberStyles]::None,[Globalization.CultureInfo]::InvariantCulture,[ref]$runId) -or $runId -le 0) {
    throw 'The hosted workflow run identifier is invalid.'
}
$commit = [string]$env:GITHUB_SHA
if ($commit -cnotmatch '^[0-9a-f]{40}$') { throw 'The hosted workflow commit must be 40 lowercase hexadecimal characters.' }

$localAppDataRoot = Get-CanonicalPath $env:LOCALAPPDATA
$installRoot = Get-CanonicalPath (Join-Path (Join-Path $localAppDataRoot 'Programs') 'ShadowPlayer')
$guiPath = Join-Path $installRoot 'ShadowPlayer.exe'
$programsRoot = Get-CanonicalPath ([Environment]::GetFolderPath([Environment+SpecialFolder]::Programs))
if ([string]::IsNullOrWhiteSpace($programsRoot)) { throw 'The current-user Programs known folder is unavailable.' }
$shortcutFolder = Get-CanonicalPath (Join-Path $programsRoot ([string]$release.StartMenuFolder))
$shortcutPath = Get-CanonicalPath (Join-Path $shortcutFolder ([string]$release.ShortcutName))
$otherShortcutFolder = if ($Tag -ceq 'v1.0.0') { 'ShadowPlayer' } else { 'ShadowPlayer 1.0.0 Public Beta' }
$otherShortcutName = if ($Tag -ceq 'v1.0.0') { 'ShadowPlayer.lnk' } else { 'ShadowPlayer 1.0.0 Public Beta.lnk' }
$otherShortcutPath = Join-Path (Join-Path $programsRoot $otherShortcutFolder) $otherShortcutName
foreach ($path in @($installRoot,$shortcutFolder,$shortcutPath,$otherShortcutPath)) { Assert-NoReparseAncestors -Path $path }
Assert-ProductAbsent -ProductCode $script:productCodeV100
Assert-ProductAbsent -ProductCode $script:productCodeSnapshot
if (Test-Path -LiteralPath $installRoot) { throw 'The product install root already exists; refusing to modify an existing installation.' }
if (Test-Path -LiteralPath $shortcutFolder) { throw 'The selected Start Menu app folder already exists.' }
if (Test-Path -LiteralPath (Split-Path $otherShortcutPath -Parent)) { throw 'The other published product Start Menu folder already exists.' }

$workRoot = Get-CanonicalPath (Join-Path $runnerRoot ('ShadowPlayer-InstalledFiles-' + [Guid]::NewGuid().ToString('N')))
if (Test-Path -LiteralPath $workRoot) { throw 'The generated RUNNER_TEMP work directory is not fresh.' }
$installLogPath = Join-Path $workRoot 'install.log'
$uninstallLogPath = Join-Path $workRoot 'uninstall.log'
$embeddedMsiPath = Join-Path $workRoot 'embedded.msi'
$runnerWorkCreated = $false
$records = @()
$installAttempted = $false
$installationOwned = $false
$installerExitCode = $null
$uninstallExitCode = $null
$failure = $null
$cleanupFailure = $null
$msiexecPath = Join-Path ([Environment]::GetFolderPath([Environment+SpecialFolder]::System)) 'msiexec.exe'

try {
    [void](New-Item -ItemType Directory -Path $workRoot -ErrorAction Stop)
    $runnerWorkCreated = $true
    Assert-NoReparseAncestors -Path $workRoot
    $script:failureStage = 'paired-installer-integrity'
    Assert-NoReparseAncestors -Path $msiPath
    Assert-NoReparseAncestors -Path $setupPath
    Assert-NoReparseAncestors -Path $sumsPath
    Assert-SetupEmbeddedMsi -SetupPath $setupPath -MsiPath $msiPath -ExpectedMsiSha256 $msiHash -TemporaryPath $embeddedMsiPath
    $payloadMap = @(Get-ValidatedMsiPayloadMap -MsiPath $msiPath -WorkRoot $workRoot -Release $release)
    if ($payloadMap.Count -lt 1) { throw 'The selected MSI contains no app payload.' }
    if (-not (Test-Path -LiteralPath $msiexecPath -PathType Leaf)) { throw 'Windows Installer is unavailable.' }
    Assert-NoReparseAncestors -Path $msiexecPath

    $script:failureStage = 'fresh-install'
    $installAttempted = $true
    if ($Kind -ceq 'setup') {
        $installerExitCode = Invoke-BoundedProcess -Executable $setupPath -Arguments @('--ci-silent') `
            -WorkingDirectory $runnerRoot -TimeoutMilliseconds 180000
    }
    else {
        $installerExitCode = Invoke-BoundedProcess -Executable $msiexecPath `
            -Arguments @('/i',$msiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$installLogPath) `
            -WorkingDirectory $runnerRoot -TimeoutMilliseconds 180000
    }
    if ((Get-ProductState -ProductCode $release.ProductCode) -eq 5) {
        Assert-ProductRegistered -Release $release
        $installationOwned = $true
    }
    if ($installerExitCode -notin @(0,3010)) { throw 'The selected installer returned an unexpected result.' }
    if (-not $installationOwned) { throw 'The selected installer did not register the expected product.' }
    Assert-AllGuardedProductsAbsent -ExceptProductCode ([string]$release.ProductCode)
    if (-not (Test-Path -LiteralPath $installRoot -PathType Container)) { throw 'The expected per-user app directory is missing.' }
    Assert-NoReparseAncestors -Path $installRoot
    Assert-InstalledPayloadMatchesMsi -InstallRoot $installRoot -Payload $payloadMap
    if (-not (Test-Path -LiteralPath $shortcutFolder -PathType Container)) { throw 'The selected product Start Menu folder is missing.' }
    $shortcutTree = @(Get-ScopedTree -RootPath $shortcutFolder)
    if (@($shortcutTree | Where-Object {
        [string]$_.Kind -eq 'file' -and ([string]$_.FullPath).Equals($shortcutPath,[StringComparison]::OrdinalIgnoreCase)
    }).Count -ne 1) {
        throw 'The selected product Start Menu shortcut is missing or ambiguous.'
    }
    Get-VerifiedShortcutPath -ShortcutPath $shortcutPath -ExpectedTarget $guiPath `
        -ExpectedDescription ([string]$release.ProductName) -ExpectedWorkingDirectory $installRoot

    $script:failureStage = 'installed-file-inventory-before-first-run'
    $beforeRunRecords = @(Get-InventoryTreeRecords -InstallRoot $installRoot `
        -ShortcutFolder $shortcutFolder -ShortcutPath $shortcutPath)

    $script:failureStage = 'first-run-cancel-close'
    $isolatedProfile = Join-Path $workRoot 'isolated-profile'
    if (Test-Path -LiteralPath $isolatedProfile) { throw 'The isolated first-run profile is not fresh.' }
    [void][IO.Directory]::CreateDirectory($isolatedProfile)
    Assert-NoReparseAncestors -Path $isolatedProfile
    Test-InstalledFirstRunNotice -ExecutablePath $guiPath -WorkingDirectory $installRoot `
        -ProfileRoot $isolatedProfile -ExpectedTitle ([string]$release.NoticeTitle)

    $script:failureStage = 'installed-file-inventory'
    $afterRunRecords = @(Get-InventoryTreeRecords -InstallRoot $installRoot `
        -ShortcutFolder $shortcutFolder -ShortcutPath $shortcutPath)
    $records = @(Compare-FirstRunInventorySnapshots -BeforeSnapshot $beforeRunRecords `
        -AfterSnapshot $afterRunRecords)
}
catch {
    $failure = [string]$script:failureStage
}
finally {
    if ($installAttempted) {
        try {
            $state = Get-ProductState -ProductCode ([string]$release.ProductCode)
            if ($state -eq 5) {
                if (-not $installationOwned) {
                    Assert-ProductRegistered -Release $release
                    $installationOwned = $true
                }
                if (-not $installationOwned) { throw 'The installed product identity is not owned by this case.' }
                Assert-ProductRegistered -Release $release
                $script:failureStage = 'product-uninstall'
                $uninstallExitCode = Invoke-BoundedProcess -Executable $msiexecPath `
                    -Arguments @('/x',[string]$release.ProductCode,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$uninstallLogPath) `
                    -WorkingDirectory $runnerRoot -TimeoutMilliseconds 180000
                if ($uninstallExitCode -notin @(0,3010)) { throw 'The selected product uninstall returned an unexpected result.' }
            }
            elseif ($state -ne -1) { throw 'The selected product entered an unexpected installer state.' }
            Assert-ProductAbsent -ProductCode ([string]$release.ProductCode)
            Assert-AllGuardedProductsAbsent -ExceptProductCode ([string]$release.ProductCode)
            foreach ($record in $records) { $record | Add-Member -NotePropertyName AfterRemoval -NotePropertyValue (Get-AfterRemovalStatus -Record $record) }
        }
        catch {
            $cleanupFailure = 'product-removal'
        }
    }
    if ($runnerWorkCreated) {
        try {
            if (-not (Test-PathWithin -Parent $runnerRoot -Child $workRoot) -or
                (Get-CanonicalPath (Split-Path $workRoot -Parent)) -cne $runnerRoot) {
                throw 'The private work directory is outside its approved RUNNER_TEMP child.'
            }
            Assert-NoReparseAncestors -Path $workRoot
            if (Test-Path -LiteralPath $workRoot -PathType Container) { [IO.Directory]::Delete($workRoot,$true) }
        }
        catch {
            if ($null -eq $cleanupFailure) { $cleanupFailure = 'private-temporary-cleanup' }
        }
    }
}

if ($null -ne $failure -or $null -ne $cleanupFailure) {
    if ($null -ne $failure -and $null -ne $cleanupFailure) {
        throw "Installed-file inventory failed at $failure; cleanup failed at $cleanupFailure."
    }
    if ($null -ne $failure) { throw "Installed-file inventory failed at $failure." }
    throw "Installed-file inventory cleanup failed at $cleanupFailure."
}

$entries = [Collections.Generic.List[object]]::new()
foreach ($record in $records) {
    $afterRemoval = [string]$record.AfterRemoval
    if ($afterRemoval -cnotin @('removed','retained','changed','unknown')) { throw 'An after-removal status is invalid.' }
    $entries.Add([ordered]@{
        path = [string]$record.Path
        kind = [string]$record.Kind
        hidden = [bool]$record.Hidden
        system = [bool]$record.System
        stage = [string]$record.Stage
        afterRemoval = $afterRemoval
    })
}
$entryArray = [object[]]$entries.ToArray()
[Array]::Sort($entryArray,[Comparison[object]]{ param($left,$right) [StringComparer]::Ordinal.Compare([string]$left.path,[string]$right.path) })
$selectedHash = if ($Kind -ceq 'setup') { $setupHash } else { $msiHash }
$document = [ordered]@{
    schemaVersion = 1
    modifiedBy = 'OpenAI-Codex_SourceCode05'
    builds = @(
        [ordered]@{
            tag = [string]$release.Tag
            kind = [string]$Kind
            sha256 = [string]$selectedHash
            runId = [long]$runId
            commit = [string]$commit
            entries = $entryArray
        }
    )
}
$json = ConvertTo-Json -InputObject $document -Depth 8
$jsonBytes = [Text.UTF8Encoding]::new($false,$true).GetBytes($json + "`n")
$output = $null
try {
    $output = [IO.File]::Open($outputPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    $output.Write($jsonBytes,0,$jsonBytes.Length)
    $output.Flush($true)
}
finally { if ($null -ne $output) { $output.Dispose() } }
Assert-NoReparseAncestors -Path $outputPath
Write-Output 'SHADOWPLAYER_INSTALLED_FILES_INVENTORY_OK'
