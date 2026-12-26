<div align="center">

<h1>ShadowPlayer</h1>

<a href="https://kingsleyhk0323.github.io/ShadowPlayer/">
  <img src="https://kingsleyhk0323.github.io/ShadowPlayer/assets/brand/shadowplayer-banner-1600.jpg" width="900" alt="ShadowPlayer project website">
</a>

<p><strong>Show ShadowPlayer how you move the paddle in Signal Catch. Watch it learn, then save your model.</strong></p>

<p>
  <a href="https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest"><img alt="Latest GitHub release" width="120" src="https://img.shields.io/github/v/release/KingsleyHK0323/ShadowPlayer?include_prereleases&amp;label=Latest%20release"></a>
  <a href="https://github.com/KingsleyHK0323/ShadowPlayer/stargazers"><img alt="GitHub stars" width="75" src="https://img.shields.io/github/stars/KingsleyHK0323/ShadowPlayer?style=social"></a>
</p>

<p>
  <a href="#download">Download</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=01-tour#films">Watch the tour</a> ·
  <a href="#data-and-permissions">Data and permissions</a> ·
  <a href="#source-and-testing">Source and testing</a> ·
  <a href="#license-and-contact">License and contact</a>
</p>

</div>

<table>
  <tr>
    <td valign="top" width="50%">
      <h3>Install on Windows x64</h3>
      <p><strong><a href="https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.0.1">Get Snapshot v1.0.1</a></strong></p>
      <p>Choose Setup or MSI and verify its checksum before installing.</p>
    </td>
    <td valign="top" width="50%">
      <h3>Keep your demonstration</h3>
      <p><strong><a href="#save-and-reopen">Save and reopen a learning ZIP</a></strong></p>
      <p>Keep your examples and model together. Back up workspace files separately.</p>
    </td>
  </tr>
</table>

## Download

**[Snapshot v1.0.1 for Windows x64](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.0.1)** is the public build described here. You can also use the [permanent latest-release link](https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest) and check the release title and tag before downloading. The next planned build is **Snapshot Version 1.0.2 (unreleased)**. **Version 1.0.1 Public Beta** is reserved and has no download. Linux support is in development and has no public installer. Older releases remain in the [release archive](https://github.com/KingsleyHK0323/ShadowPlayer/releases).

1. Close any existing copy of ShadowPlayer. Before an upgrade, keep a learning ZIP and a separate backup of your selected workspace folders outside the installation folder. The [learning files guide](docs/learning-files.md) covers backup from v1.0.0.
2. Download `SHA256SUMS.txt` and choose one installer from the exact Snapshot release. Use `ShadowPlayer_1.0.1_x64-setup.exe` for Setup or `ShadowPlayer_1.0.1_x64_en-US.msi` for MSI.
3. In PowerShell, open your download folder and run the line for your installer. Compare the full SHA-256 with the entry for that exact filename in `SHA256SUMS.txt` and the asset digest on GitHub. Stop if a value is missing or differs.

```powershell
# Run the line for the installer you downloaded.
Get-FileHash -Algorithm SHA256 -LiteralPath '.\ShadowPlayer_1.0.1_x64-setup.exe'
Get-FileHash -Algorithm SHA256 -LiteralPath '.\ShadowPlayer_1.0.1_x64_en-US.msi'
```

Both installers are unsigned. The checksum verifies the file contents and the publisher field names **KingsleyHK0323**. Stop if Windows blocks the installer or warns you against running it. After installation, open **ShadowPlayer** from Start and check **Settings → About / license and privacy…**. The full source commit should be `4033c7154dd16fd87466d5c55c47f6f58aa04b8a`. Stop if the commit differs, is missing, or About displays **Build source not verified**.

<details>
<summary>Recover a missing v1.0.0 MSI during an upgrade</summary>

If Setup asks for the previous MSI, cancel the prompt. Get the [original v1.0.0 MSI](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/v1.0.0/ShadowPlayer_1.0.0_x64_en-US.msi) and check its filename and complete SHA-256.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\ShadowPlayer_1.0.0_x64_en-US.msi'
```

The expected hash is `BEF6DFDE795932B2C0BE699CFA3CD49C07D99117C0499ECD227A491635F40B35`. If it matches, restart the Snapshot Setup and use **Browse** at the source prompt to select the old MSI. Use the old file only as the requested source. Leave the Windows Installer cache, registry and learning data intact.

</details>

<details>
<summary>Release metadata and checksums</summary>

<!-- RELEASE-START -->
No synchronized release summary is available here yet. See the [GitHub Releases page](https://github.com/KingsleyHK0323/ShadowPlayer/releases).
<!-- RELEASE-END -->

See the [release sync guide](docs/release-sync.md) for how the summary is generated.

</details>

## Quick start

These controls use the English (US) labels. The whole exercise uses the built-in game, with no AI account or external game required.

### Teach Signal Catch

1. Read the first-run notice. To proceed, select **I have read and agree to the linked terms and privacy notice**, then **Continue**. Remembering your decision is optional.
2. On **Home**, choose **Try Signal Catch** to open **Teach**, then choose **Start Teach**. If asked to replace a demonstration you want to keep, choose **Cancel** and export it first.
3. Focus the game canvas and move the paddle with **Left** and **Right**. Finish the round with at least 12 valid aligned examples covering two distinct actions so the app can retain a model.

### Watch it imitate

1. Open **Imitate** and choose **Start Imitate**. Watch the paddle respond in Signal Catch.
2. If the model is not ready, return to **Teach** and complete a round with enough examples.
3. To end imitation, choose **Stop and clear session**, or press **Escape** while the game canvas has focus.

### Save and reopen

Export before closing ShadowPlayer. Keep a copy of the ZIP before testing another build.

1. Open **Learning data → Learning data workspace**.
2. Select **Learning data** and **Model (included in learning ZIP)**. Leave **AI operation / review log** and **Include round status and AI mode in the learning ZIP** unchecked for this exercise.
3. Choose **Export selected…** and enter a new ZIP filename. Export does not overwrite an existing file.
4. Check **Review local export** and choose the system **OK** button to save, or **Cancel** to stop the export.
5. Close ShadowPlayer, reopen it from Start, and return to **Learning data workspace**. Choose **Load local learning ZIP…** and select the file you saved.
6. Review **Replace local learning data**. Choose **OK** only if the current examples can be replaced. Choose **Cancel** and export them separately if you want to keep them.
7. Check that your examples and model are present. Open **Imitate** and try **Start Imitate** again.

## Data and permissions

- **Learning ZIP.** The default export keeps examples and the selected model in a local, unencrypted ZIP. The optional AI review log is a separate file. Review any data before sharing it. Reloading learning data does not restore screen capture, teaching, AI or input permission.
- **Workspace files.** Game workspace folders can hold JSON, JSONL and SQLite files. Copy each folder separately to back it up, including its recovery folders. A learning ZIP covers the selected learning content only.
- **Selected capture.** Game Monitor works with a source you explicitly authorize. Review the exact region and any masks before approving a visual read. Stop and select the source again if the app reports that it changed.
- **Optional AI assist.** You can configure a local or cloud provider. Review the payload and destination before approving a request. An approved cloud request goes to the selected provider. Review suggestions yourself before deciding whether to use them.
- **Evaluation scope.** Use Signal Catch for this walkthrough. The [hosted Windows checks](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/50966585734) cover synthetic data and installation behavior. Real-game performance, physical device support, live AI and compatibility with future builds still require separate verification.

<details>
<summary>Advanced learning and review</summary>

Some Imitate layouts place strategy controls and the report in a vertically scrollable right pane. Use the scrollbar or Tab to reach controls below the fold.

#### Local historical Teach review

From **AI assist**, choose **Configure AI…** and verify a text-only **Ollama local** model. In **Learning data**, choose **Compare selected human holdout…** and use completed human examples reserved for comparison. Review the selected row's numeric request and approve it separately before sending it locally. The comparison scores direction. Other continuous control values remain unchanged. If you change AI settings or leave the page, compare again before requesting another review.

See the [learning files guide](docs/learning-files.md) for ZIP review and replacement, and the [archived review guide](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#local-historical-teach-review) for the detailed scoring and comparison export rules.

</details>

## Source and testing

The [`Source_Code` branch](https://github.com/KingsleyHK0323/ShadowPlayer/tree/Source_Code) contains the Python worker, desktop UI and .NET host. From the root of a source checkout, run the mock application to create and verify a synthetic demonstration in a new file.

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-demonstration .\demonstration.jsonl
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\demonstration.jsonl
```

See the [Windows workflow](.github/workflows/windows-beta.yml) and [Linux workflow](.github/workflows/linux-beta.yml) for pinned dependencies, platform setup and hosted-only checks. Use the same discovery command in an environment prepared for the Python suite.

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) 'src\python'
python -B -m unittest discover -s tests/python -t . -v
```

<details>
<summary>Unreleased desktop and update features</summary>

The next candidate is **Snapshot Version 1.0.2**, with planned tag `Snapshot-v1.0.2`. See the [Windows candidate guide](packaging/windows/beta/ReleaseInstructions.md) for the x64 Setup and MSI, and the [Linux packaging notes](packaging/linux/README.md) for the Ubuntu 24.04 x86-64 DEB and tar.gz. <!-- OpenAI-Codex_SourceCode01 -->

The Linux package inventory checker starts at the root of the path being checked, including when that path is on a different Windows drive. After data verification, a trusted `Source_Code` push can provide a source SBOM artifact for manual review. It is keyed to the commit SHA and retained for three days in GitHub Actions. It stays out of Release attachments. Installation acceptance and the installed-file inventory require separate evidence. <!-- OpenAI-Codex_SourceCode01 -->

The Windows and Linux development builds share six pages. Use **Home**, **Game Monitor**, **Teach**, **Imitate**, **AI assist** and **Learning data**. **Settings → Display language** offers English (US), English (UK), Hong Kong and Taiwan Traditional Chinese, and Simplified Chinese. Teach controls, guidance and score labels use those five languages. Remembering your language requires preference storage and is separate from accepting the notice. The Quick start above applies to the published Windows x64 Snapshot v1.0.1.

The six desktop pages use vector navigation icons. Text labels remain available when space is tight, and focus outlines and input field borders have clearer contrast.

Primary buttons distinguish hover from press. Disabled buttons keep their disabled appearance, and keyboard focus remains visible on enabled controls. <!-- OpenAI-Codex_SourceCode04 -->

In **Game Monitor**, starting a mask drag pauses image authorisation immediately. Apply or cancel the mask, review the image, then confirm the next one-time request. Cancelling keeps the masks already applied. Data already sent off the device cannot be recalled. Cancelling a follow-up read-only AI review restores the controls for locating the previous result when the same authorised frame remains paused with unchanged masks. <!-- OpenAI-Codex_SourceCode03 -->

In **AI assist**, use **Open Game Monitor** if no scope is selected or a mask is unfinished. With a mask in progress, this opens the monitor tools and focuses **Cancel mask selection** when available. <!-- OpenAI-Codex_SourceCode04 -->

In **Game Monitor**, review the numeric readings against the current authorised paused image before choosing **Confirm all numeric readings…**. The confirmation applies all eligible readings to the local comparison baseline and defaults to **Cancel**. Cancel keeps the previous baseline for the same scope. Reading and locating a result remain available while its authorised frame is current. A change to the frame, source, masks, authorisation or page, or expiry of the confirmation, invalidates the pending adoption. Confirming makes no additional AI request and writes no learning data. <!-- OpenAI-Codex_SourceCode05 -->

If **Imitate** needs a saved learning file, its link opens the **Learning data workspace**. SQLite row drafts stay open by default when you try to leave, and input errors appear in the form. Editing JSON or JSONL clears its previous validation result. The file tree marks unreadable game folders separately from empty folders. <!-- OpenAI-Codex_SourceCode04 -->

SQLite confirmations identify the game, database and fields changed during a row edit. Invalid JSON keeps the draft open and reports the applicable nesting or size limit. <!-- OpenAI-Codex_SourceCode04 -->

In **Learning data**, use **Open Teach** when there is no ready model. For historical review, use **Configure AI…** in either the review panel or **AI assist** to verify a text-only Ollama local model. This review needs no screen permission or new frame. <!-- OpenAI-Codex_SourceCode04 -->

JSON and JSONL remain editable and saveable as text. Validation and formatting support up to 64 nested objects or arrays, counting the outer container as level one. Validation rejects duplicate keys and non-finite numbers, and formatting refuses to lose numeric precision. JSONL splits records only at CR or LF, so Unicode separators inside strings stay in the same record. Formatting preserves the contents of rows it cannot safely change. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->

**Ollama local** accepts valid local model IDs up to 255 characters. Other providers retain the 128-character limit. During verification, the app reports an HTTP refusal when the local server rejects the request. <!-- OpenAI-Codex_SourceCode03 -->

The **Ollama local** form still accepts the legacy `cloud` spelling. When preparing a request, both Ollama local and custom local connections reject that alias and cloud-marked model names such as `model-cloud:latest`. <!-- OpenAI-Codex_SourceCode04 -->

In **Game Monitor**, the controller option uses **WinMM slot 0** on Windows and **Linux index 0** on Linux. The separate **Practice** round uses a fixed controller slot 0. In **Teach → Input device settings…**, use **Joystick slot and control mapping** to select the slot and controls for each device for the current session. <!-- OpenAI-Codex_SourceCode01 -->

Teach ignores values reported for missing WinMM axes. On Linux, losing a bound touch or pen device cancels its contacts without creating a release sample. Other valid contacts stay active. <!-- OpenAI-Codex_SourceCode04 -->

On Windows, loss of pointer capture cancels the tracked contacts together. Invalid or cancelled contacts cannot produce a release sample. <!-- OpenAI-Codex_SourceCode04 -->

Use **Check for updates…** on Home to allow a GitHub release check. Automatic checks at startup are opt-in and can be turned off in Settings. A manual check explains when a newer release lacks a complete package set for your platform and no verified download is available. Review the source, version, unsigned publisher, filename, size and SHA-256 before separately approving a download. The app verifies the size and SHA-256 and preserves existing files. Opening a supported installer requires separate approval. The Windows Setup EXE is rechecked at handoff. Windows MSI requires manual installation. On Linux, opening a verified DEB requires a supported system handler, and a tar.gz archive must be extracted manually. A matching checksum verifies the file contents. The packages are unsigned. <!-- OpenAI-Codex_SourceCode03 -->

The proposed release metadata check compares all six Windows and Linux asset records regardless of their order in GitHub responses. It still checks their identifying fields and rejects unexpected assets and duplicates. A separate Windows update test uses a synthetic download in a native private directory and exercises the real file lock during handoff. Only the installer process launch through Popen is intercepted. The test performs no installation. Validation is pending. <!-- OpenAI-Codex_SourceCode05 -->

If a manual Windows MSI upgrade asks for a missing earlier installer, cancel and keep your learning files. Open the manual update check, select **Windows setup (EXE)** and verify it separately. Use Setup only if it matches the version of the new MSI. If that Setup is unavailable or the upgrade still fails, follow the Windows prompt and supply the official MSI for the currently installed version. Verify its filename and checksum. Leave the Windows Installer cache and registry intact. Recovery depends on what Windows Installer can restore. <!-- OpenAI-Codex_SourceCode01 -->

The candidate Setup EXE can register the matching embedded MSI when it finds exactly one eligible v1.0.0 or Snapshot v1.0.1 installation under the current Windows account. Only Setup carries the predecessor MSI files. Planned testing leaves the Windows Installer-managed cache in place. A missing or damaged cache remains outside that coverage. <!-- OpenAI-Codex_SourceCode01 -->

On Linux, if the XDG settings location is unsafe or unavailable, you must accept the notice for the current session. The app disables saving consent and preferences and skips automatic update checks. It uses no fallback settings directory.

On X11, you can authorize a region on an eligible primary display. Wayland screen-region capture is out of scope. Only eligible XWayland windows can be selected with your approval. Native Wayland, external games and physical devices still require acceptance testing. Game compatibility varies.

GitHub-hosted validation plans a separate Sway XWayland check at 125% and 150% scaling, alongside the existing X11 checks. Native GNOME and KDE Wayland sessions and physical hardware remain unverified. <!-- OpenAI-Codex_SourceCode04 -->

The XWayland check compares the Tk client size, its X11 wrapper and the compositor's view at both scales. Unexpected failures report a fixed category and probe line. Hosted and physical-device validation remain pending. <!-- OpenAI-Codex_SourceCode04 -->

</details>

<details>
<summary>Architecture, commands and archived technical notes</summary>

Start with the [architecture](docs/architecture.md) and [change log](Change%20Log.md). This [fixed copy of the former README](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md) records the development state at that commit.

- [Learning and game mechanics](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#quick-start) covers the training and control experiments.
- [Workspace and Steps](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#game-specific-learning-data-and-steps) explains workspace behavior and local data formats.
- [Command-line reference](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#commands), [validation](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#validation) and [project layout](https://github.com/KingsleyHK0323/ShadowPlayer/blob/cd6fe341f887f6cf7b619308741b7d6b8d5e2f07/README.md#project-layout) record the previous development procedures.

</details>

## License and contact

ShadowPlayer is source-available under the [PolyForm Noncommercial License 1.0.0](LICENSE). Copyright © Kingsley. The [terms and privacy notice](https://kingsleyhk0323.github.io/ShadowPlayer/legal.html) is version `2026-12-16-r1`. A source checkout displays **Development build from source checkout** in the app's build information.

Report a problem on [GitHub Issues](https://github.com/KingsleyHK0323/ShadowPlayer/issues) with the build, operating system and steps to reproduce it. Keep credentials, private screenshots and learning files out of reports.

Visit the [project website](https://kingsleyhk0323.github.io/ShadowPlayer/), join the [Discord community](https://discord.gg/aaUQVJeCgC), or contact [kingsleygithub@outlook.com](mailto:kingsleygithub@outlook.com).

<!-- Signature: OpenAI-Codex_SourceCode04 -->
