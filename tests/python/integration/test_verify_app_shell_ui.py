"""Exercise hosted shell deadlines without Tk, sleeping, or a real clock. OpenAI-Codex_SourceCode03."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parent))

from verify_app_shell_ui import _CheckFailure, _DriverPhase, _UiBudget
from verify_shell_common import ShellLayoutTrace, _drain_tk_events

# OpenAI-Codex_SourceCode02


class TestUiBudget(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.budget = _UiBudget(clock=lambda: self.now)

    def advance(self, seconds):
        self.now += seconds

    def assert_timeout(self, error, phase, code):
        self.assertEqual((error.stage, error.code), (phase.value, code))
        self.assertGreater(error.line, 0)

    def test_completed_phases_can_take_more_than_twenty_seconds_in_total(self):
        self.advance(1)
        self.budget.enter(_DriverPhase.HOME_STEPS)
        self.advance(12)
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        self.advance(16)
        self.budget.enter(_DriverPhase.UPDATE_REFUSAL)
        self.advance(8)
        self.budget.check()
        self.assertEqual(self.budget.remaining_ms(), 12_000)

    def test_late_phase_completion_cannot_replace_the_expired_phase(self):
        self.budget.enter(_DriverPhase.PROVIDER_DIALOG)
        self.advance(19.5)
        self.assertEqual(self.budget.remaining_ms(), 500)
        self.assertIsNone(self.budget.expired())
        self.advance(0.5)
        with self.assertRaises(_CheckFailure) as error:
            self.budget.enter(_DriverPhase.LEARNING_DATA)
        self.assert_timeout(error.exception, _DriverPhase.PROVIDER_DIALOG, "UI_PHASE_TIMEOUT")
        self.assertIs(self.budget.phase, _DriverPhase.PROVIDER_DIALOG)
        self.assertEqual(self.budget.remaining_ms(), 0)

    def test_phase_changes_do_not_extend_total_deadline(self):
        for phase in (
            _DriverPhase.HOME, _DriverPhase.SETTINGS_LAYOUT, _DriverPhase.UPDATE_REFUSAL,
            _DriverPhase.MONITOR, _DriverPhase.TEACH,
        ):
            self.advance(17)
            self.budget.enter(phase)
        self.assertEqual(self.budget.remaining_ms(), 5000)
        self.advance(5)
        with self.assertRaises(_CheckFailure) as error:
            self.budget.check()
        self.assert_timeout(error.exception, _DriverPhase.TEACH, "UI_TOTAL_TIMEOUT")


class TestShellLayoutTimeout(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.budget = _UiBudget(clock=self.clock)
        self.trace = ShellLayoutTrace(self.budget.check_layout, clock=self.clock)
        self.budget.layout_trace = self.trace
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)

    def clock(self):
        return self.now

    @staticmethod
    def frame(module, line, parent=None):
        return SimpleNamespace(f_globals={"__name__": module}, f_lineno=line, f_back=parent)

    def test_timeout_uses_deepest_known_source_and_fixed_bounded_fields(self):
        self.trace.mark("locale_save", 153, case=3, locale="zh-HK")
        for _ in range(300):
            self.trace.configured()
        self.now += 1
        self.trace.configured()
        self.now += 19
        caller = self.frame("verify_shell_common", 212)
        target = self.frame("shadowplayer_worker.app.display_language_ui", 351, caller)
        unknown = self.frame("arbitrary/private text", 883, target)
        failure = self.budget.describe_timeout(self.budget.expired(), unknown)
        self.assertEqual(failure.stage, "SETTINGS_LAYOUT")
        self.assertEqual(failure.code, "UI_PHASE_TIMEOUT_LOC_SAVE_LANG_UI_S3_HK_N255_D255")
        self.assertRegex(failure.code, r"^[A-Z0-9_]{1,64}$")
        self.assertEqual(failure.line, 351)

    def test_total_timeout_falls_back_to_checkpoint_and_never_emits_unknown_values(self):
        for _ in range(3):
            self.trace.configured()
        self.trace.mark("unexpected stage", 177, case=-1, locale="unexpected locale")
        self.trace.configured()
        self.now += 1
        self.trace.configured()
        self.now += 89
        unknown = self.frame("some/private/module", 702, self.frame("verify_shell_common", -3))
        failure = self.budget.describe_timeout(self.budget.expired(), unknown)
        self.assertEqual(failure.code, "UI_TOTAL_TIMEOUT_PREP_COMMON_S0_NA_N002_D001")
        self.assertEqual(failure.line, 177)

    def test_expired_layout_does_not_replace_prior_timeout_during_restore(self):
        self.trace.mark("settings_actions", 270, case=3, locale="en-GB")
        self.now += 20
        with self.assertRaises(_CheckFailure) as first:
            self.budget.check_layout()
        self.trace.mark("restore", 430, case=0, locale="en-US")
        with self.assertRaises(_CheckFailure) as during_restore:
            self.budget.check_layout()
        self.assertIs(first.exception, during_restore.exception)
        self.assertIn("_SET_ACTION_", first.exception.code)

    def test_event_drain_requires_an_empty_queue_within_the_local_deadline(self):
        seen = []
        events = iter((1, 1, 0))

        def dispatch(flags):
            seen.append(flags)
            return next(events)

        self.assertTrue(_drain_tk_events(
            SimpleNamespace(dooneevent=dispatch), 19, self.budget.check_layout,
            deadline=self.now + 3, clock=self.clock,
        ))
        self.assertEqual(seen, [19, 19, 19])

        def continuously_ready(flags):
            seen.append(flags)
            self.now += 1
            return 1

        self.assertFalse(_drain_tk_events(
            SimpleNamespace(dooneevent=continuously_ready), 19, self.budget.check_layout,
            deadline=self.now + 3, clock=self.clock,
        ))
        self.assertEqual(seen, [19] * 6)
        self.assertIsNone(self.budget.expired())

    def test_event_drain_checks_phase_even_when_the_last_dispatch_reports_idle(self):
        def stalled_dispatch(_flags):
            self.now += 20
            return 0

        with self.assertRaises(_CheckFailure) as failure:
            _drain_tk_events(
                SimpleNamespace(dooneevent=stalled_dispatch), 19, self.budget.check_layout,
                clock=self.clock,
            )
        self.assertEqual(failure.exception.stage, "SETTINGS_LAYOUT")
        self.assertTrue(failure.exception.code.startswith("UI_PHASE_TIMEOUT_"))


if __name__ == "__main__":
    unittest.main()
