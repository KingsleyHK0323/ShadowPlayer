//! Compile the desktop UI and embed the validated source revision.
//! OpenAI-Codex_native111_shell
//! OpenAI-Codex_SceneCueDecodeZ

use std::path::{Path, PathBuf};

fn sdk_resource_compiler() -> PathBuf {
    let program_files = std::env::var_os("ProgramFiles(x86)")
        .expect("Windows SDK lookup requires ProgramFiles(x86)");
    let bin = PathBuf::from(program_files).join("Windows Kits").join("10").join("bin");
    std::fs::read_dir(&bin)
        .expect("Windows SDK bin directory is required")
        .filter_map(Result::ok)
        .filter_map(|entry| {
            let name = entry.file_name().into_string().ok()?;
            let parts = name.split('.').map(str::parse::<u32>)
                .collect::<Result<Vec<_>, _>>().ok()?;
            let version: [u32; 4] = parts.try_into().ok()?;
            let rc = entry.path().join("x64").join("rc.exe");
            (version[0] == 10 && version[1] == 0 && rc.is_file()).then_some((version, rc))
        })
        .max_by_key(|(version, _)| *version)
        .map(|(_, rc)| rc)
        .expect("A versioned Windows 10/11 SDK x64 rc.exe is required")
}

fn compile_windows_resources() {
    let desktop = PathBuf::from(std::env::var_os("CARGO_MANIFEST_DIR")
        .expect("Cargo manifest directory is required"));
    let root = desktop.ancestors().nth(3).expect("Desktop must be under src/rust/desktop")
        .canonicalize().expect("Repository root is unavailable");
    let relative_icon = Path::new("src/python/shadowplayer_worker/assets/shadowplayer-app-icon.ico");
    let icon = root.join(relative_icon);
    let resolved = icon.canonicalize().expect("The ShadowPlayer application icon is required");
    assert_eq!(resolved, root.join(relative_icon), "Icon must be inside the repository at its fixed path");

    let resources = desktop.join("windows");
    let rc_source = resources.join("desktop.rc");
    let manifest = resources.join("desktop.manifest");
    for path in [&rc_source, &manifest, &icon] {
        println!("cargo:rerun-if-changed={}", path.display());
    }
    println!("cargo:rerun-if-env-changed=ProgramFiles(x86)");
    let out = PathBuf::from(std::env::var_os("OUT_DIR").expect("Cargo output directory is required"));
    std::fs::copy(&rc_source, out.join("desktop.rc")).expect("Copy resource script");
    std::fs::copy(&manifest, out.join("desktop.manifest")).expect("Copy application manifest");
    std::fs::copy(&resolved, out.join("shadowplayer-app-icon.ico")).expect("Copy application icon");
    let header = std::fs::read(&resolved).expect("Read application icon");
    assert!(header.len() >= 6 && header[..4] == [0, 0, 1, 0] && header[4..6] != [0, 0],
        "Invalid application icon");

    let status = std::process::Command::new(sdk_resource_compiler())
        .current_dir(&out)
        .args(["/nologo", "/fo", "desktop.res", "desktop.rc"])
        .status().expect("Start Windows SDK resource compiler");
    assert!(status.success() && out.join("desktop.res").is_file(), "Compile Windows resources");
    println!("cargo:rustc-link-arg={}", out.join("desktop.res").display());
    // The resource script already embeds the application manifest.
    println!("cargo:rustc-link-arg=/MANIFEST:NO");
}

// Child::main_thread_handle is stable from Rust 1.100. Older Windows builds
// retain the application UI but reject video subprocesses before launch.
fn supports_suspended_child(version: &str) -> bool {
    let Some(token) = version.strip_prefix("rustc ").and_then(|s| s.split_whitespace().next()) else {
        return false;
    };
    let parts: Vec<_> = token.split('.').collect();
    if parts.len() != 3 || parts.iter().any(|p| p.is_empty() || !p.bytes().all(|b| b.is_ascii_digit())) {
        return false;
    }
    let (Ok(major), Ok(minor), Ok(_patch)) = (parts[0].parse::<u32>(), parts[1].parse::<u32>(), parts[2].parse::<u32>()) else {
        return false;
    };
    (major, minor) >= (1, 100)
}

fn configure_video_process_limit() {
    println!("cargo:rustc-check-cfg=cfg(shadowplayer_suspended_child)");
    println!("cargo:rerun-if-env-changed=RUSTC");
    if std::env::var("CARGO_CFG_TARGET_OS").ok().as_deref() != Some("windows") { return; }
    let supported = std::env::var_os("RUSTC")
        .and_then(|rustc| std::process::Command::new(rustc).arg("--version").output().ok())
        .filter(|output| output.status.success())
        .and_then(|output| String::from_utf8(output.stdout).ok())
        .is_some_and(|version| supports_suspended_child(&version));
    if supported {
        println!("cargo:rustc-cfg=shadowplayer_suspended_child");
    } else {
        println!("cargo:warning=Windows video decoding requires stable Rust 1.100 or newer");
    }
}

fn main() {
    configure_video_process_limit();
    println!("cargo:rerun-if-changed=ui");
    println!("cargo:rerun-if-env-changed=GITHUB_SHA");
    let sha = match std::env::var("GITHUB_SHA") {
        Ok(value) => {
            assert!(
                value.len() == 40 && value.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b)),
                "GITHUB_SHA must be a lowercase 40-character commit"
            );
            value
        }
        Err(std::env::VarError::NotPresent) => "unverified".to_owned(),
        Err(_) => panic!("GITHUB_SHA is not valid Unicode"),
    };
    println!("cargo:rustc-env=SHADOWPLAYER_BUILD_SHA={sha}");
    if std::env::var("CARGO_CFG_TARGET_OS").ok().as_deref() == Some("windows")
        && std::env::var("CARGO_CFG_TARGET_ENV").ok().as_deref() == Some("msvc")
    {
        compile_windows_resources();
    }
    slint_build::compile("ui/main.slint").expect("compile desktop UI");
}
