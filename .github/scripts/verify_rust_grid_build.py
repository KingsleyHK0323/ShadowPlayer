# OpenAI-Codex_GitHubREPOManager01
"""Build the dependency-free frame grid using the hosted runner's installed Rust."""

from __future__ import annotations

import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tomllib


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(message)


def main() -> None:
    require(len(sys.argv) == 1, "No arguments are accepted.")
    targets = {
        "Windows": ("windows", "x86_64-pc-windows-msvc", ".exe", "shadowplayer_frame_grid.dll"),
        "Linux": ("linux", "x86_64-unknown-linux-gnu", "", "libshadowplayer_frame_grid.so"),
    }
    runner_os = os.environ.get("RUNNER_OS", "")
    require(runner_os in targets, "Unsupported hosted operating system.")
    platform, target, suffix, library = targets[runner_os]
    jobs = {
        "Windows": {"build"},
        "Linux": {"linux-source-and-exchange-export", "linux-exchange-package"},
    }
    job = os.environ.get("GITHUB_JOB", "")
    require(
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
        and os.environ.get("RUNNER_ARCH") == "X64"
        and os.environ.get("GITHUB_REPOSITORY") == "KingsleyHK0323/ShadowPlayer"
        and os.environ.get("GITHUB_REF") == "refs/heads/Source_Code"
        and job in jobs[runner_os],
        "A supported GitHub-hosted source job is required.",
    )
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    require(bool(re.fullmatch(r"[1-9][0-9]*", run_id) and re.fullmatch(r"[1-9][0-9]*", attempt)),
            "Invalid hosted run identity.")
    root = Path(__file__).resolve().parents[2]
    workspace = Path(os.environ.get("GITHUB_WORKSPACE", ""))
    runner_temp = Path(os.environ.get("RUNNER_TEMP", ""))
    require(workspace.is_absolute() and workspace.resolve(strict=True) == root
            and runner_temp.is_absolute() and runner_temp.is_dir(),
            "Invalid hosted workspace or temporary directory.")
    runner_temp = runner_temp.resolve(strict=True)
    crate = root / "src/rust/frame_grid"
    manifest = crate / "Cargo.toml"
    lock = crate / "Cargo.lock"
    require(manifest.is_file() and not manifest.is_symlink() and lock.is_file() and not lock.is_symlink(),
            "The committed manifest and lockfile are required.")
    with manifest.open("rb") as stream:
        config = tomllib.load(stream)
    with lock.open("rb") as stream:
        locked = tomllib.load(stream)
    require(config.get("package", {}).get("name") == "shadowplayer_frame_grid"
            and config.get("package", {}).get("edition") == "2021"
            and config.get("lib", {}).get("crate-type") == ["cdylib"],
            "Unexpected frame grid manifest.")
    require(not any(config.get(key) for key in
                    ("dependencies", "dev-dependencies", "build-dependencies", "target", "patch", "replace", "workspace")),
            "External dependencies or additional workspaces are not permitted.")
    packages = locked.get("package", [])
    require(len(packages) == 1 and packages[0].get("name") == "shadowplayer_frame_grid"
            and not any(packages[0].get(key) for key in ("source", "checksum", "dependencies")),
            "The lockfile must contain only the local frame grid.")

    # Invoke installed toolchain binaries directly; no rustup installation is permitted.
    rustup_home = Path(os.environ.get("RUSTUP_HOME") or (Path.home() / ".rustup"))
    require(rustup_home.is_absolute() and rustup_home.is_dir(), "Installed Rust home is unavailable.")
    rustup_home = rustup_home.resolve(strict=True)
    toolchain = rustup_home / "toolchains" / f"stable-{target}"
    require(toolchain.is_dir() and not toolchain.is_symlink(), "Installed stable x64 Rust is unavailable.")
    toolchain = toolchain.resolve(strict=True)
    binaries = [toolchain / "bin" / (name + suffix) for name in ("rustc", "cargo", "rustdoc")]
    for binary in binaries:
        require(binary.is_file() and not binary.is_symlink()
                and binary.resolve(strict=True).parent == toolchain / "bin",
                "An installed Rust binary is missing or unsafe.")
    rustc, cargo, rustdoc = binaries
    cargo_home = runner_temp / f"shadowplayer-cargo-{run_id}-{attempt}-{job}"
    target_dir = crate / "target"
    require(not cargo_home.exists() and not cargo_home.is_symlink()
            and not target_dir.exists() and not target_dir.is_symlink(),
            "Rust build directories must be fresh.")
    cargo_home.mkdir(mode=0o700)
    environment = {
        key: value for key, value in os.environ.items()
        if not key.upper().startswith(("CARGO_", "RUSTUP_", "RUSTC", "RUSTDOC", "RUSTFLAGS"))
    }
    environment.update({
        "CARGO_HOME": str(cargo_home),
        "CARGO_NET_OFFLINE": "true",
        "RUSTUP_HOME": str(rustup_home),
        "RUSTUP_TOOLCHAIN": str(toolchain),
        "RUSTC": str(rustc),
        "RUSTDOC": str(rustdoc),
    })
    version = subprocess.run([str(rustc), "-vV"], cwd=root, env=environment, check=True,
                             capture_output=True, text=True, encoding="utf-8").stdout.splitlines()
    cargo_version = subprocess.run([str(cargo), "--version"], cwd=root, env=environment, check=True,
                                   capture_output=True, text=True, encoding="utf-8").stdout.strip()
    require(bool(version and re.fullmatch(r"rustc [0-9]+\.[0-9]+\.[0-9]+(?: .*)?", version[0]))
            and f"host: {target}" in version
            and bool(re.fullmatch(r"cargo [0-9]+\.[0-9]+\.[0-9]+(?: .*)?", cargo_version)),
            "The installed Rust toolchain is not stable x64 for this runner.")
    print(f"Installed {platform} toolchain: {version[0]}; {cargo_version}", flush=True)
    for command in ("test", "build"):
        subprocess.run(
            [str(cargo), command, "--manifest-path", "src/rust/frame_grid/Cargo.toml",
             "--frozen", "--offline", "--release", "--target-dir", "src/rust/frame_grid/target"],
            cwd=root, env=environment, check=True,
        )
    output = target_dir / "release" / library
    require(output.is_file() and not output.is_symlink()
            and output.resolve(strict=True).parent == target_dir.resolve(strict=True) / "release"
            and stat.S_ISREG(output.stat().st_mode) and output.stat().st_size > 0,
            "The expected native frame grid library was not produced.")
    status = subprocess.run(
        ["git", "status", "--porcelain=v1", "--untracked-files=all"],
        cwd=root, check=True, capture_output=True, text=True, encoding="utf-8",
    ).stdout
    require(not status, "The Rust build changed the source tree.")


if __name__ == "__main__":
    main()
