# Change Log

## Unreleased

- Preserve keyboard focus when a Design Preview dialog closes after the user has moved to another control. Restore the original or redrawn button only when focus is lost. Ignore late close events after navigation or a new dialog. <!-- OpenAI-Codex_main_preview_qa -->

- Keep the selected game when adding a source from its manager in Design Preview. Distinguish matching source identifiers on different platforms, flag exact duplicates and mark a source as pending confirmation when a target change revokes access. Define hosted Chrome checks for these simulated flows at phone, tablet and desktop widths. <!-- OpenAI-Codex_main_preview_qa -->

- Scope preview grants to the selected game, invalidate revoked or interrupted results, and keep the selected emergency shortcut available while locked. Stop model download, evaluation and inference examples during emergency mode. Define hosted Chrome keyboard checks for both preview versions at two viewport sizes on same-repository PRs. <!-- OpenAI-Codex_main_notes -->

- Add source-level regression coverage for synchronization permission and emergency-stop invalidation. Emergency stop invalidates earlier authorization, short-screen dialogs keep the stop control available, and mobile buttons can wrap. Browser and hosted verification remain separate. <!-- OpenAI-Codex_Website03 --> <!-- OpenAI-Codex_GitHub01 -->

- Replace native form submission dependencies in the design preview with explicit sandbox-compatible confirmations. Preserve required-field validation, keyboard activation and studio context invalidation. Add static contract checks and document the embedded and standalone browser retest, including contrast, settings focus and scrolling. The recorded browser retest covers specific local scenarios only. Broader acceptance and hosted verification remain pending. <!-- OpenAI-Codex_Website01 -->



- Add an unreleased local review candidate for Release Preview and Design Preview, with language selection, isolated in-memory examples, fixed readiness notices and frame reset. Document the static contract check and pending browser and Pages integration review. <!-- OpenAI-Codex_Website03 -->

- Update the homepage and guides to Snapshot 1.1.1, including localized upgrade and backup guidance. Preserve the historical 1.1.0 limitations. <!-- OpenAI-Codex_Sync111_Web01 -->

- Document Snapshot Version 1.1.1 Windows and Linux downloads, the Windows upgrade and backup reminder, and the six-file verification rules. Retain the separate new-installation guidance for Snapshot 1.1.0. <!-- OpenAI-Codex_Sync111_Web01 -->

- Document Snapshot Version 1.1.0 for Windows x64 and Linux x86-64. Windows supports new installations only. Describe Linux package and checksum verification, AI connections coming soon, and hidden links when installer files are missing. <!-- OpenAI-Codex_Website02 -->

- Keep the release information page available for historical releases with only a verified SHA256SUMS.txt, without installer links. Validate complete three-file installer sets separately from releases with no installers. Hosted validation is pending. <!-- OpenAI-Codex_Website02 -->

- Read the homepage screen-capture explanation and the guide image-consent explanation in the interface language. Film subtitles remain independently selectable. <!-- OpenAI-Codex_Website01_Dev52 -->

- Preserve focus when retrying a film after the visitor moves elsewhere, return focus to its card on close, and retain explicit English in film shares. Prefer verified Snapshot v1.0.1 Setup in installation records and clarify the mobile download entry. Distinguish the Windows workflow conclusion and tested source SHA from Python test counts. <!-- OpenAI-Codex_Website03 -->

- Align the reader check with the ordinary English page URL and the film share URL that explicitly identifies the site language. Verify that subtitle selection preserves the full share URL, site language, and text direction. Retain the narrow Firefox media requirements and diagnostic markers. Hosted validation is pending. <!-- OpenAI-Codex_UXFix08_W02 -->

- Prepare the hosted reader check for keyboard navigation in English, Traditional Chinese, and Arabic. Verify each selected language in its own accessibility control, require eight English Orca speech markers and independently check audio activity, and report failures with bounded stage and session deadlines. GitHub-hosted validation is pending. <!-- OpenAI-Codex_UXFix07_W02 -->

- 2026-12-26 - Update the narrow-screen Project link check to use the localized destination and verify both the section jump and menu close. Check the full Windows installation result count separately from the rows displayed on each page. Improve wrapping in the German preview sidebar. Add the film player’s M mute shortcut and refine audio calibration and same-origin image checks. Hosted verification is pending. <!-- OpenAI-Codex_UXFix06_W01b -->

- 2026-12-26 - Check the cache versions separately for the homepage film player, film links on other pages, subtitle resources, and media files. <!-- OpenAI-Codex_Website03 -->

- 2026-12-26 - Refine media-source failure and keyboard retry checks, restore player focus and playback on retry, and retain caption synchronization checks. Refine narrow and German navigation, the 1,180px layout, locale-picker checks, and Orca reader-check expectations. Hosted gates remain pending. <!-- OpenAI-Codex_UXFix04 -->

- 2026-12-26 - Add scoped feature evidence to the guide and prepare localized route-journey copy. Refresh the guide locale cache and preserve existing verification limits. <!-- OpenAI-Codex_UXJourney03 -->

- 2026-12-26 - Keep the Optional AI label and film chapter text readable in compact layouts. Align regression fixtures with localized nested links and the current catalog revision. <!-- OpenAI-Codex_UXReadyW02 -->

- 2026-12-26 - Align cache references for narrow-screen Optional and profile controls and film chapter typography. Document test-order dependencies while retaining all failure reporting and deployment gates. <!-- OpenAI-Codex_W02 -->

- 2026-12-26 - Align guide and homepage status with Windows test downloads, installation records, limited OpenRouter evidence and the current Linux target. Add conditional original-MSI guidance and refresh the 18 locale catalogs. <!-- OpenAI-Codex_GuideSync47 -->

- 2026-12-26 - Preserve exact resource and download URLs during locale changes while retaining language on published page links. <!-- OpenAI-Codex_WebDelivery -->

- 2026-12-26 - Add a one-minute film overview and installation-record link, clarify prototype status and separate app-preview examples, and improve compact navigation and route-board guidance. Add optional local demo JSON import, export and clearing with bounded validation. <!-- OpenAI-Codex_UXWeb -->


- 2026-12-22 - Document the proposed two-branch release-data flow and its verification limits. On caption failure, restore English captions while preserving playback position and play/pause state. Fix the hosted film playback check. <!-- OpenAI-Codex_film44_docs -->

- 2026-12-22 - Add a Windows installation records page for published Setup and MSI inventories, with build and installer selection, path search, hidden-entry filtering, pagination, verification metadata, first-run and Windows-managed path notes, and empty or invalid-data states. <!-- OpenAI-Codex_film44_docs -->

- 2026-12-22 - Document the film-library replacement for the interactive tour, legacy-link and no-storage behavior, 18-language caption selection and downloads, and audio mastering targets. <!-- OpenAI-Codex_Website03Docs -->

- 2026-12-22 - Correct the Windows installer download instructions in the tutorial. Identify it as an illustrated guide to the released `v1.0.0` Public Beta and direct users to verify the repository, fixed release tag and installer SHA-256. Refresh the production run link and QA summary. <!-- OpenAI-Codex_website01 -->

- 2026-12-21 - Add a four-film library with 22 localized player strings across 18 Website languages, English captions and chapter navigation for films 01, 02 and 04. Revalidate the film manifest and chapter metadata whenever requested. Keep chapter buttons within the available player column and wrap long labels. Keep user-selected film and chapter views beneath the fixed navigation, avoiding scroll when the video already fits. A trusted card activation resumes a paused active film at its current clock, leaves a playing film untouched and replays an ended film; history and language changes do not start playback. Illustrate the released v1.0.0 Public Beta and capture homepage navigation in the Website walkthrough. Keep narrow-screen playback at 16:9 with controls that leave links unobstructed. Add a silent reduced-motion-aware Hero loop and fixed SP44 identifiers with visible Design 4 marks on films 01–04. Avoid restarting unchanged film poster requests during localized catalog renders. <!-- OpenAI-Codex_film44_docs --> <!-- OpenAI-Codex_website01 -->

- Hide the duplicate stage icon in lower-band previews while retaining the full-stage button, keyboard focus and separate playback control. <!-- OpenAI-Codex -->

- Reserve separate source and cinema artwork bands across illustrated scenes. Fall back to the full source frame when the available space is insufficient. <!-- OpenAI-Codex -->

- Separate document artwork from source text in tour previews. Remove the legacy illustration when the cinema artwork has a reserved band, and use the full source frame when text does not fit. <!-- OpenAI-Codex -->

- Keep language selection available when the English catalog fails. Name the home panel in all privacy preference choices and keep Google Fonts separate. Return failed learning-data saves to the first invalid draft and its error location. <!-- OpenAI-Codex -->

- Correct full-screen targeting and focus restoration, pause the tour during documentation search, and preserve caption language on fallback. Bound locale requests and keep invalid learning drafts out of saved examples. Clear stale AI previews and list the separate tour-position preference in the privacy policy. <!-- OpenAI-Codex -->

- Initialize chapter markers in the player scope before building controls. Add a simulated DOM regression for opening, switching previews, formats, language and keyboard navigation. <!-- OpenAI-Codex -->

- Add full, Teaser and Trailer edits with a shared film clock, chapter previews, speed, volume, captions, full screen, moment links and WebVTT export. Add opt-in local narration with music ducking and optional device-only position recovery. Keep audio, narration and position storage off by default. Offline checks cover edit mapping, local voice selection and synthetic audio. <!-- OpenAI-Codex -->

- Validate real AudioContext timing, audio controls, closing links and offline music in a separate hosted three-engine check using a PulseAudio null sink on Ubuntu. <!-- OpenAI-Codex -->

- Bound each tour audio startup to four seconds. Cancel pending starts on pause, seek, language change or exit, and show a localized retry notice when audio is unavailable. <!-- OpenAI-Codex -->

- Add an independent, opt-in synthesized background track and keep action sounds separate. Restore playback after a slow opening preview only when playback was still intended. Guard navigation at the ends, link the closing artwork to the route demonstration, and give narrow portrait Teach and Imitate boards more room. <!-- OpenAI-Codex -->

- Align session controls, editor and export content in a shared tour column on larger frames. Center the Teach sequence below its scene and retain compact layouts on short screens. <!-- OpenAI-Codex -->

- Keep the page title and current section heading together in document tour shots. Drop the optional topic label when the measured preview is too short. <!-- OpenAI-Codex -->

- Fit tour previews and localized diagram labels within their available space. Keep monitor controls, card labels and landing markers clear, and use compact symbols in narrow previews. <!-- OpenAI-Codex -->

- Give landscape chapter titles a complete line box and use source headings for the closing guide and policy shots. <!-- OpenAI-Codex -->

- Keep the homepage tour entry within the hero on short screens. Frame isolated previews using their full padding and wrapped text, and illustrate scope selection and masking without crowding the monitor scene. <!-- OpenAI-Codex -->

- Align the tour’s Home, Teach, Imitate, AI and learning-data shots with their captions. Show distinct comparison rhythms, leave AI review undecided, and separate the ZIP and log illustrations. <!-- OpenAI-Codex -->

- Fit feature illustrations and summaries to the measured preview. When the full composition cannot fit, retain the illustrated example and its localized caption, then reassess after resizing or changing language. Let chapter metadata and page titles share lines in short landscape layouts. <!-- OpenAI-Codex -->

- Extend the opening and closing artwork across the full stage while preserving the subject's safe area. Make isolated source backgrounds transparent, align split-view text, and use the concise host validation step when a health response cannot fit. Keep the export demonstration's limitations visible. <!-- OpenAI-Codex -->

- Compose the tour's original illustrations beside or above focused source excerpts when space permits. Prioritize readable source content on short or text-heavy screens, and give the opening and closing artwork an opaque full-stage backdrop. <!-- OpenAI-Codex -->

- Keep the tour's landing target and wordmark within the continuous camera frame. Refit the current source after seeking, caption changes and stage resizing, including while paused. Add adjacent-frame projection and camera lifecycle regressions. <!-- OpenAI-Codex -->

- Shape the tour around a continuous jump, six short visual bridges and subject-specific camera moves. Prepare one isolated preview ahead, refine the player controls and captions, and add an opt-in synthesized score driven by the film clock. Keep sound off by default and stop it during seeking, loading or pause. <!-- OpenAI-Codex -->

- Reserve a safe area beside tour previews for the watermark and playback symbol. Reframe source summaries, editor text, export choices and diagram legends, and attach the retry button only on failure. Add offline checks for these frames and control states. <!-- OpenAI-Codex -->

- Refine the silent tour film with continuous opening motion, compact source-page framing and readable landscape captions. Keep the decorative stage watermark above previews and below controls, and pause at the opening hold if the first preview is still loading. Add offline framing, timing and watermark checks. <!-- OpenAI-Codex -->

- Recast Watch tour as a silent, seekable product film with original opening and closing artwork, localized shot captions, focused synthetic examples and bounded sandbox previews. Add stage playback, drag-to-seek pause and resume, chapter marks, safe page links on failure and reduced-motion key frames. Offline checks cover timing, framing, links and 18 languages. Browser behavior requires hosted verification. <!-- OpenAI-Codex -->

- Adapt the tour to short landscape screens with side-by-side previews and captions, compact 44px controls and camera realignment on resize. Keep the page link reachable with enlarged text, bound and scroll long headings, and reset the story, heading, caption and link scroll positions between scenes. Add a hosted landscape geometry probe and offline checks. Deployment and hosted verification remain pending. <!-- OpenAI-Codex -->

- Fix sandboxed tour previews in Firefox by using a validated, project-path HTTPS content security policy for styles, images, fonts and the base URL. Preserve the sandbox and add offline source validation plus hosted checks for applied CSS and the visible banner. Deployment and hosted verification remain pending. <!-- OpenAI-Codex -->

- Clarify the tour's player benefits and current page position in all 18 languages. Pause on preview failure, preserve query boundaries for in-page links, and coordinate localized preview loading. Extend the hosted Chromium tour probe to verify every route after first-party resources settle. <!-- OpenAI-Codex -->

- Add an explicitly started, seven-chapter product tour covering all 29 public content pages. Show sanitized, read-only page previews with timed camera targets, localized captions, chapter seeking, pause, replay, exit and direct page links. Pause on tab hiding, respect reduced motion, and keep previews free of live controls, tracking and consent actions. Add offline route, locale and timeline checks and targeted deployed-browser probes. <!-- OpenAI-Codex -->

- Fix the homepage Settings cookie-policy link's 32px override with a cookie-specific 44px, vertically centered, wrap-safe target. Bump the homepage stylesheet cache version and add a regression that checks the actual cascade and selector specificity. <!-- OpenAI-Codex -->
- Add four indexed Windows app policy sections for terms, privacy, intellectual property and accessibility, with direct links in Settings on all six browser-only app-preview screens. Keep Website cookie and storage choices scoped to the Website, distinguish the development prototype from the UI-only `v0.0.1` package, and clarify independent consent, file, capture, input and AI boundaries. Localize the policies and Settings labels in all 18 languages, correct the DeepSeek Open Platform Terms URL, and add offline policy regressions. The preview itself does not collect Windows consent or contact Windows app services. <!-- OpenAI-Codex -->
- Raise Learning data disclosure controls to 44px, add a translated mobile link to the file tree, and give the Game Monitor sample-view selector a contained, full-row layout at every breakpoint. Give coarse-pointer scope selection a 44px target and apply narrow-screen sizing to app selectors and search fields. <!-- OpenAI-Codex -->
- Complete the Website accessibility and six-screen UI crosswalk fixes: make mapped disabled controls reachable as Help-mode links, preserve native folder disclosure and visible-only batch selection, reject parent/child batch pairs, list folder-operation impact, count built-in `samples.json` records, classify invalid manifest schemas, and commit Undo/Redo snapshots after successful changes. Add static operation anchors to all 17 guides, repair the six safe return routes and locale handling, and document 1,342 matching messages across all 18 locale catalogs. Synchronize cache versions for the modified app-shell, navigation, monitor, and feature-page scripts/styles, and guard the phone workspace order in offline regressions; these checks do not constitute browser or Windows-app acceptance. <!-- OpenAI-Codex -->
- Add unique static titles and 120–160 character descriptions, canonical links, 18 locale alternates, Open Graph/Twitter tags, and `WebSite`/`WebPage` JSON-LD to all 29 tracked public pages. Add a 29-URL sitemap, an asset-allowing robots file, and a `noindex` 404 page; keep ownership-verification files out of the sitemap. Localized metadata now follows the synchronized `?lang=` URL and restores the authored English metadata when English is selected. Add offline SEO, navigation, locale, and accessibility regressions. <!-- OpenAI-Codex -->
- Complete locale URL and same-site link synchronization on the five documentation pages that were missing the flow marker while preserving the Legal page’s `#top` anchor. Keep the custom 404 outside tracked public-page discovery and test that case offline. <!-- OpenAI-Codex -->
- Improve the phone Learning data screen with a visible 44px search/filter disclosure, preserve focus when the disclosure collapses or the viewport changes, and keep the menu opening focus on the first app destination. Limit session-status dot styling to its decorative icon and keep status text readable. Defer the noncritical homepage background script, add dimensions to content images, and use English placeholder interpolation until a walkthrough translation is ready. <!-- OpenAI-Codex -->
- Document the planned `[browser-check]`: after an eligible public Website push is deployed, GitHub-hosted Playwright is intended to check Chromium, Firefox, and WebKit at desktop and narrow-screen sizes. No run result is claimed before a successful deployed-site check. <!-- OpenAI-Codex -->
- Clarify that `v0.0.1` is a UI-only release with no product functionality and is not a complete application or installer; distinguish it from the Website's browser-based interface preview. <!-- OpenAI-Codex -->
- Add a keyboard-operable Menu disclosure to all six app-preview screens, exposing each destination without horizontal swiping. Keep the brand and menu control in a separate 56px header, use a 44px locale row and touch targets, and adapt short landscape layouts to two columns. Preserve the selected locale in same-site links as soon as a language is chosen and immediately before navigation, including when optional storage consent is absent. Keep the public homepage menu focus behavior and restore its hero heading from its stable locale key after language changes. Expand offline regression coverage to all 29 website, app-preview, and feature-guide pages, 17 walkthroughs, 18 locale catalogs, locale-aware links, and local assets. <!-- OpenAI-Codex -->
- Replace the learning-data placeholder with a responsive, memory-only multi-root workspace and nested file tree with an adjustable desktop tree pane. Add visible search, type filters, sorting, create, built-in sample import, rename, move, reversible recycle-bin deletion, multi-file JSON/JSONL editing, per-tab unsaved drafts, and line/column diagnostics that keep malformed text editable. Preview the existing learning ZIP contents (manifest.json, samples.json, and the KNN model together) separately from the operation/review log JSON; validate the built-in ZIP example before confirmation and replace only the selected root's Learning folder and learning-package.zip. Preserve unrelated root items, folders and logs. The page never reads or writes device files, persists changes, uploads, or downloads. Add 78 translated messages to all 18 locale catalogs (1,170 to 1,248). <!-- OpenAI-Codex -->
- Keep successful locale changes in the picker and announce them through a visually hidden live region without an overlay. Show a six-second visible fallback notice only when the requested translation cannot load. Bust the shared locale script and style cache across all 29 HTML entry points. <!-- OpenAI-Codex -->
- Replace the homepage and guide's generic 61/61 test-count claim with links to the Source_Code README, which records the dated, focused validation runs and their limits. <!-- OpenAI-Codex -->
- Improve accessible control-boundary contrast across the visitor site, desktop-shell preview, and feature walkthroughs. Raise app-preview boundary-note text from 10px to 12px. Eagerly prioritize the above-the-fold homepage banner. Add compact 96 × 96 icon and 1600 × 533 banner derivatives while preserving the v4 source artwork; reduce the icon from 571,447 to 6,136 bytes and the homepage banner from 948,929 to 67,932 bytes. Add 3 translated status messages to all 18 locales to distinguish the Windows prototype's combined KNN/sample ZIP and separate JSON log from the website-only export preview, and to clarify that Windows AI takeover is not enabled. Preserve LF line endings in the five affected locale catalogs to avoid EOL-only diff churn. Exclude the local Taste browser profile directory from standard repository staging. <!-- OpenAI-Codex -->
- Complete the six-screen app-preview flow with independent Teach, Imitate, AI Assist, and Learning data pages, direct feature-guide links, matching return links, and a live preview of selected export categories. Add 46 translated interface and interaction messages to all 18 catalogs (1,121 to 1,167 messages). The examples remain local and synthetic; they do not connect to a game or input device, send a model request, or create an export file. <!-- OpenAI-Codex -->
- Add a responsive game-monitor UI preview with selectable simulated inputs, a movable local cursor, session and AI-takeover states, an auto-follow learning log, and configurable export-item selection. Translate the new controls and status messages across all 18 locales; no real game, device input, model request, capture, or file operation is connected. <!-- OpenAI-Codex -->
- Expand the English locale source catalog and all 17 translated catalogs from 1,059 to 1,089 messages, preserving locale metadata and `{count}`, `{x}`, `{y}`, and `{device}` placeholders. <!-- OpenAI-Codex -->
- Clear language-change announcements after six seconds in an out-of-flow status notice; preserve manual-switch scroll position, including on pages with a URL fragment, while retaining initial deep-link navigation. <!-- OpenAI-Codex -->
- Add the shared language picker to the responsive app UI preview and its 17 feature guides. Preserve the selected locale across guide links, localize replay captions and SVG status labels, identify navigation links as feature walkthroughs, and expose the narrow-screen Controls & safety link to assistive technology. <!-- OpenAI-Codex -->
- Update project status and provider documentation for the pushed AI-review prototype, its seven provider options, request boundaries, and unverified live-model and game compatibility. <!-- OpenAI-Codex -->
- Complete the 1,059-key source catalog and all 17 translated locale catalogs; preserve `{name}` placeholders and Arabic right-to-left layout. <!-- OpenAI-Codex -->
- Update the selected Source_Code Python validation count to 61/61 across the homepage, guide, and all 18 locale catalogs; keep the .NET host state explicitly unverified. <!-- OpenAI-Codex -->

- Add the responsive desktop-shell UI reproduction and 17 unique feature walkthroughs mapped to nine animated SVG scene types, with keyboard stepping, replay/reset, and reduced-motion support. The demonstrations connect to no game, screen, input source, file operation, or model provider. <!-- OpenAI-Codex -->

- Keep Russian action choices readable on narrow screens and expose each feature scene's changing caption below its illustration when the SVG labels are too small. Remove fixed 320px minimums from the app UI preview and feature detail pages. <!-- OpenAI-Codex -->

- Clarify Windows 10/11 as initial unverified targets, evaluate later Windows releases individually, describe Linux as future work, and state the goal to avoid a game whitelist across all 18 language catalogs. <!-- OpenAI-Codex -->

- Localize all eight policy sections in 18 languages, preserve original link destinations and fall back to English if a translation cannot load. <!-- OpenAI-Codex -->

- Add a legal center, direct footer links and reversible choices for preference storage and remote fonts. Keep optional features off until selected. <!-- OpenAI-Codex -->

- Use the ShadowPlayer app icon in the homepage and documentation footers. <!-- OpenAI-Codex_footer_icon -->

- Wrap long route playback labels on narrow screens while preserving 44px grid cells. <!-- OpenAI-Codex_routefix -->

- Add shared language switching for 18 locales with a 1,059-key English source dictionary, translated catalogs, RTL support, and locale-aware diagrams, page interactions, and documentation search. <!-- OpenAI-Codex -->
- Fix translated navigation wrapping, RTL route-grid coordinates, translated obstacle labels, and diagram rerendering after locale changes. <!-- OpenAI-Codex -->
- Refresh the guide's active topic filter after locale changes and allow long mobile calls to action and locale status text to wrap within the viewport. <!-- OpenAI-Codex -->
- Fix 320px overflow from the home closing footer grid and documentation titles without clipping page content. <!-- OpenAI-Codex -->
- Add a GitHub profile link to the copyright notice on all five pages. <!-- OpenAI-Codex_footer -->
- Let the home route-demo section grow beyond one screen on wide viewports so following sections no longer cover its board and controls.
- Replace the decorative header symbols on the four documentation pages with the v4 app icon.
- Use the v4 app icon beside the responsive home wordmark while preserving its accessible name and pointer response.
- Add a home-page route-learning demo that trains a small browser-local k-nearest-neighbors model from recorded moves, tests new starts, and accepts corrections while preserving route replay.
- Keep the home menu control inside narrow viewports; contain long inline code and make reference tables keyboard-scrollable on small screens.
- Add visible GitHub repository, release, Discord, and email links to the five visitor-page footers.
- Integrate the original v4 app icon, homepage banner, and absolute Open Graph/Twitter preview image across the five visitor pages.
- Redesign the home page around the project's actual goals and verified prototype status. Remove the former trial CTA and simulated model interface; document the host-worker health check and clearly label model connections as planned.
- Add an accessible narrow-screen navigation menu across the home page and documentation pages.
- Update prototype command examples and architecture notes to match the current .NET host and Python worker implementation.
- Replace the forest-green and lime palette across the home page, documentation, interactions, diagrams, and favicon with a near-black and cyan system.
- Add route playback controls for scrubbing, stepping, play/pause, and resetting the recorded path.
- Add an interactive Host/Worker health-check flow explanation; its animation does not launch either process.
- Add visible documentation search with Ctrl/Cmd+K, heading navigation, and focus restoration. Add a subtle home wordmark pointer response that stays static for touch and reduced-motion settings.
- Add an original SVG game-scene concept card to compare sample actions, keys, and directions on one fixed frame, with keyboard/touch controls and a short reduced-motion-aware pixel transition.
- Add a local image magnifier with drag-and-drop and file selection for PNG, JPEG, and WebP images; previews stay in browser memory and can be reset.
- Add the initial static website and project guide, with clear labels for planned and unverified application capabilities.
- Add a searchable guide, system-aware appearance options, and public GitHub repository statistics with unavailable states.
- Include the official website code and content license texts.

<!-- Authored by: OpenAI-Codex_Responsible: Website -->
<!-- Modified by: OpenAI-Codex -->
<!-- Modified by: OpenAI-Codex_Website01 -->
