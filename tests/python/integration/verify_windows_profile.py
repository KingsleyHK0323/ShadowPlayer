"""Hosted-only source profile diagnostics. OpenAI-Codex_win_profile_accept."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import threading
import time

_LIMIT = 256
_STAGES = frozenset(("guard", "reset_import", "profile_import", "startup", "prepare",
                     "readonly", "check", "repeat", "stop", "final_tree"))
_KINDS = frozenset(("win5", "win3", "win_other", "reset", "profile", "os", "other"))
_OK = frozenset(("source_ok_readonly", "source_ok_writable"))
# The parent validates hosted identity before launching this fixed, isolated bootstrap.
_CHILD_CODE = ("import runpy,sys; from pathlib import Path; "
               "probe=runpy.run_path(sys.argv[1],run_name='__shadowplayer_probe__')['_source_probe']; "
               "sys.stdout.buffer.write((probe(Path(sys.argv[2]),Path(sys.argv[3]))+chr(10)).encode('ascii'))")
_DIRS = frozenset(("tmp", "appdata", "localappdata", "config", "cache", "data", "state", "runtime"))
# OpenAI-Codex_win_profile_accept


def _qa():
    if __package__:
        from . import verify_native_desktop as qa
    else:
        import verify_native_desktop as qa
    return qa


def _regular(path, *, directory=False):
    """Check every component without resolving or following links."""
    path = Path(path)
    if (not path.is_absolute() or ".." in path.parts
            or str(path).startswith(("//", "\\\\"))):
        raise ValueError("guard")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        info = current.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
            raise ValueError("guard")
        if current != path or directory:
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError("guard")
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("guard")
    return path


def _names(path, maximum):
    result = set()
    with os.scandir(path) as entries:
        for entry in entries:
            if len(result) >= maximum or entry.name in result:
                raise ValueError("guard")
            result.add(entry.name)
    return result


def _validate_home(home, temp, env):
    home, temp = Path(home), Path(temp)
    if (home.name != "home" or home.parent.parent != temp
            or re.fullmatch(r"shadowplayer-journey-[a-z0-9_]{8}", home.parent.name) is None):
        raise ValueError("guard")
    _regular(temp, directory=True)
    _regular(home, directory=True)
    folded = {key.upper(): value for key, value in env.items()}
    expected = {"HOME": home, "USERPROFILE": home, "TEMP": home / "tmp",
                "TMP": home / "tmp", "APPDATA": home / "appdata",
                "LOCALAPPDATA": home / "localappdata", "XDG_CONFIG_HOME": home / "config",
                "XDG_CACHE_HOME": home / "cache", "XDG_DATA_HOME": home / "data",
                "XDG_STATE_HOME": home / "state", "XDG_RUNTIME_DIR": home / "runtime"}
    if any(type(folded.get(key)) is not str or Path(folded[key]) != value
           for key, value in expected.items()):
        raise ValueError("guard")
    if _names(home, len(_DIRS)) != _DIRS:
        raise ValueError("guard")
    for name in _DIRS:
        directory = _regular(home / name, directory=True)
        if name == "appdata":
            if _names(directory, 2) != {"Local", "Roaming"}:
                raise ValueError("guard")
            for subdir in ("Local", "Roaming"):
                nested = _regular(directory / subdir, directory=True)
                if _names(nested, 0):
                    raise ValueError("guard")
        elif _names(directory, 0):
            raise ValueError("guard")


def _valid_code(code):
    if code in _OK:
        return True
    return any(code == "source_" + stage + "_" + kind
               for stage in _STAGES for kind in _KINDS)


def _error_code(stage, error, reset_type=None, profile_type=None):
    if isinstance(error, OSError):
        number = getattr(error, "winerror", None)
        kind = "win5" if number == 5 else "win3" if number == 3 else "win_other"
        if number is None:
            kind = "os"
    elif reset_type is not None and isinstance(error, reset_type):
        kind = "reset"
    elif profile_type is not None and isinstance(error, profile_type):
        kind = "profile"
    else:
        kind = "other"
    return "source_" + stage + "_" + kind


def _source_probe(temp, home):
    """Inspect a fresh synthetic home only. Never accept, reset, or write state."""
    stage, reset_type, profile_type = "guard", None, None
    try:
        if sys.platform != "win32" or not sys.flags.isolated or not sys.dont_write_bytecode:
            raise ValueError("guard")
        _validate_home(home, temp, os.environ)
        root = Path(__file__).absolute().parents[3]
        source = _regular(root / "src" / "python", directory=True)
        for relative in ("shadowplayer_worker/__init__.py", "shadowplayer_worker/app/__init__.py",
                         "shadowplayer_worker/app/upgrade_reset.py",
                         "shadowplayer_worker/app/native_profile.py",
                         "shadowplayer_worker/privacy/privacy_notice.py"):
            _regular(source / relative)
        sys.path.insert(0, str(source))
        stage = "reset_import"
        reset = importlib.import_module("shadowplayer_worker.app.upgrade_reset")
        if Path(reset.__file__) != source / "shadowplayer_worker/app/upgrade_reset.py":
            raise ValueError("guard")
        reset_type = reset.ResetError
        stage = "profile_import"
        native = importlib.import_module("shadowplayer_worker.app.native_profile")
        if Path(native.__file__) != source / "shadowplayer_worker/app/native_profile.py":
            raise ValueError("guard")
        profile_type = native.ProfileError
        stage = "startup"
        directory, restricted = reset._startup_profile_directory()
        if directory != Path(home) / "localappdata" / "ShadowPlayer" or type(restricted) is not bool:
            raise ValueError("guard")
        stage = "prepare"
        plan = reset.prepare_upgrade_reset()
        if plan.directory != directory or plan.items or plan.completed or plan.journal is not None:
            raise ValueError("guard")
        if plan.read_only:
            stage = "readonly"
            prefs = reset.read_only_preferences(plan)
            if prefs.get("storage_consent") is not False or prefs.get("notice_current") is not False:
                raise ValueError("guard")
        stage = "check"
        profile = native.NativeProfile()
        try:
            first = profile.handle("profile_check", {})
            if not _fresh_view(first):
                raise ValueError("guard")
            stage = "repeat"
            second = profile.handle("profile_check", {})
            if not _fresh_view(second) or first != second:
                raise ValueError("guard")
        except Exception:
            profile.close()
            raise
        stage = "stop"
        profile.close()
        stage = "final_tree"
        _validate_home(home, temp, os.environ)
        return "source_ok_readonly" if restricted else "source_ok_writable"
    except Exception as error:
        return _error_code(stage, error, reset_type, profile_type)


def _fresh_view(view):
    return (type(view) is dict and set(view) == {"reset", "accepted", "updates", "lang", "remember", "stamp"}
            and view["reset"] is False and view["accepted"] is False and view["updates"] is False
            and type(view["lang"]) is int and view["lang"] == 0 and view["remember"] is False
            and type(view["stamp"]) is str and re.fullmatch(r"[0-9a-f]{64}", view["stamp"]) is not None)


def _bounded_process(arguments, env, timeout):
    """Capture bounded output from the one owned source interpreter."""
    process = subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, env=env, cwd=str(Path(__file__).absolute().parent),
                               creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0)
    buffers = [None, None]

    def drain(index, stream):
        try:
            buffers[index] = stream.read(_LIMIT + 1)
            if len(buffers[index]) > _LIMIT:
                process.kill()
        except (OSError, ValueError):
            buffers[index] = None

    threads = [threading.Thread(target=drain, args=(i, stream), daemon=True)
               for i, stream in enumerate((process.stdout, process.stderr))]
    for thread in threads:
        thread.start()
    try:
        process.wait(timeout=timeout)
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        for thread in threads:
            thread.join(timeout=5)
        for stream in (process.stdout, process.stderr):
            stream.close()
    if any(thread.is_alive() for thread in threads) or process.returncode != 0:
        raise ValueError("process")
    if buffers[0] is None or buffers[1] != b"" or len(buffers[0]) > _LIMIT:
        raise ValueError("process")
    return buffers[0]


def verify_windows_profile(env, home: Path, deadline: float) -> None:
    """Run the source-only check in the already approved hosted journey sandbox."""
    qa = _qa()
    try:
        if sys.platform != "win32":
            raise ValueError("guard")
        qa.approved_environment(os.environ, sys.platform, platform.machine())
        temp = qa.regular_path(Path(os.environ["RUNNER_TEMP"]), directory=True)
        workspace = qa.regular_path(Path(os.environ["GITHUB_WORKSPACE"]), directory=True)
        script = qa.regular_path(Path(__file__).absolute())
        if script.parents[3] != workspace:
            raise ValueError("guard")
        pinned = (Path(os.environ["RUNNER_TOOL_CACHE"]) / "Python" / "3.14.11"
                  / "x64" / "python.exe")
        executable = qa.regular_path(pinned)
        job = os.environ.get("GITHUB_JOB")
        current = qa.regular_path(Path(sys.executable))
        if job == "build":
            build_python = Path(os.environ["RUNNER_TEMP"]) / "shadowplayer-beta-venv" / "Scripts" / "python.exe"
            if current != build_python or os.environ.get("SHADOWPLAYER_PYTHON", "").casefold() != str(build_python).casefold():
                raise ValueError("guard")
        elif (current != executable or os.environ.get("SHADOWPLAYER_NATIVE_TEST_PYTHON", "").casefold() != str(pinned).casefold()):
            raise ValueError("guard")
        if job != "build" and not (job == "installed-fresh" and os.environ.get("GITHUB_EVENT_NAME") == "push"
                                  and os.environ.get("CANDIDATE_KIND") in ("msi", "exe")
                                  and os.environ.get("CANDIDATE_SCENARIO") == "fresh"):
            raise ValueError("guard")
        event = Path(os.environ["GITHUB_EVENT_PATH"])
        if not event.is_relative_to(temp):
            raise ValueError("guard")
        metadata = qa.decode(qa.read_small(event, qa.MAX_EVENT))
        if (type(metadata) is not dict or type(metadata.get("repository")) is not dict
                or metadata["repository"].get("full_name") != qa.REPOSITORY
                or metadata["repository"].get("private") is not False):
            raise ValueError("guard")
        allowed = {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATH", "COMSPEC", "PATHEXT", "HOMEDRIVE",
                   "HOMEPATH", "OS", "PROCESSOR_ARCHITECTURE", "NUMBER_OF_PROCESSORS", "PROGRAMDATA",
                   "ALLUSERSPROFILE", "PROGRAMFILES", "PROGRAMFILES(X86)", "HOME", "USERPROFILE",
                   "TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
                   "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR", "SLINT_BACKEND",
                   "SHADOWPLAYER_JOURNEY", "PYTHONDONTWRITEBYTECODE"}
        if any(key.upper() not in allowed for key in env):
            raise ValueError("guard")
        _validate_home(home, temp, env)
        remaining = min(30.0, deadline - time.monotonic())
        if remaining <= 0:
            raise ValueError("guard")
    except (KeyError, OSError, ValueError, qa.Failure):
        raise qa.Failure("windows_profile_guard") from None
    try:
        raw = _bounded_process([str(executable), "-I", "-B", "-c", _CHILD_CODE,
                                str(script), str(temp), str(home)], dict(env), remaining)
        code = raw.decode("ascii")
        if not code.endswith("\n") or not _valid_code(code[:-1]):
            raise ValueError("process")
        code = code[:-1]
        _validate_home(home, temp, env)
    except (OSError, ValueError, subprocess.SubprocessError):
        raise qa.Failure("windows_profile_process") from None
    if code not in _OK:
        raise qa.Failure("windows_profile_" + code)
