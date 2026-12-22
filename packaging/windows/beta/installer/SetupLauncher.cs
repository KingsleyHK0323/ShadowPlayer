// OpenAI-Codex
using System;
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
[assembly: AssemblyVersion("1.0.1.0")]
[assembly: AssemblyFileVersion("1.0.1.0")]
[assembly: AssemblyInformationalVersion("1.0.1.0")]

internal static class SetupLauncher
{
    private const string ExpectedMsiSha256 = "@@EMBEDDED_MSI_SHA256@@";
    private const string FooterMagic = "SPSETUPMSI000001";
    private const int FooterSize = 56;
    private const int SilentArgumentError = 87;
    private const int SetupFailure = 2;
    private const int UnsupportedOperatingSystem = 50;
    private const string LegacyProductCode = "{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}";
    private const string LegacyMsiFileName = "ShadowPlayer_1.0.0_x64_en-US.msi";
    private const string LegacyMsiResourceName = "ShadowPlayer.Legacy100.msi";
    private const string LegacyMsiSha256 = "bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35";
    private const long LegacyMsiLength = 27602944L;
    private const uint UserUnmanagedContext = 2;
    private const uint MsiErrorSuccess = 0;
    private const uint MsiErrorUnknownProduct = 1605;
    private const uint MsiSourceListProduct = 0;
    private const uint MsiSourceTypeNetwork = 1;
    private const uint MsiSourceIndex = 1;
    private const int MsiPropertyBufferCapacity = 256;
    private const string CurrentMsiSourceFailureMessage =
        "Setup could not verify its installer source. Keep the existing ShadowPlayer installation and data in place and contact support before retrying.";
    private const string LegacyMsiSourceFailureMessage =
        "Setup could not verify or restore the previous installer source. Keep the existing ShadowPlayer installation and data in place and contact support before retrying.";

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

    [DllImport("msi.dll", EntryPoint = "MsiGetProductInfoExW", CharSet = CharSet.Unicode, ExactSpelling = true)]
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    private static extern uint MsiGetProductInfoExW(
        string productCode,
        string userSid,
        uint context,
        string property,
        [Out] StringBuilder valueBuffer,
        ref uint valueLength);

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

    [STAThread]
    private static int Main(string[] args)
    {
        bool silent = args.Length == 1 && string.Equals(args[0], "--ci-silent", StringComparison.Ordinal);
        if (args.Length != 0 && !silent)
        {
            ShowMessage("Setup accepts no custom options. The only supported unattended option is --ci-silent.", "ShadowPlayer Setup", MessageBoxIcon.Error);
            return SilentArgumentError;
        }

        string logPath = null;
        string temporaryDirectory = null;
        string embeddedMsiPath = null;
        bool embeddedMsiVerified = false;
        string stableMsiPath = null;
        long stableMsiLength = 0L;
        FileStream stableMsiSourceLock = null;
        FileStream legacyMsiSourceLock = null;
        try
        {
            if (!Environment.Is64BitOperatingSystem || !IsWindows10OrLater())
            {
                ShowMessage("ShadowPlayer Snapshot v1.0.1 requires 64-bit Windows 10 or later.", "Unsupported Windows version", MessageBoxIcon.Error, silent); // OpenAI-Codex_SourceCode01
                return UnsupportedOperatingSystem;
            }

            string setupPath = Assembly.GetExecutingAssembly().Location;
            temporaryDirectory = CreateUniqueDirectory(Path.GetTempPath(), "ShadowPlayerSetup-");
            string msiPath = Path.Combine(temporaryDirectory, "ShadowPlayer_1.0.1_x64_en-US.msi");
            embeddedMsiPath = msiPath;
            ExtractAndVerifyEmbeddedMsi(setupPath, msiPath);
            embeddedMsiVerified = true;

            using (FileStream extractedMsi = new FileStream(msiPath, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                stableMsiLength = extractedMsi.Length;
                stableMsiPath = StoreVerifiedMsiSource(
                    extractedMsi, Path.GetFileName(msiPath), ExpectedMsiSha256,
                    stableMsiLength, CurrentMsiSourceFailureMessage);
            }
            stableMsiSourceLock = OpenVerifiedMsiSource(
                stableMsiPath, stableMsiLength, ExpectedMsiSha256,
                CurrentMsiSourceFailureMessage);
            legacyMsiSourceLock = RestoreLegacyInstallerSourceIfNeeded();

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
            }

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
        catch (Exception exception)
        {
            string message = "Setup could not continue. " + exception.Message;
            if (!string.IsNullOrEmpty(logPath))
            {
                message += Environment.NewLine + "Private local Windows Installer log: " + logPath;
            }
            ShowMessage(message, "ShadowPlayer Setup failed", MessageBoxIcon.Error, silent);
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

    private static FileStream RestoreLegacyInstallerSourceIfNeeded()
    {
        try
        {
            string state;
            uint stateResult = ReadLegacyProductProperty("State", out state);
            if (stateResult == MsiErrorUnknownProduct)
            {
                return null;
            }
            if (stateResult != MsiErrorSuccess || !string.Equals(state, "5", StringComparison.Ordinal))
            {
                throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
            }

            string productName;
            string version;
            string publisher;
            ReadLegacyProductProperty("InstalledProductName", out productName);
            ReadLegacyProductProperty("VersionString", out version);
            ReadLegacyProductProperty("Publisher", out publisher);
            string packageName = ReadLegacySourceListPackageName();
            if (!string.Equals(productName, "ShadowPlayer 1.0.0 Public Beta", StringComparison.Ordinal)
                || !string.Equals(version, "1.0.0", StringComparison.Ordinal)
                || !string.Equals(publisher, "KingsleyHK0323", StringComparison.Ordinal)
                || !string.Equals(packageName, LegacyMsiFileName, StringComparison.Ordinal))
            {
                throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
            }

            Stream legacyResource = Assembly.GetExecutingAssembly().GetManifestResourceStream(LegacyMsiResourceName);
            if (legacyResource == null)
            {
                throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
            }

            string legacySourcePath;
            using (legacyResource)
            {
                legacySourcePath = StoreVerifiedMsiSource(
                    legacyResource, LegacyMsiFileName, LegacyMsiSha256,
                    LegacyMsiLength, LegacyMsiSourceFailureMessage);
            }

            FileStream sourceLock = OpenVerifiedMsiSource(
                legacySourcePath, LegacyMsiLength, LegacyMsiSha256,
                LegacyMsiSourceFailureMessage);
            try
            {
                EnsureNoReparseAncestors(legacySourcePath);
                uint addResult = MsiSourceListAddSourceExW(
                    LegacyProductCode, null, UserUnmanagedContext,
                    MsiSourceTypeNetwork | MsiSourceListProduct, Path.GetDirectoryName(legacySourcePath),
                    MsiSourceIndex);
                if (addResult != MsiErrorSuccess)
                {
                    throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
                }
                EnsureNoReparseAncestors(legacySourcePath);
                return sourceLock;
            }
            catch
            {
                try { sourceLock.Dispose(); }
                catch { }
                throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
            }
        }
        catch
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
    }

    private static uint ReadLegacyProductProperty(string property, out string value)
    {
        value = null;
        if (!string.Equals(property, "State", StringComparison.Ordinal)
            && !string.Equals(property, "InstalledProductName", StringComparison.Ordinal)
            && !string.Equals(property, "VersionString", StringComparison.Ordinal)
            && !string.Equals(property, "Publisher", StringComparison.Ordinal))
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }

        try
        {
            StringBuilder valueBuffer = new StringBuilder(MsiPropertyBufferCapacity);
            uint valueLength = (uint)MsiPropertyBufferCapacity;
            uint result = MsiGetProductInfoExW(
                LegacyProductCode, null, UserUnmanagedContext, property,
                valueBuffer, ref valueLength);
            if (result == MsiErrorUnknownProduct)
            {
                return result;
            }
            if (result != MsiErrorSuccess
                || valueLength >= (uint)MsiPropertyBufferCapacity
                || valueLength != (uint)valueBuffer.Length)
            {
                throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
            }
            value = valueBuffer.ToString();
            return result;
        }
        catch
        {
            throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
        }
    }

    private static string ReadLegacySourceListPackageName()
    {
        try
        {
            StringBuilder valueBuffer = new StringBuilder(MsiPropertyBufferCapacity);
            uint valueLength = (uint)MsiPropertyBufferCapacity;
            uint result = MsiSourceListGetInfoW(
                LegacyProductCode, null, UserUnmanagedContext,
                MsiSourceListProduct, "PackageName", valueBuffer, ref valueLength);
            if (result != MsiErrorSuccess
                || valueLength >= (uint)MsiPropertyBufferCapacity
                || valueLength != (uint)valueBuffer.Length)
            {
                throw new InvalidOperationException(LegacyMsiSourceFailureMessage);
            }
            return valueBuffer.ToString();
        }
        catch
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
            if (!string.Equals(HashStream(source), expectedHash, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException(failureMessage);
            }
            source.Position = 0;

            string localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
            if (string.IsNullOrEmpty(localAppData))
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
            if (File.Exists(destination))
            {
                using (FileStream verifiedExisting = OpenVerifiedMsiSource(
                    destination, expectedLength, expectedHash, failureMessage))
                {
                }
                return destination;
            }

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
            if (source.Length != expectedLength
                || !string.Equals(HashStream(source), expectedHash, StringComparison.OrdinalIgnoreCase))
            {
                throw new InvalidDataException(failureMessage);
            }
            EnsureNoReparseAncestors(path);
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
