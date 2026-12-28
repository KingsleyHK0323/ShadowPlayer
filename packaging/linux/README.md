# ShadowPlayer — Linux x86-64 Packaging

Snapshot 1.1.1 is an unpublished source-development candidate. The published Snapshot 1.1.0 remains the available release. The 1.1.0 artifact and inventory details below are historical baseline references until the candidate interfaces and hosted checks are confirmed.

For the candidate, use dpkg through the package manager for the verified DEB, or explicitly select and verify the extracted tar.gz directory. Do not scan drives or remove unrelated installations or user files. Back up workspaces and exports before installation. No automatic backup is created by successful cleanup. <!-- OpenAI-Codex_snapshot111_docs -->

## Snapshot 1.1.1 candidate payload

The unpublished candidate stages the native Rust and Slint desktop as ShadowPlayer, the local Python engine as ShadowPlayerEngine, and the Practice helper as ShadowPlayerPractice. The desktop starts the fixed sibling engine on demand through local pipes. It does not launch the former Tk interface. The generated native notices are staged at ThirdPartyNotices/shadowplayer-native-notices.txt.

The hosted build requires the native desktop and notice inputs and their SHA-256 values before staging. Its intended artifacts are ShadowPlayer_1.1.1_amd64.deb, ShadowPlayer_1.1.1_linux-x86_64.tar.gz and SHA256SUMS-linux-x86_64.txt. The existing 1.1.0 payload descriptions below are historical. Hosted package, self-check, installed startup and removal evidence is still required for 1.1.1. No physical-device or external-game acceptance is implied. <!-- OpenAI-Codex_native111_packdocs -->

## Hosted build

The hosted build uses the runner's preinstalled Rust toolchain to compile the dependency-free frame-grid library offline before bundling. The bundle requires its native self-check; end users do not need Rust. <!-- OpenAI-Codex_SourceCode02 -->

The build accepts only GitHub-hosted Ubuntu 24.04 x86-64 with CPython 3.14.11
inside a fresh virtual environment. Its command is:

    python packaging/linux/build.py --commit <40-lowercase-sha> --output <new-dist-dir>

The commit must equal GITHUB_SHA. The output must be a new direct child of
RUNNER_TEMP; a failed run may leave that new directory partially populated,
so a retry uses a different output name.

dependencies.py uses fixed project, version, wheel filename, and SHA-256
values. It reads the exact release metadata from pypi.org, accepts artifact
URLs only at files.pythonhosted.org, rejects redirects, and checks both the
metadata digest and the downloaded wheel bytes. Installation uses verified
local wheel paths with --no-deps --no-index --only-binary=:all:. The build
versions match the Windows bundle where applicable: PyInstaller 6.22.3,
Pillow 13.0.0, setuptools 82.0.1, altgraph 0.17.5,
pyinstaller-hooks-contrib 2026.9, and packaging 26.0. Linux-only runtime
dependencies are python-xlib 0.33 and six 1.17.0.

The Ubuntu job creates a fresh virtual environment and runs dependencies.py
once before the build command. build.py only verifies that the pinned
distributions are installed at their exact versions; it does not download or
install a second copy. The Ubuntu runner must provide dpkg-deb, dpkg-query,
dpkg-shlibdeps, ldd, binutils, and the X11/Tk build and hosted test libraries.
Xvfb and openbox are hosted test tools, not application dependencies. The
application does not require a system Python interpreter.

Debian Depends is generated from every bundled ELF file by dpkg-shlibdeps.
Versioned bundled SONAMEs are recorded in Debian shlibs form as library name
plus numeric ABI version and the shadowplayer package. A bundled SONAME with
only a .so suffix uses ABI version 0 in that local-only mapping. Such mappings
are emitted only for SONAMEs observed in the payload and shadowplayer is
excluded from Depends, so a missing system package is never claimed as a
bundled library. Unknown SONAME layouts, unresolved external libraries, and
unproven symbol warnings stop packaging. A narrowly matched unresolved Python
API warning is accepted only when readelf confirms that the source ELF is a
Python extension, the symbol is undefined there, and the bundled libpython
exports the same symbol. The ctypes-loaded Linux X Input dependency is listed
explicitly as libxi6. Other system dependencies must be resolved from the
actual bundle. The exact runtime dependency list remains unverified until a
hosted build resolves the packaged bundle and Linux QA launches it.

The PyInstaller one-folder output contains ShadowPlayer and
ShadowPlayerPractice beside one _internal directory. The GUI entry launches
the existing shadowplayer_worker.app.scope_preview.main([]). The practice
entry accepts only the existing --practice-child protocol. Both binaries
support --check and --self-check. A successful self-check prints exactly
one JSON line and exits 0; a failed check exits 2. The GUI JSON fields are
schema, app, commit, languages, notice, and workspace. The practice JSON
fields are schema, app, commit, and child. The embedded marker is
40 lowercase hexadecimal characters plus a line feed and must match the
requested GitHub revision.

The GUI self-check validates the bundled runtime, icon, five language
catalogue, license notices, and workspace API. The workspace check uses one
new temporary directory and a synthetic JSON document, verifies a contained
read and rejects an outside path, then lets the temporary directory clean up.
It does not open a window or inspect user files. The practice check validates
the sibling executable, Pillow, Xlib, marker, and fixed child entry without
starting the practice window.

Tcl/Tk notice selection follows the runtime linked by setup-python's
_tkinter module. Upstream license.terms files are preferred only when their
runtime source matches the linked library and package version. If those files
are absent, the build accepts the copyright notice from the exact matching
Ubuntu libtcl or libtk package version. The notice index records the runtime
versions and selected notice sources. A missing or mismatched full notice
stops packaging.

## Python-Xlib source and notices

PyInstaller's hook-Xlib.py keeps python-xlib source at
_internal/Xlib/. rthook_xlib.py removes relative, current-directory, and
external sys.path entries before application imports. The self-check verifies
that the loaded Xlib package comes from this bundled directory. It is not
loaded from the working directory or user PYTHONPATH.

The exact python-xlib 0.33 wheel is pinned to SHA-256
c3534038d42e0df2f1392a1b30a15a4ff5fdc2b86cfa94f072bf11b10a164398. Its
GNU LGPL 2.1-or-later license and upstream notices are preserved in
ThirdPartyNotices/; its package code remains replaceable in the installed
_internal/Xlib/ directory. The exact six 1.17.0 wheel is pinned to SHA-256
4721f391ed90541fddacab5acf947aa0d3dc7d27b2e1e8eda2be8970586c3274 and its
MIT notice is retained. The notice index lists the other pinned build wheels
and preserves their original license files. This is package attribution and
provenance information, not a legal compliance certification.

## Artifacts

On success, the new distribution directory contains exactly:

- ShadowPlayer_1.1.0_amd64.deb
- ShadowPlayer_1.1.0_linux-x86_64.tar.gz
- SHA256SUMS-linux-x86_64.txt

The .deb installs the one-folder payload directly at /opt/shadowplayer:
the GUI binary is /opt/shadowplayer/ShadowPlayer, the practice binary is
/opt/shadowplayer/ShadowPlayerPractice, and _internal is their sibling.
/usr/bin/shadowplayer links to the GUI binary. The package also adds a desktop
entry and project license under /usr/share. It has no maintainer scripts that
remove user data. Package removal is limited to package-owned files.

The .tar.gz has a ShadowPlayer/ top-level directory with the same relative
runtime, license, and notice payload as /opt/shadowplayer. It contains no
desktop entry or system launcher with installation-specific paths. It can be
extracted and started with ./ShadowPlayer/ShadowPlayer from its parent
directory.

The checksum file uses the standard two-space sha256sum format, with the
.deb first and the archive second. It lists only those two artifacts, not
itself.

## Hosted exchange and installed inventory

The Linux and Windows exchange checks use seven synthetic files in each
direction. The receipt binds the six data files to their hashes and the
checked-out source revision. Run the exchange only in the hosted workflow
context. It does not contain a user's learning files.

The pending hosted launch check runs the installed Debian and portable archive
executables on a dedicated X11 display. It cancels the first-run notice in one
isolated profile and checks that no decision was saved. A separate synthetic
returning-user profile starts with automatic update checks disabled. The check
requires visible Tk content in the owned main window, verifies that the content
responds to resizing, and requests a normal close. It then verifies that the
synthetic settings and learning fixture are unchanged. Each successful installed
launch check prints `LINUX_INSTALLED_HOME_OK`. <!-- OpenAI-Codex_SourceCode04 -->

After all checks succeed, INSTALLED_HOME_IDLE_SAMPLE reports elapsed time,
the change in cumulative user and kernel CPU milliseconds, and resident bytes
at both ends of a roughly three-second idle interval on the same direct child.
Missing or reversed measurements are unavailable. This short sample does not
measure long-term resource use, game performance or whole-system load.
<!-- OpenAI-Codex_SourceCode02 -->


After all checks succeed, `INSTALLED_HOME_SAMPLE` reports startup and normal
close durations in milliseconds, plus the verified direct child's resident
bytes and cumulative user and kernel CPU milliseconds at the first stable home
layout. Startup begins immediately before launch; close runs from the close
request until the direct child exits. An unverified measurement is reported as
`unavailable`. This hosted synthetic sample does not measure game frame rates,
whole-system CPU load, or real user experience. <!-- OpenAI-Codex_SourceCode04 -->

The Linux package job records only package-owned paths for the Debian
package and portable archive. It compares installed and launched files with
the archive contents and checks removal. The inventory contains relative
package paths, file sizes and SHA-256 hashes, or permitted link targets.
It excludes home directories and user files.

The hosted `INSTALL_PAYLOAD_SAMPLE` reports compressed package bytes, regular-file
count and logical bytes from the verified inventory. It excludes external
dependencies and system caches and does not measure physical disk usage.
`INSTALL_DURATION_SAMPLE` distinguishes `apt-get` installation from tar extraction
of the available package. Neither sample measures network download time. <!-- OpenAI-Codex_SourceCode04 -->

The workflow calls `packaging/linux/inventory.py record` with `--kind`,
`--stage`, `--dist` and `--work`. The tar removal step also supplies
`--extract-root`. The `assemble` command takes `--dist`, `--work` and
`--output` and writes a new `installed-linux.json` in the work directory.
The hosted job must provide the exact run and attempt paths and source SHA.
The inventory keeps schema version 1 and records product version `1.1.0`,
architecture `x86_64`, and the commit. It binds both exact artifact names
and their SHA-256 values to the before, installed, launched, and removed
stages. The Debian inventory starts with a clean installation baseline.

<!-- OpenAI-Codex_LinuxPack -->

## Validation status

No Linux build, self-check, test, package installation, removal, or runtime
launch was executed while authoring this candidate. GitHub-hosted validation
must still confirm wheel selection and hashes, PyInstaller collection of
Tcl/Tk and the replaceable Xlib source, generated ELF dependencies, exact
artifact paths and checksums, both JSON self-checks, and fresh install/removal
without touching user data.

<!-- OpenAI-Codex_linux_packaging -->
<!-- OpenAI-Codex_Snapshot102_SC04 -->
<!-- OpenAI-Codex_SourceCode04_Snap110Linux01 -->
