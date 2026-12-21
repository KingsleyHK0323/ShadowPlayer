<div align="center">

  <h1>
    <a href="https://kingsleyhk0323.github.io/ShadowPlayer/">
      <img src="assets/brand/shadowplayer-banner.png" width="900" alt="ShadowPlayer">
    </a>
  </h1>

  <p><b>A source-available project exploring gameplay learning and AI model integration.</b></p>

  <p>
    <a href="#overview">Overview</a> •
    <a href="#website-features">Website features</a> •
    <a href="#project-status">Project status</a> •
    <a href="#film-library">Film library</a> •
    <a href="#local-preview">Local preview</a> •
    <a href="#deployment">Deployment</a> •
    <a href="#licenses">Licenses</a>
  </p>

  <p>
    <a href="https://github.com/KingsleyHK0323/ShadowPlayer/tree/Website">Website branch</a> •
    <a href="https://github.com/KingsleyHK0323/ShadowPlayer/tree/Source_Code">Source_Code branch</a>
  </p>

</div>

## Overview

ShadowPlayer is an early-stage, source-available software project. It aims to explore learning gameplay from player demonstrations and combining machine learning with local or cloud AI models. The home page includes a small k-nearest-neighbors route toy that learns from a visitor's recorded moves and corrections in browser memory; it is an illustrative website demo, not ShadowPlayer application inference, and does not operate a game.

The `Website` branch hosts the static project site and documentation. Application prototypes are maintained in the [`Source_Code` branch](https://github.com/KingsleyHK0323/ShadowPlayer/tree/Source_Code). Windows 10 and Windows 11 are the initial target versions. Compatibility with either version or any game has not been verified. Future Windows releases will be evaluated individually before compatibility is claimed. The project aims to avoid a game whitelist; this remains a goal, not a verified capability. Linux is a future plan, not a current target, and has not been tested. See the [project guide](guide.html#compatibility) for this status.

## Website features

<table>
  <tr>
    <td width="50%">
      <h3>Project documentation</h3>
      <p>Browse project status, the user guide, architecture notes, and the Python worker and .NET host API reference.</p>
    </td>
    <td width="50%">
      <h3>Illustrative interactions</h3>
      <p>Record and replay a route, then test a browser-local k-nearest-neighbors learner against a new start and correct its guesses. The architecture page also explains the host-worker health check step by step. The toy model stays in page memory; it does not control a game, launch prototype processes, or send route data to a server.</p>
    </td>
  </tr>
  <tr>
    <td width="50%">
      <h3>Action and image comparison</h3>
      <p>Compare example actions, keys, and directions on an original scene. The guide's magnifier can inspect that scene or a selected PNG, JPEG, or WebP image locally in the browser; files are not uploaded or saved by the site.</p>
    </td>
    <td width="50%">
      <h3>Accessible browsing</h3>
      <p>Use responsive navigation, system-aware light and dark themes, on-page documentation search, keyboard controls, and reduced-motion support.</p>
    </td>
  </tr>
  <tr>
    <td colspan="2">
      <h3>Interactive desktop-shell preview</h3>
      <p>Explore six responsive, 18-language app-preview screens: Home, Observe, Teach, Imitate, AI Assist, and Learning data. At phone widths, a keyboard-operable Menu disclosure exposes all six destinations without horizontal scrolling; Escape closes it and restores focus to the Menu control. Move the illustrative game-view cursor, record sample actions, replay a sample route, preview a synthetic AI analysis, and edit example JSON/JSONL in the Learning data workspace. That page opens multiple fixed sample game roots, preserves unsaved drafts across tabs, and demonstrates create, import, rename, move, recycle, and restore actions entirely in page memory. It validates a built-in learning ZIP example and asks before replacing only that root's example learning data. Its export preview groups the manifest, samples, and KNN model in one learning ZIP and keeps the operation/review log in a separate JSON file. On narrow screens, a translated Folder tree link jumps to the file list; search fields, selectors, the Learning ZIP and Recycle bin disclosures, and workspace actions have 44px minimum touch targets. Nothing is read from or written to visitor files; leaving or reloading the page clears edits. Home settings offer quick links or a recent-project empty state; the panel choice is stored only when optional preference storage is enabled. The public homepage menu moves keyboard focus to its first link when opened. Follow 17 directly addressable feature walkthroughs with keyboard controls, reduced-motion support, and readable narrow-screen captions. All interactions are visual demonstrations: no game, physical input device, model request, screen capture, player data, or export file is connected. The Observe screen's AI takeover control is a visual mock because AI takeover is not enabled in the Windows prototype.</p>
    </td>
  </tr>
</table>

## Product tour

The player uses a non-dialog element for full screen and restores focus on exit. Documentation search pauses the tour and resumes only if it was playing when search opened. A failed caption catalog falls back to English with the correct language and direction. Tour position remains a separate opt-in from Website preferences. <!-- OpenAI-Codex -->

The film pairs original illustrations with focused, read-only excerpts of the actual pages when space allows. On small or text-heavy screens it prioritizes the source text and uses a compact excerpt for export results and health checks. Feature previews retain their full summaries when they fit and otherwise show the complete illustrated example with its caption. The opening and closing artwork fills the stage without stretching the original composition. Source previews share the stage's dark color scheme, and long code lines wrap within the available space. <!-- OpenAI-Codex -->

The opening camera keeps the landing ring, both actors and the wordmark in frame. Seeking or resizing the stage refits the current source even while playback is paused. <!-- OpenAI-Codex -->

Select **Watch tour** to start a seven-chapter product film covering all 29 public content pages. The opening and closing use original ShadowPlayer artwork. Six short visual bridges lead into sanitized previews of the actual site, with synthetic demonstrations of scope selection, Teach, Imitate, optional AI review and learning-data packaging. Captions and controls follow the same seekable timeline in all 18 site languages. The isolated preview measures both vertical insets and the current text before fitting the illustration. Compact monitor shots retain the game image and the stop action, with long labels allowed to wrap. Scope scenes show the selected area, overlapping windows and masking in a synthetic illustration. The Teach and Imitate scenes show successive synthetic actions and comparisons, while AI review leaves the decision open. Learning packages and separate operation logs are illustrated without creating files.

Click or tap the stage to pause or resume. The playback controls also support keyboard operation, chapter selection, seeking, replay and exit. Dragging the timeline pauses playback while showing the selected position; releasing it resumes only if it was playing before the drag. Canceling, leaving the tab or reaching the end keeps playback paused. Reduced motion uses static key frames. The player keeps the previous frame while the next preview loads and pauses with a retry and page link on failure. The opening follows the player and shadow along one continuous route. The middle scenes frame selected source content for the current action. A small decorative watermark stays in the stage corner throughout playback, seeking and replay. It does not receive input or appear on ordinary pages. The preview reserves a separate area for the watermark and playback symbol. Source summaries and example results remain visible alongside the focused illustration. <!-- OpenAI-Codex -->

Lower-band previews hide the duplicate stage icon to keep source text clear. The stage remains clickable and keyboard-operable, and the separate playback control remains available. <!-- OpenAI-Codex -->

Document and policy shots reserve a separate artwork band when the source text fits. Other illustrated shots use a separate band as well, with the source frame taking priority when it needs more space. On smaller frames or with longer translations, the source text takes priority. The player never overlays the legacy illustration on a reserved document band. <!-- OpenAI-Codex -->

**Background music** and **Action sounds** are independent and off by default. Each opt-in uses original, locally synthesized audio. Music follows the film clock across prepared scenes, while action sounds mark selected visual beats. Neither starts playback or saves a preference. Pausing, seeking, loading, leaving the tab or closing the tour silences the audio. Audio startup waits at most four seconds. If it fails or the browser suspends audio, the control stays off and shows a retry message. Select it again to retry when permitted. The tour never resumes audio automatically. At the closing artwork, **Train your shadow** opens the homepage route demonstration, and **Open this page** still opens the legal page. Run `node tests/tour-music-regressions.mjs` for the synthetic audio checks. <!-- OpenAI-Codex -->

Use the player settings to choose the full 348-second film, the 29-second Teaser or the 84-second Trailer. The edits share the original film clock. Chapter previews, speed, volume, captions and full screen are available in the player where supported. **Link to this moment** opens the selected edit at its current time using `tour`, millisecond `t` and an explicit `lang` parameter. **Download captions** exports the selected language as a WebVTT file. The player does not export a video file. <!-- OpenAI-Codex -->

Optional narration uses only a matching local browser or system voice. If no suitable local voice is available, captions remain visible. Narration lowers the music while a line is spoken. Audio and narration are off by default. **Remember tour position on this device** is a separate opt-in. It stores only the edit and bounded time in browser storage. Use **Resume tour** to restore it, or clear the checkbox to remove it. A storage failure does not prevent playback. <!-- OpenAI-Codex -->

The closing guide and policy shots show the source headings and available topic labels. Use **Open this page** to read the complete text. The architecture and API shots retain their detailed examples. <!-- OpenAI-Codex -->

The isolated feature diagrams fit translated labels within their cards and keep text clear of nearby symbols. On narrow previews, compact symbols replace the diagram text. Rule labels stay above the route and landing marker. Document shots pair the source page title with the current section heading. Short layouts omit the optional topic label when it does not fit. On wider, taller previews, session controls, the editor and export use a shared reading column. The Teach action sequence aligns beneath the scene. Short previews retain their compact layout. The source guides remain unchanged. <!-- OpenAI-Codex -->

Previews use a restricted same-origin sandbox without scripts or forms. Playback does not activate controls, request consent, capture input, contact an AI provider, create downloads or add tracking. The Website is illustrative, the development application remains a prototype, and 0.0.1 is UI only. Game compatibility remains unverified.

<!-- OpenAI-Codex -->

## Website pages

| Page | Contents |
|---|---|
| [Project home](index.html) | Project goals, status, and browser demonstrations |
| [Project guide](guide.html) | Current status, AI provider preview, and compatibility notes |
| [User guide](usage-guide.html) | Python worker and .NET host prototype commands, plus the action and image demonstrations |
| [Architecture](architecture.html) | Prototype boundaries and the host-worker health-check flow |
| [API reference](api-docs.html) | Python worker, adapter, mock CLI, and .NET host details |
| [App home preview](app-ui/index.html) | Home screen with project status, quick links, and a consent-aware right-panel preference |
| [Observe preview](app-ui/monitor.html) | Simulated game view, session controls, learning log, and export selection |
| [Teach preview](app-ui/teach.html) | Start and stop a synthetic demonstration, add sample actions, and inspect the illustrative sequence |
| [Imitate preview](app-ui/imitate.html) | Play, pause, step through, reset, and compare two illustrative routes |
| [AI Assist preview](app-ui/ai-assist.html) | Select an example provider and request mode, then preview a local synthetic analysis |
| [Learning data preview](app-ui/learning-data.html) | Browse multiple sample roots with an adjustable tree pane, edit JSON/JSONL, recover deleted examples, and preview the ZIP plus separate log JSON without file access |
| [Feature walkthroughs](features/) | Seventeen individually addressable demonstrations with dedicated links back to their matching app-preview screen |

## Film library

The four-film player is integrated in the Website source at [#films](https://kingsleyhk0323.github.io/ShadowPlayer/#films). Its 22 player strings are translated across all 18 Website locales. Narration and WebVTT captions are in English. Selected-film links carry the film ID, playback time in seconds and current locale. The player revalidates the film manifest and chapter metadata on each request; locale updates leave unchanged poster URLs untouched, so loaded images and lazy requests are not restarted. Versioned player strings retain their normal cache behavior. Chapter buttons wrap inside the available player column instead of scrolling horizontally. Direct film selections and trusted chapter clicks bring clipped video controls beneath the fixed navigation; share-link restores and language changes do not trigger this scroll. Selecting the active film again preserves its time and playback state. A trusted card activation resumes a paused film from its current time without reloading a playing film; an ended film replays from the start. Language and history changes do not start playback. If playback or captions fail, the player offers direct MP4 and English WebVTT downloads. <!-- OpenAI-Codex_website01 -->

The project tour uses original frame-driven animation. The Website walkthrough uses real Playwright captures of Website pages with separate camera and transition animation. The Windows Beta trailer pairs kinetic typography with an original score and has no voice-over. The app tutorial is an illustrated guide to the already released [v1.0.0 Public Beta](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0). Before installing, confirm the release is under [KingsleyHK0323/ShadowPlayer](https://github.com/KingsleyHK0323/ShadowPlayer) with the fixed `v1.0.0` tag, then compare the installer SHA-256 with the digest shown for its release asset. The editable GitHub release title may differ from the installed Start menu name. Game compatibility needs separate testing. Films 01, 02, and 04 include English narration and chapters with thumbnails. All four player films include English WebVTT captions. The separate silent, text-free hero loop supports MP4 and WebM with a poster and reduced-motion fallback. The existing 18-language interactive product tour remains separate.

The GitHub-hosted production run for source revision `0fa6bbebcd2e335357ff1396c605b10a3aa1f7dd` [passed all seven jobs](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/50921251441), including 67 of 67 prepare tests. The run generated 13 QA sheets and checked 27,104 frames across 74 scenes, 77 caption cues and 16 chapters. QA recovered the expected film ID in all 90 samples (15 per file), verified visible Design 4 marks in 60 samples from films 01–04, and found no visible K mark in 30 Hero samples. See [film production and publication notes](videos/README.md) for details and the separate Pages handoff. <!-- OpenAI-Codex_website01 -->

<!-- OpenAI-Codex_film44_docs -->

## Languages

English is the default source, and the site includes translated catalogs for all 17 additional locales: `zh-Hant`, `zh-Hans`, `ja`, `ko`, `fr`, `de`, `es`, `pt-BR`, `it`, `ru`, `pl`, `tr`, `ar`, `hi`, `id`, `th`, and `vi`. All six app-preview screens and the 17 feature walkthroughs use the same language picker. Internal links receive the selected `?lang=` value as soon as a language is selected and immediately before navigation, so cross-page language retention does not depend on optional preference storage. Persistent locale storage remains opt-in. A locale without an available translated catalog falls back to English and announces that fallback. Arabic uses right-to-left layout while keeping game-scene coordinates left-to-right.

Locale files live in [`assets/locales/`](assets/locales/). `en.json` is the 1,350-message source dictionary: preserve its `messages` keys, translate only matching values, and keep each placeholder token intact. Set translated locale files to `"status": "translated"`; the site retains the current page, section, app-preview screen, walkthrough, and scroll position when the visitor switches languages. The picker displays the selected language, and a visually hidden polite live region announces successful changes without covering page content. If a translation cannot load, a visible fallback notice and the live region announce that English is shown; the notice clears after six seconds. URL-selected deep links remain honored during initial load. <!-- Updated by: OpenAI-Codex -->

Help mode on each app-preview screen links documented controls to a specific feature-guide section and returns to the originating screen and anchor. Disabled controls with guide mappings become keyboard-operable guide links while Help mode is active. The Learning data preview also demonstrates visible-match filtering, same-root batch actions that reject parent/child selections, integrity checks, draft comparisons, Undo/Redo, per-item recycle restoration, and unsaved-draft prompts. Folder actions list the contained example items they affect. These operations use fixed sample data in page memory only; they do not read or write visitor files, upload content, create a ZIP or log, contact an AI provider, or connect to a game.

## Project status

The `Source_Code` branch contains early Python worker and C#/.NET console-host prototypes. Its mock demonstration command produces synthetic JSONL records with placeholder frame metadata and simulated input events. That command does not capture a real screen, intercept device input, or train a model. The pushed, optional AI-review prototype lists DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), Ollama Cloud, local Ollama, and custom OpenAI-compatible endpoints. Text is the default request mode, image-based vision requires opt-in, and each request requires confirmation. No live provider endpoint, model behavior, OCR, or game compatibility has been verified; these preview options do not promise release support. See the [Source_Code README](https://github.com/KingsleyHK0323/ShadowPlayer/blob/Source_Code/README.md) for details and boundaries.

Version `v0.0.1` is UI-only: it provides interface screens, with no product functionality, and is not a complete end-user application or installer. The Website branch also includes a browser-only six-screen interface preview; its synthetic interactions do not operate the Windows application. The AI-review prototype does not establish a verified local or cloud model integration, and it does not control a game. Windows 10 and Windows 11 are initial targets, but compatibility with either version or any game has not been verified. Future Windows releases will be evaluated individually before compatibility is claimed. Linux is a future plan, not a current target. The project aims to avoid a game whitelist; this remains a goal, not a verified capability. Website demonstrations are separate from these application prototypes. <!-- Updated by: OpenAI-Codex -->

## Local preview

The site is static and has no frontend package-install or build step. Serve the `Website` branch over HTTP because some pages use JavaScript modules that browsers may restrict when opened directly as `file://` URLs.

Requires Git and Python 3:

```powershell
git clone --branch Website --single-branch https://github.com/KingsleyHK0323/ShadowPlayer.git
Set-Location ShadowPlayer
python -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000/` in a browser. Press `Ctrl+C` in the terminal to stop the preview server. See the [Python `http.server` documentation](https://docs.python.org/3/library/http.server.html).

## Website policies

The [legal and privacy page](legal.html) contains eight Website policy sections and four directly linked Windows app sections for terms, privacy, intellectual property and accessibility. The Windows text describes the separate Python development prototype and distinguishes it from the UI-only `v0.0.1` package. The browser-based app preview is informational only: it does not collect Windows consent or access Windows settings, files, capture, input or AI services. Website cookie and browser-storage policies apply only to this Website. Use **Privacy settings** in the footer to change Website preferences and Google Fonts access independently. Without permission, the site uses fallback fonts and language and theme changes apply only to the current page. The policy page has an English HTML source and 17 translated catalogs in `assets/policies/`; the language picker uses the shared site preference. Numbered pairs such as `[1]…[/1]` preserve links and formatting from the English template. Keep the English catalog and HTML in sync, and review all 18 language catalogs before publication. The homepage Settings link to the Website cookie policy keeps a wrap-safe 44px tap target. <!-- Updated by: OpenAI-Codex -->

## Deployment

The [Website Pages workflow](.github/workflows/website-pages.yml) runs checks on pull requests and pushes to `Website`. On a push, it packages and deploys the repository root to GitHub Pages when the root `index.html` exists and the tree contains no symbolic links. A pull request runs validation without deploying.

The film-production source SHA and any Pages deployment SHA are tracked separately.

## Search metadata and offline checks

The 29 tracked public HTML pages include unique English titles and descriptions, absolute HTTPS canonicals, 18 `hreflang` alternates, Open Graph and Twitter previews, and static `WebSite`/`WebPage` JSON-LD. The shared locale flow updates the visible language's title, description, social tags, and canonical only when the URL carries that locale; returning to English restores the authored English metadata. `sitemap.xml` lists the 29 public pages with their update date, `robots.txt` points to it without blocking site assets, and `404.html` is marked `noindex`. Ownership-verification files are excluded from the sitemap. Run `node tests/ui-navigation-regressions.mjs`, `node tests/website-seo-regressions.mjs`, `node tests/website-issues-regressions.mjs`, and `node tests/app-policy-regressions.mjs` for offline page, SEO, task-specific and app-policy regressions; these checks do not start a server or browser.

The planned `[browser-check]` job is intended to run after an eligible public Website push has been deployed. It will use GitHub-hosted Playwright to check the public site in Chromium, Firefox, and WebKit at desktop and narrow-screen sizes. The Chromium checks also visit each tour scene at desktop and narrow sizes and verify its preview before advancing. No browser pass is claimed until that job succeeds against a deployed revision.

Original v4 branding assets are kept in `assets/brand/`: the PNG/ICO app icon, homepage banner, and shared Open Graph/Twitter preview. The site uses a 96 × 96 transparent PNG for in-page icons and favicons and a 1600 × 533 JPEG for the homepage banner; the original PNG artwork remains unchanged, and the full-size PNG remains available for the Apple touch icon. The repository-root Pages artifact includes this directory.

## Licenses

- Website code, including HTML, CSS, and JavaScript: [PolyForm Noncommercial License 1.0.0](LICENSE).
- Original website text and illustrations: [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](LICENSE-CONTENT.txt).

Both licenses restrict commercial use. Third-party names, marks, and other assets remain subject to their owners' terms.

Copyright © 2026 Kingsley.

<!-- Modified by: OpenAI-Codex -->

To verify player initialization and preview navigation without a browser, run `node tests/tour-player-dom-regressions.mjs`. The fixture exercises the production dialog with simulated layout and page loading. <!-- OpenAI-Codex -->

Website preferences can remember the language, theme and home panel. Google Fonts requires a separate choice, and tour position has its own opt-in. If the English catalog is unavailable, the static English text remains usable and other available languages can still be selected. Invalid learning drafts stay unsaved. Choose **Keep editing** after a failed save to return to the first error. <!-- OpenAI-Codex -->
