"""Explicit package probe regressions using synthetic in-memory bundles. OpenAI-Codex_SourceCode03."""

from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.learning import visual_package_check as check


class VisualPackageCheckTests(unittest.TestCase):
    def test_fits_only_the_reloaded_rows_and_extracts_new_observations(self):
        load_bundle = check.load_learning_project_bytes
        observe = check.VisualTeachingModel.observe
        loaded = []
        observations = []

        def record_load(data):
            bundle = load_bundle(data)
            loaded.append(bundle)
            return bundle

        def record_observation(model, timestamp_ms, feature, *, action_source):
            result = observe(model, timestamp_ms, feature, action_source=action_source)
            observations.append((result.label_id, action_source, result.action))
            return result

        with (
            patch.object(check, "prepare_learning_bundle_preview",
                         wraps=check.prepare_learning_bundle_preview) as prepare,
            patch.object(check, "load_learning_project_bytes", side_effect=record_load) as load,
            patch.object(check.VisualTeachingModel, "fit", wraps=check.VisualTeachingModel.fit) as fit,
            patch.object(check.VisualTeachingModel, "observe", autospec=True, side_effect=record_observation),
            patch.object(check, "extract_masked_region_feature",
                         wraps=check.extract_masked_region_feature) as extract,
        ):
            self.assertIs(check.visual_bundle_ready(), True)

        prepare.assert_called_once()
        load.assert_called_once()
        fit.assert_called_once()
        original = prepare.call_args.kwargs["visual_examples"]
        restored = loaded[0].visual_examples
        self.assertIs(fit.call_args.args[0], restored)
        self.assertIsNot(original, restored)
        self.assertEqual(len(restored), 12)
        self.assertTrue(all(before is not after for before, after in zip(original, restored, strict=True)))
        self.assertEqual(extract.call_count, 4)
        self.assertEqual(observations, [
            (1, "keyboard", -1.0), (1, "mouse", 0.25), (1, "controller", 0.0),
            (2, "keyboard", 1.0), (2, "mouse", -0.75), (2, "controller", 0.5),
        ])
        self.assertEqual(tuple(row.action for row in restored),
                         (-1.0, -1.0, 0.25, 0.25, 0.0, 0.0, 1.0, 1.0, -0.75, -0.75, 0.5, 0.5))

    def test_load_failure_is_false_without_fitting(self):
        with (
            patch.object(check, "load_learning_project_bytes", side_effect=ValueError("synthetic failure")) as load,
            patch.object(check.VisualTeachingModel, "fit") as fit,
        ):
            self.assertIs(check.visual_bundle_ready(), False)
        load.assert_called_once()
        fit.assert_not_called()

    def test_bad_archive_or_entry_summary_is_false_before_loading(self):
        prepare_preview = check.prepare_learning_bundle_preview
        for change in ("archive size", "archive digest", "entry digest", "version"):
            def corrupt_preview(*args, **kwargs):
                preview = prepare_preview(*args, **kwargs)
                if change == "archive size":
                    return replace(preview, size_bytes=preview.size_bytes + 1)
                if change == "archive digest":
                    return replace(preview, sha256="0" * 64)
                if change == "version":
                    return replace(preview, _manifest_json='{"version":7}')
                first, second = preview.entries
                return replace(preview, entries=(first, replace(second, sha256="0" * 64)))

            with (
                self.subTest(change=change),
                patch.object(check, "prepare_learning_bundle_preview", side_effect=corrupt_preview),
                patch.object(check, "load_learning_project_bytes") as load,
            ):
                self.assertIs(check.visual_bundle_ready(), False)
                load.assert_not_called()

    def test_altered_loaded_rows_are_rejected_even_with_unchanged_archive(self):
        load_bundle = check.load_learning_project_bytes
        for index, changes in (
            (0, {"example_id": 99}),
            (0, {"confirmed_label": "Different label"}),
            (0, {"input_source": "mouse"}),
            (0, {"action": -0.5}),
            (4, {"action": None}),
        ):
            def corrupt_loaded(data):
                bundle = load_bundle(data)
                rows = list(bundle.visual_examples)
                rows[index] = replace(rows[index], **changes)
                return replace(bundle, visual_examples=tuple(rows))

            with (
                self.subTest(index=index, changes=changes),
                patch.object(check, "load_learning_project_bytes", side_effect=corrupt_loaded),
                patch.object(check.VisualTeachingModel, "fit") as fit,
            ):
                self.assertIs(check.visual_bundle_ready(), False)
                fit.assert_not_called()

    def test_reusing_original_rows_is_not_a_round_trip(self):
        load_bundle = check.load_learning_project_bytes
        with patch.object(check, "prepare_learning_bundle_preview",
                          wraps=check.prepare_learning_bundle_preview) as prepare:
            def substitute_original(data):
                bundle = load_bundle(data)
                return replace(bundle, visual_examples=prepare.call_args.kwargs["visual_examples"])

            with (
                patch.object(check, "load_learning_project_bytes", side_effect=substitute_original),
                patch.object(check.VisualTeachingModel, "fit") as fit,
            ):
                self.assertIs(check.visual_bundle_ready(), False)
        fit.assert_not_called()

    def test_missing_or_incorrect_source_prediction_is_false(self):
        observe = check.VisualTeachingModel.observe
        for changes in ({"action": None}, {"action": False}, {"action": 0.5},
                        {"action_source": None}, {"action_support_count": 1}):
            def corrupt_prediction(model, *args, **kwargs):
                result = observe(model, *args, **kwargs)
                if result.label_id == 1 and kwargs["action_source"] == "controller":
                    return replace(result, **changes)
                return result

            with (
                self.subTest(changes=changes),
                patch.object(check.VisualTeachingModel, "observe", autospec=True, side_effect=corrupt_prediction),
            ):
                self.assertIs(check.visual_bundle_ready(), False)


if __name__ == "__main__":
    unittest.main()
