// Preserve the active language in internal page links without relying on storage consent.
// Signature: OpenAI-Codex
export function localizedInternalHref(href, { base, root, locale, queryKey = "lang" }) {
  let target;
  let siteRoot;
  try {
    target = new URL(href, base);
    siteRoot = new URL(root, base);
  } catch {
    return null;
  }
  if (target.origin !== siteRoot.origin || !target.pathname.startsWith(siteRoot.pathname)) return null;
  if (locale === "en") target.searchParams.delete(queryKey);
  else target.searchParams.set(queryKey, locale);
  return `${target.pathname}${target.search}${target.hash}`;
}
