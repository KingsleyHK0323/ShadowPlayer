#Requires -Version 7.2
# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode05
# OpenAI-Codex_SourceCode03: verify the native desktop and engine identities.
# OpenAI-Codex_SourceCode02: Verify fresh-only and upgrade packages independently.
# OpenAI-Codex_SourceCode02_VideoPackWindows
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$PackageDirectory,
    [Parameter(Mandatory = $true)][string]$ManifestPath,
    [Parameter()][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$ExpectedManifestSha256,
    [Parameter()][switch]$FreshOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
if ($PSBoundParameters.ContainsKey('FreshOnly') -and -not $FreshOnly) { throw 'FreshOnly must be explicitly enabled.' }
Import-Module ([IO.Path]::Combine($PSScriptRoot, 'WindowsCandidate.MsiTools.psm1')) -Force -ErrorAction Stop
Assert-GitHubHostedWindows

$msiFileName = 'ShadowPlayer_1.1.1_x64_en-US.msi'
$setupFileName = 'ShadowPlayer_1.1.1_x64-setup.exe'
$productName = 'ShadowPlayer'
$productVersion = '1.1.1'
$manufacturer = 'KingsleyHK0323'
$productCode = '{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}'
$upgradeCode = '{4A5315AC-1648-50E0-A775-EA9B27AE5C70}'
$previousProductCode = '{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}'
$previousSnapshotProductCode = '{88286D65-1B19-4DE5-9623-CD172180311A}'
$previous110ProductCode = '{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}'
$recoveryPins = @()
if (-not $FreshOnly) { $recoveryPins = @(Get-ShadowPlayerRecoveryMsiPins) }
$fatalErrorInstruction = 'Setup could not complete. If an upgrade cannot verify or find the previous ShadowPlayer source, cancel and use the verified ShadowPlayer Setup EXE containing the recovery sources. For other failures, review the Windows Installer message and local log.'
$shortcutComponentGuid = '{35F5F153-91D8-4053-9C0E-F2C7840B60D5}'
$footerMagic = 'SPSETUPMSI000001'
$footerSize = 56

function Get-LongName {
    param([Parameter(Mandatory = $true)][string]$MsiName)
    $separator = $MsiName.IndexOf('|')
    if ($separator -le 0 -or $separator -ne $MsiName.LastIndexOf('|') -or $separator -eq ($MsiName.Length - 1)) {
        throw 'MSI short|long filename mapping is malformed.'
    }
    $shortName = $MsiName.Substring(0, $separator)
    if ($shortName -cnotmatch '^[A-Z0-9~]{1,8}(?:\.[A-Z0-9]{1,3})?$') { throw 'MSI short filename is not a valid 8.3 alias.' }
    return $MsiName.Substring($separator + 1)
}

function Resolve-MsiPayloadDirectory {
    param([Parameter(Mandatory = $true)][string]$DirectoryId, [Parameter(Mandatory = $true)]$DirectoryMap)
    $segments = [Collections.Generic.List[string]]::new()
    $current = $DirectoryId
    $visited = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    while ($current -cne 'APPROOT') {
        if (-not $visited.Add($current) -or -not $DirectoryMap.ContainsKey($current)) { throw 'MSI payload directory tree is cyclic or incomplete.' }
        $row = $DirectoryMap[$current]
        if ($null -eq $row.Directory_Parent) { throw 'An MSI payload directory does not descend from APPROOT.' }
        $segments.Add((Get-LongName -MsiName ([string]$row.DefaultDir)))
        $current = [string]$row.Directory_Parent
    }
    $segments.Reverse()
    return ($segments -join '/')
}

function Get-MsiProperties {
    param([Parameter(Mandatory = $true)]$Database)
    $rows = @(Read-MsiRows -Database $Database -Table 'Property' -Columns @('Property','Value'))
    $result = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    foreach ($row in $rows) { $result.Add([string]$row.Property, [string]$row.Value) }
    return ,$result
}

# OpenAI-Codex_SourceCode01: Compare the exact authored control and event contracts.
function Assert-MsiDialogControls {
    param([object[]]$Rows, [string]$Dialog, [object[]]$Expected)
    $dialogControls = @($Rows | Where-Object { [string]$_.Dialog_ -ceq $Dialog })
    if ($dialogControls.Count -ne $Expected.Count) { throw "MSI $Dialog contains unexpected controls." }
    $columns = @('Type','X','Y','Width','Height','Attributes','Property','Text','Control_Next','Help')
    foreach ($expectedControl in $Expected) {
        $matchingControls = @($dialogControls | Where-Object { [string]$_.Control -ceq [string]$expectedControl[0] })
        if ($matchingControls.Count -ne 1) { throw "MSI $Dialog control identity is missing or duplicated." }
        $control = $matchingControls[0]
        for ($columnIndex = 0; $columnIndex -lt $columns.Count; $columnIndex++) {
            $column = $columns[$columnIndex]
            if ([string]$control.$column -cne [string]$expectedControl[$columnIndex + 1]) {
                throw "MSI $Dialog control $($expectedControl[0]) has an invalid $column."
            }
        }
    }
}

function Assert-MsiDialogEvents {
    param([object[]]$Rows, [string]$Dialog, [object[]]$Expected)
    $dialogEvents = @($Rows | Where-Object { [string]$_.Dialog_ -ceq $Dialog })
    if ($dialogEvents.Count -ne $Expected.Count) { throw "MSI $Dialog contains unexpected events." }
    foreach ($expectedEvent in $Expected) {
        $matchingEvents = @($dialogEvents | Where-Object {
            [string]$_.Control_ -ceq [string]$expectedEvent[0] -and [string]$_.Event -ceq [string]$expectedEvent[1] -and
            [string]$_.Argument -ceq [string]$expectedEvent[2] -and [string]$_.Condition -ceq [string]$expectedEvent[3] -and
            [string]$_.Ordering -ceq [string]$expectedEvent[4]
        })
        if ($matchingEvents.Count -ne 1) { throw "MSI $Dialog has a missing or invalid control event." }
    }
}

function Assert-SetupEmbeddedMsi {
    param([Parameter(Mandatory = $true)][string]$SetupPath, [Parameter(Mandatory = $true)][string]$MsiPath, [Parameter(Mandatory = $true)][string]$ExpectedMsiSha256, [Parameter(Mandatory = $true)][string]$TemporaryPath)
    $setup = [IO.File]::OpenRead($SetupPath)
    try {
        if ($setup.Length -le $footerSize) { throw 'Setup executable is too short to contain its embedded MSI footer.' }
        [void]$setup.Seek(-$footerSize, [IO.SeekOrigin]::End)
        $footer = [byte[]]::new($footerSize)
        $read = $setup.Read($footer, 0, $footer.Length)
        if ($read -ne $footer.Length) { throw 'Setup executable footer is truncated.' }
        [long]$embeddedLength = [BitConverter]::ToInt64($footer, 0)
        $footerHash = [Convert]::ToHexString($footer[8..39]).ToLowerInvariant()
        $magic = [Text.Encoding]::ASCII.GetString($footer[40..55])
        if ($magic -cne $footerMagic -or $embeddedLength -le 0 -or $embeddedLength -gt 1500000000) { throw 'Setup executable embedded-MSI footer is invalid.' }
        [long]$offset = $setup.Length - $footerSize - $embeddedLength
        if ($offset -le 0) { throw 'Setup executable embedded-MSI boundary is invalid.' }
        if ($footerHash -cne $ExpectedMsiSha256 -or $footerHash -cne (Get-Sha256Hex -Path $MsiPath)) { throw 'Setup executable footer does not match the standalone MSI SHA-256.' }
        if ((Get-Item -LiteralPath $MsiPath).Length -ne $embeddedLength) { throw 'Setup executable embedded MSI length differs from the standalone MSI.' }
        $setup.Position = $offset
        $output = [IO.File]::Open($TemporaryPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try {
            $remaining = $embeddedLength
            $buffer = [byte[]]::new(65536)
            while ($remaining -gt 0) {
                $wanted = [int][Math]::Min($buffer.Length, $remaining)
                $count = $setup.Read($buffer, 0, $wanted)
                if ($count -le 0) { throw 'Setup executable embedded MSI ended early.' }
                $output.Write($buffer, 0, $count)
                $remaining -= $count
            }
            $output.Flush($true)
        }
        finally { $output.Dispose() }
    }
    finally { $setup.Dispose() }
    if ((Get-Sha256Hex -Path $TemporaryPath) -cne $ExpectedMsiSha256) { throw 'Setup executable embedded bytes do not equal the standalone MSI.' }
}

# OpenAI-Codex_CheckRecoveryAZ: Inspect managed resources as PE data without loading code.
function Assert-ManagedRecoveryResources {
    param([Parameter(Mandatory = $true)][string]$Path, [object[]]$Pins = @())
    $stream = [IO.File]::OpenRead($Path)
    $pe = $null
    $data = $null
    $hasher = $null
    try {
        $pe = [System.Reflection.PortableExecutable.PEReader]::new($stream)
        if (-not $pe.HasMetadata -or $null -eq $pe.PEHeaders.CorHeader) {
            throw 'Recovery resource container must be a managed PE.'
        }
        $metadata = [System.Reflection.Metadata.PEReaderExtensions]::GetMetadataReader($pe)
        $expected = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($pin in $Pins) {
            if ([string]$pin.ResourceName -cnotmatch '^[A-Za-z0-9.]+$' -or
                [long]$pin.Length -le 0 -or [string]$pin.Sha256 -cnotmatch '^[0-9a-f]{64}$') {
                throw 'Invalid recovery resource pin.'
            }
            $expected.Add([string]$pin.ResourceName, $pin)
        }
        $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        $ranges = [Collections.Generic.List[object]]::new()
        $directory = $pe.PEHeaders.CorHeader.ResourcesDirectory
        [int]$baseOffset = 0
        if ($expected.Count -gt 0) {
            if ($directory.RelativeVirtualAddress -le 0 -or $directory.Size -lt 4 -or
                -not $pe.PEHeaders.TryGetDirectoryOffset($directory, [ref]$baseOffset)) {
                throw 'Managed resource directory is missing or unmapped.'
            }
            $sections = @($pe.PEHeaders.SectionHeaders | Where-Object {
                [long]$directory.RelativeVirtualAddress -ge [long]$_.VirtualAddress -and
                ([long]$directory.RelativeVirtualAddress - [long]$_.VirtualAddress) -lt [long]$_.SizeOfRawData
            })
            if ($sections.Count -ne 1) { throw 'Managed resource directory has an ambiguous section.' }
            $section = $sections[0]
            $sectionDelta = [long]$directory.RelativeVirtualAddress - [long]$section.VirtualAddress
            if ([long]$directory.Size -gt ([long]$section.SizeOfRawData - $sectionDelta) -or
                [long]$baseOffset -ne ([long]$section.PointerToRawData + $sectionDelta) -or
                $baseOffset -lt 0 -or [long]$directory.Size -gt ($stream.Length - [long]$baseOffset)) {
                throw 'Managed resource directory exceeds its file section.'
            }
            $data = [IO.File]::OpenRead($Path)
            $hasher = [Security.Cryptography.IncrementalHash]::CreateHash([Security.Cryptography.HashAlgorithmName]::SHA256)
        }
        foreach ($handle in $metadata.ManifestResources) {
            $resource = $metadata.GetManifestResource($handle)
            $name = $metadata.GetString($resource.Name)
            if (-not $resource.Implementation.IsNil -or -not $seen.Add($name) -or -not $expected.ContainsKey($name)) {
                throw 'Unexpected, linked, or duplicate managed resource.'
            }
            $pin = $expected[$name]
            [long]$offset = $resource.Offset
            if ($offset -lt 0 -or $offset -gt ([long]$directory.Size - 4)) {
                throw 'Managed resource length prefix is outside the directory.'
            }
            $data.Position = [long]$baseOffset + $offset
            $prefix = [byte[]]::new(4)
            $read = 0
            while ($read -lt 4) {
                $n = $data.Read($prefix, $read, 4 - $read)
                if ($n -le 0) { throw 'Managed resource length prefix is truncated.' }
                $read += $n
            }
            [long]$length = [BitConverter]::ToUInt32($prefix, 0)
            if ($length -ne [long]$pin.Length -or $length -gt ([long]$directory.Size - $offset - 4)) {
                throw 'Managed recovery resource length does not match its pin.'
            }
            [long]$end = $offset + 4 + $length
            foreach ($range in $ranges) {
                if ($offset -lt $range.End -and $end -gt $range.Start) {
                    throw 'Managed recovery resource ranges overlap.'
                }
            }
            $ranges.Add([pscustomobject]@{ Start = $offset; End = $end })
            $buffer = [byte[]]::new(65536)
            $remaining = $length
            while ($remaining -gt 0) {
                $count = $data.Read($buffer, 0, [int][Math]::Min([long]$buffer.Length, $remaining))
                if ($count -le 0) { throw 'Managed recovery resource is truncated.' }
                $hasher.AppendData($buffer, 0, $count)
                $remaining -= $count
            }
            $sha = [Convert]::ToHexString($hasher.GetHashAndReset()).ToLowerInvariant()
            if ($sha -cne [string]$pin.Sha256) { throw 'Managed recovery resource SHA-256 does not match its pin.' }
        }
        if ($seen.Count -ne $expected.Count) { throw 'Managed recovery resources are missing.' }
    }
    finally {
        if ($null -ne $hasher) { $hasher.Dispose() }
        if ($null -ne $data) { $data.Dispose() }
        if ($null -ne $pe) { $pe.Dispose() }
        $stream.Dispose()
    }
}

function Assert-CandidatePeIdentity {
    param([string]$Path, [string]$Description)
    $metadata = [Diagnostics.FileVersionInfo]::GetVersionInfo($Path)
    if ($metadata.ProductName -cne $productName -or $metadata.CompanyName -cne $manufacturer -or
        $metadata.FileDescription -cne $Description -or $metadata.FileVersion -cne "$productVersion.0" -or
        $metadata.ProductVersion -cne "$productVersion.0") {
        throw "Candidate PE identity is invalid for $Description."
    }
}

$packageRoot = Get-CanonicalPath $PackageDirectory
if (-not (Test-Path -LiteralPath $packageRoot -PathType Container)) { throw 'PackageDirectory does not exist.' }
Assert-NoReparseAncestors -Path $packageRoot
$manifestHash = if ([string]::IsNullOrWhiteSpace($ExpectedManifestSha256)) {
    (Get-Sha256Hex -Path ([IO.Path]::GetFullPath($ManifestPath)))
} else { $ExpectedManifestSha256 }
$manifest = Read-ShadowPlayerManifest -ManifestPath $ManifestPath -ExpectedSha256 $manifestHash
$expectedFiles = @($msiFileName,$setupFileName)
$actualEntries = @(Get-ChildItem -LiteralPath $packageRoot -Force)
if ($actualEntries.Count -ne 2) { throw 'PackageDirectory must contain exactly the MSI and Setup EXE before checksum publication.' }
foreach ($name in $expectedFiles) {
    $matches = @($actualEntries | Where-Object { $_.Name -ceq $name })
    if ($matches.Count -ne 1 -or $matches[0].PSIsContainer -or (($matches[0].Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
        throw "Package artifact is missing, a link, a directory, or has incorrect casing: $name"
    }
}
$msiPath = Join-Path $packageRoot $msiFileName
$setupPath = Join-Path $packageRoot $setupFileName
Assert-NoReparseAncestors -Path $msiPath
Assert-NoReparseAncestors -Path $setupPath
$msiSha = Get-Sha256Hex -Path $msiPath
$tempRoot = Get-CanonicalPath $env:RUNNER_TEMP
Assert-NoReparseAncestors -Path $tempRoot
$tempWork = Join-Path $tempRoot ('ShadowPlayerPackageVerify-' + [Guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $tempWork) { throw 'Generated package verification path already exists.' }
$tempCreated = $false
$installer = $null
$database = $null
$summary = $null
try {
    [void][IO.Directory]::CreateDirectory($tempWork)
    $tempCreated = $true
    $embeddedMsi = Join-Path $tempWork 'embedded.msi'
    Assert-SetupEmbeddedMsi -SetupPath $setupPath -MsiPath $msiPath -ExpectedMsiSha256 $msiSha -TemporaryPath $embeddedMsi
    Assert-CandidatePeIdentity -Path $setupPath -Description 'ShadowPlayer Setup'
    Assert-ManagedRecoveryResources -Path $setupPath

    $installer = New-WindowsInstallerCom
    $database = $installer.OpenDatabase($msiPath, 0)
    $properties = Get-MsiProperties -Database $database
    foreach ($pair in @(
        @('ProductCode',$productCode),@('ProductVersion',$productVersion),@('ProductName',$productName),@('Manufacturer',$manufacturer),@('UpgradeCode',$upgradeCode),@('ErrorDialog','ErrorDialog')
    )) {
        if (-not $properties.ContainsKey($pair[0]) -or $properties[$pair[0]] -cne $pair[1]) { throw "MSI property mismatch: $($pair[0])" }
    }
    # OpenAI-Codex_SourceCode01: An acknowledgement must never be authored as a default.
    if ($properties.ContainsKey('SPBACKUPACK') -or $properties.ContainsKey('UILevel')) {
        throw 'MSI must not prepopulate backup consent or the installer UI level.'
    }
    $expectedSecureProperties = if ($FreshOnly) { 'SPOLDER;SPNEWER' } else { 'SPPREVIOUS;SPPREVIOUS101;SPPREVIOUS110;SPOLDER;SPNEWER;SPBACKUPACK' }
    if (-not $properties.ContainsKey('SecureCustomProperties') -or
        $properties['SecureCustomProperties'] -cne $expectedSecureProperties) {
        throw 'MSI must secure exactly the expected related-product detection properties.'
    }
    if ($properties.ContainsKey('ALLUSERS') -or $properties.ContainsKey('MSIINSTALLPERUSER')) { throw 'MSI must be fixed per-user without machine-context switching properties.' }
    if ($properties.ContainsKey('ARPINSTALLLOCATION')) { throw 'MSI must not advertise an unresolved ARPINSTALLLOCATION property.' }
    $summary = $database.SummaryInformation(0)
    if ([int]$summary.Property(1) -ne 0 -or [string]$summary.Property(7) -cne 'x64;1033' -or [int]$summary.Property(14) -lt 500) {
        throw 'MSI summary must declare Unicode strings, x64, and Windows Installer 5.0 or later.'
    }
    $packageCode = [string]$summary.Property(9)
    Release-ComReference $summary
    $summary = $null
    if ($packageCode -cnotmatch '^\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$' -or
        $packageCode -ceq $productCode -or $packageCode -ceq $upgradeCode -or $productCode -ceq $upgradeCode) {
        throw 'MSI PackageCode must be a unique uppercase braced GUID distinct from ProductCode and UpgradeCode.'
    }

    $tables = @(Read-MsiRows -Database $database -Table '_Tables' -Columns @('Name') | ForEach-Object { [string]$_.Name })
    # Only the synchronous, read-only identity preflight is permitted. Open its stream as data.
    if (-not ($tables -ccontains 'CustomAction') -or -not ($tables -ccontains 'Binary')) { throw 'MSI preflight tables are missing.' }
    $customActions = @(Read-MsiRows -Database $database -Table 'CustomAction' -Columns @('Action','Type','Source','Target'))
    $binaryRows = @(Read-MsiRows -Database $database -Table 'Binary' -Columns @('Name'))
    # OpenAI-Codex_CheckRecoveryAZ: Only the full preflight receives the consent property.
    $expectedPreflightTarget = if ($FreshOnly) { '' } else { '--backup-ack=[SPBACKUPACK]' }
    if ($customActions.Count -ne 1 -or [string]$customActions[0].Action -cne 'ShadowPlayerPreflight' -or
        [int]$customActions[0].Type -ne 2 -or [string]$customActions[0].Source -cne 'ShadowPlayerPreflight' -or
        [string]$customActions[0].Target -cne $expectedPreflightTarget -or $binaryRows.Count -ne 1 -or
        [string]$binaryRows[0].Name -cne 'ShadowPlayerPreflight') { throw 'Unexpected MSI custom action or binary.' }
    $preflightFile = Join-Path $tempWork 'verified-preflight.exe'
    Export-MsiStream -Installer $installer -Database $database -Name 'Binary.ShadowPlayerPreflight' -Destination $preflightFile
    if (-not $properties.ContainsKey('ShadowPlayerPreflightSha256') -or
        [string]$properties['ShadowPlayerPreflightSha256'] -cnotmatch '^[0-9a-f]{64}$' -or
        (Get-Sha256Hex -Path $preflightFile) -cne [string]$properties['ShadowPlayerPreflightSha256']) {
        throw 'MSI preflight binary digest does not match its build identity.'
    }
    Assert-CandidatePeIdentity -Path $preflightFile -Description 'ShadowPlayer Setup'
    if (-not $FreshOnly -and $recoveryPins.Count -ne 3) { throw 'Exactly three recovery MSI pins are required.' }
    Assert-ManagedRecoveryResources -Path $preflightFile -Pins $recoveryPins
    $errorDialogRows = @(Read-MsiRows -Database $database -Table 'Dialog' -Columns @('Dialog','Width','Height','Attributes','Control_First','Control_Default','Control_Cancel') | Where-Object { [string]$_.Dialog -ceq 'ErrorDialog' })
    if ($errorDialogRows.Count -ne 1 -or [int]$errorDialogRows[0].Width -ne 450 -or [int]$errorDialogRows[0].Height -ne 150 -or
        [int]$errorDialogRows[0].Attributes -ne 65539 -or [string]$errorDialogRows[0].Control_First -cne 'ErrorText' -or
        [string]$errorDialogRows[0].Control_Default -cne 'ErrorOk' -or [string]$errorDialogRows[0].Control_Cancel -cne 'ErrorCancel') {
        throw 'MSI ErrorDialog must be a visible modal error-style dialog that starts with ErrorText.'
    }
    $controlRows = @(Read-MsiRows -Database $database -Table 'Control' -Columns @('Dialog_','Control','Type','Attributes','Text','Control_Next','X','Y','Width','Height','Property','Help'))
    $dialogRows = @(Read-MsiRows -Database $database -Table 'Dialog' -Columns @('Dialog','HCentering','VCentering','Width','Height','Attributes','Title','Control_First','Control_Default','Control_Cancel'))
    $welcome = @($controlRows | Where-Object { [string]$_.Dialog_ -ceq 'WelcomeDlg' -and [string]$_.Control -ceq 'WelcomeText' })
    $welcomeDialog = @($dialogRows | Where-Object { [string]$_.Dialog -ceq 'WelcomeDlg' })
    if ($welcome.Count -ne 1 -or [string]$welcome[0].Text -cne 'This installs ShadowPlayer Snapshot v1.1.1 for this Windows user. Back up any data you want to keep before continuing. An eligible previous version will be replaced. Choose Cancel to leave it unchanged.' -or
        $welcomeDialog.Count -ne 1 -or [string]$welcomeDialog[0].Control_First -cne 'CancelButton' -or
        [string]$welcomeDialog[0].Control_Default -cne 'CancelButton' -or [string]$welcomeDialog[0].Control_Cancel -cne 'CancelButton') {
        throw 'The backup warning and default cancellation must be present before installation.'
    }
    if ([int]$welcomeDialog[0].HCentering -ne 50 -or [int]$welcomeDialog[0].VCentering -ne 50 -or
        [int]$welcomeDialog[0].Width -ne 370 -or [int]$welcomeDialog[0].Height -ne 190 -or
        [int]$welcomeDialog[0].Attributes -ne 3 -or [string]$welcomeDialog[0].Title -cne 'ShadowPlayer Setup') {
        throw 'MSI WelcomeDlg must be the visible, enabled setup dialog.'
    }
    Assert-MsiDialogControls -Rows $controlRows -Dialog 'WelcomeDlg' -Expected @(
        @('WelcomeText','Text',20,20,330,100,3,'','This installs ShadowPlayer Snapshot v1.1.1 for this Windows user. Back up any data you want to keep before continuing. An eligible previous version will be replaced. Choose Cancel to leave it unchanged.','',''),
        @('InstallButton','PushButton',220,150,70,20,3,'','&Install','CancelButton',''),
        @('CancelButton','PushButton',300,150,55,20,3,'','Cancel','InstallButton','')
    )
    $backupDialogs = @($dialogRows | Where-Object { [string]$_.Dialog -ceq 'BackupConsentDlg' })
    $backupControls = @($controlRows | Where-Object { [string]$_.Dialog_ -ceq 'BackupConsentDlg' })
    if ($FreshOnly) {
        if ($backupDialogs.Count -ne 0 -or $backupControls.Count -ne 0) { throw 'Fresh-only MSI must not contain upgrade consent UI.' }
    } else {
        if ($backupDialogs.Count -ne 1) { throw 'MSI must contain exactly one upgrade consent dialog.' }
        $backupDialog = $backupDialogs[0]
        if ([int]$backupDialog.HCentering -ne 50 -or [int]$backupDialog.VCentering -ne 50 -or
            [int]$backupDialog.Width -ne 370 -or [int]$backupDialog.Height -ne 190 -or [int]$backupDialog.Attributes -ne 3 -or
            [string]$backupDialog.Title -cne 'ShadowPlayer Upgrade' -or [string]$backupDialog.Control_First -cne 'CancelButton' -or
            [string]$backupDialog.Control_Default -cne 'CancelButton' -or [string]$backupDialog.Control_Cancel -cne 'CancelButton') {
            throw 'MSI upgrade consent must default to cancellation.'
        }
        Assert-MsiDialogControls -Rows $controlRows -Dialog 'BackupConsentDlg' -Expected @(
            @('BackupText','Text',20,20,330,100,3,'','An eligible previous version will be replaced. Back up any ShadowPlayer data you want to keep first. Choose Cancel to leave the previous version unchanged.','',''),
            @('ContinueButton','PushButton',150,150,145,20,3,'','I backed up - &Continue','CancelButton',''),
            @('CancelButton','PushButton',300,150,55,20,3,'','Cancel','ContinueButton','')
        )
    }
    if (@($controlRows | Where-Object { [string]$_.Property -ceq 'SPBACKUPACK' }).Count -ne 0) {
        throw 'MSI controls must not bind or preset the backup acknowledgement.'
    }
    $errorControlRows = @($controlRows | Where-Object { [string]$_.Dialog_ -ceq 'ErrorDialog' })
    $expectedErrorControls = @('ErrorText','ErrorAbort','ErrorCancel','ErrorIgnore','ErrorNo','ErrorOk','ErrorRetry','ErrorYes')
    if ($errorControlRows.Count -ne $expectedErrorControls.Count) { throw 'MSI ErrorDialog must contain exactly ErrorText and its seven decision buttons.' }
    $errorControlNames = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($row in $errorControlRows) {
        $controlName = [string]$row.Control
        if (-not $errorControlNames.Add($controlName) -or -not ($expectedErrorControls -ccontains $controlName)) {
            throw 'MSI ErrorDialog contains a duplicate or unexpected control.'
        }
        $expectedType = if ($controlName -ceq 'ErrorText') { 'Text' } else { 'PushButton' }
        if ([string]$row.Type -cne $expectedType -or [int]$row.Attributes -ne 3 -or [string]$row.Control_Next -cne '') {
            throw 'MSI ErrorDialog controls must be visible, enabled, correctly typed, and have no Control_Next links.'
        }
    }
    foreach ($expectedControl in $expectedErrorControls) {
        if (-not $errorControlNames.Contains($expectedControl)) { throw "MSI ErrorDialog is missing control $expectedControl." }
    }
    $fatalErrorTextRows = @($controlRows | Where-Object { [string]$_.Dialog_ -ceq 'FatalErrorDlg' -and [string]$_.Control -ceq 'ErrorText' })
    if ($fatalErrorTextRows.Count -ne 1 -or [string]$fatalErrorTextRows[0].Text -cne $fatalErrorInstruction) {
        throw 'MSI FatalErrorDlg must direct a failed previous-source upgrade to cancel and use the verified recovery Setup EXE.'
    }
    if (-not ($tables -ccontains 'Upgrade')) { throw 'MSI Upgrade table is missing.' }
    $upgradeRows = @(Read-MsiRows -Database $database -Table 'Upgrade' -Columns @(
        'UpgradeCode','VersionMin','VersionMax','Language','Attributes','Remove','ActionProperty'
    ))
    if ($FreshOnly) {
        $expectedUpgradeRows = @(
            @('SPOLDER',$null,'1.1.1',$null,2,$null),
            @('SPNEWER','1.1.1',$null,$null,258,$null)
        )
    } else {
        $expectedUpgradeRows = @(
            @('SPPREVIOUS','1.0.0','1.0.0','1033',768,'ALL'),
            @('SPPREVIOUS101','1.0.1','1.0.1','1033',768,'ALL'),
            @('SPPREVIOUS110','1.1.0','1.1.0','1033',768,'ALL'),
            @('SPOLDER',$null,'1.1.1',$null,2,$null),
            @('SPNEWER','1.1.1',$null,$null,258,$null)
        )
    }
    if ($upgradeRows.Count -ne $expectedUpgradeRows.Count) {
        throw 'MSI Upgrade must contain exactly the expected removal and detect-only rows.'
    }
    foreach ($expectedUpgradeRow in $expectedUpgradeRows) {
        $matchingRows = @($upgradeRows | Where-Object { [string]$_.ActionProperty -ceq $expectedUpgradeRow[0] })
        if ($matchingRows.Count -ne 1) { throw "MSI Upgrade action property is missing or repeated: $($expectedUpgradeRow[0])." }
        $upgradeRow = $matchingRows[0]
        if ([string]$upgradeRow.UpgradeCode -cne $upgradeCode -or
            $upgradeRow.VersionMin -cne $expectedUpgradeRow[1] -or $upgradeRow.VersionMax -cne $expectedUpgradeRow[2] -or
            $upgradeRow.Language -cne $expectedUpgradeRow[3] -or [int]$upgradeRow.Attributes -ne $expectedUpgradeRow[4] -or
            $upgradeRow.Remove -cne $expectedUpgradeRow[5]) {
            throw "MSI Upgrade contract differs for $($expectedUpgradeRow[0])."
        }
    }
    if (-not ($tables -ccontains 'Signature')) { throw 'MSI Signature table is missing.' }
    $signatureRows = @(Read-MsiRows -Database $database -Table 'Signature' -Columns @('Signature','FileName','MinVersion','MaxVersion','MinSize','MaxSize','MinDate','MaxDate','Languages'))
    if ($signatureRows.Count -ne 0) { throw 'MSI Signature table must be empty for the raw Windows build registry search.' }
    $directoryRows = @(Read-MsiRows -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir'))
    $directoryMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    foreach ($row in $directoryRows) { $directoryMap.Add([string]$row.Directory, $row) }
    foreach ($requiredDirectory in @('TARGETDIR','LocalAppDataFolder','ProgramMenuFolder','USERPROGRAMS','APPROOT','STARTMENUDIR')) {
        if (-not $directoryMap.ContainsKey($requiredDirectory)) { throw "Required MSI directory is missing: $requiredDirectory" }
    }
    if ($directoryMap['APPROOT'].Directory_Parent -cne 'USERPROGRAMS' -or $directoryMap['USERPROGRAMS'].Directory_Parent -cne 'LocalAppDataFolder' -or $directoryMap['STARTMENUDIR'].Directory_Parent -cne 'ProgramMenuFolder' -or
        $directoryMap['APPROOT'].DefaultDir -cne 'SHADOW~1|ShadowPlayer' -or $directoryMap['USERPROGRAMS'].DefaultDir -cne 'PROGRA~1|Programs' -or
        $directoryMap['STARTMENUDIR'].DefaultDir -cne 'SHAD1~1|ShadowPlayer') {
        throw 'MSI per-user install and Start Menu directory chains are invalid.'
    }

    $componentRows = @(Read-MsiRows -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','Condition','KeyPath'))
    $componentMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    foreach ($row in $componentRows) { $componentMap.Add([string]$row.Component, $row) }
    $fileRows = @(Read-MsiRows -Database $database -Table 'File' -Columns @('File','Component_','FileName','FileSize','Attributes','Sequence'))
    $manifestFiles = @($manifest.Data.files)
    # OpenAI-Codex_VideoPackWindows: require the pinned tool files in both package modes.
    Assert-VideoToolsPayloadRecords -Entries $manifestFiles
    if ($fileRows.Count -ne $manifestFiles.Count) { throw 'MSI File table count differs from the external payload manifest.' }
    if ($componentRows.Count -ne ($fileRows.Count + 1)) { throw 'MSI must contain one component per payload file and one Start Menu component.' }
    foreach ($component in $componentRows) {
        $componentId = [string]$component.Component
        [Guid]$componentGuid = [Guid]::Empty
        if ($componentId -cnotmatch '^C_[0-9A-F]{32}$' -or [string]$component.Condition -cne '' -or
            [string]$component.ComponentId -cnotmatch '^\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$' -or
            -not [Guid]::TryParse([string]$component.ComponentId, [ref]$componentGuid)) {
            throw 'MSI Component identifiers, GUIDs, or conditions are invalid.'
        }
    }
    $features = @(Read-MsiRows -Database $database -Table 'Feature' -Columns @('Feature','Feature_Parent','Level','Directory_','Attributes'))
    if ($features.Count -ne 1 -or [string]$features[0].Feature -cne 'MainFeature' -or [string]$features[0].Directory_ -cne 'APPROOT' -or [int]$features[0].Level -ne 1) {
        throw 'MSI must expose one enabled MainFeature rooted at APPROOT.'
    }
    $featureComponents = @(Read-MsiRows -Database $database -Table 'FeatureComponents' -Columns @('Feature_','Component_'))
    if ($featureComponents.Count -ne $componentRows.Count) { throw 'Every MSI component must be included in MainFeature.' }
    $featureComponentKeys = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($row in $featureComponents) {
        if ([string]$row.Feature_ -cne 'MainFeature' -or -not $componentMap.ContainsKey([string]$row.Component_) -or -not $featureComponentKeys.Add([string]$row.Component_)) {
            throw 'MSI FeatureComponents contains an unexpected, duplicate, or uninstalled component.'
        }
    }
    if ($featureComponentKeys.Count -ne $componentMap.Count) { throw 'An MSI component is not reachable from MainFeature.' }
    $expectedByPath = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    foreach ($entry in $manifestFiles) { $expectedByPath.Add([string]$entry.path, $entry) }
    $seenPayloadPaths = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $fileKeys = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    $fileSequences = [Collections.Generic.HashSet[int]]::new()
    foreach ($file in $fileRows) {
        if (-not $fileKeys.Add([string]$file.File) -or -not $componentMap.ContainsKey([string]$file.Component_)) { throw 'MSI File/Component mapping is duplicate or incomplete.' }
        $component = $componentMap[[string]$file.Component_]
        if ([string]$component.KeyPath -ceq [string]$file.File -or (([int]$component.Attributes -band 256) -eq 0) -or
            (([int]$component.Attributes -band 4) -eq 0) -or (([int]$component.Attributes -band 512) -ne 0) -or
            (([int]$file.Attributes -band 512) -eq 0) -or -not $fileSequences.Add([int]$file.Sequence)) {
            throw "MSI file component must use its HKCU registry key path, x64 flags, and a vital file sequence: $($file.File)"
        }
        $relativeDirectory = Resolve-MsiPayloadDirectory -DirectoryId ([string]$component.Directory_) -DirectoryMap $directoryMap
        $longName = Get-LongName -MsiName ([string]$file.FileName)
        $relativePath = if ($relativeDirectory.Length -eq 0) { $longName } else { $relativeDirectory + '/' + $longName }
        if (-not $expectedByPath.ContainsKey($relativePath)) { throw "MSI File table contains an unexpected payload path: $relativePath" }
        $expected = $expectedByPath[$relativePath]
        if ([long]$file.FileSize -ne [long]$expected.size) { throw "MSI File table size differs from manifest: $relativePath" }
        if ([int]$file.Sequence -lt 1 -or [int]$file.Sequence -gt $fileRows.Count -or -not $seenPayloadPaths.Add($relativePath)) { throw "MSI payload path or sequence is invalid: $relativePath" }
    }
    if ($seenPayloadPaths.Count -ne $expectedByPath.Count -or $fileSequences.Count -ne $fileRows.Count) { throw 'MSI File table is missing payload files or has duplicate sequences.' }

    $media = @(Read-MsiRows -Database $database -Table 'Media' -Columns @('DiskId','LastSequence','Cabinet'))
    if ($media.Count -ne 1 -or [int]$media[0].LastSequence -ne $fileRows.Count -or [string]$media[0].Cabinet -cne ('#ShadowPlayerPayload.cab')) {
        throw 'MSI Media table does not describe the single embedded payload cabinet.'
    }
    $shortcuts = @(Read-MsiRows -Database $database -Table 'Shortcut' -Columns @('Shortcut','Directory_','Name','Component_','Target','Arguments','Description','WkDir'))
    if ($shortcuts.Count -ne 1 -or [string]$shortcuts[0].Target -cne '[APPROOT]ShadowPlayer.exe' -or [string]$shortcuts[0].Directory_ -cne 'STARTMENUDIR' -or
        [string]$shortcuts[0].Name -cne 'SHAD1~1.LNK|ShadowPlayer.lnk' -or
        (Get-LongName -MsiName ([string]$shortcuts[0].Name)) -cne 'ShadowPlayer.lnk' -or
        [string]$shortcuts[0].Arguments -cne '' -or [string]$shortcuts[0].Description -cne $productName -or [string]$shortcuts[0].WkDir -cne 'APPROOT') {
        throw 'MSI beta Start Menu shortcut does not target the GUI executable with the expected name and working directory.'
    }
    $registryRows = @(Read-MsiRows -Database $database -Table 'Registry' -Columns @('Registry','Root','Key','Name','Value','Component_'))
    if ($registryRows.Count -ne $componentRows.Count) { throw 'Every user-profile component must have one HKCU registry key path.' }
    $registryMap = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    $registryValueNames = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
    foreach ($row in $registryRows) {
        $registryMap.Add([string]$row.Registry,$row)
        if (-not $registryValueNames.Add([string]$row.Name)) { throw 'MSI component registry key-path values collide.' }
    }
    foreach ($component in $componentRows) {
        $registryId = [string]$component.KeyPath
        if (-not $registryMap.ContainsKey($registryId)) { throw 'An MSI profile component key path does not reference the Registry table.' }
        $registry = $registryMap[$registryId]
        $isShortcutComponent = [string]$component.Component -ceq [string]$shortcuts[0].Component_
        $expectedRegistryKey = if ($isShortcutComponent) {
            'Software\KingsleyHK0323\ShadowPlayer\1.0.1\Components'
        } else {
            'Software\KingsleyHK0323\ShadowPlayer\1.0.0\Components'
        }
        $expectedRegistryName = if ($isShortcutComponent) { 'StartMenuShortcut101' } else { $registryId }
        if ([int]$registry.Root -ne 1 -or [string]$registry.Component_ -cne [string]$component.Component -or
            [string]$registry.Key -cne $expectedRegistryKey -or [string]$registry.Name -cne $expectedRegistryName -or
            [string]$registry.Value -cne '1') {
            throw 'MSI profile components must use owned HKCU registry key paths.'
        }
    }
    $shortcutComponent = [string]$shortcuts[0].Component_
    if (-not $componentMap.ContainsKey($shortcutComponent) -or [string]$componentMap[$shortcutComponent].Directory_ -cne 'STARTMENUDIR' -or
        [string]$componentMap[$shortcutComponent].ComponentId -cne $shortcutComponentGuid -or
        [string]$componentMap[$shortcutComponent].KeyPath -cne 'StartMenuShortcut101' -or
        -not $registryMap.ContainsKey('StartMenuShortcut101') -or
        [string]$registryMap['StartMenuShortcut101'].Name -cne 'StartMenuShortcut101') {
        throw 'MSI Start Menu shortcut component or registry key path is invalid.'
    }
    $createFolders = @(Read-MsiRows -Database $database -Table 'CreateFolder' -Columns @('Directory_','Component_'))
    if ($createFolders.Count -ne 1 -or [string]$createFolders[0].Directory_ -cne 'STARTMENUDIR' -or [string]$createFolders[0].Component_ -cne $shortcutComponent) {
        throw 'MSI must create the beta-specific per-user Start Menu folder.'
    }
    $appSearchRows = @(Read-MsiRows -Database $database -Table 'AppSearch' -Columns @('Property','Signature_'))
    $registrySearchRows = @(Read-MsiRows -Database $database -Table 'RegLocator' -Columns @('Signature_','Root','Key','Name','Type'))
    if ($appSearchRows.Count -ne 1 -or [string]$appSearchRows[0].Property -cne 'SPWINDOWSBUILD' -or [string]$appSearchRows[0].Signature_ -cne 'WindowsBuildSignature' -or
        $registrySearchRows.Count -ne 1 -or [string]$registrySearchRows[0].Signature_ -cne 'WindowsBuildSignature' -or [int]$registrySearchRows[0].Root -ne 2 -or
        [string]$registrySearchRows[0].Key -cne 'SOFTWARE\Microsoft\Windows NT\CurrentVersion' -or [string]$registrySearchRows[0].Name -cne 'CurrentBuildNumber' -or [int]$registrySearchRows[0].Type -ne 18) {
        throw 'MSI must read the Windows build from the 64-bit CurrentVersion registry view.'
    }
    $launchConditions = @(Read-MsiRows -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description'))
    if ($FreshOnly) {
        $expectedLaunchConditions = @(
            'VersionNT64 AND (Installed OR SPWINDOWSBUILD >= 10240)',
            'Installed OR (NOT SPOLDER AND NOT SPNEWER)',
            'Installed OR (NOT DISABLEROLLBACK AND NOT RollbackDisabled)'
        )
    } else {
        $expectedLaunchConditions = @(
            'VersionNT64 AND (Installed OR SPWINDOWSBUILD >= 10240)',
            ('(NOT SPPREVIOUS OR SPPREVIOUS="{0}")' -f $previousProductCode),
            ('(NOT SPPREVIOUS101 OR SPPREVIOUS101="{0}")' -f $previousSnapshotProductCode),
            ('(NOT SPPREVIOUS110 OR SPPREVIOUS110="{0}")' -f $previous110ProductCode),
            'NOT (SPPREVIOUS AND SPPREVIOUS101) AND NOT (SPPREVIOUS AND SPPREVIOUS110) AND NOT (SPPREVIOUS101 AND SPPREVIOUS110)',
            '(NOT SPOLDER AND NOT SPPREVIOUS AND NOT SPPREVIOUS101 AND NOT SPPREVIOUS110) OR (SPPREVIOUS AND SPOLDER=SPPREVIOUS) OR (SPPREVIOUS101 AND SPOLDER=SPPREVIOUS101) OR (SPPREVIOUS110 AND SPOLDER=SPPREVIOUS110)',
            'Installed OR NOT SPNEWER',
            'Installed OR NOT SPOLDER OR ((UILevel=5 OR UILevel=2) AND SPBACKUPACK="1")',
            'Installed OR (NOT DISABLEROLLBACK AND NOT RollbackDisabled)'
        )
    }
    if (-not $FreshOnly) {
        $backupConditions = @($launchConditions | Where-Object { [string]$_.Condition -ceq 'Installed OR NOT SPOLDER OR ((UILevel=5 OR UILevel=2) AND SPBACKUPACK="1")' })
        if ($backupConditions.Count -ne 1 -or [string]$backupConditions[0].Description -cne 'Back up your ShadowPlayer data before upgrading. Run interactive Setup to confirm, or explicitly acknowledge the backup for an unattended upgrade.') {
            throw 'MSI must explain the explicit backup requirement when the launch condition fails.'
        }
    }
    $launchConditionSet = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
    foreach ($row in $launchConditions) {
        if (-not $launchConditionSet.Add([string]$row.Condition)) { throw 'MSI launch conditions contain a duplicate row.' }
    }
    if ($launchConditions.Count -ne $expectedLaunchConditions.Count -or -not $launchConditionSet.SetEquals([string[]]$expectedLaunchConditions)) {
        throw 'MSI launch conditions must match the selected package mode exactly.'
    }
    $executeRows = @(Read-MsiRows -Database $database -Table 'InstallExecuteSequence' -Columns @('Action','Condition','Sequence'))
    $executeMap = [Collections.Generic.Dictionary[string,int]]::new([StringComparer]::Ordinal)
    $executeSequences = [Collections.Generic.HashSet[int]]::new()
    foreach ($row in $executeRows) {
        $executeMap.Add([string]$row.Action,[int]$row.Sequence)
        if (-not $executeSequences.Add([int]$row.Sequence)) { throw 'MSI execute sequence contains duplicate sequence numbers.' }
    }
    if ($FreshOnly) {
    $orderedActions = @('AppSearch','FindRelatedProducts','LaunchConditions','ShadowPlayerPreflight','InstallValidate','InstallInitialize','ProcessComponents','RemoveRegistryValues','RemoveShortcuts','RemoveFiles','RemoveFolders','CreateFolders','InstallFiles','CreateShortcuts','WriteRegistryValues','RegisterProduct','InstallFinalize')
    } else {
        $orderedActions = @('AppSearch','FindRelatedProducts','LaunchConditions','ShadowPlayerPreflight','InstallValidate','InstallInitialize','RemoveExistingProducts','ProcessComponents','RemoveRegistryValues','RemoveShortcuts','RemoveFiles','RemoveFolders','CreateFolders','InstallFiles','CreateShortcuts','WriteRegistryValues','RegisterProduct','InstallFinalize')
    }
    foreach ($required in $orderedActions) { if (-not $executeMap.ContainsKey($required)) { throw "MSI execute sequence is missing $required." } }
    for ($index = 1; $index -lt $orderedActions.Count; $index++) {
        if ($executeMap[$orderedActions[$index]] -le $executeMap[$orderedActions[$index - 1]]) { throw 'MSI execute sequence action order is invalid.' }
    }
    if ($FreshOnly) {
        if ($executeMap.ContainsKey('RemoveExistingProducts') -or
            $executeMap['AppSearch'] -ne 50 -or $executeMap['FindRelatedProducts'] -ne 60 -or
            $executeMap['LaunchConditions'] -ne 100 -or $executeMap['InstallInitialize'] -ne 1500 -or
            $executeMap['ProcessComponents'] -ne 1600) {
            throw 'Fresh-only MSI must check related products before launch conditions and must not remove existing products.'
        }
    } else {
        $removePreviousRows = @($executeRows | Where-Object { [string]$_.Action -ceq 'RemoveExistingProducts' })
        $expectedRemoveCondition = 'NOT Installed AND NOT SPNEWER AND ((SPPREVIOUS AND SPOLDER=SPPREVIOUS) OR (SPPREVIOUS101 AND SPOLDER=SPPREVIOUS101) OR (SPPREVIOUS110 AND SPOLDER=SPPREVIOUS110))'
        if ($executeMap['AppSearch'] -ne 50 -or $executeMap['LaunchConditions'] -ne 100 -or
            $executeMap['FindRelatedProducts'] -ne 60 -or
            $executeMap['InstallInitialize'] -ne 1500 -or $executeMap['ProcessComponents'] -ne 1600 -or
            $executeMap['RemoveExistingProducts'] -ne 1550 -or
            $removePreviousRows.Count -ne 1 -or [string]$removePreviousRows[0].Condition -cne $expectedRemoveCondition) {
            throw 'MSI execute sequence must find related products before launch conditions and remove only the one known previous product during a fresh install.'
        }
    }
    # LaunchConditions must run unconditionally before any installation transaction.
    foreach ($action in @('AppSearch','FindRelatedProducts','LaunchConditions','InstallValidate','InstallInitialize','ProcessComponents')) {
        $actionRows = @($executeRows | Where-Object { [string]$_.Action -ceq $action })
        if ($actionRows.Count -ne 1 -or [string]$actionRows[0].Condition -cne '') {
            throw "MSI execute action $action must be unconditional."
        }
    }
    $preflightRows = @($executeRows | Where-Object { [string]$_.Action -ceq 'ShadowPlayerPreflight' })
    if ($preflightRows.Count -ne 1 -or [string]$preflightRows[0].Condition -cne 'NOT Installed' -or
        $executeMap['ShadowPlayerPreflight'] -ne 110) { throw 'MSI preflight must run once before the installation transaction.' }
    $uiRows = @(Read-MsiRows -Database $database -Table 'InstallUISequence' -Columns @('Action','Condition','Sequence'))
    $uiMap = [Collections.Generic.Dictionary[string,int]]::new([StringComparer]::Ordinal)
    $uiSequences = [Collections.Generic.HashSet[int]]::new()
    foreach ($row in $uiRows) {
        $uiMap.Add([string]$row.Action,[int]$row.Sequence)
        if (-not $uiSequences.Add([int]$row.Sequence)) { throw 'MSI UI sequence contains duplicate sequence numbers.' }
    }
    if ($uiMap.ContainsKey('ShadowPlayerPreflight')) { throw 'MSI preflight must run only in the execute sequence.' }
    if ($FreshOnly -and $uiMap.ContainsKey('RemoveExistingProducts')) {
        throw 'Fresh-only MSI UI must not remove existing products.'
    }
    if (-not ($uiRows | Where-Object { $_.Action -ceq 'WelcomeDlg' -and $_.Condition -ceq 'NOT Installed' }) -or
        -not ($uiRows | Where-Object { $_.Action -ceq 'MaintenanceDlg' -and $_.Condition -ceq 'Installed' }) -or
        -not $uiMap.ContainsKey('AppSearch') -or -not $uiMap.ContainsKey('LaunchConditions') -or $uiMap['AppSearch'] -ge $uiMap['LaunchConditions'] -or
        -not $uiMap.ContainsKey('ProgressDlg') -or -not $uiMap.ContainsKey('ExecuteAction') -or $uiMap['ProgressDlg'] -ge $uiMap['ExecuteAction']) {
        throw 'MSI interactive, maintenance, and progress UI sequences are incomplete or out of order.'
    }
    if (-not $uiMap.ContainsKey('FindRelatedProducts') -or $uiMap['AppSearch'] -ne 50 -or
        $uiMap['LaunchConditions'] -ne 100 -or $uiMap['FindRelatedProducts'] -ne 60) {
        throw 'MSI UI sequence must find related products after AppSearch 50 and before LaunchConditions 100.'
    }
    foreach ($action in @('AppSearch','FindRelatedProducts','LaunchConditions')) {
        $actionRows = @($uiRows | Where-Object { [string]$_.Action -ceq $action })
        if ($actionRows.Count -ne 1 -or [string]$actionRows[0].Condition -cne '') {
            throw "MSI UI action $action must be unconditional."
        }
    }
    if ($uiMap['WelcomeDlg'] -ne 1230 -or $uiMap['MaintenanceDlg'] -ne 1231 -or
        $uiMap['ProgressDlg'] -ne 1280 -or $uiMap['ExecuteAction'] -ne 1300 -or
        -not ($uiRows | Where-Object { $_.Action -ceq 'ProgressDlg' -and $_.Condition -ceq 'NOT Installed OR REINSTALL OR REMOVE~="ALL"' }) -or
        -not ($uiRows | Where-Object { $_.Action -ceq 'ExecuteAction' -and $_.Condition -ceq 'NOT Installed OR REINSTALL OR REMOVE~="ALL"' })) {
        throw 'MSI welcome, maintenance, progress or execution UI order is invalid.'
    }
    if ($executeMap.ContainsKey('BackupConsentDlg')) { throw 'MSI backup consent must be a UI-only action.' }
    if ($FreshOnly) {
        if ($uiMap.ContainsKey('BackupConsentDlg')) { throw 'Fresh-only MSI must not request upgrade consent.' }
    } else {
        $backupUiRows = @($uiRows | Where-Object { [string]$_.Action -ceq 'BackupConsentDlg' })
        if ($backupUiRows.Count -ne 1 -or [string]$backupUiRows[0].Condition -cne 'UILevel=5 AND NOT Installed AND SPOLDER' -or
            $uiMap['BackupConsentDlg'] -ne 80 -or $uiMap['BackupConsentDlg'] -le $uiMap['FindRelatedProducts'] -or
            $uiMap['BackupConsentDlg'] -ge $uiMap['LaunchConditions']) {
            throw 'Full MSI must ask for backup consent after detection and before LaunchConditions.'
        }
    }
    $fatalDialogSequence = @($uiRows | Where-Object { [string]$_.Action -ceq 'FatalErrorDlg' })
    if ($fatalDialogSequence.Count -ne 1 -or [int]$fatalDialogSequence[0].Sequence -ne -3) {
        throw 'MSI FatalErrorDlg must remain in its existing fatal-error UI sequence position.'
    }
    $controlEvents = @(Read-MsiRows -Database $database -Table 'ControlEvent' -Columns @('Dialog_','Control_','Event','Argument','Condition','Ordering'))
    # Only the explicit Continue button may set SPBACKUPACK; Cancel must exit without setting it.
    Assert-MsiDialogEvents -Rows $controlEvents -Dialog 'WelcomeDlg' -Expected @(
        @('InstallButton','EndDialog','Return','1',1),
        @('CancelButton','EndDialog','Exit','1',1)
    )
    $acknowledgementEvents = @($controlEvents | Where-Object { [string]$_.Event -ceq '[SPBACKUPACK]' })
    if ($FreshOnly) {
        if ($acknowledgementEvents.Count -ne 0 -or @($controlEvents | Where-Object { [string]$_.Dialog_ -ceq 'BackupConsentDlg' }).Count -ne 0) {
            throw 'Fresh-only MSI must not set upgrade consent.'
        }
    } else {
        if ($acknowledgementEvents.Count -ne 1 -or [string]$acknowledgementEvents[0].Dialog_ -cne 'BackupConsentDlg' -or
            [string]$acknowledgementEvents[0].Control_ -cne 'ContinueButton') {
            throw 'Only the explicit upgrade confirmation may set SPBACKUPACK.'
        }
        Assert-MsiDialogEvents -Rows $controlEvents -Dialog 'BackupConsentDlg' -Expected @(
            @('ContinueButton','[SPBACKUPACK]','1','1',1),
            @('ContinueButton','EndDialog','Return','1',2),
            @('CancelButton','EndDialog','Exit','1',1)
        )
    }
    $errorDialogEvents = @($controlEvents | Where-Object { [string]$_.Dialog_ -ceq 'ErrorDialog' })
    $expectedErrorButtons = @('ErrorAbort','ErrorCancel','ErrorIgnore','ErrorNo','ErrorOk','ErrorRetry','ErrorYes')
    if ($errorDialogEvents.Count -ne $expectedErrorButtons.Count) { throw 'MSI ErrorDialog must contain exactly seven button EndDialog events.' }
    foreach ($button in $expectedErrorButtons) {
        $matchingEvents = @($errorDialogEvents | Where-Object {
            [string]$_.Control_ -ceq $button -and [string]$_.Event -ceq 'EndDialog' -and
            [string]$_.Argument -ceq $button -and [string]$_.Condition -ceq '1'
        })
        if ($matchingEvents.Count -ne 1 -or [int]$matchingEvents[0].Ordering -ne 1) {
            throw "MSI ErrorDialog button $button must end the dialog with its matching result."
        }
    }
    foreach ($requiredEvent in @(
        @('MaintenanceDlg','RepairButton','[REINSTALL]','ALL','1'),
        @('MaintenanceDlg','RepairButton','[REINSTALLMODE]','amus','1'),
        @('MaintenanceDlg','RemoveButton','[REMOVE]','ALL','1'),
        @('MaintenanceDlg','RepairButton','EndDialog','Return','1'),
        @('MaintenanceDlg','RemoveButton','EndDialog','Return','1'),
        @('ProgressDlg','CancelButton','EndDialog','Exit','1')
    )) {
        if (-not ($controlEvents | Where-Object {
            [string]$_.Dialog_ -ceq $requiredEvent[0] -and [string]$_.Control_ -ceq $requiredEvent[1] -and
            [string]$_.Event -ceq $requiredEvent[2] -and [string]$_.Argument -ceq $requiredEvent[3] -and [string]$_.Condition -ceq $requiredEvent[4]
        })) { throw 'MSI maintenance or progress cancellation event is missing or malformed.' }
    }

    $cabPath = Join-Path $tempWork 'verified-payload.cab'
    Export-MsiStream -Installer $installer -Database $database -Name 'ShadowPlayerPayload.cab' -Destination $cabPath
    if (-not (Test-Path -LiteralPath (Join-Path $env:WINDIR 'System32\expand.exe') -PathType Leaf)) { throw 'Windows inbox expand.exe is unavailable.' }
    $cabExtract = Join-Path $tempWork 'cab-extracted'
    [void][IO.Directory]::CreateDirectory($cabExtract)
    & (Join-Path $env:WINDIR 'System32\expand.exe') '-F:*' $cabPath $cabExtract | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "Windows expand.exe failed with exit code $LASTEXITCODE." }
    $extracted = @(Get-ChildItem -LiteralPath $cabExtract -File -Force)
    if ($extracted.Count -ne $fileRows.Count) { throw 'Embedded cabinet file count differs from MSI File table.' }
    $payloadById = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    foreach ($file in $fileRows) {
        $relativeDirectory = Resolve-MsiPayloadDirectory -DirectoryId ([string]$componentMap[[string]$file.Component_].Directory_) -DirectoryMap $directoryMap
        $relativePath = if ($relativeDirectory.Length -eq 0) { (Get-LongName -MsiName ([string]$file.FileName)) } else { $relativeDirectory + '/' + (Get-LongName -MsiName ([string]$file.FileName)) }
        $payloadById.Add([string]$file.File, $expectedByPath[$relativePath])
    }
    foreach ($candidateFile in $extracted) {
        if (-not $payloadById.ContainsKey($candidateFile.Name)) { throw 'Embedded cabinet contains an unexpected file key.' }
        $expected = $payloadById[$candidateFile.Name]
        if ([long]$candidateFile.Length -ne [long]$expected.size -or (Get-Sha256Hex -Path $candidateFile.FullName) -cne [string]$expected.sha256) {
            throw "Embedded cabinet payload bytes differ from the external manifest for file key $($candidateFile.Name)."
        }
        if ([string]$expected.path -ceq 'VideoTools/build-info.json') {
            Assert-VideoToolsPayloadRecords -Entries $manifestFiles -BuildInfoPath $candidateFile.FullName
        }
        if ([string]$expected.path -ceq 'ShadowPlayer.exe') {
            Assert-CandidatePeIdentity -Path $candidateFile.FullName -Description 'ShadowPlayer'
        }
        if ([string]$expected.path -ceq 'ShadowPlayerEngine.exe') {
            Assert-CandidatePeIdentity -Path $candidateFile.FullName -Description 'ShadowPlayer Engine'
        }
        if ([string]$expected.path -ceq 'ShadowPlayerPractice.exe') {
            Assert-CandidatePeIdentity -Path $candidateFile.FullName -Description 'ShadowPlayer Practice'
        }
        $payloadById.Remove($candidateFile.Name)
    }
    if ($payloadById.Count -ne 0) { throw 'Embedded cabinet is missing one or more payload files.' }

    Write-Output ("Package verification passed: {0} payload files; MSI SHA-256 {1}; embedded MSI matches Setup EXE." -f $fileRows.Count,$msiSha)
}
finally {
    if ($null -ne $summary) { Release-ComReference $summary }
    if ($null -ne $database) { Release-ComReference $database }
    if ($null -ne $installer) { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($installer) }
    if ($tempCreated -and (Test-Path -LiteralPath $tempWork -PathType Container)) { [IO.Directory]::Delete($tempWork, $true) }
}
