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

The former interactive tour has been replaced by the film library. The homepage has one **Watch films** entry, and the 29 interior pages guide visitors to the same four-film library. Supported legacy tour links open the replacement player at 0 seconds in the paused state. The new player does not read or write `shadowplayer-tour-position`, and it adds no stored data. <!-- OpenAI-Codex_Website03Docs -->

## Website pages

| Page | Contents |
|---|---|
| [Project home](index.html) | Project goals, status, and browser demonstrations |
| [Project guide](guide.html) | Current status, AI provider preview, and compatibility notes |
| [Feature evidence](guide.html#feature-evidence) | Illustrations, working prototypes, hosted checks, and unverified device behavior | <!-- OpenAI-Codex_UXJourney03 -->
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

The four-film player is integrated in the Website source at [#films](https://kingsleyhk0323.github.io/ShadowPlayer/#films). Its 25 player strings are translated across all 18 Website locales, and the in-player caption dropdown offers WebVTT captions in all 18 languages. English narration is included in films 01, 02, and 04; film 03 has music and captions but no narration. The Website locale sets the initial caption language; a manual in-player selection takes priority. **Download subtitles** exports the selected-language VTT. Non-English caption files follow `assets/film-captions/<id>/<locale>.vtt`; English captions continue to use the original entries in `videos/manifest.json`. Selected-film links carry the film ID, playback time in seconds and current locale. The player revalidates the film manifest and chapter metadata on each request; locale updates leave unchanged poster URLs untouched, so loaded images and lazy requests are not restarted. Versioned player strings retain their normal cache behavior. Chapter buttons wrap inside the available player column instead of scrolling horizontally. Direct film selections and trusted chapter clicks bring clipped video controls beneath the fixed navigation; share-link restores and language changes do not trigger this scroll. Selecting the active film again preserves its time and playback state. A trusted card activation resumes a paused film from its current time without reloading a playing film; an ended film replays from the start. Language and history changes do not start playback. Retry restores the selected film at its current or pending seek position, returns focus to the player, and attempts playback. A caption-language change leaves the playback position intact. If playback or captions fail, the player offers direct MP4 and VTT downloads. Narrow-screen film-entry links wrap and retain a 44px minimum touch target. <!-- OpenAI-Codex_website01 -->

Use the localized **Mute** button in the player, or focus the video and press **M** to mute or unmute it. The button label and shortcut instructions are available in all 18 site languages. <!-- OpenAI-Codex_UXFix06_W02b -->

The project tour uses original frame-driven animation. The Website walkthrough uses real Playwright captures of Website pages with separate camera and transition animation. The Windows Beta trailer pairs kinetic typography with an original score and has no voice-over. The app tutorial is an illustrated guide to the already released [v1.0.0 Public Beta](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0). Before installing, confirm the release is under [KingsleyHK0323/ShadowPlayer](https://github.com/KingsleyHK0323/ShadowPlayer) with the fixed `v1.0.0` tag, then compare the installer SHA-256 with the digest shown for its release asset. The editable GitHub release title may differ from the installed Start menu name. Game compatibility needs separate testing. Films 01, 02, and 04 include English narration and chapters with thumbnails. All four player films offer WebVTT captions in 18 Website languages. The separate silent, text-free hero loop supports MP4 and WebM with a poster and reduced-motion fallback. The former interactive tour is replaced by the film library described above.

The GitHub-hosted production run for source revision `0fa6bbebcd2e335357ff1396c605b10a3aa1f7dd` [passed all seven jobs](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/50921251441), including 67 of 67 prepare tests. The run generated 13 QA sheets and checked 27,104 frames across 74 scenes, 77 caption cues and 16 chapters. QA recovered the expected film ID in all 90 samples (15 per file), verified visible Design 4 marks in 60 samples from films 01–04, and found no visible K mark in 30 Hero samples. See [film production and publication notes](videos/README.md) for details and the separate Pages handoff. <!-- OpenAI-Codex_website01 -->

<!-- OpenAI-Codex_film44_docs -->

The compact navigation and app menu preserve long labels, including German, at narrow widths. The language picker remains available when the menu is collapsed. Hosted checks cover keyboard access, caption synchronization, failed-media retry, and Orca reader behavior. The current revision still needs to pass its hosted gates. <!-- OpenAI-Codex_UXFix04 -->

### Hosted screen reader verification

The GitHub Actions reader check exercises the website and film player in Chrome on hosted Ubuntu. It follows keyboard navigation in English, Traditional Chinese, and Arabic. Chrome's accessibility tree verifies the chosen site language and subtitle language under their respective controls. The check also verifies visible focus, Arabic right-to-left direction, a loaded and showing subtitle track, and focus return after the player closes.

The Orca check looks for eight English speech output markers covering the skip link, language control and option, film entry and title, playback speed, subtitle language, and close control. A separate capture from an isolated audio monitor checks for measurable audio activity while browser audio is muted. These checks establish marker presence and audio activity for the sampled flow. Pronunciation, intelligibility, and per-phrase audio quality require human listening.

Each reader stage has a deadline. The browser check has a six-minute hard limit, and the hosted runner caps the enclosing session separately. Timeout failures identify the stage and locale when available. GitHub-hosted validation of this revision is pending.

<!-- OpenAI-Codex_UXFix07_W02 -->

On ordinary English pages, the site omits the lang query parameter. Opening a film creates a share URL with exactly one lang parameter set to the active site language, including lang=en for English. To verify that caption selection stays independent, capture the full film URL before switching subtitles and require it to stay identical. Also verify the site language selector, document language, and text direction while checking the selected subtitle track.

At the narrow Firefox viewport, retain the existing native media or download fallback requirements and the media diagnostic markers, including the MP4 close and abort evidence. Diagnostic output helps locate a failure without changing the acceptance criteria. Hosted validation of this revision is pending.

<!-- OpenAI-Codex_UXFix08_W02 -->

## Languages

English is the default source, and the site includes translated catalogs for all 17 additional locales: `zh-Hant`, `zh-Hans`, `ja`, `ko`, `fr`, `de`, `es`, `pt-BR`, `it`, `ru`, `pl`, `tr`, `ar`, `hi`, `id`, `th`, and `vi`. All six app-preview screens and the 17 feature walkthroughs use the same language picker. Internal links receive the selected `?lang=` value as soon as a language is selected and immediately before navigation, so cross-page language retention does not depend on optional preference storage. Persistent locale storage remains opt-in. A locale without an available translated catalog falls back to English and announces that fallback. Arabic uses right-to-left layout while keeping game-scene coordinates left-to-right.

Locale files live in [`assets/locales/`](assets/locales/). `en.json` is the 1,416-message source dictionary: preserve its `messages` keys, translate only matching values, and keep each placeholder token intact. Set translated locale files to `"status": "translated"`; the site retains the current page, section, app-preview screen, walkthrough, and scroll position when the visitor switches languages. The picker displays the selected language, and a visually hidden polite live region announces successful changes without covering page content. If a translation cannot load, a visible fallback notice and the live region announce that English is shown; the notice clears after six seconds. URL-selected deep links remain honored during initial load. <!-- Updated by: OpenAI-Codex -->

Help mode on each app-preview screen links documented controls to a specific feature-guide section and returns to the originating screen and anchor. Disabled controls with guide mappings become keyboard-operable guide links while Help mode is active. The Learning data preview also demonstrates visible-match filtering, same-root batch actions that reject parent/child selections, integrity checks, draft comparisons, Undo/Redo, per-item recycle restoration, and unsaved-draft prompts. Folder actions list the contained example items they affect. These operations use fixed sample data in page memory only; they do not read or write visitor files, upload content, create a ZIP or log, contact an AI provider, or connect to a game.

## Project status

The `Source_Code` branch contains early Python worker and C#/.NET console-host prototypes. Its mock demonstration command produces synthetic JSONL records with placeholder frame metadata and simulated input events. That command does not capture a real screen, intercept device input, or train a model. The pushed, optional AI-review prototype lists DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), Ollama Cloud, local Ollama, and custom OpenAI-compatible endpoints. Text is the default request mode, image-based vision requires opt-in, and each request requires confirmation. No live provider endpoint, model behavior, OCR, or game compatibility has been verified; these preview options do not promise release support. See the [Source_Code README](https://github.com/KingsleyHK0323/ShadowPlayer/blob/Source_Code/README.md) for details and boundaries.

Version `v0.0.1` is UI-only: it provides interface screens, with no product functionality, and is not a complete end-user application or installer. The Website branch also includes a browser-only six-screen interface preview; its synthetic interactions do not operate the Windows application. The AI-review prototype does not establish a verified local or cloud model integration, and it does not control a game. Windows 10 and Windows 11 are initial targets, but compatibility with either version or any game has not been verified. Future Windows releases will be evaluated individually before compatibility is claimed. Linux is a future plan, not a current target. The project aims to avoid a game whitelist; this remains a goal, not a verified capability. Website demonstrations are separate from these application prototypes. <!-- Updated by: OpenAI-Codex -->

## Release data and publication

ShadowPlayer uses one GitHub repository with separate `Source_Code` and `Website` branches. The current Website source is static and links directly to GitHub Releases. The browser does not call the GitHub API. The proposed release panel reads same-origin generated files, but its release-sync tools and workflow are not integrated in the reviewed `Source_Code` baseline, so that panel is not active on the current Website.

The proposed hosted flow would check both branch revisions, copy only approved public Website files and generated data into an isolated Pages output, verify that output, and publish only that output. It would not upload either full checkout, test fixtures, or private data. The existing Website Pages workflow publishes the `Website` branch. The coordinated Source_Code path remains proposed until its sync tools and workflow integration are present and validated.

Planned public data includes current release and version records, retained release and change history, the source and Website revision pair with public-document links, the latest completed Windows Python-suite summary, an Atom feed, and a CycloneDX SBOM for `Source_Code`. Missing test data remains unavailable rather than zero. The test summary covers only that Windows Python suite, not overall CI. The SBOM describes the source build, not the installed EXE or MSI. A valid SHA-256 identifies the listed installer bytes only and does not establish a publisher signature, successful installation, Windows or game compatibility, or model behavior. GitHub keeps older releases, while the proposed Website history shows only the five most recent entries.

The release data contract exposes installer links and their SHA-256 only after the release and version records match and both installer assets and the checksum manifest pass verification. The current `releases.mjs` candidate also renders the release-version label as metadata before that installer gate, so that label alone does not confirm a verified download. Planned browser requests stay on the same origin; GitHub release and workflow data are read by the hosted generator. The sync design does not write to Notion, GitHub Projects, or Discussions.

Snapshot `v1.0.1` is an unsigned Windows test snapshot, not a formal release. The released `v1.0.0` Public Beta remains the formal release.

## Windows installation records

Use the [Windows installation records](installed-files.html) page to choose a published release or snapshot and its Setup (`.exe`) or MSI (`.msi`) format. Search file names or paths, filter hidden entries, move through result pages, and copy a displayed path. When verified data is published, the page shows the build tag, inventory-verification run and commit, selected installer SHA-256, and bounded path records with entry type, Hidden/System flags, observation stage, and removal status. The verification commit identifies the inventory run, not the commit used to build the release. Setup and MSI are separate downloads with separate hashes. For each tag, the Setup measurement requires its embedded MSI to match the corresponding published MSI byte-for-byte. The page does not publish hashes for every installed file.

The measurement contract covers clean Windows cases for the released `v1.0.0` Public Beta and the unsigned `Snapshot-v1.0.1`, each installed from Setup and MSI. It is limited to `%LOCALAPPDATA%\Programs\ShadowPlayer` and that version's app-specific Start Menu folder. The procedure launches the installed app only to its first-use notice, closes it without accepting the notice or entering data, and uses an isolated temporary profile. Paths that appear only after the notice are recorded as later observations, not attributed to a particular process. Setup may retain a log in `%LOCALAPPDATA%\KingsleyHK0323\ShadowPlayer\InstallerLogs\` named `Setup-<UTC timestamp>-<GUID>.msi.log`. It temporarily extracts `ShadowPlayer_1.0.0_x64_en-US.msi` or `ShadowPlayer_1.0.1_x64_en-US.msi` into `%TEMP%\ShadowPlayerSetup-<GUID>\` and normally removes the extracted file and empty temporary folder when finished. These variable paths and the retained log are excluded from the inventory. Windows-managed paths vary by device and settings. User-selected save or export destinations are not installer records.

If verified inventory data is absent, the page keeps its selectors disabled and explains that no records are available. Invalid data is not shown. The page reads published same-origin records and never scans the visitor's device. The inventory does not establish publisher signatures, every file Windows may create, preservation of existing user data, update behavior, or game compatibility. <!-- OpenAI-Codex_film44_docs -->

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

The 30 tracked public HTML pages include unique English titles and descriptions, absolute HTTPS canonicals, 18 `hreflang` alternates, Open Graph and Twitter previews, and static `WebSite`/`WebPage` JSON-LD. The shared locale flow updates the visible language's title, description, social tags, and canonical only when the URL carries that locale; returning to English restores the authored English metadata. `sitemap.xml` lists the 29 public pages with their update date, `robots.txt` points to it without blocking site assets, and `404.html` is marked `noindex`. Ownership-verification files are excluded from the sitemap. Run `node tests/ui-navigation-regressions.mjs`, `node tests/website-seo-regressions.mjs`, `node tests/website-issues-regressions.mjs`, and `node tests/app-policy-regressions.mjs` for offline page, SEO, task-specific and app-policy regressions; these checks do not start a server or browser.

The planned `[browser-check]` job is intended to run after an eligible public Website push has been deployed. It will use GitHub-hosted Playwright to check the public site in Chromium, Firefox, and WebKit at desktop and narrow-screen sizes. The Chromium checks also visit each tour scene at desktop and narrow sizes and verify its preview before advancing. No browser pass is claimed until that job succeeds against a deployed revision.

Original v4 branding assets are kept in `assets/brand/`: the PNG/ICO app icon, homepage banner, and shared Open Graph/Twitter preview. The site uses a 96 × 96 transparent PNG for in-page icons and favicons and a 1600 × 533 JPEG for the homepage banner; the original PNG artwork remains unchanged, and the full-size PNG remains available for the Apple touch icon. The repository-root Pages artifact includes this directory.

## Website experience

The film library includes a one-minute overview with links to each film, the route demo, release records, and project status. The release section links to the installation records. Compact navigation protects long labels at narrower desktop widths.

The browser-local route board guides visitors through recording, learning, choosing a start, and comparing or correcting a move. Its legend identifies reference samples, suggestions and choices. Matches count agreement with the prediction shown before the choice. Demo JSON is exported or imported only on request; leaving or reloading may discard page memory. This is an illustrative website model.

The app preview keeps Home, Teach and Imitate examples separate. A prototype notice identifies the preview. Locale catalogs contain 1,416 source keys across 18 languages. Full screen-reader support remains unverified. <!-- OpenAI-Codex_UXWeb -->
## Licenses

- Website code, including HTML, CSS, and JavaScript: [PolyForm Noncommercial License 1.0.0](LICENSE).
- Original website text and illustrations: [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](LICENSE-CONTENT.txt).

Both licenses restrict commercial use. Third-party names, marks, and other assets remain subject to their owners' terms.

Copyright © 2026 Kingsley.

<!-- Modified by: OpenAI-Codex -->

To verify player initialization and preview navigation without a browser, run `node tests/tour-player-dom-regressions.mjs`. The fixture exercises the production dialog with simulated layout and page loading. <!-- OpenAI-Codex -->

Website preferences can remember the language, theme and home panel. Google Fonts requires a separate choice, and tour position has its own opt-in. If the English catalog is unavailable, the static English text remains usable and other available languages can still be selected. Invalid learning drafts stay unsaved. Choose **Keep editing** after a failed save to return to the first error. <!-- OpenAI-Codex -->
<!-- Modified by: OpenAI-Codex_Website01 -->

## Windows test downloads and installation records

The guide links to official unsigned Windows x64 test installers and measured installation records. Snapshot v1.0.1 covers preparing and reopening synthetic learning files. OpenRouter had a limited synthetic numerical check in v1.0.0; this does not establish broad provider, device or game compatibility. Linux remains a current target; use the published download list to determine verified availability.

If an upgrade from v1.0.0 requests the original MSI, the guide links to the official fixed release. Do not delete the Windows Installer cache. The original MSI may help without guaranteeing an upgrade.

<!-- Modified by: OpenAI-Codex_GuideSync47 -->
