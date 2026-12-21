# ShadowPlayer video production notes

This guide records the current film-source plan, output targets, and hosted-only production boundary. It is not a release announcement.

## Film map

| ID | Film | Planned deliverables |
| --- | --- | --- |
| 01-tour | Project tour | shadowplayer_01_project-tour_v1.mp4, poster, English narration and WebVTT captions, chapters and chapter thumbnails. |
| 02-website | Website walkthrough | shadowplayer_02_website-walkthrough_v1.mp4, poster, English narration and WebVTT captions, chapters and chapter thumbnails. |
| 03-trailer | Windows Beta trailer | shadowplayer_03_app-trailer_v1.mp4 and poster, English WebVTT captions, kinetic typography, and a separate original instrumental score; no voice-over. |
| 04-tutorial | v1.0.0 Public Beta tutorial | shadowplayer_04_app-tutorial_v1.mp4, poster, English narration and WebVTT captions, chapters and chapter thumbnails. The illustration follows an acceptance guide and does not establish that the beta was released or passed acceptance. |
| 05-hero | Hero loop | shadowplayer_05_hero-loop_v1.mp4 and .webm, plus a poster and a still-image reduced-motion fallback. Silent and text-free. |

The four planned entries in #films are films 01 through 04. The hero loop is a separate background treatment. All five source compositions target 1920 × 1080 at 60 fps. The existing 18-language interactive product tour remains a separate Website feature. Each film owns its own scene, script, and storyboard; shared/kit.jsx supplies presentation primitives and does not provide scenes to reuse across films.

WebVTT captions are planned in English for films 01 through 04. Chapter markers and thumbnails are planned for 01, 02, and 04. Narration is planned only for 01, 02, and 04. Their beat budgets are minimum holds, not final runtime measurements; final frame counts depend on hosted voice duration and the configured buffers.

## Hosted production and review

The current film-production workflow source is [.github/workflows/film-production.yml](../.github/workflows/film-production.yml). It is configured to run only on a push to the public KingsleyHK0323/ShadowPlayer repository, the Website branch, with [film-build] in the commit message. Its jobs use GitHub-hosted Ubuntu runners, render five separate film jobs, verify each output, aggregate the results, and upload a review artifact. The workflow grants read-only repository contents permission and does not create commits, tags, releases, or a deployment.

A push marked [film-build] is excluded from the normal Website Pages validation and deployment workflow. The film workflow is a hosted production path, not a website publishing path. A person must review the hosted artifact before any separate integration or publication.

Use free GitHub-hosted production and QA only. Do not run rendering, narration synthesis, or film QA locally. No successful hosted run or review artifact is recorded in this handoff. The current source snapshot has no final MP4/WebM deliverables or generated manifest; no production or publication result is claimed.

## Licenses

Video production source code is covered by the [PolyForm Noncommercial License](../LICENSE). Original Website copy and artwork are covered by the [CC BY-NC-SA 4.0 content license](../LICENSE-CONTENT.txt).

<!-- Authored by: OpenAI-Codex_film44_docs -->
