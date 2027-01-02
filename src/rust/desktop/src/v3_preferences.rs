//! Session and opt-in local preferences. OpenAI-Codex_SC02
//! Saved revisions are append-only. No credentials or game paths are stored here.

use crate::{Desk, DeskWindow, HomeLayoutState, PreferencesState};
use super::game_identity;
use serde::{Deserialize, Serialize};
use slint::{ComponentHandle, ModelRc, VecModel};
use std::collections::BTreeMap;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::{Component, Path, PathBuf};

#[path = "v3_lang_shell.rs"]
pub(super) mod v3_lang_shell;
#[path = "v3_lang_settings.rs"]
mod v3_lang_settings;
#[path = "v3_lang_evaluation.rs"]
pub(super) mod v3_lang_evaluation;
#[path = "v3_lang_monitor.rs"]
mod v3_lang_monitor;
#[path = "v3_lang_data.rs"]
pub(super) mod v3_lang_data;

fn locale_text(locale: i32, english: &str) -> String {
    let entry = [
        v3_lang_shell::lookup(english),
        v3_lang_settings::lookup(english),
        v3_lang_evaluation::lookup(english),
        v3_lang_monitor::lookup(english),
        v3_lang_data::lookup(english),
    ].into_iter().flatten().next();
    match (locale, entry) {
        (5, Some((ja, _))) => ja.to_owned(),
        (6, Some((_, ko))) => ko.to_owned(),
        _ => english.to_owned(),
    }
}

const ORDER: [i32; 11] = [0, 8, 1, 2, 3, 9, 4, 5, 10, 6, 7];
const SCALES: [i32; 6] = [75, 100, 125, 150, 175, 200];
const HISTORY: usize = 12;
const MAX_BYTES: u64 = 128 * 1024;
const MAX_REVISION: u32 = 4096;

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Appearance {
    light: bool,
    scale: i32,
}
impl Default for Appearance {
    fn default() -> Self { Self { light: false, scale: 100 } }
}

// OpenAI-Codex_SC02: Each game field independently inherits the global value.
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct GameAppearance {
    light: Option<bool>,
    scale: Option<i32>,
}

#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Global {
    appearance: Appearance,
    order: [i32; 11],
    pinned: i32,
    hidden: bool,
    professional: bool,
    shortcuts: bool,
    keys: [i32; 4],
    favorites: [bool; 20],
    #[serde(default)]
    notifications: NotificationSettings,
    #[serde(default)]
    locale_preview: i32,
    #[serde(default)]
    home: HomeLayout,
}
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct HomeLayout {
    order: [i32; 4],
    visible: [bool; 4],
    sizes: [i32; 4],
}
impl Default for HomeLayout {
    fn default() -> Self {
        Self { order: [0, 1, 2, 3], visible: [true; 4], sizes: [1; 4] }
    }
}
impl HomeLayout {
    fn valid(&self) -> bool {
        let mut order = self.order;
        order.sort_unstable();
        order == [0, 1, 2, 3] && self.sizes.iter().all(|s| (0..=2).contains(s))
    }
    fn apply(&mut self, op: &str, value: &str) -> bool {
        match op {
            "prefs-home-toggle" => match value.parse::<usize>() {
                Ok(i) if i < 4 => { self.visible[i] = !self.visible[i]; true }
                _ => false,
            },
            "prefs-home-size" | "prefs-home-move" => {
                let Some((i, n)) = value.split_once(':').and_then(|(i, n)|
                    Some((i.parse::<usize>().ok()?, n.parse::<i32>().ok()?))) else { return false; };
                if i >= 4 { return false; }
                if op == "prefs-home-size" && (0..=2).contains(&n) {
                    self.sizes[i] = n;
                    true
                } else if op == "prefs-home-move" && matches!(n, -1 | 1) {
                    let Some(pos) = self.order.iter().position(|&id| id == i as i32) else { return false; };
                    let target = pos as i32 + n;
                    if !(0..4).contains(&target) { return false; }
                    self.order.swap(pos, target as usize);
                    true
                } else { false }
            }
            "prefs-home-reset" if value.is_empty() => { *self = Self::default(); true }
            _ => false,
        }
    }
}
#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct NotificationSettings {
    app: bool,
    quiet: bool,
    categories: [bool; 4],
}
impl Default for Global {
    fn default() -> Self {
        Self { appearance: Appearance::default(), order: ORDER, pinned: -1,
            hidden: false, professional: false, shortcuts: false, keys: [-1; 4],
            favorites: [false; 20], notifications: NotificationSettings::default(), locale_preview: 0,
            home: HomeLayout::default() }
    }
}

#[derive(Clone, Debug, Default, PartialEq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Profile {
    global: Global,
    games: BTreeMap<String, GameAppearance>,
}
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Document {
    version: u32,
    current: Profile,
    history: Vec<Profile>,
}

fn valid_key(key: &str) -> bool {
    game_identity(&format!("{key}.s1")) == Some(key)
}
fn confirmed_game(key: &str) -> Option<&str> { game_identity(key) }
fn valid_appearance(a: &Appearance) -> bool { SCALES.contains(&a.scale) }
fn valid_profile(p: &Profile) -> bool {
    let g = &p.global;
    let mut order = g.order;
    order.sort_unstable();
    let mut assigned = [false; 4];
    let keys_valid = g.keys.iter().all(|&key| {
        if key == -1 { return true; }
        if !(0..4).contains(&key) || assigned[key as usize] { return false; }
        assigned[key as usize] = true;
        true
    });
    order == [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
        && matches!(g.locale_preview, 0 | 5 | 6)
        && g.home.valid()
        && (-1..=10).contains(&g.pinned)
        && (g.pinned == -1 || g.order[0] == g.pinned)
        && keys_valid && valid_appearance(&g.appearance)
        && p.games.len() <= 256
        && p.games.iter().all(|(k, a)| valid_key(k) && a.scale.is_none_or(|n| SCALES.contains(&n)))
}
fn valid_document(d: &Document) -> bool {
    d.version == 2 && valid_profile(&d.current) && d.history.len() <= HISTORY
        && d.history.iter().all(valid_profile)
}
fn upgrade_document(mut d: Document) -> Result<Document, ()> {
    // Validate before migration so invalid entries cannot be removed by pruning.
    if !valid_profile(&d.current) || d.history.len() > HISTORY || !d.history.iter().all(valid_profile) {
        return Err(());
    }
    match d.version {
        1 => {
            // Version 1 copied both fields on first edit. Equal values inherit in v2.
            for p in std::iter::once(&mut d.current).chain(d.history.iter_mut()) {
                let global = &p.global.appearance;
                for a in p.games.values_mut() {
                    if a.light == Some(global.light) { a.light = None; }
                    if a.scale == Some(global.scale) { a.scale = None; }
                }
                p.games.retain(|_, a| a.light.is_some() || a.scale.is_some());
            }
            d.version = 2;
        }
        2 => (),
        _ => return Err(()),
    }
    valid_document(&d).then_some(d).ok_or(())
}
fn appearance(p: &Profile, game: Option<&str>) -> Appearance {
    let global = &p.global.appearance;
    let a = game.and_then(|k| p.games.get(k));
    Appearance {
        light: a.and_then(|a| a.light).unwrap_or(global.light),
        scale: a.and_then(|a| a.scale).unwrap_or(global.scale),
    }
}
fn prune_game(p: &mut Profile, key: &str) {
    if p.games.get(key).is_some_and(|a| a.light.is_none() && a.scale.is_none()) {
        p.games.remove(key);
    }
}
fn set_light(p: &mut Profile, game: Option<&str>, light: bool) {
    if let Some(key) = game {
        let value = (light != p.global.appearance.light).then_some(light);
        p.games.entry(key.to_owned()).or_default().light = value;
        prune_game(p, key);
    } else { p.global.appearance.light = light; }
}
fn set_scale(p: &mut Profile, game: Option<&str>, scale: i32) {
    if let Some(key) = game {
        let value = (scale != p.global.appearance.scale).then_some(scale);
        p.games.entry(key.to_owned()).or_default().scale = value;
        prune_game(p, key);
    } else { p.global.appearance.scale = scale; }
}
fn reset_category(p: &mut Profile, category: i32, game: Option<&str>) -> bool {
    let defaults = Global::default();
    if let Some(key) = game {
        if category != 0 && category != 2 { return false; }
        let global = p.global.appearance.clone();
        if category == 0 { set_light(p, Some(key), global.light); }
        else { set_scale(p, Some(key), global.scale); }
        return true;
    }
    match category {
        0 => p.global.appearance.light = defaults.appearance.light,
        1 => { p.global.order = defaults.order; p.global.pinned = -1; p.global.hidden = false; }
        2 => p.global.appearance.scale = defaults.appearance.scale,
        3 => p.global.locale_preview = 0,
        4 => p.global.professional = false,
        7 => { p.global.shortcuts = false; p.global.keys = [-1; 4]; }
        8 => p.global.notifications = NotificationSettings::default(),
        _ => return false,
    }
    true
}

fn safe_components(path: &Path) -> bool {
    if !path.is_absolute() || path.components().any(|c| matches!(c, Component::ParentDir | Component::CurDir)) {
        return false;
    }
    for p in path.ancestors() {
        match fs::symlink_metadata(p) {
            Ok(m) => {
                if m.file_type().is_symlink() { return false; }
                #[cfg(windows)]
                {
                    use std::os::windows::fs::MetadataExt;
                    if m.file_attributes() & 0x400 != 0 { return false; }
                }
            }
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => {}
            Err(_) => return false,
        }
    }
    true
}
#[cfg(target_os = "windows")]
fn local_volume(path: &Path) -> bool {
    use std::os::windows::ffi::OsStrExt;
    #[link(name = "kernel32")]
    extern "system" { fn GetDriveTypeW(root: *const u16) -> u32; }
    if path.to_string_lossy().starts_with("\\\\") { return false; }
    let Some(root) = path.ancestors().last() else { return false };
    let wide: Vec<u16> = root.as_os_str().encode_wide().chain(Some(0)).collect();
    unsafe { GetDriveTypeW(wide.as_ptr()) == 3 }
}
#[cfg(target_os = "linux")]
fn local_volume(path: &Path) -> bool {
    let Ok(mounts) = fs::read_to_string("/proc/self/mountinfo") else { return false };
    let mut best: Option<(usize, bool)> = None;
    for line in mounts.lines() {
        let Some((left, right)) = line.split_once(" - ") else { continue };
        let Some(mount) = left.split_whitespace().nth(4) else { continue };
        let mount = mount.replace("\\040", " ").replace("\\011", "\t").replace("\\134", "\\");
        if path.starts_with(&mount) && best.is_none_or(|(n, _)| mount.len() > n) {
            let fs_type = right.split_whitespace().next().unwrap_or("");
            best = Some((mount.len(), matches!(fs_type, "ext4" | "ext3" | "xfs" | "btrfs" | "zfs" | "tmpfs" | "overlay")));
        }
    }
    best.is_some_and(|(_, local)| local)
}
#[cfg(not(any(target_os = "windows", target_os = "linux")))]
fn local_volume(_: &Path) -> bool { false }

fn preferences_dir() -> Result<PathBuf, ()> {
    #[cfg(target_os = "windows")]
    let base = PathBuf::from(std::env::var_os("LOCALAPPDATA").ok_or(())?);
    #[cfg(target_os = "linux")]
    let base = match std::env::var_os("XDG_CONFIG_HOME").filter(|v| !v.is_empty()) {
        Some(v) => PathBuf::from(v),
        None => PathBuf::from(std::env::var_os("HOME").ok_or(())?).join(".config"),
    };
    #[cfg(not(any(target_os = "windows", target_os = "linux")))]
    return Err(());
    #[cfg(any(target_os = "windows", target_os = "linux"))]
    {
        let dir = base.join("ShadowPlayerV3Preferences");
        if !base.is_dir() || !safe_components(&dir) || !local_volume(&dir) { return Err(()); }
        if !dir.exists() {
            #[cfg(unix)]
            { use std::os::unix::fs::DirBuilderExt; fs::DirBuilder::new().mode(0o700).create(&dir).map_err(|_| ())?; }
            #[cfg(not(unix))]
            fs::create_dir(&dir).map_err(|_| ())?;
        }
        if !safe_components(&dir) || !dir.is_dir() { return Err(()); }
        Ok(dir)
    }
}
fn revision_path(dir: &Path, rev: u32) -> PathBuf { dir.join(format!("preferences-{rev:08}.json")) }
fn revision_numbers(dir: &Path) -> Result<Vec<u32>, ()> {
    if !safe_components(dir) || !local_volume(dir) { return Err(()); }
    let mut revisions = Vec::new();
    for entry in fs::read_dir(dir).map_err(|_| ())? {
        let name = entry.map_err(|_| ())?.file_name();
        let Some(name) = name.to_str() else { continue };
        let Some(n) = name.strip_prefix("preferences-").and_then(|s| s.strip_suffix(".json")) else { continue };
        if n.len() != 8 || !n.bytes().all(|c| c.is_ascii_digit()) { continue; }
        let rev: u32 = n.parse().map_err(|_| ())?;
        if rev == 0 || rev > MAX_REVISION { return Err(()); }
        revisions.push(rev);
    }
    revisions.sort_unstable_by(|a, b| b.cmp(a));
    Ok(revisions)
}
fn latest_revision(dir: &Path) -> Result<u32, ()> {
    Ok(revision_numbers(dir)?.first().copied().unwrap_or(0))
}
#[derive(Debug, PartialEq)]
enum DocumentReadError { Invalid, Unavailable, Unsupported }
#[derive(Deserialize)]
struct DocumentHeader { version: u32 }
fn read_document(path: &Path) -> Result<Document, DocumentReadError> {
    use DocumentReadError::{Invalid, Unavailable, Unsupported};
    if !safe_components(path) { return Err(Unavailable); }
    let before = fs::symlink_metadata(path).map_err(|_| Unavailable)?;
    if !before.is_file() { return Err(Unavailable); }
    if before.len() > MAX_BYTES { return Err(Unavailable); }
    let mut opt = OpenOptions::new();
    opt.read(true);
    #[cfg(target_os = "linux")]
    { use std::os::unix::fs::OpenOptionsExt; opt.custom_flags(0o400000 | 0o4000); }
    #[cfg(target_os = "windows")]
    { use std::os::windows::fs::OpenOptionsExt; opt.custom_flags(0x00200000); }
    let file = opt.open(path).map_err(|_| Unavailable)?;
    let after = file.metadata().map_err(|_| Unavailable)?;
    if !after.is_file() { return Err(Unavailable); }
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::MetadataExt;
        if before.dev() != after.dev() || before.ino() != after.ino() { return Err(Unavailable); }
    }
    let mut bytes = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut bytes).map_err(|_| Unavailable)?;
    if bytes.len() as u64 > MAX_BYTES { return Err(Invalid); }
    let header: DocumentHeader = serde_json::from_slice(&bytes).map_err(|_| Invalid)?;
    if !matches!(header.version, 1 | 2) { return Err(Unsupported); }
    let doc: Document = serde_json::from_slice(&bytes).map_err(|_| Invalid)?;
    upgrade_document(doc).map_err(|_| Invalid)
}
// OpenAI-Codex_SC02: Keep unreadable revisions intact and select a previous valid one.
fn select_document(revisions: &[u32], mut read: impl FnMut(u32) -> Result<Option<Document>, ()>)
    -> Result<(Document, bool), ()> {
    // Bound the amount of untrusted data read on the UI thread.
    for &rev in revisions.iter().take(32) {
        if let Some(doc) = read(rev)? { return Ok((doc, Some(&rev) != revisions.first())); }
    }
    Err(())
}
fn recover_document(dir: &Path, latest: u32) -> Result<(Document, bool), ()> {
    let revisions = revision_numbers(dir)?;
    if revisions.first().copied() != Some(latest) { return Err(()); }
    select_document(&revisions, |rev| {
        let path = revision_path(dir, rev);
        if !safe_components(&path) { return Err(()); }
        match fs::symlink_metadata(&path) {
            Ok(meta) if meta.is_file() => match read_document(&path) {
                Ok(doc) => Ok(Some(doc)),
                Err(DocumentReadError::Invalid) => Ok(None),
                Err(_) => Err(()),
            },
            Ok(_) => Err(()),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Ok(None),
            Err(_) => Err(()),
        }
    })
}
fn append_document(dir: &Path, previous: u32, doc: &Document) -> Result<u32, ()> {
    if !valid_document(doc) || previous >= MAX_REVISION || latest_revision(dir)? != previous { return Err(()); }
    let bytes = serde_json::to_vec(doc).map_err(|_| ())?;
    if bytes.len() as u64 > MAX_BYTES { return Err(()); }
    let next = previous + 1;
    let path = revision_path(dir, next);
    if !safe_components(&path) { return Err(()); }
    // Publish a fully written revision without replacing any existing file.
    let mut staged = None;
    for attempt in 0..16 {
        let temp = dir.join(format!(".preferences-{}-{next:08}-{attempt}.pending", std::process::id()));
        if !safe_components(&temp) { continue; }
        let mut opt = OpenOptions::new();
        opt.write(true).create_new(true);
        #[cfg(unix)]
        { use std::os::unix::fs::OpenOptionsExt; opt.mode(0o600); }
        match opt.open(&temp) {
            Ok(file) => { staged = Some((temp, file)); break; }
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(_) => return Err(()),
        }
    }
    let Some((temp, mut file)) = staged else { return Err(()); };
    let result = (|| {
        file.write_all(&bytes).and_then(|_| file.sync_all()).map_err(|_| ())?;
        drop(file);
        let saved = read_document(&temp).map_err(|_| ())?;
        if serde_json::to_vec(&saved).map_err(|_| ())? != bytes || latest_revision(dir)? != previous {
            return Err(());
        }
        fs::hard_link(&temp, &path).map_err(|_| ())?;
        Ok(next)
    })();
    // Remove only the temporary file created by this invocation.
    let _ = fs::remove_file(&temp);
    result
}

#[derive(Default)]
pub(crate) struct PreferencesController {
    profile: Profile,
    history: Vec<Profile>,
    scope: Option<String>,
    store: Option<(PathBuf, u32)>,
    status: i32,
    locale_bound: bool,
    home_draft: Option<HomeLayout>,
    home_rendered: Option<HomeLayout>,
}
impl PreferencesController {
    pub(crate) fn sync(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        if !self.locale_bound {
            desk.on_locale_text(|locale, english| locale_text(locale, english.as_str()).into());
            self.locale_bound = true;
        }
        desk.set_locale_preview(self.profile.global.locale_preview);
        let state = ui.global::<PreferencesState>();
        let home = ui.global::<HomeLayoutState>();
        let layout = self.home_draft.as_ref().unwrap_or(&self.profile.global.home).clone();
        if self.home_rendered.as_ref().is_none_or(|old| old.order != layout.order) {
            home.set_order(ModelRc::new(VecModel::from(layout.order.to_vec())));
        }
        if self.home_rendered.as_ref().is_none_or(|old| old.visible != layout.visible) {
            home.set_items_visible(ModelRc::new(VecModel::from(layout.visible.to_vec())));
        }
        if self.home_rendered.as_ref().is_none_or(|old| old.sizes != layout.sizes) {
            home.set_sizes(ModelRc::new(VecModel::from(layout.sizes.to_vec())));
        }
        self.home_rendered = Some(layout);
        home.set_editing(self.home_draft.is_some());
        home.set_storage_enabled(self.store.is_some());
        home.set_error(self.home_draft.is_some() && self.status >= 2);
        let composite = desk.get_game_key().to_string();
        let key = confirmed_game(&composite);
        if self.scope.as_deref().is_some_and(|s| Some(s) != key) { self.scope = None; }
        let effective = appearance(&self.profile, key);
        desk.set_light_appearance(effective.light);
        desk.set_professional(self.profile.global.professional);
        desk.set_sidebar_hidden(self.profile.global.hidden);
        desk.set_nav_pinned(self.profile.global.pinned);
        desk.set_nav_order(ModelRc::new(VecModel::from(self.profile.global.order.to_vec())));
        desk.set_ui_scale(effective.scale);
        desk.set_shortcuts_enabled(self.profile.global.shortcuts);
        for (i, key) in self.profile.global.keys.iter().enumerate() {
            match i { 0 => desk.set_shortcut_search(*key), 1 => desk.set_shortcut_settings(*key),
                2 => desk.set_shortcut_library(*key), _ => desk.set_shortcut_evaluation(*key) }
        }
        let selected = appearance(&self.profile, self.scope.as_deref());
        state.set_light(selected.light);
        state.set_scale(selected.scale);
        state.set_locale_preview(self.profile.global.locale_preview);
        state.set_scope_game(self.scope.is_some());
        state.set_game_available(key.is_some());
        state.set_storage_enabled(self.store.is_some());
        state.set_can_undo(!self.history.is_empty());
        state.set_shortcuts_enabled(self.profile.global.shortcuts);
        state.set_shortcut_keys(ModelRc::new(VecModel::from(self.profile.global.keys.to_vec())));
        state.set_favorites(ModelRc::new(VecModel::from(self.profile.global.favorites.to_vec())));
        state.set_app_notifications(self.profile.global.notifications.app);
        state.set_quiet(self.profile.global.notifications.quiet);
        state.set_notice_categories(ModelRc::new(VecModel::from(self.profile.global.notifications.categories.to_vec())));
        let banner_category = state.get_banner_category();
        if !self.profile.global.notifications.app || self.profile.global.notifications.quiet
            || !(0..4).contains(&banner_category)
            || !self.profile.global.notifications.categories[banner_category as usize] {
            state.set_banner_visible(false);
        }
        let g = &self.profile.global;
        let a = appearance(&self.profile, self.scope.as_deref());
        let mut modified = vec![false; 20];
        modified[0] = a.light != false;
        modified[2] = a.scale != 100;
        if self.scope.is_none() {
            modified[1] = g.order != ORDER || g.pinned != -1 || g.hidden;
            modified[3] = g.locale_preview != 0;
            modified[5] = g.home != HomeLayout::default();
            modified[4] = g.professional;
            modified[7] = g.shortcuts || g.keys != [-1; 4];
            modified[8] = g.notifications != NotificationSettings::default();
        } else {
            let overrides = self.scope.as_deref().and_then(|k| self.profile.games.get(k));
            modified[0] = overrides.is_some_and(|a| a.light.is_some());
            modified[2] = overrides.is_some_and(|a| a.scale.is_some());
        }
        state.set_modified(ModelRc::new(VecModel::from(modified)));
        state.set_status_code(self.status);
    }
    fn commit(&mut self, next: Profile) {
        if !valid_profile(&next) { self.status = 3; return; }
        if next == self.profile { self.status = 0; return; }
        let mut history = self.history.clone();
        history.push(self.profile.clone());
        if history.len() > HISTORY { history.remove(0); }
        if let Some((dir, rev)) = &self.store {
            let doc = Document { version: 2, current: next.clone(), history: history.clone() };
            match append_document(dir, *rev, &doc) {
                Ok(new_rev) => { self.store = Some((dir.clone(), new_rev)); self.status = 1; }
                Err(()) => { self.status = 2; return; }
            }
        } else { self.status = 0; }
        self.profile = next;
        self.history = history;
    }
    fn undo(&mut self) {
        let Some(previous) = self.history.last().cloned() else { self.status = 3; return; };
        let mut history = self.history.clone();
        history.pop();
        if let Some((dir, rev)) = &self.store {
            let doc = Document { version: 2, current: previous.clone(), history: history.clone() };
            match append_document(dir, *rev, &doc) {
                Ok(n) => { self.store = Some((dir.clone(), n)); self.status = 1; }
                Err(()) => { self.status = 2; return; }
            }
        } else { self.status = 0; }
        self.profile = previous;
        self.history = history;
    }
    fn enable_storage(&mut self) -> Result<(), ()> {
        let dir = preferences_dir()?;
        let rev = latest_revision(&dir)?;
        if rev == 0 {
            let doc = Document { version: 2, current: self.profile.clone(), history: self.history.clone() };
            let n = append_document(&dir, 0, &doc)?;
            self.store = Some((dir, n));
            self.status = 1;
        } else {
            let (doc, recovered) = recover_document(&dir, rev)?;
            if latest_revision(&dir)? != rev { return Err(()); }
            self.profile = doc.current;
            self.history = doc.history;
            self.store = Some((dir, rev));
            self.status = if recovered { 4 } else { 5 };
        }
        Ok(())
    }
    pub(crate) fn stop(&mut self, ui: &DeskWindow) {
        // No background writes are queued. Preserve committed and in-memory preferences.
        self.scope = None;
        self.home_draft = None;
        ui.global::<PreferencesState>().set_legacy(false);
        ui.global::<PreferencesState>().set_banner_visible(false);
        self.sync(ui);
    }
    pub(crate) fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        let state = ui.global::<PreferencesState>();
        let desk = ui.global::<Desk>();
        let composite = desk.get_game_key().to_string();
        let key = confirmed_game(&composite);
        if self.scope.as_deref().is_some_and(|s| Some(s) != key) { self.scope = None; }
        let scope = self.scope.clone();
        if op.starts_with("prefs-home-") {
            if desk.get_page() != 0 { return; }
            match op {
                "prefs-home-begin" if value.is_empty() && self.home_draft.is_none() => {
                    self.home_draft = Some(self.profile.global.home.clone());
                    self.status = 0;
                }
                "prefs-home-cancel" if value.is_empty() => { self.home_draft = None; self.status = 0; }
                "prefs-home-save" if value.is_empty() => {
                    if let Some(draft) = self.home_draft.clone() {
                        let mut next = self.profile.clone();
                        next.global.home = draft.clone();
                        self.commit(next);
                        if self.profile.global.home == draft { self.home_draft = None; }
                    } else { self.status = 3; }
                }
                _ => {
                    self.status = if self.home_draft.as_mut().is_some_and(|d| d.apply(op, value)) { 0 } else { 3 };
                }
            }
            self.sync(ui);
            return;
        }
        let mut next = self.profile.clone();
        match op {
            "prefs-category" => match value.parse::<i32>() {
                Ok(n) if (0..20).contains(&n) => {
                    state.set_category(n);
                    if n != 0 && n != 2 { self.scope = None; }
                    self.status = 0;
                }
                _ => self.status = 3,
            },
            "prefs-scope" => match value {
                "global" => { self.scope = None; self.status = 0; }
                "game" if key.is_some() && matches!(state.get_category(), 0 | 2) => {
                    self.scope = key.map(str::to_owned); self.status = 0;
                }
                _ => self.status = 3,
            },
            "prefs-storage" => match value {
                "off" => { self.store = None; self.status = 0; }
                "on" if self.store.is_none() => {
                    if self.enable_storage().is_err() { self.status = 2; }
                }
                _ => self.status = 3,
            },
            "prefs-undo" if value.is_empty() => self.undo(),
            "prefs-favorite" => match value.parse::<usize>() {
                Ok(n) if n < 20 => { next.global.favorites[n] = !next.global.favorites[n]; self.commit(next); }
                _ => self.status = 3,
            },
            "prefs-set" => {
                let accepted = match value {
                    "light:0" | "light:1" if state.get_category() == 0 => {
                        set_light(&mut next, scope.as_deref(), value == "light:1"); true
                    }
                    "sidebar:toggle" if scope.is_none() && state.get_category() == 1 => { next.global.hidden = !next.global.hidden; true }
                    "professional:0" | "professional:1" if scope.is_none() && state.get_category() == 4 => {
                        next.global.professional = value == "professional:1"; true
                    }
                    "shortcuts:toggle" if scope.is_none() && state.get_category() == 7 => { next.global.shortcuts = !next.global.shortcuts; true }
                    "notice:toggle" if scope.is_none() && state.get_category() == 8 => { next.global.notifications.app = !next.global.notifications.app; true }
                    "quiet:toggle" if scope.is_none() && state.get_category() == 8 => { next.global.notifications.quiet = !next.global.notifications.quiet; true }
                    "locale:0" | "locale:5" | "locale:6" if scope.is_none() && state.get_category() == 3 => {
                        next.global.locale_preview = value[7..].parse().unwrap_or(0); true
                    }
                    _ => value.strip_prefix("scale:").filter(|_| state.get_category() == 2).and_then(|s| s.parse::<i32>().ok()).is_some_and(|n| {
                        if !SCALES.contains(&n) { return false; }
                        set_scale(&mut next, scope.as_deref(), n);
                        true
                    }),
                };
                if accepted { self.commit(next); } else { self.status = 3; }
            }
            "prefs-move" if scope.is_none() && state.get_category() == 1 => {
                let parsed = value.split_once(':').and_then(|(i, d)| Some((i.parse::<usize>().ok()?, d.parse::<i32>().ok()?)));
                if let Some((i, d)) = parsed.filter(|(i, d)| *i < 11 && matches!(*d, -1 | 1)) {
                    let target = i as i32 + d;
                    if (0..11).contains(&target) && next.global.order[i] != next.global.pinned
                        && next.global.order[target as usize] != next.global.pinned {
                        next.global.order.swap(i, target as usize);
                        self.commit(next);
                        state.set_nav_index(target);
                    } else { self.status = 3; }
                } else { self.status = 3; }
            }
            "prefs-pin" if scope.is_none() && state.get_category() == 1 => match value.parse::<usize>() {
                Ok(i) if i < 11 => {
                    let page = next.global.order[i];
                    if next.global.pinned == page { next.global.pinned = -1; }
                    else { next.global.order.swap(0, i); next.global.pinned = page; state.set_nav_index(0); }
                    self.commit(next);
                }
                _ => self.status = 3,
            },
            "prefs-shortcut" if scope.is_none() && state.get_category() == 7 => {
                let parsed = value.split_once(':').and_then(|(a, b)| Some((a.parse::<usize>().ok()?, b.parse::<i32>().ok()?)));
                if let Some((action, key)) = parsed.filter(|(a, k)| *a < 4 && (-1..4).contains(k)) {
                    if key >= 0 && next.global.keys.iter().enumerate().any(|(i, k)| i != action && *k == key) {
                        self.status = 3;
                    } else { next.global.keys[action] = key; self.commit(next); }
                } else { self.status = 3; }
            }
            "prefs-notice-category" if scope.is_none() && state.get_category() == 8 => match value.parse::<usize>() {
                Ok(i) if i < 4 => { next.global.notifications.categories[i] = !next.global.notifications.categories[i]; self.commit(next); }
                _ => self.status = 3,
            },
            "prefs-reset" => {
                if value.parse::<i32>().ok().is_some_and(|n| n == state.get_category() && reset_category(&mut next, n, scope.as_deref())) {
                    self.commit(next);
                } else { self.status = 3; }
            }
            "prefs-reset-scope" if value.is_empty() => {
                if let Some(key) = scope { next.games.remove(&key); }
                else { next.global = Global::default(); }
                self.commit(next);
            }
            _ => self.status = 3,
        }
        self.sync(ui);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn home_layout_edits_are_bounded_and_do_not_change_the_original() {
        let original = HomeLayout::default();
        let mut draft = original.clone();
        assert!(draft.apply("prefs-home-toggle", "1"));
        assert!(draft.apply("prefs-home-size", "2:2"));
        assert!(draft.apply("prefs-home-move", "2:-1"));
        assert_eq!(draft.order, [0, 2, 1, 3]);
        assert!(!draft.visible[1]);
        assert_eq!(draft.sizes[2], 2);
        assert!(draft.valid());
        assert_eq!(original, HomeLayout::default());
        assert!(!draft.apply("prefs-home-size", "1:3"));
        assert!(!draft.apply("prefs-home-move", "0:-1"));
        assert!(!draft.apply("prefs-home-toggle", "4"));
        assert!(draft.apply("prefs-home-reset", ""));
        assert_eq!(draft, original);
    }
    #[test]
    fn invalid_home_layout_is_rejected_by_profile_validation() {
        let mut p = Profile::default();
        p.global.home.order[0] = 1;
        assert!(!valid_profile(&p));
        p.global.home = HomeLayout::default();
        p.global.home.sizes[0] = -1;
        assert!(!valid_profile(&p));
    }
    #[test]
    fn locale_preview_is_validated_and_uses_exact_lookup() {
        let mut p = Profile::default();
        for locale in [0, 5, 6] {
            p.global.locale_preview = locale;
            assert!(valid_profile(&p));
        }
        p.global.locale_preview = 1;
        assert!(!valid_profile(&p));
        assert_eq!(locale_text(5, "Search categories"), "分類を検索");
        assert_eq!(locale_text(6, "Search categories"), "분류 검색");
        assert_eq!(locale_text(5, "Unlisted dynamic value 123"), "Unlisted dynamic value 123");
        assert_eq!(locale_text(0, "Search categories"), "Search categories");
        assert!(reset_category(&mut p, 3, None));
        assert_eq!(p.global.locale_preview, 0);
    }
    #[test]
    fn validates_order_keys_and_scales() {
        let mut p = Profile::default();
        assert!(valid_profile(&p));
        p.global.order[0] = 8;
        assert!(!valid_profile(&p));
        p.global.order = ORDER;
        p.global.keys = [1, 1, -1, -1];
        assert!(!valid_profile(&p));
        p.global.keys = [-1; 4];
        p.global.appearance.scale = 101;
        assert!(!valid_profile(&p));
    }
    #[test]
    fn game_reset_preserves_global_and_other_games() {
        let a = "g1.0123456789abcdef0123456789abcdef";
        let b = "g1.abcdef0123456789abcdef0123456789";
        let mut p = Profile::default();
        set_light(&mut p, Some(a), true);
        set_scale(&mut p, Some(b), 150);
        assert!(reset_category(&mut p, 0, Some(a)));
        assert!(!appearance(&p, Some(a)).light);
        assert_eq!(appearance(&p, Some(b)).scale, 150);
        assert_eq!(p.global.appearance, Appearance::default());
        assert!(!reset_category(&mut p, 7, Some(a)));
        assert!(valid_profile(&p));
    }
    #[test]
    fn game_fields_inherit_and_reset_independently() {
        let game = "g1.0123456789abcdef0123456789abcdef";
        let mut p = Profile::default();
        set_scale(&mut p, Some(game), 150);
        set_light(&mut p, None, true);
        assert_eq!(appearance(&p, Some(game)), Appearance { light: true, scale: 150 });
        assert!(reset_category(&mut p, 2, Some(game)));
        assert!(!p.games.contains_key(game));
        set_scale(&mut p, None, 125);
        assert_eq!(appearance(&p, Some(game)).scale, 125);
        set_light(&mut p, Some(game), false);
        set_scale(&mut p, None, 175);
        assert_eq!(appearance(&p, Some(game)), Appearance { light: false, scale: 175 });
        assert!(reset_category(&mut p, 0, Some(game)));
        set_light(&mut p, None, false);
        set_light(&mut p, None, true);
        assert!(appearance(&p, Some(game)).light);
    }
    #[test]
    fn legacy_snapshots_migrate_current_and_history() {
        let game = "g1.0123456789abcdef0123456789abcdef";
        let mut legacy = Profile::default();
        legacy.games.insert(game.to_owned(), GameAppearance { light: Some(false), scale: Some(150) });
        let doc = Document { version: 1, current: legacy.clone(), history: vec![legacy] };
        let bytes = serde_json::to_vec(&doc).unwrap();
        let migrated = upgrade_document(serde_json::from_slice(&bytes).unwrap()).unwrap();
        assert_eq!(migrated.version, 2);
        for p in std::iter::once(&migrated.current).chain(migrated.history.iter()) {
            assert_eq!(p.games[game], GameAppearance { light: None, scale: Some(150) });
        }
    }
    #[test]
    fn recovery_selects_valid_history_without_hiding_unsafe_files() {
        let doc = || Document { version: 2, current: Profile::default(), history: vec![] };
        let (_, recovered) = select_document(&[3, 2, 1], |rev| Ok((rev == 2).then(doc))).unwrap();
        assert!(recovered);
        let (_, recovered) = select_document(&[3, 2], |_| Ok(Some(doc()))).unwrap();
        assert!(!recovered);
        assert!(select_document(&[3, 2], |_| Ok(None)).is_err());
        assert!(select_document(&[3, 2], |rev| if rev == 3 { Err(()) } else { Ok(Some(doc())) }).is_err());
    }
    #[test]
    fn source_changes_share_only_the_confirmed_game_preferences() {
        let game = "g1.0123456789abcdef0123456789abcdef";
        let first = format!("{game}.s1");
        let second = format!("{game}.s42");
        assert_eq!(confirmed_game(&first), confirmed_game(&second));
        assert_eq!(confirmed_game(&first), Some(game));
        for invalid in ["", "game-a", "g1.0123456789abcdef0123456789abcdef.s01"] {
            assert!(confirmed_game(invalid).is_none());
        }
        assert!(!valid_key(&first));
        assert!(!valid_key("game-a"));
        assert!(valid_key(game));
    }
    #[test]
    fn notifications_default_off_and_reset_independently() {
        let mut p = Profile::default();
        assert_eq!(p.global.notifications, NotificationSettings::default());
        p.global.notifications.app = true;
        p.global.notifications.quiet = true;
        p.global.notifications.categories[2] = true;
        p.global.professional = true;
        assert!(reset_category(&mut p, 8, None));
        assert_eq!(p.global.notifications, NotificationSettings::default());
        assert!(p.global.professional);
    }
    #[test]
    fn document_rejects_invalid_history() {
        let mut d = Document { version: 2, current: Profile::default(), history: vec![Profile::default()] };
        assert!(valid_document(&d));
        d.history[0].games.insert(char::from(10).to_string(), GameAppearance::default());
        assert!(!valid_document(&d));
    }
}
