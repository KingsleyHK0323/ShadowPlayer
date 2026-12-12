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
      <p>Open the English-language VS-Designer interface reproduction and follow 17 directly addressable feature walkthroughs. Each walkthrough has a keyboard-operable, reduced-motion-aware browser simulation with readable narrow-screen captions; action choices wrap without clipping. None connects to a game, model provider, screen, input source, or file operation.</p>
    </td>
  </tr>
</table>

## Website pages

| Page | Contents |
|---|---|
| [Project home](index.html) | Project goals, status, and browser demonstrations |
| [Project guide](guide.html) | Current status, AI provider preview, and compatibility notes |
| [User guide](usage-guide.html) | Python worker and .NET host prototype commands, plus the action and image demonstrations |
| [Architecture](architecture.html) | Prototype boundaries and the host-worker health-check flow |
| [API reference](api-docs.html) | Python worker, adapter, mock CLI, and .NET host details |
| [Interactive app UI preview](app-ui/index.html) | Responsive 18-language desktop-shell design preview with 17 unique feature walkthrough routes in `features/` |

## Languages

English is the default source, and the site includes translated catalogs for all 17 additional locales: `zh-Hant`, `zh-Hans`, `ja`, `ko`, `fr`, `de`, `es`, `pt-BR`, `it`, `ru`, `pl`, `tr`, `ar`, `hi`, `id`, `th`, and `vi`. The app UI preview and its 17 feature walkthroughs use the same language picker; internal links retain the selected locale with `?lang=`. A locale without an available translated catalog falls back to English and announces that fallback. Arabic uses right-to-left layout while keeping game-scene coordinates left-to-right.

Locale files live in [`assets/locales/`](assets/locales/). `en.json` is the source dictionary: preserve its `messages` keys, translate only the matching values, and keep `{name}` placeholders intact. Set translated locale files to `"status": "translated"`; the site retains the current page, section, and app UI walkthrough when the visitor switches languages.

## Project status

The `Source_Code` branch contains early Python worker and C#/.NET console-host prototypes. Its mock demonstration command produces synthetic JSONL records with placeholder frame metadata and simulated input events. That command does not capture a real screen, intercept device input, or train a model. The pushed, optional AI-review prototype lists DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), Ollama Cloud, local Ollama, and custom OpenAI-compatible endpoints. Text is the default request mode, image-based vision requires opt-in, and each request requires confirmation. No live provider endpoint, model behavior, OCR, or game compatibility has been verified; these preview options do not promise release support. See the [Source_Code README](https://github.com/KingsleyHK0323/ShadowPlayer/blob/Source_Code/README.md) for details and boundaries.

There is no complete end-user application or installer to download. The AI-review prototype does not establish a verified local or cloud model integration, and it does not control a game. Windows 10 and Windows 11 are initial targets, but compatibility with either version or any game has not been verified. Future Windows releases will be evaluated individually before compatibility is claimed. Linux is a future plan, not a current target. The project aims to avoid a game whitelist; this remains a goal, not a verified capability. Website demonstrations are separate from these application prototypes.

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

The [legal and privacy page](legal.html) covers terms, privacy, browser storage, disclaimers, licensing, community rules, affiliate disclosures and accessibility. Use **Privacy settings** in the footer to change optional preferences and Google Fonts access independently. Without permission, the site uses fallback fonts and language and theme changes apply only to the current page. The policy page uses an English HTML fallback and 17 translations in `assets/policies/`. Its language picker uses the shared site preference. Numbered pairs such as `[1]…[/1]` preserve links and formatting from the English template. Keep the English catalog and HTML in sync. Review the policies and translations before publication.

## Deployment

The [Website Pages workflow](.github/workflows/website-pages.yml) runs checks on pull requests and pushes to `Website`. On a push, it packages and deploys the repository root to GitHub Pages when the root `index.html` exists and the tree contains no symbolic links. A pull request runs validation without deploying.

Original v4 branding assets are kept in `assets/brand/`: the PNG/ICO app icon, homepage banner, and shared Open Graph/Twitter preview. The repository-root Pages artifact includes this directory.

## Licenses

- Website code, including HTML, CSS, and JavaScript: [PolyForm Noncommercial License 1.0.0](LICENSE).
- Original website text and illustrations: [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](LICENSE-CONTENT.txt).

Both licenses restrict commercial use. Third-party names, marks, and other assets remain subject to their owners' terms.

Copyright © 2026 Kingsley.

<!-- Modified by: OpenAI-Codex -->
