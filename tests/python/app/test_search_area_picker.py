"""Headless picker geometry and widget-lifetime tests. OpenAI-Codex_SourceCode02."""

from contextlib import closing
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, PropertyMock, call, patch
import weakref

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import search_area_picker as picker_ui


class _Widget:
    """Minimal widget tree, focus-neutral bindings and a controllable after queue."""

    def __init__(self, parent=None, *, widget_class="TFrame", **options):
        self.master = parent
        self.root = self if parent is None else parent.root
        self.children = []
        self.widget_class = widget_class
        self.callbacks = {}
        self.options = options
        self.items = {}
        self.visible = False
        self.value = ""
        self.destroyed = False
        self.width = 220
        self.requested_width = 48
        self.grid_options = {}
        if parent is None:
            self.focused = None
            self.timers = {}
            self.next_timer = 0
            self.tk = SimpleNamespace(call=lambda _cmd, _operation, _font, text: len(text) * 8)
        else:
            parent.children.append(self)
            self.tk = parent.tk

    def bind(self, sequence, callback):
        self.callbacks[sequence] = callback

    def emit(self, sequence, **options):
        self.callbacks[sequence](SimpleNamespace(widget=self, **options))

    def columnconfigure(self, *_args, **_options):
        pass

    def configure(self, **options):
        self.options.update(options)

    def cget(self, option):
        return self.options.get(option, "")


    def grid(self, **options):
        self.grid_options.update(options)
        self.visible = True

    def grid_remove(self):
        self.visible = False

    def winfo_manager(self):
        return "grid" if self.visible else ""

    def winfo_width(self):
        return self.width

    def winfo_reqwidth(self):
        return self.requested_width

    def winfo_class(self):
        return self.widget_class

    def focus_displayof(self):
        return self.root.focused

    def focus_set(self):
        self.root.focused = self


    def register(self, callback):
        return callback

    def create_image(self, *_bounds, **options):
        item = len(self.items)
        self.items[item] = options
        return item

    create_rectangle = create_image

    def itemconfigure(self, item, **options):
        self.items[item].update(options)

    def coords(self, item, *bounds):
        self.items[item]["bounds"] = bounds

    def after(self, milliseconds, callback):
        self.root.next_timer += 1
        timer = self.root.next_timer
        self.root.timers[timer] = (self, milliseconds, callback)
        return timer

    def after_cancel(self, timer):
        owner, _, _ = self.root.timers.pop(timer)
        if owner is not self:
            raise AssertionError("The picker cancelled a different widget's timer")

    def tick(self):
        for timer in tuple(self.timers):
            _, _, callback = self.timers.pop(timer)
            callback()

    def get(self):
        return self.value

    def _set_value(self, proposed):
        validation = self.options.get("validatecommand")
        if validation is not None:
            validate, *substitutions = validation
            values = {"%P": proposed, "%s": self.value}
            if not validate(*(values[key] for key in substitutions)):
                return
        self.value = proposed

    def insert(self, _index, text):
        self._set_value(self.value + text)

    def delete(self, *_bounds):
        self._set_value("")

    def destroy(self):
        for child in tuple(self.children):
            child.destroy()
        self.destroyed = True
        if "<Destroy>" in self.callbacks:
            self.emit("<Destroy>")
        self.callbacks.clear()
        self.items.clear()
        self.options.clear()
        if self.master is not None:
            self.master.children.remove(self)


class _CanvasWidget(_Widget):
    pass


class _Photo:
    pass


def _find_button(widget, caption):
    for child in widget.children:
        if child.options.get("text") == caption and "command" in child.options:
            return child.options["command"]
        command = _find_button(child, caption)
        if command is not None:
            return command
    return None


class SearchAreaGeometryTests(unittest.TestCase):
    def test_reverse_and_clipped_drag_projects_to_half_open_original_coordinates(self):
        frame = (100, 60)
        display = (8, 6)
        expected = (12, 10, 88, 60)
        self.assertEqual(picker_ui._drag_bounds((6, 5), (1, 1), display, frame), expected)
        self.assertEqual(picker_ui._drag_bounds((1, 1), (6, 5), display, frame), expected)
        self.assertEqual(picker_ui._drag_bounds((1, 1), (50, 20), display, frame), (12, 10, 100, 60))
        self.assertIsNone(picker_ui._drag_bounds((1, 1), (1, 1), display, frame))
        self.assertEqual(picker_ui._preview_size((1920, 1080), 145), (145, 81))
        self.assertEqual(picker_ui._preview_size((32, 20), 600), (32, 20))

    def test_selection_rejects_overlap_small_and_invalid_bounds_but_allows_touching_edges(self):
        size = (90, 80)
        masks = ((16, 0, 35, 30),)
        self.assertTrue(picker_ui._searchable((0, 0, 16, 16), size, masks))
        self.assertTrue(picker_ui._searchable((35, 0, 51, 16), size, masks))
        for bounds in ((0, 0, 17, 16), (0, 0, 15, 16), (0, 0, 16, 15), (0, 0, 91, 20),
                       (-1, 0, 17, 20), (False, 0, 16, 16), (0, 2, 20, 1), None):
            with self.subTest(bounds=bounds):
                self.assertFalse(picker_ui._searchable(bounds, size, masks))

    def test_keyboard_coordinate_input_is_bounded_and_ascii(self):
        for accepted in ("", "0", "8192"):
            self.assertTrue(picker_ui._coordinate_text(accepted))
        for rejected in ("10000", "-1", " 16", "１２", "1e3"):
            self.assertFalse(picker_ui._coordinate_text(rejected))

    def test_mask_is_covered_outward_at_both_thumbnail_sizes(self):
        mask = (3, 4, 14, 13)
        color = (240, 30, 15, 255)
        with closing(Image.new("RGBA", (19, 17), color)) as source:
            ImageDraw.Draw(source).rectangle((3, 4, 13, 12), fill="black")
            with closing(picker_ui._masked_thumbnail(source, source.size, (8, 6), (mask,))) as bounded:
                self.assertEqual(bounded.getpixel((0, 0)), color)
                for y in range(1, 5):
                    for x in range(1, 6):
                        self.assertEqual(bounded.getpixel((x, y)), (0, 0, 0, 255))
                with closing(picker_ui._masked_thumbnail(bounded, source.size, (5, 4), (mask,))) as narrow:
                    for y in range(4):
                        for x in range(4):
                            self.assertEqual(narrow.getpixel((x, y)), (0, 0, 0, 255))


class ScrollCanvasTests(unittest.TestCase):
    """Check parent discovery without creating a Tcl interpreter. OpenAI-Codex_SourceCode03."""

    def test_scroll_canvas_stops_at_actual_tk_type_boundary(self):
        impostor = Mock(spec=picker_ui.BaseWidget)
        master = PropertyMock(side_effect=AssertionError("Foreign master was read"))
        parent = object.__new__(picker_ui.BaseWidget)
        parent.master = impostor
        with patch.object(type(impostor), "master", master, create=True):
            self.assertIsNone(picker_ui._find_scroll_canvas(impostor))
            self.assertIsNone(picker_ui._find_scroll_canvas(parent))
        master.assert_not_called()

    def test_scroll_canvas_stops_on_a_cycle(self):
        reads = []

        class Parent(picker_ui.BaseWidget):
            @property
            def master(self):
                reads.append(id(self))
                return self.next_parent

        first = object.__new__(Parent)
        second = object.__new__(Parent)
        first.next_parent = second
        second.next_parent = first

        self.assertIsNone(picker_ui._find_scroll_canvas(first))
        self.assertEqual(reads, [id(first), id(second)])

    def test_scroll_canvas_accepts_the_last_allowed_parent_only(self):
        outer = object.__new__(picker_ui.Canvas)
        nearest = object.__new__(picker_ui.Canvas)
        nearest.master = outer
        parent = nearest
        for _ in range(picker_ui._MAX_VIEWPORT_ANCESTORS):
            child = object.__new__(picker_ui.BaseWidget)
            child.master = parent
            parent = child
        self.assertIs(picker_ui._find_scroll_canvas(parent), nearest)
        too_deep = object.__new__(picker_ui.BaseWidget)
        too_deep.master = parent
        self.assertIsNone(picker_ui._find_scroll_canvas(too_deep))


class SearchAreaPickerTests(unittest.TestCase):
    def setUp(self):
        self.root = _Widget()
        self.parent = _Widget(self.root)
        self.current = Mock(return_value=True)
        self.translated = []
        self.uploads = []
        self.searched = Mock(side_effect=self._resources_were_released)
        self.cancelled = Mock(side_effect=self._resources_were_released)
        self.picker = picker_ui.SearchAreaPicker(
            self.parent, translate=self._translate, is_current=self.current,
            on_search=self.searched, on_cancel=self.cancelled,
        )
        self.addCleanup(self.picker.close)
        ttk = SimpleNamespace(
            Frame=_Widget, Label=_Widget, Button=_Widget, Entry=_Widget,
            Style=lambda _parent: SimpleNamespace(lookup=lambda _style, _option: "TkDefaultFont"),
        )
        self.enterContext(patch.object(picker_ui, "ttk", ttk))
        self.enterContext(patch.object(picker_ui, "Canvas", _CanvasWidget))
        self.enterContext(patch.object(picker_ui, "ImageTk", SimpleNamespace(PhotoImage=self._photo)))

    def _translate(self, key):
        self.translated.append(key)
        return key

    def _photo(self, image, *, master):
        self.assertFalse(master.destroyed)
        self.uploads.append(image.size)
        return _Photo()

    def _resources_were_released(self, *_args):
        self.assertIsNone(self.picker._view)
        self.assertEqual(self.parent.children, [])
        self.assertEqual(self.root.timers, {})

    def _open(self, masks=()):
        source = Image.new("RGB", (320, 180), "gray")
        original = weakref.ref(source)
        with closing(source):
            self.assertIs(self.picker.open(source, masks), True)
        del source
        self.assertIsNone(original())
        return self.picker._view

    def _open_guided(self, anchor_size, masks=()):
        self.picker = picker_ui.SearchAreaPicker(
            self.parent, translate=self._translate, is_current=self.current,
            on_search=self.searched, on_cancel=self.cancelled, anchor_size=anchor_size,
        )
        self.addCleanup(self.picker.close)
        return self._open(masks)


    def _set_coordinates(self, view, values):
        for entry, value in zip(view.entries, values, strict=True):
            entry.delete(0, "end")
            entry.insert(0, value)

    def test_lazy_open_resize_reverse_drag_and_one_explicit_search(self):
        self.assertEqual(self.parent.children, [])
        view = self._open()
        self.assertEqual(len(self.root.timers), 1)
        self.assertEqual(self.uploads, [(220, 123)])
        previous_photo = weakref.ref(view.photo)
        view.canvas.emit("<Configure>", width=160)
        self.assertEqual(self.uploads, [(220, 123), (160, 90)])
        self.assertIsNone(previous_photo())
        search = _find_button(view.panel, "Search here")
        search()
        view.canvas.emit("<ButtonPress-1>", x=30, y=30)
        view.canvas.emit("<ButtonRelease-1>", x=30, y=30)
        search()
        view.canvas.emit("<ButtonPress-1>", x=30, y=30)
        view.canvas.emit("<ButtonRelease-1>", x=10, y=15)
        view.canvas.emit("<ButtonPress-1>", x=190, y=30)
        view.canvas.emit("<ButtonRelease-1>", x=10, y=15)
        search()
        view.canvas.emit("<ButtonPress-1>", x=30, y=30)
        view.canvas.emit("<B1-Motion>", x=10, y=15)
        view.canvas.emit("<ButtonRelease-1>", x=10, y=15)
        self.searched.assert_not_called()
        self.assertEqual(view.canvas.items[view.outline]["bounds"], (10, 15, 30, 30))
        final_photo = weakref.ref(view.photo)
        search()
        search()
        self.assertIsNone(final_photo())
        self.searched.assert_called_once_with((20, 30, 62, 62))
        self.cancelled.assert_not_called()

    def test_keyboard_coordinates_mask_refusal_and_cancel_clear_the_session(self):
        masks = ((16, 0, 35, 30),)
        view = self._open(masks)
        self.assertFalse(view.details.visible)
        _find_button(view.panel, "Coordinates")()
        self.assertTrue(view.details.visible)
        self.assertIn("Right and bottom edges are excluded. Frame size: {0} × {1}.", self.translated)
        self.assertEqual(view.edges_label.options["text"], "Right and bottom edges are excluded. Frame size: 320 × 180.")
        self.assertFalse(any("Escape" in sequence for sequence in self.parent.callbacks | view.panel.callbacks))
        search = _find_button(view.panel, "Search here")
        self._set_coordinates(view, ("0", "0", "17", "20"))
        view.entries[-1].emit("<KeyRelease>")
        self.assertEqual(view.canvas.items[view.outline]["state"], "normal")
        search()
        self.assertTrue(view.warning.visible)
        self.searched.assert_not_called()
        _find_button(view.panel, "Cancel")()
        self.cancelled.assert_called_once_with()

        view = self._open(masks)
        self.assertEqual(tuple(entry.get() for entry in view.entries), ("", "", "", ""))
        self._set_coordinates(view, ("0", "0", "16", "20"))
        _find_button(view.panel, "Search here")()
        self.searched.assert_called_once_with((0, 0, 16, 20))

    # OpenAI-Codex_SourceCode05
    def test_narrow_rows_reflow_using_measured_widths_without_replacing_controls(self):
        view = self._open()
        search, cancel = view.action_buttons
        search.requested_width, cancel.requested_width = 129, 116
        for label, width in zip(view.coordinate_labels, (62, 44, 53, 51), strict=True):
            label.requested_width = width
        for entry, width in zip(view.entries, (68, 74, 70, 66), strict=True):
            entry.requested_width = width

        _find_button(view.panel, "Coordinates")()
        self._set_coordinates(view, ("16", "12", "42", "38"))
        focused = view.entries[2]
        focused.focus_set()

        def positions(controls):
            return tuple((control.grid_options["row"], control.grid_options["column"]) for control in controls)

        view.canvas.emit("<Configure>", width=232)
        self.assertEqual(positions((search, cancel)), ((0, 0), (1, 0)))
        self.assertEqual(positions(view.entries), ((0, 1), (1, 1), (2, 1), (3, 1)))
        self.assertEqual(view.edges_label.grid_options["row"], 4)
        self.assertIs(self.root.focused, focused)
        self.assertEqual(view._entry_bounds(), (16, 12, 42, 38))

        view.canvas.emit("<Configure>", width=248)
        self.assertEqual(positions((search, cancel)), ((0, 0), (1, 0)))
        view.canvas.emit("<Configure>", width=249)
        self.assertEqual(positions((search, cancel)), ((0, 0), (0, 1)))
        self.assertEqual(positions(view.entries), ((0, 1), (1, 1), (2, 1), (3, 1)))
        view.canvas.emit("<Configure>", width=268)
        self.assertEqual(positions(view.entries), ((0, 1), (1, 1), (2, 1), (3, 1)))
        view.canvas.emit("<Configure>", width=269)
        self.assertEqual(positions(view.entries), ((0, 1), (0, 3), (1, 1), (1, 3)))
        self.assertEqual(view.edges_label.grid_options["row"], 2)

        view.canvas.emit("<Configure>", width=139)
        self.assertEqual(positions(view.entries), ((1, 0), (3, 0), (5, 0), (7, 0)))
        self.assertEqual(view.edges_label.grid_options["row"], 8)
        self.assertIs(self.root.focused, focused)
        _find_button(view.panel, "Coordinates")()
        self.assertIs(self.root.focused, view.coordinates_button)
        self.assertFalse(view.details.visible)
        self.assertEqual(view._entry_bounds(), (16, 12, 42, 38))
        _find_button(view.panel, "Coordinates")()
        search.focus_set()
        _find_button(view.panel, "Coordinates")()
        self.assertIs(self.root.focused, search)
        self.cancelled.assert_not_called()
        self.searched.assert_not_called()
        self.current.return_value = False
        view.canvas.emit("<Configure>", width=300)
        self.cancelled.assert_called_once_with()
        self._resources_were_released()

    def test_picker_controls_reveal_in_the_nearest_scrolling_canvas(self):
        viewport = _CanvasWidget(_CanvasWidget(self.root))
        self.parent = _Widget(_Widget(viewport))
        self.picker = picker_ui.SearchAreaPicker(
            self.parent, translate=self._translate, is_current=self.current,
            on_search=self.searched, on_cancel=self.cancelled,
        )
        self.addCleanup(self.picker.close)
        with (
            patch.object(picker_ui, "BaseWidget", _Widget),
            patch.object(picker_ui, "bind_reveal") as bind_reveal,
        ):
            view = self._open()
            controls = (view.coordinates_button, *view.entries, *view.action_buttons)
            self.assertEqual(bind_reveal.call_args_list, [call(control, viewport) for control in controls])
            view.canvas.emit("<Configure>", width=232)
            self.assertEqual(bind_reveal.call_count, len(controls))


    # OpenAI-Codex_SourceCode05: the guide is opt-in and never dispatches a search.
    def test_area_guide_narrows_and_restores_only_the_current_selection(self):
        # Touching the exclusion edge is allowed. Both odd spare pixels stay on the far edge.
        view = self._open_guided((40, 40), masks=((0, 0, 16, 16),))
        self.assertEqual(view.narrow_button.options["state"], "disabled")
        self.assertEqual(view.area_hint_label.options["text"], picker_ui._AREA_HINT)
        original = (16, 16, 301, 171)
        self._set_coordinates(view, tuple(map(str, original)))
        self.assertEqual(view.area_fit_label.options["text"], "285 × 155 px · Fits 7 of 7 target scales.")
        self.assertEqual(view.narrow_button.options["state"], "normal")
        before_images = tuple(self.uploads)
        adjust = view.narrow_button.options["command"]

        adjust()
        shortened = (108, 43, 208, 143)
        self.assertEqual(view._entry_bounds(), shortened)
        self.assertEqual(view.area_fit_label.options["text"], "100 × 100 px · Fits 7 of 7 target scales.")
        self.assertEqual(" ".join(view.narrow_button.options["text"].split()), "Restore selection")
        self.searched.assert_not_called()
        adjust()
        self.assertEqual(view._entry_bounds(), original)
        self.assertEqual(view.area_fit_label.options["text"], "285 × 155 px · Fits 7 of 7 target scales.")
        self.assertEqual(tuple(self.uploads), before_images)
        self.searched.assert_not_called()

        adjust()
        _find_button(view.panel, "Search here")()
        self.searched.assert_called_once_with(shortened)
        self.cancelled.assert_not_called()

    # OpenAI-Codex_SourceCode04: a click changes only the pending search area.
    def test_click_previews_absolute_area_and_keyboard_edits_can_restore_or_submit_once(self):
        view = self._open_guided((64, 64))
        original = (16, 8, 300, 180)
        self._set_coordinates(view, tuple(map(str, original)))
        self.assertEqual(view.help_label.options["text"], picker_ui._PICK_HINT)
        uploads = tuple(self.uploads)
        search = _find_button(view.panel, "Search here")
        view.canvas.emit("<ButtonPress-1>", x=110, y=62)
        self.assertEqual(view._entry_bounds(), original)
        view.canvas.emit("<ButtonRelease-1>", x=110, y=62)
        self.assertEqual(view._entry_bounds(), (80, 11, 240, 171))
        self.assertEqual(view.help_label.options["text"], picker_ui._LOCAL_HINT)
        self.assertEqual(view.canvas.items[view.outline]["dash"], (4, 2))
        self.assertIn(picker_ui._PICK_HINT, self.translated)
        self.assertIn(picker_ui._LOCAL_HINT, self.translated)
        self.searched.assert_not_called()

        _find_button(view.panel, "Coordinates")()
        self.assertTrue(view.details.visible)
        self._set_coordinates(view, ("90", "11", "230", "171"))
        self.assertEqual(view._entry_bounds(), (90, 11, 230, 171))
        self.assertEqual(view.action_buttons[0].options["state"], "normal")
        self.assertEqual(" ".join(view.narrow_button.options["text"].split()), "Restore selection")
        self._set_coordinates(view, ("15", "11", "230", "171"))
        self.assertEqual(view.action_buttons[0].options["state"], "disabled")
        self.assertEqual(view.canvas.items[view.outline]["state"], "hidden")
        search()
        self.searched.assert_not_called()
        view.narrow_button.options["command"]()
        self.assertEqual(view._entry_bounds(), original)
        self.assertEqual(view.help_label.options["text"], picker_ui._PICK_HINT)
        self.assertFalse(view.warning.visible)
        self.assertEqual(view.canvas.items[view.outline]["dash"], ())

        view.canvas.emit("<ButtonPress-1>", x=110, y=62)
        view.canvas.emit("<ButtonRelease-1>", x=110, y=62)
        view.entries[2].delete(0, "end")
        view.entries[2].insert(0, "230")
        view.entries[2].emit("<KeyRelease>")
        self.assertEqual(tuple(self.uploads), uploads)
        self.searched.assert_not_called()
        search()
        search()
        self.searched.assert_called_once_with((80, 11, 230, 171))
        self.cancelled.assert_not_called()
        self.assertIsNone(view.click_restore_area)

    def test_click_outside_or_without_a_smaller_area_preserves_the_selection(self):
        view = self._open_guided((64, 64), masks=((0, 0, 16, 8),))
        for bounds, click in (
            ((16, 8, 300, 180), (215, 50)),
            ((20, 20, 170, 170), (80, 60)),
            ((20, 20, 60, 170), (30, 50)),
        ):
            with self.subTest(bounds=bounds):
                self._set_coordinates(view, tuple(map(str, bounds)))
                view.canvas.emit("<ButtonPress-1>", x=click[0], y=click[1])
                view.canvas.emit("<ButtonRelease-1>", x=click[0], y=click[1])
                self.assertEqual(view._entry_bounds(), bounds)
                self.assertIsNone(view.click_restore_area)
        self._set_coordinates(view, ("0", "0", "290", "175"))
        view.canvas.emit("<ButtonPress-1>", x=110, y=62)
        view.canvas.emit("<ButtonRelease-1>", x=110, y=62)
        self.assertIsNone(view._entry_bounds())
        self.assertIsNone(view.click_restore_area)
        self.searched.assert_not_called()
        self.cancelled.assert_not_called()

    def test_resize_drops_the_gesture_drag_replaces_the_draft_and_expiry_cancels(self):
        view = self._open_guided((64, 64))
        original = (16, 8, 300, 180)
        self._set_coordinates(view, tuple(map(str, original)))
        view.canvas.emit("<ButtonPress-1>", x=110, y=62)
        view.canvas.emit("<Configure>", width=160)
        view.canvas.emit("<ButtonRelease-1>", x=110, y=62)
        self.assertEqual(view._entry_bounds(), original)
        self.assertIsNone(view.click_restore_area)

        def click_at_new_scale():
            view.canvas.emit("<ButtonPress-1>", x=80, y=45)
            view.canvas.emit("<ButtonRelease-1>", x=80, y=45)

        click_at_new_scale()
        self.assertEqual(view._entry_bounds(), (81, 11, 241, 171))
        self.assertEqual(view.click_restore_area, original)
        view.canvas.emit("<ButtonPress-1>", x=10, y=7)
        view.canvas.emit("<B1-Motion>", x=149, y=83)
        view.canvas.emit("<ButtonRelease-1>", x=149, y=83)
        self.assertEqual(view._entry_bounds(), (20, 14, 300, 168))
        self.assertIsNone(view.click_restore_area)
        click_at_new_scale()
        self.assertIsNotNone(view.click_restore_area)
        search = _find_button(view.panel, "Search here")
        restore = view.narrow_button.options["command"]
        self.current.return_value = False
        search()
        restore()
        self.assertIsNone(view.click_restore_area)
        self.searched.assert_not_called()
        self.cancelled.assert_called_once_with()

    def test_returning_a_drag_to_its_start_does_not_preview_a_click(self):
        view = self._open_guided((64, 64))
        self._set_coordinates(view, ("16", "8", "300", "180"))
        view.canvas.emit("<ButtonPress-1>", x=110, y=62)
        view.canvas.emit("<B1-Motion>", x=140, y=62)
        view.canvas.emit("<ButtonRelease-1>", x=110, y=62)
        self.assertIsNone(view.click_restore_area)
        self.assertIsNone(view._entry_bounds())
        self.searched.assert_not_called()

    def test_guide_rejects_unfitting_or_masked_areas_without_a_fallback_search(self):
        view = self._open_guided((100, 80), masks=((120, 20, 160, 70),))
        self._set_coordinates(view, ("16", "16", "36", "36"))
        self.assertEqual(view.area_fit_label.options["text"], picker_ui._AREA_TOO_SMALL)
        self.assertEqual(view.action_buttons[0].options["state"], "disabled")
        self.assertEqual(view.narrow_button.options["state"], "disabled")
        view.narrow_button.options["command"]()
        _find_button(view.panel, "Search here")()
        self.assertEqual(view._entry_bounds(), (16, 16, 36, 36))
        self.assertFalse(view.warning.visible)
        self.searched.assert_not_called()

        self._set_coordinates(view, ("15", "12", "200", "140"))
        self.assertEqual(view.area_fit_label.options["text"], "")
        view.narrow_button.options["command"]()
        _find_button(view.panel, "Search here")()
        self.assertTrue(view.warning.visible)
        self.assertEqual(view._entry_bounds(), (15, 12, 200, 140))
        self.searched.assert_not_called()

    def test_a_plan_cannot_expand_the_selection_even_inside_the_frame(self):
        view = self._open_guided((40, 40))
        original = (32, 32, 300, 170)
        self._set_coordinates(view, tuple(map(str, original)))
        plan = view._plan_area(original)
        bad_plan = SimpleNamespace(
            width=plan.width, height=plan.height, fitting_scales=plan.fitting_scales,
            total_scales=plan.total_scales, narrowed=(30, 30, 130, 130),
        )
        with patch.object(self.picker, "_area_planner", return_value=bad_plan):
            view.narrow_button.options["command"]()
        self.assertEqual(view._entry_bounds(), original)
        self.assertIsNone(view.restore_area)
        self.searched.assert_not_called()
        self.cancelled.assert_not_called()


    def test_manual_entry_and_drag_forget_the_restore_bounds(self):
        view = self._open_guided((40, 40))
        adjust = view.narrow_button.options["command"]
        self._set_coordinates(view, ("16", "16", "301", "171"))
        adjust()
        view.entries[2].emit("<FocusOut>")
        self.assertEqual(" ".join(view.narrow_button.options["text"].split()), "Restore selection")
        view.entries[2].delete(0, "end")
        view.entries[2].insert(0, "207")
        self.assertEqual(view.area_fit_label.options["text"], "99 × 100 px · Fits 7 of 7 target scales.")
        self.assertEqual(" ".join(view.narrow_button.options["text"].split()), "Narrow around center")
        self.assertEqual(view.narrow_button.options["state"], "disabled")
        adjust()
        self.assertEqual(view._entry_bounds(), (108, 43, 207, 143))

        self._set_coordinates(view, ("16", "16", "301", "171"))
        adjust()
        view.canvas.emit("<ButtonPress-1>", x=45, y=35)
        view.canvas.emit("<ButtonRelease-1>", x=4, y=5)
        dragged = view._entry_bounds()
        self.assertNotIn(dragged, (None, (16, 16, 301, 171)))
        self.assertIsNone(view.restore_area)
        self.assertEqual(" ".join(view.narrow_button.options["text"].split()), "Narrow around center")
        self.searched.assert_not_called()

    def test_area_button_wraps_both_captions_and_rejects_expired_selection(self):
        view = self._open_guided((40, 40))
        self._set_coordinates(view, ("16", "16", "301", "171"))
        view.canvas.emit("<Configure>", width=88)
        button = view.narrow_button
        button.focus_set()
        self.assertIn("\n", button.options["text"])
        self.assertEqual(" ".join(button.options["text"].split()), "Narrow around center")
        button.options["command"]()
        self.assertIn("\n", button.options["text"])
        self.assertEqual(" ".join(button.options["text"].split()), "Restore selection")
        self.assertIs(self.root.focused, button)

        action = button.options["command"]
        search = _find_button(view.panel, "Search here")
        self.current.return_value = False
        action()
        search()
        self.cancelled.assert_called_once_with()
        self.searched.assert_not_called()
        self._resources_were_released()

    def test_optional_anchor_is_validated_and_reset_between_openings(self):
        for anchor in ((True, 40), (0, 40), (40.0, 40), (40,), [40, 40]):
            with self.subTest(anchor=anchor), self.assertRaises(ValueError):
                picker_ui.SearchAreaPicker(
                    self.parent, translate=self._translate, is_current=self.current,
                    on_search=self.searched, on_cancel=self.cancelled, anchor_size=anchor,
                )
        self.assertIsNone(self._open().narrow_button)
        self.picker.close()
        view = self._open_guided((40, 40))
        self._set_coordinates(view, ("16", "16", "301", "171"))
        view.narrow_button.options["command"]()
        self.picker.close()
        reopened = self._open()
        self.assertIsNone(reopened._entry_bounds())
        self.assertIsNone(reopened.restore_area)
        self.assertEqual(reopened.narrow_button.options["state"], "disabled")
        self.cancelled.assert_not_called()
        self.searched.assert_not_called()


    def test_poll_and_immediate_submit_both_discard_a_stale_session(self):
        view = self._open()
        self.root.tick()
        self.assertEqual(len(self.root.timers), 1)
        self.current.return_value = 1
        self.root.tick()
        self.cancelled.assert_called_once_with()
        self.assertIsNone(view.photo)

        self.current.return_value = True
        next_view = self._open()
        self._set_coordinates(next_view, ("0", "0", "16", "20"))
        self.current.side_effect = LookupError("expired")
        _find_button(next_view.panel, "Search here")()
        self.assertEqual(self.cancelled.call_count, 2)
        self.searched.assert_not_called()
        self._resources_were_released()

    def test_failure_close_and_parent_destroy_never_invoke_a_callback(self):
        self._open()
        with closing(Image.new("RGB", (320, 180))) as source:
            self.assertIs(self.picker.open(source, ((0, 0, 321, 20),)), False)
            self._resources_were_released()
            with patch.object(picker_ui.ImageTk, "PhotoImage", side_effect=picker_ui.TclError("image rejected")):
                self.assertIs(self.picker.open(source, ()), False)
            self._resources_were_released()
            self.current.return_value = 1
            self.assertIs(self.picker.open(source, ()), False)
            self._resources_were_released()

        self.current.return_value = True
        self._open()
        self.picker.close()
        self.picker.close()
        self._resources_were_released()
        view = self._open()
        photo = weakref.ref(view.photo)
        self.parent.destroy()
        self._resources_were_released()
        self.assertIsNone(photo())
        self.cancelled.assert_not_called()
        self.searched.assert_not_called()


if __name__ == "__main__":
    unittest.main()
