"""Non-GUI checks for the desktop shell. OpenAI-Codex_SourceCode05."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import desktop_shell, navigation_icons
from shadowplayer_worker.app.desktop_shell import (
    UpdatePermissionState, configure_window, navigation_is_narrow, reveal_fraction, shell_text, wrap_display_text, update_permission_from_document,
    update_failure_text, update_permission_status, update_platform, update_text, window_size,
)


# OpenAI-Codex_SourceCode02
class ContentSkipTests(unittest.TestCase):
    PAGES = ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data")

    def make_shell(self):
        shell = desktop_shell.DesktopShell.__new__(desktop_shell.DesktopShell)
        # Model the stable Tk root path even when the mock is attached to children.
        # OpenAI-Codex_SourceCode05
        root = shell.root = MagicMock(name="root", spec=desktop_shell.tk.Tk)
        root.__str__.return_value = "."
        root.master = None
        root.grab_current.return_value = None
        root.tk = Mock()
        root.tk.stack_order = "."
        root.tk.call.side_effect = lambda *args: {
            ("wm", "stackorder", "."): root.tk.stack_order,
            ("tk", "windowingsystem"): "x11",
        }[args]
        root.tk.splitlist.side_effect = lambda value: tuple(value.split())
        shell._active = "home"
        shell._content_targets = {}
        shell._content_skip_allowed = None
        shell._content_move_active = False
        shell.page_frames = {page: Mock(master=root) for page in self.PAGES}
        shell._content_skip = self.control(root)
        shell._content_skip.instate.return_value = False
        root.focus_displayof.return_value = shell._content_skip

        def reveal(widget, frame, current):
            return current()

        shell._reveal_content_target = Mock(side_effect=reveal)
        return shell

    def control(self, root, *, parent=None, kind=None):
        widget = Mock(spec=kind) if kind is not None else Mock()
        widget.master = parent if parent is not None else root
        widget.winfo_toplevel = Mock(return_value=root)
        widget.winfo_viewable = Mock(return_value=True)
        widget.focus_set = Mock(side_effect=lambda: setattr(root.focus_displayof, "return_value", widget))
        widget.cget = Mock(side_effect=lambda option: {"takefocus": "1", "state": "normal"}[option])
        widget.keys = Mock(return_value=("takefocus", "state"))
        return widget

    def register(self, shell, page):
        root = shell.root
        page_frame = shell.page_frames[page]
        viewport = self.control(root, parent=page_frame, kind=desktop_shell.tk.Canvas) if page == "monitor" else None
        parent = viewport if viewport is not None else page_frame
        heading = self.control(root, parent=Mock(master=parent), kind=desktop_shell.ttk.Label)
        first = self.control(root, parent=Mock(master=parent))
        resolve = Mock(return_value=first)
        shell.register_content_target(page, heading, first_control=resolve, viewport=viewport)
        return heading, first, resolve

    def test_all_six_pages_register_before_skip_can_move_focus(self):
        shell = self.make_shell()
        allow = Mock(return_value=True)
        shell.set_content_skip_allowed(allow)
        allow.assert_not_called()
        registered = {}
        for page in self.PAGES[:-1]:
            registered[page] = self.register(shell, page)
            shell._content_skip.state.assert_called_with(("disabled",))
        shell._skip_to_content()
        shell._reveal_content_target.assert_not_called()
        registered[self.PAGES[-1]] = self.register(shell, self.PAGES[-1])
        shell._content_skip.state.assert_called_with(("!disabled",))

        for page, (heading, first, resolve) in registered.items():
            with self.subTest(page=page):
                shell._active = page
                shell.root.focus_displayof.return_value = shell._content_skip
                shell._skip_to_content()
                heading.configure.assert_called_once_with(style="ContentHeading.Title.TLabel", takefocus=False)
                resolve.assert_not_called()
                self.assertIs(shell.root.focus_displayof(), heading)
                key = Mock(widget=heading, state=0)
                self.assertEqual(shell._tab_from_content_heading(key), "break")
                self.assertIs(shell.root.focus_displayof(), first)
                first.focus_set.assert_called_once_with()
                first.invoke.assert_not_called()
                self.assertIsNone(shell._tab_from_content_heading(key))

    def test_skip_fails_closed_on_foreign_focus_grab_modal_and_nonboolean_permission(self):
        for blocked in ("permission", "grab", "peer", "focus"):
            with self.subTest(blocked=blocked):
                shell = self.make_shell()
                for page in self.PAGES:
                    self.register(shell, page)
                allow = Mock(return_value=True)
                shell.set_content_skip_allowed(allow)
                if blocked == "permission":
                    allow.return_value = 1
                elif blocked == "grab":
                    shell.root.grab_current.return_value = Mock()
                elif blocked == "peer":
                    shell.root.tk.stack_order = ". .dialog"
                else:
                    shell.root.focus_displayof.return_value = self.control(Mock())
                shell._skip_to_content()
                shell._reveal_content_target.assert_not_called()
                if blocked == "peer":
                    shell.root.tk.call.assert_any_call("wm", "stackorder", ".")
                shell._content_targets["home"][0].focus_set.assert_not_called()

    def test_reveal_cannot_commit_after_page_focus_permission_or_registration_changes(self):
        for change in ("page", "focus", "permission", "registration", "clipped"):
            with self.subTest(change=change):
                shell = self.make_shell()
                for page in self.PAGES:
                    self.register(shell, page)
                heading = shell._content_targets["home"][0]
                allow = Mock(return_value=True)
                shell.set_content_skip_allowed(allow)

                observed = []

                def reveal(widget, frame, current):
                    observed.append(current())
                    if change == "page":
                        shell._active = "teach"
                    elif change == "focus":
                        shell.root.focus_displayof.return_value = self.control(shell.root)
                    elif change == "permission":
                        allow.return_value = False
                    elif change == "registration":
                        destroyed = heading.bind.call_args_list[1].args[1]
                        destroyed(Mock(widget=heading))
                        shell._content_skip.state.assert_called_with(("disabled",))
                    return change != "clipped"

                shell._reveal_content_target.side_effect = reveal
                shell._skip_to_content()
                self.assertEqual(observed, [True])
                heading.focus_set.assert_not_called()

    def test_heading_allows_native_tab_for_modifiers_and_an_unavailable_or_changed_control(self):
        shell = self.make_shell()
        registered = {page: self.register(shell, page) for page in self.PAGES}
        heading, first, resolve = registered["home"]
        shell.set_content_skip_allowed(lambda: True)
        shell._skip_to_content()
        shell._reveal_content_target.reset_mock()
        for modifier in (1, 4, 8):
            with self.subTest(modifier=modifier):
                self.assertIsNone(shell._tab_from_content_heading(Mock(widget=heading, state=modifier)))
        resolve.assert_not_called()
        resolve.return_value = None
        key = Mock(widget=heading, state=0)
        self.assertIsNone(shell._tab_from_content_heading(key))
        self.assertIs(shell.root.focus_displayof(), heading)
        shell._reveal_content_target.assert_not_called()

        resolve.return_value = first
        first.cget.side_effect = lambda option: {"takefocus": "", "state": "disabled"}[option]
        self.assertIsNone(shell._tab_from_content_heading(key))
        shell._reveal_content_target.assert_not_called()

        first.cget.side_effect = lambda option: {"takefocus": "", "state": "normal"}[option]
        resolve.side_effect = (first, None)
        self.assertIsNone(shell._tab_from_content_heading(key))
        self.assertIs(shell.root.focus_displayof(), heading)
        first.focus_set.assert_not_called()

    def test_monitor_reveals_heading_and_first_control_in_different_canvas_branches(self):
        shell = self.make_shell()
        registered = {page: self.register(shell, page) for page in self.PAGES}
        heading, first, _resolve = registered["monitor"]
        root, page_frame = shell.root, shell.page_frames["monitor"]
        canvas = shell._content_targets["monitor"][2]
        scroll_x = [0]
        pending_scroll = [0]

        def geometry(widget, x, width):
            widget.winfo_rootx = Mock(side_effect=x)
            widget.winfo_rooty = Mock(return_value=0)
            widget.winfo_width = Mock(return_value=width)
            widget.winfo_height = Mock(return_value=240)
            widget.winfo_viewable = Mock(return_value=True)

        for container in (root, page_frame, canvas):
            geometry(container, lambda: 0, 300)
        for branch in (heading.master, first.master):
            geometry(branch, lambda: -scroll_x[0], 800)
        geometry(heading, lambda: 540 - scroll_x[0], 80)
        geometry(first, lambda: 20 - scroll_x[0], 80)
        canvas.bbox.return_value = (0, 0, 800, 240)
        canvas.cget.side_effect = lambda option: {"borderwidth": "0", "highlightthickness": "0"}[option]
        canvas.winfo_pixels.side_effect = int
        canvas.canvasx.side_effect = lambda x: scroll_x[0] + x
        canvas.canvasy.side_effect = lambda y: y
        canvas.xview_moveto.side_effect = lambda fraction: pending_scroll.__setitem__(0, round(fraction * 800))
        root.update_idletasks.side_effect = lambda: scroll_x.__setitem__(0, pending_scroll[0])
        shell._reveal_content_target = desktop_shell.DesktopShell._reveal_content_target.__get__(shell)
        shell._active = "monitor"
        shell.set_content_skip_allowed(lambda: True)

        shell._skip_to_content()
        self.assertIs(root.focus_displayof(), heading)
        self.assertTrue(desktop_shell._content_rect_visible(heading, canvas))
        self.assertFalse(desktop_shell._content_rect_visible(first, canvas))
        self.assertEqual(shell._tab_from_content_heading(Mock(widget=heading, state=0)), "break")
        self.assertIs(root.focus_displayof(), first)
        self.assertTrue(desktop_shell._content_rect_visible(first, canvas))
        self.assertEqual(canvas.xview_moveto.call_count, 2)
        self.assertEqual(root.update_idletasks.call_count, 2)

    def test_header_moves_the_same_button_to_its_own_row_when_native_widths_need_it(self):
        shell = self.make_shell()
        shell._shell_header = Mock()
        shell._nav_toggle = Mock()
        shell._nav_toggle.winfo_reqwidth.return_value = 374
        shell._content_skip.winfo_reqwidth.return_value = 350
        shell._content_header_stacked = False
        shell._shell_header.winfo_width.return_value = 720

        shell._layout_content_header()
        shell._layout_content_header()
        shell._content_skip.grid_configure.assert_called_once_with(
            row=1, column=0, columnspan=2, padx=0, pady=(4, 0),
        )
        shell._nav_toggle.winfo_reqwidth.return_value = 340
        shell._layout_content_header()
        shell._content_skip.grid_configure.assert_called_with(
            row=0, column=1, columnspan=1, padx=(6, 0), pady=0,
        )
        shell._content_skip.configure.assert_not_called()
        shell._content_skip.focus_set.assert_not_called()

    def test_skip_caption_uses_all_five_locales(self):
        for code, expected in (
            ("en-US", "Skip to content"), ("en-GB", "Skip to content"),
            ("zh-HK", "跳至內容"), ("zh-TW", "跳至內容"), ("zh-CN", "跳至内容"),
        ):
            with self.subTest(code=code):
                self.assertEqual(shell_text("Skip to content", code), expected)


# OpenAI-Codex_SourceCode01
class ScrollPageTests(unittest.TestCase):
    def make_page(self):
        frame, content, canvas, vertical, horizontal = (Mock() for _ in range(5))
        canvas.create_window.return_value = 1
        canvas.winfo_width.return_value = 490
        canvas.bbox.return_value = (0, 0, 510, 800)
        with (
            patch.multiple(desktop_shell.ttk, Frame=Mock(side_effect=[frame, content]),
                           Scrollbar=Mock(side_effect=[vertical, horizontal])),
            patch.object(desktop_shell.tk, "Canvas", return_value=canvas),
        ):
            return desktop_shell._ScrollPage(Mock(), minimum_width=510)

    def test_pending_sync_is_coalesced_and_cancelled_on_its_own_widget(self):
        page = self.make_page()
        page.frame.after_idle.side_effect = ["after#first", "after#second"]
        page.canvas.bind.assert_called_once_with("<Configure>", page._schedule, add="+")
        page.content.bind.assert_called_once_with("<Configure>", page._schedule, add="+")
        page.frame.bind.assert_called_once_with("<Destroy>", page._on_destroy, add="+")
        canvas_configure = page.canvas.bind.call_args.args[1]
        content_configure = page.content.bind.call_args.args[1]
        destroy = page.frame.bind.call_args.args[1]

        canvas_configure()
        content_configure()
        page.frame.after_idle.assert_called_once_with(page._sync)
        destroy(Mock(widget=page.content))
        page.frame.after_cancel.assert_not_called()
        page.frame.after_idle.call_args.args[0]()
        page.canvas.itemconfigure.assert_called_once_with(1, width=510)
        page.canvas.configure.assert_called_with(scrollregion=(0, 0, 510, 800))

        content_configure()
        self.assertEqual(page.frame.after_idle.call_count, 2)
        stale_sync = page.frame.after_idle.call_args.args[0]
        destroy(Mock(widget=page.frame))
        destroy(Mock(widget=page.frame))
        page.frame.after_cancel.assert_called_once_with("after#second")
        page.canvas.after_cancel.assert_not_called()
        page.content.after_cancel.assert_not_called()

        page.canvas.winfo_width.reset_mock()
        canvas_configure()
        content_configure()
        stale_sync()
        self.assertEqual(page.frame.after_idle.call_count, 2)
        page.canvas.winfo_width.assert_not_called()

    def test_scrollbar_follows_viewport_when_content_width_stays_fixed(self):
        page = self.make_page()
        page.frame.after_idle.return_value = "after#layout"

        def resize(width):
            page.canvas.winfo_width.return_value = width
            page.canvas.bind.call_args.args[1]()
            page.frame.after_idle.call_args.args[0]()

        resize(490)
        resize(470)
        page.horizontal.grid.assert_called_once_with(row=1, column=0, sticky="ew")
        page.horizontal.grid_remove.assert_not_called()
        page.canvas.xview_moveto.assert_not_called()
        page.canvas.itemconfigure.assert_called_once_with(1, width=510)

        resize(510)
        page.horizontal.grid_remove.assert_called_once_with()
        page.canvas.xview_moveto.assert_called_once_with(0)
        page.canvas.itemconfigure.assert_called_once_with(1, width=510)

        resize(509)
        self.assertEqual(page.horizontal.grid.call_count, 2)
        page.horizontal.grid_remove.assert_called_once_with()
        page.canvas.itemconfigure.assert_called_once_with(1, width=510)

        resize(640)
        self.assertEqual(page.horizontal.grid_remove.call_count, 2)
        page.canvas.itemconfigure.assert_called_with(1, width=640)
        page.canvas.configure.assert_called_with(scrollregion=(0, 0, 510, 800))


# OpenAI-Codex_SourceCode01
class NavigationIconTests(unittest.TestCase):
    def test_all_six_vectors_render_at_the_designed_pixel_sizes(self):
        self.assertEqual(
            tuple(navigation_icons.PATHS),
            ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data"),
        )
        for scale, expected_size in ((1, 20), (1.25, 25), (1.5, 30), (2, 40)):
            with self.subTest(scale=scale):
                self.assertEqual(navigation_icons.icon_size(scale), expected_size)
                artwork = set()
                for page in navigation_icons.PATHS:
                    with navigation_icons._draw_mask(page, expected_size) as mask:
                        self.assertEqual(mask.size, (expected_size + round(expected_size / 5), expected_size))
                        minimum, maximum = mask.getextrema()
                        self.assertEqual(minimum, 0)
                        self.assertGreaterEqual(maximum, 192)
                        self.assertLessEqual(mask.getbbox()[2], expected_size)
                        artwork.add(mask.tobytes())
                self.assertEqual(len(artwork), 6)

    def test_photo_pair_keeps_the_same_shape_with_themed_disabled_ink(self):
        root = Mock()

        def read_photo(raster, *, master):
            self.assertIs(master, root)
            self.assertEqual(raster.size, (29, 24))
            return raster.getpixel((3, 11))

        with patch.object(navigation_icons.ImageTk, "PhotoImage", side_effect=read_photo):
            normal, disabled = navigation_icons.make_navigation_images(root, "monitor", 24)
        self.assertEqual(normal[:3], (244, 248, 250))
        self.assertEqual(disabled[:3], (130, 145, 152))
        self.assertEqual(normal[3], disabled[3])
        self.assertGreaterEqual(normal[3], 192)

    def test_resize_reuses_images_until_pixel_size_changes_and_releases_them(self):
        shell = object.__new__(desktop_shell.DesktopShell)
        shell.root = Mock()
        shell._nav_content = Mock()
        shell._nav_icon_size = None
        shell._nav_images = {}
        shell._nav_attached_images = {}
        button = Mock()
        image_width = 0

        def configure(*, image, compound=None):
            nonlocal image_width
            image_width = int(image[0]) if image else 0
            if image:
                self.assertEqual(compound, "left")
                self.assertEqual(image[1], "disabled")

        class Photo:
            def __init__(self, width):
                self._width = width

            def width(self):
                return self._width

            def __str__(self):
                return str(self._width)

        def make_images(_root, _page, size):
            width = navigation_icons.image_width(size)
            return Photo(width), Photo(width)

        button.configure.side_effect = configure

        def measure_padding(_image="", image_width=0):
            return 28 + image_width

        def fit(width, scale):
            return shell._navigation_button_padding(button, "home", width, 12, scale, measure_padding)

        with patch.object(navigation_icons, "make_navigation_images", side_effect=make_images) as render:
            self.assertEqual(fit(140, 1), 60)
            first_images = shell._nav_attached_images[button]
            fit(130, 1)
            fit(150, 1.01)
            self.assertEqual(render.call_count, 1)
            self.assertIs(shell._nav_attached_images[button], first_images)
            self.assertEqual(fit(60, 1), 32)
            self.assertEqual(image_width, 0)
            fit(140, 1)
            self.assertEqual(render.call_count, 1)
            self.assertIs(shell._nav_attached_images[button], first_images)
            fit(240, 2)
            self.assertEqual(render.call_count, 2)
            self.assertEqual(image_width, 48)
            self.assertIsNot(shell._nav_attached_images[button], first_images)

        shell._release_navigation_icons(Mock(widget=button))
        self.assertTrue(shell._nav_attached_images)
        shell._release_navigation_icons(Mock(widget=shell._nav_content))
        self.assertEqual(shell._nav_attached_images, {})
        self.assertEqual(shell._nav_images, {})

    def test_zero_width_does_not_request_navigation_layout(self):
        class Frame:
            def winfo_children(self):
                raise AssertionError("A provisional zero-width canvas must not reflow its children")

        shell = object.__new__(desktop_shell.DesktopShell)
        with patch.object(desktop_shell.ttk, "Frame", Frame):
            shell._reflow_children(Frame(), 0)


class DesktopShellGeometryTests(unittest.TestCase):
    def test_initial_navigation_uses_restored_language(self):
        with (
            patch.object(desktop_shell.language, "current", return_value="zh-TW"),
            patch.multiple(desktop_shell.ttk, Frame=Mock(), Button=Mock(),
                           Label=Mock(), Scrollbar=Mock()),
            patch.object(desktop_shell.tk, "Canvas", Mock()),
        ):
            root = Mock()
            root.focus_get.return_value = None
            shell = desktop_shell.DesktopShell(
                root, {"monitor": "Game Monitor"}, on_page=Mock(),
                on_settings=Mock(), on_profile=Mock(),
            )
            self.assertEqual(shell._language, "zh-TW")
            self.assertEqual(
                desktop_shell.ttk.Button.call_args_list[0].kwargs["text"],
                shell_text("Collapse navigation", "zh-TW"),
            )
            shell._toggle_navigation()
            shell._nav_toggle.configure.assert_called_with(
                text=shell_text("Expand navigation", "zh-TW"),
            )

    # OpenAI-Codex_SourceCode03
    def test_sidebar_navigation_buttons_use_the_sizing_probes_natural_width(self):
        labels = {
            "home": "Home", "monitor": "Game Monitor", "teach": "Teach", "imitate": "Imitate",
            "ai_assist": "AI assist", "learning_data": "Learning data",
        }
        controls = {}

        def make_button(_parent, **options):
            widget = Mock()
            controls[options["text"]] = (widget, options)
            return widget

        with (
            patch.object(desktop_shell.language, "current", return_value="en-US"),
            patch.multiple(desktop_shell.ttk, Frame=Mock(), Button=make_button,
                           Label=Mock(), Scrollbar=Mock()),
            patch.object(desktop_shell.tk, "Canvas", Mock()),
        ):
            root = Mock()
            shell = desktop_shell.DesktopShell(root, labels, on_page=Mock(),
                                               on_settings=Mock(), on_profile=Mock())

        # OpenAI-Codex_SourceCode02: independently require every navigation binding in order.
        self.assertEqual(tuple(shell.nav_buttons),
                         ("home", "monitor", "teach", "imitate", "ai_assist", "learning_data"))
        key_bindings = [
            call(f"<KeyPress-{key}>", shell._move_navigation_focus, add="+")
            for key in ("Up", "Down", "Home", "End", "KP_Up", "KP_Down", "KP_Home", "KP_End")
        ]
        self.assertEqual([binding.args[0] for binding in root.bind.call_args_list],
                         ["<FocusIn>", "<Configure>"])
        probe, probe_options = controls[desktop_shell._BUTTON_METRIC_TEXT]
        self.assertIs(probe, shell._button_sizing_probe)
        self.assertEqual(probe_options["width"], 0)
        for page, caption in labels.items():
            with self.subTest(page=page):
                button, options = controls[caption]
                self.assertIs(button, shell.nav_buttons[page])
                self.assertEqual(options["width"], probe_options["width"])
                button.pack.assert_called_once_with(fill="x", pady=2)
                self.assertEqual(button.bind.call_args_list, key_bindings)
        settings, settings_options = controls["Settings"]
        self.assertEqual(settings_options["width"], probe_options["width"])
        settings.pack.assert_called_once_with(fill="x", pady=(8, 2))
        profile, profile_options = controls["KingsleyHK0323  ↗"]
        self.assertEqual(profile_options["width"], probe_options["width"])
        profile.pack.assert_called_once_with(fill="x", pady=2)
        for widget in (settings, profile, probe):
            widget.bind.assert_not_called()

    # OpenAI-Codex_SourceCode01
    def test_only_root_and_shell_configures_refresh_theme_before_navigation(self):
        root = Mock()
        root.winfo_fpixels.return_value = 120
        shell = desktop_shell.DesktopShell.__new__(desktop_shell.DesktopShell)
        shell.root = root
        shell.shell = Mock()
        child = Mock(master=shell.shell)
        shell._nav_content = Mock()
        shell._nav_canvas = Mock(winfo_viewable=Mock(return_value=0))
        shell._resize_navigation = Mock()
        shell._reflow_children = Mock()

        with patch.object(desktop_shell.desktop_theme, "refresh_desktop_theme_scale") as refresh:
            ordered = Mock()
            ordered.attach_mock(refresh, "theme")
            ordered.attach_mock(shell._resize_navigation, "navigation")
            shell._on_configure(Mock(widget=root, width=720))
            root.winfo_fpixels.return_value = 192
            shell._on_configure(Mock(widget=shell.shell, width=740))
            shell._on_configure(Mock(widget=child, width=400))

        self.assertEqual(
            [(entry[0], entry.args) for entry in ordered.mock_calls],
            [("theme", (root, 1.25)), ("navigation", (720,)),
             ("theme", (root, 2.0)), ("navigation", (740,))],
        )
        shell._reflow_children.assert_called_once_with(child, 400)

    def test_sidebar_preserves_manual_visibility_across_resizing_and_scaling(self):
        # OpenAI-Codex_SourceCode03: exercise the same callbacks used by the Tk bindings.
        root = Mock()
        root.focus_get.return_value = None
        root.winfo_fpixels.return_value = 96
        frame = Mock(winfo_width=Mock(return_value=1))
        label = Mock(winfo_reqwidth=Mock(return_value=120))
        scrollbar = Mock(winfo_reqwidth=Mock(return_value=16))
        canvas = Mock(winfo_reqwidth=Mock(return_value=160))
        with (
            patch.object(desktop_shell.language, "current", return_value="en-US"),
            patch.multiple(desktop_shell.ttk, Frame=Mock(return_value=frame), Button=Mock(),
                           Label=Mock(return_value=label), Scrollbar=Mock(return_value=scrollbar)),
            patch.object(desktop_shell.tk, "Canvas", return_value=canvas),
        ):
            shell = desktop_shell.DesktopShell(
                root, {"monitor": "Game Monitor"}, on_page=Mock(),
                on_settings=Mock(), on_profile=Mock(),
            )

        def resize(width):
            root.winfo_width.return_value = width
            shell._on_configure(Mock(widget=root, width=width))

        resize(720)
        self.assertFalse(shell._nav_visible)
        shell.sidebar.grid_remove.assert_called_once_with()
        shell._nav_toggle.configure.assert_called_with(text="Expand navigation")
        resize(1180)
        self.assertTrue(shell._nav_visible)
        shell._nav_toggle.configure.assert_called_with(text="Collapse navigation")
        resize(720)
        self.assertFalse(shell._nav_visible)
        shell._toggle_navigation()
        self.assertTrue(shell._nav_visible)
        shell.sidebar.grid_remove.reset_mock()

        resize(1180)
        resize(720)
        root.winfo_fpixels.return_value = 192
        with patch.object(shell, "_reflow_children") as reflow:
            shell._on_navigation_theme(Mock(widget=shell.sidebar))
        reflow.assert_called_once_with(shell._nav_content, shell._nav_canvas.winfo_width())
        self.assertTrue(shell._nav_visible)
        shell.sidebar.grid_remove.assert_not_called()
        shell.shell.columnconfigure.assert_called_with(0, minsize=360)
        shell._nav_toggle.configure.assert_called_with(text="Collapse navigation")

        shell._toggle_navigation()
        resize(1600)
        root.winfo_fpixels.return_value = 96
        resize(1600)
        self.assertFalse(shell._nav_visible)
        shell.sidebar.grid_remove.assert_called_once_with()
        shell.shell.columnconfigure.assert_called_with(0, minsize=0)
        shell._nav_toggle.configure.assert_called_with(text="Expand navigation")

    # OpenAI-Codex_SourceCode04
    def test_manually_expanded_sidebar_caps_both_grid_and_native_requests_at_high_dpi(self):
        root = Mock()
        root.focus_get.return_value = None
        root.winfo_fpixels.return_value = 384
        frames = {}

        def make_frame(parent, **options):
            frame = Mock(master=parent, winfo_width=Mock(return_value=1))
            frames[frame] = options
            return frame

        canvas = Mock(winfo_reqwidth=Mock(return_value=720))
        scrollbar = Mock(winfo_reqwidth=Mock(return_value=40))
        icon = Mock(winfo_reqwidth=Mock(return_value=48))
        brand = Mock(winfo_reqwidth=Mock(return_value=740))
        with (
            patch.multiple(desktop_shell.ttk, Frame=make_frame, Button=Mock(),
                           Label=Mock(side_effect=(icon, brand)), Scrollbar=Mock(return_value=scrollbar)),
            patch.object(desktop_shell.tk, "Canvas", return_value=canvas),
        ):
            on_page, on_settings, on_profile = Mock(), Mock(), Mock()
            shell = desktop_shell.DesktopShell(
                root, {"monitor": "Game Monitor"}, icon=object(),
                on_page=on_page, on_settings=on_settings, on_profile=on_profile,
            )

        def resize(width):
            root.winfo_width.return_value = width
            shell._on_configure(Mock(widget=root, width=width))

        self.assertEqual(frames[shell.sidebar]["width"], 1)
        shell.sidebar.grid_propagate.assert_called_once_with(False)
        resize(1)
        shell.sidebar.configure.assert_not_called()
        shell._on_configure(Mock(widget=shell.shell, width=720))
        self.assertFalse(shell._nav_visible)
        root.winfo_width.return_value = 720
        shell._toggle_navigation()
        self.assertTrue(shell._nav_visible)
        shell.host.grid_configure.assert_called_with(column=1, columnspan=1, padx=(0, 8))
        shell.shell.columnconfigure.assert_called_with(0, minsize=360)
        shell.sidebar.configure.assert_called_once_with(width=348)
        shell.sidebar.grid_configure.assert_called_once_with(padx=(8, 4))

        resize(720)
        shell.sidebar.configure.assert_called_once_with(width=348)
        shell.sidebar.grid_configure.assert_called_once_with(padx=(8, 4))
        shell.raise_page("monitor")
        shell.nav_buttons["monitor"].focus_set.assert_called_once_with()
        shell.nav_buttons["monitor"].configure.assert_called_with(style="SelectedNav.TButton")
        on_page.assert_not_called()
        on_settings.assert_not_called()
        on_profile.assert_not_called()

        resize(520)
        shell.shell.columnconfigure.assert_called_with(0, minsize=260)
        shell.sidebar.configure.assert_called_with(width=248)
        root.winfo_fpixels.return_value = 192
        resize(720)
        shell.shell.columnconfigure.assert_called_with(0, minsize=360)
        shell.sidebar.configure.assert_called_with(width=348)
        shell._toggle_navigation()
        self.assertFalse(shell._nav_visible)
        shell.shell.columnconfigure.assert_called_with(0, minsize=0)

    def test_sidebar_retains_its_native_canvas_request_when_it_fits(self):
        shell = object.__new__(desktop_shell.DesktopShell)
        shell.root = Mock(winfo_fpixels=Mock(return_value=96))
        shell.shell = Mock()
        shell.sidebar = Mock()
        shell._sidebar_width = shell._sidebar_request = None
        shell._nav_visible = True
        shell._nav_canvas = Mock(winfo_reqwidth=Mock(return_value=160))
        shell._nav_bar = Mock(winfo_reqwidth=Mock(return_value=16))
        shell._brand = Mock(winfo_width=Mock(return_value=1))
        shell._brand_icon = None
        shell._brand_label = Mock(winfo_reqwidth=Mock(return_value=110))

        shell._resize_sidebar_column(720)
        shell.shell.columnconfigure.assert_called_once_with(0, minsize=180)
        shell.sidebar.configure.assert_called_once_with(width=192)
        shell.sidebar.grid_configure.assert_called_once_with(padx=(8, 4))

    def test_sidebar_wordmark_hides_and_restores_using_unclipped_native_width(self):
        shell = object.__new__(desktop_shell.DesktopShell)

        def managed_label(width):
            widget = Mock(winfo_reqwidth=Mock(return_value=width))
            widget.winfo_manager.return_value = "grid"
            widget.grid_remove.side_effect = lambda: setattr(widget.winfo_manager, "return_value", "")
            widget.grid.side_effect = lambda: setattr(widget.winfo_manager, "return_value", "grid")
            return widget

        icon = shell._brand_icon = managed_label(48)
        label = shell._brand_label = managed_label(280)
        shell._fit_sidebar_brand(1)
        shell._fit_sidebar_brand(334)
        icon.grid_remove.assert_not_called()
        label.grid_remove.assert_not_called()

        shell._fit_sidebar_brand(333)
        shell._fit_sidebar_brand(333)
        label.grid_remove.assert_called_once_with()
        icon.grid_remove.assert_not_called()

        shell._fit_sidebar_brand(53)
        icon.grid_remove.assert_called_once_with()
        shell._fit_sidebar_brand(334)
        icon.grid.assert_called_once_with()
        label.grid.assert_called_once_with()

    def test_sidebar_refits_button_text_using_measured_theme_padding(self):
        class ButtonsFrame:
            def winfo_children(self):
                return [button]

        class Button:
            caption = "Settings"
            tk = Mock()
            tk.call.side_effect = lambda *args: len(args[-1]) * 10

            def cget(self, option):
                return "" if option == "style" else self.caption

            def configure(self, *, text):
                self.caption = text

            def winfo_reqwidth(self):
                return 80 + max(len(line) for line in self.caption.split("\n")) * 10

        button = Button()
        shell = object.__new__(desktop_shell.DesktopShell)
        shell.root = Mock()
        shell.root.winfo_fpixels.return_value = 192
        shell._nav_content = None
        shell._localized = [(button, "Settings")]
        shell._language = "en-US"
        shell._button_sizing_probe = Mock()
        shell._button_sizing_probe.winfo_reqwidth.return_value = (
            80 + 10 * len(desktop_shell._BUTTON_METRIC_TEXT)
        )
        frame = ButtonsFrame()
        with patch.multiple(desktop_shell.ttk, Frame=ButtonsFrame, Button=Button, Style=Mock()):
            shell._reflow_children(frame, 110)
            self.assertEqual(button.caption, "Set\ntin\ngs")
            self.assertLessEqual(button.winfo_reqwidth(), 110)
            shell._reflow_children(frame, 220)
        self.assertEqual(button.caption, "Settings")

    def test_navigation_measures_each_font_and_text_once_per_reflow(self):
        # OpenAI-Codex_SourceCode01
        font_width = {"NavFont": 5, "OtherFont": 5}
        tk = Mock()
        tk.call.side_effect = lambda _command, _operation, font, text: len(text) * font_width[font]

        class Button:
            def __init__(self, style):
                self.style = style
                self.caption = "Home"
                self.tk = tk

            def cget(self, option):
                return self.style if option == "style" else self.caption

            def configure(self, *, text):
                self.caption = text

        buttons = (Button("TButton"), Button("Accent.TButton"), Button("SelectedNav.TButton"))

        class Frame:
            def winfo_children(self):
                return buttons

        shell = object.__new__(desktop_shell.DesktopShell)
        shell.root = Mock()
        shell.root.winfo_fpixels.return_value = 96
        shell._nav_content = Frame()
        shell._localized = [(button, "Home") for button in buttons]
        shell._language = "en-US"
        shell._nav_icon_pages = dict(zip(buttons, ("home", "teach", "imitate"), strict=True))
        shell._navigation_button_padding = Mock(return_value=10)
        style = Mock()
        style.lookup.side_effect = (
            lambda name, _option: "OtherFont" if name == "Accent.TButton" else "NavFont"
        )

        with patch.multiple(desktop_shell.ttk, Frame=Frame, Button=Button, Style=Mock(return_value=style)):
            shell._reflow_children(shell._nav_content, 30)
            self.assertEqual([button.caption for button in buttons], ["Home", "Home", "Home"])
            self.assertCountEqual(
                [call.args for call in tk.call.call_args_list],
                [("font", "measure", font, text)
                 for font in font_width for text in ("H", "o", "m", "e", "Home")],
            )
            tk.call.reset_mock()
            font_width["NavFont"] = 10  # The same Tk font name now has a different size.
            shell._reflow_children(shell._nav_content, 30)
            self.assertEqual([button.caption for button in buttons], ["Ho\nme", "Home", "Ho\nme"])
            measurements = [call.args for call in tk.call.call_args_list]
            self.assertEqual(len(measurements), len(set(measurements)))
            self.assertIn(("font", "measure", "NavFont", "Home"), measurements)
            self.assertIn(("font", "measure", "OtherFont", "Home"), measurements)

    # OpenAI-Codex_SourceCode04: simulate ttk minimum requests and Configure feedback.
    def test_navigation_wrap_and_icons_follow_geometry_instead_of_its_previous_layout(self):
        source = "Learning data"
        shell = object.__new__(desktop_shell.DesktopShell)
        dpi, chrome = [1], {"TButton": 40, "SelectedNav.TButton": 52}
        glyphs = {"TButton": 10, "SelectedNav.TButton": 12}

        def text_width(style, text):
            return len(text) * glyphs[style] * dpi[0]

        def padding(style, image):
            return chrome[style] * dpi[0] + (int(image) + 4 * dpi[0] if image else 0)

        class TestButton:
            def __init__(self, master):
                self.master = master
                self.options = {"style": "", "text": source, "image": ""}
                self.tk = Mock()
                self.tk.call.side_effect = lambda _cmd, _op, font, text: text_width(font, text)
                self.configure = Mock(side_effect=lambda **changes: self.options.update(changes))
                self.focus_set = Mock()

            def cget(self, option):
                return self.options[option]

            def winfo_reqwidth(self):
                style = self.options["style"] or "TButton"
                text = max(text_width(style, line) for line in self.options["text"].split("\n"))
                image = self.options["image"]
                return max(72, text + padding(style, image[0] if image else ""))

        class TestFrame:
            def __init__(self, master):
                self.master = master
                self.children = []

            def winfo_children(self):
                return self.children

            def winfo_width(self):
                return self.master.winfo_width()

        shell.root = Mock(master=None)
        shell.shell = Mock(master=shell.root)
        shell._nav_canvas = Mock(master=shell.root)
        shell._nav_toggle = Mock()
        # Page changes and locale refreshes also maintain the native header controls.
        shell._shell_header = Mock(winfo_width=Mock(return_value=900))
        shell._nav_toggle.winfo_reqwidth.return_value = 180
        shell._content_skip = Mock(spec=desktop_shell.ttk.Button)
        shell._content_skip.winfo_reqwidth.return_value = 132
        shell._content_header_stacked = False
        shell._content_targets = {}
        shell._content_skip_allowed = None
        shell._nav_content = TestFrame(shell._nav_canvas)
        button = TestButton(shell._nav_content)
        shell._nav_content.children.append(button)
        shell._nav_item = 1
        shell._nav_viewport_width = shell._nav_scroll_geometry = shell._nav_layout_scale = None
        shell._nav_icon_size = None
        shell._nav_images, shell._nav_attached_images = {}, {}
        shell._nav_icon_pages = {button: "learning_data"}
        shell.nav_buttons = {"learning_data": button}
        shell._hosts = {"learning_data": Mock()}
        shell._active = None
        shell._nav_visible = True
        shell._localized = [(button, source)]
        shell._language = "en-US"
        shell.root.winfo_fpixels.side_effect = lambda _unit: 96 * dpi[0]
        shell.root.focus_get.return_value = None
        shell._resize_navigation = Mock()
        shell._nav_canvas.winfo_viewable.return_value = 1
        shell._nav_canvas.bbox.return_value = (0, 0, 110, 200)
        shell._nav_canvas.winfo_height.return_value = 120

        probe_options = {"image": ""}
        probe = Mock()
        probe.configure.side_effect = lambda **changes: probe_options.update(changes)
        probe.winfo_reqwidth.side_effect = lambda: (
            text_width(probe_options["style"], desktop_shell._BUTTON_METRIC_TEXT)
            + padding(probe_options["style"], probe_options["image"])
        )
        shell._button_sizing_probe = probe
        style = Mock()
        style.lookup.side_effect = lambda name, _option: name

        def resize(width):
            shell._nav_canvas.winfo_width.return_value = width
            shell._resize_navigation_viewport(Mock(width=width))

        def check_fit(caption, width, *, with_icon):
            visible = "".join(button.cget("text").split())
            self.assertEqual(visible, "".join(caption.split()))
            self.assertLessEqual(button.winfo_reqwidth(), width)
            self.assertEqual(bool(button.cget("image")), with_icon)

        def make_images(_root, _page, size):
            width = str(navigation_icons.image_width(size))
            return width, width

        with (
            patch.multiple(desktop_shell.ttk, Frame=TestFrame, Button=TestButton, Style=Mock(return_value=style)),
            patch.object(navigation_icons, "make_navigation_images", side_effect=make_images) as render,
        ):
            resize(110)
            self.assertIn("\n", button.cget("text"))
            check_fit(source, 110, with_icon=True)
            initial_image = shell._nav_attached_images[button]
            measure_count = button.tk.call.call_count
            change_count = button.configure.call_count
            shell._nav_canvas.winfo_height.return_value = 100
            resize(110)
            shell._on_configure(Mock(widget=shell._nav_content, width=110, y=-40))
            shell._on_configure(Mock(widget=shell._nav_content, width=110, y=-60))
            shell._nav_canvas.itemconfigure.assert_called_once_with(1, width=110)
            self.assertEqual(button.tk.call.call_count, measure_count)
            self.assertEqual(button.configure.call_count, change_count)

            resize(260)
            self.assertEqual(button.cget("text"), source)
            shell.raise_page("learning_data")
            shell._content_skip.state.assert_called_once_with(("disabled",))
            button.focus_set.assert_called_once()
            self.assertEqual(button.cget("style"), "SelectedNav.TButton")
            resize(110)
            selected_caption = button.cget("text")
            resize(84)
            self.assertIn("\n", button.cget("text"))
            check_fit(source, 84, with_icon=False)
            resize(110)
            self.assertEqual(button.cget("text"), selected_caption)
            check_fit(source, 110, with_icon=True)
            self.assertIs(shell._nav_attached_images[button], initial_image)
            self.assertEqual(render.call_count, 1)

            button.configure.reset_mock()
            shell._nav_toggle.cget.return_value = "Collapse navigation"
            shell._nav_toggle.configure.reset_mock()
            shell.refresh_text("en-GB")
            self.assertEqual(button.cget("text"), selected_caption)
            button.configure.assert_not_called()
            shell._nav_toggle.configure.assert_not_called()

            shell.refresh_text("zh-HK")
            shell._nav_toggle.configure.assert_called_once_with(text="收合導覽")
            shell._content_skip.configure.assert_called_with(text="跳至內容")
            check_fit(shell_text(source, "zh-HK"), 110, with_icon=True)
            resize(250)
            dpi[0] = 2
            shell._on_configure(Mock(widget=shell.root, width=900))
            self.assertEqual(shell._nav_icon_size, 40)
            self.assertEqual(render.call_count, 2)
            self.assertIsNot(shell._nav_attached_images[button], initial_image)
            check_fit(shell_text(source, "zh-HK"), 250, with_icon=True)

            previous = button.cget("text")
            chrome["SelectedNav.TButton"] = 72
            shell.sidebar = Mock()
            shell._on_navigation_theme(Mock(widget=shell.sidebar))
            self.assertNotEqual(button.cget("text"), previous)
            self.assertEqual(render.call_count, 2)
            check_fit(shell_text(source, "zh-HK"), 250, with_icon=True)

    # OpenAI-Codex_SourceCode05
    def test_page_scroll_ignores_virtual_and_stale_focus_events(self):
        shell = object.__new__(desktop_shell.DesktopShell)
        root = shell.root = Mock(master=None)
        root.grab_current.return_value = None
        shell._active = "learning_data"
        shell._nav_content = Mock(master=root)
        page = object.__new__(desktop_shell._ScrollPage)
        canvas = page.canvas = Mock(master=root)
        page.content = Mock(master=canvas)
        shell._scroll_pages = {"learning_data": page}
        canvas.bbox.return_value = (0, 0, 1333, 1800)
        canvas.winfo_width.return_value = 1333
        canvas.winfo_height.return_value = 835
        canvas.winfo_rootx.return_value = canvas.winfo_rooty.return_value = 0
        canvas.canvasx.side_effect = lambda x: x
        view_top = 0
        layout_top = 0

        def move(fraction):
            nonlocal view_top
            view_top = round(fraction * 1800)

        canvas.canvasy.side_effect = lambda y: y + view_top
        canvas.yview_moveto.side_effect = move

        def widget(parent, *, x, y, width, height):
            control = Mock(master=parent)
            control.winfo_toplevel.return_value = root
            control.winfo_ismapped.return_value = control.winfo_viewable.return_value = 1
            control.winfo_rootx.return_value = x
            control.winfo_rooty.side_effect = lambda: y - layout_top
            control.winfo_width.return_value = width
            control.winfo_height.return_value = height
            return control

        notebook = widget(page.content, x=0, y=200, width=1333, height=1000)
        workspace = widget(notebook, x=0, y=200, width=1333, height=1000)
        privacy = widget(workspace, x=40, y=202, width=214, height=41)
        root.focus_displayof.return_value = privacy

        # An origin change can precede layout of the embedded window. Revealing each tall
        # ancestor would accumulate an offset of 400 and put Privacy at y = -198.
        for control in (notebook, workspace, privacy):
            shell._on_native_focus(SimpleNamespace(widget=control))
        canvas.yview_moveto.assert_not_called()
        self.assertEqual(view_top, 0)

        # Leave a manual scroll alone when an ancestor or an old leaf event is delivered.
        view_top = layout_top = 400
        for control in (workspace, widget(workspace, x=40, y=1100, width=80, height=41)):
            shell._on_native_focus(SimpleNamespace(widget=control))
        for focused, grab, active in (
            (None, None, "learning_data"),
            (privacy, Mock(), "learning_data"),
            (privacy, None, "home"),
        ):
            with self.subTest(active=active, has_focus=focused is not None, grabbed=grab is not None):
                root.focus_displayof.return_value = focused
                root.grab_current.return_value = grab
                shell._active = active
                shell._on_native_focus(SimpleNamespace(widget=privacy))
                self.assertEqual(view_top, 400)
        canvas.yview_moveto.assert_not_called()

        foreign_focus = Mock(master=None, winfo_viewable=Mock(return_value=1))
        foreign_focus.winfo_toplevel.return_value = Mock()
        root.focus_displayof.return_value = foreign_focus
        shell._active = "learning_data"
        shell._on_native_focus(SimpleNamespace(widget=foreign_focus))
        canvas.yview_moveto.assert_not_called()

        root.focus_displayof.return_value = privacy
        root.grab_current.return_value = None
        shell._active = "learning_data"
        shell._on_native_focus(SimpleNamespace(widget=privacy))
        canvas.yview_moveto.assert_called_once_with(202 / 1800)
        canvas.xview_moveto.assert_not_called()
        self.assertEqual(view_top, 202)
        privacy.focus_set.assert_not_called()

    def test_navigation_reveals_current_keyboard_focus_after_content_resizes(self):
        shell = object.__new__(desktop_shell.DesktopShell)
        shell.root, shell._nav_canvas, shell._nav_content = Mock(), Mock(), Mock()
        shell._nav_scroll_geometry = None
        canvas = shell._nav_canvas
        canvas.bbox.return_value = (0, 0, 200, 600)
        canvas.canvasx.return_value = canvas.canvasy.return_value = 0
        canvas.winfo_width.return_value = 200
        canvas.winfo_height.return_value = 160
        canvas.winfo_rootx.return_value = canvas.winfo_rooty.return_value = 0
        focused = Mock(master=shell._nav_content)
        focused.winfo_ismapped.return_value = True
        focused.winfo_rootx.return_value = 0
        focused.winfo_rooty.return_value = 170
        focused.winfo_width.return_value = 200
        focused.winfo_height.return_value = 30
        shell.root.focus_get.return_value = focused

        shell._sync_navigation_scroll(None)
        canvas.configure.assert_called_once_with(scrollregion=(0, 0, 200, 600))
        canvas.yview_moveto.assert_called_once_with(40 / 600)
        canvas.xview_moveto.assert_not_called()
        focused.focus_set.assert_not_called()

        shell._sync_navigation_scroll(None)
        canvas.configure.assert_called_once()
        canvas.yview_moveto.assert_called_once()

        # Resizing the viewport can clip focus even when the scrollregion is unchanged.
        canvas.winfo_height.return_value = 120
        shell._sync_navigation_scroll(None)
        canvas.configure.assert_called_once()
        canvas.yview_moveto.assert_called_with(80 / 600)
        self.assertEqual(canvas.yview_moveto.call_count, 2)
        canvas.bbox.return_value = (0, 0, 200, 610)
        shell.root.focus_get.return_value = Mock(master=None)
        shell._sync_navigation_scroll(None)
        canvas.configure.assert_called_with(scrollregion=(0, 0, 200, 610))
        self.assertEqual(canvas.yview_moveto.call_count, 2)

    def _sidebar_keyboard_fixture(self, windowing_system="unknown"):
        shell = object.__new__(desktop_shell.DesktopShell)
        shell.root = Mock()
        shell.root.tk.call.return_value = windowing_system
        shell.root.grab_current.return_value = None
        shell._nav_visible = True
        shell._active = "home"
        shell._nav_canvas = Mock()
        shell._nav_canvas.winfo_rootx.return_value = 10
        shell._nav_canvas.winfo_rooty.return_value = 20
        shell._nav_canvas.winfo_width.return_value = 96
        shell._nav_canvas.winfo_height.return_value = 72
        shell.nav_buttons = {}
        for index, page in enumerate(("home", "monitor", "teach", "imitate", "ai_assist", "learning_data")):
            button = Mock()
            button.winfo_toplevel.return_value = shell.root
            button.winfo_viewable.return_value = True
            button.instate.return_value = False
            button.winfo_rootx.return_value = 14
            button.winfo_rooty.return_value = 24 + 24 * index
            button.winfo_width.return_value = 88
            button.winfo_height.return_value = 20
            shell.nav_buttons[page] = button
        return shell

    def test_sidebar_arrow_and_endpoint_keys_focus_available_pages_without_invoking(self):
        shell = self._sidebar_keyboard_fixture()
        buttons = shell.nav_buttons
        buttons["monitor"].winfo_viewable.return_value = False
        buttons["imitate"].instate.return_value = True
        cases = (
            ("home", "Down", 0, "teach"),
            ("teach", "Up", 0, "home"),
            ("teach", "Down", 0, "ai_assist"),
            ("teach", "Home", 0x0002, "home"),
            ("teach", "End", 0, "learning_data"),
            ("home", "Up", 0, None),
            ("home", "Home", 0, None),
        )
        for source, key, state, expected in cases:
            with self.subTest(source=source, key=key):
                for button in buttons.values():
                    button.focus_set.reset_mock()
                shell.root.focus_get.return_value = buttons[source]
                event = SimpleNamespace(widget=buttons[source], keysym=key, state=state)
                self.assertEqual(shell._move_navigation_focus(event), "break")
                for page, button in buttons.items():
                    if page == expected:
                        button.focus_set.assert_called_once_with()
                    else:
                        button.focus_set.assert_not_called()
                    button.invoke.assert_not_called()
                self.assertEqual(shell._active, "home")
        buttons["imitate"].instate.assert_called_with(("disabled",))

        # The last button is a valid source once normal FocusIn scrolling reveals it.
        buttons["learning_data"].winfo_rooty.return_value = 56
        shell.root.focus_get.return_value = buttons["learning_data"]
        event = SimpleNamespace(widget=buttons["learning_data"], keysym="Down", state=0)
        self.assertEqual(shell._move_navigation_focus(event), "break")
        for button in buttons.values():
            button.focus_set.assert_not_called()

    def test_sidebar_keypad_navigation_respects_focus_and_modifiers(self):
        # OpenAI-Codex_SourceCode05: keypad navigation must not invoke pages.
        for system, lock in (("x11", 0x0010), ("win32", 0x0008)):
            with self.subTest(system=system):
                shell = self._sidebar_keyboard_fixture(system)
                buttons = shell.nav_buttons
                buttons["monitor"].instate.return_value = True
                buttons["imitate"].winfo_viewable.return_value = False
                for source, key, expected in (
                    ("home", "KP_Down", "teach"),
                    ("teach", "KP_Up", "home"),
                    ("teach", "KP_Home", "home"),
                    ("home", "KP_End", "learning_data"),
                    ("home", "KP_Up", None),
                ):
                    for button in buttons.values():
                        button.focus_set.reset_mock()
                    shell.root.focus_get.return_value = buttons[source]
                    event = SimpleNamespace(widget=buttons[source], keysym=key, state=lock)
                    self.assertEqual(shell._move_navigation_focus(event), "break")
                    for page, button in buttons.items():
                        if page == expected:
                            button.focus_set.assert_called_once_with()
                        else:
                            button.focus_set.assert_not_called()
                        button.invoke.assert_not_called()
                    self.assertEqual(shell._active, "home")

                source = buttons["home"]
                shell.root.focus_get.return_value = source
                for key, state in (("KP_Down", 0x0001), ("KP_End", 0x0004),
                                   ("KP_8", 0), ("Tab", 0), ("Escape", 0)):
                    self.assertIsNone(shell._move_navigation_focus(
                        SimpleNamespace(widget=source, keysym=key, state=state),
                    ))
                shell.root.focus_get.return_value = None
                self.assertIsNone(shell._move_navigation_focus(
                    SimpleNamespace(widget=source, keysym="KP_Down", state=0),
                ))
                for button in buttons.values():
                    button.invoke.assert_not_called()

    def test_sidebar_keys_distinguish_platform_lock_bits_from_modifiers(self):
        for windowing_system, lock_states, rejected_states in (
            ("win32", (0x0008, 0x000A, 0x0020, 0x002A), (0x0010, 0x000B, 0x20008)),
            ("x11", (0x0010, 0x0012), (0x0008, 0x0018, 0x0020, 0x0011)),
            ("unknown", (0x0002,), (0x0008, 0x0010, 0x0020)),
        ):
            shell = self._sidebar_keyboard_fixture(windowing_system)
            source = shell.nav_buttons["home"]
            target = shell.nav_buttons["monitor"]
            shell.root.focus_get.return_value = source
            for state in lock_states:
                with self.subTest(windowing_system=windowing_system, lock_state=state):
                    target.focus_set.reset_mock()
                    self.assertEqual(shell._move_navigation_focus(
                        SimpleNamespace(widget=source, keysym="Down", state=state),
                    ), "break")
                    target.focus_set.assert_called_once_with()
            target.focus_set.reset_mock()
            for state in (*rejected_states, 0x0004, 0x0040, 0x0100):
                with self.subTest(windowing_system=windowing_system, modifier_state=state):
                    self.assertIsNone(shell._move_navigation_focus(
                        SimpleNamespace(widget=source, keysym="Down", state=state),
                    ))
                    target.focus_set.assert_not_called()
            shell.root.tk.call.assert_called_with("tk", "windowingsystem")
            self.assertEqual(shell._active, "home")
            for button in shell.nav_buttons.values():
                button.invoke.assert_not_called()

    def test_sidebar_key_ignores_modified_events_hidden_sources_grabs_and_other_focus(self):
        cases = (
            "collapsed", "unmapped", "disabled", "vertically_clipped", "horizontally_clipped",
            "other_focus", "foreign_toplevel", "grab", "grab_error", "unregistered_widget",
        )
        for case in cases:
            with self.subTest(case=case):
                shell = self._sidebar_keyboard_fixture()
                source = shell.nav_buttons["home"]
                shell.root.focus_get.return_value = source
                if case == "collapsed":
                    shell._nav_visible = False
                elif case == "unmapped":
                    source.winfo_viewable.return_value = False
                elif case == "disabled":
                    source.instate.return_value = True
                elif case == "vertically_clipped":
                    source.winfo_rooty.return_value = 0
                elif case == "horizontally_clipped":
                    source.winfo_rootx.return_value = 106
                elif case == "other_focus":
                    shell.root.focus_get.return_value = Mock()
                elif case == "foreign_toplevel":
                    source.winfo_toplevel.return_value = Mock()
                elif case == "grab":
                    shell.root.grab_current.return_value = Mock()
                elif case == "grab_error":
                    shell.root.grab_current.side_effect = desktop_shell.tk.TclError
                elif case == "unregistered_widget":
                    source = Mock()
                    source.winfo_toplevel.return_value = shell.root
                    shell.root.focus_get.return_value = source
                self.assertIsNone(shell._move_navigation_focus(
                    SimpleNamespace(widget=source, keysym="End", state=0),
                ))
                for button in shell.nav_buttons.values():
                    button.focus_set.assert_not_called()
                    button.invoke.assert_not_called()

        shell = self._sidebar_keyboard_fixture()
        source = shell.nav_buttons["home"]
        shell.root.focus_get.return_value = source
        for key, state in (
            ("Up", 0x0001), ("Down", 0x0004), ("End", 0x0008),
            ("End", 0x0010), ("Home", 0x20000), ("Tab", 0), ("Escape", 0), ("space", 0),
        ):
            with self.subTest(key=key, state=state):
                self.assertIsNone(shell._move_navigation_focus(
                    SimpleNamespace(widget=source, keysym=key, state=state),
                ))
        for button in shell.nav_buttons.values():
            button.focus_set.assert_not_called()
            button.invoke.assert_not_called()

    def test_home_onboarding_names_the_actual_teach_button_in_each_language(self):
        from shadowplayer_worker.app.training_ui import training_text

        source = "Complete a Teach round first. Open Teach, select Start Teach, and finish the round."
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(code=code):
                self.assertIn(training_text("Start Teach", code), shell_text(source, code))

    def test_only_active_page_is_mapped_and_switch_resets_keyboard_focus(self):
        focused = [None]
        root = Mock()
        root.master = None
        root.focus_get.side_effect = lambda: focused[0]

        def widget(parent, **_options):
            control = Mock()
            control.master = parent
            mapped = [False]

            def show(**_geometry):
                mapped[0] = True

            def hide():
                mapped[0] = False

            def focus():
                focused[0] = control

            control.grid.side_effect = show
            control.grid_remove.side_effect = hide
            control.winfo_ismapped.side_effect = lambda: mapped[0]
            control.focus_set.side_effect = focus
            return control

        on_page, on_settings, on_profile = Mock(), Mock(), Mock()
        with (
            patch.multiple(desktop_shell.ttk, Frame=widget, Button=widget,
                           Label=widget, Scrollbar=widget),
            patch.object(desktop_shell.tk, "Canvas", widget),
        ):
            shell = desktop_shell.DesktopShell(
                root, {"home": "Home", "teach": "Teach", "monitor": "Game Monitor"},
                on_page=on_page, on_settings=on_settings, on_profile=on_profile,
            )

        def mapped_pages():
            return tuple(key for key, host in shell._hosts.items() if host.winfo_ismapped())

        self.assertEqual(mapped_pages(), ())
        shell.raise_page("home")
        self.assertEqual(mapped_pages(), ("home",))
        self.assertIs(root.focus_get(), shell.nav_buttons["home"])

        home_control = widget(shell.page_frames["home"])
        home_control.focus_set()
        shell.raise_page("home")
        self.assertIs(root.focus_get(), home_control)

        shell.raise_page("teach")
        self.assertEqual(mapped_pages(), ("teach",))
        self.assertIs(root.focus_get(), shell.nav_buttons["teach"])
        shell.nav_buttons["teach"].configure.assert_called_with(style="SelectedNav.TButton")

        shell._toggle_navigation()
        shell.raise_page("monitor")
        self.assertEqual(mapped_pages(), ("monitor",))
        self.assertIs(root.focus_get(), shell._nav_toggle)
        shell.raise_page("home")
        self.assertEqual(mapped_pages(), ("home",))
        self.assertIs(root.focus_get(), shell._nav_toggle)
        on_page.assert_not_called()
        on_settings.assert_not_called()
        on_profile.assert_not_called()
        root.focus_force.assert_not_called()

    def test_home_update_label_is_distinct_in_every_language(self):
        short = "Check for updates…"
        long = "Check for updates and manage automatic checks…"
        for code, expected in (
            ("en-US", short), ("en-GB", short), ("zh-HK", "檢查更新…"),
            ("zh-TW", "檢查更新…"), ("zh-CN", "检查更新…"),
        ):
            with self.subTest(code=code):
                self.assertEqual(shell_text(short, code), expected)
                self.assertNotEqual(shell_text(long, code), expected)

    def test_window_fits_small_screen(self):
        size, minimum = window_size((1600, 900), (800, 600))
        self.assertEqual(size, (768, 536))
        self.assertEqual(minimum, (720, 480))

    def test_normal_and_test_placement_are_separate(self):
        root = Mock()
        root.winfo_screenwidth.return_value = 1280
        root.winfo_screenheight.return_value = 720
        configure_window(root, "1600x900")
        root.minsize.assert_called_once_with(720, 480)
        root.geometry.assert_called_once_with("1248x656")
        root.reset_mock()
        configure_window(root, "1180x760+1300+20", preserve_geometry=True)
        root.geometry.assert_called_once_with("1180x760+1300+20")

    def test_navigation_collapses_at_scaled_threshold(self):
        self.assertTrue(navigation_is_narrow(800, 1.0))
        self.assertFalse(navigation_is_narrow(1000, 1.0))
        self.assertTrue(navigation_is_narrow(1000, 1.25))

    def test_update_identity_uses_the_program_label(self):
        for label, expected in (
            ("ShadowPlayer Snapshot v1.0.1", ("1.0.1", "snapshot")),
            ("ShadowPlayer v1.0.1", ("1.0.1", "release")),
            ("ShadowPlayer 1.0.1", ("1.0.1", "release")),
        ):
            with self.subTest(label=label):
                self.assertEqual(desktop_shell.update_identity(label), expected)
        for label in (
            None, True, "", "ShadowPlayer Snapshot v01.0.1",
            "ShadowPlayer Snapshot 1.0.1", "ShadowPlayer v1.0.1\n",
            "ShadowPlayer v1.0.10000", "ShadowPlayer v１.0.1",
        ):
            with self.subTest(label=label):
                self.assertIsNone(desktop_shell.update_identity(label))

    def test_current_snapshot_identity_reaches_both_update_entry_points(self):
        # OpenAI-Codex_SourceCode03, OpenAI-Codex_SourceCode05: use the candidate label for both platform adapters.
        self.assertEqual(desktop_shell.privacy_notice.PRODUCT_VERSION_LABEL, "ShadowPlayer Snapshot v1.1.1")
        self.assertEqual(desktop_shell.update_identity(desktop_shell.privacy_notice.PRODUCT_VERSION_LABEL),
                         ("1.1.1", "snapshot"))
        for platform, update_platform_name in (("win32", "windows"), ("linux", "linux")):
            with self.subTest(platform=platform):
                ui = Mock()
                parent, on_permission, permission_current = Mock(), Mock(), Mock()
                with patch.dict(sys.modules, {"shadowplayer_worker.app.update_ui": ui}):
                    desktop_shell.open_update_settings(parent, platform=platform, language=None)
                    desktop_shell.start_update_check(
                        parent, platform=platform, permission=False, on_permission=on_permission,
                        permission_current=permission_current, language=None,
                    )
                ui.open_update_dialog.assert_called_once_with(
                    parent, current_version="1.1.1", platform=update_platform_name,
                    channel="snapshot", language=None,
                )
                ui.check_on_startup.assert_called_once_with(
                    parent, current_version="1.1.1", platform=update_platform_name,
                    channel="snapshot", permission=False, on_permission=on_permission,
                    permission_current=permission_current, language=None,
                )
                on_permission.assert_not_called()

    def test_update_entry_points_use_identity_and_reject_invalid_labels(self):
        ui = Mock()
        parent, permission, on_permission, current = Mock(), True, Mock(), Mock(return_value=True)
        with patch.dict(sys.modules, {"shadowplayer_worker.app.update_ui": ui}):
            with patch.object(desktop_shell.privacy_notice, "PRODUCT_VERSION_LABEL", "ShadowPlayer 1.0.1"):
                desktop_shell.open_update_settings(parent, platform="win32", language="en-US")
                desktop_shell.start_update_check(
                    parent, platform="win32", permission=permission,
                    on_permission=on_permission, permission_current=current, language="en-US",
                )
            self.assertEqual(ui.open_update_dialog.call_args.kwargs["channel"], "release")
            self.assertEqual(ui.open_update_dialog.call_args.kwargs["current_version"], "1.0.1")
            self.assertEqual(ui.check_on_startup.call_args.kwargs["channel"], "release")
            self.assertEqual(ui.check_on_startup.call_args.kwargs["current_version"], "1.0.1")
            ui.reset_mock()
            with patch.object(desktop_shell.privacy_notice, "PRODUCT_VERSION_LABEL", "unknown"):
                self.assertIsNone(desktop_shell.open_update_settings(
                    parent, platform="win32", language="en-US",
                ))
                cancel = desktop_shell.start_update_check(
                    parent, platform="win32", permission=permission,
                    on_permission=on_permission, permission_current=current, language="en-US",
                )
                cancel()
            ui.open_update_dialog.assert_not_called()
            ui.check_on_startup.assert_not_called()
    def test_update_platform_and_onboarding_labels(self):
        self.assertEqual(update_platform("win32"), "windows")
        self.assertEqual(update_platform("linux"), "linux")
        self.assertIsNone(update_platform("other"))
        self.assertEqual(shell_text("1. Teach", "zh-TW"), "1. 示範教學")
        self.assertEqual(shell_text("1. Teach", "en-US"), "1. Teach")

    def test_revocation_stops_before_failed_persistence(self):
        events = []
        state = UpdatePermissionState(True)
        state.attach(lambda: events.append("cancel"))

        def fail(value):
            events.append(("persist", value, state.allowed()))
            raise OSError("synthetic storage failure")

        self.assertFalse(state.save(False, fail))
        self.assertEqual(events, ["cancel", ("persist", False, False)])
        self.assertIs(state.permission, False)
        self.assertFalse(state.allowed())

    def test_failed_enable_and_late_cancel_do_not_authorize(self):
        state = UpdatePermissionState(None)
        self.assertFalse(state.save(True, lambda _value: False))
        self.assertIsNone(state.permission)
        self.assertFalse(state.allowed())
        cancelled = []
        state.attach(lambda: cancelled.append(True))
        self.assertEqual(cancelled, [True])
        self.assertFalse(state.save(1, lambda _value: True))

    def test_successful_permission_requires_saved_boolean(self):
        state = UpdatePermissionState(None)
        self.assertTrue(state.save(True, lambda value: value is True))
        self.assertTrue(state.allowed())
        state.stop()
        self.assertFalse(state.allowed())
        self.assertTrue(state.save(True, lambda _value: True))
        self.assertFalse(state.allowed())

    def test_enabling_in_settings_waits_until_next_launch(self):
        state = UpdatePermissionState(False)
        cancelled = []
        state.attach(lambda: cancelled.append(True))
        state.settings_saved(True)
        self.assertEqual(cancelled, [True])
        self.assertIs(state.permission, True)
        self.assertFalse(state.allowed())
        self.assertIn("next launch", update_permission_status(state.permission, state.active, "en-US"))

    def test_permission_status_distinguishes_unset_and_stopped(self):
        self.assertIn("not been chosen", update_permission_status(None, True, "en-US"))
        self.assertIn("off", update_permission_status(False, False, "en-US"))
        self.assertIn("next launch", update_permission_status(True, False, "en-US"))

    def test_failed_revocation_explains_restart_and_recovery(self):
        warning = update_failure_text(False, "en-US")
        self.assertIn("this session", warning)
        self.assertIn("after restart", warning)
        self.assertIn("Settings", warning)
        self.assertIn("Save", warning)

    def test_update_permission_requires_an_explicit_boolean_and_matching_schema(self):
        schema = "shadowplayer-app-preferences/1"
        for value in (True, False):
            self.assertIs(update_permission_from_document(
                {"schema": schema, "update_check_permission": value}, schema,
            ), value)
        for value in (None, 0, 1, "true"):
            self.assertIsNone(update_permission_from_document(
                {"schema": schema, "update_check_permission": value}, schema,
            ))
        self.assertIsNone(update_permission_from_document(
            {"schema": "other", "update_check_permission": True}, schema,
        ))

    def test_load_update_permission_rejects_ambiguous_json(self):
        schema = "shadowplayer-app-preferences/1"
        prefix = b'{"schema":"shadowplayer-app-preferences/1",'
        ambiguous = (
            prefix + b'"update_check_permission":false,"update_check_permission":true}',
            prefix + br'"update_check_permission":false,"\u0075pdate_check_permission":true}',
            prefix + b'"schema":"shadowplayer-app-preferences/1","update_check_permission":true}',
            prefix + b'"update_check_permission":true,"recent":[{"name":"a","name":"b"}]}',
            prefix + br'"update_check_permission":true,"extra":{"caf\u00e9":1,"cafe\u0301":2}}',
            prefix + b'"update_check_permission":true,"extra":[NaN]}',
            prefix + b'"update_check_permission":true,"extra":1e999}',
            prefix + b'"update_check_permission":true,"extra":"\xff"}',
            prefix + b'"update_check_permission":true} trailing',
        )
        with TemporaryDirectory() as directory:
            path = Path(directory) / "preferences.json"
            self.assertIsNone(desktop_shell.load_update_permission(path, schema))
            for document in ambiguous:
                with self.subTest(document=document):
                    path.write_bytes(document)
                    self.assertIsNone(desktop_shell.load_update_permission(path, schema))

            for document, expected in (
                (prefix + b'"update_check_permission":false}', False),
                (prefix + br'"\u0075pdate_check_permission":true}', True),
                (prefix + b'"storage_consent":true}', None),
                (b'{"schema":"older","update_check_permission":true}', None),
                (prefix + b'"update_check_permission":1}', None),
            ):
                with self.subTest(document=document):
                    path.write_bytes(document)
                    self.assertIs(desktop_shell.load_update_permission(path, schema), expected)

    def test_startup_update_forwards_presentation_gate_without_calling_it(self):
        parent, on_permission, permission_current = Mock(), Mock(), Mock(return_value=True)
        can_present, cancel = Mock(return_value=False), Mock()
        ui = Mock()
        ui.check_on_startup.return_value = cancel
        with patch.dict(sys.modules, {"shadowplayer_worker.app.update_ui": ui}), patch.object(
            desktop_shell.privacy_notice, "PRODUCT_VERSION_LABEL", "ShadowPlayer Snapshot v1.0.1",
        ):
            result = desktop_shell.start_update_check(
                parent, platform="win32", permission=True, on_permission=on_permission,
                permission_current=permission_current, language="zh-HK", can_present=can_present,
            )
        self.assertIs(result, cancel)
        can_present.assert_not_called()
        ui.check_on_startup.assert_called_once_with(
            parent, current_version="1.0.1", platform="windows", channel="snapshot",
            permission=True, on_permission=on_permission, language="zh-HK",
            permission_current=permission_current, can_present=can_present,
        )

    def test_startup_update_omits_optional_keyword_for_legacy_doubles(self):
        parent, on_permission, permission_current = Mock(), Mock(), Mock(return_value=False)
        cancel = Mock()

        def legacy_check(
            root, *, current_version, platform, channel, permission,
            on_permission, permission_current, language,
        ):
            self.assertIs(root, parent)
            self.assertIs(permission, False)
            return cancel

        ui = Mock()
        ui.check_on_startup.side_effect = legacy_check
        with patch.dict(sys.modules, {"shadowplayer_worker.app.update_ui": ui}), patch.object(
            desktop_shell.privacy_notice, "PRODUCT_VERSION_LABEL", "ShadowPlayer Snapshot v1.0.1",
        ):
            result = desktop_shell.start_update_check(
                parent, platform="linux", permission=False, on_permission=on_permission,
                permission_current=permission_current, language="en-US",
            )
        self.assertIs(result, cancel)
        ui.check_on_startup.assert_called_once()

    def test_update_labels_do_not_translate_unknown_text(self):
        self.assertEqual(update_text("Allow automatic update checks", "en-US"),
                         "Allow automatic update checks")
        self.assertEqual(update_text("Allow automatic update checks", "zh-TW"), "允許自動檢查更新")
        self.assertEqual(update_text("unknown", "zh-HK"), "unknown")

    def test_navigation_labels_and_wrapping(self):
        # OpenAI-Codex_SourceCode05
        self.assertEqual(shell_text("Expand navigation", "zh-TW"), "展開導覽")
        self.assertEqual(shell_text("Collapse navigation", "zh-CN"), "收起导航")
        self.assertEqual(shell_text("Expand navigation", "en-GB"), "Expand navigation")
        self.assertEqual(wrap_display_text("Review selected", 8, len), "Review\nselected")
        self.assertEqual(wrap_display_text("示範教學", 2, len), "示範\n教學")
        self.assertEqual(wrap_display_text("A\nB", 0, len), "A\nB")

    def test_invalid_geometry_is_rejected(self):
        with self.assertRaises(ValueError):
            configure_window(Mock(), "invalid")

    def test_focus_reveal_keeps_visible_items_in_place(self):
        self.assertIsNone(reveal_fraction(25, 50, 20, 80, 200))
        self.assertEqual(reveal_fraction(5, 15, 20, 80, 200), 0.025)
        self.assertEqual(reveal_fraction(90, 100, 20, 80, 200), 0.2)

    def test_oversized_focus_prefers_start_and_clamps(self):
        self.assertEqual(reveal_fraction(40, 160, 50, 100, 200), 0.2)
        self.assertEqual(reveal_fraction(-10, 100, 20, 80, 200), 0.0)
        self.assertIsNone(reveal_fraction(0, 10, 0, 0, 0))


if __name__ == "__main__":
    unittest.main()
# Signature: OpenAI-Codex_SC01
# Signature: OpenAI-Codex_SC01b

# Signature: OpenAI-Codex_SC01d

# Signature: OpenAI-Codex_SC01f
# OpenAI-Codex_snapshot111_identity
