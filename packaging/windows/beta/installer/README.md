# ShadowPlayer — Windows Packaging

Maintained by OpenAI-Codex.

## Native candidate payload boundary

For 1.1.1, require the three executables, `LICENSE`, `_internal/`, `ThirdPartyNotices/` and `VideoTools/` at the payload root. Check all nine `VideoTools/` files against the manifest and verify the Windows build information and pinned source identity before packaging. The [bundle guide](../README.md) lists the required files. <!-- OpenAI-Codex_docs_as -->

The 1.1.1 candidate installer must include the native ShadowPlayer.exe, ShadowPlayerEngine.exe and ShadowPlayerPractice.exe alongside _internal, LICENSE and ThirdPartyNotices. The native technical notice is ThirdPartyNotices/shadowplayer-native-notices.txt. The package and installed checks must verify the native desktop and engine identities. The desktop starts the fixed sibling engine on demand. The published 1.1.0 installers do not contain this candidate layout. Hosted validation remains pending. <!-- OpenAI-Codex_native111_packdocs -->

## Snapshot 1.1.1 candidate inputs

The intended full build adds the pinned published 1.1.0 MSI through -Previous110MsiPath alongside -PreviousMsiPath and -PreviousSnapshotMsiPath for the archived original 1.0.0 and 1.0.1 MSIs. Verify the real published 1.1.0 EXE and MSI identities in acceptance. The separate -FreshOnly build excludes all predecessor inputs and recovery resources.

For the 1.1.1 candidate, the full standalone MSI contains one copy of each of the three verified predecessor MSIs and runs the single preflight. Setup embeds this same MSI without duplicate recovery resources and holds a lock during verification and handoff. FreshOnly contains no predecessor resources. <!-- OpenAI-Codex_docs_as -->

Direct MSI recovery requires user consent, a single verified known version and a genuinely missing ordinary source. It repairs and rechecks that source. It cannot hold a lock for the entire Windows Installer transaction. Reject unknown or altered inputs. Recovery does not modify user workspaces or the system installer cache. <!-- OpenAI-Codex_docs_as -->

Earlier hosted cases reported successful source-present upgrades through both formats and source-missing upgrades through Setup. Source-missing direct MSI cases stopped at preflight. The candidate targets this difference. Standard-account acceptance for the new candidate remains pending. <!-- OpenAI-Codex_docs_as -->

Stop for unverified 0.0.1, another account, ambiguous identity, or an unrecognized or unknown version. No package may scan drives or remove unrecognized data. The user can cancel, and must back up before installation. If retention is declined, the intended first-use cleanup after successful installation is limited to recognized current-account ShadowPlayer-owned data. It creates no automatic backup on success and excludes user-selected workspaces, exports, other accounts and installer caches. Acceptance is pending. <!-- OpenAI-Codex_snapshot111_docs -->


Snapshot 1.1.1 is an unpublished source-development candidate. The published 1.1.0 EXE and MSI support fresh installation only. The new goal is fresh installation and automatic replacement of recognized same-account versions. The historical 1.1.0 build details below remain baseline reference material. <!-- OpenAI-Codex_snapshot111_docs -->

For the intended full build, supply all three independently pinned MSI paths to `Build-WindowsCandidate.ps1`. Use a new output directory.

```powershell
pwsh -NoProfile -NonInteractive -File packaging/windows/beta/installer/Build-WindowsCandidate.ps1 `
  -PayloadRoot "<clean onedir directory>" `
  -ManifestPath "<external manifest file>" `
  -OutputDirectory "<new output directory>" `
  -ExpectedManifestSha256 "<64 hexadecimal characters>" `
  -PreviousMsiPath "<absolute path to the verified original 1.0.0 MSI>" `
  -PreviousSnapshotMsiPath "<absolute path to the verified original 1.0.1 MSI>" `
  -Previous110MsiPath "<absolute path to the verified published 1.1.0 MSI>"
```

For the isolated fresh-only build, use `-FreshOnly` and omit all three previous MSI parameters. This output cannot be used to validate replacement of an installed version. Fresh-only Setup rejects a unique, valid, installed non-current product before checking the older registration or staging files. Invalid or ambiguous registrations remain blocked. The full upgrade path retains its existing verification rules. <!-- OpenAI-Codex_docs_bh -->

## Issue #2: unpublished preflight candidate

The full candidate permits one verified current or supported legacy installation alongside a known stale index only when the index is fully proven invalid. Check state -1 and the machine, current-user, all-users and ARP evidence for conflicts. Stop on conflicting identities or denied access. Do not remove registrations or bypass validation. The official 1.1.1 downloads do not include this correction.

For the corrected Setup EXE only, run the following in PowerShell.

```powershell
.\ShadowPlayer_1.1.1_x64-setup.exe --check-only | Out-Host
```

The check performs no installation or writes. Successful output is exactly one of `SP_SETUP_CHECK_ONLY_V1:new`, `SP_SETUP_CHECK_ONLY_V1:current` or `SP_SETUP_CHECK_ONLY_V1:legacy` with exit code 0. Failure is `SP_SETUP_CHECK_ONLY_V1:failed:SP-<phase>-<result>` with exit code 2. A successful preflight does not prove installation will succeed or guarantee compatibility with every Windows 11 device.

Keep backups of learning data and workspaces. The fixed codes may help explain a refusal.

- `SP-30-5` or `SP-32-5` means a cross-account query was denied.
- `SP-7-0` means multiple active entries were found.
- `SP-8-0` means no valid entry was found.
- `SP-29-0` means the package did not match.

Share only the fixed code and a general status when seeking help. Do not share personal data, edit the registry, elevate privileges or manually delete files to work around a refusal.
<!-- OpenAI-Codex_issue02_docs -->

## Inputs

The build requires a clean onedir payload directory and an external UTF-8 manifest without a byte-order mark. The manifest must match `PayloadManifest.schema.json` and contain exactly these top-level fields:

```json
{
  "schema": "shadowplayer-windows-payload/1",
  "version": "1.1.0",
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

The default full build uses the following command on the authorized GitHub-hosted job.

```powershell
pwsh -NoProfile -NonInteractive -File packaging/windows/beta/installer/Build-WindowsCandidate.ps1 `
  -PayloadRoot "<clean onedir directory>" `
  -ManifestPath "<external manifest file>" `
  -OutputDirectory "<new output directory>" `
  -ExpectedManifestSha256 "<64 hexadecimal characters>" `
  -PreviousMsiPath "<absolute path to the verified original v1.0.0 MSI>" `
  -PreviousSnapshotMsiPath "<absolute path to the verified original Snapshot v1.0.1 MSI>"
```

The output directory must be new and its parent must already exist. The build uses Windows Installer COM, inbox `makecab.exe` and `expand.exe`, and the Windows .NET Framework compiler. Before finalizing candidate output, the builder runs `Test-WindowsCandidatePackage.ps1` against the generated MSI and Setup EXE. Any validation failure exits nonzero. For a separate clean-install build, add `-FreshOnly` to `Build-WindowsCandidate.ps1` and omit both previous MSI parameters. Use the same verified payload and a new output directory. Fresh-only mode rejects previous MSI parameters and contains no recovery resources. It is not an upgrade package. The default full mode requires both verified predecessor MSIs and never falls back when an input is missing. `Test-WindowsCandidatePackage.ps1` must validate both the MSI and Setup in either mode. <!-- OpenAI-Codex_SourceCode05 -->

The candidate uses these Windows package filenames.

- `ShadowPlayer_1.1.0_x64_en-US.msi`
- `ShadowPlayer_1.1.0_x64-setup.exe`

The Setup EXE embeds the exact MSI file and verifies its footer and SHA-256 before invoking Windows Installer. Keep the MSI and EXE bytes unchanged after validation. A later checksum step may create `SHA256SUMS.txt`; the uploaded artifact directory must contain exactly those three files.

### Historical predecessor inputs for full mode

The hosted workflow verifies the exact asset ID, name, byte length, and SHA-256 before each input is used. The historical releases currently provide only checksum lists, so the full build requires independently retained and verified predecessor MSI inputs. Keep the two required build MSI inputs as separate regular files beneath `RUNNER_TEMP`. Keep upgrade inputs outside the candidate artifact directory.

Only when both historical releases match the exact checksum-only records may hosted QA recover the original MSIs from the official same-repository `Source_Code` run `52272268201` at `79002f7`. Verify the run, artifact and Setup identity before extracting the MSIs, then compare each MSI's exact byte length and pinned SHA-256 below. Reuse an already verified same-repository QA archive when available. Otherwise retain one same-repository QA artifact only after verification, for at most 90 days. Stop if either release's asset set or checksum digest differs from the pinned record. For archive QA, install each original MSI normally. Separately install a test copy of each MSI and remove that copy's source while keeping the managed cache. Check upgrades to both candidate formats in each case. Archive QA does not run either original Setup EXE. Original Setup EXEs and the published updater handoff remain separate requirements. Missing originals block full acceptance. This archive is for hosted QA only and is not a public installer download. <!-- OpenAI-Codex_SourceCode05 -->

| Release | Asset | Asset ID | Bytes | SHA-256 |
| --- | --- | ---: | ---: | --- |
| `v1.0.0` | `ShadowPlayer_1.0.0_x64-setup.exe` | `914490139` | 27,617,336 | `85894309e4244f8976af1a026dfc6efa164a10418754e9962e114c7aa349d245` |
| `v1.0.0` | `ShadowPlayer_1.0.0_x64_en-US.msi` | `914490137` | 27,602,944 | `bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35` |
| `Snapshot-v1.0.1` | `ShadowPlayer_1.0.1_x64-setup.exe` | `919512813` | 27,695,672 | `d0e5cdebc3a0130d2b78f1d5b6f29137c78591b635af154f9950ea52849a1355` |
| `Snapshot-v1.0.1` | `ShadowPlayer_1.0.1_x64_en-US.msi` | `919512809` | 27,680,768 | `9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8` |

The predecessor MSI ProductCodes are `{C6E1EF7A-153E-5C57-8A1D-EBB732EAC5A0}` for v1.0.0 and `{88286D65-1B19-4DE5-9623-CD172180311A}` for Snapshot v1.0.1. Verify the MSI identity alongside the pinned bytes.

## Hosted install and removal checks

Plan ten archive QA cases on fresh GitHub-hosted `windows-2025` Source_Code jobs. Each of the five scenarios runs once for `-Kind msi` and once for `-Kind exe`. Each case receives the three candidate package artifacts. The package verifier checks the final candidate MSI and Setup EXE. Separately use `-FreshOnly` for clean installation, launch and removal checks for both formats. Fresh-only checks reject previous MSI parameters and stop before writes when any prior, unknown or newer installation is present. A fresh install must be removable without altering user files.

| Archive case | Installed starting point | Predecessor input |
| --- | --- | --- |
| `fresh` | No predecessor | None |
| v1.0.0 normal upgrade | Original v1.0.0 MSI | Verified v1.0.0 MSI |
| v1.0.0 source missing | Test copy of v1.0.0 MSI, source removed | Verified v1.0.0 MSI |
| Snapshot v1.0.1 normal upgrade | Original Snapshot v1.0.1 MSI | Verified Snapshot v1.0.1 MSI |
| Snapshot v1.0.1 source missing | Test copy of Snapshot v1.0.1 MSI, source removed | Verified Snapshot v1.0.1 MSI |

For each source-missing case, install the test copy before removing only its source. Confirm that the Windows Installer-managed cache remains present before upgrading to each candidate format. This simulates a missing source without running either original Setup EXE. Preserve the originals and user files. Record source recovery evidence and keep acceptance pending when a required check is missing. <!-- OpenAI-Codex_SourceCode05 -->

Archive updater QA compares the unique public Snapshot v1.0.1 record and requires no offer, download or execution. Full published acceptance must start from the real predecessor Setup EXEs and verify the complete updater handoff and receipt. In the full published matrix on an official `Source_Code` push, only the `exe` / `snapshot-setup-upgrade` case exercises the updater download. It serves the verified candidate artifacts through a local test transport and retains one private Setup copy under `RUNNER_TEMP`. PowerShell checks the copy's size and SHA-256 against the build and takes a read lease that blocks writes and deletion. The helper rechecks the file identity and content immediately before PowerShell starts that leased EXE with `--ci-silent`. The lease is held through process exit. The hosted case emits `CANDIDATE_SETUP_DOWNLOAD_USED scenario=snapshot-setup-upgrade` only after validation and cleanup succeed. The other nine cases and manual dispatch keep their existing install paths. This check runs on a disposable GitHub-hosted Windows runner with the unsigned, unpublished candidate. Publication remains blocked without the full published evidence. <!-- OpenAI-Codex_SourceCode03, OpenAI-Codex_SourceCode05 -->

For the planned v1.1.0 rollback case, use an empty directory named `ShadowPlayerEngine.exe` at the candidate destination to create a collision. The published 1.1.0 payload has no engine. Require installer exit code 1603 and rollback evidence, then verify the original installation, registration and managed cache remain intact. Keep the original installer and user files unchanged. Hosted acceptance remains pending. <!-- OpenAI-Codex_docs_bc -->

This example selects the fresh MSI case.

```powershell
pwsh -NoProfile -NonInteractive -File .\packaging\windows\beta\installer\Test-InstalledCandidate.ps1 `
  -ArtifactDirectory "<absolute directory containing only the MSI, Setup EXE, and SHA256SUMS.txt>" `
  -Kind msi `
  -Scenario fresh `
  -MsiSha256 "<MSI SHA-256>" `
  -SetupSha256 "<Setup EXE SHA-256>"
```

The tester refuses to run outside the specified GitHub-hosted repository branch and Windows image. It verifies package hashes, installs silently without elevation, checks per-user registration and installed files, then runs both installed executables with the fixed hidden `--self-check` argument from a separate directory. Each self-check must exit `0`. It then starts the installed `ShadowPlayer.exe` once without arguments using a new temporary profile rooted under `RUNNER_TEMP`, so an existing notice decision cannot suppress first-run UI. The check requires the exact Terms, privacy and data use window to be visible, unminimized, owned by that process ID, and responsive to a bounded `WM_NULL` message. It rechecks the same process ID and window handle, sends only that window `WM_CLOSE` (the app's Cancel path), and requires the process to exit with code `0`. It never accepts the notice or sends desktop-wide input. A timeout fails the check and terminates only the process it started. Successful jobs print the fixed `SHADOWPLAYER_HOSTED_FIRST_RUN_UI_CANCEL_PASS` marker. Install and uninstall accept Windows Installer codes `0` and `3010`. Code `3010` means the operation succeeded but Windows requires a restart. The test suppresses rather than initiates a restart. Cancellation (`1602`) and other unexpected codes fail the hosted test. Direct MSI testing receives an explicit private verbose log path under `RUNNER_TEMP`. The Setup EXE creates its own private log under `%LOCALAPPDATA%\KingsleyHK0323\ShadowPlayer\InstallerLogs`. After removing only the candidate ProductCode, the tester verifies that product registration, the installation directory, and its Start Menu shortcut are gone. It does not manually delete application files or user data. A timeout or any remaining candidate installation entry fails the job.

For `fresh` Setup and MSI only, the pending hosted check launches the installed `ShadowPlayer.exe` again in a separate synthetic returning-user profile. The fixture represents a current notice record with settings storage and automatic update checks disabled. After verifying the executable, the check requires the same owned, responsive `ShadowPlayer` window with mapped Tk content on two reads. It sends a close request to that window and requires a normal exit, unchanged fixture records and preserved synthetic learning files. A successful fresh case prints `WINDOWS_INSTALLED_HOME_OK`. This checks installed startup and shutdown without exercising the rest of the app. <!-- OpenAI-Codex_SourceCode04 -->

For fresh Setup and MSI cases, the pending `INSTALLED_HOME_SAMPLE` record reports startup milliseconds to the stable home check, resident bytes and cumulative user plus kernel CPU milliseconds for that verified process, and close milliseconds from the close request to process exit. An unverified field is `unavailable`. The independent `WINDOWS_INSTALLED_HOME_OK` marker remains required. These values do not measure whole-system CPU load, game FPS or human experience. <!-- OpenAI-Codex_SourceCode03 -->
After the stable returning-home sample, fresh hosted Setup and MSI checks also take two samples approximately 3,000 ms apart from the same verified process and home window. After all checks and cleanup pass, `INSTALLED_HOME_IDLE_SAMPLE elapsed_ms=N cpu_delta_ms=N rss_start_bytes=N rss_end_bytes=N` reports monotonic elapsed time, the change in cumulative user plus kernel CPU time, and the two resident-byte readings. Unavailable or backward readings are reported as `unavailable`. This short sample does not establish long-term resource use, game performance, or whole-machine load. <!-- OpenAI-Codex_SourceCode01 -->

After all fresh hosted checks succeed, `INSTALL_PAYLOAD_SAMPLE` reports the installer artifact's logical byte length, verified MSI file count and logical payload bytes, and installation milliseconds. Unmeasurable fields are `unavailable`. The payload excludes filesystem allocation blocks, user data and Windows system caches. The timer excludes download preparation and uninstall. <!-- OpenAI-Codex_SourceCode03 -->


For failures caught during candidate installation, validation, and cleanup, the hosted test reports only its fixed stage, a positive InvocationInfo.ScriptLineNumber when supplied by PowerShell, and integer installer, self-check, GUI process, or uninstall exit codes that were actually obtained. GUI diagnostics do not print the window title, profile path, process output, environment values, or exception messages. When a direct MSI install fails, the tester streams only that attempt's existing verbose log and reports a bounded, fixed-field summary: the first allowlisted action ending with return value 3, preceding successful action, capped failure-action chain, and last allowlisted action and operation before the first rollback marker. If no rollback marker is observed, the action and operation are taken at the first failing action and are explicitly labelled as that fallback. The summary also reports the LaunchConditions outcome, value-free status for `SPWINDOWSBUILD` and `VersionNT64`, and a fatal-marker status. Four-digit Windows Installer `Error` codes and `Note` codes are classified separately near the first failure and first rollback marker; Notes are informational and are not treated as causes. Error 2265 reports `isStorageAccessDenied=true` only when that same source line contains the specified storage-access-denied marker. The summary never prints log text, paths, property values, registry data, process output, environment values, or exception messages. If log access or parsing fails, the original installer failure and exit code remain authoritative and the summary is `diagnostics-unavailable`. The planned standard-account check reports only fixed failure stages, including install timeout and codes 1603, 1619 and 1625. Hosted acceptance remains pending. <!-- OpenAI-Codex_docs_bh --> GitHub-hosted revalidation of this diagnostic change is pending.

The authoritative current-user registration check calls Windows Installer `MsiGetProductInfoExW` for only the fixed candidate ProductCode with a null SID and the unmanaged per-user context. It requires `State` to equal `5` and ordinal matches for the installed product name, version, and publisher. Before installation and after this test uninstalls its candidate, the same context must report `ERROR_UNKNOWN_PRODUCT` (`1605`). Existing `ProductState` checks and the `installedByThisTest` cleanup guard remain in force. If the conventional current-user Uninstall registry key is present, its three display fields are cross-checked. Its absence is not treated as evidence that registration succeeded. The interactive installer requires separate verification.

The MSI Start Menu component uses the fixed StartMenuShortcut identifier for its Registry primary key, component key path, and Registry name, matching the package verifier while retaining the owned HKCU key path.

## Candidate boundaries

### Candidate-only source staging

In full mode, prefer the verified candidate Setup EXE for upgrades from either supported predecessor. The build embeds the verified v1.0.0 and Snapshot v1.0.1 MSIs as `ShadowPlayer.Legacy100.msi` and `ShadowPlayer.Legacy101.msi`. Setup restores a missing temporary source by registering the matching verified MSI for the single exact older product installed in the current user's unmanaged context. Setup rejects ambiguous registrations and downgrade attempts. The standalone MSI contains neither predecessor resource. The published Snapshot v1.0.1 packages do not contain this repair. The earlier repair proposal targeted only upgrades from v1.0.0. <!-- OpenAI-Codex_SourceCode05 -->

Setup verifies the embedded 1.1.0 MSI in private temporary storage before using a durable, hash-verified source under `%LOCALAPPDATA%\KingsleyHK0323\ShadowPlayer\InstallerSources\<lowercase-sha256>\ShadowPlayer_1.1.0_x64_en-US.msi`. It does not overwrite an existing source file. A matching predecessor used for recovery has its own hash directory and retains its original filename. This requires a durable per-user copy of the current MSI and, when used, the predecessor MSI. In full mode, the two embedded predecessors add 55,283,712 bytes to the candidate Setup before resource framing.

The planned hosted EXE checks verify the stable current MSI source and run `msiexec /fv {C56D9A21-8F34-4C77-A9E2-61B4D3F85016}` for the newly installed product from an independent empty directory. Source recovery uses verified local bytes and leaves the Windows Installer-managed cache and learning files in place. Arbitrary cache loss, a damaged cache, and a damaged Windows Installer service are outside this validation. See the [Windows candidate guide](../ReleaseInstructions.md#if-windows-installer-asks-for-the-original-msi) for the pinned original predecessor MSI and checksum if Windows still prompts. <!-- OpenAI-Codex_SourceCode05 -->

For same-version maintenance, use the same verified Setup EXE and MSI pair. Setup checks the installed PackageCode before starting maintenance, so a separately built package with the same version and filename may be rejected. Do not run the v1.0.0 Setup or MSI after installing 1.1.0. The older installer lacks a newer-version check and targets the same installation directory. <!-- OpenAI-Codex_SourceCode05 -->

The candidate installs under `%LOCALAPPDATA%\Programs\ShadowPlayer` and creates `ShadowPlayer\ShadowPlayer.lnk` with the display name and Description `ShadowPlayer`. The shortcut targets `ShadowPlayer.exe`. The `ShadowPlayerPractice.exe` console child has no shortcut. The first-use window is `ShadowPlayer Snapshot v1.1.0 — Terms, privacy and data use`. The App, Practice, and Setup PE resources use version `1.1.0.0`, product name `ShadowPlayer`, and company name `KingsleyHK0323`. Their file descriptions remain `ShadowPlayer`, `ShadowPlayer Practice`, and `ShadowPlayer Setup`.

The candidate MSI uses ProductCode `{C56D9A21-8F34-4C77-A9E2-61B4D3F85016}` and UpgradeCode `{4A5315AC-1648-50E0-A775-EA9B27AE5C70}`. PackageCode is fresh per build and the component keys are retained. The intended title `Snapshot Version 1.1.0` and tag `Snapshot-v1.1.0` describe a planned release. The historical v1.0.0 publisher workflow does not publish the candidate. <!-- OpenAI-Codex_SourceCode02 -->
