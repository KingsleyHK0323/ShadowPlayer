# Installed Windows File Inventory

<!-- OpenAI-Codex_SourceCode05 -->

`Measure-InstalledFiles.ps1` is a GitHub-hosted Windows 2025 acceptance utility for the published `v1.0.0` and `Snapshot-v1.0.1` x64 installers. It creates a one-build `case.json` record shaped for aggregation into the Website's `data/installed-files.json`, after installing, inspecting, cancelling the first-use notice, and removing exactly one previously absent product. It is not an installer, release publisher, upgrade test, or evidence of a run by itself.

## Invocation contract

The only accepted tags are `v1.0.0` and `Snapshot-v1.0.1`. The only accepted kinds are `setup` and `msi`. The caller supplies both the MSI and Setup SHA-256 values, even when measuring only one kind:

```powershell
pwsh -NoProfile -File packaging/windows/inventory/Measure-InstalledFiles.ps1 `
  -Tag $caseTag `
  -Kind $installerKind `
  -InstallerDirectory $installerDirectory `
  -MsiSha256 $verifiedMsiSha256 `
  -SetupSha256 $verifiedSetupSha256 `
  -OutFile $caseOutputPath
```

This command is for the separately approved hosted workflow. The process must be on the `KingsleyHK0323/ShadowPlayer` `Source_Code` branch using a GitHub-hosted `windows-2025` image. `InstallerDirectory` and the parent directory of `OutFile` must be distinct, already-created direct children of `RUNNER_TEMP`. The output directory must be empty and `case.json` must not already exist. The installer directory must contain only the exact tag-specific MSI, Setup EXE, and `SHA256SUMS.txt` files.

The surrounding workflow is responsible for obtaining the official release assets and checking their tag, filenames, GitHub asset digests, release checksum entries, and supplied hashes before invocation. This script does not access the network or establish asset provenance. It recomputes both local installer hashes, requires the checksum file to match those values and exact filenames, and confirms that the Setup EXE embeds the same MSI bytes. A mismatch stops before installation.

Use four independent clean hosted cases: `v1.0.0` with `msi`, `v1.0.0` with `setup`, `Snapshot-v1.0.1` with `msi`, and `Snapshot-v1.0.1` with `setup`. The utility rejects a pre-existing registration, install directory, or either version's app-specific Start Menu directory. It does not upgrade an existing installation.

## Scope and generated record

The utility validates the selected MSI identity and x64 package metadata, its embedded cabinet file list and bytes, and the exact installation tree. It then checks the selected product registration and its single Start Menu shortcut. It launches the installed GUI under an isolated `RUNNER_TEMP` profile, waits for the exact first-use notice title, sends `WM_CLOSE` to that same verified window, and confirms that the app exited without saving notice acceptance. It does not accept the notice, enter data, or use a user's profile.

The output contains one `builds` item. Its `tag`, `kind`, and `sha256` identify the measured release and selected installer. `runId` is the positive GitHub workflow run ID. `commit` is the lowercase 40-character GitHub workflow commit used for this inventory run, not a claim that the release was built from that commit. Each entry describes one observed install-root or app-specific Start Menu path, its actual `file`, `directory`, or `shortcut` kind, actual Hidden and System attributes, whether it was present in the pre-notice snapshot (`installed`) or appeared only in the post-cancel snapshot (`firstRun`), and its post-removal status (`removed`, `retained`, `changed`, or `unknown`). File retention is compared by length and SHA-256; directory retention is compared by direct child names and kinds.

The pre-notice snapshot is taken only after the installed payload and selected Start Menu shortcut have been validated. After the first-use notice is cancelled and the app exits, a second snapshot covers the same two bounded roots. Every pre-notice path must remain with the same spelling, kind, filesystem attributes, and (for files and shortcuts) length and SHA-256. A missing or changed pre-existing item fails the case because the record schema cannot describe that change. Only paths absent from the first snapshot and present in the second are marked `firstRun`. If the second snapshot has no new paths, zero `firstRun` entries is valid. The stage records observation order only; it does not claim that the app itself created each new path.

The shared case schema accepts the app-specific Start Menu folder and its declared shortcut only. A nested Start Menu directory or extra file fails closed rather than creating a case that the aggregator would reject.

The final entry count is limited to the aggregator's 2,048-entry case limit. A larger scoped tree fails before a case file is written.

Paths use only these environment tokens: `%LOCALAPPDATA%`, `%APPDATA%`, `%PROGRAMDATA%`, `%USERPROFILE%`, `%TEMP%`, `%WINDIR%`, and, when the current-user Programs known folder is outside the standard APPDATA Programs path, `%PROGRAMS%`. `%PROGRAMS%` is descriptive metadata for a Windows Known Folder and is not an environment variable to paste into a shell. When the Programs known folder equals `%APPDATA%\Microsoft\Windows\Start Menu\Programs`, the `%APPDATA%` form is used.

The scan is limited to `%LOCALAPPDATA%\Programs\ShadowPlayer` and the selected version's single app-specific Programs folder. It does not enumerate all user or system files, registry contents, arbitrary user-selected files, or data in an existing profile. MSI payload logs and the embedded MSI working copy are placed below a unique `RUNNER_TEMP` directory and removed after the case. Both Setup EXEs write a retained installer log at `%LOCALAPPDATA%\KingsleyHK0323\ShadowPlayer\InstallerLogs\Setup-<UTC timestamp>-<GUID>.msi.log`. Their embedded MSI files are temporarily extracted beneath `%TEMP%\ShadowPlayerSetup-<GUID>\` as `ShadowPlayer_1.0.0_x64_en-US.msi` or `ShadowPlayer_1.0.1_x64_en-US.msi`, as appropriate. Setup deletes the extracted MSI and deletes that temporary directory only when it is empty. These variable paths, GUIDs, and log contents are deliberately excluded from the inventory. The hosted workflow must upload only the designated case JSON, never the retained Setup log or a broad temporary directory. The utility does not delete the retained Setup log.

The record documents the files and folders observed in these four clean installer cases. It does not prove preservation of existing user workspaces, other products' installations, later Windows-generated files, optional or user-selected storage locations, game compatibility, or real-user behavior. Do not add whole-system scans or upload installer logs to expand the record.
