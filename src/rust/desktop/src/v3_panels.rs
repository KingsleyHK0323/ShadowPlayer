//! Native companion windows driven exclusively by the main window's state.
//! OpenAI-Codex_SourceCode04
//! OpenAI-Codex_main_rules

use crate::{Desk, DeskWindow, PanelWindow};
use slint::ComponentHandle;
use std::collections::BTreeMap;

const MAX_GAME_LAYOUTS: usize = 64;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Kind { Compact, CompactTwo, Overlay }

impl Kind {
    fn index(self) -> usize {
        match self { Self::Compact => 0, Self::CompactTwo => 1, Self::Overlay => 2 }
    }
    fn name(self) -> &'static str {
        match self { Self::Compact => "compact", Self::CompactTwo => "compact-2", Self::Overlay => "overlay" }
    }
    fn parse(s: &str) -> Option<Self> {
        match s {
            "compact" => Some(Self::Compact), "compact-2" => Some(Self::CompactTwo),
            "overlay" => Some(Self::Overlay), _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Preferences {
    mode: i32,
    pinned: bool,
    borderless: bool,
    vertical: bool,
    collapsed: bool,
    target: bool,
    rate: bool,
    reversed: bool,
    locked: bool,
}

impl Default for Preferences {
    fn default() -> Self {
        Self { mode: 1, pinned: false, borderless: false, vertical: false,
            collapsed: false, target: true, rate: true, reversed: false, locked: false }
    }
}

impl Preferences {
    fn apply(&mut self, op: &str, value: &str) -> bool {
        match (op, value) {
            ("mode", "0") => self.mode = 0,
            ("mode", "1") => self.mode = 1,
            ("mode", "2") => self.mode = 2,
            ("pin", "") => self.pinned = !self.pinned,
            ("frame", "") => self.borderless = !self.borderless,
            ("layout", "") => self.vertical = !self.vertical,
            ("collapse", "") => self.collapsed = !self.collapsed,
            ("target", "") => self.target = !self.target,
            ("rate", "") => self.rate = !self.rate,
            ("reverse", "") => self.reversed = !self.reversed,
            ("lock", "") => self.locked = !self.locked,
            _ => return false,
        }
        true
    }
}

type Layout = [Preferences; 3];

#[derive(Clone, Copy)]
struct LayoutRecord {
    layout: Layout,
    undo: [Option<Preferences>; 3],
}

fn default_layout() -> Layout {
    [
        Preferences::default(),
        Preferences { vertical: true, ..Preferences::default() },
        Preferences { mode: 0, pinned: true, borderless: true, ..Preferences::default() },
    ]
}

// Use the confirmed game portion only. A source change within the same game
// must not create a new layout. Paths, names and URLs are never accepted.
fn layout_game_key(key: &str) -> Option<&str> {
    let (game, source) = key.rsplit_once(".s")?;
    let hex = game.strip_prefix("g1.")?;
    if key.len() > 64 || hex.len() != 32
        || !hex.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        || source.is_empty() || source.starts_with('0')
        || !source.bytes().all(|b| b.is_ascii_digit())
        || source.parse::<u32>().ok().filter(|n| *n != 0).is_none()
    { return None; }
    Some(game)
}

// Session-only layouts. No file is opened and no game is selected by this store.
struct LayoutStore {
    current: Layout,
    shared: Layout,
    games: BTreeMap<String, LayoutRecord>,
    active: Option<String>,
    per_game: bool,
    undo: [Option<Preferences>; 3],
    shared_undo: [Option<Preferences>; 3],
    privacy: [bool; 3],
}

impl Default for LayoutStore {
    fn default() -> Self {
        let current = default_layout();
        Self { current, shared: current, games: BTreeMap::new(), active: None,
            per_game: false, undo: [None; 3], shared_undo: [None; 3], privacy: [false; 3] }
    }
}

impl LayoutStore {
    fn flush(&mut self) {
        if self.per_game {
            if let Some(key) = self.active.as_ref() {
                self.games.insert(key.clone(), LayoutRecord { layout: self.current, undo: self.undo });
            }
        } else {
            self.shared = self.current;
            self.shared_undo = self.undo;
        }
    }

    fn select_game(&mut self, key: &str) {
        if !self.per_game { return; }
        let next = layout_game_key(key);
        if self.active.as_deref() == next { return; }
        if self.active.is_none() && self.games.len() >= MAX_GAME_LAYOUTS
            && next.is_some_and(|id| !self.games.contains_key(id)) { return; }
        self.flush();
        self.active = next.filter(|id| self.games.contains_key(*id) || self.games.len() < MAX_GAME_LAYOUTS)
            .map(str::to_owned);
        let saved = self.active.as_ref().and_then(|id| self.games.get(id)).copied();
        self.current = saved.map_or_else(default_layout, |record| record.layout);
        self.undo = saved.map_or([None; 3], |record| record.undo);
    }

    fn toggle_game(&mut self, key: &str) -> bool {
        if self.current.iter().any(|p| p.locked) { return false; }
        if self.per_game {
            self.flush();
            self.per_game = false;
            self.active = None;
            self.current = self.shared;
            self.undo = self.shared_undo;
        } else {
            let Some(id) = layout_game_key(key) else { return false };
            if !self.games.contains_key(id) && self.games.len() >= MAX_GAME_LAYOUTS { return false; }
            self.shared = self.current;
            self.shared_undo = self.undo;
            self.per_game = true;
            self.select_game(key);
        }
        true
    }

    fn editable(&self) -> bool { !self.per_game || self.active.is_some() }

    fn apply(&mut self, kind: Kind, op: &str, value: &str) -> bool {
        if (op, value) == ("privacy", "") {
            self.privacy[kind.index()] = !self.privacy[kind.index()];
            return true;
        }
        if !self.editable() { return false; }
        let i = kind.index();
        let prefs = &mut self.current[i];
        if prefs.locked && (op, value) != ("lock", "") { return false; }
        match (op, value) {
            ("reset", "") => {
                if *prefs == default_layout()[i] { return false; }
                self.undo[i] = Some(*prefs);
                *prefs = default_layout()[i];
            }
            ("restore", "") => {
                let Some(old) = self.undo[i].take() else { return false };
                *prefs = old;
            }
            _ if !prefs.apply(op, value) => return false,
            _ => (),
        }
        self.flush();
        true
    }
}

fn command(s: &str) -> Option<(Kind, &str, &str)> {
    let mut fields = s.split('|');
    let kind = Kind::parse(fields.next()?)?;
    let op = fields.next()?;
    let value = fields.next()?;
    if fields.next().is_some() { return None; }
    let mut check = Preferences::default();
    if !check.apply(op, value) && !matches!((op, value),
        ("close" | "main" | "game-layout" | "reset" | "restore" | "privacy" |
         "move-left" | "move-right" | "move-up" | "move-down", "")) {
        return None;
    }
    Some((kind, op, value))
}

fn may_show_target(consented: bool, authorized: bool, emergency: bool) -> bool {
    consented && authorized && !emergency
}

fn send_intent(main: &slint::Weak<DeskWindow>, kind: Kind, op: &str, value: &str) {
    let Some(ui) = main.upgrade() else { return };
    let desk = ui.global::<Desk>();
    // Safety actions never grant access or start work.
    if (op, value) == ("emergency", "") {
        desk.invoke_action("emergency".into(), "".into());
    } else if (op, value) == ("stop", "") {
        desk.invoke_action("stop".into(), "".into());
    } else {
        let payload = format!("{}|{op}|{value}", kind.name());
        if command(&payload).is_some() {
            let action = if op == "close" { "panel-close" } else { "panel-command" };
            let payload = if op == "close" { kind.name().to_owned() } else { payload };
            desk.invoke_action(action.into(), payload.into());
        }
    }
}

macro_rules! wire_window {
    ($window:expr, $main:expr, $kind:expr) => {{
        let window = &$window;
        let main = $main.as_weak();
        let kind = $kind;
        window.on_intent({
            let main = main.clone();
            move |op, value| send_intent(&main, kind, op.as_str(), value.as_str())
        });
        window.window().on_close_requested(move || {
            send_intent(&main, kind, "close", "");
            slint::CloseRequestResponse::HideWindow
        });
    }};
}

macro_rules! update_window {
    ($window:expr, $layouts:expr, $desk:expr, $kind:expr) => {{
        let window = &$window;
        let layouts = &$layouts;
        let kind = $kind;
        let prefs = layouts.current[kind.index()];
        let desk = &$desk;
        let allowed = may_show_target(desk.get_consented(), desk.get_authorized(), desk.get_emergency());
        let private = layouts.privacy[kind.index()];
        let visible = allowed && !private;
        let game = if visible && !desk.get_game_key().is_empty() {
            desk.get_game_name()
        } else { "".into() };
        let fresh = visible && desk.get_rate_fresh();
        let preview = desk.get_locale_preview();
        window.set_overlay(kind == Kind::Overlay);
        window.set_language(if matches!(preview, 5 | 6) { preview } else { desk.get_lang() });
        window.set_instance_number(if kind == Kind::CompactTwo { 2 } else { 1 });
        window.set_panel_mode(prefs.mode);
        window.set_pinned(prefs.pinned);
        window.set_borderless(prefs.borderless);
        window.set_vertical(prefs.vertical);
        window.set_collapsed(prefs.collapsed);
        window.set_show_target(prefs.target && !private);
        window.set_show_rate(prefs.rate && !private);
        window.set_reversed(prefs.reversed);
        window.set_layout_locked(prefs.locked);
        window.set_private_details(private);
        window.set_per_game(layouts.per_game);
        window.set_layout_ready(layouts.editable());
        window.set_can_restore(layouts.undo[kind.index()].is_some());
        window.set_can_toggle_game(!layouts.current.iter().any(|p| p.locked)
            && (layouts.per_game || layout_game_key(desk.get_game_key().as_str()).is_some()));
        window.set_authorized(allowed);
        window.set_running(allowed && desk.get_running());
        window.set_emergency(desk.get_emergency());
        window.set_game_name(game);
        window.set_target_name(if visible { desk.get_target_name() } else { "".into() });
        window.set_fresh(fresh);
        window.set_rate_text(if fresh {
            format!("{:.1} / {:.1} Hz", desk.get_actual_key(), desk.get_actual_full()).into()
        } else { "".into() });
        window.set_surface(desk.get_surface());
        window.set_panel(desk.get_surface_panel());
        window.set_input(desk.get_surface_input());
        window.set_hover(desk.get_surface_hover());
        window.set_edge(desk.get_border_ink());
        window.set_ink(desk.get_ink());
        window.set_muted(desk.get_muted_ink());
        window.set_accent(desk.get_accent_ink());
        window.set_warning(desk.get_warning_ink());
    }};
}

pub(crate) struct PanelController {
    compact: Option<PanelWindow>,
    compact_two: Option<PanelWindow>,
    overlay: Option<PanelWindow>,
    layouts: LayoutStore,
}

impl Default for PanelController {
    fn default() -> Self {
        Self {
            compact: None, compact_two: None, overlay: None,
            layouts: LayoutStore::default(),
        }
    }
}

impl PanelController {
    pub(crate) fn sync(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        self.layouts.select_game(desk.get_game_key().as_str());
        if let Some(window) = self.compact.as_ref() {
            update_window!(window, self.layouts, desk, Kind::Compact);
        }
        if let Some(window) = self.compact_two.as_ref() {
            update_window!(window, self.layouts, desk, Kind::CompactTwo);
        }
        if let Some(window) = self.overlay.as_ref() {
            update_window!(window, self.layouts, desk, Kind::Overlay);
        }
    }

    fn close(&mut self, kind: Kind) {
        match kind {
            Kind::Compact => { if let Some(w) = self.compact.take() { let _ = w.hide(); } }
            Kind::CompactTwo => { if let Some(w) = self.compact_two.take() { let _ = w.hide(); } }
            Kind::Overlay => { if let Some(w) = self.overlay.take() { let _ = w.hide(); } }
        }
    }

    fn open(&mut self, ui: &DeskWindow, kind: Kind) -> bool {
        match kind {
            Kind::Compact if self.compact.is_none() => {
                let Ok(window) = PanelWindow::new() else { return false };
                wire_window!(window, ui, kind);
                update_window!(window, self.layouts, ui.global::<Desk>(), kind);
                if window.show().is_err() { return false; }
                self.compact = Some(window);
            }
            Kind::CompactTwo if self.compact_two.is_none() => {
                let Ok(window) = PanelWindow::new() else { return false };
                wire_window!(window, ui, kind);
                update_window!(window, self.layouts, ui.global::<Desk>(), kind);
                if window.show().is_err() { return false; }
                self.compact_two = Some(window);
            }
            Kind::Overlay if self.overlay.is_none() => {
                let Ok(window) = PanelWindow::new() else { return false };
                wire_window!(window, ui, kind);
                update_window!(window, self.layouts, ui.global::<Desk>(), kind);
                if window.show().is_err() { return false; }
                self.overlay = Some(window);
            }
            _ => {}
        }
        true
    }

    fn nudge(&self, kind: Kind, op: &str) {
        if !self.layouts.editable() || self.layouts.current[kind.index()].locked { return; }
        let window = match kind {
            Kind::Compact => self.compact.as_ref().map(|w| w.window()),
            Kind::CompactTwo => self.compact_two.as_ref().map(|w| w.window()),
            Kind::Overlay => self.overlay.as_ref().map(|w| w.window()),
        };
        let Some(window) = window else { return };
        let pos = window.position();
        let step = (16.0 * window.scale_factor()).round().clamp(1.0, 128.0) as i32;
        let (x, y) = match op {
            "move-left" => (pos.x.saturating_sub(step), pos.y),
            "move-right" => (pos.x.saturating_add(step), pos.y),
            "move-up" => (pos.x, pos.y.saturating_sub(step)),
            "move-down" => (pos.x, pos.y.saturating_add(step)),
            _ => return,
        };
        // Window managers such as Wayland may ignore requested positions.
        window.set_position(slint::PhysicalPosition::new(x, y));
    }

    pub(crate) fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        if op == "panel-close" {
            if let Some(kind) = Kind::parse(value) { self.close(kind); }
            return;
        }
        let desk = ui.global::<Desk>();
        if !desk.get_consented() || desk.get_emergency() || desk.get_confirming() { return; }
        self.layouts.select_game(desk.get_game_key().as_str());
        match (op, value) {
            ("panel-compact", "") | ("panel-compact", "2") | ("panel-overlay", "") => {
                let kind = match (op, value) {
                    ("panel-compact", "2") => Kind::CompactTwo,
                    ("panel-compact", _) => Kind::Compact,
                    _ => Kind::Overlay,
                };
                let open = match kind {
                    Kind::Compact => self.compact.is_some(),
                    Kind::CompactTwo => self.compact_two.is_some(),
                    Kind::Overlay => self.overlay.is_some(),
                };
                if open { self.close(kind); }
                else if !self.open(ui, kind) {
                    crate::messages::publish_status(ui, |lang| crate::messages::tr(lang,
                        "The companion window could not be opened.", "The companion window could not be opened.",
                        "無法開啟附加視窗。", "無法開啟附加視窗。", "无法打开附加窗口。"));
                }
            }
            ("panel-command", payload) => {
                if let Some((kind, action, value)) = command(payload) {
                    let open = match kind {
                        Kind::Compact => self.compact.is_some(),
                        Kind::CompactTwo => self.compact_two.is_some(),
                        Kind::Overlay => self.overlay.is_some(),
                    };
                    if !open { return; }
                    if action == "close" { self.close(kind); }
                    else if action == "main" { let _ = ui.show(); }
                    else if action == "game-layout" {
                        if !self.layouts.toggle_game(desk.get_game_key().as_str()) {
                            crate::messages::publish_status(ui, |lang| crate::messages::tr(lang,
                                "Unlock layouts and select a confirmed game before enabling game-specific layouts.",
                                "Unlock layouts and select a confirmed game before enabling game-specific layouts.",
                                "請先解鎖佈局並選擇已確認的遊戲，再啟用逐遊戲佈局。",
                                "請先解鎖佈局並選擇已確認的遊戲，再啟用逐遊戲佈局。",
                                "请先解锁布局并选择已确认的游戏，再启用按游戏布局。"));
                        }
                    }
                    else if action.starts_with("move-") { self.nudge(kind, action); }
                    else {
                        self.layouts.apply(kind, action, value);
                    }
                }
            }
            _ => return,
        }
        self.sync(ui);
    }

    pub(crate) fn stop(&mut self, _ui: &DeskWindow) {
        self.close(Kind::Compact);
        self.close(Kind::CompactTwo);
        self.close(Kind::Overlay);
    }
}

impl Drop for PanelController {
    fn drop(&mut self) {
        self.close(Kind::Compact);
        self.close(Kind::CompactTwo);
        self.close(Kind::Overlay);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn commands_are_exact_and_preferences_are_independent() {
        assert!(command("compact|mode|2").is_some());
        assert!(command("compact-2|layout|").is_some());
        assert!(command("overlay|close|").is_some());
        for invalid in ["overlay|mode|3", "compact|stop|", "other|pin|", "compact|pin||", "compact|pin|x"] {
            assert!(command(invalid).is_none());
        }
        let mut a = Preferences::default();
        let b = Preferences::default();
        assert!(a.apply("pin", ""));
        assert!(a.pinned);
        assert!(!b.pinned);
        assert!(!a.apply("mode", "9"));
        assert_eq!(a.mode, 1);
    }

    #[test]
    fn target_requires_consent_and_current_authorization() {
        assert!(may_show_target(true, true, false));
        assert!(!may_show_target(false, true, false));
        assert!(!may_show_target(true, false, false));
        assert!(!may_show_target(true, true, true));
    }

    #[test]
    fn game_layouts_are_opt_in_and_restore_without_crossing_games() {
        let a = format!("g1.{}.s1", "a".repeat(32));
        let a_source = format!("g1.{}.s2", "a".repeat(32));
        let b = format!("g1.{}.s1", "b".repeat(32));
        let mut store = LayoutStore::default();
        assert!(!store.per_game);
        assert!(!store.toggle_game("https://example.invalid"));
        assert!(store.toggle_game(&a));
        assert!(store.apply(Kind::Compact, "target", ""));
        assert!(!store.current[0].target);
        assert!(store.apply(Kind::Compact, "reset", ""));
        store.select_game(&a_source);
        assert!(store.current[0].target);
        store.select_game(&b);
        assert!(store.current[0].target);
        store.select_game("");
        assert!(!store.editable());
        store.select_game(&a);
        assert!(store.apply(Kind::Compact, "restore", ""));
        assert!(!store.current[0].target);
        assert!(store.toggle_game(&a));
        assert!(store.current[0].target);
        assert!(layout_game_key("g1.aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.s01").is_none());
    }

    #[test]
    fn locking_does_not_block_privacy_and_reset_can_be_restored() {
        let mut store = LayoutStore::default();
        assert!(store.apply(Kind::Overlay, "reverse", ""));
        assert!(store.apply(Kind::Overlay, "reset", ""));
        assert!(!store.current[2].reversed);
        assert!(!store.apply(Kind::Overlay, "reset", ""));
        assert!(store.apply(Kind::Overlay, "restore", ""));
        assert!(store.current[2].reversed);
        assert!(store.apply(Kind::Overlay, "lock", ""));
        assert!(!store.apply(Kind::Overlay, "target", ""));
        assert!(!store.toggle_game(""));
        assert!(store.apply(Kind::Overlay, "privacy", ""));
        assert!(store.privacy[2]);
        assert!(store.apply(Kind::Overlay, "lock", ""));
    }
}
