// Preserve the active language only in published page links.
// Signature: OpenAI-Codex; OpenAI-Codex_SBOM45; OpenAI-Codex_WebDelivery
// OpenAI-Codex_Website03: Preserve language when entering the dual preview.
const publicPages = new Set([
  "api-docs.html",
  "app-ui/ai-assist.html",
  "app-ui/imitate.html",
  "app-ui/index.html",
  "app-ui/learning-data.html",
  "app-ui/monitor.html",
  "app-ui/preview/index.html",
  "app-ui/teach.html",
  "architecture.html",
  "features/configure-ai.html",
  "features/export-learning-package.html",
  "features/imitation-preview.html",
  "features/keyboard-safety.html",
  "features/load-learning-package.html",
  "features/mode-imitate.html",
  "features/mode-manual.html",
  "features/mode-teach.html",
  "features/mode-visual-rule.html",
  "features/nav-ai.html",
  "features/nav-data.html",
  "features/nav-imitate.html",
  "features/nav-observe.html",
  "features/nav-teach.html",
  "features/record-demonstration.html",
  "features/scope-boundaries.html",
  "features/scope-select.html",
  "guide.html",
  "index.html",
  "installed-files.html",
  "legal.html",
  "usage-guide.html",
]);

export function localizedInternalHref(href, { base, root, locale, queryKey = "lang" }) {
  let target;
  let siteRoot;
  try {
    target = new URL(href, base);
    siteRoot = new URL(root, base);
  } catch {
    return null;
  }
  if (!["https:", "http:"].includes(target.protocol)
    || target.origin !== siteRoot.origin || !siteRoot.pathname.endsWith("/")
    || !target.pathname.startsWith(siteRoot.pathname)) return null;
  const page = target.pathname.slice(siteRoot.pathname.length);
  if (page !== "" && page !== "app-ui/" && page !== "app-ui/preview/" && !publicPages.has(page)) return null;
  // The preview falls back to the browser language without an explicit query.
  const preview = page === "app-ui/preview/" || page === "app-ui/preview/index.html";
  if (locale === "en" && !preview) target.searchParams.delete(queryKey);
  else target.searchParams.set(queryKey, locale);
  return target.pathname + target.search + target.hash;
}
