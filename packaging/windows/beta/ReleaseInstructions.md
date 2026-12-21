# ShadowPlayer 1.0.0 Public Beta — Acceptance Guide

Use the [v1.0.0 release page](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0) for this version. Confirm its title is **ShadowPlayer 1.0.0 Public Beta** before downloading. The [latest GitHub Release page](https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest) is only a pointer. If you use it, first verify that the selected release has tag `v1.0.0` and the exact title above. The 0.0.1 UI-only preview is separate. This acceptance build does not establish Windows 10/11, human, live-game, or real-AI acceptance. <!-- OpenAI-Codex -->

This guide applies only to the published v1.0.0 release. It is not a download or validation guide for the unpublished 1.0.1 candidate. Do not use the v1.0.0 release or tag to identify 1.0.1. The candidate's Start Menu launcher label is `ShadowPlayer`, while its first-use notice retains the versioned title `ShadowPlayer 1.0.1 Public Beta — Terms, privacy and data use`. <!-- OpenAI-Codex -->

## 1. Choose and verify one installer

Use Windows 10 or 11 x64 with a standard account. No Python, SDK, Git, or developer tools are needed. Choose exactly one:

- ShadowPlayer_1.0.0_x64-setup.exe
- ShadowPlayer_1.0.0_x64_en-US.msi

The `_en-US.msi` suffix identifies the Windows installer language. It does not limit the in-app display language.

Download SHA256SUMS.txt from that Release. After downloading, compare the selected filename and SHA-256 in that file, the Release text, and the local file’s computed hash; letter case does not matter. Optionally use Windows PowerShell’s built-in Get-FileHash, replacing the example with your actual download path and chosen filename:

    Get-FileHash -Algorithm SHA256 -LiteralPath "$env:USERPROFILE\Downloads\ShadowPlayer_1.0.0_x64-setup.exe"

The installer is unsigned. A matching hash does not verify publisher identity. If Windows warns or blocks it, cancel; do not bypass the warning.

## 2. Install and check the build

Open only the verified installer and follow its prompts. Expected per-user executable: %LOCALAPPDATA%\Programs\ShadowPlayer\ShadowPlayer.exe. Expected Start Menu entry: **ShadowPlayer 1.0.0 Public Beta**. Record any difference.

At first launch, read the notice. If you accept the linked terms and privacy notice, check **I have read and agree to the linked terms and privacy notice**, then select **Continue**; otherwise select **Cancel**. Leave **Remember this decision on this device** unchecked; the notice will reappear after restart.

When the notice is shown, it starts in **English (US)**. Its **Display language** selector offers **English (UK)** (`en-GB`), **English (US)** (`en-US`), **繁體中文（香港）** (`zh-HK`), **繁體中文（台灣）** (`zh-TW`), and **简体中文** (`zh-CN`). Select each choice to review the notice title, body and visible labels. Some technical fields and dynamic messages may remain in English. The bold English button names in this guide are the `en-US` labels. Use the equivalent translated label when another display language is selected. If you are only checking the notice, choose **Cancel** and reopen it before reviewing another language.

After continuing, use **Settings → Home preferences → Display language** to review the same choices. **Close** discards unsaved Settings changes. To apply a language for the session only, leave **Save home and display language preferences and recent local ZIP metadata on this device** unchecked and choose **Save**. To remember the language, enable that option and choose **Save**. It is separate from **Remember this decision on this device**. Translated workspace and teaching or monitor dropdown labels are display text only. File and data names, model IDs, protocol values and provider values remain unchanged.

In **Settings → About / license and privacy…**, check the product name and full 40-character source commit against the Release text. Stop if **Build source not verified** appears or the commit is missing or different.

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
