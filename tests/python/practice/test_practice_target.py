"""Offline tests for the isolated ShadowPlayer practice target.

Run with: python3.14 -B -I tests/python/practice/test_practice_target.py
Only synthetic Pillow frames and in-memory protocol pipes are used.
OpenAI-Codex_SourceCode03
"""

from __future__ import annotations

from collections import deque
import ctypes as ct
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE_ROOT = Path(__file__).resolve().parents[3] / "src" / "python"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from shadowplayer_worker.practice import practice_target as target


SESSION = "0123456789abcdef0123456789abcdef"


def line(message: dict) -> bytes:
    return (json.dumps(message, separators=(",", ":"), allow_nan=False) + "\n").encode("ascii")


def open_message(group="dry", index=0, session=SESSION):
    return {"v": 1, "session": session, "seq": 0, "op": "open", "group": group, "index": index}


def step_message(sequence, action=0, session=SESSION):
    return {
        "v": 1,
        "session": session,
        "seq": sequence,
        "op": "step",
        "frame": sequence - 1,
        "action": action,
    }


class MemoryPipe:
    """Non-blocking memory-only pipe. None models EOF; empty bytes mean no data yet."""

    def __init__(self, chunks=()):
        self.chunks = deque(chunks)
        self.eof = False
        self.read_count = 0

    def feed(self, chunk):
        self.chunks.append(chunk)

    def read_available(self, limit):
        self.read_count += 1
        if not self.chunks:
            return None if self.eof else b""
        chunk = self.chunks.popleft()
        if chunk is None:
            self.eof = True
            return None
        if len(chunk) > limit:
            self.chunks.appendleft(chunk[limit:])
            chunk = chunk[:limit]
        return chunk


class FakeWindowApi:
    def __init__(self, *, update_seconds=0.001, pump_schedule=(), terminal_jump=0.0):
        self.now = 0.0
        self.update_seconds = update_seconds
        self.pump_schedule = deque(pump_schedule)
        self.terminal_jump = terminal_jump
        self.terminal_jump_used = False
        self.frames = []
        self.open_calls = 0
        self.update_calls = 0
        self.close_calls = 0
        self.closed = False

    def monotonic(self):
        return self.now

    def pump_messages(self):
        if self.pump_schedule:
            self.now += self.pump_schedule.popleft()
        if self.terminal_jump and len(self.frames) >= 1 + target.MAX_STEPS and not self.terminal_jump_used:
            self.now += self.terminal_jump
            self.terminal_jump_used = True
        return not self.closed

    def open(self, image):
        self.open_calls += 1
        self.frames.append(image.copy())
        return 0x1234

    def update(self, image):
        self.update_calls += 1
        self.frames.append(image.copy())
        self.now += self.update_seconds

    def close(self):
        self.close_calls += 1
        self.closed = True

    def read_available(self, stream, limit):
        return stream.read_available(limit)


class ResponsePipe:
    """Feed each next request only after the preceding response was written."""

    def __init__(self, source, api, requests, delays=()):
        self.source = source
        self.api = api
        self.requests = deque(requests)
        self.delays = deque(delays)
        self.responses = []

    def write(self, payload):
        if isinstance(payload, str):
            payload = payload.encode("ascii")
        response = json.loads(payload.decode("ascii"))
        self.responses.append(response)
        if response.get("status") in ("idle", "running"):
            delay = self.delays.popleft() if self.delays else 0.250
            self.api.now += delay
            if self.requests:
                self.source.feed(line(self.requests.popleft()))
            else:
                self.source.feed(None)
        elif response.get("status") == "finished":
            self.source.feed(None)
        return len(payload)

    def flush(self):
        return None


def run_interactive(requests, *, delays=(), api=None):
    source = MemoryPipe([line(requests[0])])
    native = api or FakeWindowApi()
    output = ResponsePipe(source, native, requests[1:], delays)
    code = target.run_target_process(source, output, native)
    return code, output.responses, native, source


class PracticeFrameTests(unittest.TestCase):
    def _colored_positions(self, image, color):
        return {
            (x, y)
            for y in range(image.height)
            for x in range(image.width)
            if image.getpixel((x, y)) == color
        }

    def _ellipse_positions(self, box):
        mask = target.Image.new("1", (target.FRAME_WIDTH, target.FRAME_HEIGHT), 0)
        target.ImageDraw.Draw(mask).ellipse(box, fill=1)
        try:
            return {
                (x, y)
                for y in range(mask.height)
                for x in range(mask.width)
                if mask.getpixel((x, y))
            }
        finally:
            mask.close()

    def _rectangle_positions(self, box):
        mask = target.Image.new("1", (target.FRAME_WIDTH, target.FRAME_HEIGHT), 0)
        target.ImageDraw.Draw(mask).rectangle(box, fill=1)
        try:
            return {
                (x, y)
                for y in range(mask.height)
                for x in range(mask.width)
                if mask.getpixel((x, y))
            }
        finally:
            mask.close()

    def test_markers_match_exact_inclusive_geometry_and_color(self):
        state = target.PracticeFrameState(signal_x=48, frame_id=0, paddle_center_x=240)
        image = target.render_practice_frame(state)
        self.addCleanup(image.close)
        self.assertEqual(image.mode, "RGB")
        self.assertEqual(image.size, (480, 300))
        ball = self._colored_positions(image, target.BALL_COLOR)
        paddle = self._colored_positions(image, target.PADDLE_COLOR)
        self.assertEqual(ball, self._ellipse_positions((39, 9, 57, 27)))
        self.assertEqual(paddle, self._rectangle_positions((208, 268, 272, 279)))
        self.assertTrue(all(y <= 260 for _, y in ball))
        self.assertEqual(image.getpixel((48, 18)), target.BALL_COLOR)
        self.assertEqual(image.getpixel((240, 268)), target.PADDLE_COLOR)
        readout = image.crop((8, 283, 150, 299))
        self.addCleanup(readout.close)
        self.assertNotEqual(readout.getbbox(), None)

    def test_landing_review_uses_y_132_and_right_edge_crop(self):
        image = target.render_practice_frame(
            target.PracticeFrameState(signal_x=448, frame_id=18, paddle_center_x=448)
        )
        self.addCleanup(image.close)
        ball = self._colored_positions(image, target.BALL_COLOR)
        paddle = self._colored_positions(image, target.PADDLE_COLOR)
        self.assertEqual(ball, self._ellipse_positions((439, 123, 457, 141)))
        self.assertEqual(paddle, self._rectangle_positions((416, 268, 480, 279)))
        self.assertEqual(image.getpixel((448, 132)), target.BALL_COLOR)
        self.assertEqual(image.getpixel((479, 268)), target.PADDLE_COLOR)
        self.assertEqual(image.getpixel((313, 285)), target.PROGRESS_FILL_COLOR)

    def test_frame_validation_rejects_bool_and_out_of_bounds_state(self):
        bad_states = (
            target.PracticeFrameState(signal_x=True),
            target.PracticeFrameState(signal_x=480),
            target.PracticeFrameState(signal_x=48, frame_id=19),
            target.PracticeFrameState(signal_x=48, paddle_center_x=31),
        )
        for state in bad_states:
            with self.subTest(state=state), self.assertRaises((TypeError, ValueError)):
                target.render_practice_frame(state)

    def test_training_and_dry_data_counts_are_fixed(self):
        self.assertEqual(tuple(map(len, target.TRAINING_START_GROUPS)), (15, 15, 15))
        self.assertEqual(len(target.TRAINING_STARTS), 45)
        self.assertEqual(len(target.DRY_STARTS), 20)


class PracticeProtocolTests(unittest.TestCase):
    def test_full_round_requires_acknowledgement_and_returns_only_public_status(self):
        requests = [open_message("training", 0)]
        requests.extend(step_message(sequence, 1 if sequence % 2 else -1)
                        for sequence in range(1, 19))
        api = FakeWindowApi(update_seconds=0.010)
        code, responses, api, _source = run_interactive(requests, api=api)
        self.addCleanup(lambda: [image.close() for image in api.frames])
        self.assertEqual(code, 0)
        self.assertEqual([item["status"] for item in responses],
                         ["idle"] + ["running"] * 17 + ["finished"])
        self.assertEqual(set(responses[0]), {"v", "session", "seq", "status", "hwnd"})
        self.assertTrue(all(set(item) == {"v", "session", "seq", "status"}
                            for item in responses[1:]))
        self.assertEqual([item["seq"] for item in responses], list(range(19)))
        self.assertEqual(api.open_calls, 1)
        self.assertEqual(api.update_calls, 18)
        self.assertEqual(api.frames[-1].getpixel((48, 132)), target.BALL_COLOR)
        self.assertEqual(api.frames[-1].getpixel((240, 268)), target.PADDLE_COLOR)
        self.assertEqual(api.close_calls, 1)

    def test_step_action_clamps_paddle_to_fixed_bounds(self):
        requests = [open_message("dry", 0)] + [step_message(i, 1) for i in range(1, 19)]
        code, responses, api, _ = run_interactive(requests)
        self.addCleanup(lambda: [image.close() for image in api.frames])
        self.assertEqual(code, 0)
        self.assertEqual(responses[-1]["status"], "finished")
        self.assertEqual(api.frames[-1].getpixel((479, 268)), target.PADDLE_COLOR)
        self.assertEqual(api.frames[-1].getpixel((415, 268)), target.BACKGROUND_COLOR)

    def test_pipelined_request_is_rejected_before_open_ack(self):
        payload = line(open_message()) + line(step_message(1, 0))
        api = FakeWindowApi()
        output = io.BytesIO()
        code = target.run_target_process(io.BytesIO(payload), output, api)
        responses = [json.loads(row) for row in output.getvalue().splitlines()]
        self.assertEqual(code, 1)
        self.assertEqual([item["status"] for item in responses], ["stopped"])
        self.assertEqual(responses[0]["error"], "protocol_error")
        self.assertEqual(api.update_calls, 0)
        for image in api.frames:
            image.close()

    def test_step_sent_too_early_is_rejected(self):
        code, responses, api, _ = run_interactive(
            [open_message(), step_message(1, 0)], delays=(0.0,),
        )
        self.addCleanup(lambda: [image.close() for image in api.frames])
        self.assertEqual(code, 1)
        self.assertEqual([item["status"] for item in responses], ["idle", "stopped"])
        self.assertEqual(responses[-1]["error"], "protocol_error")
        self.assertEqual(api.update_calls, 0)

        code, responses, api, _ = run_interactive(
            [open_message(), step_message(1, 0), step_message(2, 0)],
            delays=(0.250, 0.0),
        )
        self.addCleanup(lambda: [image.close() for image in api.frames])
        self.assertEqual(code, 1)
        self.assertEqual([item["status"] for item in responses],
                         ["idle", "running", "stopped"])
        self.assertEqual(responses[-1]["error"], "protocol_error")
        self.assertEqual(api.update_calls, 1)

    def test_step_gap_at_500ms_is_rejected_even_when_sequence_is_correct(self):
        code, responses, api, _ = run_interactive(
            [open_message(), step_message(1, 0), step_message(2, 0)],
            delays=(0.250, 0.500),
        )
        self.assertEqual(code, 1)
        self.assertEqual([item["status"] for item in responses], ["idle", "running", "stopped"])
        self.assertEqual(responses[-1]["error"], "step_timeout")
        self.assertEqual(api.update_calls, 1)

    def test_step_update_over_450ms_stops_session(self):
        api = FakeWindowApi(update_seconds=0.451)
        code, responses, api, _ = run_interactive(
            [open_message(), step_message(1, 0)], api=api,
        )
        self.assertEqual(code, 1)
        self.assertEqual([item["status"] for item in responses], ["idle", "stopped"])
        self.assertEqual(responses[-1]["error"], "step_timeout")

    def test_short_stdout_write_is_rejected(self):
        class ShortWriter:
            def write(self, payload):
                return max(0, len(payload) - 1)

            def flush(self):
                return None

        api = FakeWindowApi()
        source = MemoryPipe([line(open_message()), None])
        self.assertEqual(target.run_target_process(source, ShortWriter(), api), 1)
        self.assertEqual(api.close_calls, 1)
        for image in api.frames:
            image.close()

    def test_evaluation_group_is_rejected_for_memory_fake_api(self):
        api = FakeWindowApi()
        output = io.BytesIO()
        code = target.run_target_process(io.BytesIO(line(open_message("evaluation", 0))), output, api)
        response = json.loads(output.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(response["error"], "protocol_error")
        self.assertEqual(api.open_calls, 0)

    def test_eof_ends_target_and_commands_after_eof_are_not_read(self):
        source = MemoryPipe([line(open_message()), None, line(step_message(1, 0))])
        api = FakeWindowApi()
        output = ResponsePipe(source, api, [])
        code = target.run_target_process(source, output, api)
        self.assertEqual(code, 0)
        self.assertEqual([item["status"] for item in output.responses], ["idle"])
        self.assertEqual(api.update_calls, 0)
        self.assertEqual(source.read_count, 2)

    def test_platform_neutral_window_api_keyword_preserves_legacy_injection(self):
        api = FakeWindowApi()
        output = io.BytesIO()
        self.assertEqual(
            target.run_target_process(
                io.BytesIO(line(open_message())), output, window_api=api,
            ),
            0,
        )
        response = json.loads(output.getvalue().decode("ascii"))
        self.assertEqual(response["status"], "idle")
        self.assertEqual(response["hwnd"], 0x1234)
        self.assertEqual(api.open_calls, 1)
        self.assertEqual(api.close_calls, 1)

    def test_conflicting_window_api_injections_fail_before_opening(self):
        api = FakeWindowApi()
        output = io.BytesIO()
        self.assertEqual(
            target.run_target_process(
                io.BytesIO(line(open_message())), output, api, window_api=api,
            ),
            2,
        )
        self.assertEqual(output.getvalue(), b"")
        self.assertEqual(api.open_calls, 0)

    def test_linux_backend_initialization_failure_has_a_fixed_exit_status(self):
        for platform, error, expected in (
            ("linux", OSError(), 20), ("linux", target._LinuxDependencyError(), 22),
            ("linux", target._LinuxDisplayError(), 23), ("win32", OSError(), 2),
        ):
            with self.subTest(platform=platform, expected=expected), \
                    patch.object(target.sys, "platform", platform), \
                    patch.object(target, "_default_window_api", side_effect=error):
                output = io.BytesIO()
                self.assertEqual(
                    target.run_target_process(io.BytesIO(line(open_message())), output), expected,
                )
                self.assertEqual(output.getvalue(), b"")

    def test_linux_native_backend_is_selected_lazily_without_changing_protocol(self):
        from shadowplayer_worker.practice import practice_target_linux

        expected = object()
        with patch.object(target.sys, "platform", "linux"), \
                patch.object(
                    practice_target_linux, "ShadowPlayerPracticeLinuxV1",
                    return_value=expected,
                ) as factory:
            self.assertIs(target._default_window_api(), expected)
        factory.assert_called_once_with(
            window_title=target.WINDOW_TITLE,
            window_class_name=target.WINDOW_CLASS_NAME,
        )

    def test_launch_and_idle_timeouts_use_injected_clock(self):
        launch_api = FakeWindowApi(pump_schedule=(5.1,))
        launch_input = MemoryPipe()
        launch_output = io.BytesIO()
        self.assertEqual(target.run_target_process(launch_input, launch_output, launch_api), 1)
        self.assertEqual(launch_output.getvalue(), b"")
        self.assertEqual(launch_api.close_calls, 1)

        idle_api = FakeWindowApi(pump_schedule=(0.0, 91.0))
        idle_input = MemoryPipe([line(open_message())])
        idle_output = io.BytesIO()
        code = target.run_target_process(idle_input, idle_output, idle_api)
        rows = [json.loads(row) for row in idle_output.getvalue().splitlines()]
        self.assertEqual(code, 1)
        self.assertEqual([row["status"] for row in rows], ["idle", "stopped"])
        self.assertEqual(rows[-1]["error"], "idle_timeout")

    def test_terminal_review_expires_after_90_seconds(self):
        requests = [open_message("dry", 1)] + [step_message(i, 0) for i in range(1, 19)]
        api = FakeWindowApi(update_seconds=0.001, terminal_jump=91.0)
        code, responses, _api, _source = run_interactive(requests, api=api)
        self.assertEqual(code, 1)
        self.assertEqual(responses[-2]["status"], "finished")
        self.assertEqual(responses[-1]["error"], "idle_timeout")

    def test_invalid_ascii_line_size_crlf_and_partial_line_fail_closed(self):
        bad_payloads = (
            b"\xff\n",
            line(open_message()).replace(b"\n", b"\r\n"),
            b"{" + b" " * 512 + b"}\n",
            b"{}",
        )
        for payload in bad_payloads:
            with self.subTest(payload=payload[:12]):
                api = FakeWindowApi()
                output = io.BytesIO()
                self.assertEqual(target.run_target_process(io.BytesIO(payload), output, api), 1)
                self.assertEqual(api.open_calls, 0)
                for image in api.frames:
                    image.close()

    def test_512_byte_line_is_accepted_and_513_byte_line_is_rejected(self):
        base = line(open_message())[:-1]
        accepted = base + b" " * (target.MAX_JSONL_BYTES - 1 - len(base)) + b"\n"
        self.assertEqual(len(accepted), target.MAX_JSONL_BYTES)
        api = FakeWindowApi()
        output = io.BytesIO()
        self.assertEqual(target.run_target_process(io.BytesIO(accepted), output, api), 0)
        self.assertEqual(json.loads(output.getvalue())["status"], "idle")
        for image in api.frames:
            image.close()

        rejected = accepted[:-1] + b" \n"
        self.assertEqual(len(rejected), target.MAX_JSONL_BYTES + 1)
        api = FakeWindowApi()
        output = io.BytesIO()
        self.assertEqual(target.run_target_process(io.BytesIO(rejected), output, api), 1)
        self.assertEqual(api.open_calls, 0)

    def test_duplicate_keys_extra_fields_bool_and_nonfinite_values_fail_closed(self):
        invalid_open = (
            b'{"v":1,"v":1,"session":"' + SESSION.encode() +
            b'","seq":0,"op":"open","group":"dry","index":0}\n'
        )
        valid = open_message()
        valid["extra"] = 1
        self.assertEqual(self._run_bad_open(invalid_open), 1)
        self.assertEqual(self._run_bad_open(line(valid)), 1)

        for action in (True, "0", None, -2, 2, float("inf")):
            with self.subTest(action=action):
                raw = json.dumps(step_message(1, action), separators=(",", ":"), allow_nan=True).encode() + b"\n"
                source = MemoryPipe([line(open_message())])
                api = FakeWindowApi()
                output = ResponsePipe(source, api, [])
                output.requests.append(step_message(1, 0))
                # Replace the correctly paced request with the invalid raw row.
                class InvalidAfterAck(ResponsePipe):
                    def write(inner_self, payload):
                        if isinstance(payload, str):
                            payload = payload.encode("ascii")
                        response = json.loads(payload.decode("ascii"))
                        inner_self.responses.append(response)
                        if response.get("status") == "idle":
                            api.now += 0.250
                            source.feed(raw)
                        return len(payload)

                sink = InvalidAfterAck(source, api, [])
                code = target.run_target_process(source, sink, api)
                self.assertEqual(code, 1)
                self.assertEqual(sink.responses[-1]["error"], "protocol_error")
                self.assertEqual(api.update_calls, 0)
                for image in api.frames:
                    image.close()

    def _run_bad_open(self, payload):
        api = FakeWindowApi()
        output = io.BytesIO()
        code = target.run_target_process(io.BytesIO(payload), output, api)
        for image in api.frames:
            image.close()
        return code

    def test_fixed_child_command_is_absolute_isolated_and_does_not_launch(self):
        command = target.practice_child_command()
        self.assertEqual(command[0], sys.executable)
        self.assertEqual(command[1:3], ("-B", "-I"))
        self.assertTrue(Path(command[3]).is_absolute())
        self.assertEqual(Path(command[3]).name, "practice_target.py")
        self.assertEqual(command[4], "--practice-child")

    def test_frozen_child_command_is_its_own_fixed_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            executable = Path(temporary) / "ShadowPlayerPractice.exe"
            executable.write_bytes(b"fake child")
            with patch.object(target.sys, "platform", "win32"), \
                    patch.object(target.sys, "frozen", True, create=True), \
                    patch.object(target.sys, "executable", str(executable)):
                command = target.practice_child_command()
            self.assertEqual(command, (str(executable.resolve()), "--practice-child"))

    def test_frozen_child_command_rejects_unexpected_executable_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            executable = Path(temporary) / "ShadowPlayer.exe"
            executable.write_bytes(b"fake host")
            with patch.object(target.sys, "platform", "win32"), \
                    patch.object(target.sys, "frozen", True, create=True), \
                    patch.object(target.sys, "executable", str(executable)):
                with self.assertRaises(RuntimeError):
                    target.practice_child_command()

    def test_frozen_linux_child_command_uses_parallel_executable(self):
        with tempfile.TemporaryDirectory() as temporary:
            executable = Path(temporary) / "ShadowPlayerPractice"
            executable.write_bytes(b"fake child")
            executable.chmod(0o755)
            with patch.object(target.sys, "platform", "linux"), \
                    patch.object(target.sys, "frozen", True, create=True), \
                    patch.object(target.sys, "executable", str(executable)), \
                    patch.object(target.os, "access", return_value=True):
                self.assertEqual(
                    target.practice_child_command(),
                    (str(executable.parent.resolve(strict=True) / executable.name), "--practice-child"),
                )


class FakeCtypesFunction:
    def __init__(self, callback):
        self.callback = callback
        self.restype = None
        self.argtypes = None

    def __call__(self, *args):
        return self.callback(*args)


class FakeCtypesLibrary:
    def __init__(self, functions):
        self._functions = {name: FakeCtypesFunction(callback)
                           for name, callback in functions.items()}

    def __getattr__(self, name):
        try:
            return self._functions[name]
        except KeyError as error:
            raise AttributeError(name) from error


class FakeNativeBindings:
    """Memory-only Win32 binding used to exercise the actual native window class."""

    def __init__(self):
        self.window_proc = None
        self.create_args = None
        self.dpi_used = None
        self.pixel_buffers = []
        self.destroyed = False
        self.pipe_payload = bytearray()
        self.show_args = None
        self.invalidate_result = 1
        self.update_result = 1
        self.paint_on_update = True
        self.begin_paint_result = 55
        self.end_paint_result = 1
        self.dibits_result = None
        self.gdi_flush_result = 1
        self.gdi_flush_calls = 0
        self.user32 = FakeCtypesLibrary({
            "DefWindowProcW": lambda *args: 0,
            "RegisterClassExW": self.register_class,
            "AdjustWindowRectExForDpi": self.adjust_rect,
            "GetDpiForSystem": lambda: 144,
            "CreateWindowExW": self.create_window,
            "ShowWindow": self.show_window,
            "GetClientRect": self.get_client_rect,
            "InvalidateRect": self.invalidate_rect,
            "UpdateWindow": self.update_window,
            "DestroyWindow": self.destroy_window,
            "BeginPaint": self.begin_paint,
            "EndPaint": self.end_paint,
            "PeekMessageW": lambda *args: 0,
            "TranslateMessage": lambda *args: 1,
            "DispatchMessageW": lambda *args: 0,
            "PostQuitMessage": lambda *args: None,
            "SetThreadDpiAwarenessContext": lambda context: 1,
        })
        self.gdi32 = FakeCtypesLibrary({
            "SetDIBitsToDevice": self.paint,
            "GdiFlush": self.flush_gdi,
        })
        self.kernel32 = FakeCtypesLibrary({
            "GetModuleHandleW": lambda unused: 1,
            "PeekNamedPipe": self.peek_pipe,
            "ReadFile": self.read_pipe,
        })

    def load_library(self, name, use_last_error=True):
        return {"user32": self.user32, "gdi32": self.gdi32,
                "kernel32": self.kernel32}[name]

    def register_class(self, pointer):
        self.window_proc = pointer._obj.lpfnWndProc
        return 1

    def adjust_rect(self, pointer, style, menu, ex_style, dpi):
        rect = pointer._obj
        self.dpi_used = dpi
        rect.left, rect.top, rect.right, rect.bottom = -12, -45, 492, 312
        return 1

    def create_window(self, *args):
        self.create_args = args
        return 0x1234

    def show_window(self, *args):
        self.show_args = args
        return 0

    def get_client_rect(self, hwnd, pointer):
        rect = pointer._obj
        rect.left, rect.top, rect.right, rect.bottom = 0, 0, 480, 300
        return 1

    def invalidate_rect(self, *args):
        return self.invalidate_result

    def begin_paint(self, *args):
        return self.begin_paint_result

    def end_paint(self, *args):
        return self.end_paint_result

    def update_window(self, hwnd):
        if self.paint_on_update:
            self.window_proc(hwnd, 0x000F, 0, 0)
        return self.update_result

    def paint(self, hdc, x, y, width, height, src_x, src_y,
              start_scan, scan_lines, pixels, info, color_use):
        self.pixel_buffers.append(ct.string_at(pixels, width * height * 4))
        return scan_lines if self.dibits_result is None else self.dibits_result

    def flush_gdi(self):
        self.gdi_flush_calls += 1
        return self.gdi_flush_result

    def destroy_window(self, hwnd):
        self.destroyed = True
        self.window_proc(hwnd, 0x0002, 0, 0)
        return 1

    def peek_pipe(self, handle, buffer, size, read_pointer, available_pointer, left_pointer):
        available_pointer._obj.value = len(self.pipe_payload)
        return 1

    def read_pipe(self, handle, buffer, count, read_pointer, overlapped):
        data = bytes(self.pipe_payload[:count])
        del self.pipe_payload[:len(data)]
        if data:
            ct.memmove(buffer, data, len(data))
        read_pointer._obj.value = len(data)
        return 1


class NativeWindowLifecycleTests(unittest.TestCase):
    def test_real_window_class_lifecycle_uses_fake_win32_and_paints_all_capture_messages(self):
        fake = FakeNativeBindings()
        with patch.object(target.ct, "WinDLL", side_effect=fake.load_library, create=True), \
                patch.object(target.ct, "WINFUNCTYPE", getattr(
                    target.ct, "WINFUNCTYPE", target.ct.CFUNCTYPE), create=True), \
                patch.object(target.sys, "platform", "win32"):
            window = target.ShadowPlayerPracticeV1()
            # Pumping before open must be safe; MSG is initialized in __init__.
            self.assertTrue(window.pump_messages())
            self.assertEqual(ct.sizeof(window._Message), 48 if ct.sizeof(ct.c_void_p) == 8 else 32)
            initial = target.render_practice_frame(target.PracticeFrameState(signal_x=40))
            try:
                hwnd = window.open(initial)
            finally:
                initial.close()
            self.assertEqual(hwnd, 0x1234)
            self.assertTrue(window._initial_paint_complete)
            self.assertEqual(fake.gdi_flush_calls, 1)
            self.assertEqual(fake.dpi_used, 144)
            self.assertEqual(fake.create_args[1:3],
                             (target.WINDOW_CLASS_NAME, target.WINDOW_TITLE))
            self.assertEqual(fake.create_args[0] & 0x08000000, 0x08000000)  # WS_EX_NOACTIVATE
            self.assertEqual(fake.create_args[0] & 0x00000008, 0)  # not WS_EX_TOPMOST
            self.assertEqual((fake.create_args[6], fake.create_args[7]), (504, 357))
            self.assertEqual(fake.show_args[-1], 4)  # SW_SHOWNOACTIVATE
            self.assertFalse(window._real_native_backend)
            self.assertEqual(len(fake.pixel_buffers), 1)  # initial WM_PAINT
            marker_offset = (18 * target.FRAME_WIDTH + 40) * 4
            self.assertEqual(fake.pixel_buffers[0][marker_offset:marker_offset + 3],
                             bytes((0x56, 0xB7, 0xFF)))

            next_frame = target.render_practice_frame(
                target.PracticeFrameState(signal_x=44, frame_id=1, paddle_center_x=256)
            )
            try:
                window.update(next_frame)
            finally:
                next_frame.close()
            hwnd_value = hwnd
            self.assertEqual(window._window_proc(hwnd_value, 0x0317, 91, 0), 0)
            self.assertEqual(window._window_proc(hwnd_value, 0x0318, 91, 0), 0)
            self.assertFalse(window._closed)
            self.assertEqual(len(fake.pixel_buffers), 4)
            self.assertEqual(fake.pixel_buffers[1], fake.pixel_buffers[2])
            self.assertEqual(fake.pixel_buffers[2], fake.pixel_buffers[3])
            self.assertEqual(fake.gdi_flush_calls, 4)

            window.close()
            self.assertTrue(fake.destroyed)
            self.assertFalse(window.pump_messages())

    def test_initial_frame_ready_requires_successful_invalidation_and_paint(self):
        for failure in ("invalidate", "update", "no_wm_paint", "begin_paint", "dibits", "flush", "end_paint"):
            with self.subTest(failure=failure):
                fake = FakeNativeBindings()
                if failure == "invalidate":
                    fake.invalidate_result = 0
                elif failure == "update":
                    fake.update_result = 0
                    fake.paint_on_update = False
                elif failure == "no_wm_paint":
                    fake.paint_on_update = False
                elif failure == "begin_paint":
                    fake.begin_paint_result = 0
                elif failure == "dibits":
                    fake.dibits_result = 0
                elif failure == "flush":
                    fake.gdi_flush_result = 0
                else:
                    fake.end_paint_result = 0
                with patch.object(target.ct, "WinDLL", side_effect=fake.load_library, create=True), \
                        patch.object(target.ct, "WINFUNCTYPE", getattr(
                            target.ct, "WINFUNCTYPE", target.ct.CFUNCTYPE), create=True), \
                        patch.object(target.sys, "platform", "win32"):
                    window = target.ShadowPlayerPracticeV1()
                    initial = target.render_practice_frame(target.PracticeFrameState(signal_x=40))
                    try:
                        with self.assertRaises(OSError):
                            window.open(initial)
                    finally:
                        initial.close()
                    self.assertTrue(window._closed)
                    self.assertFalse(window._initial_paint_complete)
                    self.assertIsNone(window._frame_pixels)
                    self.assertTrue(fake.destroyed)

    def test_print_messages_fail_closed_when_drawing_or_flush_fails(self):
        for message in (0x0317, 0x0318):
            for failure in ("dibits", "flush"):
                with self.subTest(message=message, failure=failure):
                    fake = FakeNativeBindings()
                    with patch.object(target.ct, "WinDLL", side_effect=fake.load_library, create=True), \
                            patch.object(target.ct, "WINFUNCTYPE", getattr(
                                target.ct, "WINFUNCTYPE", target.ct.CFUNCTYPE), create=True), \
                            patch.object(target.sys, "platform", "win32"):
                        window = target.ShadowPlayerPracticeV1()
                        initial = target.render_practice_frame(target.PracticeFrameState(signal_x=40))
                        try:
                            hwnd = window.open(initial)
                        finally:
                            initial.close()
                        if failure == "dibits":
                            fake.dibits_result = 0
                        else:
                            fake.gdi_flush_result = 0
                        self.assertEqual(window._window_proc(hwnd, message, 91, 0), 0)
                        self.assertTrue(window._closed)
                        window.close()

    def test_actual_class_reads_only_peeked_bounded_pipe_bytes_with_fake_bindings(self):
        fake = FakeNativeBindings()
        with patch.object(target.ct, "WinDLL", side_effect=fake.load_library, create=True), \
                patch.object(target.ct, "WINFUNCTYPE", getattr(
                    target.ct, "WINFUNCTYPE", target.ct.CFUNCTYPE), create=True), \
                patch.object(target.sys, "platform", "win32"), \
                patch.dict(sys.modules, {"msvcrt": type(
                    "FakeMsvcrt", (), {"get_osfhandle": staticmethod(lambda fd: 42)}
                )()}):
            window = target.ShadowPlayerPracticeV1()
            fake.pipe_payload.extend(line(open_message()))

            class FakeStream:
                def fileno(self):
                    return 7

            payload = window.read_available(FakeStream(), 512)
            self.assertEqual(payload, line(open_message()))
            self.assertEqual(window.read_available(FakeStream(), 512), b"")
            fake.pipe_payload.extend(b"x" * 100)
            self.assertEqual(len(window.read_available(FakeStream(), 32)), 32)
            self.assertEqual(len(fake.pipe_payload), 68)


if __name__ == "__main__":
    unittest.main()


# OpenAI-Codex_beta_practice_target
# Bundle entry integration by OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
# OpenAI-Codex_SourceCode02
# OpenAI-Codex_LinuxPractice
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
