# ShadowPlayer 0.0.1 Installer

This directory (`Source_Code/packaging/windows/`) contains the source for the per-user MSI and the self-contained Setup EXE wrapper. The package installs the UI-only preview and the repository `LICENSE`. It does not elevate privileges or install machine-wide services.

## Build

Use Windows PowerShell on Windows with the built-in Windows Installer COM automation object, `makecab.exe`, `expand.exe`, and the .NET Framework C# compiler. No package installation, network access, timestamp server, or local runner is required.

1. Create the project-only signing certificate in `CurrentUser\My`:

   ```powershell
   .\New-SelfSigningCertificate.ps1
   ```

   The script creates a SHA-256 RSA code-signing certificate with a non-exportable private key. It does not export the certificate or key and does not add the certificate to a trust store. If a certificate with the same subject already exists, the script stops for explicit review.

2. From this directory, build the release artifacts:

   ```powershell
   .\Build-Release.ps1
   ```

   The source executable is read from `Resource/Release-0.0.1/ShadowPlayer.exe`. A working copy is signed; the original remains unchanged. The build creates:

   - `Resource/Release-0.0.1/ShadowPlayer_0.0.1_win_en-US.msi`
   - `Resource/Release-0.0.1/ShadowPlayer_0.0.1_win-setup.exe`
   - `Resource/Release-0.0.1/SHA256SUMS.txt`

   `win` identifies the AnyCPU application. The MSI package itself uses the Windows Installer `Intel` template. The build stops rather than overwriting any existing output.

## Install and signature behavior

The MSI targets the current user's Local AppData application folder and Start Menu. Windows Installer registers the product for standard per-user uninstall. The Setup EXE extracts the exact signed MSI into a random temporary directory using `CreateNew`. Its protected ACL grants the current user full control and LocalSystem read/execute access for the Windows Installer service. It verifies the MSI SHA-256, then runs the absolute system `msiexec.exe /i` command with normal UI. It waits and returns the Windows Installer exit code.

All three executable artifacts are self-signed with the same SHA-256 code-signing certificate, without a timestamp. Because the certificate is intentionally not trusted, Windows may show an unknown-publisher warning. Do not import it into Root, Trusted Publishers, or another trust store. The signature detects modification and identifies the signer; this self-signing process does not establish public trust.

The build performs database, embedded-cabinet, file-hash, resource, and signature checks. It does not run the Setup EXE or install the MSI.

OpenAI-Codex_layout_dotnet
