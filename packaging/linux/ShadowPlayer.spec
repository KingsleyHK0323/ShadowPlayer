# PyInstaller engine and practice bundle for Linux x86-64 Snapshot v1.1.1.
# OpenAI-Codex_linux_packaging
# Signature: OpenAI-Codex_Snapshot102_SC04
# OpenAI-Codex_SourceCode03

from pathlib import Path
import os
import re
import struct
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules


spec_dir = Path(SPECPATH).resolve()
source_root = spec_dir.parents[1]
python_root = source_root / "src" / "python"
package_root = python_root / "shadowplayer_worker"
native_library = source_root / "src" / "rust" / "frame_grid" / "target" / "release" / "libshadowplayer_frame_grid.so"
if (not native_library.is_file() or native_library.is_symlink()
        or bool(getattr(native_library.lstat(), "st_file_attributes", 0) & 0x400)):
    raise SystemExit("The release frame grid library is unavailable.")
gui_entry = spec_dir / "entry_gui.py"
practice_entry = spec_dir / "entry_practice.py"
xlib_hook = spec_dir / "hook-Xlib.py"
runtime_hook = spec_dir / "rthook_xlib.py"
icon_png = package_root / "assets" / "shadowplayer-app-icon.png"
public_commit = os.environ.get("SHADOWPLAYER_BUILD_COMMIT")
commit_marker_value = os.environ.get("SHADOWPLAYER_BUILD_COMMIT_FILE")

if (sys.platform != "linux" or struct.calcsize("P") != 8
        or tuple(sys.version_info[:3]) != (3, 14, 11)):
    raise SystemExit("The Linux bundle requires 64-bit CPython 3.14.11.")
if not isinstance(public_commit, str) or re.fullmatch(r"[0-9a-f]{40}", public_commit) is None:
    raise SystemExit("The public GitHub build identity is invalid.")
if not commit_marker_value:
    raise SystemExit("The staged public build identity is unavailable.")
commit_marker = Path(commit_marker_value)
try:
    commit_contents = commit_marker.read_bytes()
except OSError:
    raise SystemExit("The staged public build identity is unavailable.") from None
if commit_contents != public_commit.encode("ascii") + b"\n":
    raise SystemExit("The staged public build identity differs from the triggering revision.")

for required_path in (
    gui_entry, practice_entry, xlib_hook, runtime_hook, icon_png,
):
    if not required_path.is_file() or required_path.is_symlink():
        raise SystemExit("A required Linux bundle input is unavailable.")

sys.path.insert(0, str(python_root))
pil_datas, pil_binaries, pil_hiddenimports = collect_all("PIL")
package_hiddenimports = collect_submodules("shadowplayer_worker")
xlib_hiddenimports = collect_submodules("Xlib")
tk_hiddenimports = [
    "_tkinter",
    "tkinter",
    "tkinter.filedialog",
    "tkinter.font",
    "tkinter.messagebox",
    "tkinter.simpledialog",
    "tkinter.ttk",
    "six",
]
all_hiddenimports = sorted(set(
    package_hiddenimports + xlib_hiddenimports + pil_hiddenimports + tk_hiddenimports
    + [f"shadowplayer_worker.app.{name}" for name in (
        "native_engine", "native_profile", "native_workspace", "native_monitor",
        "native_devices", "native_update", "native_visual", "upgrade_reset",  # OpenAI-Codex_VisualRoute
    )]
))
package_datas = [
    (str(icon_png), "shadowplayer_worker/assets"),
    (str(commit_marker), "shadowplayer_worker/assets"),
]


def merge_toc(*toc_lists):
    merged = {}
    for toc in toc_lists:
        for entry in toc:
            destination = str(entry[0]).replace("\\", "/")
            key = destination.casefold()
            previous = merged.get(key)
            if previous is not None and previous != entry:
                raise SystemExit("The Linux bundle contains a conflicting runtime file.")
            merged[key] = entry
    return list(merged.values())


gui_analysis = Analysis(
    [str(gui_entry)],
    pathex=[str(python_root)],
    binaries=pil_binaries + [(str(native_library), "shadowplayer_native")],
    datas=pil_datas + package_datas,
    hiddenimports=all_hiddenimports,
    hookspath=[str(spec_dir)],
    hooksconfig={},
    runtime_hooks=[str(runtime_hook)],
    excludes=[],
    noarchive=False,
    optimize=0,
)
practice_analysis = Analysis(
    [str(practice_entry)],
    pathex=[str(python_root)],
    binaries=pil_binaries,
    datas=pil_datas + package_datas,
    hiddenimports=all_hiddenimports,
    hookspath=[str(spec_dir)],
    hooksconfig={},
    runtime_hooks=[str(runtime_hook)],
    excludes=[],
    noarchive=False,
    optimize=0,
)

gui_pyz = PYZ(gui_analysis.pure)
practice_pyz = PYZ(practice_analysis.pure)
gui_executable = EXE(
    gui_pyz,
    gui_analysis.scripts,
    [],
    exclude_binaries=True,
    name="ShadowPlayerEngine",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)
practice_executable = EXE(
    practice_pyz,
    practice_analysis.scripts,
    [],
    exclude_binaries=True,
    name="ShadowPlayerPractice",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
)

COLLECT(
    gui_executable,
    practice_executable,
    merge_toc(gui_analysis.binaries, practice_analysis.binaries),
    merge_toc(gui_analysis.datas, practice_analysis.datas),
    strip=False,
    upx=False,
    name="ShadowPlayer",
    contents_directory="_internal",
)
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01

# Signature: OpenAI-Codex_LinuxPack
