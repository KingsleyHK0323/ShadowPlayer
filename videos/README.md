# ShadowPlayer film production

The four-film player is integrated into the Website source at [#films](https://kingsleyhk0323.github.io/ShadowPlayer/#films). Its 23 player strings are translated across all 18 Website locales, and the in-player caption dropdown offers WebVTT captions in all 18 languages. English narration is included in films 01, 02, and 04; film 03 has music and captions but no narration. The Website locale sets the initial caption language; a manual in-player selection takes priority. Download subtitles exports the selected-language VTT. Non-English caption files follow `assets/film-captions/<id>/<locale>.vtt`; English captions continue to use the original entries in `videos/manifest.json`. Share links carry the selected film ID, a playback time in seconds and the current language. The player offers direct MP4 and selected-language VTT downloads if loading fails.

## Film lineup

| ID | Visual treatment | Audio, captions, and navigation |
| --- | --- | --- |
| 01-tour | Original frame-driven project animation. | English narration and selectable WebVTT captions in all 18 Website languages. Chapters include thumbnails. |
| 02-website | Real Playwright captures of Website pages, with separately animated camera framing and transitions. | English narration and selectable WebVTT captions in all 18 Website languages. Chapters include thumbnails. |
| 03-trailer | Independent kinetic typography and an original instrumental score. No voice-over. | Selectable WebVTT captions in all 18 Website languages. No chapter list. |
| 04-tutorial | Illustrated guide to the already released [v1.0.0 Public Beta](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0). Game compatibility needs separate testing. | English narration and selectable WebVTT captions in all 18 Website languages. Chapters include thumbnails. |
| 05-hero | Separate silent, text-free homepage loop. | MP4 and WebM, a poster, and a reduced-motion fallback. No audio or captions. |

The 04-tutorial film illustrates the released v1.0.0 app. Before installing, confirm the [KingsleyHK0323/ShadowPlayer repository](https://github.com/KingsleyHK0323/ShadowPlayer) and the fixed [v1.0.0 release tag](https://github.com/KingsleyHK0323/ShadowPlayer/releases/tag/v1.0.0), then compare the installer SHA-256 with the digest shown for its release asset. The editable GitHub release title may differ from the installed Start menu name.

The player contains films 01 through 04; 05 Hero remains a separate silent homepage loop. The former interactive tour is replaced: one homepage entry and 28 interior-page links lead to the four-film library. Supported legacy tour links open the replacement player at 0 seconds, paused. The player does not read or write `shadowplayer-tour-position`, and no new storage is added.

## Audio delivery

Films 01–04 use two-pass normalization at -15 LUFS, followed by a single -12 dB gain on the mix used for MP4 encoding. The attenuation is applied once after normalization. Final MP4 acceptance is -28 to -26 LUFS. Film 05 Hero remains silent and has no captions. <!-- OpenAI-Codex_Website03Docs -->

## Production verification

The [GitHub Actions production run](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/50921251441) used source revision `0fa6bbebcd2e335357ff1396c605b10a3aa1f7dd`. All seven of seven jobs passed, including 67 of 67 prepare tests. The run generated 13 QA sheets and checked 27,104 frames across 74 scenes, 77 caption cues and 16 chapters. QA recovered the expected film ID in all 90 samples (15 per file), verified visible Design 4 marks in 60 samples from films 01–04, and found no visible K mark in 30 Hero samples.

Playwright captured the actual Website stills used by 02-website. Camera moves and transitions were added separately. This capture is production evidence for the film source and is not a browser acceptance result for the deployed film player.

## Pages publication handoff

The film-production workflow uploads a review artifact and does not publish it. A separate Website commit integrates the reviewed media and generated manifest. The Website Pages workflow verifies the manifest production SHA as an ancestor of the Website deployment SHA and checks the published artifact hashes. Keep the production source SHA and deployment SHA separate.

The Website Pages workflow has a hosted preview check for the packaged player. A separate post-deployment Playwright check is gated by the browser-check commit marker. Passing film-production checks do not verify the Website deployment or its browser behavior.

Use GitHub-hosted runners for film rendering and production acceptance QA. The `read-id` command below is an optional single-file identifier inspection and does not replace production QA, Website publication checks or browser acceptance.

## Film identifiers and inspection

| Output | Fixed ID | Visible mark |
| --- | --- | --- |
| 01-tour | `SP44-01` | Design 4 |
| 02-website | `SP44-02` | Design 4 |
| 03-trailer | `SP44-03` | Design 4 |
| 04-tutorial | `SP44-04` | Design 4 |
| 05-hero MP4 and WebM | `SP44-05` | None |

The fixed IDs identify public film outputs and do not encode personal or viewer-specific information. Both Hero formats carry the identifier only in the embedded checker grid. The marker is not DRM, and a crop or transcode can make it unrecognizable.

From the Website repository root, the optional reader accepts one video file path:

```text
python videos/tools/verify.py read-id <video-file>
```

It requires `ffprobe` and `ffmpeg` to be available. The command accepts a single video stream in a 1920 × 1080, 60 fps H.264 MP4 or VP9 WebM file up to 100 MB and 10 minutes. It samples 15 frames and reports `detectedId` only when the score, margin and sample agreement pass. Weak or ambiguous evidence returns `unknown`. The reader checks the embedded ID only. Production QA checks the visible Design 4 mark separately.

## Licenses

Video production source code is covered by the [PolyForm Noncommercial License](../LICENSE). Original Website copy and artwork are covered by the [CC BY-NC-SA 4.0 content license](../LICENSE-CONTENT.txt).

<!-- Authored by: OpenAI-Codex_film44_docs --> <!-- Updated by: OpenAI-Codex_Website03Docs -->
<!-- Modified by: OpenAI-Codex_website01 -->
