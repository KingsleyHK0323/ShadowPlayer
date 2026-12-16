param()

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

if (-not ('ShadowPlayerInstaller.WinTrust' -as [type])) {
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

namespace ShadowPlayerInstaller
{
    public static class WinTrust
    {
        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct WinTrustFileInfo
        {
            public uint cbStruct;
            public IntPtr pcwszFilePath;
            public IntPtr hFile;
            public IntPtr pgKnownSubject;
        }

        [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
        private struct WinTrustData
        {
            public uint cbStruct;
            public IntPtr pPolicyCallbackData;
            public IntPtr pSIPClientData;
            public uint dwUIChoice;
            public uint fdwRevocationChecks;
            public uint dwUnionChoice;
            public IntPtr pFile;
            public uint dwStateAction;
            public IntPtr hWVTStateData;
            public IntPtr pwszURLReference;
            public uint dwProvFlags;
            public uint dwUIContext;
        }

        [DllImport("wintrust.dll", ExactSpelling = true, PreserveSig = true)]
        private static extern int WinVerifyTrust(IntPtr hwnd, ref Guid action, IntPtr data);

        public static int VerifyFile(string path)
        {
            Guid action = new Guid("00AAC56B-CD44-11d0-8CC2-00C04FC295EE");
            IntPtr pathPointer = Marshal.StringToCoTaskMemUni(path);
            IntPtr fileInfoPointer = IntPtr.Zero;
            IntPtr dataPointer = IntPtr.Zero;

            try
            {
                WinTrustFileInfo fileInfo = new WinTrustFileInfo();
                fileInfo.cbStruct = (uint)Marshal.SizeOf(typeof(WinTrustFileInfo));
                fileInfo.pcwszFilePath = pathPointer;
                fileInfoPointer = Marshal.AllocHGlobal(Marshal.SizeOf(typeof(WinTrustFileInfo)));
                Marshal.StructureToPtr(fileInfo, fileInfoPointer, false);

                WinTrustData data = new WinTrustData();
                data.cbStruct = (uint)Marshal.SizeOf(typeof(WinTrustData));
                data.dwUIChoice = 2; // WTD_UI_NONE
                data.fdwRevocationChecks = 0; // WTD_REVOKE_NONE
                data.dwUnionChoice = 1; // WTD_CHOICE_FILE
                data.pFile = fileInfoPointer;
                data.dwStateAction = 0; // WTD_STATEACTION_IGNORE
                data.dwProvFlags = 0x00000100; // WTD_CACHE_ONLY_URL_RETRIEVAL
                dataPointer = Marshal.AllocHGlobal(Marshal.SizeOf(typeof(WinTrustData)));
                Marshal.StructureToPtr(data, dataPointer, false);

                return WinVerifyTrust(IntPtr.Zero, ref action, dataPointer);
            }
            finally
            {
                if (dataPointer != IntPtr.Zero) Marshal.FreeHGlobal(dataPointer);
                if (fileInfoPointer != IntPtr.Zero) Marshal.FreeHGlobal(fileInfoPointer);
                Marshal.FreeCoTaskMem(pathPointer);
            }
        }

        public static bool IsUntrustedRoot(int value) { return value == unchecked((int)0x800B0109); }
        public static bool IsSubjectNotTrusted(int value) { return value == unchecked((int)0x800B0004); }
    }
}
'@
}

function Get-RepositoryRoot {
    $directory = Get-Item -LiteralPath $PSScriptRoot
    while ($null -ne $directory) {
        $license = Join-Path $directory.FullName 'Source_Code\LICENSE'
        if (Test-Path -LiteralPath $license -PathType Leaf) {
            return $directory.FullName
        }
        $directory = $directory.Parent
    }
    throw 'Could not locate the repository root containing Source_Code/LICENSE.'
}

function Get-Sha256Hex {
    param([Parameter(Mandatory = $true)][string]$Path)
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToUpperInvariant()
}

function Release-ComReference {
    param([AllowNull()]$Value)
    if ($null -ne $Value -and [Runtime.InteropServices.Marshal]::IsComObject($Value)) {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($Value)
    }
}

function Get-CertificateSha256 {
    param([Parameter(Mandatory = $true)][System.Security.Cryptography.X509Certificates.X509Certificate2]$Certificate)
    $sha = [System.Security.Cryptography.SHA256]::Create()
    try {
        return ([BitConverter]::ToString($sha.ComputeHash($Certificate.RawData))).Replace('-', '')
    }
    finally {
        $sha.Dispose()
    }
}

function Test-NonExportableRsaKey {
    param([Parameter(Mandatory = $true)][System.Security.Cryptography.X509Certificates.X509Certificate2]$Certificate)
    $rsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPrivateKey($Certificate)
    if ($null -eq $rsa) { return $false }
    try {
        if ($rsa -is [System.Security.Cryptography.RSACng]) {
            return $rsa.Key.ExportPolicy -eq [System.Security.Cryptography.CngExportPolicies]::None
        }
        if ($rsa -is [System.Security.Cryptography.RSACryptoServiceProvider]) {
            return -not $rsa.CspKeyContainerInfo.Exportable
        }
        return $false
    }
    finally {
        $rsa.Dispose()
    }
}

function Add-MsiTable {
    param(
        [Parameter(Mandatory = $true)]$Database,
        [Parameter(Mandatory = $true)][string]$Definition
    )
    $view = $Database.OpenView($Definition)
    try { [void]$view.Execute() }
    finally {
        [void]$view.Close()
        Release-ComReference $view
    }
}

function Add-MsiRow {
    param(
        [Parameter(Mandatory = $true)]$Installer,
        [Parameter(Mandatory = $true)]$Database,
        [Parameter(Mandatory = $true)][string]$Table,
        [Parameter(Mandatory = $true)][string[]]$Columns,
        [Parameter(Mandatory = $true)][AllowNull()][AllowEmptyCollection()][object[]]$Values
    )

    if ($Columns.Count -ne $Values.Count) { throw "Column/value count mismatch for MSI table $Table." }
    $tableSql = '`' + $Table + '`'
    $columnSql = ($Columns | ForEach-Object { '`' + $_ + '`' }) -join ', '
    $placeholders = (1..$Columns.Count | ForEach-Object { '?' }) -join ', '
    $view = $Database.OpenView("INSERT INTO $tableSql ($columnSql) VALUES ($placeholders)")
    $record = $Installer.CreateRecord($Values.Count)
    try {
        for ($index = 0; $index -lt $Values.Count; $index++) {
            $value = $Values[$index]
            if ($null -eq $value) { continue }
            $field = $index + 1
            if ($value -is [byte] -or $value -is [int16] -or $value -is [int32] -or $value -is [int64]) {
                $record.IntegerData($field) = [int]$value
            }
            else {
                $record.StringData($field) = [string]$value
            }
        }
        [void]$view.Execute($record)
    }
    finally {
        Release-ComReference $record
        [void]$view.Close()
        Release-ComReference $view
    }
}

function Add-MsiStream {
    param(
        [Parameter(Mandatory = $true)]$Installer,
        [Parameter(Mandatory = $true)]$Database,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Path
    )
    $view = $Database.OpenView('SELECT `Name`, `Data` FROM `_Streams`')
    $record = $Installer.CreateRecord(2)
    try {
        [void]$view.Execute()
        $record.StringData(1) = $Name
        $record.SetStream(2, $Path)
        [void]$view.Modify(1, $record)
    }
    finally {
        Release-ComReference $record
        [void]$view.Close()
        Release-ComReference $view
    }
}

function Read-MsiTable {
    param(
        [Parameter(Mandatory = $true)]$Database,
        [Parameter(Mandatory = $true)][string]$Table,
        [Parameter(Mandatory = $true)][string[]]$Columns
    )
    $tableSql = '`' + $Table + '`'
    $columnSql = ($Columns | ForEach-Object { '`' + $_ + '`' }) -join ', '
    $view = $Database.OpenView("SELECT $columnSql FROM $tableSql")
    $rows = [System.Collections.Generic.List[object]]::new()
    try {
        [void]$view.Execute()
        while ($null -ne ($record = $view.Fetch())) {
            try {
                $row = [ordered]@{}
                for ($index = 0; $index -lt $Columns.Count; $index++) {
                    $field = $index + 1
                    $row[$Columns[$index]] = if ($record.IsNull($field)) { $null } else { $record.StringData($field) }
                }
                [void]$rows.Add([PSCustomObject]$row)
            }
            finally { Release-ComReference $record }
        }
    }
    finally {
        [void]$view.Close()
        Release-ComReference $view
    }
    return $rows.ToArray()
}

function Read-MsiSequence {
    param([Parameter(Mandatory = $true)]$Database)
    $view = $Database.OpenView('SELECT `Action`, `Sequence` FROM `InstallExecuteSequence`')
    $rows = [System.Collections.Generic.List[object]]::new()
    try {
        [void]$view.Execute()
        while ($null -ne ($record = $view.Fetch())) {
            try {
                [void]$rows.Add([PSCustomObject]@{
                    Action = $record.StringData(1)
                    Sequence = $record.IntegerData(2)
                })
            }
            finally { Release-ComReference $record }
        }
    }
    finally {
        [void]$view.Close()
        Release-ComReference $view
    }
    return $rows.ToArray()
}

function Export-MsiStream {
    param(
        [Parameter(Mandatory = $true)]$Database,
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$Destination
    )
    $view = $Database.OpenView('SELECT `Name`, `Data` FROM `_Streams` WHERE `Name` = ?')
    $query = $global:ShadowPlayerInstaller.CreateRecord(1)
    try {
        $query.StringData(1) = $Name
        [void]$view.Execute($query)
        $record = $view.Fetch()
        if ($null -eq $record) { throw "Embedded MSI stream '$Name' is missing." }
        $length = [int]$record.DataSize(2)
        if ($length -le 0) { throw "Embedded MSI stream '$Name' is empty." }
        $bytes = New-Object byte[] $length
        $offset = 0
        while ($offset -lt $length) {
            $requested = [Math]::Min(32768, $length - $offset)
            $chunk = $record.ReadStream(2, $requested, 1)
            if ([string]::IsNullOrEmpty($chunk)) { throw "Embedded MSI stream '$Name' ended unexpectedly." }
            if ($chunk.Length -gt $requested) { throw "Embedded MSI stream '$Name' returned an invalid chunk." }
            for ($index = 0; $index -lt $chunk.Length; $index++) {
                $bytes[$offset + $index] = [byte][char]$chunk[$index]
            }
            $offset += $chunk.Length
        }
        [System.IO.File]::WriteAllBytes($Destination, $bytes)
    }
    finally {
        Release-ComReference $record
        Release-ComReference $query
        [void]$view.Close()
        Release-ComReference $view
    }
}

function Assert-AuthenticodeSignature {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$ExpectedThumbprint
    )
    $signature = Get-AuthenticodeSignature -LiteralPath $Path
    if ($null -eq $signature.SignerCertificate) {
        throw "No Authenticode signer was found for '$([IO.Path]::GetFileName($Path))'."
    }
    if ($signature.SignerCertificate.Thumbprint -ne $ExpectedThumbprint) {
        throw "The Authenticode signer differs for '$([IO.Path]::GetFileName($Path))'."
    }
    if ($signature.Status -eq 'HashMismatch' -or $signature.Status -eq 'NotSigned') {
        throw "Authenticode verification failed for '$([IO.Path]::GetFileName($Path))' with status $($signature.Status)."
    }
    $winTrustResult = [ShadowPlayerInstaller.WinTrust]::VerifyFile($Path)
    $signatureAssessment = if ($winTrustResult -eq 0) {
        'Valid'
    }
    elseif ([ShadowPlayerInstaller.WinTrust]::IsUntrustedRoot($winTrustResult) -or [ShadowPlayerInstaller.WinTrust]::IsSubjectNotTrusted($winTrustResult)) {
        'UntrustedRoot'
    }
    else {
        $resultHex = '0x' + ([int]$winTrustResult).ToString('X8')
        throw "WinVerifyTrust rejected '$([IO.Path]::GetFileName($Path))' with $resultHex after signature/hash verification."
    }
    if ($null -ne $signature.TimeStamperCertificate) {
        throw "An unexpected timestamp was found on '$([IO.Path]::GetFileName($Path))'."
    }
    return [PSCustomObject]@{
        File = [IO.Path]::GetFileName($Path)
        Status = $signatureAssessment
        PowerShellStatus = [string]$signature.Status
        WinVerifyTrust = '0x' + ([int]$winTrustResult).ToString('X8')
        StatusMessage = [string]$signature.StatusMessage
        SignerThumbprint = [string]$signature.SignerCertificate.Thumbprint
        HasTimestamp = $false
    }
}

$repositoryRoot = Get-RepositoryRoot
$sourceRoot = Join-Path $repositoryRoot 'Source_Code\src\dotnet\ShadowPlayer.UiPreview'
$installerSource = Join-Path $repositoryRoot 'Source_Code\packaging\windows'
$releaseRoot = Join-Path $repositoryRoot 'Resource\Release-0.0.1'
$sourceExe = Join-Path $releaseRoot 'ShadowPlayer.exe'
$licensePath = Join-Path $repositoryRoot 'Source_Code\LICENSE'
$iconPath = Join-Path $sourceRoot 'assets\shadowplayer-app-icon.ico'
$finalMsi = Join-Path $releaseRoot 'ShadowPlayer_0.0.1_win_en-US.msi'
$finalSetup = Join-Path $releaseRoot 'ShadowPlayer_0.0.1_win-setup.exe'
$finalSums = Join-Path $releaseRoot 'SHA256SUMS.txt'

foreach ($requiredPath in @($sourceExe, $licensePath, $iconPath, (Join-Path $installerSource 'SetupLauncher.cs'), (Join-Path $installerSource 'SetupAssemblyInfo.cs'))) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) { throw "Required build input is missing: $requiredPath" }
}
if (-not (Test-Path -LiteralPath $releaseRoot -PathType Container)) { throw 'The release output directory is missing.' }
foreach ($outputPath in @($finalMsi, $finalSetup, $finalSums)) {
    if (Test-Path -LiteralPath $outputPath) { throw "Refusing to overwrite existing output: $outputPath" }
}

$sourceExeHashBefore = Get-Sha256Hex -Path $sourceExe
$matchingCertificates = @(Get-ChildItem -Path 'Cert:\CurrentUser\My' | Where-Object { $_.Subject -eq 'CN=KingsleyHK0323' })
if ($matchingCertificates.Count -ne 1) {
    throw 'Exactly one project signing certificate must exist in CurrentUser\My. Run New-SelfSigningCertificate.ps1 first if none exists.'
}
$certificate = $matchingCertificates[0]
if (-not $certificate.HasPrivateKey) { throw 'The project signing certificate has no private key.' }
if ((Get-Date) -lt $certificate.NotBefore -or (Get-Date) -gt $certificate.NotAfter) { throw 'The project signing certificate is outside its validity period.' }
if ($certificate.PublicKey.Oid.Value -ne '1.2.840.113549.1.1.1') { throw 'The project signing certificate is not RSA.' }
if ($certificate.SignatureAlgorithm.Value -ne '1.2.840.113549.1.1.11') { throw 'The project signing certificate is not signed with SHA-256 and RSA.' }
if (-not (Test-NonExportableRsaKey -Certificate $certificate)) { throw 'The project signing private key is not confirmed non-exportable.' }
$publicRsa = [System.Security.Cryptography.X509Certificates.RSACertificateExtensions]::GetRSAPublicKey($certificate)
if ($null -eq $publicRsa) { throw 'The project signing certificate has no RSA public key.' }
try { if ($publicRsa.KeySize -lt 3072) { throw 'The project signing RSA key is shorter than 3072 bits.' } }
finally { $publicRsa.Dispose() }
$codeSigningEku = @($certificate.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.37' } | ForEach-Object { $_.Format($false) }) -join ';'
if ($codeSigningEku -notmatch '1\.3\.6\.1\.5\.5\.7\.3\.3|Code Signing') { throw 'The project signing certificate lacks the code-signing enhanced key usage.' }
$certificateFingerprint = Get-CertificateSha256 -Certificate $certificate
$trustedThumbprint = $certificate.Thumbprint
$trustStores = @('Cert:\CurrentUser\Root', 'Cert:\CurrentUser\TrustedPublisher', 'Cert:\CurrentUser\TrustedPeople', 'Cert:\LocalMachine\Root', 'Cert:\LocalMachine\TrustedPublisher', 'Cert:\LocalMachine\TrustedPeople')
foreach ($store in $trustStores) {
    if (Get-ChildItem -Path $store -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $trustedThumbprint }) {
        throw 'The project signing certificate is already present in a trust store; refusing to proceed.'
    }
}

$windowsRoot = $env:WINDIR
$makecab = Join-Path $windowsRoot 'System32\makecab.exe'
$expand = Join-Path $windowsRoot 'System32\expand.exe'
$compilerCandidates = @(
    (Join-Path $windowsRoot 'Microsoft.NET\Framework\v4.0.30319\csc.exe'),
    (Join-Path $windowsRoot 'Microsoft.NET\Framework64\v4.0.30319\csc.exe')
)
$compiler = $compilerCandidates | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (-not (Test-Path -LiteralPath $makecab -PathType Leaf)) { throw 'Windows makecab.exe is unavailable.' }
if (-not (Test-Path -LiteralPath $expand -PathType Leaf)) { throw 'Windows expand.exe is unavailable.' }
if (-not $compiler) { throw 'The .NET Framework C# compiler is unavailable.' }

$workName = 'installer-work-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [Guid]::NewGuid().ToString('N')
$workRoot = Join-Path $releaseRoot $workName
[void][IO.Directory]::CreateDirectory($workRoot)
$payloadRoot = Join-Path $workRoot 'payload'
$cabRoot = Join-Path $workRoot 'cab'
$extractRoot = Join-Path $workRoot 'cab-extracted'
[void][IO.Directory]::CreateDirectory($payloadRoot)
[void][IO.Directory]::CreateDirectory($cabRoot)
[void][IO.Directory]::CreateDirectory($extractRoot)

$workingExe = Join-Path $payloadRoot 'ShadowPlayer.exe'
$workingLicense = Join-Path $payloadRoot 'LICENSE'
Copy-Item -LiteralPath $sourceExe -Destination $workingExe
Copy-Item -LiteralPath $licensePath -Destination $workingLicense

$appSignatureResult = Set-AuthenticodeSignature -LiteralPath $workingExe -Certificate $certificate -HashAlgorithm SHA256 -ErrorAction Stop
$appSignature = Assert-AuthenticodeSignature -Path $workingExe -ExpectedThumbprint $certificate.Thumbprint

$definitionFile = Join-Path $cabRoot 'ShadowPlayer.ddf'
$cabinetDefinition = @(
    '.OPTION EXPLICIT',
    '.Set CabinetNameTemplate=ShadowPlayer.cab',
    '.Set DiskDirectoryTemplate=.',
    '.Set CompressionType=MSZIP',
    '.Set MaxDiskSize=0',
    '.Set Cabinet=ON',
    '.Set Compress=ON',
    ('"{0}" "ShadowPlayerExe"' -f $workingExe),
    ('"{0}" "LicenseFile"' -f $workingLicense)
)
[IO.File]::WriteAllLines($definitionFile, $cabinetDefinition, [Text.Encoding]::ASCII)
Push-Location -LiteralPath $cabRoot
try {
    & $makecab /F $definitionFile
    if ($LASTEXITCODE -ne 0) { throw "makecab.exe failed with exit code $LASTEXITCODE." }
}
finally {
    Pop-Location
}
$cabinetPath = Get-ChildItem -LiteralPath $cabRoot -Filter 'ShadowPlayer.cab' -File -Recurse | Select-Object -First 1 -ExpandProperty FullName
if (-not $cabinetPath) { throw 'makecab.exe did not produce ShadowPlayer.cab.' }

$installer = New-Object -ComObject WindowsInstaller.Installer
$global:ShadowPlayerInstaller = $installer
$msiWorkPath = Join-Path $workRoot 'ShadowPlayer_0.0.1_win_en-US.msi'
$database = $installer.OpenDatabase($msiWorkPath, 3)

$tableDefinitions = @(
    'CREATE TABLE `Property` (`Property` CHAR(72) NOT NULL, `Value` CHAR(0) NOT NULL PRIMARY KEY `Property`)',
    'CREATE TABLE `Directory` (`Directory` CHAR(72) NOT NULL, `Directory_Parent` CHAR(72), `DefaultDir` CHAR(255) NOT NULL PRIMARY KEY `Directory`)',
    'CREATE TABLE `Feature` (`Feature` CHAR(38) NOT NULL, `Feature_Parent` CHAR(38), `Title` CHAR(64), `Description` CHAR(255), `Display` SHORT, `Level` SHORT NOT NULL, `Directory_` CHAR(72), `Attributes` SHORT NOT NULL PRIMARY KEY `Feature`)',
    'CREATE TABLE `Component` (`Component` CHAR(72) NOT NULL, `ComponentId` CHAR(38), `Directory_` CHAR(72) NOT NULL, `Attributes` SHORT NOT NULL, `Condition` CHAR(255), `KeyPath` CHAR(72) PRIMARY KEY `Component`)',
    'CREATE TABLE `File` (`File` CHAR(72) NOT NULL, `Component_` CHAR(72) NOT NULL, `FileName` CHAR(255) NOT NULL, `FileSize` LONG NOT NULL, `Version` CHAR(72), `Language` CHAR(20), `Attributes` SHORT NOT NULL, `Sequence` SHORT NOT NULL PRIMARY KEY `File`)',
    'CREATE TABLE `Media` (`DiskId` SHORT NOT NULL, `LastSequence` LONG NOT NULL, `DiskPrompt` CHAR(64), `Cabinet` CHAR(255), `VolumeLabel` CHAR(32), `Source` CHAR(72) PRIMARY KEY `DiskId`)',
    'CREATE TABLE `FeatureComponents` (`Feature_` CHAR(38) NOT NULL, `Component_` CHAR(72) NOT NULL PRIMARY KEY `Feature_`, `Component_`)',
    'CREATE TABLE `Shortcut` (`Shortcut` CHAR(72) NOT NULL, `Directory_` CHAR(72) NOT NULL, `Name` CHAR(128) NOT NULL, `Component_` CHAR(72) NOT NULL, `Target` CHAR(72) NOT NULL, `Arguments` CHAR(255), `Description` CHAR(255), `Hotkey` SHORT, `Icon_` CHAR(72), `IconIndex` SHORT, `ShowCmd` SHORT, `WkDir` CHAR(72), `DisplayResourceDLL` CHAR(255), `DisplayResourceId` LONG, `DescriptionResourceDLL` CHAR(255), `DescriptionResourceId` LONG PRIMARY KEY `Shortcut`)',
    'CREATE TABLE `CreateFolder` (`Directory_` CHAR(72) NOT NULL, `Component_` CHAR(72) NOT NULL PRIMARY KEY `Directory_`, `Component_`)',
    'CREATE TABLE `InstallExecuteSequence` (`Action` CHAR(72) NOT NULL, `Condition` CHAR(255), `Sequence` SHORT NOT NULL PRIMARY KEY `Action`)',
    'CREATE TABLE `InstallUISequence` (`Action` CHAR(72) NOT NULL, `Condition` CHAR(255), `Sequence` SHORT NOT NULL PRIMARY KEY `Action`)',
    'CREATE TABLE `Dialog` (`Dialog` CHAR(72) NOT NULL, `HCentering` SHORT NOT NULL, `VCentering` SHORT NOT NULL, `Width` SHORT NOT NULL, `Height` SHORT NOT NULL, `Attributes` LONG, `Title` CHAR(64), `Control_First` CHAR(50) NOT NULL, `Control_Default` CHAR(50), `Control_Cancel` CHAR(50) PRIMARY KEY `Dialog`)',
    'CREATE TABLE `Control` (`Dialog_` CHAR(72) NOT NULL, `Control` CHAR(50) NOT NULL, `Type` CHAR(50) NOT NULL, `X` SHORT NOT NULL, `Y` SHORT NOT NULL, `Width` SHORT NOT NULL, `Height` SHORT NOT NULL, `Attributes` LONG NOT NULL, `Property` CHAR(72), `Text` CHAR(0), `Control_Next` CHAR(50), `Help` CHAR(0) PRIMARY KEY `Dialog_`, `Control`)',
    'CREATE TABLE `ControlEvent` (`Dialog_` CHAR(72) NOT NULL, `Control_` CHAR(50) NOT NULL, `Event` CHAR(50) NOT NULL, `Argument` CHAR(255) NOT NULL, `Condition` CHAR(255), `Ordering` SHORT PRIMARY KEY `Dialog_`, `Control_`, `Event`, `Argument`)',
    'CREATE TABLE `EventMapping` (`Dialog_` CHAR(72) NOT NULL, `Control_` CHAR(50) NOT NULL, `Event` CHAR(50) NOT NULL, `Attribute` CHAR(50) NOT NULL PRIMARY KEY `Dialog_`, `Control_`, `Event`)'
)
foreach ($definition in $tableDefinitions) { Add-MsiTable -Database $database -Definition $definition }

$productCode = '{8E911DB9-6A2E-4E28-9CC4-6E04A6F80401}'
$upgradeCode = '{F37F9AF7-5BCE-43D0-93D9-55DEB1EF0401}'
$packageCode = '{D693D2B9-90B6-4FBB-8FC2-68FDE7E30401}'
$appComponentId = '{F09BC728-38C1-47C6-BDC0-B4C4AF200401}'
$menuComponentId = '{64E415B5-C9C6-46AE-A7DA-DCA3A3060401}'
$featureId = 'MainFeature'
$appComponentIdKey = 'AppFilesComponent'
$menuComponentIdKey = 'StartMenuComponent'
$appFileKey = 'ShadowPlayerExe'
$licenseFileKey = 'LicenseFile'

$propertyRows = @(
    @('ProductCode', $productCode),
    @('ProductLanguage', '1033'),
    @('ProductName', 'ShadowPlayer 0.0.1 Public Beta'),
    @('ProductVersion', '0.0.1'),
    @('Manufacturer', 'KingsleyHK0323'),
    @('UpgradeCode', $upgradeCode),
    @('ARPCOMMENTS', 'UI-only preview; product features are not enabled.'),
    @('ARPNOREPAIR', '1'),
    @('ARPNOMODIFY', '1')
)
foreach ($row in $propertyRows) { Add-MsiRow -Installer $installer -Database $database -Table 'Property' -Columns @('Property','Value') -Values $row }

$directoryRows = @(
    @('TARGETDIR', $null, 'SourceDir'),
    @('LocalAppDataFolder', 'TARGETDIR', '.'),
    @('ProgramMenuFolder', 'TARGETDIR', '.'),
    @('APPFOLDER', 'LocalAppDataFolder', 'SHADOW~1|ShadowPlayer'),
    @('STARTMENUFOLDER', 'ProgramMenuFolder', 'SHADOW~1|ShadowPlayer')
)
foreach ($row in $directoryRows) { Add-MsiRow -Installer $installer -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir') -Values $row }

Add-MsiRow -Installer $installer -Database $database -Table 'Feature' -Columns @('Feature','Feature_Parent','Title','Description','Display','Level','Directory_','Attributes') -Values @($featureId,$null,'ShadowPlayer','UI-only desktop preview',1,1,'APPFOLDER',0)
Add-MsiRow -Installer $installer -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','Condition','KeyPath') -Values @($appComponentIdKey,$appComponentId,'APPFOLDER',0,$null,$appFileKey)
Add-MsiRow -Installer $installer -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','Condition','KeyPath') -Values @($menuComponentIdKey,$menuComponentId,'STARTMENUFOLDER',0,$null,$null)
Add-MsiRow -Installer $installer -Database $database -Table 'File' -Columns @('File','Component_','FileName','FileSize','Version','Language','Attributes','Sequence') -Values @($appFileKey,$appComponentIdKey,'SHADOW~1.EXE|ShadowPlayer.exe',(Get-Item -LiteralPath $workingExe).Length,'0.0.1.0','1033',8,1)
Add-MsiRow -Installer $installer -Database $database -Table 'File' -Columns @('File','Component_','FileName','FileSize','Version','Language','Attributes','Sequence') -Values @($licenseFileKey,$appComponentIdKey,'LICENSE',(Get-Item -LiteralPath $workingLicense).Length,$null,$null,8,2)
Add-MsiRow -Installer $installer -Database $database -Table 'FeatureComponents' -Columns @('Feature_','Component_') -Values @($featureId,$appComponentIdKey)
Add-MsiRow -Installer $installer -Database $database -Table 'FeatureComponents' -Columns @('Feature_','Component_') -Values @($featureId,$menuComponentIdKey)
Add-MsiRow -Installer $installer -Database $database -Table 'CreateFolder' -Columns @('Directory_','Component_') -Values @('APPFOLDER',$appComponentIdKey)
Add-MsiRow -Installer $installer -Database $database -Table 'CreateFolder' -Columns @('Directory_','Component_') -Values @('STARTMENUFOLDER',$menuComponentIdKey)
Add-MsiRow -Installer $installer -Database $database -Table 'Media' -Columns @('DiskId','LastSequence','DiskPrompt','Cabinet','VolumeLabel','Source') -Values @(1,2,$null,'#ShadowPlayer.cab',$null,$null)
Add-MsiRow -Installer $installer -Database $database -Table 'Shortcut' -Columns @('Shortcut','Directory_','Name','Component_','Target','Arguments','Description','Hotkey','Icon_','IconIndex','ShowCmd','WkDir','DisplayResourceDLL','DisplayResourceId','DescriptionResourceDLL','DescriptionResourceId') -Values @('ShadowPlayerStartMenu','STARTMENUFOLDER','ShadowPlayer',$menuComponentIdKey,'[#ShadowPlayerExe]',$null,'ShadowPlayer 0.0.1 UI-only preview',$null,$null,$null,1,'APPFOLDER',$null,$null,$null,$null)

$executeSequence = @(
    @('CostInitialize',$null,800),
    @('FileCost',$null,900),
    @('CostFinalize',$null,1000),
    @('InstallValidate',$null,1400),
    @('InstallInitialize',$null,1500),
    @('ProcessComponents',$null,1600),
    @('UnpublishComponents',$null,1700),
    @('UnpublishFeatures',$null,1800),
    @('RemoveShortcuts',$null,3200),
    @('RemoveFiles',$null,3500),
    @('RemoveFolders',$null,3600),
    @('CreateFolders',$null,3700),
    @('InstallFiles',$null,4000),
    @('CreateShortcuts',$null,4500),
    @('RegisterUser',$null,6000),
    @('RegisterProduct',$null,6100),
    @('PublishFeatures',$null,6300),
    @('PublishProduct',$null,6400),
    @('InstallFinalize',$null,6600)
)
foreach ($row in $executeSequence) { Add-MsiRow -Installer $installer -Database $database -Table 'InstallExecuteSequence' -Columns @('Action','Condition','Sequence') -Values $row }

$uiSequence = @(
    @('CostInitialize',$null,800),
    @('FileCost',$null,900),
    @('CostFinalize',$null,1000),
    @('WelcomeDlg','NOT Installed',1230),
    @('ProgressDlg',$null,1280),
    @('ExecuteAction',$null,1300),
    @('FatalErrorDlg',$null,-3),
    @('UserExitDlg',$null,-2),
    @('ExitDialog',$null,-1)
)
foreach ($row in $uiSequence) { Add-MsiRow -Installer $installer -Database $database -Table 'InstallUISequence' -Columns @('Action','Condition','Sequence') -Values $row }

$dialogRows = @(
    @('WelcomeDlg',50,50,370,190,3,'ShadowPlayer Setup','InstallButton','InstallButton','CancelButton'),
    @('ProgressDlg',50,50,370,160,17,'ShadowPlayer Setup','CancelButton',$null,'CancelButton'),
    @('ExitDialog',50,50,370,190,3,'ShadowPlayer Setup','ExitButton','ExitButton','ExitButton'),
    @('UserExitDlg',50,50,370,150,3,'Setup cancelled','CancelOk','CancelOk','CancelOk'),
    @('FatalErrorDlg',50,50,370,150,3,'Setup failed','ErrorOk','ErrorOk','ErrorOk')
)
foreach ($row in $dialogRows) { Add-MsiRow -Installer $installer -Database $database -Table 'Dialog' -Columns @('Dialog','HCentering','VCentering','Width','Height','Attributes','Title','Control_First','Control_Default','Control_Cancel') -Values $row }

$controlRows = @(
    @('WelcomeDlg','WelcomeText','Text',20,20,330,65,3,$null,'This setup installs the ShadowPlayer 0.0.1 Public Beta UI-only preview for the current Windows user.',$null,$null),
    @('WelcomeDlg','InstallButton','PushButton',220,150,70,20,3,$null,'&Install','CancelButton',$null),
    @('WelcomeDlg','CancelButton','PushButton',300,150,55,20,3,$null,'Cancel','InstallButton',$null),
    @('ProgressDlg','ProgressLabel','Text',20,20,330,20,3,$null,'Windows Installer is processing your request...',$null,$null),
    @('ProgressDlg','ProgressBar','ProgressBar',20,55,330,15,3,$null,$null,$null,$null),
    @('ProgressDlg','CancelButton','PushButton',300,115,55,20,3,$null,'Cancel','CancelButton',$null),
    @('ExitDialog','ExitText','Text',20,20,330,70,3,$null,'Setup completed.',$null,$null),
    @('ExitDialog','ExitButton','PushButton',300,150,55,20,3,$null,'&Close','ExitButton',$null),
    @('UserExitDlg','CancelText','Text',20,20,330,55,3,$null,'Setup was cancelled. No additional action is required.',$null,$null),
    @('UserExitDlg','CancelOk','PushButton',300,110,55,20,3,$null,'&Close','CancelOk',$null),
    @('FatalErrorDlg','ErrorText','Text',20,20,330,55,3,$null,'Setup could not complete. Review the Windows Installer message and try again.',$null,$null),
    @('FatalErrorDlg','ErrorOk','PushButton',300,110,55,20,3,$null,'&Close','ErrorOk',$null)
)
foreach ($row in $controlRows) { Add-MsiRow -Installer $installer -Database $database -Table 'Control' -Columns @('Dialog_','Control','Type','X','Y','Width','Height','Attributes','Property','Text','Control_Next','Help') -Values $row }

$controlEvents = @(
    @('WelcomeDlg','InstallButton','EndDialog','Return','1',1),
    @('WelcomeDlg','CancelButton','EndDialog','Exit','1',1),
    @('ProgressDlg','CancelButton','EndDialog','Exit','1',1),
    @('ExitDialog','ExitButton','EndDialog','Return','1',1),
    @('UserExitDlg','CancelOk','EndDialog','Return','1',1),
    @('FatalErrorDlg','ErrorOk','EndDialog','Return','1',1)
)
foreach ($row in $controlEvents) { Add-MsiRow -Installer $installer -Database $database -Table 'ControlEvent' -Columns @('Dialog_','Control_','Event','Argument','Condition','Ordering') -Values $row }
Add-MsiRow -Installer $installer -Database $database -Table 'EventMapping' -Columns @('Dialog_','Control_','Event','Attribute') -Values @('ProgressDlg','ProgressBar','SetProgress','Progress')

Add-MsiStream -Installer $installer -Database $database -Name 'ShadowPlayer.cab' -Path $cabinetPath

$summary = $database.SummaryInformation(20)
$summary.Property(3) = 'ShadowPlayer 0.0.1 Public Beta'
$summary.Property(4) = 'KingsleyHK0323'
$summary.Property(6) = 'Per-user UI-only preview installer'
$summary.Property(7) = 'Intel;1033'
$summary.Property(9) = $packageCode
$summary.Property(14) = 200
$summary.Property(15) = 10
$summary.Persist()
Release-ComReference $summary
$database.Commit()

$tableChecks = @{
    Property = @('Property','Value')
    Directory = @('Directory','Directory_Parent','DefaultDir')
    Feature = @('Feature','Level','Directory_')
    Component = @('Component','ComponentId','Directory_','KeyPath')
    File = @('File','Component_','FileName','FileSize','Sequence')
    Media = @('DiskId','LastSequence','Cabinet')
    FeatureComponents = @('Feature_','Component_')
    Shortcut = @('Shortcut','Directory_','Name','Component_','Target')
    CreateFolder = @('Directory_','Component_')
    InstallExecuteSequence = @('Action','Condition','Sequence')
    InstallUISequence = @('Action','Condition','Sequence')
    Dialog = @('Dialog','Title','Control_First','Control_Default','Control_Cancel')
    Control = @('Dialog_','Control','Type','Text','Control_Next')
    ControlEvent = @('Dialog_','Control_','Event','Argument')
    EventMapping = @('Dialog_','Control_','Event','Attribute')
}
foreach ($tableName in $tableChecks.Keys) {
    $rows = Read-MsiTable -Database $database -Table $tableName -Columns $tableChecks[$tableName]
    if ($rows.Count -eq 0) { throw "MSI table '$tableName' has no rows." }
}
$files = Read-MsiTable -Database $database -Table 'File' -Columns @('File','FileName','FileSize','Sequence')
if ($files.Count -ne 2) { throw 'The MSI must contain exactly the application executable and LICENSE.' }
if (-not ($files | Where-Object { $_.File -eq 'ShadowPlayerExe' -and $_.FileName -eq 'SHADOW~1.EXE|ShadowPlayer.exe' })) { throw 'The MSI executable entry or 8.3 filename mapping is missing.' }
if (-not ($files | Where-Object { $_.File -eq 'LicenseFile' -and $_.FileName -eq 'LICENSE' })) { throw 'The MSI license entry is missing.' }
$directories = Read-MsiTable -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir')
if (-not ($directories | Where-Object { $_.Directory -eq 'APPFOLDER' -and $_.Directory_Parent -eq 'LocalAppDataFolder' -and $_.DefaultDir -eq 'SHADOW~1|ShadowPlayer' })) { throw "The MSI does not target the current user's Local AppData folder with a valid short/long name mapping." }
if (-not ($directories | Where-Object { $_.Directory -eq 'STARTMENUFOLDER' -and $_.Directory_Parent -eq 'ProgramMenuFolder' -and $_.DefaultDir -eq 'SHADOW~1|ShadowPlayer' })) { throw 'The MSI Start Menu folder or its short/long name mapping is missing.' }
$properties = Read-MsiTable -Database $database -Table 'Property' -Columns @('Property','Value')
if ($properties | Where-Object { $_.Property -eq 'ALLUSERS' -or $_.Property -eq 'MSIINSTALLPERUSER' }) { throw 'The MSI must remain a fixed per-user package without machine-context switching properties.' }
$shortcuts = Read-MsiTable -Database $database -Table 'Shortcut' -Columns @('Shortcut','Directory_','Name','Component_','Target')
if ($shortcuts.Count -ne 1 -or $shortcuts[0].Target -ne '[#ShadowPlayerExe]') { throw 'The per-user Start Menu shortcut did not validate.' }
$uiActions = Read-MsiTable -Database $database -Table 'InstallUISequence' -Columns @('Action','Sequence')
if (-not ($uiActions | Where-Object { $_.Action -eq 'WelcomeDlg' }) -or -not ($uiActions | Where-Object { $_.Action -eq 'ProgressDlg' }) -or -not ($uiActions | Where-Object { $_.Action -eq 'ExecuteAction' })) { throw 'The standard interactive MSI UI sequence is incomplete.' }
$dialogs = Read-MsiTable -Database $database -Table 'Dialog' -Columns @('Dialog','Control_First')
$controls = Read-MsiTable -Database $database -Table 'Control' -Columns @('Dialog_','Control','Type','Text','Control_Next')
$focusCycles = @(
    @{ Dialog = 'WelcomeDlg'; First = 'InstallButton'; Controls = @('InstallButton','CancelButton') },
    @{ Dialog = 'ProgressDlg'; First = 'CancelButton'; Controls = @('CancelButton') },
    @{ Dialog = 'ExitDialog'; First = 'ExitButton'; Controls = @('ExitButton') },
    @{ Dialog = 'UserExitDlg'; First = 'CancelOk'; Controls = @('CancelOk') },
    @{ Dialog = 'FatalErrorDlg'; First = 'ErrorOk'; Controls = @('ErrorOk') }
)
foreach ($cycle in $focusCycles) {
    $dialog = $dialogs | Where-Object { $_.Dialog -eq $cycle.Dialog } | Select-Object -First 1
    if ($null -eq $dialog -or $dialog.Control_First -ne $cycle.First) { throw "The MSI focus start is invalid for '$($cycle.Dialog)' dialog." }
    for ($index = 0; $index -lt $cycle.Controls.Count; $index++) {
        $controlName = $cycle.Controls[$index]
        $nextName = $cycle.Controls[($index + 1) % $cycle.Controls.Count]
        $control = $controls | Where-Object { $_.Dialog_ -eq $cycle.Dialog -and $_.Control -eq $controlName } | Select-Object -First 1
        if ($null -eq $control -or $control.Control_Next -ne $nextName) { throw "The MSI focus cycle is not closed for '$($cycle.Dialog)' control '$controlName'." }
    }
}
if ($controls | Where-Object { $_.Type -in @('Text','ProgressBar') -and -not [string]::IsNullOrEmpty($_.Control_Next) }) { throw 'Static text and progress-bar controls must not appear in the MSI tab order.' }
$exitText = $controls | Where-Object { $_.Dialog_ -eq 'ExitDialog' -and $_.Control -eq 'ExitText' } | Select-Object -First 1
$progressText = $controls | Where-Object { $_.Dialog_ -eq 'ProgressDlg' -and $_.Control -eq 'ProgressLabel' } | Select-Object -First 1
if ($null -eq $exitText -or $exitText.Text -ne 'Setup completed.') { throw 'The MSI completion dialog text is invalid.' }
if ($null -eq $progressText -or $progressText.Text -ne 'Windows Installer is processing your request...') { throw 'The MSI progress dialog text is invalid.' }
$executeRows = Read-MsiSequence -Database $database
if ($executeRows | Where-Object { $_.Action -eq 'UnpublishProduct' }) { throw 'UnpublishProduct is not a standard Windows Installer action.' }
$requiredRemovalOrder = @('InstallValidate','InstallInitialize','ProcessComponents','UnpublishComponents','UnpublishFeatures','RemoveShortcuts','RemoveFiles','RemoveFolders','InstallFinalize')
$actionByName = @{}
foreach ($row in $executeRows) { $actionByName[$row.Action] = $row.Sequence }
$previousSequence = -1
foreach ($actionName in $requiredRemovalOrder) {
    if (-not $actionByName.ContainsKey($actionName)) { throw "The MSI uninstall sequence is missing '$actionName'." }
    if ($actionByName[$actionName] -le $previousSequence) { throw "The MSI uninstall action '$actionName' is out of order." }
    $previousSequence = $actionByName[$actionName]
}

$cabFromDatabase = Join-Path $workRoot 'verified-embedded.cab'
Export-MsiStream -Database $database -Name 'ShadowPlayer.cab' -Destination $cabFromDatabase
if ((Get-Sha256Hex -Path $cabinetPath) -ne (Get-Sha256Hex -Path $cabFromDatabase)) { throw 'The embedded cabinet does not match the cabinet build output.' }
& $expand -F:* $cabFromDatabase $extractRoot
if ($LASTEXITCODE -ne 0) { throw "expand.exe failed with exit code $LASTEXITCODE." }
$extractedExe = Join-Path $extractRoot 'ShadowPlayerExe'
$extractedLicense = Join-Path $extractRoot 'LicenseFile'
if (-not (Test-Path -LiteralPath $extractedExe -PathType Leaf) -or -not (Test-Path -LiteralPath $extractedLicense -PathType Leaf)) { throw 'The embedded cabinet did not extract the File-table keyed files.' }
if ((Get-Sha256Hex -Path $workingExe) -ne (Get-Sha256Hex -Path $extractedExe)) { throw 'The MSI cabinet executable hash does not match the signed working copy.' }
if ((Get-Sha256Hex -Path $licensePath) -ne (Get-Sha256Hex -Path $extractedLicense)) { throw 'The MSI cabinet license hash does not match Source_Code/LICENSE.' }
Release-ComReference $database
$database = $null
[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($installer)
$global:ShadowPlayerInstaller = $null

$msiSignatureResult = Set-AuthenticodeSignature -LiteralPath $msiWorkPath -Certificate $certificate -HashAlgorithm SHA256 -ErrorAction Stop
$msiSignature = Assert-AuthenticodeSignature -Path $msiWorkPath -ExpectedThumbprint $certificate.Thumbprint
$msiHash = Get-Sha256Hex -Path $msiWorkPath

$signedMsiVerifier = New-Object -ComObject WindowsInstaller.Installer
$global:ShadowPlayerInstaller = $signedMsiVerifier
$signedMsiDatabase = $signedMsiVerifier.OpenDatabase($msiWorkPath, 0)
$signedSummary = $signedMsiDatabase.SummaryInformation(0)
if ([int]$signedSummary.Property(15) -ne 10) { throw 'The signed MSI does not declare compressed files and a per-user-compatible source image.' }
Release-ComReference $signedSummary
$signedFileRows = Read-MsiTable -Database $signedMsiDatabase -Table 'File' -Columns @('File','FileName','FileSize','Sequence')
if ($signedFileRows.Count -ne 2 -or -not ($signedFileRows | Where-Object { $_.File -eq 'ShadowPlayerExe' -and $_.FileName -eq 'SHADOW~1.EXE|ShadowPlayer.exe' }) -or -not ($signedFileRows | Where-Object { $_.File -eq 'LicenseFile' -and $_.FileName -eq 'LICENSE' })) { throw 'The signed MSI failed read-only File table verification.' }
$signedUiRows = Read-MsiTable -Database $signedMsiDatabase -Table 'InstallUISequence' -Columns @('Action','Sequence')
if (-not ($signedUiRows | Where-Object { $_.Action -eq 'WelcomeDlg' }) -or -not ($signedUiRows | Where-Object { $_.Action -eq 'ExecuteAction' })) { throw 'The signed MSI is missing its interactive UI sequence.' }
$signedCabinetCopy = Join-Path $workRoot 'verified-signed-msi.cab'
Export-MsiStream -Database $signedMsiDatabase -Name 'ShadowPlayer.cab' -Destination $signedCabinetCopy
if ((Get-Sha256Hex -Path $cabFromDatabase) -ne (Get-Sha256Hex -Path $signedCabinetCopy)) { throw 'The signed MSI cabinet stream changed during signing.' }
Release-ComReference $signedMsiDatabase
$signedMsiDatabase = $null
[void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($signedMsiVerifier)
$global:ShadowPlayerInstaller = $null

$launcherSource = Get-Content -LiteralPath (Join-Path $installerSource 'SetupLauncher.cs') -Raw
if (-not $launcherSource.Contains('__GENERATED_MSI_SHA256__')) { throw 'The MSI hash replacement marker is missing from SetupLauncher.cs.' }
$launcherSource = $launcherSource.Replace('__GENERATED_MSI_SHA256__', $msiHash)
$generatedLauncher = Join-Path $workRoot 'SetupLauncher.generated.cs'
[IO.File]::WriteAllText($generatedLauncher, $launcherSource, [Text.Encoding]::UTF8)
$setupWorkPath = Join-Path $workRoot 'ShadowPlayer_0.0.1_win-setup.exe'
$compilerResponse = Join-Path $workRoot 'SetupCompiler.rsp'
$cscArguments = @(
    '/nologo', '/target:winexe', '/platform:anycpu', '/optimize+',
    ('/out:"{0}"' -f $setupWorkPath),
    ('/win32icon:"{0}"' -f $iconPath),
    ('/resource:"{0}",ShadowPlayerInstaller.EmbeddedMsi' -f $msiWorkPath),
    '/reference:System.dll', '/reference:System.Windows.Forms.dll',
    ('"{0}"' -f $generatedLauncher),
    ('"{0}"' -f (Join-Path $installerSource 'SetupAssemblyInfo.cs'))
)
[IO.File]::WriteAllLines($compilerResponse, $cscArguments, [Text.Encoding]::UTF8)
& $compiler ('@' + $compilerResponse)
if ($LASTEXITCODE -ne 0) { throw "csc.exe failed with exit code $LASTEXITCODE." }

$setupSignatureResult = Set-AuthenticodeSignature -LiteralPath $setupWorkPath -Certificate $certificate -HashAlgorithm SHA256 -ErrorAction Stop
$setupSignature = Assert-AuthenticodeSignature -Path $setupWorkPath -ExpectedThumbprint $certificate.Thumbprint

$loadedSetup = [Reflection.Assembly]::Load([IO.File]::ReadAllBytes($setupWorkPath))
$embeddedResource = $loadedSetup.GetManifestResourceStream('ShadowPlayerInstaller.EmbeddedMsi')
if ($null -eq $embeddedResource) { throw 'The Setup EXE does not contain the MSI resource.' }
try {
    $embeddedCopy = Join-Path $workRoot 'verified-setup-embedded.msi'
    $destination = [IO.File]::Open($embeddedCopy,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try { $embeddedResource.CopyTo($destination); $destination.Flush($true) }
    finally { $destination.Dispose() }
}
finally {
    $embeddedResource.Dispose()
}
if ((Get-Item -LiteralPath $embeddedCopy).Length -ne (Get-Item -LiteralPath $msiWorkPath).Length) { throw 'The Setup EXE embedded MSI length does not match the signed MSI.' }
if ((Get-Sha256Hex -Path $embeddedCopy) -ne $msiHash) { throw 'The signed Setup EXE embedded MSI is not byte-identical to the signed MSI.' }

if ((Get-Sha256Hex -Path $sourceExe) -ne $sourceExeHashBefore) { throw 'The original ShadowPlayer.exe changed during packaging.' }

Move-Item -LiteralPath $msiWorkPath -Destination $finalMsi
Move-Item -LiteralPath $setupWorkPath -Destination $finalSetup
$msiFinalHash = Get-Sha256Hex -Path $finalMsi
$setupFinalHash = Get-Sha256Hex -Path $finalSetup
$finalMsiSignature = Assert-AuthenticodeSignature -Path $finalMsi -ExpectedThumbprint $certificate.Thumbprint
$finalSetupSignature = Assert-AuthenticodeSignature -Path $finalSetup -ExpectedThumbprint $certificate.Thumbprint
$sumLines = @(
    "$msiFinalHash  $(Split-Path $finalMsi -Leaf)",
    "$setupFinalHash  $(Split-Path $finalSetup -Leaf)"
)
[IO.File]::WriteAllLines($finalSums, $sumLines, [Text.Encoding]::ASCII)

if ((Get-Sha256Hex -Path $finalMsi) -ne $msiFinalHash -or (Get-Sha256Hex -Path $finalSetup) -ne $setupFinalHash) { throw 'A final artifact changed after checksums were recorded.' }
if ((Get-AuthenticodeSignature -LiteralPath $finalMsi).SignerCertificate.Thumbprint -ne $certificate.Thumbprint) { throw 'The final MSI signer changed after moving the artifact.' }
if ((Get-AuthenticodeSignature -LiteralPath $finalSetup).SignerCertificate.Thumbprint -ne $certificate.Thumbprint) { throw 'The final Setup EXE signer changed after moving the artifact.' }

[PSCustomObject]@{
    WorkDirectory = $workRoot
    SigningCertificateSha256 = $certificateFingerprint
    SigningCertificateThumbprint = $certificate.Thumbprint
    AppWorkingCopySignatureStatus = $appSignature.Status
    MsiSignatureStatus = $msiSignature.Status
    SetupSignatureStatus = $setupSignature.Status
    MsiPath = $finalMsi
    MsiSha256 = $msiFinalHash
    SetupPath = $finalSetup
    SetupSha256 = $setupFinalHash
    ChecksumsPath = $finalSums
    OriginalExeUnchanged = $true
    EmbeddedMsiMatchesSignedMsi = $true
    TimestampPresent = $false
    TrustStoreModified = $false
}

# OpenAI-Codex_layout_dotnet
