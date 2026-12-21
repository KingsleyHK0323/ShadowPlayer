# Website Tour Script

## Audience

First-time visitors who want to understand the ShadowPlayer website, find the App UI previews and documentation, and locate the GitHub Releases link.

## Story

Follow one cyan signal from the project overview through a local website demonstration, the six App UI preview pages, feature guidance, technical documentation, and the published-download destination. The tour explains where to look while preserving the distinction between browser demonstrations, documented development prototypes, and the static 0.0.1 Windows UI package.

## Visual direction

- Hold the actual website capture as the visual source for every shot. Each capture is generated from its own `captures.json` entry at the frozen 1440 × 810 CSS viewport and DPR 1.5.
- Use a steady editorial frame, shallow frame-driven push-ins, bounded pans toward the real selector, and one restrained cursor path per shot. Let the next capture carry the story forward; do not simulate website controls or invent missing UI.
- Keep the cyan signal, chapter progress marks, and ShadowPlayer brand consistent. Reserve the entire lower caption band for the external WebVTT track; do not burn subtitles into the frame.
- Do not imply that the previews connect to a game, send input, call a live AI provider, or represent a verified Windows application feature.

## Scene and narration plan

The narration and beat values in `storyboard.json` are the only production source of truth. The table below is an editorial reading copy for human review.

| # | Chapter | Capture | Voice and caption |
| --- | --- | --- | --- |
| 01 | Find your way | `home-hero` | Start with a clear overview of what ShadowPlayer is and where it stands. |
| 02 |  | `project-status` | The status section separates working prototypes from unverified capabilities. |
| 03 |  | `route-demo` | Try a small browser-local route to see the learning idea in action. |
| 04 |  | `site-navigation` | The main navigation leads to guides, architecture, and technical references. |
| 05 | Preview the workspaces | `app-home` | The six App UI pages preview workspaces without connecting a game. |
| 06 |  | `app-monitor` | Monitor frames the selected view and its clear stop boundary. |
| 07 |  | `app-teach` | Teach organizes example actions into a sequence you can inspect. |
| 08 |  | `app-imitate` | Imitate compares the player's route with a separate illustrative prediction. |
| 09 | Inspect the optional tools | `app-ai` | The optional AI page shows a review flow built from sample data. |
| 10 |  | `app-learning-data` | Learning Data explains how example files and a KNN model fit together. |
| 11 |  | `feature-observe` | Feature pages connect individual controls to detailed operating guidance. |
| 12 | Read before you try | `project-guide` | The project guide explains current status, direction, and evidence. |
| 13 |  | `usage-guide` | The user guide separates documented prototypes from browser demonstrations. |
| 14 |  | `architecture` | Architecture maps the current host worker health-check boundary. |
| 15 | Find the references | `api-reference` | The API reference lists prototype commands and their documented limits. |
| 16 |  | `legal-app-terms` | Windows app terms live alongside the website's own terms and privacy. |
| 17 |  | `home-releases` | The homepage footer points to GitHub Releases for package availability. |

## Beat and timing note

The storyboard uses 92 BPM and whole-beat scene plans. These are planning values, not measured narration durations. The authorized remote narration stage must measure each approved Piper line, add its fixed pause buffer, and round the resulting duration up to a whole beat before calculating frames at 60 fps. The narration is represented as an external WebVTT caption track in the later render handoff, not as text inside these frames. No Piper audio, encoded video, poster, WebVTT, or rendered capture is produced in this source-only handoff.

## Boundaries

Captions repeat the narration verbatim in the external WebVTT track. Website captures are read-only visual evidence; the cursor is a visual guide and performs no actions. The closing link points to the real GitHub Releases destination, but the script does not claim a particular release or download is available.

OpenAI-Codex
