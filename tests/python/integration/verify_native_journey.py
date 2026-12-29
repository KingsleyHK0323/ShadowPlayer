"""Verify the synthetic native first journey on the approved hosted runner.

Run only with --executable <absolute installed ShadowPlayer binary>.
OpenAI-Codex_JourneyHost, OpenAI-Codex_JourneyStat, OpenAI-Codex_InstalledFlow
OpenAI-Codex_JourneyReceiptAG
"""

from __future__ import annotations
# OpenAI-Codex_editor_wire_v

from contextlib import contextmanager
import ctypes
import errno
import hashlib
import io
import json
import math
import ntpath
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import tempfile
import time
import zipfile

# OpenAI-Codex_JourneyDiagnosis
# OpenAI-Codex_JourneySignalAK
# OpenAI-Codex_windows_journey_audit
# OpenAI-Codex_studio_journey_qa
# OpenAI-Codex_journey_wire_u
# OpenAI-Codex_journey_verifier_r

if __package__:
    from . import verify_cold_video as cold
    from . import verify_journey_editor as editor
    from . import verify_journey_video as media
    from . import verify_native_desktop as qa
    from .verify_windows_profile import verify_windows_profile
else:
    # Isolated Python omits the script directory. Import only the checked sibling.
    sys.path.insert(0, str(Path(__file__).resolve(strict=True).parent))
    try:
        import verify_cold_video as cold
        import verify_journey_editor as editor
        import verify_journey_video as media
        import verify_native_desktop as qa
        from verify_windows_profile import verify_windows_profile
    finally:
        sys.path.pop(0)


PHASE_SECONDS = 140
TOTAL_SECONDS = 300
ARCHIVE_LIMIT = 2 * 1024 * 1024
TREE_LIMIT = 2 * 1024 * 1024 * 1024
ENTRY_LIMIT = 100_000
EVIDENCE = {
    "teach": b"SHADOWPLAYER_JOURNEY_TEACH_OK",
    "replay": b"SHADOWPLAYER_JOURNEY_REPLAY_OK",
    "video": b"SHADOWPLAYER_JOURNEY_VIDEO_OK",
    "studio": b"SHADOWPLAYER_JOURNEY_STUDIO_OK",
    "editor": b"SHADOWPLAYER_JOURNEY_EDITOR_OK",
}


def within_budget(deadline):
    qa.require(time.monotonic() < deadline, "journey_timeout")


def approved_target(executable, env, system, machine):
    """Require the public Source_Code job and the exact installed location."""
    sha = qa.approved_environment(env, system, machine)
    temp = qa.regular_path(Path(env.get("RUNNER_TEMP", "")), directory=True)
    if system == "win32":
        job = env.get("GITHUB_JOB")
        if job == "build":
            allowed = (temp / "ShadowPlayerDist" / "ShadowPlayer_1.1.1_x64" / "ShadowPlayer.exe",)
        else:
            qa.require(job == "installed-fresh" and env.get("GITHUB_EVENT_NAME") == "push"
                       and env.get("CANDIDATE_KIND") in ("msi", "exe")
                       and env.get("CANDIDATE_SCENARIO") == "fresh", "untrusted_runner")
            qa.require(bool(env.get("LOCALAPPDATA")), "invalid_install_root")
            local = qa.regular_path(Path(env["LOCALAPPDATA"]), directory=True)
            allowed = (local / "Programs" / "ShadowPlayer" / "ShadowPlayer.exe",)
    else:
        run_id, attempt = env.get("GITHUB_RUN_ID", ""), env.get("GITHUB_RUN_ATTEMPT", "")
        qa.require(re.fullmatch(r"[1-9][0-9]*", run_id) is not None
                   and re.fullmatch(r"[1-9][0-9]*", attempt) is not None, "invalid_run")
        staged = temp / f"shadowplayer-linux-tar-install-{run_id}-{attempt}"
        allowed = (Path("/opt/shadowplayer/ShadowPlayer"), staged / qa.INSTALL_FOLDER / "ShadowPlayer")
    qa.require(executable in allowed, "unapproved_target")
    qa.regular_path(executable)
    event = Path(env.get("GITHUB_EVENT_PATH", ""))
    qa.require(event.is_relative_to(temp), "invalid_event")
    metadata = qa.decode(qa.read_small(event, qa.MAX_EVENT))
    qa.require(type(metadata) is dict and type(metadata.get("repository")) is dict,
               "invalid_event")
    repo = metadata["repository"]
    qa.require(repo.get("full_name") == qa.REPOSITORY and repo.get("private") is False,
               "invalid_event")
    return temp, sha


def approved_probe(temp, env, system):
    suffix = ".exe" if system == "win32" else ""
    expected = temp / "shadowplayer-journey-probe" / ("first_journey" + suffix)
    qa.require(env.get("SHADOWPLAYER_JOURNEY_PROBE") == str(expected), "unapproved_probe")
    expected_hash = env.get("SHADOWPLAYER_JOURNEY_SHA256", "")
    qa.require(re.fullmatch(r"[0-9a-f]{64}", expected_hash) is not None, "invalid_probe_hash")
    qa.regular_path(expected)
    return expected, expected_hash


def owned_directory(path, system):
    """Create synthetic Windows state with the token user as owner, even for admins."""
    if system != "win32":
        path.mkdir(mode=0o700)
        return

    from ctypes import wintypes as w

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    pointer = ctypes.c_void_p

    def bind(lib, name, args, result):
        function = getattr(lib, name)
        function.argtypes, function.restype = args, result
        return function

    class Descriptor(ctypes.Structure):
        _fields_ = [("revision", w.BYTE), ("reserved", w.BYTE), ("control", w.WORD),
                    ("owner", pointer), ("group", pointer), ("sacl", pointer), ("dacl", pointer)]

    class Attributes(ctypes.Structure):
        _fields_ = [("length", w.DWORD), ("descriptor", pointer), ("inherit", w.BOOL)]

    current = bind(kernel, "GetCurrentProcess", [], w.HANDLE)
    close = bind(kernel, "CloseHandle", [w.HANDLE], w.BOOL)
    open_token = bind(security, "OpenProcessToken", [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)], w.BOOL)
    token_info = bind(security, "GetTokenInformation",
                      [w.HANDLE, ctypes.c_int, pointer, w.DWORD, ctypes.POINTER(w.DWORD)], w.BOOL)
    initialize = bind(security, "InitializeSecurityDescriptor", [pointer, w.DWORD], w.BOOL)
    set_owner = bind(security, "SetSecurityDescriptorOwner", [pointer, pointer, w.BOOL], w.BOOL)
    create = bind(kernel, "CreateDirectoryW", [w.LPCWSTR, ctypes.POINTER(Attributes)], w.BOOL)
    get_security = bind(security, "GetNamedSecurityInfoW",
                        [w.LPCWSTR, ctypes.c_int, w.DWORD, ctypes.POINTER(pointer),
                         pointer, pointer, pointer, ctypes.POINTER(pointer)], w.DWORD)
    equal_sid = bind(security, "EqualSid", [pointer, pointer], w.BOOL)
    local_free = bind(kernel, "LocalFree", [pointer], pointer)
    token, size = w.HANDLE(), w.DWORD()
    qa.require(bool(open_token(current(), 0x0008, ctypes.byref(token))), "sandbox_owner")
    try:
        token_info(token, 1, None, 0, ctypes.byref(size))  # TokenUser
        qa.require(0 < size.value <= 65536, "sandbox_owner")
        buffer = ctypes.create_string_buffer(size.value)
        qa.require(bool(token_info(token, 1, buffer, size.value, ctypes.byref(size))), "sandbox_owner")
        sid = ctypes.cast(buffer, ctypes.POINTER(pointer))[0]
        descriptor = Descriptor()
        qa.require(bool(sid) and bool(initialize(ctypes.byref(descriptor), 1))
                   and bool(set_owner(ctypes.byref(descriptor), sid, False)), "sandbox_owner")
        attributes = Attributes(ctypes.sizeof(Attributes), ctypes.cast(ctypes.byref(descriptor), pointer), False)
        qa.require(bool(create(str(path), ctypes.byref(attributes))), "sandbox_owner")
        # Verify the created object, including its ancestors, before using it.
        qa.regular_path(path, directory=True)
        owner, security_descriptor = pointer(), pointer()
        qa.require(get_security(str(path), 1, 1, ctypes.byref(owner), None, None, None,
                                ctypes.byref(security_descriptor)) == 0, "sandbox_owner")
        try:
            qa.require(bool(owner.value) and bool(equal_sid(owner, sid)), "sandbox_owner")
        finally:
            local_free(security_descriptor)
    finally:
        close(token)


def child_environment(env, home, system):
    """Pass only display/system necessities and synthetic state locations."""
    owned_directory(home, system)
    for name in ("tmp", "appdata", "localappdata", "config", "cache", "data", "state", "runtime"):
        owned_directory(home / name, system)
    if system == "win32":
        # SHGetFolderPathW verifies the default folders under USERPROFILE.
        for name in ("Local", "Roaming"):
            owned_directory(home / "appdata" / name, system)
    child = {} if system == "win32" else {
        key: env[key] for key in ("DISPLAY", "XAUTHORITY") if key in env
    }
    if system == "win32":
        # Match the installed GUI fixture's minimal system environment. Never
        # inherit user profile paths, credentials or an arbitrary executable PATH.
        root = env.get("SystemRoot") or env.get("SYSTEMROOT")
        drive, tail = ntpath.splitdrive(root or "")
        qa.require(len(drive) == 2 and drive[0].isascii() and drive[0].isalpha()
                   and drive[1] == ":" and tail.startswith("\\")
                   and ntpath.normpath(root) == root, "invalid_system_root")
        for key in ("OS", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS",
                    "ProgramData", "ALLUSERSPROFILE", "ProgramFiles", "ProgramFiles(x86)"):
            value = env.get(key) or env.get(key.upper())
            if value:
                child[key] = value
        home_drive, home_path = ntpath.splitdrive(str(home))
        qa.require(len(home_drive) == 2 and home_path.startswith("\\"), "sandbox_owner")
        system_dir = ntpath.join(root, "System32")
        child.update(SystemRoot=root, WINDIR=root, SystemDrive=drive,
                     PATH=system_dir + ";" + root, COMSPEC=ntpath.join(system_dir, "cmd.exe"),
                     PATHEXT=".COM;.EXE;.BAT;.CMD", HOMEDRIVE=home_drive, HOMEPATH=home_path)
    else:
        qa.require(bool(child.get("DISPLAY")), "invalid_display")
    child.update(HOME=str(home), USERPROFILE=str(home), TEMP=str(home / "tmp"), TMP=str(home / "tmp"),
                 APPDATA=str(home / "appdata"), LOCALAPPDATA=str(home / "localappdata"),
                 XDG_CONFIG_HOME=str(home / "config"), XDG_CACHE_HOME=str(home / "cache"),
                 XDG_DATA_HOME=str(home / "data"), XDG_STATE_HOME=str(home / "state"),
                 XDG_RUNTIME_DIR=str(home / "runtime"), SLINT_BACKEND="winit-software",
                 SHADOWPLAYER_JOURNEY="1", PYTHONDONTWRITEBYTECODE="1")
    # OpenAI-Codex_JourneyEnvAL: Do not inherit host locale or desktop services.
    if system == "linux":
        child.update(LANG="C.UTF-8", LC_ALL="C.UTF-8")
    return child


# OpenAI-Codex_JourneyBusAU: The GUI receives only this private hosted session bus.
@contextmanager
def private_journey_bus(work, child_env, system, deadline):
    """Yield GUI-only environment; the headless engine keeps its original environment."""
    within_budget(deadline)
    environment = dict(child_env)
    if system == "win32":
        yield environment
        return
    qa.require(system == "linux", "journey_bus_platform")
    qa.require("DBUS_SESSION_BUS_ADDRESS" not in environment, "journey_bus_environment")
    qa.regular_path(work, directory=True)
    info = work.lstat()
    qa.require(info.st_uid == os.getuid() and not info.st_mode & 0o077, "journey_bus_owner")
    private = work / "journey-bus"
    address_path = private / "bus"
    config = private / "session.conf"
    # Exclude XML and D-Bus address metacharacters, and respect Linux sun_path.
    qa.require(re.fullmatch(r"/[A-Za-z0-9_./-]+", str(address_path)) is not None
               and len(os.fsencode(address_path)) <= 107, "journey_bus_path")
    qa.require(not os.path.lexists(private), "journey_bus_exists")
    owned_directory(private, system)
    qa.regular_path(private, directory=True)
    info = private.lstat()
    qa.require(info.st_uid == os.getuid() and not info.st_mode & 0o077, "journey_bus_owner")
    daemon = qa.regular_path(Path("/usr/bin/dbus-daemon"))
    info = daemon.lstat()
    qa.require(info.st_uid == 0 and not info.st_mode & 0o022
               and bool(info.st_mode & 0o111), "journey_bus_daemon")
    # No includes, service directories, TCP listeners or host bus addresses.
    config_text = (
        '<busconfig><type>session</type>'
        f'<listen>unix:path={address_path}</listen><auth>EXTERNAL</auth>'
        '<policy context="default"><deny user="*"/>'
        f'<allow user="{os.getuid()}"/>'
        '<allow own="*"/><allow send_destination="*"/>'
        '<allow receive_sender="*"/></policy></busconfig>\n'
    )
    fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(config_text.encode("ascii"))
    qa.regular_path(config)
    qa.require(not os.path.lexists(address_path), "journey_bus_exists")
    within_budget(deadline)
    try:
        process = subprocess.Popen(
            [str(daemon), "--nofork", "--nopidfile", "--nosyslog", "--config-file=" + str(config)],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env={"LANG": "C", "LC_ALL": "C"}, cwd=private, shell=False, close_fds=True)
    except OSError:
        raise qa.Failure("journey_bus_start") from None
    try:
        ready_by = min(deadline, time.monotonic() + 5)
        while True:
            qa.require(process.poll() is None and time.monotonic() < ready_by, "journey_bus_start")
            try:
                info = address_path.lstat()
            except FileNotFoundError:
                time.sleep(0.02)
                continue
            qa.require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.getuid(), "journey_bus_socket")
            break
        environment["DBUS_SESSION_BUS_ADDRESS"] = "unix:path=" + str(address_path)
        yield environment
    finally:
        # Only this foreground child is terminated and reaped, even on failure.
        if process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                raise qa.Failure("journey_bus_cleanup") from None

def file_copy_or_hash(source, deadline, destination=None, *, expected=None):
    """Hash a bounded regular file, optionally copying into a new sandbox file."""
    qa.regular_path(source)
    before = source.lstat()
    identity = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_nlink,
                          stat.S_IFMT(s.st_mode), getattr(s, "st_file_attributes", 0) & 0x400)
    qa.require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
               and not getattr(before, "st_file_attributes", 0) & 0x400
               and 0 <= before.st_size <= TREE_LIMIT, "invalid_file")
    # Open only the file observed during enumeration, not a replacement.
    if expected is not None:
        qa.require(identity(before) == identity(expected), "file_changed")
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(source, flags)
    try:
        opened = os.fstat(descriptor)
        qa.require(identity(opened) == identity(before), "file_changed")
        with os.fdopen(descriptor, "rb", closefd=False) as stream:
            output = destination.open("xb") if destination is not None else None
            try:
                count = 0
                while True:
                    within_budget(deadline)
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    count += len(chunk)
                    qa.require(count <= before.st_size, "file_changed")
                    digest.update(chunk)
                    if output is not None:
                        output.write(chunk)
            finally:
                if output is not None:
                    output.close()
        after = os.fstat(descriptor)
    finally:
        os.close(descriptor)
    qa.regular_path(source)
    latest = source.lstat()
    qa.require(count == before.st_size and identity(before) == identity(after) == identity(latest),
               "file_changed")
    if destination is not None and os.name != "nt":
        destination.chmod(stat.S_IMODE(before.st_mode))
    return before.st_size, digest.hexdigest()


def validate_links(entries):
    """Resolve relative links against the captured tree, without following filesystem links."""
    for name, entry in entries.items():
        if entry[0] != "link":
            continue
        pending = list(Path(name).parts)
        resolved = []
        hops = 0
        while pending:
            part = pending.pop(0)
            resolved.append(part)
            key = Path(*resolved).as_posix()
            qa.require(key in entries, "linked_path")
            item = entries[key]
            if item[0] == "link":
                hops += 1
                qa.require(hops <= 32, "linked_path")
                target = Path(item[1])
                qa.require(not target.is_absolute(), "linked_path")
                normalized = Path(os.path.normpath(str(Path(*resolved[:-1]) / target)))
                qa.require(".." not in normalized.parts and not normalized.is_absolute(), "linked_path")
                pending = list(normalized.parts) + pending
                resolved = []
            elif pending:
                qa.require(item[0] == "dir", "linked_path")


def tree_manifest(root, deadline, destination=None):
    """Copy only the internal tree; preserve validated relative links after file copying."""
    qa.regular_path(root, directory=True)
    if destination is not None:
        destination.mkdir()
    entries, total = {}, 0
    stack = [Path()]
    while stack:
        within_budget(deadline)
        relative = stack.pop()
        folder = root / relative
        qa.regular_path(folder, directory=True)
        with os.scandir(folder) as listing:
            for item in listing:
                within_budget(deadline)
                rel = relative / item.name
                key = rel.as_posix()
                qa.require(len(entries) < ENTRY_LIMIT and key not in entries, "tree_limit")
                # Windows DirEntry.stat may omit link counts; use the path stat.
                info = os.stat(item.path, follow_symlinks=False)
                reparse = getattr(info, "st_file_attributes", 0) & 0x400
                if stat.S_ISLNK(info.st_mode):
                    qa.require(os.name != "nt" and not reparse, "linked_path")
                    target = os.readlink(item.path)
                    normalized = Path(os.path.normpath(str(rel.parent / target)))
                    qa.require(not Path(target).is_absolute() and ".." not in normalized.parts,
                               "linked_path")
                    entries[key] = ("link", target)
                else:
                    qa.require(not reparse, "linked_path")
                    if stat.S_ISDIR(info.st_mode):
                        entries[key] = ("dir",)
                        if destination is not None:
                            (destination / rel).mkdir()
                        stack.append(rel)
                    else:
                        qa.require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "invalid_file")
                        total += info.st_size
                        qa.require(total <= TREE_LIMIT, "tree_limit")
                        size, digest = file_copy_or_hash(root / rel, deadline,
                                                         destination / rel if destination is not None else None,
                                                         expected=info)
                        entries[key] = ("file", size, digest)
    validate_links(entries)
    if destination is not None:
        for name, entry in entries.items():
            if entry[0] == "link":
                os.symlink(entry[1], destination / name)
    return entries


def verify_probe(probe, expected_hash, deadline):
    qa.require(file_copy_or_hash(probe, deadline)[1] == expected_hash, "probe_hash_mismatch")


# OpenAI-Codex_JourneyDiagnosticsAG: only fixed Rust failure codes cross the diagnostic boundary.
# OpenAI-Codex_JourneyCodesAV: Accept only the named journey failure stages.
JOURNEY_FAILURES = frozenset("""
arguments environment engine_location initial_file shutdown unsafe_path file_access
export_file language_state language_export readiness_start readiness_single
readiness_varied readiness_input readiness_submitted key_overlap exit_state
profile teach_start readiness teach_input pause training training_language imitate
export export_language load exit path_encoding profile_state consent_state
keyboard_selection teach_interrupted pause_state pause_key pause_samples resume_samples
sample_count imitate_interrupted imitation_feedback teach_pending export_exists export_early cancel_wrote
imitate_paused imitate_stopped imitate_stopped_conflict imitate_stopped_insufficient imitate_stopped_supported
replay_imitate_paused replay_imitate_stopped replay_imitate_stopped_conflict replay_imitate_stopped_insufficient replay_imitate_stopped_supported
load_state load_confirmation profile_ui_error profile_busy profile_not_ready profile_notice profile_unverified
studio_profile studio_root studio_game studio_entry studio_video studio_return studio_exit
studio_unexpected_authority studio_environment studio_shutdown studio_initial studio_consent
studio_path studio_root_early studio_root_identity studio_not_empty studio_game_review
studio_game_identity studio_game_selection studio_entry_review studio_game_changed
studio_video_identity studio_video_authority studio_return_identity studio_exit_state
video_environment video_tools video_fixture video_profile video_root video_game video_entry
video_select video_clip video_mask video_scope video_analyze video_export video_reload video_exit
video_reload_authorized video_reload_error video_reload_page video_reload_preview video_reload_running video_reload_select_authorized video_reload_select_error video_reload_select_page video_reload_select_preview video_reload_select_running video_return_authorized video_return_error video_return_page video_return_preview video_return_running
video_export_draft video_export_draft_timeout video_export_wait video_export_wait_timeout
video_reload_authority video_reload_busy_timeout video_reload_clip video_reload_clips
video_reload_fixture video_reload_game video_reload_game_timeout video_reload_mask
video_reload_observations video_reload_select video_reload_select_authority video_reload_select_busy_timeout
video_reload_select_clip video_reload_select_game video_reload_select_mask video_reload_select_observations
video_reload_select_timeout video_reload_tab_timeout video_reload_verify_timeout video_reload_wait
video_return video_return_authority video_return_dirty video_return_game
video_return_knowledge video_return_timeout
video_cache_preview video_cache_select video_cache_review video_cache_cancel video_cache_reopen video_cache_confirmed
editor_environment editor_exists editor_fixture editor_path editor_bytes editor_changed
editor_tree editor_backup editor_replace editor_timeout editor_state editor_navigation
editor_cancel editor_save editor_reload
""".split())
FAILURE_LINES = {
    b"SHADOWPLAYER_JOURNEY_FAILED " + code.encode("ascii") + ending: code
    for code in JOURNEY_FAILURES for ending in (b"\n", b"\r\n")
}


# OpenAI-Codex_JourneyEnvAL: Fixed diagnostic hints never authorize stream output.
OUTPUT_PREFIXES = (
    ("slint_binding", (b"Binding loop detected", b"Slint: Binding loop detected")),
    ("slint_window", (b"Slint winit backend: a window was hidden",)),
    ("slint_callback", (b"Slint: long callback/instantiation chain detected",)),
    ("slint_svg", (b"Error rendering SVG:",)),
    ("slint_surface", (b"Error adjusting the surface transparency:",)),
    ("slint_settings", (b"Error watching for xdg desktop settings:",)),
    ("slint_renderer", (b"slint winit: unrecognized renderer",
                        b"Could not load rendering backend")),
    ("fontconfig", (b"Fontconfig error:", b"Fontconfig warning:")),
    ("xdg_runtime", (b"error: XDG_RUNTIME_DIR", b"XDG_RUNTIME_DIR is invalid")),
    ("x11", (b"X11 error:", b"X11 connection", b"X Error of failed request:",
             b"Failed to initialize X11", b"Xlib:")),
    ("xkb", (b"xkbcommon:",)),
    ("xim", (b"XOpenIM() failed", b"Failed to open XIM",
             b"Warning: X locale modifiers not supported", b"X locale modifiers")),
    ("locale", (b"Warning: locale not supported by C library",)),
    ("graphics", (b"libEGL warning:", b"libEGL error:", b"MESA:", b"MESA-LOADER:",
                  b"libGL error:")),
    ("gtk", (b"Gtk-WARNING **:", b"Gtk-WARNING:")),
    ("dbus", (b"Failed to connect to bus:", b"Error connecting to D-Bus:",
              b"Cannot autolaunch D-Bus")),
    ("accessibility", (b"AT-SPI:", b"accesskit:", b"AccessKit:",
                       b"Failed to initialize accessibility:")),
    ("dconf", (b"dconf-WARNING **:", b"dconf-WARNING:")),
    ("qt", (b"qt.qpa.xcb:", b"qt.qpa.plugin:", b"QXcbConnection:", b"QObject::")),
    ("panic", (b"thread 'main' panicked at ", b"panicked at ")),
)
# OpenAI-Codex_JourneyEnvAL: Reject suffixes attached to complete diagnostic words.
OUTPUT_WORD_END = frozenset((
    b"Binding loop detected", b"Slint: Binding loop detected",
    b"Slint winit backend: a window was hidden", b"slint winit: unrecognized renderer",
    b"Could not load rendering backend", b"Warning: locale not supported by C library",
    b"Slint: long callback/instantiation chain detected",
    b"XOpenIM() failed", b"Failed to open XIM",
))
# OpenAI-Codex_JourneyEnvAL: Match only bounded, anchored native message envelopes.
OUTPUT_PATTERNS = (
    ("dbus", re.compile(rb"\Adbus-daemon\[[0-9]{1,10}\]:")),
    ("dconf", re.compile(rb"\A\(first_journey:[0-9]{1,10}\): dconf-WARNING(?: \*\*|):")),
    ("loader", re.compile(rb"\A[A-Za-z0-9_./+-]{1,96}: (?:error while loading shared libraries|symbol lookup error):")),
    ("gtk", re.compile(rb"\A\(first_journey:[0-9]{1,10}\): Gtk-WARNING(?: \*\*|):")),
    ("glib", re.compile(rb"\A\(first_journey:[0-9]{1,10}\): GLib(?:-GIO)?-(?:WARNING|CRITICAL) \*\*:")),
)
OUTPUT_CATEGORIES = frozenset(("other", "mixed", *(name for name, _ in OUTPUT_PREFIXES),
                               *(name for name, _ in OUTPUT_PATTERNS)))

def output_category(line):
    if type(line) is bytes:
        for category, prefixes in OUTPUT_PREFIXES:
            for prefix in prefixes:
                if not line.startswith(prefix):
                    continue
                if prefix in OUTPUT_WORD_END:
                    following = line[len(prefix):len(prefix) + 1]
                    if following and following not in b" \t\r\n:., ":
                        continue
                return category
        for category, pattern in OUTPUT_PATTERNS:
            if pattern.match(line[:128]):
                return category
    return "other"

def output_failure(phase, stream, category):
    # Only these constants may enter the public failure code.
    if phase not in EVIDENCE or stream not in ("stdout", "stderr") or category not in OUTPUT_CATEGORIES:
        return qa.Failure("journey_extra_output")
    return qa.Failure(f"journey_output_{phase}_{stream}_{category}")


def read_journey_stderr_detail(stream):
    """Discard bytes after bounded prefix classification and exact failure-line checks."""
    code, seen, invalid, total = None, False, False, 0
    category, line_start = "other", True
    while True:
        chunk = stream.readline(129)
        if not chunk:
            return (None if invalid else code), seen, False, category
        total += len(chunk)
        if total > 65536:
            return None, True, True, "other"
        if line_start:
            # Recognized prefixes are hints only. Unknown continuation lines do not
            # erase a hint, and distinct recognized prefixes produce a fixed category.
            current = output_category(chunk)
            if current != "other":
                category = current if category == "other" else (
                    category if category == current else "mixed")
        if seen or chunk not in FAILURE_LINES:
            invalid = True
        else:
            code = FAILURE_LINES[chunk]
        seen = True
        line_start = chunk.endswith(b"\n")


def read_journey_stderr(stream):
    """Return only the exact failure code and stream flags for existing callers."""
    return read_journey_stderr_detail(stream)[:3]



class JourneyChild(qa.Child):
    def __init__(self, *args):
        self.failure_code = None
        self.stderr_seen = False
        self.stderr_category = "other"
        super().__init__(*args)

    def _stderr(self):
        try:
            (self.failure_code, self.stderr_seen, overflow,
             self.stderr_category) = read_journey_stderr_detail(self.process.stderr)
            if overflow:
                self.failed.set()
        except (OSError, ValueError):
            self.failed.set()

    def finish(self):
        # OpenAI-Codex_JourneyEnvAL: A pipe close can fail while flushing.
        try:
            self.process.stdin.close()
        except (OSError, ValueError):
            raise qa.Failure("process_io") from None
        while self.process.poll() is None:
            self.remaining()
            time.sleep(0.02)
        self.stderr_thread.join(timeout=self.remaining())
        qa.require(not self.stderr_thread.is_alive(), "process_output")
        super().finish()


def profile_exchange(child, identifier, operation):
    """Exchange one fixed, bounded engine request without exposing response data."""
    qa.require((identifier, operation) in ((1, "profile_check"), (2, "stop")),
               "profile_engine_request")
    request = {"id": identifier, "op": operation, "params": {}}
    try:
        child.send(json.dumps(request, separators=(",", ":")).encode("utf-8") + b"\n")
        line = child.line()
    except qa.Failure:
        raise qa.Failure("profile_engine_io") from None
    qa.require(0 < len(line) <= 4096 and line.endswith(b"\n"), "profile_engine_response")
    try:
        response = qa.decode(line)
    except qa.Failure:
        raise qa.Failure("profile_engine_response") from None
    qa.require(type(response) is dict and type(response.get("id")) is int
               and response["id"] == identifier and type(response.get("ok")) is bool,
               "profile_engine_response")
    if response["ok"] is False:
        qa.require(set(response) == {"id", "ok", "error"}, "profile_engine_response")
        code = "profile_engine_delegate" if response["error"] == "delegate_error" else "profile_engine_rejected"
        raise qa.Failure(code)
    qa.require(set(response) == {"id", "ok", "result"} and type(response["result"]) is dict,
               "profile_engine_response")
    return response["result"]


def verify_engine_profile(engine, env, system, deadline, child_factory=None):
    """Inspect the copied engine's fresh profile without accepting or writing it."""
    within_budget(deadline)
    factory = child_factory or JourneyChild
    with factory(engine, "--native-engine", env, system) as child:
        child.deadline = min(deadline, time.monotonic() + 40)
        result = profile_exchange(child, 1, "profile_check")
        qa.require(set(result) == {"reset", "accepted", "updates", "lang", "remember", "stamp"}
                   and result["reset"] is False and result["accepted"] is False
                   and result["updates"] is False and result["remember"] is False
                   and type(result["lang"]) is int and result["lang"] == 0
                   and type(result["stamp"]) is str
                   and re.fullmatch(r"[0-9a-f]{64}", result["stamp"]) is not None,
                   "profile_engine_state")
        qa.require(profile_exchange(child, 2, "stop") == {}, "profile_engine_response")
        qa.require(child.line() == b"", "profile_engine_output")
        child.finish()
        qa.require(not getattr(child, "stderr_seen", False), "profile_engine_output")
    within_budget(deadline)


def run_phase(probe, phase, env, system, deadline, child_factory=None):
    within_budget(deadline)
    factory = child_factory or JourneyChild
    with factory(probe, phase, env, system) as child:
        child.deadline = min(deadline, time.monotonic() + PHASE_SECONDS)
        expected = EVIDENCE[phase]
        line = child.line()
        if not line:
            try:
                child.finish()
            except qa.Failure as error:
                if error.code != "process_exit":
                    raise
            code = getattr(child, "failure_code", None)
            if code in JOURNEY_FAILURES:
                raise qa.Failure("journey_child_" + code)
            raise qa.Failure("journey_no_output")
        qa.require(line in (expected + b"\n", expected + b"\r\n"), "journey_wrong_line")
        extra = child.line()
        if extra != b"":
            raise output_failure(phase, "stdout", output_category(extra))
        child.finish()
        if getattr(child, "stderr_seen", False):
            raise output_failure(phase, "stderr", getattr(child, "stderr_category", "other"))
    within_budget(deadline)


def validate_project(data):
    source = str(Path(__file__).resolve().parents[3] / "src" / "python")
    sys.path.insert(0, source)
    try:
        from shadowplayer_worker.learning.learning_package import load_learning_project_bytes
        project = load_learning_project_bytes(data)
        from shadowplayer_worker.learning.learning_package import LearningPackage

        # The journey exports only observed keyboard rows, never a mixed or reviewed model.
        qa.require(type(project) is LearningPackage and project.package_version == 5
                   and project.source_category == "manual_keyboard"
                   and project.consent_scope == "this_local_export_only"
                   and project.temporal_model is None and not project.temporal_indices
                   and project.review_provenance is None and project.review_base_version is None,
                   "invalid_observations")
        rows = project.trained_samples()
        qa.require(12 <= len(rows) <= 2048 and len(project.sample_sources) == len(rows)
                   and all(source == "manual_keyboard" for source in project.sample_sources),
                   "invalid_observations")
        previous = 0.0
        actions = set()
        for index, row in enumerate(rows):
            qa.require(len(row) == 4 and all(type(v) in (int, float) and math.isfinite(v) for v in row),
                       "invalid_observations")
            timestamp, dx, dy, action = row
            qa.require((index != 0 or timestamp == 0) and timestamp >= previous
                       and abs(dx) <= 480 and 0 <= dy <= 300
                       and type(action) is int and action in (-1, 0, 1), "invalid_observations")
            previous = timestamp
            actions.add(action)
        qa.require({-1, 1} <= actions, "invalid_observations")
    finally:
        sys.path.pop(0)


def archive_digest(path, validator=validate_project):
    data = qa.read_small(path, ARCHIVE_LIMIT)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        infos = archive.infolist()
        qa.require([item.filename for item in infos] == ["manifest.json", "samples.json"]
                   and not archive.comment and all(not (item.flag_bits & 1)
                   and 0 <= item.file_size <= ARCHIVE_LIMIT for item in infos)
                   and sum(item.file_size for item in infos) <= ARCHIVE_LIMIT
                   and archive.testzip() is None, "invalid_archive")
        manifest = qa.decode(archive.read("manifest.json"))
        qa.require(type(manifest) is dict and type(manifest.get("version")) is int
                   and 1 <= manifest["version"] <= 8, "invalid_archive")
    validator(data)
    return hashlib.sha256(data).hexdigest()


def require_archive_unchanged(path, expected, validator=validate_project):
    qa.require(archive_digest(path, validator) == expected, "archive_changed")


def validate_studio_domain(game_id, revision, domain, knowledge_type):
    """Validate the persisted manual record and its exact two-step audit trail."""
    qa.require(type(revision) is int and revision == 2 and type(domain) is dict
               and set(domain) == {"schema", "game_id", "manual", "catalogue", "bindings", "steps"}
               and domain["schema"] == "shadowplayer-knowledge-domain/1"
               and domain["game_id"] == game_id, "studio_domain")
    manual = knowledge_type.from_dict(domain["manual"])
    catalogue = knowledge_type.from_dict(domain["catalogue"])
    qa.require(manual.game_id == catalogue.game_id == game_id
               and not catalogue.search(include_deleted=True) and not catalogue.fields
               and len(catalogue.steps) == 1 and not manual.fields
               and len(manual.steps) == 2 and manual.steps[1].action == "create_record", "studio_domain")
    rows = manual.search()
    qa.require(len(rows) == 1 and rows[0].version == 1 and rows[0].deleted is False
               and rows[0].values == {"name": "Journey manual entry"}, "studio_domain")
    qa.require(type(domain["steps"]) is list and all(
        type(step) is dict and type(step.get("number")) is int and type(step.get("section")) is int
        for step in domain["steps"]), "studio_domain")
    qa.require(domain["steps"] == [
        {"number": 1, "action": "create-game", "section": 0, "subject": game_id},
        {"number": 2, "action": "save", "section": 0, "subject": rows[0].id},
    ], "studio_domain")


def studio_environment(child_env, system):
    """Expose only the hosted markers required by the Studio probe."""
    qa.require(system in ("win32", "linux"), "unsupported_platform")
    return dict(child_env, GITHUB_ACTIONS="true", RUNNER_ENVIRONMENT="github-hosted",
                RUNNER_OS="Windows" if system == "win32" else "Linux")


def studio_manifest(root, deadline):
    """Reject unexpected names and links before reading any Studio file content."""
    def children(directory, limit):
        qa.regular_path(directory, directory=True)
        names = []
        with os.scandir(directory) as listing:
            for item in listing:
                within_budget(deadline)
                qa.require(len(names) < limit, "studio_tree")
                names.append(item.name)
        return names

    namespace = ".shadowplayer-studio"
    qa.require(children(root, 1) == [namespace], "studio_tree")
    games = children(root / namespace, 1)
    qa.require(len(games) == 1 and re.fullmatch(r"[0-9a-f]{32}", games[0]) is not None, "studio_tree")
    game_id = games[0]
    folder = root / namespace / game_id
    names = children(folder, 3)
    recoveries = [name for name in names if re.fullmatch(r"\.recovery-v1-[0-9a-f]{32}\.spdb", name)]
    qa.require(len(names) == 3 and len(recoveries) == 1
               and set(names) == {"learning.spdb", ".retention-v1.json", *recoveries}, "studio_tree")
    files = {}
    for name in sorted(names):
        path = qa.regular_path(folder / name)
        qa.require(0 < path.lstat().st_size <= 32 * 1024 * 1024, "studio_tree")
        files[name] = file_copy_or_hash(path, deadline)
    return game_id, folder / "learning.spdb", files


def studio_same_json(left, right):
    """Compare JSON types as well as values in historical documents."""
    return json.dumps(left, sort_keys=True, separators=(",", ":")) == json.dumps(
        right, sort_keys=True, separators=(",", ":"))


def studio_file_bytes(path, files, limit=32 * 1024 * 1024):
    """Read only a previously enumerated file and match its recorded bytes."""
    data = qa.read_small(path, limit)
    qa.require((len(data), hashlib.sha256(data).hexdigest()) == files[path.name], "studio_changed")
    return data


def studio_recovery_bytes(primary, files, game_id):
    """Verify the single pre-save snapshot from atomic game creation."""
    receipt_bytes = studio_file_bytes(primary.parent / ".retention-v1.json", files, 4096)
    qa.require(len(receipt_bytes) <= 4096, "studio_recovery")
    receipt = qa.decode(receipt_bytes)
    qa.require(type(receipt) is dict and set(receipt) == {
        "format", "game_id", "state", "published_sha256", "current", "retired", "v2"
    } and receipt["format"] == "shadowplayer-studio-retention/1"
        and receipt["game_id"] == game_id and receipt["state"] == "committed"
        and receipt["published_sha256"] == files["learning.spdb"][1]
        and receipt["retired"] is None and receipt["v2"] is None, "studio_recovery")
    canonical = (json.dumps(receipt, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
    qa.require(receipt_bytes == canonical, "studio_recovery")
    ref = receipt["current"]
    qa.require(type(ref) is dict and set(ref) == {"name", "sha256", "device", "inode"}, "studio_recovery")
    name = ref["name"]
    qa.require(type(name) is str and re.fullmatch(r"\.recovery-v1-[0-9a-f]{32}\.spdb", name) is not None
               and name in files and set(files) == {"learning.spdb", ".retention-v1.json", name}
               and type(ref["sha256"]) is str and re.fullmatch(r"[0-9a-f]{64}", ref["sha256"]) is not None
               and type(ref["device"]) is str and len(ref["device"]) <= 24
               and re.fullmatch(r"0|[1-9][0-9]*", ref["device"]) is not None
               and type(ref["inode"]) is str and len(ref["inode"]) <= 40
               and re.fullmatch(r"[1-9][0-9]*", ref["inode"]) is not None, "studio_recovery")
    path = qa.regular_path(primary.parent / name)
    info = path.lstat()
    qa.require(str(info.st_dev) == ref["device"] and str(info.st_ino) == ref["inode"]
               and files[name][1] == ref["sha256"], "studio_recovery")
    return studio_file_bytes(path, files)

# OpenAI-Codex_journey_verifier_r

def verify_studio(home, deadline):
    """Read only the fixed synthetic Studio root after the hosted UI probe exits."""
    within_budget(deadline)
    root = home / "studio"
    before = studio_manifest(root, deadline)
    game_id, primary, _ = before

    # Windows hosted steps do not consistently retain PYTHONPATH. Use the same
    # explicit checkout source location as validate_project.
    source = str(Path(__file__).resolve().parents[3] / "src" / "python")
    sys.path.insert(0, source)
    try:
        from shadowplayer_worker.workspace.game_bindings import BindingLibrary, GameBindings
        from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
        from shadowplayer_worker.workspace.learning_store_v2 import LearningStore
        from shadowplayer_worker.workspace.studio_repository import StudioRepository

        repository = StudioRepository(root, registered_roots=(root,))
        qa.require(repository.games() == [{"id": game_id, "name": "Journey synthetic game"}], "studio_game")
        revision, domain = repository.read(game_id, "knowledge")
        validate_studio_domain(game_id, revision, domain, GameKnowledge)
        bindings = BindingLibrary.from_json(json.dumps(domain["bindings"]))
        qa.require(bindings == BindingLibrary((GameBindings(game_id),))
                   and repository.read(game_id, "video") == (0, None), "studio_authority")
        # Atomic creation publishes revision one without a receipt. The one
        # confirmed save retains that exact revision.

        current = studio_recovery_bytes(primary, before[2], game_id)
        initial_domain = {
            "schema": "shadowplayer-knowledge-domain/1", "game_id": game_id,
            "manual": GameKnowledge(game_id).to_dict(), "catalogue": GameKnowledge(game_id).to_dict(),
            "bindings": json.loads(BindingLibrary((GameBindings(game_id),)).to_json()),
            "steps": [{"number": 1, "action": "create-game", "section": 0, "subject": game_id}],
        }
        history = [
            {"revision": 1, "summary": "knowledge:create-game", "value": initial_domain},
            {"revision": 2, "summary": "knowledge:save", "value": domain},
        ]
        for data, expected_revision, expected_domain in (
            (studio_file_bytes(primary, before[2]), 2, domain),
            (current, 1, initial_domain),
        ):
            within_budget(deadline)
            qa.require(len(data) >= 100 and data.startswith(b"SQLite format 3\0")
                       and int.from_bytes(data[60:64], "big") == 3, "studio_authority")
            try:
                store = LearningStore.from_bytes(data, game_id)
            except ValueError:
                raise qa.Failure("studio_authority") from None
            try:
                items = store.list_items()
                qa.require(len(items) == 1 and items[0]["id"] == 1 and items[0]["kind"] == "session"
                           and items[0]["payload"] == {"role": "studio-game", "name": "Journey synthetic game"}
                           and store.samples() == () and store.read_document("video") == (0, None)
                           and store.document_history("video") == []
                           and studio_same_json(store.read_document("knowledge"), (expected_revision, expected_domain))
                           and studio_same_json(store.document_history("knowledge"), history[:expected_revision]),
                           "studio_authority")
            finally:
                store.close()
    finally:
        sys.path.pop(0)
    qa.require(studio_manifest(root, deadline) == before, "studio_changed")
    within_budget(deadline)


# OpenAI-Codex_JourneyEnvAL: Exception details never enter public failure codes.
DIAGNOSTIC_PHASES = frozenset((
    "preflight", "copy", "profile", "teach", "replay", "studio",
    "video_prepare", "video", "video_verify", "video_cold", "editor_prepare", "editor",
    "editor_verify", "archive", "final", "unknown",
))


def unexpected_code(phase, error):
    if type(phase) is not str or phase not in DIAGNOSTIC_PHASES:
        phase = "unknown"
    if isinstance(error, UnicodeError):
        category = "encoding"
    elif isinstance(error, TimeoutError):
        category = "timeout"
    elif isinstance(error, FileNotFoundError):
        category = "missing"
    elif isinstance(error, OSError):
        if (isinstance(error, BlockingIOError) or getattr(error, "winerror", None) in (32, 33)
                or error.errno in (errno.EBUSY, errno.EAGAIN, getattr(errno, "EWOULDBLOCK", errno.EAGAIN))):
            category = "busy"
        elif isinstance(error, PermissionError):
            category = "access"
        else:
            category = "io"
    elif isinstance(error, NameError):
        category = "name"
    elif isinstance(error, AttributeError):
        category = "attribute"
    elif isinstance(error, LookupError):
        category = "lookup"
    elif isinstance(error, TypeError):
        category = "type"
    elif isinstance(error, ValueError):
        category = "value"
    else:
        category = "other"
    return "verification_" + phase + "_" + category


@contextmanager
def diagnostic_phase(phase):
    try:
        yield
    except qa.Failure:
        raise
    except Exception as error:
        raise qa.Failure(unexpected_code(phase, error)) from None


# OpenAI-Codex_JourneyOrderAI: Keep the Studio probe bound to the original replay archive.
def verify_hosted_studio(home, child_env, system, deadline, probe, archive_hash):
    within_budget(deadline)
    archive = home / "journey.zip"
    require_archive_unchanged(archive, archive_hash)
    qa.require(not os.path.lexists(home / "studio"), "studio_exists")
    run_phase(probe, "studio", studio_environment(child_env, system), system, deadline)
    require_archive_unchanged(archive, archive_hash)
    verify_studio(home, deadline)
    within_budget(deadline)


def verify_hosted_media(executable, bundle, home, child_env, env, system, deadline, probe):
    """Prepare the fixed fixture, exercise the hosted UI, and verify its persisted result."""
    journey = sys.modules[__name__]
    with diagnostic_phase("video_prepare"):
        # OpenAI-Codex_JourneyBusAU: Media tools do not need the GUI session bus.
        media_env = dict(child_env)
        media_env.pop("DBUS_SESSION_BUS_ADDRESS", None)
        evidence = media.prepare_media(executable, bundle, home, media_env, env, system, deadline, journey)
    with diagnostic_phase("video"):
        run_phase(probe, "video", studio_environment(child_env, system), system, deadline)
    with diagnostic_phase("video_verify"):
        media.verify_media(home, evidence, deadline, journey)
    return evidence


# OpenAI-Codex_ColdWireAN: Verify cold sessions without changing the original tree.
def verify_hosted_cold(bundle, home, environment, system, deadline, evidence, engine_hash):
    """Run the packaged cold check after the hosted video result was verified."""
    journey = sys.modules[__name__]
    within_budget(deadline)
    original = tree_manifest(home / "studio", deadline)
    cold.verify_cold_video(bundle=bundle, home=home, environment=environment, system=system,
                           deadline=deadline, journey=journey, evidence=evidence, engine_hash=engine_hash)
    qa.require(tree_manifest(home / "studio", deadline) == original, "cold_video_original_changed")
    media.verify_media(home, evidence, deadline, journey)
    within_budget(deadline)


def verify_hosted_editor(home, child_env, system, deadline, probe):
    """Prepare and verify only the fixed synthetic editor fixture."""
    journey = sys.modules[__name__]
    with diagnostic_phase("editor_prepare"):
        evidence = editor.prepare_editor(home, deadline, journey)
    with diagnostic_phase("editor"):
        run_phase(probe, "editor", studio_environment(child_env, system), system, deadline)
    with diagnostic_phase("editor_verify"):
        editor.verify_editor(home, evidence, deadline, journey)

def verify_hosted_windows_profile(system, child_env, home, deadline):
    """Run the separate Windows diagnosis only after the hosted target is approved."""
    if system == "win32":
        verify_windows_profile(child_env, home, deadline)


def verify(executable):
    started = time.monotonic()
    # Leave time for owned process-tree cleanup within the overall budget.
    deadline = started + TOTAL_SECONDS - 10
    with diagnostic_phase("preflight"):
        env, system = os.environ, sys.platform
        temp, sha = approved_target(executable, env, system, platform.machine())
        engine = qa.installation_files(executable, sha, system)
        probe, expected_probe_hash = approved_probe(temp, env, system)
        verify_probe(probe, expected_probe_hash, deadline)
    with diagnostic_phase("copy"):
        original_main = file_copy_or_hash(executable, deadline)
        work = Path(tempfile.mkdtemp(prefix="shadowplayer-journey-", dir=temp))
        bundle = work / "bundle"
        owned_directory(bundle, system)
        suffix = ".exe" if system == "win32" else ""
        sandbox_engine = bundle / ("ShadowPlayerEngine" + suffix)
        sandbox_probe = bundle / ("first_journey" + suffix)
        engine_hash = file_copy_or_hash(engine, deadline, sandbox_engine)
        probe_hash = file_copy_or_hash(probe, deadline, sandbox_probe)
        qa.require(probe_hash[1] == expected_probe_hash, "probe_hash_mismatch")
        qa.require(file_copy_or_hash(sandbox_engine, deadline) == engine_hash
                   and file_copy_or_hash(sandbox_probe, deadline) == probe_hash, "copy_mismatch")
        internal = executable.parent / "_internal"
        original_tree = tree_manifest(internal, deadline)
        copied_tree = tree_manifest(internal, deadline, bundle / "_internal")
        qa.require(original_tree == copied_tree
                   and tree_manifest(bundle / "_internal", deadline) == original_tree, "copy_mismatch")
        home = work / "home"
        child_env = child_environment(env, home, system)
        archive = home / "journey.zip"
        qa.require(not os.path.lexists(archive), "archive_exists")
        home_before = tree_manifest(home, deadline)
    with diagnostic_phase("profile"):
        verify_hosted_windows_profile(system, child_env, home, deadline)
        qa.require(tree_manifest(home, deadline) == home_before, "windows_profile_modified")
        verify_engine_profile(sandbox_engine, child_env, system, deadline)
        qa.require(tree_manifest(home, deadline) == home_before, "profile_engine_modified")
        qa.require(not os.path.lexists(archive), "archive_exists")
    with private_journey_bus(work, child_env, system, deadline) as journey_env:
        with diagnostic_phase("teach"):
            run_phase(sandbox_probe, "teach", journey_env, system, deadline)
        with diagnostic_phase("archive"):
            archive_hash = archive_digest(archive)
        with diagnostic_phase("replay"):
            run_phase(sandbox_probe, "replay", journey_env, system, deadline)
        with diagnostic_phase("archive"):
            require_archive_unchanged(archive, archive_hash)
        with diagnostic_phase("studio"):
            verify_hosted_studio(home, journey_env, system, deadline, sandbox_probe, archive_hash)
        with diagnostic_phase("video"):
            evidence = verify_hosted_media(executable, bundle, home, journey_env, env, system, deadline, sandbox_probe)
        with diagnostic_phase("video_cold"):
            verify_hosted_cold(bundle, home, env, system, deadline, evidence, engine_hash)
        with diagnostic_phase("editor"):
            verify_hosted_editor(home, journey_env, system, deadline, sandbox_probe)
        with diagnostic_phase("archive"):
            require_archive_unchanged(archive, archive_hash)
    with diagnostic_phase("final"):
        qa.require(file_copy_or_hash(executable, deadline) == original_main
                   and file_copy_or_hash(engine, deadline) == engine_hash
                   and file_copy_or_hash(probe, deadline) == probe_hash
                   and file_copy_or_hash(sandbox_engine, deadline) == engine_hash
                   and file_copy_or_hash(sandbox_probe, deadline) == probe_hash
                   and tree_manifest(bundle / "_internal", deadline) == original_tree
                   and tree_manifest(internal, deadline) == original_tree, "installation_changed")
        within_budget(deadline)
        return int((time.monotonic() - started) * 1000)


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        qa.require(len(args) == 2 and args[0] == "--executable", "usage")
        elapsed = verify(Path(args[1]))
    except qa.Failure as error:
        print("NATIVE_JOURNEY_FAIL:" + error.code, file=sys.stderr)
        return 1
    except Exception as error:
        print("NATIVE_JOURNEY_FAIL:" + unexpected_code("unknown", error), file=sys.stderr)
        return 1
    print(f"NATIVE_JOURNEY_OK elapsed_ms={elapsed}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
