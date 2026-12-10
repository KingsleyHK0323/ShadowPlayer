# ShadowPlayer website

The ShadowPlayer website is a static project introduction and guide. It describes the project's intended direction and current development status without presenting planned application features as completed.

## Local preview

Serve this directory over HTTP for a local preview. The pages use JavaScript modules for diagrams, which browsers may block when opened directly as `file://` URLs. No package installation or build step is required. The guide is available at `guide.html`.

The home page is a static project introduction and does not request GitHub API data. For project activity, visit the public GitHub repository linked from the site.

The route demonstration on the home page accepts adjacent moves by arrow keys, mouse, or touch. After reaching the target, visitors can scrub the recorded path, step backward or forward, and play or pause its cyan trail. Reset clears the recorded route. The browser-only demonstration does not control a game, send route data, or run model inference.

The architecture page includes an interactive explanation of the .NET host and Python worker health-check sequence. Its animation does not launch either process. Documentation pages provide section search beside the on-page navigation or through Ctrl/Cmd+K; results jump to real headings on the current page, and closing the search restores focus. Search text stays in the browser. The project guide also keeps a separate topic filter.

The home wordmark responds subtly to a nearby mouse pointer. Touch input and reduced-motion settings keep it static. The appearance selector supports the system color scheme, light mode, and dark mode. The selection is stored in the browser when storage is available. Navigation collapses into an accessible menu on narrow screens across the home page and documentation pages.

## Deployment

The existing GitHub Pages workflow checks and publishes this directory when the `Website` branch is pushed.

## Licenses

- Website code, including HTML structure, stylesheets, and JavaScript: [PolyForm Noncommercial License 1.0.0](LICENSE), reproduced from the [official text](https://polyformproject.org/licenses/noncommercial/1.0.0.txt).
- Original website content, including prose and original illustrations: [Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International](LICENSE-CONTENT.txt), reproduced from the [official legal code](https://creativecommons.org/licenses/by-nc-sa/4.0/legalcode.txt).

These licenses restrict commercial use. GitHub names, marks, contributor avatars, and other third-party material remain subject to their respective owners' terms.

Copyright © 2026 Kingsley.

<!-- Authored by: OpenAI-Codex_Responsible: Website -->
<!-- Modified by: OpenAI-Codex -->
