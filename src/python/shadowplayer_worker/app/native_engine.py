"""Local line-oriented engine for the desktop shell. OpenAI-Codex_Engine, OpenAI-Codex_SourceExport, OpenAI-Codex_FrameEmitter."""

# OpenAI-Codex_ZipDataAI
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import importlib
import io
import json
import math
import os
from pathlib import Path
import re
import stat
import sys
from zipfile import ZipFile

MAX_REQUEST_BYTES = 1024 * 1024
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_WORKSPACE_REQUEST_BYTES = 10 * 1024 * 1024
MAX_WORKSPACE_RESPONSE_BYTES = 10 * 1024 * 1024
MAX_ROWS = 2048
VERSION = "1.1.1"
# OpenAI-Codex_VisualRoute: only these fixed codes may cross the visual boundary.
_VISUAL_OPS = frozenset({"visual_add", "visual_remove", "visual_open", "visual_export", "visual_recognize"})
_VISUAL_ERRORS = frozenset({
    "invalid_request", "not_authorized", "unavailable", "unsupported", "closed",
    "limit_exceeded", "source_changed", "capture_failed", "invalid_model",
    "not_ready", "no_model", "invalid_bundle", "io_error",
})
_ERRORS = frozenset({
    "bad_request", "bad_params", "unsupported_op", "training_not_ready", "invalid_zip",
    "unsupported_content", "io_error", "delegate_error", "internal_error",
    "response_too_large", "request_too_large", "close_failed",
    "original_mismatch", "export_incomplete",
}) | _VISUAL_ERRORS
_DELEGATES = {
    "workspace_": ("native_workspace", "NativeWorkspace"),
    "monitor_": ("native_monitor", "NativeMonitor"),
    "update_": ("native_update", "NativeUpdate"),
    "profile_": ("native_profile", "NativeProfile"),
    "devices_": ("native_devices", "NativeDevices"),
    "visual_": ("native_visual", "NativeVisual"),
}
_OP = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", re.ASCII)
_EXPORT_SOURCES = frozenset({"manual_keyboard", "manual_pointer", "manual_game_controller", "unknown"})


class EngineError(Exception):
    """A fixed protocol error with no request or exception details."""

    def __init__(self, code):
        self.code = code if code in _ERRORS else "internal_error"
        super().__init__(self.code)


def _require(condition, code="bad_params"):
    if not condition:
        raise EngineError(code)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "bad_request")
        result[key] = value
    return result


def _finite_float(value):
    result = float(value)
    _require(math.isfinite(result), "bad_request")
    return result


def _reject_constant(_value):
    raise EngineError("bad_request")


def _decode(raw):
    try:
        return json.loads(raw.decode("utf-8", errors="strict"), object_pairs_hook=_unique_object,
                          parse_float=_finite_float, parse_constant=_reject_constant)
    except (UnicodeError, ValueError, RecursionError):
        raise EngineError("bad_request") from None


def _keys(params, *names):
    _require(type(params) is dict and set(params) == set(names))


def _number(value):
    _require(type(value) in (int, float))
    try:
        number = float(value)
    except OverflowError:
        raise EngineError("bad_params") from None
    _require(math.isfinite(number))
    return number


def _policy(rows):
    from shadowplayer_worker.learning.play_style import PlayStyle

    _require(type(rows) is list and len(rows) <= MAX_ROWS)
    policy = PlayStyle()
    origin = None
    for row in rows:
        _require(type(row) is list and len(row) == 4)
        timestamp, dx, dy = (_number(value) for value in row[:3])
        action = row[3]
        _require(dy >= 0 and type(action) in (int, float))
        _require(-1 <= _number(action) <= 1)
        if type(action) is int:
            _require(action in (-1, 0, 1))
        if origin is None:
            origin = timestamp
        _require(math.isfinite(timestamp - origin))
        try:
            policy.record(timestamp, dx, dy, action)
        except ValueError:
            raise EngineError("bad_params") from None
    _require(policy.train(), "training_not_ready")
    return policy


def _rows(policy):
    return [list(row) for row in policy.trained_samples()]


def _local_zip(value, *, existing):
    _require(type(value) is str and 0 < len(value) <= 4096 and "\x00" not in value)
    _require(not value.startswith(("//", "\\\\")))
    path = Path(value)
    _require(path.is_absolute() and ".." not in path.parts and path.suffix.casefold() == ".zip")
    if sys.platform.startswith("linux"):
        from shadowplayer_worker.privacy.linux_storage import require_local_path

        try:
            require_local_path(path)
        except (OSError, ValueError):
            raise EngineError("bad_params") from None
    elif os.name == "nt":
        # Reject remote mapped drives as well as UNC and reparse paths.
        import ctypes

        drive_type = ctypes.windll.kernel32.GetDriveTypeW
        drive_type.argtypes = (ctypes.c_wchar_p,)
        drive_type.restype = ctypes.c_uint
        _require(drive_type(path.anchor) in (2, 3, 6))
    else:
        raise EngineError("bad_params")
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        try:
            info = current.lstat()
        except FileNotFoundError:
            _require(not existing and current == path)
            break
        _require(not stat.S_ISLNK(info.st_mode)
                 and not getattr(info, "st_file_attributes", 0) & 0x400)
        if current != path:
            _require(stat.S_ISDIR(info.st_mode))
    return path


def _export_sources(rows, values, policy):
    """Keep explicit observations aligned by position, including duplicate rows."""
    _require(type(values) is list and len(values) == len(rows))
    trained = policy.trained_samples()
    _require(len(trained) == len(rows))
    origin = _number(rows[0][0])
    for row, source, frozen in zip(rows, values, trained, strict=True):
        _require(type(source) is str and source in _EXPORT_SOURCES)
        action = row[3]
        if source in ("manual_keyboard", "manual_pointer"):
            _require(type(action) is int and action in (-1, 0, 1))
        elif source == "manual_game_controller":
            _require(type(action) is float and -1 <= _number(action) <= 1)
        # Unknown keeps the original integer or float without inferring a device.
        _require(frozen[:3] == (_number(row[0]) - origin, _number(row[1]), _number(row[2]))
                 and type(frozen[3]) is type(action) and frozen[3] == action)
    return tuple(values)


def _export(params):
    from shadowplayer_worker.learning.learning_package import (
        aggregate_source_categories, prepare_package_preview, save_package_preview,
    )

    _require(type(params) is dict)
    has_sources = "sample_sources" in params
    _keys(params, "rows", "path", *(("sample_sources",) if has_sources else ()))
    policy = _policy(params["rows"])
    sources = _export_sources(params["rows"], params["sample_sources"], policy) if has_sources else None
    path = _local_zip(params["path"], existing=False)
    try:
        if sources is None:
            # Legacy callers have no per-row observations. Keep the v4 unknown export.
            preview = prepare_package_preview(policy, source_category="unknown",
                                              consent_scope="this_local_export_only")
        else:
            preview = prepare_package_preview(
                policy, source_category=aggregate_source_categories(sources),
                consent_scope="this_local_export_only", sample_sources=sources,
            )
        save_package_preview(preview, path)
    except OSError:
        raise EngineError("io_error") from None
    except ValueError:
        raise EngineError("bad_params") from None
    return {"bytes": preview.size_bytes, "sha256": preview.sha256}


@dataclass(frozen=True, slots=True, repr=False)
class _LoadedZip:
    path: Path
    data: bytes
    sha256: str
    rows_json: str


def _rows_json(rows):
    # JSON preserves the distinction between discrete integers and floats.
    return json.dumps(rows, ensure_ascii=True, allow_nan=False, separators=(",", ":"))


# OpenAI-Codex_ZipAdoptionAI: bind the next confirmation without retaining a path.
def _zip_path_digest(value):
    _require(type(value) is str and 0 < len(value) <= 4096 and "\x00" not in value)
    return hashlib.sha256(value.encode("utf-8", "surrogatepass")).digest()


def _read_zip(value):
    from shadowplayer_worker.learning.learning_package import LEARNING_BUNDLE_LIMIT

    path = _local_zip(value, existing=True)
    try:
        before = path.lstat()
        _require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
                 and 0 < before.st_size <= LEARNING_BUNDLE_LIMIT, "invalid_zip")
        with path.open("rb") as stream:
            opened = os.fstat(stream.fileno())
            _require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino), "invalid_zip")
            data = stream.read(LEARNING_BUNDLE_LIMIT + 1)
            after = os.fstat(stream.fileno())
        final = path.lstat()
        identity = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
        _require(len(data) == before.st_size and identity(before) == identity(after) == identity(final)
                 and final.st_nlink == 1, "invalid_zip")
    except OSError:
        raise EngineError("io_error") from None
    return path, data


def _base_summary(project):
    from shadowplayer_worker.learning.learning_package import (
        LearningBundle, LearningPackage, MultiVisualBundle,
    )
    from shadowplayer_worker.learning.play_style import PlayStyle

    if type(project) is PlayStyle:
        policy = project
        extra = (getattr(project, "source_category", "unknown") != "unknown"
                 or getattr(project, "consent_scope", "unknown") != "unknown")
    elif type(project) is LearningPackage:
        policy = project.model
        extra = (project.temporal_model is not None or project.review_provenance is not None
                 or project.source_category != "unknown" or project.consent_scope != "unknown"
                 or any(source != "unknown" for source in project.sample_sources)
                 or bool(project.temporal_indices))
    elif type(project) in (LearningBundle, MultiVisualBundle):
        policy = project.play_style
        extra = (project.temporal_policy is not None or project.review_provenance is not None
                 or bool(getattr(project, "visual_examples", ()))
                 or bool(getattr(project, "visual_projects", ()))
                 or bool(project.temporal_indices) or bool(project.provenance.algorithms)
                 or bool(project.provenance.third_party_dependencies)
                 or project.provenance.source_category != "unknown"
                 or project.provenance.consent_scope != "unknown"
                 or any(source != "unknown" for source in project.sample_sources))
    else:
        raise EngineError("unsupported_content")
    _require(policy is None or type(policy) is PlayStyle, "unsupported_content")
    if policy is not None:
        extra = extra or policy.teach_quality is not None
    if policy is None or not policy.ready:
        return [], True
    return _rows(policy), bool(extra)


def _inspect_zip(value):
    from shadowplayer_worker.learning.learning_package import load_learning_project_bytes

    path, data = _read_zip(value)
    try:
        project = load_learning_project_bytes(data)
        # Read the version from the same fully validated outer archive.
        with ZipFile(io.BytesIO(data)) as archive:
            version = json.loads(archive.read("manifest.json").decode("ascii"))["version"]
        _require(type(version) is int and 1 <= version <= 8, "invalid_zip")
        rows, extra = _base_summary(project)
        temporal = getattr(project, "temporal_model", getattr(project, "temporal_policy", None))
        indices = getattr(project, "temporal_indices", ())
        projects = getattr(project, "visual_projects", ())
        examples = getattr(project, "visual_examples", ())
        project_count = len(projects) if projects else int(bool(examples))
        example_count = sum(len(group) for group in projects) if projects else len(examples)
        policy = getattr(project, "model", getattr(project, "play_style", project))
        _require(0 <= len(rows) <= MAX_ROWS and 0 <= len(indices) <= MAX_ROWS
                 and 0 <= project_count <= 512 and 0 <= example_count <= 512, "invalid_zip")
        summary = {"version": version, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                   "extra": extra, "base_rows": len(rows), "temporal": temporal is not None,
                   "temporal_rows": len(indices), "visual_projects": project_count,
                   "visual_examples": example_count,
                   "review": getattr(project, "review_provenance", None) is not None,
                   "quality": getattr(policy, "teach_quality", None) is not None}
    except (ValueError, KeyError, OSError, UnicodeError):
        raise EngineError("invalid_zip") from None
    return path, data, rows, summary


def _load(params):
    _keys(params, "path")
    path, data, rows, summary = _inspect_zip(params["path"])
    digest = summary["sha256"]
    cached = _LoadedZip(path, data, digest, _rows_json(rows)) if rows else None
    return {"rows": rows, "version": summary["version"], "sha256": digest, "bytes": len(data),
            "extra": summary["extra"]}, cached


def _export_original(params, cached):
    if "original_path" in params:
        _keys(params, "rows", "path", "original_sha256", "original_path")
        # Revalidate the selected source without changing session state.
        _result, source = _load({"path": params["original_path"]})
    else:
        _keys(params, "rows", "path", "original_sha256")
        source = cached
    _require(source is not None and type(params["original_sha256"]) is str
             and params["original_sha256"] == source.sha256, "original_mismatch")
    rows = params["rows"]
    _require(type(rows) is list and 0 < len(rows) <= MAX_ROWS, "unsupported_content")
    _require(_rows_json(rows) == source.rows_json, "original_mismatch")
    if "original_path" not in params:
        _source, current = _read_zip(str(source.path))
        _require(hashlib.sha256(current).hexdigest() == source.sha256 and current == source.data,
                 "original_mismatch")
    path = _local_zip(params["path"], existing=False)
    _require(path != source.path, "original_mismatch")
    try:
        stream = path.open("x+b")
    except OSError:
        raise EngineError("io_error") from None
    try:
        # Write only the explicitly selected new file; never stage a cached archive.
        with stream:
            opened = os.fstat(stream.fileno())
            if stream.write(source.data) != len(source.data):
                raise OSError("write_failed")
            stream.flush()
            os.fsync(stream.fileno())
            stream.seek(0)
            if stream.read(len(source.data) + 1) != source.data:
                raise OSError("verification_failed")
            final = path.lstat()
            if (final.st_dev, final.st_ino, final.st_nlink) != (opened.st_dev, opened.st_ino, 1):
                raise OSError("identity_changed")
    except OSError:
        # Do not remove a path that may have been replaced by another process.
        raise EngineError("export_incomplete") from None
    return {"bytes": len(source.data), "sha256": source.sha256}

class _Engine:
    def __init__(self):
        self._delegates = {}
        self._visual_error = ()
        self._loaded = None
        self._zip_preview = None

    def handle(self, op, params):
        if op != "load_zip":
            self._zip_preview = None
        if op == "ping":
            _keys(params)
            return {"version": VERSION}
        if op == "train":
            _keys(params, "rows")
            return {"rows": _rows(_policy(params["rows"]))}
        if op == "export_zip":
            if "original_sha256" in params or "original_path" in params:
                return _export_original(params, self._loaded)
            return _export(params)
        if op == "load_zip":
            preview, self._zip_preview = self._zip_preview, None
            if type(params) is dict and "preview" in params:
                _keys(params, "path", "preview")
                _require(params["preview"] is True)
                _path, _data, _rows_unused, summary = _inspect_zip(params["path"])
                if summary["base_rows"]:
                    # Retain only single-use digests, never the path or preview model.
                    self._zip_preview = (_zip_path_digest(params["path"]), summary["sha256"])
                return summary
            if type(params) is dict and "expected_sha256" in params:
                _keys(params, "path", "expected_sha256")
                digest = params["expected_sha256"]
                _require(type(digest) is str and re.fullmatch(r"[0-9a-f]{64}", digest, re.ASCII)
                         and preview == (_zip_path_digest(params["path"]), digest), "original_mismatch")
                result, loaded = _load({"path": params["path"]})
                _require(loaded is not None and result["sha256"] == digest, "original_mismatch")
                # The host may still reject this candidate. Only the legacy load updates _loaded.
                return result
            else:
                result, loaded = _load(params)
            # Failed or non-base loads never replace a previously adopted model.
            if loaded is not None:
                self._loaded = loaded
            return result
        if op.startswith("visual_") and op not in _VISUAL_OPS:
            raise EngineError("invalid_request")
        for prefix, (module, class_name) in _DELEGATES.items():
            if op.startswith(prefix):
                try:
                    if prefix not in self._delegates:
                        imported = importlib.import_module("." + module, __package__)
                        if prefix == "visual_":
                            error_type = getattr(imported, "VisualError", None)
                            if isinstance(error_type, type) and issubclass(error_type, Exception):
                                self._visual_error = error_type
                        self._delegates[prefix] = getattr(imported, class_name)()
                    result = self._delegates[prefix].handle(op, params)
                    _require(type(result) is dict, "delegate_error")
                    return result
                except Exception as error:
                    if prefix == "visual_":
                        code = getattr(error, "code", None) if isinstance(error, self._visual_error) else None
                        if type(code) is not str or code not in _VISUAL_ERRORS:
                            code = "invalid_request"
                        raise EngineError(code) from None
                    raise EngineError("delegate_error") from None
        raise EngineError("unsupported_op")

    def close(self):
        self._zip_preview = None
        self._loaded = None
        delegates, self._delegates = self._delegates, {}
        self._visual_error = ()
        success = True
        for delegate in delegates.values():
            try:
                delegate.close()
            except Exception:
                success = False
        return success


def _encode_response(identifier, *, result=None, error=None, workspace=False):
    response = ({"id": identifier, "ok": True, "result": result} if error is None
                else {"id": identifier, "ok": False, "error": error})
    try:
        data = bytearray()
        limit = MAX_WORKSPACE_RESPONSE_BYTES if workspace else MAX_RESPONSE_BYTES
        encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        for part in encoder.iterencode(response):
            encoded = part.encode("utf-8")
            if len(data) + len(encoded) + 1 > limit:
                return _encode_response(identifier, error="response_too_large")
            data.extend(encoded)
        data.append(10)
        return bytes(data)
    except (TypeError, ValueError, OverflowError, RecursionError):
        return _encode_response(identifier, error="internal_error")


# OpenAI-Codex_FrameEmitter: validate the complete frame before emitting any bytes.
def _encode_rgb_response(identifier, result):
    _require(type(identifier) is int and 1 <= identifier <= (1 << 64) - 1, "internal_error")
    _require(type(result) is dict and set(result) == {"frame", "width", "height", "rgb"},
             "internal_error")
    frame, width, height, pixels = (result[key] for key in ("frame", "width", "height", "rgb"))
    _require(type(frame) is int and 1 <= frame <= (1 << 53) - 1
             and type(width) is int and 1 <= width <= 960
             and type(height) is int and 1 <= height <= 540
             and type(pixels) is bytes and len(pixels) == width * height * 3, "internal_error")
    header = f"!sp-rgb-v1 {identifier} {frame} {width} {height} {len(pixels)}\n".encode("ascii")
    _require(len(header) - 1 <= 80, "internal_error")
    return b"".join((header, pixels, b"\n"))


def _write(stream, data):
    view = memoryview(data)
    while view:
        count = stream.write(view)
        if type(count) is not int or not 0 < count <= len(view):
            raise OSError("write_failed")
        view = view[count:]
    stream.flush()


def run_engine(stdin=None, stdout=None) -> int:
    """Serve UTF-8 JSON lines until EOF or an explicit stop request."""
    default_stdin, default_stdout = stdin is None, stdout is None
    if default_stdin:
        stdin = sys.stdin.buffer
    if default_stdout:
        stdout = sys.stdout.buffer
    engine = _Engine()
    status = 0
    try:
        # Buffered standard streams must remain binary on Windows, including LF pixels.
        if os.name == "nt":
            import msvcrt

            for stream, use_default in ((stdin, default_stdin), (stdout, default_stdout)):
                if use_default:
                    msvcrt.setmode(stream.fileno(), os.O_BINARY)
        while True:
            line = stdin.readline(MAX_WORKSPACE_REQUEST_BYTES + 2)
            if not line:
                break
            if type(line) is not bytes:
                status = 1
                break
            body = line[:-1] if line.endswith(b"\n") else line
            if len(body) > MAX_WORKSPACE_REQUEST_BYTES:
                while line and not line.endswith(b"\n"):
                    line = stdin.readline(MAX_WORKSPACE_REQUEST_BYTES + 2)
                _write(stdout, _encode_response(0, error="request_too_large"))
                continue
            identifier = 0
            stop = False
            result = None
            try:
                try:
                    request = _decode(body)
                except EngineError:
                    if len(body) > MAX_REQUEST_BYTES:
                        raise EngineError("request_too_large") from None
                    raise
                if type(request) is dict and type(request.get("id")) is int and request["id"] > 0:
                    identifier = request["id"]
                _require(identifier > 0 and type(request) is dict
                         and set(request) == {"id", "op", "params"}, "bad_request")
                op, params = request["op"], request["params"]
                if op == "monitor_frame_rgb" and identifier > (1 << 64) - 1:
                    identifier = 0
                    raise EngineError("bad_request")
                _require(len(body) <= MAX_REQUEST_BYTES
                         or (type(op) is str and op.startswith("workspace_")), "request_too_large")
                _require(type(op) is str and len(op) <= 64 and _OP.fullmatch(op) is not None
                         and type(params) is dict, "bad_request")
                if op == "stop":
                    _keys(params)
                    stop = True
                    if not engine.close():
                        status = 1
                        raise EngineError("close_failed")
                    result = {}
                else:
                    result = engine.handle(op, params)
                if op == "monitor_frame_rgb":
                    response = _encode_rgb_response(identifier, result)
                else:
                    response = _encode_response(identifier, result=result, workspace=op.startswith("workspace_"))
            except EngineError as error:
                engine._zip_preview = None
                response = _encode_response(identifier, error=error.code)
            except Exception:
                engine._zip_preview = None
                response = _encode_response(identifier, error="internal_error")
            # A failed write terminates the stream; never append a JSON error to a partial frame.
            result = None
            _write(stdout, response)
            del response
            if stop:
                break
    except (OSError, ValueError):
        status = 1
    finally:
        if not engine.close():
            status = 1
    return status


def main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    return run_engine() if arguments == ["--native-engine"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

# OpenAI-Codex_Engine
