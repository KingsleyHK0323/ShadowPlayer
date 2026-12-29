//! Native profile and update consent controller. OpenAI-Codex_Prefs.
//! OpenAI-Codex_UpdateController
//! OpenAI-Codex_UpdateSuccess.
//! OpenAI-Codex_ProfileLocale
//! OpenAI-Codex_LiveStatus
//! OpenAI-Codex_SizeLanguageAC

use crate::messages::{self, tr};
use crate::worker::Worker;
use crate::{Desk, DeskWindow};
use serde_json::{json, Value};
use slint::{ComponentHandle, Model, ModelRc, SharedString, VecModel};
use std::path::{Component, PathBuf};
#[cfg(target_os = "linux")]
use std::path::Path;
use std::time::{Duration, Instant};

const IDLE: Duration = Duration::from_secs(60);
const RELEASE_ROOT: &str = "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/";
const RELEASES_PAGE: &str = "https://github.com/KingsleyHK0323/ShadowPlayer/releases";
const INSTALLED_VERSION: &str = env!("CARGO_PKG_VERSION");
// This desktop build is the Snapshot channel. A stable promotion may share its version.
const INSTALLED_SNAPSHOT: bool = true;

#[derive(Clone, Copy, PartialEq)]
enum Pending {
    Profile, Restore, Reset, Accept, Forget, Updates, Preferences, LanguagePreferences, LanguageRecheck,
    Check, AutoCheck, Download, Install,
}

// OpenAI-Codex_UpdateRecheck: bind confirmation to the verified profile identity.
// OpenAI-Codex_UpdateIntent: local revalidation never authorizes a network operation.
#[derive(Clone, Copy, PartialEq)]
enum LocalIntent { Prompt, RevokeUpdates, Preferences(bool, i32, bool) }

#[derive(Clone, PartialEq)]
struct ProfileStamp {
    directory: PathBuf,
    identity: Option<(u64, u64)>,
    updates: bool,
    remember: bool,
    session: bool,
    persisted: bool,
    state: String,
}

// OpenAI-Codex_ConsentLanguageAI: Bind an explicit consent-screen choice to its local generation.
struct ConsentLanguage {
    lang: i32,
    state: String,
    directory: PathBuf,
    identity: (u64, u64),
}

fn consent_language_allowed(ready: bool, accepted: bool, reset: bool, remember: bool,
                            read_only: bool, active: bool, needs_check: bool, busy: bool) -> bool {
    ready && !accepted && !reset && remember && !read_only && active && !needs_check && !busy
}

impl ConsentLanguage {
    fn matches(&self, lang: i32, state: &str) -> bool {
        self.lang == lang && self.state == state
    }
}

struct Recheck {
    intent: LocalIntent,
    page: i32,
    started: Instant,
    stamp: ProfileStamp,
}

#[derive(Clone, PartialEq, Eq)]
struct Offer {
    version: String,
    url: String,
    sha256: String,
    bytes: u64,
    manual_only: bool,
}

// OpenAI-Codex_SizeLanguageAC: keep the offer values identical in both displays.
fn update_detail(offer: &Offer, lang: i32) -> String {
    let unit = match lang {
        2 | 3 => "位元組",
        4 => "字节",
        _ => "bytes",
    };
    format!("{}\n{} · {} {}\nSHA-256 {}", offer.url, offer.version, offer.bytes, unit, offer.sha256)
}

#[derive(Default, PartialEq)]
struct Published {
    ready: bool, accepted: bool, reset: bool, updates: bool, remember: bool,
    available: bool, downloaded: bool, manual: bool, lang: i32, status: SharedString, info: SharedString,
    status_revision: u64, status_owned: bool,
}

// A translated status may only replace the text this controller still owns.
// An explicit new message can claim the status area again.
fn status_write(previous: Option<&Published>, next: &Published, current: &SharedString,
                profile_variant: bool) -> (bool, bool) {
    // Only the single-row profile model can still be ours, even if another
    // page happens to display identical text in its five-row model.
    let owned = profile_variant && previous.is_some_and(|old| old.status_owned && &old.status == current);
    let changed = previous.map_or(true, |old| old.status_revision != next.status_revision);
    if changed {
        if !next.status.is_empty() { (true, true) } else { (owned, false) }
    } else if owned {
        (previous.is_some_and(|old| old.lang != next.lang), true)
    } else {
        (false, false)
    }
}

#[derive(Default)]
pub struct Profile {
    worker: Worker,
    pending: Option<(u64, Pending)>,
    prompted: Option<(String, String, SharedString, SharedString)>,
    last: Option<Instant>,
    // OpenAI-Codex_ResetUiAS: Only an explicit profile check can start this lifetime.
    reset_checked_at: Option<Instant>,
    active: bool,
    notice_persisted: bool,
    profile_state: String,
    pending_remember: bool,
    checking_fresh: bool,
    auto_checked: bool,
    session_accepted: bool,
    language_chosen: bool,
    consent_language: Option<ConsentLanguage>,
    accepting_language: Option<ConsentLanguage>,
    language_save: Option<i32>,
    pending_language: Option<i32>,
    language_failure: bool,
    needs_check: bool,
    read_only: bool,
    deferred_accept: Option<(bool, i32)>,
    recheck: Option<Recheck>,
    prompt_guard: Option<Recheck>,
    published: Option<Published>,
    offer: Option<Offer>,
    offer_auto: bool,
    prompt_offer: Option<Offer>,
    update_binding: Option<Offer>,
    verified_offer: Option<Offer>,
    check_stamp: Option<ProfileStamp>,
    offer_stamp: Option<ProfileStamp>,
    pub ready: bool,
    pub reset: bool,
    pub accepted: bool,
    pub updates: bool,
    pub lang: i32,
    pub remember: bool,
    pub available: bool,
    pub downloaded: bool,
    status_message: Option<messages::ProfileMessage>,
    status_revision: u64,
}

fn profile_directory() -> Result<PathBuf, ()> {
    #[cfg(target_os = "windows")]
    let base = std::env::var_os("LOCALAPPDATA").ok_or(())?;
    #[cfg(target_os = "linux")]
    let base = match std::env::var_os("XDG_CONFIG_HOME") {
        Some(value) if !value.is_empty() => value,
        _ => PathBuf::from(std::env::var_os("HOME").ok_or(())?)
            .join(".config").into_os_string(),
    };
    #[cfg(not(any(target_os = "windows", target_os = "linux")))]
    return Err(());
    #[cfg(any(target_os = "windows", target_os = "linux"))]
    {
        let base = PathBuf::from(base);
        if !base.is_absolute() || base.components().any(|part| {
            matches!(part, Component::ParentDir | Component::CurDir)
        }) {
            return Err(());
        }
        #[cfg(target_os = "windows")]
        {
            use std::path::Prefix;
            if !matches!(base.components().next(), Some(Component::Prefix(p))
                if matches!(p.kind(), Prefix::Disk(_))) {
                return Err(());
            }
            use std::os::windows::ffi::OsStrExt;
            #[link(name = "kernel32")]
            unsafe extern "system" {
                fn GetDriveTypeW(root: *const u16) -> u32;
            }
            let root: Vec<u16> = base.ancestors().last().ok_or(())?
                .as_os_str().encode_wide().chain(Some(0)).collect();
            if unsafe { GetDriveTypeW(root.as_ptr()) } != 3 {
                return Err(());
            }
        }
        let directory = base.join("ShadowPlayer");
        #[cfg(target_os = "linux")]
        require_local_mount(&directory)?;
        Ok(directory)
    }
}

#[cfg(target_os = "linux")]
fn require_local_mount(path: &Path) -> Result<(), ()> {
    // Match the same local filesystem families as the Python storage adapter.
    let table = std::fs::read_to_string("/proc/self/mountinfo").map_err(|_| ())?;
    let mut best: Option<(usize, &str, &str)> = None;
    for line in table.lines() {
        let (left, right) = line.split_once(" - ").ok_or(())?;
        let fields: Vec<_> = left.split_whitespace().collect();
        let tail: Vec<_> = right.split_whitespace().collect();
        if fields.len() < 6 || tail.len() < 3 {
            return Err(());
        }
        let mount = fields[4].replace("\\040", " ").replace("\\011", "\t")
            .replace("\\012", "\n").replace("\\134", "\\");
        let mount_path = Path::new(&mount);
        if path.starts_with(mount_path) {
            let depth = mount_path.components().count();
            if best.map_or(true, |entry| depth > entry.0) {
                best = Some((depth, tail[0], tail[1]));
            }
        }
    }
    let (_, fs, source) = best.ok_or(())?;
    let block = ["btrfs", "exfat", "ext2", "ext3", "ext4", "f2fs", "ntfs", "ntfs3", "vfat", "xfs"];
    if block.contains(&fs) && source.starts_with("/dev/") {
        return Ok(());
    }
    if ["overlay", "ramfs", "rootfs", "tmpfs"].contains(&fs) && source == fs {
        return Ok(());
    }
    Err(())
}

// The Python store independently verifies ownership and every file. This check
// prevents the native update service from running in a read-only launch.
fn profile_writable() -> Result<bool, ()> {
    #[cfg(target_os = "windows")]
    {
        use std::ffi::{c_void, OsString};
        use std::os::windows::ffi::OsStringExt;
        type Handle = *mut c_void;
        #[link(name = "kernel32")]
        unsafe extern "system" {
            fn GetCurrentProcess() -> Handle;
            fn CloseHandle(handle: Handle) -> i32;
        }
        #[link(name = "advapi32")]
        unsafe extern "system" {
            fn OpenProcessToken(process: Handle, access: u32, token: *mut Handle) -> i32;
            fn GetTokenInformation(token: Handle, class: i32, data: *mut c_void,
                size: u32, needed: *mut u32) -> i32;
            fn IsWellKnownSid(sid: *mut c_void, kind: i32) -> i32;
        }
        #[link(name = "shell32")]
        unsafe extern "system" {
            fn SHGetFolderPathW(window: Handle, folder: i32, token: Handle,
                flags: u32, path: *mut u16) -> i32;
        }
        let directory = profile_directory()?;
        let configured = directory.parent().ok_or(())?;
        let mut buffer = vec![0u16; 32768];
        if unsafe { SHGetFolderPathW(std::ptr::null_mut(), 0x1c,
            std::ptr::null_mut(), 0, buffer.as_mut_ptr()) } != 0 { return Err(()); }
        let end = buffer.iter().position(|&x| x == 0).ok_or(())?;
        let known = PathBuf::from(OsString::from_wide(&buffer[..end]));
        let same = configured.to_string_lossy().to_lowercase() == known.to_string_lossy().to_lowercase();
        let mut token = std::ptr::null_mut();
        if unsafe { OpenProcessToken(GetCurrentProcess(), 8, &mut token) } == 0 { return Err(()); }
        let result = (|| {
            let mut elevation = 0u32;
            let mut needed = 0u32;
            if unsafe { GetTokenInformation(token, 20, (&mut elevation as *mut u32).cast(),
                4, &mut needed) } == 0 { return Err(()); }
            unsafe { GetTokenInformation(token, 1, std::ptr::null_mut(), 0, &mut needed); }
            if needed == 0 || needed > 65536 { return Err(()); }
            let mut user = vec![0usize; (needed as usize + std::mem::size_of::<usize>() - 1)
                / std::mem::size_of::<usize>()];
            if unsafe { GetTokenInformation(token, 1, user.as_mut_ptr().cast(),
                needed, &mut needed) } == 0 { return Err(()); }
            let sid = user[0] as *mut c_void;
            if sid.is_null() { return Err(()); }
            let service = [22, 23, 24].iter().any(|&kind| unsafe { IsWellKnownSid(sid, kind) } != 0);
            Ok(same && elevation == 0 && !service)
        })();
        unsafe { CloseHandle(token); }
        result
    }
    #[cfg(target_os = "linux")]
    {
        unsafe extern "C" {
            fn getuid() -> u32;
            fn geteuid() -> u32;
            fn getgid() -> u32;
            fn getegid() -> u32;
        }
        if unsafe { getuid() == 0 || getuid() != geteuid() || getgid() != getegid() } { return Err(()); }
        let status = std::fs::read_to_string("/proc/self/status").map_err(|_| ())?;
        for key in ["CapEff:", "CapPrm:", "CapAmb:"] {
            let value = status.lines().find_map(|line| line.strip_prefix(key)).ok_or(())?;
            if u64::from_str_radix(value.trim(), 16).map_err(|_| ())? != 0 { return Err(()); }
        }
        Ok(true)
    }
    #[cfg(not(any(target_os = "windows", target_os = "linux")))]
    { Err(()) }
}

fn state_exists() -> Result<bool, ()> {
    let directory = profile_directory()?;
    let mut current = PathBuf::new();
    for component in directory.components() {
        current.push(component.as_os_str());
        match std::fs::symlink_metadata(&current) {
            Ok(meta) => {
                if !meta.is_dir() || meta.file_type().is_symlink() {
                    return Err(());
                }
                #[cfg(target_os = "windows")]
                {
                    use std::os::windows::fs::MetadataExt;
                    if meta.file_attributes() & 0x400 != 0 {
                        return Err(());
                    }
                }
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(false),
            Err(_) => return Err(()),
        }
    }
    let mut exists = false;
    for name in ["app-preferences.json", "notice-acceptance.json",
        "upgrade-reset-1.1.1.json", "upgrade-reset-1.1.1.pending.json"] {
        match std::fs::symlink_metadata(directory.join(name)) {
            Ok(meta) => {
                if !meta.is_file() || meta.file_type().is_symlink() {
                    return Err(());
                }
                #[cfg(target_os = "windows")]
                {
                    use std::os::windows::fs::MetadataExt;
                    if meta.file_attributes() & 0x400 != 0 {
                        return Err(());
                    }
                }
                exists = true;
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => {}
            Err(_) => return Err(()),
        }
    }
    Ok(exists)
}

// The directory identity is checked again after the local profile read.
fn directory_identity(path: &std::path::Path) -> Result<Option<(u64, u64)>, ()> {
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::MetadataExt;
        return match std::fs::symlink_metadata(path) {
            Ok(meta) if meta.is_dir() && !meta.file_type().is_symlink() => {
                Ok(Some((meta.dev(), meta.ino())))
            }
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => Ok(None),
            _ => Err(()),
        };
    }
    #[cfg(target_os = "windows")]
    {
        use std::ffi::c_void;
        use std::os::windows::ffi::OsStrExt;
        type Handle = *mut c_void;
        #[repr(C)]
        struct FileInfo {
            attributes: u32, times: [[u32; 2]; 3], volume: u32,
            size_high: u32, size_low: u32, links: u32, index_high: u32, index_low: u32,
        }
        #[link(name = "kernel32")]
        unsafe extern "system" {
            fn CreateFileW(path: *const u16, access: u32, share: u32, security: Handle,
                disposition: u32, flags: u32, template: Handle) -> Handle;
            fn GetFileInformationByHandle(handle: Handle, info: *mut FileInfo) -> i32;
            fn CloseHandle(handle: Handle) -> i32;
        }
        let wide: Vec<u16> = path.as_os_str().encode_wide().chain(Some(0)).collect();
        let null = std::ptr::null_mut();
        let handle = unsafe { CreateFileW(wide.as_ptr(), 0x80, 7, null, 3, 0x02200000, null) };
        if handle == (-1isize) as Handle {
            return if std::io::Error::last_os_error().kind() == std::io::ErrorKind::NotFound {
                Ok(None)
            } else { Err(()) };
        }
        let mut info = std::mem::MaybeUninit::<FileInfo>::uninit();
        let ok = unsafe { GetFileInformationByHandle(handle, info.as_mut_ptr()) };
        unsafe { CloseHandle(handle); }
        if ok == 0 { return Err(()); }
        let info = unsafe { info.assume_init() };
        if info.attributes & 0x400 != 0 || info.attributes & 0x10 == 0
            || (info.index_high == 0 && info.index_low == 0) { return Err(()); }
        return Ok(Some((u64::from(info.volume),
            (u64::from(info.index_high) << 32) | u64::from(info.index_low))));
    }
    #[cfg(not(any(target_os = "linux", target_os = "windows")))]
    { Err(()) }
}

fn exact_bool(value: &Value, key: &str) -> Option<bool> {
    value.get(key)?.as_bool()
}

fn language(value: &Value) -> Option<i32> {
    let lang = value.as_i64()?;
    (0..=4).contains(&lang).then_some(lang as i32)
}

fn fields(value: &Value, count: usize) -> bool {
    value.as_object().map_or(false, |object| object.len() == count)
}

fn restore_session(session: bool, reset: bool, accepted: bool) -> bool {
    session && !reset && !accepted
}

fn update_version(text: &str) -> Option<(u32, u32, u32)> {
    let mut parts = text.split('.');
    let mut number = |max: usize| {
        let part = parts.next()?;
        if part.is_empty() || part.len() > max || !part.bytes().all(|b| b.is_ascii_digit())
            || (part.len() > 1 && part.starts_with('0')) { return None; }
        part.parse::<u32>().ok()
    };
    let version = (number(3)?, number(3)?, number(4)?);
    if parts.next().is_some() { return None; }
    Some(version)
}

// The URL determines the channel. Only a newer version or a stable promotion is eligible.
fn newer_version(installed: &str, installed_snapshot: bool, offered: &str, offered_snapshot: bool) -> bool {
    let (Some(current), Some(next)) = (update_version(installed), update_version(offered)) else { return false };
    next > current || (next == current && installed_snapshot && !offered_snapshot)
}

fn parse_offer_for(value: &Value, windows: bool, installed: &str, installed_snapshot: bool) -> Option<Offer> {
    let manual = match value.get("manual_only") {
        None => false,
        Some(Value::Bool(true)) if !windows => true,
        _ => return None,
    };
    if !fields(value, if manual { 6 } else { 5 }) || exact_bool(value, "available") != Some(true) {
        return None;
    }
    let version = value.get("version")?.as_str()?;
    let url = value.get("url")?.as_str()?;
    let sha = value.get("sha256")?.as_str()?;
    let bytes = value.get("bytes")?.as_u64()?;
    let suffix = if windows { "_x64-setup.exe" } else { "_amd64.deb" };
    let name = format!("ShadowPlayer_{version}{suffix}");
    let snapshot = format!("{RELEASE_ROOT}Snapshot-v{version}/{name}");
    let release = format!("{RELEASE_ROOT}v{version}/{name}");
    let is_snapshot = url == snapshot;
    if (!is_snapshot && url != release) || !newer_version(installed, installed_snapshot, version, is_snapshot)
        || sha.len() != 64 || !sha.bytes().all(|byte| byte.is_ascii_hexdigit())
        || bytes == 0 || bytes > 1024 * 1024 * 1024 {
        return None;
    }
    Some(Offer { version: version.into(), url: url.into(), sha256: sha.to_ascii_lowercase(), bytes, manual_only: manual })
}

fn parse_offer(value: &Value) -> Option<Offer> {
    if !cfg!(any(target_os = "windows", target_os = "linux")) { return None; }
    parse_offer_for(value, cfg!(target_os = "windows"), INSTALLED_VERSION, INSTALLED_SNAPSHOT)
}

fn empty_check(value: &Value) -> bool {
    fields(value, 5) && exact_bool(value, "available") == Some(false)
        && value.get("version").and_then(Value::as_str) == Some("")
        && value.get("url").and_then(Value::as_str) == Some("")
        && value.get("sha256").and_then(Value::as_str) == Some("")
        && value.get("bytes").and_then(Value::as_u64) == Some(0)
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum DownloadResult { Verified, Manual, Invalid }

fn download_result(value: &Value, offer: &Offer, linux: bool) -> DownloadResult {
    if offer.manual_only || value.get("sha256").and_then(Value::as_str) != Some(offer.sha256.as_str()) {
        return DownloadResult::Invalid;
    }
    match (exact_bool(value, "downloaded"), value.get("manual_only")) {
        (Some(true), None) if fields(value, 2) => DownloadResult::Verified,
        (Some(false), Some(Value::Bool(true))) if linux && fields(value, 3) => DownloadResult::Manual,
        _ => DownloadResult::Invalid,
    }
}

// OpenAI-Codex_ResetUiAS: A submitted reset is already in flight and must finish normally.
fn reset_cancel_allowed(reset: bool, accepted: bool, pending: Option<Pending>) -> bool {
    reset && !accepted && !matches!(pending, Some(Pending::Reset))
}

// OpenAI-Codex_ResetUiAS: Keep the existing idle boundary for every profile operation.
fn profile_idle_expired(active: bool, busy: bool, elapsed: Option<Duration>) -> bool {
    active && !busy && elapsed.is_some_and(|time| time >= IDLE)
}

// OpenAI-Codex_ResetUiAS: Check both clocks before any event refreshes the idle clock.
fn reset_request_current(ready: bool, needs_check: bool, active: bool,
                         checked_age: Option<Duration>, idle_age: Option<Duration>) -> bool {
    ready && !needs_check && active
        && checked_age.is_some_and(|age| age < IDLE)
        && idle_age.is_some_and(|age| age < IDLE)
}

// Only an untouched, authorized automatic check or offer may cross into Settings.
fn carry_auto(page: i32, pending: bool, offered: bool, permitted: bool, untouched: bool, fresh: bool) -> bool {
    page != 6 && (pending || offered) && permitted && untouched && fresh
}

// Reject a late reply before poll can refresh the session timestamp.
fn update_pending_expired(pending: Option<(u64, Pending)>, elapsed: Option<Duration>) -> bool {
    matches!(pending, Some((_, Pending::Check | Pending::AutoCheck | Pending::Download | Pending::Install)))
        && elapsed.is_none_or(|time| time >= IDLE)
}

impl Profile {
    pub fn init(&mut self, ui: &DeskWindow) {
        let lang = ui.global::<Desk>().get_lang();
        if (0..=4).contains(&lang) { self.lang = lang; }
        match profile_writable() {
            Ok(writable) => self.read_only = !writable,
            Err(()) => { self.fail(); self.publish(ui); return; }
        }
        match state_exists() {
            Ok(false) if !self.read_only => {
                self.ready = true;
                self.needs_check = true;
            }
            Ok(_) => {
                self.checking_fresh = true;
                self.needs_check = true;
                self.ready = false;
                if self.submit(Pending::Profile, "profile_check", json!({})) {
                    self.reset_checked_at = self.last;
                }
            }
            Err(()) => self.fail(),
        }
        self.refresh(ui);
    }

    pub fn refresh(&mut self, ui: &DeskWindow) {
        ui.global::<Desk>().set_notice_text(messages::notice_text(self.lang));
        self.publish(ui);
    }

    fn publish(&mut self, ui: &DeskWindow) {
        let info: SharedString = self.offer.as_ref().map(|offer| {
            let manual = if offer.manual_only { format!("\n{RELEASES_PAGE}") } else { String::new() };
            format!("{}{}", update_detail(offer, self.lang), manual)
        }).unwrap_or_default().as_str().into();
        let old = self.published.as_ref();
        // Reuse the rendered profile message until its revision or language changes.
        let status = old.filter(|p| p.status_revision == self.status_revision && p.lang == self.lang)
            .map(|p| p.status.clone())
            .unwrap_or_else(|| if self.language_failure {
                tr(self.lang, "Language preference could not be saved or verified. Review local preferences before retrying.",
                    "Language preference could not be saved or verified. Review local preferences before retrying.",
                    "無法儲存或核實語言偏好。重試前請檢查本機偏好設定。",
                    "無法儲存或核實語言偏好。重試前請檢查本機偏好設定。",
                    "无法保存或核实语言偏好。重试前请检查本地偏好设置。")
            } else { self.status_message.map(|message| messages::profile_status(self.lang, message)).unwrap_or_default() });
        let mut state = Published {
            ready: self.ready, accepted: self.ready && self.accepted && !self.reset,
            reset: self.reset, updates: self.updates && self.accepted && !self.read_only,
            remember: self.remember, available: self.available, downloaded: self.downloaded,
            manual: self.offer.as_ref().is_some_and(|offer| offer.manual_only),
            lang: self.lang, status, info,
            status_revision: self.status_revision, status_owned: false,
        };
        let desk = ui.global::<Desk>();
        if old.map_or(true, |x| x.ready != state.ready) { desk.set_profile_ready(state.ready); }
        if old.map_or(true, |x| x.accepted != state.accepted) { desk.set_consented(state.accepted); }
        if old.map_or(true, |x| x.reset != state.reset) { desk.set_reset_required(state.reset); }
        if old.map_or(true, |x| x.updates != state.updates) { desk.set_check_updates(state.updates); }
        if old.map_or(true, |x| x.remember != state.remember) { desk.set_remember_preferences(state.remember); }
        if old.map_or(true, |x| x.available != state.available) { desk.set_has_update(state.available); }
        if old.map_or(true, |x| x.manual != state.manual) { desk.set_manual_update(state.manual); }
        if old.map_or(true, |x| x.downloaded != state.downloaded) { desk.set_downloaded(state.downloaded); }
        if old.map_or(true, |x| x.info != state.info) { desk.set_update_info(state.info.clone()); }
        if old.map_or(true, |x| x.lang != state.lang) {
            desk.set_lang(state.lang);
            desk.set_notice_text(messages::notice_text(state.lang));
        }
        let profile_variant = desk.get_status_variants().row_count() == 1;
        let (write_status, owns_status) = status_write(old, &state, &desk.get_status(), profile_variant);
        if write_status {
            // A fixed row keeps get_status stable until this controller rechecks
            // ownership, even when Desk.lang changes first.
            desk.set_status_variants(ModelRc::new(VecModel::from(vec![state.status.clone()])));
        }
        state.status_owned = owns_status;
        self.published = Some(state);
    }

    fn set_message(&mut self, message: Option<messages::ProfileMessage>) {
        self.language_failure = false;
        self.status_message = message;
        self.status_revision = self.status_revision.wrapping_add(1);
    }

    // OpenAI-Codex_ConsentLanguageAI: Report an uncertain save without changing notice consent.
    fn language_save_failed(&mut self) {
        self.set_message(Some(messages::ProfileMessage::Unverified));
        self.language_failure = true;
    }

    // Reacquire only local facts after an uncertain language save. Never restore consent here.
    fn recheck_language_failure(&mut self, ui: &DeskWindow) {
        self.clear_own_prompt(ui);
        self.clear_offer();
        self.consent_language = None;
        self.accepting_language = None;
        self.language_save = None;
        self.pending_language = None;
        self.ready = false;
        self.accepted = false;
        self.updates = false;
        self.remember = false;
        self.needs_check = true;
        self.checking_fresh = false;
        self.submit(Pending::LanguageRecheck, "profile_check", json!({}));
        self.language_save_failed();
    }

    fn consent_language_location(&self, choice: &ConsentLanguage) -> bool {
        profile_writable() == Ok(true)
            && profile_directory().ok().as_ref() == Some(&choice.directory)
            && directory_identity(&choice.directory).ok().flatten() == Some(choice.identity)
    }

    fn consent_language_choice(&self, lang: i32) -> Option<ConsentLanguage> {
        if !consent_language_allowed(self.ready, self.accepted, self.reset, self.remember,
            self.read_only, self.active, self.needs_check, self.busy())
            || self.profile_state.is_empty() || profile_writable() != Ok(true) { return None; }
        let directory = profile_directory().ok()?;
        let identity = directory_identity(&directory).ok().flatten()?;
        Some(ConsentLanguage { lang, state: self.profile_state.clone(), directory, identity })
    }

    fn submit_language_preferences(&mut self, lang: i32) {
        if !self.ready || !self.accepted || !self.remember || self.reset || self.read_only {
            self.language_save_failed();
            return;
        }
        if self.submit(Pending::LanguagePreferences, "profile_preferences",
            json!({"remember": true, "lang": lang, "language_only": true})) {
            self.pending_language = Some(lang);
        } else {
            self.language_save_failed();
        }
    }

    fn manual_notice(&mut self) {
        self.set_message(Some(messages::ProfileMessage::Manual));
    }

    fn auto_permitted(&self) -> bool {
        self.ready && self.accepted && !self.reset && !self.read_only && self.updates
    }

    fn offer_current(&self) -> bool {
        self.offer.is_some() && self.offer_stamp.as_ref().is_some_and(|stamp| self.stamp().as_ref() == Some(stamp))
    }

    // OpenAI-Codex_UpdateSuccess: a receipt confirms launch only, never installation.
    fn finish_install(&mut self, value: &Value, current: bool) {
        let binding = self.update_binding.take();
        let valid = current && binding.as_ref().is_some_and(|b|
            self.offer.as_ref() == Some(b) && self.verified_offer.as_ref() == Some(b))
            && fields(value, 1) && exact_bool(value, "started") == Some(true);
        if valid {
            self.set_message(Some(messages::ProfileMessage::InstallStarted));
        } else {
            self.fail();
        }
        self.clear_offer();
    }

    fn fail(&mut self) {
        self.set_message(Some(messages::ProfileMessage::Unverified));
    }

    fn submit(&mut self, kind: Pending, op: &str, params: Value) -> bool {
        if self.pending.is_some() || self.worker.busy() {
            return false;
        }
        match self.worker.submit(op, params) {
            Ok(id) => {
                self.pending = Some((id, kind));
                self.active = true;
                self.last = Some(Instant::now());
                true
            }
            Err(_) => {
                self.deferred_accept = None;
                self.fail();
                false
            }
        }
    }

    fn prompt(&mut self, ui: &DeskWindow, op: &str, value: &str,
              title: SharedString, detail: SharedString, label: SharedString) {
        self.offer_auto = false;
        self.prompt_offer = None;
        self.prompted = Some((op.into(), value.into(), title.clone(), detail.clone()));
        let desk = ui.global::<Desk>();
        desk.set_prompt(title);
        desk.set_prompt_detail(detail);
        desk.set_confirm_label(label);
        desk.set_confirming(true);
    }

    fn confirm_matches(&mut self, op: &str, value: &str) -> bool {
        let matched = self.prompted.as_ref().map_or(false, |(a, b, _, _)| a == op && b == value);
        self.prompted = None;
        matched
    }

    fn apply_profile(&mut self, value: &Value) -> bool {
        if !fields(value, 6) {
            return false;
        }
        let Some(state) = value.get("stamp").and_then(Value::as_str) else { return false; };
        if state.len() != 64 || !state.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)) {
            return false;
        }
        let (Some(reset), Some(accepted), Some(updates), Some(lang), Some(remember)) = (
            exact_bool(value, "reset"), exact_bool(value, "accepted"),
            exact_bool(value, "updates"), value.get("lang").and_then(language),
            exact_bool(value, "remember"),
        ) else { return false; };
        if (reset && (accepted || updates || remember)) || (updates && !accepted) {
            return false;
        }
        self.profile_state = state.to_owned();
        self.reset = reset;
        self.accepted = accepted;
        self.updates = updates;
        if !self.language_chosen { self.lang = lang; }
        self.remember = remember;
        self.needs_check = false;
        self.ready = true;
        true
    }

    pub fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) -> bool {
        let handled = self.handle_inner(ui, op, value, confirmed);
        if handled { self.publish(ui); }
        handled
    }

    fn stamp(&self) -> Option<ProfileStamp> {
        if !self.ready || !self.accepted || self.reset || self.read_only
            || profile_writable() != Ok(true) { return None; }
        let directory = profile_directory().ok()?;
        let identity = directory_identity(&directory).ok()?;
        Some(ProfileStamp { directory, identity, updates: self.updates, remember: self.remember,
            session: self.session_accepted, persisted: self.notice_persisted,
            state: self.profile_state.clone() })
    }

    fn window_current(check: &Recheck, ui: &DeskWindow) -> bool {
        check.page == ui.global::<Desk>().get_page() && check.started.elapsed() < IDLE
    }

    fn recheck_current(&self, check: &Recheck, ui: &DeskWindow) -> bool {
        Self::window_current(check, ui) && profile_writable() == Ok(true)
            && profile_directory().ok().as_ref() == Some(&check.stamp.directory)
            && directory_identity(&check.stamp.directory).ok() == Some(check.stamp.identity)
    }

    fn prompt_recheck(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        match op {
            "check" => self.prompt(ui, op, value,
                tr(self.lang, "Check for updates?", "Check for updates?",
                    "檢查更新？", "檢查更新？", "检查更新？"),
                "https://github.com/KingsleyHK0323/ShadowPlayer/releases".into(),
                tr(self.lang, "Check", "Check", "檢查", "檢查", "检查")),
            "updates" => self.prompt(ui, op, value,
                tr(self.lang, "Enable automatic checks?", "Enable automatic checks?",
                    "啟用自動檢查？", "啟用自動檢查？", "启用自动检查？"),
                tr(self.lang, "ShadowPlayer will contact the project's GitHub release service on startup.",
                    "ShadowPlayer will contact the project's GitHub release service on startup.",
                    "ShadowPlayer 會在啟動時連接專案的 GitHub 發行服務。",
                    "ShadowPlayer 會在啟動時連線至專案的 GitHub 發行服務。",
                    "ShadowPlayer 会在启动时连接项目的 GitHub 发布服务。"),
                tr(self.lang, "Enable", "Enable", "啟用", "啟用", "启用")),
            "forget" => self.prompt(ui, op, value,
                tr(self.lang, "Forget the notice decision?", "Forget the notice decision?",
                    "忘記告知決定？", "忘記告知決定？", "忘记告知决定？"),
                tr(self.lang, "The remembered notice will be removed. Preferences and workspaces are kept.",
                    "The remembered notice will be removed. Preferences and workspaces are kept.",
                    "將移除記住的告知決定。偏好設定及工作區會保留。",
                    "將移除記住的告知決定。偏好設定及工作區會保留。",
                    "将移除记住的告知决定。偏好设置和工作区会保留。"),
                tr(self.lang, "Forget", "Forget", "忘記", "忘記", "忘记")),
            _ => {}
        }
    }

    fn finish_recheck(&mut self, ui: &DeskWindow) {
        if self.pending.is_some() { return; }
        let Some(check) = self.recheck.take() else { return; };
        if !self.recheck_current(&check, ui) || self.stamp().as_ref() != Some(&check.stamp) {
            self.clear_own_prompt(ui);
            self.prompted = None;
            self.fail();
            return;
        }
        match check.intent {
            LocalIntent::Prompt => {
                // The shell owns the pending confirmation. Never submit a network request here.
                let desk = ui.global::<Desk>();
                if self.prompted.as_ref().is_some_and(|(_, _, title, detail)|
                    desk.get_confirming() && desk.get_prompt() == *title
                        && desk.get_prompt_detail() == *detail) {
                    self.prompt_guard = Some(check);
                } else {
                    self.prompted = None;
                }
            }
            LocalIntent::RevokeUpdates => {
                self.clear_offer();
                if self.updates {
                    self.submit(Pending::Updates, "profile_updates", json!({"enabled": false}));
                }
            }
            LocalIntent::Preferences(remember, lang, language_only) => {
                self.lang = lang;
                self.language_chosen = true;
                self.pending_remember = remember;
                if language_only {
                    self.submit_language_preferences(lang);
                } else {
                    self.submit(Pending::Preferences, "profile_preferences",
                        json!({"remember": remember, "lang": lang}));
                }
            }
        }
    }

    fn handle_inner(&mut self, ui: &DeskWindow, op: &str, value: &str, confirmed: bool) -> bool {
        if !["reset", "accept", "forget", "updates", "check", "download",
            "install", "preferences", "language", "profile_check"].contains(&op) {
            return false;
        }
        // Manual actions supersede an untouched automatic check without reusing its reply.
        if !confirmed && op != "language" && matches!(self.pending, Some((_, Pending::AutoCheck))) {
            self.clear_own_prompt(ui);
            self.retire_worker();
            self.auto_checked = true;
        }
        // A revocation cancels in-flight work before any new local revalidation.
        if !confirmed && ((op == "updates" && value == "false") || op == "forget")
            && self.busy() {
            self.clear_own_prompt(ui);
            self.retire_worker();
            self.auto_checked = true;
        }
        // Language is a local UI choice, even while an IPC request is pending.
        if op == "language" {
            self.consent_language = None;
            self.accepting_language = None;
            self.language_save = None;
            if self.recheck.is_some() || self.prompt_guard.is_some() {
                self.clear_own_prompt(ui);
                self.retire_worker();
                self.prompt_guard = None;
            }
            if !confirmed {
                if let Ok(lang) = value.parse::<i32>() {
                    if (0..=4).contains(&lang) {
                        if lang != self.lang {
                            if !ui.global::<Desk>().get_consented() {
                                self.consent_language = self.consent_language_choice(lang);
                            } else if self.ready && self.accepted && self.remember && !self.reset
                                && !self.read_only && !self.busy() {
                                // Settings sends its preference action immediately after this choice.
                                self.language_save = Some(lang);
                            }
                        }
                        self.lang = lang;
                        self.language_chosen = true;
                        self.refresh(ui);
                    }
                }
            }
            return true;
        }
        let language_save = self.language_save.take();
        if op != "accept" {
            self.consent_language = None;
            self.accepting_language = None;
        }
        if self.busy() {
            self.consent_language = None;
            self.accepting_language = None;
            if confirmed && self.recheck.is_some() {
                self.clear_own_prompt(ui);
                self.retire_worker();
                self.fail();
            }
            return true;
        }
        // OpenAI-Codex_ResetUiAS: A delayed UI tick must not renew an expired reset.
        if op == "reset" && !reset_request_current(self.ready, self.needs_check, self.active,
            self.reset_checked_at.map(|time| time.elapsed()), self.last.map(|time| time.elapsed())) {
            self.cancel_reset(ui);
            return true;
        }
        if confirmed {
            if let Some(guard) = self.prompt_guard.take() {
                if !self.recheck_current(&guard, ui) || self.stamp().as_ref() != Some(&guard.stamp) {
                    self.prompted = None;
                    self.fail();
                    return true;
                }
            }
        } else {
            self.prompt_guard = None;
        }
        self.last = Some(Instant::now());
        if !confirmed { self.prompted = None; }

        if op == "profile_check" {
            self.needs_check = true;
            self.reset_checked_at = None;
            if self.submit(Pending::Profile, "profile_check", json!({})) {
                self.reset_checked_at = self.last;
            }
            return true;
        }
        if !self.active || self.needs_check || !self.ready {
            // Only local intentions can continue after revalidation. Prompt actions
            // are registered synchronously by the shell and still require a fresh yes.
            if !confirmed && self.ready && self.accepted && !self.reset {
                let intent = match (op, value) {
                    ("check" | "forget", "") | ("updates", "true") => Some(LocalIntent::Prompt),
                    ("updates", "false") => Some(LocalIntent::RevokeUpdates),
                    ("preferences", _) => serde_json::from_str::<Value>(value).ok().and_then(|v| {
                        if !fields(&v, 2) { return None; }
                        let remember = exact_bool(&v, "remember")?;
                        let lang = v.get("lang").and_then(language)?;
                        Some(LocalIntent::Preferences(remember, lang, remember && language_save == Some(lang)))
                    }),
                    _ => None,
                };
                if let Some(intent) = intent {
                    let Some(stamp) = self.stamp() else { self.fail(); return true; };
                    if matches!(intent, LocalIntent::RevokeUpdates) { self.clear_offer(); }
                    self.recheck = Some(Recheck { intent, page: ui.global::<Desk>().get_page(),
                        started: Instant::now(), stamp });
                    self.checking_fresh = false;
                    self.needs_check = true;
                    if self.submit(Pending::Profile, "profile_check", json!({})) {
                        if matches!(intent, LocalIntent::Prompt) { self.prompt_recheck(ui, op, value); }
                    } else {
                        self.recheck = None;
                    }
                    return true;
                }
            }
            self.consent_language = None;
            // The initial explicit notice choice has not been sent yet. Check the
            // new engine first; never queue update, reset, or preference actions.
            if op == "accept" && !confirmed && self.ready && !self.reset {
                if let Ok(choice) = serde_json::from_str::<Value>(value) {
                    if fields(&choice, 2) {
                        if let (Some(remember), Some(lang)) = (
                            exact_bool(&choice, "remember"), choice.get("lang").and_then(language)
                        ) {
                            self.deferred_accept = Some((remember, lang));
                            self.lang = lang;
                            self.language_chosen = true;
                        }
                    }
                }
            }
            if self.deferred_accept.is_none() {
                self.set_message(Some(messages::ProfileMessage::Checking));
            }
            self.needs_check = true;
            self.submit(Pending::Profile, "profile_check", json!({}));
            return true;
        }
        if self.read_only && (!["accept", "forget"].contains(&op)
            || (op == "forget" && self.notice_persisted)) {
            self.fail();
            return true;
        }
        if op == "reset" {
            if !self.reset || !value.is_empty() {
                self.fail();
            } else if !confirmed {
                self.prompt(ui, op, value,
                    tr(self.lang, "Clear local settings?", "Clear local settings?",
                        "清除本機設定？", "清除本機設定？", "清除本地设置？"),
                    tr(self.lang, "Back up first. The existing app preferences and/or remembered notice will be cleared. Workspaces, exports and other accounts are kept.",
                        "Back up first. The existing app preferences and/or remembered notice will be cleared. Workspaces, exports and other accounts are kept.",
                        "請先備份。現有程式偏好設定及／或記住的告知決定將被清除。工作區、匯出檔及其他帳戶會保留。",
                        "請先備份。現有程式偏好設定及／或記住的告知決定將被清除。工作區、匯出檔及其他帳戶會保留。",
                        "请先备份。现有程序偏好设置及／或记住的告知决定将被清除。工作区、导出文件及其他帐户会保留。"),
                    tr(self.lang, "Clear and continue", "Clear and continue", "清除並繼續", "清除並繼續", "清除并继续"));
            } else if self.confirm_matches(op, value) {
                self.submit(Pending::Reset, "profile_reset", json!({"confirmed": true}));
            }
            return true;
        }
        if self.reset {
            self.fail();
            return true;
        }
        if op == "accept" || op == "preferences" {
            let parsed: Value = match serde_json::from_str(value) {
                Ok(value) => value,
                Err(_) => { self.fail(); return true; }
            };
            let (Some(remember), Some(lang)) = (
                exact_bool(&parsed, "remember"), parsed.get("lang").and_then(language),
            ) else { self.fail(); return true; };
            if !fields(&parsed, 2) || (op == "preferences" && !self.accepted) {
                self.fail();
                return true;
            }
            if self.read_only && (op != "accept" || remember) {
                self.fail(); return true;
            }
            let choice = self.consent_language.take().filter(|choice|
                op == "accept" && !confirmed && !self.accepted && self.remember
                    && choice.matches(lang, &self.profile_state)
                    && self.consent_language_location(choice));
            self.lang = lang;
            self.language_chosen = true;
            self.pending_remember = remember;
            if op == "preferences" && remember && language_save == Some(lang) {
                self.submit_language_preferences(lang);
            } else {
                let kind = if op == "accept" { Pending::Accept } else { Pending::Preferences };
                let request = if op == "accept" { "profile_accept" } else { "profile_preferences" };
                if self.submit(kind, request, json!({"remember": remember, "lang": lang})) {
                    self.accepting_language = choice;
                }
            }
            return true;
        }
        if !self.accepted {
            self.fail();
            return true;
        }
        if op == "forget" {
            if !value.is_empty() {
                self.fail();
            } else if !confirmed {
                self.prompt(ui, op, value,
                    tr(self.lang, "Forget the notice decision?", "Forget the notice decision?",
                        "忘記告知決定？", "忘記告知決定？", "忘记告知决定？"),
                    tr(self.lang, "The remembered notice will be removed. Preferences and workspaces are kept.",
                        "The remembered notice will be removed. Preferences and workspaces are kept.",
                        "將移除記住的告知決定。偏好設定及工作區會保留。",
                        "將移除記住的告知決定。偏好設定及工作區會保留。",
                        "将移除记住的告知决定。偏好设置和工作区会保留。"),
                    tr(self.lang, "Forget", "Forget", "忘記", "忘記", "忘记"));
            } else if self.confirm_matches(op, value) {
                self.session_accepted = false;
                self.clear_offer();
                self.submit(Pending::Forget, "profile_forget", json!({"confirmed": true}));
            }
            return true;
        }
        if op == "updates" {
            let enabled = match value { "true" => true, "false" => false, _ => {
                self.fail(); return true;
            }};
            if enabled && !confirmed {
                self.prompt(ui, op, value,
                    tr(self.lang, "Enable automatic checks?", "Enable automatic checks?",
                        "啟用自動檢查？", "啟用自動檢查？", "启用自动检查？"),
                    tr(self.lang, "ShadowPlayer will contact the project's GitHub release service on startup.",
                        "ShadowPlayer will contact the project's GitHub release service on startup.",
                        "ShadowPlayer 會在啟動時連接專案的 GitHub 發行服務。",
                        "ShadowPlayer 會在啟動時連線至專案的 GitHub 發行服務。",
                        "ShadowPlayer 会在启动时连接项目的 GitHub 发布服务。"),
                    tr(self.lang, "Enable", "Enable", "啟用", "啟用", "启用"));
            } else if !enabled || self.confirm_matches(op, value) {
                if !enabled { self.clear_offer(); }
                self.submit(Pending::Updates, "profile_updates", json!({"enabled": enabled}));
            }
            return true;
        }
        if !value.is_empty() {
            self.fail();
            return true;
        }
        if op == "check" {
            if !confirmed {
                self.clear_offer();
                self.prompt(ui, op, value,
                    tr(self.lang, "Check for updates?", "Check for updates?",
                        "檢查更新？", "檢查更新？", "检查更新？"),
                    "https://github.com/KingsleyHK0323/ShadowPlayer/releases".into(),
                    tr(self.lang, "Check", "Check", "檢查", "檢查", "检查"));
            } else if self.confirm_matches(op, value) {
                self.clear_offer();
                self.set_message(None);
                let Some(stamp) = self.stamp() else { self.fail(); return true; };
                if self.submit(Pending::Check, "update_check", json!({"consent": true})) {
                    self.check_stamp = Some(stamp);
                }
            }
            return true;
        }
        let Some(offer) = self.offer.clone() else {
            self.fail(); return true;
        };
        if !self.offer_current() { self.clear_offer(); self.fail(); return true; }
        if offer.manual_only { self.manual_notice(); return true; }
        if op == "install" && (!self.downloaded || self.verified_offer.as_ref() != Some(&offer)) {
            self.fail(); return true;
        }
        let detail: SharedString = update_detail(&offer, self.lang).as_str().into();
        if !confirmed {
            let (title, label) = if op == "download" {
                (tr(self.lang, "Download this update?", "Download this update?",
                    "下載此更新？", "下載此更新？", "下载此更新？"),
                 tr(self.lang, "Download", "Download", "下載", "下載", "下载"))
            } else {
                (tr(self.lang, "Install this update?", "Install this update?",
                    "安裝此更新？", "安裝此更新？", "安装此更新？"),
                 tr(self.lang, "Install", "Install", "安裝", "安裝", "安装"))
            };
            self.prompt(ui, op, value, title, detail, label);
            self.prompt_offer = Some(offer);
        } else {
            let bound = self.prompt_offer.take();
            if !self.confirm_matches(op, value) || bound.as_ref() != Some(&offer) {
                self.fail(); return true;
            }
            let (kind, request) = if op == "download" {
                self.downloaded = false;
                self.verified_offer = None;
                (Pending::Download, "update_download")
            } else { (Pending::Install, "update_install") };
            if self.submit(kind, request, json!({"consent": true})) { self.update_binding = Some(offer); }
        }
        true
    }

    pub fn tick(&mut self, ui: &DeskWindow) {
        self.tick_inner(ui);
        self.publish(ui);
    }

    fn tick_inner(&mut self, ui: &DeskWindow) {
        // Never consume an expired update reply. A submitted install may already have started.
        let automatic = matches!(self.pending, Some((_, Pending::AutoCheck)));
        if update_pending_expired(self.pending, self.last.map(|time| time.elapsed()))
            || (automatic && (!self.auto_permitted() || self.check_stamp.is_none()))
        {
            self.retire_worker();
            if !automatic { self.fail(); }
            return;
        }
        if self.prompted.is_some() && self.recheck.is_none() && self.prompt_guard.is_none() {
            let desk = ui.global::<Desk>();
            let own = self.prompted.as_ref().is_some_and(|(_, _, title, detail)|
                desk.get_confirming() && desk.get_prompt() == *title && desk.get_prompt_detail() == *detail);
            if !own {
                self.prompted = None;
                if self.prompt_offer.is_some() { self.clear_offer(); }
            }
        }
        if self.prompt_guard.is_some() {
            let desk = ui.global::<Desk>();
            let own = self.prompted.as_ref().is_some_and(|(_, _, title, detail)|
                desk.get_confirming() && desk.get_prompt() == *title && desk.get_prompt_detail() == *detail);
            if !own { self.prompt_guard = None; self.prompted = None; }
        }
        if self.recheck.as_ref().is_some_and(|check| !Self::window_current(check, ui))
            || self.prompt_guard.as_ref().is_some_and(|check| !Self::window_current(check, ui)) {
            self.clear_own_prompt(ui);
            self.retire_worker();
            self.fail();
            return;
        }
        if let Some(reply) = self.worker.poll() {
            let Some((id, kind)) = self.pending.take() else {
                self.invalidate(ui); self.fail(); return;
            };
            self.last = Some(Instant::now());
            if reply.id != id {
                if kind == Pending::AutoCheck { self.retire_worker(); }
                else if kind == Pending::LanguagePreferences { self.invalidate(ui); self.language_save_failed(); }
                else { self.invalidate(ui); self.fail(); }
                return;
            }
            let Ok(value) = reply.result else {
                if matches!(kind, Pending::Check | Pending::AutoCheck | Pending::Download | Pending::Install) {
                    self.retire_worker();
                    if kind != Pending::AutoCheck { self.fail(); }
                    return;
                }
                if kind == Pending::LanguagePreferences {
                    self.recheck_language_failure(ui);
                    return;
                }
                if kind == Pending::LanguageRecheck {
                    self.invalidate(ui);
                    self.language_save_failed();
                    return;
                }
                if matches!(kind, Pending::Profile | Pending::Restore | Pending::Reset
                    | Pending::Accept | Pending::Forget | Pending::Updates | Pending::Preferences) {
                    self.invalidate(ui);
                } else {
                    self.clear_offer();
                }
                self.fail();
                return;
            };
            if kind == Pending::LanguagePreferences {
                let lang = self.pending_language.take();
                if lang.is_none() || value.get("lang").and_then(language) != lang
                    || exact_bool(&value, "remember") != Some(true)
                    || exact_bool(&value, "accepted") != Some(true)
                    || exact_bool(&value, "reset") != Some(false) {
                    self.recheck_language_failure(ui);
                    return;
                }
            }
            if kind == Pending::LanguageRecheck {
                if !self.apply_profile(&value) {
                    self.invalidate(ui);
                    self.language_save_failed();
                    return;
                }
                self.session_accepted = self.session_accepted && self.accepted;
                self.notice_persisted = self.accepted && !self.session_accepted;
                self.refresh(ui);
                return;
            }
            match kind {
                Pending::Profile | Pending::Restore | Pending::Reset | Pending::Accept
                | Pending::Forget | Pending::Updates | Pending::Preferences | Pending::LanguagePreferences => {
                    // The new engine must see the same remembered notice decision.
                    if kind == Pending::Profile && self.recheck.as_ref().is_some_and(|check|
                        exact_bool(&value, "accepted") != Some(check.stamp.persisted)) {
                        self.invalidate(ui); self.fail(); return;
                    }
                    if !self.apply_profile(&value) {
                        if kind == Pending::LanguagePreferences {
                            self.recheck_language_failure(ui);
                        } else {
                            self.invalidate(ui); self.fail();
                        }
                        return;
                    }
                    match kind {
                        Pending::Profile => {
                            self.notice_persisted = self.accepted && !self.session_accepted;
                            if self.reset {
                                self.session_accepted = false;
                                self.deferred_accept = None;
                                self.clear_offer();
                            } else if restore_session(self.session_accepted, self.reset, self.accepted) {
                                // Only an explicit session-only notice choice can be restored.
                                self.accepted = true;
                                if !self.submit(Pending::Restore, "profile_accept",
                                    json!({"remember": false, "lang": self.lang})) {
                                    self.invalidate(ui); self.fail(); return;
                                }
                            } else if let Some((remember, lang)) = self.deferred_accept.take() {
                                if !self.accepted && (!self.read_only || !remember) {
                                    self.pending_remember = remember;
                                    self.submit(Pending::Accept, "profile_accept",
                                        json!({"remember": remember, "lang": lang}));
                                }
                            }
                            let initial = self.checking_fresh;
                            self.checking_fresh = false;
                            if initial && self.accepted && self.updates && !self.read_only
                                && !self.auto_checked && self.pending.is_none() {
                                self.auto_checked = true;
                                if let Some(stamp) = self.stamp() {
                                    if self.submit(Pending::AutoCheck, "update_check_auto", json!({"consent": true})) {
                                        self.check_stamp = Some(stamp);
                                    }
                                }
                            }
                        }
                        Pending::Accept => {
                            self.notice_persisted = self.pending_remember && self.accepted;
                            self.session_accepted = !self.pending_remember && self.accepted;
                            self.deferred_accept = None;
                            self.set_message(None);
                            if let Some(choice) = self.accepting_language.take() {
                                if self.accepted && self.remember && !self.reset && !self.read_only
                                    && self.lang == choice.lang && self.consent_language_location(&choice) {
                                    self.submit_language_preferences(choice.lang);
                                } else {
                                    self.language_save_failed();
                                }
                            }
                        }
                        Pending::Restore => {
                            if !self.accepted {
                                self.invalidate(ui); self.fail(); return;
                            }
                        }
                        Pending::LanguagePreferences => { self.set_message(None); }
                        Pending::Forget | Pending::Reset => {
                            self.session_accepted = false;
                            self.notice_persisted = false;
                            self.deferred_accept = None;
                            self.clear_offer();
                        }
                        _ => {}
                    }
                    if matches!(kind, Pending::Profile | Pending::Restore) {
                        self.finish_recheck(ui);
                    }
                    self.refresh(ui);
                }
                Pending::Check | Pending::AutoCheck => {
                    let stamp = self.check_stamp.take();
                    self.clear_offer();
                    let current = stamp.as_ref().is_some_and(|stamp| self.stamp().as_ref() == Some(stamp))
                        && (kind != Pending::AutoCheck || self.auto_permitted());
                    if !current {
                        if kind == Pending::Check { self.fail(); }
                        return;
                    }
                    if exact_bool(&value, "available") == Some(true) {
                        if let Some(offer) = parse_offer(&value) {
                            let manual = offer.manual_only;
                            self.offer = Some(offer);
                            self.offer_stamp = stamp;
                            self.available = true;
                            self.offer_auto = kind == Pending::AutoCheck;
                            if manual && kind == Pending::Check { self.manual_notice(); }
                        } else if kind == Pending::Check { self.fail(); }
                    } else if empty_check(&value) {
                        if kind == Pending::Check {
                            self.set_message(Some(messages::ProfileMessage::NoUpdates));
                        }
                    } else if kind == Pending::Check { self.fail(); }
                }
                Pending::Download => {
                    let binding = self.update_binding.take();
                    let valid = self.offer_current() && binding.as_ref().is_some_and(|b| self.offer.as_ref() == Some(b));
                    let result = if valid {
                        download_result(&value, binding.as_ref().unwrap(), cfg!(target_os = "linux"))
                    } else { DownloadResult::Invalid };
                    match result {
                        DownloadResult::Verified => {
                            self.downloaded = true;
                            self.verified_offer = binding;
                        }
                        DownloadResult::Manual => {
                            self.downloaded = false;
                            self.verified_offer = None;
                            if let Some(offer) = self.offer.as_mut() { offer.manual_only = true; }
                            self.manual_notice();
                        }
                        DownloadResult::Invalid => { self.clear_offer(); self.fail(); }
                    }
                }
                Pending::LanguageRecheck => {}
                Pending::Install => {
                    let current = self.offer_current();
                    self.finish_install(&value, current);
                }
            }
        }
        // OpenAI-Codex_ResetUiAS: Other events cannot extend the reset check's lifetime.
        // A submitted reset remains owned by its pending operation.
        if self.reset && !self.accepted && self.active && !self.busy()
            && self.reset_checked_at.is_none_or(|time| time.elapsed() >= IDLE) {
            self.cancel_reset(ui);
            return;
        }
        if profile_idle_expired(self.active, self.busy(), self.last.map(|time| time.elapsed())) {
            // OpenAI-Codex_ResetUiAS: A reset requires a visible explicit recheck after expiry.
            if reset_cancel_allowed(self.reset, self.accepted, None) {
                self.cancel_reset(ui);
                return;
            }
            let interrupted = self.prompted.is_some() || self.offer.is_some() || self.downloaded;
            self.clear_own_prompt(ui);
            self.retire_worker();
            if interrupted {
                self.set_message(Some(messages::ProfileMessage::Expired));
            }
        }
    }

    fn clear_own_prompt(&self, ui: &DeskWindow) {
        if let Some((_, _, title, detail)) = self.prompted.as_ref() {
            let desk = ui.global::<Desk>();
            if desk.get_confirming() && desk.get_prompt() == *title && desk.get_prompt_detail() == *detail {
                desk.set_confirming(false);
            }
        }
    }

    fn clear_offer(&mut self) {
        self.check_stamp = None;
        self.offer_stamp = None;
        self.offer = None;
        self.offer_auto = false;
        self.prompt_offer = None;
        self.update_binding = None;
        self.verified_offer = None;
        self.available = false;
        self.downloaded = false;
    }

    fn retire_worker(&mut self) {
        // Cancellation is immediate. Waiting for the child must never block Slint.
        if self.active || self.worker.busy() {
            self.worker.cancel();
            let mut worker = std::mem::take(&mut self.worker);
            let _ = std::thread::Builder::new().name("shadowplayer-profile-close".into())
                .spawn(move || worker.close());
        }
        // OpenAI-Codex_ResetUiAS: No reset page may remain ready after its worker retires.
        if self.reset && !self.accepted {
            self.ready = false;
        }
        self.pending = None;
        self.prompted = None;
        self.consent_language = None;
        self.accepting_language = None;
        self.language_save = None;
        self.pending_language = None;
        self.deferred_accept = None;
        self.recheck = None;
        self.prompt_guard = None;
        self.clear_offer();
        self.active = false;
        self.needs_check = true;
        self.last = None;
        self.reset_checked_at = None;
        self.checking_fresh = false;
    }

    fn invalidate(&mut self, ui: &DeskWindow) {
        self.clear_own_prompt(ui);
        self.retire_worker();
        self.ready = false;
        self.accepted = false;
        self.session_accepted = false;
        self.notice_persisted = false;
        self.updates = false;
        self.remember = false;
    }

    /// Retire only an unsubmitted onboarding reset. Rechecking remains an explicit action.
    pub fn cancel_reset(&mut self, ui: &DeskWindow) {
        if !reset_cancel_allowed(self.reset, self.accepted, self.pending.map(|(_, kind)| kind))
            || (!self.ready && !self.active && self.pending.is_none()) {
            return;
        }
        self.invalidate(ui);
        self.set_message(None);
        self.publish(ui);
    }

    /// Called by the shell before changing pages, including rapid page round trips.
    pub fn page_changed(&mut self, ui: &DeskWindow) {
        self.consent_language = None;
        self.accepting_language = None;
        self.language_save = None;
        let auto_pending = matches!(self.pending, Some((_, Pending::AutoCheck)));
        let untouched = self.recheck.is_none() && self.prompt_guard.is_none() && self.prompted.is_none()
            && self.update_binding.is_none() && !self.downloaded;
        let fresh = self.last.is_some_and(|time| time.elapsed() < IDLE);
        if carry_auto(ui.global::<Desk>().get_page(), auto_pending, self.offer_auto,
            self.auto_permitted(), untouched, fresh) {
            return;
        }
        if self.recheck.is_some() || self.prompt_guard.is_some() || self.prompted.is_some()
            || self.offer.is_some()
            || matches!(self.pending, Some((_, Pending::Check | Pending::AutoCheck | Pending::Download | Pending::Install))) {
            let automatic = auto_pending || self.offer_auto;
            self.clear_own_prompt(ui);
            self.retire_worker();
            if !automatic {
                self.set_message(Some(messages::ProfileMessage::Cancelled));
            }
            self.publish(ui);
        }
    }

    pub fn stop(&mut self, ui: &DeskWindow) {
        // Preserve explicit session-only notice consent until the application exits.
        // Detached workers own their replies and cannot update this controller.
        if matches!(self.pending, Some((_, Pending::Forget | Pending::Reset))) {
            self.session_accepted = false;
            self.accepted = false;
            self.updates = false;
        }
        self.clear_own_prompt(ui);
        self.retire_worker();
        self.publish(ui);
    }

    /// Time until an idle worker must be polled again, without marking it busy.
    pub fn idle_delay_ms(&self) -> Option<u64> {
        if !self.active || self.busy() { return None; }
        let remaining = IDLE.saturating_sub(self.last?.elapsed());
        Some((remaining.as_millis() as u64).max(1))
    }

    pub fn busy(&self) -> bool {
        self.pending.is_some() || self.worker.busy()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn update_detail_translates_only_the_byte_unit() {
        let offer = Offer {
            version: "1.2.0".into(),
            url: "https://example.com/synthetic".into(),
            sha256: "a".repeat(64),
            bytes: 123456789,
            manual_only: false,
        };
        for (lang, unit) in [(0, "bytes"), (1, "bytes"), (2, "位元組"), (3, "位元組"), (4, "字节")] {
            assert_eq!(update_detail(&offer, lang),
                format!("https://example.com/synthetic\n1.2.0 · 123456789 {unit}\nSHA-256 {}", "a".repeat(64)));
        }
    }

    // OpenAI-Codex_UpdateSuccess: exercise the same receipt consumer used by tick.
    fn install_fixture() -> Profile {
        let offer = Offer {
            version: "1.2.0".into(), url: "test-offer".into(),
            sha256: "a".repeat(64), bytes: 123, manual_only: false,
        };
        Profile {
            offer: Some(offer.clone()), update_binding: Some(offer.clone()),
            verified_offer: Some(offer), available: true, downloaded: true,
            ..Default::default()
        }
    }

    #[test]
    fn install_receipt_requires_exact_current_verified_binding() {
        for value in [
            json!({}), json!({"started": false}), json!({"started": 1}),
            json!({"started": "true"}), json!({"started": true, "extra": 1}), Value::Null,
        ] {
            let mut profile = install_fixture();
            profile.finish_install(&value, true);
            assert_eq!(profile.status_message, Some(messages::ProfileMessage::Unverified));
            assert!(profile.offer.is_none() && profile.update_binding.is_none()
                && profile.verified_offer.is_none() && !profile.downloaded);
        }
        for mismatch in 0..5 {
            let mut profile = install_fixture();
            match mismatch {
                0 => profile.update_binding = None,
                1 => profile.offer = None,
                2 => profile.verified_offer = None,
                3 => profile.verified_offer.as_mut().unwrap().sha256 = "b".repeat(64),
                _ => profile.update_binding.as_mut().unwrap().version = "1.3.0".into(),
            }
            profile.finish_install(&json!({"started": true}), true);
            assert_eq!(profile.status_message, Some(messages::ProfileMessage::Unverified));
        }
        let mut expired = install_fixture();
        expired.finish_install(&json!({"started": true}), false);
        assert_eq!(expired.status_message, Some(messages::ProfileMessage::Unverified));

        let mut profile = install_fixture();
        profile.finish_install(&json!({"started": true}), true);
        assert_eq!(profile.status_message, Some(messages::ProfileMessage::InstallStarted));
        assert!(profile.offer.is_none() && profile.update_binding.is_none()
            && profile.verified_offer.is_none() && !profile.available && !profile.downloaded);
        // A second receipt cannot reuse the consumed binding.
        profile.finish_install(&json!({"started": true}), true);
        assert_eq!(profile.status_message, Some(messages::ProfileMessage::Unverified));
    }

    #[test]
    fn install_status_retranslates_only_while_owned() {
        let message = messages::ProfileMessage::InstallStarted;
        let old = Published {
            status: messages::profile_status(0, message),
            status_revision: 1, status_owned: true, lang: 0, ..Default::default()
        };
        for lang in 1..=4 {
            let next = Published {
                status: messages::profile_status(lang, message),
                status_revision: 1, lang, ..Default::default()
            };
            assert_eq!(status_write(Some(&old), &next, &old.status, true), (true, true));
            let other: SharedString = "Another page".into();
            assert_eq!(status_write(Some(&old), &next, &other, true), (false, false));
        }
    }

    #[test]
    fn status_retranslation_never_reclaims_another_pages_message() {
        let old = Published {
            status: messages::profile_status(0, messages::ProfileMessage::NoUpdates),
            status_revision: 1, status_owned: true, lang: 0, ..Default::default()
        };
        let next = Published {
            status: messages::profile_status(3, messages::ProfileMessage::NoUpdates),
            status_revision: 1, lang: 3, ..Default::default()
        };
        assert_eq!(status_write(Some(&old), &next, &old.status, true), (true, true));
        // Another page may publish the same text in a five-row model.
        assert_eq!(status_write(Some(&old), &next, &old.status, false), (false, false));
        let other: SharedString = "Another page".into();
        assert_eq!(status_write(Some(&old), &next, &other, true), (false, false));
        let displaced = Published { status_owned: false, ..next };
        let later = Published {
            status: messages::profile_status(4, messages::ProfileMessage::NoUpdates),
            status_revision: 1, lang: 4, ..Default::default()
        };
        assert_eq!(status_write(Some(&displaced), &later, &displaced.status, true), (false, false));
        let explicit = Published { status_revision: 2, ..later };
        assert_eq!(status_write(Some(&displaced), &explicit, &other, true), (true, true));
        let cleared = Published { status_revision: 3, ..Default::default() };
        assert_eq!(status_write(Some(&displaced), &cleared, &other, true), (false, false));
        assert_eq!(status_write(Some(&old), &cleared, &old.status, true), (true, false));
    }

    // OpenAI-Codex_ConsentLanguageAI: Only an existing preference grant permits this path.
    #[test]
    fn consent_language_requires_the_same_explicit_choice_and_generation() {
        assert!(consent_language_allowed(true, false, false, true, false, true, false, false));
        for flags in [
            (false, false, false, true, false, true, false, false),
            (true, true, false, true, false, true, false, false),
            (true, false, true, true, false, true, false, false),
            (true, false, false, false, false, true, false, false),
            (true, false, false, true, true, true, false, false),
            (true, false, false, true, false, false, false, false),
            (true, false, false, true, false, true, true, false),
            (true, false, false, true, false, true, false, true),
        ] {
            assert!(!consent_language_allowed(flags.0, flags.1, flags.2, flags.3,
                flags.4, flags.5, flags.6, flags.7));
        }
        let choice = ConsentLanguage { lang: 3, state: "generation".into(),
            directory: PathBuf::from("synthetic"), identity: (1, 2) };
        assert!(choice.matches(3, "generation"));
        assert!(!choice.matches(2, "generation"));
        assert!(!choice.matches(3, "changed"));
    }

    #[test]
    fn session_restore_requires_an_explicit_unremembered_choice() {
        assert!(restore_session(true, false, false));
        assert!(!restore_session(false, false, false));
        assert!(!restore_session(true, true, false));
        assert!(!restore_session(true, false, true));
    }

    // OpenAI-Codex_native111_profile_regression
    fn profile_reply(reset: bool, accepted: bool, updates: bool, lang: i32, remember: bool) -> Value {
        json!({
            "reset": reset, "accepted": accepted, "updates": updates,
            "lang": lang, "remember": remember, "stamp": "0123456789abcdef".repeat(4)
        })
    }

    fn profile_snapshot(profile: &Profile) -> (String, bool, bool, bool, bool, i32, bool, bool) {
        (profile.profile_state.clone(), profile.reset, profile.accepted, profile.updates,
         profile.remember, profile.lang, profile.ready, profile.needs_check)
    }

    #[test]
    fn profile_reply_rejects_inconsistent_consent() {
        let valid = [
            (false, false, false, false), (false, false, false, true),
            (false, true, false, false), (false, true, false, true),
            (false, true, true, false), (false, true, true, true),
            (true, false, false, false),
        ];
        for (reset, accepted, updates, remember) in valid {
            let mut profile = Profile::default();
            let reply = profile_reply(reset, accepted, updates, 0, remember);
            assert!(profile.apply_profile(&reply), "valid reply: {reply}");
            assert_eq!((profile.reset, profile.accepted, profile.updates, profile.remember),
                       (reset, accepted, updates, remember));
            assert_eq!(profile.profile_state, "0123456789abcdef".repeat(4));
            assert!(profile.ready);
            assert!(!profile.needs_check);
        }

        let mut profile = Profile::default();
        profile.language_chosen = true;
        profile.lang = 3;
        assert!(profile.apply_profile(&profile_reply(false, true, true, 0, true)));
        assert_eq!(profile.lang, 3);
        let before = profile_snapshot(&profile);
        let invalid = [
            (false, false, true, false), (false, false, true, true),
            (true, false, false, true), (true, false, true, false),
            (true, false, true, true), (true, true, false, false),
            (true, true, false, true), (true, true, true, false),
            (true, true, true, true),
        ];
        for (reset, accepted, updates, remember) in invalid {
            let mut reply = profile_reply(reset, accepted, updates, 0, remember);
            reply["stamp"] = json!("b".repeat(64));
            assert!(!profile.apply_profile(&reply), "invalid reply: {reply}");
            assert_eq!(profile_snapshot(&profile), before, "invalid reply: {reply}");
        }
        let mut unchosen = Profile::default();
        assert!(unchosen.apply_profile(&profile_reply(false, true, false, 2, false)));
        assert_eq!(unchosen.lang, 2);
    }

    #[test]
    fn profile_reply_requires_exact_lowercase_hex_stamp_and_fields() {
        let mut profile = Profile::default();
        profile.language_chosen = true;
        profile.lang = 3;
        assert!(profile.apply_profile(&profile_reply(false, true, true, 0, true)));
        let before = profile_snapshot(&profile);
        let valid = profile_reply(false, true, false, 1, false);
        let mut missing = valid.clone();
        missing.as_object_mut().unwrap().remove("stamp");
        let mut extra = valid.clone();
        extra["extra"] = json!(true);
        let mut substituted = missing.clone();
        substituted["extra"] = json!("b".repeat(64));
        for reply in [missing, extra, substituted] {
            assert!(!profile.apply_profile(&reply), "invalid fields: {reply}");
            assert_eq!(profile_snapshot(&profile), before, "invalid fields: {reply}");
        }
        for stamp in [
            json!(""), json!("a".repeat(63)), json!("a".repeat(65)),
            json!("A".repeat(64)), json!(format!("{}A", "a".repeat(63))),
            json!(format!("{}g", "a".repeat(63))), json!("é".repeat(32)),
            json!(64), json!(true), Value::Null, json!([]), json!({}),
        ] {
            let mut reply = valid.clone();
            reply["stamp"] = stamp;
            assert!(!profile.apply_profile(&reply), "invalid stamp: {reply}");
            assert_eq!(profile_snapshot(&profile), before, "invalid stamp: {reply}");
        }
    }
    #[test]
    fn rechecked_consent_stamp_rejects_changed_identity_or_permissions() {
        let stamp = || ProfileStamp { directory: PathBuf::from("profile"), identity: Some((1, 2)),
            updates: true, remember: true, session: false, persisted: true, state: "original".into() };
        assert!(stamp() == stamp());
        let mut changed = stamp();
        changed.identity = Some((1, 3));
        assert!(changed != stamp());
        changed = stamp();
        changed.updates = false;
        assert!(changed != stamp());
        changed = stamp();
        changed.directory = PathBuf::from("other");
        assert!(changed != stamp());
        changed = stamp();
        changed.persisted = false;
        assert!(changed != stamp());
        changed = stamp();
        changed.state = "replaced".into();
        assert!(changed != stamp());
    }

    #[test]
    fn reset_cancel_never_retires_a_submitted_write_or_other_profile() {
        assert!(reset_cancel_allowed(true, false, None));
        assert!(reset_cancel_allowed(true, false, Some(Pending::Profile)));
        assert!(!reset_cancel_allowed(true, false, Some(Pending::Reset)));
        assert!(!reset_cancel_allowed(false, false, None));
        assert!(!reset_cancel_allowed(true, true, None));
        for ready in [false, true] {
            for needs_check in [false, true] {
                for active in [false, true] {
                    assert_eq!(reset_request_current(ready, needs_check, active,
                        Some(Duration::ZERO), Some(Duration::ZERO)), ready && !needs_check && active);
                }
            }
        }
        assert!(profile_idle_expired(true, false, Some(IDLE)));
        assert!(!profile_idle_expired(true, false, Some(IDLE.saturating_sub(Duration::from_millis(1)))));
        assert!(!profile_idle_expired(true, true, Some(IDLE)));
        assert!(!profile_idle_expired(false, false, Some(IDLE)));
        assert!(!profile_idle_expired(true, false, None));
        // The existing consent surface clears the checkbox when readiness is revoked.
        let consent = include_str!("../ui/consent.slint");
        assert!(consent.contains("if !Desk.profile-ready"));
        assert!(consent.contains("Desk.action(\"profile_check\", \"\")"));
        assert!(consent.contains("changed ready =>"));
        assert!(consent.contains("root.reset-checked = false;"));
        assert!(consent.contains("available: root.reset-checked && Desk.profile-ready && Desk.reset-required"));
    }

    #[test]
    fn reset_expiry_precedes_idle_refresh_even_without_a_tick() {
        let fresh = Some(IDLE.saturating_sub(Duration::from_millis(1)));
        assert!(reset_request_current(true, false, true, fresh, fresh));
        for expired in [None, Some(IDLE), Some(IDLE + Duration::from_secs(1))] {
            assert!(!reset_request_current(true, false, true, expired, fresh));
            assert!(!reset_request_current(true, false, true, fresh, expired));
        }
        // A later event may refresh last, but cannot renew the explicit check.
        assert!(!reset_request_current(true, false, true, Some(IDLE), Some(Duration::ZERO)));
        let source = include_str!("profile.rs");
        let handler = source.split_once("fn handle_inner(").unwrap().1;
        let guard = handler.find("if op == \"reset\" && !reset_request_current(").unwrap();
        let cancel = handler[guard..].find("self.cancel_reset(ui);").unwrap() + guard;
        let refresh = handler.find("self.last = Some(Instant::now());").unwrap();
        assert!(guard < cancel && cancel < refresh);
    }

    #[test]
    fn automatic_checks_only_carry_untouched_and_authorized_into_settings() {
        for page in [0, 1, 5, 7] {
            assert!(carry_auto(page, true, false, true, true, true));
            assert!(carry_auto(page, false, true, true, true, true));
            assert!(!carry_auto(page, false, false, true, true, true));
            assert!(!carry_auto(page, true, false, false, true, true));
            assert!(!carry_auto(page, true, false, true, false, true));
            assert!(!carry_auto(page, false, true, true, true, false));
        }
        assert!(!carry_auto(6, true, true, true, true, true));
        let mut profile = Profile { ready: true, accepted: true, updates: true, ..Profile::default() };
        assert!(profile.auto_permitted());
        profile.updates = false;
        assert!(!profile.auto_permitted());
        profile.updates = true;
        profile.accepted = false;
        assert!(!profile.auto_permitted());
        profile.accepted = true;
        profile.read_only = true;
        assert!(!profile.auto_permitted());
        profile.read_only = false;
        profile.reset = true;
        assert!(!profile.auto_permitted());
    }

    #[test]
    fn clearing_an_offer_discards_all_confirmation_and_download_bindings() {
        let value = json!({"available": true, "version": "1.1.2",
            "url": format!("{RELEASE_ROOT}Snapshot-v1.1.2/ShadowPlayer_1.1.2_amd64.deb"),
            "sha256": "a".repeat(64), "bytes": 42});
        let offer = parse_offer_for(&value, false, "1.1.1", true).unwrap();
        let stamp = ProfileStamp { directory: PathBuf::from("profile"), identity: Some((1, 2)),
            updates: true, remember: true, session: false, persisted: true, state: "original".into() };
        let mut profile = Profile { ready: true, accepted: true, updates: false,
            offer: Some(offer.clone()), offer_auto: true, available: true, downloaded: true,
            offer_stamp: Some(stamp.clone()), check_stamp: Some(stamp),
            prompt_offer: Some(offer.clone()), update_binding: Some(offer.clone()),
            verified_offer: Some(offer), ..Profile::default() };
        profile.clear_offer();
        assert!(profile.offer.is_none() && profile.offer_stamp.is_none() && profile.check_stamp.is_none());
        assert!(profile.prompt_offer.is_none() && profile.update_binding.is_none() && profile.verified_offer.is_none());
        assert!(!profile.offer_auto && !profile.available && !profile.downloaded);
        assert!(!profile.auto_permitted());
        assert!(profile.accepted);
    }

    #[test]
    fn expired_update_replies_cannot_refresh_the_session() {
        for kind in [Pending::Check, Pending::AutoCheck, Pending::Download, Pending::Install] {
            let pending = Some((1, kind));
            assert!(!update_pending_expired(pending, Some(IDLE - Duration::from_millis(1))));
            assert!(update_pending_expired(pending, Some(IDLE)));
            assert!(update_pending_expired(pending, Some(IDLE + Duration::from_millis(1))));
            assert!(update_pending_expired(pending, None));
        }
        assert!(!update_pending_expired(Some((1, Pending::Profile)), None));
        assert!(!update_pending_expired(None, None));
    }

    #[test]
    fn only_newer_versions_or_a_same_version_stable_promotion_are_eligible() {
        for windows in [false, true] {
            let suffix = if windows { "_x64-setup.exe" } else { "_amd64.deb" };
            let offer = |version: &str, snapshot: bool| json!({
                "available": true, "version": version,
                "url": format!("{}{}{}/ShadowPlayer_{version}{suffix}", RELEASE_ROOT,
                    if snapshot { "Snapshot-v" } else { "v" }, version),
                "sha256": "a".repeat(64), "bytes": 42
            });
            for (version, snapshot, allowed) in [
                ("1.1.0", false, false), ("1.1.1", true, false), ("1.1.1", false, true),
                ("1.1.2", true, true), ("2.0.0", false, true), ("01.1.2", true, false),
            ] {
                let value = offer(version, snapshot);
                assert_eq!(parse_offer_for(&value, windows, "1.1.1", true).is_some(), allowed);
            }
            assert!(parse_offer_for(&offer("1.1.1", false), windows, "1.1.1", false).is_none());
            assert!(parse_offer_for(&offer("1.1.0", false), windows, "1.1.1", false).is_none());
            assert!(parse_offer_for(&offer("1.1.2", true), windows, "1.1.1", false).is_some());
        }
    }

    #[test]
    fn manual_only_and_download_replies_are_exact_and_platform_scoped() {
        let value = json!({"available": true, "version": "1.1.2",
            "url": format!("{RELEASE_ROOT}Snapshot-v1.1.2/ShadowPlayer_1.1.2_amd64.deb"),
            "sha256": "a".repeat(64), "bytes": 42, "manual_only": true});
        let manual = parse_offer_for(&value, false, "1.1.1", true).unwrap();
        assert!(manual.manual_only);
        assert!(parse_offer_for(&value, true, "1.1.1", true).is_none());
        for invalid in [json!(false), json!(1), Value::Null, json!("true")] {
            let mut changed = value.clone();
            changed["manual_only"] = invalid;
            assert!(parse_offer_for(&changed, false, "1.1.1", true).is_none());
        }
        let mut regular = value.clone();
        regular.as_object_mut().unwrap().remove("manual_only");
        let offer = parse_offer_for(&regular, false, "1.1.1", true).unwrap();
        let verified = json!({"downloaded": true, "sha256": "a".repeat(64)});
        let switched = json!({"downloaded": false, "sha256": "a".repeat(64), "manual_only": true});
        assert_eq!(download_result(&verified, &offer, true), DownloadResult::Verified);
        assert_eq!(download_result(&switched, &offer, true), DownloadResult::Manual);
        assert_eq!(download_result(&switched, &offer, false), DownloadResult::Invalid);
        assert_eq!(download_result(&verified, &manual, true), DownloadResult::Invalid);
        let mut wrong = switched.clone();
        wrong["sha256"] = json!("b".repeat(64));
        assert_eq!(download_result(&wrong, &offer, true), DownloadResult::Invalid);
        wrong = switched;
        wrong["path"] = json!("/untrusted");
        assert_eq!(download_result(&wrong, &offer, true), DownloadResult::Invalid);
        let none = json!({"available": false, "version": "", "url": "", "sha256": "", "bytes": 0});
        assert!(empty_check(&none));
        let mut malformed = none;
        malformed["bytes"] = json!(1);
        assert!(!empty_check(&malformed));
    }

    #[test]
    fn update_versions_are_canonical_and_bounded() {
        assert_eq!(update_version("1.1.1"), Some((1, 1, 1)));
        for version in ["01.1.1", "1.1", "1.1.1.0", "1.1000.0", "1.1.10000", "1.1.-1"] {
            assert_eq!(update_version(version), None);
        }
    }

    #[test]
    fn offers_require_the_project_release_source_and_complete_digest() {
        let suffix = if cfg!(target_os = "windows") { "_x64-setup.exe" } else { "_amd64.deb" };
        let valid = json!({
            "available": true, "version": "1.1.2", "url": format!("{}Snapshot-v1.1.2/ShadowPlayer_1.1.2{suffix}", RELEASE_ROOT),
            "sha256": "a".repeat(64), "bytes": 42
        });
        assert!(parse_offer(&valid).is_some());
        let mut invalid = valid.clone();
        invalid["url"] = json!("https://example.com/setup.exe");
        assert!(parse_offer(&invalid).is_none());
        invalid = valid.clone();
        invalid["url"] = json!(format!("{}tag/%2e%2e", RELEASE_ROOT));
        assert!(parse_offer(&invalid).is_none());
        invalid = valid.clone();
        invalid["url"] = json!(format!("{}v1.1.2/ShadowPlayer_1.1.2{suffix}", RELEASE_ROOT));
        assert!(parse_offer(&invalid).is_some());
        invalid["version"] = json!("1.1.1");
        assert!(parse_offer(&invalid).is_none());
        invalid = valid;
        invalid["sha256"] = json!("abc");
        assert!(parse_offer(&invalid).is_none());
    }
}
