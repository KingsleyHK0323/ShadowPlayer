//! Local, same-user stop notifications and exclusive input ownership.
//! OpenAI-Codex_SourceCode01
//! OpenAI-Codex_main_rules
//!
//! A notification only revokes work. It never grants control or unlocks a peer.
//! All failures must be treated as a refusal to acquire or continue input.

use std::fs::{self, File, OpenOptions, TryLockError};
use std::io::{Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::Arc;

const RECORD: &[u8; 8] = b"SPSTOP01";
const MAX_RECORDS: u64 = 1_048_576;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum RuntimeError {
    Unavailable,
    Busy,
    InvalidState,
}

// A separate, persistent store for explicit guide preferences. The platform
// helpers restrict this to one fixed file in a private local directory.
pub(crate) fn guidance_file(create: bool) -> Result<Option<File>, RuntimeError> {
    let Some(dir) = platform::guidance_directory(create)? else { return Ok(None) };
    let path = dir.join("guidance-records");
    match fs::symlink_metadata(&path) {
        Ok(_) => (),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound && !create => return Ok(None),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => (),
        Err(_) => return Err(RuntimeError::Unavailable),
    }
    platform::open_file(&dir, "guidance-records").map(Some)
}

#[derive(Clone)]
pub(crate) struct RuntimeBus {
    directory: PathBuf,
    signal: Arc<File>,
}

#[derive(Clone)]
pub(crate) struct InputLease {
    _lock: Arc<File>,
    directory: PathBuf,
    generation: u64,
}

fn record_count(bytes: &[u8]) -> Result<u64, RuntimeError> {
    if bytes.len() % RECORD.len() != 0
        || bytes.len() as u64 / RECORD.len() as u64 > MAX_RECORDS
        || !bytes.chunks_exact(RECORD.len()).all(|chunk| chunk == RECORD)
    {
        return Err(RuntimeError::InvalidState);
    }
    Ok(bytes.len() as u64 / RECORD.len() as u64)
}

fn lock_result(result: Result<(), TryLockError>) -> Result<(), RuntimeError> {
    result.map_err(|error| match error {
        TryLockError::WouldBlock => RuntimeError::Busy,
        TryLockError::Error(_) => RuntimeError::Unavailable,
    })
}

fn exclusive(file: &File) -> Result<(), RuntimeError> {
    lock_result(file.try_lock())
}

fn shared(file: &File) -> Result<(), RuntimeError> {
    lock_result(file.try_lock_shared())
}

impl RuntimeBus {
    pub(crate) fn open() -> Result<Self, RuntimeError> {
        let directory = platform::directory()?;
        let signal = platform::open_file(&directory, "stop-records")?;
        let bus = Self { directory, signal: Arc::new(signal) };
        // Validate the complete history once at binding. Subsequent reads inspect
        // only the length and final record while holding a shared lock.
        let mut file = bus.file("stop-records")?;
        shared(&file)?;
        let length = file.metadata().map_err(|_| RuntimeError::Unavailable)?.len();
        if length > MAX_RECORDS * RECORD.len() as u64 { return Err(RuntimeError::InvalidState); }
        let mut bytes = Vec::with_capacity(length as usize);
        (&mut file).take(length).read_to_end(&mut bytes).map_err(|_| RuntimeError::Unavailable)?;
        if bytes.len() as u64 != length { return Err(RuntimeError::InvalidState); }
        record_count(&bytes)?;
        Ok(bus)
    }

    fn file(&self, name: &str) -> Result<File, RuntimeError> {
        let file = platform::open_file(&self.directory, name)?;
        if name == "stop-records" && !platform::same_file(&self.signal, &file) {
            return Err(RuntimeError::InvalidState);
        }
        Ok(file)
    }

    fn read_generation(file: &mut File) -> Result<u64, RuntimeError> {
        let length = file.metadata().map_err(|_| RuntimeError::Unavailable)?.len();
        if length > MAX_RECORDS * RECORD.len() as u64 || length % RECORD.len() as u64 != 0 {
            return Err(RuntimeError::InvalidState);
        }
        if length == 0 { return Ok(0); }
        file.seek(SeekFrom::Start(length - RECORD.len() as u64)).map_err(|_| RuntimeError::Unavailable)?;
        let mut record = [0u8; 8];
        file.read_exact(&mut record).map_err(|_| RuntimeError::Unavailable)?;
        if &record != RECORD { return Err(RuntimeError::InvalidState); }
        Ok(length / RECORD.len() as u64)
    }

    pub(crate) fn generation(&self) -> Result<u64, RuntimeError> {
        let mut file = self.file("stop-records")?;
        shared(&file)?;
        Self::read_generation(&mut file)
    }

    pub(crate) fn request_stop(&self) -> Result<u64, RuntimeError> {
        let mut file = self.file("stop-records")?;
        // Retry scheduling belongs to the caller. Never sleep on the UI thread.
        exclusive(&file)?;
        let generation = Self::read_generation(&mut file)?;
        if generation >= MAX_RECORDS { return Err(RuntimeError::InvalidState); }
        // An interrupted append leaves an invalid record and blocks input.
        file.seek(SeekFrom::Start(generation * RECORD.len() as u64))
            .map_err(|_| RuntimeError::Unavailable)?;
        file.write_all(RECORD).and_then(|_| file.sync_data())
            .map_err(|_| RuntimeError::Unavailable)?;
        // Return the generation written under this lock. A separate read could
        // otherwise absorb a later peer's stop without observing its transition.
        Ok(generation + 1)
    }

    pub(crate) fn try_acquire_input(&self) -> Result<InputLease, RuntimeError> {
        let generation = self.generation()?;
        let lock = self.file("input-owner")?;
        exclusive(&lock)?;
        if self.generation()? != generation { return Err(RuntimeError::InvalidState); }
        Ok(InputLease { _lock: Arc::new(lock), directory: self.directory.clone(), generation })
    }
}

impl InputLease {
    pub(crate) fn is_current(&self, bus: &RuntimeBus) -> Result<bool, RuntimeError> {
        if self.directory != bus.directory { return Ok(false); }
        let current = bus.file("input-owner")?;
        if !platform::same_file(&self._lock, &current) { return Ok(false); }
        Ok(self.generation == bus.generation()?)
    }
}

#[cfg(target_os = "linux")]
mod platform {
    use super::*;
    use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt};
    use std::path::Component;

    unsafe extern "C" { fn geteuid() -> u32; }

    pub(super) fn same_file(a: &File, b: &File) -> bool {
        match (a.metadata(), b.metadata()) {
            (Ok(a), Ok(b)) => a.dev() == b.dev() && a.ino() == b.ino(),
            _ => false,
        }
    }

    fn local_mount(path: &Path) -> bool {
        let Ok(info) = fs::read_to_string("/proc/self/mountinfo") else { return false };
        let mut best: Option<(usize, bool)> = None;
        for line in info.lines() {
            let Some((left, right)) = line.split_once(" - ") else { continue };
            let Some(mount) = left.split_whitespace().nth(4) else { continue };
            let mount = mount.replace("\\040", " ").replace("\\011", "\t")
                .replace("\\012", "\n").replace("\\134", "\\");
            let mount = Path::new(&mount);
            if path.starts_with(mount) {
                let local = right.split_whitespace().next().is_some_and(|kind|
                    matches!(kind, "ext4" | "xfs" | "btrfs" | "tmpfs" | "ramfs" | "zfs"));
                let length = mount.as_os_str().len();
                if best.is_none_or(|(n, _)| length >= n) { best = Some((length, local)); }
            }
        }
        best.is_some_and(|(_, local)| local)
    }

    fn no_links(path: &Path) -> bool {
        if !path.is_absolute() { return false; }
        let mut current = PathBuf::new();
        for part in path.components() {
            if matches!(part, Component::ParentDir | Component::CurDir) { return false; }
            current.push(part.as_os_str());
            let Ok(meta) = fs::symlink_metadata(&current) else { return false };
            if meta.file_type().is_symlink() || !meta.is_dir() { return false; }
        }
        true
    }

    fn private_dir(path: &Path) -> bool {
        no_links(path) && local_mount(path) && fs::metadata(path).is_ok_and(|m|
            m.is_dir() && m.uid() == unsafe { geteuid() } && m.permissions().mode() & 0o077 == 0)
    }

    pub(super) fn directory() -> Result<PathBuf, RuntimeError> {
        let base = std::env::var_os("XDG_RUNTIME_DIR").map(PathBuf::from)
            .ok_or(RuntimeError::Unavailable)?;
        if !private_dir(&base) { return Err(RuntimeError::Unavailable); }
        let dir = base.join("shadowplayer-v3-runtime");
        match fs::DirBuilder::new().mode(0o700).create(&dir) {
            Ok(()) => (),
            Err(e) if e.kind() == std::io::ErrorKind::AlreadyExists => (),
            Err(_) => return Err(RuntimeError::Unavailable),
        }
        if !private_dir(&dir) || fs::metadata(&dir).map_err(|_| RuntimeError::Unavailable)?.dev()
            != fs::metadata(&base).map_err(|_| RuntimeError::Unavailable)?.dev()
        { return Err(RuntimeError::Unavailable); }
        Ok(dir)
    }

    pub(super) fn guidance_directory(create: bool) -> Result<Option<PathBuf>, RuntimeError> {
        let base = match std::env::var_os("XDG_CONFIG_HOME").filter(|v| !v.is_empty()) {
            Some(path) => PathBuf::from(path),
            None => {
                let home = PathBuf::from(std::env::var_os("HOME").ok_or(RuntimeError::Unavailable)?);
                if !no_links(&home) || !local_mount(&home) || !fs::metadata(&home).is_ok_and(|m|
                    m.is_dir() && m.uid() == unsafe { geteuid() } && m.permissions().mode() & 0o022 == 0)
                { return Err(RuntimeError::Unavailable); }
                let config = home.join(".config");
                if !config.exists() {
                    if !create { return Ok(None); }
                    match fs::DirBuilder::new().mode(0o700).create(&config) {
                        Ok(()) => (),
                        Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => (),
                        Err(_) => return Err(RuntimeError::Unavailable),
                    }
                }
                config
            }
        };
        if !no_links(&base) || !local_mount(&base) || !fs::metadata(&base).is_ok_and(|m|
            m.is_dir() && m.uid() == unsafe { geteuid() } && m.permissions().mode() & 0o022 == 0)
        { return Err(RuntimeError::Unavailable); }
        let dir = base.join("ShadowPlayerV3Guidance");
        if !dir.exists() {
            if !create { return Ok(None); }
            match fs::DirBuilder::new().mode(0o700).create(&dir) {
                Ok(()) => (),
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => (),
                Err(_) => return Err(RuntimeError::Unavailable),
            }
        }
        if !private_dir(&dir) { return Err(RuntimeError::Unavailable); }
        Ok(Some(dir))
    }

    pub(super) fn open_file(dir: &Path, name: &str) -> Result<File, RuntimeError> {
        if !private_dir(dir) || !matches!(name, "stop-records" | "input-owner" | "guidance-records") {
            return Err(RuntimeError::Unavailable);
        }
        if let Ok(meta) = fs::symlink_metadata(dir.join(name)) {
            if !meta.is_file() || meta.file_type().is_symlink() {
                return Err(RuntimeError::Unavailable);
            }
        }
        // Linux O_NOFOLLOW rejects the final symlink. Check the opened inode.
        let file = OpenOptions::new().read(true).write(true).create(true)
            .mode(0o600).custom_flags(0x20000 | 0x800).open(dir.join(name))
            .map_err(|_| RuntimeError::Unavailable)?;
        let meta = file.metadata().map_err(|_| RuntimeError::Unavailable)?;
        let parent = fs::metadata(dir).map_err(|_| RuntimeError::Unavailable)?;
        if !meta.is_file() || meta.uid() != unsafe { geteuid() } || meta.nlink() != 1
            || meta.permissions().mode() & 0o077 != 0 || meta.dev() != parent.dev()
        { return Err(RuntimeError::Unavailable); }
        Ok(file)
    }
}

#[cfg(target_os = "windows")]
mod platform {
    use super::*;
    use std::ffi::c_void;
    use std::os::windows::ffi::OsStrExt;
    use std::os::windows::fs::{MetadataExt, OpenOptionsExt};
    use std::os::windows::io::{AsRawHandle, FromRawHandle, RawHandle};
    use std::path::{Component, Prefix};

    type Ptr = *mut c_void;
    #[repr(C)]
    struct SecurityAttributes { length: u32, descriptor: Ptr, inherit: i32 }
    #[repr(C)]
    struct Acl { revision: u8, reserved: u8, size: u16, count: u16, reserved2: u16 }
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetCurrentProcess() -> Ptr;
        fn CloseHandle(handle: Ptr) -> i32;
        fn LocalFree(memory: Ptr) -> Ptr;
        fn GetDriveTypeW(root: *const u16) -> u32;
        fn CreateDirectoryW(path: *const u16, attributes: *const SecurityAttributes) -> i32;
        fn CreateFileW(path: *const u16, access: u32, share: u32, security: Ptr,
            disposition: u32, flags: u32, template: Ptr) -> Ptr;
        fn GetLastError() -> u32;
        fn GetFinalPathNameByHandleW(handle: RawHandle, path: *mut u16, size: u32, flags: u32) -> u32;
    }

    pub(super) fn same_file(a: &File, b: &File) -> bool {
        let (Ok(x), Ok(y)) = (crate::windows_file_info::file_information(a),
            crate::windows_file_info::file_information(b)) else { return false };
        x.file_index() != 0 && x.volume_serial == y.volume_serial && x.file_index() == y.file_index()
    }
    #[link(name = "advapi32")]
    unsafe extern "system" {
        fn OpenProcessToken(process: Ptr, access: u32, token: *mut Ptr) -> i32;
        fn GetTokenInformation(token: Ptr, class: i32, info: Ptr, size: u32, needed: *mut u32) -> i32;
        fn ConvertSidToStringSidW(sid: Ptr, text: *mut *mut u16) -> i32;
        fn ConvertStringSecurityDescriptorToSecurityDescriptorW(
            text: *const u16, revision: u32, descriptor: *mut Ptr, size: *mut u32) -> i32;
        fn GetSecurityInfo(handle: RawHandle, object_type: i32, flags: u32, owner: *mut Ptr,
            group: *mut Ptr, dacl: *mut Ptr, sacl: *mut Ptr, descriptor: *mut Ptr) -> u32;
        fn GetAce(acl: Ptr, index: u32, ace: *mut Ptr) -> i32;
        fn IsValidSid(sid: Ptr) -> i32;
        fn EqualSid(a: Ptr, b: Ptr) -> i32;
        fn IsWellKnownSid(sid: Ptr, kind: i32) -> i32;
    }

    struct Local(Ptr);
    impl Drop for Local {
        fn drop(&mut self) { if !self.0.is_null() { unsafe { LocalFree(self.0); } } }
    }
    struct Token(Ptr);
    impl Drop for Token {
        fn drop(&mut self) { if !self.0.is_null() { unsafe { CloseHandle(self.0); } } }
    }

    fn wide(path: &Path) -> Vec<u16> { path.as_os_str().encode_wide().chain(Some(0)).collect() }

    // Test builds identify only the fixed security stage, never paths or identities.
    fn unavailable(_stage: &'static str) -> RuntimeError {
        #[cfg(test)]
        eprintln!("Runtime security check failed at {_stage}.");
        RuntimeError::Unavailable
    }

    // TOKEN_USER begins with a SID pointer into this aligned buffer.
    fn user() -> Result<Vec<usize>, RuntimeError> {
        let mut handle = std::ptr::null_mut();
        if unsafe { OpenProcessToken(GetCurrentProcess(), 8, &mut handle) } == 0 {
            return Err(RuntimeError::Unavailable);
        }
        let token = Token(handle);
        let mut needed = 0;
        unsafe { GetTokenInformation(token.0, 1, std::ptr::null_mut(), 0, &mut needed); }
        if needed < std::mem::size_of::<Ptr>() as u32 || needed > 65536 {
            return Err(RuntimeError::Unavailable);
        }
        let mut buffer = vec![0usize; (needed as usize).div_ceil(std::mem::size_of::<usize>())];
        if unsafe { GetTokenInformation(token.0, 1, buffer.as_mut_ptr().cast(), needed, &mut needed) } == 0 {
            return Err(RuntimeError::Unavailable);
        }
        Ok(buffer)
    }

    fn final_path(file: &File) -> Result<Vec<u16>, RuntimeError> {
        // A volume GUID is unavailable for network shares, including mapped paths.
        let mut path = vec![0u16; 32768];
        let length = unsafe { GetFinalPathNameByHandleW(file.as_raw_handle(),
            path.as_mut_ptr(), path.len() as u32, 1) } as usize;
        let prefix: Vec<u16> = "\\\\?\\Volume{".encode_utf16().collect();
        if length == 0 || length >= path.len() || !path[..length].starts_with(&prefix) {
            return Err(unavailable("local-volume"));
        }
        path.truncate(length);
        Ok(path)
    }

    fn verify(file: &File, private: bool, directory: bool) -> Result<Vec<u16>, RuntimeError> {
        let path = final_path(file)?;
        let meta = file.metadata().map_err(|_| unavailable("metadata"))?;
        if meta.file_attributes() & 0x400 != 0 || meta.is_dir() != directory || (!directory && !meta.is_file()) {
            return Err(unavailable("object-type"));
        }
        let info = crate::windows_file_info::file_information(file).map_err(|_| unavailable("file-information"))?;
        if !directory && info.number_of_links != 1 { return Err(unavailable("link-count")); }
        let user = user().map_err(|_| unavailable("token-user"))?;
        let sid = user[0] as Ptr;
        let (mut owner, mut acl, mut descriptor) =
            (std::ptr::null_mut(), std::ptr::null_mut(), std::ptr::null_mut());
        let result = unsafe { GetSecurityInfo(file.as_raw_handle(), 1, 1 | 4, &mut owner,
            std::ptr::null_mut(), &mut acl, std::ptr::null_mut(), &mut descriptor) };
        if result != 0 { return Err(unavailable("security-info")); }
        let _descriptor = Local(descriptor);
        if owner.is_null() || unsafe { EqualSid(owner, sid) } == 0 { return Err(unavailable("owner")); }
        if !private { return Ok(path); }
        if acl.is_null() { return Err(unavailable("dacl")); }
        let count = unsafe { (*(acl as *const Acl)).count };
        for index in 0..count {
            let mut ace = std::ptr::null_mut();
            if unsafe { GetAce(acl, u32::from(index), &mut ace) } == 0 || ace.is_null() {
                return Err(unavailable("ace-read"));
            }
            // Only ordinary allow ACEs for this user or LocalSystem are accepted.
            let header = ace as *const u8;
            let size = unsafe { std::ptr::read_unaligned(header.add(2) as *const u16) };
            if unsafe { *header } != 0 || size < 12 { return Err(unavailable("ace-type")); }
            let ace_sid = unsafe { header.add(8) as Ptr };
            if unsafe { IsValidSid(ace_sid) } == 0
                || (unsafe { EqualSid(ace_sid, sid) } == 0 && unsafe { IsWellKnownSid(ace_sid, 22) } == 0)
            { return Err(unavailable("ace-sid")); }
        }
        Ok(path)
    }

    fn directory_handle(path: &Path) -> Result<File, RuntimeError> {
        OpenOptions::new().read(true).share_mode(3).custom_flags(0x02000000 | 0x00200000)
            .open(path).map_err(|_| unavailable("directory-open"))
    }

    fn local_path(path: &Path) -> bool {
        if !path.is_absolute() { return false; }
        let mut parts = path.components();
        let Some(Component::Prefix(prefix)) = parts.next() else { return false };
        let Prefix::Disk(drive) = prefix.kind() else { return false };
        let root = [u16::from(drive), b':' as u16, b'\\' as u16, 0];
        if unsafe { GetDriveTypeW(root.as_ptr()) } != 3 { return false; }
        if !matches!(parts.next(), Some(Component::RootDir)) { return false; }
        // Check the absolute drive root before each child, never the drive-relative prefix.
        let mut current = PathBuf::from(format!("{}:\\", char::from(drive)));
        let Ok(root_meta) = fs::symlink_metadata(&current) else { return false };
        if !root_meta.is_dir() || root_meta.file_attributes() & 0x400 != 0 { return false; }
        for part in parts {
            if !matches!(part, Component::Normal(_)) { return false; }
            current.push(part.as_os_str());
            let Ok(meta) = fs::symlink_metadata(&current) else { return false };
            if !meta.is_dir() || meta.file_attributes() & 0x400 != 0 { return false; }
        }
        true
    }

    fn private_descriptor(inherit: bool) -> Result<Local, RuntimeError> {
        let user = user()?;
        let mut text = std::ptr::null_mut();
        if unsafe { ConvertSidToStringSidW(user[0] as Ptr, &mut text) } == 0 || text.is_null() {
            return Err(RuntimeError::Unavailable);
        }
        let _text = Local(text.cast());
        let mut len = 0;
        while len < 256 && unsafe { *text.add(len) } != 0 { len += 1; }
        if len == 256 { return Err(RuntimeError::Unavailable); }
        let sid = String::from_utf16(unsafe { std::slice::from_raw_parts(text, len) })
            .map_err(|_| RuntimeError::Unavailable)?;
        // Set the owner at creation, including when the token's default owner is Administrators.
        let sddl = if inherit {
            format!("O:{sid}D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{sid})")
        } else {
            format!("O:{sid}D:P(A;;FA;;;SY)(A;;FA;;;{sid})")
        };
        let sddl: Vec<u16> = sddl.encode_utf16().chain(Some(0)).collect();
        let mut descriptor = std::ptr::null_mut();
        if unsafe { ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl.as_ptr(), 1,
            &mut descriptor, std::ptr::null_mut()) } == 0 { return Err(RuntimeError::Unavailable); }
        Ok(Local(descriptor))
    }

    #[cfg(test)]
    pub(super) fn create_private_new(path: &Path) -> Result<(), RuntimeError> {
        let descriptor = private_descriptor(true)?;
        let attributes = SecurityAttributes { length: std::mem::size_of::<SecurityAttributes>() as u32,
            descriptor: descriptor.0, inherit: 0 };
        // Unlike the production directory opener, a test must never reuse an existing directory.
        if unsafe { CreateDirectoryW(wide(path).as_ptr(), &attributes) } == 0 {
            return Err(unavailable("test-directory-create"));
        }
        Ok(())
    }

    pub(super) fn create_private(path: &Path) -> Result<(), RuntimeError> {
        let descriptor = private_descriptor(true)?;
        let attributes = SecurityAttributes { length: std::mem::size_of::<SecurityAttributes>() as u32,
            descriptor: descriptor.0, inherit: 0 };
        if unsafe { CreateDirectoryW(wide(path).as_ptr(), &attributes) } == 0
            && unsafe { GetLastError() } != 183 { return Err(RuntimeError::Unavailable); }
        Ok(())
    }

    pub(super) fn directory() -> Result<PathBuf, RuntimeError> {
        let base = std::env::var_os("LOCALAPPDATA").map(PathBuf::from).ok_or(RuntimeError::Unavailable)?;
        if !local_path(&base) { return Err(RuntimeError::Unavailable); }
        drop(verify(&directory_handle(&base)?, false, true)?);
        let dir = base.join("ShadowPlayerV3Runtime");
        create_private(&dir)?;
        if !local_path(&dir) { return Err(RuntimeError::Unavailable); }
        drop(verify(&directory_handle(&dir)?, true, true)?);
        Ok(dir)
    }

    pub(super) fn guidance_directory(create: bool) -> Result<Option<PathBuf>, RuntimeError> {
        let base = std::env::var_os("LOCALAPPDATA").map(PathBuf::from).ok_or(RuntimeError::Unavailable)?;
        if !local_path(&base) { return Err(RuntimeError::Unavailable); }
        drop(verify(&directory_handle(&base)?, false, true)?);
        let dir = base.join("ShadowPlayerV3Guidance");
        if !dir.exists() {
            if !create { return Ok(None); }
            create_private(&dir)?;
        }
        if !local_path(&dir) { return Err(RuntimeError::Unavailable); }
        drop(verify(&directory_handle(&dir)?, true, true)?);
        Ok(Some(dir))
    }

    pub(super) fn open_file(dir: &Path, name: &str) -> Result<File, RuntimeError> {
        if !matches!(name, "stop-records" | "input-owner" | "guidance-records") || !local_path(dir) {
            return Err(unavailable("directory-path"));
        }
        // Keep the verified directory open without delete sharing while opening its child.
        let directory = directory_handle(dir)?;
        let mut expected = verify(&directory, true, true).map_err(|_| unavailable("directory-verify"))?;
        let path = dir.join(name);
        match fs::symlink_metadata(&path) {
            Ok(meta) if !meta.is_file() || meta.file_attributes() & 0x400 != 0 =>
                return Err(unavailable("existing-file-type")),
            Ok(_) => (),
            Err(error) if error.kind() == std::io::ErrorKind::NotFound => (),
            Err(_) => return Err(unavailable("file-metadata")),
        }
        let descriptor = private_descriptor(false).map_err(|_| unavailable("file-security-descriptor"))?;
        let attributes = SecurityAttributes { length: std::mem::size_of::<SecurityAttributes>() as u32,
            descriptor: descriptor.0, inherit: 0 };
        // OPEN_ALWAYS applies the descriptor only to a new file. Existing files are never resecured.
        let handle = unsafe { CreateFileW(wide(&path).as_ptr(), 0x80000000 | 0x40000000, 3,
            (&attributes as *const SecurityAttributes).cast_mut().cast(), 4, 0x00200000,
            std::ptr::null_mut()) };
        if handle == (-1isize) as Ptr { return Err(unavailable("file-open")); }
        let file = unsafe { File::from_raw_handle(handle) };
        let actual = verify(&file, true, false).map_err(|_| unavailable("file-verify"))?;
        while expected.last() == Some(&92) { expected.pop(); }
        expected.push(92);
        expected.extend(name.encode_utf16());
        if actual != expected { return Err(unavailable("file-parent")); }
        Ok(file)
    }
}

#[cfg(not(any(target_os = "linux", target_os = "windows")))]
mod platform {
    use super::*;
    pub(super) fn same_file(_: &File, _: &File) -> bool { false }
    pub(super) fn directory() -> Result<PathBuf, RuntimeError> { Err(RuntimeError::Unavailable) }
    pub(super) fn guidance_directory(_: bool) -> Result<Option<PathBuf>, RuntimeError> { Err(RuntimeError::Unavailable) }
    pub(super) fn open_file(_: &Path, _: &str) -> Result<File, RuntimeError> { Err(RuntimeError::Unavailable) }
}

#[cfg(all(test, any(windows, target_os = "linux")))]
#[path = "v3_runtime_process_tests.rs"]
mod process_tests;

#[cfg(test)]
mod tests {
    use super::{record_count, RuntimeError, RECORD};

    #[cfg(any(windows, target_os = "linux"))]
    #[test]
    fn independent_handles_revoke_and_release_exclusive_input() {
        use super::{platform, InputLease, RuntimeBus};
        use std::fs;
        use std::path::PathBuf;
        use std::sync::Arc;
        use std::time::{SystemTime, UNIX_EPOCH};

        struct TestDirectory(PathBuf);
        impl Drop for TestDirectory {
            fn drop(&mut self) {
                // Remove only files created by this test, after all handles have closed.
                let dir = self.0.join("private");
                let _ = fs::remove_file(dir.join("stop-records"));
                let _ = fs::remove_file(dir.join("input-owner"));
                let _ = fs::remove_file(dir.join("linked-records"));
                let _ = fs::remove_dir(dir);
                let _ = fs::remove_dir(&self.0);
            }
        }

        let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        #[cfg(windows)]
        let base = std::env::temp_dir();
        // tmpfs is an explicitly supported local filesystem even on overlay-based CI hosts.
        #[cfg(target_os = "linux")]
        let base = PathBuf::from("/dev/shm");
        let path = base.join(format!("shadowplayer-runtime-test-{}-{nonce}", std::process::id()));
        #[cfg(windows)]
        fs::create_dir(&path).unwrap();
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::DirBuilderExt;
            fs::DirBuilder::new().mode(0o700).create(&path).unwrap();
        }
        let directory = TestDirectory(path);
        let private = directory.0.join("private");
        #[cfg(windows)]
        platform::create_private(&private).unwrap();
        #[cfg(target_os = "linux")]
        {
            use std::os::unix::fs::DirBuilderExt;
            fs::DirBuilder::new().mode(0o700).create(&private).unwrap();
        }
        let first = RuntimeBus {
            signal: Arc::new(platform::open_file(&private, "stop-records").unwrap()),
            directory: private.clone(),
        };
        let peer = RuntimeBus {
            signal: Arc::new(platform::open_file(&private, "stop-records").unwrap()),
            directory: private,
        };
        let lease: InputLease = first.try_acquire_input().unwrap();
        let retained = lease.clone();
        assert!(lease.is_current(&peer).unwrap());
        assert!(matches!(peer.try_acquire_input(), Err(RuntimeError::Busy)));
        assert_eq!(peer.request_stop().unwrap(), 1);
        assert!(!lease.is_current(&peer).unwrap());
        drop(lease);
        assert!(matches!(peer.try_acquire_input(), Err(RuntimeError::Busy)));
        drop(retained);
        let next = peer.try_acquire_input().unwrap();
        assert!(next.is_current(&first).unwrap());
        drop(next);
        drop(peer);
        drop(first);

        // An existing file with another link must be rejected without changing its security.
        let private = directory.0.join("private");
        let link = private.join("linked-records");
        fs::hard_link(private.join("stop-records"), &link).unwrap();
        assert!(matches!(platform::open_file(&private, "stop-records"), Err(RuntimeError::Unavailable)));
        fs::remove_file(link).unwrap();
        assert!(platform::open_file(&private, "stop-records").is_ok());
    }

    #[test]
    fn records_are_complete_and_canonical() {
        assert_eq!(record_count(&[]), Ok(0));
        assert_eq!(record_count(RECORD), Ok(1));
        assert_eq!(record_count(&[RECORD.as_slice(), RECORD.as_slice()].concat()), Ok(2));
        assert_eq!(record_count(&RECORD[..7]), Err(RuntimeError::InvalidState));
        assert_eq!(record_count(b"BADSTOP1"), Err(RuntimeError::InvalidState));
    }
}
