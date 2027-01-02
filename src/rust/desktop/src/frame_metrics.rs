//! Synthetic, bounded analysis-cost measurements for the Monitor.
//! OpenAI-Codex_native111_frame_metrics
//! OpenAI-Codex_FrameProof
//! OpenAI-Codex_main_regression
//!
//! Run the parent test with cargo test --release -- --nocapture. These numbers
//! cover JSON decoding and analysis only, excluding capture, I/O and display.

use super::*;
use std::hint::black_box;
use std::time::Instant;

const WARMUPS: usize = 3;
const SAMPLES: usize = 41;

struct Fixture {
    frame_json: String,
    json_wire: Vec<u8>,
    rgb_wire: Vec<u8>,
    previous: Vec<u8>,
    masks: Vec<Rect>,
    size: (u32, u32),
}

fn hex_rgb(rgb: &[u8]) -> String {
    const DIGITS: &[u8; 16] = b"0123456789abcdef";
    let mut hex = String::with_capacity(rgb.len() * 2);
    for &byte in rgb {
        hex.push(DIGITS[(byte >> 4) as usize] as char);
        hex.push(DIGITS[(byte & 15) as usize] as char);
    }
    hex
}

// This is the result object consumed by Request::Frame, not an image file.
fn frame_json(width: u32, height: u32, frame: u64, rgb: &[u8]) -> String {
    serde_json::json!({
        "width": width, "height": height, "frame": frame, "rgb": hex_rgb(rgb)
    }).to_string()
}

fn decode_analyze(
    input: &str, masks: &[Rect], previous: Option<&[u8]>, due: Due,
) -> Option<Analysis> {
    let value: Value = serde_json::from_str(input).ok()?;
    analyze_value(&value, masks, previous, due)
}

fn analyze_value(
    value: &Value, masks: &[Rect], previous: Option<&[u8]>, due: Due,
) -> Option<Analysis> {
    let width = u32::try_from(value.get("width")?.as_u64()?).ok()?;
    let height = u32::try_from(value.get("height")?.as_u64()?).ok()?;
    if value.get("frame")?.as_u64()? == 0 { return None; }
    analyze(value.get("rgb")?.as_str()?, width, height, (width, height),
        masks, previous, due)
}

// The JSON arm decodes a complete synthetic envelope. The RGB arm uses the
// production live-frame parser and transfers ownership to the production analyzer.
fn decode_json_wire(
    input: &[u8], masks: &[Rect], previous: Option<&[u8]>, due: Due,
) -> Option<Analysis> {
    let envelope: Value = serde_json::from_slice(input).ok()?;
    if envelope.get("id")?.as_u64()? != 1 || !envelope.get("ok")?.as_bool()? {
        return None;
    }
    analyze_value(envelope.get("result")?, masks, previous, due)
}

fn decode_rgb_wire(
    input: &[u8], masks: &[Rect], previous: Option<&[u8]>, due: Due,
) -> Option<Analysis> {
    let reply = crate::worker::decode_live_fixture(input, 1)?;
    if reply.id != 1 { return None; }
    let metadata = reply.result.ok()?;
    if metadata.as_object()?.len() != 3 { return None; }
    let frame = metadata.get("frame")?.as_u64()?;
    if frame == 0 || frame > (1u64 << 53) - 1 { return None; }
    let width = u32::try_from(metadata.get("width")?.as_u64()?).ok()?;
    let height = u32::try_from(metadata.get("height")?.as_u64()?).ok()?;
    analyze_rgb(reply.frame_rgb?, width, height, (width, height), masks, previous, due)
}

fn fixture(width: u32, height: u32, mask_count: usize) -> Fixture {
    assert!(matches!(mask_count, 0 | 64));
    let mut before = Vec::with_capacity((width * height * 3) as usize);
    let mut after = Vec::with_capacity((width * height * 3) as usize);
    for y in 0..height {
        for x in 0..width {
            let red = ((x * 3 + y * 5) % 128) as u8;
            let green = ((x + y * 7) % 256) as u8;
            let blue = ((x * 11 + y) % 256) as u8;
            before.extend_from_slice(&[red, green, blue]);
            // Exactly every fourth column changes, by 128 in the red channel.
            after.extend_from_slice(&[if x % 4 == 0 { red + 128 } else { red }, green, blue]);
        }
    }
    // Distinct, in-bounds rectangles in an 8 by 8 layout. All dimensions used
    // here leave room for the 3 by 2 rectangles inside each tile.
    let mut masks = Vec::with_capacity(mask_count);
    if mask_count == 64 {
        for row in 0..8 {
            for col in 0..8 {
                masks.push(Rect { x: col * (width / 8) + 2, y: row * (height / 8) + 2, w: 3, h: 2 });
            }
        }
    }
    assert!(masks.iter().all(|r| r.valid(width, height)));
    let initial_json = frame_json(width, height, 1, &before);
    let initial = decode_analyze(&initial_json, &masks, None, Due { key: true, full: true })
        .expect("valid synthetic previous frame");
    assert!(!initial.compared);
    // Both wire fixtures contain the same already-masked RGB as the live producer.
    let mut wire_rgb = after.clone();
    for r in &masks {
        for y in r.y..r.y + r.h {
            let start = ((y * width + r.x) * 3) as usize;
            let end = start + (r.w * 3) as usize;
            wire_rgb[start..end].fill(0);
        }
    }
    let json_result = frame_json(width, height, 2, &wire_rgb);
    let json_wire = format!("{{\"id\":1,\"ok\":true,\"result\":{json_result}}}\n").into_bytes();
    let mut rgb_wire = format!("!sp-rgb-v1 1 2 {width} {height} {}\n", wire_rgb.len()).into_bytes();
    rgb_wire.extend_from_slice(&wire_rgb);
    rgb_wire.push(b'\n');
    Fixture {
        frame_json: frame_json(width, height, 2, &after), json_wire, rgb_wire,
        previous: initial.rgb.as_ref().clone(), masks, size: (width, height),
    }
}

fn is_masked(x: u32, y: u32, masks: &[Rect]) -> bool {
    masks.iter().any(|r| x >= r.x && x < r.x + r.w && y >= r.y && y < r.y + r.h)
}

fn check_fixture(f: &Fixture, due: Due) {
    let (width, height) = f.size;
    let result = decode_analyze(&f.frame_json, &f.masks, Some(&f.previous), due)
        .expect("valid synthetic frame");
    assert!(result.compared);
    assert_eq!(result.rgb.len(), (width * height * 3) as usize);
    assert_eq!(f.previous.len(), result.rgb.len());
    let mut expected_key = Cell::default();
    let mut expected_full = Cell::default();
    // Build the grid oracle from explicit half-open cell boundaries.
    let cols = width.min(8);
    let rows = height.min(6);
    let x_cells: Vec<usize> = (0..width)
        .map(|x| (0..cols).find(|c| x < (c + 1) * width / cols).unwrap() as usize).collect();
    let y_cells: Vec<usize> = (0..height)
        .map(|y| (0..rows).find(|r| y < (r + 1) * height / rows).unwrap() as usize).collect();
    let mut expected_grid = vec![Cell::default(); (cols * rows) as usize];
    for y in 0..height {
        for x in 0..width {
            if is_masked(x, y, &f.masks) {
                let i = ((y * width + x) * 3) as usize;
                assert!(result.rgb[i..i + 3].iter().all(|&v| v == 0));
                assert!(f.previous[i..i + 3].iter().all(|&v| v == 0));
                continue;
            }
            let i = ((y * width + x) * 3) as usize;
            let red = ((x * 3 + y * 5) % 128) as u8;
            let green = ((x + y * 7) % 256) as u8;
            let blue = ((x * 11 + y) % 256) as u8;
            assert_eq!(&f.previous[i..i + 3], &[red, green, blue]);
            assert_eq!(&result.rgb[i..i + 3], &[if x % 4 == 0 { red + 128 } else { red }, green, blue]);
            let changed = if x % 4 == 0 { 1u64 } else { 0u64 };
            let cell = Cell { pixels: 1, changed, intensity: changed * 128 };
            let expected_cell = &mut expected_grid[y_cells[y as usize] * cols as usize + x_cells[x as usize]];
            expected_cell.pixels += cell.pixels;
            expected_cell.changed += cell.changed;
            expected_cell.intensity += cell.intensity;
            expected_full.pixels += cell.pixels;
            expected_full.changed += cell.changed;
            expected_full.intensity += cell.intensity;
            if x >= width / 4 && x < width - width / 4
                && y >= height / 4 && y < height - height / 4
            {
                expected_key.pixels += cell.pixels;
                expected_key.changed += cell.changed;
                expected_key.intensity += cell.intensity;
            }
        }
    }
    assert_eq!(result.key, expected_key);
    if due.full {
        let grid = result.grid.as_ref().expect("full grid");
        assert_eq!(grid.len(), (width.min(8) * height.min(6)) as usize);
        assert_eq!(grid.as_slice(), expected_grid.as_slice());
        let total = grid.iter().fold(Cell::default(), |a, c| Cell {
            pixels: a.pixels + c.pixels, changed: a.changed + c.changed,
            intensity: a.intensity + c.intensity,
        });
        assert_eq!(total, expected_full);
    } else {
        assert!(result.grid.is_none());
    }
}

fn consume(result: Analysis) -> u64 {
    // Consume the RGB output and all summary cells without printing pixels.
    black_box(&result.rgb);
    let mut sum = result.key.pixels + result.key.changed + result.key.intensity
        + (if result.compared { 1u64 } else { 0u64 });
    if let Some(grid) = &result.grid {
        for cell in grid {
            sum = sum.wrapping_add(cell.pixels).wrapping_add(cell.changed).wrapping_add(cell.intensity);
        }
    }
    black_box(sum)
}

fn run_once(f: &Fixture, due: Due) -> u64 {
    let result = decode_analyze(black_box(f.frame_json.as_str()), black_box(f.masks.as_slice()),
        Some(black_box(f.previous.as_slice())), black_box(due)).expect("valid synthetic frame");
    consume(result)
}

fn assert_analysis_equal(left: &Analysis, right: &Analysis) {
    assert_eq!(left.rgb.as_slice(), right.rgb.as_slice());
    assert_eq!(left.key, right.key);
    assert_eq!(left.grid, right.grid);
    assert_eq!(left.compared, right.compared);
}

fn run_rgb_once(f: &Fixture, due: Due) -> u64 {
    let result = decode_rgb_wire(black_box(f.rgb_wire.as_slice()), black_box(f.masks.as_slice()),
        Some(black_box(f.previous.as_slice())), black_box(due)).expect("valid synthetic RGB frame");
    consume(result)
}

fn measure_wire(f: &Fixture, due: Due, mask_count: usize, full: bool) {
    let original = decode_analyze(&f.frame_json, &f.masks, Some(&f.previous), due).unwrap();
    let json = decode_json_wire(&f.json_wire, &f.masks, Some(&f.previous), due).unwrap();
    let rgb = decode_rgb_wire(&f.rgb_wire, &f.masks, Some(&f.previous), due).unwrap();
    assert_analysis_equal(&original, &json);
    assert_analysis_equal(&original, &rgb);
    drop((original, json, rgb));
    let payload_bytes = (f.size.0 * f.size.1 * 3) as usize;
    let wire_bytes = f.rgb_wire.len();
    assert!(wire_bytes > payload_bytes && wire_bytes <= payload_bytes + 82);
    for _ in 0..WARMUPS {
        black_box(run_rgb_once(f, due));
    }
    let mut ns = Vec::with_capacity(SAMPLES);
    for _ in 0..SAMPLES {
        let start = Instant::now();
        let consumed = run_rgb_once(f, due);
        let elapsed = start.elapsed().as_nanos();
        black_box(consumed);
        ns.push(elapsed);
    }
    ns.sort_unstable();
    println!("rgb-frame {}x{} masks={} mode={} warmup={} samples={} wire_bytes={} p50_ns={} p95_ns={} max_ns={}",
        f.size.0, f.size.1, mask_count, if full { "key+full" } else { "key-only" },
        WARMUPS, SAMPLES, wire_bytes, percentile(&ns, 50), percentile(&ns, 95), ns[SAMPLES - 1]);
}

// Nearest-rank percentiles, with integer nanoseconds throughout.
fn percentile(sorted: &[u128], percent: usize) -> u128 {
    sorted[(sorted.len() * percent + 99) / 100 - 1]
}

#[test]
fn synthetic_analysis_cost() {
    let valid = r#"{"width":1,"height":1,"frame":1,"rgb":"101010"}"#;
    let key = Due { key: true, full: false };
    assert!(decode_analyze(valid, &[], None, key).is_some());
    assert!(decode_analyze("{", &[], None, key).is_none());
    assert!(decode_analyze(r#"{"width":1,"height":1,"frame":0,"rgb":"101010"}"#, &[], None, key).is_none());
    assert!(decode_analyze(r#"{"width":1,"height":1,"frame":1,"rgb":"10"}"#, &[], None, key).is_none());
    assert!(decode_analyze(r#"{"width":1,"height":1,"frame":1,"rgb":"gg1010"}"#, &[], None, key).is_none());
    assert!(decode_analyze(r#"{"width":961,"height":1,"frame":1,"rgb":""}"#, &[], None, key).is_none());
    assert!(decode_analyze(r#"{"width":0,"height":1,"frame":1,"rgb":""}"#, &[], None, key).is_none());
    assert!(decode_analyze(r#"{"width":1,"height":541,"frame":1,"rgb":""}"#, &[], None, key).is_none());
    assert!(decode_analyze(r#"{"width":1,"height":0,"frame":1,"rgb":""}"#, &[], None, key).is_none());
    let invalid = Rect { x: 1, y: 0, w: 1, h: 1 };
    assert!(decode_analyze(valid, &[invalid], None, key).is_none());
    let one = Rect { x: 0, y: 0, w: 1, h: 1 };
    assert!(decode_analyze(valid, &[one; 65], None, key).is_none());
    let wrong_previous = decode_analyze(valid, &[], Some(&[0, 0]), key).unwrap();
    assert!(!wrong_previous.compared);

    // OpenAI-Codex_FrameProof: Binary payloads may contain LF and arbitrary bytes.
    let valid_rgb = b"!sp-rgb-v1 1 2 1 1 3\n\x00\n\xff\n";
    let decoded = crate::worker::decode_live_fixture(valid_rgb, 1).unwrap();
    assert_eq!(decoded.id, 1);
    assert_eq!(decoded.result.unwrap(), json!({"frame": 2, "width": 1, "height": 1}));
    assert_eq!(decoded.frame_rgb.as_deref(), Some(&[0, 10, 255][..]));
    assert!(crate::worker::decode_live_fixture(valid_rgb, 2).is_none());
    for invalid_rgb in [
        &b"!sp-rgb-v1 01 2 1 1 3\nabc\n"[..],
        &b"!sp-rgb-v1 1 2 1 1 2\nabc\n"[..],
        &b"!sp-rgb-v1 1 2 1 1 3\nabc"[..],
        &b"!sp-rgb-v1 1 2 961 1 2883\nabc\n"[..],
        &b"!sp-rgb-v1 1 2 1 1 3\nabc\nextra"[..],
    ] {
        assert!(crate::worker::decode_live_fixture(invalid_rgb, 1).is_none());
    }
    println!("In-memory synthetic decode and analysis only; excludes capture, pipe I/O and display; no measured FPS");
    for (width, height) in [(320, 180), (960, 540)] {
        for mask_count in [0, 64] {
            let f = fixture(width, height, mask_count);
            for full in [false, true] {
                let due = Due { key: true, full };
                check_fixture(&f, due);
                for _ in 0..WARMUPS {
                    black_box(run_once(&f, due));
                }
                let mut ns = Vec::with_capacity(SAMPLES);
                let mut checksum = 0u64;
                for _ in 0..SAMPLES {
                    let start = Instant::now();
                    let consumed = run_once(&f, due);
                    let elapsed = start.elapsed().as_nanos();
                    checksum = checksum.wrapping_add(consumed);
                    ns.push(elapsed);
                }
                black_box(checksum);
                ns.sort_unstable();
                println!("synthetic {}x{} masks={} mode={} warmup={} samples={} p50_ns={} p95_ns={} max_ns={}",
                    width, height, mask_count, if full { "key+full" } else { "key-only" },
                    WARMUPS, SAMPLES, percentile(&ns, 50), percentile(&ns, 95), ns[SAMPLES - 1]);
            }
        }
    }
    // OpenAI-Codex_FrameProof: Emit raw measurements after the eight JSON rows.
    for (width, height) in [(320, 180), (960, 540)] {
        for mask_count in [0, 64] {
            let f = fixture(width, height, mask_count);
            for full in [false, true] {
                measure_wire(&f, Due { key: true, full }, mask_count, full);
            }
        }
    }
}
