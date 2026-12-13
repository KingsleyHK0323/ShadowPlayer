import { initI18n } from "./i18n.js?v=20261213-seo-1";

await initI18n();

const isHome = Boolean(document.querySelector("[data-route-demo]"));
if (isHome) {
  await import("./home-interactions.js?v=20261213-home-headline-1");
  await import("./route-learning-model.js");
  await import("./route-demo.js");
  await import("./system.js?v=20261213-placeholder-guard-2");
  await import("./motion/motion.js");
  await import("./layout/layout.js");
  await import("./diagrams/mount.js");
} else {
  await import("./site.js");
  if (document.querySelector("[data-action-comparison]")) {
    await import("./action-comparison.js");
    await import("./local-image-lens.js?v=20261213-preview-size-1");
  }
}

// Updated by: OpenAI-Codex
