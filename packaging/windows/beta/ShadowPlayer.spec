# OpenAI-Codex_SourceCode01_native111_windows_pack
# PyInstaller console engine and practice helper for Snapshot v1.1.1.
# OpenAI-Codex
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_SourceCode03

from pathlib import Path
import os
import re
import sys

from PyInstaller.utils.hooks import collect_all, collect_submodules


spec_dir = Path(SPECPATH).resolve()
source_root = spec_dir.parents[2]
python_root = source_root / "src" / "python"
package_root = python_root / "shadowplayer_worker"
native_library = source_root / "src" / "rust" / "frame_grid" / "target" / "release" / "shadowplayer_frame_grid.dll"
if (not native_library.is_file() or native_library.is_symlink()
        or bool(getattr(native_library.lstat(), "st_file_attributes", 0) & 0x400)):
    raise SystemExit("The release frame grid library is unavailable.")
gui_entry = spec_dir / "entry_gui.py"
practice_entry = spec_dir / "entry_practice.py"
icon_ico = package_root / "assets" / "shadowplayer-app-icon.ico"
icon_png = package_root / "assets" / "shadowplayer-app-icon.png"
version_file = spec_dir / "version_info.txt"
practice_version_file = spec_dir / "version_info_practice.txt"
runner_temp_value = os.environ.get("RUNNER_TEMP")
public_commit = os.environ.get("GITHUB_SHA")
if not runner_temp_value or not public_commit:
    raise SystemExit("The hosted runner build identity is unavailable.")
commit_file = Path(runner_temp_value) / "ShadowPlayer_1.1.1_x64_notices" / "build-commit.txt"
try:
    commit_contents = commit_file.read_bytes()
except OSError:
    raise SystemExit("The staged public build identity is unavailable.") from None
if (re.fullmatch(rb"[0-9a-f]{40}\n", commit_contents) is None
        or commit_contents != public_commit.encode("ascii") + b"\n"):
    raise SystemExit("The staged public build identity does not match the runner revision.")

for required_path in (
    gui_entry,
    practice_entry,
    icon_ico,
    icon_png,
    version_file,
    practice_version_file,
):
    if not required_path.is_file():
        raise SystemExit("Required Windows bundle input is missing.")

sys.path.insert(0, str(python_root))
pil_datas, pil_binaries, pil_hiddenimports = collect_all("PIL")
package_hiddenimports = collect_submodules("shadowplayer_worker")
gui_hiddenimports = sorted(set(package_hiddenimports + pil_hiddenimports + [
    "shadowplayer_worker.app.native_engine",
    "shadowplayer_worker.app.native_profile",
    "shadowplayer_worker.app.native_workspace",
    "shadowplayer_worker.app.native_monitor",
    "shadowplayer_worker.app.native_devices",
    "shadowplayer_worker.app.native_update",
    "shadowplayer_worker.app.native_visual",  # OpenAI-Codex_VisualRoute
    "shadowplayer_worker.app.upgrade_reset",
    "_tkinter",
    "tkinter",
    "tkinter.filedialog",
    "tkinter.font",
    "tkinter.messagebox",
    "tkinter.simpledialog",
    "tkinter.ttk",
]))
practice_hiddenimports = sorted(set(pil_hiddenimports))
icon_datas = [
    (str(icon_ico), "shadowplayer_worker/assets"),
    (str(icon_png), "shadowplayer_worker/assets"),
    (str(commit_file), "shadowplayer_worker/assets"),
]


def merge_toc(*toc_lists):
    merged = {}
    for toc in toc_lists:
        for entry in toc:
            destination = str(entry[0]).replace("\\", "/")
            key = destination.casefold()
            previous = merged.get(key)
            if previous is not None and previous != entry:
                raise SystemExit("Windows bundle contains a conflicting runtime file.")
            merged[key] = entry
    return list(merged.values())


EMPTY_PILLOW_DATA_MARKERS = frozenset({
    "PIL/py.typed",
    "Pillow-13.0.0.dist-info/REQUESTED",
    "pillow-13.0.0.dist-info/REQUESTED",
})


def _is_approved_empty_pillow_data_marker(entry):
    if not isinstance(entry, tuple) or len(entry) != 3:
        return False
    destination, source_name, typecode = entry
    if not isinstance(destination, str) or typecode != "DATA":
        return False
    normalized_destination = destination.replace("\\", "/")
    if normalized_destination not in EMPTY_PILLOW_DATA_MARKERS:
        return False
    marker_parts = tuple(normalized_destination.split("/"))
    try:
        source = Path(source_name)
        info = source.lstat()
    except (OSError, RuntimeError, TypeError, ValueError):
        return False
    return (
        len(source.parts) >= len(marker_parts)
        and source.parts[-len(marker_parts):] == marker_parts
        and source.is_file()
        and not source.is_symlink()
        and not bool(getattr(info, "st_file_attributes", 0) & 0x400)
        and type(info.st_size) is int
        and info.st_size == 0
    )


def merge_data_toc(*toc_lists):
    merged = merge_toc(*toc_lists)
    return [entry for entry in merged if not _is_approved_empty_pillow_data_marker(entry)]


gui_analysis = Analysis(
    [str(gui_entry)],
    pathex=[str(python_root)],
    binaries=pil_binaries + [(str(native_library), "shadowplayer_native")],
    datas=pil_datas + icon_datas,
    hiddenimports=gui_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
practice_analysis = Analysis(
    [str(practice_entry)],
    pathex=[str(python_root)],
    binaries=pil_binaries,
    datas=pil_datas,
    hiddenimports=practice_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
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
    disable_windowed_traceback=False,
    version=str(version_file),
    icon=[str(icon_ico)],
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
    disable_windowed_traceback=False,
    version=str(practice_version_file),
)

COLLECT(
    gui_executable,
    practice_executable,
    merge_toc(gui_analysis.binaries, practice_analysis.binaries),
    merge_data_toc(gui_analysis.datas, practice_analysis.datas),
    strip=False,
    upx=False,
    name="ShadowPlayer_1.1.1_x64",
    contents_directory="_internal",
)
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_snapshot111_identity
