"""Offline callback integration tests for one-frame visual search. OpenAI-Codex."""

import ast
from dataclasses import replace
from pathlib import Path
import sys
import textwrap
import threading
import time
from types import SimpleNamespace
import unittest


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app import scope_preview as scope_module
from shadowplayer_worker.perception import visual_frame_search as frame_search
from shadowplayer_worker.app import visual_frame_search_ui as frame_search_ui
from shadowplayer_worker.perception import visual_screen_review
from shadowplayer_worker.teaching import visual_teaching

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = ImageDraw = None


def _visual_model():
    if Image is None:
        raise unittest.SkipTest("Synthetic frame search tests require Pillow")
    anchor = (0.125, 0.125, 0.375, 0.525)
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
        features.append(visual_teaching.extract_masked_region_feature(image, mask_applied=True))
        image.close()
    rows = (
        visual_teaching.VisualExample(1, features[0], 1, "cross", 0, 1, None, anchor, "no_action"),
        visual_teaching.VisualExample(2, features[0], 1, "cross", 50, 1, None, anchor, "no_action"),
        visual_teaching.VisualExample(3, features[1], 2, "bars", 0, 2, None, anchor, "no_action"),
        visual_teaching.VisualExample(4, features[1], 2, "bars", 50, 2, None, anchor, "no_action"),
    )
    return visual_teaching.VisualTeachingModel.fit(rows)


def _synthetic_result(status="supported", region=(110, 54, 174, 118), label_id=1):
    coverage = frame_search.VisualSearchCoverage(
        256, 160, 40_960, 0, 0, 40_960, 5, 5, 320, 140, 3, 4,
        (1.0, 0.9, 1.1, 0.75, 1.25), True, False, "synthetic integration coverage",
    )
    return frame_search.VisualSearchResult(
        status, region, label_id, 2, 0.04, 0.12, coverage, 18,
    )


class _Variable:
    def __init__(self, value):
        self.value = value
        self.owner = threading.get_ident()

    def _assert_owner(self):
        if threading.get_ident() != self.owner:
            raise AssertionError("A fake UI variable was accessed outside its owner thread")

    def get(self):
        self._assert_owner()
        return self.value

    def set(self, value):
        self._assert_owner()
        self.value = value


class _Widget:
    def __init__(self):
        self.options = {}
        self.owner = threading.get_ident()

    def configure(self, **values):
        if threading.get_ident() != self.owner:
            raise AssertionError("A fake UI widget was accessed outside its owner thread")
        self.options.update(values)


class _Tree:
    def __init__(self, selected=()):
        self.selected = tuple(selected)
        self.owner = threading.get_ident()

    def _assert_owner(self):
        if threading.get_ident() != self.owner:
            raise AssertionError("A fake tree was accessed outside its owner thread")

    def selection(self):
        self._assert_owner()
        return self.selected

    def get_children(self, _item=""):
        self._assert_owner()
        return ()


class _Canvas:
    def __init__(self):
        self.rectangles = []
        self.deleted = []
        self.owner = threading.get_ident()

    def _assert_owner(self):
        if threading.get_ident() != self.owner:
            raise AssertionError("A fake canvas was accessed outside its owner thread")

    def delete(self, tag):
        self._assert_owner()
        self.deleted.append(tag)
        if tag == "frame-search-result":
            self.rectangles.clear()

    def create_rectangle(self, *coordinates, **options):
        self._assert_owner()
        self.rectangles.append((coordinates, options))
        return len(self.rectangles)


class _Photo:
    def __init__(self, width=101, height=63):
        self._width = width
        self._height = height
        self.owner = threading.get_ident()

    def width(self):
        if threading.get_ident() != self.owner:
            raise AssertionError("A fake image widget was accessed outside its owner thread")
        return self._width

    def height(self):
        if threading.get_ident() != self.owner:
            raise AssertionError("A fake image widget was accessed outside its owner thread")
        return self._height


class _AfterRoot:
    def __init__(self):
        self.next_id = 0
        self.pending = {}
        self.history = {}
        self.owner = threading.get_ident()

    def _assert_owner(self):
        if threading.get_ident() != self.owner:
            raise AssertionError("A fake UI scheduler was accessed outside its owner thread")

    def after(self, _delay, callback):
        self._assert_owner()
        self.next_id += 1
        handle = f"after-{self.next_id}"
        self.pending[handle] = callback
        self.history[handle] = callback
        return handle

    def after_cancel(self, handle):
        self._assert_owner()
        self.pending.pop(handle, None)

    def fire_next(self):
        self._assert_owner()
        if not self.pending:
            raise AssertionError("No scheduled callback is available")
        handle = next(iter(self.pending))
        callback = self.pending.pop(handle)
        callback()
        return handle


def _nested_functions():
    source = (SOURCE_ROOT / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py").read_text(
        encoding="utf-8",
    )
    module = ast.parse(source)
    main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
    names = {
        "_frame_search_live_binding", "_cancel_frame_search_after",
        "_schedule_frame_search_idle", "_schedule_frame_search_poll",
        "poll_frame_search_idle", "clear_frame_search", "cancel_frame_search",
        "_finish_frame_search", "start_frame_search", "poll_frame_search",
        "refresh_frame_search_label_choices", "frame_search_label_changed",
        "update_screen_review_controls", "draw_frame_search_result",
    }
    found = {
        node.name: node for node in ast.walk(main)
        if isinstance(node, ast.FunctionDef) and node.name in names
    }
    if set(found) != names:
        raise AssertionError(f"Production frame search callbacks are missing {sorted(names - set(found))}")
    return tuple(ast.unparse(found[name]) for name in sorted(names, key=lambda name: found[name].lineno))


_FACTORY_BODY = """
def build_callbacks(image, project, model, rows, coordinator, *,
                    target_value, source_label_value=None, selected=(\"1\",),
                    preview_value=False, authorized_value=True, masks=()):
    active_page = \"monitor\"
    preview_running = preview_value
    target = target_value
    source_label = source_label_value
    frame = image
    photo = _Photo()
    vision_masks = list(masks)
    visual_scope_generation = 4
    visual_scope_revision = 6
    visual_frame_id = 9
    visual_frame_captured_at_ms = 1000
    frame_search_label_var = _Variable(\"Label 1 · cross\")
    frame_search_label_choices = {
        \"Label 1 · cross\": (1, \"cross\"),
        \"Label 2 · bars\": (2, \"bars\"),
    }
    frame_search_coordinator = coordinator
    frame_search_token = None
    frame_search_generation = 0
    frame_search_page_revision = 3
    frame_search_after = None
    frame_search_snapshot = None
    frame_search_frame = None
    frame_search_project = None
    frame_search_model = None
    frame_search_label = None
    frame_search_outcome = None
    frame_search_shutdown = False
    frame_search_status = _Variable(\"Ready\")
    screen_review_plan = None
    screen_review_snapshots = []
    screen_review_confirmed = _Variable(False)
    screen_review_bounds_text = _Variable(\"Ready\")
    screen_review_status = _Variable(\"Ready\")
    screen_review_project_tree = _Tree(selected)
    screen_review_project_signature = scope_module.screen_review_catalog_signature(rows)
    screen_review_result_tree = _Tree()
    screen_review_preview_button = _Widget()
    screen_review_consent_check = _Widget()
    screen_review_run_button = _Widget()
    screen_review_clear_button = _Widget()
    frame_search_label_combo = _Widget()
    frame_search_run_button = _Widget()
    frame_search_cancel_button = _Widget()
    frame_search_clear_button = _Widget()
    frame_search_canvas_item = None
    canvas = _Canvas()
    root = _AfterRoot()
    authorized = authorized_value
    rows_holder = [tuple(rows)]
    show_calls = [0]
    status_set = frame_search_status

    def _screen_review_project_rows():
        return tuple(rows_holder[0])

    def _screen_review_is_authorized():
        return authorized

    def current_configured_secrets():
        return ()

    def show():
        show_calls[0] += 1
        draw_frame_search_result()

    __CALLBACKS__

    def set_page_revision(value):
        nonlocal frame_search_page_revision
        frame_search_page_revision = value

    def set_page(value):
        nonlocal active_page
        active_page = value

    def set_source(value, *, as_region=False):
        nonlocal target, source_label
        target = None if as_region else value
        source_label = value if as_region else None

    def set_authorized(value):
        nonlocal authorized
        authorized = value

    def set_preview(value):
        nonlocal preview_running
        preview_running = value

    def set_frame(value):
        nonlocal frame
        frame = value

    def set_masks(value):
        vision_masks[:] = value

    def set_selection(value):
        screen_review_project_tree.selected = tuple(value)

    def set_label(value):
        frame_search_label_var.set(value)

    def set_rows(value):
        rows_holder[0] = [tuple(value)]

    def inspect_state():
        return SimpleNamespace(
            token=frame_search_token, generation=frame_search_generation,
            snapshot=frame_search_snapshot, bound_frame=frame_search_frame,
            outcome=frame_search_outcome, label=frame_search_label,
            after=frame_search_after, status=frame_search_status.get(),
            rectangles=tuple(canvas.rectangles), deleted=tuple(canvas.deleted),
            coordinator=frame_search_coordinator, root=root,
            show_count=show_calls[0], mask_count=len(vision_masks),
            label_choices=dict(frame_search_label_choices),
        )

    return SimpleNamespace(
        start=start_frame_search, poll=poll_frame_search, cancel=cancel_frame_search,
        binding=_frame_search_live_binding,
        clear=clear_frame_search, refresh_labels=refresh_frame_search_label_choices,
        label_changed=frame_search_label_changed, set_page_revision=set_page_revision,
        set_page=set_page, set_source=set_source, set_authorized=set_authorized,
        set_preview=set_preview, set_frame=set_frame, set_masks=set_masks,
        set_selection=set_selection, set_label=set_label, set_rows=set_rows,
        inspect=inspect_state, root=root, status=status_set, photo=photo,
    )
"""


def _build_callbacks(image, project, model, coordinator, *, masker=None, **options):
    rows = ((1, "Project 1", project, model, tuple(model.examples), model.normalized_region_anchor),)
    callbacks = _nested_functions()
    body = _FACTORY_BODY.replace(
        "    __CALLBACKS__",
        "\n\n".join(textwrap.indent(callback, "    ") for callback in callbacks),
    )
    namespace = {
        "Image": Image,
        "MIN_PREDICTION_SUPPORT": visual_teaching.MIN_PREDICTION_SUPPORT,
        "SimpleNamespace": SimpleNamespace,
        "apply_exclusion_masks": masker or scope_module.apply_exclusion_masks,
        "frame_search_ui": frame_search_ui,
        "replace": replace,
        "scope_module": scope_module,
        "screen_review_catalog_signature": scope_module.screen_review_catalog_signature,
        "_Photo": _Photo,
        "_Tree": _Tree,
        "_Variable": _Variable,
        "_Widget": _Widget,
        "_Canvas": _Canvas,
        "_AfterRoot": _AfterRoot,
        "current_configured_secrets": lambda: (),
        "_contains_configured_secret": scope_module._contains_configured_secret,
        "format_teach_comparison_reason": lambda _reason: "unknown",
    }
    for _name in (
        "frame_search_coordinator", "screen_review_project_tree", "screen_review_confirmed",
        "screen_review_preview_button", "screen_review_consent_check", "screen_review_run_button",
        "screen_review_clear_button", "screen_review_result_tree", "screen_review_plan",
        "screen_review_snapshots", "screen_review_bounds_text", "screen_review_status",
        "frame_search_label_var", "frame_search_label_choices", "frame_search_label_combo",
        "frame_search_run_button", "frame_search_cancel_button", "frame_search_clear_button",
        "frame_search_status", "frame_search_token", "frame_search_generation",
        "frame_search_page_revision", "frame_search_after", "frame_search_snapshot",
        "frame_search_frame", "frame_search_project", "frame_search_model", "frame_search_label",
        "frame_search_outcome", "frame_search_shutdown", "visual_scope_generation",
        "visual_scope_revision", "visual_frame_id", "visual_frame_captured_at_ms", "target",
        "source_label", "frame", "photo", "active_page", "preview_running", "vision_masks",
        "frame_search_coordinator", "screen_review_project_signature", "root", "canvas",
    ):
        namespace.setdefault(_name, None)
    exec(compile(body, "scope_preview.frame_search_callback_fixture", "exec"), namespace)
    coordinator_value = coordinator
    wrapped_masker_calls = []

    def tracked_masker(source, masks):
        masked = (masker or scope_module.apply_exclusion_masks)(source, masks)
        wrapped_masker_calls.append((source, tuple(masks), masked))
        return masked

    callback_factory = namespace["build_callbacks"]
    # The fixture constructor accepts its injected application collaborators by closure globals.
    namespace.update({
        "scope_module": scope_module,
        "frame_search_ui": frame_search_ui,
        "apply_exclusion_masks": tracked_masker,
        "current_configured_secrets": lambda: (),
    })
    fixture = callback_factory(
        image, project, model, rows, coordinator_value,
        target_value=options.pop("target_value", object()),
        source_label_value=options.pop("source_label_value", None),
        selected=options.pop("selected", ("1",)),
        preview_value=options.pop("preview_value", False),
        authorized_value=options.pop("authorized_value", True),
        masks=options.pop("masks", ()),
    )
    return fixture, wrapped_masker_calls


def _wait_for(predicate, timeout=2.5):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.005)
    return bool(predicate())


class VisualFrameSearchIntegrationTests(unittest.TestCase):
    def setUp(self):
        if Image is None:
            self.skipTest("Synthetic frame search tests require Pillow")
        self.model = _visual_model()

    def _project(self):
        return SimpleNamespace(model=self.model, examples=self.model.examples)

    def _frame(self):
        return Image.new("RGB", (256, 160), (24, 24, 24))

    def test_production_callback_uses_masked_copy_and_projects_to_the_visible_thumbnail(self):
        frame = self._frame()
        frame.putpixel((2, 2), (255, 0, 255))
        project = self._project()
        seen = []
        worker_images = []
        owner = threading.get_ident()
        worker_finished = threading.Event()

        def fake_search(image, masks, model_snapshot, label_id, **kwargs):
            seen.append((threading.get_ident(), image.getpixel((2, 2)), tuple(masks), label_id))
            worker_images.append(image)
            worker_finished.set()
            return _synthetic_result(label_id=label_id)

        coordinator = frame_search_ui.FrameSearchCoordinator(search=fake_search)
        callbacks, masked = _build_callbacks(
            frame, project, self.model, coordinator, masks=((0, 0, 8, 8),),
        )
        try:
            binding = callbacks.binding()
            self.assertEqual(binding[0].masks, ((0, 0, 8, 8),))
            self.assertTrue(callbacks.start())
            self.assertEqual(len(masked), 1)
            self.assertEqual(masked[0][1], ((0, 0, 8, 8),))
            self.assertTrue(worker_finished.wait(2.0))
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            callbacks.root.fire_next()
            result = callbacks.inspect()
            self.assertEqual(result.outcome.status, "supported")
            self.assertEqual(result.label, "Label 1 · cross")
            self.assertEqual(seen[0][0] != owner, True)
            self.assertEqual(seen[0][1], (0, 0, 0))
            self.assertEqual(seen[0][2], ((0, 0, 8, 8),))
            self.assertEqual(seen[0][3], 1)
            self.assertEqual(len(result.rectangles), 1)
            expected = frame_search_ui.project_half_open_rect(
                result.outcome.region, frame.size, (0, 0, callbacks.photo.width(), callbacks.photo.height()),
            )
            self.assertEqual(result.rectangles[0][0], expected)
            self.assertEqual(result.rectangles[0][1]["tags"], ("frame-search-result",))
            self.assertIn("frame pixels", result.status)
            self.assertIn("not probabilities", result.status)
            with self.assertRaises((ValueError, RuntimeError)):
                worker_images[0].getpixel((2, 2))
            with self.assertRaises((ValueError, RuntimeError)):
                masked[0][2].getpixel((2, 2))
            self.assertEqual(frame.getpixel((2, 2)), (255, 0, 255))
        finally:
            coordinator.cancel()
            frame.close()

    def test_search_callback_uses_the_real_search_core_on_one_synthetic_frame(self):
        frame = self._frame()
        icon = Image.new("RGB", (64, 64), (24, 24, 24))
        draw = ImageDraw.Draw(icon)
        draw.rectangle((8, 28, 56, 36), fill=(230, 230, 230))
        draw.rectangle((28, 8, 36, 56), fill=(230, 230, 230))
        frame.paste(icon, (110, 54))
        icon.close()
        coordinator = frame_search_ui.FrameSearchCoordinator(budget_ms=2500)
        callbacks, _masked = _build_callbacks(frame, self._project(), self.model, coordinator)
        try:
            self.assertTrue(callbacks.start())
            self.assertTrue(_wait_for(lambda: not coordinator.busy, timeout=3.0))
            callbacks.root.fire_next()
            result = callbacks.inspect()
            self.assertEqual(result.outcome.status, "supported")
            self.assertGreaterEqual(result.outcome.support_count, 2)
            self.assertIsNotNone(result.outcome.region)
            self.assertTrue(result.rectangles)
        finally:
            coordinator.cancel()
            frame.close()

    def test_search_is_rejected_before_masking_when_not_paused_authorized_or_single_project(self):
        for options in (
            {"preview_value": True}, {"authorized_value": False}, {"selected": ()},
            {"selected": ("1", "2")},
        ):
            with self.subTest(options=options):
                frame = self._frame()
                calls = []
                coordinator = frame_search_ui.FrameSearchCoordinator(
                    search=lambda *_args, **_kwargs: calls.append("sent") or _synthetic_result(),
                )
                callbacks, masked = _build_callbacks(
                    frame, self._project(), self.model, coordinator, **options,
                )
                try:
                    self.assertFalse(callbacks.start())
                    self.assertEqual(masked, [])
                    self.assertEqual(calls, [])
                    self.assertEqual(callbacks.inspect().rectangles, ())
                finally:
                    coordinator.cancel()
                    frame.close()

    def test_window_and_one_shot_region_sources_are_bound_to_the_same_explicit_action(self):
        for as_region in (False, True):
            frame = self._frame()
            source = "authorized region" if as_region else object()
            seen = []
            coordinator = frame_search_ui.FrameSearchCoordinator(
                search=lambda image, masks, model, label_id, **kwargs:
                seen.append(label_id) or _synthetic_result(label_id=label_id),
            )
            options = (
                {"target_value": None, "source_label_value": source}
                if as_region else {"target_value": source}
            )
            callbacks, _masked = _build_callbacks(
                frame, self._project(), self.model, coordinator, **options,
            )
            try:
                self.assertTrue(callbacks.start())
                self.assertTrue(_wait_for(lambda: not coordinator.busy))
                callbacks.root.fire_next()
                self.assertEqual(callbacks.inspect().outcome.status, "supported")
                self.assertEqual(seen, [1])
            finally:
                coordinator.cancel()
                frame.close()

    def test_authorization_frame_mask_page_project_and_label_changes_drop_queued_results(self):
        changes = (
            lambda app: app.set_authorized(False),
            lambda app, other_frame: app.set_frame(other_frame),
            lambda app, _other_frame: app.set_masks(((0, 0, 2, 2),)),
            lambda app, _other_frame: app.set_source(object()),
            lambda app, _other_frame: app.set_selection(()),
            lambda app, _other_frame: app.set_rows(()),
            lambda app: app.set_page_revision(4),
            lambda app: app.set_page("ai_assist"),
            lambda app: app.set_label("Label 2 · bars"),
        )
        for change in changes:
            with self.subTest(change=change):
                frame = self._frame()
                other_frame = self._frame()
                coordinator = frame_search_ui.FrameSearchCoordinator(
                    search=lambda *_args, **_kwargs: _synthetic_result(),
                )
                callbacks, _masked = _build_callbacks(
                    frame, self._project(), self.model, coordinator,
                )
                try:
                    self.assertTrue(callbacks.start())
                    self.assertTrue(_wait_for(lambda: not coordinator.busy))
                    if change.__code__.co_argcount == 2:
                        change(callbacks, other_frame)
                    else:
                        change(callbacks)
                    callbacks.root.fire_next()
                    result = callbacks.inspect()
                    self.assertIsNone(result.outcome)
                    self.assertEqual(result.rectangles, ())
                    self.assertIsNone(result.token)
                finally:
                    coordinator.cancel()
                    frame.close()
                    other_frame.close()

    def test_cancel_and_replayed_old_after_callback_cannot_change_a_new_search(self):
        frame = self._frame()
        starts = []
        release_second = threading.Event()
        second_started = threading.Event()

        def controlled_search(*_args, **_kwargs):
            starts.append(threading.get_ident())
            if len(starts) == 2:
                second_started.set()
                release_second.wait(2.0)
            return _synthetic_result()

        coordinator = frame_search_ui.FrameSearchCoordinator(search=controlled_search)
        callbacks, _masked = _build_callbacks(frame, self._project(), self.model, coordinator)
        try:
            self.assertTrue(callbacks.start())
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            old_handle = next(iter(callbacks.root.pending))
            old_callback = callbacks.root.history[old_handle]
            callbacks.set_page_revision(4)
            old_callback()
            self.assertIsNone(callbacks.inspect().token)
            self.assertTrue(callbacks.start())
            self.assertTrue(second_started.wait(1.0))
            new_token = callbacks.inspect().token
            old_callback()
            self.assertEqual(callbacks.inspect().token, new_token)
            self.assertTrue(coordinator.busy)
            self.assertTrue(callbacks.cancel())
            release_second.set()
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            self.assertEqual(callbacks.inspect().rectangles, ())
        finally:
            release_second.set()
            coordinator.cancel()
            frame.close()

    def test_replayed_poll_after_success_cannot_change_result_or_cancel_a_new_search(self):
        frame = self._frame()
        calls = []

        def fake_search(*_args, **_kwargs):
            calls.append(len(calls) + 1)
            return _synthetic_result()

        coordinator = frame_search_ui.FrameSearchCoordinator(search=fake_search)
        callbacks, _masked = _build_callbacks(frame, self._project(), self.model, coordinator)
        try:
            self.assertTrue(callbacks.start())
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            old_handle = next(iter(callbacks.root.pending))
            old_callback = callbacks.root.history[old_handle]
            callbacks.root.fire_next()
            first = callbacks.inspect()
            self.assertEqual(first.outcome.status, "supported")
            first_generation = first.generation

            old_callback()
            replayed = callbacks.inspect()
            self.assertIs(replayed.outcome, first.outcome)
            self.assertEqual(replayed.generation, first_generation)
            self.assertEqual(len(replayed.rectangles), 1)

            self.assertTrue(callbacks.start())
            second = callbacks.inspect()
            self.assertIsNotNone(second.token)
            second_token = second.token
            second_after = second.after
            old_callback()
            self.assertEqual(callbacks.inspect().token, second_token)
            self.assertEqual(callbacks.inspect().after, second_after)
            self.assertEqual(len(calls), 2)
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            callbacks.root.fire_next()
            self.assertEqual(callbacks.inspect().outcome.status, "supported")
        finally:
            coordinator.cancel()
            frame.close()

    def test_none_poll_is_rescheduled_without_rereading_busy(self):
        frame = self._frame()
        calls = []

        class _RacingCoordinator:
            busy = False

            def start(self, snapshot, _image, _project, _model):
                self.snapshot = snapshot
                return 17

            def poll(self, token, snapshot):
                calls.append((token, snapshot))
                if len(calls) == 1:
                    return None
                return frame_search_ui.FrameSearchUpdate(
                    token, "complete", frame_search_ui.FrameSearchOutcome(
                        "supported", "Synthetic supported result.", (110, 54, 174, 118),
                        2, 0.04, 0.12, 18, 3, 3,
                    ),
                )

            def cancel(self, _token=None):
                return True

        callbacks, _masked = _build_callbacks(
            frame, self._project(), self.model, _RacingCoordinator(),
        )
        try:
            self.assertTrue(callbacks.start())
            callbacks.root.fire_next()
            after_none = callbacks.inspect()
            self.assertEqual(after_none.token, 17)
            self.assertIsNotNone(after_none.after)
            self.assertIsNone(after_none.outcome)
            callbacks.root.fire_next()
            self.assertEqual(len(calls), 2)
            self.assertEqual(callbacks.inspect().outcome.status, "supported")
        finally:
            callbacks.clear("Test complete.")
            frame.close()

    def test_production_invalidation_hooks_clear_search_on_page_frame_scope_and_close(self):
        source = (SOURCE_ROOT / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py").read_text(
            encoding="utf-8",
        )
        tree = ast.parse(source)
        main = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        nodes = {
            node.name: node for node in ast.walk(main)
            if isinstance(node, ast.FunctionDef)
        }
        self.assertIn("clear_frame_search", ast.unparse(nodes["invalidate_screen_review"]))
        self.assertIn("frame_search_page_revision", ast.unparse(nodes["show_page"]))
        self.assertIn("clear_frame_search", ast.unparse(nodes["poll_preview"]))
        self.assertIn("clear_frame_search", ast.unparse(nodes["close_app"]))
        self.assertIn("frame_search_shutdown = True", ast.unparse(nodes["close_app"]))
        label_handler = ast.unparse(nodes["frame_search_label_changed"])
        self.assertIn("clear_frame_search", label_handler)
        self.assertIn("screen_review_catalog_signature", ast.unparse(nodes["_frame_search_live_binding"]))
        self.assertIn(
            "_screen_review_is_authorized",
            ast.unparse(nodes["_frame_search_live_binding"]),
        )


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
