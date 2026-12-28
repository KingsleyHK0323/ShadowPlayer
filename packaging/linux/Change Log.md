# Change Log

## 1.1.1 — Unpublished source-development candidate

- Document the intended fresh-install and recognized-version replacement scope. Use the package manager for a verified DEB or an explicitly selected, verified extracted directory. Preserve user-selected workspaces and exports. Hosted package and upgrade acceptance remain pending. <!-- OpenAI-Codex_snapshot111_docs -->


## 1.1.0 — Linux packaging candidate (unreleased)

- Bundle the native frame-grid library built offline with the hosted Rust toolchain and require the GUI self-check. <!-- OpenAI-Codex_SourceCode02 -->
- Set the Linux product label, Debian package version, and versioned artifact
  names for Snapshot v1.1.0. Keep the installer layout and executable names.
- Match the installed first-run notice and public inventory to 1.1.0. Keep the
  checksum filename and schema. Require the exact same-run artifact names
  and hashes for each inventory stage.
- Add regression checks that bind the build and inventory identities and
  reject the previous snapshot's artifact filenames. Hosted package and
  installation verification remain pending. <!-- OpenAI-Codex_Snapshot102_SC04 -->

## 1.0.1 — Linux packaging candidate (unreleased)

- Added a hosted Linux inventory that compares package-owned files with the
  Debian and portable archives across installation, launch, and removal.
  Corrected the Debian control-field check. <!-- OpenAI-Codex_LinuxPack -->
- Added the GitHub-hosted Ubuntu 24.04 x86-64 PyInstaller one-folder build for
  the ShadowPlayer and ShadowPlayerPractice executables.
- Added fixed PyPI wheel identities and SHA-256 verification before local
  --no-deps --no-index installation.
- Added the Debian package, top-level ShadowPlayer/ archive, and checksum
  generation path with a strict commit marker.
- Added offline executable self-checks, Linux Xlib source collection, and
  bundled license notices. GitHub-hosted build and installation validation
  remain pending.
- Tightened static ELF inventory so unknown dynamic-section layouts and
  malformed or repeated dependency tags fail before Debian dependency resolution.
- Added version-aware local shlibs entries, proof-based CPython extension symbol
  handling, and the explicit ctypes-loaded libxi6 runtime dependency.
- Made wheel preparation a single workflow step; build.py now verifies installed
  pins without downloading them again. Tcl/Tk notice selection records the exact
  linked runtime and requires a matching upstream or Debian copyright source.

<!-- OpenAI-Codex_linux_packaging -->
<!-- OpenAI-Codex_SourceCode04_Snap110Linux01 -->
