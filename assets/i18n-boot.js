import { initI18n } from "./i18n.js?v=20261212-locale-announcement-1";

await initI18n();

const isHome = Boolean(document.querySelector("[data-route-demo]"));
if (isHome) {
  await import("./home-interactions.js");
  await import("./route-learning-model.js");
  await import("./route-demo.js");
  await import("./system.js");
  await import("./motion/motion.js");
  await import("./layout/layout.js");
  await import("./diagrams/mount.js");
} else {
  await import("./site.js");
  if (document.querySelector("[data-action-comparison]")) {
    await import("./action-comparison.js");
    await import("./local-image-lens.js");
  }
}

// Updated by: OpenAI-Codex
