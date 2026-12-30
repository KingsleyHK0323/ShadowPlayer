"""Hosted-only acceptance for the installed Linux x86_64 one-folder bundle.

Run with:
    python -B tests/python/integration/verify_linux_install.py --executable /absolute/path/ShadowPlayer

This check uses only a fresh synthetic HOME, the bundle's two executables, and
their own X11 windows. Startup uses separate first-run and returning-user test
profiles. Only an unobscured, verified client is sampled in memory on the hosted
display. No images are saved or printed. No global input, game, or network is used.
"""

from __future__ import annotations

# OpenAI-Codex_LinuxPack
# OpenAI-Codex_SourceCode01
# OpenAI-Codex_SourceCode04

import argparse
from array import array
import hashlib
import importlib.metadata
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import selectors
import shutil
import signal
import stat
import struct
import subprocess
import sys
import tempfile
import time


REPOSITORY = "KingsleyHK0323/ShadowPlayer"
EXPECTED_NOTICE_TITLE_PARTS = (
    "ShadowPlayer Snapshot v1.1.1",
    "Terms, privacy and data use",
)
EXPECTED_NOTICE_TITLE = " — ".join(EXPECTED_NOTICE_TITLE_PARTS)
EXPECTED_HOME_TITLE = "ShadowPlayer"
PRACTICE_WINDOW_TITLE = "ShadowPlayer Practice"
PREFERENCE_SCHEMA = "shadowplayer-app-preferences/1"
# OpenAI-Codex_SourceCode04: Match the installed upgrade receipt exactly.
_RECEIPT_BYTES = b'{"schema":"shadowplayer-upgrade-reset/1","version":"1.1.1"}'
PROFILE_FILENAMES = ("notice-acceptance.json", "app-preferences.json", "upgrade-reset-1.1.1.json")
MAX_APP_CLIENTS = 64
MAX_CLIENT_PIXELS = 4_194_304
MAX_SURFACE_SIBLINGS = 256
MAX_SURFACE_DEPTH = 8
MAX_HOME_EVENTS = 512
# OpenAI-Codex_LinuxQABI: Emit only fixed diagnostic labels.
_QA_STAGE = "initial"
_QA_STAGES = frozenset({
    "initial", "preflight", "self_check", "x11_connect", "first_run_wait",
    "first_run_surface", "first_run_close", "practice", "returning_profile",
    "home_wait", "home_surface", "home_resources", "home_resize", "home_close",
    "final_checks",
})
PROTOCOL_VERSION = 1
SESSION_ID = "0123456789abcdef0123456789abcdef"
MAX_CAPTURE_BYTES = 4096
MAX_PROTOCOL_LINE_BYTES = 512
MAX_HOME_STAT_BYTES = 8192  # Open only the verified direct child's stat file.
# Must match practice_target.MIN_STEP_INTERVAL_SECONDS for the standalone verifier.
PRACTICE_MIN_STEP_INTERVAL_SECONDS = 0.250
_SHA_PATTERN = re.compile(r"[0-9a-f]{40}\Z")


class AcceptanceFailure(RuntimeError):
    """A fixed, non-sensitive failure code for the hosted verifier."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _require(condition: bool, code: str) -> None:
    if not condition:
        raise AcceptanceFailure(code)


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_json_constant(_value):
    raise ValueError("non-finite JSON number")


def _parse_json_line(raw: bytes, code: str) -> dict:
    _require(type(raw) is bytes and raw.endswith(b"\n"), code)
    _require(raw.count(b"\n") == 1 and b"\r" not in raw, code)
    try:
        value = json.loads(
            raw[:-1].decode("utf-8", errors="strict"),
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeError, ValueError, TypeError):
        raise AcceptanceFailure(code) from None
    _require(type(value) is dict, code)
    return value


def _is_real_path(path: Path) -> bool:
    try:
        if not path.is_absolute() or path.resolve(strict=True) != path:
            return False
        current = path
        while True:
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode):
                return False
            if current.parent == current:
                return True
            current = current.parent
    except (OSError, RuntimeError, ValueError):
        return False


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _read_os_release() -> dict[str, str]:
    values = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.startswith("#"):
                continue
            key, value = line.split("=", 1)
            values[key] = value.strip().strip('"').strip("'")
    except (OSError, UnicodeError):
        raise AcceptanceFailure("ubuntu_release") from None
    return values


def _process_names() -> set[str]:
    names = set()
    try:
        entries = tuple(os.scandir("/proc"))
    except OSError:
        raise AcceptanceFailure("hosted_display_processes") from None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            name = Path("/proc", entry.name, "comm").read_text(
                encoding="utf-8", errors="strict",
            ).strip()
        except (OSError, UnicodeError):
            continue
        if name:
            names.add(name)
    return names


def _fixture_document():
    """Read only the known synthetic fixture through the production workspace API."""
    env = os.environ
    _require(sys.platform == "linux" and sys.implementation.name == "cpython"
             and tuple(sys.version_info[:3]) == (3, 14, 11), "fixture_host")
    _require(env.get("GITHUB_ACTIONS") == "true"
             and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
             and env.get("RUNNER_OS") == "Linux"
             and env.get("GITHUB_REPOSITORY") == REPOSITORY, "fixture_host")
    run, attempt = env.get("GITHUB_RUN_ID", ""), env.get("GITHUB_RUN_ATTEMPT", "")
    _require(re.fullmatch(r"[1-9][0-9]{0,19}", run) is not None
             and re.fullmatch(r"[1-9][0-9]{0,5}", attempt) is not None
             and _SHA_PATTERN.fullmatch(env.get("GITHUB_SHA", "")) is not None,
             "fixture_host")
    temp = Path(env.get("RUNNER_TEMP", ""))
    home = Path(env.get("HOME", ""))
    expected_homes = {
        temp / f"shadowplayer-linux-{kind}-home-{run}-{attempt}"
        for kind in ("deb", "tar")
    }
    _require(_is_real_path(temp) and home in expected_homes and _is_real_path(home),
             "fixture_home")
    root = home / "Documents" / "ShadowPlayer"
    path = root / "fixture.jsonl"
    _require(_is_real_path(root) and _is_real_path(path), "fixture_path")
    try:
        for directory in (home, home / "Documents", root):
            info = directory.lstat()
            _require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid(),
                     "fixture_path")
        before = path.lstat()
        _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                 and before.st_uid == os.getuid() and stat.S_IMODE(before.st_mode) & 0o077 == 0,
                 "fixture_path")
        from shadowplayer_worker.workspace import learning_workspace
        document = learning_workspace.open_document(root, path)
        after = path.lstat()
    except (OSError, ValueError):
        raise AcceptanceFailure("fixture_read") from None
    expected = '{"kind":"synthetic-linux-retention-fixture","version":1}\n'
    _require(document.root == root and document.path == path
             and document.text == expected and not document.utf8_bom
             and document.snapshot.sha256 == hashlib.sha256(expected.encode("utf-8")).hexdigest()
             and document.snapshot.size == len(expected.encode("utf-8"))
             and (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
             == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
             "fixture_changed")
    return document.snapshot



# OpenAI-Codex_VideoInstallLinux: Load only the checked repository helper.
def _video_tools_module(environment):
    workspace = Path(environment.get("GITHUB_WORKSPACE", ""))
    repository = Path(__file__).absolute().parents[3]
    _require(workspace == repository and _is_real_path(repository), "video_helper_path")
    path = repository / "packaging" / "shared" / "video_tools.py"
    _require(_is_real_path(path), "video_helper_path")
    try:
        info = path.lstat()
    except OSError:
        raise AcceptanceFailure("video_helper_path") from None
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
             and 0 < info.st_size <= 1024 * 1024, "video_helper_path")
    spec = importlib.util.spec_from_file_location("shadowplayer_installed_video_tools", path)
    _require(spec is not None and spec.loader is not None, "video_helper_path")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _verify_installed_video_tools(executable: Path, environment) -> None:
    expected = {
        "ffmpeg": environment.get("SHADOWPLAYER_FFMPEG_SHA256"),
        "ffprobe": environment.get("SHADOWPLAYER_FFPROBE_SHA256"),
    }
    _require(all(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value)
                 for value in expected.values()), "video_expected_hash")
    try:
        helper = _video_tools_module(environment)
        actual = helper.verify_video_tools(executable.parent, platform="linux", expected=expected)
    except (OSError, ValueError, ImportError, AttributeError):
        raise AcceptanceFailure("installed_video_tools") from None
    _require(actual == expected, "installed_video_tools")

def _preflight(executable_arg: str) -> tuple[Path, Path, Path, str, str, dict[str, str]]:
    _require(sys.platform == "linux", "hosted_linux_only")
    _require(sys.implementation.name == "cpython", "python_implementation")
    _require(tuple(sys.version_info[:3]) == (3, 14, 11), "python_version")
    _require(struct.calcsize("P") == 8, "python_architecture")
    _require(platform.machine().lower() in {"x86_64", "amd64"}, "host_architecture")

    environment = os.environ
    _require(environment.get("GITHUB_ACTIONS") == "true", "github_actions_required")
    _require(environment.get("RUNNER_ENVIRONMENT") == "github-hosted", "hosted_runner_required")
    _require(environment.get("RUNNER_OS") == "Linux", "linux_runner_required")
    _require(environment.get("GITHUB_REPOSITORY") == REPOSITORY, "repository_identity")
    commit = environment.get("GITHUB_SHA", "")
    _require(_SHA_PATTERN.fullmatch(commit) is not None, "source_commit")
    release = _read_os_release()
    _require(release.get("ID") == "ubuntu" and release.get("VERSION_ID") == "24.04", "ubuntu_release")

    runner_temp_text = environment.get("RUNNER_TEMP", "")
    workspace_text = environment.get("GITHUB_WORKSPACE", "")
    home_text = environment.get("HOME", "")
    _require(bool(runner_temp_text and workspace_text and home_text), "runner_paths")
    runner_temp = Path(runner_temp_text)
    workspace = Path(workspace_text)
    home = Path(home_text)
    _require(_is_real_path(runner_temp) and runner_temp.is_dir(), "runner_temp_path")
    _require(_is_real_path(workspace) and workspace.is_dir(), "workspace_path")
    _require(_is_real_path(home) and home.is_dir(), "isolated_home")
    _require(_is_within(home, runner_temp) and home != runner_temp, "isolated_home")

    display_name = environment.get("DISPLAY", "")
    _require(re.fullmatch(r":[0-9]{1,5}(?:\.0)?", display_name) is not None, "x11_display")
    xauthority_text = environment.get("XAUTHORITY", "")
    _require(bool(xauthority_text), "xauthority_missing")
    xauthority = Path(xauthority_text)
    _require(xauthority.is_absolute() and _is_real_path(xauthority), "xauthority_path")
    try:
        xauthority_info = xauthority.lstat()
    except OSError:
        raise AcceptanceFailure("xauthority_path") from None
    _require(
        stat.S_ISREG(xauthority_info.st_mode) and xauthority_info.st_nlink == 1
        and 0 < xauthority_info.st_size <= 65536
        and xauthority_info.st_uid == os.getuid()
        and stat.S_IMODE(xauthority_info.st_mode) & 0o077 == 0
        and xauthority.parent.name.startswith("xvfb-run.")
        and (
            _is_within(xauthority, runner_temp)
            or _is_within(xauthority, Path("/tmp"))
        ),
        "xauthority_path",
    )
    _require(shutil.which("Xvfb") is not None and shutil.which("openbox") is not None,
             "xvfb_openbox_tools")
    process_names = _process_names()
    _require("Xvfb" in process_names and "openbox" in process_names, "xvfb_openbox_processes")

    try:
        xlib_version = importlib.metadata.version("python-xlib")
        pillow_version = importlib.metadata.version("Pillow")
        from PIL import Image as _PillowImage  # noqa: F401
    except (importlib.metadata.PackageNotFoundError, ImportError):
        raise AcceptanceFailure("runtime_dependencies") from None
    _require(xlib_version == "0.33" and bool(pillow_version), "runtime_dependencies")

    executable = Path(executable_arg)
    _require(executable.is_absolute() and executable.name == "ShadowPlayer", "executable_argument")
    engine = executable.parent / "ShadowPlayerEngine"
    practice = executable.parent / "ShadowPlayerPractice"
    _require(all(_is_real_path(binary) for binary in (executable, engine, practice)), "bundle_paths")
    _require(all(binary.is_file() for binary in (executable, engine, practice)), "bundle_files")
    _require(
        executable.parent == Path("/opt/shadowplayer")
        or (_is_within(executable, runner_temp) and _is_within(practice, runner_temp)),
        "bundle_location",
    )
    for binary in (executable, engine, practice):
        try:
            info = binary.lstat()
            with binary.open("rb") as stream:
                header = stream.read(20)
        except OSError:
            raise AcceptanceFailure("bundle_files") from None
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "bundle_file_identity")
        _require(os.access(binary, os.X_OK), "bundle_not_executable")
        _require(
            len(header) == 20 and header[:4] == b"\x7fELF"
            and header[4] == 2 and header[5] == 1
            and int.from_bytes(header[18:20], "little") == 62,
            "bundle_elf_architecture",
        )

    _verify_installed_video_tools(executable, environment)

    try:
        child_home = Path(tempfile.mkdtemp(
            prefix="shadowplayer-linux-launch-qa-", dir=str(home),
        ))
    except OSError:
        raise AcceptanceFailure("isolated_child_home") from None
    _require(_is_real_path(child_home) and child_home.is_dir(), "isolated_child_home")
    try:
        _require(next(child_home.iterdir(), None) is None, "isolated_child_home")
    except OSError:
        raise AcceptanceFailure("isolated_child_home") from None

    # Pass a minimal environment and only the private Xvfb authorization path.
    child_environment = {
        "PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "XDG_DATA_HOME": str(home / ".local" / "share"),
        "TMPDIR": str(child_home),
        "DISPLAY": display_name,
        "XAUTHORITY": str(xauthority),
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    return executable, practice, child_home, commit, display_name, child_environment


# OpenAI-Codex_SourceCode05
def _profile_settings(environment: dict[str, str]) -> Path:
    config_home = Path(environment["XDG_CONFIG_HOME"])
    home = Path(environment["HOME"])
    _require(_is_real_path(home) and config_home.parent == home, "profile_config_path")
    state = config_home / "ShadowPlayer"
    for directory in (config_home, state):
        try:
            details = directory.lstat()
        except FileNotFoundError:
            continue
        _require(stat.S_ISDIR(details.st_mode) and details.st_uid == os.getuid()
                 and stat.S_IMODE(details.st_mode) & 0o077 == 0, "profile_config_path")
    return state


def _require_no_first_run_settings(environment: dict[str, str]) -> None:
    state = _profile_settings(environment)
    for filename in PROFILE_FILENAMES:
        try:
            (state / filename).lstat()
        except FileNotFoundError:
            continue
        raise AcceptanceFailure("first_run_settings_written")


def _private_profile_directory(path: Path) -> bool:
    if not _is_real_path(path):
        return False
    details = path.lstat()
    return (stat.S_ISDIR(details.st_mode) and details.st_uid == os.getuid()
            and stat.S_IMODE(details.st_mode) == 0o700)


def _profile_file_identity(details) -> tuple:
    _require(stat.S_ISREG(details.st_mode) and details.st_nlink == 1
             and details.st_uid == os.getuid() and stat.S_IMODE(details.st_mode) == 0o600,
             "returning_settings_identity")
    return (details.st_dev, details.st_ino, details.st_size,
            details.st_mtime_ns, details.st_ctime_ns)


def _profile_file_signature(path: Path) -> tuple:
    _require(_is_real_path(path), "returning_settings_identity")
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with os.fdopen(os.open(path, flags), "rb") as stream:
        identity = _profile_file_identity(os.fstat(stream.fileno()))
        payload = stream.read(257)
        _require(0 < len(payload) <= 256 and identity[2] == len(payload),
                 "returning_settings_identity")
        _require(_profile_file_identity(os.fstat(stream.fileno())) == identity
                 and _profile_file_identity(path.lstat()) == identity,
                 "returning_settings_identity")
    return (*identity, hashlib.sha256(payload).digest())


def _returning_settings_snapshot(settings: Path, filenames: tuple[str, ...]) -> tuple:
    _require(_private_profile_directory(settings), "returning_settings_identity")
    with os.scandir(settings) as files:
        actual = tuple(entry.name for _, entry in zip(range(len(filenames) + 1), files))
    _require(len(actual) == len(filenames) and set(actual) == set(filenames),
             "returning_settings_identity")
    return tuple(_profile_file_signature(settings / name) for name in filenames)


def _seed_returning_settings(settings: Path, documents: dict[str, dict | bytes]) -> tuple:
    _require(tuple(documents) == PROFILE_FILENAMES, "returning_settings_contract")
    _require(_private_profile_directory(settings), "returning_settings_identity")
    with os.scandir(settings) as files:
        _require(next(files, None) is None, "returning_settings_not_empty")
    payloads = {}
    for filename, document in documents.items():
        if filename == "upgrade-reset-1.1.1.json":
            _require(type(document) is bytes and document == _RECEIPT_BYTES, "returning_settings_contract")
            payloads[filename] = document
        else:
            _require(type(document) is dict, "returning_settings_contract")
            payloads[filename] = json.dumps(document, ensure_ascii=True, separators=(",", ":")).encode("ascii")
    for filename, payload in payloads.items():
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with os.fdopen(os.open(settings / filename, flags, 0o600), "wb") as stream:
            _require(stream.write(payload) == len(payload), "returning_settings_identity")
    snapshot = _returning_settings_snapshot(settings, tuple(payloads))
    _require(all(signature[2] == len(payload) and signature[-1] == hashlib.sha256(payload).digest()
                 for signature, payload in zip(snapshot, payloads.values(), strict=True)),
             "returning_settings_identity")
    return snapshot


def _new_returning_profile(runner_temp: Path, environment: dict[str, str]) -> tuple:
    from shadowplayer_worker.app.desktop_shell import load_update_permission
    from shadowplayer_worker.privacy.linux_storage import require_local_path
    from shadowplayer_worker.privacy.privacy_notice import NOTICE_VERSION, notice_is_current

    original_home = Path(environment["HOME"])
    _require(_is_real_path(runner_temp) and original_home.parent == runner_temp
             and _private_profile_directory(original_home), "returning_profile_parent")
    try:
        require_local_path(runner_temp)
        home = Path(tempfile.mkdtemp(prefix="shadowplayer-linux-returning-qa-", dir=runner_temp))
        _require(home.parent == runner_temp and home != original_home
                 and home.name.startswith("shadowplayer-linux-returning-qa-")
                 and _private_profile_directory(home),
                 "returning_profile_path")
        with os.scandir(home) as entries:
            _require(next(entries, None) is None, "returning_profile_path")
        child_environment = dict(environment, HOME=str(home))
        for key, name in (
            ("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"),
            ("XDG_DATA_HOME", "data"), ("XDG_STATE_HOME", "state"),
            ("XDG_RUNTIME_DIR", "runtime"), ("TMPDIR", "tmp"),
        ):
            directory = home / name
            directory.mkdir(mode=0o700)
            _require(_private_profile_directory(directory), "returning_profile_path")
            child_environment[key] = str(directory)
        settings = _profile_settings(child_environment)
        settings.mkdir(mode=0o700)
        require_local_path(settings)
        documents = {
            "notice-acceptance.json": {"version": NOTICE_VERSION},
            "app-preferences.json": {
                "schema": PREFERENCE_SCHEMA, "storage_consent": False, "update_check_permission": False,
            },
            "upgrade-reset-1.1.1.json": _RECEIPT_BYTES,
        }
        initial = _seed_returning_settings(settings, documents)
        _require(notice_is_current(settings / "notice-acceptance.json")
                 and load_update_permission(settings / "app-preferences.json", PREFERENCE_SCHEMA) is False,
                 "returning_settings_contract")
    except (OSError, ValueError):
        raise AcceptanceFailure("returning_profile_path") from None
    # Hosted teardown owns the profile. This verifier never removes it.
    return child_environment, settings, tuple(documents), initial


def _stop_direct_process(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        process.send_signal(signal.SIGTERM)
        process.wait(timeout=2.0)
        return
    except (OSError, subprocess.TimeoutExpired):
        pass
    if process.poll() is None:
        try:
            process.kill()
            process.wait(timeout=2.0)
        except (OSError, subprocess.TimeoutExpired):
            pass


def _capture_bounded(argv: list[str], *, cwd: Path, environment: dict[str, str],
                     timeout: float, code: str) -> tuple[int, bytes, bytes]:
    try:
        process = subprocess.Popen(
            argv, cwd=str(cwd), env=environment, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, shell=False, close_fds=True,
        )
    except OSError:
        raise AcceptanceFailure(code) from None
    captured = {"stdout": bytearray(), "stderr": bytearray()}
    selector = selectors.DefaultSelector()
    try:
        for name, stream in (("stdout", process.stdout), ("stderr", process.stderr)):
            os.set_blocking(stream.fileno(), False)
            selector.register(stream, selectors.EVENT_READ, name)
        deadline = time.monotonic() + timeout
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AcceptanceFailure(code)
            for key, _mask in selector.select(min(remaining, 0.25)):
                try:
                    block = os.read(key.fileobj.fileno(), 1024)
                except BlockingIOError:
                    continue
                if not block:
                    selector.unregister(key.fileobj)
                    continue
                target = captured[key.data]
                target.extend(block)
                if len(target) > MAX_CAPTURE_BYTES:
                    raise AcceptanceFailure(code)
        try:
            return_code = process.wait(timeout=max(0.0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise AcceptanceFailure(code) from None
        return return_code, bytes(captured["stdout"]), bytes(captured["stderr"])
    except AcceptanceFailure:
        _stop_direct_process(process)
        raise
    finally:
        selector.close()
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()
        if process.poll() is None:
            _stop_direct_process(process)


def _expect_self_check(binary: Path, *, app: str, commit: str,
                       environment: dict[str, str], gui: bool) -> None:
    code = "gui_self_check" if gui else "practice_self_check"
    return_code, stdout, stderr = _capture_bounded(
        [str(binary), "--self-check"], cwd=binary.parent,
        environment=environment, timeout=30.0, code=code,
    )
    _require(return_code == 0 and stderr == b"", code)
    payload = _parse_json_line(stdout, code)
    if gui:
        _require(
            set(payload) == {"schema", "app", "commit", "languages", "notice", "workspace"}
            and type(payload.get("schema")) is int and payload["schema"] == 1
            and payload.get("app") == app and payload.get("commit") == commit
            and type(payload.get("languages")) is int and payload["languages"] == 5
            and payload.get("notice") is True and payload.get("workspace") is True,
            code,
        )
    else:
        _require(
            set(payload) == {"schema", "app", "commit", "child"}
            and type(payload.get("schema")) is int and payload["schema"] == 1
            and payload.get("app") == app and payload.get("commit") == commit
            and payload.get("child") is True,
            code,
        )


def _x11_connection():
    try:
        from Xlib import X, Xatom, display
        from Xlib.protocol import event as xevent
        connection = display.Display()
        root = connection.screen().root
        support = root.get_full_property(
            connection.intern_atom("_NET_SUPPORTING_WM_CHECK"), X.AnyPropertyType,
        )
        client_list_atom = connection.intern_atom("_NET_CLIENT_LIST")
    except Exception:
        raise AcceptanceFailure("x11_connection") from None
    _require(support is not None and len(support.value) == 1, "x11_window_manager")
    _client_window_ids(root, client_list_atom, Xatom)
    return connection, root, X, Xatom, xevent, client_list_atom


def _client_window_ids(root, client_list_atom: int, Xatom) -> tuple[int, ...]:
    try:
        prop = root.get_full_property(client_list_atom, Xatom.WINDOW)
    except Exception:
        raise AcceptanceFailure("x11_client_list_read") from None
    # python-xlib decodes a 32-bit property to an unsigned array, even when empty.
    values = getattr(prop, "value", None)
    _require(
        getattr(prop, "property_type", None) == Xatom.WINDOW
        and getattr(prop, "format", None) == 32
        and getattr(prop, "bytes_after", None) == 0
        and isinstance(values, array) and values.typecode in ("I", "L")
        and values.itemsize == 4,
        "x11_client_list_invalid",
    )
    ids = tuple(values)
    _require(0 not in ids and len(set(ids)) == len(ids), "x11_client_list_invalid")
    return ids


def _pid_for_window(window, pid_atom: int, Xatom) -> int | None:
    try:
        prop = window.get_full_property(pid_atom, Xatom.CARDINAL)
        if prop is None or len(prop.value) != 1:
            return None
        return int(prop.value[0])
    except Exception:
        return None


# OpenAI-Codex_LinuxQABI
class _WindowDisappeared(AcceptanceFailure):
    """The X server reports that the observed window no longer exists."""


def _window_title(window, connection, Xatom) -> str | None:
    from Xlib.error import BadWindow

    try:
        name_atom = connection.intern_atom("_NET_WM_NAME")
        utf8_atom = connection.intern_atom("UTF8_STRING")
        prop = window.get_full_property(name_atom, utf8_atom)
        if prop is None:
            prop = window.get_full_property(connection.intern_atom("WM_NAME"), Xatom.STRING)
        if prop is None:
            return None
        return bytes(prop.value).decode("utf-8", errors="strict")
    except BadWindow:
        raise _WindowDisappeared("gui_window_changed") from None
    except (UnicodeError, TypeError, ValueError):
        return None


def _find_owned_visible_window(connection, root, pid: int, *, X, Xatom,
                               client_list_atom: int,
                               expected_window_id: int | None = None):
    candidates = _client_window_ids(root, client_list_atom, Xatom)
    if expected_window_id is not None:
        if expected_window_id not in candidates:
            return None
        candidates = (expected_window_id,)
    pid_atom = connection.intern_atom("_NET_WM_PID")
    for window_id in candidates:
        try:
            window = connection.create_resource_object("window", int(window_id))
            if _pid_for_window(window, pid_atom, Xatom) != pid:
                continue
            attributes = window.get_attributes()
            if attributes.map_state != X.IsViewable:
                continue
            title = _window_title(window, connection, Xatom)
            if title is not None:
                return int(window_id), title, window
        except Exception:
            continue
    return None


def _wait_for_owned_window(connection, root, process: subprocess.Popen, *,
                           X, Xatom, client_list_atom: int, title_parts: tuple[str, ...],
                           window_id: int | None = None, timeout: float = 20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _require(process.poll() is None, "window_process_exited")
        try:
            connection.sync()
        except Exception:
            raise AcceptanceFailure("x11_connection") from None
        result = _find_owned_visible_window(
            connection, root, process.pid, X=X, Xatom=Xatom,
            client_list_atom=client_list_atom, expected_window_id=window_id,
        )
        if result is not None and all(part in result[1] for part in title_parts):
            return result
        time.sleep(0.1)
    raise AcceptanceFailure("owned_window_timeout")


def _checked_window_request(connection, request, code, *args, **options) -> None:
    failed = False

    def reject(_error, _request):
        nonlocal failed
        failed = True
        return 1

    try:
        request(*args, onerror=reject, **options)
        connection.sync()
    except Exception:
        raise AcceptanceFailure(code) from None
    _require(not failed, code)


def _request_close(connection, window, *, X, Xatom, xevent) -> None:
    protocols_atom = connection.intern_atom("WM_PROTOCOLS")
    delete_atom = connection.intern_atom("WM_DELETE_WINDOW")
    try:
        protocols = window.get_full_property(protocols_atom, Xatom.ATOM)
    except Exception:
        raise AcceptanceFailure("window_close_protocol") from None
    _require(protocols is not None and delete_atom in tuple(int(v) for v in protocols.value),
             "window_close_protocol")
    try:
        close_message = xevent.ClientMessage(
            window=window,
            client_type=protocols_atom,
            data=(32, [delete_atom, X.CurrentTime, 0, 0, 0]),
        )
    except Exception:
        raise AcceptanceFailure("window_close_send") from None
    _checked_window_request(
        connection, window.send_event, "window_close_send",
        close_message, event_mask=X.NoEventMask, propagate=False,
    )


def _wait_for_exit(process: subprocess.Popen, *, code: str, timeout: float) -> None:
    try:
        return_code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        _stop_direct_process(process)
        raise AcceptanceFailure(code) from None
    _require(return_code == 0, code)


def _wait_window_removed(root, window_id: int, Xatom, *, client_list_atom: int,
                         code: str) -> None:
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        if window_id not in _client_window_ids(root, client_list_atom, Xatom):
            return
        time.sleep(0.05)
    raise AcceptanceFailure(code)


def _image_identity(details) -> tuple:
    _require(stat.S_ISREG(details.st_mode) and details.st_nlink == 1, "gui_image_identity")
    return (details.st_dev, details.st_ino, details.st_size,
            details.st_mtime_ns, details.st_ctime_ns)


def _require_running_image(process: subprocess.Popen, expected_image: tuple) -> None:
    _require(type(process.pid) is int and process.pid > 0 and process.poll() is None,
             "window_process_exited")
    try:
        identity = _image_identity((Path("/proc") / str(process.pid) / "exe").stat())
    except OSError:
        raise AcceptanceFailure("gui_image_identity") from None
    _require(identity == expected_image, "gui_image_identity")


# OpenAI-Codex_SourceCode04
def _sample_timestamp_ns() -> int | None:
    """Optional diagnostic clock; never change acceptance on a clock failure."""
    try:
        value = time.monotonic_ns()
        return value if type(value) is int and value >= 0 else None
    except Exception:
        return None


def _sample_elapsed_ms(start: int | None, end: int | None) -> int | None:
    if start is None or end is None or end < start:
        return None
    return (end - start) // 1_000_000


def _installed_home_resources(process: subprocess.Popen, image: tuple) -> tuple[int | None, int | None]:
    """Sample only the verified direct child; a missing metric stays unavailable."""
    try:
        _require_running_image(process, image)
        pid = process.pid
        with open(Path("/proc") / str(pid) / "stat", "rb") as stream:
            raw = stream.read(MAX_HOME_STAT_BYTES + 1)
        _require_running_image(process, image)
        if len(raw) > MAX_HOME_STAT_BYTES or not raw.startswith(str(pid).encode("ascii") + b" ("):
            return None, None
        _head, separator, tail = raw.rpartition(b") ")
        fields = tail.split()
        if not separator or len(fields) < 22 or fields[0] not in (
            b"R", b"S", b"D", b"T", b"t", b"W", b"K", b"P", b"I",
        ):
            return None, None

        def number(value: bytes) -> int | None:
            return int(value) if len(value) <= 20 and value.isdigit() else None

        def unit(name: str) -> int | None:
            try:
                value = os.sysconf(name)
                return value if type(value) is int and value > 0 else None
            except Exception:
                return None

        user_ticks, kernel_ticks, resident_pages = (
            number(fields[11]), number(fields[12]), number(fields[21]),
        )
        ticks_per_second, bytes_per_page = unit("SC_CLK_TCK"), unit("SC_PAGE_SIZE")
        rss = resident_pages * bytes_per_page if resident_pages is not None and bytes_per_page else None
        cpu = ((user_ticks + kernel_ticks) * 1000 // ticks_per_second
               if user_ticks is not None and kernel_ticks is not None and ticks_per_second else None)
        return rss, cpu
    except Exception:
        # Diagnostics must not turn an otherwise valid installation into a failure.
        return None, None


# OpenAI-Codex_SourceCode02: sample only the verified installed home process.
def _installed_home_idle_sample(process, image, *, clock=None, pause=None, resources=None):
    clock = _sample_timestamp_ns if clock is None else clock
    pause = time.sleep if pause is None else pause
    resources = _installed_home_resources if resources is None else resources
    _require_running_image(process, image)
    started = clock()
    rss_start, cpu_start = resources(process, image)
    pause(3.0)
    finished = clock()
    _require_running_image(process, image)
    rss_end, cpu_end = resources(process, image)
    _require_running_image(process, image)
    elapsed = _sample_elapsed_ms(started, finished)
    delta = (cpu_end - cpu_start if elapsed is not None and type(cpu_start) is int
             and type(cpu_end) is int and 0 <= cpu_start <= cpu_end else None)
    return elapsed, delta, rss_start, rss_end


def _installed_home_idle_sample_line(sample):
    def metric(value):
        return str(value) if type(value) is int and value >= 0 else "unavailable"

    elapsed, delta, rss_start, rss_end = sample
    return (f"INSTALLED_HOME_IDLE_SAMPLE elapsed_ms={metric(elapsed)} cpu_delta_ms={metric(delta)} "
            f"rss_start_bytes={metric(rss_start)} rss_end_bytes={metric(rss_end)}")


def _installed_home_sample_line(sample: tuple[int | None, ...]) -> str:
    def metric(value: int | None) -> str:
        return str(value) if type(value) is int and value >= 0 else "unavailable"

    startup, rss, cpu, close = sample
    return (f"INSTALLED_HOME_SAMPLE startup_ms={metric(startup)} rss_bytes={metric(rss)} "
            f"cpu_ms={metric(cpu)} close_ms={metric(close)}")


def _installed_clients(connection, root, pid: int, *, X, Xatom, client_list_atom: int):
    clients = _client_window_ids(root, client_list_atom, Xatom)
    _require(len(clients) <= MAX_APP_CLIENTS, "gui_client_limit")
    owned = []
    pid_atom = connection.intern_atom("_NET_WM_PID")
    for window_id in clients:
        try:
            window = connection.create_resource_object("window", window_id)
            prop = window.get_full_property(pid_atom, Xatom.CARDINAL)
            if prop is None or tuple(prop.value) != (pid,):
                continue
            _require(prop.property_type == Xatom.CARDINAL and prop.format == 32
                     and prop.bytes_after == 0, "gui_window_pid")
            if window.get_attributes().map_state == X.IsViewable:
                owned.append((window_id, window))
        except AcceptanceFailure:
            raise
        except Exception:
            # A withdrawing client can disappear between the two X11 reads.
            _require(window_id not in _client_window_ids(root, client_list_atom, Xatom),
                     "gui_client_read")
    return owned


def _require_app_client(connection, window, title: str, *, Xatom) -> None:
    # Slint has no Tk class contract. PID and image are checked independently.
    _require(_window_title(window, connection, Xatom) == title, "gui_window_title")


# OpenAI-Codex_linux_title_o
def _wait_installed_client(process, image, connection, root, *, X, Xatom,
                           client_list_atom, title, allow_notice_transition=False):
    # Only returning-home startup may move from the exact notice title to home.
    _require(not allow_notice_transition or title == EXPECTED_HOME_TITLE, "gui_window_contract")
    deadline = time.monotonic() + 20.0
    window_id = None
    saw_notice = False
    while time.monotonic() < deadline:
        _require_running_image(process, image)
        clients = _installed_clients(
            connection, root, process.pid, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
        )
        _require(len(clients) <= 1, "gui_window_ambiguous")
        if not clients:
            _require(window_id is None, "gui_window_changed")
        else:
            current_id, window = clients[0]
            if window_id is None:
                window_id = current_id
            _require(current_id == window_id, "gui_window_changed")
            observed = _window_title(window, connection, Xatom)
            if observed == title:
                # Recheck the exact final title and executable identity before use.
                _require_app_client(connection, window, title, Xatom=Xatom)
                _require_running_image(process, image)
                return window_id, window
            if observed is None:
                _require(not saw_notice, "gui_window_title_unavailable")
            elif allow_notice_transition and observed == EXPECTED_NOTICE_TITLE:
                saw_notice = True
            else:
                raise AcceptanceFailure("gui_window_title")
        time.sleep(0.1)
    if saw_notice:
        raise AcceptanceFailure("gui_home_notice_timeout")
    if window_id is not None:
        raise AcceptanceFailure("gui_window_title_unavailable")
    raise AcceptanceFailure("owned_window_timeout")


def _start_installed_app(executable: Path, environment: dict[str, str]) -> subprocess.Popen:
    try:
        return subprocess.Popen(
            [str(executable)], cwd=str(executable.parent), env=environment,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, shell=False, close_fds=True,
        )
    except OSError:
        raise AcceptanceFailure("gui_launch") from None


def _check_gui_window(executable: Path, *, environment: dict[str, str], image: tuple,
                      connection, root, X, Xatom, xevent, client_list_atom: int) -> None:
    global _QA_STAGE
    _QA_STAGE = "first_run_wait"
    _require_no_first_run_settings(environment)
    process = _start_installed_app(executable, environment)
    try:
        window_id, window = _wait_installed_client(
            process, image, connection, root, X=X, Xatom=Xatom,
            client_list_atom=client_list_atom, title=EXPECTED_NOTICE_TITLE,
        )
        _require_running_image(process, image)
        _QA_STAGE = "first_run_surface"
        def read_notice():
            return _read_home(process, image, connection, root, window_id, X=X, Xatom=Xatom,
                              client_list_atom=client_list_atom, title=EXPECTED_NOTICE_TITLE)

        visible = _wait_stable_home_layout(
            read_notice, timeout=5.0, accepts=lambda surface: surface is not None,
        )
        _require(visible is not None, "notice_empty_content")
        _QA_STAGE = "first_run_close"
        _request_close(connection, window, X=X, Xatom=Xatom, xevent=xevent)
        deadline = time.monotonic() + 5.0
        while process.poll() is None and time.monotonic() < deadline:
            clients = _installed_clients(
                connection, root, process.pid, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
            )
            for candidate_id, candidate in clients:
                _require(candidate_id == window_id, "first_run_unexpected_window")
                try:
                    observed_title = _window_title(candidate, connection, Xatom)
                except _WindowDisappeared:
                    # Only the already verified closing window may disappear here.
                    # Exit and the empty client list are still checked below.
                    continue
                _require(observed_title == EXPECTED_NOTICE_TITLE, "first_run_unexpected_window")
            time.sleep(0.05)
        _require(process.poll() == 0, "gui_stop")
        _wait_window_removed(root, window_id, Xatom, client_list_atom=client_list_atom,
                             code="gui_window_persisted")
        _require(not _installed_clients(
            connection, root, process.pid, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
        ), "first_run_unexpected_window")
        _require_no_first_run_settings(environment)
    finally:
        if process.poll() is None:
            _stop_direct_process(process)


# OpenAI-Codex_SourceCode04
def _client_unobscured(window, root, *, X) -> bool:
    """Check clipping and stacking using window metadata only, under a server grab."""
    children = window.query_tree().children
    _require(len(children) <= MAX_SURFACE_SIBLINGS, "home_surface_limit")
    for child in children:
        attrs = child.get_attributes()
        if attrs.map_state == X.IsViewable and attrs.win_class == X.InputOutput:
            return False
    size = window.get_geometry()
    left, top, right, bottom = 0, 0, size.width, size.height
    branch = window
    for _ in range(MAX_SURFACE_DEPTH):
        tree = branch.query_tree()
        parent = tree.parent
        _require(parent is not None and parent.id != 0, "home_surface_tree")
        geometry = branch.get_geometry()
        left += geometry.x + geometry.border_width
        right += geometry.x + geometry.border_width
        top += geometry.y + geometry.border_width
        bottom += geometry.y + geometry.border_width
        parent_size = parent.get_geometry()
        if not (0 <= left < right <= parent_size.width and 0 <= top < bottom <= parent_size.height):
            return False
        siblings = parent.query_tree().children
        _require(len(siblings) <= MAX_SURFACE_SIBLINGS, "home_surface_limit")
        ids = [child.id for child in siblings]
        _require(ids.count(branch.id) == 1, "home_surface_tree")
        # X11 lists children from bottom to top. Never read a sibling's pixels.
        for sibling in siblings[ids.index(branch.id) + 1:]:
            attrs = sibling.get_attributes()
            if attrs.map_state != X.IsViewable or attrs.win_class != X.InputOutput:
                continue
            rect = sibling.get_geometry()
            if (left < rect.x + rect.width + 2 * rect.border_width and right > rect.x
                    and top < rect.y + rect.height + 2 * rect.border_width and bottom > rect.y):
                return False
        if parent.id == root.id:
            return True
        branch = parent
    raise AcceptanceFailure("home_surface_limit")


def _surface_visual_id(value):
    # OpenAI-Codex_LinuxSurfaceO: Xlib may expose a resource or its integer ID.
    identifier = getattr(value, "id", value)
    _require(type(identifier) is int and identifier > 0, "home_surface_visual")
    return identifier


def _surface_layout(info, root_id, visual_id, depth):
    """Accept only the standard 32-bit storage layout with byte-aligned RGB."""
    # OpenAI-Codex_LinuxSurfaceO: depth and storage size are distinct in X11.
    _require(depth in (24, 32) and info.image_byte_order in (0, 1), "home_surface_format")
    formats = [fmt for fmt in info.pixmap_formats if fmt.depth == depth]
    _require(len(formats) == 1 and formats[0].bits_per_pixel == 32
             and formats[0].scanline_pad == 32, "home_surface_format")
    visual_id = _surface_visual_id(visual_id)
    visuals = [visual for screen in info.roots if getattr(screen.root, "id", screen.root) == root_id
               for item in screen.allowed_depths if item.depth == depth
               for visual in item.visuals if visual.visual_id == visual_id]
    _require(len(visuals) == 1 and visuals[0].visual_class == 4
             and (visuals[0].red_mask, visuals[0].green_mask, visuals[0].blue_mask)
             == (0xff0000, 0x00ff00, 0x0000ff), "home_surface_visual")
    return info.image_byte_order


def _surface_signature(data: bytes, width: int, height: int, depth: int, byte_order: int, region=None):
    """Return a bounded, nonuniform client fingerprint without retaining pixels."""
    _require(depth in (24, 32) and byte_order in (0, 1) and len(data) == width * height * 4,
             "home_surface_format")
    # Compare the same client coordinates before and after resizing.
    sample_width, sample_height = region or (width - 160 if width >= 960 else width, height)
    _require(0 < sample_width <= width and 0 < sample_height <= height, "home_surface_format")
    pixels = memoryview(data)
    digest = hashlib.sha256()
    colors = set()
    previous = None
    horizontal = vertical = False
    for row in range(48):
        y = min(sample_height - 1, (2 * row + 1) * sample_height // 96)
        current = []
        for col in range(64):
            x = min(sample_width - 1, (2 * col + 1) * sample_width // 128)
            offset = (y * width + x) * 4 + (0 if byte_order == 0 else 1)
            color = bytes(pixels[offset:offset + 3])
            # Ignore the unused/alpha byte even for depth 32.
            if byte_order == 0:
                color = color[::-1]
            digest.update(color)
            if len(colors) < 4:
                colors.add(color)
            if current and current[-1] != color:
                horizontal = True
            if previous is not None and previous[col] != color:
                vertical = True
            current.append(color)
        previous = current
    if len(colors) < 3 or not horizontal or not vertical:
        return None
    return digest.digest()


def _client_surface(connection, root, window, pid, title, *, X, Xatom, client_list_atom, region=None):
    """Read only the unobscured, verified client while X11 stacking is stable."""
    grabbed = False
    try:
        connection.grab_server()
        grabbed = True
        connection.sync()
        if window.id not in _client_window_ids(root, client_list_atom, Xatom):
            return None
        if _pid_for_window(window, connection.intern_atom("_NET_WM_PID"), Xatom) != pid:
            return None
        _require_app_client(connection, window, title, Xatom=Xatom)
        active = root.get_full_property(connection.intern_atom("_NET_ACTIVE_WINDOW"), Xatom.WINDOW)
        state = window.get_full_property(connection.intern_atom("WM_STATE"), X.AnyPropertyType)
        attrs = window.get_attributes()
        if (active is None or tuple(active.value) != (window.id,)
                or state is None or not len(state.value) or int(state.value[0]) != 1
                or attrs.map_state != X.IsViewable or attrs.win_class != X.InputOutput):
            return None
        geometry = window.get_geometry()
        width, height = geometry.width, geometry.height
        _require(0 < width <= 4096 and 0 < height <= 4096
                 and width * height <= MAX_CLIENT_PIXELS, "home_geometry")
        if not _client_unobscured(window, root, X=X):
            return None
        # GetImage is issued on the client drawable only, never on the root.
        byte_order = _surface_layout(connection.display.info, root.id, attrs.visual, geometry.depth)
        image = window.get_image(0, 0, width, height, X.ZPixmap, 0xffffffff)
        _require(image is not None, "home_surface_read")
        _require(image.depth == geometry.depth
                 and _surface_visual_id(image.visual) == _surface_visual_id(attrs.visual),
                 "home_surface_visual")
        data, depth = image.data, image.depth
    except AcceptanceFailure:
        raise
    except Exception:
        raise AcceptanceFailure("home_surface_read") from None
    finally:
        if grabbed:
            connection.ungrab_server()
            connection.flush()
    signature = _surface_signature(data, width, height, depth, byte_order, region)
    return None if signature is None else ((width, height), signature)


def _read_home(process, image, connection, root, window_id, *, X, Xatom, client_list_atom,
               title=EXPECTED_HOME_TITLE, region=None):
    _require_running_image(process, image)
    clients = _installed_clients(
        connection, root, process.pid, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
    )
    _require(len(clients) == 1 and clients[0][0] == window_id, "home_client_changed")
    window = clients[0][1]
    _require_app_client(connection, window, title, Xatom=Xatom)
    surface = _client_surface(connection, root, window, process.pid, title, X=X, Xatom=Xatom,
                              client_list_atom=client_list_atom, region=region)
    _require_running_image(process, image)
    return window, surface


# OpenAI-Codex_SourceCode04
def _wait_stable_home_layout(read_home, *, timeout, accepts):
    """Require the same qualifying layout in two successive X11 observations."""
    deadline = time.monotonic() + timeout
    previous = None
    while time.monotonic() < deadline:
        window, layout = read_home()
        if accepts(layout):
            if layout == previous and time.monotonic() < deadline:
                return window, layout
            previous = layout
        else:
            previous = None
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(0.1, remaining))
    return None


def _home_resize_notification(connection, window_id, size, *, X):
    """Drain a bounded batch from this connection and match the real client resize."""
    try:
        queued = connection.pending_events()
        _require(0 <= queued <= MAX_HOME_EVENTS, "home_resize_event_limit")
        observed = False
        for _ in range(queued):
            event = connection.next_event()
            if (size is not None and event.type == X.ConfigureNotify and not event.send_event
                    and event.window.id == window_id and (event.width, event.height) == size):
                observed = True
        return observed
    except AcceptanceFailure:
        raise
    except Exception:
        raise AcceptanceFailure("home_resize_event_read") from None


def _resize_home(connection, read_home, window_id, window, size, controls, *, X):
    # A configure notification alone does not prove that Slint repainted.
    _home_resize_notification(connection, window_id, None, X=X)
    _checked_window_request(connection, window.configure, "home_resize_request", width=size[0])
    acknowledged = False

    def responds(layout):
        nonlocal acknowledged
        if _home_resize_notification(connection, window_id, size, X=X):
            acknowledged = True
        if not acknowledged or layout is None:
            return False
        current_size, fingerprint = layout
        return current_size == size and fingerprint != controls

    settled = _wait_stable_home_layout(read_home, timeout=6.0, accepts=responds)
    if settled is None:
        raise AcceptanceFailure("home_resize_no_surface_response" if acknowledged
                                else "home_resize_not_observed")
    return settled


def _check_installed_home(executable: Path, *, environment: dict[str, str], image: tuple,
                          connection, root, X, Xatom, xevent, client_list_atom: int) -> tuple[
                              int | None, int | None, int | None, int | None,
                              tuple[int | None, int | None, int | None, int | None],
                          ]:
    global _QA_STAGE
    _QA_STAGE = "home_wait"
    startup_started = _sample_timestamp_ns()
    process = _start_installed_app(executable, environment)
    try:
        window_id, _window = _wait_installed_client(
            process, image, connection, root, X=X, Xatom=Xatom,
            client_list_atom=client_list_atom, title=EXPECTED_HOME_TITLE,
            allow_notice_transition=True,
        )
        _QA_STAGE = "home_surface"
        region = None

        def read_home():
            return _read_home(process, image, connection, root, window_id, X=X, Xatom=Xatom,
                              client_list_atom=client_list_atom, region=region)

        initial = _wait_stable_home_layout(
            read_home, timeout=5.0, accepts=lambda layout: layout is not None,
        )
        startup_finished = _sample_timestamp_ns()
        _require(initial is not None, "home_empty_content")
        _QA_STAGE = "home_resources"
        rss_bytes, cpu_ms = _installed_home_resources(process, image)
        idle_sample = _installed_home_idle_sample(process, image)
        window, (original_size, controls) = initial
        width, height = original_size
        resized_size = (width - 160 if width >= 960 else width + 160, height)
        region = (min(width, resized_size[0]), height)
        original_fingerprint = controls
        _QA_STAGE = "home_resize"
        _checked_window_request(
            connection, window.change_attributes, "home_resize_watch", event_mask=X.StructureNotifyMask,
        )
        # Confirm a stable client repaint in both resize directions.
        window, (_, controls) = _resize_home(
            connection, read_home, window_id, window, resized_size, controls, X=X,
        )
        _resize_home(connection, read_home, window_id, window, original_size, controls, X=X)
        window, layout = read_home()
        _require(layout is not None and layout == (original_size, original_fingerprint),
                 "home_resize_restore_unstable")
        _QA_STAGE = "home_close"
        close_started = _sample_timestamp_ns()
        _request_close(connection, window, X=X, Xatom=Xatom, xevent=xevent)
        _wait_for_exit(process, code="home_stop", timeout=5.0)
        close_finished = _sample_timestamp_ns()
        _wait_window_removed(root, window_id, Xatom, client_list_atom=client_list_atom,
                             code="home_window_persisted")
        _require(not _installed_clients(
            connection, root, process.pid, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
        ), "home_window_persisted")
        return (_sample_elapsed_ms(startup_started, startup_finished), rss_bytes, cpu_ms,
                _sample_elapsed_ms(close_started, close_finished), idle_sample)
    finally:
        if process.poll() is None:
            _stop_direct_process(process)


class _PracticePipeReader:
    """Read only the private child JSONL pipe with a strict byte cap."""

    def __init__(self, process: subprocess.Popen):
        self.process = process
        self.stdout_buffer = bytearray()
        self.selector = selectors.DefaultSelector()
        self.closed = set()
        for stream, name in ((process.stdout, "stdout"), (process.stderr, "stderr")):
            os.set_blocking(stream.fileno(), False)
            self.selector.register(stream, selectors.EVENT_READ, name)

    def read_line(self, *, timeout: float, code: str) -> bytes:
        deadline = time.monotonic() + timeout
        while True:
            newline = self.stdout_buffer.find(b"\n")
            if newline >= 0:
                _require(newline + 1 <= MAX_PROTOCOL_LINE_BYTES, code)
                line = bytes(self.stdout_buffer[:newline + 1])
                del self.stdout_buffer[:newline + 1]
                return line
            _require(len(self.stdout_buffer) <= MAX_PROTOCOL_LINE_BYTES, code)
            _require(self.process.poll() is None, code)
            remaining = deadline - time.monotonic()
            _require(remaining > 0, code)
            for key, _mask in self.selector.select(min(remaining, 0.25)):
                try:
                    block = os.read(key.fileobj.fileno(), MAX_PROTOCOL_LINE_BYTES + 1)
                except BlockingIOError:
                    continue
                if key.data == "stderr" and block:
                    raise AcceptanceFailure(code)
                if not block:
                    self.selector.unregister(key.fileobj)
                    self.closed.add(key.data)
                    continue
                if key.data == "stdout":
                    self.stdout_buffer.extend(block)
                    _require(len(self.stdout_buffer) <= MAX_PROTOCOL_LINE_BYTES, code)

    def close(self) -> None:
        self.selector.close()


def _write_protocol(process: subprocess.Popen, message: dict, code: str) -> None:
    try:
        line = (json.dumps(message, separators=(",", ":"), ensure_ascii=True) + "\n").encode("ascii")
        _require(len(line) <= MAX_PROTOCOL_LINE_BYTES, code)
        process.stdin.write(line)
        process.stdin.flush()
    except (OSError, UnicodeError, TypeError, ValueError):
        raise AcceptanceFailure(code) from None


def _check_practice_child(binary: Path, *, environment: dict[str, str],
                          connection, root, X, Xatom, client_list_atom: int) -> None:
    code = "practice_protocol"
    try:
        process = subprocess.Popen(
            [str(binary), "--practice-child"], cwd=str(binary.parent), env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            shell=False, close_fds=True,
        )
    except OSError:
        raise AcceptanceFailure("practice_launch") from None
    reader = _PracticePipeReader(process)
    try:
        _write_protocol(process, {
            "v": PROTOCOL_VERSION,
            "session": SESSION_ID,
            "seq": 0,
            "op": "open",
            "group": "training",
            "index": 0,
        }, code)
        opened = _parse_json_line(reader.read_line(timeout=6.0, code=code), code)
        _require(
            set(opened) == {"v", "session", "seq", "status", "hwnd"}
            and type(opened.get("v")) is int and opened["v"] == PROTOCOL_VERSION
            and opened.get("session") == SESSION_ID
            and type(opened.get("seq")) is int and opened["seq"] == 0
            and opened.get("status") == "idle"
            and type(opened.get("hwnd")) is int and opened["hwnd"] > 0,
            code,
        )
        window_id, title, _window = _wait_for_owned_window(
            connection, root, process, X=X, Xatom=Xatom, client_list_atom=client_list_atom,
            title_parts=(PRACTICE_WINDOW_TITLE,), window_id=opened["hwnd"],
        )
        _require(title == PRACTICE_WINDOW_TITLE, code)

        time.sleep(PRACTICE_MIN_STEP_INTERVAL_SECONDS)
        _write_protocol(process, {
            "v": PROTOCOL_VERSION,
            "session": SESSION_ID,
            "seq": 1,
            "op": "step",
            "frame": 0,
            "action": 0,
        }, code)
        stepped = _parse_json_line(reader.read_line(timeout=6.0, code=code), code)
        _require(
            set(stepped) == {"v", "session", "seq", "status"}
            and type(stepped.get("v")) is int and stepped["v"] == PROTOCOL_VERSION
            and stepped.get("session") == SESSION_ID
            and type(stepped.get("seq")) is int and stepped["seq"] == 1
            and stepped.get("status") == "running",
            code,
        )
        _require(
            _find_owned_visible_window(
                connection, root, process.pid, X=X, Xatom=Xatom,
                client_list_atom=client_list_atom, expected_window_id=window_id,
            ) is not None,
            code,
        )
        process.stdin.close()
        process.stdin = None
        _wait_for_exit(process, code="practice_stop", timeout=5.0)
        _wait_window_removed(root, window_id, Xatom, client_list_atom=client_list_atom,
                             code="practice_window_persisted")
    finally:
        reader.close()
        if process.stdin is not None:
            try:
                process.stdin.close()
            except OSError:
                pass
        if process.poll() is None:
            _stop_direct_process(process)
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()


# OpenAI-Codex_LinuxQABI: Never include exception messages in hosted output.
def _exception_category(failure: Exception) -> str:
    if isinstance(failure, TimeoutError):
        return "timeout"
    if isinstance(failure, OSError):
        return "os"
    if isinstance(failure, UnicodeError):
        return "unicode"
    if isinstance(failure, ValueError):
        return "value"
    if isinstance(failure, TypeError):
        return "type"
    if isinstance(failure, AttributeError):
        return "attribute"
    if isinstance(failure, LookupError):
        return "lookup"
    if type(failure).__module__ == "Xlib.error":
        return "x11"
    return "other"


def main(argv=None) -> int:
    global _QA_STAGE
    _QA_STAGE = "initial"
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--executable")
    mode.add_argument("--fixture-only", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        initial = _fixture_document()
        if arguments.fixture_only:
            print("LINUX_WORKSPACE_FIXTURE_OK")
            return 0
        _QA_STAGE = "preflight"
        executable, practice, _home, commit, _display_name, child_environment = _preflight(
            arguments.executable,
        )
        image = _image_identity(executable.lstat())
        _QA_STAGE = "self_check"
        _require_no_first_run_settings(child_environment)
        _expect_self_check(
            executable, app="ShadowPlayer", commit=commit,
            environment=child_environment, gui=True,
        )
        # The packaged engine retains the complete offline Python self-check.
        _expect_self_check(
            executable.with_name("ShadowPlayerEngine"), app="ShadowPlayer", commit=commit,
            environment=child_environment, gui=True,
        )
        _expect_self_check(
            practice, app="ShadowPlayerPractice", commit=commit,
            environment=child_environment, gui=False,
        )
        _QA_STAGE = "x11_connect"
        connection, root, X, Xatom, xevent, client_list_atom = _x11_connection()
        try:
            _check_gui_window(
                executable, environment=child_environment, image=image,
                connection=connection, root=root, X=X, Xatom=Xatom, xevent=xevent,
                client_list_atom=client_list_atom,
            )
            _QA_STAGE = "practice"
            _check_practice_child(
                practice, environment=child_environment,
                connection=connection, root=root, X=X, Xatom=Xatom,
                client_list_atom=client_list_atom,
            )
            _QA_STAGE = "returning_profile"
            returning_environment, settings, names, original_settings = _new_returning_profile(
                Path(os.environ["RUNNER_TEMP"]), child_environment,
            )
            home_sample = _check_installed_home(
                executable, environment=returning_environment, image=image,
                connection=connection, root=root, X=X, Xatom=Xatom, xevent=xevent,
                client_list_atom=client_list_atom,
            )
            _QA_STAGE = "final_checks"
            _require(_returning_settings_snapshot(settings, names) == original_settings,
                     "returning_settings_changed")
        finally:
            connection.close()
        _require_no_first_run_settings(child_environment)
        _require(_fixture_document() == initial, "fixture_changed")
        _require(_image_identity(executable.lstat()) == image, "gui_image_identity")
    except AcceptanceFailure as failure:
        print(f"LINUX_INSTALL_QA_FAIL:{failure.code}", file=sys.stderr)
        return 1
    except Exception as failure:
        print("LINUX_INSTALL_QA_FAIL:unexpected", file=sys.stderr)
        stage = _QA_STAGE if _QA_STAGE in _QA_STAGES else "initial"
        print(f"LINUX_INSTALL_QA_DIAGNOSTIC:{stage}:{_exception_category(failure)}", file=sys.stderr)
        return 1
    print("LINUX_INSTALLED_HOME_OK")
    print(_installed_home_sample_line(home_sample[:4]))
    print(_installed_home_idle_sample_line(home_sample[4]))
    print("LINUX_INSTALL_QA_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_linux_launch_qa
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_Snapshot102_SC04
# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode04_Snap110Linux01
