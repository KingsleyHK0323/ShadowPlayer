/* Browser-only interactions for the illustrative learning-data workspace.
 * The model and all edits exist only in this page's memory. No device file,
 * browser storage, network endpoint, archive, or download is accessed.
 * Signature: OpenAI-Codex
 */
import {
  activeItems,
  addSampleRoot,
  availableRootTemplates,
  batchDeleteItems,
  batchMoveItems,
  childrenOf,
  closeTab,
  compareTextLines,
  createItem,
  createWorkspace,
  descendantsOf,
  dirtyTabsIn,
  exportPreview,
  filterWorkspaceItems,
  getItem,
  getRoot,
  importSample,
  isDirty,
  itemPath,
  loadBuiltInLearningPackage,
  moveItem,
  openFile,
  organizeItems,
  packageReplacementTargets,
  renameItem,
  resolveDirtyTabs,
  restoreItem,
  restoreWorkspace,
  rootItems,
  saveTab,
  snapshotWorkspace,
  setDraft,
  softDeleteItem,
  validateBuiltInLearningPackage,
  validateText,
  verifyWorkspaceIntegrity,
  workspaceStatistics,
} from "./learning-data-model.mjs?v=20261215-qa-1";

const body = document.body;
if (!body.hasAttribute("data-learning-data")) throw new Error("Learning data preview root is missing.");

const state = createWorkspace();
const ui = {
  search: "",
  scope: "all",
  type: "all",
  sort: "name",
  pane: "tree",
  recycleSelection: null,
  dialog: null,
  activity: [],
  collapsed: new Set(),
  statusKey: "Select a file to edit.",
  statusParams: {},
  batchMode: false,
  batchIds: new Set(),
  batchRootId: null,
  matchIds: new Set(),
  undoStack: [],
  redoStack: [],
  compareOpen: false,
};
const dialog = document.querySelector("[data-workspace-dialog]");
const dialogTitle = document.querySelector("[data-dialog-title]");
const dialogMessage = document.querySelector("[data-dialog-message]");
const dialogFields = document.querySelector("[data-dialog-fields]");
const dialogActions = document.querySelector("[data-dialog-actions]");
const statusRegion = document.querySelector("[data-workspace-status]");
const validationRegion = document.querySelector("[data-validation]");
const treeHost = document.querySelector("[data-tree]");
const tabsHost = document.querySelector("[data-tabs]");
const editorHost = document.querySelector("[data-editor-content]");
const searchInput = document.querySelector("[data-search]");
const searchScope = document.querySelector("[data-search-scope]");
const typeFilter = document.querySelector("[data-file-filter]");
const sortSelect = document.querySelector("[data-sort]");
const splitWorkspace = document.querySelector(".ld-split-workspace");
const treeWidthControl = document.querySelector("[data-tree-width]");
const treeWidthOutput = document.querySelector("[data-tree-width-value]");
const searchDisclosure = document.querySelector("[data-mobile-search]");
const searchDisclosureContent = searchDisclosure?.querySelector(".ld-search-disclosure__content");
const searchDisclosureMedia = window.matchMedia?.("(max-width: 760px)");
const focusSelector = (key) => Array.from(document.querySelectorAll("[data-focus-key]"))
  .find((element) => element.dataset.focusKey === key);

function syncSearchDisclosure(isMobile) {
  if (!searchDisclosure) return;
  const summary = searchDisclosure.querySelector(":scope > summary");
  if (isMobile && searchDisclosure.open && searchDisclosureContent?.contains(document.activeElement)) {
    summary?.focus({ preventScroll: true });
  }
  searchDisclosure.open = !isMobile;
  if (!isMobile && document.activeElement === summary) searchInput?.focus({ preventScroll: true });
}

if (searchDisclosureMedia) {
  syncSearchDisclosure(searchDisclosureMedia.matches);
  if (searchDisclosureMedia.addEventListener) searchDisclosureMedia.addEventListener("change", (event) => syncSearchDisclosure(event.matches));
  else searchDisclosureMedia.addListener((event) => syncSearchDisclosure(event.matches));
}

function t(key, params = {}) {
  return window.shadowPlayerI18n?.t(key, params) ?? key;
}

function setStatus(key, params = {}) {
  ui.statusKey = key;
  ui.statusParams = params;
  if (statusRegion) statusRegion.textContent = t(key, params);
}

function recordActivity(actionKey, item) {
  ui.activity.unshift({ actionKey, name: item?.name || "", path: item ? itemPath(state, item.id) : "" });
  ui.activity = ui.activity.slice(0, 8);
}

function selectedParent() {
  const item = getItem(state, state.selectedId);
  if (!item) return { rootId: state.selectedRootId, parentId: null };
  return { rootId: item.rootId, parentId: item.kind === "folder" ? item.id : item.parentId };
}

function isSmallScreen() {
  return window.matchMedia?.("(max-width: 760px)").matches ?? false;
}

function updatePane() {
  const split = document.querySelector(".ld-split-workspace");
  const small = isSmallScreen();
  if (split) split.dataset.activePane = ui.pane;
  document.querySelectorAll("[data-pane]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.pane === ui.pane));
  });
  document.querySelector("[data-tree-pane]")?.toggleAttribute("hidden", small && ui.pane !== "tree");
  document.querySelector("[data-editor-pane]")?.toggleAttribute("hidden", small && ui.pane !== "editor");
}

function updateHistoryControls() {
  const undo = document.querySelector("[data-undo]");
  const redo = document.querySelector("[data-redo]");
  if (undo) undo.disabled = ui.undoStack.length === 0;
  if (redo) redo.disabled = ui.redoStack.length === 0;
}

function pushUndoSnapshot(snapshot) {
  if (!snapshot || snapshot === snapshotWorkspace(state)) return;
  ui.undoStack.push(snapshot);
  if (ui.undoStack.length > 50) ui.undoStack.shift();
  ui.redoStack = [];
  updateHistoryControls();
}

function updateBatchBar() {
  const bar = document.querySelector("[data-batch-bar]");
  const toggle = document.querySelector("[data-batch-toggle]");
  const count = document.querySelector("[data-batch-count]");
  const selected = ui.batchIds.size;
  if (bar) bar.hidden = !ui.batchMode;
  if (toggle) toggle.setAttribute("aria-pressed", String(ui.batchMode));
  if (count) count.textContent = t("Selected items: {count}", { count: selected });
  for (const selector of ["[data-batch-move]", "[data-batch-delete]"]) {
    const button = document.querySelector(selector);
    if (button) button.disabled = selected < 2;
  }
  document.querySelectorAll("[data-batch-select]").forEach((checkbox) => {
    const item = getItem(state, checkbox.dataset.batchSelect);
    checkbox.hidden = !ui.batchMode;
    checkbox.checked = ui.batchIds.has(checkbox.dataset.batchSelect);
    checkbox.disabled = !ui.matchIds.has(checkbox.dataset.batchSelect) || (item && conflictsWithBatchSelection(item));
  });
}

function renderStatistics() {
  const host = document.querySelector("[data-statistics]");
  if (!host) return;
  const stats = workspaceStatistics(state, state.selectedRootId);
  host.textContent = `${t("Example sample records: {count}", { count: stats.sampleRecords })} · ${t("Model status: Not trained · example only")}`;
}

function renderIntegrity() {
  const host = document.querySelector("[data-integrity-result]");
  if (!host) return;
  const result = verifyWorkspaceIntegrity(state, state.selectedRootId);
  host.textContent = t("Integrity result: {valid} valid, {invalid} invalid.", {
    valid: result.validCount,
    invalid: result.invalidCount,
  });
}

function renderCompare() {
  const host = document.querySelector("[data-compare-result]");
  if (!host) return;
  host.hidden = !ui.compareOpen;
  if (!ui.compareOpen) return;
  host.replaceChildren();
  const tab = state.tabs.find((entry) => entry.id === state.activeTabId);
  const item = tab && getItem(state, tab.itemId);
  if (!tab || !item) {
    host.textContent = t("No unsaved changes to compare.");
    return;
  }
  const rows = compareTextLines(item.content, tab.draft);
  if (!rows.length) {
    host.textContent = t("No unsaved changes to compare.");
    return;
  }
  const heading = document.createElement("p");
  heading.textContent = `${t("Before")} / ${t("After")}`;
  const list = document.createElement("ol");
  rows.forEach((row) => {
    const line = document.createElement("li");
    line.dataset.changeType = row.type;
    const marker = document.createElement("strong");
    marker.textContent = `${t(row.type === "added" ? "Added line" : "Removed line")} ${row.line}: `;
    const text = document.createElement("code");
    text.textContent = row.text;
    line.append(marker, text);
    list.append(line);
  });
  host.append(heading, list);
}

function createBatchCheckbox(item) {
  const checkbox = document.createElement("input");
  checkbox.type = "checkbox";
  checkbox.className = "ld-batch-check";
  checkbox.dataset.batchSelect = item.id;
  checkbox.hidden = !ui.batchMode;
  checkbox.checked = ui.batchIds.has(item.id);
  checkbox.disabled = !ui.matchIds.has(item.id) || conflictsWithBatchSelection(item);
  checkbox.setAttribute("aria-label", `${t("Select items")}: ${item.name}`);
  return checkbox;
}

function markDraggable(element, item) {
  element.draggable = true;
  element.dataset.dragId = item.id;
}

function pathMatches(item, query) {
  const root = getRoot(state, item.rootId);
  return `${root?.name || ""} ${root?.path || ""} ${itemPath(state, item.id)}`.toLocaleLowerCase().includes(query);
}

function filterItems() {
  return filterWorkspaceItems(state, {
    query: ui.search,
    type: ui.type,
    scope: ui.scope,
    selectedRootId: state.selectedRootId,
  });
}

function visibleMatchingIds() {
  return [...ui.matchIds].filter((id) => {
    let item = getItem(state, id);
    while (item?.parentId) {
      if (ui.collapsed.has(item.parentId)) return false;
      item = getItem(state, item.parentId);
    }
    return true;
  });
}

function pruneBatchSelection() {
  const visible = new Set(visibleMatchingIds());
  for (const id of [...ui.batchIds]) if (!visible.has(id)) ui.batchIds.delete(id);
  if (!ui.batchIds.size) ui.batchRootId = null;
}

function conflictsWithBatchSelection(item) {
  for (const selectedId of ui.batchIds) {
    if (selectedId === item.id) continue;
    let parent = item.parentId ? getItem(state, item.parentId) : null;
    while (parent) {
      if (parent.id === selectedId) return true;
      parent = parent.parentId ? getItem(state, parent.parentId) : null;
    }
    if (item.kind === "folder" && descendantsOf(state, item.id).some((descendant) => descendant.id === selectedId)) return true;
  }
  return false;
}

function markSelected(element, id) {
  if (id === state.selectedId) element.setAttribute("aria-current", "true");
  else element.removeAttribute("aria-current");
}

function createKindMark(item) {
  const mark = document.createElement("span");
  mark.className = "ld-kind-mark";
  mark.setAttribute("aria-hidden", "true");
  mark.textContent = item.kind === "folder" ? "DIR" : item.format.toUpperCase();
  return mark;
}

function setTreeSelection(id, { open = false, focus = true } = {}) {
  const item = getItem(state, id);
  if (!item || item.deleted) return;
  state.selectedId = item.id;
  state.selectedRootId = item.rootId;
  ui.recycleSelection = null;
  if (open && ["json", "jsonl"].includes(item.format)) {
    rememberEditorPosition();
    const result = openFile(state, item.id);
    if (result.ok && isSmallScreen()) ui.pane = "editor";
  } else if (open && item.format === "zip") {
    state.activeTabId = null;
    ui.pane = "editor";
  }
  setStatus(item.format === "zip" ? "Learning ZIP" : "Open file");
  renderAll({ focusKey: focus ? (open && isSmallScreen() && ["json", "jsonl"].includes(item.format) ? "editor" : open && isSmallScreen() && item.format === "zip" ? "zip-preview" : `tree:${id}`) : null });
}

function buildItemNode(item, includeIds) {
  if (!includeIds.has(item.id)) return null;
  const li = document.createElement("li");
  li.className = "ld-tree-node";
  const row = document.createElement("div");
  row.className = "ld-tree-entry";
  const checkbox = createBatchCheckbox(item);
  if (item.kind === "folder") {
    const details = document.createElement("details");
    details.className = "ld-folder-node";
    details.open = !ui.collapsed.has(item.id);
    details.dataset.dropTarget = item.id;
    details.addEventListener("toggle", () => {
      if (details.open) ui.collapsed.delete(item.id);
      else ui.collapsed.add(item.id);
      pruneBatchSelection();
      updateBatchBar();
    });
    const summary = document.createElement("summary");
    summary.dataset.itemId = item.id;
    summary.dataset.dropTarget = item.id;
    summary.dataset.focusKey = `tree:${item.id}`;
    summary.setAttribute("aria-label", `${t("Folder tree")}: ${item.name}, ${itemPath(state, item.id)}`);
    markSelected(summary, item.id);
    summary.append(createKindMark(item));
    const label = document.createElement("span");
    label.className = "ld-item-label";
    label.textContent = item.name;
    summary.append(label);
    details.append(summary);
    const nested = document.createElement("ul");
    nested.className = "ld-nested-list";
    nested.setAttribute("role", "group");
    for (const child of organizeItems(childrenOf(state, item.id).filter((candidate) => includeIds.has(candidate.id)), ui.sort)) {
      const node = buildItemNode(child, includeIds);
      if (node) nested.append(node);
    }
    details.append(nested);
    row.append(checkbox, details);
    markDraggable(summary, item);
    li.append(row);
    return li;
  }

  const button = document.createElement("button");
  button.className = "ld-tree-item";
  button.type = "button";
  button.dataset.itemId = item.id;
  button.dataset.focusKey = `tree:${item.id}`;
  button.dataset.helpGuide = item.format === "zip" ? "export-learning-package" : "nav-data";
  button.dataset.helpAnchor = item.format === "zip" ? "control-details" : "data-diff";
  button.setAttribute("aria-label", `${item.name}, ${item.format.toUpperCase()}, ${itemPath(state, item.id)}`);
  markSelected(button, item.id);
  button.append(createKindMark(item));
  const label = document.createElement("span");
  label.className = "ld-item-label";
  label.textContent = item.name;
  button.append(label);
  const tab = state.tabs.find((entry) => entry.itemId === item.id);
  if (tab && isDirty(state, tab)) {
    const dirty = document.createElement("span");
    dirty.className = "ld-item-flag";
    dirty.textContent = ` · ${t("Unsaved")}`;
    button.append(dirty);
  }
  markDraggable(button, item);
  row.append(checkbox, button);
  li.append(row);
  return li;
}

function renderTree() {
  if (!treeHost) return;
  const scrollTop = treeHost.scrollTop;
  treeHost.replaceChildren();
  const { roots, included, matches } = filterItems();
  ui.matchIds = matches;
  pruneBatchSelection();
  let visibleCount = 0;
  for (const root of roots) {
    const itemIds = Array.from(included).filter((id) => getItem(state, id)?.rootId === root.id);
    const queryMatchesRoot = ui.search.trim() && `${root.name} ${root.path}`.toLocaleLowerCase().includes(ui.search.trim().toLocaleLowerCase());
    if (!itemIds.length && !queryMatchesRoot) continue;
    const group = document.createElement("section");
    group.className = "ld-root-group";
    group.dataset.rootId = root.id;
    const rootButton = document.createElement("button");
    rootButton.type = "button";
    rootButton.className = "ld-root-button";
    rootButton.dataset.rootId = root.id;
    rootButton.dataset.dropRoot = root.id;
    rootButton.dataset.focusKey = `root:${root.id}`;
    rootButton.setAttribute("aria-label", `${root.name}, ${root.path}`);
    if (state.selectedRootId === root.id && !state.selectedId) rootButton.setAttribute("aria-current", "true");
    rootButton.append(createKindMark({ kind: "folder" }));
    const rootName = document.createElement("span");
    rootName.className = "ld-item-label";
    rootName.textContent = root.name;
    rootButton.append(rootName);
    group.append(rootButton);
    const list = document.createElement("ul");
    list.className = "ld-nested-list ld-root-children";
    list.setAttribute("role", "group");
    for (const item of organizeItems(rootItems(state, root.id).filter((candidate) => included.has(candidate.id)), ui.sort)) {
      const node = buildItemNode(item, included);
      if (node) { list.append(node); visibleCount += 1; }
    }
    group.append(list);
    treeHost.append(group);
  }
  if (!visibleCount) {
    const empty = document.createElement("p");
    empty.className = "ld-tree-empty";
    empty.textContent = ui.search || ui.type !== "all" ? t("No items match.") : t("Select a file to edit.");
    treeHost.append(empty);
  }
  treeHost.scrollTop = scrollTop;
  const count = document.querySelector("[data-item-count]");
  if (count) count.textContent = String(visibleCount);
  renderRecycle();
  updateBatchBar();
}

function renderRecycle() {
  const host = document.querySelector("[data-recycle]");
  const count = document.querySelector("[data-recycle-count]");
  if (!host) return;
  host.replaceChildren();
  if (count) count.textContent = `(${state.recycle.length})`;
  if (!state.recycle.length) {
    const empty = document.createElement("p");
    empty.className = "ld-tree-empty";
    empty.textContent = t("Recycle bin is empty.");
    host.append(empty);
    return;
  }
  for (const id of state.recycle) {
    const item = getItem(state, id);
    if (!item) continue;
    const row = document.createElement("div");
    row.className = "ld-recycle-row";
    const select = document.createElement("button");
    select.type = "button";
    select.className = "ld-tree-item";
    select.dataset.recycleId = id;
    select.dataset.focusKey = `recycle:${id}`;
    select.dataset.helpGuide = "nav-data";
    select.dataset.helpAnchor = "data-recycle";
    select.setAttribute("aria-current", String(ui.recycleSelection === id));
    select.setAttribute("aria-label", `${item.name}, ${t("Recycle bin")}, ${itemPath(state, id)}`);
    select.append(createKindMark(item));
    const label = document.createElement("span");
    label.className = "ld-item-label";
    label.textContent = `${item.name} · ${itemPath(state, id)}`;
    select.append(label);
    const restore = document.createElement("button");
    restore.type = "button";
    restore.className = "ld-restore-row";
    restore.dataset.restoreId = id;
    restore.dataset.helpGuide = "nav-data";
    restore.dataset.helpAnchor = "data-recycle";
    restore.textContent = t("Restore");
    restore.setAttribute("aria-label", `${t("Restore selected item")}: ${item.name}`);
    row.append(select, restore);
    host.append(row);
  }
}

function rememberEditorPosition() {
  const active = state.tabs.find((tab) => tab.id === state.activeTabId);
  const textarea = editorHost?.querySelector("textarea");
  if (!active || !textarea) return;
  active.cursor = { start: textarea.selectionStart, end: textarea.selectionEnd, scrollTop: textarea.scrollTop };
}

function renderTabs() {
  if (!tabsHost) return;
  tabsHost.replaceChildren();
  for (const tab of state.tabs) {
    const item = getItem(state, tab.itemId);
    if (!item) continue;
    const root = getRoot(state, item.rootId);
    const wrap = document.createElement("div");
    wrap.className = "ld-tab";
    wrap.dataset.active = String(tab.id === state.activeTabId);
    const select = document.createElement("button");
    select.type = "button";
    select.className = "ld-tab-select";
    select.setAttribute("aria-pressed", String(tab.id === state.activeTabId));
    select.setAttribute("aria-controls", "ld-editor-panel");
    select.dataset.tabId = tab.id;
    select.dataset.focusKey = `tab:${tab.id}`;
    select.dataset.helpGuide = "nav-data";
    select.dataset.helpAnchor = "data-unsaved";
    const dirty = isDirty(state, tab);
    select.textContent = `${root?.name || ""} · ${item.name}${dirty ? ` · * ${t("Unsaved")}` : ""}`;
    select.title = itemPath(state, item.id);
    const close = document.createElement("button");
    close.type = "button";
    close.className = "ld-tab-close";
    close.dataset.closeTab = tab.id;
    close.dataset.focusKey = `close-tab:${tab.id}`;
    close.dataset.helpGuide = "nav-data";
    close.dataset.helpAnchor = "data-unsaved";
    close.setAttribute("aria-label", t("Close {name}", { name: `${root?.name || ""} · ${item.name}` }));
    close.textContent = "×";
    wrap.append(select, close);
    tabsHost.append(wrap);
  }
  const count = document.querySelector("[data-tab-count]");
  if (count) count.textContent = t("Open tabs: {count}", { count: state.tabs.length });
}

function renderValidation(tab, item) {
  const result = validateText(tab.draft, item.format);
  const dirty = isDirty(state, tab);
  const saveState = document.querySelector("[data-save-state]");
  if (saveState) {
    saveState.textContent = t(dirty || !result.valid ? "Unsaved" : "Saved");
    saveState.dataset.dirty = String(dirty || !result.valid);
  }
  const editorPath = document.querySelector("[data-editor-path]");
  if (editorPath) editorPath.textContent = itemPath(state, item.id);
  const textarea = editorHost?.querySelector("textarea");
  if (textarea) textarea.setAttribute("aria-invalid", String(!result.valid));
  validationRegion?.replaceChildren();
  if (!validationRegion) return result;
  validationRegion.dataset.invalid = String(!result.valid);
  const summary = document.createElement("p");
  if (item.format === "jsonl") {
    summary.textContent = result.valid ? t("JSONL is valid.") : t("JSONL: {count} malformed lines.", { count: result.errors.length });
  } else {
    summary.textContent = result.valid ? t("JSON is valid.") : t("Line {line}, column {column}: invalid JSON.", result.errors[0]);
  }
  validationRegion.append(summary);
  if (!result.valid && item.format === "jsonl") {
    const list = document.createElement("ul");
    for (const error of result.errors) {
      const line = document.createElement("li");
      line.textContent = t("Line {line}, column {column}: invalid JSON.", error);
      list.append(line);
    }
    validationRegion.append(list);
  }
  return result;
}

function renderEditor() {
  renderTabs();
  if (!editorHost) return;
  editorHost.replaceChildren();
  const selected = getItem(state, state.selectedId);
  const zipSelection = selected?.format === "zip" ? selected : null;
  const tab = state.tabs.find((entry) => entry.id === state.activeTabId);
  const item = tab && getItem(state, tab.itemId);
  if (tab && item && !zipSelection) {
    const lineNumbers = document.createElement("pre");
    lineNumbers.className = "ld-line-numbers";
    lineNumbers.dataset.lineNumbers = "";
    lineNumbers.setAttribute("aria-hidden", "true");
    const textarea = document.createElement("textarea");
    textarea.className = "ld-editor-text";
    textarea.dataset.focusKey = "editor";
    textarea.dataset.editorTab = tab.id;
    textarea.setAttribute("aria-label", t("JSON / JSONL editor"));
    textarea.setAttribute("aria-describedby", "ld-validation-region");
    textarea.setAttribute("spellcheck", "false");
    textarea.setAttribute("dir", "ltr");
    textarea.value = tab.draft;
    const renderLineNumbers = () => { lineNumbers.textContent = Array.from({ length: Math.max(1, textarea.value.split("\n").length) }, (_, index) => String(index + 1)).join("\n"); };
    renderLineNumbers();
    textarea.addEventListener("input", () => {
      const previous = snapshotWorkspace(state);
      setDraft(state, tab.id, textarea.value);
      pushUndoSnapshot(previous);
      renderLineNumbers();
      renderValidation(tab, item);
      renderTabs();
      renderTree();
      renderCompare();
    });
    textarea.addEventListener("scroll", () => { lineNumbers.scrollTop = textarea.scrollTop; });
    editorHost.append(lineNumbers, textarea);
    renderValidation(tab, item);
    requestAnimationFrame(() => {
      if (!textarea.isConnected || document.activeElement !== textarea) return;
      textarea.setSelectionRange(tab.cursor.start, tab.cursor.end);
      textarea.scrollTop = tab.cursor.scrollTop;
      lineNumbers.scrollTop = textarea.scrollTop;
    });
  } else {
    const selected = zipSelection || getItem(state, state.selectedId);
    if (selected?.format === "zip") {
      const preview = document.createElement("div");
      preview.className = "ld-package-preview";
      preview.tabIndex = 0;
      preview.dataset.focusKey = "zip-preview";
      const heading = document.createElement("p");
      heading.textContent = `${selected.name} · ${t("Learning ZIP")}`;
      const contents = document.createElement("ul");
      for (const name of ["manifest.json", "samples.json", "KNN model"]) {
        const line = document.createElement("li");
        const code = document.createElement("code");
        code.textContent = name;
        line.append(code);
        contents.append(line);
      }
      const note = document.createElement("p");
      note.textContent = t("The learning ZIP contains manifest.json, samples.json and the KNN model.");
      preview.append(heading, contents, note);
      editorHost.append(preview);
      validationRegion?.replaceChildren();
      const saveState = document.querySelector("[data-save-state]");
      if (saveState) { saveState.textContent = t("Preview only"); delete saveState.dataset.dirty; }
      const editorPath = document.querySelector("[data-editor-path]");
      if (editorPath) editorPath.textContent = itemPath(state, selected.id);
    } else {
      const empty = document.createElement("p");
      empty.className = "ld-empty-editor";
      empty.textContent = t("Select a file to edit.");
      editorHost.append(empty);
      validationRegion?.replaceChildren();
      const saveState = document.querySelector("[data-save-state]");
      if (saveState) { saveState.textContent = t("Saved"); delete saveState.dataset.dirty; }
      const editorPath = document.querySelector("[data-editor-path]");
      if (editorPath) editorPath.textContent = "";
    }
  }
}

function renderActivity() {
  const host = document.querySelector("[data-activity]");
  if (!host) return;
  host.replaceChildren();
  if (!ui.activity.length) {
    const empty = document.createElement("li");
    empty.className = "ld-activity-empty";
    empty.textContent = t("No recent activity.");
    host.append(empty);
    return;
  }
  for (const entry of ui.activity) {
    const li = document.createElement("li");
    li.textContent = `${t(entry.actionKey)}${entry.name ? ` · ${entry.name}` : ""}`;
    li.title = entry.path;
    host.append(li);
  }
}

function renderPath() {
  const root = getRoot(state, state.selectedRootId);
  const currentPath = document.querySelector("[data-current-path]");
  if (currentPath) {
    currentPath.textContent = root?.path || "";
    currentPath.title = root?.path || "";
    currentPath.setAttribute("aria-label", t("Workspace path: {path}", { path: root?.path || "" }));
  }
}

function renderAll({ focusKey = null, selection = null } = {}) {
  let focusedKey = focusKey;
  let savedSelection = selection;
  if (!focusedKey && document.activeElement?.dataset.focusKey) {
    focusedKey = document.activeElement.dataset.focusKey;
    if (document.activeElement instanceof HTMLTextAreaElement) {
      savedSelection = { start: document.activeElement.selectionStart, end: document.activeElement.selectionEnd };
    }
  }
  renderPath();
  renderTree();
  renderEditor();
  renderActivity();
  renderStatistics();
  renderIntegrity();
  renderCompare();
  updatePane();
  updateBatchBar();
  updateHistoryControls();
  if (ui.dialog && dialog?.open) renderDialog();
  if (ui.statusKey) setStatus(ui.statusKey, ui.statusParams);
  if (focusedKey) {
    const target = focusSelector(focusedKey);
    target?.focus({ preventScroll: true });
    if (target instanceof HTMLTextAreaElement && savedSelection) target.setSelectionRange(savedSelection.start, savedSelection.end);
  }
}

function appendDialogField(labelKey, control) {
  const label = document.createElement("label");
  label.append(document.createTextNode(t(labelKey)));
  control.dataset.focusKey = `dialog-field:${dialogFields.children.length}`;
  label.append(control);
  dialogFields.append(label);
  return control;
}

function addDialogAction(labelKey, callback, primary = false, guide = null) {
  const button = document.createElement("button");
  button.type = "button";
  button.textContent = t(labelKey);
  button.dataset.focusKey = `dialog-action:${dialogActions.children.length}`;
  if (!["Cancel", "Keep editing"].includes(labelKey)) button.dataset.historyAction = "";
  if (guide && !["Cancel", "Keep editing"].includes(labelKey)) {
    button.dataset.helpGuide = guide.route;
    button.dataset.helpAnchor = guide.anchor;
  }
  if (primary) button.dataset.primary = "true";
  button.addEventListener("click", () => {
    const before = snapshotWorkspace(state);
    callback();
    pushUndoSnapshot(before);
  });
  dialogActions.append(button);
  return button;
}

function openDialog(type, data = {}) {
  if (!dialog) return;
  ui.dialog = { type, data };
  renderDialog();
  if (!dialog.open) dialog.showModal();
  requestAnimationFrame(() => {
    const target = dialogFields.querySelector("input, select") || dialogActions.querySelector("button");
    target?.focus();
  });
}

function closeDialog({ restoreFocus = true } = {}) {
  if (!dialog?.open) return;
  dialog.close();
  ui.dialog = null;
  if (restoreFocus && ui.returnFocus?.isConnected) ui.returnFocus.focus({ preventScroll: true });
  ui.returnFocus = null;
}

function addTargetSelect(labelKey, options, selectedValue) {
  const select = document.createElement("select");
  for (const optionData of options) {
    const option = document.createElement("option");
    option.value = optionData.value;
    option.textContent = optionData.label;
    if (option.value === selectedValue) option.selected = true;
    select.append(option);
  }
  return appendDialogField(labelKey, select);
}

function dialogItemData() {
  return ui.dialog?.data?.itemId ? getItem(state, ui.dialog.data.itemId) : null;
}

function closeEditorTab(tabId, choice = "cancel") {
  const tab = state.tabs.find((entry) => entry.id === tabId);
  if (!tab) return;
  if (isDirty(state, tab) && choice === "cancel") {
    ui.returnFocus = document.activeElement;
    openDialog("close-tab", { tabId });
    return;
  }
  closeTab(state, tabId, choice);
  renderAll({ focusKey: state.activeTabId ? `tab:${state.activeTabId}` : "search" });
}

function beginDelete(item) {
  const affected = [item, ...descendantsOf(state, item.id)];
  const dirty = dirtyTabsIn(state, affected.map((entry) => entry.id));
  ui.returnFocus = document.activeElement;
  openDialog("delete", { itemId: item.id, dirtyTabIds: dirty.map((tab) => tab.id) });
}

function explainDraftFailure(tabs) {
  for (const tab of tabs) {
    if (!tab) continue;
    const item = getItem(state, tab.itemId);
    if (!item) continue;
    const result = validateText(tab.draft, item.format);
    if (result.valid) continue;
    const point = result.errors[0];
    const detail = t("Line {line}, column {column}: invalid JSON.", point);
    const count = item.format === "jsonl" ? t("JSONL: {count} malformed lines.", { count: result.errors.length }) + " " : "";
    dialogMessage.textContent = item.name + " · " + count + detail;
    dialogMessage.setAttribute("role", "alert");
    if (ui.dialog) ui.dialog.invalidDraft = { tabId: tab.id, itemId: item.id, point };
    if (!dialogActions.querySelector("[data-draft-return]")) {
      addDialogAction("Keep editing", returnToInvalidDraft).dataset.draftReturn = "";
    }
    return;
  }
  dialogMessage.textContent = t("File has unsaved edits. Save, discard or keep editing.");
}

function returnToInvalidDraft() {
  const invalid = ui.dialog?.invalidDraft;
  closeDialog({ restoreFocus: false });
  if (!invalid) return;
  const tab = state.tabs.find((entry) => entry.id === invalid.tabId);
  if (!tab || !openFile(state, invalid.itemId).ok) return;
  const lines = tab.draft.split("\n");
  const offset = lines.slice(0, invalid.point.line - 1).reduce((sum, line) => sum + line.length + 1, 0)
    + Math.max(0, invalid.point.column - 1);
  tab.cursor = { start: Math.min(offset, tab.draft.length), end: Math.min(offset, tab.draft.length), scrollTop: 0 };
  ui.pane = "editor";
  renderAll({ focusKey: "editor", selection: tab.cursor });
  // Native dialog focus restoration can run after close. Focus the visible editor last.
  requestAnimationFrame(() => {
    const editor = focusSelector("editor");
    if (ui.dialog || state.activeTabId !== tab.id || !editor?.isConnected) return;
    editor.focus({ preventScroll: true });
    editor.setSelectionRange(tab.cursor.start, tab.cursor.end);
    if (isSmallScreen()) editor.scrollIntoView({ block: "nearest" });
  });
}

function renderFolderImpact(ids) {
  const label = document.querySelector("[data-dialog-impact-label]");
  const list = document.querySelector("[data-dialog-impact]");
  if (!label || !list) return;
  label.hidden = true;
  list.hidden = true;
  list.replaceChildren();
  const contained = [...new Set(ids.flatMap((id) => {
    const item = getItem(state, id);
    return item?.kind === "folder" ? descendantsOf(state, id).filter((child) => !child.deleted) : [];
  }))];
  if (!contained.length) return;
  label.hidden = false;
  list.hidden = false;
  label.textContent = t("This action includes the selected folder and these contained sample items:");
  contained.forEach((item) => {
    const row = document.createElement("li");
    row.textContent = itemPath(state, item.id);
    list.append(row);
  });
}

function performDelete(choice = "save") {
  const item = dialogItemData();
  if (!item) return closeDialog();
  const dirtyIds = ui.dialog.data.dirtyTabIds || [];
  const dirtyTabs = state.tabs.filter((tab) => dirtyIds.includes(tab.id));
  if (dirtyTabs.length && !resolveDirtyTabs(state, dirtyTabs, choice)) { explainDraftFailure(dirtyTabs); return; }
  const result = softDeleteItem(state, item.id);
  if (!result.ok) {
    closeDialog();
    setStatus(result.reason === "dirty" ? "File has unsaved edits. Save, discard or keep editing." : "Select an item in the tree first.");
    return renderAll();
  }
  recordActivity("Move to recycle bin", item);
  closeDialog({ restoreFocus: false });
  setStatus("Moved to recycle bin");
  renderAll({ focusKey: "search" });
}

function batchAffectedIds(ids) {
  return [...new Set(ids.flatMap((id) => [id, ...descendantsOf(state, id).map((item) => item.id)]))];
}

function beginBatchMove() {
  if (ui.batchIds.size < 2) {
    setStatus("Select at least two items for batch actions.");
    return;
  }
  ui.returnFocus = document.activeElement;
  openDialog("batch-move", { ids: [...ui.batchIds], rootId: ui.batchRootId || state.selectedRootId });
}

function performBatchMove(choice, targetParentId) {
  const config = ui.dialog;
  if (!config) return;
  const previewState = JSON.parse(snapshotWorkspace(state));
  const preview = batchMoveItems(previewState, config.data.ids, targetParentId);
  if (!preview.ok) {
    dialogMessage.textContent = t(preview.reason === "conflict" ? "Name already exists in this folder." : preview.reason === "mixed-root" ? "Select items from one game root." : preview.reason === "parent-child" ? "Choose a folder or one of its contents, not both." : "Choose a destination folder.");
    return;
  }
  const dirty = state.tabs.filter((tab) => config.data.dirtyTabIds.includes(tab.id));
  if (dirty.length && !resolveDirtyTabs(state, dirty, choice)) {
    explainDraftFailure(dirty);
    return;
  }
  const result = batchMoveItems(state, config.data.ids, targetParentId);
  if (!result.ok) {
    dialogMessage.textContent = t(result.reason === "conflict" ? "Name already exists in this folder." : result.reason === "mixed-root" ? "Select items from one game root." : result.reason === "parent-child" ? "Choose a folder or one of its contents, not both." : "Choose a destination folder.");
    return;
  }
  result.items.forEach((item) => recordActivity("Move", item));
  const focusedId = result.items[0]?.id;
  ui.batchIds.clear();
  ui.batchRootId = null;
  closeDialog({ restoreFocus: false });
  setStatus("Move selected");
  renderAll({ focusKey: focusedId ? `tree:${focusedId}` : "search" });
}

function beginBatchDelete() {
  if (ui.batchIds.size < 2) {
    setStatus("Select at least two items for batch actions.");
    return;
  }
  const ids = [...ui.batchIds];
  const dirty = dirtyTabsIn(state, batchAffectedIds(ids));
  ui.returnFocus = document.activeElement;
  openDialog("batch-delete", { ids, dirtyTabIds: dirty.map((tab) => tab.id) });
}

function performBatchDelete(choice) {
  const config = ui.dialog;
  if (!config) return;
  const result = batchDeleteItems(state, config.data.ids, choice);
  if (!result.ok) {
    if (result.reason === "dirty" && choice === "save") {
      explainDraftFailure(result.tabs || []);
      return;
    }
    dialogMessage.textContent = t(result.reason === "dirty" ? "File has unsaved edits. Save, discard or keep editing." : result.reason === "mixed-root" ? "Select items from one game root." : result.reason === "parent-child" ? "Choose a folder or one of its contents, not both." : "Select at least one item.");
    return;
  }
  result.items.forEach((item) => recordActivity("Move to recycle bin", item));
  ui.batchIds.clear();
  ui.batchRootId = null;
  closeDialog({ restoreFocus: false });
  setStatus("Moved to recycle bin");
  renderAll({ focusKey: "search" });
}

function continueNavigation(choice) {
  const href = ui.dialog?.data?.href;
  if (!href) return closeDialog();
  const dirty = state.tabs.filter((tab) => isDirty(state, tab));
  if (dirty.length && choice !== "keep" && !resolveDirtyTabs(state, dirty, choice)) {
    explainDraftFailure(dirty);
    return;
  }
  if (choice === "keep") return closeDialog();
  closeDialog({ restoreFocus: false });
  window.location.assign(href);
}

function beginPackageLoad() {
  const root = getRoot(state, state.selectedRootId);
  if (!root) {
    setStatus("Select an item in the tree first.");
    return;
  }
  const validation = validateBuiltInLearningPackage();
  if (!validation.valid) {
    setStatus("No items match.");
    return;
  }
  const targetIds = packageReplacementTargets(state, root.id).flatMap((item) => [item, ...descendantsOf(state, item.id)]).map((item) => item.id);
  const dirtyTabs = dirtyTabsIn(state, targetIds);
  ui.returnFocus = document.activeElement;
  openDialog("load-package", { rootId: root.id, dirtyTabIds: dirtyTabs.map((tab) => tab.id), validation });
}

function performPackageLoad(choice = "save") {
  const config = ui.dialog;
  const dirtyTabs = state.tabs.filter((tab) => (config?.data.dirtyTabIds || []).includes(tab.id));
  if (dirtyTabs.length && !resolveDirtyTabs(state, dirtyTabs, choice)) {
    explainDraftFailure(dirtyTabs);
    return;
  }
  const result = loadBuiltInLearningPackage(state, config?.data.rootId || state.selectedRootId);
  if (!result.ok) {
    if (result.reason === "dirty") {
      dialogMessage.textContent = t("File has unsaved edits. Save, discard or keep editing.");
      return;
    }
    closeDialog();
    setStatus("Select an item in the tree first.");
    renderAll();
    return;
  }
  recordActivity("Load sample ZIP", result.archive);
  closeDialog({ restoreFocus: false });
  ui.pane = "editor";
  setStatus("Learning ZIP");
  renderAll({ focusKey: "zip-preview" });
}

function renderDialog() {
  if (!ui.dialog || !dialogTitle || !dialogMessage) return;
  dialogFields.replaceChildren();
  dialogActions.replaceChildren();
  const config = ui.dialog;
  dialogMessage.removeAttribute("role");
  const item = dialogItemData();
  const itemName = item?.name || "";
  renderFolderImpact(config.data.ids || (config.data.itemId ? [config.data.itemId] : []));
  const closeWith = (key) => {
    const button = addDialogAction(key, () => {
      if (key === "Keep editing" && config.invalidDraft) returnToInvalidDraft();
      else closeDialog();
    }, key === "Create");
    if (key === "Keep editing") button.dataset.draftReturn = "";
    return button;
  };

  if (config.type === "batch-move") {
    dialogTitle.textContent = t("Move selected");
    dialogMessage.textContent = t("Only checked items are included in batch actions.");
    const selected = config.data.ids.map((id) => getItem(state, id)).filter(Boolean);
    const rootId = config.data.rootId;
    config.data.dirtyTabIds = dirtyTabsIn(state, batchAffectedIds(config.data.ids)).map((tab) => tab.id);
    const options = [];
    const root = getRoot(state, rootId);
    if (root) options.push({ value: root.id, label: root.path });
    const selectedFolders = selected.filter((entry) => entry.kind === "folder");
    for (const candidate of activeItems(state).filter((entry) => entry.kind === "folder" && entry.rootId === rootId)) {
      if (selected.some((entry) => entry.id === candidate.id)) continue;
      if (selectedFolders.some((folderItem) => descendantsOf(state, folderItem.id).some((child) => child.id === candidate.id))) continue;
      options.push({ value: candidate.id, label: itemPath(state, candidate.id) });
    }
    const target = addTargetSelect("Move to", options, rootId);
    const dirty = config.data.dirtyTabIds.length > 0;
    if (dirty) {
      dialogMessage.textContent = t("File has unsaved edits. Save, discard or keep editing.");
      addDialogAction("Save drafts and continue", () => performBatchMove("save", target.value), true, { route: "nav-data", anchor: "data-drag-drop" });
      addDialogAction("Discard drafts and continue", () => performBatchMove("discard", target.value), false, { route: "nav-data", anchor: "data-drag-drop" });
      closeWith("Keep editing");
    } else {
      addDialogAction("Move selected", () => performBatchMove("save", target.value), true, { route: "nav-data", anchor: "data-drag-drop" });
      closeWith("Cancel");
    }
    return;
  }

  if (config.type === "batch-delete") {
    const dirty = config.data.dirtyTabIds.length > 0;
    dialogTitle.textContent = t("Batch actions");
    dialogMessage.textContent = dirty
      ? t("File has unsaved edits. Save, discard or keep editing.")
      : `${t("Delete selected")}: ${config.data.ids.length}`;
    if (dirty) {
      addDialogAction("Save drafts and continue", () => performBatchDelete("save"), true, { route: "nav-data", anchor: "data-batch" });
      addDialogAction("Discard drafts and continue", () => performBatchDelete("discard"), false, { route: "nav-data", anchor: "data-batch" });
      closeWith("Keep editing");
    } else {
      addDialogAction("Delete selected", () => performBatchDelete("save"), true, { route: "nav-data", anchor: "data-batch" });
      closeWith("Cancel");
    }
    return;
  }

  if (config.type === "leave-dirty") {
    dialogTitle.textContent = t("Leave this preview?");
    dialogMessage.textContent = t("Unsaved drafts will be lost if you leave. Save, discard, or keep editing.");
    addDialogAction("Save drafts and continue", () => continueNavigation("save"), true, { route: "nav-data", anchor: "data-unsaved" });
    addDialogAction("Discard drafts and continue", () => continueNavigation("discard"), false, { route: "nav-data", anchor: "data-unsaved" });
    closeWith("Keep editing");
    return;
  }

  if (config.type === "context") {
    dialogTitle.textContent = t("Workspace actions");
    dialogMessage.textContent = item ? `${item.name} · ${itemPath(state, item.id)}` : "";
    for (const action of ["rename", "move", "delete"]) {
      const label = t(action[0].toUpperCase() + action.slice(1));
      const anchor = action === "delete" ? "data-recycle" : action === "move" ? "data-drag-drop" : "data-diff";
      addDialogAction(label, () => { closeDialog({ restoreFocus: false }); handleAction(action); }, false, { route: "nav-data", anchor });
    }
    addDialogAction("Cancel", () => closeDialog());
    return;
  }

  if (config.type === "create-file" || config.type === "create-folder" || config.type === "rename") {
    const isRename = config.type === "rename";
    const isFolder = config.type === "create-folder";
    dialogTitle.textContent = t(isRename ? "Rename" : isFolder ? "New folder" : "New file");
    dialogMessage.textContent = isRename && item ? itemPath(state, item.id) : "";
    const nameInput = document.createElement("input");
    nameInput.type = "text";
    nameInput.autocomplete = "off";
    nameInput.maxLength = 120;
    nameInput.value = isRename ? item?.name || "" : "";
    nameInput.dataset.dialogName = "";
    appendDialogField("Item name", nameInput);
    if (!isRename && !isFolder) {
      const format = document.createElement("select");
      for (const [value, label] of [["json", "JSON"], ["jsonl", "JSONL"]]) {
        const option = document.createElement("option");
        option.value = value;
        option.textContent = label;
        format.append(option);
      }
      appendDialogField("File type", format);
      config.data.formatSelect = format;
    }
    const createAnchor = isRename ? "data-diff" : isFolder ? "data-drag-drop" : "data-diff";
    addDialogAction("Create", () => {
      const name = nameInput.value;
      const result = isRename
        ? renameItem(state, config.data.itemId, name)
        : createItem(state, { ...selectedParent(), name, kind: isFolder ? "folder" : "file", format: config.data.formatSelect?.value || "json" });
      if (!result.ok) {
        dialogMessage.textContent = t(result.reason === "conflict" ? "Name already exists in this folder." : "Item name");
        nameInput.focus();
        return;
      }
      const created = result.item;
      recordActivity(isRename ? "Rename" : isFolder ? "New folder" : "New file", created);
      if (created.kind === "file" && ["json", "jsonl"].includes(created.format)) openFile(state, created.id);
      if (isSmallScreen()) ui.pane = created.kind === "file" ? "editor" : "tree";
      closeDialog({ restoreFocus: false });
      setStatus(isRename ? "Rename" : "Create");
      renderAll({ focusKey: created.kind === "file" ? "editor" : `tree:${created.id}` });
    }, true, { route: "nav-data", anchor: createAnchor });
    closeWith("Cancel");
    return;
  }

  if (config.type === "move") {
    dialogTitle.textContent = t("Move");
    dialogMessage.textContent = item ? itemPath(state, item.id) : "";
    const options = [];
    for (const root of state.roots) options.push({ value: root.id, label: root.path });
    for (const candidate of activeItems(state).filter((entry) => entry.kind === "folder" && entry.id !== item?.id)) {
      if (item?.kind === "folder" && descendantsOf(state, item.id).some((child) => child.id === candidate.id)) continue;
      options.push({ value: candidate.id, label: itemPath(state, candidate.id) });
    }
    const target = addTargetSelect("Move to", options, item?.parentId || item?.rootId || state.selectedRootId);
    addDialogAction("Move", () => {
      const result = moveItem(state, config.data.itemId, target.value);
      if (!result.ok) {
        dialogMessage.textContent = t(result.reason === "conflict" ? "Name already exists in this folder." : "Choose a destination folder.");
        return;
      }
      recordActivity("Move", result.item);
      closeDialog({ restoreFocus: false });
      setStatus("Move");
      renderAll({ focusKey: `tree:${result.item.id}` });
    }, true, { route: "nav-data", anchor: "data-drag-drop" });
    closeWith("Cancel");
    return;
  }

  if (config.type === "delete") {
    const hasDirty = Boolean(config.data.dirtyTabIds?.length);
    dialogTitle.textContent = t("Confirm deletion");
    dialogMessage.textContent = `${t("Move to recycle bin")}: ${itemName}?`;
    if (hasDirty) {
      addDialogAction("Save and delete", () => performDelete("save"), true, { route: "nav-data", anchor: "data-recycle" });
      addDialogAction("Discard edits", () => performDelete("discard"), false, { route: "nav-data", anchor: "data-recycle" });
    } else {
      addDialogAction("Move to recycle bin", () => performDelete("save"), true, { route: "nav-data", anchor: "data-recycle" });
    }
    closeWith("Cancel");
    return;
  }

  if (config.type === "close-tab") {
    const tab = state.tabs.find((entry) => entry.id === config.data.tabId);
    const tabItem = tab && getItem(state, tab.itemId);
    dialogTitle.textContent = t("Unsaved");
    dialogMessage.textContent = `${t("File has unsaved edits. Save, discard or keep editing.")} ${tabItem?.name || ""}`;
    addDialogAction("Save and close", () => {
      if (!closeTab(state, config.data.tabId, "save").ok) {
        explainDraftFailure([tab]);
        return;
      }
      closeDialog({ restoreFocus: false });
      setStatus("Saved");
      renderAll({ focusKey: state.activeTabId ? `tab:${state.activeTabId}` : "search" });
    }, true, { route: "nav-data", anchor: "data-unsaved" });
    addDialogAction("Discard edits", () => {
      closeTab(state, config.data.tabId, "discard");
      closeDialog({ restoreFocus: false });
      setStatus("Discard edits");
      renderAll({ focusKey: state.activeTabId ? `tab:${state.activeTabId}` : "search" });
    }, false, { route: "nav-data", anchor: "data-unsaved" });
    closeWith("Keep editing");
    return;
  }

  if (config.type === "restore") {
    dialogTitle.textContent = t("Restore selected item");
    dialogMessage.textContent = itemName;
    addDialogAction("Restore", () => {
      const result = restoreItem(state, config.data.itemId);
      if (!result.ok) {
        dialogMessage.textContent = t(result.reason === "conflict" ? "Name already exists in this folder." : "Select an item in the tree first.");
        return;
      }
      recordActivity("Restore", result.item);
      closeDialog({ restoreFocus: false });
      setStatus("Restore");
      renderAll({ focusKey: `tree:${result.item.id}` });
    }, true, { route: "nav-data", anchor: "data-recycle" });
    closeWith("Cancel");
    return;
  }

  if (config.type === "import") {
    dialogTitle.textContent = t("Import sample");
    dialogMessage.textContent = t("Copy a built-in example into this page's memory.");
    const sampleOptions = [
      { value: "actions", label: "actions.jsonl · JSONL" },
      { value: "manifest", label: "manifest.json · JSON" },
      { value: "folder", label: "Example learning folder" },
    ];
    const sample = addTargetSelect("Choose a sample to copy", sampleOptions, "actions");
    addDialogAction("Add example files", () => {
      const target = selectedParent();
      const result = importSample(state, { ...target, sample: sample.value });
      if (!result.ok) {
        dialogMessage.textContent = t(result.reason === "conflict" ? "Name already exists in this folder." : "Choose a sample to copy");
        return;
      }
      recordActivity("Import sample", result.item);
      if (result.item.kind === "file") openFile(state, result.item.id);
      if (isSmallScreen()) ui.pane = result.item.kind === "file" ? "editor" : "tree";
      closeDialog({ restoreFocus: false });
      setStatus("Import sample");
      renderAll({ focusKey: result.item.kind === "file" ? "editor" : `tree:${result.item.id}` });
    }, true, { route: "load-learning-package", anchor: "control-details" });
    closeWith("Cancel");
    return;
  }

  if (config.type === "load-package") {
    const hasDirty = Boolean(config.data.dirtyTabIds?.length);
    dialogTitle.textContent = t("Load sample ZIP");
    dialogMessage.textContent = t("The built-in sample manifest and data passed validation. Loading replaces only this root’s sample learning data.");
    if (hasDirty) {
      addDialogAction("Save and load", () => performPackageLoad("save"), true, { route: "load-learning-package", anchor: "control-details" });
      addDialogAction("Discard edits", () => performPackageLoad("discard"), false, { route: "load-learning-package", anchor: "control-details" });
    } else {
      addDialogAction("Load sample ZIP", () => performPackageLoad("save"), true, { route: "load-learning-package", anchor: "control-details" });
    }
    closeWith("Cancel");
    return;
  }

  if (config.type === "add-root") {
    dialogTitle.textContent = t("Add sample game");
    dialogMessage.textContent = t("Open a built-in example");
    const available = availableRootTemplates(state);
    const options = available.map((root) => ({ value: root.id, label: `${root.name} · ${root.path}` }));
    if (!options.length) {
      dialogMessage.textContent = t("No items match.");
      closeWith("Cancel");
      return;
    }
    const choice = addTargetSelect("Select game", options, options[0].value);
    addDialogAction("Add sample game", () => {
      const result = addSampleRoot(state, choice.value);
      if (!result.ok) { dialogMessage.textContent = t("No items match."); return; }
      recordActivity("Add sample game", result.root);
      closeDialog({ restoreFocus: false });
      setStatus("Add sample game");
      renderAll({ focusKey: `root:${result.root.id}` });
    }, true, { route: "nav-data", anchor: "data-statistics" });
    closeWith("Cancel");
    return;
  }
}

function handleAction(action) {
  if (action === "restore") {
    if (!ui.recycleSelection) {
      setStatus("Select an item in the tree first.");
      return;
    }
    const item = getItem(state, ui.recycleSelection);
    ui.returnFocus = document.activeElement;
    openDialog("restore", { itemId: item?.id });
    return;
  }
  const item = getItem(state, state.selectedId);
  if (!item || item.deleted) {
    setStatus("Select an item in the tree first.");
    return;
  }
  if (action === "rename" || action === "move") {
    ui.returnFocus = document.activeElement;
    openDialog(action, { itemId: item.id });
  } else if (action === "delete") {
    beginDelete(item);
  }
}

function updateExportPreview() {
  const result = document.querySelector("[data-export-result]");
  if (!result) return;
  result.replaceChildren();
  const outputs = exportPreview({
    learningZip: document.querySelector("[data-export-package]")?.checked ?? false,
    operationLog: document.querySelector("[data-export-log]")?.checked ?? false,
  });
  if (!outputs.length) {
    const empty = document.createElement("p");
    empty.textContent = t("No items match.");
    result.append(empty);
    setStatus("No items match.");
    return;
  }
  const list = document.createElement("ul");
  for (const output of outputs) {
    const line = document.createElement("li");
    const filename = document.createElement("code");
    filename.textContent = output.name;
    line.append(filename, document.createTextNode(` · ${t(output.format)}${output.contains.length ? `: ${output.contains.join(", ")}` : ""}`));
    list.append(line);
  }
  const boundary = document.createElement("p");
  boundary.textContent = t("This is a visual demonstration only. No file is created by this button.");
  result.append(list, boundary);
  recordActivity("Export preview", null);
  renderActivity();
  setStatus("Export preview");
}

function organizeCurrent() {
  ui.sort = ui.sort === "name" ? "recent" : "name";
  if (sortSelect) sortSelect.value = ui.sort;
  renderTree();
  setStatus(ui.sort === "name" ? "Sort alphabetically" : "Recently changed");
}

document.querySelectorAll("[data-pane]").forEach((button) => button.addEventListener("click", () => {
  rememberEditorPosition();
  ui.pane = button.dataset.pane;
  updatePane();
}));

document.querySelector("[data-batch-toggle]")?.addEventListener("click", (event) => {
  ui.batchMode = !ui.batchMode;
  if (!ui.batchMode) { ui.batchIds.clear(); ui.batchRootId = null; }
  renderTree();
  updateBatchBar();
  event.currentTarget.focus({ preventScroll: true });
});

document.querySelector("[data-batch-all]")?.addEventListener("click", () => {
  ui.batchIds.clear();
  ui.batchRootId = null;
  const rootId = state.selectedRootId;
  const visibleIds = visibleMatchingIds();
  for (const id of visibleIds) {
    const item = getItem(state, id);
    const emptyFolder = item?.kind === "folder" && childrenOf(state, item.id).length === 0;
    if (item?.rootId === rootId && !item.deleted && (item.kind === "file" || emptyFolder)) ui.batchIds.add(item.id);
  }
  ui.batchRootId = ui.batchIds.size ? rootId : null;
  renderTree();
  updateBatchBar();
  treeHost?.querySelector("[data-batch-select]:checked")?.focus({ preventScroll: true });
});

document.querySelector("[data-batch-clear]")?.addEventListener("click", () => {
  ui.batchIds.clear();
  ui.batchRootId = null;
  renderTree();
  updateBatchBar();
  document.querySelector("[data-batch-toggle]")?.focus({ preventScroll: true });
});

document.querySelector("[data-batch-move]")?.addEventListener("click", beginBatchMove);
document.querySelector("[data-batch-delete]")?.addEventListener("click", beginBatchDelete);
document.querySelector("[data-verify]")?.addEventListener("click", () => {
  renderIntegrity();
  setStatus("Verify sample data");
  document.querySelector("[data-integrity-result]")?.focus({ preventScroll: true });
});
document.querySelector("[data-undo]")?.addEventListener("click", () => {
  const previous = ui.undoStack.pop();
  if (!previous) return;
  ui.redoStack.push(snapshotWorkspace(state));
  restoreWorkspace(state, previous);
  ui.batchIds.clear();
  ui.batchRootId = null;
  setStatus("Undo");
  renderAll({ focusKey: "editor" });
});
document.querySelector("[data-redo]")?.addEventListener("click", () => {
  const next = ui.redoStack.pop();
  if (!next) return;
  ui.undoStack.push(snapshotWorkspace(state));
  restoreWorkspace(state, next);
  ui.batchIds.clear();
  ui.batchRootId = null;
  setStatus("Redo");
  renderAll({ focusKey: "editor" });
});
document.querySelector("[data-compare]")?.addEventListener("click", () => {
  ui.compareOpen = true;
  renderCompare();
  document.querySelector("[data-compare-result]")?.focus({ preventScroll: true });
});

document.addEventListener("click", (event) => {
  if (!(event.target instanceof Element)) return;
  const link = event.target.closest("a[href]");
  if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || link.target && link.target !== "_self") return;
  let destination;
  try { destination = new URL(link.href, window.location.href); } catch { return; }
  if (destination.origin !== window.location.origin || destination.href === window.location.href) return;
  if (!state.tabs.some((tab) => isDirty(state, tab))) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  ui.returnFocus = link;
  openDialog("leave-dirty", { href: destination.href });
}, true);

window.addEventListener("shadowplayer:beforenavigate", (event) => {
  if (!state.tabs.some((tab) => isDirty(state, tab))) return;
  event.preventDefault();
  ui.returnFocus = document.activeElement;
  openDialog("leave-dirty", { href: event.detail?.url || "" });
});

treeHost?.addEventListener("click", (event) => {
  const rootButton = event.target.closest("[data-root-id]");
  if (rootButton && rootButton.classList.contains("ld-root-button")) {
    state.selectedRootId = rootButton.dataset.rootId;
    state.selectedId = null;
    setStatus("Current root");
    return renderAll({ focusKey: `root:${state.selectedRootId}` });
  }
  const target = event.target.closest("[data-item-id]");
  if (target) {
    const item = getItem(state, target.dataset.itemId);
    if (item?.kind === "folder") {
      state.selectedId = item.id;
      state.selectedRootId = item.rootId;
      ui.recycleSelection = null;
      treeHost.querySelectorAll("[aria-current]").forEach((element) => element.removeAttribute("aria-current"));
      target.setAttribute("aria-current", "true");
      setStatus("Select a file to edit.");
      renderPath();
      renderStatistics();
      renderIntegrity();
      return;
    }
    if (item?.kind === "file") setTreeSelection(item.id, { open: true });
  }
});

treeHost?.addEventListener("change", (event) => {
  const checkbox = event.target.closest("[data-batch-select]");
  if (!checkbox) return;
  const item = getItem(state, checkbox.dataset.batchSelect);
  if (!item) return;
  if (checkbox.checked && ui.batchRootId && ui.batchRootId !== item.rootId) {
    checkbox.checked = false;
    setStatus("Select items from one game root.");
    return;
  }
  if (checkbox.checked) {
    if (conflictsWithBatchSelection(item)) {
      checkbox.checked = false;
      setStatus("Choose a folder or one of its contents, not both.");
      return;
    }
    ui.batchRootId = item.rootId;
    ui.batchIds.add(item.id);
  } else {
    ui.batchIds.delete(item.id);
    if (!ui.batchIds.size) ui.batchRootId = null;
  }
  updateBatchBar();
});

treeHost?.addEventListener("dragstart", (event) => {
  const source = event.target.closest("[data-drag-id]");
  if (!source || !event.dataTransfer) return;
  event.dataTransfer.setData("application/x-shadowplayer-example-id", source.dataset.dragId);
  event.dataTransfer.effectAllowed = "move";
});

treeHost?.addEventListener("dragover", (event) => {
  event.preventDefault();
  const internal = event.dataTransfer && Array.from(event.dataTransfer.types || []).includes("application/x-shadowplayer-example-id");
  if (event.dataTransfer) event.dataTransfer.dropEffect = internal && event.target.closest("[data-drop-target], [data-drop-root]") ? "move" : "none";
});

treeHost?.addEventListener("drop", (event) => {
  const sourceId = event.dataTransfer?.getData("application/x-shadowplayer-example-id");
  const source = sourceId && getItem(state, sourceId);
  const target = event.target.closest("[data-drop-target], [data-drop-root]");
  if (!treeHost.contains(event.target)) return;
  event.preventDefault();
  if (!source || !target) {
    setStatus("Files dropped from outside this page are ignored.");
    return;
  }
  const destinationId = target.dataset.dropTarget || target.dataset.dropRoot;
  const ids = ui.batchIds.has(source.id) ? [...ui.batchIds] : [source.id];
  const before = snapshotWorkspace(state);
  const result = batchMoveItems(state, ids, destinationId);
  if (!result.ok) {
    setStatus(result.reason === "conflict" ? "Name already exists in this folder." : result.reason === "mixed-root" ? "Select items from one game root." : "Choose a destination folder.");
    return;
  }
  pushUndoSnapshot(before);
  result.items.forEach((item) => recordActivity("Move", item));
  ui.batchIds.clear();
  ui.batchRootId = null;
  setStatus("Move selected");
  renderAll({ focusKey: `tree:${result.items[0]?.id || source.id}` });
});

document.addEventListener("dragover", (event) => {
  const types = Array.from(event.dataTransfer?.types || []);
  if (!types.includes("Files")) return;
  event.preventDefault();
  if (event.dataTransfer) event.dataTransfer.dropEffect = "none";
});

document.addEventListener("drop", (event) => {
  const types = Array.from(event.dataTransfer?.types || []);
  if (!types.includes("Files")) return;
  event.preventDefault();
  if (!treeHost?.contains(event.target)) setStatus("Files dropped from outside this page are ignored.");
});

treeHost?.addEventListener("contextmenu", (event) => {
  const target = event.target.closest("[data-item-id]");
  if (!target) return;
  const item = getItem(state, target.dataset.itemId);
  if (!item) return;
  event.preventDefault();
  state.selectedId = item.id;
  state.selectedRootId = item.rootId;
  ui.returnFocus = target;
  openDialog("context", { itemId: item.id });
});

document.querySelector("[data-recycle]")?.addEventListener("click", (event) => {
  const restoreButton = event.target.closest("[data-restore-id]");
  if (restoreButton) {
    ui.recycleSelection = restoreButton.dataset.restoreId;
    handleAction("restore");
    return;
  }
  const itemButton = event.target.closest("[data-recycle-id]");
  if (itemButton) {
    ui.recycleSelection = itemButton.dataset.recycleId;
    renderRecycle();
  }
});

tabsHost?.addEventListener("click", (event) => {
  const close = event.target.closest("[data-close-tab]");
  if (close) {
    rememberEditorPosition();
    closeEditorTab(close.dataset.closeTab);
    return;
  }
  const select = event.target.closest("[data-tab-id]");
  if (select) {
    rememberEditorPosition();
    state.activeTabId = select.dataset.tabId;
    const tab = state.tabs.find((entry) => entry.id === state.activeTabId);
    const item = tab && getItem(state, tab.itemId);
    if (item) { state.selectedId = item.id; state.selectedRootId = item.rootId; }
    ui.pane = "editor";
    renderAll({ focusKey: `tab:${state.activeTabId}` });
  }
});

document.querySelector("[data-create='file']")?.addEventListener("click", () => { ui.returnFocus = document.activeElement; openDialog("create-file"); });
document.querySelector("[data-create='folder']")?.addEventListener("click", () => { ui.returnFocus = document.activeElement; openDialog("create-folder"); });
document.querySelector("[data-save]")?.addEventListener("click", () => {
  rememberEditorPosition();
  const tab = state.tabs.find((entry) => entry.id === state.activeTabId);
  const before = snapshotWorkspace(state);
  const item = tab && getItem(state, tab.itemId);
  if (!tab || !item) { setStatus("Select an item in the tree first."); return; }
  const validation = validateText(tab.draft, item.format);
  if (!validation.valid) {
    if (item.format === "jsonl") setStatus("JSONL: {count} malformed lines.", { count: validation.errors.length });
    else setStatus("Line {line}, column {column}: invalid JSON.", validation.errors[0]);
    renderValidation(tab, item);
    return;
  }
  if (!saveTab(state, tab.id)) return;
  pushUndoSnapshot(before);
  recordActivity("Save", item);
  setStatus("Saved");
  renderAll({ focusKey: "editor" });
});
document.querySelector("[data-import]")?.addEventListener("click", () => { ui.returnFocus = document.activeElement; openDialog("import"); });
document.querySelector("[data-load-package]")?.addEventListener("click", beginPackageLoad);
document.querySelector("[data-export]")?.addEventListener("click", () => {
  updateExportPreview();
  document.querySelector("[data-export-heading]")?.scrollIntoView({ block: "nearest" });
  document.querySelector("[data-export-preview]")?.focus();
});
document.querySelector("[data-export-preview]")?.addEventListener("click", updateExportPreview);
document.querySelector("[data-add-root]")?.addEventListener("click", () => { ui.returnFocus = document.activeElement; openDialog("add-root"); });
document.querySelector("[data-organize]")?.addEventListener("click", () => {
  organizeCurrent();
  document.querySelector(".ld-actions-menu")?.removeAttribute("open");
});
document.querySelectorAll("[data-action]").forEach((button) => button.addEventListener("click", () => {
  document.querySelector(".ld-actions-menu")?.removeAttribute("open");
  handleAction(button.dataset.action);
}));

searchInput?.addEventListener("input", () => {
  ui.search = searchInput.value;
  renderTree();
});
searchScope?.addEventListener("change", () => { ui.scope = searchScope.value; renderTree(); });
typeFilter?.addEventListener("change", () => { ui.type = typeFilter.value; renderTree(); });
sortSelect?.addEventListener("change", () => { ui.sort = sortSelect.value; renderTree(); });
treeWidthControl?.addEventListener("input", () => {
  const width = Number(treeWidthControl.value);
  if (!Number.isFinite(width)) return;
  splitWorkspace?.style.setProperty("--ld-tree-width", `${width}%`);
  if (treeWidthOutput) treeWidthOutput.textContent = `${width}%`;
});

dialog?.addEventListener("cancel", (event) => {
  event.preventDefault();
  closeDialog();
});
dialog?.addEventListener("click", (event) => {
  if (event.target === dialog) closeDialog();
});
dialog?.querySelector("[data-dialog-form]")?.addEventListener("submit", (event) => event.preventDefault());

window.addEventListener("beforeunload", (event) => {
  if (!state.tabs.some((tab) => isDirty(state, tab))) return;
  event.preventDefault();
  event.returnValue = "";
});

window.addEventListener("shadowplayer:localechange", () => {
  renderAll({ focusKey: document.activeElement?.dataset.focusKey || null });
});

window.matchMedia?.("(max-width: 760px)").addEventListener?.("change", updatePane);
treeWidthControl?.dispatchEvent(new Event("input", { bubbles: true }));
setStatus("Select a file to edit.");
renderAll();
