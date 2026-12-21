# ShadowPlayer film production

The four-film player is integrated in the Website source at [#films](https://kingsleyhk0323.github.io/ShadowPlayer/#films). Its titles, controls, and navigation are translated in all 18 Website locales. Narration and WebVTT captions are English. Selected-film URLs preserve the film ID, playback time in seconds, and locale.

## Film lineup

| ID | Visual treatment | Audio, captions, and navigation |
| --- | --- | --- |
| 01-tour | Original frame-driven project animation. | English narration and WebVTT captions. Chapters include thumbnails. |
| 02-website | Real Playwright captures of Website pages, with separately animated camera framing and transitions. | English narration and WebVTT captions. Chapters include thumbnails. |
| 03-trailer | Independent kinetic typography and an original instrumental score. No voice-over. | English WebVTT captions. No chapter list. |
| 04-tutorial | Illustrated guide to the released v1.0.0 Public Beta, not a capture of the Windows interface. Game compatibility needs separate testing. | English narration and WebVTT captions. Chapters include thumbnails. |
| 05-hero | Separate silent, text-free homepage loop. | MP4 and WebM, a poster, and a reduced-motion fallback. No narration or captions. |

The four-title player contains films 01 through 04. The existing 18-language interactive Website tour remains separate.

## Production verification

The [GitHub Actions production run](https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/50815408039) built from source commit 216723681cdbf3b8ff7a19887322e1311a698b32. All seven production jobs passed, including 56 tests and all five film checks. The run generated the final manifest and QA report. These results apply to that production source revision.

Playwright captured the actual Website stills used by 02-website. Camera moves and transitions were added separately. This capture is production evidence for the film source and is not a browser acceptance result for the deployed film player.

## Pages publication handoff

The film-production workflow uploads a review artifact and does not publish it. A separate Website commit integrates the reviewed media and generated manifest. The Website Pages workflow verifies the manifest production SHA as an ancestor of the Website deployment SHA and checks the published artifact hashes. Keep the production source SHA and deployment SHA separate.

The Website Pages workflow has a hosted preview check for the packaged player. A separate post-deployment Playwright check is gated by the browser-check commit marker. The film-production run does not establish a Pages deployment SHA or a post-deployment browser result.

Keep film production and QA on GitHub-hosted runners. Do not render, synthesize narration, or run film checks locally.

## Licenses

Video production source code is covered by the [PolyForm Noncommercial License](../LICENSE). Original Website copy and artwork are covered by the [CC BY-NC-SA 4.0 content license](../LICENSE-CONTENT.txt).

<!-- Authored by: OpenAI-Codex_film44_docs -->
