// OpenAI-Codex
// OpenAI-Codex_SourceCode05
// OpenAI-Codex_SourceCode02
// OpenAI-Codex_SourceCode01
// OpenAI-Codex_RegistrationAX
// OpenAI-Codex_FreshBH: Reject unique non-current products before pinned registration checks.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;

[assembly: AssemblyTitle("ShadowPlayer Setup")]
[assembly: AssemblyDescription("ShadowPlayer Setup")]
[assembly: AssemblyCompany("KingsleyHK0323")]
[assembly: AssemblyProduct("ShadowPlayer")]
[assembly: AssemblyVersion("1.1.1.0")]
[assembly: AssemblyFileVersion("1.1.1.0")]
[assembly: AssemblyInformationalVersion("1.1.1.0")]

#if MSI_PREFLIGHT
internal static class ShadowPlayerMsiPreflight
{
    private static int Main(string[] args) { return SetupLauncher.RunMsiPreflight(args); }
}
#endif

internal static class SetupLauncher
{
    private const string ExpectedMsiSha256 = "@@EMBEDDED_MSI_SHA256@@";
    private const string FooterMagic = "SPSETUPMSI000001";
    private const int FooterSize = 56;
    private const int SilentArgumentError = 87;
    private const int SetupFailure = 2;

    // OpenAI-Codex_SetupEvidenceAV: Emit only fixed phases and MSI return codes.
    private enum InstallationClassification { New, Current, Legacy }
    private static InstallationClassification installationClassification;
    private static int checkPhase = 1;
    private static uint checkResult;
    private static void CheckPhase(int phase)
    {
        checkPhase = phase;
        checkResult = 0;
    }

    private static void CheckResult(uint result) { checkResult = result; }

    private static void WriteCheckFailure(bool silent)
    {
        try
        {
            if (silent && Console.IsErrorRedirected)
            {
                Console.Error.WriteLine("SP_SETUP_CHECK_V1:{0}:{1}",
                    checkPhase.ToString(System.Globalization.CultureInfo.InvariantCulture),
                    checkResult.ToString(System.Globalization.CultureInfo.InvariantCulture));
            }
        }
        catch (Exception) { }
    }
    private const int UnsupportedOperatingSystem = 50;
#if FRESH_ONLY
    private const int FreshOnlyRelatedProduct = 0x535001;
    private sealed class FreshOnlyRelatedProductException : Exception { }
#endif
    private const string UpgradeCode = "{4A5315AC-1648-50E0-A775-EA9B27AE5C70}";
    private const string CurrentProductCode = "{47DD1F1D-A22F-4F54-B5A1-E988830FD13F}";
    private const string CurrentPackageCode = "@@CURRENT_MSI_PACKAGE_CODE@@";
    private const string CurrentProductVersion = "1.1.1";
    private const string CurrentMsiFileName = "ShadowPlayer_1.1.1_x64_en-US.msi";
    private const string ExpectedPublisher = "KingsleyHK0323";
    private const uint UserUnmanagedContext = 2;
    private const uint MsiErrorSuccess = 0;
    private const uint MsiErrorNoMoreItems = 259;
    private const uint MsiSourceListProduct = 0;
    private const uint MsiSourceTypeNetwork = 1;
    private const uint MsiSourceIndex = 1;
    private const int ProductCodeBufferCapacity = 39;
    private const int MsiPropertyBufferCapacity = 256;

#if !FRESH_ONLY
    // These identities bind the staged bytes to one registered, current-user product.
    private static readonly RecoveryMsi Legacy100 = new RecoveryMsi(
        "{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}", "@@LEGACY100_PACKAGE_CODE@@",
        "1.0.0", "ShadowPlayer 1.0.0 Public Beta", "ShadowPlayer_1.0.0_x64_en-US.msi",
        "ShadowPlayer.Legacy100.msi", 27602944L,
        "bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35",
        "@@LEGACY100_EXE_COMPONENT@@", "@@LEGACY100_EXE_MARKER@@",
        "@@LEGACY100_EXE_BYTES@@", "@@LEGACY100_EXE_SHA256@@");
    private static readonly RecoveryMsi Legacy101 = new RecoveryMsi(
        "{88286D65-1B19-4DE5-9623-CD172180311A}", "@@LEGACY101_PACKAGE_CODE@@",
        "1.0.1", "ShadowPlayer", "ShadowPlayer_1.0.1_x64_en-US.msi",
        "ShadowPlayer.Legacy101.msi", 27680768L,
        "9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8",
        "@@LEGACY101_EXE_COMPONENT@@", "@@LEGACY101_EXE_MARKER@@",
        "@@LEGACY101_EXE_BYTES@@", "@@LEGACY101_EXE_SHA256@@");
    private static readonly RecoveryMsi Legacy110 = new RecoveryMsi(
        "{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}", "@@LEGACY110_PACKAGE_CODE@@",
        "1.1.0", "ShadowPlayer", "ShadowPlayer_1.1.0_x64_en-US.msi",
        "ShadowPlayer.Legacy110.msi", 28753920L,
        "a35265928fadafe6c6faaa51b659f4f818dc26e9578479bb89fd9562e38638a9",
        "@@LEGACY110_EXE_COMPONENT@@", "@@LEGACY110_EXE_MARKER@@",
        "@@LEGACY110_EXE_BYTES@@", "@@LEGACY110_EXE_SHA256@@");
#endif
    private const string CurrentMsiSourceFailureMessage =
        "Setup could not verify its installer source. Keep the existing ShadowPlayer installation and data in place and contact support before retrying.";
    private const string LegacyMsiSourceFailureMessage =
        "Setup could not verify or restore the previous installer source. Keep the existing ShadowPlayer installation and data in place and contact support before retrying.";

    private const string RelatedProductFailureMessage =
        "Setup found an unverified, duplicate, or newer ShadowPlayer installation. Keep the installation and data in place.";

    private sealed class RecoveryMsi
    {
        public readonly string ProductCode;
        public readonly string PackageCode;
        public readonly string Version;
        public readonly string ProductName;
        public readonly string FileName;
        public readonly string ResourceName;
        public readonly long Length;
        public readonly string Sha256;
        public readonly string ExecutableComponent;
        public readonly string ExecutableMarker;
        public readonly string ExecutableLength;
        public readonly string ExecutableSha256;

        public RecoveryMsi(string productCode, string packageCode, string version, string productName,
                           string fileName, string resourceName, long length, string sha256,
                           string executableComponent, string executableMarker, string executableLength, string executableSha256)
        {
            ProductCode = productCode;
            PackageCode = packageCode;
            Version = version;
            ProductName = productName;
            FileName = fileName;
            ResourceName = resourceName;
            Length = length;
            Sha256 = sha256;
            ExecutableComponent = executableComponent;
            ExecutableMarker = executableMarker;
            ExecutableLength = executableLength;
            ExecutableSha256 = executableSha256;
        }
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct RtlOsVersionInfo
    {
        public uint Size;
        public uint MajorVersion;
        public uint MinorVersion;
        public uint BuildNumber;
        public uint PlatformId;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 128)]
        public string ServicePack;
    }

    [DllImport("ntdll.dll", CharSet = CharSet.Unicode)]
    private static extern int RtlGetVersion(ref RtlOsVersionInfo versionInfo);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool CreateDirectoryW(string path, IntPtr securityAttributes);

    [DllImport("msi.dll", EntryPoint = "MsiQueryProductStateW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern int MsiQueryProductStateW(string productCode);

    [DllImport("msi.dll", EntryPoint = "MsiGetProductInfoExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiGetProductInfoExW(
        string productCode,
        string userSid,
        uint context,
        string property,
        [Out] StringBuilder valueBuffer,
        ref uint valueLength);

    [DllImport("msi.dll", EntryPoint = "MsiEnumProductsExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiEnumProductsExW(
        string productCode, string userSid, uint context, uint index,
        [Out] StringBuilder installedProductCode, out uint installedContext,
        [Out] StringBuilder installedSid, ref uint sidLength);

    [DllImport("msi.dll", EntryPoint = "MsiSourceListGetInfoW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiSourceListGetInfoW(
        string productCode,
        string userSid,
        uint context,
        uint options,
        string property,
        [Out] StringBuilder valueBuffer,
        ref uint valueLength);

    [DllImport("msi.dll", EntryPoint = "MsiSourceListAddSourceExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiSourceListAddSourceExW(
        string productCode,
        string userSid,
        uint context,
        uint options,
        string source,
        uint index);

    [DllImport("msi.dll", EntryPoint = "MsiEnumRelatedProductsW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiEnumRelatedProductsW(
        string upgradeCode, uint reserved, uint index, [Out] StringBuilder productCode);

    [DllImport("msi.dll", EntryPoint = "MsiSourceListEnumSourcesW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiSourceListEnumSourcesW(
        string productCode, string userSid, uint context, uint options, uint index,
        [Out] StringBuilder source, ref uint sourceLength);

    private const int StandardOutputHandle = -11;
    private const uint FileTypePipe = 3;

    [DllImport("kernel32.dll", ExactSpelling = true)]
    private static extern IntPtr GetStdHandle(int standardHandle);

    [DllImport("kernel32.dll", ExactSpelling = true)]
    private static extern uint GetFileType(IntPtr handle);

    [DllImport("kernel32.dll", ExactSpelling = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool WriteFile(
        IntPtr handle, byte[] buffer, uint bytesToWrite, out uint bytesWritten, IntPtr overlapped);

    [STAThread]
    private static int Main(string[] args)
    {
#if !MSI_PREFLIGHT
        // OpenAI-Codex_SourceCode01: Check-only never enters the installation path.
        if (Array.IndexOf(args, "--check-only") >= 0)
        {
            if (args.Length == 1) { return RunCheckOnly(); }
            CheckPhase(1);
            return WriteCheckOnlyFailure(null);
        }
#endif
        // OpenAI-Codex_SourceCode01: CI must explicitly attest to the backup separately from silence.
        bool silent = (args.Length == 1 || args.Length == 2)
            && string.Equals(args[0], "--ci-silent", StringComparison.Ordinal)
            && (args.Length == 1 || string.Equals(args[1], "--backup-confirmed", StringComparison.Ordinal));
        bool backupConfirmed = silent && args.Length == 2;
        if (args.Length != 0 && !silent)
        {
            ShowMessage("Setup accepts --ci-silent and, for a confirmed unattended upgrade, --backup-confirmed.", "ShadowPlayer Setup", MessageBoxIcon.Error);
            return SilentArgumentError;
        }

        string logPath = null;
        string temporaryDirectory = null;
        string embeddedMsiPath = null;
        bool embeddedMsiVerified = false;
        bool checkingInstallation = false;
        string stableMsiPath = null;
        long stableMsiLength = 0L;
        FileStream stableMsiSourceLock = null;
        FileStream legacyMsiSourceLock = null;
        try
        {
            CheckPhase(1);
            if (!Environment.Is64BitOperatingSystem || !IsWindows10OrLater())
            {
                ShowMessage("ShadowPlayer Snapshot v1.1.1 requires 64-bit Windows 10 or later.", "Unsupported Windows version", MessageBoxIcon.Error, silent); // OpenAI-Codex_SourceCode01
                return UnsupportedOperatingSystem;
            }

            if (!silent && MessageBox.Show(
                "Back up any ShadowPlayer data you want to keep before installing. An eligible previous version will be replaced. Choose OK only after backing up, or Cancel to leave it unchanged.",
                "ShadowPlayer Setup", MessageBoxButtons.OKCancel, MessageBoxIcon.Warning,
                MessageBoxDefaultButton.Button2) != DialogResult.OK)
            {
                return 1602;
            }
            checkingInstallation = true;
            RecoveryMsi legacy = SelectRecoveryMsi();
            checkingInstallation = false;
            if (legacy != null && silent && !backupConfirmed)
            {
                // OpenAI-Codex_SourceCode01: Silence alone never authorizes replacement or source staging.
                return 1602;
            }
            CheckPhase(70);
            string setupPath = Assembly.GetExecutingAssembly().Location;
            temporaryDirectory = CreateUniqueDirectory(Path.GetTempPath(), "ShadowPlayerSetup-");
            string msiPath = Path.Combine(temporaryDirectory, CurrentMsiFileName);
            embeddedMsiPath = msiPath;
            CheckPhase(69);
            ExtractAndVerifyEmbeddedMsi(setupPath, msiPath);
            embeddedMsiVerified = true;

            using (FileStream extractedMsi = new FileStream(msiPath, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                stableMsiLength = extractedMsi.Length;
                CheckPhase(50);
                stableMsiPath = StoreVerifiedMsiSource(
                    extractedMsi, Path.GetFileName(msiPath), ExpectedMsiSha256,
                    stableMsiLength, CurrentMsiSourceFailureMessage);
            }
            CheckPhase(71);
            stableMsiSourceLock = OpenVerifiedMsiSource(
                stableMsiPath, stableMsiLength, ExpectedMsiSha256,
                CurrentMsiSourceFailureMessage);
#if !FRESH_ONLY
            CheckPhase(72);
            legacyMsiSourceLock = RestoreLegacyInstallerSourceIfNeeded(legacy, stableMsiPath);
#endif
            if (silent)
            {
                WriteHostedSourceEvidence(legacy, legacyMsiSourceLock);
            }

            CheckPhase(73);
            logPath = CreateInstallerLogPath();
            string msiexecPath = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "msiexec.exe");
            if (!File.Exists(msiexecPath))
            {
                ShowMessage("Windows Installer could not be found. The Setup EXE has not changed system settings.", "ShadowPlayer Setup failed", MessageBoxIcon.Error, silent);
                return SetupFailure;
            }

            string arguments = "/i " + Quote(stableMsiPath) + " /norestart /L*v " + Quote(logPath);
            if (silent)
            {
                arguments += " /qn REBOOT=ReallySuppress";
                if (backupConfirmed) { arguments += " SPBACKUPACK=1"; }
            }
            // The interactive MSI independently requests confirmation before replacing a product.

            var startInfo = new ProcessStartInfo
            {
                FileName = msiexecPath,
                Arguments = arguments,
                WorkingDirectory = Path.GetDirectoryName(stableMsiPath),
                UseShellExecute = false,
                CreateNoWindow = silent,
                WindowStyle = silent ? ProcessWindowStyle.Hidden : ProcessWindowStyle.Normal
            };
            SetMinimalChildEnvironment(startInfo, temporaryDirectory);

            CheckPhase(74);
            using (Process process = Process.Start(startInfo))
            {
                if (process == null)
                {
                    ShowMessage("Windows Installer could not be started. No elevation was requested.", "ShadowPlayer Setup failed", MessageBoxIcon.Error, silent);
                    return SetupFailure;
                }
                process.WaitForExit();
                int result = process.ExitCode;
                if (result == 0)
                {
                    return 0;
                }
                if (result == 3010)
                {
                    ShowMessage("ShadowPlayer setup completed. Windows reports that a restart is required. No automatic restart was requested.", "Restart required", MessageBoxIcon.Information, silent);
                    return 3010;
                }
                if (result == 1602)
                {
                    ShowMessage("Setup was cancelled (Windows Installer return code 1602). The private local log is: " + logPath, "ShadowPlayer Setup cancelled", MessageBoxIcon.Information, silent);
                    return 1602;
                }

                ShowMessage("Windows Installer returned code " + result.ToString() + ". Review the private local log: " + logPath, "ShadowPlayer Setup failed", MessageBoxIcon.Error, silent);
                return result;
            }
        }
#if FRESH_ONLY
        catch (FreshOnlyRelatedProductException)
        {
            ShowMessage("A different ShadowPlayer installation was found and left unchanged. Wait for a compatible full upgrade package. Do not delete your data.", "ShadowPlayer Setup", MessageBoxIcon.Information, silent);
            return FreshOnlyRelatedProduct;
        }
#endif
        catch (Exception exception)
        {
            string message = checkingInstallation ? PrecheckFailureMessage(exception)
                : "Setup could not continue. " + exception.Message;
            if (!string.IsNullOrEmpty(logPath))
            {
                message += Environment.NewLine + "Private local Windows Installer log: " + logPath;
            }
            ShowMessage(message, "ShadowPlayer Setup failed", MessageBoxIcon.Error, silent);
            WriteCheckFailure(silent);
            return SetupFailure;
        }
        finally
        {
            if (legacyMsiSourceLock != null)
            {
                try { legacyMsiSourceLock.Dispose(); }
                catch { }
            }
            if (stableMsiSourceLock != null)
            {
                try { stableMsiSourceLock.Dispose(); }
                catch { }
            }
            if (!string.IsNullOrEmpty(temporaryDirectory))
            {
                try
                {
                    string fullTemporaryDirectory = Path.GetFullPath(temporaryDirectory);
                    EnsureNoReparseAncestors(fullTemporaryDirectory);
                    if (embeddedMsiVerified && !string.IsNullOrEmpty(embeddedMsiPath))
                    {
                        string fullMsiPath = Path.GetFullPath(embeddedMsiPath);
                        if (!string.Equals(Path.GetDirectoryName(fullMsiPath), fullTemporaryDirectory, StringComparison.OrdinalIgnoreCase))
                        {
                            throw new IOException("The extracted MSI is outside its unique temporary directory.");
                        }
                        EnsureNoReparseAncestors(fullMsiPath);
                        if (File.Exists(fullMsiPath))
                        {
                            if (!string.Equals(HashFile(fullMsiPath), ExpectedMsiSha256, StringComparison.OrdinalIgnoreCase))
                            {
                                throw new IOException("The extracted MSI changed after its integrity check.");
                            }
                            File.Delete(fullMsiPath);
                        }
                    }

                    bool directoryIsEmpty = true;
                    foreach (string ignored in Directory.EnumerateFileSystemEntries(fullTemporaryDirectory))
                    {
                        directoryIsEmpty = false;
                        break;
                    }
                    if (directoryIsEmpty)
                    {
                        EnsureNoReparseAncestors(fullTemporaryDirectory);
                        Directory.Delete(fullTemporaryDirectory, false);
                    }
                }
                catch
                {
                    // Unverified files and non-empty temporary directories are retained.
                }
            }
        }
    }

#if MSI_PREFLIGHT
    internal static int RunMsiPreflight(string[] args)
    {
        try
        {
#if FRESH_ONLY
            if (args.Length != 0 || SelectRecoveryMsi() != null) { return 1; }
#else
            if (args.Length != 1 || (args[0] != "--backup-ack=" && args[0] != "--backup-ack=1")) { return 1; }
            RecoveryMsi legacy = SelectRecoveryMsi();
            if (legacy != null)
            {
                // OpenAI-Codex_RestoreSourceAZ: This flag records consent, not an authentication credential.
                if (args[0] != "--backup-ack=1") { return 1; }
                using (FileStream source = RestoreLegacyInstallerSourceIfNeeded(legacy, null))
                {
                    if (source == null) { return 1; }
                }
            }
#endif
            return 0;
        }
        catch (Exception) { return 1; }
    }
#endif
    private static bool IsWindows10OrLater()
    {
        var version = new RtlOsVersionInfo();
        version.Size = (uint)Marshal.SizeOf(typeof(RtlOsVersionInfo));
        if (RtlGetVersion(ref version) != 0)
        {
            return false;
        }
        return version.MajorVersion >= 10 && version.BuildNumber >= 10240;
    }

    private static void ExtractAndVerifyEmbeddedMsi(string setupPath, string destination)
    {
        if (ExpectedMsiSha256.Length != 64)
        {
            throw new InvalidDataException("The embedded MSI identity is not configured.");
        }

        using (var setup = new FileStream(setupPath, FileMode.Open, FileAccess.Read, FileShare.Read))
        {
            if (setup.Length <= FooterSize)
            {
                throw new InvalidDataException("The Setup EXE does not contain a complete MSI payload.");
            }

            byte[] footer = new byte[FooterSize];
            setup.Seek(-FooterSize, SeekOrigin.End);
            ReadExactly(setup, footer, 0, footer.Length);
            long embeddedLength = BitConverter.ToInt64(footer, 0);
            string footerHash = ToLowerHex(footer, 8, 32);
            string magic = Encoding.ASCII.GetString(footer, 40, 16);
            long embeddedOffset = setup.Length - FooterSize - embeddedLength;
            if (!string.Equals(magic, FooterMagic, StringComparison.Ordinal) || embeddedLength <= 0 || embeddedLength > 1500000000L || embeddedOffset <= 0)
            {
                throw new InvalidDataException("The embedded MSI footer is invalid.");
            }
            if (!string.Equals(footerHash, ExpectedMsiSha256, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException("The embedded MSI footer hash does not match the compiled Setup identity.");
            }

            setup.Seek(embeddedOffset, SeekOrigin.Begin);
            using (var output = new FileStream(destination, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                byte[] buffer = new byte[65536];
                long remaining = embeddedLength;
                while (remaining > 0)
                {
                    int requested = (int)Math.Min(buffer.Length, remaining);
                    int count = setup.Read(buffer, 0, requested);
                    if (count <= 0)
                    {
                        throw new EndOfStreamException("The embedded MSI ended before its declared length.");
                    }
                    output.Write(buffer, 0, count);
                    remaining -= count;
                }
                output.Flush(true);
            }
        }

        if (!string.Equals(HashFile(destination), ExpectedMsiSha256, StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidDataException("The extracted MSI failed its SHA-256 integrity check.");
        }
    }

    // OpenAI-Codex_SourceCode01: Emit only a fixed classification or numeric failure.
    private static string CheckOnlyClassification(InstallationClassification classification)
    {
        switch (classification)
        {
            case InstallationClassification.New: return "new";
            case InstallationClassification.Current: return "current";
            case InstallationClassification.Legacy: return "legacy";
            default: throw new InvalidOperationException();
        }
    }

    private static uint DiagnosticResult(Exception exception)
    {
        return exception is UnauthorizedAccessException || exception is System.Security.SecurityException
            ? 5U : checkResult;
    }

    private static void WriteCheckOnlyLine(string line)
    {
        // OpenAI-Codex_SourceCode01: Open the inherited stdout handle for a WinExe pipe.
        using (var output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)))
        {
            output.WriteLine(line);
            output.Flush();
        }
    }

    private static int WriteCheckOnlyFailure(Exception exception)
    {
        try
        {
            WriteCheckOnlyLine("SP_SETUP_CHECK_ONLY_V1:failed:SP-"
                + checkPhase.ToString(System.Globalization.CultureInfo.InvariantCulture) + "-"
                + DiagnosticResult(exception).ToString(System.Globalization.CultureInfo.InvariantCulture));
        }
        catch (Exception) { }
        return SetupFailure;
    }

    private static int RunCheckOnly()
    {
        try
        {
            CheckPhase(1);
            if (!Environment.Is64BitOperatingSystem || !IsWindows10OrLater())
            {
                return WriteCheckOnlyFailure(null);
            }
            SelectRecoveryMsi();
            WriteCheckOnlyLine("SP_SETUP_CHECK_ONLY_V1:" + CheckOnlyClassification(installationClassification));
            return 0;
        }
        catch (Exception exception) { return WriteCheckOnlyFailure(exception); }
    }

    private static string PrecheckFailureMessage(Exception exception)
    {
        uint result = DiagnosticResult(exception);
        string reason;
        if (result == 5 || exception is UnauthorizedAccessException || exception is System.Security.SecurityException)
        {
            reason = "Read-only access was denied. Installation identity could not be verified.";
        }
        else if (checkPhase == 2 || checkPhase == 7 || checkPhase == 11 || checkPhase == 33)
        {
            reason = "Duplicate or invalid related product registrations were found.";
        }
        else if (checkPhase == 19)
        {
            reason = "A machine-wide installation was found. This upgrade requires a verified current-user installation.";
        }
        else if (checkPhase == 31 || checkPhase == 6 || (checkPhase == 30 && result == 0))
        {
            reason = "The installation belongs to another account or its installation context does not match.";
        }
        else if (checkPhase == 29)
        {
            reason = "The installed version matches, but its MSI package identity differs or could not be verified.";
        }
        else if (checkPhase == 27)
        {
            reason = "The registered product version does not match the expected version.";
        }
        else if (checkPhase == 25 || checkPhase == 5)
        {
            reason = "The installation is incomplete or its product state could not be verified.";
        }
        else if (checkPhase == 3)
        {
            reason = "The related product count exceeds the supported limit.";
        }
        else if (checkPhase == 4)
        {
            reason = "A related product is not one of the pinned installations.";
        }
        else if (checkPhase == 8 || checkPhase == 9)
        {
            reason = checkPhase == 9 ? "The related product registrations changed during verification."
                : "No verified active installation was found.";
        }
        else if (checkPhase == 14 || checkPhase == 15 || checkPhase == 16
            || (checkPhase >= 34 && checkPhase <= 38) || (checkPhase >= 80 && checkPhase <= 99)
            || checkPhase == 26 || checkPhase == 28)
        {
            reason = "The uninstall registration or product identity does not match the pinned installation.";
        }
        else if (checkPhase >= 40 && checkPhase <= 62)
        {
            reason = "The installed file or MSI source could not be verified.";
        }
        else
        {
            reason = "An unknown or unverified installation was found. Its identity could not be established.";
        }
        return reason + " Keep the installation and data in place. SP-"
            + checkPhase.ToString(System.Globalization.CultureInfo.InvariantCulture) + "-"
            + result.ToString(System.Globalization.CultureInfo.InvariantCulture);
    }

    private static RecoveryMsi SelectRecoveryMsi()
    {
        installationClassification = InstallationClassification.New;
        string registeredProduct;
#if FRESH_ONLY
        CheckPhase(10);
        var productCode = new StringBuilder(ProductCodeBufferCapacity);
        uint first = MsiEnumRelatedProductsW(UpgradeCode, 0, 0, productCode);
        CheckResult(first);
        if (first == MsiErrorNoMoreItems)
        {
            VerifyUninstallRegistrations(null);
            return null;
        }
        uint second = MsiErrorNoMoreItems;
        if (first == MsiErrorSuccess)
        {
            CheckPhase(11);
            second = MsiEnumRelatedProductsW(UpgradeCode, 0, 1, new StringBuilder(ProductCodeBufferCapacity));
            CheckResult(second);
        }
        if (first != MsiErrorSuccess || second != MsiErrorNoMoreItems)
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
        registeredProduct = productCode.ToString();
        // A non-current product can only be refused. Never stage or install it.
        if (!string.Equals(registeredProduct, CurrentProductCode, StringComparison.OrdinalIgnoreCase))
        {
            Guid relatedProduct;
            if (!Guid.TryParseExact(registeredProduct, "B", out relatedProduct) || relatedProduct == Guid.Empty
                || !string.Equals(ReadInstalledProductProperty(registeredProduct, "State"), "5", StringComparison.Ordinal))
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
            throw new FreshOnlyRelatedProductException();
        }
        VerifyUninstallRegistrations(registeredProduct);
#else
        // OpenAI-Codex_SourceCode01: Finish MSI enumeration before querying any product state.
        List<string> products = ReadRelatedProducts();
        if (products.Count == 0)
        {
            VerifyUninstallRegistrations(null);
            return null;
        }
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var inactive = new List<string>();
        registeredProduct = null;
        foreach (string product in products)
        {
            Guid code;
            CheckPhase(2);
            if (product.Length != 38 || !Guid.TryParseExact(product, "B", out code) || code == Guid.Empty
                || !string.Equals(product, code.ToString("B"), StringComparison.OrdinalIgnoreCase)
                || !seen.Add(product))
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
            string pinnedName;
            string pinnedVersion;
            CheckPhase(4);
            if (!TryGetPinnedArpIdentity(product, out pinnedName, out pinnedVersion))
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
            CheckPhase(5);
            int state = MsiQueryProductStateW(product);
            if (state == -1)
            {
                if (!IsPinnedInactiveRelatedProduct(product))
                {
                    throw new InvalidOperationException(RelatedProductFailureMessage);
                }
                inactive.Add(product);
            }
            else if (state == 5)
            {
                if (registeredProduct != null)
                {
                    CheckPhase(7);
                    throw new InvalidOperationException(RelatedProductFailureMessage);
                }
                registeredProduct = product;
            }
            else
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
        }
        if (registeredProduct == null)
        {
            CheckPhase(8);
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
        // A pinned inactive code must have no ARP entry in any scanned view.
        VerifyUninstallRegistrations(registeredProduct);
        foreach (string product in inactive)
        {
            if (!IsPinnedInactiveRelatedProduct(product))
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
        }
#endif
        CheckPhase(13);
        if (string.Equals(registeredProduct, CurrentProductCode, StringComparison.OrdinalIgnoreCase))
        {
            VerifyInstalledProduct(CurrentProductCode, CurrentPackageCode, CurrentProductVersion, "ShadowPlayer");
#if !FRESH_ONLY
            if (inactive.Count != 0) { VerifyRelatedProductsUnchanged(products, registeredProduct); }
#endif
            installationClassification = InstallationClassification.Current;
            return null;
        }

#if FRESH_ONLY
        throw new InvalidOperationException(RelatedProductFailureMessage);
#else
        RecoveryMsi legacy = null;
        if (string.Equals(registeredProduct, Legacy100.ProductCode, StringComparison.OrdinalIgnoreCase))
        {
            legacy = Legacy100;
        }
        else if (string.Equals(registeredProduct, Legacy101.ProductCode, StringComparison.OrdinalIgnoreCase))
        {
            legacy = Legacy101;
        }
        else if (string.Equals(registeredProduct, Legacy110.ProductCode, StringComparison.OrdinalIgnoreCase))
        {
            legacy = Legacy110;
        }
        if (legacy == null)
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }

        VerifyInstalledProduct(legacy.ProductCode, legacy.PackageCode, legacy.Version, legacy.ProductName);
        VerifyLegacyExecutable(legacy);
        string packageName = ReadSourceListPackageName(legacy.ProductCode);
        CheckPhase(62);
        if (!string.Equals(packageName, legacy.FileName, StringComparison.Ordinal))
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
        if (inactive.Count != 0) { VerifyRelatedProductsUnchanged(products, registeredProduct); }
        installationClassification = InstallationClassification.Legacy;
        return legacy;
#endif
    }

#if !FRESH_ONLY
    private static List<string> ReadRelatedProducts()
    {
        var products = new List<string>();
        for (uint index = 0; index <= 4; index++)
        {
            CheckPhase(10);
            var product = new StringBuilder(ProductCodeBufferCapacity);
            uint result = MsiEnumRelatedProductsW(UpgradeCode, 0, index, product);
            CheckResult(result);
            if (result == MsiErrorNoMoreItems) { return products; }
            if (result != MsiErrorSuccess) { throw new InvalidOperationException(RelatedProductFailureMessage); }
            if (index == 4)
            {
                CheckPhase(3);
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
            products.Add(product.ToString());
        }
        throw new InvalidOperationException(RelatedProductFailureMessage);
    }

    // OpenAI-Codex_SourceCode01: Recheck the complete set after verifying the active product.
    private static void VerifyRelatedProductsUnchanged(List<string> products, string activeProduct)
    {
        List<string> reread = ReadRelatedProducts();
        CheckPhase(9);
        var original = new HashSet<string>(products, StringComparer.OrdinalIgnoreCase);
        var observed = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (string product in reread)
        {
            if (!SameProductCode(product, product) || !observed.Add(product))
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
        }
        if (!original.SetEquals(observed)) { throw new InvalidOperationException(RelatedProductFailureMessage); }
        CheckPhase(5);
        if (MsiQueryProductStateW(activeProduct) != 5)
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
    }

    private static bool IsPinnedInactiveRelatedProduct(string productCode)
    {
        string name;
        string version;
        CheckPhase(4);
        if (SameProductCode(productCode, CurrentProductCode)
            || !TryGetPinnedArpIdentity(productCode, out name, out version)) { return false; }
        CheckPhase(5);
        if (MsiQueryProductStateW(productCode) != -1) { return false; }

        CheckPhase(18);
        ProductContext machine = QueryProductContext(productCode, null, 4, 0);
        if (machine.Result != MsiErrorNoMoreItems)
        {
            if (machine.Result == MsiErrorSuccess) { CheckPhase(19); }
            return false;
        }
        CheckPhase(6);
        ProductContext current = QueryProductContext(productCode, null, 3, 0);
        if (current.Result != MsiErrorNoMoreItems) { return false; }
        // Other accounts cannot be excluded by a null-SID query.
        CheckPhase(30);
        ProductContext allUsers = QueryProductContext(productCode, "S-1-1-0", 3, 0);
        if (allUsers.Result != MsiErrorNoMoreItems) { return false; }
        CheckPhase(5);
        return MsiQueryProductStateW(productCode) == -1;
    }
#endif

    private static void VerifyInstalledProduct(string productCode, string expectedPackageCode,
                                               string version, string productName)
    {
        Guid registeredPackage;
        Guid expectedPackage;
        if (!string.Equals(ReadInstalledProductProperty(productCode, "State"), "5", StringComparison.Ordinal)
            || !string.Equals(ReadInstalledProductProperty(productCode, "InstalledProductName"), productName, StringComparison.Ordinal)
            || !string.Equals(ReadInstalledProductProperty(productCode, "VersionString"), version, StringComparison.Ordinal)
            || !string.Equals(ReadInstalledProductProperty(productCode, "Publisher"), ExpectedPublisher, StringComparison.Ordinal)
            || !Guid.TryParse(ReadInstalledProductProperty(productCode, "PackageCode"), out registeredPackage)
            || !Guid.TryParseExact(expectedPackageCode, "B", out expectedPackage)
            || registeredPackage != expectedPackage)
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
    }

    private static string ReadInstalledProductProperty(string productCode, string property)
    {
        var value = new StringBuilder(MsiPropertyBufferCapacity);
        uint length = (uint)MsiPropertyBufferCapacity;
        // 20-24 identify API failures, 25-29 identify invalid values.
        int propertyIndex = property == "State" ? 0 : property == "InstalledProductName" ? 1
            : property == "VersionString" ? 2 : property == "Publisher" ? 3 : 4;
        CheckPhase(20 + propertyIndex);
        uint result = MsiGetProductInfoExW(productCode, null, UserUnmanagedContext, property, value, ref length);
        CheckResult(result);
        if (result != MsiErrorSuccess || length >= (uint)MsiPropertyBufferCapacity
            || length != (uint)value.Length)
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
        CheckPhase(25 + propertyIndex);
        return value.ToString();
    }

    private static string ReadSourceListPackageName(string productCode)
    {
        var value = new StringBuilder(MsiPropertyBufferCapacity);
        uint length = (uint)MsiPropertyBufferCapacity;
        CheckPhase(60);
        uint result = MsiSourceListGetInfoW(productCode, null, UserUnmanagedContext,
            MsiSourceListProduct, "PackageName", value, ref length);
        CheckResult(result);
        if (result != MsiErrorSuccess || length >= (uint)MsiPropertyBufferCapacity
            || length != (uint)value.Length)
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
        CheckPhase(61);
        return value.ToString();
    }

    // OpenAI-Codex_RegistrationAW: Classify only the fields needed for the existing rejection policy.
    private enum UninstallClass
    {
        NonTarget, Allowed, NoExpectedProduct, DifferentProduct, MachineScope
    }

    private static UninstallClass ClassifyUninstallRegistration(
        bool currentUser, string name, string displayName, string expectedProduct)
    {
        if (string.IsNullOrEmpty(displayName) ||
            !(string.Equals(displayName, "ShadowPlayer", StringComparison.OrdinalIgnoreCase) ||
              displayName.StartsWith("ShadowPlayer ", StringComparison.OrdinalIgnoreCase)))
        {
            return UninstallClass.NonTarget;
        }
        if (string.IsNullOrEmpty(expectedProduct)) { return UninstallClass.NoExpectedProduct; }
        if (!string.Equals(name, expectedProduct, StringComparison.OrdinalIgnoreCase))
        {
            return UninstallClass.DifferentProduct;
        }
        return currentUser ? UninstallClass.Allowed : UninstallClass.MachineScope;
    }

    // OpenAI-Codex_RegistrationAX: An ARP entry is not proof of MSI installation scope.
    private static bool TryGetPinnedArpIdentity(string code, out string name, out string version)
    {
        name = null;
        version = null;
        if (string.Equals(code, CurrentProductCode, StringComparison.OrdinalIgnoreCase))
        {
            name = "ShadowPlayer";
            version = CurrentProductVersion;
        }
        else if (string.Equals(code, "{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}", StringComparison.OrdinalIgnoreCase))
        {
            name = "ShadowPlayer 1.0.0 Public Beta";
            version = "1.0.0";
        }
        else if (string.Equals(code, "{88286D65-1B19-4DE5-9623-CD172180311A}", StringComparison.OrdinalIgnoreCase))
        {
            name = "ShadowPlayer";
            version = "1.0.1";
        }
        else if (string.Equals(code, "{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}", StringComparison.OrdinalIgnoreCase))
        {
            name = "ShadowPlayer";
            version = "1.1.0";
        }
        return name != null;
    }

    // OpenAI-Codex_SourceCode01: Accept only canonical braced GUIDs, regardless of letter case.
    private static bool SameProductCode(string left, string right)
    {
        Guid a;
        Guid b;
        return left != null && right != null && left.Length == 38 && right.Length == 38
            && Guid.TryParseExact(left, "B", out a) && a != Guid.Empty
            && Guid.TryParseExact(right, "B", out b) && b != Guid.Empty
            && string.Equals(left, a.ToString("B"), StringComparison.OrdinalIgnoreCase)
            && string.Equals(right, b.ToString("B"), StringComparison.OrdinalIgnoreCase)
            && string.Equals(a.ToString("B"), b.ToString("B"), StringComparison.OrdinalIgnoreCase);
    }

    private static bool ClassifyPinnedArp(bool windowsInstaller, string keyName, string displayName,
        string displayVersion, string publisher, string expectedCode, string expectedName, string expectedVersion)
    {
        return windowsInstaller && !string.IsNullOrEmpty(expectedName) && !string.IsNullOrEmpty(expectedVersion)
            && SameProductCode(keyName, expectedCode)
            && string.Equals(displayName, expectedName, StringComparison.Ordinal)
            && string.Equals(displayVersion, expectedVersion, StringComparison.Ordinal)
            && string.Equals(publisher, ExpectedPublisher, StringComparison.Ordinal);
    }

    // OpenAI-Codex_RegistrationAX: Diagnose only fixed field categories after a failed comparison.
    private static int PinnedArpFailurePhase(bool windowsInstaller, string keyName, string displayName,
        string displayVersion, string publisher, string expectedCode, string expectedName, string expectedVersion)
    {
        if (string.IsNullOrEmpty(expectedName) || string.IsNullOrEmpty(expectedVersion)) { return 16; }
        if (!windowsInstaller) { return 34; }
        if (!SameProductCode(keyName, expectedCode)) { return 35; }
        if (!string.Equals(displayName, expectedName, StringComparison.Ordinal)) { return 36; }
        if (!string.Equals(displayVersion, expectedVersion, StringComparison.Ordinal)) { return 37; }
        if (!string.Equals(publisher, ExpectedPublisher, StringComparison.Ordinal)) { return 38; }
        return 16;
    }

    private static string ReadArpString(Microsoft.Win32.RegistryKey entry, string name)
    {
        object value = entry.GetValue(name, null, Microsoft.Win32.RegistryValueOptions.DoNotExpandEnvironmentNames);
        return value is string && entry.GetValueKind(name) == Microsoft.Win32.RegistryValueKind.String
            ? (string)value : null;
    }

    private static bool IsArpWindowsInstaller(Microsoft.Win32.RegistryKey entry)
    {
        object value = entry.GetValue("WindowsInstaller", null, Microsoft.Win32.RegistryValueOptions.DoNotExpandEnvironmentNames);
        return value is int && (int)value == 1
            && entry.GetValueKind("WindowsInstaller") == Microsoft.Win32.RegistryValueKind.DWord;
    }

    private sealed class ProductContext
    {
        public readonly uint Result;
        public readonly uint Context;
        public readonly string Product;
        public readonly string Sid;

        public ProductContext(uint result, uint context, string product, string sid)
        {
            Result = result;
            Context = context;
            Product = product;
            Sid = sid;
        }
    }

    private static ProductContext QueryProductContext(string productCode, string userSid, uint context, uint index)
    {
        var product = new StringBuilder(ProductCodeBufferCapacity);
        var sid = new StringBuilder(256);
        uint sidLength = (uint)sid.Capacity;
        uint foundContext;
        uint result = MsiEnumProductsExW(productCode, userSid, context, index,
            product, out foundContext, sid, ref sidLength);
        CheckResult(result);
        if (result == MsiErrorSuccess &&
            (product.Length != 38 || sidLength >= (uint)sid.Capacity || sidLength != (uint)sid.Length))
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
        return new ProductContext(result, foundContext, product.ToString(), sid.ToString());
    }

    private static bool IsCurrentUserUnmanaged(uint context, string product, string expectedProduct,
        string sid, string currentSid)
    {
        return context == UserUnmanagedContext
            && !string.IsNullOrEmpty(expectedProduct) && !string.IsNullOrEmpty(currentSid)
            && string.Equals(product, expectedProduct, StringComparison.OrdinalIgnoreCase)
            && string.Equals(sid, currentSid, StringComparison.Ordinal);
    }

    private static bool IsExclusiveUserUnmanaged(uint machineResult, uint firstResult, uint secondResult,
        uint context, string product, string expectedProduct, string sid, string currentSid)
    {
        return machineResult == MsiErrorNoMoreItems && firstResult == MsiErrorSuccess
            && secondResult == MsiErrorNoMoreItems
            && IsCurrentUserUnmanaged(context, product, expectedProduct, sid, currentSid);
    }

    private static void VerifyExclusiveUserUnmanaged(string productCode)
    {
        CheckPhase(17);
        string currentSid;
        using (System.Security.Principal.WindowsIdentity identity = System.Security.Principal.WindowsIdentity.GetCurrent())
        {
            if (identity == null || identity.User == null || string.IsNullOrEmpty(identity.User.Value))
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
            currentSid = identity.User.Value;
        }
        // Machine context requires a null SID. Never infer absence from a per-user query.
        CheckPhase(18);
        ProductContext machine = QueryProductContext(productCode, null, 4, 0);
        if (machine.Result != MsiErrorNoMoreItems)
        {
            if (machine.Result == MsiErrorSuccess) { CheckPhase(19); }
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
        // All-user enumeration can require administrator access. Failure remains fatal.
        CheckPhase(30);
        ProductContext first = QueryProductContext(productCode, "S-1-1-0", 3, 0);
        if (first.Result != MsiErrorSuccess)
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
        CheckPhase(31);
        if (!IsCurrentUserUnmanaged(first.Context, first.Product, productCode, first.Sid, currentSid))
        {
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
        CheckPhase(32);
        ProductContext second = QueryProductContext(productCode, "S-1-1-0", 3, 1);
        if (!IsExclusiveUserUnmanaged(machine.Result, first.Result, second.Result,
            first.Context, first.Product, productCode, first.Sid, currentSid))
        {
            if (second.Result == MsiErrorSuccess) { CheckPhase(33); }
            else if (second.Result == MsiErrorNoMoreItems) { CheckPhase(31); }
            throw new InvalidOperationException(RelatedProductFailureMessage);
        }
    }

    // OpenAI-Codex_RegistrationAW: Unreadable registrations remain fatal.
    private static void VerifyUninstallRegistrations(string expectedProduct)
    {
        CheckPhase(12);
        foreach (Microsoft.Win32.RegistryHive hive in new[] {
            Microsoft.Win32.RegistryHive.CurrentUser, Microsoft.Win32.RegistryHive.LocalMachine })
        {
            foreach (Microsoft.Win32.RegistryView view in new[] {
                Microsoft.Win32.RegistryView.Registry64, Microsoft.Win32.RegistryView.Registry32 })
            {
                // Groups of five: HKCU64, HKCU32, HKLM64, HKLM32.
                int phase = 80 + (hive == Microsoft.Win32.RegistryHive.CurrentUser ? 0 : 10)
                    + (view == Microsoft.Win32.RegistryView.Registry64 ? 0 : 5);
                CheckPhase(phase);
                using (Microsoft.Win32.RegistryKey root = Microsoft.Win32.RegistryKey.OpenBaseKey(hive, view))
                using (Microsoft.Win32.RegistryKey uninstall = root.OpenSubKey(
                    @"Software\Microsoft\Windows\CurrentVersion\Uninstall",
                    Microsoft.Win32.RegistryKeyPermissionCheck.ReadSubTree,
                    System.Security.AccessControl.RegistryRights.EnumerateSubKeys | System.Security.AccessControl.RegistryRights.QueryValues))
                {
                    if (uninstall == null) { continue; }
                    foreach (string name in uninstall.GetSubKeyNames())
                    {
                        CheckPhase(phase);
                        using (Microsoft.Win32.RegistryKey entry = uninstall.OpenSubKey(name,
                            Microsoft.Win32.RegistryKeyPermissionCheck.ReadSubTree,
                            System.Security.AccessControl.RegistryRights.QueryValues))
                        {
                            if (entry == null)
                            {
                                CheckPhase(phase + 1);
                                throw new InvalidOperationException(RelatedProductFailureMessage);
                            }
                            string displayName = entry.GetValue("DisplayName", null,
                                Microsoft.Win32.RegistryValueOptions.DoNotExpandEnvironmentNames) as string;
                            UninstallClass classification = ClassifyUninstallRegistration(
                                hive == Microsoft.Win32.RegistryHive.CurrentUser, name, displayName, expectedProduct);
                            string pinnedName;
                            string pinnedVersion;
                            bool pinnedKey = TryGetPinnedArpIdentity(name, out pinnedName, out pinnedVersion);
                            bool expectedKey = SameProductCode(name, expectedProduct);
                            if (pinnedKey && !expectedKey)
                            {
                                CheckPhase(phase + (string.IsNullOrEmpty(expectedProduct) ? 2 : 3));
                                throw new InvalidOperationException(RelatedProductFailureMessage);
                            }
                            if (hive == Microsoft.Win32.RegistryHive.LocalMachine && expectedKey)
                            {
                                CheckPhase(14);
                                if (!TryGetPinnedArpIdentity(expectedProduct, out pinnedName, out pinnedVersion))
                                {
                                    CheckPhase(16);
                                    throw new InvalidOperationException(RelatedProductFailureMessage);
                                }
                                CheckPhase(15);
                                bool installer = IsArpWindowsInstaller(entry);
                                string arpName = ReadArpString(entry, "DisplayName");
                                string arpVersion = ReadArpString(entry, "DisplayVersion");
                                string arpPublisher = ReadArpString(entry, "Publisher");
                                if (!ClassifyPinnedArp(installer, name, arpName, arpVersion, arpPublisher,
                                    expectedProduct, pinnedName, pinnedVersion))
                                {
                                    CheckPhase(PinnedArpFailurePhase(installer, name, arpName, arpVersion, arpPublisher,
                                        expectedProduct, pinnedName, pinnedVersion));
                                    throw new InvalidOperationException(RelatedProductFailureMessage);
                                }
                                VerifyExclusiveUserUnmanaged(expectedProduct);
                                continue;
                            }
                            if (expectedKey && classification == UninstallClass.NonTarget)
                            {
                                CheckPhase(phase + 3);
                                throw new InvalidOperationException(RelatedProductFailureMessage);
                            }
                            if (classification == UninstallClass.NonTarget || classification == UninstallClass.Allowed)
                            {
                                continue;
                            }
                            if (classification == UninstallClass.NoExpectedProduct) { CheckPhase(phase + 2); }
                            else if (classification == UninstallClass.DifferentProduct) { CheckPhase(phase + 3); }
                            else { CheckPhase(phase + 4); }
                            throw new InvalidOperationException(RelatedProductFailureMessage);
                        }
                    }
                }
            }
        }
    }

#if !FRESH_ONLY
    // OpenAI-Codex_BaselineIdentity: Check the registered marker and the fixed installed file separately.
    private const string LegacyExecutableFailureMessage =
        "The previous ShadowPlayer executable could not be verified. Keep the installation and data in place; do not continue with this upgrade.";

    [DllImport("msi.dll", EntryPoint = "MsiQueryComponentStateW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiQueryComponentStateW(
        string productCode, string userSid, uint context, string componentCode, out int state);

    private static void VerifyLegacyExecutable(RecoveryMsi legacy)
    {
        try
        {
            CheckPhase(40);
            Guid component;
            long expectedLength;
            if (!Guid.TryParseExact(legacy.ExecutableComponent, "B", out component) || component == Guid.Empty
                || !System.Text.RegularExpressions.Regex.IsMatch(legacy.ExecutableMarker, @"\AR_[0-9A-F]{32}\z")
                || !System.Text.RegularExpressions.Regex.IsMatch(legacy.ExecutableSha256, @"\A[0-9a-f]{64}\z")
                || !long.TryParse(legacy.ExecutableLength, System.Globalization.NumberStyles.None,
                    System.Globalization.CultureInfo.InvariantCulture, out expectedLength)
                || expectedLength <= 0 || expectedLength > 536870912L)
            {
                throw new InvalidDataException();
            }
            int state;
            CheckPhase(41);
            uint componentResult = MsiQueryComponentStateW(legacy.ProductCode, null, UserUnmanagedContext,
                legacy.ExecutableComponent, out state);
            CheckResult(componentResult);
            if (componentResult == MsiErrorSuccess) { CheckPhase(42); }
            if (componentResult != MsiErrorSuccess || state != 3)
            {
                throw new InvalidDataException();
            }
            CheckPhase(43);
            using (Microsoft.Win32.RegistryKey root = Microsoft.Win32.RegistryKey.OpenBaseKey(
                Microsoft.Win32.RegistryHive.CurrentUser, Microsoft.Win32.RegistryView.Registry64))
            using (Microsoft.Win32.RegistryKey key = root.OpenSubKey(
                @"Software\KingsleyHK0323\ShadowPlayer\1.0.0\Components", false))
            {
                if (key == null || key.GetValueKind(legacy.ExecutableMarker) != Microsoft.Win32.RegistryValueKind.String
                    || !string.Equals(key.GetValue(legacy.ExecutableMarker, null,
                        Microsoft.Win32.RegistryValueOptions.DoNotExpandEnvironmentNames) as string, "1", StringComparison.Ordinal))
                {
                    throw new InvalidDataException();
                }
            }
            CheckPhase(44);
            string local = Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData, Environment.SpecialFolderOption.DoNotVerify);
            if (string.IsNullOrEmpty(local) || !Path.IsPathRooted(local)) { throw new InvalidDataException(); }
            string executable = Path.GetFullPath(Path.Combine(local, "Programs", "ShadowPlayer", "ShadowPlayer.exe"));
            EnsureNoReparseAncestors(executable);
            CheckPhase(45);
            FileAttributes attributes = File.GetAttributes(executable);
            if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
            {
                throw new InvalidDataException();
            }
            // FileShare.Read permits the existing rollback fixture's read lock.
            CheckPhase(46);
            using (var stream = new FileStream(executable, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                RequireSingleSourceFile(stream);
                EnsureNoReparseAncestors(executable);
                CheckPhase(47);
                if (stream.Length != expectedLength
                    || !string.Equals(HashStream(stream), legacy.ExecutableSha256, StringComparison.Ordinal))
                {
                    throw new InvalidDataException();
                }
            }
        }
        catch (Exception) { throw new InvalidOperationException(LegacyExecutableFailureMessage); }
    }
#endif

    // OpenAI-Codex_RestoreSourceAZ: Direct MSI uses its pinned preflight resources.

    private static void WriteHostedSourceEvidence(RecoveryMsi legacy, FileStream sourceLock)
    {
        string evidence;
        if (legacy == null && sourceLock == null)
        {
            evidence = "SHADOWPLAYER_SETUP_SOURCE_READY=FRESH\n";
        }
#if !FRESH_ONLY
        else if (sourceLock != null && object.ReferenceEquals(legacy, Legacy100))
        {
            evidence = "SHADOWPLAYER_SETUP_SOURCE_READY=LEGACY100\n";
        }
        else if (sourceLock != null && object.ReferenceEquals(legacy, Legacy101))
        {
            evidence = "SHADOWPLAYER_SETUP_SOURCE_READY=LEGACY101\n";
        }
        else if (sourceLock != null && object.ReferenceEquals(legacy, Legacy110))
        {
            evidence = "SHADOWPLAYER_SETUP_SOURCE_READY=LEGACY110\n";
        }
#endif
        else
        {
            return;
        }

        try
        {
            IntPtr handle = GetStdHandle(StandardOutputHandle);
            if (handle == IntPtr.Zero || handle == new IntPtr(-1) || GetFileType(handle) != FileTypePipe)
            {
                return;
            }

            // Use the inherited pipe directly so the WinExe needs no console or output encoding.
            byte[] bytes = Encoding.ASCII.GetBytes(evidence);
            uint written;
            if (!WriteFile(handle, bytes, (uint)bytes.Length, out written, IntPtr.Zero)
                || written != (uint)bytes.Length)
            {
                return;
            }
        }
        catch (Exception)
        {
            // The test verifies missing evidence. Output errors must not interrupt installation.
        }
    }

#if !FRESH_ONLY
    private static FileStream RestoreLegacyInstallerSourceIfNeeded(RecoveryMsi legacy, string currentMsiPath)
    {
        if (legacy == null) { return null; }
        try
        {
            // Open only the exact registered local source. Access errors and mismatches are fatal.
            CheckPhase(75);
            FileStream existing = OpenRegisteredLegacySource(legacy);
#if MSI_PREFLIGHT
            if (existing != null) { return existing; }
#else
            // OpenAI-Codex_RestoreSourceAZ: Setup always locks the stable restored source.
            if (existing != null) { existing.Dispose(); }
#endif
            if (SelectRecoveryMsi() != legacy)
            {
                throw new InvalidOperationException(RelatedProductFailureMessage);
            }
            string sourcePath;
            using (Stream resource = OpenRecoveryMsiResource(legacy, currentMsiPath))
            {
                sourcePath = StoreVerifiedMsiSource(
                    resource, legacy.FileName, legacy.Sha256, legacy.Length, LegacyMsiSourceFailureMessage);
            }

            CheckPhase(76);
            FileStream sourceLock = OpenVerifiedMsiSource(
                sourcePath, legacy.Length, legacy.Sha256, LegacyMsiSourceFailureMessage);
            try
            {
                EnsureNoReparseAncestors(sourcePath);
                CheckPhase(77);
                if (SelectRecoveryMsi() != legacy)
                {
                    throw new InvalidOperationException(RelatedProductFailureMessage);
                }

                string sourceDirectory = Path.GetDirectoryName(sourcePath);
                CheckPhase(78);
                uint result = MsiSourceListAddSourceExW(legacy.ProductCode, null, UserUnmanagedContext,
                    MsiSourceTypeNetwork | MsiSourceListProduct, sourceDirectory, MsiSourceIndex);
                CheckResult(result);
                if (result != MsiErrorSuccess)
                {
                    throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
                }

                CheckPhase(79);
                VerifyRegisteredSource(legacy, sourceDirectory);
                EnsureNoReparseAncestors(sourcePath);
                return sourceLock;
            }
            catch
            {
                try { sourceLock.Dispose(); }
                catch { }
                throw;
            }
        }
        catch (Exception)
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
    }

    private static FileStream OpenRegisteredLegacySource(RecoveryMsi legacy)
    {
        var directory = new StringBuilder(32768);
        uint length = (uint)directory.Capacity;
        uint result = MsiSourceListEnumSourcesW(legacy.ProductCode, null, UserUnmanagedContext,
            MsiSourceTypeNetwork | MsiSourceListProduct, 0, directory, ref length);
        CheckResult(result);
        if (result != MsiErrorSuccess || length >= (uint)directory.Capacity
            || length != (uint)directory.Length || !Path.IsPathRooted(directory.ToString()))
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
        string registered = directory.ToString().TrimEnd('\\');
        string sourceDirectory = Path.GetFullPath(registered);
        string drive = Path.GetPathRoot(sourceDirectory);
        if (!string.Equals(registered, sourceDirectory, StringComparison.OrdinalIgnoreCase)
            || drive == null || drive.Length != 3 || drive[1] != ':'
            || new DriveInfo(drive).DriveType != DriveType.Fixed)
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
        VerifyRegisteredSource(legacy, sourceDirectory);
        string path = Path.Combine(sourceDirectory, legacy.FileName);
        EnsureNoReparseAncestors(path);
        try
        {
            FileAttributes attributes = File.GetAttributes(path);
            if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
            {
                throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
            }
        }
        catch (FileNotFoundException) { return null; }
        catch (DirectoryNotFoundException) { return null; }

        return OpenVerifiedMsiSource(path, legacy.Length, legacy.Sha256, LegacyMsiSourceFailureMessage);
    }

    private static Stream OpenRecoveryMsiResource(RecoveryMsi legacy, string currentMsiPath)
    {
#if MSI_PREFLIGHT
        return Assembly.GetExecutingAssembly().GetManifestResourceStream(legacy.ResourceName);
#else
        return ReadPinnedPreflightResource(legacy, currentMsiPath);
#endif
    }

#if !MSI_PREFLIGHT
    // OpenAI-Codex_RestoreSourceAZ: Read the pinned PE as data, never load or execute it.
    private const string RecoveryPreflightSha256 = "@@RECOVERY_PREFLIGHT_SHA256@@";
    private const string RecoveryPreflightBytes = "@@RECOVERY_PREFLIGHT_BYTES@@";
    private const string Legacy100Offset = "@@LEGACY100_RESOURCE_OFFSET@@";
    private const string Legacy101Offset = "@@LEGACY101_RESOURCE_OFFSET@@";
    private const string Legacy110Offset = "@@LEGACY110_RESOURCE_OFFSET@@";

    [DllImport("msi.dll", EntryPoint = "MsiOpenDatabaseW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiOpenDatabaseW(string path, IntPtr persist, out uint database);

    [DllImport("msi.dll", EntryPoint = "MsiDatabaseOpenViewW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiDatabaseOpenViewW(uint database, string query, out uint view);

    [DllImport("msi.dll", ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiViewExecute(uint view, uint record);

    [DllImport("msi.dll", ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiViewFetch(uint view, out uint record);

    [DllImport("msi.dll", ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiRecordDataSize(uint record, uint field);

    [DllImport("msi.dll", ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiRecordReadStream(uint record, uint field, [Out] byte[] buffer, ref uint count);

    [DllImport("msi.dll", ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiCloseHandle(uint handle);

    private static Stream ReadPinnedPreflightResource(RecoveryMsi legacy, string currentMsiPath)
    {
        long size;
        long offset;
        string offsetText = object.ReferenceEquals(legacy, Legacy100) ? Legacy100Offset
            : object.ReferenceEquals(legacy, Legacy101) ? Legacy101Offset
            : object.ReferenceEquals(legacy, Legacy110) ? Legacy110Offset : null;
        if (string.IsNullOrEmpty(currentMsiPath) || offsetText == null
            || !long.TryParse(RecoveryPreflightBytes, System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out size)
            || !long.TryParse(offsetText, System.Globalization.NumberStyles.None,
                System.Globalization.CultureInfo.InvariantCulture, out offset)
            || size <= 0 || size > 268435456L || legacy.Length <= 0 || legacy.Length > 67108864L
            || offset < 4 || offset > size || legacy.Length > size - offset
            || !System.Text.RegularExpressions.Regex.IsMatch(RecoveryPreflightSha256, @"\A[0-9a-f]{64}\z"))
        {
            throw new InvalidDataException(LegacyMsiSourceFailureMessage);
        }

        uint database = 0, view = 0, record = 0, extra = 0;
        byte[] selected = new byte[checked((int)legacy.Length + 4)];
        try
        {
            CheckPhase(80);
            uint result = MsiOpenDatabaseW(currentMsiPath, IntPtr.Zero, out database);
            CheckResult(result);
            if (result != MsiErrorSuccess || database == 0) { throw new InvalidDataException(); }
            result = MsiDatabaseOpenViewW(database,
                "SELECT `Data` FROM `Binary` WHERE `Name`='ShadowPlayerPreflight'", out view);
            CheckResult(result);
            if (result != MsiErrorSuccess || view == 0) { throw new InvalidDataException(); }
            result = MsiViewExecute(view, 0);
            CheckResult(result);
            if (result != MsiErrorSuccess) { throw new InvalidDataException(); }
            result = MsiViewFetch(view, out record);
            CheckResult(result);
            if (result != MsiErrorSuccess || record == 0 || MsiRecordDataSize(record, 1) != (uint)size)
            {
                throw new InvalidDataException();
            }

            byte[] buffer = new byte[65536];
            long position = 0;
            long start = offset - 4;
            long end = offset + legacy.Length;
            using (var sha = SHA256.Create())
            {
                while (position < size)
                {
                    uint count = (uint)Math.Min((long)buffer.Length, size - position);
                    result = MsiRecordReadStream(record, 1, buffer, ref count);
                    CheckResult(result);
                    if (result != MsiErrorSuccess || count == 0 || count > buffer.Length
                        || count > size - position) { throw new InvalidDataException(); }
                    sha.TransformBlock(buffer, 0, (int)count, buffer, 0);
                    long copyStart = Math.Max(position, start);
                    long copyEnd = Math.Min(position + count, end);
                    if (copyEnd > copyStart)
                    {
                        Buffer.BlockCopy(buffer, (int)(copyStart - position), selected,
                            (int)(copyStart - start), (int)(copyEnd - copyStart));
                    }
                    position += count;
                }
                sha.TransformFinalBlock(new byte[0], 0, 0);
                if (!string.Equals(ToLowerHex(sha.Hash, 0, sha.Hash.Length),
                    RecoveryPreflightSha256, StringComparison.Ordinal)) { throw new InvalidDataException(); }
            }
            uint eof = 1;
            result = MsiRecordReadStream(record, 1, buffer, ref eof);
            CheckResult(result);
            if (result != MsiErrorSuccess || eof != 0 || BitConverter.ToUInt32(selected, 0) != legacy.Length)
            {
                throw new InvalidDataException();
            }
            result = MsiViewFetch(view, out extra);
            CheckResult(result);
            if (result != MsiErrorNoMoreItems || extra != 0) { throw new InvalidDataException(); }
            var stream = new MemoryStream(selected, 4, (int)legacy.Length, false);
            if (!string.Equals(HashStream(stream), legacy.Sha256, StringComparison.Ordinal))
            {
                stream.Dispose();
                throw new InvalidDataException();
            }
            return stream;
        }
        finally
        {
            if (extra != 0) { MsiCloseHandle(extra); }
            if (record != 0) { MsiCloseHandle(record); }
            if (view != 0) { MsiCloseHandle(view); }
            if (database != 0) { MsiCloseHandle(database); }
        }
    }
#endif
#endif

    private static void VerifyRegisteredSource(RecoveryMsi legacy, string sourceDirectory)
    {
        var registeredSource = new StringBuilder(32768);
        uint length = (uint)registeredSource.Capacity;
        CheckPhase(63);
        uint result = MsiSourceListEnumSourcesW(legacy.ProductCode, null, UserUnmanagedContext,
            MsiSourceTypeNetwork | MsiSourceListProduct, 0, registeredSource, ref length);
        CheckResult(result);
        if (result != MsiErrorSuccess || length >= (uint)registeredSource.Capacity
            || length != (uint)registeredSource.Length
            || !string.Equals(registeredSource.ToString().TrimEnd('\\'), sourceDirectory, StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
        string packageName = ReadSourceListPackageName(legacy.ProductCode);
        CheckPhase(64);
        if (!string.Equals(packageName, legacy.FileName, StringComparison.Ordinal))
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
    }

    private static string StoreVerifiedMsiSource(Stream source, string fileName, string expectedHash,
                                                  long expectedLength, string failureMessage)
    {
        try
        {
            if (source == null || !source.CanRead || !source.CanSeek
                || expectedLength <= 0 || expectedLength > 1500000000L
                || source.Length != expectedLength
                || string.IsNullOrEmpty(fileName)
                || !string.Equals(Path.GetFileName(fileName), fileName, StringComparison.Ordinal)
                || string.IsNullOrEmpty(expectedHash) || expectedHash.Length != 64)
            {
                throw new InvalidDataException(failureMessage);
            }
            for (int index = 0; index < expectedHash.Length; index++)
            {
                char character = expectedHash[index];
                if (!((character >= '0' && character <= '9')
                    || (character >= 'a' && character <= 'f')
                    || (character >= 'A' && character <= 'F')))
                {
                    throw new InvalidDataException(failureMessage);
                }
            }
            source.Position = 0;
            CheckPhase(51);
            if (!string.Equals(HashStream(source), expectedHash, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException(failureMessage);
            }
            source.Position = 0;

            CheckPhase(52);
            string localAppData = Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData, Environment.SpecialFolderOption.DoNotVerify);
            if (string.IsNullOrEmpty(localAppData))
            {
                throw new InvalidOperationException(failureMessage);
            }
            localAppData = Path.GetFullPath(localAppData);
            string driveRoot = Path.GetPathRoot(localAppData);
            if (driveRoot == null || driveRoot.Length != 3 || driveRoot[1] != ':' || driveRoot[2] != '\\'
                || new DriveInfo(driveRoot).DriveType != DriveType.Fixed)
            {
                throw new InvalidOperationException(failureMessage);
            }
            string hashDirectory = Path.Combine(
                localAppData, "KingsleyHK0323", "ShadowPlayer", "InstallerSources",
                expectedHash.ToLowerInvariant());
            EnsureNoReparseAncestors(hashDirectory);
            Directory.CreateDirectory(hashDirectory);
            EnsureNoReparseAncestors(hashDirectory);

            string destination = Path.Combine(hashDirectory, fileName);
            EnsureNoReparseAncestors(destination);
            CheckPhase(53);
            if (File.Exists(destination))
            {
                using (FileStream verifiedExisting = OpenVerifiedMsiSource(
                    destination, expectedLength, expectedHash, failureMessage))
                {
                }
                return destination;
            }

            CheckPhase(54);
            string stagingPath = Path.Combine(
                hashDirectory, ".installer-source-" + Guid.NewGuid().ToString("N") + ".tmp");
            EnsureNoReparseAncestors(stagingPath);
            source.Position = 0;
            using (FileStream output = new FileStream(
                stagingPath, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                CopyStreamExactly(source, output, expectedLength);
                output.Flush(true);
            }

            using (FileStream verifiedStaging = OpenVerifiedMsiSource(
                stagingPath, expectedLength, expectedHash, failureMessage))
            {
            }
            try
            {
                CheckPhase(55);
                File.Move(stagingPath, destination);
            }
            catch (IOException)
            {
                if (!File.Exists(destination))
                {
                    throw;
                }
            }

            EnsureNoReparseAncestors(destination);
            CheckPhase(56);
            using (FileStream verifiedCreated = OpenVerifiedMsiSource(
                destination, expectedLength, expectedHash, failureMessage))
            {
            }
            return destination;
        }
        catch
        {
            throw new InvalidOperationException(failureMessage);
        }
    }

    // OpenAI-Codex_RestoreSourceAZ: Reject linked or non-file sources on the opened handle.
    [StructLayout(LayoutKind.Sequential)]
    private struct SourceFileInformation
    {
        public uint Attributes;
        public System.Runtime.InteropServices.ComTypes.FILETIME CreationTime;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastAccessTime;
        public System.Runtime.InteropServices.ComTypes.FILETIME LastWriteTime;
        public uint VolumeSerialNumber;
        public uint FileSizeHigh;
        public uint FileSizeLow;
        public uint NumberOfLinks;
        public uint FileIndexHigh;
        public uint FileIndexLow;
    }

    [DllImport("kernel32.dll", ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetFileInformationByHandle(
        Microsoft.Win32.SafeHandles.SafeFileHandle handle, out SourceFileInformation information);

    private static void RequireSingleSourceFile(FileStream stream)
    {
        SourceFileInformation information;
        if (!GetFileInformationByHandle(stream.SafeFileHandle, out information)
            || information.NumberOfLinks != 1
            || (information.Attributes & (uint)(FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
        {
            throw new InvalidDataException(LegacyMsiSourceFailureMessage);
        }
    }

    private static FileStream OpenVerifiedMsiSource(string path, long expectedLength,
                                                     string expectedHash, string failureMessage)
    {
        FileStream source = null;
        try
        {
            if (expectedLength <= 0 || expectedLength > 1500000000L
                || string.IsNullOrEmpty(expectedHash) || expectedHash.Length != 64)
            {
                throw new InvalidDataException(failureMessage);
            }
            EnsureNoReparseAncestors(path);
            source = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            RequireSingleSourceFile(source);
            if (source.Length != expectedLength
                || !string.Equals(HashStream(source), expectedHash, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException(failureMessage);
            }
            EnsureNoReparseAncestors(path);
            RequireSingleSourceFile(source);
            source.Position = 0;
            return source;
        }
        catch
        {
            if (source != null)
            {
                try { source.Dispose(); }
                catch { }
            }
            throw new InvalidOperationException(failureMessage);
        }
    }

    private static void CopyStreamExactly(Stream source, Stream destination, long expectedLength)
    {
        byte[] buffer = new byte[65536];
        long remaining = expectedLength;
        while (remaining > 0)
        {
            int requested = (int)Math.Min((long)buffer.Length, remaining);
            int count = source.Read(buffer, 0, requested);
            if (count <= 0)
            {
                throw new EndOfStreamException();
            }
            destination.Write(buffer, 0, count);
            remaining -= count;
        }
        if (source.ReadByte() != -1)
        {
            throw new InvalidDataException();
        }
    }

    private static string CreateInstallerLogPath()
    {
        string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrEmpty(localAppData))
        {
            throw new InvalidOperationException("The current user's local application data folder is unavailable.");
        }
        EnsureNoReparseAncestors(localAppData);
        string logDirectory = Path.Combine(localAppData, "KingsleyHK0323", "ShadowPlayer", "InstallerLogs");
        EnsureNoReparseAncestors(logDirectory);
        Directory.CreateDirectory(logDirectory);
        EnsureNoReparseAncestors(logDirectory);
        string fileName = "Setup-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N") + ".msi.log";
        return Path.Combine(logDirectory, fileName);
    }

    private static string CreateUniqueDirectory(string parent, string prefix)
    {
        string fullParent = Path.GetFullPath(parent);
        EnsureNoReparseAncestors(fullParent);
        for (int attempt = 0; attempt < 8; attempt++)
        {
            string candidate = Path.Combine(fullParent, prefix + Guid.NewGuid().ToString("N"));
            if (CreateDirectoryW(candidate, IntPtr.Zero))
            {
                EnsureNoReparseAncestors(candidate);
                return candidate;
            }
            int error = Marshal.GetLastWin32Error();
            if (error != 183)
            {
                throw new IOException("A private temporary directory could not be created (Win32 " + error.ToString() + ").");
            }
        }
        throw new IOException("A unique private temporary directory could not be allocated.");
    }

    private static void EnsureNoReparseAncestors(string path)
    {
        string fullPath = Path.GetFullPath(path);
        FileAttributes leafAttributes = 0;
        bool leafExists = true;
        try
        {
            leafAttributes = File.GetAttributes(fullPath);
        }
        catch (FileNotFoundException)
        {
            leafExists = false;
        }
        catch (DirectoryNotFoundException)
        {
            leafExists = false;
        }
        if (leafExists && (leafAttributes & FileAttributes.ReparsePoint) != 0)
        {
            throw new IOException("A reparse point was found in a temporary or log path.");
        }

        string directoryPath = leafExists && (leafAttributes & FileAttributes.Directory) != 0
            ? fullPath
            : Path.GetDirectoryName(fullPath);
        DirectoryInfo cursor = string.IsNullOrEmpty(directoryPath) ? null : new DirectoryInfo(directoryPath);
        while (cursor != null)
        {
            try
            {
                FileAttributes attributes = File.GetAttributes(cursor.FullName);
                if ((attributes & FileAttributes.ReparsePoint) != 0)
                {
                    throw new IOException("A reparse point was found in a temporary or log path.");
                }
            }
            catch (FileNotFoundException)
            {
            }
            catch (DirectoryNotFoundException)
            {
            }
            cursor = cursor.Parent;
        }
    }

    private static void SetMinimalChildEnvironment(ProcessStartInfo startInfo, string temporaryDirectory)
    {
        var environment = startInfo.EnvironmentVariables;
        environment.Clear();
        string[] allowedNames =
        {
            "ALLUSERSPROFILE", "APPDATA", "COMSPEC", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA", "LOGONSERVER",
            "NUMBER_OF_PROCESSORS", "OS", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "PROCESSOR_LEVEL",
            "PROCESSOR_REVISION", "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "PUBLIC", "SystemDrive",
            "USERDOMAIN", "USERDNSDOMAIN", "USERNAME", "USERPROFILE", "WINDIR", "PATHEXT"
        };
        foreach (string name in allowedNames)
        {
            string value = Environment.GetEnvironmentVariable(name);
            if (!string.IsNullOrWhiteSpace(value))
            {
                environment[name] = value;
            }
        }

        string windowsDirectory = Environment.GetFolderPath(Environment.SpecialFolder.Windows);
        string systemDirectory = Environment.GetFolderPath(Environment.SpecialFolder.System);
        if (string.IsNullOrWhiteSpace(windowsDirectory) || string.IsNullOrWhiteSpace(systemDirectory))
        {
            throw new InvalidOperationException("The Windows system directories are unavailable.");
        }
        environment["SystemRoot"] = windowsDirectory;
        environment["WINDIR"] = windowsDirectory;
        environment["PATH"] = systemDirectory + Path.PathSeparator + windowsDirectory;
        environment["TEMP"] = temporaryDirectory;
        environment["TMP"] = temporaryDirectory;
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }

    private static string HashFile(string path)
    {
        using (var stream = File.OpenRead(path))
        using (var sha = SHA256.Create())
        {
            byte[] hash = sha.ComputeHash(stream);
            return ToLowerHex(hash, 0, hash.Length);
        }
    }

    private static string HashStream(Stream stream)
    {
        long originalPosition = stream.Position;
        stream.Position = 0;
        using (var sha = SHA256.Create())
        {
            byte[] hash = sha.ComputeHash(stream);
            stream.Position = originalPosition;
            return ToLowerHex(hash, 0, hash.Length);
        }
    }

    private static string ToLowerHex(byte[] bytes, int offset, int count)
    {
        var builder = new StringBuilder(count * 2);
        for (int index = 0; index < count; index++)
        {
            builder.Append(bytes[offset + index].ToString("x2"));
        }
        return builder.ToString();
    }

    private static void ReadExactly(Stream stream, byte[] buffer, int offset, int count)
    {
        while (count > 0)
        {
            int read = stream.Read(buffer, offset, count);
            if (read <= 0)
            {
                throw new EndOfStreamException("The Setup EXE footer is incomplete.");
            }
            offset += read;
            count -= read;
        }
    }

    private static void ShowMessage(string text, string caption, MessageBoxIcon icon, bool silent = false)
    {
        if (!silent)
        {
            MessageBox.Show(text, caption, MessageBoxButtons.OK, icon);
        }
    }
}
