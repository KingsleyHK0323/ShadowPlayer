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
### Latest release

- Release: [Snapshot v1.0.1](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.0.1)
- Version: 1.0.1
- Tag: Snapshot-v1.0.1
- Channel: Snapshot
- Setup EXE: [ShadowPlayer_1.0.1_x64-setup.exe](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.0.1/ShadowPlayer_1.0.1_x64-setup.exe) — SHA-256: d0e5cdebc3a0130d2b78f1d5b6f29137c78591b635af154f9950ea52849a1355
- MSI: [ShadowPlayer_1.0.1_x64_en-US.msi](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.0.1/ShadowPlayer_1.0.1_x64_en-US.msi) — SHA-256: 9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8
- Checksum list: [SHA256SUMS.txt](https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.0.1/SHA256SUMS.txt) — SHA-256: 84adbe5066e851f26b3d7573492223c8329348cb6f8287d32b0cbcdf4f7dfef1
- Installer and checksum asset hashes are marked verified by the supplied metadata.
- Snapshot builds are not formal acceptance releases.
- This release listing does not mark product acceptance as complete.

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
2. If the model is not ready, return to **Teach** and complete a round with enough examples. In the unreleased 1.0.2 candidate, use **Start supplementary Teach…** to keep existing examples. See **Teach and Learning data** below for the review step and limits. <!-- OpenAI-Codex_SourceCode04 -->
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

The next candidate is **Snapshot Version 1.0.2**, with planned tag `Snapshot-v1.0.2`. The Quick start above applies to the published Windows x64 Snapshot v1.0.1. See the [Windows candidate guide](packaging/windows/beta/ReleaseInstructions.md) for x64 Setup and MSI, and the [Linux packaging notes](packaging/linux/README.md) for the Ubuntu 24.04 x86-64 DEB and tar.gz. <!-- OpenAI-Codex_SourceCode01 -->

**Frame-grid source and packages**

The unreleased candidate adds a dependency-free Rust core and Python bridge for masked difference-grid statistics.
After authorized preprocessing, the native core receives difference and visibility bytes, never original images.
It keeps no persistent records.
Unmasked native grid summaries reduce intermediate mask allocations. For fully visible frames, the grid counts each cell by area after validating the entire visibility input. Masked frames retain per-pixel visibility checks. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
The core writes each output statistic directly after validating all inputs; callers may provide uninitialized output storage. <!-- OpenAI-Codex_grid_refinement -->
Python/Tk, AI and permission handling retain their existing roles.
Windows window and region capture and Linux X11 often return opaque RGB. For exact Pillow Images in RGB mode with no metadata, summaries apply the same black masks to an independent copy. Images with metadata or color keys, transparent images and palettes retain the existing path.
Partially transparent RGBA frames are composited onto black without serializing and reopening the full image. The AI PNG path and the two single-channel inputs to Rust remain unchanged. <!-- OpenAI-Codex_SourceCode03 -->
The candidate releases temporary RGB images when pixel analysis no longer needs them. Permissions, masks and source images remain unchanged. This does not establish overall memory savings or game FPS. <!-- OpenAI-Codex_SourceCode03 -->

The synthetic RGB comparison measures composited and direct RGB preparation with Rust fixed, then Python/Pillow and Rust with direct preparation fixed. Each method or backend has 20 alternating samples. It differs from `RUST_GRID_PREPROCESS`, which uses synthetic RGBA. Timings cover frame summaries only. <!-- OpenAI-Codex_SourceCode03 -->

From the source root, with a Rust toolchain already installed

```text
cargo test --manifest-path src/rust/frame_grid/Cargo.toml --frozen --offline --release --target-dir src/rust/frame_grid/target
cargo build --manifest-path src/rust/frame_grid/Cargo.toml --frozen --offline --release --target-dir src/rust/frame_grid/target
```

Hosted packaging uses the runner's preinstalled Rust tools. Direct source imports and frozen bundles use the same masked difference-grid statistics. The fixed-path native loader verifies the ABI on first load. Unbuilt source retains the Pillow fallback; Windows and Linux bundles require the native self-check. End users do not need Rust. <!-- OpenAI-Codex_SourceCode02 -->
Packaging uses a fixed Tcl/Tk license fallback. <!-- OpenAI-Codex_SourceCode03 -->

GitHub `RUST_GRID_TIMING` measures complete synthetic frame-summary calls, including Pillow processing and, on the Rust path, byte conversion and the bridge.
Each backend has 20 interleaved samples for p50/p95.
The default 1920×1080 8×8 case is unmasked at threshold 12; the separate masked case uses threshold 32.
`RUST_GRID_MEMORY` reports whole-process peaks for each backend in independent processes at masked 1080p 32×32.
Staged timings separate shared preparation, data conversion, validation and the native call, and result assembly.
The uninstrumented timings remain the end-to-end comparison.
The numbers describe one summary call. Game frame rates require separate measurement. <!-- OpenAI-Codex_SourceCode02 -->

The synthetic `SYNTHETIC_PREVIEW_THUMBNAIL` baseline and `SYNTHETIC_PREVIEW_THUMBNAIL_COMPARE` product arm each report p50/p95 for eight alternating samples at 1920 × 1080 to 960 × 540. The check compares pixels and retains the `SYNTHETIC_PREVIEW_QUEUE_OK` overwrite and stale or stopped result checks. These numbers do not measure game frame rate or peak memory. <!-- OpenAI-Codex_SourceCode04 -->

**Desktop and language**

From Home, the next action opens Teach, Imitate or Learning data according to the current state without starting a round, granting permission or changing the strategy. <!-- OpenAI-Codex_SourceCode03 -->

If Temporal is selected but disabled, **Open Imitate** in Teach moves focus to the available **PlayStyle** button without changing the strategy or starting a round. <!-- OpenAI-Codex_SourceCode03 -->

Preview thumbnails are prepared in the background. If delivery fails, the affected preview stops and its frames are cleared; an older worker cannot cancel a newer preview. Bounded resizing of plain RGB frames can avoid an explicit full-size copy. Update checks and downloads are mutually exclusive and show a busy notice. Cancelling a slow update stream takes effect when the pending read returns; it cannot interrupt a read already waiting on the network. <!-- OpenAI-Codex_SourceCode04 --> Switching database or Steps tabs keeps Current root in sync. Keyboard navigation also covers numeric-keypad keys. <!-- OpenAI-Codex_SourceCode04 -->
During continuous preview, at least 250 ms separate capture completion from the next capture start, including background thumbnail work. Under load, captures do not queue up to catch up. <!-- OpenAI-Codex_SourceCode03 -->

- Windows and Linux share **Home**, **Game Monitor**, **Teach**, **Imitate**, **AI assist** and **Learning data**. In **Settings → Display language**, choose English (US), English (UK), Traditional Chinese (Hong Kong or Taiwan), or Simplified Chinese. Teach controls, guidance and scores use those languages. The six vector navigation icons keep their text labels in narrow windows. The desktop uses the system title bar and standard window controls. On Linux, Tk can use the bundled PNG if the ICO fails to load. Field borders and keyboard focus have clearer contrast, and primary buttons distinguish hover, press and disabled states. <!-- OpenAI-Codex_SourceCode04 -->
- **Traditional Chinese (Hong Kong)** prefers installed Noto Sans CJK HK or Noto Sans HK. If neither is available, the app follows its existing Traditional Chinese font fallback order. <!-- OpenAI-Codex_SourceCode01 -->
- At low resolutions or high display scaling, the sidebar can collapse to make room for the page. When open, it takes at most half the window width and hides the wordmark if it cannot fit. Labels wrap and the sidebar scrolls to keep keyboard focus in view. Resizing respects your choice to open or close it. When Tk reports a new pixel scale for the current display, the app updates control padding and tree row heights before refitting navigation. The desktop lists installed fonts once per theme application and reuses text measurements within each navigation layout pass. With focus on one of the six page buttons in the expanded sidebar, unmodified **Up**, **Down**, **Home** and **End** move focus without activating a button or changing pages, and mouse and **Tab** controls still work. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- When the main window is idle, Tab to **Skip to content** and press **Space** to focus the current page heading. Press **Tab** there to reach the first available control. The button is available in all five display languages. It stays unavailable during a round, including while paused or waiting for input, during capture, review or a file transfer, and while a dialog such as close confirmation is open. <!-- OpenAI-Codex_SourceCode04 -->
  A focus event scrolls the page only if it belongs to the control that currently holds keyboard focus in the main window. <!-- OpenAI-Codex_SourceCode05 -->
- **Settings** tries to open within the usable area of the main window's display. It uses verified Windows display coordinates or the app's existing local X11 connection. When the work area is unavailable and the main window owns the dialog, the desktop chooses its position. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- Focus the first-run notice summary and press Page Up, Page Down, Home or End to scroll. Expand the full notice to read it in its own text view. Remembering your language requires preference storage and is separate from accepting the notice. If the Linux XDG settings location is unavailable or unsafe, the app requires notice acceptance for that session, disables saving consent and preferences, and skips automatic update checks. The selected location has no fallback.
- For a Linux source run, use `python-xlib==0.33` in its Python environment. When launched from a terminal, a first-run notice failure reports a dependency, display or window registration error and exits with a nonzero status. **Cancel** exits with status `0`. Keep the display's existing access permissions. <!-- OpenAI-Codex_SourceCode03 -->

**Game Monitor and AI assist**

- On **Home**, choose **Try Signal Catch** to teach and try a local model without sharing your screen or connecting to AI. **Game Monitor** uses one approved window or, where supported, one image of a selected screen area. You can label examples in an approved view. AI reviews require confirmation, and AI suggestions never send input or take over a game. Game Monitor does not record controls from other apps. You can separately confirm one direction at a time for a selected window. The game may ignore it. <!-- OpenAI-Codex_SourceCode04 -->
- In a narrow **Game Monitor** window, pressing Tab can scroll the toolbar to reveal an off-screen control such as **Configure AI…**. The status badge shows **No capture authorized** when capture permission is absent. When a focused guide button is replaced, keyboard focus follows the next available step. If the first frame cannot be captured, use **Refresh window list** or choose another window. The app does not retry the first capture automatically. Capture still requires explicit confirmation. <!-- OpenAI-Codex_SourceCode04 -->
- In **Configure AI…**, Tab scrolls fields into view in a small window. Focus starts on **Provider** when the dialog opens. Use **Cancel** or Esc to close it and return to the opening button if it is still in view. When Text mode is configured, **AI assist** explains that reading an image requires Vision mode. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- One-time direction controls turn off when the paused window frame is 10 seconds old. Start the authorised preview and pause a fresh frame to use those controls again. <!-- OpenAI-Codex_SourceCode03 -->
- On Windows, the app checks the selected window’s foreground handoff before queuing a one-time direction tap, skips the tap without retrying if the handoff is uncertain, and leaves game acceptance unconfirmed. <!-- OpenAI-Codex_SourceCode02 -->
- In **Game Monitor**, pause an authorised frame and choose one fitted project and one taught label. **Search on this frame** checks the full frame at five scales. For an area search, use **Select visible teaching region** then **Search teaching area**, or open **Choose search area**. In the separate picker, drag on the preview or enter pixel bounds under **Coordinates**. The area must be at least 16 × 16 pixels and outside the exclusion masks. The picker leaves the teaching area in place. Area searches use seven scales and can adjust sampling for fine, high-contrast details such as a thin cross. Any result box uses the original frame's coordinates. The search runs locally on the retained image and leaves capture and input inactive. Unknown, conflicting or ambiguous results show no box. The same applies if the search hits the 2.5-second time limit, finds too many candidate positions to check, or has too many matches to compare in detail. Select a smaller area and search again. The controls and results follow all five app display languages. <!-- OpenAI-Codex_SourceCode02 --> <!-- OpenAI-Codex_SourceCode03 -->
- In **Choose search area**, the guide shows the selection size and how many target scales fit. Fit describes size alone. If none fit, draw a larger area. **Narrow around center** (**Narrow around centre** in UK English) shrinks the current selection while keeping its fitting scales. Keep the target and any lookalikes in view. For a smaller preview around the target, click it inside your valid selection. Adjust **Coordinates** within the original area or use **Restore selection** to go back, even after editing a click preview. A manual edit clears the restore option after **Narrow around center**. A match outside the selected area is still possible. Only **Search here** runs a search in the picker, once on the retained image. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 -->
- When a complete search locates one result on the current authorised paused frame, open **Review taught actions** and choose **Keyboard**, **Mouse** or **Controller**. The local review shows a supported demonstrated value, including neutral `0`, and the number of supporting examples. A fitted visual project needs at least two confirmed labels with two examples each. A supported action needs at least two visually similar examples of the same label and selected input source that agree on direction. Missing, insufficient or conflicting evidence and timeouts leave the value blank. Use **Cancel review** to stop waiting. Losing app focus, changing the frame, source, masks, search area, project, label or page, or revoking authorisation clears and collapses the panel. Reopen it when available and choose a source for a fresh review. The review is read-only, uses the existing authorisation and sends no game input or model requests. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 -->
- In narrow windows, the search picker wraps its buttons and coordinate fields to fit the available width, and the three **Learning data workspace** export commands open a file chooser only after the capture check passes. <!-- OpenAI-Codex_SourceCode02 -->
- In **Game Monitor**, review the visible current image and any applied masks before allowing one AI image review. Masks are optional. An unfinished crop or mask blocks sending. Cancelling a mask keeps existing masks. Starting or cancelling mask selection clears Vision consent. Pending reviews are discarded if the frame expires, masks change or app focus is lost. **AI assist** can reuse current consent, and each send still needs separate confirmation. Data already sent off the device cannot be recalled. With no retained source or frame, **Open Game Monitor** can move focus to the empty, read-only source picker on Windows and X11. The main window must remain the only visible app window, and keyboard focus must follow the page switch. Choosing and authorising a source and opening advanced mask tools remain separate actions. If an eligible paused, authorised frame still needs Vision consent, **Open Game Monitor** can scroll to the prompt without moving focus or granting consent. <!-- OpenAI-Codex_SourceCode03 --> If a mask is unfinished, the button opens its controls and focuses **Cancel mask selection** when available. Starting, cancelling or applying a mask rechecks the progress-bar measurement controls without restarting capture or sending an AI request. **Open mask tools** reveals the tools on an authorised, paused 480 × 300 frame with no existing mask. Cancelling a follow-up read-only review restores the location controls if the same authorised frame is still paused with unchanged masks. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode01 --> <!-- OpenAI-Codex_SourceCode02 -->
- In **Game Monitor**, select an exact 480×300 crop of the retained view before choosing **Analyze Signal Catch**.
  Background analysis uses the masked snapshot and rechecks the source.
  Cancellation or a stale result stops the result from being shown.
  It does not capture another frame, send keyboard or mouse input, or advance history from one frame.
  This analysis does not use the Rust grid. <!-- OpenAI-Codex_SourceCode02 -->
- Signal Catch AI review requires an exact 480 × 300 frame. Use **Open Game Monitor** to fix the selection. For a larger frame, open the advanced crop controls and choose **Select 480x300 crop**. If the frame is too small, authorise a larger source first. Read-only scene review can use a valid authorised region. Responses must include text and event lists. Empty lists mean no items were reported. OCR display preserves word and number boundaries. Unknown or conflicting reports remain available for manual inspection. Review conflicting values for the same field in the same pixel box of the sent PNG or readings with incompatible units against the paused image. A conflicting response leaves your confirmed numeric comparison baseline intact. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- By default, a one-time AI review has a 30-second app deadline from confirmation. For one text-only Signal Catch review using Ollama local, the request has a 20-second transport timeout by default. To allow 60 seconds for transport and 70 seconds for the app, opt in on that request's confirmation before choosing Send. The option starts unchecked and is not saved. The 3-second model metadata timeout still applies. The longer wait adds no data or requests and never retries or switches models automatically. If the longer-wait choice can no longer be verified before sending, the app reports that no request was sent. Open a new review to confirm another request. A native source check can delay the timeout message until the check returns. The app reports whether the provider may have received the request and ignores late replies. One-time AI review and historical comparison share the same endpoint limit. After a timeout, either kind of review must wait for the previous background request to finish before sending to that endpoint again. <!-- OpenAI-Codex_SourceCode02 --> <!-- OpenAI-Codex_SourceCode04 -->
- For a local comparison, check the readings on the current authorised paused image and choose **Confirm all numeric readings…**. It applies all eligible readings, with **Cancel** as the default. Cancelling keeps the existing baseline. Reading and locating stay available while the frame is current. Expiry or changes to the frame, source, masks, authorisation or page invalidate the pending confirmation. The confirmation makes no extra AI request and writes no learning data. <!-- OpenAI-Codex_SourceCode05 -->
- **Ollama local** accepts valid local model IDs up to 255 characters. Other providers retain the 128-character limit. Verification reports HTTP refusals and distinguishes them from connection failures before historical review sends a chat request. If a local check is interrupted, start another with **List installed local models** or **Verify typed model**. The UI waits up to eight seconds per check and discards late results. If the selected model is missing, refresh the local model list and check its name and tag. If more than one entry matches, refresh the list and choose a unique tagged name. Neither case sends a chat request. Entries that fail local verification may still leave the match uncertain. If none are verified, check the local installation and choose **List installed local models** again. The default local chat connection requires HTTP 200 JSON with consistent headers and a bounded body. The Ollama local form accepts the legacy `cloud` spelling for compatibility. Both Ollama local and custom local connections block the alias and cloud-marked names such as `model-cloud:latest` before a request. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 -->

**Teach and Learning data**

- **Game Monitor** uses **WinMM slot 0** on Windows and **Linux index 0** on Linux. The separate **Practice** round uses fixed slot 0. In **Teach → Input device settings…**, choose **Joystick slot and control mapping** to configure each device for the current session. Linux keeps standard axes in their fixed X/Y/Z/R/U/V slots. The throttle lever, rudder, steering wheel, accelerator and brake fill free slots in that order, up to six axes. If a Linux pedal reports only a dedicated pedal axis, choose **X** and enable **Unipolar**. Teach ignores readings from missing axes. If a selected axis is unavailable, Teach can still use other mapped controls. <!-- OpenAI-Codex_SourceCode01 --> <!-- OpenAI-Codex_SourceCode04 -->
- Opening **Teach → Input device settings…** pauses Teach. Enable and configure a joystick source, choose one enabled source under **Joystick input test**, then select **Start test**. The test reads only that slot with your draft mapping for up to 15 seconds, without training, saving or sending game input. **Stop test**, Esc, focus loss, timeout, a disconnect or changes to the source or mapping stop the test and clear the readings. Late readings are discarded, and unknown buttons stay unknown. <!-- OpenAI-Codex_SourceCode02 -->
- In **Teach**, moving the mouse or touchpad pointer off the canvas cancels that input without recording a neutral sample. On Windows, loss of pointer capture cancels the tracked contacts together. On Linux X11, a verified touchscreen or pen remains usable if the other selected source is unavailable to XI2. A disconnected device loses only its own contacts. To use the disconnected device again, reconnect it and start a new Teach round. Invalid or cancelled contacts produce no release sample. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 -->
- The missing-file link in **Imitate** opens the **Learning data workspace**. When a Teach round awaits review and PlayStyle is unready, **Home**, **Imitate** and **Learning data** point to **Teach → Review pending round…**, even with zero samples. If **Temporal** is selected without a compatible model, **Start Imitate** stays unavailable and the choice stays on **Temporal**. The **Learning data** page summary shows that imitation is unavailable, lists the model source and sample count, and points to **Review pending round…** when a Teach round awaits review. <!-- OpenAI-Codex_SourceCode01 --> From **Learning data**, use **Open Teach** if no model is ready, or **Configure AI…** in the historical review panel or **AI assist** to verify a text-only Ollama local model. Historical review uses existing data without screen permission or a new frame. If one eligible row is already selected, applying a verified Ollama local text model refreshes **Review selected row with local AI…** immediately. Applying the model runs no inference, and each review request still requires separate confirmation. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode05 -->
- When you approve replacing a Signal Catch model in **Teach**, the existing model stays in place until a valid demonstration is recorded. An expired or delayed frame ends the round before its action is recorded. Start a new round to continue. <!-- OpenAI-Codex_SourceCode03 -->
  On the **Start Teach** replacement path, only the first valid new sample replaces the current demonstration after confirmation. Cancelling keeps the existing samples. <!-- OpenAI-Codex_SourceCode05 -->
- In the 1.0.2 candidate, choosing **Start Teach** again while the canvas still has focus should bring the whole canvas into view before play, respecting any intervening focus change. <!-- OpenAI-Codex_SourceCode05 -->
- On **Home**, choose **3. Review & Export ZIP** to open **Learning data workspace**. A selection of exportable visual projects alone can enter review. The step points to **Export selected…** when the selection is ready and the main window still owns keyboard focus, or explains what needs attention. Review the selection and choose the export yourself. <!-- OpenAI-Codex_SourceCode04 -->
- Choose **Open Teach** from **Learning data** or follow the guide in **Imitate**. The candidate can scroll the next available action into view and focus it within 500 ms if focus remains on the destination's navigation control and the page and learning state stay the same. Moving focus to another control, leaving the app or opening a dialog cancels the handoff. The next action can be **Start Teach**, **Start supplementary Teach…**, **Review pending round…**, or **Load local learning ZIP…** in the workspace when Temporal is selected but unavailable. Starting a round, reviewing it or loading a ZIP still requires your action. From **Teach**, choose **Open Imitate** to focus the current strategy when the destination navigation control still holds focus and navigation remains current. This does not start Imitate or change the model. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode02 --> On the first eligible visit to **Teach**, the next action is **Start Teach**. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode01 -->
- The guide in **Teach** opens the **Learning data workspace** tab even if **Visual teaching projects** was last selected. If the displayed window frame already has a visual example, wait for a fresh frame before recording again. To build on a few PlayStyle examples, choose **Start supplementary Teach…** and finish a round with varied actions. Choose **Review pending round…**, review the whole round and confirm the append. Your current examples stay in place until you confirm. Review any pending round first. Interrupted rows can be reviewed or discarded. At 2,048 examples, review an untrained demonstration under **Learning data → Review local examples** before recording again. The guide can bring the review list into view and focus it when navigation checks pass. You choose which rows to review. Remove reviewed rows to make room for another supplement. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
  If the demonstration has too few samples or too little action variety, the candidate points to supplementary Teach and review. Signal Catch model ZIP export requires a trained demonstration. <!-- OpenAI-Codex_SourceCode05 -->
- In **Visual teaching projects**, check the progress hint to see which labels and examples you still need. Start by selecting and authorising a region, then record at least two labels with two confirmed examples each. When the minimum is met, fit the project before searching. Imported examples restore no capture, input or AI permission. <!-- OpenAI-Codex_SourceCode04 -->
- Before closing ShadowPlayer or choosing **Withdraw notice acceptance**, the candidate warns about an unsaved demonstration or a supplementary round awaiting review, with **Cancel** returning to the current window and **OK** approving discard of only the in-memory learning data on close. Saving a demonstration in a model ZIP requires a separate export once PlayStyle is trained, and the warning checks optional round status and AI modes separately from the Temporal model. <!-- OpenAI-Codex_SourceCode02 -->
- The candidate is intended to show the number of unsaved visual teaching projects and their total examples in the close and notice withdrawal warnings. A verified visual ZIP marks only the projects it includes as saved. <!-- OpenAI-Codex_SourceCode05 -->
- In narrow windows, supplementary Teach review and the human holdout comparison wrap text and keep controls reachable by keyboard. Tab to the Teach review pane, then use **Page Up** and **Page Down** to scroll it while its focus outline is visible. The pending-round comparison puts the selected strategy's prediction beside the demonstrated action. Closing the comparison leaves the pending round intact. <!-- OpenAI-Codex_SourceCode04 -->
- In the workspace, **Inspect / verify** reads v8 ZIPs and distinguishes v5 numeric rows, a v6 visual dataset and independent v7 visual projects. It reports source and review summaries, counts visual examples separately from PlayStyle samples and leaves files and active models alone. **Load local learning ZIP…** previews and loads the same validated snapshot. Its summary and **Show SHA-256 details** follow the display language and preserve verified names, sizes and checksums. **Cancel** is the default. Press Esc or choose **Cancel** to keep current models and examples. Preview stays paused. Loading does not restore session permissions or change the selected imitation strategy. Use **Tab** and **Shift+Tab** to move between the read-only ZIP summary, checksum details when expanded, and the dialog controls. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- Visual ZIP loading, opening a learning ZIP, **Recent learning projects**, and ZIP **Inspect / verify** share a cancellable read. Press Esc or choose **Cancel** when it appears. The wait has a 30-second limit. Cancelled or timed-out results are discarded. **Inspect / verify** stays unavailable during an import or ZIP read, including while a cancelled reader is still finishing. Repeated requests leave the first inspection in place. Only one load review can run at a time. <!-- OpenAI-Codex_SourceCode03 --> The progress strip and its **Cancel** control close when the wait ends. <!-- OpenAI-Codex_SourceCode02 --> <!-- OpenAI-Codex_SourceCode03 -->
- Hosted checks use the same synthetic Signal Catch flow on Windows and Linux. They teach, imitate, export a learning ZIP, restart the app, load the same ZIP and imitate again. They record the time to the first imitation and the full round trip. Those timings describe the automated scenario. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- The previous Linux hosted baseline passed synthetic checks for the search-area picker, taught-action review, joystick test, and longer local text wait, along with shell, Teach and workspace checks. Both platform suites still had a shared error-classification failure. These results cover that baseline. The Windows single Left Arrow receipt check remains part of hosted acceptance. [Linux hosted checks](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/52081192273/job/161038085998) <!-- OpenAI-Codex_SourceCode05 --> <!-- OpenAI-Codex_SourceCode04 -->
- The workspace and **Recycle bin** use the selected display language for built-in labels such as **Folder**, **File** and **Unavailable**. The workspace tree also localises **Learning ZIP**. Inspection report labels follow the display language. Names and user content stay as entered. The tree distinguishes unreadable game folders from empty ones. SQLite row confirmations name the game, database and changed fields. The form keeps drafts by default when you try to leave, and displays input errors and applicable JSON nesting or size limits. <!-- OpenAI-Codex_SourceCode04 -->
- Closing a **Learning data** text, SQLite or Steps tab releases its editor controls. Unsaved drafts still prompt before closing, and **Cancel** keeps them open. <!-- OpenAI-Codex_SourceCode02 -->
- In the unreleased 1.0.2 candidate, **Steps** shows actions, draft and saved states, before and after summaries, and status messages in all five display languages. Switching languages keeps your selection and filter. File names and data stay unchanged. If another game evicts a step from the shared history, the affected game's open Steps list removes it. <!-- OpenAI-Codex_SourceCode05 -->
- Closing the **Signal Catch** canvas ends its capture worker and discards late frames. After an ordinary stop, capture can start again. <!-- OpenAI-Codex_SourceCode02 -->
- In the **Learning data workspace**, **Refresh**, **Apply** and selecting a different root in the tree under **Current root** scan in the background and prepare the tree in batches of up to 64 rows. Use **Analyze data** for a bounded, read-only summary. Cancel or press Esc to stop waiting; timed-out or late results are discarded. A failed or cancelled switch keeps the previous root, tree, selection and editor contents. After cancellation, Save is available only for the original draft when it can still be saved safely. Press Esc to discard the pending result. A second scan can start once the current read finishes. Manual refresh can stop cooperatively and retain the sorted leading entries. A directory read may need to return first. This does not make cross-page navigation asynchronous. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- In **Current root**, switching between open text, SQLite or Steps tabs for different games scans the destination in the background. The app rechecks both tabs before switching. For unsaved text, **Yes** saves the file, **No** keeps the draft in its tab and **Cancel** keeps the current tab open. Cancelling the scan leaves any explicit save in place. <!-- OpenAI-Codex_SourceCode04 -->
- In the **Learning data workspace**, select the destination folder, then choose **Import file…**, **Import folder…**, or drop local items. The app checks the items in the background. Review each source and its exact destination, then choose **Copy items** and wait for the result. The app checks that the approved review is still current before copying. You can cancel before copying starts. <!-- OpenAI-Codex_SourceCode02 --> Source items stay in place. For SQLite and other imports, the app checks for sources inside or containing another open game folder before review and again before copying. If copying fails, read the error and check the destination before retrying. If the app says the copies are saved and the workspace needs attention, check the destination, review **Steps**, and refresh the workspace. On X11, the drop reports success only after the copy commits. <!-- OpenAI-Codex_SourceCode01 -->
- Use **Export file…**, **Export folder…**, or **Export selected…** to copy saved files outside connected game folders. Each checks the selection in the background and opens a destination review with **Cancel** focused. The review warns about unsaved JSON, JSONL and SQLite edits and keeps those drafts open. Save changes before exporting if you want them in the copies. Finish any active workspace transfer or ZIP read first. If cleanup is incomplete, check the destination before retrying. If the app reports that copies were saved, check the destination and **Steps**. <!-- OpenAI-Codex_SourceCode05 -->
- Press **Shift+F10** to open actions for the focused workspace row. Opening or dismissing the menu preserves your selection. Right-clicking a row in a multi-selection also keeps the selection until you choose an action. The menu checks the row and selection again before running the action. <!-- OpenAI-Codex_SourceCode01 --> In **Select items** mode, use the visible batch buttons for checked rows. Turning the mode off clears checks without rescanning or changing the visible rows, filters, focus or drafts. With **Show details** expanded, **Tab** moves from the button directly to the read-only report and then to the next control, skipping the decorative frame, while **Shift+Tab** returns from the report to the button. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode05 -->
- The **Compare draft** and **Recycle bin** windows resize, scroll in both directions, and close with Esc. <!-- OpenAI-Codex_SourceCode01 -->
- SQLite shows **Unsaved row changes** while edits differ from the original values. If **Withdraw notice acceptance** cannot be saved, ShadowPlayer stays open and keeps unsaved JSON, JSONL and SQLite drafts. <!-- OpenAI-Codex_SourceCode04 -->
- Use **Delete to recovery…** to move workspace items to the **Recycle bin**. The move checks metadata for up to 20,000 entries across the selected folders and refuses the move if a selected item has changed. Cancelling the move leaves the items in place. Drafts you approved and already saved stay saved. <!-- OpenAI-Codex_SourceCode03 -->
- On Windows and Linux, workspace transfers and restores refuse to overwrite a destination that becomes occupied at commit. Moves across filesystems or without native exclusive rename support are refused. Automatic move-back checks metadata for existing items. A collision or unexpected change can leave a batch partly moved, with remaining items kept in place for inspection. <!-- OpenAI-Codex_SourceCode05 -->
- JSON and JSONL remain editable and saveable as text. Edits clear the previous validation result. Reload asks what to do with unsaved edits and keeps your text if the approval is no longer current or the read fails. The operating system supplies the button labels in native JSON and JSONL dialogs. Validation and formatting support 64 levels of objects or arrays, counting the outer container as level one. Validation rejects duplicate keys and non-finite numbers. Formatting protects numeric precision and preserves rows it cannot safely change. JSONL splits records at CR or LF, preserving Unicode separators inside strings. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- In the JSON and JSONL editor, right-click or press **Shift+F10** for **Undo**, **Redo**, **Cut**, **Copy**, **Paste** and **Select all**. **Tab** indents. **Ctrl+Tab** and **Ctrl+Shift+Tab** move focus forward and back. The initial load and a confirmed, successful reload reset Undo and Redo so Undo cannot erase the loaded text. The menu reads the clipboard only when you choose **Paste**. <!-- OpenAI-Codex_SourceCode04 -->

**Updates and Windows installer recovery**

- On first launch, automatic update checks run now and on later launches only if you accept both prompts. Declining the second prompt makes no update connection. Use **Check for updates…** on Home for a one-time check; downloading and installing still require separate consent. <!-- OpenAI-Codex_SourceCode04 --> Permission to remember automatic checks is separate from notice acceptance and from saving Home or language preferences. To withdraw it, clear **Allow automatic update checks** in Settings and save. This stops a pending automatic check and suppresses its late result. If the app closes or your update permission changes while **Remember automatic update checks** is open, the app ignores the reply. <!-- OpenAI-Codex_SourceCode01 --> Manual checks report missing verified packages for your platform, including when a formal release has the same version number as your Snapshot. The app keeps existing files and checks downloaded packages against their expected size and SHA-256. The packages are unsigned. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode02 -->
- The candidate gives separate messages for identified connection failures during manual checks and downloads. In a narrow update window, progress and **Cancel** should stay visible together, with **Cancel** reachable by keyboard. Cancellation or a failed verification ends the download attempt. Any retry or installer launch requires an explicit action. Automatic check failures stay quiet. The updater closes HTTP error responses such as 503 without reading their body and retains the verification failure. <!-- OpenAI-Codex_SourceCode05 --> <!-- OpenAI-Codex_SourceCode03 -->
- Downloading a package and opening a supported installer require separate approval. Both prompts show the same release source, version, unsigned publisher, filename, size and SHA-256, with **No** selected by default. The Windows Setup EXE is checked again at handoff. Windows MSI requires manual installation. Opening a Linux DEB in the app requires a protected download location and a usable `/usr/bin/xdg-open`. Otherwise, install the verified DEB manually from the path shown. Linux tar.gz remains download-only and is extracted manually. If an update task cannot start, **Check selected package** becomes available again and asks for fresh approval. Declining **Open installer** leaves the verified file unopened. If Windows Setup is cancelled or the installer cannot be opened or monitored reliably, check the package and download it again before approving another attempt. <!-- OpenAI-Codex_SourceCode03 --> <!-- OpenAI-Codex_SourceCode04 -->
- The 1.0.2 candidate aims to let you cancel without waiting for native installer work to finish. Cancellation stops actions awaiting dispatch. An installer already handed to the operating system may continue. <!-- OpenAI-Codex_SourceCode01 -->
- If a manual Windows MSI upgrade asks for an earlier installer, cancel and keep your learning files. Check and verify **Windows setup (EXE)** for the same version as the new MSI. Setup alone carries matching predecessor MSI files and can register one for an eligible v1.0.0 or Snapshot v1.0.1 installation under the current account. If Setup is unavailable or still fails, supply the official MSI for the currently installed version when Windows asks, after checking its filename and checksum. Leave the Windows Installer cache and registry intact. Recovery depends on what Windows Installer can restore. Planned checks keep the managed cache in place and exclude missing or damaged caches. <!-- OpenAI-Codex_SourceCode01 -->

**Linux capture**

- X11 supports authorised regions on an eligible primary display. On Wayland, app capture is limited to eligible XWayland windows you approve. If Linux cannot confirm whether the X11 Composite capture buffer was created, capture stops. Native GNOME and KDE Wayland sessions, external games and physical devices still require manual acceptance. Game compatibility varies. <!-- OpenAI-Codex_SourceCode04 -->
- In the 1.0.2 candidate, a one-time direction action first hands focus to the selected X11 window. The action is refused if focus cannot be confirmed. A queued status leaves the window's acceptance of the input unconfirmed. <!-- OpenAI-Codex_SourceCode05 -->

**Developer verification**

- The GitHub-hosted Windows and Linux X11 input checks are designed to train on synthetic demonstrations, derive a direction from an independent feature and explicitly confirm one tap to their own blank test window. Success requires verified window ownership and focus, one key press and one release, and no input from cancelled, expired, changed or replayed confirmations. <!-- OpenAI-Codex_SourceCode03 --> Hosted receipt verification is pending. Game and physical-device testing remain separate. <!-- OpenAI-Codex_SourceCode01 -->
- Hosted shell checks cover eight layouts and five display languages. Windows has 20 seconds for layout and 20 seconds for the language checks within one 90-second limit. The language checks run in the third layout case, then layout resumes with its remaining time. Windows checks its own Win32 frame after layout. Linux Openbox verifies its registered X11 client and advertised resize limits before and after layout. The separate Sway XWayland check covers Tk window identity, icon size and caption visibility at 125% and 150% scaling. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode03 -->
- Candidate checks compare all six Windows and Linux asset records regardless of GitHub response order and reject duplicate or unexpected assets. A separate Windows test exercises the native private download directory and file lock with a synthetic file and a simulated installer launch. Linux package inventory checks use the path's own filesystem root, including across Windows drives. A trusted `Source_Code` push can retain the verified source SBOM as a commit-specific GitHub Actions artifact for three days for manual review. The artifact stays out of Release attachments. Installation acceptance and installed-file inventory need separate evidence. <!-- OpenAI-Codex_SourceCode01 --> <!-- OpenAI-Codex_SourceCode05 -->

- Hosted `INSTALL_PAYLOAD_SAMPLE` reports the compressed package size, regular-file count and logical bytes from the verified inventory. It excludes external dependencies, system caches and user data, and does not measure physical disk use or network download time. Windows measures fresh EXE/MSI installation; Linux `INSTALL_DURATION_SAMPLE` distinguishes `apt-get` installation from tar extraction. These durations are not network speeds or equivalent installation measures. <!-- OpenAI-Codex_SourceCode04 -->
- GitHub-hosted installed-app checks cover fresh Windows Setup and MSI installs and Linux DEB and tar.gz builds. Separate synthetic profiles exercise first-run cancellation and returning-user launch with automatic updates off. The checks require visible main-window content, a normal close and preserved learning files. The Linux installed-app check requires an X11 resize notification and a visible control to move or resize within the same client when changing the width and when restoring it. The hosted checks also exercise the first-run summaries and expandable full notices in all five languages on Linux, and masked PNG review on both platforms without sending an AI request. <!-- OpenAI-Codex_SourceCode04 --> <!-- OpenAI-Codex_SourceCode01 --> <!-- OpenAI-Codex_SourceCode03 -->
- The pending GitHub returning-profile check reports `INSTALLED_HOME_SAMPLE` with `startup_ms` to stable Home, `rss_bytes` and cumulative `cpu_ms` for the verified process, and `close_ms` to exit, using each platform's existing readiness and close conditions. Unmeasurable fields are `unavailable`, and the sample does not measure first paint or system load or support cross-hardware comparisons. <!-- OpenAI-Codex_SourceCode03 -->
- The planned GitHub-hosted returning-profile `INSTALLED_HOME_IDLE_SAMPLE` adds `elapsed_ms`, `cpu_delta_ms`, `rss_start_bytes` and `rss_end_bytes` over about three seconds of stable Home after fresh Windows EXE/MSI and Linux DEB/tar installs, using `unavailable` for missing fields of the verified direct process and offering no steady-state, game or system usage estimate. <!-- OpenAI-Codex_SourceCode03 -->
- Run the packaged Windows or Linux GUI executable with `--self-check` for an offline bundle check. The planned visual check uses a small synthetic v6 visual-only ZIP in memory and checks six action cases, including that a controller value of `0.0` remains present. It exercises the packaged data path with synthetic examples. <!-- OpenAI-Codex_SourceCode02 -->
- Synthetic input and workspace checks exercise Teach labels from selected inputs, cancellation at either removal prompt and undoing a confirmed move. <!-- OpenAI-Codex_SourceCode04 -->
- The Tk checks exercise initial Teach focus, DPI-scaled controls, stale masks and search results, and editor keyboard actions. The Windows editor check substitutes popup dismissal and uses Tk for the rest of the check. X11 opens the Tk menu. <!-- OpenAI-Codex_SourceCode04 -->
- The candidate update check uses synthetic release metadata and the same build's Windows Setup and Linux DEB packages. It checks separate consent, validates downloads, and rechecks the file before a single handoff to a launcher test double. Linux tar.gz is download-only in this check and is extracted manually. The separate Windows baseline check reads the published Snapshot v1.0.1 metadata, checksum file and Setup download. Actual installation has its own acceptance checks. <!-- OpenAI-Codex_SourceCode03 -->
- A separate candidate check uses the same build's Windows Setup and Linux DEB with synthetic release metadata. It follows the default launcher to a `Popen` substitute and stops before a process starts. <!-- OpenAI-Codex_SourceCode05 --> The proposed Ubuntu `apt` check installs that same updater-downloaded DEB after rechecking its identity and checksum. <!-- OpenAI-Codex_SourceCode01 -->
- On an official `Source_Code` push, the Windows `exe` / `snapshot-setup-upgrade` case is designed to keep one private, verified Setup copy and launch that same file under a read lease. See the [Windows packaging guide](packaging/windows/beta/installer/README.md) for the case and its limits. <!-- OpenAI-Codex_SourceCode04 -->

<!-- Signature: OpenAI-Codex_SourceCode03 -->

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
