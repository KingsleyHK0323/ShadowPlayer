#Requires -Version 7.2
# OpenAI-Codex_WindowsGateBG: Merge fresh-only and rollback acceptance changes.
# OpenAI-Codex_FreshBG: Verify all fresh-only launch conditions and the current product identity.
# OpenAI-Codex_WindowsGateBE: Merge home-window and rollback evidence checks.
# OpenAI-Codex_HomeBE: Accept only the verified winit style variants.
# OpenAI-Codex_WindowsGateBD: Merge home-window and rollback evidence checks.
# OpenAI-Codex_HomeWindowBD: Verify the winit helper without accepting other windows.
# OpenAI-Codex_WindowsGateBC: Merge independent home-window and rollback acceptance changes.
# OpenAI-Codex_ReturningHomeAZ: classify hosted window and rollback failures without exposing identities.
# OpenAI-Codex_ReturningHomeAZ: verify the selected persistent source after a missing-source MSI upgrade.
# OpenAI-Codex
# OpenAI-Codex_Provider35: Verify Setup-based upgrades and persisted MSI sources without exposing paths.
# OpenAI-Codex_SourceCode01: Verify both published upgrade baselines for Snapshot v1.1.0.
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_SourceCode03: Verify Snapshot 1.1.1 upgrades from the pinned 1.1.0 release.
# OpenAI-Codex_SourceCode03: Verify the installed native desktop, engine and Practice.
# OpenAI-Codex_RejectModifiedBaseline: verify hosted pre-transaction executable refusal.
# OpenAI-Codex_SourceCode03: verify ownership of newly created synthetic fixtures.
# Verify the installed main window in a separate synthetic profile on fresh installs.
# OpenAI-Codex_InstalledFlow: verify the installed journey only in the fresh hosted job.
# OpenAI-Codex_SourceCode02_VideoPackWindows
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ArtifactDirectory,
    [Parameter(Mandatory = $true)][ValidateSet('msi','exe')][string]$Kind,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$MsiSha256,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$SetupSha256,
    [ValidateSet('fresh','upgrade','setup-upgrade','snapshot-upgrade','snapshot-setup-upgrade','missing-source-upgrade','snapshot-missing-source-upgrade','v110-upgrade','v110-missing-source-upgrade','v110-setup-upgrade','v110-rollback')][string]$Scenario = 'fresh',
    [string]$PreviousMsiPath,
    [string]$PreviousSetupPath
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Import-Module ([IO.Path]::Combine($PSScriptRoot, 'WindowsCandidate.MsiTools.psm1')) -Force -ErrorAction Stop
$expectedProductCode = '{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}'
$expectedUpgradeCode = '{4A5315AC-1648-50E0-A775-EA9B27AE5C70}'
$expectedVersion = '1.1.1'
$expectedPeVersion = '1.1.1.0'
$publishedBaselines = @{
    '1.0.0' = @{
        ProductCode = '{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}'
        ProductName = 'ShadowPlayer 1.0.0 Public Beta'
        MsiName = 'ShadowPlayer_1.0.0_x64_en-US.msi'
        MsiLength = 27602944
        MsiSha256 = 'bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35'
        SetupName = 'ShadowPlayer_1.0.0_x64-setup.exe'
        SetupLength = 27617336
        SetupSha256 = '85894309e4244f8976af1a026dfc6efa164a10418754e9962e114c7aa349d245'
    }
    # OpenAI-Codex_SourceCode03: Pin the published 1.1.0 fresh-only artifacts.
    '1.1.0' = @{
        ProductCode = '{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}'
        ProductName = 'ShadowPlayer'
        MsiName = 'ShadowPlayer_1.1.0_x64_en-US.msi'
        MsiLength = 28753920
        MsiSha256 = 'a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9'
        SetupName = 'ShadowPlayer_1.1.0_x64-setup.exe'
        SetupLength = 28777528
        SetupSha256 = '36d4ef2cc40eefc25857ba4d3e9e766bce9d10028e237127c135195718f9439a'
    }
    '1.0.1' = @{
        ProductCode = '{88286D65-1B19-4DE5-9623-CD172180311A}'
        ProductName = 'ShadowPlayer'
        MsiName = 'ShadowPlayer_1.0.1_x64_en-US.msi'
        MsiLength = 27680768
        MsiSha256 = '9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8'
        SetupName = 'ShadowPlayer_1.0.1_x64-setup.exe'
        SetupLength = 27695672
        SetupSha256 = 'd0e5cdebc3a0130d2b78f1d5b6f29137c78591b635af154f9950ea52849a1355'
    }
}
$guardedProductCodes = @($expectedProductCode, $publishedBaselines['1.0.0'].ProductCode, $publishedBaselines['1.0.1'].ProductCode, $publishedBaselines['1.1.0'].ProductCode)
$registrationInteropSource = @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;

namespace ShadowPlayerBeta {
    // OpenAI-Codex_SourceCode03: set only the owner of newly created synthetic fixtures.
    public static class SyntheticFixtureOwner {
        [StructLayout(LayoutKind.Sequential)]
        private struct FileInformation {
            public uint Attributes, CreatedLow, CreatedHigh, AccessLow, AccessHigh, WriteLow, WriteHigh;
            public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr CreateFileW(string path, uint access, uint share, IntPtr security,
            uint disposition, uint flags, IntPtr template);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool GetFileInformationByHandle(IntPtr handle, out FileInformation info);
        [DllImport("advapi32.dll")]
        private static extern uint GetSecurityInfo(IntPtr handle, int type, uint flags, out IntPtr owner,
            IntPtr group, IntPtr dacl, IntPtr sacl, out IntPtr descriptor);
        [DllImport("advapi32.dll")]
        private static extern uint SetSecurityInfo(IntPtr handle, int type, uint flags, IntPtr owner,
            IntPtr group, IntPtr dacl, IntPtr sacl);
        [DllImport("advapi32.dll")] private static extern bool EqualSid(IntPtr first, IntPtr second);
        [DllImport("kernel32.dll")] private static extern IntPtr LocalFree(IntPtr memory);
        [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr handle);

        private static bool HasOwner(IntPtr handle, IntPtr expected) {
            IntPtr owner, descriptor;
            uint result = GetSecurityInfo(handle, 1, 1, out owner, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero, out descriptor);
            if (result != 0 || descriptor == IntPtr.Zero) throw new InvalidOperationException("Fixture owner query failed.");
            try { return owner != IntPtr.Zero && EqualSid(owner, expected); }
            finally { LocalFree(descriptor); }
        }

        // OpenAI-Codex_RejectModifiedBaseline: identify only the ordinary file held by this handle.
        public static string Identity(System.IO.FileStream stream) {
            FileInformation info;
            if (!GetFileInformationByHandle(stream.SafeFileHandle.DangerousGetHandle(), out info)
                || (info.Attributes & 0x410U) != 0 || info.Links != 1
                || (info.IndexHigh == 0 && info.IndexLow == 0))
                throw new InvalidOperationException("Hosted fixture file identity is unavailable.");
            return string.Format(System.Globalization.CultureInfo.InvariantCulture, "{0:X8}:{1:X8}:{2:X8}",
                info.Volume, info.IndexHigh, info.IndexLow);
        }

        // OpenAI-Codex_BeforeWindowsAR: hold ordinary synthetic directories without delete sharing.
        public static Microsoft.Win32.SafeHandles.SafeFileHandle OpenDirectoryLease(string path) {
            IntPtr handle = CreateFileW(path, 0x00020080U, 3, IntPtr.Zero, 3, 0x02200000U, IntPtr.Zero);
            if (handle == new IntPtr(-1)) throw new InvalidOperationException("Fixture directory could not be locked.");
            var result = new Microsoft.Win32.SafeHandles.SafeFileHandle(handle, true);
            try { DirectoryIdentity(result); return result; }
            catch { result.Dispose(); throw; }
        }
        public static string DirectoryIdentity(Microsoft.Win32.SafeHandles.SafeFileHandle handle) {
            FileInformation info;
            if (handle.IsInvalid || !GetFileInformationByHandle(handle.DangerousGetHandle(), out info)
                || (info.Attributes & 0x400U) != 0 || (info.Attributes & 0x10U) == 0
                || (info.IndexHigh == 0 && info.IndexLow == 0))
                throw new InvalidOperationException("Fixture directory identity is unavailable.");
            return string.Format(System.Globalization.CultureInfo.InvariantCulture, "{0:X8}:{1:X8}:{2:X8}",
                info.Volume, info.IndexHigh, info.IndexLow);
        }
        public static void SetAndVerify(string path, bool directory) {
            using (var identity = System.Security.Principal.WindowsIdentity.GetCurrent()) {
                var sid = identity.User;
                if (sid == null) throw new InvalidOperationException("Fixture owner identity is unavailable.");
                byte[] bytes = new byte[sid.BinaryLength];
                sid.GetBinaryForm(bytes, 0);
                var pinned = GCHandle.Alloc(bytes, GCHandleType.Pinned);
                try {
                    uint flags = 0x00200000U | (directory ? 0x02000000U : 0U);
                    IntPtr handle = CreateFileW(path, 0x000A0080U, 3, IntPtr.Zero, 3, flags, IntPtr.Zero);
                    if (handle == new IntPtr(-1)) throw new InvalidOperationException("Fixture owner handle could not be opened.");
                    try {
                        FileInformation info;
                        if (!GetFileInformationByHandle(handle, out info) || (info.Attributes & 0x400U) != 0
                            || ((info.Attributes & 0x10U) != 0) != directory
                            || (!directory && info.Links != 1))
                            throw new InvalidOperationException("Fixture owner target is not an ordinary item.");
                        IntPtr expected = pinned.AddrOfPinnedObject();
                        if (!HasOwner(handle, expected)) {
                            if (SetSecurityInfo(handle, 1, 1, expected, IntPtr.Zero, IntPtr.Zero, IntPtr.Zero) != 0)
                                throw new InvalidOperationException("Fixture owner assignment failed.");
                        }
                        if (!HasOwner(handle, expected))
                            throw new InvalidOperationException("Fixture owner did not match the current token.");
                    } finally { CloseHandle(handle); }
                } finally { pinned.Free(); }
            }
        }
    }

    public sealed class MsiProductQueryResult {
        public uint ErrorCode { get; private set; }
        public string Value { get; private set; }

        public MsiProductQueryResult(uint errorCode, string value) {
            ErrorCode = errorCode;
            Value = value;
        }
    }

    public static class CurrentUserMsiRegistration {
        private const string CandidateProductCode = "{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}";
        private const string Previous110ProductCode = "{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}";
        private const string Previous100ProductCode = "{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}";
        private const string Previous101ProductCode = "{88286D65-1B19-4DE5-9623-CD172180311A}";
        private const uint UserUnmanagedContext = 2;
        private const uint ErrorSuccess = 0;
        private const uint ErrorUnknownProduct = 1605;
        private const int BufferCapacity = 32768;

        [DllImport("msi.dll", EntryPoint = "MsiGetProductInfoExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint MsiGetProductInfoExW(
            string productCode,
            string userSid,
            uint context,
            string property,
            StringBuilder valueBuffer,
            ref uint valueLength);

        [DllImport("msi.dll", EntryPoint = "MsiEnumRelatedProductsW", CharSet = CharSet.Unicode, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint MsiEnumRelatedProductsW(string upgradeCode, uint reserved, uint index, StringBuilder productCode);

        // OpenAI-Codex_SourceCode03: reject ambiguous related-product state in the hosted fixture.
        public static string SingleRelatedProduct() {
            const string upgradeCode = "{4A5315AC-1648-50E0-A775-EA9B27AE5C70}";
            var first = new StringBuilder(39);
            uint result = MsiEnumRelatedProductsW(upgradeCode, 0, 0, first);
            if (result == 259) return null;
            if (result != 0 || MsiEnumRelatedProductsW(upgradeCode, 0, 1, new StringBuilder(39)) != 259)
                throw new InvalidOperationException("Related product enumeration is ambiguous or unavailable.");
            Guid code;
            if (!Guid.TryParseExact(first.ToString(), "B", out code))
                throw new InvalidOperationException("Related product identity is invalid.");
            return code.ToString("B").ToUpperInvariant();
        }
        // OpenAI-Codex_SC02: Query only the pinned 1.0.0 product in the requested context.
        [DllImport("msi.dll", EntryPoint = "MsiEnumProductsExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern uint MsiEnumProductsExW(
            string productCode, string userSid, uint context, uint index, StringBuilder installedProductCode,
            out uint installedContext, StringBuilder sid, ref uint sidLength);

        public static uint QueryPrevious100Context(int scope) {
            uint context;
            string userSid;
            switch (scope) {
                case 0: context = 4; userSid = null; break;
                case 1: context = 3; userSid = null; break;
                case 2: context = 3; userSid = "S-1-1-0"; break;
                default: throw new ArgumentOutOfRangeException("scope");
            }
            var product = new StringBuilder(39);
            var sid = new StringBuilder(BufferCapacity);
            uint sidLength = (uint)sid.Capacity;
            uint installedContext;
            return MsiEnumProductsExW(Previous100ProductCode, userSid, context, 0, product,
                out installedContext, sid, ref sidLength);
        }
        public static MsiProductQueryResult Query(string productCode, string property) {
            if ((!String.Equals(productCode, CandidateProductCode, StringComparison.Ordinal) &&
                 !String.Equals(productCode, Previous110ProductCode, StringComparison.Ordinal) &&
                 !String.Equals(productCode, Previous100ProductCode, StringComparison.Ordinal) &&
                 !String.Equals(productCode, Previous101ProductCode, StringComparison.Ordinal)) ||
                (!String.Equals(property, "State", StringComparison.Ordinal) &&
                !String.Equals(property, "InstalledProductName", StringComparison.Ordinal) &&
                !String.Equals(property, "VersionString", StringComparison.Ordinal) &&
                !String.Equals(property, "Publisher", StringComparison.Ordinal) &&
                !String.Equals(property, "InstallSource", StringComparison.Ordinal) &&
                !String.Equals(property, "LocalPackage", StringComparison.Ordinal))) {
                throw new InvalidOperationException("The requested Windows Installer property is not allowlisted.");
            }

            StringBuilder valueBuffer = new StringBuilder(BufferCapacity);
            uint valueLength = (uint)BufferCapacity;
            uint errorCode = MsiGetProductInfoExW(productCode, null, UserUnmanagedContext, property, valueBuffer, ref valueLength);
            if (errorCode == ErrorUnknownProduct) {
                return new MsiProductQueryResult(errorCode, null);
            }
            if (errorCode != ErrorSuccess || valueLength >= BufferCapacity || valueLength != (uint)valueBuffer.Length) {
                throw new InvalidOperationException("Windows Installer returned an invalid or unavailable product property.");
            }

            return new MsiProductQueryResult(errorCode, valueBuffer.ToString());
        }
    }
    // OpenAI-Codex_InstallerCheckAV: Drain stderr while retaining only a bounded fixed record.
    public sealed class SetupCheckSink : System.IO.Stream {
        private readonly byte[] data = new byte[96];
        private int used;
        private bool overflow;
        public int Phase { get; private set; }
        public uint ResultCode { get; private set; }
        // OpenAI-Codex_SC02: Compare the complete bounded byte stream without exposing it.
        public bool IsEmpty { get { return !overflow && used == 0; } }
        public bool MatchesOnly(string expected) {
            if (overflow || expected == null) { return false; }
            byte[] prefix = System.Text.Encoding.ASCII.GetBytes(expected);
            if (used != prefix.Length + 1 && used != prefix.Length + 2) { return false; }
            for (int i = 0; i < prefix.Length; i++) {
                if (data[i] != prefix[i]) { return false; }
            }
            return used == prefix.Length + 1
                ? data[prefix.Length] == 10
                : data[prefix.Length] == 13 && data[prefix.Length + 1] == 10;
        }
        public override bool CanRead { get { return false; } }
        public override bool CanSeek { get { return false; } }
        public override bool CanWrite { get { return true; } }
        public override long Length { get { throw new NotSupportedException(); } }
        public override long Position {
            get { throw new NotSupportedException(); }
            set { throw new NotSupportedException(); }
        }
        public override void Flush() { }
        public override int Read(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
        public override long Seek(long offset, System.IO.SeekOrigin origin) { throw new NotSupportedException(); }
        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) {
            if (overflow) { return; }
            if (count > data.Length - used) { overflow = true; return; }
            Buffer.BlockCopy(buffer, offset, data, used, count);
            used += count;
        }
        // OpenAI-Codex_InstallerCheckAV: Exercise only synthetic bounded records.
        public static bool VerifySynthetic() {
            return Accepts("SP_SETUP_CHECK_V1:1:0\n")
                && Accepts("SP_SETUP_CHECK_V1:99:4294967295\r\n")
                && !Accepts("SP_SETUP_CHECK_V1:0:0\n")
                && !Accepts("SP_SETUP_CHECK_V1:100:0\n")
                && !Accepts("SP_SETUP_CHECK_V1:01:0\n")
                && !Accepts("SP_SETUP_CHECK_V1:1:00\n")
                && !Accepts("SP_SETUP_CHECK_V1:1:4294967296\n")
                && !Accepts("SP_SETUP_CHECK_V1:1:0\nextra\n")
                && !Accepts(new string('x', 97));
        }
        private static bool Accepts(string text) {
            byte[] bytes = System.Text.Encoding.ASCII.GetBytes(text);
            using (var sink = new SetupCheckSink()) {
                sink.Write(bytes, 0, bytes.Length);
                return sink.Complete();
            }
        }
        private bool Number(ref int pos, int end, out uint value) {
            value = 0;
            int start = pos;
            while (pos < end && data[pos] >= 48 && data[pos] <= 57) {
                uint digit = (uint)(data[pos] - 48);
                if (value > (uint.MaxValue - digit) / 10) { return false; }
                value = value * 10 + digit;
                pos++;
            }
            return pos > start && (pos == start + 1 || data[start] != 48);
        }
        public bool Complete() {
            Phase = 0;
            ResultCode = 0;
            if (overflow || used == 0 || data[used - 1] != 10) { return false; }
            int end = used - 1;
            if (end > 0 && data[end - 1] == 13) { end--; }
            const string prefix = "SP_SETUP_CHECK_V1:";
            if (end <= prefix.Length) { return false; }
            for (int i = 0; i < prefix.Length; i++) {
                if (data[i] != (byte)prefix[i]) { return false; }
            }
            int pos = prefix.Length;
            uint phase, result;
            if (!Number(ref pos, end, out phase) || phase < 1 || phase > 99
                || pos >= end || data[pos++] != 58
                || !Number(ref pos, end, out result) || pos != end) { return false; }
            Phase = (int)phase;
            ResultCode = result;
            return true;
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
    param([Parameter(Mandatory = $true)][string]$Path, [Text.Encoding]$LogEncoding = [Text.Encoding]::UTF8)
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
        $rollbackPattern = '^\s*' + $prefixPattern + '(?:RollbackInfo\b|Rollback(?:\s+script)?\b|Executing\s+rollback\s+script\b|Doing\s+action:\s*Rollback(?:Info)?\b|Executing\s+op:\s*Rollback(?:Info)?\b|Executing\s+op:\s*Header\s*\([^)]*(?:,|\()\s*ScriptType\s*=\s*2\s*(?:,|\))|Executing\s+op:\s*ActionStart\s*\(\s*Name\s*=\s*Rollback(?:Info)?\b|Action\s+start\b.*?:\s*Rollback(?:Info)?\.)'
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
            $reader = [IO.StreamReader]::new($stream, $LogEncoding, $true)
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

# OpenAI-Codex_RejectModifiedBaseline: proofs are bounded and tied to an open ordinary file.
function Get-HostedBaselineFileProof {
    param([Parameter(Mandatory = $true)][string]$Path, [long]$MaximumLength = 536870912)
    Assert-NoReparseAncestors -Path $Path
    $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $hash = [Security.Cryptography.SHA256]::Create()
    try {
        $identity = [ShadowPlayerBeta.SyntheticFixtureOwner]::Identity($stream)
        $length = $stream.Length
        if ($length -lt 0 -or $length -gt $MaximumLength) { throw 'Hosted file exceeds the proof bound.' }
        $digest = [Convert]::ToHexString($hash.ComputeHash($stream)).ToLowerInvariant()
        Assert-NoReparseAncestors -Path $Path
        return [pscustomobject]@{ Identity = $identity; Length = $length; Sha256 = $digest }
    }
    finally { $hash.Dispose(); $stream.Dispose() }
}

function Get-HostedZeroDigest {
    param([Parameter(Mandatory = $true)][long]$Length)
    if ($Length -lt 0 -or $Length -gt 536870912) { throw 'Invalid synthetic length.' }
    $hash = [Security.Cryptography.IncrementalHash]::CreateHash([Security.Cryptography.HashAlgorithmName]::SHA256)
    $zeros = [byte[]]::new(65536)
    try {
        $remaining = $Length
        while ($remaining -gt 0) {
            $count = [int][Math]::Min([long]$zeros.Length, $remaining)
            $hash.AppendData($zeros, 0, $count)
            $remaining -= $count
        }
        return [Convert]::ToHexString($hash.GetHashAndReset()).ToLowerInvariant()
    }
    finally { $hash.Dispose() }
}

function Get-HostedSetupLogInventory {
    param([Parameter(Mandatory = $true)][string]$LogRoot)
    Assert-NoReparseAncestors -Path $LogRoot
    $inventory = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::Ordinal)
    if (-not (Test-Path -LiteralPath $LogRoot -PathType Container)) { return ,$inventory }
    $logs = @(Get-ChildItem -LiteralPath $LogRoot -Filter 'Setup-*.msi.log' -File -Force)
    if ($logs.Count -gt 256) { throw 'Hosted Setup log inventory exceeds the test bound.' }
    foreach ($log in $logs) {
        if ($log.Name -cnotmatch '^Setup-[0-9]{8}-[0-9]{6}-[0-9a-f]{32}\.msi\.log$') {
            throw 'Unexpected hosted Setup log name.'
        }
        $proof = Get-HostedBaselineFileProof -Path $log.FullName -MaximumLength 16777216
        $inventory.Add($log.Name, ('{0}:{1}:{2}' -f $proof.Identity,$proof.Length,$proof.Sha256))
    }
    return ,$inventory
}

function Assert-HostedRollbackBaseline {
    param([hashtable]$Baseline, [string]$Version, [string]$PackageCode, [string]$SourceDirectory,
        [string]$CachePath, [string]$CacheHash, [string]$InstallRoot, [object[]]$PayloadMap)
    Assert-Registration -ProductCode $Baseline.ProductCode -ExpectedName $Baseline.ProductName -ExpectedVersion $Version
    Assert-ProductInstallerSource -ProductCode $Baseline.ProductCode -ExpectedSourceDirectory $SourceDirectory `
        -FileName $Baseline.MsiName -ExpectedSha256 $Baseline.MsiSha256 -ExpectedLength $Baseline.MsiLength
    [void](Test-PreviousProductManagedCachePresent -ProductCode $Baseline.ProductCode)
    $currentCache = Get-CurrentUserMsiProductValue -ProductCode $Baseline.ProductCode -Property 'LocalPackage'
    if ($currentCache -cne $CachePath -or (Get-Sha256Hex -Path $currentCache) -cne $CacheHash) {
        throw 'The hosted baseline managed cache changed.'
    }
    $installer = New-WindowsInstallerCom
    try {
        if ([string]$installer.ProductInfo($Baseline.ProductCode,'PackageCode') -cne $PackageCode) {
            throw 'The hosted baseline package registration changed.'
        }
    }
    finally { Release-ComReference $installer }
    Assert-InstalledPayloadMatchesMsi -InstallRoot $InstallRoot -PayloadMap $PayloadMap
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

# OpenAI-Codex_SourceCode05: preserve synthetic learning documents across installed-candidate phases.
function New-SyntheticLearningSnapshot {
    param([Parameter(Mandatory = $true)][string]$TemporaryRoot)
    $root = Get-CanonicalPath $TemporaryRoot
    Assert-NoReparseAncestors -Path $root
    $snapshotRoot = Join-Path $root ('ShadowPlayer-SyntheticGameData-' + [Guid]::NewGuid().ToString('N'))
    if (-not (Test-PathWithin -Parent $root -Child $snapshotRoot) -or
        (Test-Path -LiteralPath $snapshotRoot)) {
        throw 'Synthetic learning data could not be isolated below the hosted runner temporary directory.'
    }
    try {
        New-Item -ItemType Directory -Path $snapshotRoot -ErrorAction Stop | Out-Null
        Assert-NoReparseAncestors -Path $snapshotRoot
    }
    catch {
        throw 'Synthetic learning data could not be isolated below the hosted runner temporary directory.'
    }

    $definitions = @(
        [pscustomobject]@{
            Name = 'learning-snapshot.json'
            Format = 'json'
            Text = '{"label":"合成學習資料","value":0}'
        },
        [pscustomobject]@{
            Name = 'learning-events.jsonl'
            Format = 'jsonl'
            Text = '{"event":"saved","label":"學習","value":0}' + [Environment]::NewLine +
                '{"event":"reviewed","label":"資料","value":1}' + [Environment]::NewLine
        }
    )
    $records = [Collections.Generic.List[object]]::new()
    $encoding = [Text.UTF8Encoding]::new($false, $true)
    foreach ($definition in $definitions) {
        $filePath = Join-Path $snapshotRoot $definition.Name
        if (Test-Path -LiteralPath $filePath) {
            throw 'Synthetic learning data could not be created exclusively.'
        }
        $fileBytes = $encoding.GetBytes($definition.Text)
        $stream = $null
        try {
            $stream = [IO.File]::Open(
                $filePath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None
            )
            $stream.Write($fileBytes, 0, $fileBytes.Length)
            $stream.Flush()
        }
        catch {
            throw 'Synthetic learning data could not be created exclusively.'
        }
        finally {
            if ($null -ne $stream) { $stream.Dispose() }
        }
        Assert-NoReparseAncestors -Path $filePath
        $records.Add([pscustomobject]@{
            Path = $filePath
            Length = [long]$fileBytes.Length
            Sha256 = (Get-Sha256Hex -Path $filePath)
            Format = [string]$definition.Format
        })
    }
    $snapshotFiles = $records.ToArray()
    Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
    return $snapshotFiles
}

function Assert-SyntheticLearningSnapshotPreserved {
    param([Parameter(Mandatory = $true)][object[]]$Records)
    if ($null -ne (Get-Variable -Name externalCanaries -Scope Script -ErrorAction SilentlyContinue)) {
        Assert-SyntheticExternalCanaries -Records $script:externalCanaries
    }
    if ($Records.Count -ne 2) {
        throw 'Synthetic learning files were missing, invalid, or changed during installed-candidate validation.'
    }
    foreach ($record in $Records) {
        try {
            $filePath = [string]$record.Path
            if (-not (Test-Path -LiteralPath $filePath -PathType Leaf)) {
                throw 'Missing synthetic learning file.'
            }
            Assert-NoReparseAncestors -Path $filePath
            $item = Get-Item -LiteralPath $filePath -Force -ErrorAction Stop
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
                [long]$item.Length -ne [long]$record.Length -or
                (Get-Sha256Hex -Path $filePath) -cne [string]$record.Sha256) {
                throw 'Changed synthetic learning file.'
            }
            $content = [IO.File]::ReadAllText($filePath, [Text.UTF8Encoding]::new($false, $true))
            if ([string]$record.Format -ceq 'json') {
                $value = ConvertFrom-Json -InputObject $content -ErrorAction Stop
                if ([string]$value.label -cne '合成學習資料' -or [string]$value.value -cne '0') {
                    throw 'Invalid synthetic JSON.'
                }
            }
            elseif ([string]$record.Format -ceq 'jsonl') {
                $lines = @($content -split '\r\n|\r|\n' | Where-Object { $_.Length -gt 0 })
                if ($lines.Count -ne 2) { throw 'Invalid synthetic JSONL line count.' }
                $first = ConvertFrom-Json -InputObject $lines[0] -ErrorAction Stop
                $second = ConvertFrom-Json -InputObject $lines[1] -ErrorAction Stop
                if ([string]$first.event -cne 'saved' -or [string]$first.label -cne '學習' -or
                    [string]$first.value -cne '0' -or [string]$second.event -cne 'reviewed' -or
                    [string]$second.label -cne '資料' -or [string]$second.value -cne '1') {
                    throw 'Invalid synthetic JSONL records.'
                }
            }
            else {
                throw 'Unknown synthetic learning document format.'
            }
        }
        catch {
            throw 'Synthetic learning files were missing, invalid, or changed during installed-candidate validation.'
        }
    }
}
# OpenAI-Codex_SourceCode03: Keep simulated external workspace and export files outside the install tree.
function New-SyntheticExternalCanaries {
    param([Parameter(Mandatory = $true)][string]$TemporaryRoot)
    $root = Get-CanonicalPath $TemporaryRoot
    Assert-NoReparseAncestors -Path $root
    $directory = Join-Path $root ('ShadowPlayer-ExternalCanaries-' + [Guid]::NewGuid().ToString('N'))
    if (-not (Test-PathWithin -Parent $root -Child $directory) -or (Test-Path -LiteralPath $directory)) {
        throw 'Synthetic external data directory is not new.'
    }
    [void](New-Item -ItemType Directory -Path $directory -ErrorAction Stop)
    Assert-NoReparseAncestors -Path $directory
    $records = @()
    foreach ($name in @('selected-workspace.json','selected-export.zip')) {
        $path = Join-Path $directory $name
        $bytes = [Text.Encoding]::UTF8.GetBytes('ShadowPlayer hosted synthetic external canary: ' + $name)
        $stream = [IO.File]::Open($path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try { $stream.Write($bytes,0,$bytes.Length) } finally { $stream.Dispose() }
        Assert-NoReparseAncestors -Path $path
        $records += [pscustomobject]@{ Path = $path; Length = [long]$bytes.Length; Sha256 = (Get-Sha256Hex -Path $path) }
    }
    return $records
}

function Assert-SyntheticExternalCanaries {
    param([AllowEmptyCollection()][object[]]$Records)
    if ($Records.Count -eq 0) { return }
    if ($Records.Count -ne 2) { throw 'Synthetic external canary inventory changed.' }
    foreach ($record in $Records) {
        Assert-NoReparseAncestors -Path $record.Path
        $item = Get-Item -LiteralPath $record.Path -Force -ErrorAction Stop
        if ($item.PSIsContainer -or [long]$item.Length -ne $record.Length -or
            (Get-Sha256Hex -Path $record.Path) -cne $record.Sha256) {
            throw 'Synthetic external workspace or export canary changed.'
        }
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
    param(
        [Parameter(Mandatory = $true)][ValidateSet('State','InstalledProductName','VersionString','Publisher','InstallSource','LocalPackage')][string]$Property,
        [ValidateSet('{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}','{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}','{88286D65-1B19-4DE5-9623-CD172180311A}','{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}')][string]$ProductCode = $script:expectedProductCode
    )
    try { return [ShadowPlayerBeta.CurrentUserMsiRegistration]::Query($ProductCode,$Property) }
    catch { throw 'Windows Installer current-user registration query failed.' }
}

function Assert-CurrentUserMsiProductAbsent {
    param([ValidateSet('{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}','{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}','{88286D65-1B19-4DE5-9623-CD172180311A}','{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}')][string]$ProductCode = $script:expectedProductCode)
    $query = Get-CurrentUserMsiProductQuery -Property 'State' -ProductCode $ProductCode
    if ([uint32]$query.ErrorCode -ne [uint32]1605) {
        throw 'A guarded product code is present for this user or its absence could not be verified; refusing to change an existing product.'
    }
}

function Get-CurrentUserMsiProductValue {
    param(
        [Parameter(Mandatory = $true)][ValidateSet('State','InstalledProductName','VersionString','Publisher','InstallSource','LocalPackage')][string]$Property,
        [ValidateSet('{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}','{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}','{88286D65-1B19-4DE5-9623-CD172180311A}','{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}')][string]$ProductCode = $script:expectedProductCode
    )
    $query = Get-CurrentUserMsiProductQuery -Property $Property -ProductCode $ProductCode
    if ([uint32]$query.ErrorCode -ne [uint32]0) { throw 'Windows Installer did not return the required current-user product identity.' }
    return [string]$query.Value
}
function Assert-GuardedProductAbsent {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    if ((Get-ProductState -ProductCode $ProductCode) -ne -1) {
        throw 'A guarded product is registered; refusing to modify an existing installation or accept an incomplete uninstall.'
    }
    Assert-CurrentUserMsiProductAbsent -ProductCode $ProductCode
    Assert-UserUninstallEntryAbsent -ProductCode $ProductCode
}

function Get-PersistedInstallerSourceDirectory {
    param([Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$Sha256)
    $localAppData = [Environment]::GetFolderPath([Environment+SpecialFolder]::LocalApplicationData)
    if ([string]::IsNullOrWhiteSpace($localAppData)) { throw 'The current-user installer source directory is unavailable.' }
    $sourceRoot = Join-Path (Join-Path (Join-Path $localAppData 'KingsleyHK0323') 'ShadowPlayer') 'InstallerSources'
    return Get-CanonicalPath (Join-Path $sourceRoot $Sha256.ToLowerInvariant())
}

function Assert-InstallerSourcePackage {
    param(
        [Parameter(Mandatory = $true)][string]$SourceDirectory,
        [Parameter(Mandatory = $true)][ValidatePattern('^[A-Za-z0-9_.-]+\.msi$')][string]$FileName,
        [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$ExpectedSha256,
        [long]$ExpectedLength = 0
    )
    $sourceRoot = Get-CanonicalPath $SourceDirectory
    Assert-NoReparseAncestors -Path $sourceRoot
    $sourcePath = Join-Path $sourceRoot $FileName
    Assert-NoReparseAncestors -Path $sourcePath
    if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) {
        throw 'The required persisted Windows Installer source package is missing.'
    }
    $sourceItem = Get-Item -LiteralPath $sourcePath -Force -ErrorAction Stop
    if ($sourceItem.LinkType -or ($sourceItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        [long]$sourceItem.Length -le 0 -or
        ($ExpectedLength -gt 0 -and [long]$sourceItem.Length -ne $ExpectedLength) -or
        (Get-Sha256Hex -Path $sourcePath) -cne $ExpectedSha256.ToLowerInvariant()) {
        throw 'The persisted Windows Installer source package identity is invalid.'
    }
}

function Assert-ProductInstallerSource {
    param(
        [Parameter(Mandatory = $true)][ValidateSet('{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}','{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}','{88286D65-1B19-4DE5-9623-CD172180311A}','{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}')][string]$ProductCode,
        [Parameter(Mandatory = $true)][string]$ExpectedSourceDirectory,
        [Parameter(Mandatory = $true)][string]$FileName,
        [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$ExpectedSha256,
        [long]$ExpectedLength = 0
    )
    $installSource = Get-CurrentUserMsiProductValue -ProductCode $ProductCode -Property 'InstallSource'
    if ([string]::IsNullOrWhiteSpace($installSource) -or
        -not [StringComparer]::OrdinalIgnoreCase.Equals((Get-CanonicalPath $installSource),(Get-CanonicalPath $ExpectedSourceDirectory))) {
        throw 'The installed product source does not match the expected per-user source directory.'
    }
    Assert-InstallerSourcePackage -SourceDirectory $ExpectedSourceDirectory -FileName $FileName -ExpectedSha256 $ExpectedSha256 -ExpectedLength $ExpectedLength
}

function Assert-PreviousSetupExtractionWasRemoved {
    param(
        [Parameter(Mandatory = $true)][string]$RunnerTemporaryDirectory,
        [Parameter(Mandatory = $true)][hashtable]$Baseline
    )
    $installSource = Get-CurrentUserMsiProductValue -ProductCode $Baseline.ProductCode -Property 'InstallSource'
    if ([string]::IsNullOrWhiteSpace($installSource)) {
        throw 'The published Setup did not register its private extracted MSI source.'
    }
    $sourceDirectory = Get-CanonicalPath $installSource
    $runnerTemp = Get-CanonicalPath $RunnerTemporaryDirectory
    $sourceParent = [IO.Path]::GetDirectoryName($sourceDirectory)
    $sourceName = [IO.Path]::GetFileName($sourceDirectory)
    $prefix = 'ShadowPlayerSetup-'
    if (-not [StringComparer]::OrdinalIgnoreCase.Equals($sourceParent,$runnerTemp) -or
        -not $sourceName.StartsWith($prefix,[StringComparison]::Ordinal) -or
        $sourceName.Substring($prefix.Length) -cnotmatch '^[0-9A-Fa-f]{32}$') {
        throw 'The published Setup MSI source is not in its unique runner temporary directory.'
    }
    $extractedMsi = Join-Path $sourceDirectory $Baseline.MsiName
    Assert-NoReparseAncestors -Path $extractedMsi
    if (Test-Path -LiteralPath $extractedMsi) {
        throw 'The published Setup did not remove its extracted MSI after installation.'
    }
}

function Test-PreviousProductManagedCachePresent {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    $localPackage = Get-CurrentUserMsiProductValue -ProductCode $ProductCode -Property 'LocalPackage'
    if ([string]::IsNullOrWhiteSpace($localPackage)) {
        throw 'The published Windows Installer managed cache entry is unavailable.'
    }
    $cachePath = Get-CanonicalPath $localPackage
    $cacheRoot = Get-CanonicalPath (Join-Path $env:SystemRoot 'Installer')
    if (-not [IO.Path]::GetExtension($cachePath).Equals('.msi',[StringComparison]::OrdinalIgnoreCase) -or
        -not (Test-PathWithin -Parent $cacheRoot -Child $cachePath) -or
        -not (Test-Path -LiteralPath $cachePath -PathType Leaf)) {
        throw 'The published Windows Installer managed cache state is invalid.'
    }
    Assert-NoReparseAncestors -Path $cachePath
    $cacheItem = Get-Item -LiteralPath $cachePath -Force -ErrorAction Stop
    if (($cacheItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or [long]$cacheItem.Length -le 0) {
        throw 'The published Windows Installer managed cache state is invalid.'
    }
    return $true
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

# OpenAI-Codex_SourceCode03: call only immediately after creating a named synthetic fixture item.
function Set-InstalledFixtureOwner {
    param([string]$ProfileRoot, [string]$CreatedPath, [bool]$Directory)
    $rootPath = Get-CanonicalPath $ProfileRoot
    $itemPath = Get-CanonicalPath $CreatedPath
    if (-not (Test-PathWithin -Parent $rootPath -Child $itemPath)) {
        throw 'Synthetic fixture ownership is outside its new profile.'
    }
    Assert-NoReparseAncestors -Path $itemPath
    $item = Get-Item -LiteralPath $itemPath -Force -ErrorAction Stop
    if ($item.PSIsContainer -ne $Directory -or $item.LinkType) {
        throw 'Synthetic fixture ownership requires an ordinary item.'
    }
    [ShadowPlayerBeta.SyntheticFixtureOwner]::SetAndVerify($itemPath, $Directory)
    Assert-NoReparseAncestors -Path $itemPath
}

# OpenAI-Codex_WindowsProfileAX: Verify only the newly created default-folder fixture.
function Assert-InstalledDefaultProfileDirectories {
    param([Parameter(Mandatory = $true)]$IsolatedProfile)

    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    try { $sid = $identity.User.Value }
    finally { $identity.Dispose() }
    $proofs = @($IsolatedProfile.DefaultDirectoryProofs)
    if ($proofs.Count -ne 3) { throw 'The synthetic default directory inventory changed.' }
    foreach ($proof in $proofs) {
        Assert-NoReparseAncestors -Path $proof.Path
        $acl = Get-Acl -LiteralPath $proof.Path -ErrorAction Stop
        $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
        if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $sid -or
            $acl.Sddl -cne $proof.Sddl -or $rules.Count -ne 1 -or
            $rules[0].IdentityReference.Value -cne $sid -or
            $rules[0].AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or
            $rules[0].FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl) {
            throw 'The synthetic default directory permissions changed.'
        }
        $lease = [ShadowPlayerBeta.SyntheticFixtureOwner]::OpenDirectoryLease($proof.Path)
        try {
            if ([ShadowPlayerBeta.SyntheticFixtureOwner]::DirectoryIdentity($lease) -cne $proof.Identity) {
                throw 'The synthetic default directory identity changed.'
            }
        }
        finally { $lease.Dispose() }
        $expected = @(if ($proof.Path -ceq $IsolatedProfile.DefaultAppData) { 'Local'; 'Roaming' })
        $children = @(Get-ChildItem -LiteralPath $proof.Path -Force -ErrorAction Stop)
        if ($children.Count -ne $expected.Count) { throw 'The synthetic default directory contents changed.' }
        foreach ($child in $children) {
            if ($expected -cnotcontains $child.Name -or -not $child.PSIsContainer -or
                (($child.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
                throw 'The synthetic default directory contents changed.'
            }
        }
    }
}

function New-InstalledGuiProfile {
    param([Parameter(Mandatory = $true)][string]$WorkingDirectory)

    $runnerRoot = Get-CanonicalPath $env:RUNNER_TEMP
    $profileRoot = Get-CanonicalPath (Join-Path $WorkingDirectory ('ShadowPlayer-UI-' + [Guid]::NewGuid().ToString('N')))
    if (-not (Test-PathWithin -Parent $runnerRoot -Child $profileRoot) -or (Test-Path -LiteralPath $profileRoot)) {
        throw 'The isolated GUI profile path is not new.'
    }
    Assert-NoReparseAncestors -Path $profileRoot
    # OpenAI-Codex_WindowsTokenFix: both token types must use a distinct, verified read-only product profile.
    $localAppData = Join-Path $profileRoot 'LocalAppData'
    [ShadowPlayerFirstRunUi.NativeClientProof]::VerifyIsolatedToken($localAppData)
    [void](New-Item -ItemType Directory -Path $profileRoot -ErrorAction Stop)
    Set-InstalledFixtureOwner -ProfileRoot $profileRoot -CreatedPath $profileRoot -Directory $true
    Assert-NoReparseAncestors -Path $profileRoot

    # Limit only the newly created test directory to the disposable runner account.
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    try {
        $security = [Security.AccessControl.DirectorySecurity]::new()
        $security.SetAccessRuleProtection($true, $false)
        $inheritance = [Security.AccessControl.InheritanceFlags]::ContainerInherit -bor
            [Security.AccessControl.InheritanceFlags]::ObjectInherit
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $identity.User, [Security.AccessControl.FileSystemRights]::FullControl, $inheritance,
            [Security.AccessControl.PropagationFlags]::None, [Security.AccessControl.AccessControlType]::Allow
        )
        $security.AddAccessRule($rule)
        Set-Acl -LiteralPath $profileRoot -AclObject $security -ErrorAction Stop
    }
    finally { $identity.Dispose() }

    $roamingAppData = Join-Path $profileRoot 'RoamingAppData'
    $temporaryDirectory = Join-Path $profileRoot 'Temp'
    foreach ($directory in @($localAppData,$roamingAppData,$temporaryDirectory)) {
        [void](New-Item -ItemType Directory -Path $directory -ErrorAction Stop)
        Set-InstalledFixtureOwner -ProfileRoot $profileRoot -CreatedPath $directory -Directory $true
        Assert-NoReparseAncestors -Path $directory
    }
    # OpenAI-Codex_WindowsProfileAX: Keep the product paths separate from shell defaults.
    $defaultAppData = Join-Path $profileRoot 'AppData'
    $defaultLocal = Join-Path $defaultAppData 'Local'
    $defaultRoaming = Join-Path $defaultAppData 'Roaming'
    $defaultProofs = @()
    foreach ($directory in @($defaultAppData,$defaultLocal,$defaultRoaming)) {
        Assert-NoReparseAncestors -Path $directory
        [void](New-Item -ItemType Directory -Path $directory -ErrorAction Stop)
        Set-InstalledFixtureOwner -ProfileRoot $profileRoot -CreatedPath $directory -Directory $true
        $lease = [ShadowPlayerBeta.SyntheticFixtureOwner]::OpenDirectoryLease($directory)
        try {
            $defaultProofs += @{ Path = $directory
                Identity = [ShadowPlayerBeta.SyntheticFixtureOwner]::DirectoryIdentity($lease)
                Sddl = (Get-Acl -LiteralPath $directory -ErrorAction Stop).Sddl }
        }
        finally { $lease.Dispose() }
    }
    $appState = Join-Path $localAppData 'ShadowPlayer'
    $createdProfile = [pscustomobject]@{
        Root = $profileRoot
        LocalAppData = $localAppData
        RoamingAppData = $roamingAppData
        TemporaryDirectory = $temporaryDirectory
        DefaultAppData = $defaultAppData
        DefaultLocal = $defaultLocal
        DefaultRoaming = $defaultRoaming
        DefaultDirectoryProofs = $defaultProofs
        AppState = $appState
        Notice = (Join-Path $appState 'notice-acceptance.json')
        Preferences = (Join-Path $appState 'app-preferences.json')
    }
    Assert-InstalledDefaultProfileDirectories -IsolatedProfile $createdProfile
    return $createdProfile
}

function New-InstalledGuiStartInfo {
    param(
        [Parameter(Mandatory = $true)][string]$ExecutablePath,
        [Parameter(Mandatory = $true)]$isolatedProfile
    )

    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $ExecutablePath
    $startInfo.WorkingDirectory = $isolatedProfile.Root
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $false
    $startInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Normal
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $isolatedProfile.TemporaryDirectory
    $driveRoot = [IO.Path]::GetPathRoot($isolatedProfile.Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
    $startInfo.Environment['USERPROFILE'] = $isolatedProfile.Root
    $startInfo.Environment['HOMEDRIVE'] = $driveRoot
    $startInfo.Environment['HOMEPATH'] = $isolatedProfile.Root.Substring($driveRoot.Length)
    $startInfo.Environment['HOME'] = $isolatedProfile.Root
    $startInfo.Environment['APPDATA'] = $isolatedProfile.RoamingAppData
    $startInfo.Environment['LOCALAPPDATA'] = $isolatedProfile.LocalAppData
    [ShadowPlayerFirstRunUi.NativeClientProof]::VerifyIsolatedToken($startInfo.Environment['LOCALAPPDATA'])
    return $startInfo
}

function Assert-InstalledGuiImage {
    param(
        [Parameter(Mandatory = $true)][Diagnostics.Process]$Process,
        [Parameter(Mandatory = $true)][string]$ExecutablePath
    )

    $imagePath = [ShadowPlayerFirstRunUi.NativeWindow]::GetProcessImagePath($Process.Handle, [uint32]$Process.Id)
    if (-not $imagePath -or -not [StringComparer]::OrdinalIgnoreCase.Equals(
        (Get-CanonicalPath $imagePath), (Get-CanonicalPath $ExecutablePath)
    )) {
        throw 'The started GUI does not match the installed executable.'
    }
}

function Assert-NoFirstRunSettings {
    param([Parameter(Mandatory = $true)]$isolatedProfile)

    foreach ($settingsFile in @($isolatedProfile.Notice,$isolatedProfile.Preferences)) {
        Assert-NoReparseAncestors -Path $settingsFile
        if (Test-Path -LiteralPath $settingsFile) {
            throw 'The first-run cancellation unexpectedly persisted local settings.'
        }
    }
}

function Get-FirstRunNoticeWindows {
    param([Parameter(Mandatory = $true)][uint32]$ProcessId)

    $windows = @([ShadowPlayerFirstRunUi.NativeWindow]::GetVisibleOwnedWindows($ProcessId))
    if (@($windows | Where-Object { $_.Title -ceq 'ShadowPlayer' }).Count -ne 0) {
        throw 'The main window appeared before the first-run notice was accepted.'
    }
    return $windows
}

# OpenAI-Codex_SourceCode03: require rendered client content and an actual repaint after resizing.
function Confirm-InstalledClientResize {
    param([IntPtr]$Window, [uint32]$ProcessId, $Initial)
    $width = if ($Initial.OuterWidth -gt 900) { $Initial.OuterWidth - 80 } else { $Initial.OuterWidth + 80 }
    $height = if ($Initial.OuterHeight -gt 660) { $Initial.OuterHeight - 60 } else { $Initial.OuterHeight + 60 }
    if (-not [ShadowPlayerFirstRunUi.NativeClientProof]::Resize($Window, $ProcessId, 'ShadowPlayer', $width, $height)) {
        throw 'The verified native window did not accept a bounded resize.'
    }
    $resized = $null
    try {
        $watch = [Diagnostics.Stopwatch]::StartNew()
        while ($watch.ElapsedMilliseconds -lt 10000) {
            $sample = [ShadowPlayerFirstRunUi.NativeClientProof]::Capture($Window, $ProcessId, 'ShadowPlayer', 1500)
            if ($null -ne $sample -and ($sample.Width -ne $Initial.Width -or $sample.Height -ne $Initial.Height) -and
                $sample.Signature -ne $Initial.Signature) {
                $resized = $sample
                break
            }
            Start-Sleep -Milliseconds 200
        }
        if ($null -eq $resized) { throw 'The resized native client did not produce distinct rendered content.' }
    }
    finally {
        if (-not [ShadowPlayerFirstRunUi.NativeClientProof]::Resize(
            $Window, $ProcessId, 'ShadowPlayer', $Initial.OuterWidth, $Initial.OuterHeight
        )) { throw 'The verified native window could not be restored.' }
    }
    $restoreWatch = [Diagnostics.Stopwatch]::StartNew()
    while ($restoreWatch.ElapsedMilliseconds -lt 10000) {
        $sample = [ShadowPlayerFirstRunUi.NativeClientProof]::Capture($Window, $ProcessId, 'ShadowPlayer', 1500)
        if ($null -ne $sample -and $sample.Width -eq $Initial.Width -and $sample.Height -eq $Initial.Height) { return }
        Start-Sleep -Milliseconds 200
    }
    throw 'The restored native client did not render at its original size.'
}

function Test-InstalledFirstRunNotice {
    param(
        [Parameter(Mandatory = $true)][string]$ExecutablePath,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )

    $isolatedProfile = New-InstalledGuiProfile -WorkingDirectory $WorkingDirectory
    Assert-NoFirstRunSettings -IsolatedProfile $isolatedProfile
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = New-InstalledGuiStartInfo -ExecutablePath $ExecutablePath -IsolatedProfile $isolatedProfile
    $started = $false
    $expectedTitle = 'ShadowPlayer Snapshot v1.1.1 — Terms, privacy and data use'
    $noticeWindow = $null
    try {
        if (-not $process.Start()) { throw 'The installed GUI process did not start.' }
        $started = $true
        [void]$process.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
        [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $deadline = [Diagnostics.Stopwatch]::StartNew()
        while ($deadline.ElapsedMilliseconds -lt 60000) {
            if ($process.HasExited) {
                $script:uiExitCode = [int]$process.ExitCode
                throw 'The installed GUI exited before its first-run notice became visible.'
            }
            $windows = @(Get-FirstRunNoticeWindows -ProcessId ([uint32]$process.Id))
            $matchingWindows = @($windows | Where-Object {
                $_.ProcessId -eq [uint32]$process.Id -and $_.Visible -and -not $_.Minimized -and
                $_.Width -gt 0 -and $_.Height -gt 0 -and $_.Title -ceq $expectedTitle
            })
            if ($matchingWindows.Count -gt 1) { throw 'The installed GUI exposed an ambiguous first-run notice window.' }
            if ($matchingWindows.Count -eq 1) {
                $noticeEvidence = [ShadowPlayerFirstRunUi.NativeClientProof]::Capture(
                    $matchingWindows[0].Handle, [uint32]$process.Id, $expectedTitle, 1500
                )
                if ($null -eq $noticeEvidence) { Start-Sleep -Milliseconds 200; continue }
                $noticeWindow = $matchingWindows[0]
                Assert-InstalledGuiImage -Process $process -ExecutablePath $ExecutablePath
                if (-not [ShadowPlayerFirstRunUi.NativeWindow]::IsResponsive($noticeWindow.Handle, [uint32]$process.Id, 3000)) {
                    throw 'The first-run notice window did not respond to a bounded window message.'
                }
                break
            }
            Start-Sleep -Milliseconds 200
        }
        if ($null -eq $noticeWindow) { throw 'The visible first-run notice window did not appear before the bounded deadline.' }

        $confirmedWindow = @(Get-FirstRunNoticeWindows -ProcessId ([uint32]$process.Id) | Where-Object {
            $_.Handle -eq $noticeWindow.Handle -and $_.ProcessId -eq [uint32]$process.Id -and $_.Visible -and
            -not $_.Minimized -and $_.Width -gt 0 -and $_.Height -gt 0 -and $_.Title -ceq $expectedTitle
        })
        if ($confirmedWindow.Count -ne 1 -or
            $null -eq [ShadowPlayerFirstRunUi.NativeClientProof]::Capture($noticeWindow.Handle, [uint32]$process.Id, $expectedTitle, 1500) -or
            -not [ShadowPlayerFirstRunUi.NativeWindow]::IsResponsive($noticeWindow.Handle, [uint32]$process.Id, 3000)) {
            throw 'The same visible first-run notice window could not be confirmed as responsive.'
        }
        if (-not [ShadowPlayerFirstRunUi.NativeWindow]::CloseWithWmClose($noticeWindow.Handle, [uint32]$process.Id, $expectedTitle, 5000)) {
            throw 'The first-run notice window did not accept a bounded close message.'
        }
        $closeDeadline = [Diagnostics.Stopwatch]::StartNew()
        while (-not $process.HasExited -and $closeDeadline.ElapsedMilliseconds -lt 15000) {
            [void](Get-FirstRunNoticeWindows -ProcessId ([uint32]$process.Id))
            [void]$process.WaitForExit(200)
        }
        if (-not $process.HasExited) {
            try { $process.Kill() } catch { }
            [void]$process.WaitForExit(5000)
            throw 'The installed GUI did not exit after the first-run notice close request.'
        }
        $script:uiExitCode = [int]$process.ExitCode
        if ($script:uiExitCode -ne 0) { throw 'The installed GUI did not exit normally after the first-run notice close request.' }
        Assert-NoFirstRunSettings -IsolatedProfile $isolatedProfile
        Assert-InstalledDefaultProfileDirectories -IsolatedProfile $isolatedProfile
        return $script:uiExitCode
    }
    finally {
        if ($started -and -not $process.HasExited) {
            try { $process.Kill(); [void]$process.WaitForExit(5000) } catch { }
        }
        $process.Dispose()
    }
}

function Test-InstalledNativeJourney {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)
    Assert-HostedCandidateTestEnvironment
    if ($Scenario -cne 'fresh' -or $env:GITHUB_JOB -cne 'installed-fresh' -or
        $env:GITHUB_EVENT_NAME -cne 'push' -or $env:RUNNER_ARCH -cne 'X64' -or
        $Kind -cnotin @('msi','exe') -or $env:CANDIDATE_KIND -cne $Kind -or
        $env:CANDIDATE_SCENARIO -cne 'fresh' -or $env:GITHUB_SHA -cnotmatch '\A[0-9a-f]{40}\z' -or
        $env:SHADOWPLAYER_JOURNEY_SHA256 -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'The installed journey requires the matching fresh hosted job.'
    }
    $workspace = Get-SetupHandoffLocalPath -Path $env:GITHUB_WORKSPACE -Directory $true
    $installerDirectory = [IO.Path]::Combine($workspace, 'packaging\windows\beta\installer')
    if (-not $PSScriptRoot.Equals($installerDirectory, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The journey workspace does not match the installer script.'
    }
    $toolCache = Get-SetupHandoffLocalPath -Path $env:RUNNER_TOOL_CACHE -Directory $true
    $pythonPath = [IO.Path]::Combine($toolCache, 'Python\3.14.11\x64\python.exe')
    if (-not [string]::Equals($env:SHADOWPLAYER_NATIVE_TEST_PYTHON, $pythonPath, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The journey requires the pinned hosted Python.'
    }
    $pythonPath = Get-SetupHandoffLocalPath -Path $pythonPath -Directory $false
    $verifier = Get-SetupHandoffLocalPath -Path ([IO.Path]::Combine(
        $workspace, 'tests\python\integration\verify_native_journey.py')) -Directory $false
    $null = Get-SetupHandoffLocalPath -Path ([IO.Path]::Combine(
        $workspace, 'tests\python\integration\verify_native_desktop.py')) -Directory $false
    $runnerTemp = Get-SetupHandoffLocalPath -Path $env:RUNNER_TEMP -Directory $true
    $localAppData = Get-SetupHandoffLocalPath -Path $env:LOCALAPPDATA -Directory $true
    $installed = Get-SetupHandoffLocalPath -Path $ExecutablePath -Directory $false
    $expectedInstalled = [IO.Path]::Combine($localAppData, 'Programs', 'ShadowPlayer', 'ShadowPlayer.exe')
    if (-not $installed.Equals($expectedInstalled, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The journey requires the exact installed executable.'
    }
    # OpenAI-Codex_JourneyToolsCI: bind installed tools to the same build.
    if ($env:SHADOWPLAYER_FFMPEG_SHA256 -cnotmatch '\A[0-9a-f]{64}\z' -or
        $env:SHADOWPLAYER_FFPROBE_SHA256 -cnotmatch '\A[0-9a-f]{64}\z') {
        throw 'The installed journey requires valid video tool digests.'
    }
    $videoRoot = Get-SetupHandoffLocalPath -Path ([IO.Path]::Combine([IO.Path]::GetDirectoryName($installed), 'VideoTools')) -Directory $true
    foreach ($name in @('ffmpeg', 'ffprobe')) {
        $expected = if ($name -ceq 'ffmpeg') { $env:SHADOWPLAYER_FFMPEG_SHA256 } else { $env:SHADOWPLAYER_FFPROBE_SHA256 }
        $toolPath = Get-SetupHandoffLocalPath -Path ([IO.Path]::Combine($videoRoot, "$name.exe")) -Directory $false
        $tool = Get-Item -LiteralPath $toolPath -Force
        if ($tool.Length -le 0 -or $tool.Length -gt 128MB -or
            (Get-FileHash -LiteralPath $toolPath -Algorithm SHA256).Hash.ToLowerInvariant() -cne $expected) {
            throw 'The installed journey video tool identity does not match the build.'
        }
    }
    $probe = [IO.Path]::Combine($runnerTemp, 'shadowplayer-journey-probe', 'first_journey.exe')
    if (-not [string]::Equals($env:SHADOWPLAYER_JOURNEY_PROBE, $probe, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The journey probe path does not match the hosted handoff.'
    }
    $probe = Get-SetupHandoffLocalPath -Path $probe -Directory $false
    if ((Get-FileHash -LiteralPath $probe -Algorithm SHA256).Hash.ToLowerInvariant() -cne $env:SHADOWPLAYER_JOURNEY_SHA256) {
        throw 'The journey probe digest does not match the hosted handoff.'
    }
    $eventPath = Get-SetupHandoffLocalPath -Path $env:GITHUB_EVENT_PATH -Directory $false
    if (-not $eventPath.StartsWith($runnerTemp.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The journey event is outside the hosted temporary directory.'
    }
    $windowsDirectory = [Environment]::GetFolderPath([Environment+SpecialFolder]::Windows)
    if ([string]::IsNullOrWhiteSpace($windowsDirectory)) { throw 'The Windows directory is unavailable.' }
    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $pythonPath
    $startInfo.WorkingDirectory = $workspace
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $startInfo.Environment.Clear()
    foreach ($name in @('GITHUB_ACTIONS','GITHUB_REPOSITORY','GITHUB_REF','GITHUB_EVENT_NAME','GITHUB_JOB',
            'GITHUB_SHA','RUNNER_ENVIRONMENT','RUNNER_OS','RUNNER_ARCH','ImageOS','CANDIDATE_KIND','CANDIDATE_SCENARIO')) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if ([string]::IsNullOrWhiteSpace($value)) { throw 'A journey hosted identity field is unavailable.' }
        $startInfo.Environment[$name] = $value
    }
    $startInfo.Environment['SystemRoot'] = $windowsDirectory
    $startInfo.Environment['WINDIR'] = $windowsDirectory
    $startInfo.Environment['RUNNER_TEMP'] = $runnerTemp
    $startInfo.Environment['GITHUB_WORKSPACE'] = $workspace
    $startInfo.Environment['RUNNER_TOOL_CACHE'] = $toolCache
    $startInfo.Environment['SHADOWPLAYER_NATIVE_TEST_PYTHON'] = $pythonPath
    $startInfo.Environment['TEMP'] = $runnerTemp
    $startInfo.Environment['TMP'] = $runnerTemp
    $startInfo.Environment['LOCALAPPDATA'] = $localAppData
    $startInfo.Environment['GITHUB_EVENT_PATH'] = $eventPath
    $startInfo.Environment['SHADOWPLAYER_JOURNEY_PROBE'] = $probe
    $startInfo.Environment['SHADOWPLAYER_JOURNEY_SHA256'] = $env:SHADOWPLAYER_JOURNEY_SHA256
    $startInfo.Environment['SHADOWPLAYER_FFMPEG_SHA256'] = $env:SHADOWPLAYER_FFMPEG_SHA256
    $startInfo.Environment['SHADOWPLAYER_FFPROBE_SHA256'] = $env:SHADOWPLAYER_FFPROBE_SHA256
    foreach ($argument in @('-I','-B',$verifier,'--executable',$installed)) {
        $startInfo.ArgumentList.Add($argument)
    }
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    $started = $false
    try {
        $started = $process.Start()
        if (-not $started) { throw 'The installed journey verifier did not start.' }
        $output = $process.StandardOutput.ReadToEndAsync()
        [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        if (-not $process.WaitForExit(315000) -or -not $output.Wait(5000)) {
            throw 'The installed journey verifier exceeded its deadline.'
        }
        if ($process.ExitCode -ne 0 -or $output.Result -cnotmatch '\ANATIVE_JOURNEY_OK elapsed_ms=(0|[1-9][0-9]{0,5})\r?\n\z') {
            throw 'The installed journey verifier did not confirm its contract.'
        }
        if ([int]$Matches[1] -gt 300000) { throw 'The installed journey exceeded its budget.' }
    }
    finally {
        if ($started -and -not $process.HasExited) {
            try { $process.Kill($true); [void]$process.WaitForExit(5000) } catch { }
        }
        $process.Dispose()
    }
}

# OpenAI-Codex_SourceCode03: run the pinned hosted verifier against the installed native desktop.
function Test-InstalledNativeDesktop {
    param([Parameter(Mandatory = $true)][string]$ExecutablePath)
    Assert-HostedCandidateTestEnvironment
    if ($Scenario -cne 'fresh' -or $env:GITHUB_JOB -cne 'installed-fresh' -or
        $env:CANDIDATE_KIND -cne $Kind -or $env:GITHUB_SHA -cnotmatch '\A[0-9a-f]{40}\z') {
        throw 'Native desktop verification requires the matching fresh hosted job.'
    }
    $workspace = Get-SetupHandoffLocalPath -Path $env:GITHUB_WORKSPACE -Directory $true
    $installerDirectory = [IO.Path]::Combine($workspace, 'packaging\windows\beta\installer')
    if (-not $PSScriptRoot.Equals($installerDirectory, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The native verifier workspace does not match the installer script.'
    }
    $toolCache = Get-SetupHandoffLocalPath -Path $env:RUNNER_TOOL_CACHE -Directory $true
    $pythonPath = [IO.Path]::Combine($toolCache, 'Python\3.14.11\x64\python.exe')
    if (-not [string]::Equals($env:SHADOWPLAYER_NATIVE_TEST_PYTHON, $pythonPath, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'Native desktop verification requires the pinned hosted Python.'
    }
    $pythonPath = Get-SetupHandoffLocalPath -Path $pythonPath -Directory $false
    $verifier = Get-SetupHandoffLocalPath -Path ([IO.Path]::Combine(
        $workspace, 'tests\python\integration\verify_native_desktop.py'
    )) -Directory $false
    $installedExecutable = Get-SetupHandoffLocalPath -Path $ExecutablePath -Directory $false
    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $pythonPath
    $startInfo.WorkingDirectory = $workspace
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $env:RUNNER_TEMP
    foreach ($name in @('GITHUB_ACTIONS','GITHUB_REPOSITORY','GITHUB_REF','GITHUB_EVENT_NAME','GITHUB_JOB',
            'GITHUB_SHA','GITHUB_EVENT_PATH','RUNNER_ENVIRONMENT','RUNNER_OS','RUNNER_ARCH','ImageOS')) {
        $value = [Environment]::GetEnvironmentVariable($name)
        if ([string]::IsNullOrWhiteSpace($value)) { throw 'A native verifier hosted identity field is unavailable.' }
        $startInfo.Environment[$name] = $value
    }
    $startInfo.Environment['RUNNER_TEMP'] = $env:RUNNER_TEMP
    foreach ($argument in @('-I','-B',$verifier,'--executable',$installedExecutable)) {
        $startInfo.ArgumentList.Add($argument)
    }
    $verifierProcess = [Diagnostics.Process]::new()
    $verifierProcess.StartInfo = $startInfo
    $started = $false
    try {
        $started = $verifierProcess.Start()
        if (-not $started) { throw 'The installed native desktop verifier did not start.' }
        $output = $verifierProcess.StandardOutput.ReadToEndAsync()
        [void]$verifierProcess.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        if (-not $verifierProcess.WaitForExit(180000) -or -not $output.Wait(5000)) {
            throw 'The installed native desktop verifier exceeded its deadline.'
        }
        if ($verifierProcess.ExitCode -ne 0 -or $output.Result.TrimEnd([char]13,[char]10) -cne 'NATIVE_DESKTOP_OK') {
            throw 'The installed native desktop verifier did not confirm its contract.'
        }
    }
    finally {
        if ($started -and -not $verifierProcess.HasExited) {
            try { $verifierProcess.Kill($true); [void]$verifierProcess.WaitForExit(5000) } catch { }
        }
        $verifierProcess.Dispose()
    }
}

# OpenAI-Codex_SourceCode03: keep unknown synthetic state separate from the returning-profile check.
# OpenAI-Codex_UpgradeWindowsAQ: verify isolated profile refusal after installation.
# OpenAI-Codex_BeforeWindowsAR: only the newly created hosted legacy fixture is leased.
function Assert-PreparedLegacyProfile {
    param([Parameter(Mandatory = $true)]$Prepared)
    Assert-HostedCandidateTestEnvironment
    if ($Scenario -cnotin @('v110-upgrade','v110-setup-upgrade')) {
        throw 'The prepared legacy profile is restricted to successful hosted 1.1.0 upgrades.'
    }
    $root = Get-CanonicalPath $Prepared.Profile.Root
    $runnerRoot = Get-CanonicalPath $env:RUNNER_TEMP
    if (-not [StringComparer]::OrdinalIgnoreCase.Equals([IO.Path]::GetDirectoryName($root), $runnerRoot) -or
        [IO.Path]::GetFileName($root) -cnotmatch '\AShadowPlayer-UI-[0-9a-f]{32}\z') {
        throw 'The prepared legacy profile is outside its hosted boundary.'
    }
    $local = Join-Path $root 'LocalAppData'
    $state = Join-Path $local 'ShadowPlayer'
    Assert-InstalledDefaultProfileDirectories -IsolatedProfile $Prepared.Profile
    $expectedDirectories = @($root, $local, (Join-Path $root 'RoamingAppData'), (Join-Path $root 'Temp'), $state,
        $Prepared.Profile.DefaultAppData, $Prepared.Profile.DefaultLocal, $Prepared.Profile.DefaultRoaming)
    $expectedFiles = @((Join-Path $state 'notice-acceptance.json'), (Join-Path $state 'app-preferences.json'))
    [ShadowPlayerFirstRunUi.NativeClientProof]::VerifyIsolatedToken($local)
    if ($Prepared.Records.Count -ne 10) { throw 'The prepared legacy inventory is invalid.' }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    try { $sid = $identity.User.Value }
    finally { $identity.Dispose() }
    foreach ($record in $Prepared.Records) {
        $allowed = if ($record.Directory) { $expectedDirectories } else { $expectedFiles }
        if ($allowed -cnotcontains $record.Path) { throw 'The prepared legacy inventory is invalid.' }
        Assert-NoReparseAncestors -Path $record.Path
        $acl = Get-Acl -LiteralPath $record.Path -ErrorAction Stop
        if ($acl.GetOwner([Security.Principal.SecurityIdentifier]).Value -cne $sid -or $acl.Sddl -cne $record.Sddl) {
            throw 'The prepared legacy permissions changed.'
        }
        if ($record.Path -ceq $root) {
            $rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
            if (-not $acl.AreAccessRulesProtected -or $rules.Count -ne 1 -or
                $rules[0].IdentityReference.Value -cne $sid -or
                $rules[0].AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or
                $rules[0].FileSystemRights -ne [Security.AccessControl.FileSystemRights]::FullControl) {
                throw 'The prepared legacy root permissions are not isolated.'
            }
        }
        if ($record.Directory) {
            $check = [ShadowPlayerBeta.SyntheticFixtureOwner]::OpenDirectoryLease($record.Path)
            try {
                if ([ShadowPlayerBeta.SyntheticFixtureOwner]::DirectoryIdentity($check) -cne $record.Identity -or
                    [ShadowPlayerBeta.SyntheticFixtureOwner]::DirectoryIdentity($record.Lease) -cne $record.Identity) {
                    throw 'The prepared legacy directory identity changed.'
                }
            }
            finally { $check.Dispose() }
            $expectedChildren = if ($record.Path -ceq $root) { @('LocalAppData','RoamingAppData','Temp','AppData') }
                elseif ($record.Path -ceq $local) { @('ShadowPlayer') }
                elseif ($record.Path -ceq $Prepared.Profile.DefaultAppData) { @('Local','Roaming') }
                elseif ($record.Path -ceq $state) { @('notice-acceptance.json','app-preferences.json') }
                else { @() }
            $expectedChildren = @($expectedChildren | Where-Object { $null -ne $_ })
            $children = @(Get-ChildItem -LiteralPath $record.Path -Force -ErrorAction Stop)
            if ($children.Count -ne $expectedChildren.Count) { throw 'The prepared legacy collection changed.' }
            foreach ($child in $children) {
                if ($expectedChildren -cnotcontains $child.Name -or
                    (($child.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0)) {
                    throw 'The prepared legacy collection changed.'
                }
            }
        }
        else {
            $proof = Get-HostedBaselineFileProof -Path $record.Path -MaximumLength 4096
            if ($proof.Identity -cne $record.Identity -or $proof.Sha256 -cne $record.Sha256 -or
                $proof.Length -ne $record.Length -or [ShadowPlayerBeta.SyntheticFixtureOwner]::Identity($record.Lease) -cne $record.Identity) {
                throw 'The prepared legacy file changed.'
            }
        }
    }
}

function New-PreparedLegacyProfile {
    param([Parameter(Mandatory = $true)][string]$WorkingDirectory)
    Assert-HostedCandidateTestEnvironment
    if ($Scenario -cnotin @('v110-upgrade','v110-setup-upgrade')) { throw 'Unexpected legacy profile scenario.' }
    $profile = New-InstalledGuiProfile -WorkingDirectory $WorkingDirectory
    $leases = [Collections.Generic.List[IDisposable]]::new()
    $records = [Collections.Generic.List[object]]::new()
    try {
        [void](New-Item -ItemType Directory -Path $profile.AppState -ErrorAction Stop)
        Set-InstalledFixtureOwner -ProfileRoot $profile.Root -CreatedPath $profile.AppState -Directory $true
        $fixtures = @(
            @{ Path = $profile.Notice; Text = '{"version":"2026-12-13-r1"}' },
            @{ Path = $profile.Preferences; Text = '{"schema":"shadowplayer-app-preferences/1","storage_consent":false,"update_check_permission":false}' }
        )
        $encoding = [Text.UTF8Encoding]::new($false, $true)
        foreach ($fixture in $fixtures) {
            Assert-NoReparseAncestors -Path $fixture.Path
            $bytes = $encoding.GetBytes($fixture.Text)
            $stream = [IO.File]::Open($fixture.Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            try { $stream.Write($bytes, 0, $bytes.Length); $stream.Flush($true) }
            finally { $stream.Dispose() }
            Set-InstalledFixtureOwner -ProfileRoot $profile.Root -CreatedPath $fixture.Path -Directory $false
            $fixture['Sha256'] = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
        }
        foreach ($path in @($profile.Root,$profile.LocalAppData,$profile.RoamingAppData,$profile.TemporaryDirectory,$profile.AppState,
                             $profile.DefaultAppData,$profile.DefaultLocal,$profile.DefaultRoaming)) {
            Assert-NoReparseAncestors -Path $path
            $lease = [ShadowPlayerBeta.SyntheticFixtureOwner]::OpenDirectoryLease($path)
            $leases.Add($lease)
            $records.Add(@{ Path = $path; Directory = $true; Lease = $lease
                Identity = [ShadowPlayerBeta.SyntheticFixtureOwner]::DirectoryIdentity($lease)
                Sddl = (Get-Acl -LiteralPath $path -ErrorAction Stop).Sddl })
        }
        foreach ($fixture in $fixtures) {
            Assert-NoReparseAncestors -Path $fixture.Path
            $lease = [IO.File]::Open($fixture.Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
            $leases.Add($lease)
            $proof = Get-HostedBaselineFileProof -Path $fixture.Path -MaximumLength 4096
            if ($proof.Sha256 -cne $fixture.Sha256 -or $proof.Identity -cne [ShadowPlayerBeta.SyntheticFixtureOwner]::Identity($lease)) {
                throw 'The prepared legacy file could not be verified.'
            }
            $records.Add(@{ Path = $fixture.Path; Directory = $false; Lease = $lease; Identity = $proof.Identity
                Sha256 = $proof.Sha256; Length = $proof.Length; Sddl = (Get-Acl -LiteralPath $fixture.Path -ErrorAction Stop).Sddl })
        }
        $prepared = [pscustomobject]@{ Profile = $profile; Fixtures = $fixtures; Records = $records; Leases = $leases }
        Assert-PreparedLegacyProfile -Prepared $prepared
        return $prepared
    }
    catch {
        foreach ($lease in $leases) { $lease.Dispose() }
        throw
    }
}
# OpenAI-Codex_WindowsProfileAW: Verify only the exact synthetic profile files.
function Assert-InstalledProfileFixtures {
    param($IsolatedProfile, $Fixtures)
    Assert-InstalledDefaultProfileDirectories -IsolatedProfile $IsolatedProfile
    Assert-NoReparseAncestors -Path $IsolatedProfile.AppState
    if (@(Get-ChildItem -LiteralPath $IsolatedProfile.AppState -Force).Count -ne $Fixtures.Count) {
        throw 'Unknown synthetic profile contents changed.'
    }
    foreach ($fixture in $Fixtures) {
        Assert-NoReparseAncestors -Path $fixture.Path
        if ((Get-Sha256Hex -Path $fixture.Path) -cne $fixture.Sha256) {
            throw 'Unknown synthetic profile data changed.'
        }
    }
}

function Test-InstalledUnknownProfileRefusal {
    param([Parameter(Mandatory = $true)][string]$EnginePath,
          [Parameter(Mandatory = $true)][string]$WorkingDirectory,
          [Parameter(Mandatory = $true)][ValidatePattern('^[0-9a-f]{64}$')][string]$ExpectedSha256,
          [switch]$KnownReceipt, [switch]$WithoutReceipt, [switch]$UnknownSchema, $PreparedLegacy)
    $script:profileCheckStage = 'binding'
    $script:profileCheckId = 0
    $script:profileCheckCleanupFailed = $false
    if (($KnownReceipt -and $WithoutReceipt) -or ($KnownReceipt -and $UnknownSchema) -or
        ($WithoutReceipt -and $UnknownSchema)) { throw 'Conflicting synthetic profile cases.' }
    $script:profileCheckStage = 'hash'
    Assert-NoReparseAncestors -Path $EnginePath
    if ((Get-Sha256Hex -Path $EnginePath) -cne $ExpectedSha256) {
        throw 'The installed profile verifier no longer matches the verified payload.'
    }
    $script:profileCheckStage = 'fixture'
    if ($WithoutReceipt) {
        if ($null -eq $PreparedLegacy) { throw 'The legacy profile must be prepared before upgrade.' }
        Assert-PreparedLegacyProfile -Prepared $PreparedLegacy
        $isolatedProfile = $PreparedLegacy.Profile
        $fixtures = $PreparedLegacy.Fixtures
    }
    else {
        if ($null -ne $PreparedLegacy) { throw 'Unexpected prepared legacy profile.' }
        $isolatedProfile = New-InstalledGuiProfile -WorkingDirectory $WorkingDirectory
        [void](New-Item -ItemType Directory -Path $isolatedProfile.AppState -ErrorAction Stop)
        Set-InstalledFixtureOwner -ProfileRoot $isolatedProfile.Root -CreatedPath $isolatedProfile.AppState -Directory $true
        # A recognized legacy notice without a receipt must still be refused.
        $noticeText = if ($WithoutReceipt) { '{"version":"2026-12-13-r1"}' } else { '{"version":"2026-12-16-r1"}' }
        $fixtures = @(
            @{ Path = $isolatedProfile.Notice; Text = $noticeText },
            @{ Path = $isolatedProfile.Preferences; Text = '{"schema":"shadowplayer-app-preferences/1","storage_consent":false,"update_check_permission":false}' }
        )
        if (-not $WithoutReceipt) {
            $receiptText = if ($KnownReceipt) { '{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}' } elseif ($UnknownSchema) {
                '{"schema":"shadowplayer-upgrade-reset/99","version":"1.1.1"}'
            } else { '{"schema":"shadowplayer-upgrade-reset/1","version":"99.0.0"}' }
            $fixtures += @{ Path = (Join-Path $isolatedProfile.AppState 'upgrade-reset-1.1.1.json'); Text = $receiptText }
        }
        $encoding = [Text.UTF8Encoding]::new($false, $true)
        foreach ($fixture in $fixtures) {
            Assert-NoReparseAncestors -Path $fixture.Path
            $bytes = $encoding.GetBytes($fixture.Text)
            $stream = [IO.File]::Open($fixture.Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            try { $stream.Write($bytes, 0, $bytes.Length); $stream.Flush() }
            finally { $stream.Dispose() }
            Set-InstalledFixtureOwner -ProfileRoot $isolatedProfile.Root -CreatedPath $fixture.Path -Directory $false
            $fixture['Sha256'] = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
            if ((Get-Sha256Hex -Path $fixture.Path) -cne $fixture.Sha256) { throw 'Unknown-profile fixture verification failed.' }
        }

    }
    $script:profileCheckStage = 'launch-info'
    $startInfo = New-InstalledGuiStartInfo -ExecutablePath $EnginePath -IsolatedProfile $isolatedProfile
    $startInfo.ArgumentList.Add('--native-engine')
    $startInfo.RedirectStandardInput = $true
    $startInfo.CreateNoWindow = $true
    $startInfo.WindowStyle = [Diagnostics.ProcessWindowStyle]::Hidden
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    $started = $false
    $profileFailure = $null
    $failedStage = $null
    $failedId = 0
    try {
        $script:profileCheckStage = 'start'
        $started = $process.Start()
        if (-not $started) { throw 'The installed profile verifier did not start.' }
        [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $requests = if ($KnownReceipt -or $WithoutReceipt) {
            @(
                @{ id = 1; op = 'ping'; params = @{} },
                @{ id = 2; op = 'profile_check'; params = @{} },
                @{ id = 3; op = 'profile_accept'; params = @{ remember = $true; lang = 0 } },
                @{ id = 4; op = 'profile_preferences'; params = @{ remember = $true; lang = 0 } },
                @{ id = 5; op = 'profile_updates'; params = @{ enabled = $true } },
                @{ id = 6; op = 'profile_forget'; params = @{ confirmed = $true } },
                @{ id = 7; op = 'profile_reset'; params = @{ confirmed = $true } },
                @{ id = 8; op = 'stop'; params = @{} }
            )
        } else {
            @(
                @{ id = 1; op = 'ping'; params = @{} },
                @{ id = 2; op = 'profile_check'; params = @{} },
                @{ id = 3; op = 'profile_reset'; params = @{ confirmed = $true } },
                @{ id = 4; op = 'stop'; params = @{} }
            )
        }
        foreach ($request in $requests) {
            $script:profileCheckId = [int]$request.id
            $script:profileCheckStage = 'write'
            Write-PracticeProtocolMessage -Process $process -Message $request
            $script:profileCheckStage = 'read'
            $line = Read-PracticeProtocolLine -Process $process -TimeoutMilliseconds 60000
            $script:profileCheckStage = 'fixture-recheck'
            Assert-InstalledProfileFixtures -IsolatedProfile $isolatedProfile -Fixtures $fixtures
            $script:profileCheckStage = 'parse'
            $reply = ConvertFrom-Json -InputObject $line -AsHashtable -ErrorAction Stop
            $script:profileCheckStage = 'envelope'
            if ($reply -isnot [System.Collections.IDictionary] -or $reply.Count -ne 3 -or
                @($reply.Keys) -cnotcontains 'id' -or @($reply.Keys) -cnotcontains 'ok' -or
                ($reply.id -isnot [int] -and $reply.id -isnot [long]) -or $reply.id -ne $request.id -or
                $reply.ok -isnot [bool]) { throw 'The installed profile verifier returned an invalid reply.' }
            if ($reply.ok) {
                if (@($reply.Keys) -cnotcontains 'result') { throw 'Invalid profile result envelope.' }
            } elseif (@($reply.Keys) -cnotcontains 'error') { throw 'Invalid profile error envelope.' }
            if ($KnownReceipt -and $request.op -eq 'profile_check') {
                $script:profileCheckStage = 'check-keys'
                # OpenAI-Codex_WindowsProfileAX: Reject error envelopes before reading result.
                if (-not $reply.ok) {
                    if ($reply.error -isnot [string] -or $reply.error -cne 'delegate_error') {
                        $script:profileCheckStage = 'check-error'
                        throw 'The isolated profile returned an unrecognized refusal.'
                    }
                    $script:profileCheckStage = 'check-refused'
                    throw 'The isolated read-only profile was refused.'
                }
                $view = $reply.result
                # OpenAI-Codex_SourceCode02_ProfileStamp
                if ($reply.Count -ne 3 -or -not $reply.ok -or $view -isnot [System.Collections.IDictionary] -or
                    $view.Count -ne 6) {
                    throw 'The isolated read-only profile did not report the expected state.'
                }
                foreach ($key in @('reset', 'accepted', 'updates', 'lang', 'remember', 'stamp')) {
                    if (@($view.Keys) -cnotcontains $key) {
                        throw 'The isolated read-only profile did not report the expected state.'
                    }
                }
                $script:profileCheckStage = 'check-state'
                if ($view.reset -isnot [bool] -or $view.reset -or
                    $view.accepted -isnot [bool] -or -not $view.accepted -or
                    $view.updates -isnot [bool] -or $view.updates -or
                    $view.remember -isnot [bool] -or $view.remember -or
                    ($view.lang -isnot [long] -and $view.lang -isnot [int]) -or $view.lang -ne 0 -or
                    $view.stamp -isnot [string] -or $view.stamp -cnotmatch '\A[0-9a-f]{64}\z') {
                    throw 'The isolated read-only profile did not report the expected state.'
                }
            }
            elseif ($request.op -like 'profile_*') {
                $script:profileCheckStage = 'refusal'
                if ($reply.Count -ne 3 -or $reply.ok -or $reply.error -isnot [string] -or $reply.error -cne 'delegate_error') {
                    throw 'Synthetic profile access was not refused.'
                }
            }
            else {
                $script:profileCheckStage = if ($request.op -eq 'ping') { 'ping' } else { 'control' }
                if ($reply.Count -ne 3 -or -not $reply.ok -or $reply.result -isnot [System.Collections.IDictionary]) {
                    throw 'The installed profile verifier did not acknowledge its control request.'
                }
                if (($request.op -eq 'ping' -and ($reply.result.Count -ne 1 -or @($reply.result.Keys) -cnotcontains 'version' -or $reply.result.version -isnot [string] -or $reply.result.version -cne '1.1.1')) -or
                    ($request.op -eq 'stop' -and $reply.result.Count -ne 0)) {
                    throw 'The installed profile verifier control reply did not match.'
                }
            }
        }
        $script:profileCheckStage = 'stdin-close'
        $process.StandardInput.Close()
        $script:profileCheckStage = 'exit'
        if (-not $process.WaitForExit(15000) -or $process.ExitCode -ne 0) {
            throw 'The installed profile verifier did not close normally.'
        }
        $script:profileCheckStage = 'eof'
        $extra = [byte[]]::new(1)
        $read = $process.StandardOutput.BaseStream.ReadAsync($extra, 0, 1)
        if (-not $read.Wait(5000) -or $read.Result -ne 0) { throw 'The installed profile verifier returned extra output.' }
    }
    catch {
        $profileFailure = $_
        $failedStage = $script:profileCheckStage
        $failedId = $script:profileCheckId
    }
    finally {
        try {
            $script:profileCheckStage = 'cleanup'
            $script:profileCheckId = 0
            if ($started -and -not $process.HasExited) {
                try { $process.Kill(); [void]$process.WaitForExit(5000) } catch { }
            }
            $process.Dispose()
            Assert-InstalledProfileFixtures -IsolatedProfile $isolatedProfile -Fixtures $fixtures
        }
        catch {
            $script:profileCheckCleanupFailed = $true
            if ($null -eq $profileFailure) {
                $profileFailure = $_
                $failedStage = 'cleanup'
                $failedId = 0
            }
        }
    }
    if ($null -ne $profileFailure) {
        $script:profileCheckStage = $failedStage
        $script:profileCheckId = $failedId
        throw $profileFailure
    }
    $script:profileCheckStage = 'complete'
}

# OpenAI-Codex_HomeGateBC: filter only the verified winit event target for returning-home checks.
function Get-ReturningHomeWindows {
    param([Parameter(Mandatory = $true)][uint32]$ProcessId)
    $windows = @([ShadowPlayerFirstRunUi.NativeWindow]::GetVisibleOwnedWindows($ProcessId))
    $main = @($windows | Where-Object {
        $_.ProcessId -eq $ProcessId -and $_.ThreadId -ne 0 -and $_.Title -ceq 'ShadowPlayer' -and
        $_.Visible -and -not $_.HasOwner -and -not $_.Minimized -and $_.ClassKind -eq 3 -and
        -not $_.WinitEventTarget -and $_.Width -gt 0 -and $_.Height -gt 0
    })
    if ($main.Count -ne 1) { return $windows }
    $helpers = @($windows | Where-Object {
        $_.Handle -ne $main[0].Handle -and $_.ProcessId -eq $ProcessId -and
        $_.ThreadId -eq $main[0].ThreadId -and $_.ThreadId -ne 0 -and
        $_.Visible -and -not $_.HasOwner -and -not $_.Minimized -and
        [string]::IsNullOrEmpty($_.Title) -and $_.Width -gt 0 -and $_.Height -gt 0 -and $_.WinitEventTarget
    })
    if ($helpers.Count -ne 1) { return $windows }
    return @($windows | Where-Object { $_.Handle -ne $helpers[0].Handle })
}

function Test-InstalledReturningHome {
    param(
        [Parameter(Mandatory = $true)][string]$ExecutablePath,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory,
        [Parameter(Mandatory = $true)][ValidatePattern('^[0-9a-f]{64}$')][string]$ExpectedSha256
    )

    $script:homeCheckReason = 'prepare'
    $script:homeWindowFlags = 0
    $script:homeWindowCount = 0
    $script:homeMainPresent = $false
    $script:homeExtraClasses = 0
    $script:homeExtraFlags = 0
    $script:homeWinitChecks = 0
    $script:homeWinitStyle = -1
    $script:homeWinitStyleCount = 0
    Assert-NoReparseAncestors -Path $ExecutablePath
    if ((Get-Sha256Hex -Path $ExecutablePath) -cne $ExpectedSha256) {
        throw 'The installed GUI no longer matches the verified payload.'
    }

    $isolatedProfile = New-InstalledGuiProfile -WorkingDirectory $WorkingDirectory
    [void](New-Item -ItemType Directory -Path $isolatedProfile.AppState -ErrorAction Stop)
    Set-InstalledFixtureOwner -ProfileRoot $isolatedProfile.Root -CreatedPath $isolatedProfile.AppState -Directory $true
    Assert-NoReparseAncestors -Path $isolatedProfile.AppState
    # These records describe a synthetic returning visitor in this disposable job only.
    # OpenAI-Codex_SourceCode03: the exact completion receipt distinguishes a returning visitor.
    $fixtures = @(
        @{ Path = $isolatedProfile.Notice; Text = '{"version":"2026-12-16-r1"}' },
        @{ Path = $isolatedProfile.Preferences; Text = '{"schema":"shadowplayer-app-preferences/1","storage_consent":false,"update_check_permission":false}' },
        @{ Path = (Join-Path $isolatedProfile.AppState 'upgrade-reset-1.1.1.json'); Text = '{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}' }
    )
    $encoding = [Text.UTF8Encoding]::new($false, $true)
    foreach ($fixture in $fixtures) {
        $bytes = $encoding.GetBytes($fixture.Text)
        $stream = [IO.File]::Open($fixture.Path, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
        try { $stream.Write($bytes, 0, $bytes.Length); $stream.Flush() }
        finally { $stream.Dispose() }
        Set-InstalledFixtureOwner -ProfileRoot $isolatedProfile.Root -CreatedPath $fixture.Path -Directory $false
        Assert-NoReparseAncestors -Path $fixture.Path
        $fixture['Sha256'] = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($bytes)).ToLowerInvariant()
        if ((Get-Sha256Hex -Path $fixture.Path) -cne $fixture.Sha256) {
            throw 'A synthetic returning-visitor record did not match the fixture.'
        }
    }

    $process = [Diagnostics.Process]::new()
    $process.StartInfo = New-InstalledGuiStartInfo -ExecutablePath $ExecutablePath -IsolatedProfile $isolatedProfile
    $started = $false
    try {
        $startupWatch = [Diagnostics.Stopwatch]::StartNew()
        if (-not $process.Start()) { throw 'The installed returning-visitor GUI did not start.' }
        $started = $true
        [void]$process.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
        [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        Assert-InstalledGuiImage -Process $process -ExecutablePath $ExecutablePath
        $processId = [uint32]$process.Id
        $previousHandle = [IntPtr]::Zero
        $homeHandle = [IntPtr]::Zero
        $deadline = [Diagnostics.Stopwatch]::StartNew()
        # Confirm rendered client content twice on the same responsive native window.
        $homeEvidence = $null
        while ($deadline.ElapsedMilliseconds -lt 60000) {
            if ($process.HasExited) { $script:homeCheckReason = 'process-exited'; throw 'The installed GUI exited before the main window was verified.' }
            $windows = @(Get-ReturningHomeWindows -ProcessId $processId)
            $matchingWindows = @($windows | Where-Object { $_.Title -ceq 'ShadowPlayer' })
            $script:homeWindowFlags = 0
            $script:homeWindowCount = [int][Math]::Min($windows.Count, 9)
            $script:homeMainPresent = $false
            $script:homeExtraClasses = 0
            $script:homeExtraFlags = 0
            $script:homeWinitChecks = 0
            $script:homeWinitStyle = -1
            $script:homeWinitStyleCount = 0
            if ($windows.Count -gt 1) {
                $mainCandidate = $null
                if ($matchingWindows.Count -eq 1 -and $matchingWindows[0].Visible -and
                    -not $matchingWindows[0].HasOwner -and $matchingWindows[0].ClassKind -eq 3 -and
                    -not $matchingWindows[0].Minimized -and $matchingWindows[0].Width -gt 0 -and
                    $matchingWindows[0].Height -gt 0) {
                    $mainCandidate = $matchingWindows[0]
                    $script:homeMainPresent = $true
                }
                # OpenAI-Codex_ReturningHomeAZ: aggregate only fixed Win32 categories.
                # Bits: visible, owned, dialog, tooltip, other class, unknown class,
                # no area, empty title, other title, minimized, visibility changed.
                foreach ($window in $windows) {
                    if ($window.Visible) { $script:homeWindowFlags = $script:homeWindowFlags -bor 1 }
                    else { $script:homeWindowFlags = $script:homeWindowFlags -bor 1024 }
                    if ($window.HasOwner) { $script:homeWindowFlags = $script:homeWindowFlags -bor 2 }
                    switch ($window.ClassKind) {
                        1 { $script:homeWindowFlags = $script:homeWindowFlags -bor 4 }
                        2 { $script:homeWindowFlags = $script:homeWindowFlags -bor 8 }
                        3 { $script:homeWindowFlags = $script:homeWindowFlags -bor 16 }
                        default { $script:homeWindowFlags = $script:homeWindowFlags -bor 32 }
                    }
                    if ($window.Width -le 0 -or $window.Height -le 0) { $script:homeWindowFlags = $script:homeWindowFlags -bor 64 }
                    if ([string]::IsNullOrEmpty($window.Title)) { $script:homeWindowFlags = $script:homeWindowFlags -bor 128 }
                    elseif ($window.Title -cne 'ShadowPlayer') { $script:homeWindowFlags = $script:homeWindowFlags -bor 256 }
                    if ($window.Minimized) { $script:homeWindowFlags = $script:homeWindowFlags -bor 512 }
                    # Exclude only the unique metadata-matching main candidate from diagnostics.
                    # This does not change the required total window count or the capture gate.
                    if ($null -ne $mainCandidate -and $window.Handle -eq $mainCandidate.Handle) { continue }
                    if ($window.DiagnosticClass -in @(1,2,4,8,16,32,64,128,256,512)) {
                        $script:homeExtraClasses = $script:homeExtraClasses -bor $window.DiagnosticClass
                    } else { $script:homeExtraClasses = $script:homeExtraClasses -bor 1 }
                    # Expose style categories only for the verified same-thread helper.
                    if ($null -ne $mainCandidate -and $window.ProcessId -eq $processId -and
                        $window.ThreadId -eq $mainCandidate.ThreadId -and $window.WinitStyleKind -ge 0 -and
                        $window.WinitStyleKind -le 7) {
                        $script:homeWinitStyle = [int]$window.WinitStyleKind
                        $script:homeWinitStyleCount = [Math]::Min(2, $script:homeWinitStyleCount + 1)
                    }
                    if ($window.WinitTargetCheck -ge 1 -and $window.WinitTargetCheck -le 6) {
                        $script:homeWinitChecks = $script:homeWinitChecks -bor (1 -shl ($window.WinitTargetCheck - 1))
                    }
                    if ($window.WinitEventTarget -and $null -ne $mainCandidate -and
                        $window.ThreadId -ne $mainCandidate.ThreadId) {
                        $script:homeWinitChecks = $script:homeWinitChecks -bor 64
                    }
                    if ($window.HasOwner) { $script:homeExtraFlags = $script:homeExtraFlags -bor 1 }
                    if ($null -ne $mainCandidate -and $window.OwnerHandle -ne [IntPtr]::Zero -and
                        $window.OwnerHandle -eq $mainCandidate.Handle) { $script:homeExtraFlags = $script:homeExtraFlags -bor 2 }
                    if ([string]::IsNullOrEmpty($window.Title)) { $script:homeExtraFlags = $script:homeExtraFlags -bor 4 }
                    if ($window.Width -le 0 -or $window.Height -le 0) { $script:homeExtraFlags = $script:homeExtraFlags -bor 8 }
                    if ($window.Visible) { $script:homeExtraFlags = $script:homeExtraFlags -bor 16 }
                    if ($window.Minimized) { $script:homeExtraFlags = $script:homeExtraFlags -bor 32 }
                }
            }
            if ($matchingWindows.Count -gt 1) {
                $script:homeCheckReason = 'multiple-matching'
                throw 'The installed main window was ambiguous.'
            }
            $observedEvidence = $null
            if ($windows.Count -eq 0) { $script:homeCheckReason = 'no-window' }
            elseif ($windows.Count -ne 1) { $script:homeCheckReason = 'multiple-windows' }
            elseif ($matchingWindows.Count -ne 1) { $script:homeCheckReason = 'other-title' }
            elseif (-not $matchingWindows[0].Visible) { $script:homeCheckReason = 'visibility-changed' }
            elseif ($matchingWindows[0].HasOwner) { $script:homeCheckReason = 'owned-window' }
            elseif ($matchingWindows[0].ClassKind -ne 3) { $script:homeCheckReason = 'window-class' }
            elseif ($matchingWindows[0].Minimized) { $script:homeCheckReason = 'minimized' }
            elseif ($matchingWindows[0].Width -le 0 -or $matchingWindows[0].Height -le 0) { $script:homeCheckReason = 'no-size' }
            else {
                $script:homeCheckReason = 'not-responsive'
                if ([ShadowPlayerFirstRunUi.NativeWindow]::IsResponsive($matchingWindows[0].Handle, $processId, 3000)) {
                    $script:homeCheckReason = 'capture-error'
                    $capture = [ShadowPlayerFirstRunUi.NativeClientProof]::CaptureDetailed(
                        $matchingWindows[0].Handle, $processId, 'ShadowPlayer', 1500
                    )
                    $observedEvidence = $capture.Evidence
                    if ($null -eq $observedEvidence) {
                        $script:homeCheckReason = switch ($capture.Reason) {
                            1 { 'capture-identity' }
                            2 { 'capture-size' }
                            3 { 'capture-dc' }
                            4 { 'capture-bitmap' }
                            5 { 'capture-select' }
                            6 { 'capture-print' }
                            7 { 'capture-pixels' }
                            8 { 'capture-changed' }
                            default { 'capture-error' }
                        }
                    }
                }
            }
            if ($null -ne $observedEvidence) {
                $observedHandle = $matchingWindows[0].Handle
                if ($observedHandle -eq $previousHandle) {
                    $homeHandle = $observedHandle
                    $homeEvidence = $observedEvidence
                    $startupWatch.Stop()
                    break
                }
                $script:homeCheckReason = if ($previousHandle -eq [IntPtr]::Zero) { 'repeat-pending' } else { 'repeat-window-changed' }
                $previousHandle = $observedHandle
            }
            else { $previousHandle = [IntPtr]::Zero }
            Start-Sleep -Milliseconds 250
        }
        if ($homeHandle -eq [IntPtr]::Zero) {
            throw 'No responsive installed main window with rendered client content was verified.'
        }
        Assert-InstalledGuiImage -Process $process -ExecutablePath $ExecutablePath
        # OpenAI-Codex_SourceCode03: sample only the verified process at stable home.
        $rssBytes = 'unavailable'
        $cpuMs = 'unavailable'
        $sampleRefreshed = $false
        try { $process.Refresh(); $sampleRefreshed = $true } catch { }
        if ($sampleRefreshed) {
            try {
                $rss = $process.WorkingSet64
                if ($rss -gt 0) { $rssBytes = $rss.ToString([Globalization.CultureInfo]::InvariantCulture) }
            } catch { }
            try {
                $cpu = [long][Math]::Floor($process.TotalProcessorTime.TotalMilliseconds)
                if ($cpu -ge 0) { $cpuMs = $cpu.ToString([Globalization.CultureInfo]::InvariantCulture) }
            } catch { }
        }
        # OpenAI-Codex_SourceCode01: Sample only this verified process at the same home window.
        $verifiedProcessHandle = $process.Handle
        $idleSamples = @()
        $idleStartTick = $null
        $idleEndTick = $null
        foreach ($idlePhase in @('start', 'end')) {
            if ($idlePhase -eq 'end') { Start-Sleep -Milliseconds 3000 }
            if ($process.HasExited -or $process.Id -ne $processId -or $process.Handle -ne $verifiedProcessHandle) {
                throw 'The verified installed GUI process changed during idle sampling.'
            }
            Assert-InstalledGuiImage -Process $process -ExecutablePath $ExecutablePath
            $idleWindows = @(Get-ReturningHomeWindows -ProcessId $processId)
            if ($idleWindows.Count -ne 1 -or $idleWindows[0].Handle -ne $homeHandle -or
                $idleWindows[0].Title -cne 'ShadowPlayer' -or $idleWindows[0].Minimized -or
                -not $idleWindows[0].Visible -or $idleWindows[0].HasOwner -or $idleWindows[0].ClassKind -ne 3 -or
                $null -eq [ShadowPlayerFirstRunUi.NativeClientProof]::Capture($homeHandle, $processId, 'ShadowPlayer', 1500) -or
                -not [ShadowPlayerFirstRunUi.NativeWindow]::IsResponsive($homeHandle, $processId, 3000)) {
                throw 'The verified installed home window changed during idle sampling.'
            }
            try {
                $tick = [Diagnostics.Stopwatch]::GetTimestamp()
                if ($idlePhase -eq 'start') { $idleStartTick = $tick } else { $idleEndTick = $tick }
            } catch { }
            $idleRss = 'unavailable'
            $idleCpuTicks = $null
            try {
                $process.Refresh()
                try {
                    $rss = $process.WorkingSet64
                    if ($rss -gt 0) { $idleRss = $rss.ToString([Globalization.CultureInfo]::InvariantCulture) }
                } catch { }
                try {
                    $ticks = $process.TotalProcessorTime.Ticks
                    if ($ticks -ge 0) { $idleCpuTicks = $ticks }
                } catch { }
            } catch { }
            $idleSamples += @{ Rss = $idleRss; CpuTicks = $idleCpuTicks }
        }
        $idleElapsed = 'unavailable'
        $idleCpuDelta = 'unavailable'
        if ($null -ne $idleStartTick -and $null -ne $idleEndTick -and
            $idleEndTick -gt $idleStartTick -and [Diagnostics.Stopwatch]::Frequency -gt 0) {
            $elapsed = [long][Math]::Floor(($idleEndTick - $idleStartTick) * 1000.0 / [Diagnostics.Stopwatch]::Frequency)
            $idleElapsed = $elapsed.ToString([Globalization.CultureInfo]::InvariantCulture)
        }
        if ($null -ne $idleSamples[0].CpuTicks -and $null -ne $idleSamples[1].CpuTicks -and
            $idleSamples[1].CpuTicks -ge $idleSamples[0].CpuTicks) {
            $delta = [long][Math]::Floor(($idleSamples[1].CpuTicks - $idleSamples[0].CpuTicks) / 10000.0)
            $idleCpuDelta = $delta.ToString([Globalization.CultureInfo]::InvariantCulture)
        }
        $script:installedHomeIdleSample = 'INSTALLED_HOME_IDLE_SAMPLE elapsed_ms={0} cpu_delta_ms={1} rss_start_bytes={2} rss_end_bytes={3}' -f $idleElapsed, $idleCpuDelta, $idleSamples[0].Rss, $idleSamples[1].Rss
        $confirmedWindows = @(Get-ReturningHomeWindows -ProcessId $processId)
        if ($confirmedWindows.Count -ne 1 -or $confirmedWindows[0].Handle -ne $homeHandle -or
            $confirmedWindows[0].Title -cne 'ShadowPlayer' -or $confirmedWindows[0].Minimized -or
            -not $confirmedWindows[0].Visible -or $confirmedWindows[0].HasOwner -or $confirmedWindows[0].ClassKind -ne 3 -or
            $null -eq [ShadowPlayerFirstRunUi.NativeClientProof]::Capture($homeHandle, $processId, 'ShadowPlayer', 1500)) {
            throw 'The verified installed main window did not accept its close request.'
        }
        Confirm-InstalledClientResize -Window $homeHandle -ProcessId $processId -Initial $homeEvidence
        $closeWatch = [Diagnostics.Stopwatch]::StartNew()
        if (-not [ShadowPlayerFirstRunUi.NativeWindow]::CloseWithWmClose($homeHandle, $processId, 'ShadowPlayer', 5000)) {
            throw 'The verified installed main window did not accept its close request.'
        }
        $exited = $process.WaitForExit(15000)
        $closeWatch.Stop()
        if (-not $exited -or $process.ExitCode -ne 0 -or
            [ShadowPlayerFirstRunUi.NativeWindow]::IsOwnedWindow($homeHandle, $processId)) {
            throw 'The installed main window did not close with normal process exit.'
        }
    }
    finally {
        if ($started -and -not $process.HasExited) {
            try { $process.Kill(); [void]$process.WaitForExit(5000) } catch { }
        }
        $process.Dispose()
    }

    Assert-InstalledDefaultProfileDirectories -IsolatedProfile $isolatedProfile
    Assert-NoReparseAncestors -Path $isolatedProfile.AppState
    if (@(Get-ChildItem -LiteralPath $isolatedProfile.AppState -Force).Count -ne $fixtures.Count) {
        throw 'The installed GUI changed the synthetic profile contents.'
    }
    foreach ($fixture in $fixtures) {
        Assert-NoReparseAncestors -Path $fixture.Path
        $item = Get-Item -LiteralPath $fixture.Path -Force -ErrorAction Stop
        if ($item.PSIsContainer -or $item.LinkType -or (Get-Sha256Hex -Path $item.FullName) -cne $fixture.Sha256) {
            throw 'The installed GUI changed a synthetic returning-visitor record.'
        }
    }
    # OpenAI-Codex_SourceCode03: emit only after the full installation check succeeds.
    $script:installedHomeSample = 'INSTALLED_HOME_SAMPLE startup_ms={0} rss_bytes={1} cpu_ms={2} close_ms={3}' -f `
        $startupWatch.ElapsedMilliseconds,$rssBytes,$cpuMs,$closeWatch.ElapsedMilliseconds
}

function Test-HostedSetupSourceEvidence {
    param(
        [IO.Stream]$OutputStream,
        [byte[]]$Buffer,
        [Threading.Tasks.Task[int]]$PendingRead,
        [string]$ExpectedSource
    )
    $expected = [Text.Encoding]::ASCII.GetBytes("SHADOWPLAYER_SETUP_SOURCE_READY=$ExpectedSource`n")
    $offset = 0
    $timer = [Diagnostics.Stopwatch]::StartNew()
    try {
        while ($offset -lt $expected.Length) {
            $remaining = 2000 - [int]$timer.ElapsedMilliseconds
            if ($remaining -le 0 -or -not $PendingRead.Wait($remaining)) { return $false }
            $count = $PendingRead.GetAwaiter().GetResult()
            if ($count -le 0 -or $count -gt ($expected.Length - $offset)) { return $false }
            $end = $offset + $count
            for ($index = $offset; $index -lt $end; $index++) {
                if ($Buffer[$index] -ne $expected[$index]) { return $false }
            }
            $offset = $end
            if ($offset -lt $expected.Length) {
                $PendingRead = $OutputStream.ReadAsync($Buffer, $offset, $Buffer.Length - $offset)
            }
        }
        # A complete ASCII record is sufficient even if a descendant still holds the pipe open.
        return $true
    }
    catch {
        return $false
    }
}

function Get-InstallerReturnCode {
    param([Parameter(Mandatory = $true)][string]$Executable, [Parameter(Mandatory = $true)][string[]]$Arguments, [Parameter(Mandatory = $true)][string]$WorkingDirectory, [switch]$TrackFreshRefusal, [switch]$CaptureSetupCheck, [switch]$TrackRollback)
    if ($CaptureSetupCheck) {
        if ($Arguments.Count -ne 1 -or $Arguments[0] -cne '--ci-silent') { throw 'Invalid setup check request.' }
        if (-not [ShadowPlayerBeta.SetupCheckSink]::VerifySynthetic()) { throw 'setup check parser self-check failed' }
        $script:consentSetupCheck = $null
    }
    if ($TrackFreshRefusal) { $script:freshRefusalPhase = 'fixture process prepare' }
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
        if ($TrackFreshRefusal) { $script:freshRefusalPhase = 'fixture process start' }
        if (-not $process.Start()) { throw 'process start failed' }
        if ($TrackRollback) {
            $script:rollbackProof.ChildStarted = $true
            if ($script:rollbackProof.Attempt -ceq 'rollback') { [Console]::WriteLine('SHADOWPLAYER_ROLLBACK_STAGE=setup-started') }
            else { [Console]::WriteLine('SHADOWPLAYER_ROLLBACK_STAGE=modified-setup-started') }
        }
        if ($TrackFreshRefusal) { $script:freshRefusalPhase = 'fixture process wait' }
        [void]$process.StandardOutput.BaseStream.CopyToAsync([IO.Stream]::Null)
        $setupSink = $null
        $setupRead = $null
        if ($CaptureSetupCheck) {
            $setupSink = [ShadowPlayerBeta.SetupCheckSink]::new()
            $setupRead = $process.StandardError.BaseStream.CopyToAsync($setupSink)
        }
        else { [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null) }
        if (-not $process.WaitForExit(180000)) {
            try { $process.Kill($true) } catch { }

            throw 'process timed out after 180 seconds'
        }
        if ($TrackRollback) {
            $script:rollbackProof.ExitCode = [int]$process.ExitCode
            $script:rollbackProof.SetupReturned = $true
            # Only fixed stages and allowlisted exit codes may reach the hosted console.
            $exitCategory = if ($script:rollbackProof.ExitCode -in @(0,2,1602,1603,3010)) {
                $script:rollbackProof.ExitCode.ToString([Globalization.CultureInfo]::InvariantCulture)
            } else { 'other' }
            if ($script:rollbackProof.Attempt -ceq 'rollback') { [Console]::WriteLine('SHADOWPLAYER_ROLLBACK_STAGE=setup-returned exit=' + $exitCategory) }
            else { [Console]::WriteLine('SHADOWPLAYER_ROLLBACK_STAGE=modified-setup-returned exit=' + $exitCategory) }
        }
        if ($CaptureSetupCheck) {
            if (-not $setupRead.Wait(5000)) { throw 'setup check output timed out' }
            if ($setupSink.Complete()) {
                $script:consentSetupCheck = @{ Phase = $setupSink.Phase; Rc = $setupSink.ResultCode }
            }
        }
        if ($TrackFreshRefusal) { $script:freshRefusalPhase = 'fixture install' }
        return [int]$process.ExitCode
    }
    finally { $process.Dispose() }
}

# OpenAI-Codex_SC02: Accept one fixed ASCII record from the pinned full Setup only.
function Assert-SetupCheckOnly {
    param(
        [Parameter(Mandatory = $true)][string]$SetupPath,
        [Parameter(Mandatory = $true)][ValidatePattern('^[0-9A-Fa-f]{64}$')][string]$ExpectedSha256,
        [Parameter(Mandatory = $true)][ValidateSet('new','current','legacy')][string]$ExpectedState,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory
    )
    Assert-NoReparseAncestors -Path $SetupPath
    if ((Get-Sha256Hex -Path $SetupPath) -cne $ExpectedSha256.ToLowerInvariant()) {
        throw 'Setup check identity failed.'
    }
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = $SetupPath
    $start.WorkingDirectory = $WorkingDirectory
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    Set-MinimalWindowsChildEnvironment -StartInfo $start -TemporaryDirectory $WorkingDirectory
    $start.ArgumentList.Add('--check-only')
    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $start
    $stdout = [ShadowPlayerBeta.SetupCheckSink]::new()
    $stderr = [ShadowPlayerBeta.SetupCheckSink]::new()
    $started = $false
    $clock = [Diagnostics.Stopwatch]::StartNew()
    try {
        if (-not $process.Start()) { throw 'Setup check could not start.' }
        $started = $true
        $process.StandardInput.Close()
        $outTask = $process.StandardOutput.BaseStream.CopyToAsync($stdout)
        $errTask = $process.StandardError.BaseStream.CopyToAsync($stderr)
        $remaining = [int](30000 - $clock.ElapsedMilliseconds)
        if ($remaining -le 0 -or -not $process.WaitForExit($remaining)) { throw 'Setup check timed out.' }
        $remaining = [int](30000 - $clock.ElapsedMilliseconds)
        if ($remaining -le 0 -or -not [Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]@($outTask,$errTask), $remaining)) {
            throw 'Setup check streams timed out.'
        }
        if ($process.ExitCode -ne 0 -or -not $stdout.MatchesOnly('SP_SETUP_CHECK_ONLY_V1:' + $ExpectedState) -or -not $stderr.IsEmpty) {
            throw 'Setup check protocol rejected.'
        }
        Assert-NoReparseAncestors -Path $SetupPath
        if ((Get-Sha256Hex -Path $SetupPath) -cne $ExpectedSha256.ToLowerInvariant()) {
            throw 'Setup check identity changed.'
        }
    }
    finally {
        if ($started -and -not $process.HasExited) {
            try { $process.Kill($true); [void]$process.WaitForExit(5000) } catch { }
        }
        $process.Dispose()
        $stdout.Dispose()
        $stderr.Dispose()
        $clock.Stop()
    }
}

# OpenAI-Codex_SourceCode03: return only allowlisted MSI action and numeric codes.
function Get-SyntheticMsiFailureDiagnostic {
    param([Parameter(Mandatory = $true)][string]$Path)
    $diagnostic = @{ Action = 'unavailable'; Errors = 'unavailable'; Notes = 'unavailable' }
    try {
        if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $diagnostic }
        Assert-NoReparseAncestors -Path $Path
        $item = Get-Item -LiteralPath $Path -Force
        if ($item.Length -le 0 -or $item.Length -gt 16777216 -or
            ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) { return $diagnostic }
        $summaryText = Get-MsiFailureSummary -Path $Path
        $actionMatch = [regex]::Match($summaryText, '^firstFailureAction=([A-Za-z][A-Za-z0-9_]*)[;]')
        if ($actionMatch.Success) {
            foreach ($action in @(
                'INSTALL','AppSearch','LaunchConditions','CostInitialize','FileCost','CostFinalize','InstallValidate',
                'InstallInitialize','ProcessComponents','UnpublishFeatures','RemoveRegistryValues','WriteRegistryValues',
                'RegisterProduct','PublishFeatures','PublishProduct','InstallFinalize','UNKNOWN','NOT_FOUND'
            )) {
                if ($actionMatch.Groups[1].Value -ieq $action) { $diagnostic.Action = $action; break }
            }
        }
        $codeMatch = [regex]::Match($summaryText, 'codesNearFailure=\[Error:(none|[0-9]{4}(?:,[0-9]{4}){0,3});Note:(none|[0-9]{4}(?:,[0-9]{4}){0,3})\]')
        if ($codeMatch.Success) {
            $allowedCodes = @(
                '1303','1310','1402','1406','1601','1602','1603','1605','1612','1618','1619','1620','1622',
                '1625','1633','1638','1706','1719','1721','1722','1723','1904','1925','2203','2205','2228',
                '2262','2265','2732','2753'
            )
            foreach ($kind in @('Errors','Notes')) {
                $groupIndex = if ($kind -ceq 'Errors') { 1 } else { 2 }
                $value = $codeMatch.Groups[$groupIndex].Value
                if ($value -ceq 'none') { $diagnostic[$kind] = 'none'; continue }
                $codes = @($value.Split(',') | ForEach-Object {
                    if ($_ -cin $allowedCodes) { $_ } else { 'other' }
                } | Select-Object -Unique)
                $diagnostic[$kind] = $codes -join ','
            }
        }
    }
    catch { return $diagnostic }
    return $diagnostic
}

# OpenAI-Codex_SourceCode03: create a registry-only, per-user MSI for refusal checks.
function New-SyntheticRelatedMsi {
    param(
        [Parameter(Mandatory = $true)][string]$Directory,
        [Parameter(Mandatory = $true)][string]$Version
    )
    if ($Version -cnotin @('1.0.0','1.0.9','1.1.0','1.1.1','1.1.2')) { throw 'Invalid synthetic fixture version.' }
    $nonce = [Guid]::NewGuid().ToString('N')
    $product = [Guid]::NewGuid().ToString('B').ToUpperInvariant()
    $package = [Guid]::NewGuid().ToString('B').ToUpperInvariant()
    $component = [Guid]::NewGuid().ToString('B').ToUpperInvariant()
    if ($product -cin $script:guardedProductCodes -or $package -ceq $product -or $component -ceq $product) {
        throw 'Synthetic fixture identifiers overlap a guarded identity.'
    }
    $name = "ShadowPlayer synthetic refusal $nonce"
    $registryPath = "Software\ShadowPlayerHostedSynthetic\$nonce"
    $existingKey = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($registryPath, $false)
    if ($null -ne $existingKey) {
        $existingKey.Dispose()
        throw 'Synthetic registry location already exists.'
    }
    $msiPath = Join-Path $Directory "synthetic-$nonce.msi"
    $sentinelPath = Join-Path $Directory "synthetic-$nonce.txt"
    if ((Get-ProductState -ProductCode $product) -ne -1 -or
        (Test-Path -LiteralPath $msiPath) -or (Test-Path -LiteralPath $sentinelPath)) {
        throw 'Synthetic fixture identity or destination already exists.'
    }
    $sentinelBytes = [Text.Encoding]::UTF8.GetBytes("Synthetic refusal fixture $nonce")
    $stream = [IO.File]::Open($sentinelPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
    try { $stream.Write($sentinelBytes, 0, $sentinelBytes.Length) } finally { $stream.Dispose() }

    $installer = New-WindowsInstallerCom
    $database = $null
    $summary = $null
    try {
        $database = $installer.OpenDatabase($msiPath, 3)
        # OpenAI-Codex_SourceCode03: set the code page before creating database tables.
        $summary = $database.SummaryInformation(20)
        $summary.Property(1) = 0
        [void]$summary.Persist()
        Release-ComReference $summary
        $summary = $null
        foreach ($definition in @(
            'CREATE TABLE `Property` (`Property` CHAR(72) NOT NULL, `Value` CHAR(0) NOT NULL PRIMARY KEY `Property`)',
            'CREATE TABLE `Directory` (`Directory` CHAR(72) NOT NULL, `Directory_Parent` CHAR(72), `DefaultDir` CHAR(255) NOT NULL PRIMARY KEY `Directory`)',
            'CREATE TABLE `Feature` (`Feature` CHAR(38) NOT NULL, `Feature_Parent` CHAR(38), `Title` CHAR(64), `Description` CHAR(255), `Display` SHORT, `Level` SHORT NOT NULL, `Directory_` CHAR(72), `Attributes` SHORT NOT NULL PRIMARY KEY `Feature`)',
            'CREATE TABLE `Component` (`Component` CHAR(72) NOT NULL, `ComponentId` CHAR(38), `Directory_` CHAR(72) NOT NULL, `Attributes` SHORT NOT NULL, `Condition` CHAR(255), `KeyPath` CHAR(72) PRIMARY KEY `Component`)',
            'CREATE TABLE `FeatureComponents` (`Feature_` CHAR(38) NOT NULL, `Component_` CHAR(72) NOT NULL PRIMARY KEY `Feature_`, `Component_`)',
            'CREATE TABLE `File` (`File` CHAR(72) NOT NULL, `Component_` CHAR(72) NOT NULL, `FileName` CHAR(255) NOT NULL, `FileSize` LONG NOT NULL, `Version` CHAR(72), `Language` CHAR(20), `Attributes` SHORT NOT NULL, `Sequence` SHORT NOT NULL PRIMARY KEY `File`)',
            'CREATE TABLE `Media` (`DiskId` SHORT NOT NULL, `LastSequence` LONG NOT NULL, `DiskPrompt` CHAR(64), `Cabinet` CHAR(255), `VolumeLabel` CHAR(32), `Source` CHAR(72) PRIMARY KEY `DiskId`)',
            'CREATE TABLE `Registry` (`Registry` CHAR(72) NOT NULL, `Root` SHORT NOT NULL, `Key` CHAR(255) NOT NULL, `Name` CHAR(255), `Value` CHAR(255), `Component_` CHAR(72) NOT NULL PRIMARY KEY `Registry`)',
            'CREATE TABLE `InstallExecuteSequence` (`Action` CHAR(72) NOT NULL, `Condition` CHAR(255), `Sequence` SHORT NOT NULL PRIMARY KEY `Action`)'
        )) { Add-MsiTable -Database $database -Definition $definition }
        foreach ($pair in @(
            @('ProductCode',$product), @('UpgradeCode',$script:expectedUpgradeCode),
            @('ProductName',$name), @('ProductVersion',$Version),
            @('ProductLanguage','1033'), @('Manufacturer','ShadowPlayer hosted synthetic fixture')
        )) {
            Add-MsiRow -Installer $installer -Database $database -Table 'Property' -Columns @('Property','Value') -Values $pair
        }
        Add-MsiRow -Installer $installer -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir') -Values @('TARGETDIR',$null,'SourceDir')
        Add-MsiRow -Installer $installer -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir') -Values @('LocalAppDataFolder','TARGETDIR','.')
        Add-MsiRow -Installer $installer -Database $database -Table 'Feature' -Columns @('Feature','Feature_Parent','Title','Level','Directory_','Attributes') -Values @('Fixture',$null,'Synthetic fixture',1,'LocalAppDataFolder',0)
        Add-MsiRow -Installer $installer -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','KeyPath') -Values @('FixtureComponent',$component,'LocalAppDataFolder',260,'FixtureMarker')
        Add-MsiRow -Installer $installer -Database $database -Table 'FeatureComponents' -Columns @('Feature_','Component_') -Values @('Fixture','FixtureComponent')
        Add-MsiRow -Installer $installer -Database $database -Table 'Registry' -Columns @('Registry','Root','Key','Name','Value','Component_') -Values @('FixtureMarker',1,$registryPath,'Identity',$nonce,'FixtureComponent')
        $sequenceRows = @(
            @('CostInitialize',800), @('FileCost',900), @('CostFinalize',1000),
            @('InstallValidate',1400), @('InstallInitialize',1500), @('ProcessComponents',1600),
            @('UnpublishFeatures',1800), @('RemoveRegistryValues',2600), @('WriteRegistryValues',5000),
            @('RegisterProduct',6100), @('PublishFeatures',6300), @('PublishProduct',6400), @('InstallFinalize',6600)
        )
        foreach ($row in $sequenceRows) {
            Add-MsiRow -Installer $installer -Database $database -Table 'InstallExecuteSequence' -Columns @('Action','Sequence') -Values $row
        }
        $summary = $database.SummaryInformation(20)
        $summary.Property(1) = 0
        $summary.Property(3) = $name
        $summary.Property(4) = 'ShadowPlayer hosted synthetic fixture'
        $summary.Property(6) = 'Registry-only current-user refusal fixture'
        $summary.Property(7) = 'x64;1033'
        $summary.Property(9) = $package
        $summary.Property(14) = 500
        # OpenAI-Codex_SourceCode03: limited privileges, with no compressed payload.
        $summary.Property(15) = 8
        [void]$summary.Persist()
        Release-ComReference $summary
        $summary = $null
        [void]$database.Commit()
    }
    finally {
        Release-ComReference $summary
        Release-ComReference $database
        Release-ComReference $installer
    }
    # Reopen read-only before any installation and verify the generated identities.
    $installer = New-WindowsInstallerCom
    $database = $null
    $summary = $null
    try {
        $database = $installer.OpenDatabase($msiPath, 0)
        $properties = Get-MsiPropertyMap -Database $database
        $summary = $database.SummaryInformation(0)
        if ($properties['ProductCode'] -cne $product -or $properties['UpgradeCode'] -cne $script:expectedUpgradeCode -or
            $properties['ProductVersion'] -cne $Version -or $properties['ProductName'] -cne $name -or
            [string]$summary.Property(9) -cne $package) {
            throw 'Synthetic MSI identity verification failed.'
        }
        # OpenAI-Codex_SourceCode03: verify registry-only tables and the action sequence.
        $directoryRows = @(Read-MsiRows -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir'))
        $fileRows = @(Read-MsiRows -Database $database -Table 'File' -Columns @('File'))
        $mediaRows = @(Read-MsiRows -Database $database -Table 'Media' -Columns @('DiskId'))
        if ($properties.ContainsKey('ALLUSERS') -or $properties.ContainsKey('MSIINSTALLPERUSER') -or
            [int]$summary.Property(15) -ne 8 -or $directoryRows.Count -ne 2 -or $fileRows.Count -ne 0 -or $mediaRows.Count -ne 0 -or
            @($directoryRows | Where-Object { $_.Directory -ceq 'TARGETDIR' -and $null -eq $_.Directory_Parent -and $_.DefaultDir -ceq 'SourceDir' }).Count -ne 1 -or
            @($directoryRows | Where-Object { $_.Directory -ceq 'LocalAppDataFolder' -and $_.Directory_Parent -ceq 'TARGETDIR' -and $_.DefaultDir -ceq '.' }).Count -ne 1) {
            throw 'Synthetic MSI must remain a limited-privilege, file-free current-user package.'
        }
        $registryRows = @(Read-MsiRows -Database $database -Table 'Registry' -Columns @('Registry','Root','Key','Name','Value','Component_'))
        $componentRows = @(Read-MsiRows -Database $database -Table 'Component' -Columns @('Component','ComponentId','Directory_','Attributes','KeyPath'))
        $featureRows = @(Read-MsiRows -Database $database -Table 'FeatureComponents' -Columns @('Feature_','Component_'))
        $actions = @(Read-MsiRows -Database $database -Table 'InstallExecuteSequence' -Columns @('Action','Condition','Sequence'))
        if ($registryRows.Count -ne 1 -or $registryRows[0].Registry -cne 'FixtureMarker' -or
            $registryRows[0].Root -cne '1' -or $registryRows[0].Key -cne $registryPath -or
            $registryRows[0].Name -cne 'Identity' -or $registryRows[0].Value -cne $nonce -or
            $registryRows[0].Component_ -cne 'FixtureComponent' -or
            $componentRows.Count -ne 1 -or $componentRows[0].Component -cne 'FixtureComponent' -or
            $componentRows[0].ComponentId -cne $component -or $componentRows[0].Directory_ -cne 'LocalAppDataFolder' -or
            $componentRows[0].Attributes -cne '260' -or $componentRows[0].KeyPath -cne 'FixtureMarker' -or
            $featureRows.Count -ne 1 -or $featureRows[0].Feature_ -cne 'Fixture' -or
            $featureRows[0].Component_ -cne 'FixtureComponent' -or $actions.Count -ne $sequenceRows.Count) {
            throw 'Synthetic MSI table verification failed.'
        }
        foreach ($expectedRow in $sequenceRows) {
            if (@($actions | Where-Object {
                $_.Action -ceq $expectedRow[0] -and $null -eq $_.Condition -and $_.Sequence -ceq [string]$expectedRow[1]
            }).Count -ne 1) { throw 'Synthetic MSI action sequence verification failed.' }
        }
    }
    finally {
        Release-ComReference $summary
        Release-ComReference $database
        Release-ComReference $installer
    }
    return @{
        Product = $product; Package = $package; Name = $name; Version = $Version
        RegistryPath = $registryPath; Marker = $nonce; MsiPath = $msiPath
        MsiHash = (Get-Sha256Hex -Path $msiPath); SentinelPath = $sentinelPath
        SentinelHash = (Get-Sha256Hex -Path $sentinelPath)
    }
}

function Assert-SyntheticRelatedIdentity {
    param([Parameter(Mandatory = $true)]$Fixture)
    if ([ShadowPlayerBeta.CurrentUserMsiRegistration]::SingleRelatedProduct() -cne $Fixture.Product -or
        (Get-ProductState -ProductCode $Fixture.Product) -ne 5) {
        throw 'The synthetic related product is not the sole installed product.'
    }
    $installer = New-WindowsInstallerCom
    try {
        if ([string]$installer.ProductInfo($Fixture.Product, 'InstalledProductName') -cne $Fixture.Name -or
            [string]$installer.ProductInfo($Fixture.Product, 'VersionString') -cne $Fixture.Version -or
            [string]$installer.ProductInfo($Fixture.Product, 'PackageCode') -cne $Fixture.Package) {
            throw 'Synthetic product registration does not match the created fixture.'
        }
    }
    finally { Release-ComReference $installer }
    $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($Fixture.RegistryPath, $false)
    try {
        if ($null -eq $key -or [string]$key.GetValue('Identity') -cne $Fixture.Marker) {
            throw 'Synthetic registry marker changed.'
        }
    }
    finally { if ($null -ne $key) { $key.Dispose() } }
    if ((Get-Sha256Hex -Path $Fixture.MsiPath) -cne $Fixture.MsiHash -or
        (Get-Sha256Hex -Path $Fixture.SentinelPath) -cne $Fixture.SentinelHash) {
        throw 'Synthetic fixture bytes changed.'
    }
}

# OpenAI-Codex_SourceCode03: inspect the actual MSI before attempting refusal cases.
function Assert-FreshOnlyMsiContract {
    param([Parameter(Mandatory = $true)][string]$Path)
    $installer = New-WindowsInstallerCom
    $database = $null
    try {
        $database = $installer.OpenDatabase($Path, 0)
        $properties = Get-MsiPropertyMap -Database $database
        $upgrade = @(Read-MsiRows -Database $database -Table 'Upgrade' -Columns @('UpgradeCode','VersionMin','VersionMax','Attributes','Remove','ActionProperty'))
        $conditions = @(Read-MsiRows -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description'))
        $sequence = @(Read-MsiRows -Database $database -Table 'InstallExecuteSequence' -Columns @('Action'))
        if ($properties['ProductCode'] -cne $script:expectedProductCode -or $properties['ProductVersion'] -cne $expectedVersion -or
            $properties['SecureCustomProperties'] -cne 'SPOLDER;SPNEWER' -or $upgrade.Count -ne 2 -or
            @($upgrade | Where-Object { $_.UpgradeCode -ceq $script:expectedUpgradeCode -and $_.ActionProperty -ceq 'SPOLDER' -and
                $null -eq $_.VersionMin -and $_.VersionMax -ceq $expectedVersion -and $_.Attributes -ceq '2' -and $null -eq $_.Remove }).Count -ne 1 -or
            @($upgrade | Where-Object { $_.UpgradeCode -ceq $script:expectedUpgradeCode -and $_.ActionProperty -ceq 'SPNEWER' -and
                $_.VersionMin -ceq $expectedVersion -and $null -eq $_.VersionMax -and $_.Attributes -ceq '258' -and $null -eq $_.Remove }).Count -ne 1 -or
            $conditions.Count -ne 3 -or
            @($conditions | Where-Object { $_.Condition -ceq 'VersionNT64 AND (Installed OR SPWINDOWSBUILD >= 10240)' -and
                $_.Description -ceq 'ShadowPlayer Snapshot v1.1.1 requires 64-bit Windows 10 or later. Removal of an existing installation remains available.' }).Count -ne 1 -or
            @($conditions | Where-Object { $_.Condition -ceq 'Installed OR (NOT SPOLDER AND NOT SPNEWER)' -and
                $_.Description -ceq 'This fresh-only package cannot change another ShadowPlayer installation. Use the verified upgrade package.' }).Count -ne 1 -or
            @($conditions | Where-Object { $_.Condition -ceq 'Installed OR (NOT DISABLEROLLBACK AND NOT RollbackDisabled)' -and
                $_.Description -ceq 'Windows Installer rollback must be enabled before installing or upgrading ShadowPlayer.' }).Count -ne 1 -or
            @($sequence | Where-Object { $_.Action -ceq 'RemoveExistingProducts' }).Count -ne 0) {
            throw 'The supplied MSI is not the fresh-only artifact.'
        }
    }
    finally { Release-ComReference $database; Release-ComReference $installer }
}

# OpenAI-Codex_SourceCode03: expose only fixed exception categories and script line numbers.
function Save-FreshRefusalDiagnostic {
    param([Parameter(Mandatory = $true)]$ErrorRecord)
    if ($null -ne $script:freshRefusalDiagnostic) { return }
    $line = 'unavailable'
    $stack = [string]$ErrorRecord.ScriptStackTrace
    $match = [regex]::Match($stack, [regex]::Escape($PSCommandPath) + ': line ([0-9]+)', [Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if ($match.Success) { $line = $match.Groups[1].Value }
    elseif ($null -ne $ErrorRecord.InvocationInfo -and $ErrorRecord.InvocationInfo.ScriptName -ceq $PSCommandPath) {
        $number = Get-PositiveInvocationScriptLine -ErrorRecord $ErrorRecord
        if ($null -ne $number) { $line = [string]$number }
    }
    $category = 'other'
    $exception = $ErrorRecord.Exception
    for ($depth = 0; $null -ne $exception -and $depth -lt 8; $depth++) {
        if ($exception -is [System.Management.Automation.ParameterBindingException]) { $category = 'parameter-binding' }
        elseif ($exception -is [Runtime.InteropServices.COMException]) { $category = 'com' }
        elseif ($exception -is [ComponentModel.Win32Exception]) { $category = 'win32' }
        elseif ($exception -is [UnauthorizedAccessException]) { $category = 'access' }
        elseif ($exception -is [IO.IOException]) { $category = 'io' }
        elseif ($exception -is [InvalidOperationException]) { $category = 'invalid-operation' }
        elseif ($exception -is [System.Management.Automation.RuntimeException] -and $category -eq 'other') { $category = 'powershell' }
        $exception = $exception.InnerException
    }
    $script:freshRefusalDiagnostic = @{ Line = $line; Type = $category }
}

function Test-FreshOnlyRelatedProductRefusal {
    param(
        [Parameter(Mandatory = $true)][ValidateSet('msi','exe')][string]$Kind,
        [Parameter(Mandatory = $true)][string]$MsiPath,
        [Parameter(Mandatory = $true)][string]$SetupPath,
        [Parameter(Mandatory = $true)][string]$RunnerTemporaryDirectory,
        [Parameter(Mandatory = $true)][string]$InstallRoot,
        [Parameter(Mandatory = $true)][string]$MsiExec
    )
    Assert-HostedCandidateTestEnvironment
    if ($env:GITHUB_JOB -cne 'installed-fresh' -or $Scenario -cne 'fresh') {
        throw 'Synthetic refusal checks require the installed-fresh job and fresh scenario.'
    }
    Assert-FreshOnlyMsiContract -Path $MsiPath
    if ([ShadowPlayerBeta.CurrentUserMsiRegistration]::SingleRelatedProduct() -or
        (Test-Path -LiteralPath $InstallRoot)) {
        throw 'A related product or installation directory already exists; refusing synthetic checks.'
    }
    $directory = Join-Path $RunnerTemporaryDirectory ('ShadowPlayerSyntheticRefusal-' + [Guid]::NewGuid().ToString('N'))
    if (Test-Path -LiteralPath $directory) { throw 'Synthetic fixture directory already exists.' }
    [void][IO.Directory]::CreateDirectory($directory)
    Assert-NoReparseAncestors -Path $directory
    foreach ($version in @('1.0.0','1.0.9','1.1.0','1.1.1','1.1.2')) {
        $script:freshRefusalPhase = 'fixture creation'
        $script:freshRefusalVersion = $version
        $script:freshRefusalState = 'unavailable'
        $script:freshRefusalResult = 'unavailable'
        $script:freshRefusalMsiDiagnostic = @{ Action = 'unavailable'; Errors = 'unavailable'; Notes = 'unavailable' }
        $fixtureOutput = @(New-SyntheticRelatedMsi -Directory $directory -Version $version)
        if ($fixtureOutput.Count -ne 1 -or $fixtureOutput[0] -isnot [Collections.IDictionary]) {
            throw 'Synthetic fixture output was not a single identity.'
        }
        $fixture = $fixtureOutput[0]
        foreach ($field in @('Product','Package','Name','Version','RegistryPath','Marker','MsiPath','MsiHash','SentinelPath','SentinelHash')) {
            if (-not $fixture.Contains($field) -or $fixture[$field] -isnot [string] -or [string]::IsNullOrWhiteSpace($fixture[$field])) {
                throw 'Synthetic fixture identity is incomplete.'
            }
        }
        if ($fixture.Count -ne 10 -or $fixture.Version -cne $version -or $fixture.Marker -cnotmatch '^[0-9a-f]{32}$' -or
            $fixture.RegistryPath -cne ("Software\ShadowPlayerHostedSynthetic\" + $fixture.Marker) -or
            $fixture.MsiPath -cne (Join-Path $directory ("synthetic-" + $fixture.Marker + '.msi')) -or
            $fixture.SentinelPath -cne (Join-Path $directory ("synthetic-" + $fixture.Marker + '.txt')) -or
            $fixture.MsiHash -notmatch '^[0-9A-Fa-f]{64}$' -or $fixture.SentinelHash -notmatch '^[0-9A-Fa-f]{64}$') {
            throw 'Synthetic fixture identity is invalid.'
        }
        $attempted = $false
        $checkFailure = $null
        $cleanupFailure = $null
        $phase = 'fixture preflight'
        $script:freshRefusalPhase = $phase
        try {
            $related = [ShadowPlayerBeta.CurrentUserMsiRegistration]::SingleRelatedProduct()
            $state = Get-ProductState -ProductCode $fixture.Product
            if ($state -ge -7 -and $state -le 5) { $script:freshRefusalState = [string]$state }
            if ($related -or $state -ne -1) {
                throw 'A related or matching product appeared before fixture installation.'
            }
            $phase = 'fixture install'
            $script:freshRefusalPhase = $phase
            $attempted = $true
            $fixtureLog = Join-Path $directory ("fixture-" + $fixture.Marker + '.log')
            $code = Get-InstallerReturnCode -Executable $MsiExec -Arguments @('/i',$fixture.MsiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$fixtureLog) -WorkingDirectory $RunnerTemporaryDirectory -TrackFreshRefusal
            $script:freshRefusalResult = [string]$code
            if ($code -notin @(0,3010)) {
                $phase = "fixture install (exit $code)"
                $script:freshRefusalPhase = $phase
                $script:freshRefusalMsiDiagnostic = Get-SyntheticMsiFailureDiagnostic -Path $fixtureLog
                throw 'Synthetic fixture installation failed.'
            }
            $phase = 'fixture identity'
            $script:freshRefusalPhase = $phase
            $state = Get-ProductState -ProductCode $fixture.Product
            $script:freshRefusalState = if ($state -ge -7 -and $state -le 5) { [string]$state } else { 'unavailable' }
            Assert-SyntheticRelatedIdentity -Fixture $fixture
            $phase = 'candidate refusal'
            $script:freshRefusalPhase = $phase
            $log = Join-Path $directory ("refusal-" + $fixture.Marker + '.log')
            if ($Kind -ceq 'msi') {
                $code = Get-InstallerReturnCode -Executable $MsiExec -Arguments @('/i',$MsiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$log) -WorkingDirectory $RunnerTemporaryDirectory
                $script:freshRefusalResult = [string]$code
                if ($code -ne 1603 -or -not (Test-Path -LiteralPath $log -PathType Leaf)) {
                    $phase = "MSI refusal (exit $code)"
                    $script:freshRefusalPhase = $phase
                    throw 'Fresh MSI did not return the expected launch-condition failure.'
                }
                $logItem = Get-Item -LiteralPath $log
                if ($logItem.Length -gt 16777216 -or ($logItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw 'The MSI refusal log is not a bounded regular file.'
                }
                $logText = [IO.File]::ReadAllText($log)
                if (-not $logText.Contains('This fresh-only package cannot change another ShadowPlayer installation. Use the verified upgrade package.') -or
                    $logText -notmatch 'Action ended[^\r\n]*:\s*LaunchConditions\.\s*Return value 3\.') {
                    throw 'The MSI did not report the expected fresh-only launch condition.'
                }
            }
            else {
                $code = Get-InstallerReturnCode -Executable $SetupPath -Arguments @('--ci-silent') -WorkingDirectory $RunnerTemporaryDirectory
                $script:freshRefusalResult = [string]$code
                if ($code -ne 0x535001) {
                    $phase = "Setup refusal (exit $code)"
                    $script:freshRefusalPhase = $phase
                    throw 'Fresh Setup did not return the related-product refusal code.'
                }
            }
            $phase = 'post-refusal preservation'
            $script:freshRefusalPhase = $phase
            Assert-SyntheticRelatedIdentity -Fixture $fixture
            Assert-GuardedProductAbsent -ProductCode $script:expectedProductCode
            if (Test-Path -LiteralPath $InstallRoot) { throw 'The candidate installation directory appeared after refusal.' }
        }
        catch {
            $checkFailure = $phase
            Save-FreshRefusalDiagnostic -ErrorRecord $_
        }
        finally {
            if ($attempted) {
                try {
                    if ((Get-ProductState -ProductCode $fixture.Product) -ne -1) {
                        Assert-SyntheticRelatedIdentity -Fixture $fixture
                        $uninstallLog = Join-Path $directory ("uninstall-" + $fixture.Marker + '.log')
                        $uninstallCode = Get-InstallerReturnCode -Executable $MsiExec -Arguments @('/x',$fixture.Product,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$uninstallLog) -WorkingDirectory $RunnerTemporaryDirectory
                        if ($uninstallCode -notin @(0,3010) -or (Get-ProductState -ProductCode $fixture.Product) -ne -1) {
                            $cleanupFailure = "removal exit $uninstallCode or retained registration"
                        }
                        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($fixture.RegistryPath, $false)
                        try {
                            if ($null -ne $key -and $null -ne $key.GetValue('Identity')) {
                                $cleanupFailure = 'synthetic registry marker remains'
                            }
                        }
                        finally { if ($null -ne $key) { $key.Dispose() } }
                    }
                }
                catch { $cleanupFailure = 'identity or removal verification failed' }
            }
        }
        if ($null -ne $cleanupFailure) {
            $script:freshRefusalPhase = "fixture cleanup: $cleanupFailure"
            throw 'Synthetic fixture cleanup failed.'
        }
        if ($null -ne $checkFailure) { throw "Synthetic refusal failed during $checkFailure." }
        if ([ShadowPlayerBeta.CurrentUserMsiRegistration]::SingleRelatedProduct()) {
            throw 'A related product remains after synthetic fixture cleanup.'
        }
    }
}

# OpenAI-Codex_SourceCode03: exercise an unknown related product without touching user data.
function Test-UnknownRelatedUpgradeRefusal {
    param([Parameter(Mandatory = $true)][ValidateSet('msi','exe')][string]$Kind,
          [Parameter(Mandatory = $true)][string]$MsiPath,
          [Parameter(Mandatory = $true)][string]$SetupPath,
          [Parameter(Mandatory = $true)][string]$MsiExec,
          [Parameter(Mandatory = $true)][string]$RunnerDirectory,
          [Parameter(Mandatory = $true)][string]$InstallRoot,
          [Parameter(Mandatory = $true)][object[]]$Snapshot)
    Assert-HostedCandidateTestEnvironment
    if ($env:GITHUB_JOB -cne 'installed-candidate' -or $Scenario -cne 'v110-upgrade' -or
        $env:CANDIDATE_SCENARIO -cne $Scenario -or $env:CANDIDATE_KIND -cne $Kind -or
        $env:UPGRADE_BASELINE_MODE -cne 'archive' -or
        [ShadowPlayerBeta.CurrentUserMsiRegistration]::SingleRelatedProduct() -or
        (Test-Path -LiteralPath $InstallRoot)) {
        throw 'Unknown-product refusal requires a clean matching hosted upgrade job.'
    }
    $directory = Join-Path $RunnerDirectory ('ShadowPlayerUnknownRelated-' + [Guid]::NewGuid().ToString('N'))
    if (Test-Path -LiteralPath $directory) { throw 'The synthetic fixture directory already exists.' }
    [void](New-Item -ItemType Directory -Path $directory -ErrorAction Stop)
    Assert-NoReparseAncestors -Path $directory
    $created = @(New-SyntheticRelatedMsi -Directory $directory -Version '1.0.9')
    if ($created.Count -ne 1 -or $created[0] -isnot [Collections.IDictionary]) {
        throw 'The synthetic fixture did not return one identity.'
    }
    $fixture = $created[0]
    foreach ($field in @('Product','Package','Name','Version','RegistryPath','Marker','MsiPath','MsiHash','SentinelPath','SentinelHash')) {
        if (-not $fixture.Contains($field) -or $fixture[$field] -isnot [string] -or [string]::IsNullOrWhiteSpace($fixture[$field])) {
            throw 'The synthetic fixture identity is incomplete.'
        }
    }
    if ($fixture.Count -ne 10 -or $fixture.Version -cne '1.0.9' -or $fixture.Marker -cnotmatch '^[0-9a-f]{32}$' -or
        $fixture.Product -cnotmatch '^\{[0-9A-F-]{36}\}$' -or $fixture.Product -cin $guardedProductCodes -or
        $fixture.RegistryPath -cne ('Software\ShadowPlayerHostedSynthetic\' + $fixture.Marker) -or
        $fixture.MsiPath -cne (Join-Path $directory ('synthetic-' + $fixture.Marker + '.msi')) -or
        $fixture.SentinelPath -cne (Join-Path $directory ('synthetic-' + $fixture.Marker + '.txt')) -or
        $fixture.MsiHash -cnotmatch '^[0-9A-Fa-f]{64}$' -or $fixture.SentinelHash -cnotmatch '^[0-9A-Fa-f]{64}$' -or
        (Get-ProductState -ProductCode $fixture.Product) -ne -1 -or
        [ShadowPlayerBeta.CurrentUserMsiRegistration]::SingleRelatedProduct()) {
        throw 'The synthetic fixture identity is invalid or already registered.'
    }
    $attempted = $false
    try {
        $fixtureLog = Join-Path $directory 'fixture-install.log'
        $attempted = $true
        $code = Get-InstallerReturnCode -Executable $MsiExec -Arguments @('/i',$fixture.MsiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$fixtureLog) -WorkingDirectory $RunnerDirectory
        if ($code -notin @(0,3010)) { throw 'The synthetic related product could not be installed.' }
        Assert-SyntheticRelatedIdentity -Fixture $fixture
        Assert-SyntheticLearningSnapshotPreserved -Records $Snapshot
        if ($Kind -ceq 'msi') {
            $installer = New-WindowsInstallerCom
            $database = $null
            try {
                $database = $installer.OpenDatabase($MsiPath,0)
                $conditions = @(Read-MsiRows -Database $database -Table 'LaunchCondition' -Columns @('Condition','Description') | Where-Object {
                    $_.Condition -cmatch '\bSPOLDER\b' -and $_.Condition -cmatch '\bSPPREVIOUS110\b' -and -not [string]::IsNullOrWhiteSpace([string]$_.Description)
                })
                if ($conditions.Count -ne 1) { throw 'The MSI unknown-product launch condition is not uniquely identifiable.' }
                $refusalDescription = [string]$conditions[0].Description
            }
            finally {
                if ($null -ne $database) { Release-ComReference $database }
                Release-ComReference $installer
            }
            $refusalLog = Join-Path $directory 'candidate-refusal.log'
            $code = Get-InstallerReturnCode -Executable $MsiExec -Arguments @('/i',$MsiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$refusalLog) -WorkingDirectory $RunnerDirectory
            if ($code -ne 1603 -or -not (Test-Path -LiteralPath $refusalLog -PathType Leaf)) {
                throw 'The MSI did not reject the unknown related product.'
            }
            Assert-NoReparseAncestors -Path $refusalLog
            $logItem = Get-Item -LiteralPath $refusalLog -Force
            if ($logItem.Length -le 0 -or $logItem.Length -gt 16777216) { throw 'The refusal log exceeds the test bound.' }
            $logText = [IO.File]::ReadAllText($refusalLog)
            if (-not $logText.Contains($refusalDescription) -or $logText -notmatch 'Action ended[^\r\n]*:\s*LaunchConditions\.\s*Return value 3\.') {
                throw 'The MSI did not report its unknown-product launch condition.'
            }
        }
        else {
            $logRoot = Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA 'KingsleyHK0323') 'ShadowPlayer') 'InstallerLogs'
            Assert-NoReparseAncestors -Path $logRoot
            $priorNames = @()
            if (Test-Path -LiteralPath $logRoot -PathType Container) {
                $priorNames = @(Get-ChildItem -LiteralPath $logRoot -Filter 'Setup-*.msi.log' -File -Force | ForEach-Object { $_.Name })
                if ($priorNames.Count -gt 256) { throw 'The private installer log inventory exceeds the test bound.' }
            }
            $code = Get-InstallerReturnCode -Executable $SetupPath -Arguments @('--ci-silent') -WorkingDirectory $RunnerDirectory
            if ($code -ne 2) { throw 'Setup did not reject the unknown related product.' }
            if (Test-Path -LiteralPath $logRoot -PathType Container) {
                Assert-NoReparseAncestors -Path $logRoot
                $newLogs = @(Get-ChildItem -LiteralPath $logRoot -Filter 'Setup-*.msi.log' -File -Force | Where-Object { $_.Name -cnotin $priorNames })
                if ($newLogs.Count -ne 0) { throw 'Setup started Windows Installer for an unknown related product.' }
            }
        }
        Assert-SyntheticRelatedIdentity -Fixture $fixture
        Assert-GuardedProductAbsent -ProductCode $expectedProductCode
        if (Test-Path -LiteralPath $InstallRoot) { throw 'The candidate directory appeared after refusal.' }
        Assert-SyntheticLearningSnapshotPreserved -Records $Snapshot
    }
    finally {
        if ($attempted -and (Get-ProductState -ProductCode $fixture.Product) -ne -1) {
            # Never uninstall an identity that no longer matches this exact fixture.
            Assert-SyntheticRelatedIdentity -Fixture $fixture
            $removeLog = Join-Path $directory 'fixture-remove.log'
            $removeCode = Get-InstallerReturnCode -Executable $MsiExec -Arguments @('/x',$fixture.Product,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$removeLog) -WorkingDirectory $RunnerDirectory
            if ($removeCode -notin @(0,3010) -or (Get-ProductState -ProductCode $fixture.Product) -ne -1) {
                throw 'The exact synthetic fixture could not be removed.'
            }
            $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($fixture.RegistryPath,$false)
            try {
                if ($null -ne $key -and $null -ne $key.GetValue('Identity')) { throw 'The synthetic registry marker remains.' }
            }
            finally { if ($null -ne $key) { $key.Dispose() } }
        }
    }
    if ([ShadowPlayerBeta.CurrentUserMsiRegistration]::SingleRelatedProduct()) {
        throw 'A related product remains after the synthetic refusal check.'
    }
    Assert-SyntheticLearningSnapshotPreserved -Records $Snapshot
}

function Get-UserUninstallKey {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    $keyPath = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\' + $ProductCode
    return [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($keyPath, $false)
}

function Assert-UserUninstallEntryAbsent {
    param([Parameter(Mandatory = $true)][string]$ProductCode)
    $key = Get-UserUninstallKey -ProductCode $ProductCode
    if ($null -eq $key) { return }
    $key.Dispose()
    throw 'A guarded product already has a current-user uninstall entry; refusing to modify it.'
}

function Assert-Registration {
    param(
        [Parameter(Mandatory = $true)][ValidateSet('{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}','{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}','{88286D65-1B19-4DE5-9623-CD172180311A}','{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}')][string]$ProductCode,
        [Parameter(Mandatory = $true)][string]$ExpectedName,
        [Parameter(Mandatory = $true)][string]$ExpectedVersion
    )
    if ((Get-ProductState -ProductCode $ProductCode) -ne 5) { throw 'Windows Installer did not register the product for the current user' }
    $state = Get-CurrentUserMsiProductValue -ProductCode $ProductCode -Property 'State'
    $name = Get-CurrentUserMsiProductValue -ProductCode $ProductCode -Property 'InstalledProductName'
    $version = Get-CurrentUserMsiProductValue -ProductCode $ProductCode -Property 'VersionString'
    $publisher = Get-CurrentUserMsiProductValue -ProductCode $ProductCode -Property 'Publisher'
    if (-not [StringComparer]::Ordinal.Equals($state,'5') -or
        -not [StringComparer]::Ordinal.Equals($name,$ExpectedName) -or
        -not [StringComparer]::Ordinal.Equals($version,$ExpectedVersion) -or
        -not [StringComparer]::Ordinal.Equals($publisher,'KingsleyHK0323')) {
        throw 'Windows Installer current-user product identity does not match the expected product.'
    }
    $key = Get-UserUninstallKey -ProductCode $ProductCode
    if ($null -ne $key) {
        try {
            if ([string]$key.GetValue('DisplayName') -cne $ExpectedName -or
                [string]$key.GetValue('DisplayVersion') -cne $ExpectedVersion -or
                [string]$key.GetValue('Publisher') -cne 'KingsleyHK0323') {
                throw 'The current-user uninstall display identity does not match the expected product.'
            }
        }
        finally { $key.Dispose() }
    }
}

function Assert-Shortcut {
    param(
        [Parameter(Mandatory = $true)][string]$ShortcutPath,
        [Parameter(Mandatory = $true)][string]$ExpectedTarget,
        [Parameter(Mandatory = $true)][string]$ExpectedDescription
    )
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
            if ([string]$shortcut.Description -cne $ExpectedDescription) {
                throw 'the Start Menu shortcut description does not match the expected product identity'
            }
        }
        finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shortcut) }
    }
    finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($shell) }
}

function Assert-PeIdentity {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$ExpectedProductName,
        [Parameter(Mandatory = $true)][string]$ExpectedFileDescription,
        [Parameter(Mandatory = $true)][string]$ExpectedFileVersion,
        [Parameter(Mandatory = $true)][string]$ExpectedProductVersion
    )
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { throw 'A required executable is missing for PE identity validation.' }
    Assert-NoReparseAncestors -Path $Path
    $versionInfo = [Diagnostics.FileVersionInfo]::GetVersionInfo($Path)
    if ([string]$versionInfo.ProductName -cne $ExpectedProductName -or
        [string]$versionInfo.CompanyName -cne 'KingsleyHK0323' -or
        [string]$versionInfo.FileDescription -cne $ExpectedFileDescription) {
        throw 'Executable PE product, company, or description identity does not match.'
    }
    if ([string]$versionInfo.FileVersion -cne $ExpectedFileVersion) {
        throw 'Executable PE file version does not match.'
    }
    if ([string]$versionInfo.ProductVersion -cne $ExpectedProductVersion) {
        throw 'Executable PE product version does not match.'
    }
}

function Get-VerifiedMsiPackageCode {
    param(
        [Parameter(Mandatory = $true)][string]$Path,
        [Parameter(Mandatory = $true)][string]$ExpectedName,
        [Parameter(Mandatory = $true)][string]$ExpectedVersion,
        [Parameter(Mandatory = $true)][string]$ExpectedProductCode,
        [Parameter(Mandatory = $true)][string]$ExpectedUpgradeCode
    )
    $com = New-WindowsInstallerCom
    $database = $null
    $summary = $null
    try {
        $database = $com.OpenDatabase($Path,0)
        $properties = Get-MsiPropertyMap -Database $database
        foreach ($pair in @(
            @('ProductName',$ExpectedName),@('ProductVersion',$ExpectedVersion),@('Manufacturer','KingsleyHK0323'),
            @('ProductCode',$ExpectedProductCode),@('UpgradeCode',$ExpectedUpgradeCode)
        )) {
            if (-not $properties.ContainsKey($pair[0]) -or $properties[$pair[0]] -cne $pair[1]) {
                throw 'MSI identity does not match the expected product.'
            }
        }
        $summary = $database.SummaryInformation(0)
        return [string]$summary.Property(9)
    }
    finally {
        if ($null -ne $summary) { Release-ComReference $summary }
        if ($null -ne $database) { Release-ComReference $database }
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($com)
    }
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
            [void]$expected.Add([pscustomobject]@{ Path = $relativePath; Size = [long]$file.FileSize; Sha256 = (Get-Sha256Hex -Path $cab.FullName); Marker = $registryId })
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
        public bool HasOwner { get; set; }
        public int ClassKind { get; set; }
        public IntPtr OwnerHandle { get; set; }
        public int DiagnosticClass { get; set; }
        public uint ThreadId { get; set; }
        public bool WinitEventTarget { get; set; }
        public int WinitTargetCheck { get; set; }
        public int WinitStyleKind { get; set; }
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

        [StructLayout(LayoutKind.Sequential)]
        private struct POINT {
            public int X;
            public int Y;
        }

        [DllImport("kernel32.dll")]
        private static extern uint GetProcessId(IntPtr process);
        [DllImport("kernel32.dll", EntryPoint = "QueryFullProcessImageNameW",
            CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
        private static extern bool QueryFullProcessImageName(IntPtr process, uint flags,
            StringBuilder path, ref int length);

        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool EnumWindows(EnumWindowsCallback callback, IntPtr lParam);
        [DllImport("user32.dll")]
        private static extern bool EnumChildWindows(IntPtr parent, EnumWindowsCallback callback, IntPtr lParam);
        [DllImport("user32.dll")]
        private static extern IntPtr GetParent(IntPtr hWnd);
        [DllImport("user32.dll")]
        private static extern IntPtr GetWindow(IntPtr hWnd, uint command);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern int GetClassName(IntPtr hWnd, StringBuilder className, int maxCount);
        [DllImport("user32.dll", EntryPoint = "GetWindowLongW", SetLastError = true)]
        private static extern int GetWindowLong(IntPtr hWnd, int index);
        [DllImport("user32.dll")]
        private static extern bool GetClientRect(IntPtr hWnd, out RECT rect);
        [DllImport("user32.dll")]
        private static extern bool ClientToScreen(IntPtr hWnd, ref POINT point);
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

        // OpenAI-Codex_ReturningHomeAZ: return fixed categories without exposing class names.
        // Diagnostic bits: unknown, IME, MSCTF, tooltip, dialog, console, CIC, winit, window class, other.
        private static int GetClassKind(IntPtr hWnd, out int diagnosticClass, out bool winitTargetClass) {
            diagnosticClass = 1;
            winitTargetClass = false;
            var name = new StringBuilder(256);
            int length = GetClassName(hWnd, name, name.Capacity);
            if (length <= 0) return 0;
            string value = name.ToString();
            if (length < name.Capacity - 1) {
                winitTargetClass = String.Equals(value, "Winit Thread Event Target", StringComparison.Ordinal);
                if (winitTargetClass) diagnosticClass = 128;
                else if (String.Equals(value, "IME", StringComparison.OrdinalIgnoreCase)) diagnosticClass = 2;
                else if (String.Equals(value, "MSCTFIME UI", StringComparison.OrdinalIgnoreCase)) diagnosticClass = 4;
                else if (String.Equals(value, "tooltips_class32", StringComparison.OrdinalIgnoreCase)) diagnosticClass = 8;
                else if (String.Equals(value, "#32770", StringComparison.Ordinal)) diagnosticClass = 16;
                else if (String.Equals(value, "ConsoleWindowClass", StringComparison.OrdinalIgnoreCase)) diagnosticClass = 32;
                else if (String.Equals(value, "CicMarshalWnd", StringComparison.OrdinalIgnoreCase)) diagnosticClass = 64;
                else if (String.Equals(value, "winit", StringComparison.OrdinalIgnoreCase) ||
                         String.Equals(value, "WinitWindowClass", StringComparison.OrdinalIgnoreCase)) diagnosticClass = 128;
                else if (String.Equals(value, "Window Class", StringComparison.OrdinalIgnoreCase)) diagnosticClass = 256;
                else diagnosticClass = 512;
            }
            if (String.Equals(value, "#32770", StringComparison.Ordinal)) return 1;
            if (String.Equals(value, "tooltips_class32", StringComparison.OrdinalIgnoreCase)) return 2;
            return 3;
        }

        // OpenAI-Codex_HomeWindowBD: fixed checks for the winit thread event target.
        // -1 is another class, 0 is verified, and 1..6 are fixed rejection categories.
        private static bool HasEmptyWindowTitle(IntPtr hWnd) {
            Marshal.SetLastPInvokeError(0);
            int length = GetWindowTextLength(hWnd);
            if (length != 0 || Marshal.GetLastWin32Error() != 0) return false;
            var title = new StringBuilder(2);
            Marshal.SetLastPInvokeError(0);
            int copied = GetWindowText(hWnd, title, title.Capacity);
            return copied == 0 && Marshal.GetLastWin32Error() == 0;
        }

        private static int CheckWinitEventTarget(IntPtr hWnd, uint processId, uint threadId,
                bool targetClass, bool emptyTitle, IntPtr owner, bool hasArea, out int styleKind) {
            styleKind = -1;
            if (!targetClass) return -1;
            if (!emptyTitle || threadId == 0 || owner != IntPtr.Zero || !hasArea ||
                !IsWindowVisible(hWnd) || IsIconic(hWnd)) return 1;
            Marshal.SetLastPInvokeError(0);
            uint style = unchecked((uint)GetWindowLong(hWnd, -16));
            if (Marshal.GetLastWin32Error() != 0) return 2;
            // Validate the ordinary style after verifying the helper identity.
            Marshal.SetLastPInvokeError(0);
            uint extended = unchecked((uint)GetWindowLong(hWnd, -20));
            if (Marshal.GetLastWin32Error() != 0) return 4;
            // Windows may add WS_EX_WINDOWEDGE (0x100). All other bits remain exact.
            if ((extended & ~0x00000100u) != 0x080800A0u) return 5;
            uint currentProcess;
            uint currentThread = GetWindowThreadProcessId(hWnd, out currentProcess);
            int diagnosticClass;
            bool currentTargetClass;
            GetClassKind(hWnd, out diagnosticClass, out currentTargetClass);
            if (currentThread != threadId || currentProcess != processId || !currentTargetClass ||
                GetWindow(hWnd, 4) != IntPtr.Zero || !IsWindowVisible(hWnd) ||
                IsIconic(hWnd) || !HasEmptyWindowTitle(hWnd)) return 6;
            // Report only fixed bits after the class, identity and extended style are verified.
            // WS_VISIBLE | WS_POPUP is required; WS_CLIPSIBLINGS is the only optional bit.
            styleKind = ((style & 0x90000000u) == 0x90000000u ? 1 : 0) |
                ((style & 0x04000000u) != 0 ? 2 : 0) | ((style & ~0x94000000u) != 0 ? 4 : 0);
            if ((style & ~0x04000000u) != 0x90000000u) return 3;
            return 0;
        }

        public static WindowSnapshot[] GetVisibleOwnedWindows(uint targetProcessId) {
            var results = new List<WindowSnapshot>();
            EnumWindowsCallback callback = delegate(IntPtr hWnd, IntPtr lParam) {
                uint processId;
                uint threadId = GetWindowThreadProcessId(hWnd, out processId);
                if (threadId == 0 || processId != targetProcessId || !IsWindowVisible(hWnd)) return true;

                Marshal.SetLastPInvokeError(0);
                int titleLength = GetWindowTextLength(hWnd);
                int titleError = Marshal.GetLastWin32Error();
                var title = new StringBuilder(Math.Min(Math.Max(titleLength + 1, 1), 512));
                Marshal.SetLastPInvokeError(0);
                int copiedTitle = GetWindowText(hWnd, title, title.Capacity);
                bool emptyTitle = titleLength == 0 && titleError == 0 && copiedTitle == 0 && Marshal.GetLastWin32Error() == 0;
                RECT rect;
                bool hasRect = GetWindowRect(hWnd, out rect);
                IntPtr owner = GetWindow(hWnd, 4);
                int diagnosticClass;
                bool targetClass;
                int classKind = GetClassKind(hWnd, out diagnosticClass, out targetClass);
                int winitStyleKind;
                int winitCheck = CheckWinitEventTarget(hWnd, processId, threadId, targetClass, emptyTitle, owner,
                    hasRect && rect.Right > rect.Left && rect.Bottom > rect.Top, out winitStyleKind);
                results.Add(new WindowSnapshot {
                    Handle = hWnd,
                    ProcessId = processId,
                    Title = title.ToString(),
                    Width = hasRect ? rect.Right - rect.Left : 0,
                    Height = hasRect ? rect.Bottom - rect.Top : 0,
                    Visible = IsWindowVisible(hWnd),
                    Minimized = IsIconic(hWnd),
                    HasOwner = owner != IntPtr.Zero,
                    OwnerHandle = owner,
                    ClassKind = classKind,
                    DiagnosticClass = diagnosticClass,
                    ThreadId = threadId,
                    WinitEventTarget = winitCheck == 0,
                    WinitTargetCheck = winitCheck,
                    WinitStyleKind = winitStyleKind
                });
                return true;
            };
            if (!EnumWindows(callback, IntPtr.Zero)) {
                throw new InvalidOperationException("Visible windows could not be enumerated.");
            }
            GC.KeepAlive(callback);
            return results.ToArray();
        }

        public static string GetProcessImagePath(IntPtr process, uint expectedProcessId) {
            if (expectedProcessId == 0 || GetProcessId(process) != expectedProcessId) return null;
            var path = new StringBuilder(32768);
            int length = path.Capacity;
            return QueryFullProcessImageName(process, 0, path, ref length) && length > 0
                ? path.ToString() : null;
        }

        public static bool IsOwnedWindow(IntPtr hWnd, uint expectedProcessId) {
            uint actualProcessId;
            return expectedProcessId != 0 && hWnd != IntPtr.Zero
                && GetWindowThreadProcessId(hWnd, out actualProcessId) != 0
                && actualProcessId == expectedProcessId;
        }

        private static bool TryGetScreenClientRect(IntPtr hWnd, out RECT rect) {
            if (!GetClientRect(hWnd, out rect) || rect.Right <= rect.Left || rect.Bottom <= rect.Top)
                return false;
            var start = new POINT { X = rect.Left, Y = rect.Top };
            var end = new POINT { X = rect.Right, Y = rect.Bottom };
            if (!ClientToScreen(hWnd, ref start) || !ClientToScreen(hWnd, ref end)) return false;
            rect = new RECT { Left = start.X, Top = start.Y, Right = end.X, Bottom = end.Y };
            return rect.Right > rect.Left && rect.Bottom > rect.Top;
        }

        private static bool TryGetMappedLeafRect(IntPtr child, IntPtr root, uint processId, out RECT rect) {
            rect = new RECT();
            const uint GwChild = 5;
            if (!IsOwnedWindow(child, processId) || !IsWindowVisible(child)
                || GetWindow(child, GwChild) != IntPtr.Zero) return false;
            var className = new StringBuilder(64);
            if (GetClassName(child, className, className.Capacity) == 0
                || !String.Equals(className.ToString(), "TkChild", StringComparison.Ordinal)
                || !GetWindowRect(child, out rect)) return false;

            IntPtr parent = GetParent(child);
            for (int depth = 0; parent != IntPtr.Zero && depth < 64; depth++, parent = GetParent(parent)) {
                RECT bounds;
                if (!IsOwnedWindow(parent, processId) || !TryGetScreenClientRect(parent, out bounds))
                    return false;
                rect.Left = Math.Max(rect.Left, bounds.Left);
                rect.Top = Math.Max(rect.Top, bounds.Top);
                rect.Right = Math.Min(rect.Right, bounds.Right);
                rect.Bottom = Math.Min(rect.Bottom, bounds.Bottom);
                if (rect.Right - rect.Left < 16 || rect.Bottom - rect.Top < 12) return false;
                if (parent == root)
                    return rect.Left > bounds.Left || rect.Top > bounds.Top
                        || rect.Right < bounds.Right || rect.Bottom < bounds.Bottom;
            }
            return false;
        }

        public static bool HasMappedTkContent(IntPtr root, uint processId) {
            if (!IsOwnedWindow(root, processId) || !IsWindowVisible(root) || IsIconic(root)) return false;
            var leaves = new List<RECT>();
            int inspected = 0;
            bool found = false;
            EnumWindowsCallback callback = delegate(IntPtr child, IntPtr ignored) {
                if (++inspected > 4096) return false;
                RECT rect;
                if (!TryGetMappedLeafRect(child, root, processId, out rect)) return true;
                // Distinct, non-overlapping mapped leaves show content beyond the top-level frame.
                foreach (RECT other in leaves) {
                    if (rect.Right <= other.Left || other.Right <= rect.Left
                        || rect.Bottom <= other.Top || other.Bottom <= rect.Top) {
                        found = true;
                        return false;
                    }
                }
                leaves.Add(rect);
                return true;
            };
            EnumChildWindows(root, callback, IntPtr.Zero);
            GC.KeepAlive(callback);
            return found && IsOwnedWindow(root, processId) && IsWindowVisible(root) && !IsIconic(root);
        }

        private static bool SendOwnedMessage(IntPtr hWnd, uint processId, uint message, uint timeoutMilliseconds) {
            if (!IsOwnedWindow(hWnd, processId) || !IsWindowVisible(hWnd) || IsIconic(hWnd)) return false;
            UIntPtr result;
            return SendMessageTimeout(hWnd, message, UIntPtr.Zero, IntPtr.Zero,
                SmtoAbortIfHung, timeoutMilliseconds, out result) != IntPtr.Zero;
        }

        public static bool IsResponsive(IntPtr hWnd, uint processId, uint timeoutMilliseconds) {
            return SendOwnedMessage(hWnd, processId, WmNull, timeoutMilliseconds);
        }

        public static bool CloseWithWmClose(IntPtr hWnd, uint processId, string expectedTitle, uint timeoutMilliseconds) {
            if (!IsOwnedWindow(hWnd, processId)) return false;
            var title = new StringBuilder(512);
            if (GetWindowText(hWnd, title, title.Capacity) == 0
                || !String.Equals(title.ToString(), expectedTitle, StringComparison.Ordinal)) return false;
            return SendOwnedMessage(hWnd, processId, WmClose, timeoutMilliseconds);
        }
    }
}
'@
Add-Type -TypeDefinition $firstRunWindowInteropSource -Language CSharp -ErrorAction Stop
# OpenAI-Codex_SourceCode03: inspect only the identified window's client rendering in memory.
$nativeClientProofSource = @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

namespace ShadowPlayerFirstRunUi {
    public sealed class ClientEvidence {
        public int Width { get; set; }
        public int Height { get; set; }
        public int OuterWidth { get; set; }
        public int OuterHeight { get; set; }
        public ulong Signature { get; set; }
    }

    // OpenAI-Codex_InstallerCheckAV: Reasons contain only fixed capture stages.
    public sealed class ClientCaptureResult {
        public ClientEvidence Evidence { get; set; }
        public int Reason { get; set; }
    }
    public static class NativeClientProof {
        [StructLayout(LayoutKind.Sequential)]
        private struct Rect { public int Left, Top, Right, Bottom; }
        [StructLayout(LayoutKind.Sequential)]
        private struct BitmapHeader {
            public uint Size;
            public int Width, Height;
            public ushort Planes, BitCount;
            public uint Compression, ImageSize;
            public int XResolution, YResolution;
            public uint ColorsUsed, ColorsImportant;
        }
        [StructLayout(LayoutKind.Sequential)]
        private struct BitmapInfo { public BitmapHeader Header; public uint Colors; }

        [DllImport("user32.dll")] private static extern bool GetClientRect(IntPtr window, out Rect rect);
        [DllImport("user32.dll")] private static extern bool GetWindowRect(IntPtr window, out Rect rect);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll")] private static extern bool IsIconic(IntPtr window);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern int GetWindowText(IntPtr window, StringBuilder text, int capacity);
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool PrintWindow(IntPtr window, IntPtr dc, uint flags);
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);
        [DllImport("gdi32.dll")] private static extern IntPtr CreateCompatibleDC(IntPtr dc);
        [DllImport("gdi32.dll")] private static extern bool DeleteDC(IntPtr dc);
        [DllImport("gdi32.dll")] private static extern IntPtr CreateDIBSection(
            IntPtr dc, ref BitmapInfo info, uint usage, out IntPtr bits, IntPtr section, uint offset);
        [DllImport("gdi32.dll")] private static extern IntPtr SelectObject(IntPtr dc, IntPtr item);
        [DllImport("gdi32.dll")] private static extern bool DeleteObject(IntPtr item);
        [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentProcess();
        [DllImport("advapi32.dll", SetLastError = true)]
        private static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);
        [DllImport("advapi32.dll", SetLastError = true)]
        private static extern bool GetTokenInformation(IntPtr token, int kind, out int value, int size, out int returned);
        [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr handle);

        [DllImport("shell32.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern int SHGetFolderPathW(IntPtr owner, int folder, IntPtr token, uint flags, StringBuilder path);

        private static string FixedLocalPath(string value) {
            if (String.IsNullOrWhiteSpace(value) || value.StartsWith(@"\\", StringComparison.Ordinal)
                || !System.IO.Path.IsPathRooted(value)) throw new InvalidOperationException("The profile path is not local.");
            string full = System.IO.Path.GetFullPath(value);
            string root = System.IO.Path.GetPathRoot(full);
            if (root == null || root.Length != 3 || full.Length <= root.Length
                || !String.Equals(value.TrimEnd('\\', '/'), full.TrimEnd('\\', '/'), StringComparison.OrdinalIgnoreCase)
                || new System.IO.DriveInfo(root).DriveType != System.IO.DriveType.Fixed)
                throw new InvalidOperationException("The profile path is not a fixed local path.");
            return full.TrimEnd('\\', '/');
        }

        // OpenAI-Codex_WindowsTokenFix: verify the process identity and the same known folder used by the product.
        public static void VerifyIsolatedToken(string configured) {
            IntPtr token;
            if (!OpenProcessToken(GetCurrentProcess(), 8, out token))
                throw new InvalidOperationException("The process token could not be verified.");
            try {
                int elevated, returned;
                if (!GetTokenInformation(token, 20, out elevated, sizeof(int), out returned)
                    || returned != sizeof(int) || (elevated != 0 && elevated != 1))
                    throw new InvalidOperationException("The token elevation state could not be verified.");
                using (var processIdentity = new System.Security.Principal.WindowsIdentity(token))
                using (var currentIdentity = System.Security.Principal.WindowsIdentity.GetCurrent()) {
                    var sid = processIdentity.User;
                    if (sid == null || currentIdentity.User == null || !sid.Equals(currentIdentity.User)
                        || sid.IsWellKnown(System.Security.Principal.WellKnownSidType.LocalSystemSid)
                        || sid.IsWellKnown(System.Security.Principal.WellKnownSidType.LocalServiceSid)
                        || sid.IsWellKnown(System.Security.Principal.WellKnownSidType.NetworkServiceSid))
                        throw new InvalidOperationException("The process account SID could not be verified.");
                }
                var knownBuffer = new StringBuilder(32768);
                if (SHGetFolderPathW(IntPtr.Zero, 0x1c, IntPtr.Zero, 0, knownBuffer) != 0)
                    throw new InvalidOperationException("The known local application data folder is unavailable.");
                string known = FixedLocalPath(knownBuffer.ToString());
                string isolated = FixedLocalPath(configured);
                if (String.Equals(known, isolated, StringComparison.OrdinalIgnoreCase)
                    || isolated.StartsWith(known + "\\", StringComparison.OrdinalIgnoreCase)
                    || known.StartsWith(isolated + "\\", StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("The synthetic profile is not isolated from local application data.");
            } finally { CloseHandle(token); }
        }

        private static bool Matches(IntPtr window, uint expectedProcess, string expectedTitle) {
            uint process;
            if (window == IntPtr.Zero || expectedProcess == 0 || !IsWindowVisible(window) || IsIconic(window)
                || GetWindowThreadProcessId(window, out process) == 0 || process != expectedProcess) return false;
            var title = new StringBuilder(512);
            return GetWindowText(window, title, title.Capacity) > 0
                && String.Equals(title.ToString(), expectedTitle, StringComparison.Ordinal);
        }

        private static ClientEvidence Sample(IntPtr window, uint process, string title, out int reason) {
            reason = 1;
            Rect client, outer, after;
            if (!Matches(window, process, title) || !GetClientRect(window, out client)
                || !GetWindowRect(window, out outer)) return null;
            reason = 2;
            int width = client.Right - client.Left, height = client.Bottom - client.Top;
            if (width < 100 || height < 100 || width > 4096 || height > 4096
                || (long)width * height > 16000000) return null;
            var info = new BitmapInfo();
            info.Header.Size = (uint)Marshal.SizeOf(typeof(BitmapHeader));
            info.Header.Width = width;
            info.Header.Height = -height;
            info.Header.Planes = 1;
            info.Header.BitCount = 32;
            reason = 3;
            IntPtr dc = CreateCompatibleDC(IntPtr.Zero);
            if (dc == IntPtr.Zero) return null;
            IntPtr bitmap = IntPtr.Zero, previous = IntPtr.Zero;
            try {
                IntPtr bits;
                reason = 4;
                bitmap = CreateDIBSection(dc, ref info, 0, out bits, IntPtr.Zero, 0);
                if (bitmap == IntPtr.Zero || bits == IntPtr.Zero) return null;
                reason = 5;
                previous = SelectObject(dc, bitmap);
                if (previous == IntPtr.Zero || previous == new IntPtr(-1)) return null;
                // PW_CLIENTONLY | PW_RENDERFULLCONTENT. No desktop DC or saved image is used.
                reason = 6;
                if (!Matches(window, process, title) || !PrintWindow(window, dc, 3)) return null;
                var pixels = new byte[checked(width * height * 4)];
                Marshal.Copy(bits, pixels, 0, pixels.Length);
                var colors = new HashSet<int>();
                ulong signature = 1469598103934665603UL;
                int nonBlack = 0;
                for (int y = 0; y < height; y += 4) {
                    for (int x = 0; x < width; x += 4) {
                        int index = (y * width + x) * 4;
                        int color = pixels[index] | (pixels[index + 1] << 8) | (pixels[index + 2] << 16);
                        if (color != 0) nonBlack++;
                        if (colors.Count < 32) colors.Add(color);
                        signature = unchecked((signature ^ (uint)color) * 1099511628211UL);
                    }
                }
                Array.Clear(pixels, 0, pixels.Length);
                reason = 7;
                if (colors.Count < 8 || nonBlack < 100) return null;
                reason = 8;
                if (!Matches(window, process, title) || !GetClientRect(window, out after)
                    || after.Right - after.Left != width || after.Bottom - after.Top != height) return null;
                reason = 0;
                return new ClientEvidence { Width = width, Height = height, OuterWidth = outer.Right - outer.Left,
                    OuterHeight = outer.Bottom - outer.Top, Signature = signature };
            } finally {
                if (previous != IntPtr.Zero && previous != new IntPtr(-1)) SelectObject(dc, previous);
                if (bitmap != IntPtr.Zero) DeleteObject(bitmap);
                DeleteDC(dc);
            }
        }

        private static ClientCaptureResult SampleDetailed(IntPtr window, uint process, string title) {
            int reason;
            ClientEvidence evidence = Sample(window, process, title, out reason);
            return new ClientCaptureResult { Evidence = evidence, Reason = reason };
        }

        public static ClientCaptureResult CaptureDetailed(IntPtr window, uint process, string title, int timeoutMs) {
            // PrintWindow can block on an unresponsive renderer. A timeout ends this check.
            var task = Task.Factory.StartNew(() => SampleDetailed(window, process, title), CancellationToken.None,
                TaskCreationOptions.LongRunning, TaskScheduler.Default);
            if (!task.Wait(timeoutMs)) throw new TimeoutException("Client rendering did not respond.");
            return task.Result;
        }

        public static ClientEvidence Capture(IntPtr window, uint process, string title, int timeoutMs) {
            return CaptureDetailed(window, process, title, timeoutMs).Evidence;
        }

        public static bool Resize(IntPtr window, uint process, string title, int width, int height) {
            if (width < 720 || height < 480 || width > 4096 || height > 4096
                || !Matches(window, process, title)) return false;
            // Keep position and activation unchanged; never resize another window.
            return SetWindowPos(window, IntPtr.Zero, 0, 0, width, height, 0x4016);
        }
    }
}
'@
Add-Type -TypeDefinition $nativeClientProofSource -Language CSharp -ErrorAction Stop


# OpenAI-Codex_SourceCode01
$practiceChildInteropSource = @'
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class ShadowPlayerInstalledPracticeProbe {
    public sealed class WindowSnapshot {
        public IntPtr Handle { get; set; }
        public uint ProcessId { get; set; }
        public bool Visible { get; set; }
        public bool Minimized { get; set; }
        public string ClassName { get; set; }
        public string Title { get; set; }
        public int ClientWidth { get; set; }
        public int ClientHeight { get; set; }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RECT {
        public int Left;
        public int Top;
        public int Right;
        public int Bottom;
    }

    [DllImport("user32.dll", SetLastError = true)]
    private static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindow(IntPtr hWnd);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern int GetWindowText(IntPtr hWnd, StringBuilder text, int maxCount);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern int GetClassName(IntPtr hWnd, StringBuilder className, int maxCount);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool GetClientRect(IntPtr hWnd, out RECT rect);

    public static WindowSnapshot InspectWindow(IntPtr hWnd, uint expectedProcessId) {
        if (hWnd == IntPtr.Zero || !IsWindow(hWnd)) return null;
        uint processId;
        if (GetWindowThreadProcessId(hWnd, out processId) == 0
                || processId != expectedProcessId) return null;

        var title = new StringBuilder(512);
        var className = new StringBuilder(256);
        RECT client;
        bool hasClient = GetClientRect(hWnd, out client);
        GetWindowText(hWnd, title, title.Capacity);
        GetClassName(hWnd, className, className.Capacity);
        return new WindowSnapshot {
            Handle = hWnd,
            ProcessId = processId,
            Visible = IsWindowVisible(hWnd),
            Minimized = IsIconic(hWnd),
            ClassName = className.ToString(),
            Title = title.ToString(),
            ClientWidth = hasClient ? client.Right - client.Left : 0,
            ClientHeight = hasClient ? client.Bottom - client.Top : 0
        };
    }

    public static bool IsWindowValid(IntPtr hWnd) {
        return IsWindow(hWnd);
    }
}
'@
Add-Type -TypeDefinition $practiceChildInteropSource -Language CSharp -ErrorAction Stop

function Write-PracticeProtocolMessage {
    param(
        [Parameter(Mandatory = $true)][Diagnostics.Process]$Process,
        [Parameter(Mandatory = $true)][System.Collections.IDictionary]$Message
    )

    $json = ConvertTo-Json -InputObject $Message -Depth 3 -Compress
    if ($json -match '[^\x00-\x7F]') { throw 'Practice child protocol request was not ASCII.' }
    $bytes = [Text.Encoding]::ASCII.GetBytes($json + [string][char]10)
    if ($bytes.Length -gt 512) { throw 'Practice child protocol request exceeded its fixed line limit.' }
    $stream = $Process.StandardInput.BaseStream
    $stream.Write($bytes, 0, $bytes.Length)
    $stream.Flush()
}

function Read-PracticeProtocolLine {
    param(
        [Parameter(Mandatory = $true)][Diagnostics.Process]$Process,
        [Parameter(Mandatory = $true)][ValidateRange(1,60000)][int]$TimeoutMilliseconds
    )

    $timer = [Diagnostics.Stopwatch]::StartNew()
    $lineBytes = [Collections.Generic.List[byte]]::new()
    $singleByte = [byte[]]::new(1)
    while ($lineBytes.Count -lt 512) {
        $remaining = $TimeoutMilliseconds - [int]$timer.ElapsedMilliseconds
        if ($remaining -le 0) { throw 'Practice child protocol response exceeded its fixed deadline.' }
        $readTask = $Process.StandardOutput.BaseStream.ReadAsync($singleByte, 0, 1)
        if (-not $readTask.Wait($remaining)) {
            throw 'Practice child protocol response exceeded its fixed deadline.'
        }
        $readCount = $readTask.GetAwaiter().GetResult()
        if ($readCount -ne 1) { throw 'Practice child closed its protocol output unexpectedly.' }
        if ($singleByte[0] -eq 10) {
            if ($timer.Elapsed.TotalMilliseconds -ge $TimeoutMilliseconds) {
                throw 'Practice child protocol response exceeded its fixed deadline.'
            }
            return [Text.Encoding]::ASCII.GetString($lineBytes.ToArray())
        }
        if ($singleByte[0] -gt 127 -or $singleByte[0] -eq 13) {
            throw 'Practice child protocol response was not a plain ASCII LF line.'
        }
        $lineBytes.Add($singleByte[0])
    }
    throw 'Practice child protocol response exceeded its fixed line limit.'
}

function Assert-PracticeProtocolAcknowledgement {
    param(
        [Parameter(Mandatory = $true)][string]$Line,
        [Parameter(Mandatory = $true)][string]$Session,
        [Parameter(Mandatory = $true)][ValidateRange(0,1)][int]$Sequence,
        [Parameter(Mandatory = $true)][ValidateSet('idle','running')][string]$Status,
        [switch]$Opening
    )

    $expectedNames = if ($Opening) { @('v','session','seq','status','hwnd') } else { @('v','session','seq','status') }
    $document = $null
    try {
        $document = [System.Text.Json.JsonDocument]::Parse(
            $Line, [System.Text.Json.JsonDocumentOptions]::new()
        )
        $root = $document.RootElement
        if ($root.ValueKind -ne [System.Text.Json.JsonValueKind]::Object) {
            throw 'Practice child protocol acknowledgement had an invalid shape.'
        }
        $actualNames = @($root.EnumerateObject() | ForEach-Object { $_.Name })
        if ($actualNames.Count -ne $expectedNames.Count) {
            throw 'Practice child protocol acknowledgement had an invalid shape.'
        }
        foreach ($expectedName in $expectedNames) {
            if (@($actualNames | Where-Object { $_ -ceq $expectedName }).Count -ne 1) {
                throw 'Practice child protocol acknowledgement had an invalid shape.'
            }
        }
        if ($root.GetProperty('v').ValueKind -ne [System.Text.Json.JsonValueKind]::Number -or
            $root.GetProperty('v').GetInt32() -ne 1 -or
            $root.GetProperty('session').ValueKind -ne [System.Text.Json.JsonValueKind]::String -or
            $root.GetProperty('session').GetString() -cne $Session -or
            $root.GetProperty('seq').ValueKind -ne [System.Text.Json.JsonValueKind]::Number -or
            $root.GetProperty('seq').GetInt32() -ne $Sequence -or
            $root.GetProperty('status').ValueKind -ne [System.Text.Json.JsonValueKind]::String -or
            $root.GetProperty('status').GetString() -cne $Status) {
            throw 'Practice child protocol acknowledgement did not match the expected step.'
        }
        if ($Opening) {
            $windowHandle = $root.GetProperty('hwnd').GetInt64()
            if ($windowHandle -le 0) { throw 'Practice child window identity was invalid.' }
            return $windowHandle
        }
        return $true
    }
    finally {
        if ($null -ne $document) { $document.Dispose() }
    }
}

function Assert-InstalledPracticeChildWindow {
    param(
        [Parameter(Mandatory = $true)][long]$WindowHandle,
        [Parameter(Mandatory = $true)][int]$ProcessId
    )

    $window = [ShadowPlayerInstalledPracticeProbe]::InspectWindow([IntPtr]$WindowHandle, [uint32]$ProcessId)
    if ($null -eq $window -or $window.Handle.ToInt64() -ne $WindowHandle -or
        [int64]$window.ProcessId -ne [int64]$ProcessId -or
        -not $window.Visible -or
        $window.Minimized -or
        $window.ClassName -cne 'ShadowPlayerPracticeV1' -or
        $window.Title -cne 'ShadowPlayer Practice' -or
        $window.ClientWidth -ne 480 -or $window.ClientHeight -ne 300) {
        throw 'Practice child window identity did not match the installed target.'
    }
}

function Test-InstalledPracticeChild {
    param(
        [Parameter(Mandatory = $true)][string]$ExecutablePath,
        [Parameter(Mandatory = $true)][string]$WorkingDirectory,
        [Parameter(Mandatory = $true)][string]$TemporaryDirectory
    )

    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $ExecutablePath
    $startInfo.ArgumentList.Add('--practice-child')
    $startInfo.WorkingDirectory = $WorkingDirectory
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardInput = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $TemporaryDirectory

    $process = [Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    $started = $false
    $stdinClosed = $false
    $windowHandle = 0L
    $cleanupSucceeded = $true
    $launchTimer = [Diagnostics.Stopwatch]::StartNew()
    try {
        if (-not $process.Start()) { throw 'Installed Practice child did not start.' }
        $started = $true
        [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $session = [Guid]::NewGuid().ToString('N')
        Write-PracticeProtocolMessage -Process $process -Message ([ordered]@{
            v = 1; session = $session; seq = 0; op = 'open'; group = 'dry'; index = 0
        })
        $launchRemaining = 5000 - [int]$launchTimer.ElapsedMilliseconds
        if ($launchRemaining -le 0) { throw 'Installed Practice child startup exceeded its fixed deadline.' }
        $openLine = Read-PracticeProtocolLine -Process $process -TimeoutMilliseconds $launchRemaining
        $windowHandle = Assert-PracticeProtocolAcknowledgement -Line $openLine -Session $session -Sequence 0 -Status 'idle' -Opening
        if ($process.HasExited) { throw 'Installed Practice child exited after opening.' }
        Assert-InstalledPracticeChildWindow -WindowHandle $windowHandle -ProcessId $process.Id

        Start-Sleep -Milliseconds 300
        if ($process.HasExited) { throw 'Installed Practice child exited before its synthetic step.' }
        $stepTimer = [Diagnostics.Stopwatch]::StartNew()
        Write-PracticeProtocolMessage -Process $process -Message ([ordered]@{
            v = 1; session = $session; seq = 1; op = 'step'; frame = 0; action = [double]0.25
        })
        $stepRemaining = 450 - [int]$stepTimer.ElapsedMilliseconds
        if ($stepRemaining -le 0) { throw 'Installed Practice synthetic step exceeded its fixed deadline.' }
        $stepLine = Read-PracticeProtocolLine -Process $process -TimeoutMilliseconds $stepRemaining
        [void](Assert-PracticeProtocolAcknowledgement -Line $stepLine -Session $session -Sequence 1 -Status 'running')
        if ($process.HasExited) { throw 'Installed Practice child exited after its synthetic step.' }
        Assert-InstalledPracticeChildWindow -WindowHandle $windowHandle -ProcessId $process.Id

        $process.StandardInput.Close()
        $stdinClosed = $true
        if (-not $process.WaitForExit(5000)) {
            throw 'Installed Practice child did not stop after its owned input pipe closed.'
        }
        if ($process.ExitCode -ne 0 -or
            [ShadowPlayerInstalledPracticeProbe]::IsWindowValid([IntPtr]$windowHandle)) {
            throw 'Installed Practice child did not close its own window normally.'
        }
        return $true
    }
    finally {
        if ($started) {
            if (-not $process.HasExited) {
                if (-not $stdinClosed) {
                    try { $process.StandardInput.Close(); $stdinClosed = $true } catch { }
                }
                if (-not $process.WaitForExit(1000)) {
                    try { $process.Kill($true) } catch { }
                    if (-not $process.WaitForExit(5000)) { $cleanupSucceeded = $false }
                }
            }
            if ($windowHandle -gt 0 -and
                [ShadowPlayerInstalledPracticeProbe]::IsWindowValid([IntPtr]$windowHandle)) {
                $cleanupSucceeded = $false
            }
        }
        $process.Dispose()
        if (-not $cleanupSucceeded) { throw 'Installed Practice child cleanup exceeded its bounded process scope.' }
    }
}

$setupDownloadLeaseSource = @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace ShadowPlayerBeta {
    public static class SetupDownloadLease {
        [StructLayout(LayoutKind.Sequential)]
        private struct FileInformation {
            public uint Attributes, CreatedLow, CreatedHigh, AccessedLow, AccessedHigh;
            public uint WrittenLow, WrittenHigh, Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }

        [DllImport("kernel32.dll", EntryPoint = "CreateFileW", CharSet = CharSet.Unicode, ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        private static extern SafeFileHandle CreateFile(
            string path, uint access, FileShare share, IntPtr security, uint disposition, uint flags, IntPtr template);

        [DllImport("kernel32.dll", ExactSpelling = true)]
        [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
        [return: MarshalAs(UnmanagedType.Bool)]
        private static extern bool GetFileInformationByHandle(SafeFileHandle handle, out FileInformation info);

        public static SafeFileHandle Open(string path, bool directory, long modifiedNs) {
            const uint readAttributes = 0x80;
            const uint genericRead = 0x80000000;
            const uint openExisting = 3;
            const uint backupSemantics = 0x02000000;
            const uint openReparsePoint = 0x00200000;
            var handle = CreateFile(path, directory ? readAttributes : genericRead,
                directory ? FileShare.Read | FileShare.Write : FileShare.Read,
                IntPtr.Zero, openExisting, openReparsePoint | (directory ? backupSemantics : 0), IntPtr.Zero);
            if (handle.IsInvalid || !GetFileInformationByHandle(handle, out var info) ||
                (info.Attributes & (uint)(FileAttributes.ReparsePoint | FileAttributes.Device)) != 0 ||
                ((info.Attributes & (uint)FileAttributes.Directory) != 0) != directory ||
                (!directory && (info.Links != 1 || !HasExpectedWriteTime(info, modifiedNs)))) {
                handle.Dispose();
                throw new IOException("Could not lease an ordinary Setup download item.");
            }
            return handle;
        }

        private static bool HasExpectedWriteTime(FileInformation info, long modifiedNs) {
            const ulong unixEpochFileTime = 116444736000000000UL;
            ulong written = ((ulong)info.WrittenHigh << 32) | info.WrittenLow;
            return modifiedNs > 0 && modifiedNs % 100 == 0 &&
                written == unixEpochFileTime + (ulong)(modifiedNs / 100);
        }
    }
}
'@

# OpenAI-Codex_GitHubREPOManager02: bind the hosted install to the verified updater download.
function Get-SetupHandoffLocalPath {
    param([string]$Path, [bool]$Directory)
    if ($Path -cnotmatch '\A[A-Za-z]:[\\/]' -or $Path.Substring(2).Contains(':')) {
        throw 'The Setup handoff requires a local drive path.'
    }
    $canonical = Get-CanonicalPath $Path
    Assert-NoReparseAncestors -Path $canonical
    $item = Get-Item -LiteralPath $canonical -Force
    if ($item.PSIsContainer -ne $Directory -or $item.LinkType -or
        -not $item.FullName.Equals($canonical, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The Setup handoff path is not a canonical ordinary item.'
    }
    return $item.FullName
}

function Get-HostedSetupHandoff {
    # OpenAI-Codex_SourceCode03: bind each hosted download to its fixed scenario and baseline mode.
    param([string]$RunnerDirectory, [string]$ArtifactRoot, [string]$MsiDigest, [string]$SetupDigest)
    Assert-HostedCandidateTestEnvironment
    if ($env:GITHUB_EVENT_NAME -cne 'push' -or $env:GITHUB_JOB -cne 'installed-candidate' -or
        $env:RUNNER_ARCH -cne 'X64' -or $env:CANDIDATE_KIND -cne 'exe' -or
        $env:CANDIDATE_SCENARIO -cne $Scenario -or
        ($Scenario -ceq 'snapshot-setup-upgrade' -and $env:UPGRADE_BASELINE_MODE -cne 'published') -or
        ($Scenario -ceq 'v110-setup-upgrade' -and $env:UPGRADE_BASELINE_MODE -cnotin @('archive','published')) -or
        $Scenario -cnotin @('snapshot-setup-upgrade','v110-setup-upgrade') -or $Kind -cne 'exe' -or
        $env:GITHUB_SHA -cnotmatch '\A[0-9a-f]{40}\z' -or $env:CANDIDATE_SOURCE_SHA -cne $env:GITHUB_SHA -or
        $env:GITHUB_RUN_ID -cnotmatch '\A[1-9][0-9]{0,19}\z' -or
        $env:GITHUB_RUN_ATTEMPT -cnotmatch '\A[1-9][0-9]{0,7}\z' -or
        $env:CANDIDATE_PRIMARY_SHA256 -cne $MsiDigest -or $env:CANDIDATE_SECONDARY_SHA256 -cne $SetupDigest -or
        -not [string]::IsNullOrEmpty($env:CANDIDATE_SETUP_FILE_RECEIPT)) {
        throw 'The hosted Setup handoff identity does not match the installed-candidate job.'
    }
    $verifiedRunner = Get-SetupHandoffLocalPath -Path $env:RUNNER_TEMP -Directory $true
    if (-not $verifiedRunner.Equals($RunnerDirectory, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The Setup handoff temporary directory changed.'
    }
    $artifactKey = if ($Scenario -ceq 'snapshot-setup-upgrade') { 'candidate-exe-snapshot-setup-upgrade' } else { 'candidate-exe-v110-setup-upgrade' }
    $fixedArtifacts = [IO.Path]::Combine($verifiedRunner, $artifactKey)
    if (-not $ArtifactRoot.Equals($fixedArtifacts, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The Setup handoff artifact directory does not match this scenario.'
    }

    $workspace = Get-SetupHandoffLocalPath -Path $env:GITHUB_WORKSPACE -Directory $true
    $installerDirectory = [IO.Path]::Combine($workspace, 'packaging\windows\beta\installer')
    if (-not $PSScriptRoot.Equals($installerDirectory, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The installed-candidate script is outside the verified workspace.'
    }
    $toolCache = Get-SetupHandoffLocalPath -Path $env:RUNNER_TOOL_CACHE -Directory $true
    $pinnedPython = [IO.Path]::Combine($toolCache, 'Python\3.14.11\x64\python.exe')
    if (-not [string]::Equals($env:SHADOWPLAYER_UPDATE_TEST_PYTHON, $pinnedPython, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The Setup handoff requires the pinned hosted Python executable.'
    }
    $python = Get-SetupHandoffLocalPath -Path $pinnedPython -Directory $false
    $script = Get-SetupHandoffLocalPath -Path (
        [IO.Path]::Combine($workspace, 'tests\python\integration\verify_candidate_handoff.py')
    ) -Directory $false
    $downloadRoot = [IO.Path]::Combine(
        $verifiedRunner, "shadowplayer-windows-update-$($env:GITHUB_RUN_ID)-$($env:GITHUB_RUN_ATTEMPT)"
    )
    $existingDownload = $null
    try { $existingDownload = Get-Item -LiteralPath $downloadRoot -Force -ErrorAction Stop }
    catch [System.Management.Automation.ItemNotFoundException] { }
    if ($null -ne $existingDownload) { throw 'The Setup handoff download directory must be new.' }
    return @{ Python = $python; Script = $script; Workspace = $workspace; Runner = $verifiedRunner
              ToolCache = $toolCache; DownloadRoot = $downloadRoot }
}

function Invoke-HostedSetupHandoff {
    param([hashtable]$Handoff, [ValidateSet('prepare','check')][string]$Mode, [string]$Receipt)
    $checking = $Mode -ceq 'check'
    $budgetMs = if ($checking) { 30000 } else { 180000 }
    $startInfo = [Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = Get-SetupHandoffLocalPath -Path $Handoff.Python -Directory $false
    $startInfo.WorkingDirectory = $Handoff.Workspace
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $Handoff.Runner
    foreach ($name in @('GITHUB_ACTIONS','GITHUB_REPOSITORY','GITHUB_REF','GITHUB_EVENT_NAME','GITHUB_JOB',
            'GITHUB_SHA','GITHUB_RUN_ID','GITHUB_RUN_ATTEMPT','RUNNER_ENVIRONMENT','RUNNER_OS','RUNNER_ARCH','ImageOS',
            'CANDIDATE_KIND','CANDIDATE_SCENARIO','UPGRADE_BASELINE_MODE','CANDIDATE_SOURCE_SHA','CANDIDATE_PRIMARY_SHA256','CANDIDATE_SECONDARY_SHA256')) {
        $startInfo.Environment[$name] = [Environment]::GetEnvironmentVariable($name)
    }
    $startInfo.Environment['RUNNER_TEMP'] = $Handoff.Runner
    $startInfo.Environment['RUNNER_TOOL_CACHE'] = $Handoff.ToolCache
    $startInfo.Environment['GITHUB_WORKSPACE'] = $Handoff.Workspace
    $startInfo.Environment['SHADOWPLAYER_UPDATE_TEST_PYTHON'] = $startInfo.FileName
    if ($checking) { $startInfo.Environment['CANDIDATE_SETUP_FILE_RECEIPT'] = $Receipt }
    $startInfo.ArgumentList.Add('-I')
    $startInfo.ArgumentList.Add('-B')
    $startInfo.ArgumentList.Add((Get-SetupHandoffLocalPath -Path $Handoff.Script -Directory $false))
    $startInfo.ArgumentList.Add("--${Mode}-windows-setup")

    $helperProcess = [Diagnostics.Process]::new()
    $helperProcess.StartInfo = $startInfo
    $started = $false
    try {
        $watch = [Diagnostics.Stopwatch]::StartNew()
        $started = $helperProcess.Start()
        if (-not $started) { throw 'Could not start the Setup handoff verifier.' }
        [void]$helperProcess.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
        $stream = $helperProcess.StandardOutput.BaseStream
        $buffer = [byte[]]::new(512)
        $offset = 0
        while ($offset -lt $buffer.Length) {
            $remaining = $budgetMs - [int]$watch.ElapsedMilliseconds
            $pending = $stream.ReadAsync($buffer, $offset, $buffer.Length - $offset)
            if ($remaining -le 0 -or -not $pending.Wait($remaining)) {
                throw 'The Setup handoff verifier response timed out.'
            }
            $count = $pending.GetAwaiter().GetResult()
            if ($count -eq 0) { break }
            $offset += $count
        }
        $remaining = $budgetMs - [int]$watch.ElapsedMilliseconds
        if ($offset -eq $buffer.Length -or $remaining -le 0 -or -not $helperProcess.WaitForExit($remaining) -or
            $helperProcess.ExitCode -ne 0) {
            throw 'The Setup handoff verifier did not complete with a bounded successful response.'
        }
        $response = [Text.UTF8Encoding]::new($false, $true).GetString($buffer, 0, $offset)
        if ($response -cnotmatch '\A[\x20-\x7e]+\r?\n\z') { throw 'Invalid Setup handoff response format.' }
        return $response.TrimEnd([char]13, [char]10)
    }
    finally {
        try {
            if ($started -and -not $helperProcess.HasExited) { $helperProcess.Kill($true) }
        }
        catch { }
        finally { $helperProcess.Dispose() }
    }
}

function Open-HostedSetupDownload {
    param(
        [hashtable]$Handoff, [string]$Receipt, [string]$SetupName, [long]$SetupLength,
        [string]$SetupDigest, [Collections.Generic.List[IDisposable]]$Leases
    )
    $fields = $Receipt.Split('|')
    $expectedPrefix = @($env:GITHUB_SHA, $env:GITHUB_RUN_ID, $env:GITHUB_RUN_ATTEMPT, $SetupName,
        $SetupLength.ToString([Globalization.CultureInfo]::InvariantCulture), $SetupDigest) -join '|'
    $invariant = [Globalization.CultureInfo]::InvariantCulture
    $device = [uint64]0
    $modifiedNs = [long]0
    if ($fields.Count -ne 10 -or ($fields[0..5] -join '|') -cne $expectedPrefix -or
        $SetupLength -lt 1 -or $SetupLength -gt 1073741824 -or $fields[6] -cnotmatch '\A[a-z0-9_]{8}\z' -or
        $fields[7] -cnotmatch '\A(?:0|[1-9][0-9]{0,19})\z' -or
        $fields[8] -cnotmatch '\A[1-9][0-9]{0,38}\z' -or $fields[9] -cnotmatch '\A[1-9][0-9]{0,18}\z' -or
        -not [uint64]::TryParse($fields[7], [Globalization.NumberStyles]::None, $invariant, [ref]$device) -or
        -not [long]::TryParse($fields[9], [Globalization.NumberStyles]::None, $invariant, [ref]$modifiedNs) -or
        [Numerics.BigInteger]::Parse($fields[8], $invariant) -ge [Numerics.BigInteger]::Pow(2, 128)) {
        throw 'The Setup handoff receipt does not match the validated artifact and file identity format.'
    }
    $downloadRoot = Get-SetupHandoffLocalPath -Path $Handoff.DownloadRoot -Directory $true
    $privateName = '.shadowplayer-update-' + $fields[6]
    $privateDirectory = Get-SetupHandoffLocalPath -Path ([IO.Path]::Combine($downloadRoot, $privateName)) -Directory $true

    # Pin the directory names from the drive down, and open the EXE without following a link.
    $parents = [Collections.Generic.Stack[string]]::new()
    for ($directory = [IO.DirectoryInfo]::new($privateDirectory); $null -ne $directory.Parent; $directory = $directory.Parent) {
        $parents.Push($directory.FullName)
    }
    foreach ($directoryPath in $parents) {
        $Leases.Add([ShadowPlayerBeta.SetupDownloadLease]::Open($directoryPath, $true, 0))
    }
    $rootEntries = @(Get-ChildItem -LiteralPath $downloadRoot -Force)
    $privateEntries = @(Get-ChildItem -LiteralPath $privateDirectory -Force)
    if ($rootEntries.Count -ne 1 -or $rootEntries[0].Name -cne $privateName -or
        $privateEntries.Count -ne 1 -or $privateEntries[0].Name -cne $SetupName) {
        throw 'The Setup handoff download does not contain exactly the expected directory and EXE.'
    }
    $downloadedPath = [IO.Path]::Combine($privateDirectory, $SetupName)
    $handle = [ShadowPlayerBeta.SetupDownloadLease]::Open($downloadedPath, $false, $modifiedNs)
    $Leases.Add($handle)
    $file = [IO.FileStream]::new($handle, [IO.FileAccess]::Read)
    $Leases.Add($file)
    if ($file.Length -ne $SetupLength) { throw 'The leased Setup download has an invalid size.' }
    $digest = [Convert]::ToHexString([Security.Cryptography.SHA256]::HashData($file)).ToLowerInvariant()
    if ($digest -cne $SetupDigest) {
        throw 'The leased Setup download does not match the validated artifact.'
    }
    return $downloadedPath
}

# OpenAI-Codex_SourceCode03: isolate a verified original MSI for the missing-source scenario.
function New-IsolatedBaselineDirectory {
    param([Parameter(Mandatory = $true)][string]$RunnerDirectory,
          [Parameter(Mandatory = $true)][ValidateSet('ShadowPlayerSetup-','ShadowPlayerSourceArchive-')][string]$Prefix)
    $runner = Get-CanonicalPath $RunnerDirectory
    if (-not [StringComparer]::OrdinalIgnoreCase.Equals($runner,(Get-CanonicalPath $env:RUNNER_TEMP))) {
        throw 'The isolated baseline directory must be under the hosted runner temporary root.'
    }
    Assert-NoReparseAncestors -Path $runner
    $directory = Get-CanonicalPath (Join-Path $runner ($Prefix + [Guid]::NewGuid().ToString('N')))
    if (-not [StringComparer]::OrdinalIgnoreCase.Equals([IO.Path]::GetDirectoryName($directory),$runner) -or
        (Test-Path -LiteralPath $directory)) { throw 'The isolated baseline directory is not new.' }
    Assert-NoReparseAncestors -Path $directory
    [void](New-Item -ItemType Directory -Path $directory -ErrorAction Stop)
    Assert-NoReparseAncestors -Path $directory
    return $directory
}

# OpenAI-Codex_SourceCode03: copy only the pinned input, without modifying its source.
function New-MissingSourceBaselineCopy {
    param([Parameter(Mandatory = $true)][string]$RunnerDirectory,
          [Parameter(Mandatory = $true)][string]$VerifiedMsi,
          [Parameter(Mandatory = $true)][hashtable]$Baseline)
    $source = Get-CanonicalPath $VerifiedMsi
    Assert-InstallerSourcePackage -SourceDirectory ([IO.Path]::GetDirectoryName($source)) -FileName $Baseline.MsiName `
        -ExpectedSha256 $Baseline.MsiSha256 -ExpectedLength $Baseline.MsiLength
    if (-not [StringComparer]::OrdinalIgnoreCase.Equals($source,(Join-Path ([IO.Path]::GetDirectoryName($source)) $Baseline.MsiName))) {
        throw 'The verified baseline source name changed.'
    }
    $directory = New-IsolatedBaselineDirectory -RunnerDirectory $RunnerDirectory -Prefix 'ShadowPlayerSetup-'
    $copyPath = Join-Path $directory $Baseline.MsiName
    Assert-NoReparseAncestors -Path $copyPath
    $inputStream = [IO.File]::Open($source,[IO.FileMode]::Open,[IO.FileAccess]::Read,[IO.FileShare]::Read)
    try {
        $outputStream = [IO.File]::Open($copyPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try { $inputStream.CopyTo($outputStream); $outputStream.Flush() } finally { $outputStream.Dispose() }
    }
    finally { $inputStream.Dispose() }
    Assert-InstallerSourcePackage -SourceDirectory $directory -FileName $Baseline.MsiName `
        -ExpectedSha256 $Baseline.MsiSha256 -ExpectedLength $Baseline.MsiLength
    return @{ Directory = $directory; Path = $copyPath }
}

# OpenAI-Codex_SourceCode03: archive only the verified test-owned copy after registration.
function Move-MissingSourceBaselineCopy {
    param([Parameter(Mandatory = $true)][string]$RunnerDirectory,
          [Parameter(Mandatory = $true)][hashtable]$Copy,
          [Parameter(Mandatory = $true)][hashtable]$Baseline)
    $runner = Get-CanonicalPath $RunnerDirectory
    $directory = Get-CanonicalPath $Copy.Directory
    $source = Get-CanonicalPath $Copy.Path
    if (-not [StringComparer]::OrdinalIgnoreCase.Equals([IO.Path]::GetDirectoryName($directory),$runner) -or
        [IO.Path]::GetFileName($directory) -cnotmatch '^ShadowPlayerSetup-[0-9a-f]{32}$' -or
        -not [StringComparer]::OrdinalIgnoreCase.Equals($source,(Join-Path $directory $Baseline.MsiName))) {
        throw 'The baseline copy is outside its isolated source directory.'
    }
    Assert-InstallerSourcePackage -SourceDirectory $directory -FileName $Baseline.MsiName `
        -ExpectedSha256 $Baseline.MsiSha256 -ExpectedLength $Baseline.MsiLength
    $archiveDirectory = New-IsolatedBaselineDirectory -RunnerDirectory $runner -Prefix 'ShadowPlayerSourceArchive-'
    $archivePath = Join-Path $archiveDirectory $Baseline.MsiName
    Assert-NoReparseAncestors -Path $archivePath
    [IO.File]::Move($source,$archivePath)
    Assert-NoReparseAncestors -Path $source
    if (Test-Path -LiteralPath $source) { throw 'The isolated baseline source did not disappear.' }
    Assert-InstallerSourcePackage -SourceDirectory $archiveDirectory -FileName $Baseline.MsiName `
        -ExpectedSha256 $Baseline.MsiSha256 -ExpectedLength $Baseline.MsiLength
    $registeredSource = Get-CurrentUserMsiProductValue -ProductCode $Baseline.ProductCode -Property 'InstallSource'
    if ([string]::IsNullOrWhiteSpace($registeredSource) -or
        -not [StringComparer]::OrdinalIgnoreCase.Equals((Get-CanonicalPath $registeredSource),$directory)) {
        throw 'The registered baseline source changed while archiving the isolated copy.'
    }
    return $archiveDirectory
}

function Get-VerifiedBaselineArtifactPath {
    param(
        [string]$Path,
        [Parameter(Mandatory = $true)][string]$FileName,
        [Parameter(Mandatory = $true)][long]$ExpectedLength,
        [Parameter(Mandatory = $true)][string]$ExpectedSha256,
        [Parameter(Mandatory = $true)][string]$RunnerTemporaryDirectory,
        [Parameter(Mandatory = $true)][string]$CandidateDirectory
    )
    if ([string]::IsNullOrWhiteSpace($Path) -or -not [IO.Path]::IsPathFullyQualified($Path)) {
        throw 'The upgrade scenario requires an absolute path to the pinned baseline artifact.'
    }
    $canonicalPath = Get-CanonicalPath $Path
    if (-not (Test-PathWithin -Parent $RunnerTemporaryDirectory -Child $canonicalPath) -or
        (Test-PathWithin -Parent $CandidateDirectory -Child $canonicalPath)) {
        throw 'The pinned baseline artifact must be below RUNNER_TEMP and outside the candidate artifact directory.'
    }
    Assert-NoReparseAncestors -Path $canonicalPath
    if (-not (Test-Path -LiteralPath $canonicalPath -PathType Leaf)) {
        throw 'The pinned baseline artifact is unavailable.'
    }
    $item = Get-Item -LiteralPath $canonicalPath -Force -ErrorAction Stop
    if ($item.Name -cne $FileName -or $item.LinkType -or
        ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0 -or
        [long]$item.Length -ne $ExpectedLength -or
        (Get-Sha256Hex -Path $canonicalPath) -cne $ExpectedSha256) {
        throw 'The baseline artifact does not match its pinned filename, file type, size, or SHA-256.'
    }
    return $canonicalPath
}

function Assert-LegacyInstallerSourceAbsent {
    param([Parameter(Mandatory = $true)][hashtable]$Baseline)
    $sourceDirectory = Get-PersistedInstallerSourceDirectory -Sha256 $Baseline.MsiSha256
    $sourcePath = Join-Path $sourceDirectory $Baseline.MsiName
    Assert-NoReparseAncestors -Path $sourcePath
    if (Test-Path -LiteralPath $sourcePath) {
        throw 'An unexpected persisted legacy MSI source exists.'
    }
}

if ($MsiSha256 -cnotmatch '^[0-9A-Fa-f]{64}$' -or $SetupSha256 -cnotmatch '^[0-9A-Fa-f]{64}$') { throw 'Artifact SHA-256 parameters must be 64 hexadecimal characters.' }
$artifactRoot = Get-CanonicalPath $ArtifactDirectory
if (-not (Test-Path -LiteralPath $artifactRoot -PathType Container)) { throw 'ArtifactDirectory does not exist.' }
Assert-NoReparseAncestors -Path $artifactRoot
$runnerTemp = Get-CanonicalPath $env:RUNNER_TEMP
Assert-NoReparseAncestors -Path $runnerTemp
$artifactItems = @(Get-ChildItem -LiteralPath $artifactRoot -Force)
if ($artifactItems.Count -ne 3) { throw 'ArtifactDirectory must contain exactly the MSI, Setup EXE, and SHA256SUMS.txt.' }
$msiName = "ShadowPlayer_${expectedVersion}_x64_en-US.msi"
$setupName = "ShadowPlayer_${expectedVersion}_x64-setup.exe"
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

$isSetupUpgradeScenario = $Scenario -in @('setup-upgrade','snapshot-setup-upgrade','v110-setup-upgrade')
$isMissingSourceScenario = $Scenario -in @('missing-source-upgrade','snapshot-missing-source-upgrade','v110-missing-source-upgrade')
$is110Scenario = $Scenario -in @('v110-upgrade','v110-missing-source-upgrade','v110-setup-upgrade','v110-rollback')
$isRollbackScenario = $Scenario -ceq 'v110-rollback'
if ($is110Scenario) {
    Assert-HostedCandidateTestEnvironment
    if ($env:GITHUB_JOB -cne 'installed-candidate' -or $env:CANDIDATE_SCENARIO -cne $Scenario -or
        $env:CANDIDATE_KIND -cne $Kind -or $env:UPGRADE_BASELINE_MODE -cnotin @('published','archive') -or
        ($isRollbackScenario -and $Kind -cne 'exe')) {
        throw 'The 1.1.0 upgrade scenarios require the matching hosted archive job.'
    }
}
if ($isMissingSourceScenario) {
    Assert-HostedCandidateTestEnvironment
    if ($env:GITHUB_JOB -cne 'installed-candidate' -or $env:CANDIDATE_SCENARIO -cne $Scenario -or
        (-not $is110Scenario -and $env:UPGRADE_BASELINE_MODE -cne 'archive')) {
        throw 'Missing-source upgrades require the matching hosted installed-candidate archive scenario.'
    }
}
$useDownloadedSetup = $env:GITHUB_EVENT_NAME -ceq 'push' -and $Kind -ieq 'exe' -and $Scenario -cin @('snapshot-setup-upgrade','v110-setup-upgrade')
$isUpgradeScenario = $Scenario -ine 'fresh'
$baselineVersion = $null
$baseline = $null
$previousMsiCanonicalPath = $null
$previousSetupCanonicalPath = $null
$previousPackageCode = $null
if ($isUpgradeScenario) {
    $baselineVersion = if ($is110Scenario) { '1.1.0' } elseif ($Scenario -in @('snapshot-upgrade','snapshot-setup-upgrade','snapshot-missing-source-upgrade')) { '1.0.1' } else { '1.0.0' }
    $baseline = $publishedBaselines[$baselineVersion]
    $previousMsiCanonicalPath = Get-VerifiedBaselineArtifactPath -Path $PreviousMsiPath -FileName $baseline.MsiName `
        -ExpectedLength $baseline.MsiLength -ExpectedSha256 $baseline.MsiSha256 `
        -RunnerTemporaryDirectory $runnerTemp -CandidateDirectory $artifactRoot
    $previousPackageCode = Get-VerifiedMsiPackageCode -Path $previousMsiCanonicalPath -ExpectedName $baseline.ProductName `
        -ExpectedVersion $baselineVersion -ExpectedProductCode $baseline.ProductCode -ExpectedUpgradeCode $expectedUpgradeCode
    if ($isMissingSourceScenario -and ($previousPackageCode -cnotmatch '^\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$' -or
        $previousPackageCode -cin $guardedProductCodes -or $previousPackageCode -ceq $expectedUpgradeCode)) {
        throw 'The pinned baseline MSI package code is invalid.'
    }
}
elseif ($PSBoundParameters.ContainsKey('PreviousMsiPath')) {
    throw 'Fresh scenario must not receive a previous MSI path.'
}

if ($isSetupUpgradeScenario) {
    $previousSetupCanonicalPath = Get-VerifiedBaselineArtifactPath -Path $PreviousSetupPath -FileName $baseline.SetupName `
        -ExpectedLength $baseline.SetupLength -ExpectedSha256 $baseline.SetupSha256 `
        -RunnerTemporaryDirectory $runnerTemp -CandidateDirectory $artifactRoot
}
elseif ($PSBoundParameters.ContainsKey('PreviousSetupPath')) {
    throw 'Only Setup-upgrade scenarios may receive a previous Setup EXE path.'
}

Assert-PeIdentity -Path $setupPath -ExpectedProductName 'ShadowPlayer' -ExpectedFileDescription 'ShadowPlayer Setup' `
    -ExpectedFileVersion $expectedPeVersion -ExpectedProductVersion $expectedPeVersion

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
foreach ($pair in @(@('ProductName','ShadowPlayer'),@('ProductVersion',$expectedVersion),@('Manufacturer','KingsleyHK0323'),
    @('ProductCode',$expectedProductCode),@('UpgradeCode',$expectedUpgradeCode))) {
    if (-not $properties.ContainsKey($pair[0]) -or $properties[$pair[0]] -cne $pair[1]) { throw "MSI identity check failed for $($pair[0])." }
}
$productCode = $expectedProductCode
if ($packageCode -cnotmatch '^\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}$' -or
    $packageCode -cin $guardedProductCodes -or $packageCode -ceq $expectedUpgradeCode -or
    ($isUpgradeScenario -and $packageCode -ieq $previousPackageCode)) {
    throw 'MSI PackageCode must be an uppercase braced GUID distinct from the guarded product, upgrade, and baseline package codes.'
}
foreach ($guardedCode in $guardedProductCodes) {
    Assert-GuardedProductAbsent -ProductCode $guardedCode
}
foreach ($publishedBaseline in $publishedBaselines.Values) {
    Assert-LegacyInstallerSourceAbsent -Baseline $publishedBaseline
}

$installRoot = Join-Path (Join-Path $env:LOCALAPPDATA 'Programs') 'ShadowPlayer'
$guiPath = Join-Path $installRoot 'ShadowPlayer.exe'
$enginePath = Join-Path $installRoot 'ShadowPlayerEngine.exe'
$practicePath = Join-Path $installRoot 'ShadowPlayerPractice.exe'
$startMenuRoot = [Environment]::GetFolderPath([Environment+SpecialFolder]::Programs)
$shortcutFolder = Join-Path $startMenuRoot 'ShadowPlayer'
$shortcutPath = Join-Path $shortcutFolder 'ShadowPlayer.lnk'
$legacy100ShortcutFolder = Join-Path $startMenuRoot 'ShadowPlayer 1.0.0 Public Beta'
$legacy100ShortcutPath = Join-Path $legacy100ShortcutFolder 'ShadowPlayer 1.0.0 Public Beta.lnk'
if (Test-Path -LiteralPath $installRoot) { throw 'The application directory already exists; refusing to modify an existing installation.' }
if (Test-Path -LiteralPath $shortcutPath) { throw 'The candidate Start Menu shortcut already exists; refusing to modify it.' }
if (Test-Path -LiteralPath $legacy100ShortcutPath) { throw 'The published v1.0.0 Start Menu shortcut already exists without its guarded product; refusing to modify it.' }
$systemPath = [Environment]::GetFolderPath([Environment+SpecialFolder]::System)
$msiexecPath = Join-Path $systemPath 'msiexec.exe'
if (-not (Test-Path -LiteralPath $msiexecPath -PathType Leaf)) { throw 'Windows Installer executable is unavailable.' }
$snapshotFiles = New-SyntheticLearningSnapshot -TemporaryRoot $runnerTemp
# OpenAI-Codex_SourceCode03: Canaries model user-selected paths without accessing real user data.
$script:externalCanaries = @()
if ($is110Scenario -or ($env:GITHUB_JOB -ceq 'installed-candidate' -and $Scenario -ceq 'fresh' -and $Kind -ceq 'exe')) {
    $script:externalCanaries = @(New-SyntheticExternalCanaries -TemporaryRoot $runnerTemp)
}
$logPath = Join-Path $runnerTemp ('ShadowPlayer-' + $Kind + '-' + [Guid]::NewGuid().ToString('N') + '.msi.log')
$previousLogPath = Join-Path $runnerTemp ('ShadowPlayer-previous-' + [Guid]::NewGuid().ToString('N') + '.msi.log')
$failure = $null
$script:homeCheckReason = $null
$script:homeWindowFlags = 0
$script:homeWindowCount = 0
$script:homeMainPresent = $false
$script:homeExtraClasses = 0
$script:homeExtraFlags = 0
$script:rollbackProof = @{
    Stage = 'preflight'; Attempt = 'rollback'; LeaseOpened = $false; ChildStarted = $false
    SetupReturned = $false; ExitCode = $null; RollbackVerified = $false
    RestoreStarted = $false; RestoreCompleted = $false
}
$consentRefusalDiagnostic = $null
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
$script:profileCheckStage = $null
$script:profileCheckId = 0
$script:profileCheckCleanupFailed = $false
$profileCheckCompleted = $false
$preparedLegacyProfile = $null
$installedByThisTest = $false
$previousInstalledByThisTest = $false
$legacyCachePresent = $false
$missingSourceCopy = $null
$missingSourceArchive = $null

try {
    if ($isRollbackScenario) { $script:rollbackProof.Stage = 'baseline-install' }
    if ($isUpgradeScenario) {
        $baselineInstallPath = $previousMsiCanonicalPath
        $baselineWorkingDirectory = $runnerTemp
        if ($isMissingSourceScenario) {
            $currentStep = 'isolated pinned baseline MSI copy'
            $missingSourceCopy = New-MissingSourceBaselineCopy -RunnerDirectory $runnerTemp -VerifiedMsi $previousMsiCanonicalPath -Baseline $baseline
            $baselineInstallPath = $missingSourceCopy.Path
            $baselineWorkingDirectory = $missingSourceCopy.Directory
        }
        $currentStep = if ($isSetupUpgradeScenario) { "published v$baselineVersion Setup baseline install" } else { "published v$baselineVersion baseline install" }
        if ($isSetupUpgradeScenario) {
            $previousInstallReturnCode = Get-InstallerReturnCode -Executable $previousSetupCanonicalPath -Arguments @('--ci-silent') -WorkingDirectory $runnerTemp
        }
        else {
            $previousInstallReturnCode = Get-InstallerReturnCode -Executable $msiexecPath `
                -Arguments @('/i',$baselineInstallPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$previousLogPath) `
                -WorkingDirectory $baselineWorkingDirectory
        }
        $previousStateAfterInstall = Get-ProductState -ProductCode $baseline.ProductCode
        if ($previousStateAfterInstall -ne -1) { $previousInstalledByThisTest = $true }
        if ($previousInstallReturnCode -notin @(0,3010)) { throw "Published v$baselineVersion baseline installer returned code $previousInstallReturnCode" }
        $currentStep = "published v$baselineVersion baseline registration check"
        Assert-Registration -ProductCode $baseline.ProductCode -ExpectedName $baseline.ProductName -ExpectedVersion $baselineVersion
        foreach ($guardedCode in $guardedProductCodes) {
            if ($guardedCode -cne $baseline.ProductCode) {
                Assert-GuardedProductAbsent -ProductCode $guardedCode
            }
        }
        if ($baselineVersion -ceq '1.0.0') {
            if (-not (Test-Path -LiteralPath $legacy100ShortcutPath -PathType Leaf)) {
                throw 'The published v1.0.0 baseline Start Menu shortcut is missing.'
            }
            Assert-NoReparseAncestors -Path $legacy100ShortcutPath
        }
        else {
            Assert-Shortcut -ShortcutPath $shortcutPath -ExpectedTarget $guiPath -ExpectedDescription 'ShadowPlayer'
        }

        $currentStep = "synthetic learning snapshot after v$baselineVersion baseline install"
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        if ($isSetupUpgradeScenario) {
            if ($is110Scenario) {
                # OpenAI-Codex_SourceCode03: 1.1.0 Setup registers a persistent, pinned MSI source.
                $currentStep = 'published 1.1.0 Setup persisted source check'
                $baselineSourceDirectory = Get-PersistedInstallerSourceDirectory -Sha256 $baseline.MsiSha256
                Assert-ProductInstallerSource -ProductCode $baseline.ProductCode -ExpectedSourceDirectory $baselineSourceDirectory -FileName $baseline.MsiName -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
                $baselineInstaller = New-WindowsInstallerCom
                try {
                    if ([string]$baselineInstaller.ProductInfo($baseline.ProductCode,'PackageCode') -cne $previousPackageCode) {
                        throw 'The registered 1.1.0 package code differs from the pinned MSI.'
                    }
                }
                finally { Release-ComReference $baselineInstaller }
            }
            else {
                $currentStep = 'published Setup extraction cleanup check'
                Assert-PreviousSetupExtractionWasRemoved -RunnerTemporaryDirectory $runnerTemp -Baseline $baseline
            }
            $currentStep = 'published Windows Installer managed cache check'
            $legacyCachePresent = Test-PreviousProductManagedCachePresent -ProductCode $baseline.ProductCode
        }
        elseif ($isMissingSourceScenario) {
            $currentStep = 'isolated baseline registration and source check'
            Assert-ProductInstallerSource -ProductCode $baseline.ProductCode -ExpectedSourceDirectory $missingSourceCopy.Directory `
                -FileName $baseline.MsiName -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
            $installer = New-WindowsInstallerCom
            try {
                if ([string]$installer.ProductInfo($baseline.ProductCode,'PackageCode') -cne $previousPackageCode) {
                    throw 'The registered baseline package code does not match the pinned MSI.'
                }
            }
            finally { Release-ComReference $installer }
            $currentStep = 'isolated baseline managed cache and source archive'
            $legacyCachePresent = Test-PreviousProductManagedCachePresent -ProductCode $baseline.ProductCode
            $missingSourceArchive = Move-MissingSourceBaselineCopy -RunnerDirectory $runnerTemp -Copy $missingSourceCopy -Baseline $baseline
            $legacyCachePresent = Test-PreviousProductManagedCachePresent -ProductCode $baseline.ProductCode
        }
        else {
            $currentStep = 'published baseline MSI source check'
            Assert-ProductInstallerSource -ProductCode $baseline.ProductCode `
                -ExpectedSourceDirectory ([IO.Path]::GetDirectoryName($previousMsiCanonicalPath)) `
                -FileName $baseline.MsiName -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
        }
        foreach ($publishedBaseline in $publishedBaselines.Values) {
            if ($is110Scenario -and $isSetupUpgradeScenario -and $publishedBaseline.ProductCode -ceq $baseline.ProductCode) {
                continue
            }
            Assert-LegacyInstallerSourceAbsent -Baseline $publishedBaseline
        }
    }

    # OpenAI-Codex_BeforeWindowsAR: create the legacy state only after the pinned baseline is registered.
    if ($Scenario -cin @('v110-upgrade','v110-setup-upgrade')) {
        Assert-HostedCandidateTestEnvironment
        if (-not $previousInstalledByThisTest -or (Get-ProductState -ProductCode $baseline.ProductCode) -ne 5 -or
            (Get-ProductState -ProductCode $productCode) -ne -1) {
            throw 'The legacy profile requires the verified installed 1.1.0 baseline.'
        }
        Assert-Registration -ProductCode $baseline.ProductCode -ExpectedName $baseline.ProductName -ExpectedVersion '1.1.0'
        $currentStep = 'prepare isolated legacy profile before upgrade'
        $preparedLegacyProfile = New-PreparedLegacyProfile -WorkingDirectory $runnerTemp
        Assert-PreparedLegacyProfile -Prepared $preparedLegacyProfile
    }

    if ($isUpgradeScenario) {
        # OpenAI-Codex_SourceCode01: prove that silence alone cannot replace a verified baseline.
        $currentStep = 'unconfirmed upgrade refusal'
        [void](Test-PreviousProductManagedCachePresent -ProductCode $baseline.ProductCode)
        $consentCache = Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'LocalPackage'
        $consentCacheHash = Get-Sha256Hex -Path $consentCache
        $consentSource = Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'InstallSource'
        Assert-NoReparseAncestors -Path $guiPath
        $consentExecutableHash = Get-Sha256Hex -Path $guiPath
        # OpenAI-Codex_SC02: Check the full candidate against the installed 1.1.0 without changing it.
        if ($env:GITHUB_JOB -ceq 'installed-candidate' -and $Kind -ceq 'exe' -and $Scenario -ceq 'v110-upgrade') {
            Assert-SetupCheckOnly -SetupPath $setupPath -ExpectedSha256 $SetupSha256 -ExpectedState legacy -WorkingDirectory $runnerTemp
            Assert-Registration -ProductCode $baseline.ProductCode -ExpectedName $baseline.ProductName -ExpectedVersion $baselineVersion
            Assert-GuardedProductAbsent -ProductCode $productCode
            $checkInstaller = New-WindowsInstallerCom
            try {
                if ([string]$checkInstaller.ProductInfo($baseline.ProductCode, 'PackageCode') -cne $previousPackageCode) {
                    throw 'The baseline package identity changed during Setup check.'
                }
            }
            finally { Release-ComReference $checkInstaller }
            if ((Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'InstallSource') -cne $consentSource -or
                (Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'LocalPackage') -cne $consentCache -or
                (Get-Sha256Hex -Path $consentCache) -cne $consentCacheHash -or (Get-Sha256Hex -Path $guiPath) -cne $consentExecutableHash) {
                throw 'The baseline source, managed cache or executable changed during Setup check.'
            }
            Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        }
        foreach ($consentKind in @('msi','exe')) {
            if ($consentKind -ceq 'msi') {
                $consentLog = Join-Path $runnerTemp ('ShadowPlayer-ConsentRefusal-' + [Guid]::NewGuid().ToString('N') + '.msi.log')
                $consentCode = Get-InstallerReturnCode -Executable $msiexecPath `
                    -Arguments @('/i',$msiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$consentLog) -WorkingDirectory $runnerTemp
                if ((Get-ProductState -ProductCode $productCode) -ne -1) { $installedByThisTest = $true }
                if ($consentCode -ne 1603 -or -not (Test-Path -LiteralPath $consentLog -PathType Leaf)) {
                    $consentRefusalDiagnostic = @{ Kind = 'msi'; Code = [int]$consentCode; Check = $null }
                    throw 'Unconfirmed MSI upgrade did not fail at LaunchConditions.'
                }
                Assert-NoReparseAncestors -Path $consentLog
                $consentLogItem = Get-Item -LiteralPath $consentLog -Force
                if ($consentLogItem.Length -le 0 -or $consentLogItem.Length -gt 16777216) { throw 'Consent refusal log is outside the test bound.' }
                $consentLogText = [IO.File]::ReadAllText($consentLog)
                if (-not $consentLogText.Contains('Back up your ShadowPlayer data before upgrading.') -or
                    $consentLogText -notmatch 'Action ended[^\r\n]*:\s*LaunchConditions\.\s*Return value 3\.') {
                    throw 'The MSI did not report the explicit backup acknowledgement condition.'
                }
            }
            else {
                $consentCode = Get-InstallerReturnCode -Executable $setupPath -Arguments @('--ci-silent') -WorkingDirectory $runnerTemp -CaptureSetupCheck
                if ((Get-ProductState -ProductCode $productCode) -ne -1) { $installedByThisTest = $true }
                if ($consentCode -ne 1602) {
                    $consentRefusalDiagnostic = @{ Kind = 'exe'; Code = [int]$consentCode; Check = $script:consentSetupCheck }
                    throw 'Unconfirmed Setup upgrade did not return cancellation.'
                }
            }
            Assert-Registration -ProductCode $baseline.ProductCode -ExpectedName $baseline.ProductName -ExpectedVersion $baselineVersion
            Assert-GuardedProductAbsent -ProductCode $productCode
            $consentInstaller = New-WindowsInstallerCom
            try {
                if ([string]$consentInstaller.ProductInfo($baseline.ProductCode,'PackageCode') -cne $previousPackageCode) {
                    throw 'The baseline package registration changed after consent refusal.'
                }
            }
            finally { Release-ComReference $consentInstaller }
            if ((Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'InstallSource') -cne $consentSource -or
                (Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'LocalPackage') -cne $consentCache -or
                (Get-Sha256Hex -Path $consentCache) -cne $consentCacheHash -or (Get-Sha256Hex -Path $guiPath) -cne $consentExecutableHash) {
                throw 'The baseline source, managed cache or executable changed after consent refusal.'
            }
            Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
            if ((Get-Sha256Hex -Path $msiPath) -cne $MsiSha256.ToLowerInvariant() -or
                (Get-Sha256Hex -Path $setupPath) -cne $SetupSha256.ToLowerInvariant()) {
                throw 'The candidate artifacts changed after consent refusal.'
            }
        }
    }

# OpenAI-Codex_SC02: Restrict this inventory to hosted Setup log names, not their contents.
function Get-HostedUpgradeLogNames {
    param([Parameter(Mandatory = $true)][string]$LogRoot)
    Assert-NoReparseAncestors -Path $LogRoot
    if (-not (Test-Path -LiteralPath $LogRoot -PathType Container)) { return }
    $logs = @(Get-ChildItem -LiteralPath $LogRoot -Filter 'Setup-*.msi.log' -File -Force)
    if ($logs.Count -gt 256) { throw 'hosted-upgrade-log-count' }
    foreach ($log in $logs) {
        if ($log.Name -cnotmatch '^Setup-[0-9]{8}-[0-9]{6}-[0-9a-f]{32}\.msi\.log$') {
            throw 'hosted-upgrade-log-name'
        }
        $log.Name
    }
}

# OpenAI-Codex_SC02: Require the outer execute sequence and its server-side upgrade properties.
function Assert-HostedUpgradeLog {
    param([Parameter(Mandatory = $true)][string]$LogRoot,
          [Parameter(Mandatory = $true)][AllowEmptyCollection()][string[]]$PriorNames)
    $names = @(Get-HostedUpgradeLogNames -LogRoot $LogRoot)
    foreach ($name in $PriorNames) {
        if ($name -cnotin $names) { throw 'hosted-upgrade-log-inventory' }
    }
    $newNames = @($names | Where-Object { $_ -cnotin $PriorNames })
    if ($newNames.Count -ne 1) { throw 'hosted-upgrade-log-count' }
    $path = Join-Path $LogRoot $newNames[0]
    $proof = Get-HostedBaselineFileProof -Path $path -MaximumLength 16777216
    if ($proof.Length -le 0) { throw 'hosted-upgrade-log-size' }
    Assert-NoReparseAncestors -Path $path
    $stream = [IO.File]::Open($path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
    $reader = $null
    try {
        if ($stream.Length -ne $proof.Length -or
            [ShadowPlayerBeta.SyntheticFixtureOwner]::Identity($stream) -cne $proof.Identity) {
            throw 'hosted-upgrade-log-identity'
        }
        $hash = [Security.Cryptography.SHA256]::Create()
        try {
            if ([Convert]::ToHexString($hash.ComputeHash($stream)).ToLowerInvariant() -cne $proof.Sha256) {
                throw 'hosted-upgrade-log-identity'
            }
            $stream.Position = 0
        }
        finally { $hash.Dispose() }
        $reader = [IO.StreamReader]::new($stream, [Text.Encoding]::UTF8, $true)
        $text = $reader.ReadToEnd()
    }
    finally {
        if ($null -ne $reader) { $reader.Dispose() }
        $stream.Dispose()
    }
    $after = Get-HostedBaselineFileProof -Path $path -MaximumLength 16777216
    if ($after.Identity -cne $proof.Identity -or $after.Length -ne $proof.Length -or
        $after.Sha256 -cne $proof.Sha256) { throw 'hosted-upgrade-log-identity' }

    $phase = 0
    $seen110 = $false
    $seenOlder = $false
    $expected = '{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}'
    foreach ($line in ($text -split '\r?\n')) {
        if ($line -cmatch '^Action start [^:]+:[^:]+:[^:]+: ([A-Za-z]+)\.') {
            $action = $Matches[1]
            if ($action -ceq 'FindRelatedProducts') {
                if ($phase -ne 0) { throw 'hosted-upgrade-log-sequence' }
                $phase = 1
            }
            elseif ($action -ceq 'LaunchConditions') {
                if ($phase -ne 2 -or -not $seen110 -or -not $seenOlder) {
                    throw 'hosted-upgrade-log-sequence'
                }
                $phase = 3
            }
            elseif ($action -ceq 'InstallInitialize') {
                if ($phase -ne 4) { throw 'hosted-upgrade-log-sequence' }
                return
            }
            elseif ($action -ceq 'RemoveExistingProducts' -and $phase -lt 4) {
                throw 'hosted-upgrade-log-sequence'
            }
        }
        if ($line -cmatch '^Action ended [^:]+:[^:]+:[^:]+: (FindRelatedProducts|LaunchConditions)\. Return value ([0-9]+)\.') {
            $action = $Matches[1]
            $result = $Matches[2]
            if ($result -cne '1') { throw 'hosted-upgrade-log-sequence' }
            if ($action -ceq 'FindRelatedProducts' -and $phase -eq 1) { $phase = 2 }
            elseif ($action -ceq 'LaunchConditions' -and $phase -eq 3) { $phase = 4 }
            else { throw 'hosted-upgrade-log-sequence' }
        }
        # Client/property dumps and later removed-product sessions are not selection evidence.
        if ($phase -ge 1 -and $phase -le 4 -and
            $line -cmatch '^MSI \(s\).*: PROPERTY CHANGE: (Adding|Modifying|Deleting) (SPPREVIOUS|SPPREVIOUS101|SPPREVIOUS110|SPOLDER|SPNEWER) property\b') {
            $verb = $Matches[1]
            $property = $Matches[2]
            if ($phase -gt 2 -or $verb -cne 'Adding' -or
                $property -cnotin @('SPPREVIOUS110','SPOLDER')) {
                throw 'hosted-upgrade-log-selection'
            }
            $pattern = "^MSI \(s\).*: PROPERTY CHANGE: Adding $property property\. Its value is '" +
                [regex]::Escape($expected) + "'\.\s*$"
            if ($line -cnotmatch $pattern) { throw 'hosted-upgrade-log-selection' }
            if ($property -ceq 'SPPREVIOUS110') {
                if ($seen110) { throw 'hosted-upgrade-log-selection' }
                $seen110 = $true
            }
            else {
                if ($seenOlder) { throw 'hosted-upgrade-log-selection' }
                $seenOlder = $true
            }
        }
    }
    throw 'hosted-upgrade-log-sequence'
}

# OpenAI-Codex_SC02: A failed native query is never evidence of absence.
function Assert-HostedPrevious100Absent {
    $scopes = @('machine','current','all')
    for ($index = 0; $index -lt $scopes.Count; $index++) {
        try { $result = [ShadowPlayerBeta.CurrentUserMsiRegistration]::QueryPrevious100Context($index) }
        catch { throw 'hosted-upgrade-native-unavailable' }
        if ($result -ne 259) {
            throw ('hosted-upgrade-product scope={0} win32={1}' -f $scopes[$index], $result)
        }
    }
}
# OpenAI-Codex_RollbackBC: Only the hosted rollback fixture uses this directory handle.
# OpenAI-Codex_RollbackProofBC: Bind the copy evidence to the pinned MSI File table.
function Get-HostedRollbackFileIdentity {
    param([string]$MsiPath)
    $com = New-WindowsInstallerCom
    $database = $null
    try {
        $database = $com.OpenDatabase($MsiPath, 0)
        $dirs = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($row in @(Read-MsiRows -Database $database -Table 'Directory' -Columns @('Directory','Directory_Parent','DefaultDir'))) {
            $dirs.Add([string]$row.Directory, $row)
        }
        $components = [Collections.Generic.Dictionary[string,object]]::new([StringComparer]::Ordinal)
        foreach ($row in @(Read-MsiRows -Database $database -Table 'Component' -Columns @('Component','Directory_'))) {
            $components.Add([string]$row.Component, $row)
        }
        $files = @(Read-MsiRows -Database $database -Table 'File' -Columns @('File','Component_','FileName'))
        $names = [Collections.Generic.Dictionary[string,int]]::new([StringComparer]::OrdinalIgnoreCase)
        $targetRows = [Collections.Generic.List[object]]::new()
        foreach ($file in $files) {
            if (-not $components.ContainsKey([string]$file.Component_)) { throw 'Invalid rollback MSI component.' }
            $dir = Resolve-InstalledDirectory -DirectoryId ([string]$components[[string]$file.Component_].Directory_) -DirectoryMap $dirs
            $parts = @(([string]$file.FileName).Split('|'))
            if ($parts.Count -ne 2 -or [string]::IsNullOrEmpty($parts[0]) -or [string]::IsNullOrEmpty($parts[1])) {
                throw 'Invalid rollback MSI filename.'
            }
            $fileNames = @(@($parts[0]; $parts[1]; [string]$file.FileName) | Select-Object -Unique)
            foreach ($name in $fileNames) {
                if ($names.ContainsKey($name)) { $names[$name]++ } else { $names.Add($name, 1) }
            }
            $relative = if ($dir.Length -eq 0) { $parts[1] } else { $dir + '/' + $parts[1] }
            if ($relative -ceq 'ShadowPlayerEngine.exe') {
                $targetRows.Add([pscustomobject]@{ Key = [string]$file.File; Names = $fileNames })
            }
        }
        if ($targetRows.Count -ne 1 -or $targetRows[0].Key -cnotmatch '^[A-Za-z_][A-Za-z0-9_.]*$') {
            throw 'The rollback target does not have a unique MSI file identity.'
        }
        $uniqueNames = @($targetRows[0].Names | Where-Object { $names[$_] -eq 1 })
        return [pscustomobject]@{ Key = $targetRows[0].Key; Names = $uniqueNames }
    }
    finally {
        if ($null -ne $database) { Release-ComReference $database }
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($com)
    }
}

# OpenAI-Codex_RollbackEvidenceBD: Decode only bounded, ordinary MSI logs.
function Get-HostedRollbackLogEncoding {
    param([string]$Path)
    $stream = [IO.File]::OpenRead($Path)
    try {
        if ($stream.Length -le 0 -or $stream.Length -gt 16777216) { throw 'Rollback log exceeds its bound.' }
        $prefix = [byte[]]::new(4)
        $count = $stream.Read($prefix, 0, $prefix.Length)
    }
    finally { $stream.Dispose() }
    if ($count -lt 4) { throw 'Rollback log encoding is unavailable.' }
    if (($prefix[0] -eq 0xff -and $prefix[1] -eq 0xfe -and $prefix[2] -eq 0 -and $prefix[3] -eq 0) -or
        ($prefix[0] -eq 0 -and $prefix[1] -eq 0 -and $prefix[2] -eq 0xfe -and $prefix[3] -eq 0xff)) {
        throw 'UTF-32 rollback logs are not supported.'
    }
    if (($prefix[0] -eq 0xff -and $prefix[1] -eq 0xfe) -or
        ($prefix[1] -eq 0 -and $prefix[3] -eq 0 -and $prefix[0] -ge 0x20 -and $prefix[0] -le 0x7e)) {
        return [pscustomobject]@{ Name = 'UTF16LE'; Encoding = [Text.UnicodeEncoding]::new($false, $true, $true) }
    }
    if (($prefix[0] -eq 0xfe -and $prefix[1] -eq 0xff) -or
        ($prefix[0] -eq 0 -and $prefix[2] -eq 0 -and $prefix[1] -ge 0x20 -and $prefix[1] -le 0x7e)) {
        return [pscustomobject]@{ Name = 'UTF16BE'; Encoding = [Text.UnicodeEncoding]::new($true, $true, $true) }
    }
    return [pscustomobject]@{ Name = 'UTF8'; Encoding = [Text.UTF8Encoding]::new($false, $true) }
}

# OpenAI-Codex_RollbackEvidenceBD: Track execution markers independently of UI action text.
# OpenAI-Codex_RollbackBE: Verify forward collision and actual rollback execution.
function Get-HostedRollbackCollisionProof {
    param([string]$Path, $FileIdentity, [string]$TargetPath, [Text.Encoding]$LogEncoding)
    $ignoreCase = [Text.RegularExpressions.RegexOptions]::IgnoreCase
    $scheduled = $false
    $filesStarted = $false
    $active = 'NONE'
    $copyAction = 'NONE'
    $copyAge = 33
    $copyState = 'NO_OPERATION'
    $errorState = 'NO_ERROR'
    $errorKind = 'NONE'
    $errorCode = 'NONE'
    $failure = 'NONE'
    $invalid = $false
    $rollbackExecution = $false
    $server = '^\s*MSI\s*\(\s*s\s*\)\s*(?:\([^)\r\n]{1,32}\)\s*)?(?:\[[0-9:.,]+\]\s*)?:\s*'
    $otherMsi = '^\s*MSI\s*\('
    $endPattern = '^Action\s+ended\b.*?:\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\.\s+Return\s+value\s+(?<value>[0-9]+)\.\s*$'
    $startPattern = '^(?:Action\s+start\b.*?:\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\.|Doing\s+action:\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\s*)$'
    $opStart = '^Executing\s+op:\s*ActionStart\s*\(\s*Name\s*=\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\b'
    $opEnd = '^Executing\s+op:\s*ActionEnd\s*\(\s*Name\s*=\s*(?<action>[A-Za-z][A-Za-z0-9_]*)\b'
    $targetPattern = '(?<![A-Za-z0-9_\\/\-])' + [regex]::Escape($TargetPath) + '(?![A-Za-z0-9_\\/\-]|\.[A-Za-z0-9])'
    $reader = [IO.StreamReader]::new($Path, $LogEncoding, $true)
    try {
        while ($null -ne ($line = $reader.ReadLine())) {
            if ($line.Length -gt 65536 -or $line.Contains([char]0)) { throw 'Invalid rollback log text.' }
            $isServer = [regex]::IsMatch($line, $server, $ignoreCase)
            if ($isServer) { $line = [regex]::Replace($line, $server, '', $ignoreCase) }
            elseif ([regex]::IsMatch($line, $otherMsi, $ignoreCase)) { continue }
            # Continue scanning action results after rollback without accepting rollback copies.
            if ($rollbackExecution) {
                $rollbackEnd = [regex]::Match($line.Trim(), $endPattern, $ignoreCase)
                if ($rollbackEnd.Success -and $errorState -eq 'MATCHED' -and
                    $rollbackEnd.Groups['value'].Value -eq '3' -and $failure -eq 'NONE') {
                    $action = $rollbackEnd.Groups['action'].Value
                    if ($action -in @('InstallFiles','InstallFinalize')) {
                        $failure = if ($action -ieq 'InstallFiles') { 'InstallFiles' } else { 'InstallFinalize' }
                    }
                }
                continue
            }
            $rollbackMarker = [regex]::IsMatch($line, '^\s*(?:Executing\s+rollback\s+script\b|Rollback:)', $ignoreCase) -or
                ($isServer -and [regex]::IsMatch($line, '^Executing\s+op:\s*ActionStart\s*\(\s*Name\s*=\s*Rollback\b', $ignoreCase))
            $rollbackHeader = $isServer -and [regex]::IsMatch($line, '^Executing\s+op:\s*Header\s*\([^)]*(?:,|\()\s*ScriptType\s*=\s*2\s*(?:,|\))', $ignoreCase)
            if ($rollbackMarker -or $rollbackHeader) {
                $rollbackExecution = $true
                continue
            }
            # RollbackInfo is script metadata, not evidence that rollback is executing.
            if ([regex]::IsMatch($line, '^\s*(?:RollbackInfo\b|Executing\s+op:\s*RollbackInfo\b)', $ignoreCase)) { continue }
            if ($copyAge -le 32) { $copyAge++ }
            $end = [regex]::Match($line.Trim(), $endPattern, $ignoreCase)
            if ($end.Success) {
                $action = $end.Groups['action'].Value
                $value = $end.Groups['value'].Value
                if ($action -ieq 'InstallFiles' -and $value -eq '1' -and $filesStarted) { $scheduled = $true }
                if ($errorState -eq 'MATCHED' -and $value -eq '3' -and $action -in @('InstallFiles','InstallFinalize') -and $failure -eq 'NONE') {
                    $failure = if ($action -ieq 'InstallFiles') { 'InstallFiles' } else { 'InstallFinalize' }
                }
                if ($active -ieq $action) { $active = 'NONE' }
                $copyAge = 33
                continue
            }
            $start = [regex]::Match($line.Trim(), $startPattern, $ignoreCase)
            if (-not $start.Success -and $isServer) { $start = [regex]::Match($line, $opStart, $ignoreCase) }
            if ($start.Success) {
                $action = $start.Groups['action'].Value
                # Script ActionStart can repeat the enclosing action before FileCopy.
                if ($errorState -eq 'MATCHED' -and $failure -eq 'NONE') { $invalid = $true }
                $active = if ($action -in @('InstallFiles','InstallFinalize')) { $action } else { 'OTHER' }
                if ($action -ieq 'InstallFiles') { $filesStarted = $true }
                $copyAge = 33
                continue
            }
            if ($isServer -and [regex]::IsMatch($line, $opEnd, $ignoreCase)) {
                if ($errorState -eq 'MATCHED' -and $failure -eq 'NONE') { $invalid = $true }
                $copyAge = 33
                continue
            }
            if (-not $isServer -and [regex]::IsMatch($line, '^\s*Executing\s+op:\s*FileCopy\b', $ignoreCase)) {
                if ($copyState -ne 'MATCHED') { $copyState = 'UNSCOPED' }
                continue
            }
            if ($isServer -and [regex]::IsMatch($line, '^Executing\s+op:', $ignoreCase)) {
                if ($errorState -eq 'MATCHED' -and $failure -eq 'NONE') { $invalid = $true }
                $copyAge = 33
                $copy = [regex]::Match($line, '^Executing\s+op:\s*FileCopy\s*\((?<args>[^\r\n]*)\)\s*$', $ignoreCase)
                if (-not $copy.Success) { continue }
                if ($active -notin @('InstallFiles','InstallFinalize') -or
                    -not ($scheduled -or ($filesStarted -and $active -ieq 'InstallFiles'))) {
                    if ($copyState -ne 'MATCHED') { $copyState = 'CONTEXT' }
                    continue
                }
                $fields = [Collections.Generic.Dictionary[string,string]]::new([StringComparer]::OrdinalIgnoreCase)
                foreach ($m in [regex]::Matches($copy.Groups['args'].Value, '(?:^|,)\s*(?<key>SourceName|SourceCabKey|DestName)\s*=\s*(?<value>[^,()]*)', $ignoreCase)) {
                    $key = $m.Groups['key'].Value
                    if ($fields.ContainsKey($key)) { throw 'Ambiguous rollback copy fields.' }
                    $fields.Add($key, $m.Groups['value'].Value.Trim().Trim('"'))
                }
                $valid = $fields.Count -gt 0
                foreach ($key in $fields.Keys) {
                    $value = $fields[$key]
                    if ($key -ieq 'SourceCabKey') { if ($value -cne $FileIdentity.Key) { $valid = $false } }
                    elseif (-not ($value -ieq $TargetPath -or $value -ceq $FileIdentity.Key -or $value -in $FileIdentity.Names)) { $valid = $false }
                }
                if ($valid) {
                    $copyState = 'MATCHED'
                    $copyAction = $active
                    $copyAge = 0
                }
                elseif ($copyState -ne 'MATCHED') { $copyState = 'IDENTITY' }
                continue
            }
            # OpenAI-Codex_RollbackBG: Classify MSI records without exposing their text.
            $errorMatch = [regex]::Match($line.Trim(), '^(?:Product:\s*[^\r\n]*?--\s*)?(?:DEBUG:\s*)?Error\s+(?<code>[0-9]{4})(?:\.|:|\s)', $ignoreCase)
            $noteMatch = [regex]::Match($line.Trim(), '^Note:\s*1:\s*(?<code>[0-9]{4})(?=\s|$)', $ignoreCase)
            if ($errorMatch.Success -or $noteMatch.Success) {
                $kind = if ($noteMatch.Success) { 'NOTE' } else { 'ERROR' }
                $code = if ($noteMatch.Success) { $noteMatch.Groups['code'].Value } else { $errorMatch.Groups['code'].Value }
                # Database and missing-file errors cannot prove the destination collision.
                $collisionCode = $code -in @('1301','1303','1304','1306','1310','1321')
                $fixedCode = if ($collisionCode -or $code -in @('2203','2318','2321')) { $code } else { 'OTHER' }
                if (-not $collisionCode) {
                    if ($errorState -eq 'NO_ERROR' -or
                        ($errorState -eq 'OTHER_CODE' -and $errorCode -eq 'OTHER' -and $fixedCode -ne 'OTHER')) {
                        $errorState = 'OTHER_CODE'
                        $errorKind = $kind
                        $errorCode = $fixedCode
                    }
                    continue
                }
                $targetMatches = $false
                if ($noteMatch.Success) {
                    # Error 1310 uses field 3 for the destination; the other file messages use field 2.
                    $targetField = if ($code -eq '1310') { '3' } else { '2' }
                    $fields = [regex]::Matches($line.Trim(), '\s+(?<index>[2-9]):\s*(?<value>.*?)(?=\s+[3-9]:|$)', $ignoreCase)
                    $matchingFields = @($fields | Where-Object { $_.Groups['index'].Value -eq $targetField })
                    if ($matchingFields.Count -eq 1) {
                        $value = $matchingFields[0].Groups['value'].Value.Trim()
                        if ($value.Length -ge 2 -and $value[0] -eq '"' -and $value[$value.Length - 1] -eq '"') {
                            $value = $value.Substring(1, $value.Length - 2)
                        }
                        $targetMatches = [StringComparer]::OrdinalIgnoreCase.Equals($value, $TargetPath)
                    }
                }
                else {
                    $targetMatch = [regex]::Match($line, $targetPattern, $ignoreCase)
                    if ($targetMatch.Success) {
                        $beforeTarget = $line.Substring(0, $targetMatch.Index).TrimEnd()
                        $afterTarget = $line.Substring($targetMatch.Index + $targetMatch.Length).Trim()
                        $colonTarget = $code -in @('1303','1304','1310','1321') -and $beforeTarget -match ':\s*"?$' -and
                            $afterTarget -match '^"?(?:\.\s+(?:System error|Verify|The system|Error)\b|\.\s*$|$)'
                        $quotedConflict = $code -eq '1301' -and $beforeTarget.EndsWith("Cannot create the file '", [StringComparison]::OrdinalIgnoreCase) -and
                            $afterTarget.StartsWith([string][char]39) -and
                            $afterTarget.Substring(1) -match '^\.\s+A directory with this name already exists\b'
                        $quotedInUse = $code -eq '1306' -and $beforeTarget.EndsWith("The file '", [StringComparison]::OrdinalIgnoreCase) -and
                            $afterTarget.StartsWith([string][char]39) -and $afterTarget.Substring(1) -match '^\s+is in use\b'
                        $targetMatches = $colonTarget -or $quotedConflict -or $quotedInUse
                    }
                }
                if ($copyAge -le 32 -and $active -ieq $copyAction -and $targetMatches) {
                    $errorState = 'MATCHED'
                    $errorKind = $kind
                    $errorCode = $fixedCode
                }
                elseif ($errorState -ne 'MATCHED') {
                    $errorState = if ($copyAge -gt 32 -or $active -ine $copyAction) { 'CONTEXT' } else { 'TARGET' }
                    $errorKind = $kind
                    $errorCode = $fixedCode
                }
            }
        }
    }
    finally { $reader.Dispose() }
    return [pscustomobject]@{
        Scheduled = [bool]($scheduled -or ($filesStarted -and $copyAction -ieq 'InstallFiles'))
        FileCopy = $copyState -eq 'MATCHED'
        Error = $errorState -eq 'MATCHED'
        RollbackExecution = $rollbackExecution
        CopyState = $copyState
        ErrorState = $errorState
        ErrorKind = $errorKind
        ErrorCode = $errorCode
        Failure = $(if ($invalid) { 'NONE' } else { $failure })
    }
}

$rollbackDirectorySource = @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace ShadowPlayerBeta {
    public static class RollbackDirectory {
        [StructLayout(LayoutKind.Sequential)]
        private struct Information {
            public uint Attributes, CreatedLow, CreatedHigh, AccessLow, AccessHigh, WriteLow, WriteHigh;
            public uint Volume, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }

        [StructLayout(LayoutKind.Sequential)]
        private struct Disposition {
            [MarshalAs(UnmanagedType.U1)] public bool DeleteFile;
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
        private static extern bool CreateDirectoryW(string path, IntPtr security);
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, ExactSpelling = true, SetLastError = true)]
        private static extern SafeFileHandle CreateFileW(string path, uint access, uint share, IntPtr security,
            uint disposition, uint flags, IntPtr template);
        [DllImport("kernel32.dll", ExactSpelling = true, SetLastError = true)]
        private static extern bool GetFileInformationByHandle(SafeFileHandle handle, out Information info);
        [DllImport("kernel32.dll", ExactSpelling = true, SetLastError = true)]
        private static extern bool SetFileInformationByHandle(SafeFileHandle handle, int kind,
            ref Disposition info, uint size);

        private static SafeFileHandle Open(string path, bool deleteAccess) {
            // Share read, write and delete so the probe does not lease an executable.
            var handle = CreateFileW(path, 0x80U | (deleteAccess ? 0x10000U : 0U), 7,
                IntPtr.Zero, 3, 0x02200000U, IntPtr.Zero);
            try {
                Identity(handle);
                return handle;
            } catch {
                handle.Dispose();
                throw;
            }
        }

        public static string Identity(SafeFileHandle handle) {
            Information info;
            if (handle == null || handle.IsInvalid || handle.IsClosed ||
                !GetFileInformationByHandle(handle, out info) || (info.Attributes & 0x400U) != 0 ||
                (info.Attributes & 0x10U) == 0 || (info.IndexHigh == 0 && info.IndexLow == 0))
                throw new IOException("Rollback directory identity is unavailable.");
            return string.Format(System.Globalization.CultureInfo.InvariantCulture, "{0:X8}:{1:X8}:{2:X8}",
                info.Volume, info.IndexHigh, info.IndexLow);
        }

        public static SafeFileHandle Create(string path) {
            // CreateDirectoryW fails if the name already exists. Never remove an unknown occupant.
            if (!CreateDirectoryW(path, IntPtr.Zero))
                throw new IOException("Rollback directory could not be exclusively created.");
            return Open(path, true);
        }

        public static void Remove(string path, SafeFileHandle handle, string expected) {
            if (Identity(handle) != expected)
                throw new IOException("Rollback directory handle changed.");
            using (var check = Open(path, false)) {
                if (Identity(check) != expected)
                    throw new IOException("Rollback directory path changed.");
            }
            foreach (string entry in Directory.EnumerateFileSystemEntries(path))
                throw new IOException("Rollback directory is not empty.");
            var disposition = new Disposition { DeleteFile = true };
            // Delete through the original handle; the filesystem must reject a nonempty directory.
            if (!SetFileInformationByHandle(handle, 4, ref disposition, 1))
                throw new IOException("Rollback directory could not be removed.");
        }
    }
}
'@

    if ($isRollbackScenario) {
        # OpenAI-Codex_RollbackBC: Force a new-file collision without locking an installed executable.
        $script:rollbackProof.Stage = 'baseline-proof'
        $currentStep = 'rollback baseline payload and cache check'
        $oldPayload = @(Get-InstalledPayloadMapFromMsi -MsiPath $previousMsiCanonicalPath -TemporaryRoot $runnerTemp)
        Assert-InstalledPayloadMatchesMsi -InstallRoot $installRoot -PayloadMap $oldPayload
        if ((Get-Sha256Hex -Path $msiPath) -cne $MsiSha256.ToLowerInvariant() -or
            (Get-Sha256Hex -Path $setupPath) -cne $SetupSha256.ToLowerInvariant()) {
            throw 'The hosted candidate artifacts changed.'
        }
        $newPayload = @(Get-InstalledPayloadMapFromMsi -MsiPath $msiPath -TemporaryRoot $runnerTemp)
        $newEngine = @($newPayload | Where-Object { [string]$_.Path -ieq 'ShadowPlayerEngine.exe' })
        $oldEngine = @($oldPayload | Where-Object {
            [string]$_.Path -ieq 'ShadowPlayerEngine.exe' -or
            ([string]$_.Path).StartsWith('ShadowPlayerEngine.exe/', [StringComparison]::OrdinalIgnoreCase)
        })
        if ($newEngine.Count -ne 1 -or $oldEngine.Count -ne 0 -or
            [string]$newEngine[0].Path -cne 'ShadowPlayerEngine.exe' -or
            [long]$newEngine[0].Size -le 0 -or [string]$newEngine[0].Sha256 -cnotmatch '^[0-9a-f]{64}$') {
            throw 'The candidate engine is not a unique new payload entry.'
        }
        $cachePath = Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'LocalPackage'
        [void](Test-PreviousProductManagedCachePresent -ProductCode $baseline.ProductCode)
        $cacheHash = Get-Sha256Hex -Path $cachePath
        $logRoot = Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA 'KingsleyHK0323') 'ShadowPlayer') 'InstallerLogs'
        Assert-NoReparseAncestors -Path $logRoot
        $priorLogs = @()
        if (Test-Path -LiteralPath $logRoot -PathType Container) {
            $priorLogs = @(Get-ChildItem -LiteralPath $logRoot -Filter 'Setup-*.msi.log' -File -Force)
            if ($priorLogs.Count -gt 256) { throw 'The private installer log inventory exceeds the test bound.' }
        }
        $priorNames = @($priorLogs | ForEach-Object { $_.Name })
        $expectedRoot = Get-CanonicalPath (Join-Path (Join-Path $env:LOCALAPPDATA 'Programs') 'ShadowPlayer')
        $collisionPath = Get-CanonicalPath (Join-Path $expectedRoot 'ShadowPlayerEngine.exe')
        if (-not [StringComparer]::OrdinalIgnoreCase.Equals((Get-CanonicalPath $installRoot), $expectedRoot) -or
            -not [StringComparer]::OrdinalIgnoreCase.Equals((Get-CanonicalPath $enginePath), $collisionPath)) {
            throw 'The hosted collision path is not the expected installation child.'
        }
        Assert-NoReparseAncestors -Path $installRoot
        Assert-NoReparseAncestors -Path $collisionPath
        if (-not (Test-Path -LiteralPath $installRoot -PathType Container) -or
            (Test-Path -LiteralPath $collisionPath)) { throw 'The collision target must be absent.' }
        Add-Type -TypeDefinition $rollbackDirectorySource -Language CSharp -ErrorAction Stop
        $script:rollbackProof.Stage = 'lease-open'
        [Console]::WriteLine('SHADOWPLAYER_ROLLBACK_STAGE=lease-opening')
        $collision = [ShadowPlayerBeta.RollbackDirectory]::Create($collisionPath)
        $collisionIdentity = $null
        try {
            $collisionIdentity = [ShadowPlayerBeta.RollbackDirectory]::Identity($collision)
            Assert-NoReparseAncestors -Path $collisionPath
            $script:rollbackProof.LeaseOpened = $true
            [Console]::WriteLine('SHADOWPLAYER_ROLLBACK_STAGE=lease-opened')
            $script:rollbackProof.Stage = 'setup-attempt'
            $currentStep = 'candidate Setup rollback attempt'
            $installReturnCode = Get-InstallerReturnCode -Executable $setupPath -Arguments @('--ci-silent','--backup-confirmed') -WorkingDirectory $runnerTemp -TrackRollback
            if ((Get-ProductState -ProductCode $productCode) -ne -1) { $installedByThisTest = $true }
        }
        finally {
            try {
                if ($null -ne $collisionIdentity) {
                    Assert-NoReparseAncestors -Path $collisionPath
                    [ShadowPlayerBeta.RollbackDirectory]::Remove($collisionPath, $collision, $collisionIdentity)
                }
            }
            finally { $collision.Dispose() }
        }
        if ($installReturnCode -ne 1603 -or $installedByThisTest) {
            throw 'The new-file collision did not produce a failed candidate installation.'
        }
        $script:rollbackProof.Stage = 'rollback-evidence'
        $currentStep = 'rollback evidence check'
        Assert-NoReparseAncestors -Path $logRoot
        $newLogs = @(Get-ChildItem -LiteralPath $logRoot -Filter 'Setup-*.msi.log' -File -Force | Where-Object { $_.Name -cnotin $priorNames })
        if ($newLogs.Count -ne 1 -or $newLogs[0].Name -cnotmatch '^Setup-[0-9]{8}-[0-9]{6}-[0-9a-f]{32}\.msi\.log$') {
            throw 'The failed candidate did not produce one identifiable private MSI log.'
        }
        $logItem = $newLogs[0]
        Assert-NoReparseAncestors -Path $logItem.FullName
        if ($logItem.Length -le 0 -or $logItem.Length -gt 16777216) { throw 'The private MSI log is outside the test bound.' }
        $logFormat = Get-HostedRollbackLogEncoding -Path $logItem.FullName
        $logText = [IO.File]::ReadAllText($logItem.FullName, $logFormat.Encoding)
        $diagnostic = Get-MsiFailureSummary -Path $logItem.FullName -LogEncoding $logFormat.Encoding
        $fileIdentity = Get-HostedRollbackFileIdentity -MsiPath $msiPath
        $proof = Get-HostedRollbackCollisionProof -Path $logItem.FullName -FileIdentity $fileIdentity -TargetPath $collisionPath -LogEncoding $logFormat.Encoding
        $scheduleText = if ($proof.Scheduled) { 'YES' } else { 'NO' }
        $copyText = if ($proof.FileCopy) { 'YES' } else { 'NO' }
        $errorText = if ($proof.Error) { 'YES' } else { 'NO' }
        $firstAction = 'OTHER'
        if ($diagnostic -cmatch '^firstFailureAction=(?<action>InstallFiles|InstallFinalize|InstallValidate|InstallInitialize|CostFinalize|CreateFolders|RemoveFiles|ProcessComponents|NOT_FOUND|UNKNOWN);') {
            $firstAction = $Matches['action']
        }
        $rollbackText = if ($diagnostic -match ';rollbackSeen=YES;') { 'YES' } elseif ($diagnostic -match ';rollbackSeen=NO;') { 'NO' } else { 'UNKNOWN' }
        [Console]::WriteLine(('SHADOWPLAYER_ROLLBACK_PROOF=collisionScheduled={0};collisionFileCopy={1};collisionError={2};collisionFailure={3}' -f
            $scheduleText, $copyText, $errorText, $proof.Failure))
        $executionText = if ($proof.RollbackExecution) { 'YES' } else { 'NO' }
        [Console]::WriteLine(('SHADOWPLAYER_ROLLBACK_DIAGNOSTIC=logEncoding={0};copyState={1};errorState={2};firstFailureAction={3};rollbackSeen={4};rollbackExecution={5};errorKind={6};errorCode={7}' -f
            $logFormat.Name, $proof.CopyState, $proof.ErrorState, $firstAction, $rollbackText, $executionText, $proof.ErrorKind, $proof.ErrorCode))
        if (-not $proof.RollbackExecution -or -not $proof.Scheduled -or -not $proof.FileCopy -or -not $proof.Error -or
            $proof.Failure -notin @('InstallFiles','InstallFinalize') -or -not $logText.Contains($productCode) -or
            $diagnostic -notmatch 'rollbackSeen=YES' -or $diagnostic -notmatch '^firstFailureAction=(?:InstallFiles|InstallFinalize);') {
            throw 'The failed candidate did not prove an InstallFiles collision and Windows Installer rollback.'
        }

        $script:rollbackProof.RollbackVerified = $true
        [Console]::WriteLine('SHADOWPLAYER_ROLLBACK_STAGE=evidence-verified')
        $script:rollbackProof.Stage = 'restored-proof'
        $currentStep = 'restored baseline identity and payload check'
        Assert-GuardedProductAbsent -ProductCode $productCode
        Assert-Registration -ProductCode $baseline.ProductCode -ExpectedName $baseline.ProductName -ExpectedVersion $baselineVersion
        Assert-ProductInstallerSource -ProductCode $baseline.ProductCode -ExpectedSourceDirectory ([IO.Path]::GetDirectoryName($previousMsiCanonicalPath)) -FileName $baseline.MsiName -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
        [void](Test-PreviousProductManagedCachePresent -ProductCode $baseline.ProductCode)
        $restoredCache = Get-CurrentUserMsiProductValue -ProductCode $baseline.ProductCode -Property 'LocalPackage'
        if ($restoredCache -cne $cachePath -or (Get-Sha256Hex -Path $restoredCache) -cne $cacheHash) {
            throw 'The baseline managed cache changed during rollback.'
        }
        Assert-InstalledPayloadMatchesMsi -InstallRoot $installRoot -PayloadMap $oldPayload
        Assert-Shortcut -ShortcutPath $shortcutPath -ExpectedTarget $guiPath -ExpectedDescription 'ShadowPlayer'
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        $script:rollbackProof.Stage = 'restored-self-check'
        $currentStep = 'restored baseline executable self-check'
        $selfCheckExitCode = Get-InstallerReturnCode -Executable $guiPath -Arguments @('--self-check') -WorkingDirectory $runnerTemp
        if ($selfCheckExitCode -ne 0) { throw 'The restored baseline self-check failed.' }
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        # OpenAI-Codex_RejectModifiedBaseline: this runs only after a proven hosted rollback.
        $script:rollbackProof.Stage = 'modified-fixture'
        $currentStep = 'modified baseline refusal fixture'
        Assert-HostedCandidateTestEnvironment
        if ($Scenario -cne 'v110-rollback' -or $Kind -cne 'exe' -or $baselineVersion -cne '1.1.0' -or
            $env:GITHUB_JOB -cne 'installed-candidate' -or $env:CANDIDATE_SCENARIO -cne $Scenario -or
            $env:CANDIDATE_KIND -cne $Kind) { throw 'Modified-baseline proof requires the matching hosted rollback job.' }
        $expectedRoot = Get-CanonicalPath (Join-Path (Join-Path $env:LOCALAPPDATA 'Programs') 'ShadowPlayer')
        $expectedGui = Get-CanonicalPath (Join-Path $expectedRoot 'ShadowPlayer.exe')
        if (-not [StringComparer]::OrdinalIgnoreCase.Equals((Get-CanonicalPath $installRoot), $expectedRoot) -or
            -not [StringComparer]::OrdinalIgnoreCase.Equals((Get-CanonicalPath $guiPath), $expectedGui)) {
            throw 'The hosted baseline installation path is not the expected per-user path.'
        }
        [void](Get-VerifiedBaselineArtifactPath -Path $previousMsiCanonicalPath -FileName $baseline.MsiName `
            -ExpectedLength $baseline.MsiLength -ExpectedSha256 $baseline.MsiSha256 `
            -RunnerTemporaryDirectory $runnerTemp -CandidateDirectory $artifactRoot)
        if ((Get-VerifiedMsiPackageCode -Path $previousMsiCanonicalPath -ExpectedName $baseline.ProductName `
            -ExpectedVersion $baselineVersion -ExpectedProductCode $baseline.ProductCode `
            -ExpectedUpgradeCode $expectedUpgradeCode) -cne $previousPackageCode) {
            throw 'The hosted baseline MSI identity changed.'
        }
        $baselineProofArgs = @{
            Baseline = $baseline; Version = $baselineVersion; PackageCode = $previousPackageCode
            SourceDirectory = [IO.Path]::GetDirectoryName($previousMsiCanonicalPath)
            CachePath = $cachePath; CacheHash = $cacheHash; InstallRoot = $installRoot; PayloadMap = $oldPayload
        }
        Assert-HostedRollbackBaseline @baselineProofArgs
        $mainEntries = @($oldPayload | Where-Object { $_.Path -ceq 'ShadowPlayer.exe' })
        if ($mainEntries.Count -ne 1 -or $mainEntries[0].Marker -cnotmatch '^R_[0-9A-F]{32}$' -or
            [long]$mainEntries[0].Size -le 0 -or [long]$mainEntries[0].Size -gt 536870912) {
            throw 'The pinned MSI did not identify one bounded main executable and marker.'
        }
        $mainEntry = $mainEntries[0]
        function Assert-HostedMainMarker {
            $root = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::CurrentUser,
                [Microsoft.Win32.RegistryView]::Registry64)
            try {
                $key = $root.OpenSubKey('Software\KingsleyHK0323\ShadowPlayer\1.0.0\Components', $false)
                if ($null -eq $key) { throw 'The hosted baseline component registration is missing.' }
                try {
                    if ($key.GetValueKind([string]$mainEntry.Marker) -ne [Microsoft.Win32.RegistryValueKind]::String -or
                        [string]$key.GetValue([string]$mainEntry.Marker, $null,
                            [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames) -cne '1') {
                        throw 'The hosted baseline component registration changed.'
                    }
                }
                finally { $key.Dispose() }
            }
            finally { $root.Dispose() }
        }
        Assert-HostedMainMarker
        $originalProof = Get-HostedBaselineFileProof -Path $guiPath
        if ($originalProof.Length -ne [long]$mainEntry.Size -or $originalProof.Sha256 -cne [string]$mainEntry.Sha256) {
            throw 'The hosted baseline executable differs from the pinned MSI.'
        }
        $logsBefore = Get-HostedSetupLogInventory -LogRoot $logRoot
        if ((Get-Sha256Hex -Path $setupPath) -cne $SetupSha256.ToLowerInvariant()) {
            throw 'The hosted candidate Setup changed.'
        }
        # A new sibling directory keeps all moves on the installation volume without overwriting.
        $isolation = Get-CanonicalPath (Join-Path ([IO.Path]::GetDirectoryName($expectedRoot)) (
            'ShadowPlayer-Hosted-Identity-' + [Guid]::NewGuid().ToString('N')))
        Assert-NoReparseAncestors -Path $isolation
        if (Test-Path -LiteralPath $isolation) { throw 'The hosted isolation directory already exists.' }
        New-Item -ItemType Directory -Path $isolation -ErrorAction Stop | Out-Null
        Assert-NoReparseAncestors -Path $isolation
        $backup = Join-Path $isolation 'backup.bin'
        $original = Join-Path $isolation 'original.bin'
        $quarantine = Join-Path $isolation 'replacement.bin'
        $inputStream = [IO.File]::Open($guiPath, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try {
            if ([ShadowPlayerBeta.SyntheticFixtureOwner]::Identity($inputStream) -cne $originalProof.Identity) {
                throw 'The hosted baseline executable identity changed.'
            }
            $outputStream = [IO.File]::Open($backup, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            try { $inputStream.CopyTo($outputStream); $outputStream.Flush($true) }
            finally { $outputStream.Dispose() }
        }
        finally { $inputStream.Dispose() }
        $backupProof = Get-HostedBaselineFileProof -Path $backup
        $beforeMove = Get-HostedBaselineFileProof -Path $guiPath
        if ($backupProof.Length -ne $originalProof.Length -or $backupProof.Sha256 -cne $originalProof.Sha256 -or
            $beforeMove.Identity -cne $originalProof.Identity -or $beforeMove.Sha256 -cne $originalProof.Sha256) {
            throw 'The hosted executable backup or original changed.'
        }
        $originalMoved = $false
        $replacementIdentity = $null
        try {
            [IO.File]::Move($guiPath, $original)
            $originalMoved = $true
            $movedProof = Get-HostedBaselineFileProof -Path $original
            if ($movedProof.Identity -cne $originalProof.Identity -or $movedProof.Sha256 -cne $originalProof.Sha256) {
                throw 'The isolated original could not be verified.'
            }
            $replacement = [IO.File]::Open($guiPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::ReadWrite, [IO.FileShare]::None)
            try {
                $replacementIdentity = [ShadowPlayerBeta.SyntheticFixtureOwner]::Identity($replacement)
                $replacement.SetLength($originalProof.Length)
                $replacement.Flush($true)
            }
            finally { $replacement.Dispose() }
            $replacementProof = Get-HostedBaselineFileProof -Path $guiPath
            if ($replacementProof.Identity -cne $replacementIdentity -or $replacementProof.Length -ne $originalProof.Length -or
                $replacementProof.Sha256 -cne (Get-HostedZeroDigest -Length $originalProof.Length) -or
                $replacementProof.Sha256 -ceq $originalProof.Sha256) {
                throw 'The synthetic non-executable replacement was not verified.'
            }
            $script:rollbackProof.Stage = 'modified-setup'
            $script:rollbackProof.Attempt = 'modified'
            $script:rollbackProof.LeaseOpened = $false
            $script:rollbackProof.ChildStarted = $false
            $script:rollbackProof.SetupReturned = $false
            $script:rollbackProof.ExitCode = $null
            $currentStep = 'modified baseline Setup refusal'
            if ((Get-Sha256Hex -Path $setupPath) -cne $SetupSha256.ToLowerInvariant()) { throw 'The hosted candidate Setup changed.' }
            $refusalCode = Get-InstallerReturnCode -Executable $setupPath -Arguments @('--ci-silent','--backup-confirmed') -WorkingDirectory $runnerTemp -TrackRollback
            if ($refusalCode -ne 2) {
                if ((Get-ProductState -ProductCode $productCode) -ne -1) { $installedByThisTest = $true }
                throw 'The modified baseline was not refused with SetupFailure before MSI execution.'
            }
            $logsAfter = Get-HostedSetupLogInventory -LogRoot $logRoot
            if ($logsAfter.Count -ne $logsBefore.Count) { throw 'Setup created a log after rejecting the modified baseline.' }
            foreach ($name in $logsBefore.Keys) {
                if (-not $logsAfter.ContainsKey($name) -or $logsAfter[$name] -cne $logsBefore[$name]) {
                    throw 'The hosted Setup log inventory changed during rejection.'
                }
            }
            Assert-Registration -ProductCode $baseline.ProductCode -ExpectedName $baseline.ProductName -ExpectedVersion $baselineVersion
            Assert-GuardedProductAbsent -ProductCode $productCode
            Assert-HostedMainMarker
            Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        }
        finally {
            if ($originalMoved) {
                $script:rollbackProof.RestoreStarted = $true
                # Move only the exact zero-filled file created above. Never overwrite an unknown occupant.
                if (Test-Path -LiteralPath $guiPath) {
                    if ([string]::IsNullOrEmpty($replacementIdentity)) { throw 'Unknown executable occupant; the original remains isolated.' }
                    $observed = Get-HostedBaselineFileProof -Path $guiPath
                    if ($observed.Identity -cne $replacementIdentity -or $observed.Length -gt $originalProof.Length -or
                        $observed.Sha256 -cne (Get-HostedZeroDigest -Length $observed.Length)) {
                        throw 'Unknown executable occupant; the original remains isolated.'
                    }
                    [IO.File]::Move($guiPath, $quarantine)
                    $quarantined = Get-HostedBaselineFileProof -Path $quarantine
                    if ($quarantined.Identity -cne $observed.Identity -or $quarantined.Sha256 -cne $observed.Sha256) {
                        throw 'The isolated synthetic replacement changed.'
                    }
                }
                $restore = Get-HostedBaselineFileProof -Path $original
                if ($restore.Identity -cne $originalProof.Identity -or $restore.Length -ne $originalProof.Length -or
                    $restore.Sha256 -cne $originalProof.Sha256) { throw 'The isolated original changed; restoration stopped.' }
                [IO.File]::Move($original, $guiPath)
                $restored = Get-HostedBaselineFileProof -Path $guiPath
                if ($restored.Identity -cne $originalProof.Identity -or $restored.Length -ne $originalProof.Length -or
                    $restored.Sha256 -cne $originalProof.Sha256) { throw 'The restored original failed its byte proof.' }
                $script:rollbackProof.RestoreCompleted = $true
            }
        }
        $script:rollbackProof.Stage = 'modified-restored-proof'
        $currentStep = 'modified baseline restored state check'
        $backupAfter = Get-HostedBaselineFileProof -Path $backup
        if ($backupAfter.Identity -cne $backupProof.Identity -or $backupAfter.Sha256 -cne $originalProof.Sha256) {
            throw 'The hosted executable backup changed.'
        }
        Assert-HostedRollbackBaseline @baselineProofArgs
        Assert-HostedMainMarker
        Assert-GuardedProductAbsent -ProductCode $productCode
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        if ((Get-Sha256Hex -Path $setupPath) -cne $SetupSha256.ToLowerInvariant()) { throw 'The hosted candidate Setup changed.' }
    }
    else {
    # OpenAI-Codex_SourceCode03: verify the source remains absent immediately before the real upgrade.
    if ($isMissingSourceScenario) {
        $currentStep = 'missing baseline source pre-upgrade check'
        Assert-NoReparseAncestors -Path $missingSourceCopy.Path
        if (Test-Path -LiteralPath $missingSourceCopy.Path) { throw 'The isolated baseline source reappeared.' }
        Assert-InstallerSourcePackage -SourceDirectory $missingSourceArchive -FileName $baseline.MsiName `
            -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
        $legacyCachePresent = Test-PreviousProductManagedCachePresent -ProductCode $baseline.ProductCode
    }
    if ($null -ne $preparedLegacyProfile) { Assert-PreparedLegacyProfile -Prepared $preparedLegacyProfile }
    # OpenAI-Codex_SC02: Check only the full hosted EXE upgrade transaction.
    $verifyPinnedUpgradeSelection = $env:GITHUB_JOB -ceq 'installed-candidate' -and
        $Kind -ceq 'exe' -and $Scenario -ceq 'v110-upgrade'
    $upgradeLogRoot = $null
    $upgradePriorNames = @()
    if ($verifyPinnedUpgradeSelection) {
        Assert-HostedCandidateTestEnvironment
        if ($env:CANDIDATE_SCENARIO -cne $Scenario -or $env:CANDIDATE_KIND -cne $Kind -or
            $env:UPGRADE_BASELINE_MODE -cnotin @('published','archive') -or $useDownloadedSetup -or
            $baseline.ProductCode -cne '{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}' -or
            $baselineVersion -cne '1.1.0') { throw 'hosted-upgrade-fixture' }
        $currentStep = 'hosted native product absence'
        Assert-HostedPrevious100Absent
        $currentStep = 'hosted native upgrade selection'
        $upgradeLogRoot = Join-Path (Join-Path (Join-Path $env:LOCALAPPDATA 'KingsleyHK0323') 'ShadowPlayer') 'InstallerLogs'
        $upgradePriorNames = @(Get-HostedUpgradeLogNames -LogRoot $upgradeLogRoot)
    }
    $currentStep = 'artifact install'
    $installWatch = $null
    $installMs = 'unavailable'
    if ($Kind -eq 'exe') {
        $expectedSetupSource = switch ($Scenario) {
            'fresh' { 'FRESH' }
            'upgrade' { 'LEGACY100' }
            'setup-upgrade' { 'LEGACY100' }
            'snapshot-upgrade' { 'LEGACY101' }
            'snapshot-setup-upgrade' { 'LEGACY101' }
            'missing-source-upgrade' { 'LEGACY100' }
            'snapshot-missing-source-upgrade' { 'LEGACY101' }
            'v110-upgrade' { 'LEGACY110' }
            'v110-missing-source-upgrade' { 'LEGACY110' }
            'v110-setup-upgrade' { 'LEGACY110' }
        }
        $setupSourceEvidenceVerified = $false
        $startInfo = [Diagnostics.ProcessStartInfo]::new()
        $startInfo.FileName = $setupPath
        $startInfo.WorkingDirectory = $runnerTemp
        $startInfo.UseShellExecute = $false
        $startInfo.CreateNoWindow = $true
        $startInfo.RedirectStandardOutput = $true
        $startInfo.RedirectStandardError = $true
        Set-MinimalWindowsChildEnvironment -StartInfo $startInfo -TemporaryDirectory $runnerTemp
        $startInfo.ArgumentList.Add('--ci-silent')
        # OpenAI-Codex_SourceCode01: Only the hosted upgrade test explicitly acknowledges its synthetic backup.
        if ($isUpgradeScenario) { $startInfo.ArgumentList.Add('--backup-confirmed') }
        $process = [Diagnostics.Process]::new()
        $process.StartInfo = $startInfo
        $setupLeases = $null
        try {
            if ($useDownloadedSetup) {
                $currentStep = 'candidate Setup download preparation'
                $handoffInputs = @{
                    RunnerDirectory = $runnerTemp; ArtifactRoot = $artifactRoot
                    MsiDigest = $MsiSha256.ToLowerInvariant(); SetupDigest = $SetupSha256.ToLowerInvariant()
                }
                $handoff = Get-HostedSetupHandoff @handoffInputs
                $artifactSetupLength = [long](Get-Item -LiteralPath $setupPath -Force).Length
                $receipt = Invoke-HostedSetupHandoff -Handoff $handoff -Mode prepare

                $currentStep = 'candidate Setup download lease'
                Add-Type -TypeDefinition $setupDownloadLeaseSource -Language CSharp -ErrorAction Stop
                $setupLeases = [Collections.Generic.List[IDisposable]]::new()
                $downloadInputs = @{
                    Handoff = $handoff; Receipt = $receipt; SetupName = $setupName; SetupLength = $artifactSetupLength
                    SetupDigest = $handoffInputs.SetupDigest; Leases = $setupLeases
                }
                $startInfo.FileName = Open-HostedSetupDownload @downloadInputs

                $currentStep = 'candidate Setup download identity check'
                if ((Invoke-HostedSetupHandoff -Handoff $handoff -Mode check -Receipt $receipt) -cne 'CANDIDATE_SETUP_IDENTITY_OK') {
                    throw 'The leased Setup download did not pass the identity check.'
                }
                $currentStep = 'artifact install'
            }
            if ($Scenario -ceq 'fresh') {
                try { $installWatch = [Diagnostics.Stopwatch]::StartNew() } catch { }
            }
            if (-not $process.Start()) { throw 'Setup EXE process did not start' }
            $evidenceBuffer = [byte[]]::new(64)
            $evidenceRead = $null
            try {
                $evidenceStream = $process.StandardOutput.BaseStream
                $evidenceRead = $evidenceStream.ReadAsync($evidenceBuffer, 0, $evidenceBuffer.Length)
            }
            catch { }
            [void]$process.StandardError.BaseStream.CopyToAsync([IO.Stream]::Null)
            if (-not $process.WaitForExit(180000)) {
                try { $process.Kill($true) } catch { }

                throw 'Setup EXE timed out after 180 seconds'
            }

            if ($null -ne $installWatch) {
                try {
                    $installWatch.Stop()
                    $installMs = $installWatch.ElapsedMilliseconds.ToString([Globalization.CultureInfo]::InvariantCulture)
                } catch { }
            }
            $installReturnCode = [int]$process.ExitCode
            if ($installReturnCode -in @(0,3010) -and $null -ne $evidenceRead) {
                $setupSourceEvidenceVerified = Test-HostedSetupSourceEvidence -OutputStream $evidenceStream `
                    -Buffer $evidenceBuffer -PendingRead $evidenceRead -ExpectedSource $expectedSetupSource
            }
        }
        finally {
            try { $process.Dispose() }
            finally {
                if ($null -ne $setupLeases) {
                    for ($leaseIndex = $setupLeases.Count - 1; $leaseIndex -ge 0; $leaseIndex--) {
                        $setupLeases[$leaseIndex].Dispose()
                    }
                }
            }
        }
    }
    else {
        if ($Scenario -ceq 'fresh') {
            try { $installWatch = [Diagnostics.Stopwatch]::StartNew() } catch { }
        }
        $candidateMsiArguments = @('/i',$msiPath,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$logPath)
        if ($isUpgradeScenario) { $candidateMsiArguments += 'SPBACKUPACK=1' }
        $installReturnCode = Get-InstallerReturnCode -Executable $msiexecPath -Arguments $candidateMsiArguments -WorkingDirectory $runnerTemp
        if ($null -ne $installWatch) {
            try {
                $installWatch.Stop()
                $installMs = $installWatch.ElapsedMilliseconds.ToString([Globalization.CultureInfo]::InvariantCulture)
            } catch { }
        }
    }
    $stateAfterInstall = Get-ProductState -ProductCode $productCode
    if ($stateAfterInstall -ne -1) { $installedByThisTest = $true }
    if ($installReturnCode -notin @(0,3010)) { throw "installer returned code $installReturnCode" }
    if ($Kind -eq 'exe') {
        $currentStep = 'Setup EXE pre-launch installer source evidence check'
        if (-not $setupSourceEvidenceVerified) {
            throw 'Setup EXE source evidence did not match the hosted install scenario.'
        }
    }
    if ($verifyPinnedUpgradeSelection) {
        $currentStep = 'hosted native upgrade selection'
        Assert-HostedUpgradeLog -LogRoot $upgradeLogRoot -PriorNames $upgradePriorNames
    }
    $currentStep = 'synthetic learning snapshot after candidate install'
    Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles

    $currentStep = 'per-user registration check'
    Assert-Registration -ProductCode $productCode -ExpectedName 'ShadowPlayer' -ExpectedVersion $expectedVersion
    foreach ($publishedBaseline in $publishedBaselines.Values) {
        Assert-GuardedProductAbsent -ProductCode $publishedBaseline.ProductCode
    }
    if (Test-Path -LiteralPath $legacy100ShortcutPath) {
        throw 'The published v1.0.0 Start Menu shortcut remains after the candidate install.'
    }
    if ($Kind -eq 'exe') {
        $currentStep = 'Setup EXE persisted current MSI source check'
        $currentSourceDirectory = Get-PersistedInstallerSourceDirectory -Sha256 $MsiSha256
        Assert-ProductInstallerSource -ProductCode $productCode -ExpectedSourceDirectory $currentSourceDirectory -FileName $msiName -ExpectedSha256 $MsiSha256
        if ($isUpgradeScenario) {
            $currentStep = 'Setup EXE persisted legacy MSI source check'
            $legacySourceDirectory = Get-PersistedInstallerSourceDirectory -Sha256 $baseline.MsiSha256
            Assert-InstallerSourcePackage -SourceDirectory $legacySourceDirectory -FileName $baseline.MsiName `
                -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
        }

        $currentStep = 'Setup EXE installed-source recache check'
        $repairWorkingDirectory = Join-Path $runnerTemp ('ShadowPlayer-SourceRepair-' + [Guid]::NewGuid().ToString('N'))
        if (Test-Path -LiteralPath $repairWorkingDirectory) {
            throw 'The installed-source repair working directory was not fresh.'
        }
        [void][IO.Directory]::CreateDirectory($repairWorkingDirectory)
        Assert-NoReparseAncestors -Path $repairWorkingDirectory
        if (@(Get-ChildItem -LiteralPath $repairWorkingDirectory -Force -ErrorAction Stop).Count -ne 0) {
            throw 'The installed-source repair working directory was not empty.'
        }
        $repairLogPath = Join-Path $runnerTemp ('ShadowPlayer-SourceRepair-' + [Guid]::NewGuid().ToString('N') + '.msi.log')
        if (Test-Path -LiteralPath $repairLogPath) { throw 'The private source-repair log path was not fresh.' }
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        $repairReturnCode = Get-InstallerReturnCode -Executable $msiexecPath -Arguments @('/fv',$productCode,'/qn','/norestart','/L*v',$repairLogPath) -WorkingDirectory $repairWorkingDirectory
        if ($repairReturnCode -notin @(0,3010)) {
            throw 'Windows Installer could not recache the installed product from its registered source.'
        }
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        Assert-ProductInstallerSource -ProductCode $productCode -ExpectedSourceDirectory $currentSourceDirectory -FileName $msiName -ExpectedSha256 $MsiSha256
        if ($isUpgradeScenario) {
            Assert-InstallerSourcePackage -SourceDirectory $legacySourceDirectory -FileName $baseline.MsiName `
                -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
        }
    }
    else {
        $currentStep = 'installed MSI source check'
        Assert-ProductInstallerSource -ProductCode $productCode -ExpectedSourceDirectory $artifactRoot -FileName $msiName -ExpectedSha256 $MsiSha256
    }

    $currentStep = 'unexpected persisted legacy MSI source check'
    if ($isMissingSourceScenario -and $Kind -ceq 'msi') {
        # The registered isolated source must remain missing even after preflight recovery.
        Assert-NoReparseAncestors -Path $missingSourceCopy.Path
        if (Test-Path -LiteralPath $missingSourceCopy.Path) { throw 'The isolated baseline source reappeared.' }
        Assert-InstallerSourcePackage -SourceDirectory $missingSourceArchive -FileName $baseline.MsiName `
            -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
    }
    foreach ($publishedBaseline in $publishedBaselines.Values) {
        if ($isMissingSourceScenario -and $Kind -ceq 'msi' -and $publishedBaseline.ProductCode -ceq $baseline.ProductCode) {
            # Only the selected baseline may be recovered into the fixed source cache.
            $recoveredSource = Get-PersistedInstallerSourceDirectory -Sha256 $baseline.MsiSha256
            Assert-InstallerSourcePackage -SourceDirectory $recoveredSource -FileName $baseline.MsiName `
                -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
            continue
        }
        if ($isUpgradeScenario -and $publishedBaseline.ProductCode -ceq $baseline.ProductCode -and
            ($Kind -eq 'exe' -or ($is110Scenario -and $isSetupUpgradeScenario))) {
            if ($is110Scenario -and $isSetupUpgradeScenario) {
                $registeredLegacySource = Get-PersistedInstallerSourceDirectory -Sha256 $baseline.MsiSha256
                Assert-InstallerSourcePackage -SourceDirectory $registeredLegacySource -FileName $baseline.MsiName -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
            }
            continue
        }
        Assert-LegacyInstallerSourceAbsent -Baseline $publishedBaseline
    }
    if ($is110Scenario) {
        $currentStep = 'candidate managed cache check'
        [void](Test-PreviousProductManagedCachePresent -ProductCode $productCode)
    }
    if ($null -ne $preparedLegacyProfile) { Assert-PreparedLegacyProfile -Prepared $preparedLegacyProfile }
    $currentStep = 'installed directory and dependency check'
    if (-not (Test-Path -LiteralPath $guiPath -PathType Leaf) -or -not (Test-Path -LiteralPath $enginePath -PathType Leaf) -or
        -not (Test-Path -LiteralPath $practicePath -PathType Leaf) -or
        -not (Test-Path -LiteralPath (Join-Path $installRoot '_internal') -PathType Container) -or
        -not (Test-Path -LiteralPath (Join-Path $installRoot 'ThirdPartyNotices') -PathType Container) -or
        -not (Test-Path -LiteralPath (Join-Path $installRoot 'LICENSE') -PathType Leaf)) {
        throw 'one or more required per-user installation entries are missing'
    }
    Assert-NoReparseAncestors -Path $installRoot
    Assert-PeIdentity -Path $guiPath -ExpectedProductName 'ShadowPlayer' -ExpectedFileDescription 'ShadowPlayer' `
        -ExpectedFileVersion $expectedPeVersion -ExpectedProductVersion $expectedPeVersion
    Assert-PeIdentity -Path $enginePath -ExpectedProductName 'ShadowPlayer' -ExpectedFileDescription 'ShadowPlayer Engine' `
        -ExpectedFileVersion $expectedPeVersion -ExpectedProductVersion $expectedPeVersion
    Assert-PeIdentity -Path $practicePath -ExpectedProductName 'ShadowPlayer' -ExpectedFileDescription 'ShadowPlayer Practice' `
        -ExpectedFileVersion $expectedPeVersion -ExpectedProductVersion $expectedPeVersion
    $currentStep = 'MSI payload extraction'
    $payloadMap = @(Get-InstalledPayloadMapFromMsi -MsiPath $msiPath -TemporaryRoot $runnerTemp)
    Assert-InstalledPayloadMatchesMsi -InstallRoot $installRoot -PayloadMap $payloadMap
    # OpenAI-Codex_VideoPackWindows: verify installed tool identities without executing them.
    Assert-VideoToolsPayloadRecords -Entries $payloadMap -BuildInfoPath (Join-Path $installRoot 'VideoTools\build-info.json')
    # OpenAI-Codex_SC02: Re-enter only the full fresh Setup before any application is launched.
    if ($env:GITHUB_JOB -ceq 'installed-candidate' -and $Scenario -ceq 'fresh' -and $Kind -ceq 'exe') {
        $currentStep = 'same-version Setup re-entry'
        $reentryProfile = New-InstalledGuiProfile -WorkingDirectory $runnerTemp
        $reentrySourceDirectory = Get-PersistedInstallerSourceDirectory -Sha256 $MsiSha256
        foreach ($reentryPhase in @('before-check','before','after')) {
            Assert-Registration -ProductCode $productCode -ExpectedName 'ShadowPlayer' -ExpectedVersion $expectedVersion
            foreach ($publishedBaseline in $publishedBaselines.Values) {
                Assert-GuardedProductAbsent -ProductCode $publishedBaseline.ProductCode
            }
            $reentryInstaller = New-WindowsInstallerCom
            try {
                if ([string]$reentryInstaller.ProductInfo($productCode, 'PackageCode') -cne $packageCode) {
                    throw 'The installed package identity changed during Setup re-entry.'
                }
            }
            finally { [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($reentryInstaller) }
            Assert-NoReparseAncestors -Path $setupPath
            Assert-NoReparseAncestors -Path $msiPath
            if ((Get-Sha256Hex -Path $setupPath) -cne $SetupSha256.ToLowerInvariant() -or
                (Get-Sha256Hex -Path $msiPath) -cne $MsiSha256.ToLowerInvariant()) {
                throw 'The original installer artifacts changed during Setup re-entry.'
            }
            Assert-ProductInstallerSource -ProductCode $productCode -ExpectedSourceDirectory $reentrySourceDirectory -FileName $msiName -ExpectedSha256 $MsiSha256
            Assert-InstalledPayloadMatchesMsi -InstallRoot $installRoot -PayloadMap $payloadMap
            Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
            Assert-InstalledDefaultProfileDirectories -IsolatedProfile $reentryProfile
            Assert-NoFirstRunSettings -IsolatedProfile $reentryProfile
            if (Test-Path -LiteralPath $reentryProfile.AppState) {
                throw 'Setup re-entry created synthetic default application data.'
            }
            if ($reentryPhase -ceq 'before-check') {
                Assert-SetupCheckOnly -SetupPath $setupPath -ExpectedSha256 $SetupSha256 -ExpectedState current -WorkingDirectory $runnerTemp
            }
            if ($reentryPhase -ceq 'before') {
                # The same Setup invokes MSI maintenance with /i; verify its effects after it exits.
                $reentryCode = Get-InstallerReturnCode -Executable $setupPath -Arguments @('--ci-silent') -WorkingDirectory $runnerTemp
                if ($reentryCode -notin @(0,3010)) { throw 'Same-version Setup re-entry failed.' }
            }
        }
    }
    # OpenAI-Codex_SourceCode03: use only the successfully verified MSI file map.
    $artifactBytes = 'unavailable'
    $payloadFiles = 'unavailable'
    $payloadBytes = 'unavailable'
    if ($Scenario -ceq 'fresh') {
        try {
            $sampleName = if ($Kind -eq 'exe') { $setupName } else { $msiName }
            $sampleArtifacts = @($artifactItems | Where-Object { $_.Name -ceq $sampleName })
            if ($sampleArtifacts.Count -eq 1) {
                $artifactBytes = ([long]$sampleArtifacts[0].Length).ToString([Globalization.CultureInfo]::InvariantCulture)
            }
        } catch { }
        try {
            if ($payloadMap.Count -gt 0) {
                $payloadFiles = ([long]$payloadMap.Count).ToString([Globalization.CultureInfo]::InvariantCulture)
                $totalBytes = [long]0
                foreach ($payloadEntry in $payloadMap) { $totalBytes += [long]$payloadEntry.Size }
                $payloadBytes = ([long]$totalBytes).ToString([Globalization.CultureInfo]::InvariantCulture)
            }
        } catch { }
    $currentStep = 'Start Menu shortcut check'
    Assert-Shortcut -ShortcutPath $shortcutPath -ExpectedTarget $guiPath -ExpectedDescription 'ShadowPlayer'

    foreach ($application in @(@('Desktop',$guiPath),@('Engine',$enginePath),@('Practice',$practicePath))) {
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

    $currentStep = 'synthetic learning snapshot after executable self-checks'
    Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles

    $currentStep = 'installed Practice child bounded dry single-step check'
    [void](Test-InstalledPracticeChild -ExecutablePath $practicePath -WorkingDirectory $installRoot -TemporaryDirectory $runnerTemp)

    if ($Scenario -ceq 'fresh' -and $env:GITHUB_JOB -ceq 'installed-fresh') {
        $currentStep = 'installed native desktop verifier'
        Test-InstalledNativeDesktop -ExecutablePath $guiPath
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        $currentStep = 'installed native journey verifier'
        Test-InstalledNativeJourney -ExecutablePath $guiPath
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
    }

    $currentStep = 'GUI first-run terms and privacy notice check'
    $uiExitCode = Test-InstalledFirstRunNotice -ExecutablePath $guiPath -WorkingDirectory $runnerTemp
    $currentStep = 'synthetic learning snapshot after first-run UI check'
    Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles

    # OpenAI-Codex_InstallerCheckAV: Verify a separate read-only synthetic profile before the UI.
        if ($Scenario -ceq 'fresh') {
            $script:profileCheckStage = 'binding'
            $script:profileCheckId = 0
            $script:profileCheckCleanupFailed = $false
            $currentStep = 'installed isolated read-only profile precheck'
            $precheckEngine = @($payloadMap | Where-Object { $_.Path -ceq 'ShadowPlayerEngine.exe' })
            if ($precheckEngine.Count -ne 1) { throw 'The verified MSI did not identify exactly one engine.' }
            $precheckHash = $precheckEngine[0].Sha256
            if ($precheckHash -isnot [string] -or $precheckHash -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Invalid verified engine hash.' }
            Test-InstalledUnknownProfileRefusal -EnginePath $enginePath -WorkingDirectory $runnerTemp -ExpectedSha256 ($precheckHash) -KnownReceipt
        }

        $currentStep = 'installed returning-visitor main window check'
        $installedGuiPayload = @($payloadMap | Where-Object { $_.Path -ceq 'ShadowPlayer.exe' })
        if ($installedGuiPayload.Count -ne 1) { throw 'The verified MSI did not identify exactly one main executable.' }
        $installedGuiHash = $installedGuiPayload[0].Sha256
        if ($installedGuiHash -isnot [string] -or $installedGuiHash -cnotmatch '\A[0-9a-f]{64}\z') { throw 'Invalid verified GUI hash.' }
        Test-InstalledReturningHome -ExecutablePath $guiPath -WorkingDirectory $runnerTemp -ExpectedSha256 ($installedGuiHash)
        $currentStep = 'synthetic learning snapshot after returning-visitor UI check'
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
    }
    # OpenAI-Codex_UpgradeWindowsAQ: run for both fresh and successful upgrades.
    if ($Scenario -ceq 'fresh' -or $Scenario -cin @('v110-upgrade','v110-setup-upgrade')) {
        # Upgrade cases run only after the verified baseline and candidate installation.
        if ($Scenario -cne 'fresh') {
            Assert-HostedCandidateTestEnvironment
            if ($env:GITHUB_JOB -cne 'installed-candidate' -or $env:CANDIDATE_SCENARIO -cne $Scenario -or
                $env:CANDIDATE_KIND -cne $Kind -or -not $installedByThisTest -or
                (Get-ProductState -ProductCode $productCode) -ne 5 -or
                (Get-ProductState -ProductCode $baseline.ProductCode) -ne -1) {
                throw 'The profile check requires the verified successful hosted upgrade.'
            }
        }
        $script:profileCheckStage = 'binding'
        $script:profileCheckId = 0
        $script:profileCheckCleanupFailed = $false
        $currentStep = 'installed isolated profile refusal check'
        $installedEnginePayload = @($payloadMap | Where-Object { $_.Path -ceq 'ShadowPlayerEngine.exe' })
        if ($installedEnginePayload.Count -ne 1) { throw 'The verified MSI did not identify exactly one engine.' }
        $profileArgs = @{ EnginePath = $enginePath; WorkingDirectory = $runnerTemp
                          ExpectedSha256 = $installedEnginePayload[0].Sha256 }
        $script:profileCheckStage = 'binding'
        $script:profileCheckId = 0
        $script:profileCheckCleanupFailed = $false
        Test-InstalledUnknownProfileRefusal @profileArgs
        $script:profileCheckStage = 'binding'
        $script:profileCheckId = 0
        $script:profileCheckCleanupFailed = $false
        Test-InstalledUnknownProfileRefusal @profileArgs -KnownReceipt
        if ($Scenario -cne 'fresh') {
            $script:profileCheckStage = 'binding'
            $script:profileCheckId = 0
            $script:profileCheckCleanupFailed = $false
            Test-InstalledUnknownProfileRefusal @profileArgs -WithoutReceipt -PreparedLegacy $preparedLegacyProfile
            Assert-PreparedLegacyProfile -Prepared $preparedLegacyProfile
            $script:profileCheckStage = 'binding'
            $script:profileCheckId = 0
            $script:profileCheckCleanupFailed = $false
            Test-InstalledUnknownProfileRefusal @profileArgs -UnknownSchema
        }
        Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
        $profileCheckCompleted = $true
    }
    }
}
catch {
    $failureStage = $currentStep
    $failureScriptLine = Get-PositiveInvocationScriptLine -ErrorRecord $_
    $failure = "Candidate $Kind validation failed at $failureStage."
    if ($null -ne $failureScriptLine) { $failure += " InvocationInfo.ScriptLineNumber=$failureScriptLine." }
    # OpenAI-Codex_SC02: Report only fixed diagnostics and native numeric results.
    if ($failureStage -ceq 'hosted native product absence' -and
        $_.Exception.Message -cmatch '^hosted-upgrade-product scope=(machine|current|all) win32=([0-9]{1,10})$') {
        $failure += ' Native product scope=' + $Matches[1] + ' win32=' + $Matches[2] + '.'
    }
    if ($failureStage -ceq 'hosted native upgrade selection' -and
        $_.Exception.Message -cin @('hosted-upgrade-log-inventory','hosted-upgrade-log-count',
            'hosted-upgrade-log-name','hosted-upgrade-log-size','hosted-upgrade-log-identity',
            'hosted-upgrade-log-sequence','hosted-upgrade-log-selection')) {
        $failure += ' Native selection=' + $_.Exception.Message + '.'
    }
    # OpenAI-Codex_WindowsProfileAW: Emit only fixed stages and bounded request IDs.
    if ($failureStage -cin @('installed isolated read-only profile precheck','installed isolated profile refusal check') -and
        $script:profileCheckStage -cin @('binding','hash','fixture','launch-info','start','write','read',
            'fixture-recheck','parse','envelope','ping','check-keys','check-state','check-refused','check-error','refusal','control',
            'stdin-close','exit','eof','cleanup') -and
        $script:profileCheckId -is [int] -and $script:profileCheckId -ge 0 -and $script:profileCheckId -le 8) {
        $failure += " Profile stage=$script:profileCheckStage id=$script:profileCheckId."
        if ($script:profileCheckCleanupFailed -eq $true) { $failure += ' Profile cleanup=failed.' }
    }
    if ($failureStage -ceq 'installed returning-visitor main window check' -and
        $script:homeCheckReason -cin @('prepare','process-exited','no-window','multiple-matching',
            'multiple-windows','other-title','visibility-changed','owned-window','window-class','minimized','no-size','not-responsive','capture-error',
            'capture-identity','capture-size','capture-dc','capture-bitmap','capture-select','capture-print',
            'capture-pixels','capture-changed','repeat-pending','repeat-window-changed')) {
        $failure += " Home check reason=$script:homeCheckReason."
        if ($script:homeCheckReason -cin @('multiple-windows','multiple-matching') -and
            $script:homeWindowFlags -is [int] -and $script:homeWindowFlags -ge 0 -and $script:homeWindowFlags -le 2047) {
            $failure += ' Window flags=' + $script:homeWindowFlags.ToString('X3', [Globalization.CultureInfo]::InvariantCulture) + '.'
            # OpenAI-Codex_ReturningHomeAZ: count 9 means nine or more; main is metadata-only.
            # Extra flags: owner, main owner, empty title, no area, visible, minimized.
            if ($script:homeWindowCount -is [int] -and $script:homeWindowCount -ge 0 -and $script:homeWindowCount -le 9 -and
                $script:homeMainPresent -is [bool] -and
                $script:homeExtraClasses -is [int] -and $script:homeExtraClasses -ge 0 -and $script:homeExtraClasses -le 1023 -and
                $script:homeExtraFlags -is [int] -and $script:homeExtraFlags -ge 0 -and $script:homeExtraFlags -le 63) {
                $mainBit = if ($script:homeMainPresent) { 1 } else { 0 }
                $invariant = [Globalization.CultureInfo]::InvariantCulture
                $failure += ' Window count=' + $script:homeWindowCount.ToString($invariant) + ' main=' + $mainBit.ToString($invariant) +
                    ' extra-classes=' + $script:homeExtraClasses.ToString('X3', $invariant) + ' extra-flags=' + $script:homeExtraFlags.ToString('X2', $invariant) + '.'
                if ($script:homeWinitChecks -is [int] -and $script:homeWinitChecks -ge 1 -and $script:homeWinitChecks -le 127) {
                    $winitCode = switch ($script:homeWinitChecks) {
                        1 { 'metadata' }
                        2 { 'style-read' }
                        4 { 'style' }
                        8 { 'extended-read' }
                        16 { 'extended' }
                        32 { 'recheck' }
                        64 { 'thread' }
                        default { 'multiple' }
                    }
                    $failure += " Winit check=$winitCode."
                }
                if ($script:homeWinitStyleCount -eq 1 -and $script:homeWinitStyle -is [int] -and
                    $script:homeWinitStyle -ge 0 -and $script:homeWinitStyle -le 7) {
                    $required = if ($script:homeWinitStyle -band 1) { 'present' } else { 'missing' }
                    $clip = if ($script:homeWinitStyle -band 2) { 'present' } else { 'absent' }
                    $other = if ($script:homeWinitStyle -band 4) { 'present' } else { 'absent' }
                    $failure += " Winit style required=$required clip-siblings=$clip other=$other."
                }
            }
        }
    }
    # OpenAI-Codex_ReturningHomeAZ: report only fixed rollback stages and typed state.
    if ($isRollbackScenario -and $script:rollbackProof.Stage -cin @('preflight','baseline-install','baseline-proof',
        'lease-open','setup-attempt','rollback-evidence','restored-proof','restored-self-check','modified-fixture',
        'modified-setup','modified-restored-proof') -and $script:rollbackProof.Attempt -cin @('rollback','modified')) {
        $proof = $script:rollbackProof
        $failure += " Rollback stage=$($proof.Stage) attempt=$($proof.Attempt)"
        foreach ($key in @('LeaseOpened','ChildStarted','SetupReturned','RollbackVerified','RestoreStarted','RestoreCompleted')) {
            $value = if ($proof[$key] -eq $true) { 1 } else { 0 }
            $failure += " $key=$value"
        }
        if ($proof.ExitCode -is [int]) {
            $failure += ' exit=' + $proof.ExitCode.ToString([Globalization.CultureInfo]::InvariantCulture)
        }
        $failure += '.'
    }
    if ($failureStage -ceq 'unconfirmed upgrade refusal' -and $null -ne $consentRefusalDiagnostic) {
        $invariant = [Globalization.CultureInfo]::InvariantCulture
        $consentExit = $consentRefusalDiagnostic.Code.ToString($invariant)
        $failure += " Consent refusal kind=$($consentRefusalDiagnostic.Kind) exit=$consentExit."
        if ($null -ne $consentRefusalDiagnostic.Check) {
            $phase = $consentRefusalDiagnostic.Check.Phase.ToString($invariant)
            $rc = $consentRefusalDiagnostic.Check.Rc.ToString($invariant)
            $failure += " Setup check phase=$phase rc=$rc."
        }
    }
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
    if ($installedByThisTest -or $previousInstalledByThisTest) {
        try {
            if ((Get-ProductState -ProductCode $productCode) -ne -1) {
                if (-not $installedByThisTest) { throw 'The candidate product appeared without this test installing it; refusing to remove it.' }
                $currentStep = 'candidate uninstall'
                $uninstallCode = Get-InstallerReturnCode -Executable $msiexecPath -Arguments @('/x',$productCode,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$logPath) -WorkingDirectory $runnerTemp
                if ($uninstallCode -notin @(0,3010)) { throw "candidate uninstaller returned code $uninstallCode" }
            }
            if ($isUpgradeScenario -and (Get-ProductState -ProductCode $baseline.ProductCode) -ne -1) {
                if (-not $previousInstalledByThisTest) { throw 'The published baseline appeared without this test installing it; refusing to remove it.' }
                $currentStep = "published v$baselineVersion baseline uninstall"
                $uninstallCode = Get-InstallerReturnCode -Executable $msiexecPath `
                    -Arguments @('/x',$baseline.ProductCode,'/qn','/norestart','REBOOT=ReallySuppress','/L*v',$previousLogPath) `
                    -WorkingDirectory $runnerTemp
                if ($uninstallCode -notin @(0,3010)) { throw "Published v$baselineVersion uninstaller returned code $uninstallCode" }
            }
            $currentStep = 'per-user registration absence after uninstall'
            foreach ($guardedCode in $guardedProductCodes) {
                Assert-GuardedProductAbsent -ProductCode $guardedCode
            }
            if (Test-Path -LiteralPath $guiPath -PathType Leaf) { throw 'GUI executable remains after uninstall' }
            if (Test-Path -LiteralPath $practicePath -PathType Leaf) { throw 'Practice executable remains after uninstall' }
            if (Test-Path -LiteralPath $shortcutPath -PathType Leaf) { throw 'Start Menu shortcut remains after uninstall' }
            if (Test-Path -LiteralPath $legacy100ShortcutPath) { throw 'Published v1.0.0 Start Menu shortcut remains after uninstall' }
            if (Test-Path -LiteralPath $installRoot -PathType Container) { throw 'application directory remains after uninstall' }
            $currentStep = 'synthetic learning snapshot after uninstall'
            Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
            if ($isMissingSourceScenario) {
                $currentStep = 'pinned baseline input and archived copy preservation'
                $verifiedInput = Get-VerifiedBaselineArtifactPath -Path $previousMsiCanonicalPath -FileName $baseline.MsiName `
                    -ExpectedLength $baseline.MsiLength -ExpectedSha256 $baseline.MsiSha256 `
                    -RunnerTemporaryDirectory $runnerTemp -CandidateDirectory $artifactRoot
                if (-not [StringComparer]::OrdinalIgnoreCase.Equals($verifiedInput,$previousMsiCanonicalPath) -or
                    [string]::IsNullOrWhiteSpace($missingSourceArchive)) { throw 'The pinned baseline input or archive changed.' }
                Assert-InstallerSourcePackage -SourceDirectory $missingSourceArchive -FileName $baseline.MsiName `
                    -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
                if ($Kind -ceq 'msi') {
                    Assert-NoReparseAncestors -Path $missingSourceCopy.Path
                    if (Test-Path -LiteralPath $missingSourceCopy.Path) { throw 'The isolated baseline source reappeared.' }
                    $recoveredSource = Get-PersistedInstallerSourceDirectory -Sha256 $baseline.MsiSha256
                    Assert-InstallerSourcePackage -SourceDirectory $recoveredSource -FileName $baseline.MsiName `
                        -ExpectedSha256 $baseline.MsiSha256 -ExpectedLength $baseline.MsiLength
                    foreach ($otherBaseline in $publishedBaselines.Values) {
                        if ($otherBaseline.ProductCode -cne $baseline.ProductCode) { Assert-LegacyInstallerSourceAbsent -Baseline $otherBaseline }
                    }
                }
            }
        }
        catch {
            $cleanupFailureStage = $currentStep
            $cleanupFailureScriptLine = Get-PositiveInvocationScriptLine -ErrorRecord $_
            $cleanupFailure = 'Candidate cleanup or synthetic learning snapshot preservation failed; no manual file deletion was attempted.'
        }
    }
    # OpenAI-Codex_BeforeWindowsAR: verify after uninstall and release only our read leases.
    if ($null -ne $preparedLegacyProfile) {
        try { Assert-PreparedLegacyProfile -Prepared $preparedLegacyProfile }
        catch {
            $cleanupFailureStage = 'prepared legacy profile preservation'
            $cleanupFailureScriptLine = Get-PositiveInvocationScriptLine -ErrorRecord $_
            $cleanupFailure = 'The prepared legacy profile changed; no manual file deletion was attempted.'
        }
        finally {
            foreach ($lease in $preparedLegacyProfile.Leases) { $lease.Dispose() }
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
# A successful scenario must have reached the isolated profile checks before cleanup.
if ($Scenario -cin @('fresh','v110-upgrade','v110-setup-upgrade') -and -not $profileCheckCompleted) {
    Write-Output 'SHADOWPLAYER_ISOLATED_PROFILE_CHECK_FAILED'
    exit 1
}
if ($Scenario -ceq 'v110-upgrade') {
    Test-UnknownRelatedUpgradeRefusal -Kind $Kind -MsiPath $msiPath -SetupPath $setupPath -MsiExec $msiexecPath -RunnerDirectory $runnerTemp -InstallRoot $installRoot -Snapshot $snapshotFiles
    Write-Output ("SHADOWPLAYER_UNKNOWN_RELATED_REFUSAL_OK kind={0}" -f $Kind.ToLowerInvariant())
}
# OpenAI-Codex_SourceCode03: recheck the immutable published inputs after the hosted scenario.
if ($is110Scenario) {
    [void](Get-VerifiedBaselineArtifactPath -Path $previousMsiCanonicalPath -FileName $baseline.MsiName -ExpectedLength $baseline.MsiLength -ExpectedSha256 $baseline.MsiSha256 -RunnerTemporaryDirectory $runnerTemp -CandidateDirectory $artifactRoot)
    if ($isSetupUpgradeScenario) {
        [void](Get-VerifiedBaselineArtifactPath -Path $previousSetupCanonicalPath -FileName $baseline.SetupName -ExpectedLength $baseline.SetupLength -ExpectedSha256 $baseline.SetupSha256 -RunnerTemporaryDirectory $runnerTemp -CandidateDirectory $artifactRoot)
    }
    Assert-SyntheticLearningSnapshotPreserved -Records $snapshotFiles
}
if ($isRollbackScenario) {
    Write-Output 'SHADOWPLAYER_MODIFIED_BASELINE_REFUSAL_OK kind=exe'
    Write-Output 'SHADOWPLAYER_V110_ROLLBACK_OK kind=exe'
    return
}
# OpenAI-Codex_SourceCode03: run refusal cases only after the normal install and removal succeeded.
if ($env:GITHUB_JOB -ceq 'installed-fresh') {
    $script:freshRefusalPhase = 'preflight'
    $script:freshRefusalVersion = 'unavailable'
    $script:freshRefusalState = 'unavailable'
    $script:freshRefusalResult = 'unavailable'
    $script:freshRefusalMsiDiagnostic = @{ Action = 'unavailable'; Errors = 'unavailable'; Notes = 'unavailable' }
    $script:freshRefusalDiagnostic = $null
    try {
        Test-FreshOnlyRelatedProductRefusal -Kind $Kind -MsiPath $msiPath -SetupPath $setupPath `
            -RunnerTemporaryDirectory $runnerTemp -InstallRoot $installRoot -MsiExec $msiexecPath
    }
    catch {
        Save-FreshRefusalDiagnostic -ErrorRecord $_
        Write-Output ("FRESH_ONLY_REFUSAL_FAILED phase={0} version={1} state={2} result={3} line={4} type={5} msi_action={6} msi_errors={7} msi_notes={8}" -f
            $script:freshRefusalPhase,$script:freshRefusalVersion,$script:freshRefusalState,
            $script:freshRefusalResult,$script:freshRefusalDiagnostic.Line,$script:freshRefusalDiagnostic.Type,
            $script:freshRefusalMsiDiagnostic.Action,$script:freshRefusalMsiDiagnostic.Errors,$script:freshRefusalMsiDiagnostic.Notes)
        exit 1
    }
    Write-Output ("SHADOWPLAYER_FRESH_ONLY_REFUSAL_OK kind={0}" -f $Kind.ToLowerInvariant())
}
if ($profileCheckCompleted) { Write-Output 'SHADOWPLAYER_ISOLATED_PROFILE_CHECK_OK' }
if ($useDownloadedSetup) { Write-Output ("CANDIDATE_SETUP_DOWNLOAD_USED scenario={0}" -f $Scenario) }
Write-Output 'SHADOWPLAYER_SNAPSHOT_FILES_PRESERVED'
Write-Output 'SHADOWPLAYER_HOSTED_FIRST_RUN_UI_CANCEL_PASS'
if ($Scenario -ceq 'fresh') { Write-Output 'WINDOWS_INSTALLED_HOME_OK' }
Write-Output 'SHADOWPLAYER_PRACTICE_STEP_OK'
if ($Kind -eq 'exe') {
    Write-Output ("SHADOWPLAYER_HOSTED_SETUP_SOURCE_{0}_PASS" -f $expectedSetupSource)
}
if (($isSetupUpgradeScenario -or $isMissingSourceScenario) -and $legacyCachePresent) { Write-Output 'SHADOWPLAYER_LEGACY_MANAGED_CACHE_PRESENT=true' }
if ($isMissingSourceScenario) {
    Write-Output ("SHADOWPLAYER_MISSING_SOURCE_UPGRADE_OK version={0} kind={1}" -f $baselineVersion,$Kind.ToLowerInvariant())
}
Write-Host ("SHADOWPLAYER_HOSTED_IDENTITY_OK kind={0} scenario={1}" -f $Kind.ToLowerInvariant(),$Scenario.ToLowerInvariant())
Write-Output ("Hosted {0} {1} install, self-check, first-run UI Cancel-close, and identity-scoped uninstall passed (installer return code {2})." -f $Kind,$Scenario,$installReturnCode)
if ($Scenario -ceq 'fresh') { Write-Output $script:installedHomeSample }
if ($Scenario -ceq 'fresh') { Write-Output $script:installedHomeIdleSample }
if ($Scenario -ceq 'fresh') {
    Write-Output ('INSTALL_PAYLOAD_SAMPLE kind={0} artifact_bytes={1} files={2} payload_bytes={3} install_ms={4}' -f $Kind.ToLowerInvariant(),$artifactBytes,$payloadFiles,$payloadBytes,$installMs)
}
