"""Synthetic tests for read-only action evidence from a located patch. OpenAI-Codex_SourceCode03."""

from contextlib import closing
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
import sys
from threading import Event, Thread
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import located_action_review as review
from shadowplayer_worker.app.visual_frame_search_ui import FrameSearchOutcome, make_frame_search_snapshot
from shadowplayer_worker.teaching import visual_teaching as teaching


_SIZE = (160, 96)
_ORIGIN = (8, 8, 40, 40)
_LOCATED = (88, 40, 120, 72)
_SELECTED = (80, 32, 136, 80)
_ANCHOR = (8 / 160, 8 / 96, 40 / 160, 40 / 96)
_ACTIONS = (("keyboard", -1.0), ("keyboard", -1.0),
            ("mouse", 0.25), ("mouse", 0.25), ("controller", 0.0), ("controller", 0.0))


class LocatedActionReviewTests(unittest.TestCase):
    def fixture(self, *, actions=_ACTIONS, other_at_result=False, label_conflict=False):
        with (closing(Image.new("RGB", (32, 32), (20, 20, 20))) as icon,
              closing(Image.new("RGB", (32, 32), (215, 225, 225))) as other):
            draw = ImageDraw.Draw(icon)
            draw.rectangle((13, 3, 18, 28), fill=(244, 150, 40))
            draw.rectangle((3, 13, 28, 18), fill=(244, 150, 40))
            draw = ImageDraw.Draw(other)
            draw.rectangle((0, 0, 15, 31), fill=(20, 50, 200))
            feature = teaching.extract_masked_region_feature(icon, mask_applied=True)
            alternate = teaching.extract_masked_region_feature(other, mask_applied=True)
            rows = [
                teaching.VisualExample(index + 1, feature, 1, "primary", index * 25, 1, action, _ANCHOR, source)
                for index, (source, action) in enumerate(actions)
            ]
            for index in range(2):
                rows.append(teaching.VisualExample(
                    len(rows) + 1, feature if label_conflict else alternate, 2, "secondary",
                    index * 25, 2, None, _ANCHOR, "no_action",
                ))
            model = teaching.VisualTeachingModel.fit(rows)
            frame = Image.new("RGB", _SIZE, (20, 20, 20))
            self.addCleanup(frame.close)
            frame.paste(other, _ORIGIN[:2])
            frame.paste(other if other_at_result else icon, _LOCATED[:2])
        frame.info["comment"] = "synthetic fixture metadata"
        scope, project, selection = object(), object(), object()
        snapshot = make_frame_search_snapshot(
            source_generation=1, source=scope, scope_revision=1, page_revision=1, frame_id=1,
            captured_at_ms=0, masked_frame=frame, masks=(), project_slot=1, project=project,
            model=model, label_id=1, search_region=_SELECTED, selection_identity=id(selection),
        )
        # This fixture supplies the already-sanitized output of the separate frame-search stage.
        outcome = FrameSearchOutcome("supported", "Synthetic result", _LOCATED, 2, 0.0, 0.1, 10, 7, 7)
        return frame, model, snapshot, outcome

    def wait_for_exit(self, coordinator):
        coordinator._worker.join(4)
        self.assertFalse(coordinator.busy)

    def finish(self, coordinator, token, snapshot, outcome, source):
        self.wait_for_exit(coordinator)
        result = coordinator.poll(token, snapshot, outcome, source)
        self.assertIsInstance(result, review.LocatedActionResult)
        self.assertIsNone(coordinator.poll(token, snapshot, outcome, source))
        return result

    def test_located_patch_uses_distinct_sources_and_keeps_exact_zero(self):
        frame, model, snapshot, outcome = self.fixture()
        original_bytes = frame.tobytes()
        with closing(frame.crop(_LOCATED)) as patch_image:
            located_bytes = patch_image.tobytes()
            feature = teaching.extract_masked_region_feature(patch_image, mask_applied=True)
        model.observe(0, feature, action_source="keyboard")
        archive = model.to_dict()
        examples = model.examples
        captured = []
        extract = teaching.extract_masked_region_feature

        def capture(image, *, mask_applied):
            captured.append((image, image.size, dict(image.info), image.tobytes(), mask_applied))
            return extract(image, mask_applied=mask_applied)

        coordinator = review.LocatedActionReview()
        with patch.object(teaching, "extract_masked_region_feature", side_effect=capture):
            for source, value in (("keyboard", -1.0), ("mouse", 0.25), ("controller", 0.0)):
                with self.subTest(source=source):
                    with closing(frame.copy()) as masked:
                        token = coordinator.start(snapshot, outcome, masked, model, source)
                        self.assertEqual(masked.tobytes(), original_bytes)
                    result = self.finish(coordinator, token, replace(snapshot), outcome, source)
                    self.assertEqual(result, review.LocatedActionResult("supported", source, 2, value))
                    self.assertIs(type(result.value), float)
                    with self.assertRaises(FrozenInstanceError):
                        result.value = None
        self.assertEqual(frame.tobytes(), original_bytes)
        self.assertEqual(frame.info, {"comment": "synthetic fixture metadata"})
        self.assertIs(model.examples, examples)
        self.assertEqual(model.to_dict(), archive)
        self.assertEqual(model._last_timestamp_ms, 0)
        self.assertEqual(len(captured), 3)
        for image, size, metadata, pixels, mask_applied in captured:
            self.assertEqual((size, metadata, pixels), ((32, 32), {}, located_bytes))
            self.assertIs(mask_applied, True)
            with self.assertRaises(ValueError):
                image.getpixel((0, 0))

    def test_insufficient_conflicting_and_wrong_label_results_have_no_value(self):
        cases = (
            ("one example", {"actions": (("keyboard", -1.0), ("mouse", -1.0))}, "insufficient", 1),
            ("opposing directions", {"actions": (("keyboard", -1.0), ("keyboard", 1.0))}, "conflict", 2),
            ("labels disagree", {"label_conflict": True}, "conflict", 0),
            ("different label", {"other_at_result": True}, "unknown", 0),
        )
        for name, options, status, count in cases:
            with self.subTest(case=name):
                frame, model, snapshot, outcome = self.fixture(**options)
                coordinator = review.LocatedActionReview()
                token = coordinator.start(snapshot, outcome, frame, model, "keyboard")
                self.assertEqual(
                    self.finish(coordinator, token, snapshot, outcome, "keyboard"),
                    review.LocatedActionResult(status, "keyboard", count, None),
                )

    def test_requires_completed_scales_and_a_contained_unmasked_patch(self):
        frame, model, snapshot, outcome = self.fixture()
        coordinator = review.LocatedActionReview()
        full = replace(snapshot, search_region=None, selection_identity=None)
        full_outcome = replace(outcome, completed_scales=5, planned_scales=5)
        masked_result = replace(full, masks=(_LOCATED,))
        masked_anchor = replace(full, masks=(_ORIGIN,))
        cases = (
            (snapshot, replace(outcome, completed_scales=6)),
            (snapshot, replace(outcome, elapsed_ms=2_501)),
            (snapshot, replace(outcome, status="unchanged")),
            (snapshot, replace(outcome, region=(79, 40, 111, 72))),
            (snapshot, replace(outcome, region=(88, 40, 100, 72))),
            (snapshot, replace(outcome, region=(140, 80, 172, 112))),
            (snapshot, FrameSearchOutcome("ambiguous", "Synthetic result", None, 0, None, None, 10, 7, 7)),
            (masked_result, full_outcome),
            (masked_anchor, full_outcome),
        )
        for current, result in cases:
            with self.subTest(snapshot=current, outcome=result), self.assertRaises(ValueError):
                coordinator.start(current, result, frame, model, "keyboard")
        with (closing(Image.new("RGB", (20, 20))) as wrong_size, self.assertRaises(ValueError)):
            coordinator.start(snapshot, outcome, wrong_size, model, "keyboard")
        with self.assertRaises(ValueError):
            coordinator.start(snapshot, outcome, frame, teaching.VisualTeachingModel.fit(model.examples), "keyboard")
        with self.assertRaises(ValueError):
            coordinator.start(snapshot, outcome, frame, model, "no_action")
        self.assertFalse(coordinator.busy)

        with closing(frame.crop(_LOCATED)) as located:
            frame.paste(located, _ORIGIN[:2])
        unchanged = replace(full_outcome, status="unchanged", region=_ORIGIN)
        token = coordinator.start(full, unchanged, frame, model, "mouse")
        result = self.finish(coordinator, token, full, unchanged, "mouse")
        self.assertEqual(result, review.LocatedActionResult("supported", "mouse", 2, 0.25))

    def test_transparent_patch_and_changed_model_revision_are_rejected(self):
        frame, model, snapshot, outcome = self.fixture()
        coordinator = review.LocatedActionReview()
        with closing(frame.convert("RGBA")) as masked:
            masked.putpixel(_LOCATED[:2], (8, 9, 10, 254))
            token = coordinator.start(snapshot, outcome, masked, model, "keyboard")
        self.assertEqual(
            self.finish(coordinator, token, snapshot, outcome, "keyboard"),
            review.LocatedActionResult("unknown", "keyboard", 0, None),
        )
        changed = replace(snapshot, model_revision="0" * 64)
        token = coordinator.start(changed, outcome, frame, model, "keyboard")
        self.assertEqual(
            self.finish(coordinator, token, changed, outcome, "keyboard"),
            review.LocatedActionResult("stale", "keyboard", 0, None),
        )

    def test_poll_requires_current_snapshot_same_outcome_and_same_source(self):
        frame, model, snapshot, outcome = self.fixture()
        coordinator = review.LocatedActionReview()
        cases = (
            (replace(snapshot, frame_id=2), outcome, "keyboard"),
            (snapshot, replace(outcome), "keyboard"),
            (snapshot, outcome, "mouse"),
        )
        for current, result, source in cases:
            token = coordinator.start(snapshot, outcome, frame, model, "keyboard")
            self.assertIsNone(coordinator.poll(token - 1, snapshot, outcome, "keyboard"))
            self.wait_for_exit(coordinator)
            self.assertEqual(
                coordinator.poll(token, current, result, source),
                review.LocatedActionResult("stale", "keyboard", 0, None),
            )
            self.assertIsNone(coordinator.poll(token, snapshot, outcome, "keyboard"))

    def test_cancel_and_timeout_do_not_release_a_live_worker_slot(self):
        frame, model, snapshot, outcome = self.fixture()
        for timed_out in (False, True):
            with self.subTest(timed_out=timed_out):
                coordinator = review.LocatedActionReview()
                entered, release = Event(), Event()
                captured = []
                clock = [10.0]
                extract = teaching.extract_masked_region_feature

                def hold(image, *, mask_applied):
                    captured.append(image)
                    entered.set()
                    if not release.wait(4):
                        raise ValueError("Synthetic worker did not receive its release")
                    return extract(image, mask_applied=mask_applied)

                with (patch.object(review, "monotonic", side_effect=lambda: clock[0]),
                      patch.object(teaching, "extract_masked_region_feature", side_effect=hold)):
                    token = coordinator.start(snapshot, outcome, frame, model, "keyboard")
                    try:
                        self.assertTrue(entered.wait(3))
                        self.assertIsNone(coordinator.poll(token, snapshot, outcome, "keyboard"))
                        if timed_out:
                            clock[0] += 2.5
                            self.assertEqual(
                                coordinator.poll(token, snapshot, outcome, "keyboard"),
                                review.LocatedActionResult("timeout", "keyboard", 0, None),
                            )
                        else:
                            coordinator.cancel()
                        self.assertTrue(coordinator.busy)
                        with self.assertRaises(RuntimeError):
                            coordinator.start(snapshot, outcome, frame, model, "mouse")
                    finally:
                        release.set()
                        self.wait_for_exit(coordinator)
                self.assertIsNone(coordinator.poll(token, snapshot, outcome, "keyboard"))
                with self.assertRaises(ValueError):
                    captured[0].getpixel((0, 0))

    def test_worker_errors_and_invalid_clock_cannot_return_a_value(self):
        frame, model, snapshot, outcome = self.fixture()
        coordinator = review.LocatedActionReview()
        copied, released_before_fit = [], []
        extract = teaching.extract_masked_region_feature

        def remember(image, *, mask_applied):
            copied.append(image)
            return extract(image, mask_applied=mask_applied)

        def fail_fit(_examples):
            try:
                copied[0].getpixel((0, 0))
            except ValueError:
                released_before_fit.append(True)
            else:
                released_before_fit.append(False)
            raise RuntimeError("synthetic detail")

        with (patch.object(teaching, "extract_masked_region_feature", side_effect=remember),
              patch.object(teaching.VisualTeachingModel, "fit", side_effect=fail_fit)):
            token = coordinator.start(snapshot, outcome, frame, model, "keyboard")
            result = self.finish(coordinator, token, snapshot, outcome, "keyboard")
        self.assertEqual(released_before_fit, [True])
        self.assertEqual(result, review.LocatedActionResult("error", "keyboard", 0, None))
        self.assertNotIn("synthetic detail", repr(result))

        with patch.object(review, "monotonic", return_value=float("nan")), self.assertRaises(RuntimeError):
            coordinator.start(snapshot, outcome, frame, model, "keyboard")
        with patch.object(review, "monotonic", return_value=10.0) as clock:
            token = coordinator.start(snapshot, outcome, frame, model, "keyboard")
            self.wait_for_exit(coordinator)
            clock.return_value = 9.0
            self.assertEqual(
                coordinator.poll(token, snapshot, outcome, "keyboard"),
                review.LocatedActionResult("error", "keyboard", 0, None),
            )

    def test_owner_thread_only(self):
        coordinator = review.LocatedActionReview()
        errors = []

        def cancel_from_other_thread():
            try:
                coordinator.cancel()
            except RuntimeError as error:
                errors.append(type(error))

        worker = Thread(target=cancel_from_other_thread, daemon=True)
        worker.start()
        worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [RuntimeError])
