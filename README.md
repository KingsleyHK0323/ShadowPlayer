<div align="center">

<h1>ShadowPlayer Website</h1>

<a href="https://kingsleyhk0323.github.io/ShadowPlayer/"><img src="assets/brand/shadowplayer-banner-1600.jpg" width="750" alt="ShadowPlayer project banner" /></a>

<p><b>Teach a nine-move route, test the next move, and see how ShadowPlayer learns from a correction.</b></p>

<p>
  <a href="#try-the-route-demo">Try the demo</a> •
  <a href="#film-library">Watch the films</a> •
  <a href="#downloads-and-status">Check downloads</a> •
  <a href="#local-preview">Preview locally</a> •
  <a href="#licenses">Licenses</a>
</p>

</div>

## Try the route demo

[Open the route board](https://kingsleyhk0323.github.io/ShadowPlayer/#route-demo) with JavaScript enabled. You need no account or installer.

1. Select **Try a nine-move example** on a fresh board.
2. Select **Learn from this route**. The **Demo samples** count shows nine moves.
3. Use **Choose a test start** and pick an open tile. Follow the suggestion to see a match, or move to another open neighbor to record a correction.

The browser replays your recorded route and uses a separate learner to suggest the next move. Reloading clears this exercise from memory.

## Film library

<table>
<tr>
<td width="50%">
<a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=01-tour#films"><img src="videos/01-tour/poster.webp" width="400" height="225" alt="ShadowPlayer project tour poster" /></a>
<h3><a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=01-tour#films">Project tour</a></h3>
<p><em>From example to model</em> shows how a demonstration turns into a prediction you can review.</p>
</td>
<td width="50%">
<a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=02-website#films"><img src="videos/02-website/poster.webp" width="400" height="225" alt="ShadowPlayer website walkthrough poster" /></a>
<h3><a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=02-website#films">Website walkthrough</a></h3>
<p><em>Preview the workspaces</em> introduces six example screens, and <em>Read before you try</em> points to the project guide.</p>
</td>
</tr>
<tr>
<td width="50%">
<a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=03-trailer#films"><img src="videos/03-trailer/poster.webp" width="400" height="225" alt="ShadowPlayer Windows beta trailer poster" /></a>
<h3><a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=03-trailer#films">Windows prototype trailer</a></h3>
<p>The Signal Catch sequence illustrates how the app compares attempts and stops when the next move is unknown.</p>
</td>
<td width="50%">
<a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=04-tutorial#films"><img src="videos/04-tutorial/poster.webp" width="400" height="225" alt="Tutorial poster for the earlier ShadowPlayer v1.0.0 beta" /></a>
<h3><a href="https://kingsleyhk0323.github.io/ShadowPlayer/?film=04-tutorial#films">App tutorial for the earlier v1.0.0 beta</a></h3>
<p><em>Export and reload locally</em> shows how the earlier app saves and reopens a learning file.</p>
</td>
</tr>
</table>

Choose WebVTT captions in 18 languages in the [film library](https://kingsleyhk0323.github.io/ShadowPlayer/#films). Narrated films use English audio. The trailer uses music.

## Explore the website

- [App preview](https://kingsleyhk0323.github.io/ShadowPlayer/app-ui/index.html) shows six example screens, including Teach, Imitate, and Learning Data. They use sample data and simulated actions.
- [Project guide](https://kingsleyhk0323.github.io/ShadowPlayer/guide.html#current-status) describes which features are illustrated, which work as prototypes, and what hosted tests cover.
- [User guide](https://kingsleyhk0323.github.io/ShadowPlayer/usage-guide.html) explains the examples and current limits.
- [Look up Windows installation records](https://kingsleyhk0323.github.io/ShadowPlayer/installed-files.html) to see the paths observed for published Setup and MSI packages. The page uses published records and does not scan your device.

The website is available in 18 languages. The homepage screen-capture explanation and the guide image-consent explanation follow the interface language. <!-- OpenAI-Codex_Website01_Dev52 --> Use its language picker to change the interface and the film player’s subtitle picker to select captions separately.

## Downloads and status

| Version | Availability |
| --- | --- |
| Snapshot v1.0.1 | [Windows x64 release record](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.0.1) retained as history. |
| Snapshot Version 1.1.1 | [Published snapshot](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.1.1) for Windows x64 and Linux x86-64. <!-- OpenAI-Codex_Sync111_Web01 --> |
| Snapshot Version 1.1.0 | [Published snapshot](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/Snapshot-v1.1.0) for Windows x64 and Linux x86-64. <!-- OpenAI-Codex_Website02 --> |
| Version 1.0.1 Public Beta | Reserved. No download is available. |

Use [Releases and downloads](https://kingsleyhk0323.github.io/ShadowPlayer/#releases) to check the tag. Installer links appear only for a complete, verified set. For Snapshot 1.1.1, the site also checks the Linux package names, URLs, sizes and SHA-256 values before showing the Linux group. When available, compare the SHA-256 for the exact installer you choose. A matching hash identifies the file. The installers are unsigned. The older v1.0.0 beta and 0.0.1 UI preview remain historical versions.

Snapshot 1.1.0 for Windows supports new installations only. Snapshot 1.1.1 can detect an existing Windows installation for upgrade. Back up your learning files before upgrading. Linux offers a .deb package, a tar archive and a SHA-256 checksum list. Linux testing covered Ubuntu 24.04 x86-64, with Wayland capture limited to eligible XWayland windows. Local and cloud AI connections are coming soon. Real gameplay, physical input devices and broad model compatibility still need verification. <!-- OpenAI-Codex_Sync111_Web01 -->

### Player and installation records

Valid film share URLs retain an explicit English language. Retry restores playback without taking focus from a visitor who has moved elsewhere; closing the player returns focus to its film card.

Installation records remain scoped to the selected verified Windows installer or Linux package. The compact download entry leads to Releases and downloads.

For Windows CI, review the overall workflow conclusion and the tested source SHA together. Python test counts describe a separate test step and do not establish the workflow conclusion. Hosted checks do not establish real-device or game compatibility.

## Privacy and access

The board and local image preview run in your browser without uploading your route or chosen image. Optional storage can remember your language, theme, and Home panel. External fonts are a separate choice. GitHub Pages hosts the website. See the [privacy policy](https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#privacy) and [accessibility statement](https://kingsleyhk0323.github.io/ShadowPlayer/legal.html#accessibility).

## Local preview

For website maintainers, Git and Python 3 are enough to serve the static pages from the <code>Website</code> branch.

```powershell
git clone --branch Website --single-branch https://github.com/KingsleyHK0323/ShadowPlayer.git
Set-Location ShadowPlayer
python -m http.server 8000 --bind 127.0.0.1
```

Open `http://127.0.0.1:8000/` in your browser. Press **Ctrl+C** in the terminal to stop the server. Use the public website to review release data generated for Pages.

## Unreleased / local review candidate

The [App Preview](app-ui/preview/#release) offers two isolated interactive examples. Use [Release Preview](app-ui/preview/#release) for selected Snapshot 1.1.1 interface states and [Design Preview](app-ui/preview/#design) for the proposed V3.3 workspace. The design is a review candidate. It does not represent a released application or verified functionality.

The website shell supports 18 interface languages, including Arabic right-to-left layout. Its language picker and the `lang` query affect the shell. Both examples currently use Hong Kong Traditional Chinese. The desktop design specifies seven regional locales separately, including US and UK English, Hong Kong and Taiwan Traditional Chinese, Mainland China Simplified Chinese, Japanese and Korean.

Each example runs in a sandbox without same-origin privileges. It uses fictional in-memory data and does not access real files, devices, games, training or external services. The only child-to-shell message is a fixed readiness notice. Switching examples or resetting recreates the frame and clears its session. Design supplements cover lessons, options and safety; their simulated permissions and control states are subject to the shared stop and source checks.

In Design Preview, adding a source from a game's source manager keeps that game selected while you switch source types or examples. You can still choose another game. Two platforms can use the same window ID for one game. If you add the same source twice, the preview reports that it already exists and keeps one entry. When a target change revokes access, the source shows as pending until you confirm it again. You must grant capture permission separately. <!-- OpenAI-Codex_main_preview_qa -->

For local review, serve the Website root using the instructions above and open `app-ui/preview/`. With Node.js available, `node tests/preview-contract-regressions.mjs` checks source contracts without npm. It evaluates translation data and the data-center handlers with an in-memory fixture, and inspects the HTML and scripts. The fixture checks stale permission callbacks, stopped conflict decisions and fresh authorization after unlocking. It also delivers delayed dialog close events to check that keyboard focus stays on Back when leaving the compatibility table. The checks cannot establish browser interaction or accessibility compliance. <!-- OpenAI-Codex_main_preview_qa -->

For browser acceptance, compare the embedded Design Preview with the standalone design page. Add an unlisted game and source, confirm read-only observation and capture scope, then create a category and folder, save a cover and assignment, and show the simulated hardware result. Create and restore a checkpoint and start a queued task. Repeat with the keyboard, including Enter and missing required fields. Cancel each confirmation and verify no state changes. Changing the source or scope must invalidate pending studio work; emergency stop and unlock must not restore permission automatically.

Retest light and dark themes at narrow and desktop widths, including 320, 390, 624, 956, 1280 and 1440 pixels. Earlier browser observations cover only the recorded scenarios and do not establish full acceptance. Check synchronization permission, conflict resolution and emergency stop separately. After stopping, pending actions must not add files or resolve conflicts, and unlocking must not restore permission. Check hero-button text contrast, sidebar overflow, the selected settings category and focus after changing a frequency. Keep the iframe sandbox at `allow-scripts` and CSP `form-action 'none'`. Hosted framing, screen readers, touch hardware, real-device behavior and publication require separate verification.

The reviewed Pages builder uses a fixed public page inventory. To serve the previews under the site base at `app-ui/preview/`, the Pages output and verification rules must separately include the three preview pages and their local assets. Review the workflow path filters for changes to preview scripts and styles. Keep the 30 canonical pages in the sitemap and retain `noindex` on all three previews. Deployment remains pending.

In the design preview, the selected emergency-stop shortcut remains available while the interface is locked. Revoking permission or switching games invalidates the previous grant. Cancelled or stopped work must not apply an earlier result. Model download, evaluation and inference examples stop during an emergency. Unlocking does not resume them automatically. The same-repository PR check is designed to exercise both preview versions at two viewport sizes with keyboard input in hosted Chrome. It also defines simulated source selection and reconfirmation checks at widths of 320, 768 and 1440 pixels. These are simulated examples and require separate browser and accessibility review. <!-- OpenAI-Codex_main_notes --> <!-- OpenAI-Codex_main_catalog --> <!-- OpenAI-Codex_main_preview_qa -->

<!-- OpenAI-Codex_Website03 -->

## Deployment

The [Website Pages workflow](.github/workflows/website-pages.yml) validates pull requests. For eligible deployments it checks the Website revision, builds and verifies the approved Pages files and release data, and publishes that output to GitHub Pages. Application source lives on the [Source_Code branch](https://github.com/KingsleyHK0323/ShadowPlayer/tree/Source_Code).

<details>
<summary>Media sources and technical references</summary>

- [Film manifest](videos/manifest.json) and [production notes](videos/README.md) record the published media, their source revisions, and how the films were made.
- [Website change log](Change%20Log.md) records changes on this branch.
- The [archived technical README](https://github.com/KingsleyHK0323/ShadowPlayer/blob/7b6e45eeed5f9e3d97544c9798757e74df36b1af/README.md#release-data-and-publication) retains the previous release-data, installation, and test reference. Use the current guides above for availability and supported workflows.

</details>

## Licenses

- Website code is licensed under the [PolyForm Noncommercial License 1.0.0](LICENSE).
- Original website text and illustrations are licensed under [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](LICENSE-CONTENT.txt), unless marked otherwise.

Copyright © 2026 Kingsley. Third-party materials are subject to their own terms.

## Contribute and contact

Open website pull requests against the [Website branch](https://github.com/KingsleyHK0323/ShadowPlayer/tree/Website). Report a website problem through [GitHub Issues](https://github.com/KingsleyHK0323/ShadowPlayer/issues), discuss it on [Discord](https://discord.gg/aaUQVJeCgC), or email [Kingsley](mailto:kingsleygithub@outlook.com).

<!-- Modified by: OpenAI-Codex_ReadmeArchitect01_W02, OpenAI-Codex_ReadmeArchitect02_W02, OpenAI-Codex_Website03, OpenAI-Codex_Website01 -->

<!-- OpenAI-Codex_Website02 -->
