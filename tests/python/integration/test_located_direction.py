"""Offline frame-search to keyboard-suggestion acceptance. OpenAI-Codex_SourceCode05."""

from contextlib import closing
from dataclasses import replace
from pathlib import Path
from random import Random
import sys
import unittest

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app.scope_preview import (
    apply_exclusion_masks,
    keyboard_direction_suggestion_from_prediction,
)
from shadowplayer_worker.perception.visual_frame_search import search_visual_label
from shadowplayer_worker.teaching.visual_teaching import (
    VisualExample,
    VisualTeachingModel,
    extract_masked_region_feature,
)


_WIDTH, _HEIGHT = 1280, 720
_ICON_SIZE = 64
_ORIGIN = (192, 108, 256, 172)
_ANCHOR = (192 / _WIDTH, 108 / _HEIGHT, 256 / _WIDTH, 172 / _HEIGHT)
_MASKS = ()


def _warning_icon():
    image = Image.new("RGB", (_ICON_SIZE, _ICON_SIZE), (20, 20, 20))
    draw = ImageDraw.Draw(image)
    for box in ((13, 10, 51, 18), (10, 13, 18, 30), (46, 13, 54, 30),
                (13, 28, 51, 36), (10, 34, 18, 51), (46, 34, 54, 51),
                (13, 48, 51, 56)):
        draw.rectangle(box, fill=(220, 30, 30))
    return image


def _safe_icon():
    image = Image.new("RGB", (_ICON_SIZE, _ICON_SIZE), (20, 20, 20))
    draw = ImageDraw.Draw(image)
    draw.rectangle((10, 27, 54, 37), fill=(25, 90, 220))
    draw.rectangle((27, 10, 37, 54), fill=(25, 90, 220))
    return image


def _cluttered_background():
    frame = Image.new("RGB", (_WIDTH, _HEIGHT))
    draw = ImageDraw.Draw(frame)
    for x in range(_WIDTH):
        fraction = x / (_WIDTH - 1)
        color = tuple(round(low + (high - low) * fraction)
                      for low, high in zip((24, 32, 48), (136, 152, 168), strict=True))
        draw.line((x, 0, x, _HEIGHT - 1), fill=color)
    for y in range(0, _HEIGHT, 96):
        for x in range(0, _WIDTH, 96):
            draw.rectangle((x, y, x + 72, y + 72), outline=(12, 18, 26), width=2)
    for index, x in enumerate(range(12, _WIDTH, 160)):
        draw.rectangle((x, 10, x + 32 + (index % 4) * 16, 17), fill=(30, 210, 220))
    random = Random(119)
    for index in range(120):
        x, y = random.randrange(_WIDTH), random.randrange(_HEIGHT)
        size, gray = random.randint(20, 72), random.randint(20, 225)
        draw_shape = draw.ellipse if index % 2 == 0 else draw.rectangle
        draw_shape((x, y, x + size - 1, y + size - 1), fill=(gray, gray, gray))
    return frame


def _masked_frame(background, icon, position):
    with closing(background.copy()) as frame:
        frame.paste(icon, position)
        return apply_exclusion_masks(frame, _MASKS)


def _feature(masked_patch):
    return extract_masked_region_feature(masked_patch, mask_applied=True)


def _search(frame, model, label, area):
    return search_visual_label(
        frame, _MASKS, model, label, scope_current=True, original_region=_ORIGIN,
        search_region=area, budget_ms=2500,
    )


class LocatedDirectionTests(unittest.TestCase):
    def test_located_labels_only_suggest_a_current_supported_keyboard_direction(self):
        warning_position, safe_position = (860, 403), (328, 321)
        warning_area = (844, 387, 932, 475)
        # The blue cross touches the top and left of the selected area.
        safe_area = (328, 321, 416, 409)
        with (closing(_warning_icon()) as warning, closing(_safe_icon()) as safe,
              closing(_cluttered_background()) as background):
            warning_feature, safe_feature = _feature(warning), _feature(safe)
            labeled = (
                VisualExample(1, warning_feature, 1, "warning", 0, 1, None, _ANCHOR, "no_action"),
                VisualExample(2, warning_feature, 1, "warning", 50, 1, None, _ANCHOR, "no_action"),
                VisualExample(3, safe_feature, 2, "safe", 0, 2, None, _ANCHOR, "no_action"),
                VisualExample(4, safe_feature, 2, "safe", 50, 2, None, _ANCHOR, "no_action"),
            )
            rows = tuple(replace(row, input_source="keyboard", action=-1.0 if row.label_id == 1 else 1.0)
                         for row in labeled)
            archive = VisualTeachingModel.fit(rows).to_dict()
            model = VisualTeachingModel.from_dict(archive)
            self.assertEqual(model.examples, rows)

            contested = VisualTeachingModel.fit((
                *rows,
                replace(rows[2], example_id=5, segment_id=3, feature=warning_feature),
                replace(rows[3], example_id=6, segment_id=3, feature=warning_feature),
            ))
            with (closing(_masked_frame(background, warning, warning_position)) as warning_frame,
                  closing(_masked_frame(background, safe, safe_position)) as safe_frame):
                for frame, position, area, label, name, direction in (
                    (warning_frame, warning_position, warning_area, 1, "warning", -1),
                    (safe_frame, safe_position, safe_area, 2, "safe", 1),
                ):
                    with self.subTest(label=label):
                        result = _search(frame, model, label, area)
                        self.assertEqual(result.status, "supported", result.coverage.detail)
                        self.assertEqual(result.label_id, label)
                        self.assertEqual(result.coverage.search_region, area)
                        self.assertEqual((result.coverage.frame_width, result.coverage.frame_height),
                                         (_WIDTH, _HEIGHT))
                        self.assertEqual(result.coverage.planned_scales, 7)
                        self.assertEqual(result.coverage.completed_scales, 7)
                        self.assertIsNotNone(result.region)
                        left, top, right, bottom = result.region
                        self.assertTrue(area[0] <= left < right <= area[2] and area[1] <= top < bottom <= area[3])
                        x, y = position
                        expected = (x, y, x + _ICON_SIZE, y + _ICON_SIZE)
                        for actual, coordinate in zip(result.region, expected, strict=True):
                            self.assertLessEqual(abs(actual - coordinate), 2, result.region)

                        with closing(frame.crop(result.region)) as located_patch:
                            evidence = _feature(located_patch)
                        model.reset()
                        prediction = model.observe(0, evidence, action_source="keyboard")
                        self.assertEqual(
                            (prediction.status, prediction.label_id, prediction.confirmed_label,
                             prediction.action_source, prediction.action_reason, prediction.action),
                            ("supported", label, name, "keyboard", "supported", float(direction)),
                        )
                        self.assertEqual(prediction.action_support_count, 2)
                        token = object()
                        suggestion = keyboard_direction_suggestion_from_prediction(
                            prediction, token, token, "keyboard",
                        )
                        self.assertIsNotNone(suggestion)
                        self.assertEqual(
                            (suggestion.action, suggestion.action_source,
                             suggestion.action_reason, suggestion.action_support_count),
                            (direction, "keyboard", "supported", 2),
                        )
                        self.assertIs(suggestion.token, token)
                        self.assertIsNone(keyboard_direction_suggestion_from_prediction(
                            prediction, token, object(), "keyboard",
                        ))
                        self.assertIsNone(keyboard_direction_suggestion_from_prediction(
                            prediction, token, token, "mouse",
                        ))
                        mouse = model.observe(1, evidence, action_source="mouse")
                        self.assertEqual((mouse.status, mouse.label_id, mouse.action_reason),
                                         ("supported", label, "insufficient_source_support"))
                        self.assertIsNone(mouse.action)
                        self.assertIsNone(keyboard_direction_suggestion_from_prediction(
                            mouse, token, token, "keyboard",
                        ))

                        if label == 1:
                            label_conflict = contested.observe(0, evidence, action_source="keyboard")
                            self.assertEqual(
                                (label_conflict.status, label_conflict.label_id,
                                 label_conflict.action, label_conflict.action_reason),
                                ("conflict", None, None, "label_conflict"),
                            )
                            self.assertIsNone(keyboard_direction_suggestion_from_prediction(
                                label_conflict, token, token, "keyboard",
                            ))
                            opposed = VisualTeachingModel.fit((
                                rows[0], replace(rows[1], action=1.0), *rows[2:],
                            ))
                            conflict = opposed.observe(0, evidence, action_source="keyboard")
                            self.assertEqual((conflict.status, conflict.label_id, conflict.action_reason),
                                             ("supported", 1, "conflicting_action_directions"))
                            self.assertIsNone(conflict.action)
                            self.assertIsNone(keyboard_direction_suggestion_from_prediction(
                                conflict, token, token, "keyboard",
                            ))

                wrong_label = _search(safe_frame, model, 1, safe_area)
                self.assertIn(wrong_label.status, ("unknown", "conflict"))
                self.assertIsNone(wrong_label.region)
                self.assertIsNone(wrong_label.label_id)

                contested_result = _search(warning_frame, contested, 1, (856, 399, 928, 471))
                self.assertEqual(contested_result.status, "conflict", contested_result.coverage.detail)
                self.assertIsNone(contested_result.region)
                self.assertIsNone(contested_result.label_id)

            self.assertEqual(model.to_dict(), archive)


if __name__ == "__main__":
    unittest.main()
