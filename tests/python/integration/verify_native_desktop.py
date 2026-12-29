"""Verify the installed native desktop on an approved hosted runner.

This verifier uses synthetic data only. It never invokes input, capture, or update
operations. OpenAI-Codex_native111_packcheck, OpenAI-Codex_native111_packed_sync
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import queue
import re
import signal
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time

REPOSITORY = "KingsleyHK0323/ShadowPlayer"
MAX_LINE = 8 * 1024 * 1024
MAX_EVENT = 16 * 1024 * 1024
TIMEOUT = 60

INSTALL_FOLDER = "ShadowPlayer"


class Failure(Exception):
    """A fixed, non-sensitive verifier failure code."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def require(condition, code):
    if not condition:
        raise Failure(code)


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "invalid_json")
        result[key] = value
    return result


def _float(value):
    number = float(value)
    require(math.isfinite(number), "invalid_json")
    return number


def decode(data):
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_unique,
                          parse_float=_float, parse_constant=lambda _: _invalid_json())
    except (ValueError, UnicodeError, RecursionError):
        raise Failure("invalid_json") from None


def _invalid_json():
    raise Failure("invalid_json")


def regular_path(path, *, directory=False):
    """Reject links, reparse points and non-regular components before use."""
    require(path.is_absolute() and ".." not in path.parts
            and not str(path).startswith(("//", "\\\\")), "invalid_path")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        info = current.lstat()
        require(not stat.S_ISLNK(info.st_mode)
                and not getattr(info, "st_file_attributes", 0) & 0x400, "linked_path")
        if current != path or directory:
            require(stat.S_ISDIR(info.st_mode), "invalid_path")
        else:
            require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, "invalid_path")
    return path


def read_small(path, limit):
    regular_path(path)
    before = path.stat()
    require(0 < before.st_size <= limit, "invalid_file")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), "invalid_file")
        data = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    require(len(data) == before.st_size and
            (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns),
            "invalid_file")
    return data


def approved_environment(env, system, machine):
    require(system in ("win32", "linux") and machine.casefold() in ("amd64", "x86_64"),
            "unsupported_platform")
    expected_os = "Windows" if system == "win32" else "Linux"
    allowed_images = ("win25", "win25-vs2026") if system == "win32" else ("ubuntu24",)
    require(env.get("GITHUB_ACTIONS") == "true"
            and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and env.get("RUNNER_ARCH") == "X64"
            and env.get("RUNNER_OS") == expected_os
            and env.get("ImageOS") in allowed_images
            and env.get("GITHUB_REPOSITORY") == REPOSITORY
            and env.get("GITHUB_REF") == "refs/heads/Source_Code"
            and env.get("GITHUB_EVENT_NAME") in ("push", "workflow_dispatch"),
            "untrusted_runner")
    sha = env.get("GITHUB_SHA", "")
    require(re.fullmatch(r"[0-9a-f]{40}", sha) is not None, "invalid_commit")
    return sha


def approved_install(executable, env, system):
    """Allow only the fixed hosted staging tree or the platform install root."""
    require(bool(env.get("RUNNER_TEMP")), "invalid_runner_temp")
    temp = regular_path(Path(env["RUNNER_TEMP"]), directory=True)
    name = "ShadowPlayer.exe" if system == "win32" else "ShadowPlayer"
    if system == "win32":
        require(bool(env.get("LOCALAPPDATA")), "invalid_install_root")
        allowed = [Path(env["LOCALAPPDATA"]) / "Programs" / INSTALL_FOLDER / name]
    else:
        run_id, attempt = env.get("GITHUB_RUN_ID", ""), env.get("GITHUB_RUN_ATTEMPT", "")
        require(re.fullmatch(r"[1-9][0-9]*", run_id) is not None
                and re.fullmatch(r"[1-9][0-9]*", attempt) is not None, "invalid_run")
        staged = temp / f"shadowplayer-linux-tar-install-{run_id}-{attempt}"
        allowed = [Path("/opt/shadowplayer") / name, staged / INSTALL_FOLDER / name]
    require(executable in allowed, "unapproved_target")
    regular_path(executable)
    event = Path(env.get("GITHUB_EVENT_PATH", ""))
    require(event.is_relative_to(temp), "invalid_event")
    metadata = decode(read_small(event, MAX_EVENT))
    require(type(metadata) is dict and type(metadata.get("repository")) is dict,
            "invalid_event")
    repo = metadata["repository"]
    require(repo.get("full_name") == REPOSITORY and repo.get("private") is False,
            "invalid_event")
    return temp


def installation_files(executable, sha, system):
    suffix = ".exe" if system == "win32" else ""
    root = executable.parent
    engine = root / ("ShadowPlayerEngine" + suffix)
    practice = root / ("ShadowPlayerPractice" + suffix)
    for binary in (executable, engine, practice):
        regular_path(binary)
        require(binary.stat().st_size > 0, "invalid_binary")
    notices = read_small(root / "ThirdPartyNotices" / "shadowplayer-native-notices.txt",
                         32 * 1024 * 1024)
    require(b"ShadowPlayer" in notices and b"Slint" in notices, "invalid_notices")
    marker = read_small(root / "_internal" / "shadowplayer_worker" / "assets"
                        / "build-commit.txt", 128)
    require(marker in (sha.encode("ascii"), (sha + "\n").encode("ascii"),
                       (sha + "\r\n").encode("ascii")), "commit_mismatch")
    return engine


def isolated_environment(env, home, system):
    """Do not pass account settings, credentials or the real home to children."""
    home.mkdir()
    for name in ("tmp", "appdata", "localappdata", "config", "cache", "data"):
        (home / name).mkdir()
    child = {key: env[key] for key in ("SystemRoot", "WINDIR", "DISPLAY", "XAUTHORITY")
             if key in env}
    child.update(HOME=str(home), USERPROFILE=str(home), TEMP=str(home / "tmp"),
                 TMP=str(home / "tmp"), APPDATA=str(home / "appdata"),
                 LOCALAPPDATA=str(home / "localappdata"),
                 XDG_CONFIG_HOME=str(home / "config"), XDG_CACHE_HOME=str(home / "cache"),
                 XDG_DATA_HOME=str(home / "data"), SLINT_BACKEND="winit-software",
                 PYTHONDONTWRITEBYTECODE="1")
    if system == "win32":
        require(bool(child.get("SystemRoot")), "invalid_system_root")
    return child


class WindowsJob:
    """Kill owned descendants on close. Assignment failure is fatal."""

    def __init__(self):
        from ctypes import wintypes as w

        class Basic(ctypes.Structure):
            _fields_ = [("process_time", ctypes.c_longlong), ("job_time", ctypes.c_longlong),
                        ("flags", w.DWORD), ("min_ws", ctypes.c_size_t),
                        ("max_ws", ctypes.c_size_t), ("active", w.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", w.DWORD),
                        ("scheduling", w.DWORD)]

        class Counters(ctypes.Structure):
            _fields_ = [(name, ctypes.c_ulonglong) for name in
                        ("read_ops", "write_ops", "other_ops", "read_bytes",
                         "write_bytes", "other_bytes")]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", Counters),
                        ("process_memory", ctypes.c_size_t), ("job_memory", ctypes.c_size_t),
                        ("peak_process", ctypes.c_size_t), ("peak_job", ctypes.c_size_t)]

        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.argtypes = (ctypes.c_void_p, w.LPCWSTR)
        self.api.CreateJobObjectW.restype = w.HANDLE
        self.api.SetInformationJobObject.argtypes = (w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD)
        self.api.SetInformationJobObject.restype = w.BOOL
        self.api.AssignProcessToJobObject.argtypes = (w.HANDLE, w.HANDLE)
        self.api.AssignProcessToJobObject.restype = w.BOOL
        self.api.CloseHandle.argtypes = (w.HANDLE,)
        self.api.CloseHandle.restype = w.BOOL
        self.handle = self.api.CreateJobObjectW(None, None)
        require(bool(self.handle), "process_control")
        info = Extended()
        info.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.api.SetInformationJobObject(self.handle, 9, ctypes.byref(info), ctypes.sizeof(info)):
            self.close()
            raise Failure("process_control")

    def assign(self, process):
        require(bool(self.api.AssignProcessToJobObject(self.handle, int(process._handle))),
                "process_control")

    def close(self):
        if self.handle:
            self.api.CloseHandle(self.handle)
            self.handle = None


class Child:
    """Bound output and lifetime, and terminate only the process tree we create."""

    def __init__(self, executable, argument, env, system):
        self.job = WindowsJob() if system == "win32" else None
        self.process = None
        self.failed = threading.Event()
        self.lines = queue.Queue(maxsize=4)
        self.deadline = time.monotonic() + TIMEOUT
        self.closed = False
        try:
            self.process = subprocess.Popen(
                [str(executable), argument], cwd=str(executable.parent), env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                start_new_session=(system != "win32"),
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if system == "win32" else 0)
            if self.job:
                self.job.assign(self.process)
            self.stdout_thread = threading.Thread(target=self._stdout, daemon=True)
            self.stderr_thread = threading.Thread(target=self._stderr, daemon=True)
            self.stdout_thread.start()
            self.stderr_thread.start()
        except Exception:
            self.abort()
            raise Failure("process_start") from None

    def _stdout(self):
        try:
            while True:
                line = self.process.stdout.readline(MAX_LINE + 1)
                if len(line) > MAX_LINE or (line and not line.endswith(b"\n")):
                    self.failed.set()
                    return
                self.lines.put(line, timeout=0.5)
                if not line:
                    return
        except (OSError, ValueError, queue.Full):
            self.failed.set()

    def _stderr(self):
        try:
            total = 0
            while True:
                chunk = self.process.stderr.read(4096)
                if not chunk:
                    return
                total += len(chunk)
                if total > 65536:
                    self.failed.set()
                    return
        except (OSError, ValueError):
            self.failed.set()

    def remaining(self):
        left = self.deadline - time.monotonic()
        require(left > 0 and not self.failed.is_set(), "process_timeout_or_output")
        return left

    def line(self):
        while True:
            try:
                return self.lines.get(timeout=min(0.1, self.remaining()))
            except queue.Empty:
                continue

    def send(self, data):
        # Requests are fixed synthetic probes, never large documents.
        require(len(data) <= 4096, "request_limit")
        done = threading.Event()
        failed = []

        def write():
            try:
                self.process.stdin.write(data)
                self.process.stdin.flush()
            except (OSError, ValueError):
                failed.append(True)
            finally:
                done.set()

        threading.Thread(target=write, daemon=True).start()
        while not done.wait(min(0.1, self.remaining())):
            pass
        require(not failed, "process_io")

    def finish(self):
        self.process.stdin.close()
        while self.process.poll() is None:
            self.remaining()
            time.sleep(0.02)
        require(self.process.returncode == 0, "process_exit")
        self.abort()
        require(not self.failed.is_set(), "process_output")

    def abort(self):
        if self.closed:
            return
        self.closed = True
        process = self.process
        try:
            if self.job:
                self.job.close()
            if process is not None:
                if os.name == "posix":
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                elif process.poll() is None:
                    process.kill()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    raise Failure("process_cleanup") from None
        finally:
            if process is not None:
                for stream in (process.stdin, process.stdout, process.stderr):
                    if stream is not None:
                        stream.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.abort()


def self_check_result(sha):
    return {"schema": 1, "app": "ShadowPlayer", "commit": sha,
            "languages": 5, "notice": True, "workspace": True}


def engine_self_check(executable, env, system, sha):
    # The existing Windows Python Engine returns only an exit status.
    # The Linux Engine emits the same JSON contract as the native desktop.
    with Child(executable, "--self-check", env, system) as child:
        output = child.line()
        if system == "win32":
            require(output == b"", "engine_self_check")
        else:
            require(bool(output) and child.line() == b"", "engine_self_check")
        child.finish()
    if system != "win32":
        require_same(decode(output), self_check_result(sha), "engine_self_check")

def cli_check(executable, env, system, sha):
    with Child(executable, "--self-check", env, system) as child:
        output = child.line()
        require(bool(output) and child.line() == b"", "self_check")
        child.finish()
    result = decode(output)
    require(type(result) is dict and type(result.get("schema")) is int
            and type(result.get("languages")) is int
            and result.get("notice") is True and result.get("workspace") is True
            and result == {"schema": 1, "app": "ShadowPlayer", "commit": sha,
                           "languages": 5, "notice": True, "workspace": True}, "self_check")
    with Child(executable, "--smoke-test", env, system) as child:
        require(child.line() == b"", "smoke_output")
        child.finish()


class Engine:
    """Use one bounded JSONL session with strictly matched request IDs."""

    def __init__(self, executable, env, system):
        self.child = Child(executable, "--native-engine", env, system)
        self.identifier = 0

    def call(self, op, params, *, error=None):
        self.identifier += 1
        request = {"id": self.identifier, "op": op, "params": params}
        self.child.send(json.dumps(request, ensure_ascii=True, allow_nan=False,
                                   separators=(",", ":")).encode("ascii") + b"\n")
        line = self.child.line()
        require(bool(line), "engine_response")
        result = decode(line)
        require(type(result) is dict and type(result.get("id")) is int
                and result["id"] == self.identifier and type(result.get("ok")) is bool,
                "engine_response")
        if error is not None:
            require(result == {"id": self.identifier, "ok": False, "error": error}, "engine_error")
            return None
        require(set(result) == {"id", "ok", "result"} and result["ok"] is True
                and type(result["result"]) is dict, "engine_response")
        return result["result"]

    def workspace(self, op, value="", confirmed=False):
        return self.call("workspace_" + op, {"value": value, "confirmed": confirmed})

    def close(self):
        require(self.call("stop", {}) == {}, "engine_stop")
        require(self.child.line() == b"", "engine_stop")
        self.child.finish()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.child.abort()


def digest(path):
    return hashlib.sha256(read_small(path, 32 * 1024 * 1024)).hexdigest()


def fingerprint(path):
    regular_path(path)
    before = path.stat()
    require(0 < before.st_size <= 512 * 1024 * 1024, "invalid_file")
    hashed = hashlib.sha256()
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), "invalid_file")
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hashed.update(chunk)
        after = os.fstat(stream.fileno())
    require((after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns),
            "invalid_file")
    return hashed.hexdigest()


def synthetic_rows():
    return [[float(i), float(i), 10.0, (-1, 0.25, 1)[i % 3]] for i in range(12)]


def create_database(path):
    """Create the fixed application schema in memory, then publish exclusively."""
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("PRAGMA page_size = 4096")
        connection.execute("PRAGMA application_id = 0x53505753")
        connection.execute("PRAGMA user_version = 1")
        connection.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY CHECK (key = 'next_id'), "
                           "value INTEGER NOT NULL CHECK (value > 0)) WITHOUT ROWID")
        connection.execute("CREATE TABLE records (id INTEGER PRIMARY KEY CHECK (id > 0), "
                           "label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 200), "
                           "kind TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 80), "
                           "payload TEXT NOT NULL)")
        connection.execute("INSERT INTO metadata(key, value) VALUES ('next_id', 1)")
        connection.commit()
        data = connection.serialize()
    finally:
        connection.close()
    with path.open("xb") as stream:
        stream.write(data)


def require_same(actual, expected, code):
    """Compare complete JSON values, including integer, float and boolean types."""
    def encoded(value):
        return json.dumps(value, sort_keys=True, ensure_ascii=True, allow_nan=False,
                          separators=(",", ":"))

    require(encoded(actual) == encoded(expected), code)



# OpenAI-Codex_RootCheckAE: Report only fixed categories after the full comparison fails.
_ROOT_OPEN_KEYS = frozenset({
    "roots", "root_index", "files", "folders", "file_index", "file_name", "document",
    "steps", "step_changes", "records", "record_index", "record_page", "more_records",
    "can_save", "dirty", "workspace_path", "root_token", "changed",
})


def _root_open_mismatch(actual, expected):
    """Classify a failed root-open comparison without returning response content."""
    if (type(actual) is not dict or not _ROOT_OPEN_KEYS.issubset(actual)
            or set(actual) - _ROOT_OPEN_KEYS - {"warning"}):
        return "workspace_root_shape"

    def matches(keys):
        try:
            require_same({key: actual[key] for key in keys},
                         {key: expected[key] for key in keys}, "mismatch")
            return True
        except Failure:
            return False

    if not matches(("roots", "workspace_path", "root_token")):
        return "workspace_root_identity"
    if "warning" in actual or "warning" in expected:
        return "workspace_root_scan"
    if not matches(("files", "folders")):
        return "workspace_root_listing"
    if not matches(("root_index", "file_index", "file_name", "record_index", "record_page")):
        return "workspace_root_selection"
    return "workspace_root_other"


def require_root_open_same(actual, expected):
    """Keep the exact comparison authoritative; classify failures only."""
    try:
        require_same(actual, expected, "workspace_root_open")
    except Failure:
        raise Failure(_root_open_mismatch(actual, expected)) from None

def expected_root_token(root):
    """Independently derive the session token from a trusted synthetic directory."""
    regular_path(root, directory=True)
    info = root.stat(follow_symlinks=False)
    require(type(info.st_dev) is int and info.st_dev >= 0
            and type(info.st_ino) is int and info.st_ino > 0, "invalid_root")
    return hashlib.sha256(
        f"shadowplayer-native-root/1|{info.st_dev}|{info.st_ino}".encode("ascii")
    ).hexdigest()


# OpenAI-Codex_RecordProbeAI: Compare only the synthetic database and its backup inventory.
def record_disk_state(database, backups):
    regular_path(backups, directory=True)
    inventory = {}
    for entry in backups.iterdir():
        require(len(inventory) < 16 and entry.suffix == ".bak", "workspace_record_backup_shape")
        inventory[entry.name] = digest(entry)
    return digest(database), inventory


def require_record_unchanged(before, database, backups, code):
    require(record_disk_state(database, backups) == before, code)


def require_record_row(database, fields):
    connection = sqlite3.connect(":memory:")
    try:
        connection.deserialize(read_small(database, 4 * 1024 * 1024))
        rows = connection.execute("SELECT id,label,kind,payload FROM records ORDER BY id").fetchall()
        require(len(rows) == 1 and rows[0][0] == 1, "workspace_record_content")
        _, label, kind, payload = rows[0]
        require_same({"label": label, "kind": kind, "payload": json.loads(payload)},
                     fields, "workspace_record_content")
    finally:
        connection.close()


def require_record_publication(before, database, backups):
    after = record_disk_state(database, backups)
    old_digest, old_backups = before
    new_digest, new_backups = after
    added = set(new_backups) - set(old_backups)
    require(new_digest != old_digest and len(added) == 1
            and all(new_backups.get(name) == value for name, value in old_backups.items())
            and new_backups[next(iter(added))] == old_digest, "workspace_record_confirmed")
    return after


# OpenAI-Codex_NativeContractQ3: Derive expectations only from synthetic fixture inputs.
def fixture_text_change(number, kind, before, after):
    old, new = json.loads(before), json.loads(after)
    path = "$[0].count" if kind == "jsonl_text" else "$.count"
    return {"number": number, "kind": kind,
            "before": [True, 1, len(before), 1], "after": [True, 1, len(after), 1],
            "fields": [[path, old["count"], new["count"]]], "limited": False}


def fixture_changes(initial, draft, database_size):
    """Describe the seven fixed operations without consulting engine responses."""
    return [
        fixture_text_change(1, "json_text", initial, draft),
        fixture_text_change(2, "json_text", initial, draft),
        fixture_text_change(3, "jsonl_text", initial, draft),
        fixture_text_change(4, "jsonl_text", initial, draft),
        {"number": 5, "kind": "sqlite_row", "before": [False, 0, None, None],
         "after": [True, 1, None, None], "fields": [], "limited": True},
        {"number": 6, "kind": "sqlite_row", "before": [True, 1, None, None],
         "after": [True, 1, None, None], "fields": [["$.payload.count", 1, 2]], "limited": False},
        {"number": 7, "kind": "file", "before": [False, 0, None, None],
         "after": [True, 1, database_size, None], "fields": [], "limited": True},
    ]


def workspace_state(root, *, file_index=-1, file_name="", document="", steps=(), step_changes=(),
                    records=(), record_index=-1, dirty=False, changed=False, warning=None, files=None,
                    folders=()):
    """Expected snapshot for the fixed synthetic workspace."""
    state = {
        "roots": [str(root)], "root_index": 0,
        "files": list(files) if files is not None else ["data.json", "lines.jsonl", "records.sqlite3"],
        "folders": list(folders), "step_changes": list(step_changes),
        "file_index": file_index, "file_name": file_name, "document": document,
        "steps": list(steps), "records": list(records), "record_index": record_index,
        "record_page": 0, "more_records": False, "can_save": dirty, "dirty": dirty,
        "workspace_path": str(root), "root_token": expected_root_token(root), "changed": changed,
    }
    require(len(state["steps"]) == len(state["step_changes"]), "fixture_steps")
    if warning is not None:
        state["warning"] = warning
    return state


def reviewed_archive(rows):
    """Build a synthetic completed review using the checked-out package API."""
    source = str(Path(__file__).resolve().parents[3] / "src" / "python")
    sys.path.insert(0, source)
    try:
        from shadowplayer_worker.learning.learning_package import (
            prepare_package_preview, prepare_review_provenance_preview,
        )
        from shadowplayer_worker.learning.learning_review import examples_from_rows
        from shadowplayer_worker.learning.play_style import PlayStyle

        policy = PlayStyle()
        for row in rows:
            policy.record(*row)
        require(policy.train() is True, "review_fixture")
        sources = ("manual_keyboard",) * len(rows)
        base = prepare_package_preview(policy, source_category="manual_keyboard",
                                       consent_scope="this_local_export_only", sample_sources=sources)
        examples = examples_from_rows(rows, sources, round_completed=True)
        preview = prepare_review_provenance_preview(base, examples)
        require(preview.manifest["version"] == 8, "review_fixture")
        return preview.data
    finally:
        sys.path.pop(0)

def verify_engine(engine, home):
    root = home / "workspace"
    root.mkdir()
    doc, lines, database = (root / name for name in ("data.json", "lines.jsonl", "records.sqlite3"))
    initial = b'{"count": 1}\n'
    for path in (doc, lines):
        with path.open("xb") as stream:
            stream.write(initial)
    create_database(database)
    original_bytes = {path: path.read_bytes() for path in (doc, lines, database)}
    original_hashes = {path: digest(path) for path in original_bytes}

    require_same(engine.call("ping", {}), {"version": "1.1.1"}, "engine_ping")
    engine.call("ping", {"unexpected": True}, error="bad_params")
    rows = synthetic_rows()
    require_same(engine.call("train", {"rows": rows}), {"rows": rows}, "engine_train")
    engine.call("train", {"rows": []}, error="training_not_ready")
    engine.call("train", {"rows": [[0, 1, 1, True]]}, error="bad_params")

    archive = home / "synthetic.zip"
    result = engine.call("export_zip", {"rows": rows, "path": str(archive)})
    archive_bytes = read_small(archive, 32 * 1024 * 1024)
    archive_hash = hashlib.sha256(archive_bytes).hexdigest()
    archive_info = {"bytes": len(archive_bytes), "sha256": archive_hash}
    require_same(result, archive_info, "engine_export")
    loaded = engine.call("load_zip", {"path": str(archive)})
    require_same(loaded, {"rows": rows, "version": 4, "extra": True, **archive_info},
                 "engine_load")

    # Check both the session-bound and explicit original-source export contracts.
    copy = home / "copy.zip"
    params = {"rows": rows, "path": str(copy), "original_sha256": archive_hash}
    require_same(engine.call("export_zip", params), archive_info, "engine_copy")
    require(read_small(copy, 32 * 1024 * 1024) == archive_bytes, "engine_copy_bytes")
    engine.call("export_zip", params, error="io_error")
    require(read_small(copy, 32 * 1024 * 1024) == archive_bytes, "archive_changed")
    explicit = home / "explicit.zip"
    explicit_params = dict(params, path=str(explicit), original_path=str(archive))
    require_same(engine.call("export_zip", explicit_params), archive_info, "engine_explicit_copy")
    require(read_small(explicit, 32 * 1024 * 1024) == archive_bytes, "engine_copy_bytes")
    engine.call("export_zip", explicit_params, error="io_error")
    altered = [row.copy() for row in rows]
    altered[0][3] = float(altered[0][3])
    rejected = home / "rejected.zip"
    engine.call("export_zip", dict(params, rows=altered, path=str(rejected)), error="original_mismatch")
    engine.call("export_zip", dict(explicit_params, original_sha256="0" * 64, path=str(rejected)),
                error="original_mismatch")
    engine.call("export_zip", dict(explicit_params, path=str(archive)), error="original_mismatch")
    require(not rejected.exists(), "engine_rejected_export")
    damaged = home / "damaged.zip"
    with damaged.open("xb") as stream:
        stream.write(b"not an archive")
    engine.call("load_zip", {"path": str(damaged)}, error="invalid_zip")
    after_failure = home / "after-failure.zip"
    require_same(engine.call("export_zip", dict(params, path=str(after_failure))), archive_info,
                 "engine_preserved_source")
    require(read_small(after_failure, 32 * 1024 * 1024) == archive_bytes
            and read_small(archive, 32 * 1024 * 1024) == archive_bytes, "archive_changed")

    # A completed reviewed round remains bound to its exact v8 source bytes.
    reviewed_bytes = reviewed_archive(rows)
    reviewed_path = home / "reviewed.zip"
    with reviewed_path.open("xb") as stream:
        stream.write(reviewed_bytes)
    reviewed_info = {"bytes": len(reviewed_bytes),
                     "sha256": hashlib.sha256(reviewed_bytes).hexdigest()}
    require_same(engine.call("load_zip", {"path": str(reviewed_path)}),
                 {"rows": rows, "version": 8, "extra": True, **reviewed_info}, "engine_review_load")
    reviewed_copy = home / "reviewed-copy.zip"
    reviewed_params = {"rows": rows, "path": str(reviewed_copy),
                       "original_path": str(reviewed_path), "original_sha256": reviewed_info["sha256"]}
    require_same(engine.call("export_zip", reviewed_params), reviewed_info, "engine_review_copy")
    engine.call("export_zip", reviewed_params, error="io_error")
    require(read_small(reviewed_path, 32 * 1024 * 1024) == reviewed_bytes
            and read_small(reviewed_copy, 32 * 1024 * 1024) == reviewed_bytes, "engine_review_bytes")
    # All workspace requests carry both value and a strict boolean confirmation.
    def check(op, expected, value="", confirmed=False):
        actual = engine.workspace(op, value, confirmed)
        if op == "root_open":
            require_root_open_same(actual, expected)
        else:
            require_same(actual, expected, "workspace_" + op)

    # Build the expected history before sending workspace requests.
    draft_bytes = b'{"count": 2}\n'
    changes = fixture_changes(initial, draft_bytes, len(original_bytes[database]))
    names = ["1: edit_draft | data.json | draft", "2: save_text | data.json | saved",
             "3: edit_draft | lines.jsonl | draft", "4: save_text | lines.jsonl | saved",
             "5: database_row_insert | records.sqlite3 | saved",
             "6: database_row_update | records.sqlite3 | saved",
             "7: create_file | z-new.sqlite3 | saved"]

    def state(**kwargs):
        steps = list(kwargs.get("steps", ()))
        require(steps == names[:len(steps)], "fixture_steps")
        return workspace_state(root, step_changes=changes[:len(steps)], **kwargs)

    check("root_open", state(changed=True), str(root))
    check("files", state())
    engine.call("workspace_files", {"value": "", "confirmed": 1}, error="delegate_error")
    check("file_open", state(file_index=0, file_name=doc.name,
                             document=initial.decode(), changed=True), "0")
    doc_base = {"file_index": 0, "file_name": doc.name}
    # Invalid input leaves both the original bytes and the previous editor state intact.
    check("save", state(**doc_base, document=initial.decode(), warning="invalid_document"),
          '{"count":', True)
    require(doc.read_bytes() == original_bytes[doc], "workspace_invalid_write")
    draft = '{"count": 2}\n'
    edit_steps = ["1: edit_draft | data.json | draft"]
    saved_steps = edit_steps + ["2: save_text | data.json | saved"]
    check("edit", state(**doc_base, document=draft, steps=edit_steps, dirty=True, changed=True), draft)
    check("save", state(**doc_base, document=draft, steps=edit_steps, dirty=True,
                        warning="confirmation_required"), draft)
    require(doc.read_bytes() == original_bytes[doc], "workspace_confirmation")
    check("save", state(**doc_base, document=draft, steps=saved_steps, changed=True), draft, True)
    require(doc.read_bytes() == draft.encode(), "workspace_save")
    check("save", state(**doc_base, document=draft, steps=saved_steps), draft, True)
    require(doc.read_bytes() == draft.encode(), "workspace_noop")

    check("file_open", state(file_index=1, file_name=lines.name, document=initial.decode(),
                             steps=saved_steps, changed=True), "1")
    lines_base = {"file_index": 1, "file_name": lines.name}
    line_edit_steps = saved_steps + ["3: edit_draft | lines.jsonl | draft"]
    line_saved_steps = line_edit_steps + ["4: save_text | lines.jsonl | saved"]
    check("edit", state(**lines_base, document=draft, steps=line_edit_steps, dirty=True,
                        changed=True), draft)
    check("save", state(**lines_base, document=draft, steps=line_saved_steps, changed=True), draft, True)
    require(lines.read_bytes() == draft.encode(), "workspace_jsonl")

    check("file_open", state(file_index=2, file_name=database.name, steps=line_saved_steps,
                             changed=True), "2")
    db_base = {"file_index": 2, "file_name": database.name}
    fields = {"label": "sample", "kind": "event", "payload": {"count": 1}}
    raw = json.dumps(fields)
    check("record_create", state(**db_base, steps=line_saved_steps, warning="confirmation_required"), raw)
    require(database.read_bytes() == original_bytes[database], "workspace_confirmation")
    created_steps = line_saved_steps + ["5: database_row_insert | records.sqlite3 | saved"]
    record = ["1: sample (event)"]
    document = json.dumps(fields, ensure_ascii=False, allow_nan=False, indent=2)
    check("record_create", state(**db_base, document=document, steps=created_steps,
                                 records=record, record_index=0, changed=True), raw, True)
    check("record", state(**db_base, document=document, steps=created_steps,
                          records=record, record_index=0), "0")
    check("record_save", state(**db_base, document=document, steps=created_steps,
                              records=record, record_index=0), raw, True)
    backups = root / ".shadowplayer-backups"
    before_update = record_disk_state(database, backups)
    fields["payload"]["count"] = 2
    updated_steps = created_steps + ["6: database_row_update | records.sqlite3 | saved"]
    updated_document = json.dumps(fields, ensure_ascii=False, allow_nan=False, indent=2)
    # The unconfirmed request retains the selected row and the five existing Steps.
    check("record_save", state(**db_base, document=document, steps=created_steps,
                              records=record, record_index=0, warning="confirmation_required"),
          json.dumps(fields))
    require_record_unchanged(before_update, database, backups, "workspace_record_unconfirmed")
    check("record_save", state(**db_base, document=updated_document, steps=updated_steps,
                              records=record, record_index=0, changed=True), json.dumps(fields), True)
    after_update = require_record_publication(before_update, database, backups)
    require_record_row(database, fields)
    check("record_save", state(**db_base, document=updated_document, steps=updated_steps,
                              records=record, record_index=0), json.dumps(fields), True)
    require_record_unchanged(after_update, database, backups, "workspace_record_noop")
    before_update = before_update[0]
    check("file_open", state(**lines_base, document=draft, steps=updated_steps, changed=True), "1")
    check("file_open", state(**db_base, steps=updated_steps, records=record, changed=True), "2")
    check("record", state(**db_base, document=updated_document, steps=updated_steps,
                          records=record, record_index=0, changed=True), "0")

    # OpenAI-Codex_GuardProbeAP: Bind the reopened row to the current root and database.
    target = {"value": json.dumps(fields), "confirmed": True, "root_token": expected_root_token(root),
              "database": database.name, "record_id": 1}
    unchanged = state(**db_base, document=updated_document, steps=updated_steps,
                      records=record, record_index=0)
    require_same(engine.call("workspace_checked_record_save", target), unchanged,
                 "workspace_record_noop")
    require_record_unchanged(after_update, database, backups, "workspace_record_noop")

    # No delete request below has a valid target. Reject it before any write.
    wrong_token = "0" * 64
    require(wrong_token != target["root_token"], "workspace_record_denied")
    for op, overrides in (
        ("workspace_checked_record_save", {"root_token": wrong_token}),
        ("workspace_checked_record_delete", {"root_token": wrong_token, "value": ""}),
        ("workspace_checked_record_delete", {"database": "../records.sqlite3", "value": ""}),
        ("workspace_checked_record_delete", {"database": "other/records.sqlite3", "value": ""}),
        ("workspace_checked_record_delete", {"record_id": True, "value": ""}),
        ("workspace_checked_record_delete", {"record_id": 2, "value": ""}),
        ("workspace_checked_record_delete", {"confirmed": 1, "value": ""}),
    ):
        engine.call(op, dict(target, **overrides), error="delegate_error")
        require_record_unchanged(after_update, database, backups, "workspace_record_denied")
        check("record", unchanged, "0")
    engine.call("workspace_new_json", {"value": "../outside.json", "confirmed": True},
                error="delegate_error")
    require(not (home / "outside.json").exists(), "workspace_boundary")
    backups = root / ".shadowplayer-backups"
    regular_path(backups, directory=True)
    backup_hashes = sorted(digest(path) for path in backups.iterdir())
    require(backup_hashes == sorted([*original_hashes.values(), before_update]), "workspace_backup")
    require(doc.read_bytes() == draft.encode() and lines.read_bytes() == draft.encode(),
            "workspace_source_changed")
    # Every mutating workspace operation requires its own explicit confirmation.
    current = dict(db_base, document=updated_document, steps=updated_steps,
                   records=record, record_index=0)
    disk_before_denials = {path: path.read_bytes() for path in (doc, lines, database)}
    records_before_denials = record_disk_state(database, backups)
    for op, value in (
        ("root_create", str(home / "not-created")), ("new_json", "not-created.json"),
        ("new_db", "not-created.sqlite3"),
        ("save", draft), ("discard", ""), ("trash", ""), ("restore", ""),
        ("record_create", raw), ("record_save", json.dumps(fields)), ("record_delete", ""),
    ):
        check(op, state(**current, warning="confirmation_required"), value)
    require(not (home / "not-created").exists() and not (root / "not-created.json").exists(),
            "workspace_confirmation")
    require(all(path.read_bytes() == data for path, data in disk_before_denials.items()),
            "workspace_confirmation")
    require_record_unchanged(records_before_denials, database, backups, "workspace_record_denied")
    check("root_switch", state(**current), "0")
    check("db", state(**current))
    check("db_page", state(**current), "1")
    check("discard", state(**current), confirmed=True)
    check("file_open", state(**current), "2")
    engine.call("workspace_record", {"value": "9", "confirmed": False}, error="delegate_error")
    engine.call("workspace_db_page", {"value": "2", "confirmed": False}, error="delegate_error")
    engine.call("workspace_unknown", {"value": "", "confirmed": False}, error="delegate_error")
    check("files", state(**current))

    # Create only after confirmation, then reopen the actual SQLite document.
    new_name = "z-new.sqlite3"
    new_db = root / new_name
    check("new_db", state(**current, warning="confirmation_required"), new_name)
    require(not new_db.exists(), "workspace_confirmation")
    new_steps = updated_steps + [f"7: create_file | {new_name} | saved"]
    new_state = dict(files=["data.json", "lines.jsonl", "records.sqlite3", new_name],
                     file_index=3, file_name=new_name, steps=new_steps)
    check("new_db", state(**new_state, changed=True), new_name, True)
    new_bytes = read_small(new_db, 4 * 1024 * 1024)
    connection = sqlite3.connect(":memory:")
    try:
        connection.deserialize(new_bytes)
        require(connection.execute("SELECT COUNT(*) FROM records").fetchone() == (0,),
                "workspace_new_database")
    finally:
        connection.close()
    engine.call("workspace_new_db", {"value": new_name, "confirmed": True}, error="delegate_error")
    require(read_small(new_db, 4 * 1024 * 1024) == new_bytes, "workspace_no_clobber")
    check("file_open", state(**new_state), "3")

    # Replace the synthetic directory at the same path without touching the original.
    original_root = home / "original-workspace"
    replacement_root = home / "replacement-workspace"
    root.rename(original_root)
    try:
        root.mkdir()
        for op, value, confirmed in (("files", "", False), ("root_open", str(root), False),
                                     ("new_db", "forbidden.sqlite3", True)):
            engine.call("workspace_" + op, {"value": value, "confirmed": confirmed},
                        error="delegate_error")
        require(not (root / "forbidden.sqlite3").exists(), "workspace_boundary")
    finally:
        if root.exists():
            root.rename(replacement_root)
        original_root.rename(root)
    check("files", state(**new_state))
    engine.close()

def verify(executable):
    env = os.environ
    system = sys.platform
    sha = approved_environment(env, system, platform.machine())
    temp = approved_install(executable, env, system)
    engine = installation_files(executable, sha, system)
    suffix = ".exe" if system == "win32" else ""
    root = executable.parent
    installed = (executable, engine, root / ("ShadowPlayerPractice" + suffix),
                 root / "ThirdPartyNotices" / "shadowplayer-native-notices.txt",
                 root / "_internal" / "shadowplayer_worker" / "assets" / "build-commit.txt")
    fingerprints = {path: fingerprint(path) for path in installed}
    # The hosted runner owns this fresh directory. No existing data is removed.
    work = Path(tempfile.mkdtemp(prefix="shadowplayer-native-qa-", dir=temp))
    child_env = isolated_environment(env, work / "home", system)
    cli_check(executable, child_env, system, sha)
    engine_self_check(engine, child_env, system, sha)
    with Engine(engine, child_env, system) as session:
        verify_engine(session, work / "home")
    require(all(fingerprint(path) == fingerprints[path] for path in installed),
            "installation_changed")


def main(argv=None):
    args = sys.argv[1:] if argv is None else list(argv)
    try:
        require(len(args) == 2 and args[0] == "--executable", "usage")
        verify(Path(args[1]))
    except Failure as error:
        print("NATIVE_DESKTOP_FAIL:" + error.code, file=sys.stderr)
        return 1
    except Exception:
        print("NATIVE_DESKTOP_FAIL:verification_error", file=sys.stderr)
        return 1
    print("NATIVE_DESKTOP_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


# OpenAI-Codex_native111_packcheck, OpenAI-Codex_native111_packed_sync
# OpenAI-Codex_RootSession
# OpenAI-Codex_NativeContractQ3
