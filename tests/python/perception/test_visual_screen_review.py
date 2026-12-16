"""Offline synthetic tests for bounded visual screen review. OpenAI-Codex_beta_ml_eval."""

from pathlib import Path
import random
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = ImageDraw = None

from shadowplayer_worker.teaching.visual_teaching import (
    VisualExample,
    VisualFeature,
    VisualTeachingModel,
    extract_masked_region_feature,
)
from shadowplayer_worker.perception import visual_screen_review as screen_review
from shadowplayer_worker.perception.visual_screen_review import (
    FrameReviewItem,
    FrameReviewSnapshot,
    ScreenReviewSelection,
    _chroma_consistent,
    analyze_authorized_frame,
    compare_authorized_frames,
    project_region,
)


@unittest.skipIf(Image is None, "Synthetic visual screen tests require Pillow")
class VisualScreenReviewTests(unittest.TestCase):
    FRAME_SIZE = (256, 128)

    def icon(self, kind="eight", color=(220, 30, 30), size=64, offset=(0, 0)):
        image = Image.new("RGB", (size, size), (20, 20, 20))
        draw = ImageDraw.Draw(image)
        scale = size / 64
        offset_x, offset_y = offset

        def box(bounds):
            return tuple(round(value * scale + (offset_x if index % 2 == 0 else offset_y))
                         for index, value in enumerate(bounds))

        if kind == "eight":
            for bounds in (
                (13, 10, 51, 18), (10, 13, 18, 30), (46, 13, 54, 30),
                (13, 28, 51, 36), (10, 34, 18, 51), (46, 34, 54, 51),
                (13, 48, 51, 56),
            ):
                draw.rectangle(box(bounds), fill=color)
        elif kind == "cross":
            draw.rectangle(box((10, 27, 54, 37)), fill=color)
            draw.rectangle(box((27, 10, 37, 54)), fill=color)
        elif kind == "triangle":
            draw.polygon(box((32, 7, 58, 55)), fill=color)
        elif kind == "small":
            draw.rectangle(box((27, 27, 37, 37)), fill=color)
        else:
            raise ValueError(kind)
        return image

    @staticmethod
    def normalized(region, frame_size):
        width, height = frame_size
        left, top, right, bottom = region
        return left / width, top / height, right / width, bottom / height

    @staticmethod
    def feature(image):
        return extract_masked_region_feature(image, mask_applied=True)

    def model(self, normalized_region, first=None, second=None, first_label="warning"):
        owned = []
        if first is None:
            first_image = self.icon()
            owned.append(first_image)
            first = self.feature(first_image)
        if second is None:
            second_image = self.icon("cross", (25, 90, 220))
            owned.append(second_image)
            second = self.feature(second_image)
        examples = (
            VisualExample(1, first, 1, first_label, 0, 1, None,
                          normalized_region, "no_action"),
            VisualExample(2, first, 1, first_label, 100, 1, None,
                          normalized_region, "no_action"),
            VisualExample(3, second, 2, "safe", 0, 2, None,
                          normalized_region, "no_action"),
            VisualExample(4, second, 2, "safe", 100, 2, None,
                          normalized_region, "no_action"),
        )
        model = VisualTeachingModel.fit(examples)
        for image in owned:
            image.close()
        return model

    def selection(self, slot, region, frame_size=None, *, model=None):
        frame_size = frame_size or self.FRAME_SIZE
        normalized_region = self.normalized(region, frame_size)
        if model is None:
            model = self.model(normalized_region)
        return ScreenReviewSelection(slot, region, normalized_region, model)

    def frame(self, regions, *, frame_size=None, kind="eight", color=(220, 30, 30),
              size=64, offset=(0, 0)):
        frame_size = frame_size or self.FRAME_SIZE
        image = Image.new("RGB", frame_size, (20, 20, 20))
        for left, top, right, bottom in regions:
            icon = self.icon(kind, color, size=size, offset=offset)
            if icon.size != (right - left, bottom - top):
                resized = icon.resize((right - left, bottom - top), Image.Resampling.NEAREST)
                icon.close()
                icon = resized
            image.paste(icon, (left, top))
            icon.close()
        return image

    def test_project_region_rounds_each_edge_and_rejects_extreme_bounds(self):
        self.assertEqual(
            project_region((1000, 1000), (0.0015, 0.0015, 0.0305, 0.0305)),
            (2, 2, 30, 30),
        )
        for frame_size, region in (
            ((100, 100), (0.01, 0.01, 0.02, 0.8)),
            ((100, 100), (0.2, 0.2, 1.01, 0.8)),
            ((100, 100), (0.8, 0.2, 0.2, 0.8)),
            ((100_000, 100), (0.1, 0.1, 0.5, 0.5)),
            ((100, 100), (True, 0.1, 0.8, 0.9)),
            ((1000, 1000), (0.01, 0.1, 0.86, 0.15)),
            ((1000, 1000), (0.1, 0.01, 0.15, 0.86)),
        ):
            with self.subTest(frame_size=frame_size, region=region), self.assertRaises(ValueError):
                project_region(frame_size, region)

    def test_supported_result_uses_isolated_model_and_exposes_no_action(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,))
        frame_before = frame.tobytes()
        feature = self.feature(self.icon())
        model_before = selection.model.examples
        self.assertEqual(selection.model.observe(0, feature).status, "supported")
        try:
            snapshot = analyze_authorized_frame(
                frame, (), (selection,), source_generation=7, frame_id=1, captured_at_ms=12,
            )
            self.assertEqual(snapshot.items[0].review_status, "supported")
            self.assertEqual(snapshot.items[0].confirmed_label, "warning")
            self.assertGreaterEqual(snapshot.items[0].support_count, 2)
            self.assertIsNone(snapshot.items[0].changed)
            self.assertEqual(selection.model.examples, model_before)
            self.assertEqual(selection.model.observe(100, feature).status, "supported")
            self.assertEqual(frame.tobytes(), frame_before)
            self.assertNotIn("action", snapshot.items[0].__dataclass_fields__)
        finally:
            frame.close()

    def test_mask_union_blocks_intersection_without_cropping_it(self):
        first_region = (32, 32, 96, 96)
        second_region = (128, 32, 192, 96)
        selections = (self.selection(1, first_region), self.selection(2, second_region))
        masks = ((32, 32, 40, 40), (35, 35, 44, 44))
        frame = self.frame((first_region, second_region))
        original_crop = Image.Image.crop
        crop_calls = []

        def tracked_crop(image, box=None):
            crop_calls.append(box)
            return original_crop(image, box)

        try:
            with patch.object(Image.Image, "crop", autospec=True, side_effect=tracked_crop):
                snapshot = analyze_authorized_frame(
                    frame, masks, selections, source_generation=2, frame_id=1, captured_at_ms=1,
                )
            self.assertEqual([item.review_status for item in snapshot.items], ["blocked", "supported"])
            self.assertEqual(crop_calls, [second_region])
            self.assertEqual(snapshot.total_pixels, 256 * 128)
            self.assertEqual(snapshot.masked_pixels, 120)
            self.assertEqual(snapshot.visible_pixels, snapshot.total_pixels - 120)
            self.assertEqual(snapshot.reviewed_pixels, 64 * 64)
            self.assertEqual(snapshot.supported_pixels, 64 * 64)
            self.assertEqual(snapshot.unreviewed_pixels,
                             snapshot.visible_pixels - 64 * 64)
        finally:
            frame.close()

    def test_mask_shape_and_selection_geometry_are_request_level_errors(self):
        region = (32, 32, 96, 96)
        frame = self.frame((region,))
        selection = self.selection(1, region)
        with self.assertRaises(ValueError):
            analyze_authorized_frame(
                frame, ((0, 0, 2),), (selection,),
                source_generation=0, frame_id=1, captured_at_ms=1,
            )
        mismatch = ScreenReviewSelection(
            1, (31, 32, 96, 96), selection.normalized_region, selection.model,
        )
        with self.assertRaises(ValueError):
            analyze_authorized_frame(
                frame, (), (mismatch,), source_generation=0, frame_id=1, captured_at_ms=1,
            )
        with self.assertRaises(ValueError):
            analyze_authorized_frame(
                frame, (), (selection,), source_generation=True, frame_id=1, captured_at_ms=1,
            )
        for timestamp in (True, 1.0, -1, 2**63):
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                analyze_authorized_frame(
                    frame, (), (selection,), source_generation=0, frame_id=1,
                    captured_at_ms=timestamp,
                )
        frame.close()

    def test_large_monotonic_timestamps_and_non_supported_change_invariant(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,))
        try:
            snapshot = analyze_authorized_frame(
                frame, (), (selection,), source_generation=1, frame_id=1,
                captured_at_ms=2**31 + 1,
            )
            self.assertEqual(snapshot.captured_at_ms, 2**31 + 1)
            largest = analyze_authorized_frame(
                frame, (), (selection,), source_generation=1, frame_id=2,
                captured_at_ms=2**63 - 1,
            )
            self.assertEqual(largest.captured_at_ms, 2**63 - 1)
            unknown_frame = self.frame((region,), kind="triangle", color=(50, 220, 70))
            try:
                unknown = analyze_authorized_frame(
                    unknown_frame, (), (selection,), source_generation=1, frame_id=3,
                    captured_at_ms=2**63 - 1,
                ).items[0]
                with self.assertRaises(ValueError):
                    replace_snapshot(unknown, changed=False)
            finally:
                unknown_frame.close()
        finally:
            frame.close()

    def test_review_dataclasses_reject_unsupported_supported_items(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,))
        try:
            item = analyze_authorized_frame(
                frame, (), (selection,), source_generation=1, frame_id=1, captured_at_ms=1,
            ).items[0]
            self.assertEqual(item.review_status, "supported")
            for changes in (
                {"model_status": "unknown"},
                {"support_count": 1},
                {"distance": None},
                {"distance": 0.160001},
            ):
                with self.subTest(changes=changes), self.assertRaises(ValueError):
                    replace_snapshot(item, **changes)
        finally:
            frame.close()

    def test_snapshot_rejects_region_mask_and_union_count_inconsistencies(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,))
        try:
            snapshot = analyze_authorized_frame(
                frame, (), (selection,), source_generation=1, frame_id=1, captured_at_ms=1,
            )
            item = snapshot.items[0]
            wrong_region = replace_snapshot(item, pixel_region=(31, 32, 95, 96))
            with self.assertRaises(ValueError):
                replace_snapshot(snapshot, items=(wrong_region,))

            with self.assertRaises(ValueError):
                replace_snapshot(
                    snapshot,
                    masks=(region,),
                    masked_pixels=64 * 64,
                    visible_pixels=snapshot.total_pixels - 64 * 64,
                    reviewed_pixels=0,
                    supported_pixels=0,
                    unreviewed_pixels=snapshot.total_pixels - 64 * 64,
                )

            blocked_without_mask = replace_snapshot(
                item,
                model_status=None,
                review_status="blocked",
                label_id=None,
                confirmed_label=None,
                support_count=0,
                distance=None,
                changed=None,
            )
            with self.assertRaises(ValueError):
                replace_snapshot(snapshot, items=(blocked_without_mask,))

            with self.assertRaises(ValueError):
                replace_snapshot(
                    snapshot,
                    reviewed_pixels=64 * 64 - 1,
                    supported_pixels=64 * 64 - 1,
                    unreviewed_pixels=snapshot.visible_pixels - (64 * 64 - 1),
                )
        finally:
            frame.close()

    def test_unseen_shapes_never_receive_a_confirmed_label(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,), kind="triangle", color=(50, 220, 70))
        try:
            item = analyze_authorized_frame(
                frame, (), (selection,), source_generation=1, frame_id=1, captured_at_ms=1,
            ).items[0]
            self.assertNotEqual(item.review_status, "supported")
            self.assertIsNone(item.label_id)
            self.assertIsNone(item.confirmed_label)
        finally:
            frame.close()

    def test_conflicting_visual_labels_remain_conflict(self):
        region = (32, 32, 96, 96)
        normalized_region = self.normalized(region, self.FRAME_SIZE)
        image = self.icon()
        feature = self.feature(image)
        image.close()
        examples = (
            VisualExample(1, feature, 1, "left", 0, 1, None, normalized_region, "no_action"),
            VisualExample(2, feature, 1, "left", 100, 1, None, normalized_region, "no_action"),
            VisualExample(3, feature, 2, "right", 0, 2, None, normalized_region, "no_action"),
            VisualExample(4, feature, 2, "right", 100, 2, None, normalized_region, "no_action"),
        )
        selection = ScreenReviewSelection(
            1, region, normalized_region, VisualTeachingModel.fit(examples),
        )
        frame = self.frame((region,))
        try:
            item = analyze_authorized_frame(
                frame, (), (selection,), source_generation=1, frame_id=1, captured_at_ms=1,
            ).items[0]
            self.assertEqual(item.model_status, "conflict")
            self.assertEqual(item.review_status, "conflict")
            self.assertIsNone(item.label_id)
            self.assertIsNone(item.confirmed_label)
        finally:
            frame.close()

    def test_compare_marks_only_supported_labels_and_rejects_stale_frames(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        first_frame = self.frame((region,))
        second_frame = self.frame((region,))
        changed_frame = self.frame((region,), kind="cross", color=(25, 90, 220))
        unknown_frame = self.frame((region,), kind="triangle", color=(50, 220, 70))
        try:
            previous = analyze_authorized_frame(
                first_frame, (), (selection,), source_generation=3, frame_id=10, captured_at_ms=20,
            )
            same = analyze_authorized_frame(
                second_frame, (), (selection,), source_generation=3, frame_id=11, captured_at_ms=21,
            )
            changed = analyze_authorized_frame(
                changed_frame, (), (selection,), source_generation=3, frame_id=12, captured_at_ms=22,
            )
            unknown = analyze_authorized_frame(
                unknown_frame, (), (selection,), source_generation=3, frame_id=13, captured_at_ms=23,
            )
            same_result = compare_authorized_frames(previous, same)
            changed_result = compare_authorized_frames(same, changed)
            unknown_result = compare_authorized_frames(changed, unknown)
            self.assertIs(same_result.items[0].changed, False)
            self.assertIs(changed_result.items[0].changed, True)
            self.assertIsNone(unknown_result.items[0].changed)
            self.assertIsNone(previous.items[0].changed)
            with self.assertRaises(ValueError):
                compare_authorized_frames(previous, previous)
            stale_time = replace_snapshot(same, captured_at_ms=20)
            with self.assertRaises(ValueError):
                compare_authorized_frames(previous, stale_time)
        finally:
            first_frame.close()
            second_frame.close()
            changed_frame.close()
            unknown_frame.close()

    def test_label_history_preserves_order_and_unknown_without_exposing_labels(self):
        # OpenAI-Codex
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frames = [self.frame((region,)), self.frame((region,), kind="cross", color=(25, 90, 220)),
                  self.frame((region,), kind="triangle", color=(50, 220, 70))]
        try:
            snapshots = [
                analyze_authorized_frame(frame, (), (selection,), source_generation=3,
                                         frame_id=index + 1, captured_at_ms=(index + 1) * 10)
                for index, frame in enumerate(frames)
            ]
            history = screen_review.screen_review_label_history(snapshots[0], snapshots[1])
            self.assertEqual((history.previous_frame_id, history.previous_captured_at_ms,
                              history.current_frame_id, history.current_captured_at_ms), (1, 10, 2, 20))
            pair = history.pairs[0]
            self.assertEqual((pair.previous_label, pair.current_label, pair.changed),
                             ("warning", "safe", True))
            same = screen_review.screen_review_label_history(
                snapshots[0], replace_snapshot(snapshots[0], frame_id=2, captured_at_ms=20),
            )
            self.assertIs(same.pairs[0].changed, False)
            unknown_item = replace_snapshot(snapshots[1].items[0], review_status="unknown",
                                            model_status="unknown", label_id=None, confirmed_label=None)
            unknown = replace_snapshot(snapshots[1], items=(unknown_item,),
                                       supported_pixels=0)
            pair = screen_review.screen_review_label_history(snapshots[0], unknown).pairs[0]
            self.assertEqual((pair.previous_label, pair.current_label, pair.current_status),
                             ("warning", None, "unknown"))
            self.assertIsNone(pair.changed)
            with self.assertRaises(ValueError):
                screen_review.screen_review_label_history(snapshots[1], snapshots[0])
            with self.assertRaises(ValueError):
                screen_review.screen_review_label_history(
                    snapshots[0], replace_snapshot(snapshots[1], source_generation=4),
                )
        finally:
            for frame in frames:
                frame.close()

    def test_compare_rejects_generation_region_mask_project_and_revision_changes(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,))
        base = analyze_authorized_frame(
            frame, (), (selection,), source_generation=1, frame_id=1, captured_at_ms=1,
        )
        cases = (
            analyze_authorized_frame(frame, (), (selection,), source_generation=2,
                                     frame_id=2, captured_at_ms=2),
            analyze_authorized_frame(frame, ((0, 0, 2, 2),), (selection,), source_generation=1,
                                     frame_id=2, captured_at_ms=2),
        )
        other_region = (40, 32, 104, 96)
        other_selection = self.selection(1, other_region)
        cases += (analyze_authorized_frame(frame, (), (other_selection,), source_generation=1,
                                           frame_id=2, captured_at_ms=2),)
        other_model = self.model(selection.normalized_region, first_label="changed")
        other_selection_revision = ScreenReviewSelection(
            1, region, selection.normalized_region, other_model,
        )
        cases += (analyze_authorized_frame(frame, (), (other_selection_revision,),
                                           source_generation=1, frame_id=2, captured_at_ms=2),)
        try:
            for candidate in cases:
                with self.subTest(candidate=candidate):
                    with self.assertRaises(ValueError):
                        compare_authorized_frames(base, candidate)
        finally:
            frame.close()

    def test_local_patch_shift_bounds_texture_and_crop(self):
        # OpenAI-Codex
        region = (32, 32, 96, 96)
        rng = random.Random(35)
        tile = Image.frombytes("RGB", (64, 64), rng.randbytes(64 * 64 * 3))
        key = b"k" * 32

        def frame(dx=0, dy=0):
            result = Image.new("RGB", self.FRAME_SIZE, (9, 9, 9))
            local = Image.new("RGB", (64, 64))
            try:
                local.paste(tile, (dx, dy))
                result.paste(local, region[:2])
            finally:
                local.close()
            return result

        first = frame()
        try:
            crop = Image.Image.crop
            with patch.object(Image.Image, "crop", autospec=True, side_effect=crop) as crops:
                baseline, shift = screen_review._local_patch_shift(first, region, key, None)
            self.assertIsNotNone(baseline)
            self.assertIsNone(shift)
            self.assertEqual([call.args[1] for call in crops.call_args_list], [(48, 48, 80, 80)])
            for dx, dy in ((0, 0), (8, 0), (-8, 0), (0, 8), (0, -8), (8, -8), (-8, 8),
                           (9, 0), (-9, 0), (0, 9), (0, -9)):
                with self.subTest(dx=dx, dy=dy), frame(dx, dy) as current:
                    _baseline, actual = screen_review._local_patch_shift(current, region, key, baseline)
                    self.assertEqual(actual, (dx, dy) if max(abs(dx), abs(dy)) <= 8 else None)
            with Image.new("RGB", self.FRAME_SIZE, (80, 80, 80)) as flat:
                self.assertEqual(screen_review._local_patch_shift(flat, region, key, baseline), (None, None))
            with Image.new("RGB", self.FRAME_SIZE) as repeat:
                for y in range(128):
                    for x in range(256):
                        value = (0, 90, 180, 255)[(x + y) % 4]
                        repeat.putpixel((x, y), (value, value, value))
                self.assertEqual(screen_review._local_patch_shift(repeat, region, key, baseline), (None, None))
            self.assertEqual(screen_review._local_patch_shift(first, (32, 32, 63, 96), key, baseline),
                             (None, None))
            with frame() as occluded:
                occluded.putpixel((64, 64), (0, 0, 0))
                self.assertIsNone(screen_review._local_patch_shift(occluded, region, key, baseline)[1])
        finally:
            first.close()
            tile.close()

    def test_local_patch_shift_session_clears_if_authorization_changes(self):
        # OpenAI-Codex
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        rng = random.Random(81)
        tile = Image.frombytes("RGB", (64, 64), rng.randbytes(64 * 64 * 3))
        first = Image.new("RGB", self.FRAME_SIZE)
        second = Image.new("RGB", self.FRAME_SIZE)
        first.paste(tile, region[:2])
        second.paste(tile, (region[0] + 4, region[1] - 3))
        session, token = screen_review.ScreenAppearanceSession(), object()
        authorized = [True]

        def review(frame, number):
            return session.review(
                frame, (), (selection,), source_generation=1, frame_id=number,
                captured_at_ms=number, scope_token=token, is_current=lambda: authorized[0],
                include_displacement=True,
            )[0]

        original_shift = screen_review._local_patch_shift

        def revoke(*args):
            result = original_shift(*args)
            authorized[0] = False
            return result

        try:
            review(first, 1)
            shifted = review(second, 2)
            self.assertEqual(session.displacement_for_review(shifted), (4, -3))
            with patch.object(screen_review, "_local_patch_shift", side_effect=revoke):
                with self.assertRaises(PermissionError):
                    review(first, 3)
            self.assertIsNone(session.displacement_for_review(shifted))
            authorized[0] = True
            fresh = review(first, 4)
            self.assertIsNone(session.displacement_for_review(fresh))
        finally:
            session.clear()
            first.close()
            second.close()
            tile.close()

    def test_local_patch_shift_ignores_hidden_rgb_and_requires_fresh_consent(self):
        # OpenAI-Codex
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        rng = random.Random(17)
        first = Image.frombytes("RGBA", self.FRAME_SIZE,
                                rng.randbytes(self.FRAME_SIZE[0] * self.FRAME_SIZE[1] * 4))
        second = first.copy()
        for y in range(48, 80):
            for x in range(48, 80):
                if (x + y) % 5 == 0:
                    first.putpixel((x, y), (255, 0, 0, 0))
                    second.putpixel((x, y), (0, 255, 0, 0))
                else:
                    r, g, b, _a = first.getpixel((x, y))
                    first.putpixel((x, y), (r, g, b, 255))
                    second.putpixel((x, y), (r, g, b, 255))
        session, scope = screen_review.ScreenAppearanceSession(), object()

        def review(image, number, *, token=scope, masks=(), enabled=True, current=lambda: True):
            return session.review(
                image, masks, (selection,), source_generation=1, frame_id=number,
                captured_at_ms=number, scope_token=token, is_current=current,
                include_displacement=enabled,
            )

        try:
            initial, _ = review(first, 1)
            self.assertIsNone(session.displacement_for_review(initial))
            self.assertEqual(session.displacement_status_for_review(initial), "needs_second")
            current, changes = review(second, 2)
            self.assertEqual(session.displacement_for_review(current), (0, 0))
            self.assertEqual(session.displacement_status_for_review(current), "matched")
            self.assertIsNone(session.displacement_for_review(initial))
            self.assertEqual(changes, ((1, False),))
            review(first, 3, enabled=False)
            current, _ = review(second, 4)
            self.assertIsNone(session.displacement_for_review(current))
            current, _ = review(first, 5, token=object())
            self.assertIsNone(session.displacement_for_review(current))
            with patch.object(screen_review, "_local_patch_shift") as patch_shift:
                current, _ = review(second, 6, token=object(), masks=((32, 32, 34, 34),))
                patch_shift.assert_not_called()
                self.assertIsNone(session.displacement_for_review(current))
                self.assertEqual(session.displacement_status_for_review(current), "blocked")
            with self.assertRaises(PermissionError):
                review(first, 7, current=lambda: False)
            current, _ = review(first, 8)
            self.assertIsNone(session.displacement_for_review(current))
            selection = self.selection(1, (32, 32, 60, 96))
            current, _ = review(first, 9, token=object())
            self.assertEqual(session.displacement_status_for_review(current), "too_small")
            selection = self.selection(1, region)
            with Image.new("RGBA", self.FRAME_SIZE, (70, 70, 70, 255)) as flat:
                current, _ = review(flat, 10, token=object())
                self.assertEqual(session.displacement_status_for_review(current), "unavailable")
        finally:
            session.clear()
            first.close()
            second.close()

    def test_appearance_session_separates_label_and_visible_pixels(self):
        # OpenAI-Codex
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        session = screen_review.ScreenAppearanceSession()
        scope = object()
        frames = [
            self.frame((region,)),
            self.frame((region,)),
            self.frame((region,)),
            self.frame((region,), kind="cross", color=(25, 90, 220)),
        ]
        frames[1].putpixel((33, 33), (21, 20, 20))
        frames[2].putpixel((33, 33), (21, 20, 20))

        def review(index):
            return session.review(
                frames[index], (), (selection,), source_generation=1, frame_id=index + 1,
                captured_at_ms=index + 1, scope_token=scope, is_current=lambda: True,
            )

        try:
            first, appearance = review(0)
            self.assertIsNone(first.items[0].changed)
            self.assertEqual(appearance, ((1, None),))
            second, appearance = review(1)
            self.assertIs(second.items[0].changed, False)
            self.assertEqual(appearance, ((1, True),))
            third, appearance = review(2)
            self.assertIs(third.items[0].changed, False)
            self.assertEqual(appearance, ((1, False),))
            fourth, appearance = review(3)
            self.assertIs(fourth.items[0].changed, True)
            self.assertEqual(appearance, ((1, True),))
            self.assertNotIn("digest", repr(session))
            import pickle
            with self.assertRaises(TypeError):
                pickle.dumps(session)
        finally:
            session.clear()
            for frame in frames:
                frame.close()

    def test_appearance_session_excludes_masked_and_hidden_pixels(self):
        # OpenAI-Codex
        region = (32, 32, 96, 96)
        blocked = (128, 32, 192, 96)
        selections = (self.selection(1, region), self.selection(2, blocked))
        base = self.frame((region, blocked))
        first, second = base.convert("RGBA"), base.convert("RGBA")
        first.putpixel((33, 33), (255, 0, 0, 0))
        second.putpixel((33, 33), (0, 255, 0, 0))
        second.putpixel((130, 34), (255, 255, 255, 255))
        second.putpixel((1, 1), (255, 255, 255, 255))
        session, scope = screen_review.ScreenAppearanceSession(), object()
        try:
            with patch.object(screen_review, "_appearance_digest",
                              wraps=screen_review._appearance_digest) as digest:
                for index, frame in enumerate((first, second), 1):
                    snapshot, changes = session.review(
                        frame, ((128, 32, 140, 45),), selections,
                        source_generation=1, frame_id=index, captured_at_ms=index,
                        scope_token=scope, is_current=lambda: True,
                    )
                self.assertEqual(digest.call_count, 2)
                self.assertTrue(all(call.args[1] == region for call in digest.call_args_list))
            self.assertEqual(snapshot.items[1].review_status, "blocked")
            self.assertEqual(changes, ((1, False), (2, None)))
        finally:
            session.clear()
            first.close()
            second.close()
            base.close()

    def test_appearance_session_clears_on_stale_scope_failure_and_revocation(self):
        # OpenAI-Codex
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,))
        session, scope = screen_review.ScreenAppearanceSession(), object()

        def review(frame_id, token=scope, generation=1, masks=(), current=lambda: True, selected=None):
            return session.review(
                frame, masks, selected or (selection,), source_generation=generation,
                frame_id=frame_id, captured_at_ms=frame_id, scope_token=token, is_current=current,
            )

        try:
            review(1)
            with patch.object(screen_review, "analyze_authorized_frame",
                              wraps=screen_review.analyze_authorized_frame) as analyze:
                with self.assertRaises(ValueError):
                    review(1)
                analyze.assert_not_called()
            self.assertEqual(review(2)[1], ((1, None),))
            with patch.object(screen_review, "analyze_authorized_frame",
                              wraps=screen_review.analyze_authorized_frame) as analyze:
                with self.assertRaises(ValueError):
                    review(3, generation=2)
                analyze.assert_not_called()
            self.assertEqual(review(4)[1], ((1, None),))
            with self.assertRaises(ValueError):
                review(5, masks=((0, 0, 2, 2),))
            self.assertEqual(review(6)[1], ((1, None),))
            other = self.selection(1, (40, 32, 104, 96))
            with self.assertRaises(ValueError):
                review(7, selected=(other,))
            self.assertEqual(review(8, token=object())[1], ((1, None),))
            with self.assertRaises(PermissionError):
                review(9, token="not an opaque token")
            self.assertEqual(review(9)[1], ((1, None),))
            calls = iter((True, True, False))
            with self.assertRaises(PermissionError):
                review(10, current=lambda: next(calls))
            self.assertEqual(review(11)[1], ((1, None),))
            with self.assertRaises(PermissionError):
                review(12, current=lambda: False)
            self.assertEqual(review(13)[1], ((1, None),))
            session.clear()
            self.assertEqual(review(14)[1], ((1, None),))
        finally:
            session.clear()
            frame.close()

    def test_single_pixel_translation_can_recover_using_one_shift_direction(self):
        region = (32, 32, 96, 96)
        selection = self.selection(1, region)
        frame = self.frame((region,), offset=(-1, 0))
        original = screen_review._shifted_support_count
        shifts = []

        def tracked(crop, dx, dy, examples, label_id):
            shifts.append((dx, dy))
            return original(crop, dx, dy, examples, label_id)

        try:
            with patch.object(screen_review, "_shifted_support_count", side_effect=tracked):
                item = analyze_authorized_frame(
                    frame, (), (selection,), source_generation=1,
                    frame_id=1, captured_at_ms=1,
                ).items[0]
            self.assertEqual(item.model_status, "supported")
            self.assertEqual(item.review_status, "supported")
            self.assertEqual(shifts, [(1, 0)])
        finally:
            frame.close()

    def test_luma_support_counts_later_qualified_examples_without_mixing_positions(self):
        image = self.icon()
        feature = self.feature(image)
        image.close()
        bad_luma = list(feature.luma_grid)
        bad_luma[0] = min(255, bad_luma[0] + 80)
        bad_feature = VisualFeature(
            tuple(bad_luma), feature.chroma_grid, feature.aspect_ratio_milli,
            feature.mean_luminance_q255, feature.contrast_q255, feature.pillow_version,
        )
        candidates = (
            (0.01, SimpleNamespace(feature=bad_feature, example_id=1)),
            (0.02, SimpleNamespace(feature=bad_feature, example_id=2)),
            (0.03, SimpleNamespace(feature=feature, example_id=3)),
            (0.04, SimpleNamespace(feature=feature, example_id=4)),
        )
        accepted = screen_review._luma_supported_rows(feature, candidates, shifted=False)
        self.assertEqual([row.example_id for _, row in accepted], [3, 4])
        shifted_accepted = screen_review._luma_supported_rows(feature, candidates, shifted=True)
        self.assertEqual([row.example_id for _, row in shifted_accepted], [3, 4])

    def test_shift_support_is_not_pooled_across_positions_and_stops_at_first_match(self):
        image = self.icon()
        feature = self.feature(image)
        image.close()
        one_original = ((0.1, SimpleNamespace(feature=feature, example_id=1)),)
        queried = SimpleNamespace(label_id=1)
        calls = []

        def one_each(crop, dx, dy, examples, label_id):
            calls.append((dx, dy))
            return 1

        with patch.object(screen_review, "_shifted_support_count", side_effect=one_each):
            passed, count = screen_review._calibration_result(
                None, feature, queried, one_original, (),
            )
        self.assertFalse(passed)
        self.assertEqual(count, 1)
        self.assertEqual(calls, [(1, 0), (-1, 0), (0, 1), (0, -1)])

        calls.clear()

        def second_shift_only(crop, dx, dy, examples, label_id):
            calls.append((dx, dy))
            return 2 if (dx, dy) == (-1, 0) else 0

        with patch.object(screen_review, "_shifted_support_count", side_effect=second_shift_only):
            passed, count = screen_review._calibration_result(
                None, feature, queried, one_original, (),
            )
        self.assertTrue(passed)
        self.assertEqual(count, 2)
        self.assertEqual(calls, [(1, 0), (-1, 0)])

    def test_brightness_and_scale_variants_are_checked_without_false_labels(self):
        frame_size = (256, 256)
        region = (32, 32, 160, 160)
        normalized_region = self.normalized(region, frame_size)
        first_image = self.icon(size=64)
        second_image = self.icon("cross", (25, 90, 220), size=64)
        first_feature, second_feature = self.feature(first_image), self.feature(second_image)
        first_image.close()
        second_image.close()
        model = self.model(normalized_region, first_feature, second_feature)
        base_icon = self.icon(size=64)
        scaled = base_icon.resize((128, 128), Image.Resampling.NEAREST)
        bright = scaled.point(lambda value: min(255, round(value * 1.15)))
        dark = scaled.point(lambda value: round(value * 0.75))
        snapshots = []
        for image in (scaled, bright, dark):
            frame = Image.new("RGB", frame_size, (20, 20, 20))
            frame.paste(image, (region[0], region[1]))
            try:
                selection = ScreenReviewSelection(1, region, normalized_region, model)
                snapshots.append(analyze_authorized_frame(
                    frame, (), (selection,), source_generation=5,
                    frame_id=len(snapshots) + 1, captured_at_ms=len(snapshots) + 1,
                ))
            finally:
                frame.close()
        self.assertTrue(all(snapshot.items[0].review_status == "supported" for snapshot in snapshots))
        self.assertTrue(all(snapshot.items[0].confirmed_label == "warning" for snapshot in snapshots))
        base_icon.close()
        scaled.close()
        bright.close()
        dark.close()

    def test_chroma_gate_rejects_same_shape_color_drift_and_strong_color_to_gray(self):
        region = (32, 32, 96, 96)
        normalized_region = self.normalized(region, self.FRAME_SIZE)
        red_image = self.icon("eight", (220, 30, 30))
        golden_image = self.icon("eight", (200, 70, 30))
        green_image = self.icon("eight", (30, 220, 30))
        gray_image = self.icon("eight", (135, 135, 135))
        try:
            red = self.feature(red_image)
            golden = self.feature(golden_image)
            green = self.feature(green_image)
            gray = self.feature(gray_image)
            self.assertTrue(_chroma_consistent(red, red))
            self.assertFalse(_chroma_consistent(red, golden))
            self.assertFalse(_chroma_consistent(red, green))
            self.assertFalse(_chroma_consistent(red, gray))

            blue_cross_image = self.icon("cross", (25, 90, 220))
            blue_cross = self.feature(blue_cross_image)
            blue_cross_image.close()
            examples = (
                VisualExample(1, red, 1, "warning", 0, 1, None,
                              normalized_region, "no_action"),
                VisualExample(2, golden, 1, "warning", 100, 1, None,
                              normalized_region, "no_action"),
                VisualExample(3, blue_cross, 2, "safe", 0, 2, None,
                              normalized_region, "no_action"),
                VisualExample(4, blue_cross, 2, "safe", 100, 2, None,
                              normalized_region, "no_action"),
            )
            model = VisualTeachingModel.fit(examples)
            frame = self.frame((region,), color=(220, 30, 30))
            selection = ScreenReviewSelection(1, region, normalized_region, model)
            try:
                item = analyze_authorized_frame(
                    frame, (), (selection,), source_generation=1,
                    frame_id=1, captured_at_ms=1,
                ).items[0]
                self.assertEqual(item.model_status, "supported")
                self.assertEqual(item.review_status, "manual_review")
                self.assertEqual(item.support_count, 1)
                self.assertIsNone(item.label_id)
                self.assertIsNone(item.confirmed_label)
            finally:
                frame.close()

            strong_color_model = self.model(normalized_region, red, blue_cross)
            gray_frame = self.frame((region,), color=(135, 135, 135))
            try:
                gray_item = analyze_authorized_frame(
                    gray_frame, (), (self.selection(1, region, model=strong_color_model),),
                    source_generation=1, frame_id=2, captured_at_ms=2,
                ).items[0]
                self.assertNotEqual(gray_item.review_status, "supported")
                self.assertIsNone(gray_item.label_id)
                self.assertIsNone(gray_item.confirmed_label)
            finally:
                gray_frame.close()
        finally:
            red_image.close()
            golden_image.close()
            green_image.close()
            gray_image.close()

    def test_near_gray_chroma_is_ignored_but_fewer_than_two_strict_examples_abstains(self):
        gray_a_image = self.icon("eight", (135, 135, 135))
        gray_b_image = self.icon("eight", (140, 138, 137))
        red_image = self.icon("eight", (220, 30, 30))
        try:
            gray_a = self.feature(gray_a_image)
            gray_b = self.feature(gray_b_image)
            red = self.feature(red_image)
            self.assertTrue(_chroma_consistent(gray_a, gray_b))

            region = (32, 32, 96, 96)
            normalized_region = self.normalized(region, self.FRAME_SIZE)
            blue_cross_image = self.icon("cross", (25, 90, 220))
            blue_cross = self.feature(blue_cross_image)
            blue_cross_image.close()
            examples = (
                VisualExample(1, gray_a, 1, "gray", 0, 1, None,
                              normalized_region, "no_action"),
                VisualExample(2, gray_b, 1, "gray", 100, 1, None,
                              normalized_region, "no_action"),
                VisualExample(3, blue_cross, 2, "safe", 0, 2, None,
                              normalized_region, "no_action"),
                VisualExample(4, blue_cross, 2, "safe", 100, 2, None,
                              normalized_region, "no_action"),
            )
            model = VisualTeachingModel.fit(examples)
            frame = self.frame((region,), color=(135, 135, 135))
            selection = ScreenReviewSelection(1, region, normalized_region, model)
            try:
                item = analyze_authorized_frame(
                    frame, (), (selection,), source_generation=1,
                    frame_id=1, captured_at_ms=1,
                ).items[0]
                self.assertEqual(item.review_status, "supported")
                self.assertEqual(item.confirmed_label, "gray")
            finally:
                frame.close()
        finally:
            gray_a_image.close()
            gray_b_image.close()
            red_image.close()

    def test_small_color_detail_threshold_and_alpha_hidden_rgb(self):
        def image_with_vivid_pixels(count, *, mode="RGB"):
            fill = (100, 100, 100) if mode == "RGB" else (100, 100, 100, 255)
            image = Image.new(mode, (24, 16), fill)
            pixels = image.load()
            vivid = (255, 0, 0) if mode == "RGB" else (255, 0, 0, 255)
            for index in range(count):
                pixels[index % 24, index // 24] = vivid
            return image

        none = image_with_vivid_pixels(0)
        below = image_with_vivid_pixels(15)
        exact = image_with_vivid_pixels(16)
        above = image_with_vivid_pixels(17)
        hidden = Image.new("RGBA", (24, 16), (100, 100, 100, 255))
        for index in range(32):
            hidden.putpixel((index % 24, index // 24), (255, 0, 0, 0))
        try:
            self.assertFalse(screen_review._has_underresolved_color_detail(none))
            self.assertTrue(screen_review._has_underresolved_color_detail(below))
            self.assertFalse(screen_review._has_underresolved_color_detail(exact))
            self.assertFalse(screen_review._has_underresolved_color_detail(above))
            self.assertFalse(screen_review._has_underresolved_color_detail(hidden))
        finally:
            for image in (none, below, exact, above, hidden):
                image.close()

    def test_color_detail_histogram_matches_pixel_reference_at_threshold_edges(self):
        def reference(image):
            rgba = image.convert("RGBA")
            black = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
            visible = Image.alpha_composite(black, rgba).convert("RGB")
            try:
                pixels = visible.load()
                vivid = 0
                for y in range(visible.height):
                    for x in range(visible.width):
                        red, green, blue = pixels[x, y]
                        vivid += max(red, green, blue) - min(red, green, blue) >= 64
                return 0 < vivid * 24 < image.size[0] * image.size[1]
            finally:
                visible.close()
                black.close()
                rgba.close()

        grayscale = Image.new("L", (24, 16), 100)
        rgb_edges = Image.new("RGB", (24, 16), (100, 100, 100))
        rgb_edges.putpixel((0, 0), (163, 100, 100))
        rgb_edges.putpixel((1, 0), (164, 100, 100))
        rgb_edges.putpixel((2, 0), (165, 100, 100))
        hidden = Image.new("RGBA", (24, 16), (100, 100, 100, 255))
        partial_below = Image.new("RGBA", (24, 16), (100, 100, 100, 255))
        partial_exact = Image.new("RGBA", (24, 16), (100, 100, 100, 255))
        partial_above = Image.new("RGBA", (24, 16), (100, 100, 100, 255))
        for index in range(17):
            hidden.putpixel((index, 0), (255, 0, 0, 0))
        for image, count in ((partial_below, 15), (partial_exact, 16), (partial_above, 17)):
            for index in range(count):
                image.putpixel((index, 0), (255, 0, 0, 128))
        cases = (grayscale, rgb_edges, hidden, partial_below, partial_exact, partial_above)
        try:
            self.assertFalse(screen_review._has_underresolved_color_detail(grayscale))
            self.assertTrue(screen_review._has_underresolved_color_detail(rgb_edges))
            self.assertFalse(screen_review._has_underresolved_color_detail(hidden))
            self.assertTrue(screen_review._has_underresolved_color_detail(partial_below))
            self.assertFalse(screen_review._has_underresolved_color_detail(partial_exact))
            self.assertFalse(screen_review._has_underresolved_color_detail(partial_above))
            for image in cases:
                with self.subTest(mode=image.mode, size=image.size):
                    self.assertEqual(
                        screen_review._has_underresolved_color_detail(image), reference(image),
                    )
        finally:
            for image in cases:
                image.close()

    def test_small_vivid_icon_is_manual_review_with_reason_and_no_label(self):
        region = (32, 32, 96, 96)
        normalized_region = self.normalized(region, self.FRAME_SIZE)
        small_image = self.icon("small", (220, 30, 30))
        other_image = self.icon("cross", (25, 90, 220))
        try:
            small_feature = self.feature(small_image)
            other_feature = self.feature(other_image)
        finally:
            small_image.close()
            other_image.close()
        model = self.model(normalized_region, small_feature, other_feature)
        frame = self.frame((region,), kind="small", color=(220, 30, 30))
        try:
            item = analyze_authorized_frame(
                frame, (), (self.selection(1, region, model=model),),
                source_generation=1, frame_id=1, captured_at_ms=1,
            ).items[0]
            self.assertEqual(item.model_status, "supported")
            self.assertEqual(item.review_status, "manual_review")
            self.assertEqual(item.review_reason, "small_color_detail")
            self.assertIsNone(item.label_id)
            self.assertIsNone(item.confirmed_label)
        finally:
            frame.close()

    def test_eight_projects_are_allowed_but_nine_are_rejected(self):
        frame_size = (256, 128)
        regions = tuple(
            (column * 64, row * 64, (column + 1) * 64, (row + 1) * 64)
            for row in range(2) for column in range(4)
        )
        frame = self.frame(regions, frame_size=frame_size)
        selections = tuple(self.selection(index + 1, region, frame_size)
                           for index, region in enumerate(regions))
        try:
            snapshot = analyze_authorized_frame(
                frame, (), selections, source_generation=1, frame_id=1, captured_at_ms=1,
            )
            self.assertEqual(len(snapshot.items), 8)
            self.assertTrue(all(item.review_status == "supported" for item in snapshot.items))
            with self.assertRaises(ValueError):
                analyze_authorized_frame(
                    frame, (), selections + (self.selection(9, regions[0], frame_size),),
                    source_generation=1, frame_id=2, captured_at_ms=2,
                )
        finally:
            frame.close()


def replace_snapshot(snapshot, **changes):
    from dataclasses import replace
    return replace(snapshot, **changes)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
