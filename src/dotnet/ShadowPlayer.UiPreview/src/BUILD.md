# ShadowPlayer 0.0.1 Public Beta — UI-only preview

This folder contains the standalone Windows Forms source for the ShadowPlayer 0.0.1.0 desktop UI preview. The executable is presentation-only: page navigation and the Home section selector are available, while product actions are disabled. It does not connect to application services, access the network, inspect or capture windows, read or write user files, record or send input, or call an AI model.

## Build

Build on Windows with the .NET Framework compiler already included with Windows. No package installation is required. Run these commands from this `src` directory:

```powershell
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe'
& $csc /nologo /target:winexe /platform:anycpu /optimize+ /out:'..\ShadowPlayer.exe' /win32icon:'shadowplayer-app-icon.ico' /resource:'shadowplayer-app-icon.ico,ShadowPlayerAppIcon.ico' /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll 'ShadowPlayer.UIOnly.cs'
```

The icon is embedded both as the executable's Windows icon and as a managed resource used by the window. The command compiles the UI; it does not launch it. Preserve an existing `ShadowPlayer.exe` before rebuilding if you need to retain that earlier binary.

## Packaging status

The compiler output is an unsigned executable, not an installer. The installer source in `../installer/` builds both a per-user MSI and a self-contained Setup EXE. It signs a working copy of the executable, includes `Source_Code/LICENSE`, and leaves the original input unchanged. The MSI installs under the current user's Local AppData folder and Start Menu and registers for standard uninstall. The Setup EXE embeds the exact MSI, checks its SHA-256 in a protected temporary directory that grants the current user full control and LocalSystem read/execute access, and starts the system `msiexec.exe /i` command with interactive UI. The working copy and both packages use the same non-exportable self-signed SHA-256 code-signing certificate; no timestamp is used and the certificate is not added to a trust store. Windows may show an unknown-publisher warning. The build does not install or launch either package. <!-- OpenAI-Codex -->

## Files

- `ShadowPlayer.UIOnly.cs` — complete source for the UI-only preview.
- `shadowplayer-app-icon.ico` — copy of the tracked ShadowPlayer application icon used at build time.
- `ShadowPlayer.UIOnly.cs.pre-layout` — recoverable pre-layout-fix source snapshot.

OpenAI-Codex
