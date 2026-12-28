//! Hosted-only cross-language RGB wire verification.
//! OpenAI-Codex_native111_rgb_cross

use std::io::Read;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

// Only the capture boundary is replaced. The real engine encodes the response.
const CHILD: &str = r#"
import io
import sys
sys.path.insert(0, sys.argv[1])
from shadowplayer_worker.app import native_engine, native_monitor

def synthetic_handle(self, op, params):
    if op != "monitor_frame_rgb" or params != {}:
        raise ValueError("invalid fixture request")
    return {"frame": 23, "width": 16, "height": 16, "rgb": bytes(range(256)) * 3}

native_monitor.NativeMonitor.handle = synthetic_handle
request = io.BytesIO(b'{"id":41,"op":"monitor_frame_rgb","params":{}}\n')
response = io.BytesIO()
status = native_engine.run_engine(request, response)
if status != 0:
    sys.exit(1)
sys.stdout.buffer.write(response.getvalue())
sys.stdout.buffer.flush()
"#;

const WIRE_LIMIT: usize = 2048;

struct ChildGuard(Child);

impl Drop for ChildGuard {
    fn drop(&mut self) {
        if !matches!(self.0.try_wait(), Ok(Some(_))) {
            let _ = self.0.kill();
        }
        let _ = self.0.wait();
    }
}

#[test]
fn hosted_rgb_wire_preserves_all_byte_values_and_rejects_corruption() {
    // Never launch Python in local or self-hosted test runs.
    if std::env::var("GITHUB_ACTIONS").ok().as_deref() != Some("true")
        || std::env::var("RUNNER_ENVIRONMENT").ok().as_deref() != Some("github-hosted")
    {
        return;
    }

    let python = if cfg!(windows) { "python" } else { "python3" };
    let source = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../python");
    let mut command = Command::new(python);
    command.arg("-I").arg("-B").arg("-S").arg("-c").arg(CHILD).arg(source)
        .stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000);
    }
    let mut child = ChildGuard(command.spawn().unwrap_or_else(|_| panic!("fixture launch failed")));
    let output = child.0.stdout.take().unwrap_or_else(|| panic!("fixture pipe unavailable"));
    let (sender, receiver) = mpsc::sync_channel(1);
    let reader = thread::spawn(move || {
        let mut bytes = Vec::new();
        let result = output.take((WIRE_LIMIT + 1) as u64).read_to_end(&mut bytes);
        let _ = sender.send(result.map(|_| bytes).map_err(|_| ()));
    });
    let deadline = Instant::now() + Duration::from_secs(20);
    let bytes = receiver.recv_timeout(deadline.saturating_duration_since(Instant::now()))
        .unwrap_or_else(|_| panic!("fixture read deadline"))
        .unwrap_or_else(|_| panic!("fixture read failed"));
    assert!(bytes.len() <= WIRE_LIMIT, "fixture output exceeded limit");
    while child.0.try_wait().unwrap_or_else(|_| panic!("fixture status failed")).is_none() {
        assert!(Instant::now() < deadline, "fixture exit deadline");
        thread::sleep(Duration::from_millis(10));
    }
    let status = child.0.try_wait().unwrap_or_else(|_| panic!("fixture status failed"));
    assert!(status.is_some_and(|value| value.success()), "fixture failed");
    assert!(reader.join().is_ok(), "fixture reader failed");

    const HEADER: &[u8] = b"!sp-rgb-v1 41 23 16 16 768\n";
    assert!(bytes.starts_with(HEADER) && bytes.len() == HEADER.len() + 769
        && bytes.last() == Some(&b'\n'), "invalid fixture envelope");
    let reply = crate::worker::decode_live_fixture(&bytes, 41)
        .unwrap_or_else(|| panic!("RGB reply rejected"));
    assert!(reply.id == 41, "unexpected reply id");
    assert!(matches!(reply.result, Ok(ref value)
        if *value == serde_json::json!({"frame": 23, "width": 16, "height": 16})),
        "unexpected frame metadata");
    let pixels = reply.frame_rgb.unwrap_or_else(|| panic!("missing RGB data"));
    assert!(pixels.len() == 768 && pixels.iter().enumerate()
        .all(|(index, byte)| *byte == (index % 256) as u8), "RGB order or length changed");
    assert!(crate::worker::decode_live_fixture(&bytes, 42).is_none(), "wrong id accepted");

    // Corrupt only the observed envelope; never construct a success response here.
    for header in [
        b"!sp-rgb-v1 041 23 16 16 768\n".as_slice(),
        b"!sp-rgb-v1 41 0 16 16 768\n".as_slice(),
        b"!sp-rgb-v1 41 23 961 16 768\n".as_slice(),
        b"!sp-rgb-v1 41 23 16 16 767\n".as_slice(),
        b"!sp-rgb-v2 41 23 16 16 768\n".as_slice(),
    ] {
        let mut damaged = header.to_vec();
        damaged.extend_from_slice(&bytes[HEADER.len()..]);
        assert!(crate::worker::decode_live_fixture(&damaged, 41).is_none(),
            "damaged header accepted");
    }
    assert!(crate::worker::decode_live_fixture(&bytes[..bytes.len() - 1], 41).is_none(),
        "truncated reply accepted");
}
