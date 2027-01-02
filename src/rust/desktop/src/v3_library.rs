//! Native game library. OpenAI-Codex_SourceCode05
//! Sources are descriptive data. This module never launches or resolves them.

use crate::{Desk, DeskWindow, LibraryState};
use serde::{Deserialize, Serialize};
use slint::{ComponentHandle, ModelRc, VecModel};
use std::collections::HashSet;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::{Component, Path, PathBuf};

const VERSION: u32 = 1;
const MAX_BYTES: u64 = 16 * 1024 * 1024;
const MAX_GAMES: usize = 256;
const MAX_SOURCES: usize = 32;
const MAX_COVER: u32 = 160;
const KINDS: [&str; 4] = ["installed", "window", "link", "custom"];
const LEVELS: [&str; 5] = ["unknown", "user-verified", "partial", "limited", "unsupported"];

#[derive(Clone, Default, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Cover { width: u32, height: u32, rgb: Vec<u8> }

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Source {
    id: u32,
    kind: String,
    platform: String,
    locator: String,
    inner: String,
    region: String,
    capture: String,
    learning: String,
    control: String,
    capture_evidence: String,
    learning_evidence: String,
    control_evidence: String,
}

#[derive(Clone, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Game {
    id: String,
    edition: String,
    name: String,
    genre: String,
    category: String,
    folder: String,
    favorite: bool,
    cover: Cover,
    sources: Vec<Source>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct LibraryFile { version: u32, next_source: u32, games: Vec<Game> }

fn field(s: &str, max: usize) -> bool {
    s.len() <= max && !s.chars().any(char::is_control)
}
fn id_part(s: &str) -> bool {
    !s.is_empty() && s.len() <= 80 && s.bytes().all(|b| b.is_ascii_alphanumeric() || b"._-".contains(&b))
}
fn game_id(g: &Game) -> String { format!("g1.{}", g.id) }
fn source_key(g: &Game, s: &Source) -> String { format!("{}.s{}", game_id(g), s.id) }

// OpenAI-Codex_main_rules: Platform is part of a source's identity.
fn source_location(s: &Source) -> (&str, &str, &str, &str, &str) {
    (&s.kind, s.platform.trim(), &s.locator, &s.inner, &s.region)
}
pub(super) fn valid_id(s: &str) -> bool {
    s.len() == 32 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
pub(super) fn new_id() -> Option<String> {
    let mut bytes = [0u8; 16];
    #[cfg(target_os = "windows")]
    {
        #[link(name = "bcrypt")]
        extern "system" {
            fn BCryptGenRandom(algorithm: *mut std::ffi::c_void, buffer: *mut u8,
                length: u32, flags: u32) -> i32;
        }
        // BCRYPT_USE_SYSTEM_PREFERRED_RNG, with the system provider.
        if unsafe { BCryptGenRandom(std::ptr::null_mut(), bytes.as_mut_ptr(), 16, 2) } < 0 {
            return None;
        }
    }
    #[cfg(target_os = "linux")]
    {
        fs::File::open("/dev/urandom").ok()?.read_exact(&mut bytes).ok()?;
    }
    #[cfg(not(any(target_os = "windows", target_os = "linux")))]
    return None;
    Some(bytes.iter().map(|b| format!("{b:02x}")).collect())
}
fn safe_link(s: &str) -> bool {
    let Some((scheme, rest)) = s.split_once("://") else { return false };
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    id_part(scheme) && !authority.is_empty() && !authority.contains('@')
        && !s.contains(['?', '#', '\\']) && !s.chars().any(char::is_whitespace)
}
fn contains_secret(s: &str) -> bool {
    let lower = s.to_ascii_lowercase();
    ["password=", "token=", "api_key=", "apikey=", "secret=", "authorization:", "bearer "]
        .iter().any(|marker| lower.contains(marker))
}
fn valid_source(s: &Source) -> bool {
    s.id > 0 && KINDS.contains(&s.kind.as_str()) && !s.locator.trim().is_empty()
        && field(&s.platform, 120) && field(&s.locator, 1024) && field(&s.inner, 240)
        && field(&s.region, 80)
        && [&s.capture_evidence, &s.learning_evidence, &s.control_evidence].iter()
            .all(|v| field(v, 512) && !contains_secret(v))
        && !contains_secret(&s.locator) && !contains_secret(&s.inner)
        && (s.kind != "link" || safe_link(&s.locator))
        && [&s.capture, &s.learning, &s.control].iter().all(|v| LEVELS.contains(&v.as_str()))
}
fn valid_cover(c: &Cover) -> bool {
    (c.width == 0 && c.height == 0 && c.rgb.is_empty())
        || (c.width > 0 && c.height > 0 && c.width <= MAX_COVER && c.height <= MAX_COVER
            && c.rgb.len() == c.width as usize * c.height as usize * 3)
}
fn valid_file(f: &LibraryFile) -> bool {
    if f.version != VERSION || f.games.len() > MAX_GAMES || f.next_source == 0 { return false }
    let mut games = HashSet::new();
    let mut sources = HashSet::new();
    for g in &f.games {
        if !valid_id(&g.id) || !field(&g.edition, 80) || g.name.trim().is_empty()
            || !field(&g.name, 160) || !field(&g.genre, 80) || !field(&g.category, 80)
            || !field(&g.folder, 120) || !valid_cover(&g.cover) || !games.insert(game_id(g))
            || g.sources.len() > MAX_SOURCES { return false }
        let mut locations = HashSet::new();
        for s in &g.sources {
            if !valid_source(s) || s.id >= f.next_source || !sources.insert(s.id)
                || !locations.insert(source_location(s)) { return false }
        }
    }
    true
}
// Limit file access to local volumes. Unknown file systems are rejected.
#[cfg(target_os = "windows")]
fn local_volume(path: &Path) -> bool {
    use std::os::windows::ffi::OsStrExt;
    #[link(name = "kernel32")]
    extern "system" { fn GetDriveTypeW(root: *const u16) -> u32; }
    let Some(root) = path.ancestors().last() else { return false };
    let wide: Vec<u16> = root.as_os_str().encode_wide().chain(Some(0)).collect();
    matches!(unsafe { GetDriveTypeW(wide.as_ptr()) }, 2 | 3 | 6)
}
#[cfg(target_os = "linux")]
fn local_volume(path: &Path) -> bool {
    let Ok(mounts) = fs::read_to_string("/proc/self/mountinfo") else { return false };
    let mut best = None;
    for line in mounts.lines() {
        let Some((left, right)) = line.split_once(" - ") else { continue };
        let Some(mount) = left.split_whitespace().nth(4) else { continue };
        let mount = mount.replace("\\040", " ").replace("\\011", "\t")
            .replace("\\012", "\n").replace("\\134", "\\");
        let mount = Path::new(&mount);
        if !path.starts_with(mount) { continue }
        let depth = mount.components().count();
        if best.as_ref().is_some_and(|(d, _)| *d >= depth) { continue }
        let fs_type = right.split_whitespace().next().unwrap_or("");
        best = Some((depth, matches!(fs_type, "ext2" | "ext3" | "ext4" | "xfs" | "btrfs"
            | "zfs" | "f2fs" | "vfat" | "exfat" | "ntfs" | "ntfs3" | "tmpfs")));
    }
    best.is_some_and(|(_, allowed)| allowed)
}
#[cfg(not(any(target_os = "windows", target_os = "linux")))]
fn local_volume(_: &Path) -> bool { false }

pub(super) fn local_file(value: &str) -> Option<PathBuf> {
    let p = Path::new(value);
    if !p.is_absolute() || value.len() > 2048 || value.starts_with("\\\\") || value.starts_with("//")
        || p.components().any(|c| matches!(c, Component::ParentDir | Component::CurDir)) { return None }
    if !local_volume(p) { return None }
    #[cfg(windows)]
    for component in p.components() {
        if let Component::Normal(name) = component {
            let s = name.to_str()?;
            let stem = s.split('.').next()?.to_ascii_uppercase();
            if s.contains(':') || s.ends_with([' ', '.']) || matches!(stem.as_str(),
                "CON" | "PRN" | "AUX" | "NUL" | "COM1" | "COM2" | "COM3" | "COM4" | "COM5" | "COM6" | "COM7" | "COM8" | "COM9" |
                "LPT1" | "LPT2" | "LPT3" | "LPT4" | "LPT5" | "LPT6" | "LPT7" | "LPT8" | "LPT9") { return None }
        }
    }
    // Reject links in existing path components, including the final file.
    for part in p.ancestors() {
        if let Ok(m) = fs::symlink_metadata(part) {
            if m.file_type().is_symlink() { return None }
            #[cfg(windows)]
            {
                use std::os::windows::fs::MetadataExt;
                if m.file_attributes() & 0x400 != 0 { return None }
            }
        }
    }
    Some(p.to_owned())
}
pub(super) fn open_regular(path: &Path) -> Option<fs::File> {
    local_file(path.to_str()?)?;
    let before = fs::symlink_metadata(path).ok()?;
    if !before.is_file() || before.file_type().is_symlink() { return None }
    let mut options = OpenOptions::new();
    options.read(true);
    #[cfg(target_os = "linux")]
    { use std::os::unix::fs::OpenOptionsExt; options.custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK); }
    #[cfg(target_os = "windows")]
    { use std::os::windows::fs::OpenOptionsExt; options.custom_flags(0x00200000); }
    let file = options.open(path).ok()?;
    let after = file.metadata().ok()?;
    if !after.is_file() { return None }
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::MetadataExt;
        if before.dev() != after.dev() || before.ino() != after.ino() { return None }
    }
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::fs::MetadataExt;
        if after.file_attributes() & 0x400 != 0 { return None }
    }
    Some(file)
}

fn read_file(path: &Path) -> Option<LibraryFile> {
    let file = open_regular(path)?;
    let meta = file.metadata().ok()?;
    if !meta.is_file() || meta.len() > MAX_BYTES { return None }
    let mut bytes = Vec::new();
    file.take(MAX_BYTES + 1).read_to_end(&mut bytes).ok()?;
    if bytes.len() as u64 > MAX_BYTES { return None }
    let data: LibraryFile = serde_json::from_slice(&bytes).ok()?;
    valid_file(&data).then_some(data)
}
fn write_new(path: &Path, data: &LibraryFile) -> Result<(), &'static str> {
    if !valid_file(data) { return Err("invalid") }
    let bytes = serde_json::to_vec(data).map_err(|_| "invalid")?;
    if bytes.len() as u64 > MAX_BYTES { return Err("limit") }
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    { use std::os::unix::fs::OpenOptionsExt; options.mode(0o600); }
    let mut file = options.open(path).map_err(|_| "write")?;
    // An incomplete new file is retained on failure. Existing files are never replaced.
    file.write_all(&bytes).and_then(|_| file.sync_all()).map_err(|_| "partial")?;
    drop(file);
    let verified = read_file(path).and_then(|f| serde_json::to_vec(&f).ok());
    if verified.as_deref() != Some(bytes.as_slice()) { return Err("partial") }
    Ok(())
}
fn read_cover(path: &Path) -> Option<Cover> {
    use image::{ImageFormat, ImageReader, Limits};
    use std::io::Cursor;
    let ext = path.extension()?.to_str()?.to_ascii_lowercase();
    if !matches!(ext.as_str(), "png" | "jpg" | "jpeg") { return None }
    let file = open_regular(path)?;
    if file.metadata().ok()?.len() > 8 * 1024 * 1024 { return None }
    let mut bytes = Vec::new();
    file.take(8 * 1024 * 1024 + 1).read_to_end(&mut bytes).ok()?;
    if bytes.len() > 8 * 1024 * 1024 { return None }
    let mut reader = ImageReader::new(Cursor::new(bytes)).with_guessed_format().ok()?;
    if !matches!(reader.format(), Some(ImageFormat::Png | ImageFormat::Jpeg)) { return None }
    let mut limits = Limits::default();
    limits.max_image_width = Some(2048);
    limits.max_image_height = Some(2048);
    limits.max_alloc = Some(32 * 1024 * 1024);
    reader.limits(limits);
    let image = reader.decode().ok()?;
    let thumb = image.thumbnail(MAX_COVER, MAX_COVER).to_rgb8();
    let (width, height) = thumb.dimensions();
    let cover = Cover { width, height, rgb: thumb.into_raw() };
    valid_cover(&cover).then_some(cover)
}

#[derive(Default)]
struct Draft {
    edition: String, name: String, genre: String, category: String,
    folder: String, kind: String, platform: String, locator: String, inner: String,
    region: String, evidence: String, path: String, cover_path: String,
}
enum Pending { Select(usize, u32), Load(PathBuf), Save(PathBuf) }

pub(crate) struct LibraryController {
    games: Vec<Game>, next_source: u32, draft: Draft, selected: Option<usize>,
    source: Option<u32>, visible: Vec<usize>, pending: Option<Pending>, active: Option<String>,
    query: String, filter: String, layout: usize, favorites: bool, status: &'static str,
    scan_path: String, auto_scan: bool, scan_stamp: Option<std::time::SystemTime>, scan_rows: Vec<PathBuf>,
    revision: u64, last_render: Option<(Vec<usize>, u64)>, dirty: bool,
}
impl Default for LibraryController {
    fn default() -> Self {
        Self { games: vec![], next_source: 1, draft: Draft::default(), selected: None, source: None,
            visible: vec![], pending: None, active: None, query: String::new(), filter: String::new(),
            layout: 0, favorites: false, status: "empty", scan_path: String::new(),
            auto_scan: false, scan_stamp: None, scan_rows: vec![], revision: 0, last_render: None, dirty: false }
    }
}
fn message(code: &str, lang: i32, preview: i32) -> slint::SharedString {
    let (en, hk, tw, cn) = match code {
        "empty" => ("No games added.", "尚未新增遊戲。", "尚未新增遊戲。", "尚未添加游戏。"),
        "added" => ("Game added. Select a source to review authorization.", "已新增遊戲。請選擇來源以檢視授權。", "已新增遊戲。請選擇來源以檢視授權。", "已添加游戏。请选择来源以查看授权。"),
        "source" => ("Source added to the session. Review it before authorizing.", "已儲存來源。授權前請先核對。", "已儲存來源。授權前請先核對。", "已保存来源。授权前请先核对。"),
        "review" => ("Review the selected source, game identity and region before confirming.", "確認前請核對來源、遊戲識別碼及區域。", "確認前請核對來源、遊戲識別碼及區域。", "确认前请核对来源、游戏标识及区域。"),
        "authorized" => ("Library selection authorized. Target verification is still required.", "已授權選取項目。仍須核實操作目標。", "已授權選取項目。仍須核實操作目標。", "已授权选中项。仍须核实操作目标。"),
        "revoked" => ("Authorization revoked. Library data is retained.", "已撤銷授權。遊戲庫資料保留。", "已撤銷授權。遊戲庫資料保留。", "已撤销授权。游戏库数据保留。"),
        "invalid" => ("Invalid or duplicate data. Check IDs, fields and source details.", "資料無效或重複。請核對識別碼、欄位及來源。", "資料無效或重複。請核對識別碼、欄位及來源。", "数据无效或重复。请核对标识、字段及来源。"),
        "limit" => ("Library capacity reached.", "遊戲庫已達容量上限。", "遊戲庫已達容量上限。", "游戏库已达容量上限。"),
        "save-review" => ("Confirm creation of a new library file. Existing files cannot be overwritten.", "確認建立新的遊戲庫檔案。無法覆寫現有檔案。", "確認建立新的遊戲庫檔案。無法覆寫現有檔案。", "确认创建新的游戏库文件。无法覆盖现有文件。"),
        "load-review" => ("Confirm loading this file. The current session library will be replaced.", "確認載入此檔案。將取代目前工作階段的遊戲庫。", "確認載入此檔案。將取代目前工作階段的遊戲庫。", "确认加载此文件。将替换当前会话的游戏库。"),
        "saved" => ("New library file saved and validated.", "已儲存並驗證新遊戲庫檔案。", "已儲存並驗證新遊戲庫檔案。", "已保存并验证新游戏库文件。"),
        "unsaved" => ("Save the current library to a new file before loading another.", "載入其他遊戲庫前，請先將目前遊戲庫儲存至新檔案。", "載入其他遊戲庫前，請先將目前遊戲庫儲存至新檔案。", "加载其他游戏库前，请先将当前游戏库保存到新文件。"),
        "loaded" => ("Library loaded. Authorization must be confirmed again.", "已載入遊戲庫。授權須重新確認。", "已載入遊戲庫。授權須重新確認。", "已加载游戏库。授权须重新确认。"),
        "partial" => ("Save could not be verified. A new incomplete file may remain. Original files were not replaced.", "無法驗證儲存結果。可能留下不完整的新檔案。原有檔案未被覆寫。", "無法驗證儲存結果。可能留下不完整的新檔案。原有檔案未被覆寫。", "无法验证保存结果。可能留下不完整的新文件。原有文件未被覆盖。"),
        "write" => ("Cannot create the file. Choose a new local path.", "無法建立檔案。請選擇新的本機路徑。", "無法建立檔案。請選擇新的本機路徑。", "无法创建文件。请选择新的本地路径。"),
        "load" => ("File could not be read or validated. The current library is unchanged.", "無法讀取或驗證檔案。目前遊戲庫未變更。", "無法讀取或驗證檔案。目前遊戲庫未變更。", "无法读取或验证文件。当前游戏库未更改。"),
        "scan-error" => ("Select a readable local folder for scanning.", "請選擇可讀取的本機資料夾。", "請選擇可讀取的本機資料夾。", "请选择可读取的本地文件夹。"),
        "scan-empty" => ("No executable or desktop entries found in this folder.", "此資料夾沒有找到執行檔或桌面項目。", "此資料夾沒有找到執行檔或桌面項目。", "此文件夹未找到可执行文件或桌面项目。"),
        "scan-selected" => ("Source location selected. Review it before adding.", "已選擇來源位置。新增前請核對。", "已選擇來源位置。新增前請核對。", "已选择来源位置。添加前请核对。"),
        "evidence" => ("Enter the tested version and evidence before changing compatibility.", "變更相容性前請填寫測試版本及證據。", "變更相容性前請填寫測試版本及證據。", "更改兼容性前请填写测试版本及证据。"),
        "compat-saved" => ("User-reported compatibility saved for this source.", "已儲存此來源由使用者填報的相容性。", "已儲存此來源由使用者填報的相容性。", "已保存此来源由用户填报的兼容性。"),
        "cover" => ("Choose a local PNG or JPEG up to 8 MB and 2048 × 2048 pixels.", "請選擇不超過 8 MB、2048 × 2048 像素的本機 PNG 或 JPEG。", "請選擇不超過 8 MB、2048 × 2048 像素的本機 PNG 或 JPEG。", "请选择不超过 8 MB、2048 × 2048 像素的本地 PNG 或 JPEG。"),
        _ => ("Review the library settings.", "請核對遊戲庫設定。", "請核對遊戲庫設定。", "请核对游戏库设置。"),
    };
    if let Some((ja, ko)) = super::v3_preferences::v3_lang_data::lookup(en) {
        if preview == 5 { return ja.into() }
        if preview == 6 { return ko.into() }
    }
    crate::messages::tr(lang, en, en, hk, tw, cn)
}

fn library_text(en: &str, lang: i32, preview: i32) -> slint::SharedString {
    if let Some((ja, ko)) = super::v3_preferences::v3_lang_data::lookup(en) {
        if preview == 5 { return ja.into() }
        if preview == 6 { return ko.into() }
    }
    let (hk, tw, cn) = match en {
        "Unsaved changes" => ("尚未儲存", "尚未儲存", "尚未保存"),
        "Installed" => ("已安裝", "已安裝", "已安装"), "Window" => ("視窗", "視窗", "窗口"),
        "Link" => ("連結", "連結", "链接"), "Custom" => ("自訂", "自訂", "自定义"),
        "Unknown" => ("未測試", "未測試", "未测试"), "User verified" => ("使用者已驗證", "使用者已驗證", "用户已验证"),
        "Partial" => ("部分支援", "部分支援", "部分支持"), "Limited" => ("有限制", "有限制", "有限制"),
        "Unsupported" => ("不支援", "不支援", "不支持"), "Capture" => ("擷取", "擷取", "捕获"),
        "Learning" => ("學習", "學習", "学习"), "Control" => ("控制", "控制", "控制"),
        _ => (en, en, en),
    };
    crate::messages::tr(lang, en, en, hk, tw, cn)
}
fn source_kind_text(kind: &str, lang: i32, preview: i32) -> slint::SharedString {
    library_text(match kind { "installed" => "Installed", "window" => "Window",
        "link" => "Link", _ => "Custom" }, lang, preview)
}
fn level_text(level: &str, lang: i32, preview: i32) -> slint::SharedString {
    library_text(match level { "user-verified" => "User verified", "partial" => "Partial",
        "limited" => "Limited", "unsupported" => "Unsupported", _ => "Unknown" }, lang, preview)
}
impl LibraryController {
    // OpenAI-Codex_main_rules: Revocation does not discard unsaved library changes.
    pub(crate) fn has_unsaved(&self) -> bool { self.dirty }
    fn file(&self) -> LibraryFile {
        LibraryFile { version: VERSION, next_source: self.next_source, games: self.games.clone() }
    }
    fn revoke_access(&mut self) {
        self.active = None;
        self.pending = None;
        self.auto_scan = false;
    }
    pub(crate) fn revoke(&mut self, ui: &DeskWindow) {
        self.revoke_access();
        let desk = ui.global::<Desk>();
        desk.set_game_key("".into());
        desk.set_game_name("".into());
        self.status = "revoked";
        self.sync(ui);
    }
    fn scan(&mut self, force: bool) {
        let Some(path) = local_file(&self.scan_path) else { self.scan_rows.clear(); self.scan_stamp = None; return };
        let stamp = fs::metadata(&path).ok().and_then(|m| m.modified().ok());
        if !force && stamp.is_some() && stamp == self.scan_stamp { return }
        self.scan_stamp = stamp;
        self.scan_rows.clear();
        if let Ok(entries) = fs::read_dir(path) {
            for entry in entries.take(512).flatten() {
                let path = entry.path();
                if local_file(&path.to_string_lossy()).is_none() { continue }
                let Ok(meta) = fs::symlink_metadata(&path) else { continue };
                let ext = path.extension().and_then(|e| e.to_str()).unwrap_or("");
                if meta.is_file() && !meta.file_type().is_symlink()
                    && (ext.eq_ignore_ascii_case("exe") || ext.eq_ignore_ascii_case("desktop"))
                    && path.to_str().is_some() {
                    self.scan_rows.push(path);
                }
            }
            self.scan_rows.sort();
        } else { self.status = "scan-error" }
    }
    fn clear_grant(&mut self, ui: &DeskWindow) {
        if self.active.take().is_some() {
            let desk = ui.global::<Desk>();
            desk.set_game_key("".into()); desk.set_game_name("".into());
            self.status = "revoked";
        }
    }
    pub(crate) fn sync(&mut self, ui: &DeskWindow) {
        if self.auto_scan { self.scan(false); }
        let s = ui.global::<LibraryState>();
        let lang = ui.global::<Desk>().get_lang();
        let preview = ui.global::<Desk>().get_locale_preview();
        let query = self.query.to_lowercase();
        let filter = self.filter.to_lowercase();
        self.visible = self.games.iter().enumerate().filter(|(_, g)| {
            (!self.favorites || g.favorite) && (filter.is_empty() || g.category.to_lowercase().contains(&filter)
                || g.folder.to_lowercase().contains(&filter))
                && (query.is_empty() || [g.name.clone(), game_id(g), g.edition.clone()]
                    .iter().any(|v| v.to_lowercase().contains(&query)))
        }).map(|(i, _)| i).collect();
        let render = (self.visible.clone(), self.revision);
        if self.last_render.as_ref() != Some(&render) {
        let rows: Vec<slint::SharedString> = self.visible.iter().map(|&i| {
            let g = &self.games[i];
            format!("{}{} · {} · {} · {}", if g.favorite { "★ " } else { "" }, g.name, g.edition, g.genre, g.category).into()
        }).collect();
        s.set_games(ModelRc::new(VecModel::from(rows)));
        let covers: Vec<slint::Image> = self.visible.iter().map(|&i| {
            let c = &self.games[i].cover;
            let mut image = slint::Image::default();
            if valid_cover(c) && c.width > 0 {
                let mut pixels = slint::SharedPixelBuffer::<slint::Rgb8Pixel>::new(c.width, c.height);
                pixels.make_mut_bytes().copy_from_slice(&c.rgb);
                image = slint::Image::from_rgb8(pixels);
            }
            image
        }).collect();
        s.set_covers(ModelRc::new(VecModel::from(covers)));
            self.last_render = Some(render);
        }
        s.set_selected_row(self.selected.and_then(|i| self.visible.iter().position(|v| *v == i)).map_or(-1, |i| i as i32));
        let mut sources = Vec::<slint::SharedString>::new();
        if let Some(g) = self.selected.and_then(|i| self.games.get(i)) {
            for src in &g.sources {
                sources.push(format!("{} · {} · {} · {} · {}", src.id, source_kind_text(&src.kind, lang, preview), src.platform, src.region, src.locator).into());
            }
            s.set_owner(game_id(g).into());
            s.set_favorite(g.favorite);

            let src = g.sources.iter().find(|src| Some(src.id) == self.source);
            s.set_compatibility(src.map_or_else(|| "—".into(), |src|
                format!("{}: {} · {}\n{}: {} · {}\n{}: {} · {}",
                    library_text("Capture", lang, preview), level_text(&src.capture, lang, preview), src.capture_evidence,
                    library_text("Learning", lang, preview), level_text(&src.learning, lang, preview), src.learning_evidence,
                    library_text("Control", lang, preview), level_text(&src.control, lang, preview), src.control_evidence).into()));
        } else {
            s.set_owner("".into()); s.set_favorite(false);
            s.set_compatibility("—".into());
        }
        s.set_source_rows(ModelRc::new(VecModel::from(sources)));
        s.set_source_row(self.selected.and_then(|i| self.games.get(i))
            .and_then(|g| g.sources.iter().position(|x| Some(x.id) == self.source)).map_or(-1, |i| i as i32));
        s.set_scan_path(self.scan_path.clone().into());
        s.set_auto_scan(self.auto_scan);
        let scan_rows: Vec<slint::SharedString> = self.scan_rows.iter()
            .map(|p| p.to_string_lossy().into_owned().into()).collect();
        s.set_scan_rows(ModelRc::new(VecModel::from(scan_rows)));
        s.set_layout(self.layout as i32);
        s.set_favorites(self.favorites);
        let detail = match self.pending.as_ref() {
            Some(Pending::Select(i, id)) => self.games.get(*i).and_then(|g|
                g.sources.iter().find(|s| s.id == *id).map(|s|
                    format!("{} · {} · {} · {} · {} · {} · {}", g.name, game_id(g), s.kind,
                        s.platform, s.locator, s.inner, s.region))).unwrap_or_default(),
            Some(Pending::Save(p) | Pending::Load(p)) => p.to_string_lossy().into_owned(),
            None => String::new(),
        };
        s.set_review_detail(detail.into());
        s.set_review(self.pending.is_some());
        s.set_status(if self.dirty { format!("{} · {}", message(self.status, lang, preview), library_text("Unsaved changes", lang, preview)).into() } else { message(self.status, lang, preview) });
        s.set_query(self.query.clone().into()); s.set_filter(self.filter.clone().into());
        s.set_edition(self.draft.edition.clone().into());
        s.set_name(self.draft.name.clone().into()); s.set_genre(self.draft.genre.clone().into());
        s.set_category(self.draft.category.clone().into()); s.set_folder(self.draft.folder.clone().into());
        s.set_kind(if self.draft.kind.is_empty() { "installed".into() } else { self.draft.kind.clone().into() });
        s.set_platform(self.draft.platform.clone().into()); s.set_locator(self.draft.locator.clone().into());
        s.set_inner(self.draft.inner.clone().into()); s.set_region(self.draft.region.clone().into());
        s.set_evidence(self.draft.evidence.clone().into()); s.set_path(self.draft.path.clone().into());
        s.set_cover_path(self.draft.cover_path.clone().into());
    }
    pub(crate) fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        if let Some(field_name) = op.strip_prefix("lib-edit-") {
            if self.pending.is_some() || !field(value, 2048) { return }
            let dest = match field_name {
                "query" => &mut self.query, "filter" => &mut self.filter,
                "scan-path" => { self.scan_path = value.to_owned(); self.scan_stamp = None; self.scan_rows.clear();
                    if self.auto_scan { self.auto_scan = false; } self.sync(ui); return },
                "edition" => &mut self.draft.edition,
                "name" => &mut self.draft.name, "genre" => &mut self.draft.genre,
                "category" => &mut self.draft.category, "folder" => &mut self.draft.folder,
                "platform" => &mut self.draft.platform, "locator" => &mut self.draft.locator,
                "inner" => &mut self.draft.inner, "region" => &mut self.draft.region,
                "evidence" => &mut self.draft.evidence, "path" => &mut self.draft.path,
                "cover-path" => &mut self.draft.cover_path, _ => return,
            };
            *dest = value.to_owned();
            self.sync(ui);
            return
        }
        if self.pending.is_some() && !matches!(op, "lib-confirm" | "lib-cancel" | "lib-revoke") { return }
        match op {
            "lib-row" => {
                if let Some(i) = value.parse::<usize>().ok().and_then(|i| self.visible.get(i)).copied()
                    .filter(|i| *i < self.games.len()) {
                    if self.selected != Some(i) {
                        self.clear_grant(ui);
                        self.selected = Some(i);
                        self.source = None;
                        if let Some(g) = self.games.get(i) { self.draft.category = g.category.clone(); self.draft.folder = g.folder.clone(); }
                    }
                } else {
                    self.clear_grant(ui);
                    self.selected = None;
                    self.source = None;
                }
            }
            "lib-source-row" => {
                let source = self.selected.and_then(|i| self.games.get(i))
                    .and_then(|g| value.parse::<usize>().ok().and_then(|i| g.sources.get(i))).map(|s| s.id);
                if source != self.source {
                    self.clear_grant(ui);
                    self.source = source;
                    if source.is_some() { self.draft.evidence.clear(); }
                }
            }
            "lib-scan-tick" => { if self.auto_scan { self.scan(false); } }
            "lib-scan" => {
                self.scan(true);
                if self.scan_rows.is_empty() { self.status = "scan-empty"; }
            }
            "lib-auto" => {
                if self.auto_scan { self.auto_scan = false; }
                else if local_file(&self.scan_path).is_some_and(|p| p.is_dir()) {
                    self.auto_scan = true; self.scan(true);
                } else { self.status = "scan-error"; }
            }
            "lib-scan-row" => {
                if let Some(p) = value.parse::<usize>().ok().and_then(|i| self.scan_rows.get(i)) {
                    self.draft.kind = "installed".into();
                    self.draft.locator = p.to_string_lossy().into_owned();
                    self.status = "scan-selected";
                }
            }
            "lib-compat" => {
                if self.draft.evidence.trim().is_empty() || !field(&self.draft.evidence, 512) || contains_secret(&self.draft.evidence) { self.status = "evidence"; }
                else if let Some(src) = self.selected.and_then(|i| self.games.get_mut(i))
                    .and_then(|g| g.sources.iter_mut().find(|s| Some(s.id) == self.source)) {
                    let next = |v: &str| {
                        let i = LEVELS.iter().position(|x| *x == v).unwrap_or(0);
                        LEVELS[(i + 1) % LEVELS.len()].to_owned()
                    };
                    match value {
                        "capture" => { src.capture = next(&src.capture); src.capture_evidence = self.draft.evidence.clone(); },
                        "learning" => { src.learning = next(&src.learning); src.learning_evidence = self.draft.evidence.clone(); },
                        "control" => { src.control = next(&src.control); src.control_evidence = self.draft.evidence.clone(); },
                        _ => { self.sync(ui); return }
                    }

                    self.status = "compat-saved"; self.dirty = true;
                } else { self.status = "invalid"; }
            }
            "lib-layout" => { if let Ok(i) = value.parse::<usize>() { if i < 3 { self.layout = i } } }
            "lib-favorites" => self.favorites = !self.favorites,
            "lib-kind" => { if KINDS.contains(&value) { self.draft.kind = value.into() } }
            "lib-favorite" => { if let Some(g) = self.selected.and_then(|i| self.games.get_mut(i)) { g.favorite = !g.favorite; self.dirty = true; } }
            "lib-organize" => {
                if field(&self.draft.category, 80) && field(&self.draft.folder, 120) {
                    if let Some(g) = self.selected.and_then(|i| self.games.get_mut(i)) {
                        g.category = self.draft.category.clone(); g.folder = self.draft.folder.clone(); self.dirty = true;
                    }
                } else { self.status = "invalid" }
            }
            "lib-add" => {
                if self.games.len() >= MAX_GAMES { self.status = "limit" }
                else {
                    let d = &self.draft;
                    let Some(id) = new_id() else { self.status = "invalid"; self.sync(ui); return };
                    let g = Game { id, edition: d.edition.clone(), name: d.name.clone(),
                        genre: d.genre.clone(), category: d.category.clone(), folder: d.folder.clone(),
                        favorite: false, cover: Cover::default(), sources: vec![] };
                    if valid_file(&LibraryFile { version: VERSION, next_source: self.next_source, games: vec![g.clone()] })
                        && !self.games.iter().any(|x| game_id(x) == game_id(&g)) {
                        self.games.push(g); self.selected = Some(self.games.len() - 1); self.source = None;
                        self.query.clear(); self.filter.clear(); self.favorites = false; self.status = "added"; self.dirty = true;
                    } else { self.status = "invalid" }
                }
            }
            "lib-add-source" => {
                if let Some(g) = self.selected.and_then(|i| self.games.get_mut(i)) {
                    let d = &self.draft;
                    let src = Source { id: self.next_source, kind: if d.kind.is_empty() { "installed".into() } else { d.kind.clone() },
                        platform: d.platform.clone(), locator: d.locator.clone(), inner: d.inner.clone(), region: d.region.clone(),
                        capture: "unknown".into(), learning: "unknown".into(), control: "unknown".into(),
                        capture_evidence: String::new(), learning_evidence: String::new(), control_evidence: String::new() };
                    if g.sources.len() >= MAX_SOURCES || self.next_source == u32::MAX { self.status = "limit" }
                    else if valid_source(&src) && !g.sources.iter().any(|x|
                        source_location(x) == source_location(&src)) {
                        self.source = Some(src.id); g.sources.push(src); self.next_source += 1; self.status = "source"; self.dirty = true;
                    } else { self.status = "invalid" }
                } else { self.status = "invalid" }
            }
            "lib-cover" => {
                let cover = local_file(&self.draft.cover_path).and_then(|p| read_cover(&p));
                if let (Some(c), Some(g)) = (cover, self.selected.and_then(|i| self.games.get_mut(i))) { g.cover = c; self.dirty = true; }
                else { self.status = "cover" }
            }
            "lib-select" => {
                if let (Some(i), Some(id)) = (self.selected, self.source) {
                    if self.games.get(i).is_some_and(|g| g.sources.iter().any(|s| s.id == id)) {
                        self.pending = Some(Pending::Select(i, id)); self.status = "review";
                    } else { self.status = "invalid" }
                } else { self.status = "invalid" }
            }
            "lib-save" | "lib-load" => {
                if let Some(p) = local_file(&self.draft.path) {
                    if op == "lib-load" && self.dirty { self.status = "unsaved"; }
                    else if op == "lib-save" { self.pending = Some(Pending::Save(p)); self.status = "save-review" }
                    else { self.pending = Some(Pending::Load(p)); self.status = "load-review" }
                } else { self.status = "invalid" }
            }
            "lib-confirm" => {
                match self.pending.take() {
                    Some(Pending::Select(i, id)) => {
                        if let Some(g) = self.games.get(i) {
                            if let Some(src) = g.sources.iter().find(|s| s.id == id) {
                                let key = source_key(g, src);
                                self.active = Some(key.clone());
                                let desk = ui.global::<Desk>();
                                desk.set_game_key(key.into()); desk.set_game_name(g.name.clone().into());
                                self.status = "authorized";
                            } else { self.status = "invalid" }
                        } else { self.status = "invalid" }
                    }
                    Some(Pending::Save(p)) => {
                        self.status = match local_file(&p.to_string_lossy()).ok_or("write")
                            .and_then(|p| write_new(&p, &self.file())) {
                            Ok(()) => { self.dirty = false; "saved" }, Err("partial") => "partial", Err("limit") => "limit",
                            Err("invalid") => "invalid", _ => "write",
                        };
                    }
                    Some(Pending::Load(p)) => {
                        if let Some(f) = local_file(&p.to_string_lossy()).and_then(|p| read_file(&p)) {
                            self.games = f.games; self.next_source = f.next_source;
                            self.selected = None; self.source = None;
                            self.revoke(ui); self.dirty = false; self.status = "loaded";
                        } else { self.status = "load" }
                    }
                    None => return,
                }
            }
            "lib-cancel" => { self.pending = None; self.status = "ready"; }
            "lib-revoke" => { self.revoke(ui); return }
            _ => return,
        }
        if matches!(op, "lib-add" | "lib-add-source" | "lib-cover" | "lib-favorite" | "lib-organize" | "lib-compat" | "lib-confirm") {
            self.revision = self.revision.wrapping_add(1);
        }
        let current_key = self.selected.and_then(|i| self.games.get(i)).and_then(|g|
            g.sources.iter().find(|s| Some(s.id) == self.source).map(|s| source_key(g, s)));
        if self.active.is_some() && self.active != current_key { self.clear_grant(ui); }
        self.sync(ui);
    }
}

// OpenAI-Codex_main_rules: Exercise only synthetic library entries in debug smoke mode.
#[cfg(debug_assertions)]
pub(crate) fn smoke_sources(ui: &DeskWindow) -> Result<(), &'static str> {
    let desk = ui.global::<Desk>();
    if !desk.get_game_key().is_empty() || !desk.get_game_name().is_empty() {
        return Err("initial-context");
    }
    let mut library = LibraryController::default();
    let result = (|| {
        macro_rules! check {
            ($condition:expr, $step:literal) => {
                if !($condition) { return Err($step); }
            };
        }
        macro_rules! action {
            ($op:literal, $value:expr) => { library.handle(ui, $op, $value); };
        }
        action!("lib-edit-name", "Synthetic game A");
        action!("lib-add", "");
        check!(library.games.len() == 1, "add-game");
        action!("lib-edit-platform", "Unlisted platform A");
        action!("lib-edit-locator", "synthetic://shared");
        for kind in KINDS {
            library.handle(ui, "lib-kind", kind);
            library.handle(ui, "lib-add-source", "");
        }
        check!(library.games[0].sources.len() == 4 && !library.auto_scan, "four-kinds");
        check!(library.games[0].sources.iter().all(|s|
            s.capture == "unknown" && s.learning == "unknown" && s.control == "unknown"), "untested");
        action!("lib-kind", "window");
        action!("lib-edit-platform", "Unlisted platform B");
        action!("lib-add-source", "");
        check!(library.games[0].sources.len() == 5, "distinct-platform");
        action!("lib-edit-platform", "  Unlisted platform B  ");
        action!("lib-add-source", "");
        check!(library.games[0].sources.len() == 5 && library.status == "invalid", "duplicate");
        action!("lib-source-row", "1");
        check!(library.active.is_none() && desk.get_game_key().is_empty(), "unconfirmed");
        action!("lib-select", "");
        check!(library.pending.is_some() && library.active.is_none() && desk.get_game_key().is_empty(), "review");
        action!("lib-confirm", "");
        let first = desk.get_game_key().to_string();
        check!(!first.is_empty() && library.active.as_deref() == Some(first.as_str()), "confirm");
        action!("lib-row", "0");
        action!("lib-source-row", "1");
        check!(desk.get_game_key().as_str() == first.as_str() && library.active.as_deref() == Some(first.as_str()), "reselect");
        action!("lib-source-row", "4");
        check!(library.active.is_none() && desk.get_game_key().is_empty(), "change-source");
        action!("lib-select", "");
        check!(library.pending.is_some() && desk.get_game_key().is_empty(), "second-review");
        action!("lib-confirm", "");
        check!(!desk.get_game_key().is_empty() && desk.get_game_key().as_str() != first, "second-confirm");
        action!("lib-edit-name", "Synthetic game B");
        action!("lib-add", "");
        check!(library.games.len() == 2 && library.active.is_none() && desk.get_game_key().is_empty(), "change-game");
        action!("lib-kind", "window");
        action!("lib-edit-platform", "Unlisted platform A");
        action!("lib-add-source", "");
        action!("lib-source-row", "0");
        action!("lib-select", "");
        check!(library.pending.is_some() && desk.get_game_key().is_empty(), "other-game-review");
        action!("lib-confirm", "");
        check!(!desk.get_game_key().is_empty(), "other-game-confirm");
        action!("lib-revoke", "");
        check!(library.active.is_none() && desk.get_game_key().is_empty() && !library.auto_scan, "revoke");
        Ok(())
    })();
    library.revoke(ui);
    LibraryController::default().sync(ui);
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn revocation_preserves_unsaved_library_changes() {
        let mut library = LibraryController::default();
        assert!(!library.has_unsaved());
        library.dirty = true;
        library.revoke_access();
        assert!(library.has_unsaved());
    }
    #[test]
    fn source_identity_includes_trimmed_platform_on_load_and_add() {
        let source = Source {
            id: 1, kind: "custom".into(), platform: "Platform A".into(),
            locator: "same".into(), inner: "inner".into(), region: "region".into(),
            capture: "unknown".into(), learning: "unknown".into(), control: "unknown".into(),
            capture_evidence: String::new(), learning_evidence: String::new(), control_evidence: String::new(),
        };
        let mut other = source.clone();
        other.id = 2;
        other.platform = "Platform B".into();
        assert_ne!(source_location(&source), source_location(&other));
        let game = Game {
            id: "00000000000000000000000000000001".into(), edition: String::new(), name: "Example".into(),
            genre: String::new(), category: String::new(), folder: String::new(), favorite: false,
            cover: Cover::default(), sources: vec![source, other],
        };
        let mut file = LibraryFile { version: VERSION, next_source: 3, games: vec![game] };
        assert!(valid_file(&file));
        file.games[0].sources[1].platform = "  Platform A  ".into();
        assert_eq!(source_location(&file.games[0].sources[0]), source_location(&file.games[0].sources[1]));
        assert!(!valid_file(&file));
    }

    #[test]
    fn links_are_data_and_do_not_accept_credentials() {
        assert!(safe_link("custom-game://example/play"));
        assert!(!safe_link("https://user:secret@example.test/play"));
        assert!(!safe_link("https://example.test/play?token=secret"));
        assert!(!safe_link("file:///local"));
    }
    #[test]
    fn empty_library_has_valid_version_and_bounds() {
        let c = LibraryController::default();
        assert!(valid_file(&c.file()));
        let mut f = c.file(); f.version += 1;
        assert!(!valid_file(&f));
    }
    #[test]
    fn cover_dimensions_are_bounded() {
        assert!(!valid_cover(&Cover { width: u32::MAX, height: 1, rgb: vec![] }));
    }
}
