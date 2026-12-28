"""Exercise hosted shell deadlines without Tk, sleeping, or a real clock. OpenAI-Codex_SourceCode03."""

from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch


sys.path.insert(0, str(Path(__file__).resolve().parent))

import verify_shell_common as common
from verify_app_shell_ui import (
    _CheckFailure, _DriverPhase, _UiBudget, _emit_failure, _home_steps_focus_failure,
    _check_ai_coming_soon_completed,
)
from verify_shell_common import ShellLayoutTrace, _drain_tk_events

# OpenAI-Codex_SourceCode02


class TestAiComingSoonCompletion(unittest.TestCase):
    def test_old_provider_flag_cannot_replace_visible_page_evidence(self):
        for value in (None, False, 1, "true"):
            with self.subTest(value=value), self.assertRaises(_CheckFailure) as failure:
                _check_ai_coming_soon_completed({
                    "provider_defaults_checked": True, "ai_coming_soon_checked": value,
                })
            self.assertEqual(failure.exception.code, "AI_COMING_SOON_NOT_CHECKED")

    def test_both_independent_checks_are_required(self):
        with self.assertRaises(_CheckFailure) as failure:
            _check_ai_coming_soon_completed({"ai_coming_soon_checked": True})
        self.assertEqual(failure.exception.code, "PROVIDER_DEFAULTS_NOT_CHECKED")
        _check_ai_coming_soon_completed({
            "ai_coming_soon_checked": True, "provider_defaults_checked": True,
        })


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


# OpenAI-Codex_SourceCode05
class TestSearchPickerBudget(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.root = Mock()
        self.root.winfo_width.return_value = 720
        self.root.winfo_height.return_value = 540
        self.root.tk.call.return_value = 1.0
        self.check_driver_budget = Mock()
        self.budget = common._SearchPickerBudget(
            self.root, self.check_driver_budget, clock=lambda: self.now,
        )

    def test_scene_deadline_cannot_be_reset_by_entering_the_next_scene(self):
        self.now += 0.75
        with self.assertRaises(common.ShellCheckFailure) as failure:
            self.budget.enter("GUIDE_DRAG")
        self.assertEqual(failure.exception.stage, "MONITOR")
        self.assertEqual(failure.exception.target, "SEARCH_PICKER")
        self.assertEqual(failure.exception.code, "SEARCH_PICKER_DEADLINE_LOCALES")
        self.assertEqual(self.budget.deadline, 100.75)

    def test_new_scene_retains_its_full_local_window_until_the_absolute_limit(self):
        for scenario in ("GUIDE_DRAG", "EXPIRY", "CLICK", "TEARDOWN"):
            self.now += 0.6
            self.budget.enter(scenario)
            self.assertEqual(self.budget.deadline, min(self.now + 0.75, 102.5))
        self.now = 102.5
        with self.assertRaises(common.ShellCheckFailure) as failure:
            self.budget.drain(19)
        self.assertEqual(failure.exception.code, "SEARCH_PICKER_TOTAL_DEADLINE_TEARDOWN")
        self.root.tk.dooneevent.assert_not_called()

    def test_event_reporting_idle_after_the_click_deadline_still_fails(self):
        for scenario in ("GUIDE_DRAG", "EXPIRY", "CLICK"):
            self.budget.enter(scenario)

        def dispatch(_flags):
            self.now += 0.75
            return 0

        self.root.tk.dooneevent.side_effect = dispatch
        with self.assertRaises(common.ShellCheckFailure) as failure:
            self.budget.drain(19)
        self.assertEqual(failure.exception.code, "SEARCH_PICKER_DEADLINE_CLICK")
        self.root.tk.dooneevent.assert_called_once_with(19)
        self.assertEqual(self.check_driver_budget.call_count, 5)

    def test_driver_failure_preempts_picker_dispatch(self):
        expected = common.ShellCheckFailure("MONITOR", "DRIVER_LIMIT", self.root)
        self.check_driver_budget.side_effect = expected
        with self.assertRaises(common.ShellCheckFailure) as failure:
            self.budget.drain(19)
        self.assertIs(failure.exception, expected)
        self.root.tk.dooneevent.assert_not_called()


# OpenAI-Codex_SourceCode02
class TestHomeStepsFocusDiagnostics(unittest.TestCase):
    def setUp(self):
        self.root = Mock()
        self.root.winfo_width.return_value = 720
        self.root.winfo_height.return_value = 540
        self.root.tk.call.return_value = 1.0

    def classify(self, code, target="CONTROL", *, stage="SHELL_EMPTY_STATE"):
        try:
            line = sys._getframe().f_lineno + 1
            raise common.ShellCheckFailure(stage, code, self.root, target=target)
        except common.ShellCheckFailure as error:
            return _home_steps_focus_failure(error), line

    def test_known_focus_targets_remain_distinguishable_at_the_same_source_line(self):
        for target, expected in (
            ("ai_coming_soon_teach", "ACTION_FOCUS_MISMATCH_AI_COMING_SOON_TEACH"),  # OpenAI-Codex_SourceCode03
            ("monitor_auto_follow", "ACTION_FOCUS_MISMATCH_MONITOR_AUTO_FOLLOW"),  # OpenAI-Codex_SourceCode03
            ("ai_open_game_monitor", "ACTION_FOCUS_MISMATCH_AI_OPEN_GAME_MONITOR"),
            ("MONITOR_SOURCE_PICKER", "ACTION_FOCUS_MISMATCH_MONITOR_SOURCE_PICKER"),
            ("monitor_configure_ai", "ACTION_FOCUS_MISMATCH_MONITOR_CONFIGURE_AI"),
            ("historical_configure_ai", "ACTION_FOCUS_MISMATCH_HISTORICAL_CONFIGURE_AI"),
            ("learning_open_teach", "ACTION_FOCUS_MISMATCH_LEARNING_OPEN_TEACH"),
        ):
            with self.subTest(target=target):
                failure, line = self.classify("ACTION_FOCUS_MISMATCH", target)
                self.assertEqual((failure.stage, failure.code, failure.line), ("HOME_STEPS", expected, line))

    def test_other_focus_reasons_keep_their_fixed_diagnostic(self):
        for code, target, expected in (
            ("ACTION_CLIPPED", "MONITOR_SOURCE_PICKER", "ACTION_CLIPPED_MONITOR_SOURCE_PICKER"),
            ("ACTION_NOT_REACHED_BY_TAB", "learning_open_teach", "ACTION_NOT_REACHED_BY_TAB_LEARNING_OPEN_TEACH"),
            ("HOME_FOCUS_NOT_RESTORED", "CONTROL", "HOME_FOCUS_NOT_RESTORED"),
        ):
            with self.subTest(code=code):
                failure, line = self.classify(code, target)
                self.assertEqual((failure.stage, failure.code, failure.line), ("HOME_STEPS", expected, line))

    def test_hosted_failure_line_contains_only_fixed_fields_for_unknown_targets(self):
        for target, expected in (
            ("MONITOR_SOURCE_PICKER", "ACTION_FOCUS_MISMATCH_MONITOR_SOURCE_PICKER"),
            ("synthetic/private title\nUNTRUSTED_KEY", "HOME_FOCUS_UNCLASSIFIED"),
            (["MONITOR_SOURCE_PICKER"], "HOME_FOCUS_UNCLASSIFIED"),
        ):
            with self.subTest(expected=expected):
                failure, line = self.classify("ACTION_FOCUS_MISMATCH", target)
                with redirect_stderr(StringIO()) as output:
                    exit_code = _emit_failure(failure.stage, failure.code, failure.line)
                self.assertEqual(exit_code, 1)
                self.assertEqual(
                    output.getvalue(),
                    f"APP_SHELL_UI_FAILED stage=HOME_STEPS code={expected} line={line}\n",
                )

    def test_other_checks_remain_in_the_existing_driver_failure_path(self):
        for code, stage in (
            ("ACTION_FOCUS_MISMATCH", "SHELL_NAVIGATION"),
            ("MONITOR_SCOPE_NOT_EMPTY", "SHELL_EMPTY_STATE"),
            ("UNTRUSTED_KEY", "SHELL_EMPTY_STATE"),
        ):
            with self.subTest(stage=stage, code=code):
                failure, _line = self.classify(code, "MONITOR_SOURCE_PICKER", stage=stage)
                self.assertIsNone(failure)


# OpenAI-Codex_SourceCode04
class TestShellLookupCost(unittest.TestCase):
    def setUp(self):
        self.root = MagicMock(winfo_width=Mock(return_value=720), winfo_height=Mock(return_value=540))
        self.root.__str__.return_value = "."
        self.root.tk.splitlist.side_effect = tuple
        self.root.tk.call.side_effect = self.read_tree
        self.widgets = {}
        self.native_only = []
        self.root.nametowidget.side_effect = lambda name: self.widgets[name][0]
        self.sidebar = Mock()
        self.sidebar.winfo_children.side_effect = lambda: [
            widget for widget, _kind, _options in self.widgets.values() if widget.master is self.sidebar
        ]

    def read_tree(self, *args):
        if args == ("tk", "scaling"):
            return 4 / 3
        command, query, path, mode, selected_style = args
        self.assertEqual((command, query, path, selected_style),
                         ("apply", common._SHELL_TREE_QUERY, ".", common.SELECTED_STYLE))
        if mode == "all":
            return (*self.widgets, *self.native_only)
        if mode == "buttons":
            return tuple((path, kind) for path, (_widget, kind, _options) in self.widgets.items())
        self.assertEqual(mode, "selected")
        return tuple(
            path for path, (_widget, kind, options) in self.widgets.items()
            if kind == "TButton" and options["style"] == selected_style
        )

    def add_button(self, path, text, *, style="", master=None, visible=1):
        widget = Mock(master=master, winfo_viewable=Mock(return_value=visible))
        widget.winfo_class.return_value = "TButton"
        widget.winfo_toplevel.return_value = self.root
        widget.instate.return_value = False
        options = {"textvariable": "", "text": text, "style": style}
        widget.cget.side_effect = options.__getitem__
        self.widgets[path] = (widget, "TButton", options)
        return widget

    def test_navigation_reads_each_sibling_caption_once_and_rechecks_after_changes(self):
        labels = ("Home", "Teach", "Imitate", "Game Monitor", "AI assist", "Learning data")
        controls = [
            self.add_button(f".nav{i}", label, master=self.sidebar,
                            style=common.SELECTED_STYLE if i == 0 else "")
            for i, label in enumerate(labels)
        ]
        self.widgets[".nav1"][2].update(textvariable="::teach")
        controls[1].getvar.return_value = "Teach"
        with patch.object(common, "_shell_caption", side_effect=lambda caption: caption):
            self.assertEqual(common.navigation(self.root, labels), dict(zip(labels, controls, strict=True)))
            self.root.tk.call.assert_called_once_with(
                "apply", common._SHELL_TREE_QUERY, ".", "selected", common.SELECTED_STYLE,
            )
            self.sidebar.winfo_children.assert_called_once_with()
            for i, widget in enumerate(controls):
                calls = [call("textvariable")] if i == 1 else [call("textvariable"), call("text")]
                self.assertEqual(widget.cget.call_args_list, calls)
            controls[1].getvar.assert_called_once_with("::teach")

        replacement = self.add_button(".nav1", "示範", master=self.sidebar)
        with patch.object(common, "_shell_caption",
                          side_effect=lambda caption: "示範" if caption == "Teach" else caption):
            self.assertIs(common.navigation(self.root, labels)["Teach"], replacement)
            self.add_button(".duplicate_caption", "示範", master=self.sidebar, visible=0)
            with self.assertRaises(common.ShellCheckFailure) as failure:
                common.navigation(self.root, labels)
            self.assertEqual(failure.exception.code, "NAVIGATION_BUTTON_NOT_UNIQUE")

        self.add_button(".hidden_selected", "Home", style=common.SELECTED_STYLE, visible=0)
        with self.assertRaises(common.ShellCheckFailure) as failure:
            common.navigation(self.root, labels)
        self.assertEqual(failure.exception.code, "SELECTED_NAVIGATION_NOT_UNIQUE")

    def test_toggle_rereads_live_text_and_rejects_a_hidden_duplicate(self):
        toggle = self.add_button(".toggle", "Expand\nnavigation")
        other = self.add_button(".action", "Save")
        with patch.object(common, "_shell_caption", side_effect=lambda caption: caption):
            self.assertIs(common._navigation_toggle(self.root)[0], toggle)
            for item in (toggle, other):
                self.assertEqual(item.cget.call_args_list, [call("textvariable"), call("text")])
            toggle.instate.assert_called_once_with(("disabled",))

            self.widgets[".toggle"][2]["text"] = "Save"
            with self.assertRaises(common.ShellCheckFailure) as missing:
                common._navigation_toggle(self.root)
            self.assertEqual(missing.exception.code, "TOGGLE_NOT_UNIQUE")

            self.widgets[".toggle"][2]["text"] = "Collapse navigation"
            self.assertEqual(common._navigation_toggle(self.root)[3], "Collapse navigation")
            self.add_button(".hidden_toggle", "Expand navigation", visible=0)
            with self.assertRaises(common.ShellCheckFailure) as failure:
                common._navigation_toggle(self.root)
            self.assertEqual(failure.exception.code, "TOGGLE_NOT_UNIQUE")

    def test_tree_query_errors_propagate(self):
        error = RuntimeError("Synthetic Tk tree failure")
        self.root.tk.call.side_effect = error
        with self.assertRaises(RuntimeError) as failure:
            list(common._shell_tree(self.root, "buttons"))
        self.assertIs(failure.exception, error)

    def test_tab_traversal_keeps_the_native_focus_events_and_finishes_the_cycle(self):
        first = self.add_button(".first", "Home")
        second = self.add_button(".second", "Teach")
        self.native_only.append(".tcl_only")
        self.root.focus_get.side_effect = (first, second, second, first, first, second)
        self.assertEqual(common._tab_traversal(self.root), {first, second})
        self.root.tk.call.assert_called_once_with(
            "apply", common._SHELL_TREE_QUERY, ".", "all", common.SELECTED_STYLE,
        )
        self.assertEqual(first.event_generate.call_args_list, [call("<KeyPress-Tab>", when="tail")] * 2)
        second.event_generate.assert_called_once_with("<KeyPress-Tab>", when="tail")
        self.assertEqual(self.root.update.call_count, 3)


if __name__ == "__main__":
    unittest.main()
