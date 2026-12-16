<div align="center">

<h1>
  <a href="https://kingsleyhk0323.github.io/ShadowPlayer/">
    <img src="https://kingsleyhk0323.github.io/ShadowPlayer/assets/brand/shadowplayer-banner.png" width="900" alt="ShadowPlayer">
  </a>
</h1>

<p><strong>An early-stage project exploring machine-learning-led game learning with optional AI assistance.</strong></p>

<p>
  <a href="#overview">Overview</a> •
  <a href="#status">Status</a> •
  <a href="#quick-start">Quick start</a> •
  <a href="#commands">Commands</a> •
  <a href="docs/architecture.md">Architecture</a> •
  <a href="#validation">Validation</a> •
  <a href="#license">License</a>
</p>

</div>

## Overview

ShadowPlayer aims to make machine learning the core of game learning, with optional local or cloud AI assistance. The intended learning methods include observing a player, making self-directed attempts, reading game tutorials, and learning from gameplay videos.

This checkout corresponds to the project's `Source_Code` branch. It provides a Python worker, a C#/.NET console host, and small command-line utilities for mock demonstrations and local data export. These building blocks do not form a complete game-playing application.

## Status

The Python source checkout is an in-progress development target. It is not the 1.0.0 Public Beta acceptance package. No live local model, cloud model, broad game compatibility, or real-game acceptance has been verified. The separate 0.0.1 C# preview is an older UI-only shell and does not contain the Python app features described below. <!-- OpenAI-Codex -->

### 1.0.0 Public Beta — Windows acceptance package status

The planned acceptance package is an unsigned Windows x64 Setup EXE or MSI for Windows 10 and Windows 11. It is for acceptance checks and does not mean the product has passed acceptance. To check availability, use only the [latest GitHub release page](https://github.com/KingsleyHK0323/ShadowPlayer/releases/latest) and select a release titled exactly **ShadowPlayer 1.0.0 Public Beta**. Follow the [Windows acceptance instructions](packaging/windows/beta/ReleaseInstructions.md). Download either the EXE or MSI attached to that release. Before installation, verify the selected installer SHA-256 against its matching entry in SHA256SUMS.txt. After installation, **Settings > About, license and privacy** must show **Acceptance build · source commit <40hex>**. Compare all 40 hexadecimal characters with the full public commit for that release. The commit and installer checksum are separate checks. The installer is unsigned. This README does not claim that the package has been published or passed formal acceptance. <!-- OpenAI-Codex -->

### 0.0.1 Public Beta — historical UI-only preview

The independent C# Windows Forms preview source is in `src/dotnet/ShadowPlayer.UiPreview/`. The 0.0.1.0 executable is an older static visual shell. Navigation and Home section selection work while every product feature is disabled. It has no backend connection, network access, window or game capture, user-file access, input recording or sending, or AI. This historical UI-only preview is separate from the Python development checkout and is not the planned 1.0.0 acceptance package. The old 0.0.1 release executable remains unsigned and has not been tested on a target device. <!-- OpenAI-Codex -->

The grid baseline uses synthetic data. Signal Catch below can learn from manual play in its in-app canvas or the separately authorized first-party practice child window. A one-shot preview can capture a selected window or screen region, but broad game compatibility and external device control remain unverified. The optional Playwright adapter opens a blank browser page.

### Signal Catch — local visual play preview

From the Source_Code directory on Windows, run `python src/python/shadowplayer_worker/worker.py --visual-play`. The preview was tested with Python 3.14, Tk and Pillow 13.0.0. Visual modes require Pillow with Windows window capture support.

1. Choose **Manual** and move the paddle with the left and right arrows. Catch ten falling signals.
2. Choose **Teach** and play a round. If a demonstration already exists, confirm before replacing it. The app aligns input with canvas capture times. A single direction tap labels the next observation once. Opposite taps, overlapping keys and opposing active touch contacts make that interval uncertain, so it is skipped. A confirmed label advances the game once using the captured input. A clear release followed by a new direction is kept. A single continuous input keeps its float value, including a real zero. The Teach status shows observed, retained and skipped counts. A skipped interval resets temporal continuity. The old quality summary cannot represent filtered rows and is unavailable for them. Repeated or stale capture timestamps stop recording. The detailed event journal is bounded and memory-only. Training still requires at least 12 samples and two distinct actions. If Escape or focus loss interrupts Teach, retained rows remain available for review as an incomplete round and are not trained. You may add a reviewed AI label or explicitly remove those rows.
3. Choose **Imitate** to see the nearest-neighbor model play. If it has no supported prediction, it stops and asks you to add examples for similar positions or restart in Manual mode; an explicit neutral `0`/`0.0` prediction is a real stay action. **Visual rule** is a separate color-tracking baseline. Compare catches, travel, direction changes and duration.
4. Press **Esc**, select **Stop**, or move focus away to stop. This standalone Signal Catch preview moves only its in-app paddle. It does not send input to another application. <!-- OpenAI-Codex -->
5. Use **Export learning data…** to save a new ZIP before closing. **Load learning data…** validates the package before replacing the demonstration. Select **Imitate** to use it. Unsaved samples disappear on close. The package contains gameplay observations, timing and actions without raw screenshots. Keep it private.

Each non-manual mode starts its canvas observer only after you select that mode. A dedicated in-process capture thread requests only this canvas window and keeps the Tk interface responsive. The session keeps up to eight numeric position and movement observations in memory and detects estimated catch/miss transitions from visible signal resets. The Visual rule uses a motion estimate with at most 50 ms of look-ahead. Stop, Esc, focus loss, window close, malformed frames, exceptions, or a capture/frame gap over 100 ms clears the observation history, pending input transitions, and held-control state, then stops the round. Late images are discarded and closed. The observer adds no desktop-wide capture or system input. The standalone `--visual-play` command remains keyboard-only; it does not capture input from other applications. <!-- OpenAI-Codex -->

### Windows app shell — six integrated pages

Run `python src/python/shadowplayer_worker/scope_preview.py`. One window switches among **Home**, **Game Monitor**, **Teach**, **Imitate**, **AI assist**, and **Learning data** through one shared left sidebar. The sidebar keeps the ShadowPlayer brand, profile link, all six routes, and **Settings** at the bottom on every page; feature pages no longer repeat a separate horizontal page-navigation row. Home retains its **Overview**, **Learning and AI**, and **Safety and scope** sections, its right-side panel, repository links, and policy footer. Game Monitor retains its target controls, preview, and activity inspector. The profile button opens the owner's GitHub page. **Check update** and **Star it on GitHub** both open the repository; neither installs updates nor adds a star.

The Home side panel defaults to **Quick links** for the guide, Discord, and issue reporting. **Settings** can switch it to **Recent learning projects**. Windows displays an empty state until a local learning ZIP is loaded or exported. Selecting a recent ZIP opens the same validated package review used by **Load local learning ZIP…**. Version 6 visual bundles contain one visual dataset and may be split into review projects by normalized region on import. Version 7 keeps each visual dataset as its own review project. Import does not switch the selected imitation strategy. The dedicated visual import keeps the current PlayStyle. The general package import replaces PlayStyle only when the reviewed package includes it and the user confirms. By default, the selected panel and recent-project list are kept in memory for the session. If **Save this preference and recent local ZIP metadata on this device** is checked, the app stores the panel choice and up to ten local ZIP paths, names, sample counts, and timestamps in `%LOCALAPPDATA%\ShadowPlayer\app-preferences.json`. It does not copy ZIP contents. Unchecking consent returns to session-only storage. Recent entries pointing to missing files are omitted when Home opens. A Recent-list or preference-save warning does not turn a completed ZIP export or model load into a failed operation. The shared Settings entry opens these Home-panel and storage-consent preferences from any page.

#### First Signal Catch round

On **Home**, choose **Try Signal Catch** to open **Teach**. Choose **Start Teach** and use the left and right keys on the in-app canvas. Complete the round to train PlayStyle. If a demonstration already exists, confirm before replacing it. **Start supplementary Teach…** keeps the current model until you review and confirm the new round.

Open **Imitate** and choose **Start Imitate** when the selected strategy is ready. The page explains missing examples and unavailable strategies. A round score counts catches. If the model cannot support an observation, imitation stops. Return to **Teach** to record more examples.

To keep the demonstration after closing the app, open **Learning data**, select the learning ZIP and choose **Export selected…**. Use **Load local learning ZIP…** there to reopen a saved package. **Game Monitor** and **AI assist** remain separate, explicitly authorized activities. Signal Catch needs no external window or AI setup.

To use an input-family strategy for Signal Catch, follow these steps.

1. In **Learning data**, select completed manual holdout rows from the same input family you plan to use. Choose **Compare selected human holdout…** and wait for a successful current comparison. Each selected family needs at least one usable holdout row from that same family. If positions overlap between groups, change the holdout selection and run the comparison again. The app does not discard conflicting rows to make a strategy ready.
2. In **Imitate**, choose the family under **Input family** and select **Preview source policy**. After all scored holdout positions are excluded, at least 12 completed training rows from the same family and at least two distinct actions must remain (`PlayStyle.MIN_SAMPLES = 12`). Review the eligible and excluded counts before continuing. The left pane keeps a fixed 480 × 300 game canvas. Its status, results and controls can scroll in either direction when they exceed the fixed column. Strategy controls and the report stay in a vertically scrollable right pane. Text wraps to the available width, and Tab scrolls a focused control into view.
3. Select **Use source policy for Imitate** to opt in, then select **Start Imitate** to begin a round. Previewing and selecting a policy start no round and send no input. Unsupported observations stop imitation. Select **Stop** or leave **Imitate** to restore the previously selected strategy. An imported comparison cannot authorize a policy. After loading data, run a new current comparison.

Keyboard actions are discrete integers. Pointer and controller actions are continuous Signal Catch control values. An observed `0.0` remains distinct from a missing action. When examples from the selected family conflict on direction at one position, the policy can retain label support while withholding the action. Conflicting labels from different input families are never merged. These records describe bounded Signal Catch controls and do not reproduce physical hardware movement. The source policy remains opt-in, and synthetic checks do not establish hardware or real-game acceptance. An opted-in v8 selected export can include original round status and reviewed AI mode alongside row source details, but loading it does not enable a source policy. <!-- OpenAI-Codex -->

<!-- OpenAI-Codex -->

#### User-directed visual teaching — selected regions only

On **Game Monitor**, retain an explicitly authorized selected-window frame or use **Allow one screen region…** for a single image. Apply any black exclusion masks first, then choose **Select visible teaching region**; the region must be at least 16 × 16 pixels and cannot overlap a mask. Grant the separate session-only teaching consent, select the in-app keyboard, mouse, or controller source, choose a label, and press **Start teaching** and **Record shown example**. The preview is focused before it reads teaching keys; no global keyboard hook or external input injection is used. Controller and keyboard action labels are recorded only when explicitly selected. **No action** remains distinct from an explicit neutral `0`.

The preview and prediction are local and advisory. A user label identifies only examples the user reviewed; it is not OCR and does not claim to understand every game or screen. Low support or conflicting examples return **unknown** or **conflict** without guessing. One selected display image can contribute only one example; select a new image generation and authorize the region again to continue. Starting on a selected window starts continuous preview only after the user starts teaching. Stop, Escape, focus or source loss, region changes, and learning-file dialogs stop teaching and release pending input. A file dialog pauses an active preview; cancel or load failure does not resume it automatically.

The selected-window teaching session aligns actions with the displayed frame and the current consent. Release a key to clear its pending action. A held key can be sampled again on a newer frame while the preview has keyboard focus. Controller samples must be recent and match the displayed frame. Frames older than 500 ms and controller samples older than 150 ms cannot supply aligned actions. A current frame can still be recorded with its confirmed label and **No action** when the action cannot be verified. For a single selected image, explicitly mark the action on that image. Use **Mark controller on this image** to read the selected controller for that mark. A mark never carries to another frame. Source changes, pause, stop and focus loss clear pending input. No input history or absolute timestamps are saved. <!-- OpenAI-Codex -->

#### Review the last visual segment

In **Learning data** open **Visual teaching projects**, select one in-memory project and choose **Review last segment…**. The review fits a temporary model using the earlier segments and checks the entire last segment. Use **Cancel or clear review** to close the review. The active project and its model stay unchanged.

The summary shows the training and held-out counts, label coverage and accuracy among replies, and separate action results for examples with confirmed actions. It also shows results without exact training descriptors. Matching descriptors can come from different images, and nearby frames may inflate results. The review sends no actions and does not validate live gameplay. <!-- OpenAI-Codex -->

For **Preview label / unknown** on Game Monitor, choose an enabled **Action source** to check its own supporting examples. Keyboard, mouse manual marking and controller examples are counted separately. Two matching examples from the chosen source are required for an action suggestion. A label can remain supported when the action is unknown. Changing the source clears the previous suggestion. No input is sent. In **Review last segment…**, the summary reports each source separately and identifies combined action scores. The review uses temporary models and cannot establish live gameplay accuracy. <!-- OpenAI-Codex -->

#### Authorized-frame review of selected visual projects

The **Game Monitor** screen-review panel lets you select up to eight fitted visual projects. It shows each project's exact pixel bounds on the current authorized frame after any applied crop and exclusion masks. Selecting projects does not inspect pixels. Review starts only after you preview the bounds and check the explicit confirmation. One click reviews that retained frame once. It does not capture another frame or extend a one-shot screen-region authorization. Results include supported labels, unknown or conflicting outcomes, manual-review states, feature distance, support counts and reviewed pixel areas. Distance is a feature comparison score, not a probability. This is not general OCR or full-screen understanding.

The review keeps at most two metadata snapshots in memory and stores no frame or feature image. A later captured frame clears the visible result rows so an old label is not shown as current, while the prior metadata can remain as a comparison baseline. The comparison is available only when the source, frame size, masks, regions, selected projects and model examples still match. A project change requires selecting and confirming the current projects again. Crop and mask edits change the scope revision without pretending that the retained image is a new capture. Small color details that cannot be confirmed require a manual check; select a smaller authorized region, teach it again and verify it. The review never enlarges a region or suggests an action. <!-- OpenAI-Codex -->

#### Window and display identity checks

Selected-window authorization includes the client dimensions and screen-space bounds, the target-reported DPI, the containing monitor and the validated display topology. Unknown or changed geometry fails closed and requires a new selection. Negative desktop coordinates remain valid for windows on monitors left of or above the primary display. The target-reported DPI is one part of the identity check and does not establish that every DPI transition can be detected.

The one-shot display selector pins the primary display dimensions before it opens. It checks the display geometry before capture, after capture and before delivery. A stale selector token cannot replace a newer source. UI publication rolls back only while its provisional frame is still current. Failed or rejected images are closed once. Capture remains limited to the explicitly selected region or the selected window and never falls back to desktop pixels. Per-thread DPI awareness is restored after each native operation and is not changed globally.

These checks have offline synthetic and fake-API coverage only. No live Windows window, desktop capture, DPI transition, rendered Tk interface or external game was tested. <!-- OpenAI-Codex -->

Versions 6 and 7 learning ZIPs support visual-only data and combinations with PlayStyle and optional temporal data. Version 6 stores a single visual dataset and may split it into review projects by normalized region on import. Version 7 stores two or more selected datasets as separate projects, each with its own labels, actions, input sources and time segments. In the general export panel, no visual dataset is selected by default. A single selected dataset uses v6. Multiple selected datasets use v7. The dedicated visual export remains a v6 visual-only ZIP. A general export can also include a trained PlayStyle model and its optional temporal mapping. The preview reports exact archive and entry sizes and SHA-256 values, project counts, labels, actions, input sources, provenance and fields. The separate operation log is previewed with frozen event and review counts, byte size and SHA-256. It is never added to a learning ZIP. Loading requires confirmation and restores no capture, input or AI permission. It does not switch the selected imitation strategy. The dedicated visual import keeps the current PlayStyle. The general package import replaces PlayStyle only when the reviewed package includes it and the user confirms. Visual rows store reduced 24 × 16 brightness and 6 × 4 colour values, a normalized selected-region rectangle, confirmed labels, per-segment relative milliseconds and explicit action/input-source labels. These values may still reveal visible details. Source images, excluded or unselected regions, window titles, file paths and device IDs are not included. Labels containing a currently configured API key are rejected before teaching, preview or saving. ZIPs are not encrypted. Visual teaching remains an in-progress local prototype. Screen-reader rendering, real hardware, broad game compatibility and live application acceptance have not been verified. <!-- OpenAI-Codex -->

#### One-time direction message to a selected window

On **Game Monitor**, authorize a selected window, start its preview and pause on a fresh frame. Choose **Up**, **Down**, **Left**, or **Right**, or choose **Use keyboard suggestion** only when at least two matching examples from the current keyboard source support the same exact direction action of +1 or -1. Confirm the one-shot action in the dialog. **Cancel** is selected by default, and each attempt needs its own current confirmation. After confirmation, monitoring stops and the previous AI authorization is revoked. The app asks to move foreground focus to the selected window, then rechecks focus, the mask, window identity and current authorization before queuing one fixed direction message. Success means only that a message was queued. It does not confirm delivery or execution by the target. The app does not retry or maintain continuous control. A one-shot screen-region selection cannot authorize an external input message. This path is separate from Signal Catch in-app paddle controls and has synthetic, non-GUI coverage only. <!-- OpenAI-Codex -->

#### Local bar-fill estimates

On **Game Monitor**, expand **Measure bar fill…** while an explicitly authorized selected-window preview is paused on a current frame. A one-shot screen-region image cannot be used. Set **Fill starts at:** to the direction in which the bar fills, then select an inner rectangle by dragging or enter source-pixel **X**, **Y**, **Width**, and **Height** and choose **Apply X / Y / Width / Height**; both methods show the same rectangle. Starting a new drag clears the old rectangle, and cancelling or rejecting a drag leaves no stale selection.

Choose **Sample endpoint colors** to preview the two edge colors. The preview is provisional. Confirm explicitly that the chosen direction's first edge is fill and its last edge is background on that same frame before calibration; no role is preselected. Reversing direction reverses the reported ratio. This estimates color coverage only and does not infer what the bar means in a game. Calibration shows its estimated pixel length and percentage. To compare a later frame, use the existing preview yourself, pause on its newer authorized snapshot, and choose **Measure current paused frame**. The panel never starts, resumes, or captures a preview automatically. It shows the frame IDs and relative capture times, estimated filled pixels over the axis length, readability cues, and the change from calibration. Unknown results explain why and what to check next.

The measurement describes only color coverage inside the selected unmasked rectangle. It does not identify a game meaning, use OCR or AI, or send an action. A current operation keeps only two RGB colors and numeric results; it retains no extra image. Clear, source or mask changes, focus loss, leaving Game Monitor, and stale frame ordering discard the selection and reading. These paths have offline synthetic and fake-widget coverage only; no rendered Windows UI, real screen, or real window was tested. <!-- OpenAI-Codex -->

#### Windows app terms, privacy and accessibility notice

Before the six-page Python app shell starts, it shows a scrollable offline notice (version `2026-12-16-r1`, last updated `2026-12-16`). The gate runs before saved app preferences are loaded or Windows targets are enumerated. For a source checkout, use the fixed identity **Development build from source checkout** and **Build source not verified**, based on the documented development reference `5f0e2f9`. These labels do not verify the exact source used by a built file. Only a frozen acceptance installer may display `Acceptance build · source commit <40hex>` after the embedded source SHA-256 exactly matches the frozen package commit. After installation, compare that commit with the release information and verify the selected package against `SHA256SUMS.txt`. The separate C# UI-only preview remains version `0.0.1.0` and provides page navigation only. The agreement checkbox starts unchecked. Continue is disabled until it is checked. Cancel, Escape, and closing the notice exit without starting the app shell. <!-- OpenAI-Codex -->

**Remember this decision on this device** is a separate, unchecked choice. Without it, the decision is session-only. When selected, the app stores only the notice version in `%LOCALAPPDATA%\ShadowPlayer\notice-acceptance.json`; a missing, damaged, or outdated record requires the notice again. Every substantive notice revision must use a new version; same-day revisions use a suffix such as `-r2`. Settings > About, license and privacy provides the same local information and a way to withdraw the remembered decision; withdrawal invalidates only that notice version and closes the app. Notice acceptance does not enable preference storage, capture, or AI requests. Capture still requires its own target authorization, and each AI request still requires a separate confirmation.

The startup notice, Settings, Game Monitor, AI assist, and Learning data provide visible terms, privacy, copyright, accessibility, or data-use links. Select a link to view the Windows app terms, privacy practices, copyright, or accessibility information in your browser. Links open only after selection. Notice and About text can be enlarged, scrolls independently of fixed action buttons, and provides keyboard focus traversal. This code-only check does not establish rendered Windows layout, screen-reader behavior, or accessibility conformance. <!-- OpenAI-Codex -->

For an isolated visual navigation check, launch `python -m shadowplayer_worker.scope_preview --ui-test-screen2` from `Source_Code/src/python`. This test-only option opens a window titled **ShadowPlayer UI Test — Screen 2** at `1600x900+2000+50`, skips loading saved user preferences, and disables external-window enumeration and display-region capture. It does not change the normal launch geometry or create a persistent app setting. Use it only when Screen 2 has the documented bounds `X=1920, Y=0, W=2224, H=1080`.

On **Game Monitor**, choose a visible window and select **Allow selected window** to authorize one client-area snapshot. **Start preview** then refreshes only that selected window at up to four snapshots per second. **Pause** retains the current frame and authorization; **Stop and revoke**, Esc, window identity changes, application focus loss, returning Home, or closing the app stops monitoring and clears the retained frame. The app checks foreground process and selected-window identity before and after capture, before queue publication, and again before the UI accepts a frame; unknown foreground identity fails closed. Capture uses `PrintWindow` for the authorized client only and never falls back to desktop capture. Some games may return blank pixels or block capture.

**Mask next drag** blacks out the outward-rounded rectangle in the retained pixels and closes the original unmasked frame. The thumbnail, local analysis, later capture frames, and any vision request use the masked pixels. You may continue by narrowing the retained frame. Each crop must be a strict half-open child of the current frame. Only intersecting masks are carried into child coordinates and reapplied as opaque black, so a crop cannot restore masked pixels or enlarge the authorized region. A crop with no visible pixels is rejected. Repeated crops remain inside the original source bounds. For a selected window, later preview captures use the narrowed bounds and masks. A one-shot display selection remains one retained image. If the app cannot verify the primary display geometry, move ShadowPlayer to the primary display and select and authorize the region again. Selected-window cropping remains available. **Stop and re-select to clear masks** clears the old frame before another source can be captured. Continuous preview binds the selected rectangle and its immutable masks before capture, and applies masks before a frame enters the UI queue. Masked comparisons keep only an in-memory masked baseline for the current scope. These boundaries have offline image/fake-capture coverage only. No live window or rendered UI was tested. <!-- OpenAI-Codex -->

**Allow one screen region…** is a separate, one-time display capture. It authorizes only the selected rectangle for the retained image; it never enables continuous desktop monitoring. This path requires the same image, rectangle, masks, app foreground identity, and request configuration to remain current before confirmation, before transport authorization, and before a response is shown. Focus loss, an unavailable PID, target replacement, scope changes, stop, or a page transition clears the retained scope and invalidates pending results. A request already sent cannot be recalled, but its late response is discarded. A display-region selection is not treated as a window target and cannot start continuous preview. <!-- OpenAI-Codex -->

**Teach** embeds the existing Signal Catch practice game in the same window. Select **Start Teach** to observe only that in-app canvas and pair its pixels with keyboard or explicitly enabled local input. **Input device settings…** defaults to keyboard arrows; every additional source starts unchecked. The Windows backend reads selected WinMM slots (up to six axes, buttons, and POV) and a canvas-only WM_POINTER handler for touch and pen. Mouse and touchpad cursor input share a path where Windows cannot distinguish their origin; Windows 11 `PT_TOUCHPAD` registration is used only when available. Calibrate min/center/max, dead zone, inversion, axis, buttons, and POV mappings before starting. Accelerator, brake, clutch, and throttle bindings default to unipolar with zero at minimum; users can select zero at maximum. Rudder pedals default to a bipolar center and can be recalibrated or switched to unipolar. Multiple sources combine by strongest magnitude; equal opposing controls become neutral. Sources are polled only while Teach runs and the practice canvas is focused, and stop, Esc, focus loss, page changes, or disconnect releases held state. Settings are session-only; no device names or IDs are saved. Starting a regular Teach round with existing samples asks before clearing them. **Supplementary Teach** records a separate round while the current model remains active. Its rows stay pending until explicit review and confirmation. Interrupted rounds are inspect-only. A confirmed append can be undone until the next learning-data change, and undo does not restore session permission. Temporal inclusion is a separate opt-in and does not switch the selected imitation strategy. Mixed-source and reviewed AI rows retain per-row provenance in v5 packages; uniform manual-source data keeps the earlier compatible format. A stopped, unfinished regular round leaves its recorded numeric rows visible as **Incomplete Teach** and does not fit a temporal model. Complete a regular round to train the local PlayStyle model. **Imitate** runs the explicitly selected strategy on the same in-app canvas and stays disabled until that strategy is ready. These pages do not capture or control another application. Real-device and rendered-UI acceptance remain unverified. <!-- OpenAI-Codex -->

#### Read-only supplementary Teach comparison

Before an explicit append, **Compare with existing model…** evaluates the pending Signal Catch round against a frozen copy of the model and observations from before that round began. Each prediction uses only the current row and earlier eligible observations. The demonstrated action is compared only after the prediction is made. A separately labeled fixed-`dx` rule is a reference, not a fallback or a source of training labels. The comparison can be cancelled and does not change the active model, selected strategy, saved rows, undo state, or session permissions.

The view puts a short result summary above the scrollable group totals and row details. It separates previously seen and unseen positions, manual input sources, supported predictions, conflicting or insufficient evidence, unavailable models, unknown predictions, and explicit zero actions. Temporal results show when a time gap or source change resets their context. A zero prediction is a real neutral action; unknown is a refusal to predict. This replay comparison is not gameplay, a win rate, or an independent holdout test. It uses local synthetic-code paths only. No rendered UI, real game, or real input device was validated. <!-- OpenAI-Codex -->

The same comparison also shows when adjacent observations enter zero, leave zero or reverse direction. Choose a strategy and use **Find first timing difference** to select the first proven missed or extra transition. When none is proven, the first undetermined transition can be selected. The timing columns show the original rows and times. An early or late offset is shown only when the remaining transition can be paired uniquely within a continuous, comparable run. An exact or conflicting transition of the same kind prevents pairing across it. Conflicts distinguish opposite directions of the same type from different transition types. The search selects the earliest actual difference and explains when comparison is unavailable. Gaps, source changes, mixed input and unknown predictions prevent pairing. Offsets describe observation times and do not establish key duration, reaction time or cause. <!-- OpenAI-Codex -->

#### First-party offline Practice child window

On **Game Monitor**, choose **First-party Practice…** only after stopping and clearing any selected-window or display scope. The entry opens only the fixed local ShadowPlayer Practice child process after an explicit confirmation; it does not enumerate or choose another application. The child is verified by its process and window identity before the user separately authorizes one round and its first image. The ordinary Game Monitor source, frame, and one-shot selection cannot be reused. Choose one mode per round. **Teach** uses only explicit actions in the focused practice Canvas and leaves numeric rows pending for the existing Teach review and confirmation flow. Keyboard actions remain integers; pointer and controller values remain continuous. No missing input is filled with an automatic neutral action. A completed round is pending explicit review, while a valid 18-step landing miss is available for inspection or discard only and cannot be appended or trained. Interrupted rows also remain inspect-only. **Preview** is read-only and sends no action; zero is shown as an explicit neutral suggestion, and a completed-frame message appears only after the authorized image was actually read. Missing policy, insufficient nearby examples, and conflicting examples are reported separately. **Imitate** uses only a ready, explicitly selected PlayStyle or the separately selected experimental keyboard decision tree; no fallback is chosen. The keyboard tree is opt-in, requires verified manual-keyboard rows, and is limited to non-evaluation Preview or Imitate. Temporal remains selected but unavailable at the four-image-per-second limit. Dry starts are the default. Reserved evaluation starts require a separate explicit choice and are available only to Imitate with the supported selected strategy.

Each round is limited to 30 seconds, one action per fresh image, at least 250 ms between images, a 500 ms image-age bound, and an explicit stop on focus, identity, timing, or parsing failure. Results show the start once, a readable source and terminal status, elapsed time, action count, and landing distance when available. A policy fingerprint is shown only when a policy applies; manual Teach and no-policy Preview identify it as not applicable. These development-only synthetic checks do not establish Windows child-process, rendered UI, physical input-device, or real-game acceptance. The separate B3/B4 hands-on evaluation remains pending. <!-- OpenAI-Codex -->

In the first-party Practice window, only one step can be in progress. Right before sending it, the host checks the target, your permission and the time limits. If you stop before the final check approves the step, the host sends nothing. A step already approved may go through and cannot be recalled. Practice counts it only if it accepts a valid reply before you stop. The window keeps the result as it stood when you stopped. Later replies are ignored, and the step is never retried. These checks were tested with simulated inputs and messages. Windows delivery, physical devices and real games remain unverified. <!-- OpenAI-Codex -->

The input adapter uses the Windows [WinMM `joyGetPosEx` interface](https://learn.microsoft.com/en-us/windows/win32/api/joystickapi/nf-joystickapi-joygetposex) for selected joystick slots and [WM_POINTER pen data](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-getpointerpeninfo). On supported Windows versions it also uses [RegisterTouchpadCapableWindow](https://learn.microsoft.com/en-us/windows/win32/input-precisiontouchpad/registertouchpadcapable) for app-window-scoped touchpad gestures. These references describe the API scope; this checkout has not been accepted against physical devices.

The **Teach** page shows observed, retained and skipped counts for the current round. Uncertain intervals are excluded from current teaching. Legacy quality counts describe directional rows and merged taps when no rows were filtered and a matching summary is available, or when an older package contains that summary. A restored legacy summary cannot establish that a new interval had zero input. Keyboard actions remain discrete; enabled analog and pointer controls add normalized `[-1, 1]` action values for continuous practice and imitation. ZIP versions 3 and 4 support those numeric values without device names, IDs, raw pointer coordinates, or event history. Versions 4 and 5 carry bounded source and consent categories. Version 5 preserves per-row sources and may include an opt-in temporal policy. Version 8 can optionally preserve each selected row's recorded original round status and reviewed AI mode. The chronological holdout score describes PlayStyle only. The temporal policy is not reported as evaluated. `PlayStyle.predict` returns an integer for supported discrete-action models, a float estimate when a model contains continuous actions, or `None` when available evidence is insufficient. The main app learning-package loader accepts versions 1 through 8. Version 6 contains one visual dataset and may route it into multiple review projects by normalized region. Version 7 keeps its visual datasets as separate projects. Neither format automatically selects an imitation strategy. Continuous float actions remain invalid in the legacy formats that do not support them. Older code that predates version 3 cannot load packages containing continuous values. Incomplete Teach status is shown in the active app session. Package rows preserve numeric data and source provenance but do not claim a completed round. <!-- OpenAI-Codex -->

**AI assist** uses the existing one-shot local/cloud provider flow. Going from Game Monitor to AI assist pauses continuous preview and keeps the already authorized frame for review. Returning to Game Monitor leaves preview stopped and the same frame available; choose **Start preview** to resume. Leaving either page for Home, Teach, Imitate, or Learning data stops capture and clears the retained external scope. Every model request still requires its own confirmation, and a suggestion never controls a game. **Read selected region (vision)…** is a separate read-only request for the currently selected, already masked frame (up to 8,192 pixels per side, 16 million pixels and 2 MiB PNG). It reports all validated model-returned text fields (text, language, confidence, optional value and bounds), UI events, and local masked-frame change summaries; the scrollable right-side result panel does not claim complete OCR or all-interface understanding and cannot return an action suggestion. Text-only mode explicitly reports that it sent no image and performed no OCR. The first comparison frame becomes an in-memory masked baseline for that scope; changing or revoking the scope clears it. A fresh vision-review checkbox and confirmation are required for every image send. Provider refusals, mixed tool/refusal content, non-assistant roles, blank action reasons, malformed Unicode, and incomplete responses are rejected without retry or model switching; successful offline fixtures may omit optional completion markers.

Text remains the default. DeepSeek vision is offered only when the configured model name is exactly `deepseek-flash` and you explicitly select Vision. Before confirmation, the app shows the provider, connection mode, protocol, exact endpoint and model, exact numeric context JSON, JSON body size and SHA-256, and, for image requests, image dimensions, byte size and SHA-256. The app sends that same prepared request body only after one-request confirmation and the existing scope check. API keys are used only in authentication headers and are not included in the preview or JSON body. Changing the provider, connection mode, model, endpoint, API key or request mode immediately clears old consent and results. Provider, mode, model and endpoint changes also clear the old API key; key entry itself remains editable, and changing between text and vision does not clear it. Returning a field to its previous value does not restore prior consent. Custom targets are identified as user-configured and are not presented as provider-operated. A local connection reaches only the configured local endpoint; the app cannot verify whether that service forwards data. Ollama users control its cloud setting in Ollama, and the app does not change it. Explicit cloud-tagged model suffixes are refused on local Ollama and custom loopback endpoints while ordinary model names containing “cloud” remain valid. <!-- OpenAI-Codex -->

#### Local masked-frame comparison

In **Game Monitor**, select one already authorized window and choose **Use current frame as reference**. Wait for a later authorized preview frame, then choose **Compare current with reference**. Use **Show comparison details** to review pixel and grid counts, or **Clear** to discard the reference. This is a manual comparison: the app does not capture automatically or add capture permission. A one-time screen-region capture cannot be compared across separate captures.

- Local frame comparisons use exact changed-pixel counts over the union of visible, unmasked pixels. A nonzero change below 0.1% is shown as `<0.1%`; a partial change is never rounded to 100%.
- Read-only AI comparison uses a prior masked frame only when it belongs to the same authorized scope and both its frame ID and monotonic capture time are strictly earlier than the current frame. Otherwise, the current request remains available as a single-frame review and frame changes are unknown.
- A manually saved local comparison reference and the AI reading baseline share one retained reference slot. Saving a manual reference discards the AI baseline. While the manual reference exists, confirmed AI reading can continue as a single-frame request without reading or creating an AI baseline. Clearing the manual reference does not restore the discarded AI frame.
- Earlier masked images and local comparison summaries remain on this device and are excluded from the prepared AI request. The confirmation explains the frame pair and that it is not sent. Numeric conflict checks are conservative same-field review safeguards, not general OCR.
- Offline code checks use synthetic images, values, and an in-memory fake transport. No rendered GUI, real screen, or external AI service was tested.

<!-- OpenAI-Codex -->

#### Export selected numeric examples

In **Learning data**, select rows in **Review local examples** and choose **Export selected examples…**. Review the counts, sources, one reload prediction, ZIP entries, size and SHA-256 before confirming. The copy uses the selected rows in their original order. It requires at least 12 examples and two distinct actions. The latest comparison excludes its holdout positions for the current app session. If the data changes, rows at those positions remain excluded even when their IDs change. Data with no matching positions can be selected. If the positions cannot be checked, select current holdout rows and run the comparison again.

Supplementary Teach rows retain their local round identifiers in the review table. Comparisons assign unique identifiers within the comparison file and show the local identifier alongside the file identifier in the report. Selected exports keep the original row order and continue to exclude matching holdout positions.

After you confirm a comparison and it starts successfully, its human holdout positions replace the session's selected-export exclusions. The exclusions follow matching positions across ZIP reloads and row IDs. They remain in effect if the comparison later cannot produce a report. Cancelling or failing before startup keeps the previous exclusions. The model, review rows, strategy and original files remain unchanged.

The copy contains a separate PlayStyle model and per-row source categories. It excludes Temporal, visual projects, logs and unselected rows. The default v5 ZIP omits round status and AI mode. To include recorded fields, select **Include original round status and AI mode in selected ZIP** before exporting. This creates a v8 ZIP that older app versions cannot read. The preview shows counts for the selected rows and their relative time range. A status describes the original round, and the selection may cover only part of it. Unknown fields remain unknown. If no selected row has recorded status or AI mode, clear the option to export v5. The option clears after an export attempt or a selection change. The active model and imitation strategy remain unchanged. Choose a new file name. Existing files are preserved.

<!-- OpenAI-Codex -->

#### Optional round status in learning ZIPs

In **Learning data**, select a trained PlayStyle model and choose **Include round status and AI mode in the learning ZIP** if you want to keep these recorded fields. The option starts off. Review the version, counts, size and SHA-256 before confirming the export. The option clears after the export attempt.

This creates a v8 ZIP when the exported rows contain recorded status or AI mode. Older app versions cannot read v8. The ordinary export remains available with the option off. Older ZIPs do not record these per-row fields, so their completion status and AI mode remain unknown after loading.

Manual rows qualify for human holdout or manual comparison training only when marked completed. Interrupted and unknown rows remain available for supported imitation uses. Loading does not grant capture, input or AI permission or select Temporal. The saved status is a local claim and does not prove who produced a row.

<!-- OpenAI-Codex -->


#### Review a supplementary Teach round

Open the pending round in **Teach** to inspect its original rows. Use the view and source selectors to find direction changes, direct reversals or zero observations. Use **Previous shown row**, **Next shown row** and **Show all rows** to navigate. The detail below the table compares the selected observation with its original predecessor. A segment boundary prevents movement comparisons across a skipped interval.

Direction changes use adjacent observed signs. A direct reversal requires opposite nonzero signs. Continuous amounts can change without a direction change. Older zero values can include uncertain intervals, and observation spacing does not show how long a key was held. Mixed sources do not identify a single device.

Review the whole completed round before comparing or confirming an append. Filters affect the displayed rows only. Interrupted and stale rounds remain available for inspection or discard. Capacity can prevent appending a whole round. The temporal option requires explicit selection. This review does not replay input or train the model by itself. <!-- OpenAI-Codex -->

#### Compare local screen reviews

In **Game Monitor**, preview and confirm the selected project bounds for one paused frame. Use the existing preview controls to obtain a later authorized frame, pause it, then preview and confirm the same bounds again. **Compared frame** shows **Same label**, **Different label** or **Not comparable** for the supported classifications. The status details separately report whether the selected region has the same visible pixels. A label can stay the same while the region changes. The meaning and order of any changes remain unknown.

The comparison covers only the two explicitly reviewed regions on matching authorized frames. Masks block intersecting regions. Changing the source, projects, selection or masks, clearing the review, or losing authorization discards the local baseline. The app keeps a short-lived keyed summary in memory for comparison. It does not save or send the summary. The review cannot identify arbitrary screen content or events between frames. <!-- OpenAI-Codex -->

After two comparable local reviews, the status details show each project's earlier and later supported labels in capture order, with the frame numbers and capture clock times in milliseconds. An unknown, conflicting, blocked or manual-review result remains unconfirmed. Changing the review scope or losing authorization clears the comparison. These labels describe the local project classification and do not establish the meaning of events between frames. <!-- OpenAI-Codex -->

When you select one project, the bounds preview explains the optional local patch comparison. Confirm each paused frame separately. The app compares the central 16×16 px patch within the selected region and searches up to 8 px on each axis. The region must be at least 32×32 px and clear of exclusions. A unique detailed match can report a shift, including zero. The first usable review needs a later confirmed frame. Repeated patterns, changed pixels or insufficient detail can leave the shift unknown. The result describes the visible patch in two frames and cannot establish object identity, speed or events between them. <!-- OpenAI-Codex -->

#### Locate a reviewed result

In **Game Monitor**, select one row under the local screen review results and choose **Locate on frame**. For a verified vision response, select a Text or Event observation beside the AI result and use the same button. The AI assist page also provides this preview. Choose **Close preview** when finished. The outline appears only on a temporary, read-only copy of the current paused, authorized frame. Small regions may use a closer view. The pixel coordinates refer to the original selected frame.

The local result shows a confirmed label only when the local review supports it. Unknown, conflicting and manual-review results need your attention. AI confidence is reported by the model and may be incomplete or mistaken. Masked regions and text-only responses cannot be located. Changing the frame, selection, scope or page, resuming preview, or losing authorization closes the view. Locating a result does not capture another frame, send an image, save a file or accept a label. <!-- OpenAI-Codex -->

#### Search for a taught label on one frame

In **Game Monitor**, pause an already authorized source and select exactly one fitted project in the local screen review list. Choose a taught label that has at least two examples, then select **Search on this frame**. The bounded local search checks the current masked frame against the selected label's visual examples. It reports one supported position or explains when the evidence is unknown, conflicting, ambiguous, blocked or incomplete. A box appears only for a supported result. Support counts describe matching examples, and feature distance and margin are model measures rather than probabilities.

The search uses the paused frame and its existing exclusion masks. It does not capture another frame, send an image to AI, send input, change the model or save a result. A newer frame, changed project or label, changed scope, page change, cancellation or lost authorization clears the search. These checks use synthetic images and fake UI callbacks only. No rendered Windows interface or real game screen was tested. <!-- OpenAI-Codex -->

#### Visual response pixel-boundary review

Both read-only image interpretation and Signal Catch vision responses are checked against the exact selected crop and its current exclusion masks before display or review. Masked PNG preparation reapplies projected masks after each resize, and the preview hash and transmitted bytes come from the same prepared image. Any reported text or event box that touches a masked pixel rejects the entire response. Fully masked crops are rejected before confirmation. Signal Catch vision keeps the exact 480 × 300 image size and is rejected before confirmation if preparation changes those dimensions.

The result panel shows the capture time, authorized source rectangle, half-open pixel bounds in the selected crop and sent PNG, visible and masked pixel totals, observation-box union area, and unobserved area. Box coverage is geometric coverage, not an understanding or accuracy score. Confidence values retain the model-reported value. The app's inclusive 0.75 evidence threshold is a separate rule. A same-field numeric conflict blocks acceptance of the entire response even when another observation has sufficient evidence. Insufficient or conflicting visual evidence disables acceptance and is checked again by the review handler. Configured secrets are checked before and after display sanitization. Text-only numeric review keeps its existing path. Local change-grid cells without a qualifying observation-box overlap are marked for manual confirmation. No action or event order is inferred from pixel changes. These paths have synthetic and offline code coverage only. No live provider, real screen, or rendered UI was tested. <!-- OpenAI-Codex -->

**Compare scene categories locally** is off by default. Keep **Game Monitor** open for both readings. Its opt-in checkbox is shared with **AI assist**, which uses the retained paused frame. Changing pages clears the comparison. Select the same authorized window and region, then review and confirm **Read selected region (vision)…** on a paused frame. Choose **Start preview** and wait for a later frame. Choose **Pause**, then review and confirm **Read selected region (vision)…** again. Captures must be no more than 30 seconds apart. The in-memory reference expires after 30 seconds. Each vision request follows the selected provider and may send data to that provider. The local comparison sends no additional request or comparison data. Results follow capture time, not response-array order, and show both times and their interval. Only supported categories in the same crop-relative half-open pixel region are compared. A one-sided report means the other response did not report that region. Changed, uncertain or conflicting reports need manual review. Categories do not identify objects or infer actions or events between frames. Different windows or authorizations cannot share a comparison. <!-- OpenAI-Codex -->

**Learning data** shows the shared local demonstration count and readiness, loads a validated v1–v8 local learning ZIP after explicit review, and exposes the selectable learning-ZIP and operation-log exports shown on Game Monitor. Confirming a package replacement stops the in-app Teach and Imitate rounds and clears the prior authorized image, masks, baseline, AI result and visual teaching scope. Loading requires fresh source authorization before capture. Cancelling or rejecting a package keeps the model and project data, stops teaching, withdraws teaching consent and leaves preview paused. Before saving, the app previews the exact ZIP snapshot, archive and entry sizes and SHA-256 values, fields, provenance, evaluation availability, visual-project boundaries and selected data. Confirming saves those same bytes exclusively. A selected operation log is frozen before preview and shows its event and review counts, byte size and SHA-256. It is saved separately and is never added to the ZIP. If the second file fails after the ZIP succeeds, the status reports the ZIP as saved and the log as not added. Existing and competing files are preserved. Version 5 may store per-row sources and an opt-in temporal strategy alongside PlayStyle. The standalone Signal Catch window refuses newer packages whose strategies it cannot preserve. The separate JSON operation log may contain timestamps, status, selected-rectangle coordinates, model names and user or AI review reasons, so inspect it before sharing. Current configured API keys are rejected if they appear in visual labels or log contents. Learning ZIPs contain no screenshots or credential fields. External-game training, external-window input capture and AI takeover remain unavailable. The selected input backend only drives the in-app Signal Catch practice canvas. <!-- OpenAI-Codex -->

#### Verified local export snapshots

Before confirmation, review the selected export category, destination file type, exact byte size, SHA-256 and frozen contents. Learning ZIP, visual-project ZIP, comparison-set JSON and operation/review-log JSON exports recheck their relevant selection and source state after each dialog; an empty visual selection is tracked without reading unselected project contents. Only one export may run at a time. Existing files are never overwritten. The app reports an output as saved only after a bounded read-back matches the reviewed bytes and the destination is still the same regular file. If a two-file export partly succeeds, verified and unverified outputs are reported separately and left in place. These identity checks reduce path-substitution risk but cannot eliminate every operating-system race.

Pending Teach rows are excluded from learning ZIPs. ZIP versions 1–7 do not retain each demonstration's round-completion flag, so completion is unknown after reload; known interrupted rows are identified before export. Ordinary ZIPs retain reviewed AI source categories but not local/cloud mode, which reloads as unknown. Use **Preview and export comparison set…** when a comparison file must preserve known AI modes; that file does not save a model. <!-- OpenAI-Codex -->

#### Safe learning updates

On **Learning data**, select reviewed rows and choose **Remove selected and retrain** to prepare a replacement. Review the confirmation before applying it. The app checks that the learning data, selected strategy and workspace still match before publishing the replacement. A failed controller or project update stops the change. If a controller cannot restore its prior policy, reopen the stopped controller before using it again. Loading a local ZIP or opening it from Recent uses the same checks. Preview and teaching stay stopped after scope is cleared. Select and authorize a window again before using it. Changes to the display or Recent list can fail after a successful update. The app reports that the learning data was updated. <!-- OpenAI-Codex -->

#### Offline comparison of reviewed learning examples

On **Learning data**, the **Included in** column shows whether a manual Teach row is **Completed**, **Interrupted**, or **Not recorded**. Only rows marked **Completed** can be selected with **Compare selected human holdout…** or included as manual comparison training. Interrupted and unrecorded rows remain available to the existing imitation model. The comparison reports how many rows were excluded for each reason. Accepted AI rows keep their separate local, cloud, or unknown groups. If no completed manual rows are available, record a complete Teach round and try again. To preserve declared comparison partitions, use **Preview and export comparison set…** before exporting a learning ZIP. Ordinary ZIP versions 1–7 do not retain the completion flag for each round, so reloaded manual rows have unknown completion. A saved comparison set can be reviewed offline. Its declared partitions cannot establish original completion or independent testing. This retrospective comparison leaves the active model unchanged. <!-- OpenAI-Codex -->

Every available group uses the same holdout. Correct, incorrect, and unknown/refused counts use the full holdout denominator. Coverage is supported rows divided by holdout rows. Direction accuracy counts supported rows only. Continuous magnitude error appears only when both the reviewed action and prediction are continuous values. Paired outcomes rank correct above unknown/refused above incorrect. This ordering is not a success-rate claim. The report lists affected sample IDs, human directions, and each available group’s predictions. It shows at most 200 affected rows. Full-set totals remain unchanged and the exact omitted count is shown. Missing AI groups receive no substitute baseline score.

**Preview and export comparison set…** creates a separate versioned `.spcompare.json` file after showing its exact size and SHA-256. It contains the numeric rows, sample IDs, source categories, AI mode, and training/holdout partitions needed to recompute the comparison. It excludes screenshots, review reasons, AI response text, provider or model names, API keys, full endpoint URLs, window titles, and file paths. Treat numeric examples and labels as sensitive local data. Loading recomputes the comparison without changing the model or strategy. Preview and teaching remain paused or stopped. Existing learning ZIP v1–v6 contents remain unchanged. <!-- OpenAI-Codex -->

#### Local historical Teach review

First open **AI assist**, choose **Configure AI…**, and verify a text-only **Ollama local** model in memory. No screen permission or new frame is needed. Return to **Learning data** and choose **Compare selected human holdout…** with at least one completed human holdout. Select one completed, unused manual direction from the training rows and choose **Review selected row with local AI…**. Its `dx` and `dy` position must be unique across the training rows, holdout and previously accepted AI rows. The full manual group and the group without the selected answer each need at least 12 rows and two directions, so keep at least 13 manual training rows with both directions remaining.

Review the exact request and confirm before the single local send. It contains fixed instructions and only the selected row's `dx` and `dy` values. It excludes the original answer, row ID, source, timestamp, other rows, images, history and an adoption reason. Unknown replies and confidence below 0.75 cannot be adopted. Choose **Adopt suggestion for comparison…**, enter a short reason and confirm to compare the manual baseline, the manual set without the selected answer, and that same set with one new local annotation against the same holdout. Previously reviewed AI rows are counted separately and are not added to those groups. The comparison scores direction only. Other continuous control values, including an observed `0.0`, remain unchanged and their magnitude is not measured. The original examples and active model remain unchanged. The reason is shown only during this session and is not saved or exported. Choose **Reject suggestion** to clear it. Choose **Preview and export isolated comparison…** to save a separate `.spcompare.json` after confirmation. This local comparison does not control a game or establish real-game performance. Changing the selection, data, page, settings or permission clears the current suggestion and comparison copy. If AI settings change or you leave the page, compare again before requesting another review. <!-- OpenAI-Codex -->

The local historical request uses a 20-second transport timeout and a 30-second app wait by default. In each request preview, you may select **Allow more time for this local request only** to use a 60-second transport timeout and a 70-second app wait for that request. The app wait begins after you confirm **Send this request once** and includes the local model check and one transport attempt. The model metadata check keeps its existing 3-second limit. The choice is not saved to settings, exports, files or logs and returns to the default for the next request. If the app wait ends before the one-send gate is reached, no chat request was sent. After the gate is reached, the local service may already have received the request. A timeout does not mean that service processing stopped. The app does not retry and discards a late reply. The app shows fixed categories for a model or request state that could not be verified before sending, cancellation or busy state, timeout, connection or HTTP failure, oversized replies, unverifiable replies, and unknown failures. <!-- OpenAI-Codex -->

For local historical review, fixed messages separately identify metadata connection or timeout failures, a selected-model identity or capability check that did not pass, a stale check (**PRE_SEND_STALE**), and an invalid request or claim (**PRE_SEND_INVALID**). Raw reply text is not retained. <!-- OpenAI-Codex -->

The page also provides a local learning-data workspace. Choose **Create game folder…** to create a separate game-data root or **Add game folder…** to connect an existing one for this session. Same-named games are distinguished by the shortest parent-path suffix. Search checks file names and paths only; choose whether to search the current root or all open roots, then filter by JSON, JSONL, SQLite database, learning ZIP, or folders. Open JSON/JSONL files in separate tabs to edit their original text. Malformed files remain editable; **Validate** reports JSON line and column errors or JSONL line errors, while **Format** keeps malformed JSONL rows unchanged. Tabs retain their individual edits and show an unsaved marker. The visible **Undo edit**, **Redo edit**, and **Compare draft** controls operate on the current tab; comparison uses the file's current on-disk text as its baseline. Unsaved drafts are protected when switching tabs, roots, pages, or closing. Right-clicking a tree item opens a supplemental menu in normal selection mode; blank space clears the focused row. In **Select items** mode, checkboxes are the only batch target source, hidden/filtered rows and focused unchecked rows are excluded, and the context menu pauses to avoid confusing focus with the batch. Use **Toggle selected row** as the keyboard-accessible checkbox alternative. The workspace adds no product-specific shortcuts. <!-- OpenAI-Codex -->

Windows may show a long path and a system-verified short-name path differently even when both identify the same selected workspace root. Workspace operations must remain inside that selected root. Path traversal and detected reparse points or junctions inside the root remain rejected. If the app cannot verify that two path spellings identify the same location, select the folder again with the folder chooser. You do not need to create a short path yourself. <!-- OpenAI-Codex -->

Visible actions create files/folders, save, reload, validate, format, import/export copies, rename, move, and move selected items into recoverable workspace trash. Multi-item move, export, and recoverable delete are preflighted and staged; detected failures roll back, and incomplete rollback retains the recovery path for inspection. Import/export refuses overwrites. Explorer drop and **Import file…** accept local JSON, JSONL, validated `.sqlite3` databases, learning ZIPs, and supported folders; UNC, device, and mapped-network paths are rejected before path resolution. Manual **Import folder…** remains available. Folder transfers reject secrets, unsupported files, symbolic links, and junctions. The ZIP integrity report reads model metadata without activating or replacing the in-memory model; bounded statistics summarize JSON/JSONL validity, rows, and model/action counts. **Recycle bin…** lists recoverable items and restores one selected item; there is no permanent-delete action. Save creates a recoverable copy of the old bytes. Conflicting names and externally changed open files are not silently replaced; the app checks open files before rename, move, or delete. The workspace does not lock files against simultaneous writes from other programs, so avoid editing the same file in both places. Workspace operations remain inside explicitly selected roots except for import/export paths chosen by the user. Symbolic links and junctions are rejected where detected. Editable and single-file transfer size is capped at 4 MiB; folder transfer is capped at 64 MiB, and the visible tree scan is capped at 5,000 entries per root. Keep the hidden `.shadowplayer-backups` and `.shadowplayer-trash` folders intact to retain recovery data. Opening a learning ZIP still uses the existing validated package loader; operation and AI review logs remain separate JSON exports. <!-- OpenAI-Codex -->

### Game-specific learning data and Steps

Use **Create game folder…** for a new learning-data root or **Add game folder…** to connect an existing one for the current session. Same-named games remain separate and show the shortest distinguishing parent path. To create a database, select its game folder and choose **Create SQLite database…**; to edit data, select a row in the opened table and use its visible add, edit, or delete buttons. Choose **Steps** to open the selected game's ordered change history and review each successful change before and after. File edits, SQLite tables, and Steps stay attached to their selected game. Operations cannot copy, move, import, or export data across roots already connected as different games. Exports chosen by the user remain available outside those roots.

The workspace keeps JSON and JSONL editing available and adds an app-owned `.sqlite3` database with a paged row table and bounded add, edit, delete, JSON/JSONL import, and JSONL export forms. It does not expose arbitrary SQL. SQLite support requires a Python `sqlite3` build with both `serialize()` and `deserialize()`. If either feature is missing, the database view reports that SQLite is unavailable while JSON and JSONL tools continue to work. Database writes preserve a recoverable copy of the previous file and reject changed documents, conflicting destinations, and SQLite sidecars.

**Steps** shows successful operations in order with the game, target, and before/after summaries. Draft and saved changes are labeled separately. The in-memory history is bounded to 500 entries across open games and is cleared for a game when its root closes. Cancelled, failed, and unchanged operations do not create a Step. These changes have offline fake-widget and synthetic-file coverage only. No rendered Windows GUI or user data was tested. <!-- OpenAI-Codex -->

For a local Signal Catch analysis, keep only the 480 × 300 playfield, excluding the heading and controls.

1. Choose **Select 480x300 crop** and click the upper-left corner of the playfield. For pixel precision, enter the X and Y offsets relative to the current preview and choose **Apply x/y crop** instead. Selecting or analyzing a crop pauses continuous preview so the displayed frame stays stable.
2. Check the retained image. Optionally choose **Load local learning ZIP…** to compare a PlayStyle demonstration with the visual rule. Visual-only teaching rows remain review data in **Learning data** and do not act as a Signal Catch model.
3. Choose **Analyze Signal Catch**. The detector measures the separation of the gold signal and cyan paddle. Analysis uses the retained frame only and never plays a suggested action. Pixel-only analysis stays local.

The **Input sources** checkboxes are preferences only. No keyboard, mouse, or controller input is captured from another application. External-game learning and **AI takeover** are unavailable because there is no connected input, training, or control backend; the corresponding controls are disabled. AI review can produce an explicitly reviewed label for the local Signal Catch sample model, but its suggestions are never executed against a game. The learning-data and model selections both export the current combined ZIP format: this KNN model is stored together with its training examples. The operation log contains bounded UI status events and reviewed AI decisions, but no screenshots or API keys. Exports refuse to overwrite existing files.

**Allow one screen region…** is a separate, one-time capture option on supported DPI configurations. Drag on the primary display and press Enter; Esc cancels. Anything visible inside the selected rectangle, including overlapping windows, may appear. Region captures cannot start continuous window monitoring.

The right-hand log auto-follows by default; clear **Auto-follow log** to scroll manually. No complete packaged Python Windows application, broad game compatibility, real-device behavior, rendered accessibility, or real-game learning has been verified. <!-- OpenAI-Codex -->

Choose **Configure AI…** to select DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), Ollama Cloud, local Ollama, or a custom OpenAI-compatible endpoint. Provider defaults use DeepSeek `https://api.deepseek.com/chat/completions`, Anthropic Messages `https://api.anthropic.com/v1/messages`, OpenAI `https://api.openai.com/v1/chat/completions`, OpenRouter `https://openrouter.ai/api/v1/chat/completions`, Moonshot `https://api.moonshot.ai/v1/chat/completions`, Ollama Cloud `https://ollama.com/api/chat`, and local Ollama `http://127.0.0.1:11434/api/chat`. Endpoints remain editable. Enter the model identifier required by the selected provider; image support can vary by model. Anthropic uses its Messages protocol and both Ollama modes use Ollama's native chat protocol. Other listed providers use OpenAI-compatible chat completions. Custom endpoints retain the OpenAI-compatible chat option.

In **Configure AI…**, use **Provider** and **Model** on the same page as the session-only API key. OpenRouter initially shows **Any Free model**, which sends the model ID `openrouter/free`. Other providers start with no model selected. Type a model ID or choose one previously confirmed for that provider during this app session. The list contains up to eight confirmed IDs per provider. Use **Clear model** and **Keep in memory** to keep the model unset. Choose **Keep in memory** with a model ID to validate and save the selection. No request can be sent while the model is unset. Cancelling discards unconfirmed edits. Once you edit the configuration, the previous configuration and request consent are revoked. Cancelling does not restore them. Changing the model or provider clears the key. Re-enter the cloud key and choose **Keep in memory** to confirm again. When returning to **Custom**, check the connection mode and endpoint. The app never chooses another model or provider after an error. Model lists are not saved to disk. <!-- OpenAI-Codex -->

For **Ollama local**, choose **List installed local models** to check model metadata on the configured numeric-loopback endpoint. Select a listed model and choose **Use selected local model**, or enter a model ID and choose **Verify typed model**. Choose **Keep in memory** to apply the verified selection. These checks send no prompt or image and do not run model inference. Before a request, the app rechecks the model identity, required capability, endpoint and current authorization. A failed or changed check stops the request without retry or fallback. Model proof stays in memory for this app session. Ollama may forward requests according to its own configuration. This app cannot verify or change that setting, so check Ollama's configuration when local-only handling matters. No real Ollama service or model was tested. <!-- OpenAI-Codex -->

**Text** is the default request mode. It sends bounded numeric `dx` and `dy` values with the request instructions. Text mode sends no image, OCR text, UI events, or input history. To use image input, explicitly select **vision** and a model that supports images. DeepSeek vision requires the exact model name `deepseek-flash`. Use **AI review selected scope…** for Signal Catch advice or **Read selected region (vision)…** to read the current selected frame without an action suggestion. The reading confirmation shows the image dimensions, byte count, SHA-256, source rectangle, masks, endpoint and model. Local comparison summaries stay on this device. Each request requires confirmation. Cancelling sends nothing. Cloud requests require HTTPS and a session-only API key and may incur provider charges. The app never switches models automatically. Local Ollama accepts numeric loopback HTTP and rejects model identifiers ending in `:cloud` or `-cloud`. The client rejects errors, refusals, tool calls, incomplete responses and multiple chat choices. It also rejects non-finite numbers and numbers that exceed safe parsing limits. The client does not retry or display raw provider error content. Offline tests use synthetic replies. Live provider compatibility remains unverified. <!-- OpenAI-Codex -->

After authorizing a region, select **Compare confirmed numeric readings locally** to compare two separately confirmed **Read selected region (vision)…** results. The panel shows the earlier value, current value and difference when the field, unit and location match uniquely. Readings must come from the same authorized scope and be captured in order within 30 seconds. The units `HP` and `FPS` match `hp` and `fps`. Other uppercase or mixed-case units, unsupported number formats, conflicting values, unclear units, low confidence and changed locations remain unconfirmed. A missing value is never treated as zero. Changing the scope, masks, local reference, settings or page, losing authorization, or clearing the option discards the local comparison. The app keeps only bounded numeric facts and session-keyed field matches for up to 30 seconds. It sends no earlier reading and saves no comparison file. Model-reported values can be incorrect. Editing AI settings also clears the previous masked frame used for local pixel comparison. The next reading starts without that frame. <!-- OpenAI-Codex -->

**One-request AI review**

Choose **AI review selected scope…** or **Read selected region (vision)…** after authorizing the source. The review shows the recipient, full endpoint, model, exact context and request size and hash. Image requests show the final masked PNG, its size and hash, and local source details. Use **View at 1:1** to inspect pixels or **Fit image** to return to the fitted view. Scroll or use Tab and the page keys to reach the details. Use the arrow keys on the image at 1:1.

Choose **Send this request once** to approve the current request. **Cancel**, Esc and the window close button send nothing. Changing the selection or settings closes the review. Text mode includes the current numeric offsets and request instructions without an image. Read-only region requests include one prepared image and cannot suggest actions. Earlier images and comparison summaries stay local. Readings may be incomplete or incorrect.

Cloud requests may incur charges. Authentication is sent in a header when required. The app does not save API keys in exports, files or logs and does not automatically switch providers. A local service may forward data. Check Ollama's cloud setting in Ollama because the app cannot verify or change it. The review and transport paths were tested with synthetic data and fake services. Real Windows accessibility and live providers remain unverified. An Ollama import-test isolation correction does not validate a real model. <!-- OpenAI-Codex -->

#### Signal Catch vision evidence

To accept a vision suggestion as a training label, the current response must locate the visible signal and paddle separately. Each role needs one event with confidence of at least 0.75. Its box must contain the detected marker center and overlap at least half of the union with the marker box expanded by two pixels. The check uses the same authorized, masked 480 × 300 image. Missing, duplicate, conflicting or mismatched events prevent acceptance. You can still inspect or reject the suggestion. The check cannot establish that the suggested action is correct. A changed request or scope requires a new review. Text suggestions and general read-only region results keep their existing behavior.

Kimi requests use `max_completion_tokens` with a limit of 1,200. See the [Kimi chat documentation](https://platform.kimi.ai/docs/api/chat). Live provider compatibility and Windows interaction remain unverified. <!-- OpenAI-Codex -->

Signal Catch vision responses may contain multilingual text/numbers with normalized image bounds and model-reported confidence, ordered UI events, and an optional left/stay/right suggestion. General selected-region reading returns text and events without an action. Its category review describes only the current confirmed frame. Only events with verified bounds in the original selected crop and model-reported confidence of at least 0.75 are called located. The review separately lists events needing manual review and categories not reported by the response. Each returned event shows its name, meaning, category, model-reported confidence and crop-relative pixel box. Unknown or low-confidence categories and same-field numeric conflicts are not endorsed. Event order applies only within that frame. Categories not reported by the response may still be present, and frame coverage does not measure understanding. The category review is not retained across frames or added to a learning package. Text-only responses can contain only an optional action suggestion. Low-confidence action suggestions become **unknown**. Review a suggestion explicitly: **Accept training label…** asks for a reason and adds one sample to the local PlayStyle data; **Reject suggestion…** records the reason without changing the model. No suggestion controls the selected game window. After at least 12 varied labeled samples, select **Learning data** or **Model** in the bottom export bar to review and save the combined learning ZIP, and select **AI operation / review log** to separately confirm and save bounded status events and reviewed decisions. The ZIP preview displays exact bytes, hashes, fields, provenance, holdout status, and sample rows; the log confirmation warns that reasons and rectangle coordinates may be present. Neither export includes screenshots or API keys. Changing the provider, request mode, endpoint, crop or saved model configuration clears the displayed result; an already confirmed request may finish, but its response is discarded. Provider communication and these UI paths remain covered by offline tests only; no local/cloud endpoint, OCR completeness, or real game has been verified. Confidence is model-reported, not calibrated.

The 1.0.0 Public Beta target includes learning from player input, understanding the authorized view, local and cloud AI assistance, portable learning data and enforced capture boundaries. These are product requirements, not evidence of a published release or completed acceptance. <!-- OpenAI-Codex -->

<!-- OpenAI-Codex -->

The normal course repeats for comparison. Matching a score alone cannot establish human-like behavior. No human benchmark has been collected. <!-- OpenAI-Codex -->

**Platform roadmap.** Development currently targets Windows only. Windows 10 and Windows 11 are the initial targets. Each later Windows release will be tested separately before support is announced. Linux support is planned for the future and is currently unavailable. A complete desktop package has yet to be verified on any operating system. <!-- OpenAI-Codex_platform_docs -->

## Current building blocks

<table>
  <tr>
    <td width="50%">
      <h3>Python worker and .NET host</h3>
      <p>The worker returns a one-shot health response. The console host launches it and validates its protocol fields.</p>
    </td>
    <td width="50%">
      <h3>Mock application</h3>
      <p>Dependency-free commands simulate a placeholder screen observation, an input event, and a progress-file write.</p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>Synthetic demonstration records</h3>
      <p>The published command pairs placeholder frame metadata with simulated input events. The local preview adds state-action trajectories in synthetic open and obstacle grids.</p>
    </td>
    <td width="50%">
      <h3>Local data export</h3>
      <p>The export utility writes files from a selected directory into a ZIP archive and verifies the archive contents.</p>
    </td>
  </tr>
</table>

## Quick start

Use Python 3.10 or newer. The mock application uses only the Python standard library. Run commands from the `Source_Code` directory.

Create a synthetic demonstration file at a new path:

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-demonstration .\demonstration.jsonl
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\demonstration.jsonl
```

The first command creates two JSONL records with placeholder observation metadata and simulated actions. It refuses to overwrite an existing output file. The second reads the file, validates its schema, and prints a JSON summary. Invalid lines include their line numbers and cause exit status 1. No image pixels are captured and no model training is performed.

### Local development preview (not yet published)

Generate and validate state-action trajectories, train and evaluate the classifier on a fully held-out scenario, then reload the saved model for a chosen start:

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-grid-demonstration .\grid-demonstration.jsonl --seed 31
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\grid-demonstration.jsonl
python src/python/shadowplayer_worker/imitation_learning.py --dataset .\grid-demonstration.jsonl --holdout-scenario holdout-northwest-6x6 --model-output .\grid-baseline.json --seed 31
python src/python/shadowplayer_worker/imitation_learning.py --model-input .\grid-baseline.json --scenario-id holdout-northwest-6x6 --start-x 5 --start-y 5
```

The grid exporter writes schema `2.0.0` with 147 episodes across five empty-grid scenarios. The validator checks each state-action record and verifies consecutive transitions and episode completion. The trainer fits a multinomial softmax classifier from relative goal coordinates, excludes the entire named scenario from training, and uses learned classifier predictions for rollouts. The prediction command loads the saved weights without retraining, prints each predicted move and confidence plus the final result or failure reason, and leaves the model file unchanged. Supported scenario IDs are `train-southeast-5x5`, `train-southwest-5x5`, `train-northeast-6x5`, `train-center-6x6`, and `holdout-northwest-6x6`. Choose an in-bounds start coordinate; starting on the goal returns immediate success. The model output is created at a new path and existing files are preserved.

The optional obstacle mode writes schema `3.0.0` with a full visible wall map, randomized shortest legal demonstrations, and routes that can temporarily increase Manhattan distance. Validation accepts such detours and rejects wall crossings, mismatched wall observations, and broken state sequences. The obstacle-aware v2 classifier uses player position, adjacent and nearby walls, visible wall density, and map-derived gap offsets. The v3 `--history-aware` option retains the same learned weights and changes rollout action selection: it records the last three observed position/action pairs, tracks cells visited during the current rollout, filters out-of-bounds and wall moves, and prefers a legal destination not yet visited. If legal moves exist but all enter cells seen earlier in the rollout, it falls back to the highest-scoring legal move; if no legal move exists, the rollout records its normal failure. Prediction uses the loaded model, visible scene, and the rollout's own history; it does not read teacher routes or actions.

Run a fixed-seed obstacle experiment and preserve the paired comparison report at a new path:

```powershell
python src/python/shadowplayer_worker/mock_app.py --record-obstacle-demonstration .\obstacle-demonstration.jsonl --seed 1601
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\obstacle-demonstration.jsonl
python src/python/shadowplayer_worker/imitation_learning.py --dataset .\obstacle-demonstration.jsonl --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output .\obstacle-model.json --seed 1601 --epochs 120
python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\grid-baseline.json .\obstacle-model.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase16-comparison.json
```

With seed 1601, the obstacle set contained 2,394 samples across 336 episodes, including 219 legal steps that moved temporarily farther from the goal. Training used 1,500 samples from four layouts and held out 375 and 519 samples from the two listed layouts. Across the same 56 free starts per layout, the old baseline reached 57/112 goals (50.9%) and the obstacle-aware model reached 100/112 (89.3%). The old baseline had 55 wall-collision failures; the new model had 12 cycle failures, all in `holdout-barrier-x2-gap-y0`. The report retains each failed start and its predicted trajectory. Results are synthetic and do not measure visual perception or real-game behavior.

### Phase 17 — History-aware obstacle rollouts

The Phase 17 candidate reuses the Phase 16 v2 classifier weights and applies the history-aware v3 action-selection policy. With seed 1601 and 120 epochs, v2 and v3 were compared on the same 56 free starts in each fully held-out layout. V2 succeeded on 100/112 starts (89.3%); v3 succeeded on 112/112 (100%), resolving 12 cycle failures with 12 paired improvements and no regressions. Scenario split leakage, teacher-action use, and teacher-path use were all false. The paired per-start report is retained at `Resource/ShadowPlayer_Docment/Phase17_History_Evaluation_VisitedSet_2026-12-11.json`; the methodology and reproduction commands are in `Resource/ShadowPlayer_Docment/Phase17_Report_2026-12-11.md`.

Reproduce the paired comparison from a fresh output directory:

```powershell
$runRoot = Join-Path $env:TEMP ('shadowplayer-phase17-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $runRoot | Out-Null
$dataset = Join-Path $runRoot 'obstacles.jsonl'
$v2Model = Join-Path $runRoot 'obstacle-v2.json'
$v3Model = Join-Path $runRoot 'history-v3.json'
$pairedReport = Join-Path $runRoot 'paired-results.json'

python src/python/shadowplayer_worker/mock_app.py --record-obstacle-demonstration $dataset --seed 1601
python src/python/shadowplayer_worker/mock_app.py --verify-demonstration $dataset
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output $v2Model --seed 1601 --epochs 120
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output $v3Model --seed 1601 --epochs 120 --history-aware
python src/python/shadowplayer_worker/imitation_learning.py --compare-models $v2Model $v3Model --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output $pairedReport
```

### Phase 18 — Different orientations and multiple barriers

The opt-in `--record-diverse-obstacle-demonstration` command keeps the existing schema 3.0.0 and six-layout command unchanged while adding eight horizontal, double-barrier, and mixed-orientation layouts. Seed 1801 generated 5,546 samples across 744 episodes and 14 total layouts. Training excluded all six named holdouts (the two Phase 16 layouts and four new layouts), using 3,085 samples from eight other layouts.

On the same 200 free starts across four new held-out layouts, the exact Phase 16 v2 baseline succeeded on 133 starts (66.5%); retraining v2 on the expanded layouts succeeded on 175 (87.5%), with 45 improvements and 3 regressions; the expanded-data v3 history policy succeeded on 194 (97.0%), with 19 improvements and no regressions over expanded v2. The three regressions in the first comparison were confined to the mixed-orientation layout; v3 recovered those starts. Both reports record `scenario_split_leakage: false` and do not use teacher actions or paths at inference. Per-start outcomes and failure trajectories are retained in `Resource/ShadowPlayer_Docment/Phase18_Cross_Orientation_MultiBarrier_Evaluation_2026-12-11.json` and `Resource/ShadowPlayer_Docment/Phase18_History_Paired_Evaluation_2026-12-11.json`; methodology and reproduction commands are in `Resource/ShadowPlayer_Docment/Phase18_Report_2026-12-11.md`.

### Phase 19 — Multi-seed stability and generalization

Five paired demonstration-generation and training seeds (1601, 1801, 2027, 31415, 27182) each used 3,085 training samples from eight layouts and evaluated both models on the same 200 starts in four complete held-out diverse layouts. Across 1,000 paired starts, V2 reached 830 goals (83.0%; per-seed range 79.5–87.5%, population SD 2.59 percentage points) and V3 reached 960 (96.0%; range 95.0–97.0%, SD 0.84 points). V3 had 130 paired improvements and no regressions. Both versions used identical learned weights within each seed; the comparison isolates the history-aware inference policy for these runs. The per-seed JSON files retain all outcomes and failure trajectories; `Resource/ShadowPlayer_Docment/Phase19_Report_2026-12-11.md` documents the method, limitations, and commands.

With seed 31 and 400 training epochs, the local preview used 443 training records from four scenarios and held out 180 records from `holdout-northwest-6x6`. Held-out action accuracy was 73.9%. Model-only rollouts succeeded from all 35 non-goal starts (35 successes, 0 failures; mean 5.14 moves). These results describe only generated grid data and do not measure real-game behavior.

### Phase 20 — Resumable training checkpoints

The training CLI can save a schema 1.0.0 checkpoint after every completed epoch and resume from it without changing the source checkpoint. Checkpoints bind the dataset SHA-256, held-out scenarios, feature set, model version, seed, and total epoch count. Resume with a new `--checkpoint-output` path; an existing output is preserved. `--max-epochs-this-run` pauses at an epoch boundary and does not write the final model. A completed resume writes the same model JSON as uninterrupted training.

```powershell
$dataset = ".\grid-demonstration.jsonl"
$model = ".\resumed-model.json"
python src/python/shadowplayer_worker/mock_app.py --record-grid-demonstration $dataset --seed 31
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output .\full-model.json --seed 47 --epochs 35
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output $model --seed 47 --epochs 35 --checkpoint-output .\checkpoint-1.json --max-epochs-this-run 11
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output $model --seed 47 --epochs 35 --resume-from .\checkpoint-1.json --checkpoint-output .\checkpoint-2.json --max-epochs-this-run 13
python src/python/shadowplayer_worker/imitation_learning.py --dataset $dataset --holdout-scenario holdout-northwest-6x6 --model-output $model --seed 47 --epochs 35 --resume-from .\checkpoint-2.json --checkpoint-output .\checkpoint-final.json
Get-FileHash .\full-model.json, $model -Algorithm SHA256
```

The current synthetic CLI tests compare uninterrupted training with staged resume for both the open-grid model and the obstacle-history v3 model. Real-game training and recovery after a machine or process failure remain unverified.

Phase 22 adds a mocked checkpoint-flush failure test. It verifies that a failed atomic checkpoint update leaves both the source checkpoint and the previous output bytes unchanged and removes the temporary file. The test does not fill a disk or simulate a real power loss.

### Phase 21 — Bounded cycle escape

The optional `--cycle-escape` flag creates a v4 model from schema 3.0.0 obstacle demonstrations. It keeps the v3 classifier training procedure and weights, then adds a rollout-only retry policy: at a repeated cell, choose the highest-scoring legal action not yet attempted from that cell, for at most three escape actions per rollout. It uses the rollout's observed positions and actions and the visible wall map; it does not read teacher actions or routes. Paired reports retain failed trajectories and cycle diagnostics.

Across the five Phase 19 seeds and the same four fully held-out layouts, v3 reached the goal on 960/1,000 starts (96.0%) and v4 on 971/1,000 (97.1%), with 11 paired improvements and no regressions. V4 rescued 11 of the 40 prior v3 cycle failures. Per-seed v4 results ranged from 193/200 to 196/200 (96.5–98.0%). The remaining 29 failures are cycles: 9 in the double-horizontal layout and 20 in the mixed-orientation layout. These results cover only the fixed synthetic grids. See `Resource/ShadowPlayer_Docment/Phase21_Report_2026-12-11.md` and its five paired JSON reports for the method, commands, and per-start outcomes.

## Commands

### Worker health check

Run the Python worker directly:

```powershell
python src/python/shadowplayer_worker/worker.py --health
```

The worker prints JSON containing `protocol_version`, `worker_identity`, and `availability_status`. An available response confirms only that the worker answered.

Run the .NET host health check with an installed Python executable. Replace the example path with the absolute path to your Python 3.10 or newer executable:

```powershell
$pythonExe = "C:\Path\To\python.exe"
dotnet run --project src/dotnet/ShadowPlayer.Host/ShadowPlayer.Host.csproj -- $pythonExe src/python/shadowplayer_worker
```

The host starts the worker with `--health` and validates the response. It does not start a game or a training session.

### Mock application

The following commands simulate their respective actions. They do not interact with a real game or physical input device.

| Command | Result |
|---|---|
| `python src/python/shadowplayer_worker/mock_app.py --capture .\frame.json` | Writes placeholder frame metadata as JSON. |
| `python src/python/shadowplayer_worker/mock_app.py --register move_forward` | Returns a simulated input-registration result. |
| `python src/python/shadowplayer_worker/mock_app.py --save-progress .\progress.json '{"episode":1}'` | Writes the supplied text. It does not save real training state. |
| `python src/python/shadowplayer_worker/mock_app.py --record-demonstration .\demonstration.jsonl` | Writes two paired synthetic observation-action records and fails if the output file already exists. |
| `python src/python/shadowplayer_worker/mock_app.py --verify-demonstration .\demonstration.jsonl` | Reads and validates each JSONL record, reports line-specific errors, and exits 1 when invalid. |
| `python src/python/shadowplayer_worker/mock_app.py --record-grid-demonstration .\grid-demonstration.jsonl --seed 31` | Local preview: writes varied synthetic state-action episodes for five empty-grid scenarios. |
| `python src/python/shadowplayer_worker/imitation_learning.py --dataset .\grid-demonstration.jsonl --holdout-scenario holdout-northwest-6x6 --model-output .\grid-baseline.json --seed 31` | Local preview: trains on all other scenarios and reports held-out action accuracy and prediction-only rollout success/failure metrics. |
| `python src/python/shadowplayer_worker/imitation_learning.py --model-input .\grid-baseline.json --scenario-id holdout-northwest-6x6 --start-x 5 --start-y 5` | Local preview: reloads a saved model and prints a stepwise prediction for the chosen start without training or writing files. |
| `python src/python/shadowplayer_worker/mock_app.py --record-obstacle-demonstration .\obstacle-demonstration.jsonl --seed 1601` | Local preview: writes schema 3.0.0 demonstrations with visible walls and legal detours. |
| `python src/python/shadowplayer_worker/mock_app.py --record-diverse-obstacle-demonstration .\diverse-obstacles.jsonl --seed 1801` | Local preview: writes schema 3.0.0 demonstrations across vertical, horizontal, and multi-barrier layouts. |
| `python src/python/shadowplayer_worker/imitation_learning.py --dataset .\obstacle-demonstration.jsonl --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --model-output .\history-v3.json --seed 1601 --epochs 120 --history-aware` | Local preview: fits the obstacle classifier and saves a v3 model using the observed-history action-selection policy. |
| `python src/python/shadowplayer_worker/imitation_learning.py --dataset .\diverse-obstacles.jsonl --holdout-scenario holdout-barrier-x2-gap-y0 --holdout-scenario holdout-barrier-x6-gap-y6 --holdout-scenario holdout-diverse-double-horizontal-y1-gap-x2-y5-gap-x7 --holdout-scenario holdout-diverse-double-vertical-x2-gap-y6-x6-gap-y0 --holdout-scenario holdout-diverse-horizontal-y3-gap-x8 --holdout-scenario holdout-diverse-mixed-v2-gap-y1-y6-h5-gap-x1 --model-output .\cycle-escape-v4.json --seed 1601 --epochs 120 --cycle-escape` | Local preview: saves a v4 model with a bounded, model-ranked retry policy for repeated cells. |
| `python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\grid-baseline.json .\obstacle-model.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase16-comparison.json` | Local preview: runs both models from identical free starts in two held-out obstacle layouts and saves per-start outcomes plus failed trajectories. |
| `python src/python/shadowplayer_worker/imitation_learning.py --compare-models .\obstacle-v2.json .\history-v3.json --scenario-id holdout-barrier-x2-gap-y0 --scenario-id holdout-barrier-x6-gap-y6 --report-output .\phase17-comparison.json` | Local preview: compares v2 and v3 from identical free starts and saves per-start outcomes plus failure trajectories. |

### Data export

Use **Learning data** to preview and export a learning ZIP. Loading it requires confirmation and does not restore capture, input or AI permission. The app keeps the ZIP at the location you choose.

To check a learning ZIP offline, run the following commands from the project folder. Compare the full SHA-256 with an independently trusted preview or published digest. A matching hash confirms the bytes match that digest. It does not establish who created the file.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\learning.zip
python src/python/shadowplayer_worker/export_data.py --verify-learning-zip .\learning.zip
$expected = Read-Host 'Enter the independently trusted SHA-256'
python src/python/shadowplayer_worker/export_data.py --verify-learning-zip .\learning.zip --sha256 $expected
```

The learning check returns exit code 0 for a valid package, 1 when validation or the hash check fails, and 2 for invalid usage. The result reports package counts, version, size and the full archive hash.

For a general local backup, choose a new output ZIP outside the selected folder. The command includes ordinary files in that folder, including unrelated or sensitive files. It does not detect secrets or encrypt the archive. Select a folder containing only the files you intend to back up and keep the result local.

```powershell
python src/python/shadowplayer_worker/export_data.py --export .\backup.zip .\selected-folder
python src/python/shadowplayer_worker/export_data.py --verify .\backup.zip
```

The export refuses existing destinations. The general check reads ZIP members and checks their CRCs without extracting them. It returns exit code 0 with a `valid` result even when the archive fails the check. Use the learning check to validate a learning package.

Windows 10 and 11 are development targets. A complete Windows build has not been verified. The separate 0.0.1 preview provides UI navigation only.

Stop recording and close the app before managing your files. Learning ZIPs, comparison files and operation or review logs remain at the locations you choose. The selected learning workspace keeps edit backups in `.shadowplayer-backups` and recoverable trash in `.shadowplayer-trash`. Preserve these recovery folders when managing workspace files.

**Settings** › **Clear recent project links…** removes the recent links. Turning off preference storage and choosing **Save** writes the storage-off flag to `%LOCALAPPDATA%\ShadowPlayer\app-preferences.json` when local storage is available. These actions leave ZIPs and other files in place. **Settings** › **About / license and privacy…** › **Withdraw notice acceptance and close app** clears the separate `notice-acceptance.json` decision and closes the app. It leaves other data in place.

For an error report, share the version, Windows build, non-private reproduction steps and a redacted error code. Keep keys, screenshots, unredacted logs, full paths and learning files private. <!-- OpenAI-Codex -->

## Validation

#### Windows acceptance validation targets

The planned GitHub-hosted Windows validation targets include the full Python test suite, .NET integration tests, the five-seed Phase 19 check, a Windows package build, and non-GUI installation, verification and removal checks for both MSI and EXE packages on the hosted Windows machine. These are planned checks only. No result is claimed here, and they do not replace real-user acceptance. <!-- OpenAI-Codex -->

Offline coverage includes fake replies across the seven provider paths, numeric suggestion acceptance and rejection, version 8 learning ZIP reload with review provenance, and first-use notice rejection or acceptance without remembering the decision. These checks do not exercise a live AI model, a rendered Windows notice, or target-window delivery. <!-- OpenAI-Codex -->

For the request consent regression, run `python3.14 -B -I tests/python/privacy/test_privacy_notice.py -q`, `python3.14 -B -I tests/python/app/test_scope_preview.py -q` and `python3.14 -B -I tests/python/providers/test_ai_request_preview.py -q` separately from the Source_Code directory. These checks use synthetic data and do not verify a live provider or Windows interaction. <!-- OpenAI-Codex -->

Historical validation entries below use the current equivalent test module paths after directory grouping. The counts and results remain tied to their recorded dates and do not show that the relocated commands were run at that time.

For the 2026-12-14 B5 file-integrity and secret-boundary update, six targeted Python modules initially ran 185 tests, with 184 passing and one file-symlink case skipped because symlink creation was unavailable. Two later storage-race tests bring that six-module set to 187 cases. A subsequent bounded run across 25 Python modules passed 440 tests, with one symlink case skipped. A separate 44-case CLI run passed across the mock app, worker health, data export and imitation-learning checks. Synthetic fault checks covered 27 normal write paths and 217 injected failures. These are separate results and are not added together. Learning ZIP exports, AI review logs, monitor logs, app preferences, first-use notice choices, synthetic demonstrations, models, comparison reports and training checkpoints verify staged bytes before publication. Checkpoint replacement rechecks the previous file digest. Notice text and consent choices are unchanged. Versions 1 through 6 retain their prior package contents. Batch 7 adds v7 for independently selected visual datasets. The v1–v3 writer output was compared byte-for-byte with the prior format. Preview size metadata requires exact integer values. AI responses and review text containing a currently configured API key are rejected before display, training, or persistence. No live provider, credential, network request, GUI, screen capture, physical input device, game, full discovery, runner, or workflow was used. <!-- OpenAI-Codex -->

Run the Python test suite from the `Source_Code` directory. The full suite includes Host–Worker integration tests and requires the .NET 10 SDK as well as Python 3.10 or newer:

```powershell
python -m unittest discover -s tests/python -v
```

Full discovery includes `tests/python/integration/test_e2e_host_worker.py`, which exercises the .NET Host–Worker process integration.

Build the .NET host with the .NET 10 SDK:

```powershell
dotnet build src/dotnet/ShadowPlayer.Host/ShadowPlayer.Host.csproj
```

On 2026-12-11, five selected Python suites passed 38/38 tests: `test_game_adapter.py` (4), `test_export_data.py` (8), `test_mock_app.py` (15), `test_imitation_learning.py` (8), and `test_worker_health.py` (3). They cover legacy compatibility, grid and obstacle generation, legal detours, wall collision rejection, diverse scene connectivity, scenario holdouts, saved-model prediction, boundary and malformed-model errors, paired cross-layout comparisons, retained failure paths, read-only model loading, and output-file protection. The Host–Worker integration suite was skipped because it starts `dotnet run`; no .NET build, local runner, or workflow was used.

On 2026-12-12, seven selected Python suites passed 58/58 tests: `test_ai_assist.py` (13), `test_human_input.py` (5), `test_visual_play.py` (14), `test_scope_analysis.py` (7), `test_scope_preview.py` (8), `test_learning_package.py` (5), and `test_play_style.py` (6). AI transport tests used an injected in-memory response and made no network request. No local or cloud model, Windows UI flow, external game, .NET host, runner or workflow was tested.

For the 2026-12-12 monitor-shell change, Python syntax compilation passed and `python -B -m unittest tests.python.app.test_scope_preview` passed 13/13 tests, including selected-window crop bounds, fail-closed focus decisions, and operation-log no-overwrite behavior. These checks do not exercise a rendered Windows desktop, actual HWND capture, or an external game. No runner or workflow was used. <!-- OpenAI-Codex -->

For the 2026-12-12 Home-shell update, Python syntax compilation passed. The focused `test_scope_preview` suite passed 17/17 tests, and the five-suite command `python -B -m unittest tests.python.app.test_scope_preview tests.python.app.test_scope_analysis tests.python.providers.test_ai_assist tests.python.learning.test_learning_package tests.python.learning.test_play_style` passed 51/51 tests. Coverage includes storage-consent gating, recent ZIP validation, and preference round-tripping. The Windows UI was opened on the secondary display to review the Home subpages, Home/Monitor navigation, settings default, and the Recent learning projects empty state with local preference storage unavailable. No target window was authorized or captured; consented preference persistence is covered by file-based unit tests rather than the visual session. <!-- OpenAI-Codex -->

For the 2026-12-12 six-page integration, Python syntax compilation passed and `python -B -m unittest tests.python.app.test_scope_preview tests.python.practice.test_visual_play tests.python.app.test_scope_analysis tests.python.providers.test_ai_assist tests.python.learning.test_learning_package tests.python.learning.test_play_style` passed 69/69 tests. The Screen 2 Windows UI displayed all six routes and returned from Learning data to Game Monitor and Home. Starting Teach advanced the in-app Signal Catch canvas and showed eight retained numeric observations; Stop cleared the session. No external window was authorized or captured, and no model endpoint was configured or called. <!-- OpenAI-Codex -->

For the 2026-12-13 Phase 31 A4 package checks, `python -B -m unittest tests.python.learning.test_learning_package tests.python.app.test_scope_preview` passed 24/24 tests. A code-only package API probe loaded a 20-example synthetic ZIP, exported and reloaded a temporary package, matched seven predictions before and after, refused to overwrite the original ZIP, loaded a 12-example alternate package, and rejected a corrupt archive. The source ZIP SHA-256 remained `589d5e8b639402b09a8fa648cb946bf71f2354b68ddfecf7ee29e32113871981`. Computer Use stopped before UI export/reload, replacement cancellation, or UI overwrite handling could be verified; these UI flows remain unverified. <!-- OpenAI-Codex -->

For the 2026-12-13 Learning data workspace code-only follow-up, `python -B -m unittest tests.python.workspace.test_learning_workspace tests.python.learning.test_learning_package tests.python.devices.test_human_input tests.python.integration.test_teach_recording_roundtrip tests.python.learning.test_play_style tests.python.app.test_scope_preview tests.python.app.test_scope_analysis tests.python.practice.test_visual_play` ran 109 tests: 108 passed and one real symlink-creation case was skipped because Windows denied the required privilege. Synthetic checks cover checked-row-only batch targeting, draft/newline comparison, unsaved-change cancellation, local drop-path rejection, import/move/export/recovery rollback, individual recovery restore, no-overwrite and SHA-256 preservation, malformed JSON/JSONL integrity, bounded model statistics, ZIP validation, and the Phase 33 quality metadata boundary. `git diff --check` passed. No Tk window or Explorer interaction was started; visual layout, assistive-technology behavior, physical junction handling, and native drop delivery remain unverified. <!-- OpenAI-Codex -->

For the 2026-12-13 Phase 32 Teach short-press alignment, `python -B -m unittest tests.python.devices.test_human_input tests.python.integration.test_teach_recording_roundtrip tests.python.practice.test_visual_play tests.python.learning.test_play_style tests.python.learning.test_learning_package tests.python.app.test_scope_preview` passed 56/56 tests. A regression test first reproduced the gap: a Right press/release between captures produced action `0` despite two input events. The fix assigns one completed single-direction tap to the next observation once, keeps conflicting pulses neutral, and preserves the existing Stop/focus-loss clear path. A synthetic 25-observation demonstration with 48 transitions trained and round-tripped through the learning ZIP; imitation predictions matched before and after (`[1, -1, null]`). No GUI, real input, screen capture, game, runner, or workflow was used. <!-- OpenAI-Codex -->

For the 2026-12-13 shared six-page navigation change, `python -B -m unittest tests.python.app.test_scope_preview tests.python.practice.test_visual_play tests.python.workspace.test_learning_workspace tests.python.learning.test_learning_package` ran 59 tests: 58 passed and one Windows symlink-creation test was skipped because the environment denied the required privilege. The isolated **ShadowPlayer UI Test — Screen 2** window used `1600x900+2000+50`; its observed outer bounds were `(2007, 50)` with size `1602x932`, inside Screen 2 (`1920, 0, 2224x1080`). Visual review covered Home, Game Monitor, Teach, Imitate, AI assist, Learning data, the three Home sections, and Settings. The shared sidebar stayed visible across routes. Test mode showed no external targets, kept window authorization disabled, and omitted display-region capture. A synthetic in-app Teach session remained unsaved; no ZIP, preference, or log was exported. No other app, external game, or model provider was used. `git diff --check` passed. <!-- OpenAI-Codex -->

For the 2026-12-13 input-device change, `python -B -m unittest tests.python.devices.test_input_devices tests.python.devices.test_human_input tests.python.practice.test_visual_play tests.python.integration.test_teach_recording_roundtrip tests.python.learning.test_learning_package tests.python.app.test_scope_preview` passed 83/83 tests. Injected WinMM responses and DLL calls, `POINTER_INFO` ABI size/offsets, WM_POINTER messages, subclass failure and retry paths, timestamp-aligned Teach samples, continuous PlayStyle training, ZIP version 3 export/reload, and rejection of float actions in legacy version 1/2 packages were covered. No GUI or real hardware was accessed; actual driver behavior, touchpad event availability, and rendered controls remain unverified. <!-- OpenAI-Codex -->

For the 2026-12-13 navigation regression follow-up, `python -B -m unittest tests.python.app.test_scope_preview` passed 23/23 tests. A new headless AST check confirms the six-route and Home-section button loops call their route handlers, and the Settings dialog's save path closes without changing the active page. This structural check does not instantiate Tk or replace the Screen 2 visual review. <!-- OpenAI-Codex -->

For the game-specific learning-data workspace, four focused Python 3.14 isolated-mode suites ran 118 tests: 116 passed and two symlink-creation cases were skipped because the environment did not permit creating symlinks. Coverage includes SQLite table confirmations, cross-game and sidecar boundaries, database-tab relocation guards, same-name root labels, deleted-root history cleanup, and preserving an unsaved JSON draft when its parent folder is renamed. No rendered GUI, external service, user data, runner, or workflow was used. <!-- OpenAI-Codex -->

## Project layout

```text
Source_Code/
├── src/
│   ├── python/shadowplayer_worker/
│   │   ├── app/  cli/  devices/  learning/  perception/
│   │   ├── practice/  privacy/  providers/  teaching/  workspace/
│   │   ├── worker.py  scope_preview.py  visual_play.py
│   │   └── mock_app.py  imitation_learning.py  export_data.py  game_adapter.py
│   └── dotnet/
│       ├── ShadowPlayer.Host/                 # Host path retained
│       └── ShadowPlayer.UiPreview/
│           ├── BUILD.md
│           ├── ShadowPlayer.UIOnly.cs
│           └── assets/shadowplayer-app-icon.ico
├── packaging/windows/                         # Windows installer sources
└── tests/python/
    ├── app/  cli/  devices/  learning/  perception/
    ├── practice/  privacy/  providers/  teaching/  workspace/
    └── integration/
```

The ten Python package directories contain the application, command-line, device, learning, perception, practice, privacy, provider, teaching, and workspace modules. The seven top-level Python files remain as direct compatibility commands; the package also keeps its `-m` command-line entry points. Tests follow the package area they cover, with dedicated integration tests under `tests/python/integration/`. The exceptions are `app/test_scope_analysis.py`, `cli/test_worker_health.py`, `providers/test_historical_local_failures.py`, `providers/test_historical_local_wait.py`, and `integration/test_e2e_host_worker.py`, `integration/test_teach_recording_roundtrip.py`, and `integration/test_visual_frame_search_integration.py`. Other test modules are grouped with their corresponding package area.

See [Architecture](docs/architecture.md) for the package map, supported import forms, command entry points, and test layout.

## Data handling

The mock demonstration file contains generated metadata and simulated events only. The export utility writes a local, unencrypted archive and performs an integrity check. It does not send data to a server or cloud storage.

## License

Source code is available under the [PolyForm Noncommercial License 1.0.0](LICENSE). The license restricts commercial use. ShadowPlayer is source-available software.

For project history, see the [Change Log](Change%20Log.md).

Copyright © 2026 Kingsley.

<!-- Updated by: OpenAI-Codex -->

For the 2026-12-14 offline AI-assisted learning comparison, five selected Python modules passed 98/98 tests with Python 3.14 isolated mode. The modules were `test_learning_comparison.py` (14 tests), `test_learning_comparison_package.py` (8), `test_learning_comparison_ui.py` (8), `test_scope_preview.py` (57), and `test_learning_review.py` (11). Coverage includes source attribution, human-only holdout selection, independent report calculations, saved comparison validation, stale-result guards, and refusal-detail truncation. No GUI, screen capture, physical device, external game, live AI/provider, network request, runner, workflow, full test discovery, or restricted worker-health integration test was used. <!-- OpenAI-Codex -->

For the 2026-12-14 AI review and request-isolation follow-up, `python3.14 -B -I tests/python/app/test_scope_preview.py -q` passed 93/93 tests. Synthetic checks cover isolated model and ledger candidates, retry-safe failures, per-request mailboxes, single-send authorization, stale callback rejection, and controller rollback. Independent offline checks also passed 518 synthetic request and review cases across seven provider protocols, including stale callbacks, controller restoration and double faults. Of 577 selected Python tests, 576 passed and one symlink test was skipped because Windows did not grant the required privilege. No GUI, provider, network request, real screen, physical input, game, runner, workflow, or full discovery was used. <!-- OpenAI-Codex -->

For the 2026-12-14 AI request transparency and configuration update, `python3.14 -B -I tests/python/providers/test_ai_assist.py -q` passed 41/41 tests and `python3.14 -B -I tests/python/app/test_scope_preview.py -q` passed 101/101 tests. The selected checks used synthetic values and fake transports. No GUI, live provider, network request, real screen, physical input, game, runner, workflow, or full test discovery was used. <!-- OpenAI-Codex -->

For the 2026-12-14 first-party offline Practice integration, `python3.14 -B -I tests/python/app/test_practice_ui.py -q` passed 5/5 tests and `python3.14 -B -I tests/python/app/test_scope_preview.py -q` passed 106/106 tests. The checks used fake host interfaces, synthetic values and in-memory images, including launch through the first authorized frame, terminal image cleanup, idempotent close, and stale poll ownership. No GUI, child process, external window, real screen, physical input, game, runner, or workflow was used. B3/B4 Windows acceptance remains pending. <!-- OpenAI-Codex -->

<!-- Updated by: OpenAI-Codex_layout_docs -->
