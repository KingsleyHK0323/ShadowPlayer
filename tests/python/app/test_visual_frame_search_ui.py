"""Offline tests for the Tk-free frame-search worker and projection helpers. OpenAI-Codex."""

from dataclasses import fields, replace
from pathlib import Path
import sys
import threading
import time
import unittest


def _load_candidate_modules():
    candidate_python = Path(__file__).resolve().parents[3] / "src" / "python"
    if str(candidate_python) not in sys.path:
        sys.path.insert(0, str(candidate_python))
    from shadowplayer_worker.perception import visual_frame_search
    from shadowplayer_worker.app import visual_frame_search_ui
    from shadowplayer_worker.perception import visual_screen_review
    from shadowplayer_worker.teaching import visual_teaching
    return (
        visual_frame_search, visual_frame_search_ui,
        visual_screen_review, visual_teaching,
    )


(
    _frame_search, _frame_search_ui,
    _screen_review, _teaching,
) = _load_candidate_modules()

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = ImageDraw = None


class _FakeImage:
    def __init__(self, size=(256, 160), mode="RGB", *, close_calls=None, copy_calls=None):
        self.size = size
        self.mode = mode
        self.close_calls = close_calls if close_calls is not None else []
        self.copy_calls = copy_calls if copy_calls is not None else []

    def copy(self):
        self.copy_calls.append(threading.get_ident())
        return _FakeImage(
            self.size, self.mode, close_calls=self.close_calls,
            copy_calls=self.copy_calls,
        )

    def close(self):
        self.close_calls.append(threading.get_ident())


class _MainThreadProject:
    def __init__(self, owner_thread):
        self.owner_thread = owner_thread
        self.widget_methods_called = 0

    def winfo_exists(self):
        if threading.get_ident() != self.owner_thread:
            raise AssertionError("A worker touched a UI-owned project")
        self.widget_methods_called += 1
        return True


def _model():
    if Image is None:
        raise unittest.SkipTest("Synthetic visual search tests require Pillow")
    anchor = (0.125, 0.125, 0.375, 0.525)
    sources = []
    features = []
    for kind in ("cross", "bars"):
        image = Image.new("RGB", (64, 64), (24, 24, 24))
        draw = ImageDraw.Draw(image)
        if kind == "cross":
            draw.rectangle((8, 28, 56, 36), fill=(230, 230, 230))
            draw.rectangle((28, 8, 36, 56), fill=(230, 230, 230))
        else:
            draw.rectangle((8, 8, 56, 18), fill=(210, 40, 40))
            draw.rectangle((8, 28, 40, 38), fill=(40, 210, 40))
            draw.rectangle((24, 46, 56, 56), fill=(40, 40, 210))
        sources.append(image)
        features.append(_teaching.extract_masked_region_feature(image, mask_applied=True))
    rows = (
        _teaching.VisualExample(1, features[0], 1, "cross", 0, 1, None, anchor, "no_action"),
        _teaching.VisualExample(2, features[0], 1, "cross", 50, 1, None, anchor, "no_action"),
        _teaching.VisualExample(3, features[1], 2, "bars", 0, 2, None, anchor, "no_action"),
        _teaching.VisualExample(4, features[1], 2, "bars", 50, 2, None, anchor, "no_action"),
    )
    for image in sources:
        image.close()
    return _teaching.VisualTeachingModel.fit(rows)


def _snapshot(frame, project, model, *, masks=(), label_id=1, page_revision=4,
              search_region=None, selection_identity=None):
    return _frame_search_ui.make_frame_search_snapshot(
        source_generation=12,
        source=object(),
        scope_revision=7,
        page_revision=page_revision,
        frame_id=19,
        captured_at_ms=5100,
        masked_frame=frame,
        masks=tuple(masks),
        project_slot=2,
        project=project,
        model=model,
        label_id=label_id,
        search_region=search_region,
        selection_identity=selection_identity,
    )


_SELECTED_REGION = (100, 40, 200, 140)
_FULL_SCALES = (1.0, 0.9, 1.1, 0.75, 1.25)
_SELECTED_SCALES = (1.0, 0.9, 1.1, 0.75, 1.25, 0.875, 1.125)


def _result(status="supported", region=(110, 54, 174, 118), *, label_id=1,
            support_count=2, distance=0.04, margin=0.12, planned_scales=5,
            completed_scales=5, coarse_grid_exhaustive=True, elapsed_ms=18,
            search_region=None, scales=_FULL_SCALES):
    coverage_options = {}
    area = 40_960
    if search_region is not None:
        left, top, right, bottom = search_region
        area = (right - left) * (bottom - top)
        coverage_options["search_region"] = search_region
    coverage = _frame_search.VisualSearchCoverage(
        256, 160, area, 0, 0, area, planned_scales, completed_scales,
        320, 140, 3, 4, scales, coarse_grid_exhaustive, False, "synthetic test coverage",
        **coverage_options,
    )
    return _frame_search.VisualSearchResult(
        status, region, label_id, support_count, distance, margin, coverage, elapsed_ms,
    )


def _selected_result(status="supported"):
    return _result(status, search_region=_SELECTED_REGION, scales=_SELECTED_SCALES,
                   planned_scales=7, completed_scales=7)


def _wait_until(predicate, timeout=2.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class VisualFrameSearchUiTests(unittest.TestCase):
    def make_request(self, *, masks=(), page_revision=4, search_region=None, selection_identity=None):
        frame = _FakeImage()
        project = _MainThreadProject(threading.get_ident())
        model = _model()
        snapshot = _snapshot(
            frame, project, model, masks=masks, page_revision=page_revision,
            search_region=search_region, selection_identity=selection_identity,
        )
        return frame, project, model, snapshot

    def test_fit_and_project_half_open_boxes_with_letterboxing_and_high_dpi_sizes(self):
        viewport = (20, 30, 1280, 630)
        image_rect = _frame_search_ui.fit_image_rect((256, 160), viewport)
        self.assertEqual(image_rect, (170, 30, 1130, 630))
        self.assertEqual(
            _frame_search_ui.project_half_open_rect(
                (0, 0, 256, 160), (256, 160), image_rect,
            ),
            image_rect,
        )
        self.assertEqual(
            _frame_search_ui.project_half_open_rect(
                (1, 1, 2, 2), (256, 160), image_rect,
            ),
            (173, 33, 178, 38),
        )
        high_dpi_rect = _frame_search_ui.fit_image_rect(
            (256, 160), (40, 60, 2560, 1260),
        )
        self.assertEqual(high_dpi_rect, (340, 60, 2260, 1260))
        self.assertEqual(
            _frame_search_ui.project_half_open_rect(
                (255, 159, 256, 160), (256, 160), high_dpi_rect,
            ),
            (2252, 1252, 2260, 1260),
        )

    def test_geometry_rejects_bool_float_empty_and_out_of_frame_bounds(self):
        for invalid in (
            (False, 0, 1, 1), (0, 0.0, 1, 1),
            (-1, 0, 1, 1), (0, 0, 257, 1), (1, 1, 1, 2),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                _frame_search_ui.project_half_open_rect(
                    invalid, (256, 160), (0, 0, 512, 320),
                )
        with self.assertRaises(ValueError):
            _frame_search_ui.fit_image_rect((256, True), (0, 0, 512, 320))

    def test_faulty_copy_returning_the_source_does_not_close_caller_owned_frame(self):
        frame, project, model, snapshot = self.make_request()
        frame.copy = lambda: frame
        coordinator = _frame_search_ui.FrameSearchCoordinator(
            search=lambda *_args, **_kwargs: _result(),
        )
        with self.assertRaisesRegex(ValueError, "bounded frame copy"):
            coordinator.start(snapshot, frame, project, model)
        self.assertEqual(frame.close_calls, [])
        self.assertFalse(coordinator.busy)

    def test_snapshot_is_immutable_and_contains_no_frame_or_action_payload(self):
        frame, project, model, snapshot = self.make_request()
        self.assertEqual(snapshot.frame_identity, id(frame))
        self.assertEqual(snapshot.model_identity, id(model))
        self.assertEqual(snapshot.anchor_region, (32, 20, 96, 84))
        self.assertEqual(snapshot.masks, ())
        self.assertNotIn("image", repr(snapshot).lower())
        self.assertNotIn("action", repr(snapshot).lower())
        names = {item.name for item in fields(snapshot)}
        self.assertFalse({"image", "frame", "pixels", "action", "feature"} & names)
        self.assertIsNotNone(project)

    def test_worker_uses_only_a_copy_and_returns_sanitized_result_on_owner_thread(self):
        owner = threading.get_ident()
        frame, project, model, snapshot = self.make_request()
        copy = []
        close = []
        frame.copy_calls = copy
        frame.close_calls = close
        observations = []
        finished = threading.Event()

        def fake_search(image, masks, model_snapshot, label_id, **kwargs):
            observations.append((
                threading.get_ident(), image is frame, tuple(masks),
                model_snapshot is model, label_id, kwargs["scope_current"],
                kwargs["original_region"], kwargs["budget_ms"],
                any(value is project for value in (image, model_snapshot, kwargs)),
                "search_region" in kwargs,
            ))
            finished.set()
            return _result()

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=fake_search)
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(finished.wait(2.0))
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        update = coordinator.poll(token, snapshot)
        self.assertEqual(update.state, "complete")
        self.assertEqual(update.outcome.status, "supported")
        self.assertEqual(update.outcome.region, (110, 54, 174, 118))
        self.assertEqual(update.outcome.support_count, 2)
        self.assertIn("not probabilities", update.outcome.message)
        self.assertEqual(len(copy), 1)
        self.assertNotIn(owner, close)
        self.assertTrue(close)
        self.assertNotEqual(observations[0][0], owner)
        self.assertEqual(observations[0][1:], (
            False, (), False, 1, True, (32, 20, 96, 84), 2500, False, False,
        ))
        self.assertEqual(project.widget_methods_called, 0)
        self.assertFalse(hasattr(update.outcome, "image"))
        self.assertFalse(hasattr(update.outcome, "action"))
        outcome_fields = {item.name for item in fields(update.outcome)}
        self.assertFalse({"frame", "image", "pixels", "action", "feature"} & outcome_fields)
        self.assertNotIn("image object", repr(update.outcome).lower())
        self.assertIs(coordinator.visible_result, update.outcome)
        self.assertEqual(
            _frame_search_ui.format_outcome_details(update.outcome).count("Search coverage"),
            1,
        )

    def test_selected_snapshot_rejects_invalid_geometry_identity_and_masks(self):
        frame, project, model, base = self.make_request()
        self.assertIsNone(base.search_region)
        self.assertIsNone(base.selection_identity)
        for region, identity, masks in (
            (None, 1, ()),
            (_SELECTED_REGION, None, ()),
            (_SELECTED_REGION, 0, ()),
            (_SELECTED_REGION, True, ()),
            (list(_SELECTED_REGION), 1, ()),
            ((False, 40, 200, 140), 1, ()),
            ((100.0, 40, 200, 140), 1, ()),
            ((100, 40, 115, 140), 1, ()),
            ((100, 40, 257, 140), 1, ()),
            (_SELECTED_REGION, 1, ((120, 50, 121, 51),)),
            (_SELECTED_REGION, 1, ((33, 21, 34, 22),)),
        ):
            with self.subTest(region=region, identity=identity, masks=masks), self.assertRaises(ValueError):
                _snapshot(frame, project, model, masks=masks, search_region=region,
                          selection_identity=identity)

    def test_selected_worker_keeps_absolute_coordinates_and_reselection_is_stale(self):
        frame, project, model, snapshot = self.make_request(
            search_region=_SELECTED_REGION, selection_identity=10,
            masks=((200, 40, 210, 60),),  # Touching a half-open edge is permitted.
        )
        calls = []

        def scoped_search(image, masks, _model, label, **kwargs):
            calls.append((image.size, masks, label, kwargs))
            return _selected_result()

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=scoped_search)
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        outcome = coordinator.poll(token, snapshot).outcome
        self.assertEqual((outcome.status, outcome.region), ("supported", (110, 54, 174, 118)))
        self.assertEqual((outcome.completed_scales, outcome.planned_scales), (7, 7))
        (frame_size, masks, label, options), = calls
        self.assertEqual((frame_size, masks, label), (snapshot.frame_size, snapshot.masks, snapshot.label_id))
        self.assertEqual(options["search_region"], _SELECTED_REGION)
        self.assertEqual(options["original_region"], snapshot.anchor_region)
        self.assertEqual(options["budget_ms"], 2500)
        self.assertEqual(len(frame.copy_calls), 1)
        self.assertEqual(len(frame.close_calls), 1)
        self.assertEqual(project.widget_methods_called, 0)

        for changed in (
            replace(snapshot, selection_identity=11),
            replace(snapshot, search_region=(100, 41, 200, 140)),
            replace(snapshot, search_region=None, selection_identity=None),
        ):
            with self.subTest(changed=changed):
                token = coordinator.start(snapshot, frame, project, model)
                self.assertTrue(_wait_until(lambda: not coordinator.busy))
                update = coordinator.poll(token, changed)
                self.assertEqual(update.state, "stale")
                self.assertIsNone(update.outcome.region)
                self.assertIsNone(coordinator.poll(token, snapshot))
                self.assertIsNone(coordinator.visible_result.region)

    def test_selected_result_rejects_wrong_scope_scales_and_boxes(self):
        _, _, _, snapshot = self.make_request(search_region=_SELECTED_REGION, selection_identity=10)
        valid = _selected_result()
        coverage = valid.coverage
        cases = (
            ("error", replace(valid, coverage=replace(coverage, search_region=None))),
            ("error", replace(valid, coverage=replace(coverage, search_region=(99, 40, 199, 140)))),
            ("error", replace(valid, coverage=replace(coverage, scale_factors=_FULL_SCALES))),
            ("error", replace(valid, coverage=replace(coverage, planned_scales=8))),
            ("error", replace(valid, coverage=replace(coverage, total_pixels=40_960))),
            ("error", replace(valid, region=(99, 54, 174, 118))),
            ("budget_exhausted", replace(valid, coverage=replace(coverage, completed_scales=6))),
            ("ambiguous", replace(valid, status="ambiguous")),
        )
        for expected_status, result in cases:
            with self.subTest(status=expected_status, result=result):
                outcome = _frame_search_ui._sanitize_search_result(result, snapshot, 2500)
                self.assertEqual(outcome.status, expected_status)
                self.assertIsNone(outcome.region)

        _, _, _, full = self.make_request()
        outcome = _frame_search_ui._sanitize_search_result(valid, full, 2500)
        self.assertEqual(outcome.status, "error")
        self.assertIsNone(outcome.region)

    def test_default_worker_calls_the_real_search_on_a_synthetic_masked_frame(self):
        if Image is None:
            self.skipTest("Synthetic visual search tests require Pillow")
        model = _model()
        project = _MainThreadProject(threading.get_ident())
        frame = Image.new("RGB", (256, 160), (24, 24, 24))
        icon = Image.new("RGB", (64, 64), (24, 24, 24))
        draw = ImageDraw.Draw(icon)
        draw.rectangle((8, 28, 56, 36), fill=(230, 230, 230))
        draw.rectangle((28, 8, 36, 56), fill=(230, 230, 230))
        frame.paste(icon, (110, 54))
        icon.close()
        snapshot = _snapshot(frame, project, model)
        coordinator = _frame_search_ui.FrameSearchCoordinator(budget_ms=2500)
        try:
            token = coordinator.start(snapshot, frame, project, model)
            self.assertTrue(_wait_until(lambda: not coordinator.busy, timeout=3.0))
            update = coordinator.poll(token, snapshot)
            self.assertEqual(update.state, "complete")
            self.assertEqual(update.outcome.status, "supported")
            self.assertGreaterEqual(update.outcome.support_count, 2)
            self.assertIsNotNone(update.outcome.region)
            self.assertLessEqual(abs(update.outcome.region[0] - 110), 4)
            self.assertLessEqual(abs(update.outcome.region[1] - 54), 4)
        finally:
            coordinator.cancel()
            frame.close()

    def test_second_request_is_rejected_before_copy_while_first_worker_is_active(self):
        frame, project, model, snapshot = self.make_request()
        started = threading.Event()
        release = threading.Event()

        def blocking_search(*_args, **_kwargs):
            started.set()
            release.wait(1.5)
            return _result()

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=blocking_search)
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(started.wait(1.0))
        self.assertEqual(len(frame.copy_calls), 1)
        with self.assertRaises(_frame_search_ui.FrameSearchBusyError):
            coordinator.start(snapshot, frame, project, model)
        self.assertEqual(len(frame.copy_calls), 1)
        coordinator.cancel(token)
        release.set()
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        self.assertIsNone(coordinator.poll(token, snapshot))

    def test_cancellation_drops_old_result_and_worker_releases_its_copy(self):
        frame, project, model, snapshot = self.make_request()
        started = threading.Event()
        release = threading.Event()
        calls = []

        def blocking_search(*_args, **_kwargs):
            calls.append(threading.get_ident())
            if len(calls) > 1:
                return _result()
            started.set()
            release.wait(1.5)
            return replace(_result("budget_exhausted"), limit_reason="ranking_limit")

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=blocking_search)
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(started.wait(1.0))
        self.assertTrue(coordinator.cancel(token))
        self.assertIsNone(coordinator.visible_result)
        release.set()
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        self.assertIsNone(coordinator.poll(token, snapshot))
        self.assertIsNone(coordinator.visible_result)
        self.assertTrue(frame.close_calls)
        next_token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        next_update = coordinator.poll(next_token, snapshot)
        self.assertEqual(next_update.outcome.status, "supported")

    def test_scope_or_project_change_during_blocked_worker_cannot_revive_after_switch_back(self):
        for field in ("scope_revision", "project_identity"):
            with self.subTest(field=field):
                frame, project, model, snapshot = self.make_request()
                started = threading.Event()
                release = threading.Event()

                def blocking_search(*_args, **_kwargs):
                    started.set()
                    release.wait(1.5)
                    return _result()

                coordinator = _frame_search_ui.FrameSearchCoordinator(search=blocking_search)
                token = coordinator.start(snapshot, frame, project, model)
                self.assertTrue(started.wait(1.0))
                changed_value = getattr(snapshot, field) + 1
                changed = replace(snapshot, **{field: changed_value})
                stale = coordinator.poll(token, changed)
                self.assertEqual(stale.state, "stale")
                self.assertIsNone(stale.outcome.region)
                restored = replace(changed, **{field: getattr(snapshot, field)})
                self.assertEqual(restored, snapshot)
                self.assertIsNone(coordinator.poll(token, restored))
                self.assertIsNone(coordinator.visible_result.region)
                release.set()
                self.assertTrue(_wait_until(lambda: not coordinator.busy))
                self.assertIsNone(coordinator.poll(token, restored))
                self.assertIsNone(coordinator.visible_result.region)

    def test_changed_page_makes_completed_result_stale_and_removes_its_box(self):
        frame, project, model, snapshot = self.make_request()
        finished = threading.Event()

        def fast_search(*_args, **_kwargs):
            finished.set()
            return _result()

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=fast_search)
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(finished.wait(1.0))
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        changed = replace(snapshot, page_revision=snapshot.page_revision + 1)
        update = coordinator.poll(token, changed)
        self.assertEqual(update.state, "stale")
        self.assertEqual(update.outcome.status, "stale")
        self.assertIsNone(update.outcome.limit_reason)
        self.assertIsNone(update.outcome.region)
        self.assertIs(coordinator.visible_result, update.outcome)

    def test_old_poll_cannot_consume_or_clear_a_new_request_result(self):
        frame, project, model, snapshot = self.make_request()
        first_done = threading.Event()
        second_done = threading.Event()
        calls = []

        def sequential_search(*_args, **_kwargs):
            calls.append(threading.get_ident())
            (first_done if len(calls) == 1 else second_done).set()
            return _result(region=(110 + len(calls), 54, 174 + len(calls), 118))

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=sequential_search)
        old_token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(first_done.wait(1.0))
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        new_token = coordinator.start(snapshot, frame, project, model)
        self.assertNotEqual(old_token, new_token)
        self.assertIsNone(coordinator.poll(old_token, snapshot))
        self.assertTrue(second_done.wait(1.0))
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        update = coordinator.poll(new_token, snapshot)
        self.assertEqual(update.token, new_token)
        self.assertEqual(update.outcome.region, (112, 54, 176, 118))

    def test_owner_deadline_discards_late_result_and_allows_retry_after_worker_stops(self):
        frame, project, model, snapshot = self.make_request()
        started = threading.Event()
        release = threading.Event()
        clock_value = [10.0]
        calls = []

        def delayed_search(*_args, **_kwargs):
            calls.append(len(calls) + 1)
            if len(calls) == 1:
                started.set()
                release.wait(1.5)
            return _result()

        coordinator = _frame_search_ui.FrameSearchCoordinator(
            search=delayed_search, budget_ms=50, clock=lambda: clock_value[0],
        )
        old_token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(started.wait(1.0))
        clock_value[0] = 10.051
        expired = coordinator.poll(old_token, snapshot)
        self.assertEqual(expired.outcome.status, "budget_exhausted")
        self.assertEqual(expired.outcome.limit_reason, "deadline")
        self.assertIsNone(expired.outcome.region)
        self.assertIsNone(coordinator.visible_result.region)
        self.assertTrue(coordinator.busy)
        self.assertIsNone(coordinator.poll(old_token, snapshot))
        with self.assertRaises(_frame_search_ui.FrameSearchBusyError):
            coordinator.start(snapshot, frame, project, model)

        release.set()
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        new_token = coordinator.start(snapshot, frame, project, model)
        self.assertNotEqual(new_token, old_token)
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        update = coordinator.poll(new_token, snapshot)
        self.assertEqual(update.outcome.status, "supported")
        self.assertIsNotNone(update.outcome.region)
        self.assertEqual(len(calls), 2)

    def test_queued_result_obeys_exact_owner_deadline_and_clock_direction(self):
        for now, expected, reason in (
            (10.049, "supported", None),
            (10.05, "budget_exhausted", "deadline"),
            (10.051, "budget_exhausted", "deadline"),
            (9.999, "budget_exhausted", None),
            (float("nan"), "budget_exhausted", None),
        ):
            with self.subTest(now=now):
                frame, project, model, snapshot = self.make_request()
                clock_value = [10.0]
                finished = threading.Event()

                def ready_search(*_args, **_kwargs):
                    finished.set()
                    return _result()

                coordinator = _frame_search_ui.FrameSearchCoordinator(
                    search=ready_search, budget_ms=50, clock=lambda: clock_value[0],
                )
                token = coordinator.start(snapshot, frame, project, model)
                self.assertTrue(finished.wait(1.0))
                self.assertTrue(_wait_until(lambda: not coordinator.busy))
                clock_value[0] = now
                update = coordinator.poll(token, snapshot)
                self.assertEqual(update.outcome.status, expected)
                self.assertEqual(update.outcome.limit_reason, reason)
                if expected == "supported":
                    self.assertIsNotNone(update.outcome.region)
                else:
                    self.assertIsNone(update.outcome.region)
                    self.assertIsNone(coordinator.poll(token, snapshot))
                    clock_value[0] = 10.0
                    retry_token = coordinator.start(snapshot, frame, project, model)
                    self.assertTrue(_wait_until(lambda: not coordinator.busy))
                    retry = coordinator.poll(retry_token, snapshot)
                    self.assertEqual(retry.outcome.status, "supported")
                    self.assertIsNotNone(retry.outcome.region)

    def test_context_change_takes_priority_over_expired_queued_result(self):
        frame, project, model, snapshot = self.make_request()
        clock_value = [10.0]
        finished = threading.Event()

        def ready_search(*_args, **_kwargs):
            finished.set()
            return _result()

        coordinator = _frame_search_ui.FrameSearchCoordinator(
            search=ready_search, budget_ms=50, clock=lambda: clock_value[0],
        )
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(finished.wait(1.0))
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        clock_value[0] = 10.1
        changed = replace(snapshot, page_revision=snapshot.page_revision + 1)
        update = coordinator.poll(token, changed)
        self.assertEqual(update.state, "stale")
        self.assertEqual(update.outcome.status, "stale")
        self.assertIsNone(update.outcome.region)
        self.assertIsNone(coordinator.poll(token, snapshot))

    def test_worker_exit_without_result_fails_closed_and_next_search_can_run(self):
        frame, project, model, snapshot = self.make_request()
        coordinator = _frame_search_ui.FrameSearchCoordinator(
            search=lambda *_args, **_kwargs: _result(),
        )
        original_worker = coordinator._run_worker

        def exits_without_result(state):
            state.frame_copy.close()
            state.frame_copy = None
            state.examples = ()

        coordinator._run_worker = exits_without_result
        old_token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        failed = coordinator.poll(old_token, snapshot)
        self.assertEqual(failed.outcome.status, "error")
        self.assertIsNone(failed.outcome.region)
        self.assertIsNone(coordinator.poll(old_token, snapshot))

        coordinator._run_worker = original_worker
        new_token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        update = coordinator.poll(new_token, snapshot)
        self.assertEqual(update.outcome.status, "supported")
        self.assertIsNotNone(update.outcome.region)

    def test_search_errors_are_sanitized_and_never_publish_an_exception(self):
        frame, project, model, snapshot = self.make_request()
        finished = threading.Event()

        def failing_search(*_args, **_kwargs):
            finished.set()
            raise RuntimeError("private path D:\\private\\frame.png")

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=failing_search)
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(finished.wait(1.0))
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        update = coordinator.poll(token, snapshot)
        self.assertEqual(update.outcome.status, "error")
        self.assertIsNone(update.outcome.limit_reason)
        self.assertNotIn("private", update.outcome.message)
        self.assertNotIn("frame.png", update.outcome.message)
        self.assertIsNone(update.outcome.region)

    def test_mask_overlap_wrong_label_and_partial_status_never_show_a_box(self):
        for status, region, label_id in (
            ("supported", (110, 54, 174, 118), 2),
            ("supported", (110, 54, 174, 118), 1),
            ("ambiguous", (110, 54, 174, 118), 1),
            ("budget_exhausted", (110, 54, 174, 118), 1),
        ):
            masks = ((120, 60, 130, 70),) if status == "supported" and label_id == 1 else ()
            frame, project, model, snapshot = self.make_request(masks=masks)
            finished = threading.Event()

            def fixed_search(*_args, _event=finished, _status=status,
                             _region=region, _label=label_id, **_kwargs):
                _event.set()
                return _result(_status, _region, label_id=_label)

            coordinator = _frame_search_ui.FrameSearchCoordinator(search=fixed_search)
            token = coordinator.start(snapshot, frame, project, model)
            self.assertTrue(finished.wait(1.0))
            self.assertTrue(_wait_until(lambda: not coordinator.busy))
            update = coordinator.poll(token, snapshot)
            if status == "supported" and label_id == 2:
                self.assertEqual(update.outcome.status, "error")
            elif status == "supported":
                self.assertEqual(update.outcome.status, "error")
            else:
                self.assertEqual(update.outcome.status, status)
            self.assertIsNone(update.outcome.region)

    def test_success_requires_complete_exhaustive_search_within_budget_and_consistent_status(self):
        invalid_results = (
            _result(planned_scales=0, completed_scales=0),
            _result(planned_scales=5, completed_scales=4),
            _result(planned_scales=5, completed_scales=5,
                    coarse_grid_exhaustive=False),
            _result(elapsed_ms=2501),
            _result(status="supported", region=(32, 20, 96, 84)),
            _result(status="unchanged", region=(110, 54, 174, 118)),
        )
        for result in invalid_results:
            with self.subTest(result=result):
                frame, project, model, snapshot = self.make_request()
                finished = threading.Event()

                def fixed_search(*_args, _result=result, **_kwargs):
                    finished.set()
                    return _result

                coordinator = _frame_search_ui.FrameSearchCoordinator(search=fixed_search)
                token = coordinator.start(snapshot, frame, project, model)
                self.assertTrue(finished.wait(1.0))
                self.assertTrue(_wait_until(lambda: not coordinator.busy))
                update = coordinator.poll(token, snapshot)
                self.assertIn(update.outcome.status, ("budget_exhausted", "error"))
                self.assertIsNone(update.outcome.region)
                self.assertIsNone(coordinator.visible_result.region)

        for result, expected_status, expected_region in (
            (_result(), "supported", (110, 54, 174, 118)),
            (_result(status="unchanged", region=(32, 20, 96, 84)),
             "unchanged", (32, 20, 96, 84)),
        ):
            with self.subTest(result=result):
                frame, project, model, snapshot = self.make_request()
                finished = threading.Event()

                def valid_search(*_args, _result=result, **_kwargs):
                    finished.set()
                    return _result

                coordinator = _frame_search_ui.FrameSearchCoordinator(search=valid_search)
                token = coordinator.start(snapshot, frame, project, model)
                self.assertTrue(finished.wait(1.0))
                self.assertTrue(_wait_until(lambda: not coordinator.busy))
                update = coordinator.poll(token, snapshot)
                self.assertEqual(update.outcome.status, expected_status)
                self.assertEqual(update.outcome.region, expected_region)

    def test_project_model_and_untrained_label_are_checked_before_worker_start(self):
        frame, project, model, snapshot = self.make_request()
        coordinator = _frame_search_ui.FrameSearchCoordinator(
            search=lambda *_args, **_kwargs: _result(),
        )
        with self.assertRaisesRegex(ValueError, "project changed"):
            coordinator.start(snapshot, frame, object(), model)
        with self.assertRaisesRegex(ValueError, "model changed"):
            coordinator.start(snapshot, frame, project, _model())
        with self.assertRaisesRegex(ValueError, "two examples"):
            _snapshot(frame, project, model, label_id=3)
        self.assertEqual(frame.copy_calls, [])
        self.assertFalse(coordinator.busy)

    def test_owner_thread_is_required_for_polling(self):
        frame, project, model, snapshot = self.make_request()
        finished = threading.Event()

        def fast_search(*_args, **_kwargs):
            finished.set()
            return _result()

        coordinator = _frame_search_ui.FrameSearchCoordinator(search=fast_search)
        token = coordinator.start(snapshot, frame, project, model)
        self.assertTrue(finished.wait(1.0))
        self.assertTrue(_wait_until(lambda: not coordinator.busy))
        observed = []

        def poll_from_other_thread():
            try:
                coordinator.poll(token, snapshot)
            except Exception as error:
                observed.append(type(error))

        thread = threading.Thread(target=poll_from_other_thread)
        thread.start()
        thread.join(1.0)
        self.assertEqual(observed, [RuntimeError])
        self.assertIsNone(coordinator.visible_result)
        self.assertEqual(coordinator.poll(token, snapshot).state, "complete")

    def test_limit_reason_is_whitelisted_and_cannot_change_result_validity(self):
        # OpenAI-Codex_SourceCode03: injected reasons must remain fixed display facts.
        frame, project, model, snapshot = self.make_request()
        private = "private detail from a worker"
        base = _result("budget_exhausted", completed_scales=2, elapsed_ms=18)
        base = replace(base, coverage=replace(base.coverage, detail=private))

        class StringSubclass(str):
            pass

        for reason, elapsed, expected in (
            (None, 18, None),
            ("deadline", 2500, "deadline"),
            ("deadline", 2499, None),
            ("candidate_limit", 18, "candidate_limit"),
            ("ranking_limit", 18, "ranking_limit"),
            (private, 18, None),
            (StringSubclass("candidate_limit"), 18, None),
            (["ranking_limit"], 18, None),
            (True, 18, None),
        ):
            with self.subTest(reason=reason, elapsed=elapsed):
                result = replace(base, limit_reason=reason, elapsed_ms=elapsed)
                outcome = _frame_search_ui._sanitize_search_result(result, snapshot, 2500)
                self.assertEqual(outcome.status, "budget_exhausted")
                self.assertEqual(outcome.limit_reason, expected)
                self.assertIsNone(outcome.region)
                self.assertNotIn(private, _frame_search_ui.format_outcome_details(outcome))

        for result, expected_status in (
            (_result(), "supported"),
            (replace(_result(), limit_reason="candidate_limit"), "supported"),
            (replace(_result(completed_scales=4), limit_reason="ranking_limit"), "budget_exhausted"),
            (replace(_result("cancelled"), limit_reason="ranking_limit"), "cancelled"),
        ):
            with self.subTest(status=result.status, completed=result.coverage.completed_scales):
                outcome = _frame_search_ui._sanitize_search_result(result, snapshot, 2500)
                self.assertEqual(outcome.status, expected_status)
                self.assertIsNone(outcome.limit_reason)
                if expected_status != "supported":
                    self.assertIsNone(outcome.region)

        with self.assertRaisesRegex(ValueError, "limit reason"):
            replace(_frame_search_ui._outcome("budget_exhausted"), limit_reason=private)
        with self.assertRaisesRegex(ValueError, "limit reason"):
            replace(_frame_search_ui._outcome("cancelled"), limit_reason="candidate_limit")

    def test_known_limits_translate_once_and_keep_the_recovery_instruction(self):
        reasons = {
            "deadline": "The search time limit was reached.",
            "candidate_limit": "Too many candidate positions to check.",
            "ranking_limit": "Too many matches to compare in detail.",
        }
        recovery = "Select a smaller area and search again."
        for reason, message in reasons.items():
            translated = {
                "The bounded search did not finish. No location is shown.": "搜尋未完成。",
                message: "已達指定上限。",
                recovery: "請縮小範圍再試。",
            }
            with self.subTest(reason=reason):
                outcome = _frame_search_ui._outcome("budget_exhausted", limit_reason=reason)
                self.assertEqual(
                    _frame_search_ui.format_outcome_details(outcome, translate=translated.__getitem__),
                    "搜尋未完成。 已達指定上限。 請縮小範圍再試。",
                )

    def test_formatter_translates_fixed_templates_then_formats_display_values(self):
        messages = _frame_search_ui._STATUS_MESSAGES
        translated = {message: f"［{index}］" for index, message in enumerate(messages.values())}
        translated.update({
            "Selected area only.": "僅限選取區域。",
            "A match outside the selected area cannot be ruled out.": "無法排除選區外也有相符項目。",
            "Support from {0} examples. Feature distance {1} and margin {2} are model measures, not probabilities.":
                "有 {0} 個例子支持。距離 {1}，差距 {2}。",
            "Completed {0} of {1} search scales.": "完成 {0}／{1} 個搜尋尺度。",
            "Search coverage completed {0} of {1} scales.": "搜尋涵蓋 {0}／{1} 個尺度。",
            "The search limit was reached. Select a smaller area and search again.": "請縮小範圍再搜尋。",
        })
        for status, message in messages.items():
            with self.subTest(status=status):
                outcome = _frame_search_ui._outcome(
                    status, region=(110, 54, 174, 118) if status in ("supported", "unchanged") else None,
                    support_count=2 if status in ("supported", "unchanged") else 0,
                    distance=0.0419 if status in ("supported", "unchanged") else None,
                    margin=0.12 if status in ("supported", "unchanged") else None,
                    completed_scales=7 if status in ("supported", "unchanged") else 2, planned_scales=7,
                )
                outcome = replace(outcome, message="private path and user label")
                rendered = _frame_search_ui.format_outcome_details(
                    outcome, translate=translated.__getitem__, search_region=_SELECTED_REGION,
                )
                self.assertTrue(rendered.startswith("僅限選取區域。 " + translated[message]))
                self.assertTrue(rendered.endswith("無法排除選區外也有相符項目。"))
                self.assertNotIn("private", rendered)
                self.assertNotIn(message, rendered)
                if status in ("supported", "unchanged"):
                    self.assertIn("有 2 個例子支持。距離 0.042，差距 0.120。", rendered)
                    self.assertIn("搜尋涵蓋 7／7 個尺度。", rendered)
                else:
                    self.assertIn("完成 2／7 個搜尋尺度。", rendered)
                self.assertEqual(rendered.count("請縮小範圍再搜尋。"), int(status == "budget_exhausted"))

        full_frame = _frame_search_ui._outcome("budget_exhausted", completed_scales=2, planned_scales=5)
        self.assertEqual(_frame_search_ui.format_outcome_details(full_frame), full_frame.message)
        self.assertNotIn("Selected area only.", _frame_search_ui.format_outcome_details(full_frame))
        self.assertNotIn(
            "A match outside the selected area cannot be ruled out.",
            _frame_search_ui.format_outcome_details(full_frame),
        )

    def test_translated_full_frame_budget_adds_only_the_recovery_hint(self):
        outcome = _frame_search_ui._outcome("budget_exhausted", completed_scales=2, planned_scales=5)
        translations = {
            _frame_search_ui._STATUS_MESSAGES["budget_exhausted"]: "搜尋未完成。",
            "Completed {0} of {1} search scales.": "完成 {0}／{1} 個搜尋尺度。",
            "The search limit was reached. Select a smaller area and search again.": "請縮小範圍再搜尋。",
        }
        self.assertEqual(
            _frame_search_ui.format_outcome_details(outcome, translate=translations.__getitem__),
            "搜尋未完成。 完成 2／5 個搜尋尺度。 請縮小範圍再搜尋。",
        )
        self.assertEqual(_frame_search_ui.format_outcome_details(outcome), outcome.message)

    def test_budget_and_status_copy_are_bounded(self):
        with self.assertRaises(ValueError):
            _frame_search_ui.FrameSearchCoordinator(budget_ms=2501)
        outcome = _frame_search_ui.FrameSearchOutcome(
            "budget_exhausted",
            _frame_search_ui._STATUS_MESSAGES["budget_exhausted"],
            None, 0, None, None, 2500, 2, 5,
        )
        text = _frame_search_ui.format_outcome_details(outcome)
        self.assertIn("did not finish", text)
        self.assertIn("No location is shown", text)
        self.assertNotIn("detail", text)


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
# Signature: OpenAI-Codex_SourceCode04
