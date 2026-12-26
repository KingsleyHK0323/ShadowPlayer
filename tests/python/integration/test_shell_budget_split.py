"""Fake-clock checks for the hosted shell's split Settings budget. OpenAI-Codex_SourceCode02."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch


sys.path.insert(0, str(Path(__file__).resolve().parent))

import verify_shell_common as common
from verify_app_shell_ui import _CheckFailure, _DriverPhase, _UiBudget


class TestSettingsLocaleForwarding(unittest.TestCase):
    def test_public_layout_forwards_the_locale_factory_on_both_paths(self):
        labels = ("Home", "Teach")
        factory = Mock()
        for layout_trace in (None, Mock()):
            with self.subTest(with_trace=layout_trace is not None):
                root = Mock()
                root.bind_class.return_value = "synthetic-configure-binding"
                with patch.object(common, "_check_shell_layout", autospec=True) as inner:
                    common.check_shell_layout(
                        root, labels, "Settings", layout_trace=layout_trace, locales_phase=factory,
                    )
                inner.assert_called_once_with(root, labels, "Settings", locales_phase=factory)
                factory.assert_not_called()
                if layout_trace is not None:
                    root.bind_class.assert_called_once()
                    root._unbind.assert_called_once_with(("bind", "all", "<Configure>"), "synthetic-configure-binding")
                else:
                    root.bind_class.assert_not_called()
                self.assertIsNone(common._LAYOUT_TRACE.get())

    def test_linux_call_omits_both_optional_arguments_and_keeps_no_locale_split(self):
        root = Mock()
        labels = ("Home", "Teach")
        with patch.object(common, "_check_shell_layout", autospec=True) as inner:
            common.check_shell_layout(root, labels, "Settings")
        inner.assert_called_once_with(root, labels, "Settings", locales_phase=None)
        root.bind_class.assert_not_called()


class TestSettingsBudgetSplit(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.budget = _UiBudget(clock=lambda: self.now)

    def advance(self, seconds):
        self.now += seconds

    def assert_failure(self, error, phase, code):
        self.assertEqual((error.stage, error.code), (phase.value, code))
        self.assertGreater(error.line, 0)

    def test_locale_work_is_counted_once_and_parent_keeps_its_remaining_budget(self):
        self.advance(4)
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        original_window = self.budget.phase_window
        original_total_deadline = self.budget.total_deadline
        self.advance(12.5)
        transitions = []

        def rearm():
            transitions.append((self.budget.phase, self.budget.remaining_ms()))

        with self.budget.settings_locales(on_phase_change=rearm):
            self.assertIs(self.budget.phase, _DriverPhase.SETTINGS_LOCALES)
            self.advance(18.5)
            self.assertEqual(self.budget.remaining_ms(), 1_500)

        self.assertIsNot(self.budget.phase_window, original_window)
        self.assertEqual(transitions, [
            (_DriverPhase.SETTINGS_LOCALES, 20_000),
            (_DriverPhase.SETTINGS_LAYOUT, 7_500),
        ])
        self.budget.require_settings_locales()
        self.advance(7)
        self.budget.enter(_DriverPhase.UPDATE_REFUSAL)
        self.advance(1.25)
        self.assertEqual(self.budget.settings_timings_ms(), (19_500, 18_500, 43_250))
        self.assertEqual(self.budget.total_deadline, original_total_deadline)

    def test_expired_parent_cannot_enter_the_child_worker(self):
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        self.advance(20)
        with self.assertRaises(_CheckFailure) as failure:
            with self.budget.settings_locales(on_phase_change=lambda: self.fail("Rearmed an expired phase")):
                self.fail("An expired layout dispatched locale work")
        self.assert_failure(failure.exception, _DriverPhase.SETTINGS_LAYOUT, "UI_PHASE_TIMEOUT")
        self.assertIs(self.budget.phase, _DriverPhase.SETTINGS_LAYOUT)

    def test_child_exit_checks_the_accumulated_locale_time(self):
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        with self.assertRaises(_CheckFailure) as failure:
            with self.budget.settings_locales():
                self.advance(20)
        self.assert_failure(failure.exception, _DriverPhase.SETTINGS_LOCALES, "UI_PHASE_TIMEOUT")
        self.assertIs(self.budget.phase, _DriverPhase.SETTINGS_LOCALES)
        with self.assertRaises(_CheckFailure):
            self.budget.require_settings_locales()

    def test_parent_expires_after_twenty_active_seconds_across_both_segments(self):
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        self.advance(12)
        with self.budget.settings_locales():
            self.advance(5)
        self.budget.require_settings_locales()
        self.advance(7.75)
        self.assertEqual(self.budget.remaining_ms(), 250)
        self.advance(0.25)
        with self.assertRaises(_CheckFailure) as failure:
            self.budget.enter(_DriverPhase.UPDATE_REFUSAL)
        self.assert_failure(failure.exception, _DriverPhase.SETTINGS_LAYOUT, "UI_PHASE_TIMEOUT")

    def test_total_deadline_remains_ninety_seconds_inside_and_after_the_child(self):
        for expire_in_child in (True, False):
            with self.subTest(expire_in_child=expire_in_child):
                self.now = 100.0
                budget = _UiBudget(clock=lambda: self.now)
                for phase in (
                    _DriverPhase.HOME, _DriverPhase.HOME_STEPS,
                    _DriverPhase.MONITOR, _DriverPhase.SETTINGS_LAYOUT,
                ):
                    self.advance(18)
                    budget.enter(phase)
                self.advance(10)
                original_deadline = budget.total_deadline
                if expire_in_child:
                    with self.assertRaises(_CheckFailure) as failure:
                        with budget.settings_locales():
                            self.assertEqual(budget.remaining_ms(), 8_000)
                            self.advance(8)
                    self.assert_failure(failure.exception, _DriverPhase.SETTINGS_LOCALES, "UI_TOTAL_TIMEOUT")
                else:
                    with budget.settings_locales():
                        self.advance(4)
                    self.assertEqual(budget.remaining_ms(), 4_000)
                    self.advance(4)
                    with self.assertRaises(_CheckFailure) as failure:
                        budget.check()
                    self.assert_failure(failure.exception, _DriverPhase.SETTINGS_LAYOUT, "UI_TOTAL_TIMEOUT")
                self.assertEqual(budget.total_deadline, original_deadline)

    def test_skipping_the_child_or_entering_it_twice_does_not_pass(self):
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        with self.assertRaises(_CheckFailure) as missing:
            self.budget.require_settings_locales()
        self.assert_failure(missing.exception, _DriverPhase.SETTINGS_LAYOUT, "UI_LOCALES_PHASE_INCOMPLETE")
        with self.budget.settings_locales():
            self.advance(1)
        self.budget.require_settings_locales()
        with self.assertRaises(_CheckFailure) as second:
            with self.budget.settings_locales():
                self.fail("Locale work was entered twice")
        self.assert_failure(second.exception, _DriverPhase.SETTINGS_LAYOUT, "UI_LOCALES_PHASE_ORDER")

    def test_locale_exception_is_not_replaced_and_does_not_count_as_completion(self):
        self.budget.enter(_DriverPhase.SETTINGS_LAYOUT)
        original = RuntimeError("synthetic locale callback failure")
        with self.assertRaises(RuntimeError) as failure:
            with self.budget.settings_locales():
                self.advance(1)
                raise original
        self.assertIs(failure.exception, original)
        with self.assertRaises(_CheckFailure) as incomplete:
            self.budget.require_settings_locales()
        self.assert_failure(incomplete.exception, _DriverPhase.SETTINGS_LOCALES, "UI_LOCALES_PHASE_INCOMPLETE")

    def test_rearming_does_not_create_time_outside_either_budget(self):
        for expire_at_entry in (True, False):
            with self.subTest(expire_at_entry=expire_at_entry):
                self.now = 100.0
                budget = _UiBudget(clock=lambda: self.now)
                budget.enter(_DriverPhase.SETTINGS_LAYOUT)
                self.advance(12)
                expected_phase = (_DriverPhase.SETTINGS_LOCALES if expire_at_entry
                                  else _DriverPhase.SETTINGS_LAYOUT)

                def rearm():
                    if budget.phase is expected_phase:
                        self.advance(20 if expire_at_entry else 8)

                with self.assertRaises(_CheckFailure) as failure:
                    with budget.settings_locales(on_phase_change=rearm):
                        if expire_at_entry:
                            self.fail("The worker ran after its entry timer had already expired")
                        self.advance(1)
                self.assert_failure(failure.exception, expected_phase, "UI_PHASE_TIMEOUT")
                with self.assertRaises(_CheckFailure):
                    budget.require_settings_locales()
