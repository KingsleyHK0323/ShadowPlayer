# ShadowPlayer 1.0.0 Public Beta tutorial

<!-- OpenAI-Codex -->

## Purpose and audience

This is a concise, silent-readable onboarding film for a first-time Windows 10 or Windows 11 x64 user. It follows the published v1.0.0 Public Beta acceptance guide. The exact narration and captions, scene order, beat minima, and visual cues live in `storyboard.json`; do not create a second timing or dialogue source here.

The seven chapters contain 32 scenes. Their 312 beat minima are about 3 minutes 23 seconds at 92 BPM before hosted voice-length rounding; this is a planning estimate, not a measured final duration. `beats` are minimum design lengths, not measurements of recorded speech. The GitHub-hosted Piper render measures each scene WAV, adds the approved readable tail, rounds up to the next beat, and writes the authoritative integer `from` and `durationInFrames` values to `OUT/review/04-tutorial/timeline.json`. `index.jsx` must use those received frame values only. Do not substitute wall-clock timing or locally guessed audio lengths. Keep the final cut within four minutes where the measured voice allows; the absolute limit is ten minutes.

## Story and pacing

1. **Release and verification** — verify the GitHub repository owner, confirm the v1.0.0 tag, treat Latest only as a pointer, choose one installer, and match its complete checksum. A Windows warning leads to Cancel, never a bypass.
2. **Install and first notice** — move from the verified installer to the versioned Start Menu entry, read and accept the first-use notice, and keep the remember choice unchecked. After entering the app, use Settings → About to compare all 40 source-commit characters with the release. Display language remains optional.
3. **Choose a safe view** — clear private windows before Game Monitor, show only fictional example titles, distinguish a selected window from a screen region, and finish with Game Monitor’s **Stop and revoke**. It ends the preview and removes access to the selected source. Compatibility with other games remains unverified.
4. **Teach Signal Catch** — enter from Home, start Teach, demonstrate with the left and right arrows, show the threshold of at least 12 valid aligned samples and two distinct actions, and review supplementary examples before appending.
5. **Imitate and stop** — start only after the selected model is ready, keep the comparison inside the in-app Signal Catch canvas, and show unsupported predictions stopping safely. Imitate’s **Stop and clear session** control ends that practice round. Game Monitor’s **Stop and revoke** ends its preview and removes access to the selected source.
6. **Export and reload locally** — keep learning data and its model together, export under a new name, and review the unencrypted local ZIP. After restart, read any notice, select the saved ZIP, choose OK only when no current examples need keeping (otherwise Cancel), then verify loaded rows and Imitate model status. A ZIP does not restore window authorization; select and authorize the view again.
7. **Optional AI and exit** — leave AI unconfigured and send no request during the walkthrough. Privacy and per-request confirmation stay separate from training. Close normally and keep any exported ZIP local.

## Visual direction

Use a fixed 1920×1080 composition. Treat each scene as a deliberate continuation of the user's path: repository/tag → installer choice → notice → About source check → selected scope → Teach → Imitate → local ZIP → optional AI → close. Keep one clear focus per scene, avoid repeating the same title and action, and size the hand-drawn interface to keep every visible label and decision in frame. The practice canvas uses frame-derived motion instead of particles. In Teach, the pointer yields to the left/right key indicators. In Imitate, the example path and illustrative model path share a visible start and remain inside the Signal Catch canvas.

Keep all main copy at 44 px or larger, with the external subtitle safe band below y=900 and the watermark safe area at x≥1690, y≤145 clear. Use the shared palette and `Brand`, `Cursor`, `clamp`, and `ease` from `../shared/kit.jsx`. Motion must be a deterministic function of `frame`, `durationInFrames`, or `globalFrame`; do not use CSS animation, transitions, timers, random values, remote assets, or additional imports.

## Accuracy and boundaries

The vector UI is an explanatory illustration, not a captured Windows screen. Any window title used as a sample is explicitly fictional. The film describes only the published v1.0.0 Public Beta acceptance guide and does not claim acceptance passed, broad game compatibility, continuous control of another game, automatic cloud sync, an account requirement, or live AI behavior. The learning ZIP is not encrypted. The tutorial never asks viewers to share a ZIP, key, private path, window title, screenshot, or log. Full verification of narration length, scene frame positions, and final export belongs to the authorized GitHub-hosted render; no local Piper output or render is included here.
