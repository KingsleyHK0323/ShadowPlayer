import { initI18n } from "./i18n.js?v=uxjourney03-1&rev=snapshot110"; // Modified by: OpenAI-Codex_Website01_Dev52

await initI18n();

const isHome = Boolean(document.querySelector("[data-route-demo]"));
if (isHome) {
  await import("./home-interactions.js?v=20261215-qa-1");
  await import("./route-learning-model.js?v=ux47-1");
  await import("./route-demo.js?v=uxjourney03-1");
  await import("./system.js?v=uxfix04-1");
  await import("./motion/motion.js");
  await import("./layout/layout.js");
  await import("./diagrams/mount.js");
} else {
  await import("./site.js?v=20261215-qa-1");
  if (document.querySelector("[data-action-comparison]")) {
    await import("./action-comparison.js");
    await import("./local-image-lens.js?v=20261213-preview-size-1");
  }
}

// Updated by: OpenAI-Codex; OpenAI-Codex_Cache47
// Modified by: OpenAI-Codex_UXWeb

// Modified by: OpenAI-Codex_GuideSync47
// Modified by: OpenAI-Codex_UXJourney03
// Modified by: OpenAI-Codex_UXFix04; OpenAI-Codex_Website03
// Modified by: OpenAI-Codex_Website02
