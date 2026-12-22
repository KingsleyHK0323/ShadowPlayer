# ShadowPlayer 1.0.1 Windows Packaging

Maintained by OpenAI-Codex.

This isolated packaging candidate builds the unsigned per-user Windows x64 MSI and Setup EXE for version 1.0.1. The Setup EXE embeds the exact same MSI bytes. It is intended to run only on the repository's public GitHub-hosted `windows-2025` Source_Code job with PowerShell 7.2 or later. The accepted `ImageOS` values are `win25` and `win25-vs2026`. It does not elevate, install development tools, or modify the existing 0.0.1 package. The published v1.0.0 package remains unchanged. <!-- OpenAI-Codex -->

## Inputs

The build requires a clean onedir payload directory and an external UTF-8 manifest without a byte-order mark. The manifest must match `PayloadManifest.schema.json` and contain exactly these top-level fields:

```json
{
  "schema": "shadowplayer-windows-payload/1",
  "version": "1.0.1",
  "architecture": "x64",
  "files": [
    { "path": "LICENSE", "size": 123, "sha256": "lowercase-sha256" }
  ]
}
```

Replace the example size and digest with the actual payload values. Paths use forward slashes, are ordinal-sorted, and cover every payload file exactly once. Runtime validation additionally rejects case-insensitive and Unicode-normalization collisions, unsafe Windows names, alternate data streams, reparse points, and manifest/payload path overlap. The payload root must contain `ShadowPlayer.exe`, `ShadowPlayerPractice.exe`, `LICENSE`, `_internal/`, and `ThirdPartyNotices/`.

The manifest itself must remain outside the payload. Pass its independently calculated SHA-256 as `-ExpectedManifestSha256` so the build is bound to the approved manifest bytes.

## MSI registry build search

The MSI uses `AppSearch` and a 64-bit `RegLocator` row to read `CurrentBuildNumber` into `SPWINDOWSBUILD`. Windows Installer requires the standard `Signature` table for this search. The builder creates its nine-column schema with no rows. It does not add a file-signature row or a fabricated file. After reopening the generated MSI, the package verifier checks the table and all nine required columns and rejects any rows. The existing `VersionNT64` and `LaunchConditions` requirements remain unchanged.

## Hosted build

From the checkout root on the authorized GitHub-hosted job:

```powershell
pwsh -NoProfile -NonInteractive -File packaging/windows/beta/installer/Build-WindowsCandidate.ps1 `
  -PayloadRoot "<clean onedir directory>" `
  -ManifestPath "<external manifest file>" `
  -OutputDirectory "<new output directory>" `
  -ExpectedManifestSha256 "<64 hexadecimal characters>" `
  -PreviousMsiPath "<absolute path to the verified published v1.0.0 MSI>"
```

The output directory must not already exist; its parent must exist. The build uses Windows Installer COM, inbox `makecab.exe` and `expand.exe`, and the Windows .NET Framework compiler. Before publishing output, the builder runs `Test-WindowsCandidatePackage.ps1` against the generated MSI and Setup EXE. Any validation failure exits nonzero.

The two 1.0.1 candidate package names are fixed:

- `ShadowPlayer_1.0.1_x64_en-US.msi`
- `ShadowPlayer_1.0.1_x64-setup.exe`

The Setup EXE embeds the exact MSI file and verifies its footer and SHA-256 before invoking Windows Installer. Keep the MSI and EXE bytes unchanged after validation. A later checksum step may create `SHA256SUMS.txt`; the uploaded artifact directory must contain exactly those three files.

## Hosted install and removal checks

Use six fresh GitHub-hosted `windows-2025` Source_Code cases. Keep the original four-case matrix unchanged with MSI/fresh, Setup EXE/fresh, MSI/upgrade from the published v1.0.0 MSI and Setup EXE/upgrade from that same MSI. Add two Setup-upgrade cases from the published v1.0.0 Setup launched with `--ci-silent` after its temporary MSI source has been removed. Upgrade separately to the candidate Setup EXE and candidate MSI. Both added cases use `-Scenario setup-upgrade`, `-PreviousSetupPath` and `-PreviousMsiPath`. The MSI path checks v1.0.0 identity only and is not used as the repair source. Each case receives the three candidate package artifacts, and upgrade inputs remain outside the artifact directory. Each case runs:

```powershell
pwsh -NoProfile -NonInteractive -File .\packaging\windows\beta\installer\Test-InstalledCandidate.ps1 `
  -ArtifactDirectory "<absolute directory containing only the MSI, Setup EXE, and SHA256SUMS.txt>" `
  -Kind msi `
  -Scenario fresh `
  -MsiSha256 "<MSI SHA-256>" `
  -SetupSha256 "<Setup EXE SHA-256>"
```

The two added cases use both source parameters in each invocation. `-PreviousSetupPath` points to the published `ShadowPlayer_1.0.0_x64-setup.exe`. `-PreviousMsiPath` points to the published `ShadowPlayer_1.0.0_x64_en-US.msi` and verifies the v1.0.0 identity only. Its SHA-256 must equal `BEF6DFDE795932B2C0BE699CFA3CD49C07D99117C0499ECD227A491635F40B35`. The candidate EXE and MSI upgrades are separate runs with `-Scenario setup-upgrade`. No passing result is claimed. The parameter instructions immediately below apply only to the original four-case matrix. <!-- OpenAI-Codex_SourceCode02 -->

Use `-Kind exe` for both Setup EXE cases. The two fresh cases use `-Scenario fresh` and omit `-PreviousMsiPath`. For each upgrade case, use `-Scenario upgrade` and pass `-PreviousMsiPath` as the absolute path to `ShadowPlayer_1.0.0_x64_en-US.msi` under `RUNNER_TEMP`, outside the candidate artifact directory. The previous MSI must have SHA-256 `BEF6DFDE795932B2C0BE699CFA3CD49C07D99117C0499ECD227A491635F40B35` and the published v1.0.0 identity, ProductCode `{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}`. The candidate uses ProductCode `{88286D65-1B19-4DE5-9623-CD172180311A}` with the unchanged UpgradeCode `{4A5315AC-1648-50E0-A775-EA9B27AE5C70}`. The published v1.0.0 MSI remains unchanged. The tester refuses to run outside the specified GitHub-hosted repository branch and Windows image. It verifies package hashes, installs silently without elevation, checks per-user registration and installed files, then runs both installed executables with the fixed hidden `--self-check` argument from a separate directory. Each self-check must exit `0`. It then starts the installed `ShadowPlayer.exe` once without arguments using a new temporary profile rooted under `RUNNER_TEMP`, so an existing notice decision cannot suppress first-run UI. The check requires the exact Terms, privacy and data use window to be visible, unminimized, owned by that process ID, and responsive to a bounded `WM_NULL` message. It rechecks the same process ID and window handle, sends only that window `WM_CLOSE` (the app's Cancel path), and requires the process to exit with code `0`. It never accepts the notice or sends desktop-wide input. A timeout fails the check and terminates only the process it started. Successful jobs print the fixed `SHADOWPLAYER_HOSTED_FIRST_RUN_UI_CANCEL_PASS` marker. Install and uninstall accept Windows Installer codes `0` and `3010`. Code `3010` means the operation succeeded but Windows requires a restart. The test suppresses rather than initiates a restart. Cancellation (`1602`) and other unexpected codes fail the hosted test. Direct MSI testing receives an explicit private verbose log path under `RUNNER_TEMP`. The Setup EXE creates its own private log under `%LOCALAPPDATA%\KingsleyHK0323\ShadowPlayer\InstallerLogs`. After removing only the candidate ProductCode, the tester verifies that product registration, the installation directory, and its Start Menu shortcut are gone. It does not manually delete application files or user data. A timeout or any remaining candidate installation entry fails the job.

For failures caught during candidate installation, validation, and cleanup, the hosted test reports only its fixed stage, a positive InvocationInfo.ScriptLineNumber when supplied by PowerShell, and integer installer, self-check, GUI process, or uninstall exit codes that were actually obtained. GUI diagnostics do not print the window title, profile path, process output, environment values, or exception messages. When a direct MSI install fails, the tester streams only that attempt's existing verbose log and reports a bounded, fixed-field summary: the first allowlisted action ending with return value 3, preceding successful action, capped failure-action chain, and last allowlisted action and operation before the first rollback marker. If no rollback marker is observed, the action and operation are taken at the first failing action and are explicitly labelled as that fallback. The summary also reports the LaunchConditions outcome, value-free status for `SPWINDOWSBUILD` and `VersionNT64`, and a fatal-marker status. Four-digit Windows Installer `Error` codes and `Note` codes are classified separately near the first failure and first rollback marker; Notes are informational and are not treated as causes. Error 2265 reports `isStorageAccessDenied=true` only when that same source line contains the specified storage-access-denied marker. The summary never prints log text, paths, property values, registry data, process output, environment values, or exception messages. If log access or parsing fails, the original installer failure and exit code remain authoritative and the summary is `diagnostics-unavailable`. GitHub-hosted revalidation of this diagnostic change is pending.

The authoritative current-user registration check calls Windows Installer `MsiGetProductInfoExW` for only the fixed candidate ProductCode with a null SID and the unmanaged per-user context. It requires `State` to equal `5` and ordinal matches for the installed product name, version, and publisher. Before installation and after this test uninstalls its candidate, the same context must report `ERROR_UNKNOWN_PRODUCT` (`1605`). Existing `ProductState` checks and the `installedByThisTest` cleanup guard remain in force. If the conventional current-user Uninstall registry key is present, its three display fields are cross-checked. Its absence is not treated as evidence that registration succeeded. The interactive installer requires separate verification.

The MSI Start Menu component uses the fixed StartMenuShortcut identifier for its Registry primary key, component key path, and Registry name, matching the package verifier while retaining the owned HKCU key path.

## Candidate boundaries

### Candidate-only source staging

The build always embeds the verified published v1.0.0 MSI as resource `ShadowPlayer.Legacy100.msi` in the candidate Setup EXE. It is deployed as a Windows Installer source only when the exact v1.0.0 ProductCode is already installed. The old MSI is not downloaded, substituted for another version or embedded in the standalone MSI. The current 1.0.1 MSI produced by the build remains byte-for-byte identical to the independently distributed MSI inside Setup. Users upgrading from v1.0.0 should use Setup because the standalone MSI does not carry the historical source resource. The three candidate Setup EXE cases verify the stable source path. The hosted MSI source check also launches `msiexec /fv {88286D65-1B19-4DE5-9623-CD172180311A}` from an independent empty directory. These are planned checks only and have not passed.

Setup verifies the embedded current MSI in private temporary storage before creating the no-overwrite, hash-verified source copy at `%LOCALAPPDATA%\KingsleyHK0323\ShadowPlayer\InstallerSources\<lowercase-sha256>\ShadowPlayer_1.0.1_x64_en-US.msi`. The temporary copy is not the durable Windows Installer source. This creates a second per-user disk copy of the current MSI. The embedded v1.0.0 payload is exactly 27,602,944 bytes, about 26.3 MiB, plus resource framing. That is the minimum old-MSI payload added to the Setup EXE. Only an exact v1.0.0 installation receives the old source.

These paths are local to the current user. The repair uses installer bytes supplied or embedded with the packages and does not send the old MSI to a service. It does not delete learning data, overwrite an existing source, clear the Installer cache or change registry entries. It cannot fix a damaged Windows Installer service or every broken cache state. This repair and the MSI error-dialog correction are candidate-only changes. They are not in the published Snapshot v1.0.1. <!-- OpenAI-Codex_SourceCode02 -->

The 1.0.1 candidate installs beneath `%LOCALAPPDATA%\Programs\ShadowPlayer` and uses the Start Menu entry `ShadowPlayer\ShadowPlayer.lnk`. The shortcut display name and Description are `ShadowPlayer`. The shortcut targets only `ShadowPlayer.exe`. `ShadowPlayerPractice.exe` is a console child target and receives no shortcut. The first-use notice title is `ShadowPlayer Snapshot v1.0.1 — Terms, privacy and data use` <!-- OpenAI-Codex_SourceCode01 -->. The Setup EXE log directory is separate from the existing 0.0.1 data directory. The MSI is per-user and x64, with a fresh PackageCode per build. The App, Practice, and Setup PE `ProductName` values are `ShadowPlayer`. Their `FileDescription` values are `ShadowPlayer`, `ShadowPlayer Practice`, and `ShadowPlayer Setup`. `CompanyName` is `KingsleyHK0323`. The MSI ProductCode is `{88286D65-1B19-4DE5-9623-CD172180311A}` and the UpgradeCode remains `{4A5315AC-1648-50E0-A775-EA9B27AE5C70}`. The installer is unsigned. <!-- OpenAI-Codex -->

The existing publisher workflow applies only to the published v1.0.0 release and must not be used for 1.0.1. The 1.0.1 candidate has not been published. <!-- OpenAI-Codex -->
