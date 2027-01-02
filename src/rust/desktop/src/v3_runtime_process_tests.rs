//! Isolated cross-process regression tests for the runtime input lease.
//! OpenAI-Codex_main_rules
//! OpenAI-Codex_main_catalog

use super::{platform, record_count, shared, InputLease, RuntimeBus, RuntimeError, MAX_RECORDS, RECORD};
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, ExitStatus, Stdio};
use std::sync::{mpsc, Arc};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

const CHILD_MARKER: &str = "SHADOWPLAYER_RUNTIME_TEST_CHILD";
const PREFIX: &str = "SP_RUNTIME_TEST:";
const TIMEOUT: Duration = Duration::from_secs(75);

fn test_base() -> PathBuf {
    #[cfg(target_os = "linux")]
    { PathBuf::from("/dev/shm") }
    #[cfg(windows)]
    { std::env::current_exe().expect("test executable").parent().expect("executable directory").to_path_buf() }
}

fn valid_root_name(name: &str) -> bool {
    let Some(rest) = name.strip_prefix("shadowplayer-runtime-process-") else { return false };
    let Some((pid, nonce)) = rest.split_once('-') else { return false };
    pid.parse::<u32>().is_ok_and(|n| n != 0) && nonce.parse::<u128>().is_ok_and(|n| n != 0)
        && pid.bytes().all(|b| b.is_ascii_digit()) && nonce.bytes().all(|b| b.is_ascii_digit())
}

fn bus_at(dir: &Path) -> RuntimeBus {
    // Never call RuntimeBus::open here because it binds the user's real runtime directory.
    let signal = platform::open_file(dir, "stop-records").expect("isolated signal");
    let bus = RuntimeBus { directory: dir.to_path_buf(), signal: Arc::new(signal) };
    let mut file = bus.file("stop-records").expect("isolated signal identity");
    shared(&file).expect("isolated signal lock");
    let mut bytes = Vec::new();
    (&mut file).take(MAX_RECORDS * RECORD.len() as u64 + 1).read_to_end(&mut bytes)
        .expect("isolated signal history");
    assert!(record_count(&bytes).is_ok(), "invalid isolated history");
    bus
}

fn emit(message: &str) {
    // The harness may have printed a test name without a trailing newline.
    println!("\n{PREFIX}{message}");
    std::io::stdout().flush().expect("test response");
}

fn read_command(reader: &mut impl BufRead) -> String {
    let mut line = String::new();
    assert!(reader.read_line(&mut line).expect("test command") > 0, "test command closed");
    assert!(line.len() <= 160, "test command too long");
    line.trim_end_matches(&['\r', '\n'][..]).to_owned()
}

// The parent test explicitly launches this ignored worker with its exact module path.
// No path is read from the environment. A missing worker handshake fails the parent.
#[test]
#[ignore = "subprocess protocol worker"]
fn worker() {
    assert!(std::env::var_os(CHILD_MARKER).as_deref() == Some(std::ffi::OsStr::new("1")), "missing test marker");
    let dir = std::env::current_dir().expect("test working directory");
    let root = dir.parent().expect("test root");
    let name = root.file_name().and_then(|n| n.to_str()).expect("test root name");
    assert!(dir.file_name() == Some(std::ffi::OsStr::new("private")) && valid_root_name(name),
        "invalid test directory");
    let parent = root.parent().expect("test base");
    assert!(fs::canonicalize(parent).expect("test parent") == fs::canonicalize(test_base()).expect("test base"),
        "invalid test base");
    // A lost parent cannot leave the worker running indefinitely.
    std::thread::spawn(|| {
        std::thread::sleep(TIMEOUT + Duration::from_secs(15));
        std::process::exit(2);
    });
    let stdin = std::io::stdin();
    let mut input = stdin.lock();
    assert!(read_command(&mut input) == format!("start {name}"), "test handshake mismatch");
    assert!(fs::symlink_metadata(dir.join("stop-records")).is_ok()
        && fs::symlink_metadata(dir.join("input-owner")).is_ok(), "missing isolated files");
    let bus = bus_at(&dir);
    let lease: InputLease = bus.try_acquire_input().expect("worker input lease");
    let retained = lease.clone();
    let mut original = Some(lease);
    emit(&format!("held:{}", bus.generation().expect("worker generation")));
    loop {
        match read_command(&mut input).as_str() {
            "check-stale" => {
                assert!(!retained.is_current(&bus).expect("lease status"), "lease remained current");
                emit("stale");
            }
            "drop-original" => {
                assert!(original.is_some(), "original already released");
                drop(original.take());
                assert!(!retained.is_current(&bus).expect("retained lease status"), "retained lease remained current");
                emit("original-released");
            }
            "finish" => {
                assert!(original.is_none(), "original still held");
                drop(retained);
                emit("released");
                return;
            }
            _ => panic!("invalid test command"),
        }
    }
}

struct Worker {
    child: Child,
    input: Option<ChildStdin>,
    events: mpsc::Receiver<String>,
}

impl Worker {
    fn spawn(dir: &Path, root_name: &str) -> Self {
        let module = module_path!().split_once("::").expect("test module").1;
        let test_name = format!("{module}::worker");
        let child = Command::new(std::env::current_exe().expect("test executable"))
            .args(["--ignored", "--exact", &test_name, "--nocapture", "--test-threads=1"])
            .env(CHILD_MARKER, "1").current_dir(dir)
            .stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::null())
            .spawn().expect("spawn isolated worker");
        let (sender, events) = mpsc::channel();
        let mut worker = Self { child, input: None, events };
        worker.input = Some(worker.child.stdin.take().expect("worker stdin"));
        let stdout = worker.child.stdout.take().expect("worker stdout");
        std::thread::spawn(move || {
            for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                if let Some(event) = line.strip_prefix(PREFIX) {
                    if sender.send(event.to_owned()).is_err() { break; }
                }
            }
        });
        worker.send(&format!("start {root_name}"));
        worker
    }

    fn send(&mut self, command: &str) {
        let input = self.input.as_mut().expect("worker stdin");
        writeln!(input, "{command}").and_then(|_| input.flush()).expect("send test command");
    }

    fn expect(&self, expected: &str, deadline: Instant) {
        let event = self.events.recv_timeout(deadline.saturating_duration_since(Instant::now()))
            .expect("worker response or deadline");
        assert!(event == expected, "unexpected worker response");
    }

    fn wait(&mut self, deadline: Instant) -> ExitStatus {
        loop {
            if let Some(status) = self.child.try_wait().expect("worker status") { return status; }
            assert!(Instant::now() < deadline, "worker exit deadline");
            std::thread::sleep(Duration::from_millis(20));
        }
    }
}

impl Drop for Worker {
    fn drop(&mut self) {
        // Only this test's own child handle can be terminated.
        if self.child.try_wait().ok().flatten().is_none() {
            let _ = self.child.kill();
            let deadline = Instant::now() + Duration::from_secs(5);
            while Instant::now() < deadline {
                if self.child.try_wait().ok().flatten().is_some() { break; }
                std::thread::sleep(Duration::from_millis(20));
            }
        }
    }
}

struct TestDirectory(PathBuf, bool);

impl Drop for TestDirectory {
    fn drop(&mut self) {
        if !self.1 { return; }
        // Never recurse or delete paths supplied by a child.
        let dir = self.0.join("private");
        let _ = fs::remove_file(dir.join("stop-records"));
        let _ = fs::remove_file(dir.join("input-owner"));
        let _ = fs::remove_dir(dir);
        let _ = fs::remove_dir(&self.0);
    }
}

fn create_directory() -> TestDirectory {
    let nonce = SystemTime::now().duration_since(UNIX_EPOCH).expect("test clock").as_nanos();
    let root = test_base().join(format!("shadowplayer-runtime-process-{}-{nonce}", std::process::id()));
    #[cfg(windows)]
    platform::create_private_new(&root).expect("new test root");
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::DirBuilderExt;
        fs::DirBuilder::new().mode(0o700).create(&root).expect("new test root");
    }
    let directory = TestDirectory(root, true);
    let private = directory.0.join("private");
    #[cfg(windows)]
    platform::create_private_new(&private).expect("private test directory");
    #[cfg(target_os = "linux")]
    {
        use std::os::unix::fs::DirBuilderExt;
        fs::DirBuilder::new().mode(0o700).create(&private).expect("private test directory");
    }
    directory
}

#[test]
fn cross_process_stop_and_exclusive_lease() {
    let deadline = Instant::now() + TIMEOUT;
    let mut directory = create_directory();
    let private = directory.0.join("private");
    let root_name = directory.0.file_name().and_then(|n| n.to_str()).expect("test root name");
    let bus = bus_at(&private);
    assert!(bus.try_acquire_input().is_ok(), "initialize isolated input file");
    assert_eq!(bus.generation().expect("initial generation"), 0);

    let mut worker = Worker::spawn(&private, root_name);
    worker.expect("held:0", deadline);
    assert!(matches!(bus.try_acquire_input(), Err(RuntimeError::Busy)), "exclusive lease");
    assert_eq!(bus.request_stop().expect("publish stop"), 1);
    worker.send("check-stale");
    worker.expect("stale", deadline);
    worker.send("drop-original");
    worker.expect("original-released", deadline);
    assert!(matches!(bus.try_acquire_input(), Err(RuntimeError::Busy)), "retained lease");
    worker.send("finish");
    worker.expect("released", deadline);
    assert!(worker.wait(deadline).success(), "worker failed");
    drop(worker);

    let lease = bus.try_acquire_input().expect("explicit acquisition after release");
    assert!(lease.is_current(&bus).expect("new lease status"), "new lease not current");
    drop(lease);

    let mut crashed = Worker::spawn(&private, root_name);
    crashed.expect("held:1", deadline);
    assert!(matches!(bus.try_acquire_input(), Err(RuntimeError::Busy)), "second exclusive lease");
    assert_eq!(bus.request_stop().expect("second stop"), 2);
    crashed.send("check-stale");
    crashed.expect("stale", deadline);
    crashed.child.kill().expect("terminate own worker");
    assert!(!crashed.wait(deadline).success(), "terminated worker unexpectedly succeeded");
    drop(crashed);

    assert_eq!(bus.generation().expect("persisted stop generation"), 2);
    // Reacquisition is explicit and occurs only after the terminated worker is reaped.
    let fresh = bus.try_acquire_input().expect("acquire after worker termination");
    assert!(fresh.is_current(&bus).expect("fresh lease status"), "fresh lease not current");
    drop(fresh);
    drop(bus);
    fs::remove_file(private.join("stop-records")).expect("remove isolated signal");
    fs::remove_file(private.join("input-owner")).expect("remove isolated lock");
    fs::remove_dir(&private).expect("remove private test directory");
    fs::remove_dir(&directory.0).expect("remove test root");
    directory.1 = false;
}
