#Requires -Version 7.2
# OpenAI-Codex
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode05
# OpenAI-Codex_BuildRecoveryAZ
[CmdletBinding(DefaultParameterSetName = 'Upgrade')]
param(
    [Parameter(Mandatory = $true)][string]$PayloadRoot,
    [Parameter(Mandatory = $true)][string]$ManifestPath,
    [Parameter(Mandatory = $true)][string]$OutputDirectory,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$ExpectedManifestSha256,
    [Parameter(Mandatory = $true, ParameterSetName = 'Upgrade')][string]$PreviousMsiPath,
    [Parameter(Mandatory = $true, ParameterSetName = 'Upgrade')][string]$PreviousSnapshotMsiPath,
    [Parameter(Mandatory = $true, ParameterSetName = 'Upgrade')][string]$Previous110MsiPath,
    [Parameter(Mandatory = $true, ParameterSetName = 'Fresh')][switch]$FreshOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Import-Module ([IO.Path]::Combine($PSScriptRoot, 'WindowsCandidate.MsiTools.psm1')) -Force -ErrorAction Stop
Assert-GitHubHostedWindows

$productName = 'ShadowPlayer'
$manufacturer = 'KingsleyHK0323'
$productVersion = '1.1.1'
$architecture = 'x64'
$upgradeCode = '{4A5315AC-1648-50E0-A775-EA9B27AE5C70}'
$productCode = '{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}'
$msiFileName = 'ShadowPlayer_1.1.1_x64_en-US.msi'
$setupFileName = 'ShadowPlayer_1.1.1_x64-setup.exe'
$isFreshOnly = $PSCmdlet.ParameterSetName -ceq 'Fresh'
if ($isFreshOnly -and -not $FreshOnly) { throw 'Fresh mode must be explicitly enabled.' }
$recoveryPins = @()
if (-not $isFreshOnly) { $recoveryPins = @(Get-ShadowPlayerRecoveryMsiPins) }
$cabinetName = 'ShadowPlayerPayload.cab'
$summaryTemplate = 'x64;1033'
$footerMagic = 'SPSETUPMSI000001'
$footerSize = 56

$payloadFullPath = Get-CanonicalPath $PayloadRoot
$manifest = Read-ShadowPlayerManifest -ManifestPath $ManifestPath -ExpectedSha256 $ExpectedManifestSha256
Assert-NoReparseAncestors -Path $payloadFullPath
$physicalPayload = @(Assert-PayloadMatchesManifest -Manifest $manifest -PayloadRoot $payloadFullPath)
$plan = New-MsiPayloadPlan -PayloadFiles $physicalPayload

$outputFullPath = [IO.Path]::GetFullPath($OutputDirectory)
if (Test-Path -LiteralPath $outputFullPath) { throw 'OutputDirectory must not exist; the builder never overwrites existing output.' }
$outputParent = [IO.Path]::GetDirectoryName($outputFullPath)
if ([string]::IsNullOrWhiteSpace($outputParent) -or -not (Test-Path -LiteralPath $outputParent -PathType Container)) {
    throw 'OutputDirectory parent must already exist.'
}
Assert-NoReparseAncestors -Path $outputParent
if ((Test-PathWithin -Parent $payloadFullPath -Child $outputFullPath) -or (Test-PathWithin -Parent $outputFullPath -Child $payloadFullPath)) {
    throw 'OutputDirectory and PayloadRoot must not contain or overlap one another.'
}
if (Test-PathWithin -Parent $payloadFullPath -Child $manifest.FullPath) { throw 'ManifestPath must remain external to PayloadRoot.' }

# OpenAI-Codex_BuildRecoveryAZ: Inspect embedded resources without loading or executing the assembly.
function Get-PreflightRecoveryOffsets {
    param([string]$Path, [object[]]$Pins)
    if ($Pins.Count -ne 3) { throw 'Exactly three recovery pins are required.' }
    $expected = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
    $total = 0L
    foreach ($pin in $Pins) {
        if ($pin.Length -le 0 -or $pin.Length -gt 32MB -or $pin.Sha256 -cnotmatch '^[0-9a-f]{64}$') {
            throw 'Invalid recovery resource pin.'
        }
        $expected.Add([string]$pin.ResourceName, $pin)
        $total += [long]$pin.Length
    }
    if ($total -ne 84037632L) { throw 'Unexpected recovery resource total.' }
    $stream = [IO.File]::OpenRead($Path)
    $pe = $null
    $binary = $null
    try {
        $pe = [System.Reflection.PortableExecutable.PEReader]::new($stream)
        $cor = $pe.PEHeaders.CorHeader
        if ($null -eq $cor -or -not $pe.HasMetadata) { throw 'Preflight must be a managed PE.' }
        $directory = $cor.ResourcesDirectory
        [int]$base = 0
        if ($directory.Size -lt 4 -or -not $pe.PEHeaders.TryGetDirectoryOffset($directory, [ref]$base) -or
            $base -lt 0 -or ([long]$base + [long]$directory.Size) -gt $stream.Length) {
            throw 'Invalid managed resource directory.'
        }
        $metadata = [System.Reflection.Metadata.PEReaderExtensions]::GetMetadataReader($pe)
        $seen = [Collections.Generic.HashSet[string]]::new([StringComparer]::Ordinal)
        $ranges = [Collections.Generic.List[object]]::new()
        $offsets = [long[]]::new(3)
        $binary = [IO.BinaryReader]::new($stream, [Text.Encoding]::UTF8, $true)
        foreach ($handle in $metadata.ManifestResources) {
            $resource = $metadata.GetManifestResource($handle)
            $name = $metadata.GetString($resource.Name)
            if (-not $resource.Implementation.IsNil -or -not $expected.ContainsKey($name) -or -not $seen.Add($name) -or
                $resource.Offset -gt [long]($directory.Size - 4)) { throw 'Unexpected or invalid preflight resource.' }
            $pin = $expected[$name]
            $relative = [long]$resource.Offset
            $endRelative = $relative + 4L + [long]$pin.Length
            if ($endRelative -gt $directory.Size) { throw 'Recovery resource exceeds its directory.' }
            $prefix = [long]$base + $relative
            $end = [long]$base + $endRelative
            foreach ($range in $ranges) {
                if ($prefix -lt $range.End -and $range.Start -lt $end) { throw 'Recovery resources overlap.' }
            }
            [void]$ranges.Add([pscustomobject]@{ Start = $prefix; End = $end })
            [void]$stream.Seek($prefix, [IO.SeekOrigin]::Begin)
            if ([long]$binary.ReadUInt32() -ne [long]$pin.Length) { throw 'Recovery resource length differs from its pin.' }
            $bytes = $binary.ReadBytes([int]$pin.Length)
            if ($bytes.Length -ne $pin.Length -or
                [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant() -cne [string]$pin.Sha256) {
                throw 'Recovery resource SHA-256 differs from its pin.'
            }
            for ($index = 0; $index -lt $Pins.Count; $index++) {
                if ([string]$Pins[$index].ResourceName -ceq $name) { $offsets[$index] = $prefix + 4L }
            }
        }
        if ($seen.Count -ne 3 -or @($offsets | Where-Object { $_ -le 0 }).Count -ne 0) {
            throw 'Preflight is missing a recovery resource.'
        }
        return [pscustomobject]@{ Offsets = $offsets }
    }
    finally {
        if ($null -ne $binary) { $binary.Dispose() }
        if ($null -ne $pe) { $pe.Dispose() }
        $stream.Dispose()
    }
}
# OpenAI-Codex_BaselineIdentity: Resolve only the authored, pinned legacy executable.
function Get-LegacyMsiRow {
    param([object[]]$Rows, [string]$Column, [string]$Value)
    $found = @($Rows | Where-Object { [string]$_.$Column -ceq $Value })
    if ($found.Count -ne 1) { throw "Legacy MSI has an ambiguous $Column entry." }
    return $found[0]
}

function Get-RecoveryExecutableIdentity {
    param($Installer, [string]$SourcePath, $Pin, [string]$WorkRoot, [string]$ExpandPath)
    $database = $null
    try {
        $database = $Installer.OpenDatabase($SourcePath, 0)
        $files = @(Read-MsiRows -Database $database -Table 'File' -Columns @('File','Component_','FileName','FileSize','Attributes','Sequence'))
        $components = @(Read-MsiRows -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','KeyPath'))
        $registry = @(Read-MsiRows -Database $database -Table 'Registry' -Columns @('Registry','Root','Key','Name','Value','Component_'))
        $directories = @(Read-MsiRows -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir'))
        $media = @(Read-MsiRows -Database $database -Table 'Media' -Columns @('DiskId','LastSequence','Cabinet'))
        $namedFiles = @($files | Where-Object { (([string]$_.FileName).Split('|'))[-1] -ieq 'ShadowPlayer.exe' })
        if ($namedFiles.Count -ne 1) { throw 'Legacy MSI must contain one ShadowPlayer.exe.' }
        $file = $namedFiles[0]
        $names = ([string]$file.FileName).Split('|')
        $fileId = 'F_' + (Get-Sha256TextHex -Text 'file|ShadowPlayer.exe').Substring(0, 32).ToUpperInvariant()
        $shortName = 'F' + (Get-Sha256TextHex -Text 'short-file|ShadowPlayer.exe').Substring(0, 7).ToUpperInvariant() + '.EXE'
        $componentKey = 'C_' + (Get-Sha256TextHex -Text 'component-key|ShadowPlayer.exe').Substring(0, 32).ToUpperInvariant()
        $componentId = New-DeterministicGuid -Seed 'component|ShadowPlayer.exe'
        $marker = 'R_' + (Get-Sha256TextHex -Text 'component-registry|ShadowPlayer.exe').Substring(0, 32).ToUpperInvariant()
        if ($names.Count -ne 2 -or $names[0] -cne $shortName -or $names[1] -cne 'ShadowPlayer.exe' -or
            [string]$file.File -cne $fileId -or [string]$file.Component_ -cne $componentKey -or
            [string]$file.Attributes -cne '512' -or [string]$file.FileSize -cnotmatch '^[1-9][0-9]{0,8}$' -or
            [long]$file.FileSize -gt 536870912 -or [string]$file.Sequence -cnotmatch '^[1-9][0-9]{0,8}$') {
            throw 'Legacy executable File table identity or size is invalid.'
        }
        $component = Get-LegacyMsiRow -Rows $components -Column 'Component' -Value $componentKey
        $key = Get-LegacyMsiRow -Rows $registry -Column 'Registry' -Value $marker
        if ([string]$component.ComponentId -cne $componentId -or [string]$component.Directory_ -cne 'APPROOT' -or
            [string]$component.Attributes -cne '260' -or [string]$component.KeyPath -cne $marker -or
            [string]$key.Component_ -cne $componentKey -or [string]$key.Root -cne '1' -or
            [string]$key.Key -cne 'Software\KingsleyHK0323\ShadowPlayer\1.0.0\Components' -or
            [string]$key.Name -cne $marker -or [string]$key.Value -cne '1') {
            throw 'Legacy executable component or registry key path is invalid.'
        }
        foreach ($expected in @(
            @('APPROOT','USERPROGRAMS','SHADOW~1|ShadowPlayer'),
            @('USERPROGRAMS','LocalAppDataFolder','PROGRA~1|Programs'),
            @('LocalAppDataFolder','TARGETDIR','.')
        )) {
            $directory = Get-LegacyMsiRow -Rows $directories -Column 'Directory' -Value $expected[0]
            if ([string]$directory.Directory_Parent -cne $expected[1] -or
                [string]$directory.DefaultDir -cne $expected[2]) {
                throw 'Legacy executable directory chain is invalid.'
            }
        }
        if ($media.Count -ne 1 -or [string]$media[0].DiskId -cne '1' -or
            [string]$media[0].Cabinet -cne '#ShadowPlayerPayload.cab' -or
            [string]$media[0].LastSequence -cnotmatch '^[1-9][0-9]{0,8}$' -or
            [long]$file.Sequence -gt [long]$media[0].LastSequence) {
            throw 'Legacy executable cabinet mapping is invalid.'
        }
        $extractRoot = Join-Path $WorkRoot ('legacy-executable-' + $Pin.Version)
        if (Test-Path -LiteralPath $extractRoot) { throw 'Legacy extraction directory already exists.' }
        [void][IO.Directory]::CreateDirectory($extractRoot)
        Assert-NoReparseAncestors -Path $extractRoot
        $cabPath = Join-Path $extractRoot 'payload.cab'
        $destination = Join-Path $extractRoot 'file'
        [void][IO.Directory]::CreateDirectory($destination)
        Export-MsiStream -Installer $Installer -Database $database -Name 'ShadowPlayerPayload.cab' -Destination $cabPath
        & $ExpandPath ("-F:" + $fileId) $cabPath $destination | Out-Null
        if ($LASTEXITCODE -ne 0) { throw 'Legacy executable cabinet extraction failed.' }
        $extracted = @(Get-ChildItem -LiteralPath $destination -Force)
        if ($extracted.Count -ne 1 -or $extracted[0].PSIsContainer -or $extracted[0].LinkType -or
            $extracted[0].Name -cne $fileId -or [long]$extracted[0].Length -ne [long]$file.FileSize) {
            throw 'Legacy executable cabinet output does not match the File table.'
        }
        Assert-NoReparseAncestors -Path $extracted[0].FullName
        return [pscustomobject]@{
            Component = $componentId
            Marker = $marker
            Length = ([long]$file.FileSize).ToString([Globalization.CultureInfo]::InvariantCulture)
            Sha256 = Get-Sha256Hex -Path $extracted[0].FullName
        }
    }
    finally { Release-ComReference $database }
}

function Add-LegacyExecutableValues {
    param([System.Collections.IDictionary]$Values, [object[]]$Executables)
    $prefixes = @('LEGACY100','LEGACY101','LEGACY110')
    if ($Executables.Count -ne $prefixes.Count) { throw 'All legacy executable identities are required.' }
    for ($index = 0; $index -lt $prefixes.Count; $index++) {
        $identity = $Executables[$index]
        $Values.Add(('@@{0}_EXE_COMPONENT@@' -f $prefixes[$index]), [string]$identity.Component)
        $Values.Add(('@@{0}_EXE_MARKER@@' -f $prefixes[$index]), [string]$identity.Marker)
        $Values.Add(('@@{0}_EXE_BYTES@@' -f $prefixes[$index]), [string]$identity.Length)
        $Values.Add(('@@{0}_EXE_SHA256@@' -f $prefixes[$index]), [string]$identity.Sha256)
    }
}

function Assert-RecoveryMsiBytes {
    param([string]$SourcePath, $Pin, [switch]$RequireOriginalFileName)
    Assert-NoReparseAncestors -Path $SourcePath
    $sourceItem = Get-Item -LiteralPath $SourcePath -Force
    if ($sourceItem.PSIsContainer -or $sourceItem.LinkType -or
        ($RequireOriginalFileName -and $sourceItem.Name -cne $Pin.FileName) -or
        [long]$sourceItem.Length -ne $Pin.Length -or (Get-Sha256Hex -Path $SourcePath) -cne $Pin.Sha256) {
        throw "The verified $($Pin.Version) recovery MSI identity or bytes do not match."
    }
}

function Get-RecoveryMsiPackageCode {
    param($Installer, [string]$SourcePath, $Pin)
    $recoveryDatabase = $null
    $recoverySummary = $null
    try {
        $recoveryDatabase = $Installer.OpenDatabase($SourcePath, 0)
        $identityRows = @(Read-MsiRows -Database $recoveryDatabase -Table 'Property' -Columns @('Property','Value'))
        foreach ($expectedIdentity in @(
            @('ProductCode',$Pin.ProductCode),@('ProductName',$Pin.ProductName),
            @('ProductVersion',$Pin.Version),@('ProductLanguage','1033'),
            @('UpgradeCode',$upgradeCode),@('Manufacturer',$manufacturer)
        )) {
            $matches = @($identityRows | Where-Object { [string]$_.Property -ceq $expectedIdentity[0] })
            if ($matches.Count -ne 1 -or [string]$matches[0].Value -cne $expectedIdentity[1]) {
                throw "The $($Pin.Version) recovery MSI property is invalid: $($expectedIdentity[0])."
            }
        }
        $recoverySummary = $recoveryDatabase.SummaryInformation(0)
        $recoveryPackageCode = [string]$recoverySummary.Property(9)
        if ([string]$recoverySummary.Property(7) -cne $summaryTemplate -or
            $recoveryPackageCode -cnotmatch '^\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$' -or
            $recoveryPackageCode -ceq $Pin.ProductCode -or $recoveryPackageCode -ceq $upgradeCode) {
            throw "The $($Pin.Version) recovery MSI package identity is invalid."
        }
        return $recoveryPackageCode
    }
    finally {
        Release-ComReference $recoverySummary
        Release-ComReference $recoveryDatabase
    }
}

$runnerTemp = Get-CanonicalPath $env:RUNNER_TEMP
Assert-NoReparseAncestors -Path $runnerTemp
$recoveryPaths = @()
if (-not $isFreshOnly) {
    $recoveryPaths = @(
        (Get-CanonicalPath $PreviousMsiPath),
        (Get-CanonicalPath $PreviousSnapshotMsiPath),
        (Get-CanonicalPath $Previous110MsiPath)
    )
    if (@($recoveryPaths | Sort-Object -Unique).Count -ne 3) { throw 'Recovery MSI inputs must be separate files.' }
    for ($recoveryIndex = 0; $recoveryIndex -lt $recoveryPins.Count; $recoveryIndex++) {
        $recoveryPath = $recoveryPaths[$recoveryIndex]
        if ($recoveryPath -ieq $runnerTemp -or -not (Test-PathWithin -Parent $runnerTemp -Child $recoveryPath) -or
            -not (Test-Path -LiteralPath $recoveryPath -PathType Leaf)) {
            throw 'All three recovery MSI files must be regular files inside RUNNER_TEMP.'
        }
        Assert-RecoveryMsiBytes -SourcePath $recoveryPath -Pin $recoveryPins[$recoveryIndex] -RequireOriginalFileName
    }
}
$workRoot = Join-Path $runnerTemp ('ShadowPlayerCandidate-' + [Guid]::NewGuid().ToString('N'))
$stagedOutput = Join-Path $outputParent ('.ShadowPlayerCandidate-' + [Guid]::NewGuid().ToString('N'))
if ((Test-Path -LiteralPath $workRoot) -or (Test-Path -LiteralPath $stagedOutput)) { throw 'A generated unique work path already exists.' }
$workCreated = $false
$stageCreated = $false
$installer = $null
$database = $null
$summary = $null
try {
    [void][IO.Directory]::CreateDirectory($workRoot)
    $workCreated = $true
    [void][IO.Directory]::CreateDirectory($stagedOutput)
    $stageCreated = $true

    $runnerTempAscii = [Text.Encoding]::ASCII.GetString([Text.Encoding]::ASCII.GetBytes($runnerTemp))
    if ($runnerTempAscii -cne $runnerTemp -or $runnerTemp.Contains('"') -or $runnerTemp.Contains(',')) { throw 'RUNNER_TEMP must be ASCII, quote-free, and comma-free for the built-in packaging tools.' }
    $stagingPayload = Join-Path $workRoot 'payload'
    $cabRoot = Join-Path $workRoot 'cab'
    $cabExtract = Join-Path $workRoot 'cab-extracted'
    [void][IO.Directory]::CreateDirectory($stagingPayload)
    [void][IO.Directory]::CreateDirectory($cabRoot)
    [void][IO.Directory]::CreateDirectory($cabExtract)

    $recoveryStages = @()
    if (-not $isFreshOnly) {
        $recoveryStages = @(
            for ($recoveryIndex = 0; $recoveryIndex -lt $recoveryPins.Count; $recoveryIndex++) {
                $recoveryStage = Join-Path $workRoot $recoveryPins[$recoveryIndex].FileName
                [IO.File]::Copy($recoveryPaths[$recoveryIndex], $recoveryStage, $false)
                Assert-RecoveryMsiBytes -SourcePath $recoveryStage -Pin $recoveryPins[$recoveryIndex] -RequireOriginalFileName
                $recoveryStage
            }
        )

    }
    $stagedFiles = [Collections.Generic.List[object]]::new()
    foreach ($file in $plan.Files) {
        $destination = Join-Path $stagingPayload $file.CabinetStageName
        [IO.File]::Copy($file.SourcePath, $destination, $false)
        if ((Get-Sha256Hex -Path $destination) -cne $file.Sha256) { throw "Staging copy changed payload bytes: $($file.RelativePath)" }
        $stagedFiles.Add([pscustomobject]@{ Path = $destination; FileId = $file.FileId })
    }

    $makecab = Join-Path $env:WINDIR 'System32\makecab.exe'
    $expand = Join-Path $env:WINDIR 'System32\expand.exe'
    $compilerCandidates = @(
        (Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'),
        (Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe')
    )
    $compiler = $compilerCandidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
    foreach ($tool in @($makecab,$expand,$compiler)) {
        if ([string]::IsNullOrWhiteSpace([string]$tool) -or -not (Test-Path -LiteralPath $tool -PathType Leaf)) {
            throw 'A required Windows inbox packaging tool (makecab, expand, or .NET Framework csc) is unavailable.'
        }
    }

    $definitionFile = Join-Path $cabRoot 'payload.ddf'
    $definition = [Collections.Generic.List[string]]::new()
    $definition.Add('.OPTION EXPLICIT')
    $definition.Add('.Set CabinetNameTemplate=' + $cabinetName)
    $definition.Add('.Set DiskDirectoryTemplate=.')
    $definition.Add('.Set CompressionType=MSZIP')
    $definition.Add('.Set MaxDiskSize=0')
    $definition.Add('.Set Cabinet=ON')
    $definition.Add('.Set Compress=ON')
    foreach ($file in $stagedFiles) {
        $definition.Add(('"{0}" "{1}"' -f $file.Path, $file.FileId))
    }
    [IO.File]::WriteAllLines($definitionFile, $definition, [Text.Encoding]::ASCII)
    Push-Location -LiteralPath $cabRoot
    try {
        & $makecab /F $definitionFile | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "makecab.exe failed with exit code $LASTEXITCODE." }
    }
    finally { Pop-Location }
    $cabinetPath = Join-Path $cabRoot $cabinetName
    if (-not (Test-Path -LiteralPath $cabinetPath -PathType Leaf)) { throw 'makecab.exe did not create the expected payload cabinet.' }

    $msiWorkPath = Join-Path $workRoot 'candidate.msi'
    $installer = New-WindowsInstallerCom
    $recoveryPackageCodes = @()
    if (-not $isFreshOnly) {
        $recoveryPackageCodes = @(
            for ($recoveryIndex = 0; $recoveryIndex -lt $recoveryPins.Count; $recoveryIndex++) {
                Get-RecoveryMsiPackageCode -Installer $installer -SourcePath $recoveryStages[$recoveryIndex] -Pin $recoveryPins[$recoveryIndex]
            }
        )
        if (@($recoveryPackageCodes | Sort-Object -Unique).Count -ne 3) { throw 'Recovery MSI PackageCodes must be different.' }
    }
    $recoveryExecutables = @()
    if (-not $isFreshOnly) {
        $recoveryExecutables = @(
            for ($recoveryIndex = 0; $recoveryIndex -lt $recoveryPins.Count; $recoveryIndex++) {
                Get-RecoveryExecutableIdentity -Installer $installer -SourcePath $recoveryStages[$recoveryIndex] -Pin $recoveryPins[$recoveryIndex] -WorkRoot $workRoot -ExpandPath $expand
            }
        )
    }
    $database = $installer.OpenDatabase($msiWorkPath, 3)
    $summary = $database.SummaryInformation(20)
    $summary.Property(1) = 0
    $summary.Persist()
    Release-ComReference $summary
    $summary = $null

    $definitions = @(
        'CREATE TABLE `Property` (`Property` CHAR(72) NOT NULL, `Value` CHAR(0) NOT NULL PRIMARY KEY `Property`)',
        'CREATE TABLE `Upgrade` (`UpgradeCode` CHAR(38) NOT NULL, `VersionMin` CHAR(20), `VersionMax` CHAR(20), `Language` CHAR(255), `Attributes` SHORT NOT NULL, `Remove` CHAR(255), `ActionProperty` CHAR(72) NOT NULL PRIMARY KEY `UpgradeCode`, `VersionMin`, `VersionMax`, `Language`, `Attributes`)',
        'CREATE TABLE `Directory` (`Directory` CHAR(72) NOT NULL, `Directory_Parent` CHAR(72), `DefaultDir` CHAR(255) NOT NULL PRIMARY KEY `Directory`)',
        'CREATE TABLE `Feature` (`Feature` CHAR(38) NOT NULL, `Feature_Parent` CHAR(38), `Title` CHAR(64), `Description` CHAR(255), `Display` SHORT, `Level` SHORT NOT NULL, `Directory_` CHAR(72), `Attributes` SHORT NOT NULL PRIMARY KEY `Feature`)',
        'CREATE TABLE `FeatureComponents` (`Feature_` CHAR(38) NOT NULL, `Component_` CHAR(72) NOT NULL PRIMARY KEY `Feature_`, `Component_`)',
        'CREATE TABLE `Component` (`Component` CHAR(72) NOT NULL, `ComponentId` CHAR(38), `Directory_` CHAR(72) NOT NULL, `Attributes` SHORT NOT NULL, `Condition` CHAR(255), `KeyPath` CHAR(72) PRIMARY KEY `Component`)',
        'CREATE TABLE `File` (`File` CHAR(72) NOT NULL, `Component_` CHAR(72) NOT NULL, `FileName` CHAR(255) NOT NULL, `FileSize` LONG NOT NULL, `Version` CHAR(72), `Language` CHAR(20), `Attributes` SHORT NOT NULL, `Sequence` SHORT NOT NULL PRIMARY KEY `File`)',
        'CREATE TABLE `Media` (`DiskId` SHORT NOT NULL, `LastSequence` LONG NOT NULL, `DiskPrompt` CHAR(64), `Cabinet` CHAR(255), `VolumeLabel` CHAR(32), `Source` CHAR(72) PRIMARY KEY `DiskId`)',
        'CREATE TABLE `Registry` (`Registry` CHAR(72) NOT NULL, `Root` SHORT NOT NULL, `Key` CHAR(255) NOT NULL, `Name` CHAR(255), `Value` CHAR(255), `Component_` CHAR(72) NOT NULL PRIMARY KEY `Registry`)',
        'CREATE TABLE `CreateFolder` (`Directory_` CHAR(72) NOT NULL, `Component_` CHAR(72) NOT NULL PRIMARY KEY `Directory_`, `Component_`)',
        'CREATE TABLE `Shortcut` (`Shortcut` CHAR(72) NOT NULL, `Directory_` CHAR(72) NOT NULL, `Name` CHAR(128) NOT NULL, `Component_` CHAR(72) NOT NULL, `Target` CHAR(72) NOT NULL, `Arguments` CHAR(255), `Description` CHAR(255), `Hotkey` SHORT, `Icon_` CHAR(72), `IconIndex` SHORT, `ShowCmd` SHORT, `WkDir` CHAR(72), `DisplayResourceDLL` CHAR(255), `DisplayResourceId` LONG, `DescriptionResourceDLL` CHAR(255), `DescriptionResourceId` LONG PRIMARY KEY `Shortcut`)',
        'CREATE TABLE `Binary` (`Name` CHAR(72) NOT NULL, `Data` OBJECT NOT NULL PRIMARY KEY `Name`)',
        'CREATE TABLE `CustomAction` (`Action` CHAR(72) NOT NULL, `Type` SHORT NOT NULL, `Source` CHAR(72), `Target` CHAR(255) PRIMARY KEY `Action`)',
        'CREATE TABLE `LaunchCondition` (`Condition` CHAR(255) NOT NULL, `Description` CHAR(255) NOT NULL PRIMARY KEY `Condition`)',
        'CREATE TABLE `AppSearch` (`Property` CHAR(72) NOT NULL, `Signature_` CHAR(72) NOT NULL PRIMARY KEY `Property`, `Signature_`)',
        'CREATE TABLE `RegLocator` (`Signature_` CHAR(72) NOT NULL, `Root` SHORT NOT NULL, `Key` CHAR(255) NOT NULL, `Name` CHAR(255), `Type` SHORT NOT NULL PRIMARY KEY `Signature_`)',
        'CREATE TABLE `Signature` (`Signature` CHAR(72) NOT NULL, `FileName` CHAR(255) NOT NULL, `MinVersion` CHAR(20), `MaxVersion` CHAR(20), `MinSize` LONG, `MaxSize` LONG, `MinDate` LONG, `MaxDate` LONG, `Languages` CHAR(255) PRIMARY KEY `Signature`)',
        'CREATE TABLE `InstallExecuteSequence` (`Action` CHAR(72) NOT NULL, `Condition` CHAR(255), `Sequence` SHORT NOT NULL PRIMARY KEY `Action`)',
        'CREATE TABLE `InstallUISequence` (`Action` CHAR(72) NOT NULL, `Condition` CHAR(255), `Sequence` SHORT NOT NULL PRIMARY KEY `Action`)',
        'CREATE TABLE `Dialog` (`Dialog` CHAR(72) NOT NULL, `HCentering` SHORT NOT NULL, `VCentering` SHORT NOT NULL, `Width` SHORT NOT NULL, `Height` SHORT NOT NULL, `Attributes` LONG, `Title` CHAR(64), `Control_First` CHAR(50) NOT NULL, `Control_Default` CHAR(50), `Control_Cancel` CHAR(50) PRIMARY KEY `Dialog`)',
        'CREATE TABLE `Control` (`Dialog_` CHAR(72) NOT NULL, `Control` CHAR(50) NOT NULL, `Type` CHAR(50) NOT NULL, `X` SHORT NOT NULL, `Y` SHORT NOT NULL, `Width` SHORT NOT NULL, `Height` SHORT NOT NULL, `Attributes` LONG NOT NULL, `Property` CHAR(72), `Text` CHAR(0), `Control_Next` CHAR(50), `Help` CHAR(0) PRIMARY KEY `Dialog_`, `Control`)',
        'CREATE TABLE `ControlEvent` (`Dialog_` CHAR(72) NOT NULL, `Control_` CHAR(50) NOT NULL, `Event` CHAR(50) NOT NULL, `Argument` CHAR(255) NOT NULL, `Condition` CHAR(255) NOT NULL, `Ordering` SHORT NOT NULL PRIMARY KEY `Dialog_`, `Control_`, `Event`, `Argument`, `Condition`)',
        'CREATE TABLE `EventMapping` (`Dialog_` CHAR(72) NOT NULL, `Control_` CHAR(50) NOT NULL, `Event` CHAR(50) NOT NULL, `Attribute` CHAR(50) NOT NULL PRIMARY KEY `Dialog_`, `Control_`, `Event`)'
    )
    foreach ($definition in $definitions) { Add-MsiTable -Database $database -Definition $definition }

    do { $packageCode = [Guid]::NewGuid().ToString('B').ToUpperInvariant() }
    while ($packageCode -ceq $productCode -or $packageCode -ceq $upgradeCode -or $recoveryPackageCodes -ccontains $packageCode)
    # Compile a read-only identity and source check for direct MSI launches as well as Setup.
    # The action runs before InstallInitialize and never removes or changes user data. OpenAI-Codex_SourceCode01
    $preflightSource = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'SetupLauncher.cs'), [Text.Encoding]::UTF8)
    $preflightValues = [ordered]@{
        '@@EMBEDDED_MSI_SHA256@@' = ('0' * 64)
        '@@CURRENT_MSI_PACKAGE_CODE@@' = $packageCode
    }
    if (-not $isFreshOnly) {
        $preflightValues.Add('@@LEGACY100_PACKAGE_CODE@@', $recoveryPackageCodes[0])
        $preflightValues.Add('@@LEGACY101_PACKAGE_CODE@@', $recoveryPackageCodes[1])
        $preflightValues.Add('@@LEGACY110_PACKAGE_CODE@@', $recoveryPackageCodes[2])
        Add-LegacyExecutableValues -Values $preflightValues -Executables $recoveryExecutables
    }
    foreach ($entry in $preflightValues.GetEnumerator()) {
        $placeholder = '"' + $entry.Key + '"'
        if (([regex]::Matches($preflightSource, [regex]::Escape($placeholder))).Count -ne 1) {
            throw 'Preflight source must contain exactly one of each MSI identity placeholder.'
        }
        $preflightSource = $preflightSource.Replace($placeholder, '"' + $entry.Value + '"')
    }
    $preflightSourcePath = Join-Path $workRoot 'Preflight.generated.cs'
    $preflightPath = Join-Path $workRoot 'ShadowPlayerPreflight.exe'
    [IO.File]::WriteAllText($preflightSourcePath, $preflightSource, [Text.UTF8Encoding]::new($false))
    $preflightDefines = if ($isFreshOnly) { '/define:MSI_PREFLIGHT,FRESH_ONLY' } else { '/define:MSI_PREFLIGHT' }
    $recoveryCompilerResources = @()
    if (-not $isFreshOnly) {
        $recoveryCompilerResources = @(
            for ($recoveryIndex = 0; $recoveryIndex -lt $recoveryPins.Count; $recoveryIndex++) {
                '/resource:{0},{1}' -f $recoveryStages[$recoveryIndex], $recoveryPins[$recoveryIndex].ResourceName
            }
        )
    }
    & $compiler /nologo /target:winexe /main:ShadowPlayerMsiPreflight /platform:x64 /optimize+ /warnaserror+ $preflightDefines "/out:$preflightPath" @recoveryCompilerResources /reference:System.dll /reference:System.Core.dll /reference:System.Security.dll /reference:System.Windows.Forms.dll $preflightSourcePath | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $preflightPath -PathType Leaf)) { throw 'The MSI preflight compiler failed.' }
    $preflightSha = Get-Sha256Hex -Path $preflightPath

    # OpenAI-Codex_SourceCode01: Only an explicit acknowledgement crosses into the execute sequence.
    $secureProperties = if ($isFreshOnly) { 'SPOLDER;SPNEWER' } else { 'SPPREVIOUS;SPPREVIOUS101;SPPREVIOUS110;SPOLDER;SPNEWER;SPBACKUPACK' }
    $properties = @(
        @('ShadowPlayerPreflightSha256',$preflightSha),
        @('ProductCode',$productCode),
        @('ProductLanguage','1033'),
        @('ProductName',$productName),
        @('ProductVersion',$productVersion),
        @('Manufacturer',$manufacturer),
        @('UpgradeCode',$upgradeCode),
        @('SecureCustomProperties',$secureProperties),
        @('ErrorDialog','ErrorDialog'),
        @('ARPCOMMENTS','Per-user Windows 10/11 x64 public beta candidate.')
    )
    foreach ($row in $properties) { Add-MsiRow -Installer $installer -Database $database -Table 'Property' -Columns @('Property','Value') -Values $row }
    $upgradeColumns = @('UpgradeCode','VersionMin','VersionMax','Language','Attributes','Remove','ActionProperty')
    if (-not $isFreshOnly) {
        Add-MsiRow -Installer $installer -Database $database -Table 'Upgrade' -Columns $upgradeColumns -Values @($upgradeCode,'1.0.0','1.0.0','1033',768,'ALL','SPPREVIOUS')
        Add-MsiRow -Installer $installer -Database $database -Table 'Upgrade' -Columns $upgradeColumns -Values @($upgradeCode,'1.0.1','1.0.1','1033',768,'ALL','SPPREVIOUS101')
        Add-MsiRow -Installer $installer -Database $database -Table 'Upgrade' -Columns $upgradeColumns -Values @($upgradeCode,'1.1.0','1.1.0','1033',768,'ALL','SPPREVIOUS110')
    }
    Add-MsiRow -Installer $installer -Database $database -Table 'Upgrade' -Columns $upgradeColumns -Values @($upgradeCode,$null,$productVersion,$null,2,$null,'SPOLDER')
    Add-MsiRow -Installer $installer -Database $database -Table 'Upgrade' -Columns $upgradeColumns -Values @($upgradeCode,$productVersion,$null,$null,258,$null,'SPNEWER')

    foreach ($row in $plan.Directories) {
        Add-MsiRow -Installer $installer -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir') -Values @($row.Id,$row.ParentId,$row.DefaultDir)
    }
    Add-MsiRow -Installer $installer -Database $database -Table 'Feature' -Columns @('Feature','Feature_Parent','Title','Description','Display','Level','Directory_','Attributes') -Values @('MainFeature',$null,'ShadowPlayer','ShadowPlayer Snapshot v1.1.1',1,1,'APPROOT',0) # OpenAI-Codex_SourceCode01
    Add-MsiRow -Installer $installer -Database $database -Table 'AppSearch' -Columns @('Property','Signature_') -Values @('SPWINDOWSBUILD','WindowsBuildSignature')
    Add-MsiRow -Installer $installer -Database $database -Table 'RegLocator' -Columns @('Signature_','Root','Key','Name','Type') -Values @('WindowsBuildSignature',2,'SOFTWARE\Microsoft\Windows NT\CurrentVersion','CurrentBuildNumber',18)

    $cabIndex = 0
    foreach ($file in $plan.Files) {
        $cabIndex++
        Add-MsiRow -Installer $installer -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','Condition','KeyPath') -Values @($file.ComponentKey,$file.ComponentId,$file.DirectoryId,260,$null,$file.RegistryId)
        Add-MsiRow -Installer $installer -Database $database -Table 'File' -Columns @('File','Component_','FileName','FileSize','Version','Language','Attributes','Sequence') -Values @($file.FileId,$file.ComponentKey,$file.FileName,$file.Size,$null,$null,512,$file.Sequence)
        Add-MsiRow -Installer $installer -Database $database -Table 'Registry' -Columns @('Registry','Root','Key','Name','Value','Component_') -Values @($file.RegistryId,1,'Software\KingsleyHK0323\ShadowPlayer\1.0.0\Components',$file.RegistryId,'1',$file.ComponentKey)
        Add-MsiRow -Installer $installer -Database $database -Table 'FeatureComponents' -Columns @('Feature_','Component_') -Values @('MainFeature',$file.ComponentKey)
    }

    $shortcutComponent = 'C_' + (Get-Sha256TextHex -Text 'component-key|start-menu-beta').Substring(0, 32).ToUpperInvariant()
    $shortcutComponentGuid = '{35F5F153-91D8-4053-9C0E-F2C7840B60D5}'
    $shortcutRegistryId = 'StartMenuShortcut101'
    $shortcutName = 'SHAD1~1.LNK|ShadowPlayer.lnk'
    Add-MsiRow -Installer $installer -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','Condition','KeyPath') -Values @($shortcutComponent,$shortcutComponentGuid,'STARTMENUDIR',260,$null,$shortcutRegistryId)
    Add-MsiRow -Installer $installer -Database $database -Table 'Registry' -Columns @('Registry','Root','Key','Name','Value','Component_') -Values @($shortcutRegistryId,1,'Software\KingsleyHK0323\ShadowPlayer\1.0.1\Components',$shortcutRegistryId,'1',$shortcutComponent)
    Add-MsiRow -Installer $installer -Database $database -Table 'FeatureComponents' -Columns @('Feature_','Component_') -Values @('MainFeature',$shortcutComponent)
    Add-MsiRow -Installer $installer -Database $database -Table 'CreateFolder' -Columns @('Directory_','Component_') -Values @('STARTMENUDIR',$shortcutComponent)
    Add-MsiRow -Installer $installer -Database $database -Table 'Shortcut' -Columns @('Shortcut','Directory_','Name','Component_','Target','Arguments','Description','Hotkey','Icon_','IconIndex','ShowCmd','WkDir','DisplayResourceDLL','DisplayResourceId','DescriptionResourceDLL','DescriptionResourceId') -Values @('ShadowPlayerStartMenu','STARTMENUDIR',$shortcutName,$shortcutComponent,'[APPROOT]ShadowPlayer.exe',$null,'ShadowPlayer',$null,$null,$null,1,'APPROOT',$null,$null,$null,$null)

    Add-MsiRow -Installer $installer -Database $database -Table 'Media' -Columns @('DiskId','LastSequence','DiskPrompt','Cabinet','VolumeLabel','Source') -Values @(1,$plan.Files.Count,$null,('#' + $cabinetName),$null,$null)
    Add-MsiRow -Installer $installer -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') -Values @('VersionNT64 AND (Installed OR SPWINDOWSBUILD >= 10240)','ShadowPlayer Snapshot v1.1.1 requires 64-bit Windows 10 or later. Removal of an existing installation remains available.')
    if ($isFreshOnly) {
        Add-MsiRow -Installer $installer -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') -Values @('Installed OR (NOT SPOLDER AND NOT SPNEWER)','This fresh-only package cannot change another ShadowPlayer installation. Use the verified upgrade package.')
    }
    else {
        $knownPreviousConditions = @(
            ('(NOT SPPREVIOUS OR SPPREVIOUS="{0}")' -f $recoveryPins[0].ProductCode),
            ('(NOT SPPREVIOUS101 OR SPPREVIOUS101="{0}")' -f $recoveryPins[1].ProductCode),
            ('(NOT SPPREVIOUS110 OR SPPREVIOUS110="{0}")' -f $recoveryPins[2].ProductCode),
            'NOT (SPPREVIOUS AND SPPREVIOUS101) AND NOT (SPPREVIOUS AND SPPREVIOUS110) AND NOT (SPPREVIOUS101 AND SPPREVIOUS110)'
        )
        $allPreviousCondition = '(NOT SPOLDER AND NOT SPPREVIOUS AND NOT SPPREVIOUS101 AND NOT SPPREVIOUS110) OR (SPPREVIOUS AND SPOLDER=SPPREVIOUS) OR (SPPREVIOUS101 AND SPOLDER=SPPREVIOUS101) OR (SPPREVIOUS110 AND SPOLDER=SPPREVIOUS110)'
        $removePreviousCondition = 'NOT Installed AND NOT SPNEWER AND ((SPPREVIOUS AND SPOLDER=SPPREVIOUS) OR (SPPREVIOUS101 AND SPOLDER=SPPREVIOUS101) OR (SPPREVIOUS110 AND SPOLDER=SPPREVIOUS110))'
        foreach ($condition in $knownPreviousConditions) {
            Add-MsiRow -Installer $installer -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') -Values @($condition,'Only one supported ShadowPlayer 1.0.0, 1.0.1 or 1.1.0 installation can be upgraded by this package.')
        }
        Add-MsiRow -Installer $installer -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') -Values @($allPreviousCondition,'An unknown or additional older ShadowPlayer installation is present.')
        Add-MsiRow -Installer $installer -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') -Values @('Installed OR NOT SPNEWER','A ShadowPlayer installation of this version or newer is already present.')
        Add-MsiRow -Installer $installer -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') -Values @('Installed OR NOT SPOLDER OR ((UILevel=5 OR UILevel=2) AND SPBACKUPACK="1")','Back up your ShadowPlayer data before upgrading. Run interactive Setup to confirm, or explicitly acknowledge the backup for an unattended upgrade.')
    }
    Add-MsiRow -Installer $installer -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') -Values @('Installed OR (NOT DISABLEROLLBACK AND NOT RollbackDisabled)','Windows Installer rollback must be enabled before installing or upgrading ShadowPlayer.')
    $executeRows = @(
        @('AppSearch',$null,50),@('FindRelatedProducts',$null,60),@('LaunchConditions',$null,100),@('ShadowPlayerPreflight','NOT Installed',110),@('CostInitialize',$null,800),@('FileCost',$null,900),@('CostFinalize',$null,1000),
        @('InstallValidate',$null,1400),@('InstallInitialize',$null,1500),@('ProcessComponents',$null,1600),
        @('UnpublishComponents',$null,1700),@('UnpublishFeatures',$null,1800),@('RemoveRegistryValues',$null,2600),@('RemoveShortcuts',$null,3200),
        @('RemoveFiles',$null,3500),@('RemoveFolders',$null,3600),@('CreateFolders',$null,3700),@('InstallFiles',$null,4000),
        @('CreateShortcuts',$null,4500),@('WriteRegistryValues',$null,5000),@('RegisterUser',$null,6000),
        @('RegisterProduct',$null,6100),@('PublishFeatures',$null,6300),@('PublishProduct',$null,6400),@('InstallFinalize',$null,6600)
    )
    if (-not $isFreshOnly) { $executeRows += ,@('RemoveExistingProducts',$removePreviousCondition,1550) }
    foreach ($row in $executeRows) { Add-MsiRow -Installer $installer -Database $database -Table 'InstallExecuteSequence' -Columns @('Action','Condition','Sequence') -Values $row }
    $uiRows = @(
        @('AppSearch',$null,50),@('FindRelatedProducts',$null,60),@('LaunchConditions',$null,100),@('CostInitialize',$null,800),@('FileCost',$null,900),@('CostFinalize',$null,1000),
        @('WelcomeDlg','NOT Installed',1230),@('MaintenanceDlg','Installed',1231),
        @('ProgressDlg','NOT Installed OR REINSTALL OR REMOVE~="ALL"',1280),
        @('ExecuteAction','NOT Installed OR REINSTALL OR REMOVE~="ALL"',1300),
        @('FatalErrorDlg',$null,-3),@('UserExitDlg',$null,-2),@('ExitDialog',$null,-1)
    )
    if (-not $isFreshOnly) {
        # Full UI asks before LaunchConditions; reduced/basic/quiet installs cannot infer consent.
        $uiRows += ,@('BackupConsentDlg','UILevel=5 AND NOT Installed AND SPOLDER',80)
    }
    foreach ($row in $uiRows) { Add-MsiRow -Installer $installer -Database $database -Table 'InstallUISequence' -Columns @('Action','Condition','Sequence') -Values $row }

    $dialogs = @(
        @('WelcomeDlg',50,50,370,190,3,'ShadowPlayer Setup','CancelButton','CancelButton','CancelButton'),
        @('MaintenanceDlg',50,50,370,190,3,'ShadowPlayer Maintenance','RepairButton','RepairButton','CancelButton'),
        @('ProgressDlg',50,50,370,160,17,'ShadowPlayer Setup','CancelButton',$null,'CancelButton'),
        @('ExitDialog',50,50,370,190,3,'ShadowPlayer Setup','ExitButton','ExitButton','ExitButton'),
        @('UserExitDlg',50,50,370,150,3,'Setup cancelled','CancelOk','CancelOk','CancelOk'),
        @('FatalErrorDlg',50,50,370,150,3,'Setup failed','ErrorOk','ErrorOk','ErrorOk'),
        @('ErrorDialog',50,50,450,150,65539,'ShadowPlayer Setup Error','ErrorText','ErrorOk','ErrorCancel')
    )
    if (-not $isFreshOnly) {
        $dialogs += ,@('BackupConsentDlg',50,50,370,190,3,'ShadowPlayer Upgrade','CancelButton','CancelButton','CancelButton')
    }
    foreach ($row in $dialogs) { Add-MsiRow -Installer $installer -Database $database -Table 'Dialog' -Columns @('Dialog','HCentering','VCentering','Width','Height','Attributes','Title','Control_First','Control_Default','Control_Cancel') -Values $row }
    $controls = @(
        @('WelcomeDlg','WelcomeText','Text',20,20,330,100,3,$null,'This installs ShadowPlayer Snapshot v1.1.1 for this Windows user. Back up any data you want to keep before continuing. An eligible previous version will be replaced. Choose Cancel to leave it unchanged.',$null,$null),
        @('WelcomeDlg','InstallButton','PushButton',220,150,70,20,3,$null,'&Install','CancelButton',$null),
        @('WelcomeDlg','CancelButton','PushButton',300,150,55,20,3,$null,'Cancel','InstallButton',$null),
        @('MaintenanceDlg','MaintenanceText','Text',20,20,330,55,3,$null,'Choose repair or removal for this user installation.',$null,$null),
        @('MaintenanceDlg','RepairButton','PushButton',145,150,75,20,3,$null,'&Repair','RemoveButton',$null),
        @('MaintenanceDlg','RemoveButton','PushButton',230,150,65,20,3,$null,'&Remove','CancelButton',$null),
        @('MaintenanceDlg','CancelButton','PushButton',305,150,50,20,3,$null,'Cancel','RepairButton',$null),
        @('ProgressDlg','ProgressLabel','Text',20,20,330,20,3,$null,'Windows Installer is processing your request...',$null,$null),
        @('ProgressDlg','ProgressBar','ProgressBar',20,55,330,15,3,$null,$null,$null,$null),
        @('ProgressDlg','CancelButton','PushButton',300,115,55,20,3,$null,'Cancel','CancelButton',$null),
        @('ExitDialog','ExitText','Text',20,20,330,70,3,$null,'Setup completed.',$null,$null),
        @('ExitDialog','ExitButton','PushButton',300,150,55,20,3,$null,'&Close','ExitButton',$null),
        @('UserExitDlg','CancelText','Text',20,20,330,55,3,$null,'Setup was cancelled. No additional action is required.',$null,$null),
        @('UserExitDlg','CancelOk','PushButton',300,110,55,20,3,$null,'&Close','CancelOk',$null),
        @('FatalErrorDlg','ErrorText','Text',20,20,330,55,3,$null,'Setup could not complete. If an upgrade cannot verify or find the previous ShadowPlayer source, cancel and use the verified ShadowPlayer Setup EXE containing the recovery sources. For other failures, review the Windows Installer message and local log.',$null,$null),
        @('FatalErrorDlg','ErrorOk','PushButton',300,110,55,20,3,$null,'&Close','ErrorOk',$null),
        @('ErrorDialog','ErrorText','Text',20,20,410,72,3,$null,'Windows Installer reported an error. Review the message, then choose an action.',$null,$null),
        @('ErrorDialog','ErrorAbort','PushButton',20,105,55,24,3,$null,'&Abort',$null,$null),
        @('ErrorDialog','ErrorCancel','PushButton',78,105,55,24,3,$null,'Cancel',$null,$null),
        @('ErrorDialog','ErrorIgnore','PushButton',136,105,55,24,3,$null,'&Ignore',$null,$null),
        @('ErrorDialog','ErrorNo','PushButton',194,105,55,24,3,$null,'&No',$null,$null),
        @('ErrorDialog','ErrorOk','PushButton',252,105,55,24,3,$null,'&OK',$null,$null),
        @('ErrorDialog','ErrorRetry','PushButton',310,105,55,24,3,$null,'&Retry',$null,$null),
        @('ErrorDialog','ErrorYes','PushButton',368,105,55,24,3,$null,'&Yes',$null,$null)
    )
    if (-not $isFreshOnly) {
        $controls += ,@('BackupConsentDlg','BackupText','Text',20,20,330,100,3,$null,'An eligible previous version will be replaced. Back up any ShadowPlayer data you want to keep first. Choose Cancel to leave the previous version unchanged.',$null,$null)
        $controls += ,@('BackupConsentDlg','ContinueButton','PushButton',150,150,145,20,3,$null,'I backed up - &Continue','CancelButton',$null)
        $controls += ,@('BackupConsentDlg','CancelButton','PushButton',300,150,55,20,3,$null,'Cancel','ContinueButton',$null)
    }
    foreach ($row in $controls) { Add-MsiRow -Installer $installer -Database $database -Table 'Control' -Columns @('Dialog_','Control','Type','X','Y','Width','Height','Attributes','Property','Text','Control_Next','Help') -Values $row }
    $events = @(
        @('WelcomeDlg','InstallButton','EndDialog','Return','1',1),@('WelcomeDlg','CancelButton','EndDialog','Exit','1',1),
        @('MaintenanceDlg','RepairButton','[REINSTALL]','ALL','1',1),@('MaintenanceDlg','RepairButton','[REINSTALLMODE]','amus','1',2),@('MaintenanceDlg','RepairButton','EndDialog','Return','1',3),
        @('MaintenanceDlg','RemoveButton','[REMOVE]','ALL','1',1),@('MaintenanceDlg','RemoveButton','EndDialog','Return','1',2),@('MaintenanceDlg','CancelButton','EndDialog','Exit','1',1),
        @('ProgressDlg','CancelButton','EndDialog','Exit','1',1),@('ExitDialog','ExitButton','EndDialog','Return','1',1),
        @('UserExitDlg','CancelOk','EndDialog','Return','1',1),@('FatalErrorDlg','ErrorOk','EndDialog','Return','1',1),
        @('ErrorDialog','ErrorAbort','EndDialog','ErrorAbort','1',1),@('ErrorDialog','ErrorCancel','EndDialog','ErrorCancel','1',1),
        @('ErrorDialog','ErrorIgnore','EndDialog','ErrorIgnore','1',1),@('ErrorDialog','ErrorNo','EndDialog','ErrorNo','1',1),
        @('ErrorDialog','ErrorOk','EndDialog','ErrorOk','1',1),@('ErrorDialog','ErrorRetry','EndDialog','ErrorRetry','1',1),
        @('ErrorDialog','ErrorYes','EndDialog','ErrorYes','1',1)
    )
    if (-not $isFreshOnly) {
        # OpenAI-Codex_SourceCode01: Cancel is the default; only Continue records the acknowledgement.
        $events += ,@('BackupConsentDlg','ContinueButton','[SPBACKUPACK]','1','1',1)
        $events += ,@('BackupConsentDlg','ContinueButton','EndDialog','Return','1',2)
        $events += ,@('BackupConsentDlg','CancelButton','EndDialog','Exit','1',1)
    }
    foreach ($row in $events) { Add-MsiRow -Installer $installer -Database $database -Table 'ControlEvent' -Columns @('Dialog_','Control_','Event','Argument','Condition','Ordering') -Values $row }
    Add-MsiRow -Installer $installer -Database $database -Table 'EventMapping' -Columns @('Dialog_','Control_','Event','Attribute') -Values @('ProgressDlg','ProgressBar','SetProgress','Progress')

    Add-MsiStream -Installer $installer -Database $database -Name $cabinetName -Path $cabinetPath
    # OpenAI-Codex_BuildRecoveryAZ: Pass only the explicit backup acknowledgement to the preflight.
    $preflightTarget = if ($isFreshOnly) { $null } else { '--backup-ack=[SPBACKUPACK]' }
    Add-MsiRow -Installer $installer -Database $database -Table 'CustomAction' -Columns @('Action','Type','Source','Target') -Values @('ShadowPlayerPreflight',2,'ShadowPlayerPreflight',$preflightTarget)
    $binaryView = $database.OpenView('INSERT INTO `Binary` (`Name`, `Data`) VALUES (?, ?)')
    $binaryRecord = $installer.CreateRecord(2)
    try {
        $binaryRecord.StringData(1) = 'ShadowPlayerPreflight'
        $binaryRecord.SetStream(2, $preflightPath)
        [void]$binaryView.Execute($binaryRecord)
    }
    finally { Release-ComReference $binaryRecord; [void]$binaryView.Close(); Release-ComReference $binaryView }
    $summary = $database.SummaryInformation(20)
    $summary.Property(1) = 0
    $summary.Property(3) = $productName
    $summary.Property(4) = $manufacturer
    $summary.Property(6) = 'Per-user Windows x64 public beta candidate'
    $summary.Property(7) = $summaryTemplate
    $summary.Property(9) = $packageCode
    $summary.Property(14) = 500
    $summary.Property(15) = 10
    $summary.Persist()
    Release-ComReference $summary
    $summary = $null
    $database.Commit()
    Release-ComReference $database
    $database = $null
    [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($installer)
    $installer = $null

    $msiPath = Join-Path $stagedOutput $msiFileName
    [IO.File]::Copy($msiWorkPath, $msiPath, $false)
    $msiSha = Get-Sha256Hex -Path $msiPath

    $launcherSource = Join-Path $PSScriptRoot 'SetupLauncher.cs'
    if (-not (Test-Path -LiteralPath $launcherSource -PathType Leaf)) { throw 'SetupLauncher.cs is missing beside the builder.' }
    $source = [IO.File]::ReadAllText($launcherSource, [Text.Encoding]::UTF8)
    $launcherValues = [ordered]@{
        '@@EMBEDDED_MSI_SHA256@@' = $msiSha
        '@@CURRENT_MSI_PACKAGE_CODE@@' = $packageCode
    }
    if (-not $isFreshOnly) {
        $launcherValues.Add('@@LEGACY100_PACKAGE_CODE@@', $recoveryPackageCodes[0])
        $launcherValues.Add('@@LEGACY101_PACKAGE_CODE@@', $recoveryPackageCodes[1])
        $launcherValues.Add('@@LEGACY110_PACKAGE_CODE@@', $recoveryPackageCodes[2])
        Add-LegacyExecutableValues -Values $launcherValues -Executables $recoveryExecutables
        $recoveryOffsets = (Get-PreflightRecoveryOffsets -Path $preflightPath -Pins $recoveryPins).Offsets
        $preflightBytes = [IO.FileInfo]::new($preflightPath).Length
        $invariant = [Globalization.CultureInfo]::InvariantCulture
        $launcherValues.Add('@@RECOVERY_PREFLIGHT_SHA256@@', $preflightSha)
        $launcherValues.Add('@@RECOVERY_PREFLIGHT_BYTES@@', $preflightBytes.ToString($invariant))
        $launcherValues.Add('@@LEGACY100_RESOURCE_OFFSET@@', $recoveryOffsets[0].ToString($invariant))
        $launcherValues.Add('@@LEGACY101_RESOURCE_OFFSET@@', $recoveryOffsets[1].ToString($invariant))
        $launcherValues.Add('@@LEGACY110_RESOURCE_OFFSET@@', $recoveryOffsets[2].ToString($invariant))
    }
    $generatedSource = $source
    foreach ($entry in $launcherValues.GetEnumerator()) {
        $placeholder = '"' + $entry.Key + '"'
        if (([regex]::Matches($generatedSource, [regex]::Escape($placeholder))).Count -ne 1) {
            throw 'SetupLauncher.cs must contain exactly one occurrence of every MSI identity placeholder.'
        }
        $generatedSource = $generatedSource.Replace($placeholder, '"' + $entry.Value + '"')
    }
    $generatedPath = Join-Path $workRoot 'SetupLauncher.generated.cs'
    [IO.File]::WriteAllText($generatedPath, $generatedSource, [Text.UTF8Encoding]::new($false))
    $stubPath = Join-Path $workRoot 'SetupLauncher.stub.exe'
    $compilerModeArgs = @()
    if ($isFreshOnly) { $compilerModeArgs += '/define:FRESH_ONLY' }
    & $compiler /nologo /target:winexe /platform:x64 /optimize+ /warnaserror+ @compilerModeArgs "/out:$stubPath" /reference:System.dll /reference:System.Core.dll /reference:System.Security.dll /reference:System.Windows.Forms.dll $generatedPath | Out-Null
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $stubPath -PathType Leaf)) { throw ".NET Framework C# compiler failed with exit code $LASTEXITCODE." }

    $setupPath = Join-Path $stagedOutput $setupFileName
    $setupStream = [IO.File]::Open($setupPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try {
        foreach ($inputPath in @($stubPath,$msiPath)) {
            $inputStream = [IO.File]::OpenRead($inputPath)
            try { $inputStream.CopyTo($setupStream) }
            finally { $inputStream.Dispose() }
        }
        $writer = [IO.BinaryWriter]::new($setupStream, [Text.Encoding]::ASCII, $true)
        $writer.Write([long]([IO.FileInfo]::new($msiPath)).Length)
        $writer.Write([Convert]::FromHexString($msiSha))
        $writer.Write([Text.Encoding]::ASCII.GetBytes($footerMagic))
        $writer.Flush()
    }
    finally { $setupStream.Dispose() }

    if ($isFreshOnly) {
        & (Join-Path $PSScriptRoot 'Test-WindowsCandidatePackage.ps1') -PackageDirectory $stagedOutput -ManifestPath $manifest.FullPath -ExpectedManifestSha256 $manifest.Sha256 -FreshOnly
    }
    else {
        & (Join-Path $PSScriptRoot 'Test-WindowsCandidatePackage.ps1') -PackageDirectory $stagedOutput -ManifestPath $manifest.FullPath -ExpectedManifestSha256 $manifest.Sha256
    }
    if (Test-Path -LiteralPath $outputFullPath) { throw 'OutputDirectory appeared during the build; refusing to overwrite it.' }
    [IO.Directory]::Move($stagedOutput, $outputFullPath)
    $stageCreated = $false
    Write-Output "Built and verified: $msiFileName, $setupFileName"
}
finally {
    if ($null -ne $summary) { Release-ComReference $summary }
    if ($null -ne $database) { Release-ComReference $database }
    if ($null -ne $installer) { Release-ComReference $installer }
    if ($stageCreated -and (Test-Path -LiteralPath $stagedOutput -PathType Container)) { [IO.Directory]::Delete($stagedOutput, $true) }
    if ($workCreated -and (Test-Path -LiteralPath $workRoot -PathType Container)) { [IO.Directory]::Delete($workRoot, $true) }
}
