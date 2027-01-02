//! Typed Windows file information for opened local handles.
//! OpenAI-Codex_main_rules

use std::fs::File;
use std::io;
use std::mem::MaybeUninit;
use std::os::windows::io::{AsRawHandle, RawHandle};

#[repr(C)]
#[derive(Clone, Copy)]
struct FileTime {
    low: u32,
    high: u32,
}

impl FileTime {
    fn ticks(self) -> u64 {
        join(self.high, self.low)
    }
}

// Matches BY_HANDLE_FILE_INFORMATION, including the three FILETIME fields.
#[repr(C)]
pub(crate) struct FileInformation {
    pub(crate) attributes: u32,
    creation: FileTime,
    _last_access: FileTime,
    last_write: FileTime,
    pub(crate) volume_serial: u32,
    size_high: u32,
    size_low: u32,
    pub(crate) number_of_links: u32,
    index_high: u32,
    index_low: u32,
}

// The Windows ABI specifies thirteen 32-bit words.
const _: [(); 52] = [(); std::mem::size_of::<FileInformation>()];

impl FileInformation {
    pub(crate) fn file_index(&self) -> u64 {
        join(self.index_high, self.index_low)
    }

    pub(crate) fn file_size(&self) -> u64 {
        join(self.size_high, self.size_low)
    }

    pub(crate) fn creation_ticks(&self) -> u64 {
        self.creation.ticks()
    }

    pub(crate) fn last_write_ticks(&self) -> u64 {
        self.last_write.ticks()
    }
}

fn join(high: u32, low: u32) -> u64 {
    (u64::from(high) << 32) | u64::from(low)
}

#[link(name = "kernel32")]
unsafe extern "system" {
    #[link_name = "GetFileInformationByHandle"]
    fn get_file_information_by_handle(handle: RawHandle, info: *mut FileInformation) -> i32;
}

/// Queries the already-open handle without resolving the path again.
pub(crate) fn file_information(file: &File) -> io::Result<FileInformation> {
    let mut info = MaybeUninit::<FileInformation>::uninit();
    // The handle stays alive for the call and the API initializes the full structure on success.
    if unsafe { get_file_information_by_handle(file.as_raw_handle(), info.as_mut_ptr()) } == 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(unsafe { info.assume_init() })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::{self, OpenOptions};
    use std::io::Write;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    struct TestDirectory(PathBuf);

    impl Drop for TestDirectory {
        fn drop(&mut self) {
            // Only remove the two files created inside this test's new directory.
            let _ = fs::remove_file(self.0.join("first"));
            let _ = fs::remove_file(self.0.join("second"));
            let _ = fs::remove_dir(&self.0);
        }
    }

    #[test]
    fn opened_handles_identify_the_same_and_different_files() {
        let nonce = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let path = std::env::temp_dir().join(format!("shadowplayer-file-info-{}-{nonce}", std::process::id()));
        fs::create_dir(&path).unwrap();
        let directory = TestDirectory(path);
        let first_path = directory.0.join("first");
        let mut first = OpenOptions::new().write(true).read(true).create_new(true).open(&first_path).unwrap();
        first.write_all(b"test").unwrap();
        let same = File::open(&first_path).unwrap();
        let second = OpenOptions::new().write(true).read(true).create_new(true).open(directory.0.join("second")).unwrap();
        let a = file_information(&first).unwrap();
        let b = file_information(&same).unwrap();
        let c = file_information(&second).unwrap();
        assert_ne!(a.file_index(), 0);
        assert_ne!(c.file_index(), 0);
        assert_eq!((a.volume_serial, a.file_index()), (b.volume_serial, b.file_index()));
        assert_ne!((a.volume_serial, a.file_index()), (c.volume_serial, c.file_index()));
        assert_eq!(a.file_size(), 4);
    }
}
