# Shared Video Design Kit

## Shared visual principles

Use a deep, quiet canvas with one bright action at a time. The common palette is bg #061017, ink #f1fbff, muted #aec6d1, aqua #8df3f4, mint #94f8bf, gold #ffce8d, and panel #10222c. White and mint carry readable action; gold marks a player demonstration or point of attention; aqua marks a learned route. Do not make color the only way to distinguish states.

Use Inter with Arial fallback at weights 400, 600, 700, and 800. Use a monospace face for changing numeric values, preserve leading zeroes, and keep an exact digit count wherever a field represents fixed-width digits. At 1080p, visible node names and prompts are at least 44 px with strong contrast. Keep captions separate from artwork.

Animation is deterministic and frame-driven. The kit exports clamp and a GSAP power3.inOut ease function; scene code samples those functions from the supplied frame. Do not start a ticker, tween, timer, CSS animation, or transition. Beat counts are minimum hold budgets; the owning composition adds measured Piper speech duration and its configured pause buffer before rounding to a beat boundary.

The shared cursor is a visual pointer only. Its x and y are pixel coordinates supplied by a scene. Its press value is clamped to 0–1 and changes the pointer scale and press ring; it never generates input. Device frames are authored within each film only when needed. Keep them sparse and illustrative, not screenshots or claims of a verified Windows build.

The opener and closer may use the ShadowPlayer app icon through the shared Brand component. The host supplies the separate owner watermark. Preserve the upper-right watermark area (x >= 1690, y <= 145) and lower caption band (y >= 900) in the 1920×1080 frame. The host owns caption and watermark rendering.

Sound should stay restrained: clean narration, soft low-impact UI clicks, and short airy signal tones where they clarify an action. Use only authorized local material or procedural tones. Avoid stock music, loud impacts, and sound that carries information unavailable to muted viewers.

## Local ownership

shared/kit.jsx owns only the palette, numeric clamp and easing helpers, supplied-position pointer, and app-icon mark. It does not own scene timelines, device frames, captions, watermarks, audio, or transitions.

Each film owns its own story, scene order, art, voice, and timing data. Do not import or cut scenes from another film:

- 01-tour/index.jsx, 01-tour/storyboard.json, and 01-tour/script.md
- 02-website/index.jsx, 02-website/storyboard.json, and 02-website/script.md
- 03-trailer/index.jsx, 03-trailer/storyboard.json, and 03-trailer/script.md
- 04-tutorial/index.jsx, 04-tutorial/storyboard.json, and 04-tutorial/script.md
- 05-hero/index.jsx, 05-hero/storyboard.json, and 05-hero/script.md

Expected rendered names are shadowplayer_01_project-tour_v1.mp4, shadowplayer_02_website-walkthrough_v1.mp4, shadowplayer_03_app-trailer_v1.mp4, shadowplayer_04_app-tutorial_v1.mp4, and shadowplayer_05_hero-loop_v1.mp4 plus .webm for the hero. Subtitles, chapters, posters, and the site manifest are generated and owned by the production pipeline, not by this design kit.

The video sources use the PolyForm Noncommercial License. Website copy and artwork are © Kingsley and licensed under CC BY-NC-SA 4.0. Authored by OpenAI-Codex.
