"""Offline synthetic checks for bounded local image summaries. OpenAI-Codex_beta_reading. OpenAI-Codex."""

from contextlib import ExitStack, closing
from dataclasses import FrozenInstanceError, fields
from io import BytesIO
from pathlib import Path
import random
import sys
from types import SimpleNamespace
import unittest

_REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPOSITORY_ROOT / "src" / "python"))
# OpenAI-Codex

from shadowplayer_worker.perception.scope_reading import (
    FrameSummary,
    MAX_IMAGE_BYTES,
    NumericConflict,
    PreparedImage,
    RegionChange,
    SCENE_KINDS,
    ScopeMaskIntersectionError,
    ScopeReadingVerification,
    prepare_masked_png,
    review_scope_reading_scene,
    summarize_frame_changes,
    verify_scope_reading,
    verify_signal_review_evidence,
)

try:
    from PIL import Image, PngImagePlugin
except ImportError:
    Image = PngImagePlugin = None


def _legacy_visible_rgb(image, masks):
    """Independent pixel-copy, black-mask and black-background reference."""
    with ExitStack() as owned:
        source = owned.enter_context(closing(image.copy()))
        rgba = owned.enter_context(closing(source.convert("RGBA")))
        pixels = bytearray(rgba.tobytes())
        for offset in range(0, len(pixels), 4):
            if pixels[offset + 3] == 0:
                pixels[offset:offset + 3] = b"\x00\x00\x00"
        clean = owned.enter_context(closing(Image.frombytes("RGBA", rgba.size, bytes(pixels))))
        for box in masks:
            clean.paste((0, 0, 0, 255), box)
        black = owned.enter_context(closing(Image.new("RGBA", rgba.size, (0, 0, 0, 255))))
        composite = owned.enter_context(closing(Image.alpha_composite(black, clean)))
        return composite.convert("RGB")


def _legacy_summary_from_rgb(before, after, masks, rows, columns, threshold):
    """Compute the old cell statistics directly from synthetic RGB pixels."""
    width, height = before.size
    positions = [(x, y) for y in range(height) for x in range(width)]
    visible = bytes(
        0 if any(x0 <= x < x1 and y0 <= y < y1 for x0, y0, x1, y1 in masks) else 255
        for x, y in positions
    )
    delta = bytes(
        max(abs(a - b) for a, b in zip(before.getpixel(pos), after.getpixel(pos)))
        for pos in positions
    )
    visible_count = visible.count(255)
    if not visible_count:
        raise ValueError("The compared frame is fully masked")
    rows, columns = min(rows, height), min(columns, width)
    regions, changed_total, intensity_total = [], 0, 0.0
    for row in range(rows):
        y0, y1 = row * height // rows, (row + 1) * height // rows
        for column in range(columns):
            x0, x1 = column * width // columns, (column + 1) * width // columns
            values = [
                delta[y * width + x] for y in range(y0, y1) for x in range(x0, x1)
                if visible[y * width + x] == 255
            ]
            if not values:
                continue
            changed = sum(value > threshold for value in values)
            mean = (sum(values) / len(values)) / 255.0
            intensity_total += mean * len(values)
            if changed:
                changed_total += changed
                regions.append(RegionChange(
                    row, column, x0, y0, x1, y1, changed / len(values), mean,
                    changed, len(values),
                ))
    return (
        FrameSummary(width, height, True, rows, columns, changed_total / visible_count,
                     intensity_total / visible_count, tuple(regions), visible_count,
                     changed_total, width * height - visible_count, threshold),
        delta, visible,
    )


@unittest.skipIf(Image is None, "Pixel checks require Pillow")
class ScopeReadingTests(unittest.TestCase):
    def prepare(self, image, **kwargs):
        return prepare_masked_png(image, mask_applied=True, **kwargs)

    @staticmethod
    def text(text, bounds=(.1, .1, .2, .2), confidence=.9, value=None):
        return SimpleNamespace(
            text=text, language="en", confidence=confidence, bounds=bounds, value=value,
        )

    @staticmethod
    def event(name="status", meaning="visible status", bounds=(.1, .1, .2, .2),
              confidence=.9, order=0, scene_kind="unknown"):
        return SimpleNamespace(
            name=name, meaning=meaning, confidence=confidence, bounds=bounds, order=order,
            scene_kind=scene_kind,
        )

    def test_signal_evidence_requires_two_unique_located_visible_roles(self):
        # OpenAI-Codex
        signal = (100, 100, 108, 108)
        paddle = (200, 220, 264, 232)

        def event(name, box, order, confidence=.9):
            x0, y0, x1, y1 = box
            return self.event(name, bounds=(x0 / 480, y0 / 300,
                                            (x1 - x0) / 480, (y1 - y0) / 300),
                              order=order, confidence=confidence)

        def verify(events, text=(), masks=()):
            return verify_signal_review_evidence(
                text, events, signal_box=signal, paddle_box=paddle,
                source_size=(480, 300), png_size=(480, 300), masks=masks,
            )

        signal_event = event("signal", (98, 98, 110, 110), 0)
        paddle_event = event("paddle", (198, 218, 266, 234), 1)
        valid = verify((signal_event, paddle_event))
        self.assertTrue(valid.sufficient)
        self.assertTrue(valid.signal_located and valid.paddle_located)
        self.assertFalse(verify((), (self.text("Score"),)).sufficient)
        cases = (
            (signal_event,),
            (event("signal", paddle, 0), event("paddle", signal, 1)),
            (event("signal", (0, 0, 480, 300), 0), paddle_event),
            (event("signal", (98, 98, 110, 110), 0, .749), paddle_event),
            (signal_event, event("signal", signal, 1), event("paddle", paddle, 2)),
            (signal_event, paddle_event, event("other", (10, 10, 20, 20), 2)),
            (event("Signal", signal, 0), paddle_event),
            (event("signal", (98, 101, 108, 107), 0), paddle_event),
        )
        for events in cases:
            with self.subTest(events=events):
                self.assertFalse(verify(events).sufficient)
        self.assertTrue(verify((event("signal", (98, 101, 110, 107), 0),
                                paddle_event)).sufficient)
        with self.assertRaises(ScopeMaskIntersectionError):
            verify((signal_event, paddle_event), masks=((100, 100, 101, 101),))
        with self.assertRaises(ValueError):
            verify_signal_review_evidence((), (), signal_box=signal, paddle_box=paddle,
                                         source_size=(480, 300), png_size=(240, 150))
        with self.assertRaises(ValueError):
            verify_signal_review_evidence((), (), signal_box=(False, 0, 1, 1),
                                         paddle_box=paddle, source_size=(480, 300),
                                         png_size=(480, 300))

    def test_empty_masks_preserve_the_unmasked_png_payload(self):
        image = Image.new("RGB", (11, 7), "#123456")
        implicit = self.prepare(image)
        explicit = self.prepare(image, masks=())
        self.assertEqual(explicit, implicit)
        image.close()

    def test_masks_are_applied_before_resize_and_reprojected_after_resize(self):
        image = Image.new("RGB", (128, 80), "white")
        rng = random.Random(20261214)
        image.putdata([
            (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(128 * 80)
        ])
        image.paste("red", (32, 16, 96, 64))
        original = image.tobytes()
        prepared = self.prepare(image, masks=((32, 16, 96, 64),), max_bytes=2048)
        self.assertTrue(prepared.resized)
        self.assertLessEqual(len(prepared.png_bytes), 2048)
        self.assertEqual(image.tobytes(), original)
        with Image.open(BytesIO(prepared.png_bytes)) as output:
            x0 = 32 * output.width // 128
            y0 = 16 * output.height // 80
            x1 = (96 * output.width + 127) // 128
            y1 = (64 * output.height + 79) // 80
            for y in range(y0, y1):
                for x in range(x0, x1):
                    self.assertEqual(output.getpixel((x, y)), (0, 0, 0, 255))
            self.assertNotEqual(output.getpixel((0, 0)), (0, 0, 0, 255))
        image.close()

    def test_rejects_invalid_fully_masked_and_resize_fully_masked_regions(self):
        image = Image.new("RGB", (8, 5), "white")
        for mask in ((0, 0, 0, 1), (-1, 0, 2, 2), (0, 0, 9, 5), (False, 0, 1, 1)):
            with self.subTest(mask=mask), self.assertRaises(ValueError):
                self.prepare(image, masks=(mask,))
        with self.assertRaisesRegex(ValueError, "fully masked"):
            self.prepare(image, masks=((0, 0, 8, 5),))
        image.close()

        noisy = Image.new("RGB", (128, 128))
        rng = random.Random(12)
        noisy.putdata([
            (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(128 * 128)
        ])
        with self.assertRaisesRegex(ValueError, "fully masked"):
            self.prepare(noisy, masks=((0, 0, 127, 128),), max_bytes=128)
        noisy.close()

    def test_scope_boxes_project_to_both_sizes_and_use_half_open_outer_rounding(self):
        row = self.text("Score", bounds=(.1, .2, .2, .1), value=0)
        result = verify_scope_reading(
            (row,), (), source_size=(480, 300), png_size=(240, 150),
            masks=((144, 60, 160, 90),),
        )
        observation = result.observations[0]
        self.assertEqual(observation.source_box, (48, 60, 144, 90))
        self.assertEqual(observation.png_box, (24, 30, 72, 45))
        self.assertTrue(observation.adoptable)
        self.assertTrue(result.evidence_sufficient)

        subpixel_overlap = self.text("Score", bounds=(.1, .2, .2003125, .1))
        with self.assertRaises(ScopeMaskIntersectionError) as raised:
            verify_scope_reading(
                (subpixel_overlap,), (), source_size=(480, 300), png_size=(240, 150),
                masks=((144, 60, 160, 90),),
            )
        self.assertNotIn("Score", str(raised.exception))

    def test_scope_union_areas_account_for_overlapping_masks_and_observations(self):
        rows = (self.text("A", bounds=(.5, .5, .2, .2), value=0),)
        events = (self.event(bounds=(.6, .5, .2, .2)),)
        result = verify_scope_reading(
            rows, events, source_size=(10, 10), png_size=(5, 5),
            masks=((0, 0, 2, 2), (1, 1, 3, 3)),
        )
        self.assertEqual(result.mask_union_area_px, 7)
        self.assertEqual(result.visible_area_px, 93)
        self.assertEqual(result.observation_union_area_px, 6)
        self.assertEqual(result.unobserved_visible_area_px, 87)
        self.assertEqual(result.png_mask_union_area_px, 4)
        self.assertEqual(result.png_visible_area_px, 21)
        self.assertEqual(result.png_observation_union_area_px, 4)
        self.assertEqual(result.png_unobserved_visible_area_px, 17)
        self.assertEqual(tuple(item.kind for item in result.observations), ("text", "event"))
        with self.assertRaises(FrozenInstanceError):
            result.evidence_sufficient = False
        self.assertIsInstance(result, ScopeReadingVerification)

    def test_mask_intersection_in_any_resolution_rejects_the_entire_reply(self):
        rows = (self.text("Visible", bounds=(.1, .1, .3, .3)),)
        with self.assertRaises(ScopeMaskIntersectionError):
            verify_scope_reading(
                rows, (), source_size=(10, 10), png_size=(5, 5),
                masks=((2, 2, 3, 3),),
            )
        with self.assertRaisesRegex(ValueError, "fully masked"):
            verify_scope_reading(
                (), (), source_size=(4, 4), png_size=(1, 1),
                masks=((0, 0, 1, 4), (1, 0, 4, 4)),
            )

    def test_confidence_blank_content_and_zero_are_handled_explicitly(self):
        rows = (
            self.text("0", confidence=.75, value=0),
            self.text("\u200b", confidence=.99),
            self.text("Low", confidence=.749),
        )
        events = (self.event(name="\u200b", meaning="status", order=0),)
        result = verify_scope_reading(
            rows, events, source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(result.evidence_threshold, .75)
        self.assertTrue(result.observations[0].adoptable)
        self.assertIn("blank-content", result.observations[1].reasons)
        self.assertIn("low-confidence", result.observations[2].reasons)
        self.assertIn("blank-content", result.observations[3].reasons)
        self.assertTrue(result.evidence_sufficient)

        only_low = verify_scope_reading(
            (self.text("Low", confidence=.74),), (),
            source_size=(20, 20), png_size=(20, 20),
        )
        self.assertFalse(only_low.evidence_sufficient)

        invisible_values = (
            "\ufe0f", "\u034f", "\u2800", "\u3164", "\u115f", "\u1160", "\u17b4",
        )
        for invisible in invisible_values:
            with self.subTest(invisible=ord(invisible)):
                only_invisible = verify_scope_reading(
                    (self.text(invisible, confidence=.99),), (),
                    source_size=(20, 20), png_size=(20, 20),
                )
                self.assertFalse(only_invisible.observations[0].adoptable)
                self.assertIn("blank-content", only_invisible.observations[0].reasons)
                self.assertFalse(only_invisible.evidence_sufficient)

        visible_sequences = ("❤️", "Cafe\u0301", "繁體中文", "ภาษาไทย", "हिन्दी")
        for visible in visible_sequences:
            with self.subTest(visible=visible):
                result = verify_scope_reading(
                    (self.text(visible, confidence=.99),), (),
                    source_size=(20, 20), png_size=(20, 20),
                )
                self.assertTrue(result.observations[0].adoptable)

    def test_numeric_conflicts_require_same_normalized_field_and_near_same_position(self):
        same_bounds = (.1, .1, .2, .2)
        rows = (
            self.text("Score", bounds=same_bounds, value=12),
            self.text(" score ", bounds=same_bounds, value=12.0),
            self.text("SCORE", bounds=same_bounds, value="12"),
            self.text("Score", bounds=same_bounds, value=13),
            self.text("Lives", bounds=same_bounds, value=1),
        )
        result = verify_scope_reading(
            rows, (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(
            {(item.first_text_index, item.second_text_index) for item in result.conflicts},
            {(0, 3), (1, 3), (2, 3)},
        )
        self.assertFalse(result.evidence_sufficient)
        self.assertFalse(result.observations[0].adoptable)
        self.assertTrue(result.observations[4].adoptable)

        huge = verify_scope_reading(
            (
                self.text("Count", bounds=same_bounds, value=9007199254740993),
                self.text("count", bounds=same_bounds, value=9007199254740992),
            ), (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(len(huge.conflicts), 1)

        slight_overlap = verify_scope_reading(
            (
                self.text("Score", bounds=(.1, .1, .2, .2), value=12),
                self.text("score", bounds=(.12, .1, .2, .2), value=13),
            ), (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(slight_overlap.conflicts, ())

        normalized_labels = verify_scope_reading(
            (
                self.text("SCORE\tNOW", bounds=same_bounds, value=1),
                self.text("score now", bounds=same_bounds, value=2),
                self.text("Cafe\u0301", bounds=same_bounds, value=3),
                self.text("CAFÉ", bounds=same_bounds, value=4),
                self.text("SCOR\u200bE NOW", bounds=same_bounds, value=5),
                self.text("SCORE NOW", bounds=same_bounds, value=6),
            ), (), source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(
            {(item.first_text_index, item.second_text_index)
             for item in normalized_labels.conflicts},
            {(0, 1), (0, 4), (0, 5), (1, 4), (1, 5), (2, 3), (4, 5)},
        )

    def test_embedded_numeric_conflicts_are_conservative_and_unit_aware(self):
        same_bounds = (.1, .1, .2, .2)

        def result(*rows):
            return verify_scope_reading(
                tuple(self.text(label, bounds=same_bounds, value=value)
                      for label, value in rows), (),
                source_size=(100, 100), png_size=(100, 100),
            )

        cases = (
            (("Score 12", None), ("Score 13", None), True),
            (("血量：８０", None), ("血量:７９", None), True),
            (("Score 50%", None), ("Score 51%", None), True),
            (("Score −12", None), ("Score 12", None), True),
            (("Score 12", None), ("Score", 13), True),
            (("Score 12", None), ("Score", 12.0), False),
            (("Score ＋12", None), ("Score 12", None), False),
            (("Score 12%", None), ("Score 12", None), False),
            (("Score 12", None), ("Health 13", None), False),
            (("Player 1", 42), ("Player 1", 43), True),
            (("Player 1", 42), ("Player 2", 42), False),
            (("Player 1", 42), ("Player 2", 43), False),
            (("Player", 1), ("Player1", 2), True),
            (("Player", 1), ("Player1", 1), False),
            (("Player", 1), ("Player1", "2%"), False),
            (("Player 1", 1), ("Player 1", 1), False),
            (("丟失：2", 2),),
            (("HP (%)", 50), ("HP", .5), False),
            (("Score 12 / 13", None), ("Score 14", None), False),
        )
        for case in cases:
            expected = case[-1] if type(case[-1]) is bool else False
            input_rows = case[:-1] if type(case[-1]) is bool else case
            with self.subTest(rows=input_rows):
                verified = result(*input_rows)
                self.assertEqual(bool(verified.conflicts), expected)
                if verified.conflicts:
                    self.assertFalse(verified.evidence_sufficient)

        player_conflict = result(("Player 1", 42), ("Player 1", 43))
        self.assertEqual(
            [(item.first_text_index, item.second_text_index)
             for item in player_conflict.conflicts],
            [(0, 1)],
        )
        lap_conflict = result(("Lap 1 time", 42), ("Lap 1 time", 43))
        self.assertEqual(
            [(item.first_text_index, item.second_text_index)
             for item in lap_conflict.conflicts],
            [(0, 1)],
        )
        player_score_conflict = result(
            ("Player 1 Score", 42), ("Player 1 Score", 43),
        )
        self.assertEqual(len(player_score_conflict.conflicts), 1)
        different_player_fields = result(
            ("Player 1 Score", 42), ("Player 2 Score", 42),
        )
        self.assertEqual(different_player_fields.conflicts, ())
        self_confirmed_embedded = result(
            ("Score 12", 12), ("Score 13", 13),
        )
        self.assertEqual(len(self_confirmed_embedded.conflicts), 1)
        matching_label_and_numeric_identifier = result(
            ("Player 1", 1), ("Player 1", 2),
        )
        self.assertEqual(
            [(item.first_text_index, item.second_text_index)
             for item in matching_label_and_numeric_identifier.conflicts],
            [(0, 1)],
        )
        different_level_labels = result(("Level 2", 42), ("Level 3", 42))
        self.assertEqual(different_level_labels.conflicts, ())
        explicit_mismatch = result(("Score: 12", 13))
        self.assertEqual(
            [(item.first_text_index, item.second_text_index)
             for item in explicit_mismatch.conflicts],
            [(0, 0)],
        )

    # OpenAI-Codex_SourceCode03
    def test_numeric_conflict_uses_the_sent_png_when_source_boxes_differ(self):
        first_bounds = (.2, .1, .0155, .021)
        second_bounds = (.2005, .101, .0155, .021)
        dimensions = {"source_size": (2000, 1000), "png_size": (1000, 500)}
        first = self.text("Score: 10", value=10, bounds=first_bounds)
        for label, value, expected in (
            ("Ｓｃｏｒｅ: 11", 11, (NumericConflict(0, 1),)),
            ("Ｓｃｏｒｅ: 10", 10, ()),
            ("Lives: 11", 11, ()),
            ("Score1: 11", 11, ()),
        ):
            with self.subTest(label=label):
                second = self.text(label, value=value, bounds=second_bounds)
                verification = verify_scope_reading((first, second), (), **dimensions)
                left, right = verification.observations
                self.assertEqual(left.source_box, (400, 100, 431, 121))
                self.assertEqual(right.source_box, (401, 101, 432, 122))
                self.assertEqual(left.png_box, (200, 50, 216, 61))
                self.assertEqual(right.png_box, left.png_box)
                self.assertEqual(verification.conflicts, expected)
                self.assertEqual(verification.evidence_sufficient, not expected)
                for observation in (left, right):
                    self.assertEqual(observation.adoptable, not expected)
                    self.assertEqual(observation.reasons, ("numeric-conflict",) if expected else ())

        separate = verify_scope_reading(
            (first, self.text("Ｓｃｏｒｅ: 11", value=11, bounds=second_bounds)), (),
            source_size=(2000, 1000), png_size=(2000, 1000),
        )
        self.assertEqual(separate.conflicts, ())

        distinct_word_boundaries = verify_scope_reading(
            (self.text("AB C: 10", value=10, bounds=first_bounds),
             self.text("A BC: 11", value=11, bounds=second_bounds)), (), **dimensions,
        )
        self.assertEqual(distinct_word_boundaries.conflicts, ())
        self.assertTrue(all(row.adoptable for row in distinct_word_boundaries.observations))

    def test_single_row_marks_only_explicitly_incompatible_units(self):
        for label, value, expected in (
            ("Health: 80%", "80 ms", (NumericConflict(0, 0),)),
            ("Health (%)", "80 ms", (NumericConflict(0, 0),)),
            ("Health 80%", "80 ms", (NumericConflict(0, 0),)),
            ("Delay: 0 ms", "0 milliseconds", ()),
            ("Delay: 1 s", "1000 ms", ()),
            ("Health: 0%", 0, ()),
            ("Health", "80 ms", ()),
            ("Health: 80% / 90%", "80 ms", ()),
            ("Health: unknown", "80 ms", ()),
            ("Health: 80 mystery", "80 ms", ()),
        ):
            with self.subTest(label=label, value=value):
                result = verify_scope_reading(
                    (self.text(label, value=value),), (),
                    source_size=(100, 100), png_size=(100, 100),
                )
                self.assertEqual(result.conflicts, expected)
                self.assertEqual(result.observations[0].adoptable, not expected)
                self.assertEqual(result.observations[0].reasons, ("numeric-conflict",) if expected else ())

    def test_invalid_scope_shapes_fail_without_echoing_response_text(self):
        secret = "synthetic-private-text"
        with self.assertRaises(ValueError) as raised:
            verify_scope_reading(
                (self.text(secret, bounds=(.9, .9, .2, .2)),), (),
                source_size=(10, 10), png_size=(10, 10),
            )
        self.assertNotIn(secret, str(raised.exception))
        with self.assertRaises(ValueError):
            verify_scope_reading((), (), source_size=(0, 10), png_size=(10, 10))
        with self.assertRaises(ValueError):
            verify_scope_reading((), (), source_size=(10, 10), png_size=(10, 10),
                                 masks=((0, 0, 2, 2),) * 65)

    def test_png_preparation_requires_mask_attestation(self):
        image = Image.new("RGB", (4, 3), "#123456")
        with self.assertRaises(PermissionError):
            prepare_masked_png(image, mask_applied=False)
        prepared = self.prepare(image)
        self.assertLessEqual(len(prepared.png_bytes), MAX_IMAGE_BYTES)
        image.close()

    def test_rejects_missing_and_zero_dimension_images(self):
        with self.assertRaisesRegex(ValueError, "image frame"):
            self.prepare(None)
        empty = Image.new("RGB", (1, 1))
        empty._size = (0, 0)
        with self.assertRaisesRegex(ValueError, "non-zero"):
            self.prepare(empty)
        empty.close()

    def test_rejects_dimension_and_pixel_limits(self):
        image = Image.new("RGB", (4, 2), "black")
        with self.assertRaisesRegex(ValueError, "maximum dimension"):
            self.prepare(image, max_dimension=3)
        with self.assertRaisesRegex(ValueError, "maximum pixel count"):
            self.prepare(image, max_pixels=7)
        image.close()

    def test_png_payload_is_bounded_and_downscaled_without_stretching(self):
        image = Image.new("RGB", (128, 80))
        rng = random.Random(20261213)
        image.putdata([
            (rng.randrange(256), rng.randrange(256), rng.randrange(256))
            for _ in range(128 * 80)
        ])
        original = image.tobytes()
        prepared = self.prepare(image, max_bytes=2048)
        self.assertLessEqual(len(prepared.png_bytes), 2048)
        self.assertTrue(prepared.resized)
        self.assertEqual((prepared.source_width, prepared.source_height), (128, 80))
        self.assertAlmostEqual(prepared.width / prepared.height, 128 / 80, delta=.02)
        self.assertEqual(image.tobytes(), original)
        image.close()

    def test_rejects_png_budget_smaller_than_minimum_encoding(self):
        image = Image.new("RGB", (1, 1), "black")
        with self.assertRaisesRegex(ValueError, "cannot fit"):
            self.prepare(image, max_bytes=1)
        image.close()

    def test_png_strips_metadata_and_transparent_hidden_rgb(self):
        source = Image.new("RGBA", (3, 2), (10, 20, 30, 255))
        source.putpixel((0, 0), (255, 1, 200, 0))
        exif = Image.Exif()
        exif[270] = "synthetic private description"
        info = PngImagePlugin.PngInfo()
        info.add_text("Comment", "synthetic private text")
        encoded = BytesIO()
        source.save(
            encoded, format="PNG", exif=exif, icc_profile=b"synthetic-profile",
            pnginfo=info,
        )
        opened = Image.open(BytesIO(encoded.getvalue()))
        self.assertTrue({"exif", "icc_profile", "Comment"}.issubset(opened.info))
        prepared = self.prepare(opened)
        sanitized = Image.open(BytesIO(prepared.png_bytes))
        self.assertEqual(sanitized.info, {})
        self.assertEqual(sanitized.getexif(), {})
        self.assertEqual(sanitized.getpixel((0, 0)), (0, 0, 0, 0))
        sanitized.close()
        opened.close()
        source.close()

    def test_first_frame_is_unbaselined_not_reported_as_static(self):
        frame = Image.new("RGB", (13, 7), "white")
        summary = summarize_frame_changes(None, frame)
        self.assertEqual(
            summary,
            FrameSummary(13, 7, False, 7, 8, None, None, (), 91, None, 0, 12),
        )
        frame.close()

    def test_rejects_changed_dimensions_between_frames(self):
        before = Image.new("RGB", (8, 6), "black")
        after = Image.new("RGB", (9, 6), "black")
        with self.assertRaisesRegex(ValueError, "dimensions must match"):
            summarize_frame_changes(before, after)
        before.close()
        after.close()

    @staticmethod
    def _summary_pair(owned, case):
        size = (9, 7)
        mode = "P" if case.startswith("P-") else "RGB" if case == "RGB-tRNS" else case
        before = owned.enter_context(closing(Image.new(mode, size)))
        after = owned.enter_context(closing(Image.new(mode, size)))
        alpha = (0, 1, 127, 128, 254, 255)
        steps = (11, 12, 13, 0, 254, 255)
        if mode == "P":
            palette = [value for i in range(256) for value in (i, i * 37 % 256, i * 73 % 256)]
            for image in (before, after):
                image.putpalette(palette)
                image.info["transparency"] = 0 if case == "P-index" else bytes(alpha)
        if case == "RGB-tRNS":
            before.info["transparency"] = after.info["transparency"] = (0, 0, 0)
        for i in range(size[0] * size[1]):
            point = (i % size[0], i // size[0])
            value, step = i * 13 % 220, steps[i % len(steps)]
            other = (value + step) % 256
            if mode == "P":
                first, second = i % 6, (i + 1) % 6
            elif mode == "L":
                first, second = value, other
            elif mode == "LA":
                first, second = (value, alpha[i % 6]), (other, alpha[(i + 2) % 6])
            else:
                first, second = (value, value * 3 % 256, value * 7 % 256), (
                    other, value * 3 % 256, value * 7 % 256,
                )
                if mode == "RGBA":
                    first += (alpha[i % 6],)
                    second += (alpha[(i + 2) % 6],)
            before.putpixel(point, first)
            after.putpixel(point, second)
        exif = Image.Exif()
        exif[0x010E] = "synthetic-exif-sentinel"
        for image in (before, after):
            image.info["exif"] = exif.tobytes()
            image.info["comment"] = "synthetic-metadata-sentinel"
            image.info["icc_profile"] = b"synthetic-profile-sentinel"
        return before, after

    def test_summary_rgb_without_metadata_uses_independent_direct_copy(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import scope_reading

        # OpenAI-Codex_SourceCode05: compare the opaque path with the independent oracle.
        masks_to_check = ((), ((0, 0, 2, 2), (1, 1, 4, 3), (8, 0, 9, 6)))
        steps = (0, 1, 11, 12, 13, 254, 255)
        with ExitStack() as owned:
            before = owned.enter_context(closing(Image.new("RGB", (9, 7), "black")))
            after = owned.enter_context(closing(Image.new("RGB", (9, 7))))
            after.putdata([(value, value // 2, 0)
                           for value in (steps[i % len(steps)] for i in range(63))])
            snapshots = tuple((image.tobytes(), dict(image.info)) for image in (before, after))
            self.assertIs(type(before), Image.Image)
            self.assertIs(type(after), Image.Image)
            self.assertEqual((before.info, after.info), ({}, {}))

            for masks in masks_to_check:
                with self.subTest(masks=masks), ExitStack() as images:
                    old = [images.enter_context(closing(_legacy_visible_rgb(image, masks)))
                           for image in (before, after)]
                    with patch.object(Image.Image, "convert",
                                      side_effect=AssertionError("unexpected RGB conversion")):
                        actual = [images.enter_context(
                            closing(scope_reading._summary_visible_rgb(image, masks)))
                            for image in (before, after)]
                    for result, reference, source in zip(actual, old, (before, after)):
                        self.assertIsNot(result, source)
                        self.assertEqual(result.mode, "RGB")
                        self.assertEqual(result.info, {})
                        self.assertEqual(result.tobytes(), reference.tobytes())

                    with (patch.object(scope_reading.frame_grid_native, "native_available",
                                       return_value=False),
                          patch.object(scope_reading.frame_grid_native, "grid_counts") as bridge):
                        for threshold in (0, 1, 12, 254):
                            expected, _, _ = _legacy_summary_from_rgb(*old, masks, 3, 4, threshold)
                            self.assertEqual(summarize_frame_changes(
                                before, after, grid_rows=3, grid_columns=4,
                                threshold=threshold, masks=masks,
                            ), expected)
                        bridge.assert_not_called()

                    original_pixel = after.getpixel((8, 6))
                    actual[1].putpixel((8, 6), (9, 8, 7))
                    self.assertEqual(after.getpixel((8, 6)), original_pixel)
                    after.putpixel((8, 6), (1, 2, 3))
                    self.assertEqual(actual[1].getpixel((8, 6)), (9, 8, 7))
                    after.putpixel((8, 6), original_pixel)

            with ExitStack() as images:
                mixed = images.enter_context(closing(after.convert("RGBA")))
                for x, alpha in enumerate((0, 1, 127, 128, 254, 255)):
                    mixed.putpixel((x, 0), (255, 100, 50, alpha))
                masks = masks_to_check[1]
                old = [images.enter_context(closing(_legacy_visible_rgb(image, masks)))
                       for image in (before, mixed)]
                with patch.object(scope_reading.frame_grid_native, "native_available",
                                  return_value=False):
                    for threshold in (0, 1, 12, 254):
                        expected, _, _ = _legacy_summary_from_rgb(*old, masks, 3, 4, threshold)
                        self.assertEqual(summarize_frame_changes(
                            before, mixed, grid_rows=3, grid_columns=4,
                            threshold=threshold, masks=masks,
                        ), expected)
            self.assertEqual(tuple((image.tobytes(), dict(image.info))
                                   for image in (before, after)), snapshots)

    def test_summary_other_image_types_and_metadata_keep_compositing(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import scope_reading

        class SyntheticInfo(dict):
            pass

        with ExitStack() as owned:
            rgb = owned.enter_context(closing(Image.new("RGB", (9, 7), (0, 0, 0))))
            keyed = owned.enter_context(closing(rgb.copy()))
            keyed.info["transparency"] = (0, 0, 0)
            annotated = owned.enter_context(closing(rgb.copy()))
            annotated.info["comment"] = "synthetic-metadata-sentinel"
            custom_info = owned.enter_context(closing(rgb.copy()))
            custom_info.info = SyntheticInfo()
            palette = owned.enter_context(closing(Image.new("P", (9, 7), 1)))
            palette.putpalette([0, 0, 0, 240, 80, 20] + [0, 0, 0] * 254)
            palette_alpha = owned.enter_context(closing(palette.convert("PA")))
            palette_alpha.putpixel((1, 1), (1, 127))
            stream = owned.enter_context(BytesIO())
            rgb.save(stream, format="PNG")
            stream.seek(0)
            decoded = owned.enter_context(closing(Image.open(stream)))
            decoded.load()
            decoded.info.clear()
            self.assertIsNot(type(decoded), Image.Image)
            for image in (keyed, annotated, custom_info, palette, palette_alpha, decoded):
                with self.subTest(mode=image.mode, image_type=type(image).__name__), ExitStack() as images:
                    snapshot = image.tobytes(), dict(image.info), image.getpalette()
                    masks = ((0, 0, 2, 2), (1, 1, 4, 3), (8, 4, 9, 7))
                    expected = images.enter_context(closing(_legacy_visible_rgb(image, masks)))
                    with patch.object(scope_reading, "_summary_composited_rgb",
                                      wraps=scope_reading._summary_composited_rgb) as legacy:
                        actual = images.enter_context(
                            closing(scope_reading._summary_visible_rgb(image, masks)))
                        legacy.assert_called_once_with(image, masks)
                    self.assertEqual(actual.mode, "RGB")
                    self.assertEqual(actual.info, {})
                    self.assertEqual(actual.tobytes(), expected.tobytes())
                    self.assertEqual((image.tobytes(), dict(image.info), image.getpalette()), snapshot)

    def test_summary_rgb_copy_is_closed_on_mask_failure(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import scope_reading

        with closing(Image.new("RGB", (9, 7), (90, 80, 70))) as image:
            original = image.tobytes()
            copy = Image.Image.copy
            temporaries = []

            def track_copy(source):
                result = copy(source)
                temporaries.append(result)
                return result

            try:
                with (patch.object(Image.Image, "copy", autospec=True, side_effect=track_copy),
                      patch.object(scope_reading, "_apply_black_masks",
                                   side_effect=ValueError("synthetic mask rejection"))):
                    with self.assertRaisesRegex(ValueError, "synthetic mask rejection"):
                        scope_reading._summary_visible_rgb(image, ((0, 0, 2, 2),))
                self.assertEqual(len(temporaries), 1)
                self.assertIsNot(temporaries[0], image)
                with self.assertRaises(ValueError):
                    temporaries[0].getpixel((0, 0))
                self.assertEqual(image.tobytes(), original)
                self.assertEqual(image.info, {})
                with self.assertRaisesRegex(ValueError, "fully masked"):
                    scope_reading._summary_visible_rgb(image, ((0, 0, 9, 7),))
                with patch.object(scope_reading, "_summary_visible_rgb") as convert:
                    with self.assertRaisesRegex(ValueError, "fully masked"):
                        summarize_frame_changes(image, image, masks=((0, 0, 9, 7),))
                    convert.assert_not_called()
            finally:
                for temporary in temporaries:
                    temporary.close()

    def test_summary_matches_independent_legacy_pixels_and_fallback(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import scope_reading

        # OpenAI-Codex_SourceCode05: isolate the bridge; no native library is loaded here.
        for case in ("RGB", "P-index", "P-alpha", "RGB-tRNS", "L", "LA", "RGBA"):
            with self.subTest(mode=case), ExitStack() as owned:
                before, after = self._summary_pair(owned, case)
                snapshots = tuple(
                    (image.mode, image.tobytes(), dict(image.info), image.getpalette())
                    for image in (before, after)
                )
                for masks in ((), ((0, 0, 2, 2), (1, 1, 4, 3), (8, 4, 9, 7))):
                    with self.subTest(masks=masks), ExitStack() as images:
                        old = [
                            images.enter_context(closing(_legacy_visible_rgb(image, masks)))
                            for image in (before, after)
                        ]
                        for image, expected in zip((before, after), old):
                            actual = images.enter_context(
                                closing(scope_reading._summary_visible_rgb(image, masks)),
                            )
                            self.assertEqual(actual.mode, "RGB")
                            self.assertEqual(actual.tobytes(), expected.tobytes())
                            self.assertEqual(actual.info, {})
                            self.assertEqual(dict(actual.getexif()), {})
                        for threshold in (0, 12, 254):
                            expected, delta, visible = _legacy_summary_from_rgb(
                                *old, masks, 3, 4, threshold,
                            )
                            options = dict(grid_rows=3, grid_columns=4,
                                           threshold=threshold, masks=masks)
                            with (patch.object(scope_reading.frame_grid_native, "native_available",
                                               return_value=False) as available,
                                  patch.object(scope_reading.frame_grid_native, "grid_counts",
                                               return_value=None) as bridge):
                                self.assertEqual(summarize_frame_changes(before, after, **options),
                                                 expected)
                                bridge.assert_not_called()
                                available.return_value = True
                                self.assertEqual(summarize_frame_changes(before, after, **options),
                                                 expected)
                                bridge.assert_called_once_with(
                                    delta, visible, 9, 7, 3, 4, threshold,
                                )
                for image, snapshot in zip((before, after), snapshots):
                    self.assertEqual(
                        (image.mode, image.tobytes(), dict(image.info), image.getpalette()),
                        snapshot,
                    )

    # OpenAI-Codex_SourceCode04: Observe real Pillow temporaries at each boundary.
    def test_summary_releases_temporaries_before_the_next_stage(self):
        from PIL import ImageChops
        from unittest.mock import patch
        from shadowplayer_worker.perception import scope_reading

        def assert_closed(image):
            with self.assertRaises(ValueError):
                image.getpixel((0, 0))

        with ExitStack() as owned:
            before, after = self._summary_pair(owned, "RGB")
            original_pixels = before.tobytes(), after.tobytes()
            masks = ((0, 0, 2, 2), (1, 1, 4, 3))
            expected, _, _ = _legacy_summary_from_rgb(before, after, masks, 3, 4, 12)
            convert = scope_reading._summary_visible_rgb
            difference = ImageChops.difference
            split = Image.Image.split
            lighter = ImageChops.lighter
            for phase in ("fallback", "native_none", "difference", "split",
                          "lighter1", "lighter2", "grid"):
                with self.subTest(phase=phase):
                    temporaries, differences, channels, lighter_images = [], [], [], []

                    def track_conversion(image, boxes):
                        result = convert(image, boxes)
                        self.assertIsNot(result, image)
                        temporaries.append(result)
                        return result

                    def track_difference(left, right):
                        self.assertEqual((left.mode, right.mode), ("RGB", "RGB"))
                        if phase == "difference":
                            raise RuntimeError("synthetic difference failure")
                        result = difference(left, right)
                        differences.append(result)
                        return result

                    def track_split(image):
                        if not differences or image is not differences[0]:
                            return split(image)
                        for temporary in temporaries:
                            assert_closed(temporary)
                        if phase == "split":
                            raise RuntimeError("synthetic split failure")
                        result = split(image)
                        channels.extend(result)
                        return result

                    def track_lighter(left, right):
                        assert_closed(differences[0])
                        if phase == "lighter1" or (phase == "lighter2" and lighter_images):
                            raise RuntimeError("synthetic lighter failure")
                        result = lighter(left, right)
                        lighter_images.append(result)
                        return result

                    def grid(*args, **kwargs):
                        for image in temporaries + differences + channels:
                            assert_closed(image)
                        if phase == "grid":
                            raise RuntimeError("synthetic grid failure")
                        return None

                    with (patch.object(scope_reading, "_summary_visible_rgb", new=track_conversion),
                          patch.object(ImageChops, "difference", new=track_difference),
                          patch.object(Image.Image, "split", new=track_split),
                          patch.object(ImageChops, "lighter", new=track_lighter),
                          patch.object(scope_reading.frame_grid_native, "native_available",
                                       return_value=phase != "fallback"),
                          patch.object(scope_reading.frame_grid_native, "grid_counts", new=grid)):
                        if phase in ("fallback", "native_none"):
                            self.assertEqual(summarize_frame_changes(
                                before, after, grid_rows=3, grid_columns=4, threshold=12, masks=masks,
                            ), expected)
                        else:
                            with self.assertRaisesRegex(RuntimeError, "synthetic"):
                                summarize_frame_changes(
                                    before, after, grid_rows=3, grid_columns=4,
                                    threshold=12, masks=masks,
                                )
                    self.assertEqual(len(temporaries), 2)
                    for image in temporaries + differences + channels + lighter_images:
                        assert_closed(image)
                    self.assertEqual((before.tobytes(), after.tobytes()), original_pixels)

    def test_summary_closes_first_temporary_when_second_is_rejected(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import scope_reading

        # OpenAI-Codex_SourceCode05: track the returned temporary, not the input.
        with ExitStack() as owned:
            before, after = self._summary_pair(owned, "RGBA")
            original_pixels = before.tobytes(), after.tobytes()
            convert = scope_reading._summary_visible_rgb
            temporaries = []

            def reject_second(image, masks):
                if image is after:
                    raise ValueError("synthetic second frame rejection")
                self.assertIs(image, before)
                temporary = owned.enter_context(closing(convert(image, masks)))
                self.assertIsNot(temporary, before)
                self.assertIsNot(temporary, after)
                self.assertEqual(temporary.mode, "RGB")
                temporaries.append(temporary)
                return temporary

            with (patch.object(scope_reading, "_summary_visible_rgb", side_effect=reject_second) as rgb,
                  patch.object(scope_reading.frame_grid_native, "native_available") as available):
                with self.assertRaisesRegex(ValueError, "synthetic second frame rejection"):
                    summarize_frame_changes(before, after)
                self.assertEqual(rgb.call_count, 2)
                available.assert_not_called()
            self.assertEqual(len(temporaries), 1)
            with self.assertRaises(ValueError):
                temporaries[0].getpixel((0, 0))
            self.assertEqual((before.tobytes(), after.tobytes()), original_pixels)

    def test_fully_masked_summary_rejects_before_bridge(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import scope_reading

        with ExitStack() as owned:
            before, after = self._summary_pair(owned, "RGBA")
            with (patch.object(scope_reading.frame_grid_native, "native_available",
                               return_value=True) as available,
                  patch.object(scope_reading.frame_grid_native, "grid_counts") as bridge):
                for previous in (None, before):
                    with self.assertRaisesRegex(ValueError, "fully masked"):
                        summarize_frame_changes(previous, after, masks=((0, 0, 9, 7),))
                available.assert_not_called()
                bridge.assert_not_called()

    # OpenAI-Codex_SourceCode04: Check mask allocation and both fallback paths.
    def test_unmasked_native_grid_defers_pillow_mask_until_fallback(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import frame_grid_native, scope_reading

        with ExitStack() as owned:
            before = owned.enter_context(closing(Image.new("RGB", (5, 3), "black")))
            after = owned.enter_context(closing(Image.new("RGB", (5, 3), "white")))
            options = dict(grid_rows=2, grid_columns=2, threshold=12)
            with patch.object(frame_grid_native, "native_available", return_value=False):
                expected = summarize_frame_changes(before, after, **options)

            counts = ((2, 2, 510), (3, 3, 765), (4, 4, 1020), (6, 6, 1530))
            for available, result, expected_allocations in (
                (False, None, 1), (True, None, 1), (True, counts, 0),
            ):
                with self.subTest(available=available, native_result=result):
                    allocations = []

                    def allocate_mask(*args, **kwargs):
                        allocations.append((args, kwargs))
                        return Image.new(*args, **kwargs)

                    image_module = SimpleNamespace(Image=Image.Image, new=allocate_mask)
                    with (patch.object(scope_reading, "_pillow_image_module", return_value=image_module),
                          patch.object(frame_grid_native, "native_available", return_value=available),
                          patch.object(frame_grid_native, "grid_counts", return_value=result) as bridge):
                        actual = summarize_frame_changes(before, after, **options)
                    self.assertEqual(actual, expected)
                    self.assertEqual(allocations, [(("L", (5, 3), 255), {})] * expected_allocations)
                    if available:
                        bridge.assert_called_once_with(b"\xff" * 15, b"\xff" * 15, 5, 3, 2, 2, 12)
                    else:
                        bridge.assert_not_called()

    def test_native_grid_uses_only_masked_composited_differences(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import frame_grid_native

        before = Image.new("RGBA", (5, 3), (0, 0, 0, 255))
        after = before.copy()
        try:
            after.putpixel((0, 0), (20, 0, 0, 255))
            after.putpixel((4, 0), (12, 0, 0, 255))
            after.putpixel((0, 1), (40, 0, 0, 255))
            after.putpixel((0, 2), (255, 90, 40, 0))
            after.putpixel((4, 2), (255, 0, 0, 255))
            after.putpixel((1, 0), (250, 0, 0, 255))
            masks = ((1, 0, 3, 2), (2, 1, 4, 3))
            options = dict(grid_rows=2, grid_columns=2, threshold=12, masks=masks)
            counts = ((1, 1, 20), (2, 0, 12), (3, 1, 40), (2, 1, 255))
            with (patch.object(frame_grid_native, "native_available", return_value=False) as available,
                  patch.object(frame_grid_native, "grid_counts") as native):
                expected = summarize_frame_changes(before, after, **options)
            available.assert_called_once_with()
            native.assert_not_called()
            with (patch.object(frame_grid_native, "native_available", return_value=True),
                  patch.object(frame_grid_native, "grid_counts", return_value=None) as fallback):
                self.assertEqual(summarize_frame_changes(before, after, **options), expected)
            fallback.assert_called_once()
            with (patch.object(frame_grid_native, "native_available", return_value=True),
                  patch.object(frame_grid_native, "grid_counts", return_value=counts) as native):
                actual = summarize_frame_changes(before, after, **options)
            self.assertEqual(actual, expected)
            native.assert_called_once_with(
                bytes((20, 0, 0, 0, 12, 40, 0, 0, 0, 0, 0, 0, 0, 0, 255)),
                bytes((255, 0, 0, 255, 255, 255, 0, 0, 0, 255, 255, 255, 0, 0, 255)),
                5, 3, 2, 2, 12,
            )
            self.assertEqual(actual.visible_pixels, 8)
            self.assertEqual(actual.changed_pixels, 3)
            self.assertEqual([(r.row, r.column) for r in actual.regions],
                             [(0, 0), (1, 0), (1, 1)])
        finally:
            before.close()
            after.close()

    def test_native_grid_rejects_inconsistent_counts_and_preserves_early_exits(self):
        from unittest.mock import patch
        from shadowplayer_worker.perception import frame_grid_native

        before = Image.new("RGB", (4, 2), "black")
        after = Image.new("RGB", (4, 2), "white")
        try:
            options = dict(grid_rows=1, grid_columns=2, threshold=12,
                           masks=((0, 0, 1, 2),))
            # Half-open cells are [0, 2) and [2, 4), with two masked pixels on the left.
            valid = ((2, 2, 510), (4, 4, 1020))
            with (patch.object(frame_grid_native, "native_available", return_value=False),
                  patch.object(frame_grid_native, "grid_counts") as native):
                pillow = summarize_frame_changes(before, after, **options)
            native.assert_not_called()
            with (patch.object(frame_grid_native, "native_available", return_value=True),
                  patch.object(frame_grid_native, "grid_counts", return_value=valid) as native):
                actual = summarize_frame_changes(before, after, **options)
            native.assert_called_once()
            self.assertEqual(actual, FrameSummary(
                4, 2, True, 1, 2, 1.0, 1.0,
                (RegionChange(0, 0, 0, 0, 2, 2, 1.0, 1.0, 2, 2),
                 RegionChange(0, 1, 2, 0, 4, 2, 1.0, 1.0, 4, 4)),
                6, 6, 2, 12,
            ))
            self.assertEqual(actual, pillow)

            invalid = (
                (),
                ((2, 2, 510), (4, True, 1020)),
                ((2, 3, 510), (4, 4, 1020)),
                ((2, 2, 23), (4, 4, 1020)),
                ((2, 2, 511), (4, 4, 1020)),
                ((3, 3, 765), (3, 3, 765)),  # Correct total, incorrect cell areas.
                ((2, 2, 510), (3, 3, 765)),  # Incorrect total.
            )
            for counts in invalid:
                with self.subTest(counts=counts):
                    with (patch.object(frame_grid_native, "native_available", return_value=True),
                          patch.object(frame_grid_native, "grid_counts", return_value=counts)):
                        with self.assertRaises(frame_grid_native.NativeGridError):
                            summarize_frame_changes(before, after, **options)
            with (patch.object(frame_grid_native, "native_available") as available,
                  patch.object(frame_grid_native, "grid_counts") as native):
                self.assertFalse(summarize_frame_changes(None, after, **options).baseline_available)
                with self.assertRaisesRegex(ValueError, "fully masked"):
                    summarize_frame_changes(before, after, masks=((0, 0, 4, 2),))
                with self.assertRaisesRegex(ValueError, "dimensions must match"):
                    other = Image.new("RGB", (3, 2))
                    try:
                        summarize_frame_changes(other, after)
                    finally:
                        other.close()
                available.assert_not_called()
                native.assert_not_called()
            with (patch.object(frame_grid_native, "native_available",
                               side_effect=frame_grid_native.NativeGridError("Invalid native library")),
                  patch.object(frame_grid_native, "grid_counts") as native):
                with self.assertRaisesRegex(frame_grid_native.NativeGridError, "Invalid native library"):
                    summarize_frame_changes(before, after, **options)
                native.assert_not_called()
            with (patch.object(sys, "frozen", True, create=True),
                  patch.object(frame_grid_native, "native_available", return_value=False),
                  patch.object(frame_grid_native, "grid_counts") as native):
                with self.assertRaises(frame_grid_native.NativeGridError):
                    summarize_frame_changes(before, after, **options)
                native.assert_not_called()
        finally:
            before.close()
            after.close()

    # OpenAI-Codex_SourceCode05

    def test_local_sentinel_change_reports_only_its_grid_cell(self):
        before = Image.new("RGB", (16, 16), "black")
        after = before.copy()
        for y in range(4, 6):
            for x in range(8, 10):
                after.putpixel((x, y), (255, 255, 255))
        summary = summarize_frame_changes(
            before, after, grid_rows=4, grid_columns=4, threshold=0,
        )
        self.assertEqual(summary.baseline_available, True)
        self.assertAlmostEqual(summary.changed_ratio, 4 / 256)
        self.assertAlmostEqual(summary.mean_intensity, 4 / 256)
        self.assertEqual(len(summary.regions), 1)
        region = summary.regions[0]
        self.assertEqual(
            region, RegionChange(1, 2, 8, 4, 12, 8, .25, .25, 4, 16),
        )
        self.assertEqual(summary.visible_pixels, 256)
        self.assertEqual(summary.changed_pixels, 4)
        self.assertEqual(summary.masked_pixels, 0)
        self.assertEqual(
            {field.name for field in fields(FrameSummary)},
            {"width", "height", "baseline_available", "grid_rows", "grid_columns",
             "changed_ratio", "mean_intensity", "regions", "visible_pixels",
             "changed_pixels", "masked_pixels", "threshold"},
        )
        self.assertEqual(
            {field.name for field in fields(RegionChange)},
            {"row", "column", "x0", "y0", "x1", "y1", "changed_ratio",
             "mean_intensity", "changed_pixels", "visible_pixels"},
        )
        before.close()
        after.close()

    def test_edge_cells_cover_non_divisible_multiple_resolutions(self):
        before = Image.new("RGB", (37, 19), "black")
        after = before.copy()
        after.putpixel((36, 18), (255, 255, 255))
        summary = summarize_frame_changes(
            before, after, grid_rows=3, grid_columns=4, threshold=0,
        )
        self.assertEqual(
            summary.regions,
            (RegionChange(2, 3, 27, 12, 37, 19, 1 / 70, 1 / 70, 1, 70),),
        )
        self.assertAlmostEqual(summary.changed_ratio, 1 / (37 * 19))
        before.close()
        after.close()

    def test_masked_frame_union_denominators_match_independent_pixel_truth(self):
        sizes = ((16, 16), (257, 129), (480, 300), (833, 551))
        for width, height in sizes:
            left = width // 2
            top = height // 2
            masks_to_check = (
                (),
                ((0, 0, left, height),),
                ((0, 0, left, height), (0, 0, width, top)),
                ((0, 0, left, height), (0, 0, left, height)),
                ((0, 0, left, height), (left, 0, width, height)),
                ((0, 0, width, height - 1), (0, height - 1, width - 1, height)),
                ((width // 3, height // 5, width * 2 // 3, height * 4 // 5),
                 (width // 2, height // 3, width - 1, height - 2)),
            )
            for case_index, masks in enumerate(masks_to_check):
                before = Image.new("RGB", (width, height), "black")
                after = Image.new("RGB", (width, height), "white")
                visible = bytearray(b"\x01") * (width * height)
                for x0, y0, x1, y1 in masks:
                    for y in range(y0, y1):
                        start = y * width + x0
                        visible[start:start + x1 - x0] = b"\x00" * (x1 - x0)
                expected_visible = visible.count(1)
                with self.subTest(size=(width, height), masks=masks):
                    if not expected_visible:
                        with self.assertRaisesRegex(ValueError, "fully masked"):
                            summarize_frame_changes(before, after, masks=masks)
                    else:
                        summary = summarize_frame_changes(before, after, masks=masks)
                        self.assertEqual(summary.visible_pixels, expected_visible)
                        self.assertEqual(summary.masked_pixels, width * height - expected_visible)
                        self.assertEqual(summary.changed_pixels, expected_visible)
                        self.assertEqual(summary.changed_ratio, 1.0)
                        self.assertEqual(
                            sum(region.changed_pixels for region in summary.regions),
                            expected_visible,
                        )
                        self.assertEqual(
                            sum(region.visible_pixels for region in summary.regions),
                            expected_visible,
                        )
                        for region in summary.regions:
                            expected_cell_visible = sum(
                                visible[y * width + region.x0:y * width + region.x1].count(1)
                                for y in range(region.y0, region.y1)
                            )
                            self.assertEqual(region.visible_pixels, expected_cell_visible)
                before.close()
                after.close()

    def test_masked_comparison_supports_all_common_pillow_modes_without_mutation(self):
        modes = ("RGB", "P", "RGBA", "L", "LA")
        for mode in modes:
            with self.subTest(mode=mode):
                before_rgb = Image.new("RGB", (16, 16), "black")
                after_rgb = Image.new("RGB", (16, 16), "white")
                if mode == "P":
                    palette = [0, 0, 0, 255, 255, 255] + [0, 0, 0] * 254
                    before = Image.new("P", (16, 16), 0)
                    after = Image.new("P", (16, 16), 1)
                    before.putpalette(palette)
                    after.putpalette(palette)
                else:
                    before = before_rgb.convert(mode)
                    after = after_rgb.convert(mode)
                before_bytes = before.tobytes()
                after_bytes = after.tobytes()
                summary = summarize_frame_changes(
                    before, after, grid_rows=1, grid_columns=1,
                    masks=((0, 0, 8, 16),),
                )
                self.assertEqual(summary.visible_pixels, 128)
                self.assertEqual(summary.changed_pixels, 128)
                self.assertEqual(summary.changed_ratio, 1.0)
                self.assertEqual(summary.mean_intensity, 1.0)
                self.assertEqual(before.tobytes(), before_bytes)
                self.assertEqual(after.tobytes(), after_bytes)
                before.close()
                after.close()
                before_rgb.close()
                after_rgb.close()

    def test_one_visible_pixel_is_exact_and_transparent_hidden_pixels_are_excluded(self):
        before = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        after = before.copy()
        after.putpixel((15, 15), (255, 255, 255, 255))
        summary = summarize_frame_changes(
            before, after, grid_rows=1, grid_columns=1,
            masks=((0, 0, 16, 15), (0, 15, 15, 16)),
            threshold=0,
        )
        self.assertEqual(summary.visible_pixels, 1)
        self.assertEqual(summary.changed_pixels, 1)
        self.assertEqual(summary.changed_ratio, 1.0)
        self.assertEqual(summary.regions[0].changed_pixels, 1)
        self.assertEqual(summary.regions[0].visible_pixels, 1)
        before.close()
        after.close()

        before = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
        after = before.copy()
        for y in range(8, 16):
            for x in range(8, 16):
                after.putpixel((x, y), (255, 255, 255, 255))
        alpha_summary = summarize_frame_changes(
            before, after, grid_rows=1, grid_columns=1,
            masks=((0, 0, 8, 16),), threshold=0,
        )
        self.assertEqual(alpha_summary.visible_pixels, 128)
        self.assertEqual(alpha_summary.changed_pixels, 64)
        self.assertEqual(alpha_summary.changed_ratio, .5)
        before.close()
        after.close()

    def test_mask_validation_and_first_frame_denominator_are_explicit(self):
        frame = Image.new("RGB", (16, 16), "black")
        first = summarize_frame_changes(
            None, frame, masks=((0, 0, 8, 16),),
        )
        self.assertFalse(first.baseline_available)
        self.assertIsNone(first.changed_pixels)
        self.assertIsNone(first.changed_ratio)
        self.assertEqual(first.visible_pixels, 128)
        for invalid in (((0, 0, 16, 16),), ((0, 0, 1, 1), (0, 0, 1, 1)) * 33,
                        ((False, 0, 1, 1),), ((0, 0, 17, 1),)):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    summarize_frame_changes(None, frame, masks=invalid)
        frame.close()

    def test_transparent_hidden_rgb_does_not_count_as_a_visible_change(self):
        before = Image.new("RGBA", (3, 2), (0, 0, 0, 0))
        after = before.copy()
        before.putpixel((1, 1), (255, 0, 0, 0))
        after.putpixel((1, 1), (0, 255, 255, 0))
        summary = summarize_frame_changes(before, after, grid_rows=2, grid_columns=3)
        self.assertEqual(summary.changed_ratio, 0.0)
        self.assertEqual(summary.mean_intensity, 0.0)
        self.assertEqual(summary.regions, ())
        before.close()
        after.close()

    def test_changed_output_has_no_paths_or_pixel_payload(self):
        before = Image.new("RGB", (2, 2), "black")
        after = Image.new("RGB", (2, 2), "white")
        summary = summarize_frame_changes(before, after, grid_rows=1, grid_columns=1)
        serialized_fields = repr(summary)
        self.assertNotIn("sentinel", serialized_fields)
        self.assertNotIn("path", serialized_fields.lower())
        self.assertNotIn("png_bytes", serialized_fields)
        before.close()
        after.close()




class NumericReadingHistoryTests(unittest.TestCase):
    # OpenAI-Codex
    def setUp(self):
        from shadowplayer_worker.perception.scope_reading import NumericReadingSession
        self.session = NumericReadingSession()

    def read(self, rows, frame, ms, scope=("scope",), current=lambda: True):
        verified = verify_scope_reading(rows, (), source_size=(100, 100), png_size=(100, 100))
        return self.session.review(rows, verified, scope=scope, frame_id=frame,
                                   captured_at_ms=ms, is_current=current)

    @staticmethod
    def row(name="Score", value=0, confidence=.9, bounds=(.1, .1, .2, .2)):
        return SimpleNamespace(text=name, value=value, confidence=confidence,
                               language="en", bounds=bounds)

    def test_signed_decimal_and_zero_are_exact(self):
        from decimal import Decimal
        from shadowplayer_worker.perception.scope_reading import format_numeric_reading_history
        first = self.read([self.row("Score (points)", "-0.0")], 1, 100)
        self.assertIsNone(first.rows[0].previous)
        second = self.read([self.row("Score (points)", "-2.25")], 2, 200)
        self.assertEqual(second.rows[0].previous, Decimal(0))
        self.assertEqual(second.rows[0].difference, Decimal("-2.25"))
        third = self.read([self.row("Score (points)", "+3.5")], 3, 300)
        self.assertEqual(third.rows[0].difference, Decimal("5.75"))
        self.assertIn("difference +5.75 point", format_numeric_reading_history(third))

    def test_unknown_formats_duplicates_low_confidence_and_units(self):
        for value in ("1,000", "1e3", "1k", "01", "1.1234567", "1/2"):
            with self.subTest(value=value):
                self.session.clear()
                result = self.read([self.row(value=value)], 1, 100)
                self.assertEqual(result.rows[0].status, "unconfirmed")
        self.session.clear()
        self.read([self.row("Score (ms)", 10)], 1, 100)
        result = self.read([self.row("Score (s)", 1)], 2, 200)
        self.assertIsNone(result.rows[0].difference)
        self.session.clear()
        result = self.read([self.row(value=2), self.row(value=2)], 1, 100)
        self.assertTrue(all(row.status == "unconfirmed" for row in result.rows))
        result = self.read([self.row(value=3, confidence=.74)], 2, 200)
        self.assertEqual(result.rows[0].status, "unconfirmed")

    def test_scope_position_time_and_expiry_do_not_reuse_old_values(self):
        for change in ("scope", "position", "expiry"):
            with self.subTest(change=change):
                self.session.clear()
                self.read([self.row(value=4)], 10, 100)
                row = self.row(value=5, bounds=(.6, .6, .2, .2)) if change == "position" else self.row(value=5)
                result = self.read([row], 11, 30101 if change == "expiry" else 200,
                                   scope=("other",) if change == "scope" else ("scope",))
                self.assertIsNone(result.rows[0].difference)

    def test_late_frames_never_move_the_baseline_backwards(self):
        from shadowplayer_worker.perception.scope_reading import StaleNumericReading
        self.read([self.row(value=10)], 10, 100)
        for frame, ms in ((8, 80), (9, 90), (10, 110), (11, 100)):
            with self.subTest(frame=frame, ms=ms):
                with self.assertRaises(StaleNumericReading):
                    self.read([self.row(value=frame)], frame, ms)
        result = self.read([self.row(value=11)], 11, 110)
        self.assertEqual(result.rows[0].previous, 10)
        self.assertEqual(result.rows[0].difference, 1)

    def test_declined_numeric_candidate_leaves_the_confirmed_baseline_alone(self):
        # OpenAI-Codex_SourceCode05
        from shadowplayer_worker.perception.scope_reading import StaleNumericReading

        def preview(value, frame):
            rows = [self.row(value=value)]
            verification = verify_scope_reading(rows, (), source_size=(100, 100), png_size=(100, 100))
            return self.session.preview(
                rows, verification, scope=("scope",), frame_id=frame,
                captured_at_ms=10 * frame, is_current=lambda: True,
            )

        rejected = preview(90, 1)
        self.assertIsNone(self.session._frame)
        self.assertIsNone(preview(13, 2).history.rows[0].difference)

        accepted = preview(12, 3)
        self.session.commit(accepted, is_current=lambda: True)
        self.assertEqual(preview(13, 4).history.rows[0].difference, 1)
        for stale in (rejected, accepted):
            with self.assertRaises(StaleNumericReading):
                self.session.commit(stale, is_current=lambda: True)
        self.assertEqual(self.session._frame, 3)

        expired = preview(13, 4)
        with self.assertRaises(ValueError):
            self.session.commit(expired, is_current=lambda: False)
        self.assertEqual(self.session._frame, 3)
        self.session.clear()
        with self.assertRaises(StaleNumericReading):
            self.session.commit(expired, is_current=lambda: True)
        self.assertIsNone(self.session._frame)

    def test_conflicting_review_rows_cannot_replace_a_confirmed_zero(self):
        dimensions = {"source_size": (2000, 1000), "png_size": (1000, 500)}
        score_bounds = (.2, .1, .0155, .021)

        def preview(rows, frame):
            verification = verify_scope_reading(rows, (), **dimensions)
            return self.session.preview(
                rows, verification, scope=("scope",), frame_id=frame,
                captured_at_ms=100 * frame, is_current=lambda: True,
            )

        initial = preview((self.row("Score: 0", 0, bounds=score_bounds),), 1)
        self.session.commit(initial, is_current=lambda: True)
        for rows in (
            (self.row("Score: 10", 10, bounds=score_bounds),
             self.row("Ｓｃｏｒｅ: 11", 11, bounds=(.2005, .101, .0155, .021))),
            (self.row("Health: 80%", "80 ms"),),
        ):
            with self.subTest(rows=rows):
                rejected = preview(rows, 2)
                self.assertTrue(all(row.current is None and row.status == "unconfirmed"
                                    for row in rejected.history.rows))
                self.assertEqual(rejected.points, ())
                self.assertEqual(rejected.history.previous_frame, 1)

        approved = preview((self.row("Ｓｃｏｒｅ: 2", 2, bounds=score_bounds),), 3)
        self.assertEqual(approved.history.rows[0].previous, 0)
        self.assertEqual(approved.history.rows[0].difference, 2)
        self.session.commit(approved, is_current=lambda: True)
        later = preview((self.row("Score: 3", 3, bounds=score_bounds),), 4)
        self.assertEqual(later.history.rows[0].previous, 2)
        self.assertEqual(later.history.rows[0].difference, 1)

    def test_independent_field_word_boundaries_remain_distinct_in_history(self):
        result = self.read((self.row("AB C", 1), self.row("A BC", 2, bounds=(.6, .6, .2, .2))), 1, 100)
        self.assertEqual(tuple(row.current for row in result.rows), (1, 2))

    def test_units_and_compatibility_numbers_are_not_guessed(self):
        for value in ("10ms%", "5%px", "5%%", "1M", "1MS", "²", "①", "１", "1㎳"):
            with self.subTest(value=value):
                self.session.clear()
                result = self.read([self.row(value=value)], 1, 100)
                self.assertEqual(result.rows[0].status, "unconfirmed")
        for label in ("Score (ms%)", "Score (%px)", "Score (%%)", "Score (M)", "Score ①"):
            with self.subTest(label=label):
                self.session.clear()
                result = self.read([self.row(label, 5)], 1, 100)
                self.assertEqual(result.rows[0].status, "unconfirmed")
        self.session.clear()
        self.read([self.row("Score (%)", "10%")], 1, 100)
        result = self.read([self.row("Score (%)", "12%")], 2, 200)
        self.assertEqual(result.rows[0].difference, 2)

    def test_revocation_clears_and_no_text_is_retained(self):
        self.read([self.row("PrivateLabel", 7)], 1, 100)
        self.assertNotIn("PrivateLabel", repr(self.session.__dict__))
        calls = iter((True, False))
        with self.assertRaisesRegex(ValueError, "reading is no longer available"):
            self.read([self.row("PrivateLabel", 8)], 2, 200, current=lambda: next(calls))
        result = self.read([self.row("PrivateLabel", 9)], 3, 300)
        self.assertIsNone(result.rows[0].previous)

    def test_uppercase_units_are_limited_to_hp_and_fps(self):
        for field, upper, lower in (("Health", "HP", "hp"), ("Framerate", "FPS", "fps")):
            with self.subTest(unit=upper):
                self.session.clear()
                self.read([self.row(f"{field} ({upper})", 80)], 1, 100)
                result = self.read([self.row(f"{field}: 75 {upper}", 75)], 2, 200)
                self.assertEqual(result.rows[0].unit, lower)
                self.assertEqual(result.rows[0].difference, -5)
        for unit in ("M", "MS", "Hp", "Fps", "hP", "HP%", "ＦＰＳ"):
            with self.subTest(unit=unit):
                self.session.clear()
                self.read([self.row("Health (hp)", 80)], 1, 100)
                result = self.read([self.row(f"Health ({unit})", 75)], 2, 200)
                self.assertEqual(result.rows[0].status, "unconfirmed")
                self.assertIsNone(result.rows[0].difference)

    def test_explicit_unit_is_inherited_only_for_equal_values(self):
        self.read([self.row("Health: 80%", 80)], 1, 100)
        result = self.read([self.row("Health: 75%", 75)], 2, 200)
        self.assertEqual(result.rows[0].unit, "%")
        self.assertEqual(result.rows[0].difference, -5)
        for label, value in (("Health: 80%", 81), ("Health: 80%", "80 ms"),
                             ("Health (ms): 80%", 80), ("Health: 80%", "0.8")):
            with self.subTest(label=label, value=value):
                self.session.clear()
                result = self.read([self.row(label, value)], 1, 100)
                self.assertEqual(result.rows[0].status, "unconfirmed")

    def test_text_and_numeric_claims_must_agree(self):
        for name, value in (("Score: 12", 13), ("Player 1", 2), ("Score: 3: 4", 4),
                            ("X" * 81, 1), ("Score (ms)", "2 s")):
            with self.subTest(name=name):
                self.session.clear()
                result = self.read([self.row(name, value)], 1, 100)
                self.assertEqual(result.rows[0].status, "unconfirmed")

class ScopeSceneReviewTests(unittest.TestCase):
    @staticmethod
    def event(kind, order, *, confidence=.9, bounds=(.1, .1, .2, .2)):
        return SimpleNamespace(
            name=f"Visible {kind}", meaning=f"Synthetic {kind} detail",
            confidence=confidence, bounds=bounds, order=order, scene_kind=kind,
        )

    def test_scene_review_returns_bound_boxes_and_separates_three_outcomes(self):
        events = (
            self.event("icon", 0, confidence=.75),
            self.event("unknown", 1, confidence=.99, bounds=(.5, .1, .2, .2)),
            self.event("status_bar", 2, confidence=.749, bounds=(.1, .6, .2, .2)),
        )
        result = SimpleNamespace(text=(), events=events, modality="scope_reading")
        summary = review_scope_reading_scene(
            result, source_size=(400, 300), png_size=(200, 150), masks=(),
        )

        self.assertEqual(tuple(row.index for row in summary.located), (0,))
        self.assertEqual(tuple(row.index for row in summary.needs_review), (1, 2))
        self.assertEqual(summary.located[0].scene_kind, "icon")
        self.assertEqual(summary.located[0].source_box, (40, 30, 120, 90))
        self.assertEqual(summary.located[0].png_box, (20, 15, 60, 45))
        self.assertEqual(summary.located[0].confidence, .75)
        self.assertIn("unknown-category", summary.needs_review[0].reasons)
        self.assertEqual(
            set(summary.unreported_kinds),
            (set(SCENE_KINDS) - {"unknown", "icon", "status_bar"}),
        )
        self.assertIn("not evidence of absence", summary.unreported_note)
        self.assertNotIn("Visible icon", repr(summary))
        self.assertFalse(hasattr(summary, "image"))

    def test_same_source_box_conflicting_categories_wait_for_review(self):
        shared = (.1, .1, .2, .2)
        events = (
            self.event("object", 0, bounds=shared),
            self.event("character", 1, bounds=shared),
            self.event("unknown", 2, bounds=shared),
            self.event("menu", 3, bounds=(.6, .6, .2, .2)),
        )
        summary = review_scope_reading_scene(
            SimpleNamespace(text=(), events=events, modality="scope_reading"),
            source_size=(100, 100), png_size=(100, 100),
        )

        self.assertEqual(tuple(row.index for row in summary.needs_review), (0, 1, 2))
        self.assertEqual(tuple(row.index for row in summary.located), (3,))
        for row in summary.needs_review[:2]:
            self.assertIn("same-box-category-conflict", row.reasons)
        self.assertNotIn("same-box-category-conflict", summary.needs_review[2].reasons)
        self.assertIn("unknown-category", summary.needs_review[2].reasons)

    def test_distinct_source_boxes_with_the_same_png_box_wait_for_review(self):
        events = (
            self.event("object", 0, bounds=(.10, .10, .20, .20)),
            self.event("character", 1, bounds=(.12, .12, .20, .20)),
        )
        summary = review_scope_reading_scene(
            SimpleNamespace(text=(), events=events, modality="scope_reading"),
            source_size=(100, 100), png_size=(5, 5),
        )

        self.assertNotEqual(summary.needs_review[0].source_box,
                            summary.needs_review[1].source_box)
        self.assertEqual(summary.needs_review[0].png_box, summary.needs_review[1].png_box)
        self.assertEqual(tuple(row.index for row in summary.needs_review), (0, 1))
        self.assertEqual(summary.located, ())
        for row in summary.needs_review:
            self.assertIn("same-box-category-conflict", row.reasons)

    def test_same_box_same_category_and_unknown_do_not_block_other_rows(self):
        shared = (.1, .1, .2, .2)
        events = (
            self.event("object", 0, bounds=shared),
            self.event("object", 1, bounds=shared),
            self.event("unknown", 2, bounds=shared),
            self.event("character", 3, bounds=(.6, .6, .2, .2)),
        )
        summary = review_scope_reading_scene(
            SimpleNamespace(text=(), events=events, modality="scope_reading"),
            source_size=(100, 100), png_size=(100, 100),
        )

        self.assertEqual(tuple(row.index for row in summary.located), (0, 1, 3))
        self.assertEqual(tuple(row.index for row in summary.needs_review), (2,))
        self.assertIn("unknown-category", summary.needs_review[0].reasons)
        self.assertNotIn("same-box-category-conflict", summary.needs_review[0].reasons)

    def test_category_and_numeric_conflicts_keep_independent_reasons(self):
        shared = (.7, .1, .2, .2)
        events = (
            self.event("object", 0, bounds=shared),
            self.event("character", 1, bounds=shared),
            self.event("menu", 2, bounds=(.6, .6, .2, .2)),
        )
        text_rows = (
            SimpleNamespace(text="Health", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=80),
            SimpleNamespace(text="Health", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=90),
        )
        summary = review_scope_reading_scene(
            SimpleNamespace(text=text_rows, events=events, modality="scope_reading"),
            source_size=(100, 100), png_size=(100, 100),
        )

        self.assertTrue(summary.verification.conflicts)
        self.assertEqual(summary.located, ())
        self.assertEqual(tuple(row.index for row in summary.needs_review), (0, 1, 2))
        for row in summary.needs_review[:2]:
            self.assertIn("same-box-category-conflict", row.reasons)
            self.assertIn("numeric-conflict-blocks-positive-review", row.reasons)
        self.assertNotIn("same-box-category-conflict", summary.needs_review[2].reasons)
        self.assertIn("numeric-conflict-blocks-positive-review", summary.needs_review[2].reasons)
    def test_numeric_conflict_blocks_all_positive_scene_classifications(self):
        event = self.event("objective", 0, bounds=(.7, .1, .2, .2))
        text_rows = (
            SimpleNamespace(text="Health", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=80),
            SimpleNamespace(text="Health", language="en", confidence=.9,
                            bounds=(.1, .1, .2, .2), value=90),
        )
        summary = review_scope_reading_scene(
            SimpleNamespace(text=text_rows, events=(event,), modality="scope_reading"),
            source_size=(100, 100), png_size=(100, 100),
        )
        self.assertTrue(summary.verification.conflicts)
        self.assertEqual(summary.located, ())
        self.assertEqual(tuple(row.index for row in summary.needs_review), (0,))
        self.assertIn(
            "numeric-conflict-blocks-positive-review", summary.needs_review[0].reasons,
        )

    def test_scope_scene_reuses_mask_mode_and_category_guards(self):
        event = self.event("menu", 0)
        with self.assertRaises(ScopeMaskIntersectionError):
            review_scope_reading_scene(
                SimpleNamespace(text=(), events=(event,), modality="scope_reading"),
                source_size=(100, 100), png_size=(100, 100), masks=((10, 10, 30, 30),),
            )
        with self.assertRaisesRegex(ValueError, "general scope-reading"):
            review_scope_reading_scene(
                SimpleNamespace(text=(), events=(event,), modality="vision"),
                source_size=(100, 100), png_size=(100, 100),
            )
        invalid = SimpleNamespace(
            name="Visible item", meaning="Synthetic item", confidence=.9,
            bounds=(.1, .1, .2, .2), order=0, scene_kind="not-allowed",
        )
        with self.assertRaisesRegex(ValueError, "category is invalid"):
            review_scope_reading_scene(
                SimpleNamespace(text=(), events=(invalid,), modality="scope_reading"),
                source_size=(100, 100), png_size=(100, 100),
            )

    def test_empty_unknown_and_all_concrete_categories_have_truthful_unreported_lists(self):
        empty = review_scope_reading_scene(
            SimpleNamespace(text=(), events=(), modality="scope_reading"),
            source_size=(100, 100), png_size=(100, 100),
        )
        concrete = set(SCENE_KINDS) - {"unknown"}
        self.assertEqual(len(empty.unreported_kinds), 10)
        self.assertEqual(set(empty.unreported_kinds), concrete)

        only_unknown = review_scope_reading_scene(
            SimpleNamespace(
                text=(), events=(self.event("unknown", 0),), modality="scope_reading",
            ),
            source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(len(only_unknown.needs_review), 1)
        self.assertEqual(only_unknown.needs_review[0].scene_kind, "unknown")
        self.assertEqual(set(only_unknown.unreported_kinds), concrete)

        all_kinds = tuple(sorted(concrete))
        all_reported = review_scope_reading_scene(
            SimpleNamespace(
                text=(),
                events=tuple(
                    self.event(
                        kind, index,
                        bounds=(
                            .02 + (index % 5) * .2,
                            .02 + (index // 5) * .2,
                            .16, .16,
                        ),
                    )
                    for index, kind in enumerate(all_kinds)
                ),
                modality="scope_reading",
            ),
            source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(len(all_reported.located), 10)
        self.assertEqual(all_reported.unreported_kinds, ())

        legacy_event = SimpleNamespace(
            name="Old event", meaning="Visible panel", confidence=.9,
            bounds=(.1, .1, .2, .2), order=0,
        )
        legacy = review_scope_reading_scene(
            SimpleNamespace(text=(), events=(legacy_event,), modality="scope_reading"),
            source_size=(100, 100), png_size=(100, 100),
        )
        self.assertEqual(legacy.needs_review[0].scene_kind, "unknown")
        self.assertEqual(len(legacy.unreported_kinds), 10)


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_beta_vision_bounds
# Signature: OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
