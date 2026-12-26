"""Isolated first-party practice window and its bounded JSONL child protocol.

The module has no import-time window, process, input, or capture side effects.
"""

from __future__ import annotations

import ctypes as ct
import importlib.util
import json
import math
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

try:
    from PIL import Image, ImageDraw
except (ImportError, OSError):
    if sys.platform != "linux":
        raise
    Image = ImageDraw = None


FRAME_WIDTH = 480
FRAME_HEIGHT = 300
WINDOW_CLASS_NAME = "ShadowPlayerPracticeV1"
# The host recognizes this fixed Linux child status without reading stderr.
LINUX_BACKEND_INIT_EXIT_CODE = 20
LINUX_IMAGE_DEPENDENCY_EXIT_CODE = 21
LINUX_BACKEND_DEPENDENCY_EXIT_CODE = 22
LINUX_DISPLAY_EXIT_CODE = 23
WINDOW_TITLE = "ShadowPlayer Practice"
PROTOCOL_VERSION = 1
MAX_JSONL_BYTES = 512
MAX_STEPS = 18
MAX_LAUNCH_SECONDS = 5.0
MAX_STEP_SECONDS = 0.450
MIN_STEP_INTERVAL_SECONDS = 0.250
MAX_STEP_GAP_SECONDS = 0.500
MAX_IDLE_SECONDS = 90.0
MAX_TERMINAL_SECONDS = 90.0

BALL_COLOR = (0xFF, 0xB7, 0x56)
PADDLE_COLOR = (0x87, 0xF4, 0xEF)
BACKGROUND_COLOR = (0x12, 0x18, 0x22)
READOUT_COLOR = (0xD8, 0xDE, 0xE9)
GRID_COLOR = (0x24, 0x2C, 0x38)
GUIDE_COLOR = (0x39, 0x45, 0x56)
PROGRESS_FILL_COLOR = (0x55, 0x68, 0x80)
PROGRESS_EMPTY_COLOR = (0x24, 0x2C, 0x38)
PROGRESS_EDGE_COLOR = (0x4A, 0x57, 0x69)

TRAINING_START_GROUPS = (
    (40, 440, 72, 408, 104, 376, 136, 344, 168, 312, 200, 280, 232, 248, 240),
    (36, 436, 68, 404, 100, 372, 132, 340, 164, 308, 196, 276, 228, 244, 235),
    (44, 444, 76, 412, 108, 380, 140, 348, 172, 316, 204, 284, 236, 252, 245),
)
TRAINING_STARTS = tuple(
    value for group in TRAINING_START_GROUPS for value in group
)
DRY_STARTS = (
    48, 432, 88, 392, 123, 357, 156, 324, 176, 304,
    207, 273, 217, 263, 101, 379, 143, 337, 190, 290,
)
EVALUATION_STARTS = (
    55, 425, 84, 396, 115, 365, 152, 328, 181, 299,
    213, 267, 223, 257, 95, 385, 146, 334, 193, 287,
)

ERROR_CODES = frozenset({
    "protocol_error",
    "window_error",
    "window_tk_error", "window_image_error", "window_map_error", "window_identity_error",
    "launch_timeout",
    "step_timeout",
    "idle_timeout",
    "target_closed",
})

_SESSION_PATTERN = re.compile(r"[0-9a-f]{32}\Z")
_GROUP_STARTS = {
    "training": TRAINING_STARTS,
    "dry": DRY_STARTS,
    "evaluation": EVALUATION_STARTS,
}


@dataclass(frozen=True, slots=True)
class PracticeFrameState:
    """The visible geometry for one frame; it contains no outcome or label."""

    signal_x: int
    frame_id: int = 0
    paddle_center_x: int = 240


def _validate_frame_state(state: PracticeFrameState) -> None:
    if not isinstance(state, PracticeFrameState):
        raise TypeError("state must be a PracticeFrameState")
    if type(state.signal_x) is not int or not 0 <= state.signal_x < FRAME_WIDTH:
        raise ValueError("signal_x is outside the practice frame")
    if type(state.frame_id) is not int or not 0 <= state.frame_id <= MAX_STEPS:
        raise ValueError("frame_id is outside the practice round")
    if type(state.paddle_center_x) is not int or not 32 <= state.paddle_center_x <= 448:
        raise ValueError("paddle_center_x is outside the practice bounds")


def render_practice_frame(state: PracticeFrameState) -> Image.Image:
    """Return the current 480x300 RGB practice frame without external state."""

    _validate_frame_state(state)
    image = Image.new("RGB", (FRAME_WIDTH, FRAME_HEIGHT), BACKGROUND_COLOR)
    draw = ImageDraw.Draw(image)

    for x in range(0, FRAME_WIDTH, 24):
        draw.line((x, 0, x, 260), fill=GRID_COLOR)
    for y in range(0, 261, 24):
        draw.line((0, y, FRAME_WIDTH - 1, y), fill=GRID_COLOR)

    signal_y = 132 if state.frame_id == MAX_STEPS else 18 + 14 * state.frame_id
    for y in range(28, 260, 12):
        draw.line((state.signal_x, y, state.signal_x, min(y + 5, 260)), fill=GUIDE_COLOR)
    draw.line((0, 260, FRAME_WIDTH - 1, 260), fill=GUIDE_COLOR)

    draw.ellipse(
        (
            state.signal_x - 9,
            signal_y - 9,
            state.signal_x + 9,
            signal_y + 9,
        ),
        fill=BALL_COLOR,
    )
    draw.rectangle(
        (
            state.paddle_center_x - 32,
            268,
            state.paddle_center_x + 32,
            279,
        ),
        fill=PADDLE_COLOR,
    )
    readout = (
        "LANDING REVIEW"
        if state.frame_id == MAX_STEPS
        else f"FRAME {state.frame_id:02d} / {MAX_STEPS:02d}"
    )
    draw.text((8, 283), readout, fill=READOUT_COLOR)
    progress_left, progress_top, cell_width, cell_height, gap = 312, 284, 7, 9, 2
    for index in range(MAX_STEPS):
        left = progress_left + index * (cell_width + gap)
        draw.rectangle(
            (left, progress_top, left + cell_width - 1, progress_top + cell_height - 1),
            fill=PROGRESS_FILL_COLOR if index < state.frame_id else PROGRESS_EMPTY_COLOR,
            outline=PROGRESS_EDGE_COLOR,
        )
    return image


def practice_child_command() -> tuple[str, ...]:
    """Return the fixed isolated child command; this function never launches it."""

    if getattr(sys, "frozen", False):
        try:
            executable = Path(sys.executable).resolve(strict=True)
        except (OSError, RuntimeError, ValueError):
            raise RuntimeError("Practice target could not be started.") from None
        if sys.platform == "win32":
            name_matches = executable.name.casefold() == "shadowplayerpractice.exe"
        elif sys.platform.startswith("linux"):
            name_matches = executable.name == "ShadowPlayerPractice"
        else:
            name_matches = False
        if not executable.is_file() or not name_matches:
            raise RuntimeError("Practice target could not be started.")
        if sys.platform.startswith("linux") and not os.access(executable, os.X_OK):
            raise RuntimeError("Practice target could not be started.")
        return (str(executable), "--practice-child")

    return (
        sys.executable,
        "-B",
        "-I",
        str(Path(__file__).resolve()),
        "--practice-child",
    )


class _ProtocolError(ValueError):
    pass


def _duplicate_rejecting_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise _ProtocolError("duplicate JSON key")
        result[key] = value
    return result


def _reject_json_constant(value):
    raise _ProtocolError("non-finite JSON number")


def _decode_jsonl_line(raw: bytes) -> dict:
    if not isinstance(raw, bytes):
        raise _ProtocolError("protocol input must be bytes")
    if len(raw) > MAX_JSONL_BYTES or not raw.endswith(b"\n"):
        raise _ProtocolError("invalid JSONL line length or terminator")
    if b"\r" in raw:
        raise _ProtocolError("CR is not permitted in JSONL")
    try:
        text = raw[:-1].decode("ascii", errors="strict")
    except UnicodeDecodeError as error:
        raise _ProtocolError("protocol input must be ASCII") from error
    try:
        message = json.loads(
            text,
            object_pairs_hook=_duplicate_rejecting_object,
            parse_constant=_reject_json_constant,
        )
    except _ProtocolError:
        raise
    except (json.JSONDecodeError, TypeError, ValueError) as error:
        raise _ProtocolError("invalid JSON object") from error
    if not isinstance(message, dict):
        raise _ProtocolError("each line must contain one JSON object")
    return message


def _require_exact_keys(message: dict, expected: set[str]) -> None:
    if set(message) != expected:
        raise _ProtocolError("unexpected protocol keys")


def _require_session(value) -> str:
    if not isinstance(value, str) or _SESSION_PATTERN.fullmatch(value) is None:
        raise _ProtocolError("invalid session id")
    return value


def _require_integer(value, *, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise _ProtocolError("invalid integer field")
    return value


def _validate_open(message: dict) -> tuple[str, str, int]:
    _require_exact_keys(message, {"v", "session", "seq", "op", "group", "index"})
    if type(message["v"]) is not int or message["v"] != PROTOCOL_VERSION:
        raise _ProtocolError("unsupported protocol version")
    session = _require_session(message["session"])
    if _require_integer(message["seq"], minimum=0, maximum=0) != 0:
        raise _ProtocolError("open sequence must be zero")
    if message["op"] != "open":
        raise _ProtocolError("first operation must open the target")
    group = message["group"]
    if not isinstance(group, str) or group not in _GROUP_STARTS:
        raise _ProtocolError("unknown practice group")
    index = _require_integer(message["index"], minimum=0, maximum=len(_GROUP_STARTS[group]) - 1)
    return session, group, index


def _validate_step(message: dict, session: str, expected_sequence: int) -> tuple[int, float]:
    _require_exact_keys(message, {"v", "session", "seq", "op", "frame", "action"})
    if type(message["v"]) is not int or message["v"] != PROTOCOL_VERSION:
        raise _ProtocolError("unsupported protocol version")
    if _require_session(message["session"]) != session:
        raise _ProtocolError("session changed")
    sequence = _require_integer(message["seq"], minimum=1, maximum=MAX_STEPS)
    if sequence != expected_sequence:
        raise _ProtocolError("step sequence is not contiguous")
    frame = _require_integer(message["frame"], minimum=0, maximum=MAX_STEPS - 1)
    if frame != sequence - 1 or message["op"] != "step":
        raise _ProtocolError("step frame or operation is invalid")
    action = message["action"]
    if type(action) not in (int, float):
        raise _ProtocolError("action must be a finite number in [-1, 1]")
    if (type(action) is float and not math.isfinite(action)) or not -1 <= action <= 1:
        raise _ProtocolError("action must be a finite number in [-1, 1]")
    return sequence, float(action)


@dataclass(frozen=True, slots=True)
class _InputRecord:
    raw: bytes | None = None
    issue: str | None = None


class _JsonlReceiver:
    """Bounded, single-reader JSONL buffer for native pipes or memory test pipes."""

    def __init__(self, stream, api):
        self._stream = stream
        self._api = api
        self._buffer = bytearray()
        self._eof = False
        self._eof_reported = False
        self._issue = None

    def _read_more(self) -> bool:
        if self._eof or self._issue is not None:
            return False
        limit = max(1, MAX_JSONL_BYTES + 1 - len(self._buffer))
        try:
            memory_reader = getattr(self._stream, "read_available", None)
            if callable(memory_reader):
                data = memory_reader(limit)
            elif hasattr(self._stream, "getbuffer") and callable(getattr(self._stream, "read", None)):
                data = self._stream.read(limit)
                if data == b"":
                    data = None
            else:
                native_reader = getattr(self._api, "read_available", None)
                if not callable(native_reader):
                    raise OSError("stdin must be a native pipe or a non-blocking memory stream")
                data = native_reader(self._stream, limit)
        except Exception:
            self._issue = "read_error"
            return False
        if data is None:
            self._eof = True
            return False
        if not isinstance(data, bytes):
            self._issue = "non_ascii"
            return False
        if not data:
            return False
        self._buffer.extend(data)
        if len(self._buffer) > MAX_JSONL_BYTES + 1:
            self._issue = "line_too_long"
            return False
        return True

    def next_record(self) -> _InputRecord | None:
        if self._issue is not None:
            issue, self._issue = self._issue, None
            self._eof = True
            self._buffer.clear()
            return _InputRecord(issue=issue)
        newline = self._buffer.find(b"\n")
        if newline >= 0:
            length = newline + 1
            if length > MAX_JSONL_BYTES:
                self._buffer.clear()
                self._eof = True
                return _InputRecord(issue="line_too_long")
            raw = bytes(self._buffer[:length])
            del self._buffer[:length]
            return _InputRecord(raw=raw)
        if len(self._buffer) > MAX_JSONL_BYTES:
            self._buffer.clear()
            self._eof = True
            return _InputRecord(issue="line_too_long")
        if self._eof:
            if self._buffer:
                self._buffer.clear()
                return _InputRecord(issue="partial_line")
            if not self._eof_reported:
                self._eof_reported = True
                return _InputRecord()
            return None
        self._read_more()
        newline = self._buffer.find(b"\n")
        if newline >= 0:
            return self.next_record()
        if self._issue is not None or self._eof:
            return self.next_record()
        return None

    def has_pending_command(self) -> bool:
        if self._buffer or self._issue is not None:
            return True
        if self._eof:
            return False
        return self._read_more() and bool(self._buffer)


def _write_jsonl(stream, response: dict) -> bool:
    try:
        encoded = (json.dumps(response, separators=(",", ":"), ensure_ascii=True,
                            allow_nan=False) + "\n").encode("ascii")
        if len(encoded) > MAX_JSONL_BYTES:
            return False
        try:
            written = stream.write(encoded)
        except TypeError:
            text = encoded.decode("ascii")
            written = stream.write(text)
            if written != len(text):
                return False
        else:
            if written != len(encoded):
                return False
        flush = getattr(stream, "flush", None)
        if callable(flush):
            flush()
        return True
    except Exception:
        return False


def _monotonic(api) -> float:
    clock = getattr(api, "monotonic", None)
    return float(clock()) if callable(clock) else time.monotonic()


def _initial_state(group: str, index: int) -> PracticeFrameState:
    return PracticeFrameState(signal_x=_GROUP_STARTS[group][index])


def _advanced_state(state: PracticeFrameState, action: float, sequence: int) -> PracticeFrameState:
    paddle_x = max(32, min(448, state.paddle_center_x + round(16 * action)))
    return PracticeFrameState(
        signal_x=state.signal_x,
        frame_id=sequence,
        paddle_center_x=paddle_x,
    )


def _valid_error_context(message: dict) -> tuple[str, int] | None:
    session, sequence = message.get("session"), message.get("seq")
    if (isinstance(session, str) and _SESSION_PATTERN.fullmatch(session)
            and type(sequence) is int and 0 <= sequence <= MAX_STEPS):
        return session, sequence
    return None


def _stop_response(session: str, sequence: int, code: str) -> dict:
    if code not in ERROR_CODES:
        code = "protocol_error"
    return {
        "v": PROTOCOL_VERSION,
        "session": session,
        "seq": sequence,
        "status": "stopped",
        "error": code,
    }


class _LinuxDependencyError(OSError):
    pass


class _LinuxDisplayError(OSError):
    pass


def _default_window_api():
    if sys.platform == "win32":
        return ShadowPlayerPracticeV1()
    if sys.platform.startswith("linux"):
        if __package__:
            from . import practice_target_linux as backend
        else:
            script_path = Path(__file__).resolve(strict=True)
            module_path = script_path.with_name("practice_target_linux.py").resolve(strict=True)
            if module_path.parent != script_path.parent or not module_path.is_file():
                raise OSError("The Linux practice backend is unavailable")
            spec = importlib.util.spec_from_file_location(
                "_shadowplayer_practice_target_linux_v1", module_path,
            )
            if spec is None or spec.loader is None:
                raise OSError("The Linux practice backend is unavailable")
            backend = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(backend)
        try:
            return backend.ShadowPlayerPracticeLinuxV1(
                window_title=WINDOW_TITLE, window_class_name=WINDOW_CLASS_NAME,
            )
        except backend.LinuxPracticeDependencyError:
            raise _LinuxDependencyError from None
        except backend.LinuxPracticeDisplayError:
            raise _LinuxDisplayError from None
    raise OSError("The practice target platform is unsupported")


def run_target_process(stdin, stdout, win32_api=None, *, window_api=None) -> int:
    """Serve JSONL v1 with a platform window backend or the legacy Win32 injection."""

    if win32_api is not None and window_api is not None:
        return 2
    try:
        api = window_api if window_api is not None else (
            win32_api if win32_api is not None else _default_window_api()
        )
    except Exception as error:
        if sys.platform == "linux" and win32_api is None and window_api is None:
            if isinstance(error, _LinuxDependencyError):
                return LINUX_BACKEND_DEPENDENCY_EXIT_CODE
            if isinstance(error, _LinuxDisplayError):
                return LINUX_DISPLAY_EXIT_CODE
            return LINUX_BACKEND_INIT_EXIT_CODE
        return 2
    started_at = _monotonic(api)

    receiver = _JsonlReceiver(stdin, api)
    session = None
    last_sequence = 0
    expected_sequence = 1
    state = None
    opened_at = None
    last_step_at = None
    finished_at = None
    last_frame_at = None
    return_code = 0

    def send_stop(code: str, *, sequence: int | None = None, explicit_session: str | None = None):
        nonlocal return_code
        return_code = 1
        active_session = explicit_session or session
        if active_session is None:
            return False
        return _write_jsonl(stdout, _stop_response(
            active_session,
            last_sequence if sequence is None else sequence,
            code,
        ))

    def expired(now: float) -> str | None:
        if session is None:
            return "launch_timeout" if now - started_at >= MAX_LAUNCH_SECONDS else None
        if state.frame_id == 0 and now - opened_at >= MAX_IDLE_SECONDS:
            return "idle_timeout"
        if 0 < state.frame_id < MAX_STEPS and now - last_step_at >= MAX_STEP_GAP_SECONDS:
            return "step_timeout"
        if state.frame_id == MAX_STEPS and now - finished_at >= MAX_TERMINAL_SECONDS:
            return "idle_timeout"
        return None

    try:
        while True:
            timeout_code = expired(_monotonic(api))
            if timeout_code is not None:
                send_stop(timeout_code)
                break

            try:
                if not api.pump_messages():
                    send_stop("target_closed")
                    break
            except Exception:
                send_stop("window_error")
                break

            try:
                record = receiver.next_record()
            except Exception:
                send_stop("protocol_error")
                break
            if record is None:
                time.sleep(0.005)
                continue
            timeout_code = expired(_monotonic(api))
            if timeout_code is not None:
                send_stop(timeout_code)
                break
            if record.issue is not None:
                if session is not None:
                    send_stop("protocol_error")
                else:
                    return_code = 1
                break
            if record.raw is None:
                break

            try:
                message = _decode_jsonl_line(record.raw)
            except _ProtocolError:
                send_stop("protocol_error")
                break

            if session is None:
                try:
                    candidate_session, group, index = _validate_open(message)
                    if group == "evaluation" and not getattr(api, "_real_native_backend", False):
                        raise _ProtocolError("evaluation is reserved for the native window")
                except _ProtocolError:
                    context = _valid_error_context(message)
                    if context is not None:
                        send_stop("protocol_error", sequence=context[1], explicit_session=context[0])
                    else:
                        return_code = 1
                    break

                state = _initial_state(group, index)
                image = render_practice_frame(state)
                try:
                    hwnd = api.open(image)
                except Exception as error:
                    code = "window_error"
                    if sys.platform == "linux":
                        classify = getattr(api, "open_error_code", None)
                        if callable(classify):
                            try:
                                code = classify(error)
                            except Exception:
                                code = "window_error"
                    send_stop(code, sequence=0, explicit_session=candidate_session)
                    break
                finally:
                    image.close()
                if type(hwnd) is not int or not 0 < hwnd <= (1 << 64) - 1:
                    send_stop("window_error", sequence=0, explicit_session=candidate_session)
                    break
                session = candidate_session
                last_sequence = 0
                opened_at = _monotonic(api)
                last_frame_at = opened_at
                if opened_at - started_at >= MAX_LAUNCH_SECONDS:
                    send_stop("launch_timeout", sequence=0)
                    break
                if receiver.has_pending_command():
                    send_stop("protocol_error", sequence=0)
                    break
                if not _write_jsonl(stdout, {
                    "v": PROTOCOL_VERSION,
                    "session": session,
                    "seq": 0,
                    "status": "idle",
                    "hwnd": hwnd,
                }):
                    return_code = 1
                    break
                continue

            try:
                sequence, action = _validate_step(message, session, expected_sequence)
            except _ProtocolError:
                send_stop("protocol_error")
                break

            request_at = _monotonic(api)
            if request_at - last_frame_at < MIN_STEP_INTERVAL_SECONDS:
                send_stop("protocol_error", sequence=sequence)
                break

            step_started = _monotonic(api)
            next_state = _advanced_state(state, action, sequence)
            image = render_practice_frame(next_state)
            try:
                api.update(image)
            except Exception:
                send_stop("window_error")
                break
            finally:
                image.close()
            step_finished = _monotonic(api)
            if step_finished - step_started > MAX_STEP_SECONDS:
                send_stop("step_timeout", sequence=sequence)
                break

            state = next_state
            last_sequence = sequence
            expected_sequence = sequence + 1
            last_step_at = step_finished
            if sequence == MAX_STEPS:
                finished_at = step_finished
            last_frame_at = step_finished
            if receiver.has_pending_command():
                send_stop("protocol_error", sequence=sequence)
                break
            if sequence == MAX_STEPS:
                response = {
                    "v": PROTOCOL_VERSION,
                    "session": session,
                    "seq": sequence,
                    "status": "finished",
                }
            else:
                response = {
                    "v": PROTOCOL_VERSION,
                    "session": session,
                    "seq": sequence,
                    "status": "running",
                }
            if not _write_jsonl(stdout, response):
                return_code = 1
                break
    finally:
        try:
            api.close()
        except Exception:
            pass
    return return_code


class ShadowPlayerPracticeV1:
    """Native non-activating fixed-client window used only in the child process."""

    def __init__(self):
        if sys.platform != "win32":
            raise OSError("The practice target requires Windows")

        self._user32 = ct.WinDLL("user32", use_last_error=True)
        self._gdi32 = ct.WinDLL("gdi32", use_last_error=True)
        self._kernel32 = ct.WinDLL("kernel32", use_last_error=True)
        self._real_native_backend = all(
            type(getattr(library, "_handle", None)) is int
            and getattr(library, "_handle", 0) > 0
            for library in (self._user32, self._gdi32, self._kernel32)
        )
        self._hwnd = None
        self._closed = False
        self._initial_paint_complete = False
        self._frame_pixels = None
        self._wndproc_type = ct.WINFUNCTYPE(ct.c_ssize_t, ct.c_void_p, ct.c_uint,
                                            ct.c_size_t, ct.c_ssize_t)
        class Point(ct.Structure):
            _fields_ = [("x", ct.c_int32), ("y", ct.c_int32)]

        class Message(ct.Structure):
            _fields_ = [
                ("hwnd", ct.c_void_p),
                ("message", ct.c_uint),
                ("wParam", ct.c_size_t),
                ("lParam", ct.c_ssize_t),
                ("time", ct.c_uint),
                ("pt", Point),
                ("lPrivate", ct.c_uint),
            ]

        self._Message = Message
        self._configure_api()

    def _bind(self, library, name, restype, argtypes):
        function = getattr(library, name)
        function.restype = restype
        function.argtypes = argtypes
        return function

    def _configure_api(self):
        user32, gdi32, kernel32 = self._user32, self._gdi32, self._kernel32
        self._def_window_proc = self._bind(
            user32, "DefWindowProcW", ct.c_ssize_t,
            [ct.c_void_p, ct.c_uint, ct.c_size_t, ct.c_ssize_t],
        )
        self._register_class = self._bind(
            user32, "RegisterClassExW", ct.c_ushort, [ct.c_void_p],
        )
        self._get_module_handle = self._bind(
            kernel32, "GetModuleHandleW", ct.c_void_p, [ct.c_wchar_p],
        )
        self._adjust_window_rect_for_dpi = self._bind(
            user32, "AdjustWindowRectExForDpi", ct.c_int,
            [ct.c_void_p, ct.c_uint, ct.c_int, ct.c_uint, ct.c_uint],
        )
        self._get_dpi_for_system = self._bind(user32, "GetDpiForSystem", ct.c_uint, [])
        self._create_window = self._bind(
            user32, "CreateWindowExW", ct.c_void_p,
            [ct.c_uint, ct.c_wchar_p, ct.c_wchar_p, ct.c_uint,
             ct.c_int, ct.c_int, ct.c_int, ct.c_int,
             ct.c_void_p, ct.c_void_p, ct.c_void_p, ct.c_void_p],
        )
        self._show_window = self._bind(user32, "ShowWindow", ct.c_int, [ct.c_void_p, ct.c_int])
        self._get_client_rect = self._bind(user32, "GetClientRect", ct.c_int, [ct.c_void_p, ct.c_void_p])
        self._invalidate_rect = self._bind(user32, "InvalidateRect", ct.c_int, [ct.c_void_p, ct.c_void_p, ct.c_int])
        self._update_window = self._bind(user32, "UpdateWindow", ct.c_int, [ct.c_void_p])
        self._destroy_window = self._bind(user32, "DestroyWindow", ct.c_int, [ct.c_void_p])
        self._begin_paint = self._bind(user32, "BeginPaint", ct.c_void_p, [ct.c_void_p, ct.c_void_p])
        self._end_paint = self._bind(user32, "EndPaint", ct.c_int, [ct.c_void_p, ct.c_void_p])
        self._peek_message = self._bind(
            user32, "PeekMessageW", ct.c_int,
            [ct.c_void_p, ct.c_void_p, ct.c_uint, ct.c_uint, ct.c_uint],
        )
        self._translate_message = self._bind(user32, "TranslateMessage", ct.c_int, [ct.c_void_p])
        self._dispatch_message = self._bind(user32, "DispatchMessageW", ct.c_ssize_t, [ct.c_void_p])
        self._post_quit = self._bind(user32, "PostQuitMessage", None, [ct.c_int])
        self._set_dpi_context = self._bind(
            user32, "SetThreadDpiAwarenessContext", ct.c_void_p, [ct.c_void_p],
        )
        self._set_dibits = self._bind(
            gdi32, "SetDIBitsToDevice", ct.c_uint,
            [ct.c_void_p, ct.c_int, ct.c_int, ct.c_uint, ct.c_uint,
             ct.c_int, ct.c_int, ct.c_uint, ct.c_uint, ct.c_void_p,
             ct.c_void_p, ct.c_uint],
        )
        self._gdi_flush = self._bind(gdi32, "GdiFlush", ct.c_int, [])
        self._peek_named_pipe = self._bind(
            kernel32, "PeekNamedPipe", ct.c_int,
            [ct.c_void_p, ct.c_void_p, ct.c_uint, ct.c_void_p,
             ct.POINTER(ct.c_uint), ct.c_void_p],
        )
        self._read_file = self._bind(
            kernel32, "ReadFile", ct.c_int,
            [ct.c_void_p, ct.c_void_p, ct.c_uint,
             ct.POINTER(ct.c_uint), ct.c_void_p],
        )

    @staticmethod
    def _bitmap_types():
        class BitmapInfoHeader(ct.Structure):
            _fields_ = [
                ("biSize", ct.c_uint32),
                ("biWidth", ct.c_int32),
                ("biHeight", ct.c_int32),
                ("biPlanes", ct.c_uint16),
                ("biBitCount", ct.c_uint16),
                ("biCompression", ct.c_uint32),
                ("biSizeImage", ct.c_uint32),
                ("biXPelsPerMeter", ct.c_int32),
                ("biYPelsPerMeter", ct.c_int32),
                ("biClrUsed", ct.c_uint32),
                ("biClrImportant", ct.c_uint32),
            ]

        class BitmapInfo(ct.Structure):
            _fields_ = [("bmiHeader", BitmapInfoHeader), ("bmiColors", ct.c_uint32 * 1)]

        return BitmapInfoHeader, BitmapInfo

    def _frame_buffer(self, image: Image.Image) -> bytes:
        if image.mode != "RGB" or image.size != (FRAME_WIDTH, FRAME_HEIGHT):
            raise ValueError("practice window accepts only a 480x300 RGB frame")
        return image.tobytes("raw", "BGRX")

    def _paint_client(self, hdc) -> bool:
        if not hdc or self._frame_pixels is None:
            return False
        header_type, info_type = self._bitmap_types()
        header = header_type(
            ct.sizeof(header_type), FRAME_WIDTH, -FRAME_HEIGHT, 1, 32,
            0, len(self._frame_pixels), 0, 0, 0, 0,
        )
        info = info_type(header, (ct.c_uint32 * 1)(0))
        pixels = ct.create_string_buffer(self._frame_pixels)
        painted = self._set_dibits(
            hdc, 0, 0, FRAME_WIDTH, FRAME_HEIGHT,
            0, 0, 0, FRAME_HEIGHT,
            ct.cast(pixels, ct.c_void_p), ct.byref(info), 0,
        )
        return painted == FRAME_HEIGHT and bool(self._gdi_flush())

    def _window_proc(self, hwnd, message, wparam, lparam):
        WM_PAINT = 0x000F
        WM_ERASEBKGND = 0x0014
        WM_CLOSE = 0x0010
        WM_DESTROY = 0x0002
        WM_MOUSEACTIVATE = 0x0021
        WM_PRINT = 0x0317
        WM_PRINTCLIENT = 0x0318
        MA_NOACTIVATE = 3

        try:
            if message == WM_PAINT:
                class PaintStruct(ct.Structure):
                    _fields_ = [
                        ("hdc", ct.c_void_p),
                        ("fErase", ct.c_int),
                        ("rcPaint", ct.c_int32 * 4),
                        ("fRestore", ct.c_int),
                        ("fIncUpdate", ct.c_int),
                        ("rgbReserved", ct.c_byte * 32),
                    ]

                paint = PaintStruct()
                hdc = self._begin_paint(hwnd, ct.byref(paint))
                painted = False
                ended = False
                try:
                    painted = self._paint_client(hdc)
                finally:
                    ended = bool(self._end_paint(hwnd, ct.byref(paint)))
                if not painted or not ended:
                    self._closed = True
                else:
                    self._initial_paint_complete = True
                return 0
            if message in (WM_PRINT, WM_PRINTCLIENT):
                if not self._paint_client(wparam):
                    self._closed = True
                return 0
            if message == WM_ERASEBKGND:
                return 1
            if message == WM_MOUSEACTIVATE:
                return MA_NOACTIVATE
            if message == WM_CLOSE:
                self._closed = True
                self._destroy_window(hwnd)
                return 0
            if message == WM_DESTROY:
                self._closed = True
                self._hwnd = None
                self._post_quit(0)
                return 0
        except Exception:
            self._closed = True
            return 0
        return self._def_window_proc(hwnd, message, wparam, lparam)

    def open(self, image: Image.Image) -> int:
        if self._hwnd is not None or self._closed:
            raise RuntimeError("practice window can only be opened once")
        self._frame_pixels = self._frame_buffer(image)

        # Per-monitor awareness keeps the native client area at exactly 480x300 pixels.
        if not self._set_dpi_context(ct.c_void_p(-4)):
            raise OSError("per-monitor DPI awareness could not be set")

        class Rect(ct.Structure):
            _fields_ = [
                ("left", ct.c_int32), ("top", ct.c_int32),
                ("right", ct.c_int32), ("bottom", ct.c_int32),
            ]

        class WindowClassEx(ct.Structure):
            _fields_ = [
                ("cbSize", ct.c_uint),
                ("style", ct.c_uint),
                ("lpfnWndProc", self._wndproc_type),
                ("cbClsExtra", ct.c_int),
                ("cbWndExtra", ct.c_int),
                ("hInstance", ct.c_void_p),
                ("hIcon", ct.c_void_p),
                ("hCursor", ct.c_void_p),
                ("hbrBackground", ct.c_void_p),
                ("lpszMenuName", ct.c_wchar_p),
                ("lpszClassName", ct.c_wchar_p),
                ("hIconSm", ct.c_void_p),
            ]

        self._wndproc = self._wndproc_type(self._window_proc)
        instance = self._get_module_handle(None)
        window_class = WindowClassEx()
        window_class.cbSize = ct.sizeof(WindowClassEx)
        window_class.style = 0x0002 | 0x0001  # CS_HREDRAW | CS_VREDRAW
        window_class.lpfnWndProc = self._wndproc
        window_class.hInstance = instance
        window_class.lpszClassName = WINDOW_CLASS_NAME
        if not self._register_class(ct.byref(window_class)):
            raise OSError("practice window class registration failed")

        style = 0x00C00000 | 0x00080000 | 0x00020000  # caption, system menu, minimize box
        extended_style = 0x08000000  # WS_EX_NOACTIVATE; deliberately not WS_EX_TOPMOST
        rect = Rect(0, 0, FRAME_WIDTH, FRAME_HEIGHT)
        dpi = self._get_dpi_for_system()
        if not dpi or not self._adjust_window_rect_for_dpi(
                ct.byref(rect), style, 0, extended_style, dpi):
            raise OSError("practice window geometry could not be calculated")
        width, height = rect.right - rect.left, rect.bottom - rect.top
        self._hwnd = self._create_window(
            extended_style, WINDOW_CLASS_NAME, WINDOW_TITLE, style,
            120, 120, width, height, None, None, instance, None,
        )
        if not self._hwnd:
            raise OSError("practice window creation failed")
        client = Rect()
        if not self._get_client_rect(self._hwnd, ct.byref(client)):
            self.close()
            raise OSError("practice window client geometry is unavailable")
        if (client.right - client.left, client.bottom - client.top) != (FRAME_WIDTH, FRAME_HEIGHT):
            self.close()
            raise OSError("practice window client geometry is not 480x300")
        self._show_window(self._hwnd, 4)  # SW_SHOWNOACTIVATE
        if not self._invalidate_rect(self._hwnd, None, 0):
            self.close()
            raise OSError("practice frame could not be invalidated")
        if not self._update_window(self._hwnd):
            self.close()
            raise OSError("practice frame could not be painted")
        if self._closed or not self._initial_paint_complete:
            self.close()
            raise OSError("practice frame could not be painted")
        return int(self._hwnd)

    def update(self, image: Image.Image) -> None:
        if self._hwnd is None or self._closed:
            raise RuntimeError("practice window is closed")
        self._frame_pixels = self._frame_buffer(image)
        if not self._invalidate_rect(self._hwnd, None, 0) or not self._update_window(self._hwnd):
            raise OSError("practice frame could not be refreshed")

    def pump_messages(self) -> bool:
        if self._closed:
            return False
        message = self._Message()
        while self._peek_message(ct.byref(message), None, 0, 0, 1):  # PM_REMOVE
            if message.message == 0x0012:  # WM_QUIT
                self._closed = True
                return False
            self._translate_message(ct.byref(message))
            self._dispatch_message(ct.byref(message))
        return not self._closed

    def read_available(self, stream, limit: int) -> bytes | None:
        """Read only bytes PeekNamedPipe proved available; never blocks on stdin."""
        try:
            import msvcrt

            handle = msvcrt.get_osfhandle(stream.fileno())
            available = ct.c_uint()
            if not self._peek_named_pipe(
                    ct.c_void_p(handle), None, 0, None, ct.byref(available), None):
                error = ct.get_last_error()
                if error in (6, 109, 232):  # invalid/closed pipe handles are EOF
                    return None
                raise OSError(error, "parent input pipe could not be inspected")
            if available.value == 0:
                return b""
            count = min(available.value, max(1, int(limit)))
            buffer = ct.create_string_buffer(count)
            read = ct.c_uint()
            if not self._read_file(
                    ct.c_void_p(handle), buffer, count, ct.byref(read), None):
                error = ct.get_last_error()
                if error in (6, 109, 232):
                    return None
                raise OSError(error, "parent input pipe read failed")
            return buffer.raw[:read.value]
        except Exception:
            raise

    def close(self) -> None:
        hwnd = self._hwnd
        if hwnd:
            try:
                self._destroy_window(hwnd)
            finally:
                self._hwnd = None
        self._closed = True
        self._frame_pixels = None


def _main(argv=None) -> int:
    arguments = sys.argv[1:] if argv is None else list(argv)
    if arguments != ["--practice-child"]:
        return 2
    if not hasattr(sys.stdin, "buffer") or not hasattr(sys.stdout, "buffer"):
        return 2
    if sys.platform == "linux" and Image is None:
        return LINUX_IMAGE_DEPENDENCY_EXIT_CODE
    return run_target_process(sys.stdin.buffer, sys.stdout.buffer)


if __name__ == "__main__":
    raise SystemExit(_main())


# OpenAI-Codex_beta_practice_target
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_LinuxPractice
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
