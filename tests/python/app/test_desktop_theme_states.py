"""Headless checks for ttk theme states. OpenAI-Codex_SourceCode05."""

from itertools import product
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import desktop_theme


def _luminance(hex_color):
    linear = []
    for offset in (1, 3, 5):
        channel = int(hex_color[offset:offset + 2], 16) / 255
        linear.append(
            channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        )
    red, green, blue = linear
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first, second):
    darker, lighter = sorted((_luminance(first), _luminance(second)))
    return (lighter + 0.05) / (darker + 0.05)


class _StyleRecorder:
    """Record style calls and resolve the first applicable ttk state map entry."""

    def __init__(self):
        self.defaults = {}
        self.maps = {}
        self.theme = None

    def theme_names(self):
        return ("clam",)

    def theme_use(self, name):
        self.theme = name

    def configure(self, name, **options):
        self.defaults.setdefault(name, {}).update(options)

    def map(self, name, **options):
        self.maps.setdefault(name, {}).update(options)

    def lookup(self, name, option, states=()):
        lineage = [name]
        while "." in name and name != ".":
            name = name.split(".", 1)[1]
            lineage.append(name)
        if lineage[-1] != ".":
            lineage.append(".")

        for style in lineage:
            if option not in self.maps.get(style, {}):
                continue
            for *required, value in self.maps[style][option]:
                if all(
                    state[1:] not in states if state.startswith("!") else state in states
                    for state in required
                ):
                    return value
            break
        for style in lineage:
            if option in self.defaults.get(style, {}):
                return self.defaults[style][option]
        raise KeyError(option)


class DesktopThemeStateTests(unittest.TestCase):
    def setUp(self):
        self.style = _StyleRecorder()
        self.colors = desktop_theme.COLORS
        root = Mock()
        root.winfo_fpixels.return_value = 96.0
        with (
            patch.object(desktop_theme.ttk, "Style", return_value=self.style),
            patch.object(desktop_theme.tkfont, "families", return_value=("DejaVu Sans",)),
        ):
            desktop_theme.apply_desktop_theme(root)
        self.assertEqual(self.style.theme, "clam")

    def assert_border(self, name, states, color):
        for option in ("bordercolor", "lightcolor", "darkcolor"):
            self.assertEqual(self.style.lookup(name, option, states), color, option)

    def test_primary_and_accent_button_state_matrix(self):
        color_names = ("accent", "accent_active", "accent_pressed")
        self.assertEqual(len({self.colors[color] for color in color_names}), len(color_names))
        for name in ("Primary.TButton", "Accent.TButton"):
            for disabled, focused, active, pressed in product((False, True), repeat=4):
                states = tuple(state for state, enabled in (
                    ("disabled", disabled), ("focus", focused), ("active", active), ("pressed", pressed),
                ) if enabled)
                with self.subTest(style=name, states=states):
                    fill = self.style.lookup(name, "background", states)
                    ink = self.style.lookup(name, "foreground", states)
                    focus_ink = self.style.lookup(name, "focuscolor", states)
                    if disabled:
                        fill_name = "panel"
                        ink_name = "disabled"
                        self.assert_border(name, states, self.colors["border"])
                    else:
                        fill_name = "accent_pressed" if pressed else "accent_active" if active else "accent"
                        ink_name = "accent_ink"
                        if focused:
                            self.assert_border(name, states, self.colors["text"])
                            self.assertGreaterEqual(_contrast(focus_ink, fill), 3.0)
                    self.assertEqual(fill, self.colors[fill_name])
                    self.assertEqual(ink, self.colors[ink_name])
                    self.assertEqual(focus_ink, self.colors[ink_name])
                    self.assertGreaterEqual(_contrast(ink, fill), 4.5)

    def test_selected_navigation_hover_press_focus_and_disabled_precedence(self):
        name = "SelectedNav.TButton"
        cases = (
            ((), "#315778"),
            (("active",), "#3C6689"),
            (("active", "pressed", "focus"), "#254663"),
            (("active", "pressed", "focus", "disabled"), self.colors["panel"]),
        )
        for states, expected in cases:
            with self.subTest(states=states):
                background = self.style.lookup(name, "background", states)
                self.assertEqual(background, expected)
                self.assertGreaterEqual(
                    _contrast(self.style.lookup(name, "foreground", states), background), 4.5,
                )
        self.assert_border(name, ("active",), self.colors["accent"])
        self.assert_border(name, ("active", "focus"), self.colors["text"])
        disabled_focus = ("disabled", "active", "pressed", "focus")
        self.assert_border(name, disabled_focus, self.colors["border"])
        self.assertEqual(self.style.lookup(name, "focuscolor", disabled_focus), self.colors["border"])

    def test_field_edges_follow_readonly_focus_and_disabled_precedence(self):
        for name in ("TEntry", "Readonly.TEntry", "TCombobox"):
            default_edge = "#6A7E87" if name == "Readonly.TEntry" else "#657982"
            cases = (
                ((), default_edge),
                (("readonly",), "#6A7E87"),
                (("focus",), self.colors["focus"]),
                (("readonly", "focus"), self.colors["focus"]),
                (("disabled", "readonly", "focus"), self.colors["border"]),
            )
            for states, edge in cases:
                with self.subTest(style=name, states=states):
                    self.assert_border(name, states, edge)
                    fill = self.style.lookup(name, "fieldbackground", states)
                    ink = self.style.lookup(name, "foreground", states)
                    self.assertGreaterEqual(_contrast(ink, fill), 4.5)
                    if "disabled" in states:
                        self.assertEqual(fill, self.colors["panel"])
                    else:
                        for adjacent in (fill, self.colors["panel"], self.colors["raised"]):
                            self.assertGreaterEqual(_contrast(edge, adjacent), 3.0)

    def test_sensitive_button_retains_dark_ink_and_focus_line_during_press(self):
        name = "Sensitive.TButton"
        pressed = ("active", "pressed", "focus")
        disabled = (*pressed, "disabled")
        for states, expected_fill in (
            ((), self.colors["danger"]),
            (("active",), self.colors["danger_active"]),
            (pressed, "#F39890"),
            (disabled, self.colors["panel"]),
        ):
            with self.subTest(states=states):
                fill = self.style.lookup(name, "background", states)
                ink = self.style.lookup(name, "foreground", states)
                self.assertEqual(fill, expected_fill)
                self.assertEqual(
                    ink, self.colors["disabled" if "disabled" in states else "danger_ink"],
                )
                self.assertGreaterEqual(_contrast(ink, fill), 4.5)
        self.assertEqual(self.style.lookup(name, "focuscolor", pressed), self.colors["danger_ink"])
        self.assert_border(name, pressed, self.colors["text"])
        self.assert_border(name, disabled, self.colors["border"])


class DesktopThemeScaleTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode01
    def test_refresh_updates_only_pixel_options_after_the_root_has_been_themed(self):
        root = Mock()
        root.winfo_fpixels.return_value = 120
        style = _StyleRecorder()
        cases = (
            (1.25, (15, 10), (10, 8), (15, 9), 38),
            (1.5, (18, 12), (12, 9), (18, 10), 45),
            (2.0, (24, 16), (16, 12), (24, 14), 60),
            (1.0, (12, 8), (8, 6), (12, 7), 30),
        )

        with (
            patch.object(desktop_theme.ttk, "Style", return_value=style) as make_style,
            patch.object(desktop_theme.tkfont, "families", return_value=("Noto Sans CJK TC",)) as families,
            patch.object(style, "configure", wraps=style.configure) as configure,
            patch.object(style, "theme_use", wraps=style.theme_use) as theme_use,
        ):
            desktop_theme.refresh_desktop_theme_scale(root, 1.25)
            make_style.assert_not_called()
            desktop_theme.apply_desktop_theme(root, "zh-HK")
            configure.reset_mock()
            make_style.reset_mock()
            desktop_theme.refresh_desktop_theme_scale(Mock(), 2.0)
            make_style.assert_not_called()

            for scale, button, field, tab, row_height in cases:
                with self.subTest(scale=scale):
                    root.winfo_fpixels.return_value = 96 * scale
                    desktop_theme.refresh_desktop_theme_scale(root, scale)
                    self.assertEqual(style.lookup("TButton", "padding"), button)
                    self.assertEqual(style.lookup("SelectedNav.TButton", "padding"), button)
                    for name in ("TEntry", "Readonly.TEntry", "TCombobox", "Workspace.Treeview.Heading"):
                        self.assertEqual(style.lookup(name, "padding"), field)
                    self.assertEqual(style.lookup("TNotebook.Tab", "padding"), tab)
                    self.assertEqual(style.lookup("Treeview", "rowheight"), row_height)
                    self.assertEqual(style.lookup("Workspace.Treeview", "rowheight"), row_height)
                    self.assertEqual(style.lookup(".", "font"), ("Noto Sans CJK TC", 11))
                    count = 0 if scale == 1.25 else 8
                    self.assertEqual(configure.call_count, count)
                    configure.reset_mock()
                    desktop_theme.refresh_desktop_theme_scale(root, scale)
                    configure.assert_not_called()

            theme_use.assert_called_once_with("clam")
            families.assert_called_once_with(root)
            self.assertEqual(make_style.call_count, 3)
            desktop_theme.refresh_desktop_theme_scale(root, 1.001)
            configure.assert_not_called()
            self.assertEqual(make_style.call_count, 3)

            # A scale change can alter rows without changing the rounded padding.
            desktop_theme.refresh_desktop_theme_scale(root, 1.02)
            self.assertEqual(
                [(entry.args, entry.kwargs) for entry in configure.call_args_list],
                [(("Treeview",), {"rowheight": 31}), (("Workspace.Treeview",), {"rowheight": 31})],
            )

            root.winfo_fpixels.return_value = 192
            desktop_theme.apply_desktop_theme(root, "zh-HK")
            configure.reset_mock()
            make_style.reset_mock()
            desktop_theme.refresh_desktop_theme_scale(root, 2.0)
            configure.assert_not_called()
            make_style.assert_not_called()

    def test_reentrant_configure_does_not_apply_geometry_twice(self):
        root = Mock()
        root.winfo_fpixels.return_value = 120
        style = _StyleRecorder()
        write_style = style.configure

        def configure_and_reenter(name, **values):
            write_style(name, **values)
            desktop_theme.refresh_desktop_theme_scale(root, 2.0)

        with (
            patch.object(desktop_theme.ttk, "Style", return_value=style) as make_style,
            patch.object(desktop_theme.tkfont, "families", return_value=("DejaVu Sans",)),
        ):
            desktop_theme.apply_desktop_theme(root)
            root.winfo_fpixels.return_value = 192
            make_style.reset_mock()
            with patch.object(style, "configure", side_effect=configure_and_reenter) as configure:
                desktop_theme.refresh_desktop_theme_scale(root, 2.0)
                self.assertEqual(configure.call_count, 8)
            make_style.assert_called_once_with(root)
            self.assertEqual(style.lookup("TButton", "padding"), (24, 16))
            self.assertEqual(style.lookup("Treeview", "rowheight"), 60)


# OpenAI-Codex_SourceCode02: verify font selection without creating a Tk root.
class DesktopThemeFontTests(unittest.TestCase):
    def test_each_application_enumerates_families_once_and_refreshes_the_snapshot(self):
        style = _StyleRecorder()
        root = Mock()
        other_root = Mock()
        fallback = Mock()
        fallback.actual.return_value = "Tk Default Family"
        regional_families = ("Noto Sans CJK TC", "noto sans CJK hk", "Noto Sans HK", "Courier New")
        cases = (
            (root, "zh-HK", 96.0, regional_families, "noto sans CJK hk", "Courier New", (12, 8)),
            (root, "zh-TW", 96.0, regional_families, "Noto Sans CJK TC", "Courier New", (12, 8)),
            (
                root, "zh-HK", 96.0,
                ("Courier New", "Noto Sans CJK TC", "microsoft jhenghei ui",
                 "Noto Sans CJK SC", "MICROSOFT JhengHei UI", "cascadia mono"),
                "MICROSOFT JhengHei UI", "Cascadia Mono", (12, 8),
            ),
            (
                root, "zh-TW", 96.0,
                ("Noto Sans TC", "noto sans CJK TC", "courier new"),
                "noto sans CJK TC", "Courier New", (12, 8),
            ),
            (
                root, "zh-CN", 144.0,
                ("Noto Sans CJK SC", "Microsoft JhengHei UI", "microsoft YaHei UI",
                 "DejaVu Sans Mono", "consolas"),
                "microsoft YaHei UI", "Consolas", (18, 12),
            ),
            (
                other_root, "en-GB", 144.0, ("Unrelated Family",),
                "Tk Default Family", "TkFixedFont", (18, 12),
            ),
        )
        with (
            patch.object(desktop_theme.ttk, "Style", return_value=style),
            patch.object(desktop_theme.tkfont, "families") as families,
            patch.object(desktop_theme.tkfont, "nametofont", return_value=fallback) as named_font,
        ):
            for window, locale, dpi, installed, body, mono, padding in cases:
                with self.subTest(locale=locale, dpi=dpi):
                    families.reset_mock()
                    families.return_value = installed
                    window.winfo_fpixels.return_value = dpi
                    resources = desktop_theme.apply_desktop_theme(window, locale)
                    families.assert_called_once_with(window)
                    self.assertEqual(resources["family"], body)
                    self.assertEqual(style.lookup(".", "font"), (body, 11))
                    self.assertEqual(style.lookup("Code.TLabel", "font"), (mono, 10))
                    self.assertEqual(style.lookup("TButton", "padding"), padding)
            named_font.assert_called_once_with("TkDefaultFont", root=other_root)
            fallback.actual.assert_called_once_with("family")

    def test_regional_family_order_uses_only_installed_families(self):
        root = Mock()
        common = ("Arial", "Noto Sans", "Noto Sans CJK SC", "Noto Sans CJK TC",
                  "Microsoft JhengHei UI", "Microsoft YaHei UI")
        with_hk = common + ("nOtO SaNs HK", "Noto Sans CJK HK")
        cases = (
            ("ZH_hK", with_hk, "Noto Sans CJK HK"),
            ("zh-hk", common + ("nOtO SaNs HK",), "nOtO SaNs HK"),
            ("zh_HK", common, "Microsoft JhengHei UI"),
            ("zh-HK", ("Arial", "Noto Sans TC", "Noto Sans CJK TC"), "Noto Sans CJK TC"),
            ("zh-HK", ("Arial", "Noto Sans"), "Noto Sans"),
            ("zh-TW", with_hk, "Microsoft JhengHei UI"),
            ("zh-CN", with_hk, "Microsoft YaHei UI"),
            ("en-US", with_hk, "Noto Sans"),
            ("en-GB", with_hk, "Noto Sans"),
        )
        for locale, installed, expected in cases:
            with (
                self.subTest(locale=locale, installed=installed),
                patch.object(desktop_theme.tkfont, "families", return_value=installed) as families,
                patch.object(desktop_theme.tkfont, "nametofont") as named_font,
            ):
                self.assertEqual(desktop_theme.font_family_for_locale(root, locale), expected)
                families.assert_called_once_with(root)
                named_font.assert_not_called()

    def test_empty_family_list_uses_tk_default_in_all_display_languages(self):
        root = Mock()
        fallback = Mock()
        fallback.actual.return_value = "Default With Original Case"
        for locale in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with (
                self.subTest(locale=locale),
                patch.object(desktop_theme.tkfont, "families", return_value=()) as families,
                patch.object(desktop_theme.tkfont, "nametofont", return_value=fallback) as named_font,
            ):
                fallback.actual.reset_mock()
                self.assertEqual(desktop_theme.font_family_for_locale(root, locale), "Default With Original Case")
                families.assert_called_once_with(root)
                named_font.assert_called_once_with("TkDefaultFont", root=root)
                fallback.actual.assert_called_once_with("family")

    def test_standalone_family_lookup_retains_default_order_and_tk_fallback(self):
        root = Mock()
        fallback = Mock()
        fallback.actual.return_value = "Default With Original Case"
        with (
            patch.object(desktop_theme.tkfont, "families", side_effect=[("Arial", "noto sans"), ()]) as families,
            patch.object(desktop_theme.tkfont, "nametofont", return_value=fallback) as named_font,
        ):
            self.assertEqual(desktop_theme.font_family_for_locale(root), "noto sans")
            families.assert_called_once_with(root)
            named_font.assert_not_called()

            families.reset_mock()
            self.assertEqual(desktop_theme.font_family_for_locale(root, "zh_Hans"), "Default With Original Case")
            families.assert_called_once_with(root)
            named_font.assert_called_once_with("TkDefaultFont", root=root)
            fallback.actual.assert_called_once_with("family")


if __name__ == "__main__":
    unittest.main()


# OpenAI-Codex_SourceCode04
