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
from unittest.mock import Mock


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app import display_language
from shadowplayer_worker.app.located_action_review import LocatedActionResult
from shadowplayer_worker.app import scope_preview as scope_module
from shadowplayer_worker.perception import visual_frame_search as frame_search
from shadowplayer_worker.app import visual_frame_search_ui as frame_search_ui
from shadowplayer_worker.perception import visual_screen_review
from shadowplayer_worker.teaching import visual_teaching
from shadowplayer_worker.teaching.visual_teaching_runtime import VisualTeachingProject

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


def _synthetic_result(status="supported", region=(110, 54, 174, 118), label_id=1, *, search_region=None):
    pixels = 40_960
    factors = frame_search.SEARCH_SCALES
    if search_region is not None:
        left, top, right, bottom = search_region
        pixels = (right - left) * (bottom - top)
        factors = frame_search.SCOPED_SEARCH_SCALES
    coverage = frame_search.VisualSearchCoverage(
        256, 160, pixels, 0, 0, pixels, len(factors), len(factors), 320, 140, 3, 4,
        factors, True, False, "synthetic integration coverage", search_region=search_region,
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


class _PickerHost:
    def __init__(self, parent, **options):
        self.parent = parent
        self.destroyed = False

    def grid(self, **options):
        pass

    def destroy(self):
        self.destroyed = True

    def winfo_exists(self):
        return not self.destroyed


class _PickerView:
    """Replace the Tk thumbnail widget while keeping the production owner callbacks."""

    def __init__(self, parent, *, translate, is_current, on_search, on_cancel, anchor_size=None):
        self.parent = parent
        self.anchor_size = anchor_size
        self.is_current = is_current
        self.on_search = on_search
        self.on_cancel = on_cancel
        self.masked_pixel = None
        self.opened = False
        self.image = None

    def open(self, masked_frame, masks):
        if self.is_current() is not True:
            return False
        self.image = masked_frame
        self.masked_pixel = masked_frame.getpixel((2, 2))
        self.opened = True
        return True

    def close(self):
        self.opened = False

    def submit(self, bounds):
        self.close()
        return self.on_search(bounds)

    def cancel(self):
        self.close()
        self.on_cancel()


class _ActionPanel:
    """Stand in for the Tk panel. The production code still owns every result and callback."""

    def __init__(self, parent, *, locale, on_review, on_cancel, on_reveal):
        self.frame = _PickerHost(parent)
        self.available = False
        self.on_review = on_review
        self.on_cancel = on_cancel
        self.finish = Mock()
        self.reset = Mock()
        on_reveal(self.frame)

    def set_available(self, available):
        self.available = available
        if not available:
            self.reset()


def _nested_functions():
    source = (SOURCE_ROOT / "src" / "python" / "shadowplayer_worker" / "app" / "scope_preview.py").read_text(
        encoding="utf-8",
    )
    module = ast.parse(source)
    main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
    names = {
        "_visual_scope_is_current", "_screen_review_is_authorized",
        "_frame_search_selected_region", "_valid_frame_search_region", "_frame_search_live_binding",
        "_frame_search_picker_available", "_frame_search_picker_has_focus",
        "_located_action_binding", "clear_located_action_review", "sync_located_action_review",
        "schedule_located_action_poll", "start_located_action_review", "poll_located_action_review",
        "located_action_focus_left",
        "_close_frame_search_picker", "_invalidate_frame_search_picker", "open_frame_search_picker",
        "_cancel_frame_search_after",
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
                    preview_value=False, authorized_value=True, masks=(), action_review=None):
    active_page = \"monitor\"
    preview_running = preview_value
    target = target_value
    source_label = source_label_value
    frame = image
    photo = _Photo()
    vision_masks = list(masks)
    mask_mode = crop_mode = visual_region_mode = False
    digit_strip_selection_mode = bar_measurement_mode = False
    start = region_selection_token = None
    practice_run = one_direction_action_panel = None
    ai_worker_busy = ai_review_busy = historical_review_busy = False
    visual_project = VisualTeachingProject()
    visual_scope_mode = "one_shot_region" if target is None else "selected_window"
    visual_scope_generation = 4
    visual_scope_revision = 6
    visual_frame_id = 9
    visual_frame_captured_at_ms = 1000
    visual_region_frame_id = visual_region_generation = None
    frame_search_label_var = _Variable(\"Label 1 · cross\")
    frame_search_label_choices = {
        \"Label 1 · cross\": (1, \"cross\"),
        \"Label 2 · bars\": (2, \"bars\"),
    }
    frame_search_coordinator = coordinator
    located_action_review = action_review
    located_action_after = located_action_request = located_action_panel = located_action_available = None
    frame_search_token = None
    frame_search_generation = 0
    frame_search_page_revision = 3
    frame_search_after = None
    frame_search_snapshot = None
    frame_search_frame = None
    frame_search_selection = None
    frame_search_picker = None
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
    frame_search_area_button = _Widget()
    frame_search_picker_button = _Widget()
    frame_search_panel = _Widget()
    frame_search_cancel_button = _Widget()
    frame_search_clear_button = _Widget()
    frame_search_canvas_item = None
    canvas = _Canvas()
    root = _AfterRoot()
    focused = True
    root.focus_displayof = lambda: root if focused else None
    root.winfo_toplevel = lambda: root
    root.winfo_viewable = lambda: True
    root.grab_current = lambda: None
    monitor_scroll_canvas = object()
    monitor_ui = SimpleNamespace(bind_reveal=Mock())
    authorized = authorized_value
    rows_holder = [tuple(rows)]
    show_calls = [0]
    status_set = frame_search_status

    def _screen_review_project_rows():
        return tuple(rows_holder[0])

    def _current_visual_source_is_current(check_target, check_source):
        # The native source check is the synthetic boundary.
        return authorized is True and check_target is target and check_source == source_label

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
        nonlocal target, source_label, visual_scope_mode
        target = None if as_region else value
        source_label = value if as_region else "authorized window"
        visual_scope_mode = "one_shot_region" if as_region else "selected_window"

    def set_authorized(value):
        nonlocal authorized
        authorized = value

    def set_preview(value):
        nonlocal preview_running
        preview_running = value

    def set_focus(value):
        nonlocal focused
        focused = value

    def replace_model(model):
        slot, name, project, _old_model, _examples, _anchor = rows_holder[0][0]
        rows_holder[0] = ((slot, name, project, model, model.examples, model.normalized_region_anchor),)

    def replace_outcome():
        nonlocal frame_search_outcome
        frame_search_outcome = replace(frame_search_outcome)

    def set_bar_selection(value):
        nonlocal bar_measurement_mode
        bar_measurement_mode = value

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
        rows_holder[0] = tuple(value)

    def select_area(bounds):
        nonlocal visual_region_frame_id, visual_region_generation
        selection = visual_project.select_region(frame.size, bounds, tuple(vision_masks))
        visual_region_frame_id = visual_frame_id
        visual_region_generation = visual_scope_generation
        update_screen_review_controls()
        return selection

    def inspect_state():
        return SimpleNamespace(
            token=frame_search_token, generation=frame_search_generation,
            snapshot=frame_search_snapshot, bound_frame=frame_search_frame,
            bound_selection=frame_search_selection, outcome=frame_search_outcome,
            label=frame_search_label, area_state=frame_search_area_button.options["state"],
            after=frame_search_after, status=frame_search_status.get(),
            rectangles=tuple(canvas.rectangles), deleted=tuple(canvas.deleted),
            coordinator=frame_search_coordinator, root=root,
            show_count=show_calls[0], mask_count=len(vision_masks),
            label_choices=dict(frame_search_label_choices),
            picker=frame_search_picker[2] if frame_search_picker is not None else None,
            picker_state=frame_search_picker_button.options["state"],
            teaching_selection=visual_project.region_selection,
            action_panel=located_action_panel, action_after=located_action_after,
        )

    update_screen_review_controls()
    return SimpleNamespace(
        start=start_frame_search, poll=poll_frame_search, cancel=cancel_frame_search,
        binding=_frame_search_live_binding,
        clear=clear_frame_search, refresh_labels=refresh_frame_search_label_choices,
        label_changed=frame_search_label_changed, set_page_revision=set_page_revision,
        set_page=set_page, set_source=set_source, set_authorized=set_authorized,
        set_preview=set_preview, set_frame=set_frame, set_masks=set_masks,
        set_selection=set_selection, set_label=set_label, set_rows=set_rows,
        select_area=select_area, refresh_controls=update_screen_review_controls,
        open_picker=open_frame_search_picker, invalidate_picker=_invalidate_frame_search_picker,
        set_focus=set_focus, set_bar_selection=set_bar_selection,
        replace_model=replace_model, replace_outcome=replace_outcome,
        focus_left=located_action_focus_left,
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
        "language": SimpleNamespace(text=lambda key: display_language.text(key, "en-US"),
                                    current=lambda: "en-US"),
        "ACTION_SOURCES": visual_teaching.ACTION_SOURCES,
        "LocatedActionPanel": _ActionPanel,
        "LocatedActionResult": LocatedActionResult,
        "Mock": Mock,
        "VisualTeachingProject": VisualTeachingProject,
        "replace": replace,
        "scope_module": scope_module,
        "screen_review_catalog_signature": scope_module.screen_review_catalog_signature,
        "_Photo": _Photo,
        "_Tree": _Tree,
        "_Variable": _Variable,
        "_Widget": _Widget,
        "_Canvas": _Canvas,
        "_AfterRoot": _AfterRoot,
        "_PickedFrameSearchArea": scope_module._PickedFrameSearchArea,
        "SearchAreaPicker": _PickerView,
        "tk": SimpleNamespace(TclError=RuntimeError), "ttk": SimpleNamespace(Frame=_PickerHost),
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
        source_label_value=options.pop("source_label_value", "authorized window"),
        selected=options.pop("selected", ("1",)),
        preview_value=options.pop("preview_value", False),
        authorized_value=options.pop("authorized_value", True),
        masks=options.pop("masks", ()),
        action_review=options.pop("action_review", None),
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

    # OpenAI-Codex_SourceCode04: run the real eligibility, binding, and drawing callbacks.
    def test_selected_search_draws_absolute_bounds_and_full_frame_does_not_reuse_selection(self):
        frame = self._frame()
        calls = []

        def search(_image, _masks, _model, label_id, **options):
            calls.append(dict(options))
            return _synthetic_result(label_id=label_id, search_region=options.get("search_region"))

        coordinator = frame_search_ui.FrameSearchCoordinator(search=search)
        callbacks, masked = _build_callbacks(frame, self._project(), self.model, coordinator)
        try:
            self.assertEqual(callbacks.inspect().area_state, "disabled")
            bounds = (100, 48, 184, 128)
            selection = callbacks.select_area(bounds)
            self.assertEqual(callbacks.inspect().area_state, "normal")
            self.assertTrue(callbacks.start(selected_area=True))
            pending = callbacks.inspect()
            self.assertIs(pending.bound_selection, selection)
            self.assertEqual(pending.snapshot.selection_identity, id(selection))
            self.assertEqual(pending.snapshot.search_region, bounds)
            self.assertEqual(pending.area_state, "disabled")
            self.assertIn("Searching for cross in the selected area.", pending.status)
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            callbacks.root.fire_next()
            scoped = callbacks.inspect()
            self.assertEqual(scoped.outcome.status, "supported")
            self.assertEqual(scoped.outcome.completed_scales, 7)
            self.assertEqual(scoped.outcome.region, (110, 54, 174, 118))
            self.assertEqual(scoped.status.count("Selected area only."), 1)
            self.assertIn("cross is located in frame pixels 110, 54, 174, 118.", scoped.status)
            expected_box = frame_search_ui.project_half_open_rect(
                (110, 54, 174, 118), frame.size,
                (0, 0, callbacks.photo.width(), callbacks.photo.height()),
            )
            self.assertEqual([coordinates for coordinates, _ in scoped.rectangles], [expected_box])
            self.assertEqual(calls[0]["search_region"], bounds)

            self.assertTrue(callbacks.start())
            full_pending = callbacks.inspect()
            self.assertIsNone(full_pending.bound_selection)
            self.assertIsNone(full_pending.snapshot.search_region)
            self.assertEqual(full_pending.rectangles, ())
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            callbacks.root.fire_next()
            full = callbacks.inspect()
            self.assertEqual(full.outcome.status, "supported")
            self.assertEqual(full.outcome.completed_scales, 5)
            self.assertNotIn("Selected area only.", full.status)
            self.assertNotIn("search_region", calls[1])
            self.assertEqual(len(masked), 2)
        finally:
            coordinator.cancel()
            frame.close()

    def test_equal_bounds_reselection_expires_queued_result_and_old_poll_cannot_reuse_it(self):
        frame = self._frame()
        calls = []

        def search(_image, _masks, _model, label_id, *, search_region, **_options):
            calls.append(search_region)
            return _synthetic_result(label_id=label_id, search_region=search_region)

        coordinator = frame_search_ui.FrameSearchCoordinator(search=search)
        callbacks, _masked = _build_callbacks(frame, self._project(), self.model, coordinator)
        try:
            bounds = (100, 48, 184, 128)
            original = callbacks.select_area(bounds)
            self.assertTrue(callbacks.start(selected_area=True))
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            old_handle = next(iter(callbacks.root.pending))
            old_poll = callbacks.root.history[old_handle]
            replacement = callbacks.select_area(bounds)
            self.assertEqual(original.bounds, replacement.bounds)
            self.assertIsNot(original, replacement)
            self.assertIs(callbacks.inspect().bound_selection, original)
            callbacks.root.fire_next()
            stale = callbacks.inspect()
            self.assertIsNone(stale.token)
            self.assertIsNone(stale.snapshot)
            self.assertIsNone(stale.bound_selection)
            self.assertIsNone(stale.outcome)
            self.assertEqual(stale.rectangles, ())
            self.assertIn("The search result was cleared.", stale.status)

            self.assertTrue(callbacks.start(selected_area=True))
            latest = callbacks.inspect()
            self.assertIs(latest.bound_selection, replacement)
            self.assertEqual(latest.snapshot.selection_identity, id(replacement))
            old_poll()
            self.assertEqual(callbacks.inspect().token, latest.token)
            self.assertEqual(callbacks.inspect().after, latest.after)
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            callbacks.root.fire_next()
            self.assertEqual(callbacks.inspect().outcome.status, "supported")
            self.assertEqual(calls, [bounds, bounds])
        finally:
            coordinator.cancel()
            frame.close()

    def test_mask_overlap_blocks_search_and_invalidates_queued_selected_result(self):
        frame = self._frame()
        calls = []

        def search(_image, _masks, _model, label_id, *, search_region, **_options):
            calls.append(search_region)
            return _synthetic_result(label_id=label_id, search_region=search_region)

        coordinator = frame_search_ui.FrameSearchCoordinator(search=search)
        callbacks, masked = _build_callbacks(frame, self._project(), self.model, coordinator)
        try:
            bounds = (100, 48, 184, 128)
            overlap = ((110, 54, 120, 64),)
            callbacks.select_area(bounds)
            callbacks.set_masks(overlap)
            callbacks.refresh_controls()
            self.assertEqual(callbacks.inspect().area_state, "disabled")
            self.assertFalse(callbacks.start(selected_area=True))
            self.assertEqual(
                callbacks.inspect().status,
                "Use the teaching area on this frame, or choose a separate search area.",
            )
            self.assertEqual(masked, [])
            self.assertEqual(calls, [])

            adjacent = ((184, 48, 194, 64),)
            callbacks.set_masks(adjacent)
            callbacks.refresh_controls()
            self.assertEqual(callbacks.inspect().area_state, "normal")
            self.assertTrue(callbacks.start(selected_area=True))
            self.assertEqual(masked[0][1], adjacent)
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            callbacks.set_masks(overlap)
            callbacks.root.fire_next()
            stale = callbacks.inspect()
            self.assertEqual(stale.area_state, "disabled")
            self.assertIsNone(stale.token)
            self.assertIsNone(stale.bound_selection)
            self.assertIsNone(stale.outcome)
            self.assertEqual(stale.rectangles, ())
            self.assertIn("The search result was cleared.", stale.status)
            self.assertEqual(calls, [bounds])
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
                    self.assertFalse(callbacks.open_picker())
                    self.assertIsNone(callbacks.inspect().picker)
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
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            self.assertEqual(len(calls), 2)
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

    # OpenAI-Codex_SourceCode01: the owner's independent selection uses the real bounded worker.
    def test_independent_picker_searches_once_without_replacing_the_teaching_area(self):
        frame = self._frame()
        frame.putpixel((2, 2), (255, 0, 255))
        calls = []

        def search(_image, _masks, _model, label_id, *, search_region, **_options):
            calls.append(search_region)
            return _synthetic_result(label_id=label_id, search_region=search_region)

        coordinator = frame_search_ui.FrameSearchCoordinator(search=search)
        callbacks, copies = _build_callbacks(
            frame, self._project(), self.model, coordinator, masks=((0, 0, 8, 8),),
        )
        try:
            original = callbacks.select_area((32, 20, 96, 84))
            self.assertEqual(callbacks.inspect().picker_state, "normal")
            self.assertIsNone(callbacks.inspect().picker)
            self.assertTrue(callbacks.open_picker())
            live = callbacks.inspect()
            picker = live.picker
            self.assertEqual(live.picker_state, "disabled")
            self.assertTrue(picker.opened)
            self.assertEqual(picker.anchor_size, (64, 64))
            self.assertEqual(picker.masked_pixel, (0, 0, 0))
            self.assertEqual(frame.getpixel((2, 2)), (255, 0, 255))
            self.assertIs(picker.image, copies[0][2])
            with self.assertRaises(ValueError):
                picker.image.getpixel((2, 2))
            self.assertEqual(calls, [])
            self.assertFalse(coordinator.busy)
            self.assertFalse(callbacks.start(picker_submission=(object(), (100, 48, 184, 128))))

            bounds = (100, 48, 184, 128)
            self.assertTrue(picker.submit(bounds))
            self.assertTrue(picker.parent.destroyed)
            started = callbacks.inspect()
            self.assertIsNone(started.picker)
            self.assertEqual(started.snapshot.search_region, bounds)
            self.assertEqual(started.snapshot.selection_identity, id(started.bound_selection))
            self.assertIs(started.teaching_selection, original)
            self.assertFalse(picker.on_search(bounds))
            self.assertTrue(_wait_for(lambda: not coordinator.busy))
            callbacks.root.fire_next()
            rendered = callbacks.inspect()
            self.assertEqual(calls, [bounds])
            self.assertEqual(rendered.outcome.completed_scales, 7)
            expected_box = frame_search_ui.project_half_open_rect(
                (110, 54, 174, 118), frame.size,
                (0, 0, callbacks.photo.width(), callbacks.photo.height()),
            )
            self.assertEqual([coordinates for coordinates, _ in rendered.rectangles], [expected_box])
            self.assertIs(rendered.teaching_selection, original)
            self.assertEqual(len(copies), 2)
        finally:
            callbacks.clear("Test complete.")
            frame.close()

    # OpenAI-Codex_SourceCode01: use the current half-open projection even with a separate teaching selection.
    def test_picker_uses_the_projected_anchor_size_without_starting_a_search(self):
        frame = Image.new("RGB", (320, 192), (24, 24, 24))
        search = Mock()
        coordinator = frame_search_ui.FrameSearchCoordinator(search=search)
        callbacks, copies = _build_callbacks(frame, self._project(), self.model, coordinator)
        try:
            teaching_area = callbacks.select_area((32, 20, 96, 84))
            self.assertEqual(teaching_area.bounds, (32, 20, 96, 84))
            self.assertTrue(callbacks.open_picker())
            states = callbacks.inspect()
            picker = states.picker
            # The normalized anchor projects to (40, 24, 120, 101) on this frame.
            self.assertEqual(picker.anchor_size, (80, 77))
            self.assertIs(states.teaching_selection, teaching_area)
            self.assertEqual(len(copies), 1)
            self.assertFalse(coordinator.busy)
            search.assert_not_called()
            picker.cancel()
            self.assertIsNone(callbacks.inspect().picker)
            self.assertIs(callbacks.inspect().teaching_selection, teaching_area)
            self.assertEqual(len(copies), 1)
            search.assert_not_called()
        finally:
            callbacks.clear("Test complete.")
            frame.close()

    def test_independent_picker_rejects_stale_scope_invalid_rectangles_and_cancel(self):
        invalid_rectangles = (
            [100, 48, 184, 128], (True, 48, 184, 128), (100.0, 48, 184, 128),
            (100, 48, 110, 128), (100, 48, 270, 128), (10, 10, 40, 40),
        )
        for scenario in ("label", "source", "revocation", "frame", "mask", "project",
                         "page", "focus", "gesture", "cancel", *invalid_rectangles):
            with self.subTest(scenario=scenario):
                frame = self._frame()
                replacement = self._frame()
                calls = []
                coordinator = frame_search_ui.FrameSearchCoordinator(
                    search=lambda *_args, **_kwargs: calls.append("worker called"),
                )
                callbacks, copies = _build_callbacks(
                    frame, self._project(), self.model, coordinator, masks=((8, 8, 24, 24),),
                )
                try:
                    self.assertTrue(callbacks.open_picker())
                    state = callbacks.inspect()
                    picker = state.picker
                    if scenario == "label":
                        callbacks.set_label("Label 2 · bars")
                    elif scenario == "source":
                        callbacks.set_source(object())
                    elif scenario == "revocation":
                        callbacks.set_authorized(False)
                    elif scenario == "frame":
                        callbacks.set_frame(replacement)
                    elif scenario == "mask":
                        callbacks.set_masks(((100, 50, 120, 70),))
                    elif scenario == "project":
                        callbacks.set_rows(((1, "Changed", object(), self.model,
                                               tuple(self.model.examples),
                                               self.model.normalized_region_anchor),))
                    elif scenario == "page":
                        callbacks.set_page("home")
                    elif scenario == "focus":
                        callbacks.set_focus(False)
                    elif scenario == "gesture":
                        callbacks.set_bar_selection(True)
                    elif scenario == "cancel":
                        picker.cancel()
                    if isinstance(scenario, str):
                        callbacks.invalidate_picker()
                        self.assertFalse(picker.submit((100, 48, 184, 128)))
                    else:
                        self.assertFalse(picker.submit(scenario))
                    self.assertIsNone(callbacks.inspect().picker)
                    self.assertTrue(picker.parent.destroyed)
                    self.assertFalse(coordinator.busy)
                    self.assertEqual(calls, [])
                    self.assertEqual(len(copies), 1)
                    self.assertEqual(callbacks.inspect().rectangles, ())
                finally:
                    callbacks.clear("Test complete.")
                    replacement.close()
                    frame.close()

    # OpenAI-Codex_SourceCode01: use the real search callbacks and a bounded, controllable action receipt.
    def located_app(self, *, selected_area=False, result_factory=_synthetic_result):
        frame = self._frame()
        frame.putpixel((2, 2), (255, 0, 255))
        worker = Mock(busy=False)
        worker.start.side_effect = (11, 12, 13)
        worker.poll.return_value = None
        coordinator = frame_search_ui.FrameSearchCoordinator(
            search=lambda *_args, **options: result_factory(search_region=options.get("search_region")),
        )
        app, copies = _build_callbacks(
            frame, self._project(), self.model, coordinator, masks=((0, 0, 8, 8),),
            action_review=worker,
        )
        self.addCleanup(frame.close)
        self.addCleanup(app.clear, "Test complete.")
        if selected_area:
            app.select_area((100, 48, 184, 128))
        self.assertTrue(app.start(selected_area=selected_area))
        self.assertIsNone(app.inspect().action_panel)
        self.assertTrue(_wait_for(lambda: not coordinator.busy))
        app.root.fire_next()
        return app, copies, worker

    def test_located_action_reviews_only_an_explicit_source_and_preserves_supported_zero(self):
        app, copies, worker = self.located_app()
        state = app.inspect()
        panel = state.action_panel
        self.assertTrue(panel.available)
        worker.start.assert_not_called()
        self.assertFalse(panel.on_review("touch"))
        worker.start.assert_not_called()
        self.assertEqual(len(copies), 1)

        def accept(snapshot, outcome, masked, model, source):
            self.assertIs(snapshot, state.snapshot)
            self.assertIs(outcome, state.outcome)
            self.assertIs(model, self.model)
            self.assertEqual(source, "keyboard")
            self.assertIsNot(masked, copies[0][2])
            self.assertEqual(masked.getpixel((2, 2)), (0, 0, 0))
            return 11

        worker.start.side_effect = accept
        self.assertIs(panel.on_review("keyboard"), True)
        self.assertFalse(panel.on_review("mouse"))
        worker.start.assert_called_once()
        self.assertEqual(len(copies), 2)
        self.assertEqual(copies[1][0].getpixel((2, 2)), (255, 0, 255))
        with self.assertRaises(ValueError):
            copies[1][2].getpixel((2, 2))
        app.focus_left(str(app.root), "NotifyInferior")
        self.assertTrue(panel.available)
        first = app.root.fire_next()
        pending = tuple(app.root.pending)
        app.root.history[first]()
        self.assertEqual(tuple(app.root.pending), pending)
        worker.poll.assert_called_once_with(11, state.snapshot, state.outcome, "keyboard")
        zero = LocatedActionResult("supported", "keyboard", 2, 0.0)
        worker.poll.return_value = zero
        app.root.fire_next()
        panel.finish.assert_called_once_with(zero)
        self.assertEqual(zero.value, 0.0)

        app.set_focus(False)
        app.focus_left(str(app.root), "NotifyNonlinearVirtual")
        self.assertFalse(panel.available)
        panel.reset.assert_called_once_with()
        self.assertFalse(panel.on_review("mouse"))
        self.assertIsNone(app.inspect().action_after)
        self.assertIs(app.inspect().outcome, state.outcome)

    def test_located_action_rejects_late_receipts_after_cancel_and_a_new_source(self):
        from shadowplayer_worker.app.located_action_panel import LocatedActionPanel

        app, _copies, worker = self.located_app()
        panel = app.inspect().action_panel
        self.assertIs(panel.on_review("mouse"), True)
        old = app.inspect().action_after[1]

        # Drive the real panel cancellation and focus restoration with only Tk widgets replaced.
        view = LocatedActionPanel.__new__(LocatedActionPanel)
        view._language = 0
        view._request = ("mouse", object())
        view._cancelling = False
        view._expanded = True
        view._on_cancel = panel.on_cancel
        view.frame, view._cancel_button, view.detail = Mock(), Mock(), Mock()
        view.toggle, view._body = Mock(), Mock()
        view.source_buttons = {source: Mock() for source in visual_teaching.ACTION_SOURCES}
        view.frame.focus_displayof.return_value = view._cancel_button
        view.frame.grab_current.return_value = None
        view._cancel_button.winfo_toplevel.return_value = view.frame.winfo_toplevel.return_value
        panel.reset.side_effect = view.reset

        self.assertTrue(view._cancel_pending())
        self.assertNotIn(old, app.root.pending)
        self.assertTrue(panel.available)
        self.assertTrue(view._expanded)
        self.assertIsNone(view._request)
        panel.reset.assert_not_called()
        view.detail.configure.assert_called_once_with(text="Mouse\nReview canceled.")
        view.source_buttons["mouse"].focus_set.assert_called_once_with()
        self.assertIs(panel.on_review("controller"), True)
        current = app.inspect().action_after
        app.root.history[old]()
        self.assertIs(app.inspect().action_after, current)
        worker.poll.assert_not_called()
        worker.cancel.assert_called_once_with()
        timeout = LocatedActionResult("timeout", "controller", 0, None)
        worker.poll.return_value = timeout
        app.root.fire_next()
        self.assertEqual(worker.poll.call_args.args[0], 12)
        panel.finish.assert_called_once_with(timeout)

    def test_located_action_drops_work_when_search_identity_or_permissions_change(self):
        project_swap = self._project()
        changes = {
            "authorization": lambda app: app.set_authorized(False),
            "source": lambda app: app.set_source(object()),
            "frame": lambda app: app.set_frame(self._frame_for_review_test()),
            "mask": lambda app: app.set_masks(((2, 2, 10, 10),)),
            "page": lambda app: app.set_page("ai_assist"),
            "page revision": lambda app: app.set_page_revision(4),
            "label": lambda app: app.set_label("Label 2 · bars"),
            "project": lambda app: app.set_rows((
                (1, "Project 1", project_swap, self.model, self.model.examples, self.model.normalized_region_anchor),
            )),
            "model": lambda app: app.replace_model(_visual_model()),
            "teaching area": lambda app: app.select_area((100, 48, 184, 128)),
            "outcome identity": lambda app: app.replace_outcome(),
        }
        for name, change in changes.items():
            with self.subTest(name=name):
                app, copies, worker = self.located_app(selected_area=name == "teaching area")
                panel = app.inspect().action_panel
                self.assertIs(panel.on_review("mouse"), True)
                handle = app.inspect().action_after[1]
                worker.poll.return_value = LocatedActionResult("supported", "mouse", 2, 0.5)
                change(app)
                if handle in app.root.pending:
                    app.root.fire_next()
                else:
                    app.root.history[handle]()
                panel.finish.assert_not_called()
                worker.cancel.assert_called_once_with()
                self.assertFalse(panel.available)
                self.assertIsNone(app.inspect().action_after)
                # A stale panel callback must fail before making another masked copy.
                self.assertFalse(panel.on_review("controller"))
                self.assertEqual(len(copies), 2)

    def _frame_for_review_test(self):
        frame = self._frame()
        self.addCleanup(frame.close)
        return frame

    def test_located_action_rechecks_scope_after_poll_and_requires_unique_search(self):
        app, _copies, worker = self.located_app()
        panel = app.inspect().action_panel

        def result_then_revoke(*_args):
            app.set_authorized(False)
            return LocatedActionResult("supported", "keyboard", 2, 0.0)

        worker.poll.side_effect = result_then_revoke
        self.assertIs(panel.on_review("keyboard"), True)
        app.root.fire_next()
        panel.finish.assert_not_called()
        self.assertFalse(panel.available)

        other, _copies, other_worker = self.located_app(
            result_factory=lambda **options: _synthetic_result("unknown", None, **options),
        )
        self.assertIsNone(other.inspect().action_panel)
        other_worker.start.assert_not_called()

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
        # Both buttons keep distinct captions and callbacks: only one reuses the teaching area.
        for name, caption, command in (
            ("frame_search_area_button", "Search teaching area", "lambda: start_frame_search(selected_area=True)"),
            ("frame_search_picker_button", "Choose search area", "lambda: open_frame_search_picker()"),
        ):
            with self.subTest(button=name):
                button = next(
                    node.value for node in ast.walk(main) if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == name for target in node.targets)
                )
                keywords = {keyword.arg: keyword.value for keyword in button.keywords}
                self.assertEqual(ast.literal_eval(keywords["text"]), caption)
                self.assertEqual(ast.unparse(keywords["command"]), command)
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
