# ShadowPlayer 1.0.0 Public Beta — Acceptance Guide

Before downloading, confirm the public [latest GitHub Release](https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest) is titled **ShadowPlayer 1.0.0 Public Beta**. The 0.0.1 UI-only preview is separate. This acceptance build does not establish Windows 10/11, human, live-game, or real-AI acceptance.

## 1. Choose and verify one installer

Use Windows 10 or 11 x64 with a standard account. No Python, SDK, Git, or developer tools are needed. Choose exactly one:

- ShadowPlayer_1.0.0_x64-setup.exe
- ShadowPlayer_1.0.0_x64_en-US.msi

Download SHA256SUMS.txt from that Release. After downloading, compare the selected filename and SHA-256 in that file, the Release text, and the local file’s computed hash; letter case does not matter. Optionally use Windows PowerShell’s built-in Get-FileHash, replacing the example with your actual download path and chosen filename:

    Get-FileHash -Algorithm SHA256 -LiteralPath "$env:USERPROFILE\Downloads\ShadowPlayer_1.0.0_x64-setup.exe"

The installer is unsigned. A matching hash does not verify publisher identity. If Windows warns or blocks it, cancel; do not bypass the warning.

## 2. Install and check the build

Open only the verified installer and follow its prompts. Expected per-user executable: %LOCALAPPDATA%\Programs\ShadowPlayer\ShadowPlayer.exe. Expected Start Menu entry: **ShadowPlayer 1.0.0 Public Beta**. Record any difference.

At first launch, read the notice. If you accept the linked terms and privacy notice, check **I have read and agree to the linked terms and privacy notice**, then select **Continue**; otherwise select **Cancel**. Leave **Remember this decision on this device** unchecked; the notice will reappear after restart.

In **Settings → About / license and privacy…**, check the product name and full 40-character source commit against the Release text. Stop if **Build source not verified** appears or the commit is missing or different.

## 3. Check pages and practice

No network setting changes are needed. Keep AI unconfigured and send no AI request. Open **Home**, **Game Monitor**, **Teach**, **Imitate**, **AI assist**, and **Learning data**. Game Monitor may list visible window titles; close private windows first.

From Home choose **Try Signal Catch**. In Teach choose **Start Teach**, use the left and right arrow keys, and complete a round. Cancel any replacement prompt unless the examples are disposable. The documented threshold is 12 samples and two distinct actions.

When ready, choose **Start Imitate**. Stop with **Stop and clear session** in Imitate or Escape on the practice canvas; Game Monitor’s **Stop** is different.

## 4. Export, restart, and reload

In **Learning data**, leave **Learning data** and **Model (included in learning ZIP)** selected; keep **AI operation / review log** unchecked. Choose **Export selected…** and save a new ZIP in a folder you can find again. Do not overwrite a file. The ZIP is not encrypted; keep it and its location on this device.

Close and reopen from the Start Menu without changing network settings. If the notice reappears, read and accept it before continuing; keep Remember unchecked. Choose **Load local learning ZIP…**, select the saved ZIP, inspect the preview, then select **Confirm**. Confirm replacement only if the current examples were created for this check. Record whether the project reappears.

## 5. Stop, report, and optional uninstall

Stop activity and close the app. Report the Release title, Windows version/build, installer hash result, About source commit, and whether export and reload succeeded. Do not upload ZIPs, keys, private paths, window titles, screenshots, or logs. Mark unperformed steps **not tested**.

Uninstall is optional. If you want to check removal, open Windows **Settings → Apps**, verify **ShadowPlayer 1.0.0 Public Beta**, and choose **Uninstall**. Do not select an earlier version; otherwise leave the app installed. Uninstall does not promise to clear user data; keep any ZIP local.

## What remains unverified

Hosted checks cover only silent installation, offline self-check, and uninstall checks. Human acceptance remains outstanding for double-click graphical installation, real Windows 10/11 user hardware, real game scenes and actions, overall visual-understanding accuracy, and actual learning with each local and cloud AI provider.

<!-- OpenAI-Codex_release_user_path -->
