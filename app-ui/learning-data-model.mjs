/* Pure in-memory learning workspace model for the website preview.
 * It never reads or writes files, browser storage, network resources, or downloads.
 * Signature: OpenAI-Codex
 */

const rootTemplates = [
  { id: "root-signal", name: "Signal Catch", path: "C:\\ShadowPlayer\\Examples\\Signal Catch" },
  { id: "root-orbit", name: "Orbit Runner", path: "C:\\ShadowPlayer\\Examples\\Orbit Runner" },
  { id: "root-pixel", name: "Pixel Harbor", path: "C:\\ShadowPlayer\\Examples\\Pixel Harbor" },
];

function file(id, rootId, parentId, name, format, content = "") {
  return { id, rootId, parentId, name, kind: "file", format, content, deleted: false };
}

function folder(id, rootId, parentId, name) {
  return { id, rootId, parentId, name, kind: "folder", format: "folder", content: "", deleted: false };
}

export function createWorkspace() {
  const roots = rootTemplates.slice(0, 2).map((root) => ({ ...root, open: true }));
  const items = [
    folder("folder-signal-learning", "root-signal", null, "Learning"),
    folder("folder-signal-sessions", "root-signal", "folder-signal-learning", "Sessions"),
    folder("folder-signal-logs", "root-signal", null, "Logs"),
    file("file-signal-manifest", "root-signal", "folder-signal-learning", "manifest.json", "json", '{\n  "schema": "shadowplayer.learning.v1",\n  "game": "Signal Catch",\n  "examples": 2\n}\n'),
    file("file-signal-samples", "root-signal", "folder-signal-sessions", "samples.jsonl", "jsonl", '{"sample":"route-01","action":"move_right","confidence":0.82}\n{ malformed demonstration line\n{"sample":"route-02","action":"jump","confidence":0.74}\n'),
    file("file-signal-session", "root-signal", "folder-signal-sessions", "session-01.json", "json", '{\n  "session": "demo-01",\n  "actions": ["move_right", "jump"]\n}\n'),
    file("file-signal-log", "root-signal", "folder-signal-logs", "operation-log.json", "json", '{\n  "entries": [\n    { "event": "demo-created", "source": "website-example" }\n  ]\n}\n'),
    file("file-signal-zip", "root-signal", null, "learning-package.zip", "zip", ""),
    folder("folder-orbit-learning", "root-orbit", null, "Learning"),
    folder("folder-orbit-runs", "root-orbit", "folder-orbit-learning", "Runs"),
    file("file-orbit-manifest", "root-orbit", "folder-orbit-learning", "manifest.json", "json", '{\n  "schema": "shadowplayer.learning.v1",\n  "game": "Orbit Runner",\n  "examples": 1\n}\n'),
    file("file-orbit-actions", "root-orbit", "folder-orbit-runs", "actions.jsonl", "jsonl", '{"sample":"orbit-01","action":"move_left","confidence":0.69}\n'),
    file("file-orbit-zip", "root-orbit", null, "learning-package.zip", "zip", ""),
  ];
  return {
    roots,
    items,
    tabs: [],
    recycle: [],
    selectedId: "file-signal-manifest",
    selectedRootId: roots[0].id,
    activeTabId: null,
    nextId: 1,
    changeSequence: 1,
    activity: [],
  };
}

export function availableRootTemplates(state) {
  return rootTemplates.filter((root) => !getRoot(state, root.id));
}

export function getItem(state, id) {
  return state.items.find((item) => item.id === id) || null;
}

export function getRoot(state, id) {
  return state.roots.find((root) => root.id === id) || null;
}

export function itemPath(state, id) {
  const item = getItem(state, id);
  if (!item) return getRoot(state, id)?.path || "";
  const names = [item.name];
  let parent = item.parentId ? getItem(state, item.parentId) : null;
  while (parent) {
    names.unshift(parent.name);
    parent = parent.parentId ? getItem(state, parent.parentId) : null;
  }
  const root = getRoot(state, item.rootId);
  return root ? `${root.path}\\${names.join("\\")}` : names.join("\\");
}

export function isDirty(state, tab) {
  const item = getItem(state, tab.itemId);
  return Boolean(item && tab.draft !== item.content);
}

export function dirtyTabsIn(state, itemIds) {
  const ids = new Set(itemIds);
  return state.tabs.filter((tab) => ids.has(tab.itemId) && isDirty(state, tab));
}

export function activeItems(state) {
  return state.items.filter((item) => !item.deleted);
}

export function childrenOf(state, parentId, { includeDeleted = false } = {}) {
  return state.items.filter((item) => item.parentId === parentId && (includeDeleted || !item.deleted));
}

export function descendantsOf(state, id) {
  const found = [];
  const visit = (parentId) => {
    for (const child of childrenOf(state, parentId, { includeDeleted: true })) {
      found.push(child);
      if (child.kind === "folder") visit(child.id);
    }
  };
  visit(id);
  return found;
}

export function rootItems(state, rootId, { includeDeleted = false } = {}) {
  return state.items.filter((item) => item.rootId === rootId && item.parentId === null && (includeDeleted || !item.deleted));
}

export function filterWorkspaceItems(state, { query = "", type = "all", scope = "all", selectedRootId = state.selectedRootId } = {}) {
  const normalizedQuery = String(query).trim().toLocaleLowerCase();
  const roots = state.roots.filter((root) => scope === "all" || root.id === selectedRootId);
  const included = new Set();
  const matches = new Set();
  for (const root of roots) {
    const rootMatches = normalizedQuery && `${root.name} ${root.path}`.toLocaleLowerCase().includes(normalizedQuery);
    for (const item of activeItems(state).filter((candidate) => candidate.rootId === root.id)) {
      const typeMatches = type === "all" || (type === "folder" ? item.kind === "folder" : item.format === type);
      const queryMatches = rootMatches || !normalizedQuery
        || `${root.name} ${root.path} ${itemPath(state, item.id)}`.toLocaleLowerCase().includes(normalizedQuery);
      if (!typeMatches || !queryMatches) continue;
      matches.add(item.id);
      included.add(item.id);
      let parent = item.parentId ? getItem(state, item.parentId) : null;
      while (parent) {
        included.add(parent.id);
        parent = parent.parentId ? getItem(state, parent.parentId) : null;
      }
    }
  }
  return { roots, included, matches };
}

export function openFile(state, itemId) {
  const item = getItem(state, itemId);
  if (!item || item.deleted || item.kind !== "file") return { ok: false, reason: "not-file" };
  if (!["json", "jsonl"].includes(item.format)) return { ok: false, reason: "not-text" };
  let tab = state.tabs.find((entry) => entry.itemId === item.id);
  if (!tab) {
    tab = { id: `tab-${item.id}`, itemId: item.id, draft: item.content, cursor: { start: 0, end: 0, scrollTop: 0 } };
    state.tabs.push(tab);
  }
  state.activeTabId = tab.id;
  state.selectedId = item.id;
  state.selectedRootId = item.rootId;
  return { ok: true, tab };
}

export function setDraft(state, tabId, draft) {
  const tab = state.tabs.find((entry) => entry.id === tabId);
  if (!tab) return false;
  tab.draft = String(draft);
  return true;
}

export function saveTab(state, tabId = state.activeTabId) {
  const tab = state.tabs.find((entry) => entry.id === tabId);
  const item = tab && getItem(state, tab.itemId);
  if (!tab || !item || item.deleted || !validateText(tab.draft, item.format).valid) return false;
  item.content = tab.draft;
  item.updatedAt = state.changeSequence++;
  return true;
}

export function discardTabDraft(state, tabId) {
  const tab = state.tabs.find((entry) => entry.id === tabId);
  const item = tab && getItem(state, tab.itemId);
  if (!tab || !item) return false;
  tab.draft = item.content;
  return true;
}

export function closeTab(state, tabId, choice = "cancel") {
  const tabIndex = state.tabs.findIndex((entry) => entry.id === tabId);
  if (tabIndex < 0) return { ok: false, reason: "missing" };
  const tab = state.tabs[tabIndex];
  if (isDirty(state, tab) && choice === "cancel") return { ok: false, reason: "dirty" };
  if (choice === "save" && !saveTab(state, tabId)) return { ok: false, reason: "invalid" };
  if (choice === "discard") discardTabDraft(state, tabId);
  state.tabs.splice(tabIndex, 1);
  if (state.activeTabId === tabId) state.activeTabId = state.tabs.at(-1)?.id || null;
  return { ok: true };
}

export function createItem(state, { parentId = null, rootId = state.selectedRootId, name, kind = "file", format = "json" }) {
  const root = getRoot(state, rootId);
  const parent = parentId ? getItem(state, parentId) : null;
  if (!root || (parentId && (!parent || parent.deleted || parent.kind !== "folder" || parent.rootId !== rootId))) return { ok: false, reason: "invalid-parent" };
  const trimmed = String(name || "").trim();
  if (!trimmed || /[\\/]/.test(trimmed)) return { ok: false, reason: "invalid-name" };
  if (childrenOf(state, parentId).some((item) => item.rootId === rootId && item.name.toLocaleLowerCase() === trimmed.toLocaleLowerCase())) return { ok: false, reason: "conflict" };
  const isFolder = kind === "folder";
  const ext = isFolder ? "folder" : (format === "jsonl" ? "jsonl" : "json");
  const typedExtension = !isFolder ? trimmed.match(/\.(jsonl|json)$/i)?.[1]?.toLowerCase() : null;
  const normalizedName = isFolder
    ? trimmed
    : typedExtension && typedExtension !== ext
      ? trimmed.replace(/\.(jsonl|json)$/i, `.${ext}`)
      : typedExtension ? trimmed : `${trimmed}.${ext}`;
  if (childrenOf(state, parentId).some((item) => item.rootId === rootId && item.name.toLocaleLowerCase() === normalizedName.toLocaleLowerCase())) return { ok: false, reason: "conflict" };
  const id = `item-${state.nextId++}`;
  const created = isFolder
    ? folder(id, rootId, parentId, normalizedName)
    : file(id, rootId, parentId, normalizedName, ext, ext === "json" ? "{\n  \n}\n" : "");
  state.items.push(created);
  created.updatedAt = state.changeSequence++;
  state.selectedId = id;
  state.selectedRootId = rootId;
  return { ok: true, item: created };
}

export function renameItem(state, id, name) {
  const item = getItem(state, id);
  let trimmed = String(name || "").trim();
  if (item?.kind === "file" && ["json", "jsonl"].includes(item.format)) {
    const typedExtension = trimmed.match(/\.(jsonl|json)$/i)?.[1]?.toLowerCase();
    if (typedExtension && typedExtension !== item.format) trimmed = trimmed.replace(/\.(jsonl|json)$/i, `.${item.format}`);
    else if (!typedExtension) trimmed += `.${item.format}`;
  }
  if (!item || item.deleted || !trimmed || /[\\/]/.test(trimmed)) return { ok: false, reason: "invalid-name" };
  if (childrenOf(state, item.parentId).some((sibling) => sibling.rootId === item.rootId && sibling.id !== id && sibling.name.toLocaleLowerCase() === trimmed.toLocaleLowerCase())) return { ok: false, reason: "conflict" };
  item.name = trimmed;
  item.updatedAt = state.changeSequence++;
  return { ok: true, item };
}

export function moveItem(state, id, targetParentId) {
  const item = getItem(state, id);
  const requestedTarget = targetParentId ? getItem(state, targetParentId) : null;
  const targetParent = requestedTarget?.kind === "folder" ? requestedTarget : null;
  const targetRoot = targetParent
    ? getRoot(state, targetParent.rootId)
    : getRoot(state, targetParentId || item?.rootId || state.selectedRootId);
  const targetRootId = targetRoot?.id;
  const normalizedParentId = targetParent?.id || null;
  if (!item || item.deleted || !targetRoot || (targetParent && (targetParent.deleted || targetParent.kind !== "folder"))) return { ok: false, reason: "invalid-target" };
  if (item.kind === "folder" && (targetRootId === item.rootId && (normalizedParentId === item.id || descendantsOf(state, item.id).some((entry) => entry.id === normalizedParentId)))) return { ok: false, reason: "cycle" };
  const siblings = normalizedParentId
    ? childrenOf(state, normalizedParentId).filter((entry) => entry.rootId === targetRootId)
    : rootItems(state, targetRootId);
  if (siblings.some((sibling) => sibling.id !== id && sibling.name.toLocaleLowerCase() === item.name.toLocaleLowerCase())) return { ok: false, reason: "conflict" };
  const subtree = [item, ...descendantsOf(state, item.id)];
  const rootId = targetRoot.id;
  for (const entry of subtree) entry.rootId = rootId;
  item.parentId = normalizedParentId;
  item.updatedAt = state.changeSequence++;
  return { ok: true, item };
}

export function softDeleteItem(state, id) {
  const item = getItem(state, id);
  if (!item || item.deleted) return { ok: false, reason: "missing" };
  const affected = [item];
  const visitActiveDescendants = (parentId) => {
    for (const child of childrenOf(state, parentId)) {
      affected.push(child);
      if (child.kind === "folder") visitActiveDescendants(child.id);
    }
  };
  visitActiveDescendants(id);
  const dirtyTabs = dirtyTabsIn(state, affected.map((entry) => entry.id));
  if (dirtyTabs.length) return { ok: false, reason: "dirty", tabs: dirtyTabs };
  const deletionToken = `delete-${state.changeSequence}-${id}`;
  for (const entry of affected) {
    entry.deleted = true;
    entry.deletedBy = deletionToken;
  }
  if (!state.recycle.includes(id)) state.recycle.push(id);
  state.tabs = state.tabs.filter((tab) => !affected.some((entry) => entry.id === tab.itemId));
  if (!state.tabs.some((tab) => tab.id === state.activeTabId)) state.activeTabId = state.tabs.at(-1)?.id || null;
  if (affected.some((entry) => entry.id === state.selectedId)) state.selectedId = null;
  item.updatedAt = state.changeSequence++;
  return { ok: true, item };
}

export function resolveDirtyTabs(state, tabs, choice) {
  if (choice !== "save" && choice !== "discard") return false;
  // Validate every draft before changing any saved example.
  if (choice === "save" && tabs.some((tab) => {
    const item = getItem(state, tab.itemId);
    return !item || item.deleted || !validateText(tab.draft, item.format).valid;
  })) return false;
  for (const tab of tabs) {
    if (choice === "save") saveTab(state, tab.id);
    else discardTabDraft(state, tab.id);
  }
  return true;
}

export function restoreItem(state, id) {
  const item = getItem(state, id);
  if (!item || !state.recycle.includes(id)) return { ok: false, reason: "missing" };
  const deletionToken = item.deletedBy;
  const affected = [item, ...descendantsOf(state, id).filter((entry) => deletionToken && entry.deletedBy === deletionToken)];
  const parent = item.parentId ? getItem(state, item.parentId) : null;
  if (item.parentId && (!parent || parent.deleted)) return { ok: false, reason: "parent-deleted" };
  const siblings = item.parentId
    ? childrenOf(state, item.parentId).filter((entry) => entry.rootId === item.rootId)
    : rootItems(state, item.rootId);
  if (siblings.some((sibling) => sibling.id !== id && sibling.name.toLocaleLowerCase() === item.name.toLocaleLowerCase())) return { ok: false, reason: "conflict" };
  const restoringIds = new Set(affected.map((entry) => entry.id));
  for (const entry of affected) {
    const entrySiblings = entry.parentId
      ? childrenOf(state, entry.parentId).filter((sibling) => sibling.rootId === entry.rootId && !restoringIds.has(sibling.id))
      : rootItems(state, entry.rootId).filter((sibling) => !restoringIds.has(sibling.id));
    if (entrySiblings.some((sibling) => sibling.name.toLocaleLowerCase() === entry.name.toLocaleLowerCase())) return { ok: false, reason: "conflict" };
  }
  for (const entry of affected) {
    entry.deleted = false;
    delete entry.deletedBy;
  }
  state.recycle = state.recycle.filter((entry) => entry !== id);
  state.selectedId = item.id;
  state.selectedRootId = item.rootId;
  item.updatedAt = state.changeSequence++;
  return { ok: true, item };
}

export function addSampleRoot(state, rootId) {
  const template = rootTemplates.find((root) => root.id === rootId);
  if (!template || getRoot(state, rootId)) return { ok: false, reason: "unavailable" };
  const root = { ...template, open: true };
  state.roots.push(root);
  const folderId = `${rootId}-learning`;
  state.items.push(folder(folderId, root.id, null, "Learning"));
  state.items.push(file(`${rootId}-manifest`, root.id, folderId, "manifest.json", "json", `{\n  "schema": "shadowplayer.learning.v1",\n  "game": "${root.name}",\n  "examples": 1\n}\n`));
  state.items.push(file(`${rootId}-actions`, root.id, folderId, "actions.jsonl", "jsonl", '{"sample":"demo-01","action":"move_left","confidence":0.71}\n'));
  state.selectedRootId = root.id;
  state.selectedId = folderId;
  return { ok: true, root };
}

export function importSample(state, { parentId = null, rootId = state.selectedRootId, sample = "actions" }) {
  if (sample === "folder") {
    const result = createItem(state, { parentId, rootId, name: "Imported learning examples", kind: "folder" });
    if (!result.ok) return result;
    const parent = result.item;
    const manifest = createItem(state, { parentId: parent.id, rootId, name: "manifest.json", format: "json" });
    const actions = createItem(state, { parentId: parent.id, rootId, name: "actions.jsonl", format: "jsonl" });
    if (manifest.ok) manifest.item.content = '{\n  "schema": "shadowplayer.learning.v1",\n  "source": "built-in website example"\n}\n';
    if (actions.ok) actions.item.content = '{"sample":"folder-demo","action":"move_right","confidence":0.73}\n';
    state.selectedId = parent.id;
    state.selectedRootId = rootId;
    return { ok: true, item: parent };
  }
  const templates = {
    actions: { name: "imported-actions.jsonl", format: "jsonl", content: '{"sample":"import-demo","action":"jump","confidence":0.76}\n' },
    manifest: { name: "imported-manifest.json", format: "json", content: '{\n  "schema": "shadowplayer.learning.v1",\n  "source": "built-in website example"\n}\n' },
  };
  const template = templates[sample];
  if (!template) return { ok: false, reason: "unavailable" };
  const result = createItem(state, { parentId, rootId, ...template });
  if (result.ok) result.item.content = template.content;
  return result;
}

export function validateBuiltInLearningPackage() {
  const manifest = { schema: "shadowplayer.learning.v1", files: ["samples.json"], model: "knn" };
  const samples = { samples: [{ id: "package-demo-01", actions: ["move_right", "jump"] }] };
  const valid = manifest.schema === "shadowplayer.learning.v1"
    && manifest.files.includes("samples.json")
    && manifest.model === "knn"
    && Array.isArray(samples.samples);
  return { valid, files: ["manifest.json", "samples.json", "KNN model"] };
}

export function packageReplacementTargets(state, rootId) {
  return rootItems(state, rootId).filter((item) => (
    (item.kind === "folder" && item.name.toLocaleLowerCase() === "learning")
    || (item.kind === "file" && item.format === "zip" && item.name.toLocaleLowerCase() === "learning-package.zip")
  ));
}

export function loadBuiltInLearningPackage(state, rootId) {
  const root = getRoot(state, rootId);
  const validation = validateBuiltInLearningPackage();
  if (!root) return { ok: false, reason: "missing-root" };
  if (!validation.valid) return { ok: false, reason: "invalid-package" };

  const targets = packageReplacementTargets(state, rootId);
  const targetIds = targets.flatMap((item) => [item, ...descendantsOf(state, item.id)]).map((item) => item.id);
  const dirtyTabs = dirtyTabsIn(state, targetIds);
  if (dirtyTabs.length) return { ok: false, reason: "dirty", tabs: dirtyTabs };

  for (const oldItem of targets) {
    const removed = softDeleteItem(state, oldItem.id);
    if (!removed.ok) return removed;
  }

  const folderResult = createItem(state, { rootId, name: "Learning", kind: "folder" });
  if (!folderResult.ok) return folderResult;
  const folderId = folderResult.item.id;
  const manifest = createItem(state, { rootId, parentId: folderId, name: "manifest.json", format: "json" });
  const samples = createItem(state, { rootId, parentId: folderId, name: "samples.json", format: "json" });
  if (!manifest.ok || !samples.ok) return { ok: false, reason: "create-failed" };
  manifest.item.content = '{\n  "schema": "shadowplayer.learning.v1",\n  "files": ["samples.json"],\n  "model": "knn"\n}\n';
  samples.item.content = '{\n  "samples": [\n    { "id": "package-demo-01", "actions": ["move_right", "jump"] }\n  ]\n}\n';
  const archive = file(`item-${state.nextId++}`, rootId, null, "learning-package.zip", "zip", "");
  archive.updatedAt = state.changeSequence++;
  state.items.push(archive);
  state.selectedRootId = rootId;
  state.selectedId = archive.id;
  state.activeTabId = null;
  return { ok: true, root, archive, validation };
}

export function organizeItems(items, mode = "name") {
  const sorted = [...items];
  sorted.sort((a, b) => mode === "recent"
    ? Number(b.updatedAt || 0) - Number(a.updatedAt || 0) || a.name.localeCompare(b.name)
    : a.name.localeCompare(b.name, undefined, { sensitivity: "base" }));
  return sorted;
}

export function validateText(content, format) {
  const text = String(content);
  const coordinates = (source, error) => {
    const message = String(error?.message || "");
    const direct = message.match(/(?:position\s+(\d+)|line\s+(\d+)\s+column\s+(\d+))/i);
    let position = null;
    if (direct?.[1]) position = Number(direct[1]);
    else if (direct?.[2]) return { line: Number(direct[2]), column: Number(direct[3]) };
    else if (/end of json input/i.test(message)) position = source.length;
    else {
      const token = message.match(/Unexpected token ['"](.+?)['"]/i)?.[1];
      if (token) position = token.length === 1 ? source.lastIndexOf(token) : source.indexOf(token);
    }
    const safePosition = Math.max(0, Math.min(source.length, position ?? 0));
    const before = source.slice(0, safePosition).split(/\r?\n/);
    return { line: before.length, column: before.at(-1).length + 1 };
  };
  if (format === "jsonl") {
    const errors = [];
    text.split(/\r?\n/).forEach((lineText, index) => {
      if (!lineText.trim()) return;
      try { JSON.parse(lineText); } catch (error) {
        const point = coordinates(lineText, error);
        errors.push({ line: index + 1, column: point.column });
      }
    });
    return { valid: errors.length === 0, errors };
  }
  try {
    JSON.parse(text);
    return { valid: true, errors: [] };
  } catch (error) {
    return { valid: false, errors: [coordinates(text, error)] };
  }
}

export function exportPreview({ learningZip = true, operationLog = true } = {}) {
  const outputs = [];
  if (learningZip) outputs.push({ name: "learning-package.zip", format: "Learning ZIP (samples + KNN model)", contains: ["manifest.json", "samples.json", "KNN model"] });
  if (operationLog) outputs.push({ name: "operation-log.json", format: "Operation log JSON (separate)", contains: [] });
  return outputs;
}

function normalizeBatchSelection(state, ids) {
  const selected = [...new Set(ids)].map((id) => getItem(state, id)).filter((item) => item && !item.deleted);
  if (!selected.length) return { ok: false, reason: "empty" };
  const rootIds = new Set(selected.map((item) => item.rootId));
  if (rootIds.size !== 1) return { ok: false, reason: "mixed-root" };
  const selectedIds = new Set(selected.map((item) => item.id));
  const hasParentChildPair = selected.some((item) => {
    let parent = item.parentId ? getItem(state, item.parentId) : null;
    while (parent) {
      if (selectedIds.has(parent.id)) return true;
      parent = parent.parentId ? getItem(state, parent.parentId) : null;
    }
    return false;
  });
  if (hasParentChildPair) return { ok: false, reason: "parent-child" };
  return { ok: true, rootId: selected[0].rootId, items: selected };
}

function copyWorkspaceState(state) {
  return JSON.parse(JSON.stringify(state));
}

function replaceWorkspaceState(state, replacement) {
  for (const key of Object.keys(state)) delete state[key];
  Object.assign(state, replacement);
}

export function batchMoveItems(state, ids, targetParentId) {
  const selection = normalizeBatchSelection(state, ids);
  if (!selection.ok) return selection;
  const targetParent = targetParentId ? getItem(state, targetParentId) : null;
  const targetRootId = targetParent ? targetParent.rootId : targetParentId || selection.rootId;
  if (targetRootId !== selection.rootId) return { ok: false, reason: "mixed-root" };
  const trial = copyWorkspaceState(state);
  const moved = [];
  for (const item of selection.items) {
    const result = moveItem(trial, item.id, targetParent?.id || targetRootId);
    if (!result.ok) return result;
    moved.push(result.item);
  }
  replaceWorkspaceState(state, trial);
  return { ok: true, items: moved };
}

export function batchDeleteItems(state, ids, choice = "cancel") {
  const selection = normalizeBatchSelection(state, ids);
  if (!selection.ok) return selection;
  const trial = copyWorkspaceState(state);
  const affectedIds = selection.items.flatMap((item) => [item.id, ...descendantsOf(trial, item.id).map((child) => child.id)]);
  const dirty = dirtyTabsIn(trial, affectedIds);
  if (dirty.length && choice === "cancel") return { ok: false, reason: "dirty", tabs: dirty };
  if (dirty.length && !resolveDirtyTabs(trial, dirty, choice)) return { ok: false, reason: "dirty", tabs: dirty };
  const deleted = [];
  for (const item of selection.items) {
    const result = softDeleteItem(trial, item.id);
    if (!result.ok) return result;
    deleted.push(result.item);
  }
  replaceWorkspaceState(state, trial);
  return { ok: true, items: deleted };
}

export function workspaceStatistics(state, rootId) {
  const items = activeItems(state).filter((item) => item.rootId === rootId);
  const files = items.filter((item) => item.kind === "file");
  const sampleRecords = files.reduce((count, item) => {
    if (item.format === "jsonl") {
      return count + item.content.split(/\r?\n/).filter((line) => {
        if (!line.trim()) return false;
        try { JSON.parse(line); return true; } catch { return false; }
      }).length;
    }
    if (item.format === "json" && item.name.toLocaleLowerCase() === "samples.json") {
      try {
        const samples = JSON.parse(item.content)?.samples;
        return count + (Array.isArray(samples) ? samples.length : 0);
      } catch { return count; }
    }
    return count;
  }, 0);
  return { rootId, files: files.length, folders: items.filter((item) => item.kind === "folder").length, sampleRecords, modelStatus: "not-trained-example-only" };
}

export function verifyWorkspaceIntegrity(state, rootId) {
  const files = activeItems(state).filter((item) => item.rootId === rootId && item.kind === "file" && ["json", "jsonl"].includes(item.format));
  const results = files.map((item) => ({ itemId: item.id, name: item.name, ...validateText(item.content, item.format) }));
  const manifest = files.find((item) => item.name.toLocaleLowerCase() === "manifest.json");
  let manifestValid = false;
  if (manifest) {
    try { manifestValid = JSON.parse(manifest.content)?.schema === "shadowplayer.learning.v1"; } catch { manifestValid = false; }
    if (!manifestValid) {
      const manifestResult = results.find((result) => result.itemId === manifest.id);
      if (manifestResult) manifestResult.valid = false;
    }
  }
  const validCount = results.filter((result) => result.valid).length;
  const invalidCount = results.filter((result) => !result.valid).length + Number(!manifest);
  return {
    validCount,
    invalidCount,
    checkedCount: results.length + Number(!manifest),
    manifestValid,
    files: results,
    checksumCalculated: false,
  };
}

export function compareTextLines(before, after) {
  const left = String(before).split(/\r?\n/);
  const right = String(after).split(/\r?\n/);
  const rows = [];
  const count = Math.max(left.length, right.length);
  for (let index = 0; index < count; index += 1) {
    if (left[index] === right[index]) continue;
    if (left[index] !== undefined) rows.push({ type: "removed", line: index + 1, text: left[index] });
    if (right[index] !== undefined) rows.push({ type: "added", line: index + 1, text: right[index] });
  }
  return rows;
}

export function snapshotWorkspace(state) {
  return JSON.stringify(state);
}

export function restoreWorkspace(state, snapshot) {
  const replacement = JSON.parse(snapshot);
  if (!replacement || !Array.isArray(replacement.roots) || !Array.isArray(replacement.items) || !Array.isArray(replacement.tabs)) {
    throw new TypeError("Invalid workspace snapshot.");
  }
  replaceWorkspaceState(state, replacement);
  return state;
}
