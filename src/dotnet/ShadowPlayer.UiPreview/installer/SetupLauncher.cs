using System;
using System.Diagnostics;
using System.IO;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Windows.Forms;

internal static class EmbeddedMsiIdentity
{
    internal const string ExpectedSha256 = "__GENERATED_MSI_SHA256__";
}

internal static class SetupLauncher
{
    private const string MsiResourceName = "ShadowPlayerInstaller.EmbeddedMsi";

    private static class NativeMethods
    {
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern bool CreateDirectory(string path, IntPtr securityAttributes);
    }

    [STAThread]
    private static int Main()
    {
        string temporaryDirectory = null;

        try
        {
            byte[] expectedHash = ParseExpectedHash();
            temporaryDirectory = CreatePrivateTemporaryDirectory();
            string msiPath = Path.Combine(temporaryDirectory, "ShadowPlayer.msi");
            WriteEmbeddedMsi(msiPath, expectedHash);

            string systemDirectory = Environment.GetFolderPath(Environment.SpecialFolder.System);
            string msiexecPath = Path.Combine(systemDirectory, "msiexec.exe");
            if (!File.Exists(msiexecPath))
            {
                throw new FileNotFoundException("Windows Installer could not be found.", msiexecPath);
            }

            ProcessStartInfo startInfo = new ProcessStartInfo();
            startInfo.FileName = msiexecPath;
            startInfo.Arguments = "/i " + QuoteArgument(msiPath);
            startInfo.UseShellExecute = false;
            startInfo.CreateNoWindow = false;

            using (Process installer = Process.Start(startInfo))
            {
                if (installer == null)
                {
                    throw new InvalidOperationException("Windows Installer did not start.");
                }

                installer.WaitForExit();
                return installer.ExitCode;
            }
        }
        catch (Exception exception)
        {
            MessageBox.Show(
                "ShadowPlayer Setup could not start the Windows Installer.\r\n\r\n" + exception.Message,
                "ShadowPlayer Setup",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error);
            return 1;
        }
        finally
        {
            if (!String.IsNullOrEmpty(temporaryDirectory))
            {
                try
                {
                    Directory.Delete(temporaryDirectory, true);
                }
                catch (IOException)
                {
                    // Preserve the installer result if Windows still holds the temporary package.
                }
                catch (UnauthorizedAccessException)
                {
                    // Preserve the installer result if cleanup is blocked by the operating system.
                }
            }
        }
    }

    private static byte[] ParseExpectedHash()
    {
        if (EmbeddedMsiIdentity.ExpectedSha256.Length != 64)
        {
            throw new InvalidDataException("The embedded MSI identity is invalid.");
        }

        try
        {
            return HexToBytes(EmbeddedMsiIdentity.ExpectedSha256);
        }
        catch (FormatException)
        {
            throw new InvalidDataException("The embedded MSI identity is invalid.");
        }
    }

    private static string CreatePrivateTemporaryDirectory()
    {
        string basePath = Path.GetTempPath();
        SecurityIdentifier currentUser = WindowsIdentity.GetCurrent().User;
        SecurityIdentifier localSystem = new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null);
        if (currentUser == null)
        {
            throw new InvalidOperationException("The current Windows user could not be identified.");
        }

        for (int attempt = 0; attempt < 10; attempt++)
        {
            string path = Path.Combine(basePath, "ShadowPlayer-Setup-" + Guid.NewGuid().ToString("N"));
            if (!NativeMethods.CreateDirectory(path, IntPtr.Zero))
            {
                int error = Marshal.GetLastWin32Error();
                if (error == 183)
                {
                    continue;
                }

                throw new Win32Exception(error, "The temporary setup directory could not be created.");
            }

            try
            {
                DirectoryInfo directory = new DirectoryInfo(path);
                if ((directory.Attributes & FileAttributes.ReparsePoint) != 0)
                {
                    throw new IOException("The temporary setup directory is not a regular directory.");
                }

                DirectorySecurity security = new DirectorySecurity();
                security.SetAccessRuleProtection(true, false);
                security.SetOwner(currentUser);
                security.AddAccessRule(new FileSystemAccessRule(
                    currentUser,
                    FileSystemRights.FullControl,
                    InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
                    PropagationFlags.None,
                    AccessControlType.Allow));
                security.AddAccessRule(new FileSystemAccessRule(
                    localSystem,
                    FileSystemRights.ReadAndExecute,
                    InheritanceFlags.ContainerInherit | InheritanceFlags.ObjectInherit,
                    PropagationFlags.None,
                    AccessControlType.Allow));
                directory.SetAccessControl(security);
                return path;
            }
            catch
            {
                try
                {
                    Directory.Delete(path, false);
                }
                catch
                {
                    // Preserve the original ACL setup failure.
                }
                throw;
            }
        }

        throw new IOException("A unique temporary setup directory could not be created.");
    }

    private static void WriteEmbeddedMsi(string destinationPath, byte[] expectedHash)
    {
        using (Stream resource = typeof(SetupLauncher).Assembly.GetManifestResourceStream(MsiResourceName))
        {
            if (resource == null)
            {
                throw new InvalidDataException("The embedded Windows Installer package is missing.");
            }

            using (FileStream destination = new FileStream(
                destinationPath,
                FileMode.CreateNew,
                FileAccess.Write,
                FileShare.None))
            {
                resource.CopyTo(destination);
                destination.Flush(true);
            }
        }

        byte[] actualHash;
        using (FileStream package = new FileStream(destinationPath, FileMode.Open, FileAccess.Read, FileShare.Read))
        using (SHA256 sha256 = SHA256.Create())
        {
            actualHash = sha256.ComputeHash(package);
        }

        if (!FixedTimeEquals(expectedHash, actualHash))
        {
            throw new InvalidDataException("The embedded Windows Installer package failed its SHA-256 check.");
        }
    }

    private static bool FixedTimeEquals(byte[] left, byte[] right)
    {
        if (left == null || right == null || left.Length != right.Length)
        {
            return false;
        }

        int difference = 0;
        for (int index = 0; index < left.Length; index++)
        {
            difference |= left[index] ^ right[index];
        }

        return difference == 0;
    }

    private static byte[] HexToBytes(string value)
    {
        byte[] bytes = new byte[value.Length / 2];
        for (int index = 0; index < bytes.Length; index++)
        {
            bytes[index] = Convert.ToByte(value.Substring(index * 2, 2), 16);
        }

        return bytes;
    }

    private static string QuoteArgument(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }
}

// OpenAI-Codex
