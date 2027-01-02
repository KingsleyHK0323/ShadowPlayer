//! Local, explicitly managed data copies. OpenAI-Codex_SourceCode05
//! OpenAI-Codex_main_rules
//! OpenAI-Codex_main_regression
//! No operation deletes or overwrites an existing file.

use super::v3_library::{local_file, new_id, open_regular, valid_id};
use crate::{DataState, Desk, DeskWindow};
use serde::{Deserialize, Serialize};
use slint::{ComponentHandle, ModelRc, VecModel};
use std::collections::{HashMap, HashSet, VecDeque};
use std::cell::RefCell;
use std::rc::Rc;
use std::fs::{self, OpenOptions};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::time::{SystemTime, UNIX_EPOCH};

#[path = "v3_data_jobs.rs"]
mod jobs;
use jobs::{Gate, Job, Receipt, Request};

const VERSION: u32 = 1;
const MAX_ITEM: u64 = 64 * 1024 * 1024;
const MAX_TOTAL: u64 = 512 * 1024 * 1024;
const MAX_INDEX: u64 = 2 * 1024 * 1024;
const MAX_ITEMS: usize = 512;
const MAX_GENERATIONS: u32 = 4096;

fn sha256(input: &[u8]) -> String {
    const K: [u32; 64] = [
        0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
        0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
        0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
        0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
        0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
        0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
        0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
        0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
    ];
    let mut h = [0x6a09e667u32,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
    let bit_len = (input.len() as u64).wrapping_mul(8);
    let blocks = (input.len() + 9).div_ceil(64);
    for n in 0..blocks {
        let mut block = [0u8; 64];
        for (i, byte) in block.iter_mut().enumerate() {
            let pos = n * 64 + i;
            *byte = if pos < input.len() { input[pos] } else if pos == input.len() { 0x80 } else { 0 };
        }
        if n == blocks - 1 { block[56..].copy_from_slice(&bit_len.to_be_bytes()); }
        let mut w = [0u32; 64];
        for i in 0..16 { w[i] = u32::from_be_bytes(block[4*i..4*i+4].try_into().unwrap()); }
        for i in 16..64 {
            let a = w[i-15]; let b = w[i-2];
            let s0 = a.rotate_right(7) ^ a.rotate_right(18) ^ (a >> 3);
            let s1 = b.rotate_right(17) ^ b.rotate_right(19) ^ (b >> 10);
            w[i] = w[i-16].wrapping_add(s0).wrapping_add(w[i-7]).wrapping_add(s1);
        }
        let [mut a,mut b,mut c,mut d,mut e,mut f,mut g,mut z] = h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ (!e & g);
            let t1 = z.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            z=g; g=f; f=e; e=d.wrapping_add(t1); d=c; c=b; b=a; a=t1.wrapping_add(t2);
        }
        for (v, x) in h.iter_mut().zip([a,b,c,d,e,f,g,z]) { *v = v.wrapping_add(x); }
    }
    h.iter().map(|v| format!("{v:08x}")).collect()
}

fn game_key(s: &str) -> Option<&str> {
    let id = s.strip_prefix("g1.")?;
    valid_id(id).then_some(s)
}
fn source_key(s: &str) -> Option<&str> {
    let (game, source) = s.rsplit_once(".s")?;
    let n: u32 = source.parse().ok()?;
    (game_key(game).is_some() && n > 0 && n.to_string() == source).then_some(game)
}
fn digest_valid(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}
fn text_valid(s: &str, max: usize) -> bool {
    !s.is_empty() && s.len() <= max && !s.chars().any(char::is_control) && !sensitive_content(s.as_bytes())
}
fn now() -> u64 { SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs()) }

#[derive(Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Item {
    id: String, blob: String, name: String, owner: String, source: String,
    project: String, zone: usize, state: String, size: u64, digest: String,
    created: u64, modified: u64, dependencies: Vec<String>, backup_of: Option<String>,
    restore_zone: Option<usize>, retention_days: Option<u32>,
}
#[derive(Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Index {
    version: u32, root: String, generation: u32, items: Vec<Item>,
    global_mb: Option<u64>, game_mb: Option<u64>, free_mb: Option<u64>,
}
#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Envelope { index: Index, digest: String }

fn valid_index(index: &Index, root: &str) -> bool {
    if index.version != VERSION || index.root != root || !valid_id(root)
        || index.generation == 0 || index.generation > MAX_GENERATIONS || index.items.len() > MAX_ITEMS
        || [index.global_mb,index.game_mb,index.free_mb].iter().flatten().any(|v| *v > 1_048_576) { return false }
    let mut ids = HashSet::new();
    for item in &index.items {
        if !valid_id(&item.id) || !valid_id(&item.blob) || !ids.insert(item.id.as_str())
            || !text_valid(&item.name, 160) || game_key(&item.owner).is_none()
            || (!item.source.is_empty() && source_key(&item.source) != Some(item.owner.as_str()))
            || item.project.len() > 120 || item.project.chars().any(char::is_control) || sensitive_content(item.project.as_bytes())
            || !(1..=8).contains(&item.zone) || !matches!(item.state.as_str(), "active"|"archive"|"trash"|"removed")
            || item.size > MAX_ITEM || !digest_valid(&item.digest) || item.dependencies.len() > 32
            || item.dependencies.iter().any(|x| !valid_id(x) || x == &item.id)
            || item.backup_of.as_ref().is_some_and(|x| !valid_id(x))
            || item.restore_zone.is_some_and(|z| !(1..=8).contains(&z))
            || item.retention_days.is_some_and(|d| d == 0 || d > 36500) { return false }
    }
    let by_id: HashMap<&str, &Item> = index.items.iter().map(|i| (i.id.as_str(), i)).collect();
    if index.items.iter().any(|i| {
        i.dependencies.iter().any(|id| by_id.get(id.as_str()).is_none_or(|d| d.owner != i.owner))
            || i.backup_of.as_ref().is_some_and(|id| id == &i.id
                || by_id.get(id.as_str()).is_none_or(|d| d.owner != i.owner))
            || (i.zone == 5 && (i.backup_of.is_none() || i.restore_zone.is_none()))
    }) { return false }
    fn visit<'a>(id: &'a str, by_id: &HashMap<&'a str, &'a Item>, marks: &mut HashMap<&'a str, u8>) -> bool {
        match marks.get(id) { Some(1) => return false, Some(2) => return true, _ => {} }
        let Some(&item) = by_id.get(id) else { return false };
        marks.insert(id, 1);
        if item.dependencies.iter().any(|d| !visit(d, by_id, marks)) { return false }
        marks.insert(id, 2);
        true
    }
    let mut marks = HashMap::new();
    index.items.iter().all(|i| visit(&i.id, &by_id, &mut marks))
        && index.items.iter().map(|x| x.size).sum::<u64>() <= MAX_TOTAL
}

fn root_id(path: &Path) -> Option<&str> {
    let id = path.file_name()?.to_str()?.strip_prefix("ShadowPlayer-Data-")?;
    valid_id(id).then_some(id)
}
fn blob_path(root: &Path, item: &Item) -> PathBuf { root.join(format!("blob-{}.bin", item.blob)) }
fn index_path(root: &Path, generation: u32) -> PathBuf { root.join(format!("index-{generation:08}.json")) }

fn read_bounded(path: &Path, max: u64) -> Option<Vec<u8>> {
    let file = open_regular(path)?;
    read_handle(&file, max)
}
fn read_handle(file: &fs::File, max: u64) -> Option<Vec<u8>> {
    if file.metadata().ok()?.len() > max { return None }
    let mut bytes = Vec::new();
    file.take(max + 1).read_to_end(&mut bytes).ok()?;
    (bytes.len() as u64 <= max).then_some(bytes)
}
fn write_new(path: &Path, bytes: &[u8]) -> Result<(), &'static str> {
    local_file(path.to_str().ok_or("path")?).ok_or("path")?;
    let mut options = OpenOptions::new();
    options.write(true).create_new(true);
    #[cfg(unix)]
    { use std::os::unix::fs::OpenOptionsExt; options.mode(0o600); }
    let mut file = options.open(path).map_err(|e| if e.kind() == std::io::ErrorKind::AlreadyExists { "exists" } else { "write" })?;
    file.write_all(bytes).and_then(|_| file.sync_all()).map_err(|_| "partial")?;
    drop(file);
    if read_bounded(path, bytes.len() as u64).as_deref() != Some(bytes) { return Err("partial") }
    Ok(())
}
fn encode_next_index(root: &Path, mut index: Index) -> Result<(Index, Vec<u8>), &'static str> {
    let id = root_id(root).ok_or("path")?;
    let next = index.generation.checked_add(1).ok_or("limit")?;
    if next > MAX_GENERATIONS { return Err("limit") }
    index.generation = next;
    if !valid_index(&index, id) { return Err("invalid") }
    let digest = sha256(&serde_json::to_vec(&index).map_err(|_| "invalid")?);
    let bytes = serde_json::to_vec(&Envelope { index: index.clone(), digest }).map_err(|_| "invalid")?;
    if bytes.len() as u64 > MAX_INDEX { return Err("limit") }
    Ok((index, bytes))
}
#[cfg(test)]
fn save_index(root: &Path, index: Index) -> Result<Index, &'static str> {
    save_index_with_gate(root, index, &Gate::new(true))
}
fn save_index_with_gate(root: &Path, index: Index, gate: &Gate) -> Result<Index, &'static str> {
    if latest_generation(root) != Some(index.generation) { return Err("changed") }
    let (index, bytes) = encode_next_index(root, index)?;
    if !disk_capacity(root, index.global_mb, index.free_mb, bytes.len() as u64) { return Err("limit") }
    // Publish a complete index without replacing an existing generation.
    // A reader must never mistake an in-progress write for a corrupt checkpoint.
    let stage = root.join(format!("stage-index-{}.json", new_id().ok_or("random")?));
    gate.begin(root)?;
    write_new(&stage, &bytes)?;
    let target = index_path(root, index.generation);
    let published = fs::hard_link(&stage, &target)
        .map_err(|e| if e.kind() == std::io::ErrorKind::AlreadyExists { "changed" } else { "write" });
    if read_bounded(&stage, bytes.len() as u64).as_deref() == Some(bytes.as_slice()) {
        let _ = fs::remove_file(&stage);
    }
    published?;
    if read_bounded(&target, MAX_INDEX).as_deref() != Some(bytes.as_slice()) { return Err("partial") }
    Ok(index)
}
// Compare existing directory identities after resolving path aliases.
fn outside_store(root: &Path, parent: &Path) -> bool {
    let (Ok(root), Ok(parent)) = (fs::canonicalize(root), fs::canonicalize(parent)) else { return false };
    if !parent.is_dir() { return false }
    !parent.ancestors().any(|ancestor| {
        #[cfg(windows)]
        { ancestor.to_string_lossy().to_lowercase() == root.to_string_lossy().to_lowercase() }
        #[cfg(not(windows))]
        { ancestor == root }
    })
}
#[cfg(test)]
fn create_root(parent: &Path) -> Result<PathBuf, &'static str> {
    create_root_with_gate(parent, &Gate::new(true))
}
fn create_root_with_gate(parent: &Path, gate: &Gate) -> Result<PathBuf, &'static str> {
    let parent = local_file(parent.to_str().ok_or("path")?).ok_or("path")?;
    if !parent.is_dir() { return Err("path") }
    let root = parent.join(format!("ShadowPlayer-Data-{}", new_id().ok_or("random")?));
    let builder = fs::DirBuilder::new();
    #[cfg(unix)]
    let builder = {
        use std::os::unix::fs::DirBuilderExt;
        let mut builder = builder;
        builder.mode(0o700);
        builder
    };
    gate.begin(&root)?;
    builder.create(&root).map_err(|_| "write")?;
    Ok(root)
}
fn blank(root: &Path) -> Option<Index> {
    Some(Index { version: VERSION, root: root_id(root)?.into(), generation: 0, items: vec![],
        global_mb: None, game_mb: None, free_mb: None })
}
fn item_bytes(root: &Path, item: &Item) -> Option<Vec<u8>> {
    let bytes = read_bounded(&blob_path(root, item), MAX_ITEM)?;
    (bytes.len() as u64 == item.size && sha256(&bytes) == item.digest).then_some(bytes)
}

fn latest_generation(root: &Path) -> Option<u32> {
    local_file(root.to_str()?)?;
    let mut latest = 0;
    for (n, entry) in fs::read_dir(root).ok()?.enumerate() {
        if n >= 8192 { return None }
        let entry = entry.ok()?;
        let name = entry.file_name();
        let Some(name) = name.to_str() else { continue };
        if let Some(g) = name.strip_prefix("index-").and_then(|s| s.strip_suffix(".json")) {
            if g.len() == 8 {
                if let Ok(g) = g.parse::<u32>() {
                    if g > MAX_GENERATIONS { return None }
                    latest = latest.max(g);
                }
            }
        }
    }
    Some(latest)
}
fn read_generation(root: &Path, generation: u32) -> Option<Index> {
    let id = root_id(root)?;
    let bytes = read_bounded(&index_path(root, generation), MAX_INDEX)?;
    let envelope: Envelope = serde_json::from_slice(&bytes).ok()?;
    if envelope.index.generation != generation || !valid_index(&envelope.index, id)
        || sha256(&serde_json::to_vec(&envelope.index).ok()?) != envelope.digest { return None }
    Some(envelope.index)
}
fn current_index(root: &Path) -> Option<Index> {
    let generation = latest_generation(root)?;
    if generation == 0 { return None }
    read_generation(root, generation)
}
// Bound recovery work and reuse checks for immutable blobs shared by checkpoints.
fn complete_index(root: &Path, index: &Index, checked: &mut HashMap<(String, u64, String), bool>,
    budget: &mut u64, gate: &Gate) -> Option<bool> {
    for item in &index.items {
        if gate.cancelled() { return None }
        let key = (item.blob.clone(), item.size, item.digest.clone());
        let valid = if let Some(valid) = checked.get(&key) { *valid } else {
            *budget = budget.checked_sub(item.size)?;
            let valid = item_bytes(root, item).is_some();
            checked.insert(key, valid);
            valid
        };
        if !valid { return Some(false) }
    }
    Some(true)
}
#[cfg(test)]
fn recover_index(root: &Path) -> Option<(Index, u32)> {
    recover_index_with_gate(root, &Gate::new(false))
}
fn recover_index_with_gate(root: &Path, gate: &Gate) -> Option<(Index, u32)> {
    let latest = latest_generation(root)?;
    if latest < 2 { return None }
    let mut checked = HashMap::new();
    let mut budget = 2 * 1024 * 1024 * 1024u64;
    if let Some(index) = read_generation(root, latest) {
        if complete_index(root, &index, &mut checked, &mut budget, gate)? { return None }
    }
    // An incomplete search never establishes a safe recovery point.
    for generation in (latest.saturating_sub(64).max(1)..latest).rev() {
        if gate.cancelled() { return None }
        if let Some(index) = read_generation(root, generation) {
            if complete_index(root, &index, &mut checked, &mut budget, gate)? {
                return Some((index, latest))
            }
        }
    }
    None
}
#[cfg(test)]
fn commit(root: &Path, index: Index, expected: u32) -> Result<Index, &'static str> {
    commit_with_gate(root, index, expected, &Gate::new(true))
}
fn commit_with_gate(root: &Path, index: Index, expected: u32, gate: &Gate) -> Result<Index, &'static str> {
    if latest_generation(root) != Some(expected) { return Err("changed") }
    let mut next = index;
    next.generation = expected;
    save_index_with_gate(root, next, gate)
}
fn remaining_bytes(root: &Path) -> Option<u64> {
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::ffi::OsStrExt;
        #[link(name = "kernel32")]
        extern "system" {
            fn GetDiskFreeSpaceExW(path: *const u16, available: *mut u64,
                total: *mut u64, free: *mut u64) -> i32;
        }
        let wide: Vec<u16> = root.as_os_str().encode_wide().chain(Some(0)).collect();
        let mut available = 0;
        if unsafe { GetDiskFreeSpaceExW(wide.as_ptr(), &mut available, std::ptr::null_mut(), std::ptr::null_mut()) } == 0 {
            return None
        }
        Some(available)
    }
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::ffi::OsStrExt;
        let path = std::ffi::CString::new(root.as_os_str().as_bytes()).ok()?;
        let mut stat = std::mem::MaybeUninit::<libc::statvfs>::uninit();
        if unsafe { libc::statvfs(path.as_ptr(), stat.as_mut_ptr()) } != 0 { return None }
        let stat = unsafe { stat.assume_init() };
        (stat.f_frsize as u64).checked_mul(stat.f_bavail as u64)
    }
    #[cfg(not(any(target_os = "windows", target_os = "linux")))]
    { let _ = root; None }
}
fn disk_capacity(root: &Path, global_mb: Option<u64>, free_mb: Option<u64>, additional: u64) -> bool {
    let Some(used) = managed_bytes(root) else { return false };
    let Some(next) = used.checked_add(additional) else { return false };
    let limit = global_mb.map_or(MAX_TOTAL, |mb| MAX_TOTAL.min(mb * 1024 * 1024));
    if next > limit { return false }
    if let Some(mb) = free_mb {
        let Some(free) = remaining_bytes(root) else { return false };
        if free < additional.saturating_add(mb * 1024 * 1024) { return false }
    }
    true
}
fn managed_bytes(root: &Path) -> Option<u64> {
    local_file(root.to_str()?)?;
    let mut used = 0u64;
    for (n, entry) in fs::read_dir(root).ok()?.enumerate() {
        if n >= 8192 { return None }
        let entry = entry.ok()?;
        let meta = fs::symlink_metadata(entry.path()).ok()?;
        if !meta.is_file() || meta.file_type().is_symlink() { return None }
        #[cfg(windows)]
        {
            use std::os::windows::fs::MetadataExt;
            if meta.file_attributes() & 0x400 != 0 { return None }
        }
        used = used.checked_add(meta.len())?;
    }
    Some(used)
}
fn capacity(index: &Index, root: &Path, owner: &str, additional: u64) -> bool {
    if !disk_capacity(root, index.global_mb, index.free_mb, additional) { return false }
    let total: u64 = index.items.iter().map(|i| i.size).sum();
    let game: u64 = index.items.iter().filter(|i| i.owner == owner).map(|i| i.size).sum();
    let Some(total) = total.checked_add(additional) else { return false };
    let Some(game) = game.checked_add(additional) else { return false };
    if total > MAX_TOTAL || index.global_mb.is_some_and(|mb| total > mb * 1024 * 1024)
        || index.game_mb.is_some_and(|mb| game > mb * 1024 * 1024) { return false }
    if let Some(mb) = index.free_mb {
        let Some(free) = remaining_bytes(root) else { return false };
        if free < additional.saturating_add(mb * 1024 * 1024) { return false }
    }
    true
}
// Never remove an uncertain or previously referenced copy.
fn remove_unreferenced_staged(root: &Path, staged: &[Item]) -> bool {
    let Some(latest) = latest_generation(root) else { return false };
    for generation in 1..=latest {
        let Some(index) = read_generation(root, generation) else { return false };
        if index.items.iter().any(|i| staged.iter().any(|s| s.blob == i.blob)) { return false }
    }
    if staged.iter().any(|item| item_bytes(root, item).is_none()) { return false }
    for item in staged {
        if fs::remove_file(blob_path(root, item)).is_err() { return false }
    }
    true
}
#[cfg(test)]
fn add_blob(root: &Path, bytes: &[u8]) -> Result<String, &'static str> {
    let id = new_id().ok_or("random")?;
    write_new(&root.join(format!("blob-{id}.bin")), bytes)?;
    Ok(id)
}
fn equivalent(a: &Item, b: &Item) -> bool {
    let mut a = a.clone();
    a.blob = b.blob.clone();
    a == *b
}

enum BlobSource {
    Bytes(Vec<u8>),
    Managed(PathBuf, Item),
}

fn verified_copy(root: &Path, item: &Item) -> Result<Vec<u8>, &'static str> {
    let bytes = item_bytes(root, item).ok_or("corrupt")?;
    if sensitive_content(&bytes) { return Err("invalid") }
    Ok(bytes)
}

// Preflight the entire snapshot before creating a destination. Load at most one
// managed file at a time and reject inconsistent metadata for shared contents.
fn copy_store(old: &Path, index: &Index, parent: &Path, result_path: &mut String, gate: &Gate) -> Result<(), &'static str> {
    if current_index(old).as_ref() != Some(index) { return Err("changed") }
    if !outside_store(old, parent) { return Err("path") }
    let mut next = index.clone();
    next.generation = 0;
    // The destination has a different, fixed-width root ID.
    let (_, encoded) = encode_next_index(old, next.clone())?;
    let mut needed = encoded.len() as u64;
    let mut copies = Vec::new();
    let mut seen = HashMap::new();
    for item in &index.items {
        let identity = (item.size, item.digest.as_str());
        if let Some(previous) = seen.insert(item.blob.as_str(), identity) {
            if identity != previous { return Err("corrupt") }
            continue
        }
        needed = needed.checked_add(item.size).ok_or("limit")?;
        copies.push(item);
    }
    let reserve = index.free_mb.unwrap_or(0) * 1024 * 1024;
    let limit = index.global_mb.map_or(MAX_TOTAL, |mb| MAX_TOTAL.min(mb * 1024 * 1024));
    if needed > limit || remaining_bytes(parent).is_none_or(|free| free < needed.saturating_add(reserve)) {
        return Err("limit")
    }
    for item in &copies {
        if gate.cancelled() { return Err("cancelled") }
        drop(verified_copy(old, item)?);
    }
    if current_index(old).as_ref() != Some(index) { return Err("changed") }
    let root = create_root_with_gate(parent, gate)?;
    *result_path = root.to_string_lossy().into_owned();
    next.root = root_id(&root).ok_or("path")?.into();
    let mut staged = Vec::new();
    let result = (|| {
        for item in copies {
            let bytes = verified_copy(old, item)?;
            write_new(&blob_path(&root, item), &bytes)?;
            staged.push(item.clone());
        }
        if current_index(old).as_ref() != Some(index) { return Err("changed") }
        save_index_with_gate(&root, next, gate)?;
        Ok(())
    })();
    if result.is_err() && result != Err("partial") && !remove_unreferenced_staged(&root, &staged) {
        return Err("partial")
    }
    result
}

#[derive(Clone)]
enum Plan {
    Create(PathBuf), Open(PathBuf), Recover(PathBuf, u32, u32), Peer(PathBuf), CopyStore(PathBuf),
    Import(PathBuf, Item), States(Vec<(String, String)>), Edit(Item),
    Limits(Option<u64>, Option<u64>, Option<u64>), Backup(Vec<Item>), Restore(Vec<Item>),
    Export(PathBuf, Vec<Item>, usize), ImportPackage(PathBuf, String), RecoverImport(PathBuf, String), Move(Vec<Item>),
    Sync { peer: PathBuf, generation: u32, remote: Item, local: Option<Item> },
}

#[derive(Clone)]
struct CapacitySample {
    at: u64, managed: u64, logical: u64, free: u64, count: usize,
}
#[derive(Default)]
struct DragContext {
    root: String,
    generation: u32,
    token: Rc<()>,
}
struct DragBinding {
    root: String,
    generation: u32,
    token: Rc<()>,
    ids: Vec<String>,
}
fn bound_drag(data: &slint::DataTransfer, context: &DragContext) -> Option<Rc<DragBinding>> {
    let binding = data.user_data()?.downcast::<DragBinding>().ok()?;
    (Rc::ptr_eq(&binding.token, &context.token) && binding.root == context.root
        && binding.generation == context.generation).then_some(binding)
}

#[derive(Default)]
pub(crate) struct DataController {
    session: Snapshot,
    game: String,
    job: Option<Job>,
    receipt: Option<Receipt>,
    drag_initialized: bool,
    drag_context: Rc<RefCell<DragContext>>,
}

// The storage core contains only owned data. UI bindings stay on DataController.
#[derive(Clone)]
pub(crate) struct Snapshot {
    gate: Gate,
    root: Option<PathBuf>, index: Option<Index>, peer: Option<PathBuf>, peer_generation: Option<u32>,
    pending: Option<Plan>, selected: HashSet<String>, focus: Option<String>,
    visible: Vec<String>, health: HashMap<String, String>, resolved: HashSet<String>,
    area: usize, sort: usize, state_filter: usize, duplicates: bool,
    query: String, owner_filter: String, root_path: String, input_path: String,
    peer_path: String, package_path: String, package_kind: usize, name: String, owner: String, source: String, project: String,
    dependencies: String, days: String, global_mb: String, game_mb: String, free_mb: String,
    status: &'static str, review_text: String, sync_choice: Option<String>, result_path: String,
    capacity_history: VecDeque<CapacitySample>,
}
impl Default for Snapshot {
    fn default() -> Self {
        Self { root: None, index: None, peer: None, peer_generation: None, pending: None, selected: HashSet::new(), focus: None,
            visible: vec![], health: HashMap::new(), resolved: HashSet::new(), area: 0, sort: 0,
            state_filter: 0, duplicates: false, query: String::new(), owner_filter: String::new(),
            root_path: String::new(), input_path: String::new(), peer_path: String::new(), package_path: String::new(), package_kind: 0,
            name: String::new(), owner: String::new(), source: String::new(), project: String::new(),
            dependencies: String::new(), days: String::new(), global_mb: String::new(),
            game_mb: String::new(), free_mb: String::new(), status: "empty", review_text: String::new(), sync_choice: None, result_path: String::new(), capacity_history: VecDeque::new(),
            gate: Gate::new(true) }
    }
}
// Storage tests exercise the same operation core without creating a window.
#[cfg(test)]
impl std::ops::Deref for DataController {
    type Target = Snapshot;
    fn deref(&self) -> &Snapshot { &self.session }
}
#[cfg(test)]
impl std::ops::DerefMut for DataController {
    fn deref_mut(&mut self) -> &mut Snapshot { &mut self.session }
}
fn tr(lang: i32, preview: i32, en: &str, hk: &str, tw: &str, cn: &str) -> slint::SharedString {
    if let Some((ja, ko)) = super::v3_preferences::v3_lang_data::lookup(en) {
        if preview == 5 { return ja.into() }
        if preview == 6 { return ko.into() }
    }
    crate::messages::tr(lang, en, en, hk, tw, cn)
}
fn status_text(code: &str, lang: i32, preview: i32) -> slint::SharedString {
    let job = match code {
        "checking" => Some(("Checking data. You can still cancel.",
            "正在檢查資料，仍可取消。", "正在检查数据，仍可取消。",
            "データを確認しています。まだキャンセルできます。", "데이터를 확인하고 있습니다. 아직 취소할 수 있습니다.")),
        "cancelling" => Some(("Cancelling. Waiting for the current check to finish.",
            "正在取消，請等候目前的檢查結束。", "正在取消，请等待当前检查结束。",
            "キャンセル中です。現在の確認が終わるまでお待ちください。", "취소 중입니다. 현재 확인 작업이 끝날 때까지 기다려 주세요.")),
        "writing" => Some(("Writing data. Wait for the result before leaving or closing the app.",
            "正在寫入資料，請等候結果後再離開此頁或關閉程式。", "正在写入数据，请等待结果后再离开此页或关闭应用。",
            "書き込み中です。結果が出るまでページを移動したり、アプリを閉じたりしないでください。",
            "데이터를 쓰는 중입니다. 페이지를 이동하거나 앱을 닫기 전에 결과를 기다려 주세요.")),
        "worker-unavailable" => Some(("The check could not finish. No write started.",
            "無法完成檢查，尚未開始寫入。", "无法完成检查，尚未开始写入。",
            "確認を完了できませんでした。書き込みは開始されていません。", "확인을 마치지 못했습니다. 쓰기는 시작되지 않았습니다.")),
        "unknown" => Some(("Write result unknown. Inspect the destination before trying again.",
            "無法確認寫入結果，請先檢查目的地再決定是否重試。", "无法确认写入结果，请先检查目标位置再决定是否重试。",
            "書き込み結果が不明です。再試行の前に保存先を確認してください。", "쓰기 결과를 알 수 없습니다. 다시 시도하기 전에 저장 위치를 확인하세요.")),
        "receipt" => Some(("Last write result", "上次寫入結果", "上次写入结果", "前回の書き込み結果", "최근 쓰기 결과")),
        _ => None,
    };
    if let Some((en, hk, cn, ja, ko)) = job {
        return match preview {
            5 => ja.into(), 6 => ko.into(), _ => tr(lang, preview, en, hk, hk, cn),
        }
    }
    let (en, hk, cn) = match code {
        "empty" => ("Create or open a local managed data folder.", "請建立或開啟本機管理資料夾。", "请创建或打开本地管理文件夹。"),
        "review" => ("Review the operation before confirming.", "確認前請核對操作。", "确认前请核对操作。"),
        "done" => ("Operation saved. Original files remain unchanged.", "已儲存操作。原檔維持不變。", "已保存操作。原文件保持不变。"),
        "opened" => ("Managed folder opened. Verify files before use.", "已開啟管理資料夾。使用前請驗證檔案。", "已打开管理文件夹。使用前请验证文件。"),
        "invalid" => ("Invalid selection or fields. Check the path, owner and dependencies.", "選取或欄位無效。請核對路徑、歸屬及相依項目。", "选择或字段无效。请核对路径、归属及依赖项。"),
        "changed" => ("The data changed. Review the operation again.", "資料已變更。請重新核對操作。", "数据已更改。请重新核对操作。"),
        "limit" => ("Capacity or file limit reached. No existing files were overwritten.", "已達容量或檔案上限。現有檔案未被覆寫。", "已达容量或文件上限。现有文件未被覆盖。"),
        "path" => ("Choose an accessible local path without links.", "請選擇可存取且不含連結的本機路徑。", "请选择可访问且不含链接的本地路径。"),
        "transaction" => ("Import interrupted. Keep the transaction record shown for inspection before retrying.",
            "匯入中斷。重試前請保留所示交易記錄以供檢查。", "导入中断。重试前请保留所示交易记录以供检查。"),
        "partial" => ("Write failed. A new incomplete file may remain. Open recovery to inspect the index.", "寫入失敗。可能留下不完整的新檔。請使用復原檢查索引。", "写入失败。可能留下不完整的新文件。请使用恢复检查索引。"),
        "exists" => ("The destination already exists. It was not replaced.", "目的地已存在。未取代檔案。", "目标已存在。未替换文件。"),
        "write" => ("Could not create a new file. Existing files were not replaced.", "無法建立新檔。現有檔案未被取代。", "无法创建新文件。现有文件未被替换。"),
        "no-checkpoint" => ("No complete older checkpoint could be verified within the recovery limits. Keep the originals.",
            "未能在復原限制內驗證完整的舊檢查點。請保留原件。", "未能在恢复限制内验证完整的旧检查点。请保留原件。"),
        "corrupt" => ("Integrity check failed. Keep the originals and restore from a verified backup.", "完整性檢查失敗。請保留原件並從已驗證備份復原。", "完整性检查失败。请保留原件并从已验证备份恢复。"),
        "verified" => ("Selected copies passed the integrity check.", "選取副本已通過完整性檢查。", "所选副本已通过完整性检查。"),
        "cancelled" => ("Cancelled. No changes were made.", "已取消。未變更資料。", "已取消。未更改数据。"),
        "dependency" => ("Active dependants prevent this change. Select them too or leave the item active.", "使用中的相依項目阻止此變更。請一併選取或保留項目。", "使用中的依赖项阻止此更改。请一并选择或保留项。"),
        "peer" => ("Local peer loaded. Review each difference separately.", "已載入本機對端。請逐項核對差異。", "已加载本地对端。请逐项核对差异。"),
        "equal" => ("No unresolved incoming differences.", "沒有待處理的傳入差異。", "没有待处理的传入差异。"),
        "recovered" => ("A verified earlier index was saved as a new revision.", "已將較早的有效索引儲存為新版本。", "已将较早的有效索引保存为新版本。"),
        "capacity-checked" => ("Manual capacity check completed for the current managed folder.", "已完成目前管理資料夾的手動容量查核。", "已完成当前管理文件夹的手动容量检查。"),
        "capacity-failed" => ("Capacity check failed or the folder changed. No history was added.", "容量查核失敗或資料夾已變更。未新增歷史。", "容量检查失败或文件夹已更改。未新增历史。"),
        "history-cleared" => ("Manual capacity history cleared for this session.", "已清空本次工作階段的手動容量歷史。", "已清空本次会话的手动容量历史。"),
        "drag-ended" => ("Drag cancelled or unavailable. Use the move controls.", "拖放已取消或不可用。請使用移動控制項。", "拖放已取消或不可用。请使用移动控件。"),
        "folder" => ("Managed folder location shown.", "已顯示管理資料夾位置。", "已显示管理文件夹位置。"),
        "folder-unavailable" => ("Open the displayed folder path manually on this platform.", "此平台請手動開啟顯示的資料夾路徑。", "此平台请手动打开显示的文件夹路径。"),
        "stopped" => ("Pending action stopped. Saved data is retained.", "已停止待確認操作。已儲存資料保留。", "已停止待确认操作。已保存数据保留。"),
        _ => ("Check the operation and try again.", "請核對操作後重試。", "请核对操作后重试。"),
    };
    tr(lang, preview, en, hk, hk, cn)
}
fn parse_limit(s: &str) -> Option<Option<u64>> {
    if s.trim().is_empty() { return Some(None) }
    let n: u64 = s.trim().parse().ok()?;
    (n > 0 && n <= 1_048_576).then_some(Some(n))
}
fn ids(s: &str) -> Option<Vec<String>> {
    if s.trim().is_empty() { return Some(vec![]) }
    let list: Vec<String> = s.split(',').map(|s| s.trim().to_owned()).collect();
    let unique: HashSet<_> = list.iter().collect();
    (list.len() <= 32 && unique.len() == list.len() && list.iter().all(|s| valid_id(s))).then_some(list)
}
fn drag_ids(payload: &str) -> Option<Vec<String>> {
    let ids = ids(payload)?;
    (!ids.is_empty()).then_some(ids)
}
fn item_label(item: &Item) -> String {
    format!("{} · {} · {} B · {} · {}", item.name, item.owner, item.size, item.state, item.id)
}
impl Snapshot {
    fn record_capacity(&mut self, sample: CapacitySample) {
        if self.capacity_history.len() == 8 { self.capacity_history.pop_front(); }
        self.capacity_history.push_back(sample);
    }
    fn set_pending(&mut self, plan: Plan, description: String) {
        self.pending = Some(plan); self.review_text = description; self.status = "review";
    }
    fn load_root(&mut self, path: PathBuf, index: Index) {
        self.root_path = path.to_string_lossy().into_owned();
        self.global_mb = index.global_mb.map_or_else(String::new, |v| v.to_string());
        self.game_mb = index.game_mb.map_or_else(String::new, |v| v.to_string());
        self.free_mb = index.free_mb.map_or_else(String::new, |v| v.to_string());
        self.root = Some(path); self.index = Some(index);
        self.peer = None; self.peer_generation = None; self.resolved.clear(); self.selected.clear(); self.focus = None; self.health.clear();
        self.capacity_history.clear();
    }
    fn selected_items(&self) -> Vec<Item> {
        self.index.as_ref().map_or_else(Vec::new, |i| i.items.iter()
            .filter(|x| self.selected.contains(&x.id)).cloned().collect())
    }
    fn commit_index(&mut self, index: Index) -> Result<(), &'static str> {
        let root = self.root.as_ref().ok_or("path")?;
        let base = self.index.as_ref().ok_or("path")?;
        // Only explicit checkpoint recovery may supersede a damaged revision.
        if index.generation != base.generation || current_index(root).as_ref() != Some(base) {
            return Err("changed")
        }
        let saved = commit_with_gate(root, index, base.generation, &self.gate)?;
        self.index = Some(saved); self.health.clear(); self.resolved.clear();
        Ok(())
    }
    fn commit_import(&mut self, index: Index, writes: Vec<(Item, BlobSource)>) -> Result<(), &'static str> {
        let root = self.root.as_ref().ok_or("path")?.clone();
        let base = self.index.as_ref().ok_or("path")?;
        if index.generation != base.generation || current_index(&root).as_ref() != Some(base) {
            return Err("changed")
        }
        let (_, encoded) = encode_next_index(&root, index.clone())?;
        let journal = serde_json::to_vec(&(index.generation,
            writes.iter().map(|(item, _)| item).collect::<Vec<_>>())).map_err(|_| "invalid")?;
        let additional = writes.iter().try_fold(encoded.len() as u64 + journal.len() as u64,
            |total, (item, _)| total.checked_add(item.size)).ok_or("limit")?;
        if !disk_capacity(&root, index.global_mb, index.free_mb, additional) { return Err("limit") }
        let journal_path = root.join(format!("transaction-{}.json", new_id().ok_or("random")?));
        self.gate.begin(&journal_path)?;
        if let Err(e) = write_new(&journal_path, &journal) {
            if e == "partial" {
                self.result_path = journal_path.to_string_lossy().into_owned();
                return Err("transaction")
            }
            return Err(e)
        }
        // Recovery must not attach a copy between the rollback scan and removal.
        let guard = match locked_transaction(&root, &journal_path) {
            Ok((file, bytes)) if bytes == journal => file,
            _ => {
                self.result_path = journal_path.to_string_lossy().into_owned();
                return Err("transaction")
            }
        };
        let mut staged = Vec::new();
        let result = (|| {
            for (item, source) in writes {
                let bytes = match source {
                    BlobSource::Bytes(bytes) => {
                        if bytes.len() as u64 != item.size || sha256(&bytes) != item.digest { return Err("corrupt") }
                        bytes
                    }
                    BlobSource::Managed(path, original) => {
                        if original.size != item.size || original.digest != item.digest { return Err("corrupt") }
                        verified_copy(&path, &original)?
                    }
                };
                write_new(&blob_path(&root, &item), &bytes)?;
                staged.push(item);
            }
            self.commit_index(index)
        })();
        let settled = result.is_ok() || (result != Err("partial") && remove_unreferenced_staged(&root, &staged));
        drop(guard);
        if settled {
            // Only remove the transaction record created by this operation.
            if read_bounded(&journal_path, journal.len() as u64).as_deref() == Some(journal.as_slice()) {
                let _ = fs::remove_file(&journal_path);
            }
        } else {
            // Retain the record and all uncertain files for manual inspection.
            self.result_path = journal_path.to_string_lossy().into_owned();
            return Err("transaction")
        }
        result
    }
    fn import_draft(&self) -> Option<(PathBuf, Item)> {
        let path = local_file(&self.input_path)?;
        if sensitive_path(&path) { return None }
        let bytes = read_bounded(&path, MAX_ITEM)?;
        if sensitive_content(&bytes) { return None }
        let owner = self.owner.trim().to_owned();
        let source = self.source.trim().to_owned();
        if game_key(&owner).is_none() || (!source.is_empty() && source_key(&source) != Some(owner.as_str()))
            || !text_valid(&self.name, 160) || self.project.len() > 120 || self.project.chars().any(char::is_control)
            || sensitive_content(self.project.as_bytes()) {
            return None
        }
        let dependencies = ids(&self.dependencies)?;
        let index = self.index.as_ref()?;
        if dependencies.iter().any(|id| !index.items.iter().any(|i| &i.id == id && i.owner == owner && i.state == "active")) {
            return None
        }
        let zone = match self.area { 0 => 1, 1..=4 | 7 => self.area, _ => return None };
        let item = Item { id: new_id()?, blob: new_id()?, name: self.name.clone(), owner, source,
            project: self.project.clone(), zone, state: "active".into(), size: bytes.len() as u64,
            digest: sha256(&bytes), created: now(), modified: now(), dependencies,
            backup_of: None, restore_zone: None, retention_days: None };
        Some((path, item))
    }
    fn apply(&mut self, plan: Plan) -> Result<(), &'static str> {
        match plan {
            Plan::Create(parent) => {
                let root = create_root_with_gate(&parent, &self.gate)?;
                self.result_path = root.to_string_lossy().into_owned();
                let index = blank(&root).ok_or("path")?;
                let saved = save_index_with_gate(&root, index, &self.gate)?;
                self.load_root(root, saved); self.status = "opened";
            }
            Plan::Open(path) => {
                let index = current_index(&path).ok_or("corrupt")?;
                self.load_root(path, index); self.status = "opened";
            }
            Plan::Recover(path, expected, checkpoint) => {
                let (index, latest) = recover_index_with_gate(&path, &self.gate).ok_or("corrupt")?;
                if latest != expected || index.generation != checkpoint { return Err("changed") }
                let saved = commit_with_gate(&path, index, latest, &self.gate)?;
                self.load_root(path, saved); self.status = "recovered";
            }
            Plan::Peer(path) => {
                let index = current_index(&path).ok_or("corrupt")?;
                if self.index.as_ref().is_some_and(|i| i.root == index.root) { return Err("invalid") }
                self.peer = Some(path); self.peer_generation = Some(index.generation); self.resolved.clear(); self.status = "peer";
            }
            Plan::CopyStore(parent) => {
                let old = self.root.as_ref().ok_or("path")?;
                let index = self.index.as_ref().ok_or("path")?;
                copy_store(old, index, &parent, &mut self.result_path, &self.gate)?;
                self.status = "done";
            }
            Plan::Import(path, item) => {
                let root = self.root.as_ref().ok_or("path")?.clone();
                let mut index = self.index.clone().ok_or("path")?;
                if !capacity(&index, &root, &item.owner, item.size) || index.items.len() >= MAX_ITEMS { return Err("limit") }
                let bytes = read_bounded(&path, MAX_ITEM).ok_or("changed")?;
                if bytes.len() as u64 != item.size || sha256(&bytes) != item.digest || sensitive_content(&bytes) { return Err("changed") }
                if current_index(&root).map(|i| i.generation) != Some(index.generation) { return Err("changed") }
                index.items.push(item.clone());
                self.commit_import(index, vec![(item, BlobSource::Bytes(bytes))])?;
            }
            Plan::States(changes) => {
                let mut index = self.index.clone().ok_or("path")?;
                for item in &mut index.items {
                    if let Some((_, state)) = changes.iter().find(|(id, _)| id == &item.id) {
                        item.state = state.clone(); item.modified = now();
                    }
                }
                for item in &index.items {
                    if item.state == "active" && item.dependencies.iter().any(|id|
                        !index.items.iter().any(|d| &d.id == id && d.state == "active")) { return Err("dependency") }
                }
                self.commit_index(index)?;
            }
            Plan::Move(items) => {
                let mut index = self.index.clone().ok_or("path")?;
                for item in items {
                    let existing = index.items.iter_mut().find(|i| i.id == item.id).ok_or("changed")?;
                    *existing = item;
                }
                self.commit_index(index)?;
            }
            Plan::Edit(item) => {
                let mut index = self.index.clone().ok_or("path")?;
                let existing = index.items.iter_mut().find(|i| i.id == item.id).ok_or("changed")?;
                *existing = item; self.commit_index(index)?;
            }
            Plan::Limits(global, game, free) => {
                let mut index = self.index.clone().ok_or("path")?;
                index.global_mb = global; index.game_mb = game; index.free_mb = free;
                let root = self.root.as_ref().ok_or("path")?;
                if !capacity(&index, root, "", 0) { return Err("limit") }
                for item in &index.items {
                    if self.gate.cancelled() { return Err("cancelled") }
                    if !capacity(&index, root, &item.owner, 0) { return Err("limit") }
                }
                self.commit_index(index)?;
            }
            Plan::Backup(items) | Plan::Restore(items) => {
                let root = self.root.as_ref().ok_or("path")?.clone();
                let mut index = self.index.clone().ok_or("path")?;
                if index.items.len() + items.len() > MAX_ITEMS { return Err("limit") }
                let mut writes = Vec::with_capacity(items.len());
                for item in items {
                    if self.gate.cancelled() { return Err("cancelled") }
                    if !capacity(&index, &root, &item.owner, item.size) { return Err("limit") }
                    if !index.items.contains(&item) { return Err("changed") }
                    let mut copy = item.clone();
                    copy.id = new_id().ok_or("random")?; copy.blob = new_id().ok_or("random")?;
                    copy.created = now(); copy.modified = copy.created;
                    if item.zone == 5 && item.backup_of.is_some() {
                        copy.zone = item.restore_zone.unwrap_or(2); copy.backup_of = None; copy.restore_zone = None;
                    } else {
                        copy.zone = 5; copy.backup_of = Some(item.id.clone()); copy.restore_zone = Some(item.zone);
                    }
                    copy.state = "active".into();
                    writes.push((copy.clone(), BlobSource::Managed(root.clone(), item)));
                    index.items.push(copy);
                }
                self.commit_import(index, writes)?;
            }
            Plan::Export(path, items, kind) => {
                let root = self.root.as_ref().ok_or("path")?;
                let index = self.index.as_ref().ok_or("path")?;
                if current_index(root).map(|i| i.generation) != Some(index.generation) { return Err("changed") }
                export_package(root, &path, &items, kind, &self.gate)?;
                self.result_path = path.to_string_lossy().into_owned();
            }
            Plan::ImportPackage(path, digest) => {
                let root = self.root.as_ref().ok_or("path")?.clone();
                let index = self.index.clone().ok_or("path")?;
                let (next, writes) = import_package(&root, &index, &path, &digest, &self.gate)?;
                self.commit_import(next, writes)?;
            }
            Plan::RecoverImport(path, digest) => {
                let root = self.root.as_ref().ok_or("path")?.clone();
                let index = self.index.clone().ok_or("path")?;
                let (next, actual, guard) = interrupted_with_gate(&root, &index, &path, &self.gate)?;
                if actual != digest { return Err("changed") }
                self.commit_index(next)?;
                drop(guard);
            }
            Plan::Sync { peer, generation, remote, local } => {
                let root = self.root.as_ref().ok_or("path")?.clone();
                let mut index = self.index.clone().ok_or("path")?;
                if current_index(&root).map(|i| i.generation) != Some(index.generation) { return Err("changed") }
                let peer_index = current_index(&peer).ok_or("changed")?;
                if peer_index.generation != generation || !peer_index.items.iter().any(|i| i == &remote) { return Err("changed") }
                let choice = self.sync_choice.take().unwrap_or_default();
                if local.as_ref().is_some_and(|old| old.owner != remote.owner || old.source != remote.source) { return Err("invalid") }
                if local.is_some() && choice == "local" { self.resolved.insert(remote.id); return Ok(()) }
                if local.is_some() && !matches!(choice.as_str(), "newer" | "both") { return Err("invalid") }
                if let Some(old) = local.as_ref() {
                    if choice == "newer" && old.modified >= remote.modified {
                        if old.modified == remote.modified { return Err("invalid") }
                        self.resolved.insert(remote.id); return Ok(())
                    }
                }
                if choice == "newer" && local.as_ref().is_some_and(|old| index.items.iter().any(|i|
                    i.dependencies.contains(&old.id) || i.backup_of.as_ref() == Some(&old.id))) { return Err("dependency") }
                if !capacity(&index, &root, &remote.owner, remote.size) || index.items.len() >= MAX_ITEMS { return Err("limit") }
                let mut copy = remote.clone();
                copy.blob = new_id().ok_or("random")?;
                if let Some(old) = local {
                    if choice == "both" { copy.id = new_id().ok_or("random")?; }
                    else {
                        let mut archived = old.clone(); archived.id = new_id().ok_or("random")?;
                        archived.state = "archive".into(); index.items.push(archived);
                        index.items.retain(|i| i.id != old.id);
                    }
                }
                // A remote trash state never propagates a deletion.
                if copy.state == "trash" || copy.state == "removed" { copy.state = "archive".into(); }
                // Dependencies must already exist locally. Reject an incomplete transfer.
                if copy.dependencies.iter().any(|d| !index.items.iter().any(|i| &i.id == d)) { return Err("dependency") }
                index.items.push(copy.clone());
                let resolved = self.resolved.clone();
                self.commit_import(index, vec![(copy, BlobSource::Managed(peer, remote.clone()))])?;
                self.resolved = resolved; self.resolved.insert(remote.id);
            }
        }
        Ok(())
    }

    fn prepare(&mut self, op: &str, value: &str) {
        self.result_path.clear();
        if let Some(field) = op.strip_prefix("data-edit-") {
            if value.len() <= 2048 && !value.chars().any(char::is_control) {
                let target = match field {
                    "query" => Some(&mut self.query), "owner-filter" => Some(&mut self.owner_filter),
                    "root-path" => Some(&mut self.root_path), "input-path" => Some(&mut self.input_path),
                    "peer-path" => Some(&mut self.peer_path), "package-path" => Some(&mut self.package_path), "name" => Some(&mut self.name),
                    "owner" => Some(&mut self.owner), "source" => Some(&mut self.source),
                    "project" => Some(&mut self.project), "dependencies" => Some(&mut self.dependencies),
                    "days" => Some(&mut self.days), "global-mb" => Some(&mut self.global_mb),
                    "game-mb" => Some(&mut self.game_mb), "free-mb" => Some(&mut self.free_mb),
                    _ => None,
                };
                if let Some(target) = target { *target = value.to_owned(); }
                if matches!(field, "query" | "owner-filter") { self.selected.clear(); self.focus = None; }
            }
            return
        }
        match op {
            "data-check-capacity" => {
                let sample = self.root.as_ref().zip(self.index.as_ref()).and_then(|(root, index)| {
                    let current = current_index(root)?;
                    if current.root != index.root || current.generation != index.generation { return None }
                    let sample = CapacitySample { at: now(), managed: managed_bytes(root)?,
                        logical: current.items.iter().map(|i| i.size).sum(),
                        free: remaining_bytes(root)?, count: current.items.len() };
                    let after = current_index(root)?;
                    (after.root == current.root && after.generation == current.generation).then_some(sample)
                });
                if let Some(sample) = sample {
                    self.record_capacity(sample);
                    self.status = "capacity-checked";
                } else { self.status = "capacity-failed"; }
            }
            "data-clear-history" => {
                self.capacity_history.clear();
                self.status = "history-cleared";
            }
            "data-area" => {
                if let Ok(n) = value.parse::<usize>() {
                    if n < 9 { self.area = n; self.state_filter = 0; self.selected.clear(); self.focus = None; }
                }
            }
            "data-sort" => { if let Ok(n) = value.parse::<usize>() { if n < 3 { self.sort = n; } } }
            "data-state-filter" => {
                if let Ok(n) = value.parse::<usize>() {
                    if n < 4 { self.state_filter = n; self.selected.clear(); self.focus = None; }
                }
            }
            "data-duplicates" => { self.duplicates = !self.duplicates; self.selected.clear(); self.focus = None; }
            "data-package-kind" => { if let Ok(n) = value.parse::<usize>() { if n < 5 { self.package_kind = n; } } }
            "data-focus" | "data-toggle" => {
                if let Ok(n) = value.parse::<usize>() {
                    if let Some(id) = self.visible.get(n).cloned() {
                        self.focus = Some(id.clone());
                        if op == "data-toggle" && !self.selected.remove(&id) { self.selected.insert(id); }
                    }
                }
            }
            "data-all" => {
                if self.visible.iter().all(|id| self.selected.contains(id)) {
                    for id in &self.visible { self.selected.remove(id); }
                } else { self.selected.extend(self.visible.iter().cloned()); }
            }
            "data-use-game" => {
                let game = value.to_owned();
                if let Some(owner) = source_key(&game) {
                    self.owner = owner.to_owned(); self.source = game;
                } else { self.status = "invalid"; }
            }
            "data-recover" => {
                if let Some(path) = local_file(&self.root_path) {
                    if let Some((checkpoint, latest)) = recover_index_with_gate(&path, &self.gate) {
                        let detail = format!("{}\n{} → {} · {} B", path.to_string_lossy(),
                            latest, checkpoint.generation, checkpoint.items.iter().map(|i| i.size).sum::<u64>());
                        let generation = checkpoint.generation;
                        self.set_pending(Plan::Recover(path, latest, generation), detail);
                    } else { self.status = "no-checkpoint"; }
                } else { self.status = "path"; }
            }
            "data-create" | "data-open" | "data-peer" | "data-copy-store" => {
                let text = if op == "data-peer" || op == "data-copy-store" { &self.peer_path } else { &self.root_path };
                if let Some(path) = local_file(text) {
                    let plan = match op {
                        "data-create" => Plan::Create(path.clone()), "data-open" => Plan::Open(path.clone()),
                        "data-peer" => Plan::Peer(path.clone()), _ => Plan::CopyStore(path.clone()),
                    };
                    if op == "data-copy-store" && self.index.is_none() { self.status = "invalid"; }
                    else if op == "data-copy-store" && !self.root.as_ref().is_some_and(|root| outside_store(root, &path)) {
                        self.status = "path";
                    } else { self.set_pending(plan, path.to_string_lossy().into_owned()); }
                } else { self.status = "path"; }
            }
            "data-import" => {
                if let Some((path, item)) = self.import_draft() {
                    let duplicate = self.index.as_ref().is_some_and(|i| i.items.iter().any(|x| x.digest == item.digest));
                    let detail = format!("{}\nSHA-256 {}\n{}\n{}", item_label(&item), item.digest,
                        path.to_string_lossy(), if duplicate { "SHA-256: = existing copy" } else { "SHA-256: new" });
                    self.set_pending(Plan::Import(path, item), detail);
                } else { self.status = "invalid"; }
            }
            "data-verify" => {
                let Some(root) = self.root.as_ref() else { self.status = "invalid"; return };
                let Some(index) = self.index.as_ref() else { self.status = "invalid"; return };
                let targets: Vec<_> = index.items.iter().filter(|i| if self.selected.is_empty() {
                    self.visible.contains(&i.id)
                } else { self.selected.contains(&i.id) }).collect();
                if targets.is_empty() { self.status = "invalid"; }
                else {
                    let mut ok = true;
                    for item in targets {
                        if self.gate.cancelled() { return }
                        let valid = item_bytes(root, item).is_some();
                        self.health.insert(item.id.clone(), if valid { "verified" } else { "corrupt" }.into());
                        ok &= valid;
                    }
                    self.status = if ok { "verified" } else { "corrupt" };
                }
            }
            "data-archive" | "data-trash" | "data-restore" | "data-remove" => {
                let items = self.selected_items();
                let state = match op { "data-archive" => "archive", "data-trash" => "trash",
                    "data-remove" => "removed", _ => "active" };
                if items.is_empty() || (op == "data-remove" && items.iter().any(|i| i.state != "trash")) {
                    self.status = "invalid";
                } else {
                    let detail = items.iter().map(item_label).collect::<Vec<_>>().join("\n");
                    let changes = items.into_iter().map(|i| (i.id, state.to_owned())).collect();
                    self.set_pending(Plan::States(changes), format!("{state}\n{detail}"));
                }
            }
            "data-rename" | "data-retention" => {
                let item = self.index.as_ref().and_then(|i| i.items.iter().find(|x| Some(&x.id) == self.focus.as_ref())).cloned();
                if let Some(mut item) = item {
                    let valid = if op == "data-rename" {
                        if text_valid(&self.name, 160) { item.name = self.name.clone(); true } else { false }
                    } else if self.days.trim().is_empty() { item.retention_days = None; true }
                    else if let Ok(d) = self.days.trim().parse::<u32>() {
                        if d > 0 && d <= 36500 { item.retention_days = Some(d); true } else { false }
                    } else { false };
                    if valid {
                        item.modified = now();
                        let detail = format!("{}\n{} · {:?}", item_label(&item), item.name, item.retention_days);
                        self.set_pending(Plan::Edit(item), detail);
                    } else { self.status = "invalid"; }
                } else { self.status = "invalid"; }
            }
            "data-limits" => {
                if let (Some(g), Some(p), Some(f)) = (parse_limit(&self.global_mb), parse_limit(&self.game_mb), parse_limit(&self.free_mb)) {
                    if self.index.is_some() {
                        self.set_pending(Plan::Limits(g, p, f), format!("MiB · {} / {} / {}",
                            self.global_mb, self.game_mb, self.free_mb));
                    } else { self.status = "invalid"; }
                } else { self.status = "invalid"; }
            }
            "data-backup" | "data-restore-backup" => {
                let items = if op == "data-backup" {
                    self.selected_items().into_iter().filter(|i| i.zone != 5 && i.state == "active").collect::<Vec<_>>()
                } else {
                    self.index.as_ref().and_then(|i| i.items.iter().find(|x|
                        Some(&x.id) == self.focus.as_ref() && x.zone == 5 && x.backup_of.is_some())).cloned().into_iter().collect()
                };
                if items.is_empty() { self.status = "invalid"; }
                else {
                    let detail = items.iter().map(item_label).collect::<Vec<_>>().join("\n");
                    let plan = if op == "data-backup" { Plan::Backup(items) } else { Plan::Restore(items) };
                    self.set_pending(plan, detail);
                }
            }
            "data-context" => {
                let parsed = value.split_once('|').and_then(|(row, op)| Some((row.parse::<usize>().ok()?, op)));
                if let Some((row, op)) = parsed {
                    let item = self.visible.get(row).and_then(|id| self.index.as_ref()?.items.iter().find(|i| &i.id == id)).cloned();
                    if let Some(item) = item {
                        self.focus = Some(item.id.clone());
                        match op {
                            "details" => {},
                            "archive" | "trash" | "restore" => {
                                let state = match op { "archive" => "archive", "trash" => "trash", _ => "active" };
                                let detail = format!("{state}
{}", item_label(&item));
                                self.set_pending(Plan::States(vec![(item.id, state.into())]), detail);
                            }
                            "verify" => {
                                let valid = self.root.as_ref().and_then(|root| item_bytes(root, &item)).is_some();
                                self.health.insert(item.id, if valid { "verified" } else { "corrupt" }.into());
                                self.status = if valid { "verified" } else { "corrupt" };
                            }
                            _ => { self.status = "invalid"; }
                        }
                    } else { self.status = "invalid"; }
                } else { self.status = "invalid"; }
            }
            "data-move" => {
                let parsed = value.parse::<usize>().ok().zip(self.index.as_ref());
                if let Some((zone, index)) = parsed {
                    let ids: Vec<String> = if self.focus.as_ref().is_some_and(|id| self.selected.contains(id)) {
                        self.selected.iter().cloned().collect()
                    } else { self.focus.iter().cloned().collect() };
                    let payload = format!("{zone}|{}|{}|{}", index.root, index.generation, ids.join(","));
                    self.prepare("data-drop", &payload);
                    return
                } else { self.status = "invalid"; }
            }
            "data-drag-ended" => { self.status = "drag-ended"; }
            "data-drop" => {
                let parsed = value.splitn(4, '|').collect::<Vec<_>>();
                let parsed = if parsed.len() == 4 {
                    self.index.as_ref().and_then(|index| {
                        let zone = parsed[0].parse::<usize>().ok()?;
                        let generation = parsed[2].parse::<u32>().ok()?;
                        (parsed[1] == index.root && generation == index.generation)
                            .then(|| drag_ids(parsed[3]).map(|ids| (zone, ids))).flatten()
                    })
                } else { None };
                if let Some((zone, ids)) = parsed {
                    let mut moved = Vec::new();
                    if let Some(index) = self.index.as_ref() {
                        for id in &ids {
                            let Some(item) = index.items.iter().find(|i| &i.id == id) else { moved.clear(); break };
                            if !matches!(zone, 1..=4 | 7) || item.state != "active" || item.zone == 5 {
                                moved.clear(); break
                            }
                            let mut copy = item.clone();
                            copy.zone = zone; copy.modified = now(); moved.push(copy);
                        }
                    }
                    if moved.len() == ids.len() && moved.iter().any(|i|
                        self.index.as_ref().is_some_and(|index| index.items.iter().any(|old| old.id == i.id && old.zone != zone))) {
                        let detail = moved.iter().map(item_label).collect::<Vec<_>>().join("\n");
                        self.set_pending(Plan::Move(moved), detail);
                    } else { self.status = "invalid"; }
                } else { self.status = "invalid"; }
            }
            "data-export" => {
                let items = self.selected_items();
                let path = local_file(&self.package_path).filter(|p| !sensitive_path(p));
                let kind = PACKAGE_KINDS.get(self.package_kind).copied();
                let ok = path.as_ref().and_then(|p| p.extension()).and_then(|e| e.to_str())
                    .zip(kind).is_some_and(|(ext, kind)| ext.eq_ignore_ascii_case(kind));
                let package = Package { version: VERSION, min_reader: VERSION,
                    app_version: env!("CARGO_PKG_VERSION").into(), kind: kind.unwrap_or("").into(),
                    created: now(), encrypted: false, items: items.clone() };
                if self.index.is_none() || !ok { self.status = "invalid"; }
                else if !package_valid(&package) { self.status = "dependency"; }
                else {
                    let path = path.unwrap();
                    let detail = items.iter().map(item_label).collect::<Vec<_>>().join("\n");
                    let description = format!("{}\n{} · unencrypted\n{detail}", path.to_string_lossy(), package.kind);
                    self.set_pending(Plan::Export(path, items, self.package_kind), description);
                }
            }
            "data-recover-import" => {
                let candidate = self.root.as_ref().zip(self.index.as_ref()).ok_or("invalid").and_then(|(root, index)| {
                    let path = local_file(&self.input_path).ok_or("path")?;
                    let (next, digest, _guard) = interrupted_with_gate(root, index, &path, &self.gate)?;
                    let detail = next.items[index.items.len()..].iter().map(item_label).collect::<Vec<_>>().join("\n");
                    Ok((path, digest, detail))
                });
                match candidate {
                    Ok((path, digest, detail)) => {
                        let description = format!("{}\n{detail}", path.to_string_lossy());
                        self.set_pending(Plan::RecoverImport(path, digest), description);
                    }
                    Err(error) => self.status = error,
                }
            }
            "data-import-package" => {
                let path = local_file(&self.package_path).filter(|p| !sensitive_path(p));
                if self.index.is_none() { self.status = "invalid"; }
                else if let Some(path) = path {
                    if let Some((package, _, digest)) = read_package(&path, &self.gate) {
                        let detail = package.items.iter().map(item_label).collect::<Vec<_>>().join("\n");
                        let description = format!("{}\n{} · SHA-256 {digest}\n{detail}", path.to_string_lossy(), package.kind);
                        self.set_pending(Plan::ImportPackage(path, digest), description);
                    } else { self.status = "corrupt"; }
                } else { self.status = "path"; }
            }
            "data-sync-start" => {
                self.resolved.clear();
                self.prepare("data-sync-next", "");
                return
            }
            "data-sync-next" => {
                let peer = self.peer.clone();
                let local = self.index.as_ref();
                if let (Some(peer), Some(local)) = (peer, local) {
                    if let Some(remote_index) = current_index(&peer) {
                        if self.peer_generation != Some(remote_index.generation) {
                            self.resolved.clear(); self.peer_generation = Some(remote_index.generation);
                        }
                        let mut remote_items = remote_index.items.clone();
                        remote_items.sort_by(|a,b| a.id.cmp(&b.id));
                        let next = remote_items.into_iter().find(|r| !self.resolved.contains(&r.id)
                            && !local.items.iter().any(|l| l.id == r.id && equivalent(l, r)));
                        if let Some(remote) = next {
                            let existing = local.items.iter().find(|l| l.id == remote.id).cloned();
                            let detail = format!("{}\nSHA-256 {}\n{}\n{}",
                                item_label(&remote), remote.digest, peer.to_string_lossy(),
                                existing.as_ref().map_or_else(|| "—".into(), |i| format!("{} · {}", item_label(i), i.digest)));
                            self.set_pending(Plan::Sync { peer, generation: remote_index.generation, remote, local: existing }, detail);
                        } else { self.status = "equal"; }
                    } else { self.status = "corrupt"; }
                } else { self.status = "invalid"; }
            }
            _ => {}
        }
    }
}

impl DataController {
    fn bind_scope(&mut self, ui: &DeskWindow) {
        let desk = ui.global::<Desk>();
        if !desk.get_consented() {
            self.withdraw();
            self.drag_context.borrow_mut().token = Rc::new(());
            return
        }
        let key = desk.get_game_key().to_string();
        if key != self.game {
            self.retire(true);
            self.session = Snapshot::default();
            self.game = key;
            self.drag_context.borrow_mut().token = Rc::new(());
        }
    }

    pub(crate) fn stop(&mut self, ui: &DeskWindow) {
        self.drag_context.borrow_mut().token = Rc::new(());
        self.retire(true);
        if !self.busy() { self.session.status = "stopped"; }
        self.sync(ui);
    }

    pub(crate) fn page_changed(&mut self, ui: &DeskWindow) {
        self.drag_context.borrow_mut().token = Rc::new(());
        if self.busy() || self.session.pending.is_some() {
            self.retire(true);
            if !self.busy() { self.session.status = "cancelled"; }
            self.sync(ui);
        }
    }

    pub(crate) fn tick(&mut self, ui: &DeskWindow) {
        if !self.busy() { return }
        let desk = ui.global::<Desk>();
        let current = desk.get_consented() && !desk.get_emergency() && desk.get_page() == 10
            && desk.get_game_key().as_str() == self.game;
        if self.poll(current) { self.sync(ui); }
    }

    pub(crate) fn handle(&mut self, ui: &DeskWindow, op: &str, value: &str) {
        let desk = ui.global::<Desk>();
        if !desk.get_consented() || desk.get_emergency() || desk.get_page() != 10 { return }
        self.bind_scope(ui);
        if op == "data-cancel" && value.is_empty() {
            if !self.busy() && self.session.pending.is_none() { return }
            self.retire(false);
            if !self.busy() { self.session.status = "cancelled"; }
        } else if self.busy() {
            return
        } else if self.session.pending.is_some() {
            if !self.answer_review(op, value) { return }
        } else if matches!(op, "data-confirm" | "data-resolve" | "data-cancel") {
            return
        } else if op == "data-folder" {
            // Keep the existing native folder action on its original OS thread.
            self.session.result_path.clear();
            if let Some(root) = self.session.root.as_ref().filter(|r|
                root_id(r).is_some() && local_file(&r.to_string_lossy()).is_some()) {
                self.session.result_path = root.to_string_lossy().into_owned();
                self.session.status = if open_folder(root) { "folder" } else { "folder-unavailable" };
            } else { self.session.status = "path"; }
        } else if let Some(request) = Request::preview(op, value) {
            self.submit(request);
        } else {
            let value = if op == "data-use-game" { self.game.as_str() } else { value };
            self.session.prepare(op, value);
        }
        self.sync(ui);
    }

    pub(crate) fn sync(&mut self, ui: &DeskWindow) {
        self.bind_scope(ui);
        let s = ui.global::<DataState>();
        {
            let mut context = self.drag_context.borrow_mut();
            let index = self.session.index.as_ref().filter(|_| !self.busy() && self.session.pending.is_none());
            let root = index.map_or("", |i| i.root.as_str());
            let generation = index.map_or(0, |i| i.generation);
            if context.root != root || context.generation != generation {
                context.root = root.to_owned();
                context.generation = generation;
                context.token = Rc::new(());
            }
        }
        if !self.drag_initialized {
            let context = self.drag_context.clone();
            s.on_id_transfer(move |payload| {
                let mut data = slint::DataTransfer::default();
                let context = context.borrow();
                if !context.root.is_empty() {
                    if let Some(ids) = drag_ids(&payload) {
                        data.set_user_data(Rc::new(DragBinding { root: context.root.clone(),
                            generation: context.generation, token: context.token.clone(), ids }));
                    }
                }
                data
            });
            let context = self.drag_context.clone();
            s.on_read_transfer(move |data| bound_drag(&data, &context.borrow())
                .map_or_else(Default::default, |binding|
                    format!("{}|{}|{}", binding.root, binding.generation, binding.ids.join(",")).into()));
            let context = self.drag_context.clone();
            s.on_accepts_transfer(move |data| bound_drag(&data, &context.borrow()).is_some());
            self.drag_initialized = true;
        }
        // The page unmounts private content during emergency stop. Keep a matching
        // receipt ready for unlock without restarting any work or reusing consent.
        let receipt = self.visible_receipt().filter(|_| ui.global::<Desk>().get_consented());
        let receipt_text = receipt.map(|r| (r.status, r.path.clone()));
        self.session.render(ui, self.job.as_ref().map(Job::phase), receipt_text);
    }
}

impl Snapshot {
    // Called only by the UI owner. The worker sends data, never Slint values.
    fn render(&mut self, ui: &DeskWindow, phase: Option<&'static str>, receipt: Option<(&'static str, String)>) {
        let lang = ui.global::<Desk>().get_lang();
        let preview = ui.global::<Desk>().get_locale_preview();
        let s = ui.global::<DataState>();
        let query = self.query.to_lowercase();
        let owner = self.owner_filter.to_lowercase();
        let mut items: Vec<Item> = self.index.as_ref().map_or_else(Vec::new, |index| {
            index.items.iter().filter(|i| {
                let zone_ok = self.area == 0 || self.area == 8 || self.area == i.zone;
                let state_ok = if self.area == 8 {
                    match self.state_filter {
                        0 => i.state == "trash", 1 => i.state == "removed",
                        2 => i.state == "trash" || i.state == "removed", _ => i.state != "active",
                    }
                } else {
                    match self.state_filter {
                        0 => i.state == "active", 1 => i.state == "archive",
                        2 => i.state == "trash" || i.state == "removed", _ => true,
                    }
                };
                let query_ok = query.is_empty() || [&i.name, &i.id, &i.owner, &i.source, &i.project, &i.digest]
                    .iter().any(|v| v.to_lowercase().contains(&query));
                let owner_ok = owner.is_empty() || i.owner.to_lowercase().contains(&owner);
                let duplicate = !self.duplicates || index.items.iter().any(|other| other.id != i.id && other.digest == i.digest);
                zone_ok && state_ok && query_ok && owner_ok && duplicate
            }).cloned().collect()
        });
        items.sort_by(|a, b| {
            let order = match self.sort {
                1 => b.size.cmp(&a.size), 2 => b.modified.cmp(&a.modified),
                _ => a.name.to_lowercase().cmp(&b.name.to_lowercase()),
            };
            order.then_with(|| a.id.cmp(&b.id))
        });
        self.visible = items.iter().map(|i| i.id.clone()).collect();
        let focus_row = self.focus.as_ref().and_then(|id| self.visible.iter().position(|x| x == id));
        if focus_row.is_none() { self.focus = None; }
        let rows: Vec<slint::SharedString> = items.iter().map(|i| {
            let state = state_caption(&i.state, lang, preview);
            format!("{} · {} B · {} · {}", i.name, i.size, state, i.owner).into()
        }).collect();
        let checked: Vec<bool> = items.iter().map(|i| self.selected.contains(&i.id)).collect();
        let detail = focus_row.and_then(|n| items.get(n)).map_or_else(String::new, |i| {
            let health = match self.health.get(&i.id).map(String::as_str) {
                Some("verified") => tr(lang, preview, "Verified", "已驗證", "已驗證", "已验证"),
                Some("corrupt") => tr(lang, preview, "Failed", "失敗", "失敗", "失败"),
                _ => tr(lang, preview, "Not checked", "未查核", "未查核", "未检查"),
            };
            format!("{}\nID {}\n{} · {}\n{} · {}\n{} B\nSHA-256 {}\n{} / {}\n{}: {}\n{}: {}\n{}: {}",
                i.name, i.id, i.owner, i.source, i.project, state_caption(&i.state, lang, preview), i.size, i.digest,
                i.created, i.modified, tr(lang, preview, "Dependencies", "相依項目", "相依項目", "依赖项"),
                i.dependencies.join(", "), tr(lang, preview, "Backup of", "備份來源", "備份來源", "备份来源"),
                i.backup_of.as_deref().unwrap_or("—"), tr(lang, preview, "Integrity", "完整性", "完整性", "完整性"), health)
        });
        let usage = self.index.as_ref().map_or_else(|| "—".into(), |i| {
            let total: u64 = i.items.iter().map(|x| x.size).sum();
            format!("{}: {} · {}: {} B", tr(lang, preview, "Copies", "副本", "副本", "副本"),
                i.items.len(), tr(lang, preview, "Logical bytes", "邏輯位元組", "邏輯位元組", "逻辑字节"), total)
        });
        let history: Vec<slint::SharedString> = self.capacity_history.iter().map(|s| {
            format!("{} {} · {}: {} B · {}: {} B · {}: {} B · {}: {}",
                tr(lang, preview, "Unix time", "Unix 時間", "Unix 時間", "Unix 时间"), s.at,
                tr(lang, preview, "Managed bytes", "管理位元組", "管理位元組", "管理字节"), s.managed,
                tr(lang, preview, "Logical bytes", "邏輯位元組", "邏輯位元組", "逻辑字节"), s.logical,
                free_label(lang, preview), s.free, tr(lang, preview, "Copies", "副本", "副本", "副本"), s.count).into()
        }).collect();
        let max = self.capacity_history.iter().map(|s| s.managed).max().unwrap_or(0);
        let bars: Vec<i32> = self.capacity_history.iter().map(|s|
            if max == 0 { 0 } else { ((s.managed as u128 * 100) / max as u128) as i32 }).collect();
        s.set_history(ModelRc::new(VecModel::from(history)));
        s.set_history_bars(ModelRc::new(VecModel::from(bars)));
        s.set_has_history(!self.capacity_history.is_empty());
        s.set_scope_path(self.root.as_ref().map_or_else(String::new, |p| p.to_string_lossy().into_owned()).into());
        s.set_area(self.area as i32);
        s.set_sort(self.sort as i32);
        s.set_state_filter(self.state_filter as i32);
        s.set_duplicates(self.duplicates);
        s.set_rows(ModelRc::new(VecModel::from(rows)));
        let selected_payload: slint::SharedString = if self.selected.len() > 32 { "".into() }
            else { self.selected.iter().map(String::as_str).collect::<Vec<_>>().join(",").into() };
        let payloads: Vec<slint::SharedString> = items.iter().map(|i| {
            if self.selected.contains(&i.id) { selected_payload.clone() } else { i.id.clone().into() }
        }).collect();
        s.set_row_payloads(ModelRc::new(VecModel::from(payloads)));
        s.set_checked(ModelRc::new(VecModel::from(checked)));
        s.set_focus_row(focus_row.map_or(-1, |n| n as i32));
        s.set_selected_count(self.selected.len() as i32);
        s.set_detail(detail.into());
        s.set_usage(usage.into());
        s.set_status(status_text(phase.unwrap_or(self.status), lang, preview));
        s.set_pending(self.pending.is_some() || phase.is_some());
        s.set_processing(phase.is_some());
        s.set_cancellable(phase == Some("checking"));
        let result = receipt.as_ref().map_or_else(String::new, |(status, path)| format!("{}\n{}\n{}",
            status_text("receipt", lang, preview), status_text(status, lang, preview), path));
        s.set_receipt(result.into());
        s.set_conflict(matches!(&self.pending, Some(Plan::Sync { local: Some(_), .. })));
        s.set_review_detail(self.review_text.clone().into());
        s.set_ready(self.index.is_some());
        s.set_peer_ready(self.peer.is_some());
        s.set_query(self.query.clone().into());
        s.set_owner_filter(self.owner_filter.clone().into());
        s.set_root_path(self.root_path.clone().into());
        s.set_input_path(self.input_path.clone().into());
        s.set_peer_path(self.peer_path.clone().into());
        s.set_name(self.name.clone().into());
        s.set_owner(self.owner.clone().into());
        s.set_source(self.source.clone().into());
        s.set_project(self.project.clone().into());
        s.set_dependencies(self.dependencies.clone().into());
        s.set_days(self.days.clone().into());
        s.set_global_mb(self.global_mb.clone().into());
        s.set_game_mb(self.game_mb.clone().into());
        s.set_free_mb(self.free_mb.clone().into());
        s.set_result_path(if receipt.is_some_and(|(_, path)| path == self.result_path) {
            slint::SharedString::default()
        } else { self.result_path.clone().into() });
        s.set_package_path(self.package_path.clone().into());
        s.set_package_kind(self.package_kind as i32);
    }
}
fn state_caption(state: &str, lang: i32, preview: i32) -> slint::SharedString {
    match state {
        "active" => tr(lang, preview, "Active", "使用中", "使用中", "使用中"),
        "archive" => tr(lang, preview, "Archived", "已封存", "已封存", "已归档"),
        "trash" => tr(lang, preview, "Recycle bin", "回收站", "回收站", "回收站"),
        _ => tr(lang, preview, "Removed copy", "已移出回收站的副本", "已移出回收站的副本", "已移出回收站的副本"),
    }
}
fn free_label(lang: i32, preview: i32) -> slint::SharedString {
    tr(lang, preview, "Free", "可用", "可用", "可用")
}

fn sensitive_content(bytes: &[u8]) -> bool {
    // Conservatively reject common credential markers. Encoded or unknown secrets cannot be identified reliably.
    let markers: &[&[u8]] = &[b"-----begin private key-----", b"-----begin rsa private key-----",
        b"-----begin openssh private key-----", b"password=", b"api_key=", b"access_token=",
        b"\"password\"", b"\"api_key\"", b"\"access_token\"", b"authorization: bearer "];
    markers.iter().any(|marker| bytes.windows(marker.len()).any(|w| w.eq_ignore_ascii_case(marker)))
}
fn sensitive_path(path: &Path) -> bool {
    // Reject common credential locations and formats. Arbitrary file contents cannot be classified safely.
    let blocked = [".ssh", ".aws", ".azure", ".gnupg", ".env", "credentials", "credentials.json",
        "id_rsa", "id_ed25519", "id_ecdsa", "id_dsa"];
    if path.components().any(|c| {
        let s = c.as_os_str().to_string_lossy().to_ascii_lowercase();
        blocked.iter().any(|b| s == *b || s.starts_with(&format!("{b}.")))
    }) { return true }
    path.extension().and_then(|e| e.to_str()).is_some_and(|e|
        ["key", "pem", "p12", "pfx", "kdbx"].iter().any(|x| e.eq_ignore_ascii_case(x)))
}

#[cfg(test)]
#[path = "v3_data_recovery_tests.rs"]
mod recovery_tests;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn import_reserves_space_for_the_index_before_writing() {
        let root = create_root(&std::env::temp_dir()).expect("isolated root");
        let mut initial = blank(&root).expect("blank");
        initial.global_mb = Some(1);
        let index = save_index(&root, initial).expect("initial");
        let bytes = b"small payload".to_vec();
        let item = Item {
            id: new_id().expect("id"), blob: new_id().expect("blob id"), name: "copy".into(),
            owner: "g1.0123456789abcdef0123456789abcdef".into(), source: String::new(),
            project: String::new(), zone: 2, state: "active".into(), size: bytes.len() as u64,
            digest: sha256(&bytes), created: 0, modified: 0, dependencies: vec![],
            backup_of: None, restore_zone: None, retention_days: None,
        };
        let mut next = index.clone();
        next.items.push(item.clone());
        // The data and transaction fit. The index would exceed the quota by exactly one byte.
        let (_, encoded) = encode_next_index(&root, next.clone()).unwrap();
        let journal = serde_json::to_vec(&(index.generation, [&item])).unwrap();
        let data = (bytes.len() + journal.len()) as u64;
        let used = managed_bytes(&root).unwrap();
        let padding = root.join("test-padding");
        fs::File::create_new(&padding).unwrap()
            .set_len(1024 * 1024 - used - data - encoded.len() as u64 + 1).unwrap();
        assert!(disk_capacity(&root, index.global_mb, None, data));
        let before = managed_bytes(&root).unwrap();
        let mut controller = DataController::default();
        controller.load_root(root.clone(), index);
        assert_eq!(controller.commit_import(next, vec![(item.clone(), BlobSource::Bytes(bytes))]), Err("limit"));
        assert!(!blob_path(&root, &item).exists());
        assert_eq!(managed_bytes(&root), Some(before));
        assert_eq!(latest_generation(&root), Some(1));
        fs::remove_file(padding).expect("remove test padding");
        fs::remove_file(index_path(&root, 1)).expect("remove test index");
        fs::remove_dir(root).expect("remove test root");
    }

    #[test]
    fn rollback_never_removes_a_referenced_blob() {
        let root = create_root(&std::env::temp_dir()).expect("isolated root");
        let mut index = save_index(&root, blank(&root).expect("blank")).expect("initial");
        let blob = add_blob(&root, b"copy").expect("test blob");
        let item = Item {
            id: new_id().expect("id"), blob, name: "copy".into(),
            owner: "g1.0123456789abcdef0123456789abcdef".into(), source: String::new(),
            project: String::new(), zone: 2, state: "active".into(), size: 4,
            digest: sha256(b"copy"), created: 0, modified: 0, dependencies: vec![],
            backup_of: None, restore_zone: None, retention_days: None,
        };
        index.items.push(item.clone());
        save_index(&root, index).expect("referenced index");
        assert!(!remove_unreferenced_staged(&root, &[item.clone()]));
        assert_eq!(item_bytes(&root, &item).as_deref(), Some(b"copy".as_slice()));
        fs::remove_file(blob_path(&root, &item)).expect("remove test blob");
        for generation in 1..=2 { fs::remove_file(index_path(&root, generation)).expect("remove test index"); }
        fs::remove_dir(root).expect("remove test root");
    }

    #[test]
    fn copy_destination_cannot_be_inside_the_store() {
        let root = create_root(&std::env::temp_dir()).expect("isolated root");
        let child = root.join("child");
        fs::create_dir(&child).expect("isolated child");
        assert!(!outside_store(&root, &root));
        assert!(!outside_store(&root, &child));
        assert!(outside_store(&root, root.parent().expect("parent")));
        fs::remove_dir(child).expect("remove test child");
        fs::remove_dir(root).expect("remove test root");
    }

    #[test]
    fn recovery_uses_complete_checkpoint_when_latest_blob_is_missing() {
        let root = create_root(&std::env::temp_dir()).expect("isolated root");
        let initial = save_index(&root, blank(&root).expect("blank")).expect("initial");
        let mut next = initial.clone();
        next.items.push(Item {
            id: new_id().expect("id"), blob: new_id().expect("missing blob id"),
            name: "copy".into(), owner: "g1.0123456789abcdef0123456789abcdef".into(),
            source: String::new(), project: String::new(), zone: 2, state: "active".into(),
            size: 0, digest: sha256(b""), created: 0, modified: 0, dependencies: vec![],
            backup_of: None, restore_zone: None, retention_days: None,
        });
        save_index(&root, next).expect("index with missing blob");
        let (checkpoint, latest) = recover_index(&root).expect("complete checkpoint");
        assert_eq!(checkpoint.generation, initial.generation);
        assert_eq!(latest, 2);
        for generation in 1..=2 { fs::remove_file(index_path(&root, generation)).expect("remove test index"); }
        fs::remove_dir(root).expect("remove test root");
    }

    #[test]
    fn concurrent_commits_cannot_skip_a_generation() {
        let root = create_root(&std::env::temp_dir()).expect("create isolated test folder");
        let index = save_index(&root, blank(&root).expect("blank index")).expect("initial index");
        let barrier = std::sync::Barrier::new(2);
        let (a, b) = std::thread::scope(|scope| {
            let a = scope.spawn(|| { barrier.wait(); commit(&root, index.clone(), index.generation) });
            let b = scope.spawn(|| { barrier.wait(); commit(&root, index.clone(), index.generation) });
            (a.join().expect("first writer"), b.join().expect("second writer"))
        });
        let successes = a.is_ok() as usize + b.is_ok() as usize;
        let conflicts = matches!(a, Err("changed")) as usize + matches!(b, Err("changed")) as usize;
        let latest = latest_generation(&root);
        // Remove only the specific files created by this isolated test.
        for generation in 1..=3 { let _ = fs::remove_file(index_path(&root, generation)); }
        let _ = fs::remove_dir(&root);
        assert_eq!(successes, 1);
        assert_eq!(conflicts, 1);
        assert_eq!(latest, Some(2));
    }

    #[test]
    fn drag_data_is_private_and_expires_on_source_change() {
        let token = Rc::new(());
        let mut context = DragContext { root: "root".into(), generation: 1, token: token.clone() };
        let mut data = slint::DataTransfer::default();
        assert!(bound_drag(&data, &context).is_none());
        data.set_user_data(Rc::new(DragBinding { root: "root".into(), generation: 1,
            token, ids: vec!["11111111111111111111111111111111".into()] }));
        assert!(bound_drag(&data, &context).is_some());
        context.token = Rc::new(());
        assert!(bound_drag(&data, &context).is_none());
    }

    #[test]
    fn capacity_history_is_bounded_and_can_be_cleared() {
        let mut controller = DataController::default();
        for at in 0..10 {
            controller.record_capacity(CapacitySample { at, managed: at, logical: at, free: 0, count: 0 });
        }
        assert_eq!(controller.capacity_history.len(), 8);
        assert_eq!(controller.capacity_history.front().unwrap().at, 2);
        controller.capacity_history.clear();
        assert!(controller.capacity_history.is_empty());
    }

    #[test]
    fn sha256_standard_vectors() {
        // Published SHA-256 test vectors, including a multi-block input.
        assert_eq!(sha256(b""), "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855");
        assert_eq!(sha256(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
        assert_eq!(sha256(&vec![b'a'; 1_000_000]),
            "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0");
    }

    #[test]
    fn ownership_and_limits_are_strict() {
        let game = "g1.0123456789abcdef0123456789abcdef";
        assert_eq!(game_key(game), Some(game));
        assert_eq!(source_key(&format!("{game}.s1")), Some(game));
        assert!(source_key(&format!("{game}.s01")).is_none());
        assert!(source_key(&format!("{game}.s0")).is_none());
        assert!(source_key(&format!("{game}.s4294967296")).is_none());
        assert_eq!(parse_limit(""), Some(None));
        assert_eq!(parse_limit("1024"), Some(Some(1024)));
        assert!(parse_limit("0").is_none());
        assert!(parse_limit("1048577").is_none());
    }

    #[test]
    fn dependency_ids_and_owner_must_match() {
        let root = "11111111111111111111111111111111";
        let mut a = Item {
            id: "22222222222222222222222222222222".into(),
            blob: "33333333333333333333333333333333".into(),
            name: "copy".into(), owner: "g1.0123456789abcdef0123456789abcdef".into(),
            source: String::new(), project: String::new(), zone: 2, state: "active".into(),
            size: 0, digest: sha256(b""), created: 0, modified: 0, dependencies: vec![],
            backup_of: None, restore_zone: None, retention_days: None,
        };
        let mut b = a.clone();
        b.id = "44444444444444444444444444444444".into();
        b.blob = "55555555555555555555555555555555".into();
        b.dependencies.push(a.id.clone());
        let mut index = Index { version: VERSION, root: root.into(), generation: 1,
            items: vec![a.clone(), b.clone()], global_mb: None, game_mb: None, free_mb: None };
        assert!(valid_index(&index, root));
        a.dependencies.push(b.id.clone());
        index.items[0] = a;
        assert!(!valid_index(&index, root));
        index.items[0].dependencies.clear();
        index.items[1].owner = "g1.abcdef0123456789abcdef0123456789".into();
        assert!(!valid_index(&index, root));
    }
}

const PACKAGE_MAGIC: &[u8; 8] = b"SPDATA01";
const PACKAGE_KINDS: [&str; 5] = ["spdata", "spmodel", "spconfig", "spbackup", "spproject"];
const PACKAGE_ROOT: &str = "00000000000000000000000000000000";

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Package {
    version: u32,
    min_reader: u32,
    app_version: String,
    kind: String,
    created: u64,
    encrypted: bool,
    items: Vec<Item>,
}

fn package_valid(package: &Package) -> bool {
    let index = Index { version: VERSION, root: PACKAGE_ROOT.into(), generation: 1,
        items: package.items.clone(), global_mb: None, game_mb: None, free_mb: None };
    package.version == VERSION && package.min_reader == VERSION && !package.encrypted
        && text_valid(&package.app_version, 64) && PACKAGE_KINDS.contains(&package.kind.as_str())
        && !package.items.is_empty() && valid_index(&index, PACKAGE_ROOT)
        && package.items.iter().try_fold(0u64, |n, i| n.checked_add(i.size)).is_some_and(|n| n <= MAX_ITEM)
}

fn read_package(path: &Path, gate: &Gate) -> Option<(Package, Vec<Vec<u8>>, String)> {
    let bytes = read_bounded(path, MAX_ITEM + MAX_INDEX + 76)?;
    if bytes.len() < 76 || &bytes[..8] != PACKAGE_MAGIC { return None }
    let length = u32::from_le_bytes(bytes[8..12].try_into().ok()?) as usize;
    if length as u64 > MAX_INDEX || length > bytes.len() - 76 { return None }
    let header = &bytes[76..76 + length];
    if sha256(header).as_bytes() != &bytes[12..76] { return None }
    let package: Package = serde_json::from_slice(header).ok()?;
    if !package_valid(&package) || path.extension()?.to_str()?.to_ascii_lowercase() != package.kind { return None }
    let mut pos = 76 + length;
    let mut contents = Vec::new();
    for item in &package.items {
        if gate.cancelled() { return None }
        let end = pos.checked_add(usize::try_from(item.size).ok()?)?;
        let content = bytes.get(pos..end)?;
        if sha256(content) != item.digest || sensitive_content(content) { return None }
        contents.push(content.to_vec());
        pos = end;
    }
    if pos != bytes.len() { return None }
    Some((package, contents, sha256(&bytes)))
}

fn export_package(root: &Path, path: &Path, items: &[Item], kind: usize, gate: &Gate) -> Result<(), &'static str> {
    let kind = *PACKAGE_KINDS.get(kind).ok_or("invalid")?;
    if path.extension().and_then(|e| e.to_str()).map(|e| e.to_ascii_lowercase()).as_deref() != Some(kind) {
        return Err("invalid")
    }
    let package = Package { version: VERSION, min_reader: VERSION, app_version: env!("CARGO_PKG_VERSION").into(),
        kind: kind.into(), created: now(), encrypted: false, items: items.to_vec() };
    if !package_valid(&package) { return Err("dependency") }
    let header = serde_json::to_vec(&package).map_err(|_| "invalid")?;
    if header.len() as u64 > MAX_INDEX { return Err("limit") }
    let mut bytes = Vec::new();
    bytes.extend_from_slice(PACKAGE_MAGIC);
    bytes.extend_from_slice(&(header.len() as u32).to_le_bytes());
    bytes.extend_from_slice(sha256(&header).as_bytes());
    bytes.extend_from_slice(&header);
    for item in items {
        if gate.cancelled() { return Err("cancelled") }
        let content = item_bytes(root, item).ok_or("corrupt")?;
        if sensitive_content(&content) { return Err("invalid") }
        bytes.extend_from_slice(&content);
    }
    gate.begin(path)?;
    write_new(path, &bytes)
}

// Use the same handle for locking and reading. Windows excludes other handles
// from the locked region, even when they belong to this process.
fn locked_transaction(root: &Path, path: &Path) -> Result<(fs::File, Vec<u8>), &'static str> {
    let parent = fs::canonicalize(path.parent().ok_or("path")?).map_err(|_| "path")?;
    if parent != fs::canonicalize(root).map_err(|_| "path")? { return Err("path") }
    let id = path.file_name().and_then(|n| n.to_str())
        .and_then(|s| s.strip_prefix("transaction-")).and_then(|s| s.strip_suffix(".json")).ok_or("path")?;
    if !valid_id(id) { return Err("path") }
    let file = open_regular(path).ok_or("path")?;
    file.try_lock().map_err(|_| "changed")?;
    let bytes = read_handle(&file, MAX_INDEX).ok_or("corrupt")?;
    Ok((file, bytes))
}

// Hold this guard until publication, and reacquire it after every review.
#[cfg(test)]
fn read_interrupted_import(root: &Path, index: &Index, path: &Path) -> Result<(Index, String, fs::File), &'static str> {
    interrupted_with_gate(root, index, path, &Gate::new(false))
}
fn interrupted_with_gate(root: &Path, index: &Index, path: &Path, gate: &Gate) -> Result<(Index, String, fs::File), &'static str> {
    let (guard, bytes) = locked_transaction(root, path)?;
    let next = interrupted_index(root, index, &bytes, gate).ok_or("corrupt")?;
    Ok((next, sha256(&bytes), guard))
}

fn interrupted_index(root: &Path, index: &Index, bytes: &[u8], gate: &Gate) -> Option<Index> {
    let (generation, items): (u32, Vec<Item>) = serde_json::from_slice(bytes).ok()?;
    if generation > index.generation || items.is_empty() || index.items.len().checked_add(items.len())? > MAX_ITEMS {
        return None
    }
    let mut next = index.clone();
    for item in items {
        if next.items.iter().any(|i| i.id == item.id || i.blob == item.blob) { return None }
        next.items.push(item);
    }
    if !valid_index(&next, &next.root) { return None }
    if next.game_mb.is_some_and(|mb| next.items.iter().any(|item|
        next.items.iter().filter(|i| i.owner == item.owner).map(|i| i.size).sum::<u64>() > mb * 1024 * 1024)) {
        return None
    }
    for item in &next.items[index.items.len()..] {
        if gate.cancelled() { return None }
        let content = item_bytes(root, item)?;
        if sensitive_content(&content) { return None }
    }
    Some(next)
}

fn import_package(root: &Path, index: &Index, path: &Path, digest: &str, gate: &Gate) -> Result<(Index, Vec<(Item, BlobSource)>), &'static str> {
    let (package, contents, actual) = read_package(path, gate).ok_or("corrupt")?;
    if actual != digest { return Err("changed") }
    if index.items.len() + package.items.len() > MAX_ITEMS { return Err("limit") }
    let total: u64 = package.items.iter().map(|i| i.size).sum();
    if !disk_capacity(root, index.global_mb, index.free_mb, total) { return Err("limit") }
    let mut ids = HashMap::new();
    for item in &package.items { ids.insert(item.id.clone(), new_id().ok_or("random")?); }
    let mut next = index.clone();
    let mut writes = Vec::new();
    for (item, bytes) in package.items.into_iter().zip(contents) {
        if gate.cancelled() { return Err("cancelled") }
        if !capacity(&next, root, &item.owner, item.size) { return Err("limit") }
        let mut copy = item.clone();
        copy.id = ids.get(&item.id).ok_or("invalid")?.clone();
        copy.blob = new_id().ok_or("random")?;
        copy.dependencies = item.dependencies.iter().map(|id| ids.get(id).cloned())
            .collect::<Option<Vec<_>>>().ok_or("dependency")?;
        copy.backup_of = match item.backup_of.as_ref() {
            Some(id) => Some(ids.get(id).ok_or("dependency")?.clone()), None => None,
        };
        writes.push((copy.clone(), BlobSource::Bytes(bytes)));
        next.items.push(copy);
    }
    if !valid_index(&next, &next.root) { return Err("invalid") }
    if current_index(root).map(|i| i.generation) != Some(index.generation) { return Err("changed") }
    Ok((next, writes))
}

fn open_folder(path: &Path) -> bool {
    if local_file(&path.to_string_lossy()).is_none() || root_id(path).is_none() || !path.is_dir() { return false }
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::ffi::OsStrExt;
        #[link(name = "shell32")]
        extern "system" {
            fn ShellExecuteW(hwnd: *mut std::ffi::c_void, operation: *const u16,
                file: *const u16, parameters: *const u16, directory: *const u16, show: i32) -> isize;
        }
        let verb: Vec<u16> = "open".encode_utf16().chain(Some(0)).collect();
        let path: Vec<u16> = path.as_os_str().encode_wide().chain(Some(0)).collect();
        // Only the validated managed directory is passed to the OS.
        unsafe { ShellExecuteW(std::ptr::null_mut(), verb.as_ptr(), path.as_ptr(),
            std::ptr::null(), std::ptr::null(), 1) > 32 }
    }
    #[cfg(not(target_os = "windows"))]
    { false }
}
