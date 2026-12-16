"""Synthetic local location checks. OpenAI-Codex."""

from dataclasses import replace
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.perception import observation_locator as locator
from shadowplayer_worker.perception.scope_reading import verify_scope_reading, ScopeMaskIntersectionError
from shadowplayer_worker.perception.visual_screen_review import FrameReviewItem, FrameReviewSnapshot

try:
    from PIL import Image
except ImportError:
    Image = None


def text_row(text, bounds, confidence=0.95, value=None):
    return SimpleNamespace(text=text, language="en", bounds=bounds, confidence=confidence, value=value)


def event_row(bounds, confidence=0.95):
    return SimpleNamespace(name="change", meaning="A change is visible.", order=0,
                           bounds=bounds, confidence=confidence)


def verified(text=(), events=(), masks=()):
    return verify_scope_reading(text, events, source_size=(100, 50), png_size=(20, 10), masks=masks)


def snapshot():
    first = FrameReviewItem(
        1, (0, 0, 50, 25), (0, 0, 0.5, 0.5), "a" * 64,
        "supported", "supported", 1, "ready", 2, 0.0, None,
    )
    second = FrameReviewItem(
        2, (50, 25, 100, 50), (0.5, 0.5, 1, 1), "b" * 64,
        "unknown", "unknown", None, None, 0, None, None,
    )
    return FrameReviewSnapshot(
        1, 2, 3, (100, 50), ((75, 0, 100, 25),), (first, second),
        5000, 625, 4375, 2500, 1250, 1875,
    )


class LocatorTests(unittest.TestCase):
    def assert_code(self, code, callback, *args, **kwargs):
        with self.assertRaises(locator.LocatorError) as caught:
            callback(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_ai_uses_source_coordinates_and_never_copies_text(self):
        result = verified((text_row("Private words", (0.1, 0.2, 0.2, 0.4)),),
                          (event_row((0.5, 0.5, 0.1, 0.2)),))
        for modality in ("vision", "scope_reading"):
            for row in result.observations:
                with self.subTest(modality=modality, kind=row.kind):
                    loc = locator.ai_location(result, row, modality=modality, source_size=(100, 50))
                    self.assertEqual(loc.box, row.source_box)
                    self.assertNotEqual(loc.box, row.png_box)
                    self.assertEqual(loc.status, "model_reported")
                    self.assertNotIn("Private words", locator.describe_location(loc))
                    self.assertIsNone(loc.label)
                    self.assertIn("Model-reported confidence", locator.describe_location(loc))

    def test_ai_refusal_low_evidence_conflict_and_masks(self):
        low = verified((text_row("Score: 12", (0.1, 0.2, 0.2, 0.4), 0.5, 12),))
        loc = locator.ai_location(low, low.observations[0], modality="scope_reading", source_size=(100, 50))
        self.assertEqual(loc.status, "low_evidence")
        conflict = verified((text_row("Score: 12", (0.1, 0.2, 0.2, 0.4), value=12),
                             text_row("Score: 13", (0.1, 0.2, 0.2, 0.4), value=13)))
        self.assertTrue(conflict.conflicts)
        for row in conflict.observations:
            self.assertEqual(locator.ai_location(
                conflict, row, modality="scope_reading", source_size=(100, 50)).status, "numeric_conflict")
        self.assert_code("text_only", locator.ai_location, low, low.observations[0],
                         modality="text", source_size=(100, 50))
        self.assert_code("no_result", locator.ai_location, None, None,
                         modality="vision", source_size=(100, 50))
        self.assert_code("stale", locator.ai_location, low, replace(low.observations[0]),
                         modality="vision", source_size=(100, 50))
        self.assert_code("masked", locator.ai_location, low, low.observations[0],
                         modality="vision", source_size=(100, 50), masks=((10, 10, 11, 11),))
        locator.ai_location(low, low.observations[0], modality="vision", source_size=(100, 50),
                            masks=((30, 10, 31, 11),))
        with self.assertRaises(ScopeMaskIntersectionError):
            verified((text_row("Score", (0.1, 0.2, 0.2, 0.4)),), masks=((10, 10, 11, 11),))

    def test_screen_uses_only_the_selected_reviewed_item(self):
        result = snapshot()
        for item, status in zip(result.items, ("supported", "unknown")):
            loc = locator.screen_location(result, item, source_size=result.frame_size, masks=result.masks)
            self.assertEqual((loc.box, loc.status), (item.pixel_region, status))
            self.assertEqual(loc.label, "ready" if status == "supported" else None)
            self.assertEqual(loc.support_count, 2 if status == "supported" else None)
        self.assert_code("stale", locator.screen_location, result, replace(result.items[0]),
                         source_size=result.frame_size, masks=result.masks)
        self.assert_code("stale", locator.screen_location, result, result.items[0],
                         source_size=(100, 51), masks=result.masks)
        self.assert_code("no_result", locator.screen_location, result, None,
                         source_size=result.frame_size, masks=result.masks)

    def test_screen_blocked_and_manual_review_are_distinct(self):
        result = snapshot()
        first = result.items[0]
        manual = replace(first, model_status="unknown", review_status="manual_review",
                         label_id=None, confirmed_label=None, support_count=0, distance=None)
        # The validated snapshot still binds the selected item by identity.
        fake = SimpleNamespace(frame_size=result.frame_size, masks=result.masks, items=(manual,))
        loc = locator.screen_location(fake, manual, source_size=result.frame_size, masks=result.masks)
        self.assertEqual(loc.status, "manual_review")
        blocked = replace(manual, review_status="blocked", pixel_region=(75, 0, 100, 25))
        fake.items = (blocked,)
        self.assert_code("blocked", locator.screen_location, fake, blocked,
                         source_size=result.frame_size, masks=result.masks)

    def test_geometry_limits_and_half_open_projection(self):
        for size in ((0, 1), (True, 1), (8193, 1), (8192, 8192), (1.0, 1)):
            self.assert_code("invalid", locator._size, size)
        for box in ((0, 0, 0, 1), (-1, 0, 1, 1), (0, 0, 101, 1), (False, 0, 1, 1)):
            self.assert_code("invalid", locator._box, box, (100, 50))
        self.assert_code("invalid", locator._masks, ((0, 0, 1, 1),) * 65, (100, 50))
        self.assertEqual(locator._project((10, 10, 11, 11), (0, 0, 100, 50), (13, 7)), (1, 1, 2, 2))
        self.assertIsNone(locator._project((10, 10, 11, 11), (11, 0, 20, 20), (9, 20)))

    def test_session_invalidates_on_every_change_and_does_not_revive(self):
        binding = locator.LocationBinding("monitor", 1, 2, 3, 4, 5, (100, 50), (),
                                          6, 7, "screen", 1)
        flags = dict(authorized=True, paused=True, focused=True)
        changes = ({"source_generation": 2}, {"scope_revision": 3}, {"frame_id": 4},
                   {"captured_at_ms": 5}, {"frame_identity": 9}, {"frame_size": (101, 50)},
                   {"masks": ((80, 0, 81, 1),)}, {"result_identity": 8},
                   {"selection_revision": 8}, {"kind": "text"}, {"index": 2}, {"page": "ai_assist"})
        for change in changes:
            with self.subTest(change=change):
                session = locator.LocationSession()
                ticket = session.begin(binding, **flags)
                self.assertFalse(session.current(ticket, replace(binding, **change), **flags))
                self.assertFalse(session.current(ticket, binding, **flags))
        for flag in flags:
            with self.subTest(flag=flag):
                session = locator.LocationSession()
                ticket = session.begin(binding, **flags)
                self.assertFalse(session.current(ticket, binding, **(flags | {flag: False})))
                self.assertFalse(session.current(ticket, binding, **flags))
        session = locator.LocationSession()
        old = session.begin(binding, **flags)
        new = session.begin(binding, **flags)
        self.assertFalse(session.current(old, binding, **flags))
        self.assertTrue(session.current(new, binding, **flags))
        self.assert_code("stale", session.begin, binding, **(flags | {"authorized": 1}))
        self.assertFalse(session.current(new, binding, **flags))


@unittest.skipIf(Image is None, "Synthetic image checks require Pillow")
class LocatorImageTests(unittest.TestCase):
    def test_masked_copy_drops_metadata_and_never_changes_source(self):
        with Image.new("RGBA", (100, 50), (100, 80, 60, 255)) as image:
            image.info["private"] = "synthetic metadata"
            image.putpixel((60, 10), (255, 0, 255, 0))
            before = image.tobytes()
            result = verified((text_row("Visible", (0, 0, 0.4, 0.6)),))
            loc = locator.ai_location(result, result.observations[0], modality="vision",
                                      source_size=image.size, masks=((40, 0, 41, 50),))
            rendered = locator.render_location(image, loc, max_size=(20, 10))
            try:
                self.assertEqual(rendered.image.size, (20, 10))
                self.assertEqual(rendered.image.info, {})
                for y in range(10):
                    self.assertEqual(rendered.image.getpixel((8, y)), (0, 0, 0))
                self.assertEqual(image.tobytes(), before)
                self.assertEqual(image.info["private"], "synthetic metadata")
            finally:
                rendered.close()
            self.assertEqual(image.getpixel((60, 10)), (255, 0, 255, 0))

    def test_corner_pixels_and_narrow_frames_get_a_bounded_close_view(self):
        for size in ((100, 50), (8192, 1), (1, 8192)):
            for x, y in ((0, 0), (size[0] - 1, size[1] - 1)):
                with self.subTest(size=size, point=(x, y)), Image.new("RGB", size, "blue") as image:
                    loc = locator._location("text", 0, (x, y, x + 1, y + 1), size, (), object(),
                                            "model_reported", confidence=0.9)
                    view = locator.render_location(image, loc, max_size=(64, 48))
                    try:
                        self.assertLessEqual(view.image.width, 64)
                        self.assertLessEqual(view.image.height, 48)
                        self.assertIn((255, 220, 0), {color for _, color in view.image.getcolors(64 * 48)})
                        self.assertTrue(view.viewport[0] <= x < view.viewport[2])
                        self.assertTrue(view.viewport[1] <= y < view.viewport[3])
                    finally:
                        view.close()

    def test_render_checks_identity_and_closes_a_late_copy(self):
        with Image.new("RGB", (100, 50), "blue") as image:
            result = verified((text_row("Visible", (0.1, 0.2, 0.2, 0.4)),))
            loc = locator.ai_location(result, result.observations[0], modality="vision", source_size=image.size)
            binding = locator.LocationBinding("ai_assist", 1, 2, 3, 4, id(image), image.size,
                                              (), id(result), 1, "text", 0)
            session = locator.LocationSession()
            flags = dict(authorized=True, paused=True, focused=True)
            ticket = session.begin(binding, **flags)
            state = [binding, True, True, True]
            copies = []

            def render_then_lose_focus(frame, location):
                copy = locator.render_location(frame, location)
                copies.append(copy)
                state[3] = False
                return copy

            with self.assertRaises(locator.LocatorError) as caught:
                locator.render_current_location(session, ticket, binding, image, loc,
                    current_state=lambda: tuple(state), renderer=render_then_lose_focus)
            self.assertEqual(caught.exception.code, "stale")
            with self.assertRaises(ValueError):
                copies[0].image.getpixel((0, 0))
            self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))
            state[3] = True
            with self.assertRaises(locator.LocatorError):
                locator.render_current_location(session, ticket, binding, image, loc, current_state=lambda: tuple(state))
            new = session.begin(binding, **flags)
            view = locator.render_current_location(session, new, binding, image, loc,
                                                   current_state=lambda: tuple(state))
            view.close()
            wrong = replace(binding, frame_identity=id(result))
            with self.assertRaises(locator.LocatorError):
                locator.render_current_location(session, new, wrong, image, loc,
                                                current_state=lambda: (wrong, True, True, True))

    def test_bad_render_does_not_close_source_or_keep_old_copy(self):
        with Image.new("RGB", (100, 50), "blue") as image:
            loc = locator._location("text", 0, (10, 10, 20, 20), image.size, (), object(), "model_reported")
            for bad in (replace(loc, source_size=(99, 50)), replace(loc, masks=((10, 10, 11, 11),))):
                with self.assertRaises(locator.LocatorError):
                    locator.render_location(image, bad)
            self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))
            with self.assertRaises(locator.LocatorError) as caught:
                locator.render_location(image, loc, max_size=(True, 10))
            self.assertEqual(caught.exception.code, "invalid")

    def test_failed_live_check_cannot_revive_a_ticket(self):
        with Image.new("RGB", (100, 50), "blue") as image:
            result = verified((text_row("Visible", (0.1, 0.2, 0.2, 0.4)),))
            loc = locator.ai_location(result, result.observations[0], modality="vision", source_size=image.size)
            binding = locator.LocationBinding("monitor", 1, 2, 3, 4, id(image), image.size,
                                              (), id(result), 1, "text", 0)
            session = locator.LocationSession()
            flags = dict(authorized=True, paused=True, focused=True)
            ticket = session.begin(binding, **flags)

            def failed_check():
                raise RuntimeError("synthetic failure")

            with self.assertRaises(locator.LocatorError):
                locator.render_current_location(session, ticket, binding, image, loc, current_state=failed_check)
            self.assertFalse(session.current(ticket, binding, **flags))
            ticket = session.begin(binding, **flags)
            with self.assertRaises(locator.LocatorError):
                locator.render_current_location(session, ticket, binding, image, loc,
                                                current_state=lambda: (binding, True, True, True),
                                                renderer=lambda *_: locator._fail("render_failed"))
            self.assertFalse(session.current(ticket, binding, **flags))

    def test_adjacent_mask_stays_black_after_downsampling(self):
        with Image.new("RGB", (101, 53), (255, 0, 255)) as image:
            loc = locator._location("text", 0, (10, 10, 30, 30), image.size,
                                    ((30, 0, 31, 53),), object(), "model_reported")
            view = locator.render_location(image, loc, max_size=(20, 12))
            try:
                projected = locator._project(loc.masks[0], view.viewport, view.image.size)
                self.assertIsNotNone(projected)
                x0, y0, x1, y1 = projected
                for y in range(y0, y1):
                    for x in range(x0, x1):
                        self.assertEqual(view.image.getpixel((x, y)), (0, 0, 0))
            finally:
                view.close()


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
