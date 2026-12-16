"""Bounded retained-scope analysis checks. OpenAI-Codex_source_code."""

from dataclasses import replace
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.learning import learning_package
from shadowplayer_worker.practice import visual_play
from shadowplayer_worker.learning.play_style import PlayStyle
from shadowplayer_worker.app.scope_preview import (
    ANALYSIS_SIZE,
    AnalysisSession,
    Target,
    fixed_crop,
    format_analysis,
    load_local_learning_package,
    preview_point,
)
from shadowplayer_worker.devices.window_geometry import MonitorGeometry, make_window_geometry

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = ImageDraw = None


@unittest.skipIf(Image is None, "Pixel checks require Pillow")
class ScopeAnalysisTests(unittest.TestCase):
    def image(self, signal=(110, 100), paddle=240):
        frame = Image.new("RGB", ANALYSIS_SIZE, "#08121e")
        draw = ImageDraw.Draw(frame)
        x, y = signal
        draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=visual_play.SIGNAL)
        draw.rectangle((paddle - 32, 268, paddle + 31, 278), fill=visual_play.PAD)
        return frame

    def analyze(self, frame, api=None, target=None, model=None, model_source=None,
                source_rect=(0, 0, 480, 300), source_size=(480, 300)):
        return AnalysisSession().analyze(
            frame, api, target, "Synthetic retained window", source_rect, source_size,
            model=model, model_source=model_source,
        )

    def test_fixed_crop_rejects_out_of_bounds_without_expanding(self):
        frame = Image.new("RGB", (960, 600), "black")
        crop = fixed_crop(frame, (480, 300))
        self.assertEqual(crop.size, ANALYSIS_SIZE)
        crop.close()
        for origin in ((481, 300), (480, 301), (-1, 0), (True, 0)):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                fixed_crop(frame, origin)
        frame.close()

    def test_preview_click_and_exact_offset_cover_thumbnail_rounding(self):
        self.assertEqual(preview_point((30, 30), (360, 360), (480, 537)), (40, 45))
        with self.assertRaises(ValueError):
            preview_point((360, 30), (360, 360), (480, 537))

    def test_analysis_receives_only_the_retained_crop_not_sentinels(self):
        source = Image.new("RGB", (960, 600), "#08121e")
        draw = ImageDraw.Draw(source)
        draw.ellipse((101, 91, 119, 109), fill=visual_play.SIGNAL)
        draw.rectangle((208, 268, 271, 278), fill=visual_play.PAD)
        # A second complete marker pair is outside the selected 480x300 scope.
        draw.ellipse((791, 91, 809, 109), fill=visual_play.SIGNAL)
        draw.rectangle((848, 268, 911, 278), fill=visual_play.PAD)
        crop = fixed_crop(source, (0, 0))
        with patch.object(visual_play, "observe", wraps=visual_play.observe) as observe:
            result = self.analyze(
                crop, source_rect=(0, 0, 480, 300), source_size=(960, 600),
            )
        self.assertEqual(observe.call_count, 1)
        self.assertEqual(observe.call_args.args[0].size, ANALYSIS_SIZE)
        self.assertEqual(result.visual_action, -1)
        self.assertIn("retained image only", format_analysis(result))
        crop.close()
        source.close()

    # OpenAI-Codex keeps the analysis fixture bound to the validated geometry contract.
    def test_invalid_dimensions_and_changed_window_discard_old_result(self):
        frame = self.image()
        session = AnalysisSession()
        result = session.analyze(
            frame, None, None, "Synthetic retained window", (0, 0, 480, 300), (480, 300),
        )
        self.assertIs(session.result, result)
        with self.assertRaisesRegex(ValueError, "exact 480x300"):
            session.analyze(
                Image.new("RGB", (481, 300)), None, None, "Synthetic retained window",
                (0, 0, 480, 300), (480, 300),
            )
        self.assertIsNone(session.result)

        bounds = (0, 0, 480, 300)
        geometry = make_window_geometry(
            (480, 300), (0, 0), (480, 300), 96, 1, bounds,
            (MonitorGeometry(1, bounds, True),),
        )
        target = Target(100, 101, 102, "Fixture", "TestWindow", (480, 300), geometry)
        api = Mock()
        api.identify.return_value = target
        session.analyze(
            frame, api, target, "Fixture window", (0, 0, 480, 300), (480, 300),
        )
        api.identify.return_value = replace(target, title="Changed")
        with self.assertRaisesRegex(ValueError, "Window changed"):
            session.analyze(
                frame, api, target, "Fixture window", (0, 0, 480, 300), (480, 300),
            )
        self.assertIsNone(session.result)
        api.render.assert_not_called()

        geometryless = replace(target, geometry=None)
        api.identify.return_value = geometryless
        with self.assertRaisesRegex(ValueError, "Window changed"):
            session.analyze(
                frame, api, geometryless, "Fixture window", (0, 0, 480, 300), (480, 300),
            )
        self.assertIsNone(session.result)
        api.render.assert_not_called()
        frame.close()

    def test_invalidation_during_analysis_rejects_late_result(self):
        frame = self.image()
        session = AnalysisSession()

        def invalidate_while_observing(_frame):
            session.invalidate()
            return 0, 100

        with patch.object(visual_play, "observe", side_effect=invalidate_while_observing):
            with self.assertRaisesRegex(ValueError, "changed during analysis"):
                session.analyze(
                    frame, None, None, "Synthetic retained window",
                    (0, 0, 480, 300), (480, 300),
                )
        self.assertIsNone(session.result)
        frame.close()

    def test_real_local_learning_package_prediction_and_provenance(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "local-demo.zip"
            policy = PlayStyle()
            for index in range(36):
                if index < 12:
                    dx, dy, action = 80, 100, 1
                elif index < 24:
                    dx, dy, action = -100, 100, -1
                else:
                    dx, dy, action = 0, 250, 0
                policy.record(index / 30, dx, dy, action)
            self.assertTrue(policy.train())
            learning_package.save_package(policy, path)
            loaded = load_local_learning_package(path)
            self.assertEqual(loaded.sample_count, 36)
            frame = self.image(signal=(320, 174))
            result = self.analyze(
                frame, model=loaded, model_source=str(path.resolve()),
            )
            self.assertEqual(result.model_action, 1)
            self.assertEqual(result.model_samples, 36)
            rendered = format_analysis(result)
            self.assertIn(str(path.resolve()), rendered)
            self.assertIn("36 samples", rendered)
            frame.close()

    def test_network_package_paths_are_rejected_before_loading(self):
        with self.assertRaisesRegex(ValueError, "local Signal Catch ZIP"):
            load_local_learning_package(r"\\server\share\model.zip")


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
