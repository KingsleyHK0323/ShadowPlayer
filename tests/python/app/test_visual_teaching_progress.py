"""Progress and import feedback checks. OpenAI-Codex_SourceCode05."""

from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

from shadowplayer_worker.app import display_language, scope_preview
from shadowplayer_worker.app.visual_teaching_progress import (
    format_visual_teaching_import_status, format_visual_teaching_progress,
)

from .test_pending_mask_ui import install_callbacks


def example(label_id, action=None):
    return SimpleNamespace(
        label_id=label_id, confirmed_label="synthetic-secret-{0}",
        input_source="no_action" if action is None else "keyboard", action=action,
    )


class VisualTeachingProgressTests(unittest.TestCase):
    def test_progress_counts_label_gaps_after_addition_and_removal(self):
        rows = [example(901, 0.0), example(707), example(707)]
        progress = format_visual_teaching_progress(rows, fitted=False)
        self.assertIn("#1 1/2", progress)
        self.assertIn("Examples still needed — 1. New labels still needed — 0.", progress)
        rows.append(example(901, 0))
        progress = format_visual_teaching_progress(rows, fitted=False)
        self.assertIn("The example count meets the training minimum.", progress)
        self.assertNotIn("model is fitted", progress)
        self.assertIn("Predictions are suggestions only.", format_visual_teaching_progress(rows, fitted=True))

        rows.append(example(602))
        progress = format_visual_teaching_progress(rows, fitted=False)
        self.assertIn("#3 1/2", progress)
        self.assertIn("Examples still needed — 1. New labels still needed — 0.", progress)
        rows.pop(3)
        progress = format_visual_teaching_progress(rows, fitted=False)
        self.assertIn("#1 1/2, #3 1/2", progress)
        self.assertIn("Examples still needed — 2. New labels still needed — 0.", progress)
        self.assertNotIn("synthetic-secret", progress)
        self.assertNotIn("901", progress)
        self.assertNotIn("602", progress)

    def test_missing_labels_and_bounded_table_order_counts(self):
        self.assertEqual(
            format_visual_teaching_progress((), fitted=False),
            "No visual examples recorded. Select and authorize a region first.",
        )
        single_label = format_visual_teaching_progress([example(71)] * 5, fitted=False)
        self.assertIn("Examples still needed — 2. New labels still needed — 1.", single_label)
        progress = format_visual_teaching_progress(
            [example(label) for label in (700, 800, 900, 600, 500)], fitted=False,
        )
        self.assertIn("#1 1/2, #2 1/2, #3 1/2. Other short groups — 2.", progress)
        self.assertIn("Examples still needed — 5. New labels still needed — 0.", progress)
        self.assertNotIn("#4", progress)

    def test_zero_is_recorded_neutral_and_missing_action_stays_unlabeled(self):
        rows = [example(901, 0), example(901, 0.0), example(707), example(707)]
        progress = format_visual_teaching_progress(rows, fitted=True)
        self.assertIn("at least 2 matching demonstrations from the same input source", progress)
        self.assertIn("with a consistent direction. A recorded zero counts as neutral.", progress)
        for action in (0, 0.0):
            self.assertIn("Explicit neutral 0.000", scope_preview.format_visual_example_action(action, "keyboard"))
        self.assertEqual(scope_preview.format_visual_example_action(None, "no_action"), "No action label")

    def test_canonical_feedback_localizes_through_the_display_mirror_in_all_languages(self):
        rows = [example(803)]
        exact_messages = (
            format_visual_teaching_progress((), fitted=False),
            format_visual_teaching_progress(rows, fitted=False),
            format_visual_teaching_progress(rows * 2, fitted=False),
            format_visual_teaching_progress(rows * 2 + [example(707)] * 2, fitted=False),
            format_visual_teaching_progress(rows * 2 + [example(707)] * 2, fitted=True),
            format_visual_teaching_import_status(12, 3, has_fitted_project=True),
            format_visual_teaching_import_status(12, 3, has_fitted_project=False),
        )
        for code, fragments in (
            ("en-US", ("Examples still needed", "explicitly authorize", "Review taught actions")),
            ("en-GB", ("Examples still needed", "explicitly authorise", "Review taught actions")),
            ("zh-HK", ("尚欠範例", "明確授權", "檢視已教動作")),
            ("zh-TW", ("還需範例", "明確授權", "檢視已教動作")),
            ("zh-CN", ("还需示例", "明确授权", "查看已教动作")),
        ):
            with self.subTest(language=code):
                localized = tuple(display_language.text(message, code) for message in exact_messages)
                if code.startswith("zh"):
                    self.assertTrue(all(message != english for message, english in zip(
                        localized, exact_messages, strict=True,
                    )))
                self.assertIn(fragments[0], localized[1])
                self.assertIn("#1 1/2", localized[1])
                self.assertIn(fragments[1], localized[5])
                self.assertIn(fragments[2], localized[5])
                self.assertNotIn(fragments[2], localized[6])
                self.assertTrue(all("12" in message and "3" in message for message in localized[5:]))
                self.assertTrue(all("synthetic-secret" not in message and "803" not in message
                                    for message in localized))

    def test_visual_zip_feedback_requires_confirmed_install_and_reflects_imported_models(self):
        for decision, fitted in ((None, False), (False, True), (True, False), (True, True)):
            with self.subTest(decision=decision, fitted=fitted):
                rows = (example(91),)
                groups = (rows, rows)
                prepared = (SimpleNamespace(model=None), SimpleNamespace(model=object() if fitted else None))
                snapshot = (object(), object())
                env = dict(
                    vars(scope_preview),
                    root=object(), tk=object(), ttk=object(), Path=Path,
                    prepare_learning_file_dialog=Mock(return_value=True),
                    learning_replacement_snapshot=Mock(return_value=snapshot),
                    learning_zip_context_guard=Mock(return_value=lambda: True),
                    read_selected_learning_zip=Mock(return_value=SimpleNamespace(
                        project=SimpleNamespace(review_base_version=7),
                    )),
                    filedialog=SimpleNamespace(askopenfilename=Mock(
                        return_value="" if decision is None else "synthetic.zip",
                    )),
                    current_configured_secrets=lambda: (),
                    visual_bundle_project_groups=Mock(return_value=groups),
                    _prepare_visual_project_import=Mock(return_value=prepared),
                    format_learning_candidate_preview=Mock(return_value="Synthetic review"),
                    zip_preview_translator=lambda: lambda key: key,
                    learning_zip_import_preview=Mock(return_value=("Synthetic review", ())),
                    confirm_scrolled_preview=Mock(return_value=decision),
                    imitation_strategy=SimpleNamespace(get=lambda: "PlayStyle"),
                    clear=Mock(return_value=True),
                    _install_visual_import=Mock(return_value=("Synthetic project 1", "Synthetic project 2")),
                    remember_installed_visual_projects=Mock(),
                    invalidate_teach_round_state=Mock(),
                    status=SimpleNamespace(set=Mock()),
                    visual_zip_export_status=SimpleNamespace(set=Mock()),
                    learning_zip_load_active=[False], learning_change_busy=[False],
                    ai_review_busy=False, teach_round_busy=False,
                )
                install_callbacks(env, (
                    "guard_learning_zip_load", "guard_learning_change", "load_visual_project",
                    "report_visual_zip_export", "load_visual_rows_from_tab",
                ))
                self.assertIs(env["load_visual_rows_from_tab"](), decision is True)
                message = env["status"].set.call_args.args[0]
                self.assertEqual(env["visual_zip_export_status"].set.call_args_list, [call(""), call(message)])
                self.assertFalse(env["learning_zip_load_active"][0])
                self.assertFalse(env["learning_change_busy"][0])
                if decision is not True:
                    env["clear"].assert_not_called()
                    env["_install_visual_import"].assert_not_called()
                    env["remember_installed_visual_projects"].assert_not_called()
                    self.assertIn("cancelled", message)
                    self.assertNotIn("imported —", message)
                    if decision is None:
                        env["read_selected_learning_zip"].assert_not_called()
                        env["confirm_scrolled_preview"].assert_not_called()
                    continue

                env["confirm_scrolled_preview"].assert_called_once()
                env["clear"].assert_called_once()
                env["_install_visual_import"].assert_called_once_with(prepared)
                env["remember_installed_visual_projects"].assert_called_once_with(prepared, groups)
                self.assertIn("No capture, input, or AI permission was restored.", message)
                self.assertEqual("choose one fitted project and label" in message, fitted)
                self.assertEqual("Fit an imported project before searching." in message, not fitted)
                self.assertNotIn("synthetic-secret", message)
