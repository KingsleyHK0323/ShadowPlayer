# Snapshot Version 1.1.0 — Windows Candidate Guide

ShadowPlayer Snapshot v1.1.0 is an unpublished candidate. The planned GitHub title is `Snapshot Version 1.1.0` and the planned tag is `Snapshot-v1.1.0`. The published [v1.0.0](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0) and [Snapshot-v1.0.1](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.0.1) pages record earlier releases and currently contain only checksum lists. A release title or tag alone cannot establish the candidate's identity or authorize publication. <!-- OpenAI-Codex_SourceCode02 -->

## Before an authorized upgrade

1. Close ShadowPlayer after making an external backup of the complete workspace, databases, and any files stored separately. A learning ZIP contains only the data selected for export. Keep the backup outside the installation directory and retain it until you have checked your data.
2. For future authorized validation, match one approved Windows x64 candidate installer to its name, complete SHA-256 and source commit in the approved artifact record. No candidate installer is currently available for download. The unsigned files are `ShadowPlayer_1.1.0_x64-setup.exe` and `ShadowPlayer_1.1.0_x64_en-US.msi`. Stop if the source, filename, or hash is missing or differs.
3. For a full-mode upgrade, prefer the verified Setup EXE when upgrading from v1.0.0 or Snapshot v1.0.1. If the earlier Setup removed its temporary MSI, candidate Setup can register the matching embedded MSI as a replacement source for the single verified predecessor installed under your Windows account. The standalone candidate MSI contains neither earlier MSI. Keep the Windows Installer-managed cache in place. The planned tests cover a missing temporary source with the managed cache intact. <!-- OpenAI-Codex_SourceCode05 -->

## If Windows Installer asks for the original MSI

Cancel the prompt until you verify which earlier version is installed for your Windows account. The historical releases currently have no installer downloads. Continue only with an original MSI already retained and verified for the installed version. Compare its exact filename and complete SHA-256. Use `Get-FileHash -LiteralPath '<downloaded MSI>' -Algorithm SHA256` in PowerShell.

| Installed predecessor | Original MSI | SHA-256 |
| --- | --- | --- |
| v1.0.0 | `ShadowPlayer_1.0.0_x64_en-US.msi` | `bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35` |
| Snapshot v1.0.1 | `ShadowPlayer_1.0.1_x64_en-US.msi` | `9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8` |

Retry with the verified candidate Setup. If Windows Installer still asks for the old source and offers **Browse**, select the matching original MSI retained from the corresponding historical version after verifying its full SHA-256. Select it as the source file without running it. If the exact file is missing, the hash differs, several predecessor registrations exist, or the prompt continues, stop the upgrade and keep your backup. Leave the Windows Installer cache, registry, and learning files in place. <!-- OpenAI-Codex_SourceCode05 -->

## After installation

Open ShadowPlayer from the Start Menu and compare the full **About** source commit with the approved artifact record. Confirm that your external backup is intact. Separate fresh-only validation is planned for installation, launch and removal of both formats. Full-mode validation also covers both prior versions. Fresh-only packages cannot upgrade an existing installation. These checks do not replace manual acceptance of real user data or devices. <!-- OpenAI-Codex_SourceCode05 -->

Keep the same verified Setup EXE and MSI pair for maintenance of 1.1.0. A separate build can have the same filename and version with a different PackageCode. Do not run the published v1.0.0 Setup or MSI after installing 1.1.0. The v1.0.0 installer uses the same installation directory and lacks a newer-version check. <!-- OpenAI-Codex_SourceCode05 -->

---

# ShadowPlayer 1.0.0 Public Beta — Acceptance Guide

Use the [v1.0.0 release page](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0) in KingsleyHK0323/ShadowPlayer. Confirm the exact tag v1.0.0 and source commit 2bb66caabbc54034872e876dc94f62937ac6e1fe. The current GitHub release display title, **ShadowPlayer 1.0.0 testing Version**, differs from the installed Start Menu title, **ShadowPlayer 1.0.0 Public Beta**. The release title is editable and the existing v1.0.0 Release body still names the earlier title **ShadowPlayer 1.0.0 Public Beta**. When these names differ, verify the repository, exact version tag, source commit, selected installer filename and full SHA-256. Stop if the source, version, filename or checksum is missing or differs. The [latest GitHub Release page](https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest) is only a pointer. The 0.0.1 UI-only preview is separate. This acceptance build does not establish Windows 10/11, human, live-game, or real-AI acceptance. <!-- OpenAI-Codex --> <!-- Signature: OpenAI-Codex_SourceCode01 -->

This historical guide applies only to the published v1.0.0 release. The published Snapshot v1.0.1 uses the Start Menu launcher label `ShadowPlayer` and the first-use notice title `ShadowPlayer Snapshot v1.0.1 — Terms, privacy and data use`. Use the appropriate release tag and checksum for each version. <!-- OpenAI-Codex -->

## 1. Choose and verify one installer

Use Windows 10 or 11 x64 with a standard account. No Python, SDK, Git, or developer tools are needed. Choose exactly one:

- ShadowPlayer_1.0.0_x64-setup.exe
- ShadowPlayer_1.0.0_x64_en-US.msi

The `_en-US.msi` suffix identifies the Windows installer language. It does not limit the in-app display language.

Download SHA256SUMS.txt from that Release. For the selected installer, the filename and SHA-256 must match the corresponding Release-body entry, the SHA256SUMS.txt entry, the GitHub asset digest, and the locally computed hash of the complete downloaded file. Stop and do not install if an entry is missing or any value differs; hexadecimal letter case does not matter. The expected v1.0.0 values are:

- **ShadowPlayer_1.0.0_x64-setup.exe** — 85894309e4244f8976af1a026dfc6efa164a10418754e9962e114c7aa349d245
- **ShadowPlayer_1.0.0_x64_en-US.msi** — bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35

Optionally use Windows PowerShell’s built-in Get-FileHash, replacing the example with your actual download path and chosen filename:

    Get-FileHash -Algorithm SHA256 -LiteralPath "$env:USERPROFILE\Downloads\ShadowPlayer_1.0.0_x64-setup.exe"

The installer is unsigned. A matching hash does not verify publisher identity. If Windows warns or blocks it, cancel; do not bypass the warning.

## 2. Install and check the build

Open only the verified installer and follow its prompts. Expected per-user executable: %LOCALAPPDATA%\Programs\ShadowPlayer\ShadowPlayer.exe. Expected Start Menu entry: **ShadowPlayer 1.0.0 Public Beta**. Record any difference.

At first launch, read the notice. If you accept the linked terms and privacy notice, check **I have read and agree to the linked terms and privacy notice**, then select **Continue**; otherwise select **Cancel**. Leave **Remember this decision on this device** unchecked; the notice will reappear after restart.

When the notice is shown, it starts in **English (US)**. Its **Display language** selector offers **English (UK)** (`en-GB`), **English (US)** (`en-US`), **繁體中文（香港）** (`zh-HK`), **繁體中文（台灣）** (`zh-TW`), and **简体中文** (`zh-CN`). Select each choice to review the notice title, body and visible labels. Some technical fields and dynamic messages may remain in English. The bold English button names in this guide are the `en-US` labels. Use the equivalent translated label when another display language is selected. If you are only checking the notice, choose **Cancel** and reopen it before reviewing another language.

After continuing, use **Settings → Home preferences → Display language** to review the same choices. **Close** discards unsaved Settings changes. To apply a language for the session only, leave **Save home and display language preferences and recent local ZIP metadata on this device** unchecked and choose **Save**. To remember the language, enable that option and choose **Save**. It is separate from **Remember this decision on this device**. Translated workspace and teaching or monitor dropdown labels are display text only. File and data names, model IDs, protocol values and provider values remain unchanged.

In **Settings → About / license and privacy…**, check the product name and full 40-character source commit against the v1.0.0 Release. The expected source commit is 2bb66caabbc54034872e876dc94f62937ac6e1fe. Stop if **Build source not verified** appears or the displayed commit is missing or differs from that exact value.

## 3. Check pages and practice

Close private windows before opening **Game Monitor**, which may list visible window titles. Keep AI unconfigured and send no AI request. No network setting changes are needed. Open **Home**, **Game Monitor**, **Teach**, **Imitate**, **AI assist**, and **Learning data** to check each page. Then return to **Home**.

From **Home**, choose **Try Signal Catch**. In **Teach**, choose **Start Teach**, use the left and right arrow keys, and complete the round. If **Start Teach** asks to replace an existing demonstration, cancel unless those examples are disposable. A ready model needs at least 12 valid aligned samples and two distinct actions.

If the model is not ready, use **Start supplementary Teach…** to record another round without replacing the current model. Choose **Review pending round…**, review the full round, and choose **Confirm append** only for a completed round that you want to add. If supplementary Teach is unavailable or its button is disabled, do not start a replacement unless the current examples are disposable.

Open **Imitate** and choose **Start Imitate** to run the selected model on the in-app Signal Catch canvas. Stop the round with **Stop and clear session** in Imitate. Press Escape only while the practice canvas has focus. The Game Monitor **Stop** control is separate.

## 4. Export, restart, and reload

In **Learning data**, open **Learning data workspace**. Keep **Learning data** and **Model (included in learning ZIP)** selected. Leave **AI operation / review log** and **Include round status and AI mode in the learning ZIP** unchecked. The standard single-source numeric export uses the v4 learning ZIP format and keeps the local learning rows and model together.

Choose **Export selected…** and save the ZIP under a new name. When **Review local export** appears, check its purpose and contents, then choose the Windows **OK** button to confirm. The button label follows the Windows display language. Choose **Cancel** to stop. If the filename already exists, choose a new name. Existing files are preserved. The ZIP is not encrypted. Keep it and its location on this device.

Close the app normally and reopen it from the Start Menu without changing network settings. Because **Remember this decision on this device** was left unchecked, read the notice and accept it again only if you agree. Keep the option unchecked. In **Learning data**, open **Learning data workspace**, choose **Load local learning ZIP…**, and select the saved ZIP.

For the standard v4 ZIP, review the single **Replace local learning data** dialog. Choose the Windows **OK** button only when you have no current examples that need to be kept. Otherwise choose **Cancel**. The button label follows the Windows display language. This guide covers the standard numeric ZIP path. Multi-project v7 and v8 bundles use different review dialogs.

After a successful load, check the local demonstration summary for the loaded row count and the model status in **Imitate**. The selected strategy is kept. The app does not resume capture or restore previous window authorization. Select and authorize a window again before using it.

## 5. Stop, report, and optional uninstall

Stop activity and close the app. Report the Release title, Windows version/build, installer hash result, About source commit, and whether export and reload succeeded. Do not upload ZIPs, keys, private paths, window titles, screenshots, or logs. Mark unperformed steps **not tested**.

Uninstall is optional. If you want to check removal, open Windows **Settings → Apps**, verify **ShadowPlayer 1.0.0 Public Beta**, and choose **Uninstall**. Do not select an earlier version; otherwise leave the app installed. Uninstall does not promise to clear user data; keep any ZIP local.

## What remains unverified

The planned hosted checks include a Tk workspace test using synthetic data from the same source SHA as the Windows build. After installation, the UI check is limited to the first-use notice and its **Cancel** action, alongside offline self-check and uninstall checks. These checks do not establish human acceptance for graphical installation, real Windows 10/11 hardware, real game scenes and actions, overall visual-understanding accuracy, or learning with local and cloud AI providers.

<!-- OpenAI-Codex_release_user_path -->
