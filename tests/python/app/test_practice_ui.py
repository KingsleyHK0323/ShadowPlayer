"""First-party practice UI lifecycle regressions. OpenAI-Codex."""

from pathlib import Path
from types import SimpleNamespace
import sys
import threading
import time
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from PIL import Image, ImageDraw
from shadowplayer_worker.practice import practice_session
from shadowplayer_worker.app.practice_ui import (
    PracticeRun, PracticeWindow, format_practice_result,
    validate_keyboard_practice_data,
)


class _Variable:
    def __init__(self):
        self.value = None

    def set(self, value):
        self.value = value

    def get(self):
        return self.value


class _Canvas:
    def __init__(self):
        self.deleted = []

    def delete(self, tag):
        self.deleted.append(tag)


class _Button:
    def __init__(self):
        self.states = []

    def configure(self, **kwargs):
        self.states.append(kwargs)


class _Host:
    def __init__(self):
        self.stopped = False

    def is_alive(self):
        return not self.stopped

    def stop(self):
        self.stopped = True


class _DispatchHost(_Host):
    def __init__(self, *, pause_before_admission=False,
                 pause_after_admission=False, late_reply_after_stop=False):
        super().__init__()
        self.pause_before_admission = pause_before_admission
        self.pause_after_admission = pause_after_admission
        self.late_reply_after_stop = late_reply_after_stop
        self.before_admission = threading.Event()
        self.release_before_admission = threading.Event()
        self.release_before_admission.set()
        self.admitted = threading.Event()
        self.release_after_admission = threading.Event()
        self.release_after_admission.set()
        self.sent = []
        self.clock = time.monotonic

    def send_step(self, frame_id, sequence, action, *, authorize):
        if authorize() is not True:
            raise RuntimeError("authorization rejected")
        permit = getattr(authorize, "_practice_dispatch_permit")
        if self.pause_before_admission:
            self.before_admission.set()
            self.release_before_admission.wait()
        if not permit.admit(time.monotonic() + 1.0):
            raise RuntimeError("dispatch admission revoked")
        self.sent.append((frame_id, sequence, action))
        self.admitted.set()
        if self.pause_after_admission:
            self.release_after_admission.wait()
            if self.stopped:
                if self.late_reply_after_stop:
                    permit.note_reply_received()
                raise RuntimeError("stopped during dispatch")
        if not permit.note_reply_received() or not permit.acknowledge():
            raise RuntimeError("reply was stale")
        return "finished" if sequence == 18 else "running"


def _practice_frame():
    image = Image.new("RGB", (480, 300), "black")
    draw = ImageDraw.Draw(image)
    draw.ellipse((31, 9, 49, 27), fill="#ffb756")
    draw.rectangle((208, 268, 272, 279), fill="#87f4ef")
    return image


class PracticeWindowResultTests(unittest.TestCase):
    def make_window(self):
        window = PracticeWindow.__new__(PracticeWindow)
        window._photo = object()
        window._phase = "authorized"
        window._mode = "teach"
        window._group = "training"
        window._index = 0
        window._model_digest = "synthetic-digest"
        window._active_policy_name = "PlayStyle"
        window._active_policy_digest = "b" * 64
        window._active_policy_samples = 12
        window._frame_ready = True
        window._canvas_focused = True
        window._controller_after = None
        window._controller_session = None
        window._controller_value = 0.25
        window._controller_value_at = 100
        window.canvas = _Canvas()
        window.controller_button = _Button()
        window.stop_button = _Button()
        window.result_var = _Variable()
        window.status_var = _Variable()
        window._on_focus_changed = Mock()
        return window

    def test_show_result_releases_frame_and_focus_but_keeps_numeric_result(self):
        window = self.make_window()
        result = SimpleNamespace(
            success=True,
            reason="complete",
            steps=18,
            elapsed_ms=4375,
            distance=4,
        )

        self.assertTrue(window.show_result(SimpleNamespace(result=result)))

        self.assertIsNone(window._photo)
        self.assertFalse(window._frame_ready)
        self.assertEqual(window.canvas.deleted, ["all"])
        self.assertFalse(window._canvas_focused)
        window._on_focus_changed.assert_called_once_with(False)
        self.assertEqual(window._phase, "complete")
        self.assertIn("Teach round complete", window.result_var.value)
        self.assertIn("pending explicit review", window.result_var.value)
        self.assertIn("18 manual action(s)", window.result_var.value)
        self.assertIn("4375 ms", window.result_var.value)
        self.assertIn("PlayStyle", window.result_var.value)
        self.assertNotIn("None", window.result_var.value)
        self.assertNotIn("object at", window.result_var.value)
        self.assertIn("permission is revoked", window.status_var.value)
        self.assertEqual(window.stop_button.states, [{"state": "disabled"}])

    def test_close_is_idempotent_even_when_close_callback_reenters(self):
        window = PracticeWindow.__new__(PracticeWindow)
        window._phase = "complete"
        window._close_started = False
        window._controller_after = None
        window._controller_session = None
        window._controller_value = None
        window._controller_value_at = None
        window._canvas_focused = True
        window._on_focus_changed = Mock()
        window._stop_controller_session = PracticeWindow._stop_controller_session.__get__(
            window, PracticeWindow,
        )
        window.controller_button = _Button()
        window.canvas = _Canvas()
        window.window = SimpleNamespace(
            winfo_exists=Mock(return_value=True), destroy=Mock(),
        )
        window._on_stop = Mock()
        window._on_close = Mock(side_effect=lambda _closed: window.close())

        self.assertTrue(window.close())
        self.assertFalse(window.close())

        window._on_stop.assert_not_called()
        window._on_close.assert_called_once_with(window)
        window._on_focus_changed.assert_called_once_with(False)
        window.window.destroy.assert_called_once_with()
        self.assertEqual(window.canvas.deleted, ["all"])
        self.assertEqual(window._phase, "closed")

    def test_show_result_without_terminal_result_does_not_mutate_view(self):
        window = self.make_window()

        self.assertFalse(window.show_result(SimpleNamespace(result=None)))

        self.assertIsNotNone(window._photo)
        self.assertTrue(window._frame_ready)
        self.assertTrue(window._canvas_focused)
        self.assertEqual(window.canvas.deleted, [])
        window._on_focus_changed.assert_not_called()
        self.assertIsNone(window.result_var.value)


class PracticeResultFormattingTests(unittest.TestCase):
    def test_preview_reports_a_completed_read_only_frame_and_neutral_zero(self):
        result = SimpleNamespace(
            success=False, reason="preview", steps=0, elapsed_ms=250,
            distance=None, suggestion=0, suggestion_reason="supported",
        )

        text = format_practice_result(
            "preview", result, group="dry", index=0,
            policy_name="No prepared strategy", policy_digest=None,
            policy_samples=0,
        )

        self.assertIn("Dry start 1", text)
        self.assertIn("Preview only · No action was sent", text)
        self.assertIn("Suggested manual action: neutral (0)", text)
        self.assertIn("One authorized frame was read", text)
        self.assertIn("Policy fingerprint: not applicable", text)
        self.assertNotIn("None", text)

    def test_interrupted_preview_does_not_claim_a_successful_read(self):
        result = SimpleNamespace(
            success=False, reason="timeout", steps=0, elapsed_ms=30_001,
            distance=None, suggestion=None, suggestion_reason="untrained",
        )

        text = format_practice_result(
            "preview", result, group="dry", index=2,
            policy_name="PlayStyle not trained", policy_digest=None,
            policy_samples=0,
        )

        self.assertIn("Preview did not complete", text)
        self.assertIn("No completed frame read is being reported", text)
        self.assertNotIn("frame was read once", text.lower())
        self.assertIn("not trained", text)
        self.assertNotIn("None", text)

    def test_imitation_result_contains_the_start_line_once(self):
        result = SimpleNamespace(
            success=True, reason="complete", steps=18,
            elapsed_ms=4_500, distance=0,
        )

        text = format_practice_result(
            "imitate", result, group="dry", index=4,
            policy_name="PlayStyle", policy_digest="a" * 64,
            policy_samples=12,
        )

        self.assertEqual(text.count("Dry start 5"), 1)
        self.assertIn("Imitation result: caught", text)
        self.assertIn("landing distance 0 px", text)

    def test_authorization_uses_readable_source_and_marks_manual_policy_inapplicable(self):
        details_holder = {}
        window = PracticeWindow.__new__(PracticeWindow)
        window._phase = "ready"
        window._mode = "teach"
        window._group = "training"
        window._index = 0
        window._source = "manual_keyboard"
        window._active_policy_name = "Manual Teach"
        window._active_policy_digest = None
        window._active_policy_samples = 0
        window._target = SimpleNamespace(pid=42, size=(480, 300))
        window.target_confirmed = _Variable()
        window.target_confirmed.set(True)
        window.window = object()
        window._messagebox = SimpleNamespace(
            askyesno=lambda _title, details, **_kwargs: (
                details_holder.setdefault("text", details) and False
            ),
        )

        self.assertFalse(window.authorize())

        details = details_holder["text"]
        self.assertIn("Input source: Keyboard", details)
        self.assertNotIn("manual_keyboard", details)
        self.assertIn("Selected strategy: Manual Teach", details)
        self.assertIn("Policy fingerprint: not applicable", details)
        self.assertNotIn("Policy SHA-256: None", details)


class PracticeRunCompletionTests(unittest.TestCase):
    def test_terminal_state_is_published_before_child_shutdown(self):
        host = _Host()
        target = object()
        previous = SimpleNamespace(started_at_ms=0, result=None)
        terminal = SimpleNamespace(
            started_at_ms=0,
            result=SimpleNamespace(success=True),
            steps=18,
            outcome=object(),
        )
        observed = []
        run = PracticeRun(
            SimpleNamespace(),
            host_launcher=lambda *_args: host,
            identify_target=lambda _host: target,
            validate_target=lambda _host, candidate: candidate is target,
            capture_frame=lambda _target: None,
            scope_is_current=lambda *_args: True,
            on_ready=lambda _target: True,
            on_frame=lambda *_args: True,
            on_status=lambda _text: None,
            on_complete=lambda state: observed.append((state, host.stopped)),
            clock=lambda: 1.0,
        )
        run._phase = "authorized"
        run._authorized.set()
        run._state = previous
        run._mode = "teach"
        run._host = host
        run._target = target

        self.assertTrue(run._complete(terminal, previous=previous))
        self.assertFalse(run._complete(terminal, previous=previous))

        self.assertEqual(observed, [(terminal, False)])
        self.assertTrue(host.stopped)
        self.assertIs(run.state, terminal)

    def test_run_launches_and_delivers_its_first_authorized_image_in_memory(self):
        clock_value = [100.0]
        host = _Host()
        target = object()
        frames = []
        shown = []
        completed = []
        run = PracticeRun(
            practice_session,
            host_launcher=lambda *_args: host,
            identify_target=lambda _host: target,
            validate_target=lambda _host, candidate: candidate is target,
            capture_frame=lambda _target: frames.append(_practice_frame()) or frames[-1],
            scope_is_current=lambda *_args: True,
            on_ready=lambda _target: True,
            on_frame=lambda image, observation, state: (
                shown.append((image, observation, state)) or True
            ),
            on_status=lambda _text: None,
            on_complete=completed.append,
            clock=lambda: clock_value[0],
            token_factory=lambda _size: "a" * 32,
        )

        self.assertTrue(run.launch(
            mode="teach", group="training", index=0,
            source="manual_keyboard", generation=17,
            round_id=4, base_revision=0,
        ))
        for _ in range(500):
            run.poll()
            if run.phase == "ready":
                break
            time.sleep(0.001)
        self.assertEqual(run.phase, "ready")
        self.assertTrue(run.authorize_first_frame())
        clock_value[0] = 100.249
        self.assertFalse(run.request_frame())
        self.assertEqual(frames, [])
        clock_value[0] = 100.250
        self.assertTrue(run.request_frame())
        for _ in range(500):
            run.poll()
            if shown:
                break
            time.sleep(0.001)

        self.assertEqual(len(shown), 1)
        image, observation, state = shown[0]
        self.assertEqual(observation.generation, 17)
        self.assertEqual(observation.frame_id, 0)
        self.assertEqual((observation.dx, observation.dy), (-200, 255.5))
        self.assertEqual(state.next_frame_id, 0)
        self.assertEqual(state.last_observation.frame_id, 0)
        self.assertFalse(run.needs_frame)
        with self.assertRaises(ValueError):
            image.getpixel((0, 0))

        self.assertTrue(run.stop("stop"))
        self.assertEqual(len(completed), 1)
        self.assertFalse(completed[0].outcome.completed)
        self.assertEqual(completed[0].outcome.reason, "stop")
        self.assertTrue(host.stopped)


class KeyboardPolicyEligibilityTests(unittest.TestCase):
    @staticmethod
    def make_rows():
        return tuple(
            (index * 0.05, float(index - 6), 100.0 + index, -1 if index < 6 else 1)
            for index in range(12)
        )

    @classmethod
    def make_inputs(cls, *, recorded=None, trained=None, example_rows=None,
                    identifiers=None, ledger=None):
        trained = cls.make_rows() if trained is None else tuple(trained)
        recorded = trained if recorded is None else tuple(recorded)
        example_rows = trained if example_rows is None else tuple(example_rows)
        identifiers = (
            tuple(f"sample-{index + 1:04d}" for index in range(len(trained)))
            if identifiers is None else tuple(identifiers)
        )
        model = SimpleNamespace(
            ready=True,
            recorded_samples=lambda: recorded,
            trained_samples=lambda: trained,
        )
        examples = tuple(
            SimpleNamespace(
                example_id=identifiers[index], row=example_rows[index],
                source_category="manual_keyboard",
            )
            for index in range(len(trained))
        )
        if ledger is None:
            ledger = ()
        return model, examples, tuple(ledger)

    @staticmethod
    def valid_historical_review():
        return SimpleNamespace(
            action="left", accepted=True, reason="Reviewed then retracted",
            confidence=0.9, suggestion_reason="supported", provider_mode="local",
            provider="custom", model="synthetic-model", training_label_added=True,
        )

    def assert_ineligible(self, **overrides):
        values = self.make_inputs(**overrides)
        result = validate_keyboard_practice_data(*values)
        self.assertIs(result[0], False)
        self.assertIsNone(result[4])

    def test_removed_ai_labels_in_historical_ledger_do_not_ban_current_keyboard_rows(self):
        model, examples, ledger = self.make_inputs(ledger=(self.valid_historical_review(),))

        eligible, reason, rows, sources, binding = validate_keyboard_practice_data(
            model, examples, ledger,
        )

        self.assertTrue(eligible, reason)
        self.assertEqual(rows, model.trained_samples())
        self.assertEqual(sources, ("manual_keyboard",) * 12)
        self.assertRegex(binding, r"^[0-9a-f]{64}$")

    def test_recorded_trained_and_reviewed_rows_are_all_validated_and_aligned(self):
        baseline = list(self.make_rows())
        changed_float = list(baseline)
        changed_float[4] = (changed_float[4][0], changed_float[4][1] + 0.125,
                            changed_float[4][2], changed_float[4][3])
        self.assert_ineligible(recorded=changed_float)

        bool_coordinate = list(baseline)
        bool_coordinate[3] = (bool_coordinate[3][0], True,
                              bool_coordinate[3][2], bool_coordinate[3][3])
        self.assert_ineligible(recorded=bool_coordinate)

        bool_action = list(baseline)
        bool_action[3] = (bool_action[3][0], bool_action[3][1],
                          bool_action[3][2], True)
        self.assert_ineligible(trained=bool_action)

        float_action = list(baseline)
        float_action[3] = (*float_action[3][:3], float(float_action[3][3]))
        self.assert_ineligible(example_rows=float_action)

        bool_review_coordinate = list(baseline)
        bool_review_coordinate[5] = (
            bool_review_coordinate[5][0], True,
            bool_review_coordinate[5][2], bool_review_coordinate[5][3],
        )
        self.assert_ineligible(example_rows=bool_review_coordinate)

    def test_large_integer_time_order_and_bounds_fail_closed_without_overflow(self):
        huge = 1 << 4096
        rows = list(self.make_rows())
        rows[2] = (huge, *rows[2][1:])
        self.assert_ineligible(recorded=rows)

        rows = list(self.make_rows())
        rows[2] = (0.0, *rows[2][1:])
        self.assert_ineligible(trained=rows)

        rows = list(self.make_rows())
        rows[4] = (3600.01, *rows[4][1:])
        self.assert_ineligible(example_rows=rows)

        rows = list(self.make_rows())
        rows[1] = (rows[1][0], 480.01, rows[1][2], rows[1][3])
        self.assert_ineligible(recorded=rows)

    def test_review_identifiers_and_ledger_shape_are_checked_but_history_is_bounded(self):
        rows = self.make_rows()
        identifiers = [f"sample-{index + 1:04d}" for index in range(12)]
        identifiers[1] = identifiers[0]
        self.assert_ineligible(identifiers=identifiers)

        identifiers[1] = "bad\nidentifier"
        self.assert_ineligible(identifiers=identifiers)

        invalid_ledger = SimpleNamespace(
            action="left", accepted=1, reason="old", confidence=0.9,
            suggestion_reason="supported", provider_mode="local", provider="custom",
            model="synthetic-model", training_label_added=True,
        )
        self.assert_ineligible(ledger=(invalid_ledger,))
        self.assert_ineligible(ledger=(self.valid_historical_review(),) * 65)

        model, examples, ledger = self.make_inputs()
        eligible, *_ = validate_keyboard_practice_data(
            model, examples, ledger, ai_pending=True,
        )
        self.assertFalse(eligible)


class PracticeRunClockMonotonicityTests(unittest.TestCase):
    def test_idle_poll_clock_reversal_revokes_authorization_with_invalid_reason(self):
        clock_value = [0.25]
        host = _Host()
        target = object()
        delivered = []
        statuses = []
        run = PracticeRun(
            practice_session,
            host_launcher=lambda *_args: host,
            identify_target=lambda _host: target,
            validate_target=lambda _host, candidate: candidate is target,
            capture_frame=lambda _target: None,
            scope_is_current=lambda *_args: True,
            on_ready=lambda _target: True,
            on_frame=lambda *_args: True,
            on_status=statuses.append,
            on_complete=delivered.append,
            clock=lambda: clock_value[0],
        )
        state = practice_session.begin_session(
            generation=1, mode="preview", started_at_ms=0,
            round_id=1, base_revision=0, source="manual_keyboard",
        )
        run._phase = "authorized"
        run._authorized.set()
        run._host = host
        run._target = target
        run._state = state

        self.assertFalse(run.poll())
        self.assertEqual(run.state.last_now_ms, 0)
        clock_value[0] = 0.15

        self.assertTrue(run.poll())

        self.assertEqual(run.phase, "stopped")
        self.assertEqual(run._stop_reason, "invalid")
        self.assertFalse(run.authorized)
        self.assertTrue(host.stopped)
        self.assertEqual(len(delivered), 1)
        self.assertEqual(delivered[0].result.reason, "invalid")
        self.assertFalse(any("focus" in text.lower() for text in statuses))


class PracticeRunDispatchRevocationTests(unittest.TestCase):
    @staticmethod
    def make_run(host, *, clock_value=None):
        if clock_value is None:
            clock_value = [100.250]
        host.clock = lambda: clock_value[0]
        target = object()
        state = practice_session.begin_session(
            generation=17, mode="teach", started_at_ms=100_000,
            round_id=4, base_revision=0, source="manual_keyboard",
        )
        image = _practice_frame()
        observation = practice_session.observe_frame(
            image, generation=17, frame_id=0, captured_at_ms=100_250,
        )
        state = practice_session.observe_authorized_frame(
            state, observation, None, now_ms=100_250,
        )
        image.close()
        statuses = []
        delivered = []
        run = PracticeRun(
            practice_session,
            host_launcher=lambda *_args: host,
            identify_target=lambda _host: target,
            validate_target=lambda _host, candidate: candidate is target,
            capture_frame=lambda _target: None,
            scope_is_current=lambda *_args: True,
            on_ready=lambda _target: True,
            on_frame=lambda *_args: True,
            on_status=statuses.append,
            on_complete=delivered.append,
            clock=lambda: clock_value[0],
        )
        run._phase = "authorized"
        run._authorized.set()
        run._host = host
        run._target = target
        run._state = state
        run._mode = "teach"
        run._group = "training"
        run._index = 0
        run._source = "manual_keyboard"
        run._generation = 17
        run._round_id = 4
        run._base_revision = 0
        return run, state, statuses, delivered

    @staticmethod
    def wait_until(predicate, timeout=0.5):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.002)
        return predicate()

    def test_stop_before_final_admission_sends_and_counts_no_action(self):
        host = _DispatchHost(pause_before_admission=True)
        host.release_before_admission.clear()
        run, _state, statuses, _delivered = self.make_run(host)

        self.assertTrue(run._start_manual_step(run.state, host, run.target, -1))
        self.assertTrue(host.before_admission.wait(0.5))
        self.assertTrue(run.stop("stop"))
        self.assertIn("No action was sent", statuses[-1])
        self.assertEqual(run.state.steps, 0)

        host.release_before_admission.set()
        self.assertTrue(self.wait_until(lambda: not run.has_pending_operation))
        self.assertEqual(host.sent, [])
        self.assertEqual(run.state.steps, 0)

    def test_stop_after_admission_returns_without_waiting_and_ignores_late_reply(self):
        host = _DispatchHost(
            pause_after_admission=True, late_reply_after_stop=True,
        )
        host.release_after_admission.clear()
        run, _state, statuses, _delivered = self.make_run(host)

        self.assertTrue(run._start_manual_step(run.state, host, run.target, 1))
        self.assertTrue(host.admitted.wait(0.5))
        started = time.monotonic()
        self.assertTrue(run.stop("focus"))
        self.assertLess(time.monotonic() - started, 0.2)
        self.assertIn("may have been sent", statuses[-1])
        self.assertIn("not counted", statuses[-1])
        self.assertIn("No acknowledgement was accepted before this step stopped.", statuses[-1])
        self.assertIn("Later replies are ignored.", statuses[-1])
        self.assertIn("not counted or retried", statuses[-1])
        status_at_stop = tuple(statuses)
        stopped_state = run.state
        self.assertEqual(stopped_state.steps, 0)

        host.release_after_admission.set()
        self.assertTrue(self.wait_until(lambda: not run.has_pending_operation))
        self.assertEqual(len(host.sent), 1)
        self.assertIs(run.state, stopped_state)
        self.assertEqual(run.state.steps, 0)
        self.assertEqual(tuple(statuses), status_at_stop)


class PracticeWindowConfirmationOwnershipTests(unittest.TestCase):
    @staticmethod
    def make_window(on_confirm):
        window = PracticeWindow.__new__(PracticeWindow)
        window._phase = "planning"
        window._plan_selection_revision = 0
        window._default_strategy = "PlayStyle"
        window._temporal_selected = False
        window._keyboard_policy_available = True
        window._keyboard_policy_reason = "Ready."
        window._keyboard_policy_samples = 12
        window._playstyle_ready = True
        window._model_digest = "a" * 64
        window._ui_test = False
        window.mode_var = _Variable()
        window.mode_var.set("preview")
        window.policy_var = _Variable()
        window.policy_var.set("PlayStyle")
        window.source_var = _Variable()
        window.source_var.set("manual_keyboard")
        window.dry_index_var = _Variable()
        window.dry_index_var.set("1")
        window.training_group_var = _Variable()
        window.training_group_var.set("Training set A")
        window.training_index_var = _Variable()
        window.training_index_var.set("1")
        window.evaluation_index_var = _Variable()
        window.evaluation_index_var.set("1")
        window.formal_evaluation_var = _Variable()
        window.formal_evaluation_var.set(False)
        window.window = SimpleNamespace(winfo_exists=lambda: 1)
        window._messagebox = SimpleNamespace(askyesno=on_confirm)
        window.status_var = _Variable()
        window._on_launch = Mock(return_value=True)
        window._launch_error = None
        return window

    def test_modal_reentry_change_then_restore_cannot_authorize_old_plan(self):
        holder = {}

        def confirm(*_args, **_kwargs):
            window = holder["window"]
            window.mode_var.set("imitate")
            window._plan_selection_changed()
            window.mode_var.set("preview")
            window._plan_selection_changed()
            return True

        window = self.make_window(confirm)
        holder["window"] = window

        self.assertFalse(window.launch())
        window._on_launch.assert_not_called()
        self.assertEqual(window._phase, "planning")
        self.assertIn("plan changed", window.status_var.value.lower())

    def test_modal_close_invalidates_pending_plan(self):
        holder = {}

        def confirm(*_args, **_kwargs):
            holder["window"]._phase = "closed"
            return True

        window = self.make_window(confirm)
        holder["window"] = window

        self.assertFalse(window.launch())
        window._on_launch.assert_not_called()

    def test_keyboard_tree_is_explicitly_incompatible_with_formal_evaluation(self):
        window = self.make_window(lambda *_args, **_kwargs: True)
        window.mode_var.set("imitate")
        window.policy_var.set("Keyboard decision tree (experimental)")
        window.formal_evaluation_var.set(True)
        for name in (
                "training_group", "training_index", "dry_index", "evaluation_check",
                "evaluation_index", "policy_control", "strategy_note",
                "launch_button", "authorize_button"):
            setattr(window, name, _Button())
        window.source_controls = []
        window.mode_controls = []
        window.target_confirmed = _Variable()
        window.target_confirmed.set(False)

        window._selection_changed()

        self.assertFalse(window._selection_valid())
        self.assertEqual(window.launch_button.states[-1]["state"], "disabled")
        self.assertIn("unavailable for reserved formal evaluation", window.strategy_note.states[-1]["text"])


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
