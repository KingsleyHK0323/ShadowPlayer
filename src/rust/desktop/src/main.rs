//! ShadowPlayer native desktop entry point.
//! OpenAI-Codex_native111_shell
//! OpenAI-Codex_native111_rgb_cross
//! OpenAI-Codex_EditorWire36
//! OpenAI-Codex_main_rules

#![cfg_attr(all(target_os = "windows", not(debug_assertions)), windows_subsystem = "windows")]

slint::include_modules!();

mod cadence;
mod devices;
mod messages;
mod monitor;
mod practice;
mod profile;
#[cfg(test)]
mod rgb_interop;
mod shell;
#[cfg(windows)]
mod windows_file_info;
mod worker;
mod workspace;
mod workspace_pages;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match args.as_slice() {
        [arg] if arg == "--self-check" || arg == "--check" => {
            if shell::self_check() {
                println!(
                    "{{\"schema\":1,\"app\":\"ShadowPlayer\",\"commit\":\"{}\",\"languages\":5,\"notice\":true,\"workspace\":true}}",
                    env!("SHADOWPLAYER_BUILD_SHA")
                );
                Ok(true)
            } else {
                Ok(false)
            }
        }
        [arg] if arg == "--smoke-test" => shell::run(true),
        [] => shell::run(false),
        _ => Ok(false),
    };
    match result {
        Ok(true) => {}
        Ok(false) => std::process::exit(1),
        Err(error) => {
            eprintln!("Desktop initialization failed: {error}");
            std::process::exit(1);
        }
    }
}
