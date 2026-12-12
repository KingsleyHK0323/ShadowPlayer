// OpenAI-Codex
import { initI18n } from "./i18n.js?v=20261212-locale-announcement-1";

const blocks = Array.from(document.querySelectorAll("[data-policy]"), element => ({
  element, source: element.cloneNode(true),
}));
const cache = new Map();

// Only the English template supplies elements, URLs and attributes. Translators
// can move a numbered link or emphasis but cannot add markup or destinations.
function render(source, message) {
  if (typeof message !== "string" || !message.trim()) throw Error("Missing policy text");
  const parts = document.createDocumentFragment();
  const used = new Set();
  let start = 0;
  for (const match of message.matchAll(/\[(\d+)\]([^\[\]]+)\[\/\1\]/g)) {
    const index = Number(match[1]) - 1;
    const original = source.children[index];
    if (!original || used.has(index)) throw Error("Invalid policy reference");
    used.add(index);
    const child = original.cloneNode(false);
    child.textContent = original.matches("code") ? original.textContent : match[2];
    parts.append(message.slice(start, match.index), child);
    start = match.index + match[0].length;
  }
  if (used.size !== source.children.length) throw Error("Missing policy reference");
  parts.append(message.slice(start));
  return parts;
}

async function loadPolicy(code) {
  if (cache.has(code)) return cache.get(code);
  try {
    let messages;
    if (code !== "en") {
      const response = await fetch(new URL(`./policies/${encodeURIComponent(code)}.json`, import.meta.url), { cache: "no-cache" });
      if (!response.ok) return null;
      const data = await response.json();
      if (data.locale !== code) return null;
      messages = data.messages;
      if (!messages) return null;
    }
    const templates = blocks.map(({ source }) =>
      messages ? render(source, messages[source.dataset.policy]) : source);
    const apply = () => {
      blocks.forEach(({ element }, i) => element.replaceChildren(...templates[i].cloneNode(true).childNodes));
      const title = document.querySelector("h1").textContent;
      document.title = title + " | ShadowPlayer";
      document.querySelector('meta[name="description"]').content = document.querySelector('[data-policy="p2"]').textContent;
      document.querySelector(".policy-top span").textContent = title;
      document.querySelector(".policy-footer nav").setAttribute("aria-label", title);
      for (const link of document.querySelectorAll(".policy-index a, .policy-footer nav a")) {
        link.textContent = document.getElementById(link.hash.slice(1)).querySelector("h2").textContent;
      }
    };
    cache.set(code, apply);
    return apply;
  } catch {
    return null;
  }
}

await initI18n(loadPolicy);
