"""Static and synthetic checks for the Teach and comparison window layout."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import review_layout


class ReviewLayoutTests(unittest.TestCase):
    def test_review_dialog_fits_narrow_screens_using_the_tk_fallback(self):
        for width, height in ((720, 540), (1024, 600)):
            for preferred in ((1180, 760), (940, 650), (760, 560)):
                with self.subTest(screen=(width, height), preferred=preferred):
                    root, dialog = Mock(), Mock()
                    dialog.winfo_screenwidth.return_value = width
                    dialog.winfo_screenheight.return_value = height
                    with patch.object(review_layout.sys, "platform", "other"):
                        review_layout.configure_review_dialog(root, dialog, preferred)
                    expected_width = min(preferred[0], width - 40)
                    expected_height = min(preferred[1], height - 60)
                    dialog.geometry.assert_called_once_with(
                        f"{expected_width}x{expected_height}+{(width - expected_width) // 2}"
                        f"+{(height - expected_height) // 2}",
                    )
                    dialog.maxsize.assert_called_once_with(width - 40, height - 60)
                    dialog.minsize.assert_called_once_with(400, 360)

    def test_verified_windows_dialog_uses_owned_parent_work_area_and_frame(self):
        root, parent, dialog = Mock(), Mock(), Mock()
        with (patch.object(review_layout.sys, "platform", "win32"),
              patch.object(review_layout.window_placement, "_windows_settings_work_area",
                           return_value=((1000, 20, 1720, 560), (16, 48))) as work_area):
            review_layout.configure_review_dialog(root, dialog, (1180, 760), owner=parent)
        work_area.assert_called_once_with(parent)
        dialog.winfo_screenwidth.assert_not_called()
        dialog.geometry.assert_called_once_with("664x432+1020+50")
        dialog.maxsize.assert_called_once_with(664, 432)

    def test_primary_comparison_columns_stay_first_without_losing_details(self):
        columns = (
            "row", "time", "source", "demonstrated", "play_prediction", "play_match",
            "temporal_prediction", "temporal_match", "rule_prediction", "rule_match", "rule_timing",
        )
        for strategy, prefix in enumerate(("play", "temporal", "rule")):
            with self.subTest(strategy=prefix):
                ordered = review_layout.comparison_display_columns(columns, strategy)
                self.assertCountEqual(ordered, columns)
                self.assertEqual(ordered[:4], ("row", "demonstrated", f"{prefix}_prediction", f"{prefix}_match"))
                self.assertEqual(ordered[4:], tuple(column for column in columns if column not in ordered[:4]))
        for width in (480, 620, 940):
            fitted = review_layout.comparison_primary_widths(width)
            self.assertLessEqual(sum(fitted), width - 8)
            self.assertEqual(len(fitted), 4)
            self.assertTrue(all(value >= 45 for value in fitted))
        self.assertEqual(sum(review_layout.comparison_primary_widths(125)), 180)

    def test_actions_stack_by_measured_width_and_hold_footer_order(self):
        groups = ((327, 240), (268, 130))
        self.assertEqual(review_layout.review_action_grid(groups, 610),
                         ((0, 0, 2), (1, 0, 2), (2, 0, 1), (2, 1, 1)))
        self.assertEqual(review_layout.review_action_grid(groups, 720),
                         ((0, 0, 1), (0, 1, 1), (1, 0, 1), (1, 1, 1)))
        self.assertEqual(review_layout.review_action_grid(((230, 212), (100,)), 360),
                         ((0, 0, 2), (1, 0, 2), (2, 0, 2)))

    def test_button_caption_reflows_and_recovers_without_touching_command(self):
        row = Mock()
        style = Mock()
        style.lookup.return_value = "TkDefaultFont"
        ttk = SimpleNamespace(Style=Mock(return_value=style))
        command = object()
        button = Mock()
        other = Mock()
        visible = {button: "Compare with existing model…", other: "Close"}
        requests = {button: command, other: object()}
        for widget in (button, other):
            widget.winfo_class.return_value = "TButton"
            widget.cget.side_effect = lambda key, control=widget: (
                visible[control] if key == "text" else requests[control] if key == "command" else ""
            )
            widget.winfo_reqwidth.side_effect = lambda control=widget: (
                max(map(len, visible[control].split("\n"))) * 16 + 30
            )
            widget.tk.call.side_effect = lambda _font, _measure, _spec, value: len(value) * 16
            widget.configure.side_effect = lambda *, text, control=widget: visible.__setitem__(control, text)
        review_layout.bind_review_actions(ttk, row, ((button, other),))
        reflow = row.bind.call_args.args[1]
        reflow(SimpleNamespace(widget=row, width=300))
        self.assertEqual(" ".join(visible[button].split()), "Compare with existing model…")
        self.assertIn("\n", visible[button])
        self.assertEqual(other.grid.call_args.kwargs["row"], 1)
        reflow(SimpleNamespace(widget=row, width=1024))
        self.assertEqual(visible[button], "Compare with existing model…")
        self.assertEqual(other.grid.call_args.kwargs["row"], 0)
        self.assertIs(button.cget("command"), command)


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_SourceCode01
