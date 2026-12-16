"""Public API regression for source-isolated visual learning bundle roundtrips."""

from hashlib import sha256
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

_SOURCE_PYTHON = Path(__file__).resolve().parents[3] / "src" / "python"
if str(_SOURCE_PYTHON) not in sys.path:
    sys.path.insert(0, str(_SOURCE_PYTHON))

from shadowplayer_worker.learning import learning_package
from shadowplayer_worker.teaching.visual_teaching import (
    CHROMA_VALUE_COUNT,
    LUMA_VALUE_COUNT,
    VisualExample,
    VisualFeature,
    extract_masked_region_feature,
)
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject


class VisualSourceRoundTripTests(unittest.TestCase):
    REGION = (0.0, 0.0, 1.0, 1.0)

    @staticmethod
    def _frame(pattern):
        image = Image.new("RGB", (64, 64), (24, 24, 24))
        draw = ImageDraw.Draw(image)
        if pattern == "horizontal":
            draw.rectangle((0, 32, 63, 63), fill=(232, 232, 232))
        elif pattern == "vertical":
            draw.rectangle((32, 0, 63, 63), fill=(232, 232, 232))
        elif pattern == "checkerboard":
            for y in range(0, 64, 8):
                for x in range(0, 64, 8):
                    if (x // 8 + y // 8) % 2 == 0:
                        draw.rectangle((x, y, x + 7, y + 7), fill=(232, 232, 232))
        else:
            image.close()
            raise ValueError("Unknown synthetic pattern")
        return image

    def test_v6_roundtrip_rebuilds_source_isolated_predictions_without_rights(self):
        frames = {
            "menu": self._frame("horizontal"),
            "play": self._frame("vertical"),
            "pause": self._frame("checkerboard"),
        }
        try:
            features = {
                key: extract_masked_region_feature(frame, mask_applied=True)
                for key, frame in frames.items()
            }
            specifications = (
                (1, "Menu", "menu", "keyboard", -0.5),
                (1, "Menu", "menu", "keyboard", -1.0),
                (1, "Menu", "menu", "controller", 0.5),
                (1, "Menu", "menu", "controller", 1.0),
                (1, "Menu", "menu", "mouse", 0.0),
                (1, "Menu", "menu", "mouse", 0.0),
                (2, "Play", "play", "no_action", None),
                (2, "Play", "play", "no_action", None),
                (3, "Pause", "pause", "keyboard", -0.5),
                (3, "Pause", "pause", "keyboard", 0.5),
            )
            examples = tuple(
                VisualExample(
                    index, features[frame_key], label_id, label, 0, index,
                    action, self.REGION, input_source,
                )
                for index, (label_id, label, frame_key, input_source, action)
                in enumerate(specifications, start=1)
            )

            preview = learning_package.prepare_learning_bundle_preview(
                None,
                source_category="unknown",
                consent_scope="this_local_export_only",
                sample_sources=(),
                visual_examples=examples,
            )
            exact_bytes = preview.data
            self.assertEqual(preview.size_bytes, len(exact_bytes))
            self.assertEqual(preview.sha256, sha256(exact_bytes).hexdigest())

            with tempfile.TemporaryDirectory() as temporary_directory:
                package_path = Path(temporary_directory) / "visual-learning.zip"
                learning_package.save_package_preview(preview, package_path)
                self.assertEqual(package_path.read_bytes(), exact_bytes)
                saved_bytes = package_path.read_bytes()
                with self.assertRaises(FileExistsError):
                    learning_package.save_package_preview(preview, package_path)
                self.assertEqual(package_path.read_bytes(), saved_bytes)

                bundle = learning_package.load_learning_bundle(package_path)

            self.assertIsNone(bundle.play_style)
            self.assertEqual(bundle.visual_examples, examples)
            self.assertEqual(bundle.provenance.source_category, "unknown")
            self.assertEqual(bundle.provenance.consent_scope, "this_local_export_only")
            self.assertEqual(
                {row.input_source for row in bundle.visual_examples},
                {"keyboard", "controller", "mouse", "no_action"},
            )
            self.assertEqual(
                {row.action for row in bundle.visual_examples if row.input_source == "no_action"},
                {None},
            )

            project = VisualTeachingProject()
            rebuilt_model = project.replace_examples(bundle.visual_examples)
            self.assertIsNotNone(rebuilt_model)
            self.assertIs(project.model, rebuilt_model)
            self.assertIsNone(project.region_selection)
            self.assertEqual(project.recorder.state, "stopped")
            with self.assertRaises(PermissionError):
                project.predict(
                    frames["menu"], scope_current=True, focused=True,
                    action_source="keyboard",
                )
            self.assertIsNone(project.region_selection)
            self.assertEqual(project.recorder.state, "stopped")

            project.select_region(frames["menu"].size, (0, 0, 64, 64))
            for source, expected_action in (
                ("keyboard", -0.75),
                ("controller", 0.75),
                ("mouse", 0.0),
            ):
                prediction = project.predict(
                    frames["menu"], scope_current=True, focused=True,
                    action_source=source,
                )
                self.assertEqual(prediction.status, "supported")
                self.assertEqual(prediction.action_source, source)
                self.assertEqual(prediction.action, expected_action)
                self.assertEqual(prediction.action_reason, "supported")

            conflict = project.predict(
                frames["pause"], scope_current=True, focused=True,
                action_source="keyboard",
            )
            self.assertEqual(conflict.status, "supported")
            self.assertIsNone(conflict.action)
            self.assertEqual(conflict.action_reason, "conflicting_action_directions")

            unannotated = project.predict(
                frames["play"], scope_current=True, focused=True,
                action_source="keyboard",
            )
            self.assertEqual(unannotated.status, "supported")
            self.assertIsNone(unannotated.action)
            self.assertEqual(unannotated.action_reason, "insufficient_source_support")
            unselected = project.predict(
                frames["play"], scope_current=True, focused=True,
                action_source="no_action",
            )
            self.assertIsNone(unselected.action)
            self.assertEqual(unselected.action_reason, "source_not_selected")

            unknown_feature = VisualFeature(
                luma_grid=(128,) * LUMA_VALUE_COUNT,
                chroma_grid=(85,) * CHROMA_VALUE_COUNT,
                aspect_ratio_milli=1000,
                mean_luminance_q255=128,
                contrast_q255=64,
            )
            project.model.reset()
            unknown = project.model.observe(
                0, unknown_feature, action_source="keyboard",
            )
            self.assertEqual(unknown.status, "unknown")
            self.assertIsNone(unknown.confirmed_label)
            self.assertIsNone(unknown.action)

            project.model.reset()
            legacy = project.model.observe(0, features["menu"])
            self.assertEqual(legacy.status, "supported")
            self.assertIsNone(legacy.action)
        finally:
            for frame in frames.values():
                frame.close()


# Signature: OpenAI-Codex_ready_core_qa
