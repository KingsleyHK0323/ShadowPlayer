"""Shared desktop design tokens and ttk styles for ShadowPlayer.

The caller owns navigation, consent, and confirmation behavior. These resources
only describe presentation. Fonts use Tk point sizes and spacing follows Tk's
reported display scale.
"""

from types import MappingProxyType
from tkinter import font as tkfont
from tkinter import ttk


COLORS = MappingProxyType({
    "background": "#101519",
    "panel": "#171E23",
    "raised": "#202A30",
    "field": "#12191D",
    "border": "#44535B",
    "text": "#F4F8FA",
    "muted": "#B7C5CB",
    "disabled": "#829198",
    "accent": "#93F1F7",
    "accent_active": "#B6F8FB",
    "accent_pressed": "#67CDD5",
    "accent_ink": "#10272B",
    "focus": "#93F1F7",
    "selection": "#315778",
    "selection_active": "#3C6689",
    "selection_pressed": "#254663",
    "danger": "#FFB4AB",
    "danger_active": "#FFD0CA",
    "danger_pressed": "#F39890",
    "danger_ink": "#381713",
    "readonly": "#26343C",
    "field_border": "#657982",
    "readonly_border": "#6A7E87",
    "warning": "#FFCE8D",
    "success": "#94F8BF",
})

# The ratio guides major regions. Containers should still reflow at narrow sizes.
LAYOUT = MappingProxyType({
    "primary_weight": 0.618,
    "secondary_weight": 0.382,
    "space": (4, 8, 12, 16, 24, 32),
    "radius_note": "Native ttk elements determine corner shape.",
})

FONT_POINTS = MappingProxyType({
    "body": 11,
    "small": 10,
    "section": 12,
    "title": 18,
    "mono": 10,
})

FONT_FAMILIES = MappingProxyType({
    "default": ("Segoe UI", "Noto Sans", "DejaVu Sans", "Arial"),
    "zh-HK": ("Noto Sans CJK HK", "Noto Sans HK"),
    "zh-Hant": ("Microsoft JhengHei UI", "Noto Sans CJK TC", "Noto Sans TC", "Microsoft JhengHei"),
    "zh-Hans": ("Microsoft YaHei UI", "Noto Sans CJK SC", "Noto Sans SC", "Microsoft YaHei"),
    "ja": ("Yu Gothic UI", "Noto Sans CJK JP", "Noto Sans JP", "Meiryo"),
    "ko": ("Malgun Gothic", "Noto Sans CJK KR", "Noto Sans KR"),
    "ar": ("Segoe UI", "Noto Sans Arabic", "DejaVu Sans"),
})

STYLE_NAMES = (
    "App.TFrame", "Shell.TFrame", "Panel.TFrame", "Raised.TFrame",
    "TLabel", "Muted.TLabel", "Section.TLabel", "Title.TLabel", "ContentHeading.Title.TLabel",
    "Status.TLabel", "Warning.TLabel", "Success.TLabel", "Code.TLabel",
    "TButton", "Primary.TButton", "Accent.TButton", "SelectedNav.TButton", "Sensitive.TButton",
    "TEntry", "Readonly.TEntry", "TCombobox", "TCheckbutton",
    "TRadiobutton", "TNotebook", "TNotebook.Tab",
    "Treeview", "Workspace.Treeview", "Workspace.Treeview.Heading",
)


# OpenAI-Codex_SourceCode02: share one installed-family snapshot within each theme application.
def _available_font_families(root):
    return {name.casefold(): name for name in tkfont.families(root)}


def _select_font_family(root, locale, available):
    tag = str(locale or "en").replace("_", "-").lower()
    key = "zh-Hant" if tag in ("zh-hant", "zh-tw", "zh-hk", "zh-mo") else (
        "zh-Hans" if tag in ("zh", "zh-hans", "zh-cn", "zh-sg") else tag.split("-")[0]
    )
    # OpenAI-Codex_SourceCode04: Prefer installed Hong Kong families before the Traditional Chinese fallback.
    regional = FONT_FAMILIES["zh-HK"] if tag == "zh-hk" else ()
    for name in regional + FONT_FAMILIES.get(key, ()) + FONT_FAMILIES["default"]:
        if name.casefold() in available:
            return available[name.casefold()]
    return tkfont.nametofont("TkDefaultFont", root=root).actual("family")


def font_family_for_locale(root, locale="en"):
    """Choose an installed family, falling back to Tk's default family."""
    return _select_font_family(root, locale, _available_font_families(root))


_THEME_PIXEL_OPTIONS_ATTR = "_shadowplayer_theme_pixel_options"
_REFRESHING_PIXELS = object()


def _theme_pixel_options(scale):
    small, tab, medium, large, row_height = (
        max(1, round(value * scale)) for value in (6, 7, 8, 12, 30)
    )
    field_padding = (medium, small)
    return {
        "TButton": {"padding": (large, medium)},
        "TEntry": {"padding": field_padding},
        "Readonly.TEntry": {"padding": field_padding},
        "TCombobox": {"padding": field_padding},
        "TNotebook.Tab": {"padding": (large, tab)},
        "Treeview": {"rowheight": row_height},
        "Workspace.Treeview": {"rowheight": row_height},
        "Workspace.Treeview.Heading": {"padding": field_padding},
    }


# OpenAI-Codex_SourceCode01: only refresh pixel options on an already themed root.
def refresh_desktop_theme_scale(root, scale):
    """Follow Tk's reported scale without reselecting the theme or fonts."""
    root_state = vars(root)
    previous = root_state.get(_THEME_PIXEL_OPTIONS_ATTR)
    if previous is None or previous is _REFRESHING_PIXELS:
        return
    options = _theme_pixel_options(scale)
    if options == previous:
        return

    root_state[_THEME_PIXEL_OPTIONS_ATTR] = _REFRESHING_PIXELS
    applied = {}
    try:
        style = ttk.Style(root)
        for name, values in options.items():
            if values != previous.get(name):
                style.configure(name, **values)
        applied = options
    finally:
        # If a style write raised, let the next Configure refresh every pixel option.
        root_state[_THEME_PIXEL_OPTIONS_ATTR] = applied


def apply_desktop_theme(root, locale="en"):
    """Apply the shared ttk appearance and return its public design resources."""
    style = ttk.Style(root)
    if "clam" in style.theme_names():
        style.theme_use("clam")
    c = COLORS
    available = _available_font_families(root)
    family = _select_font_family(root, locale, available)
    body = (family, FONT_POINTS["body"])
    small = (family, FONT_POINTS["small"])
    section = (family, FONT_POINTS["section"], "bold")
    title = (family, FONT_POINTS["title"], "bold")
    mono_family = next(
        (name for name in ("Cascadia Mono", "Consolas", "DejaVu Sans Mono", "Courier New")
         if name.casefold() in available),
        "TkFixedFont",
    )
    scale = max(0.75, root.winfo_fpixels("1i") / 96.0)
    pixel_options = _theme_pixel_options(scale)

    root.configure(background=c["background"])
    style.configure(".", background=c["background"], foreground=c["text"], font=body)
    for name, color in (("App.TFrame", "background"), ("Shell.TFrame", "background"),
                        ("Panel.TFrame", "panel"), ("Raised.TFrame", "raised")):
        style.configure(name, background=c[color])
    style.configure("TLabel", background=c["background"], foreground=c["text"], font=body)
    for name, color, font in (
        ("Muted.TLabel", "muted", small), ("Section.TLabel", "text", section),
        ("Title.TLabel", "text", title), ("Status.TLabel", "accent", small),
        ("Warning.TLabel", "warning", small), ("Success.TLabel", "success", small),
        ("Code.TLabel", "muted", (mono_family, FONT_POINTS["mono"])),
    ):
        style.configure(name, background=c["panel"], foreground=c[color], font=font)

    # OpenAI-Codex_SourceCode02: programmatic heading focus has a high-contrast outline.
    style.configure("ContentHeading.Title.TLabel", borderwidth=2, padding=(2, 0), relief="flat")
    style.map("ContentHeading.Title.TLabel",
              relief=[("focus", "solid")],
              background=[("focus", c["focus"])],
              foreground=[("focus", c["background"])],
              bordercolor=[("focus", c["focus"])])

    style.configure("TButton", background=c["raised"], foreground=c["text"],
                    bordercolor=c["border"], lightcolor=c["border"], darkcolor=c["border"],
                    focuscolor=c["focus"], font=body, **pixel_options["TButton"])
    style.map("TButton",
              background=[("disabled", c["panel"]), ("pressed", c["selection"]),
                          ("active", c["readonly"])],
              foreground=[("disabled", c["disabled"])],
              bordercolor=[("focus", c["focus"])],
              lightcolor=[("focus", c["focus"])], darkcolor=[("focus", c["focus"])])
    border_states = [("disabled", c["border"]), ("focus", c["text"])]
    for name, base, active, pressed, ink in (
        ("Primary.TButton", "accent", "accent_active", "accent_pressed", "accent_ink"),
        ("Accent.TButton", "accent", "accent_active", "accent_pressed", "accent_ink"),
        ("Sensitive.TButton", "danger", "danger_active", "danger_pressed", "danger_ink"),
    ):
        style.configure(name, background=c[base], foreground=c[ink],
                        bordercolor=c[base], focuscolor=c[ink], font=section)
        style.map(name, background=[("disabled", c["panel"]), ("pressed", c[pressed]),
                                    ("active", c[active])],
                  foreground=[("disabled", c["disabled"]), ("!disabled", c[ink])],
                  focuscolor=[("disabled", c["disabled"])],
                  bordercolor=border_states, lightcolor=border_states, darkcolor=border_states)

    # Navigation selection persists after focus moves. Use a separate focus
    # border so keyboard position remains visible on the selected page.
    style.configure("SelectedNav.TButton", background=c["selection"],
                    foreground=c["text"], bordercolor=c["accent"],
                    lightcolor=c["accent"], darkcolor=c["accent"],
                    focuscolor=c["text"], font=section)
    nav_border_states = [
        ("disabled", c["border"]), ("focus", c["text"]), ("!focus", c["accent"]),
    ]
    style.map("SelectedNav.TButton",
              background=[("disabled", c["panel"]), ("pressed", c["selection_pressed"]),
                          ("active", c["selection_active"])],
              foreground=[("disabled", c["disabled"]), ("!disabled", c["text"])],
              focuscolor=[("disabled", c["border"])],
              bordercolor=nav_border_states, lightcolor=nav_border_states, darkcolor=nav_border_states)

    # The readonly fill needs a lighter resting border to keep 3:1 contrast.
    field_border_states = [
        ("disabled", c["border"]), ("focus", c["focus"]), ("readonly", c["readonly_border"]),
    ]
    for name in ("TEntry", "Readonly.TEntry", "TCombobox"):
        readonly_style = name == "Readonly.TEntry"
        fill = c["readonly"] if readonly_style else c["field"]
        edge = c["readonly_border"] if readonly_style else c["field_border"]
        style.configure(name, fieldbackground=fill, background=c["raised"],
                        foreground=c["text"], bordercolor=edge, lightcolor=edge, darkcolor=edge,
                        insertcolor=c["text"], **pixel_options[name])
        style.map(name, fieldbackground=[("disabled", c["panel"]), ("readonly", c["readonly"])],
                  foreground=[("disabled", c["disabled"]), ("readonly", c["text"])],
                  bordercolor=field_border_states, lightcolor=field_border_states,
                  darkcolor=field_border_states)
    for name in ("TCheckbutton", "TRadiobutton"):
        style.configure(name, background=c["panel"], foreground=c["text"], focuscolor=c["focus"])
        style.map(name, foreground=[("disabled", c["disabled"])],
                  background=[("active", c["raised"])])
    style.configure("TNotebook", background=c["background"], bordercolor=c["border"])
    style.configure("TNotebook.Tab", background=c["panel"], foreground=c["muted"],
                    focuscolor=c["focus"], **pixel_options["TNotebook.Tab"])
    style.map("TNotebook.Tab", background=[("selected", c["raised"]), ("active", c["readonly"])],
              foreground=[("selected", c["text"])])
    for name in ("Treeview", "Workspace.Treeview"):
        style.configure(name, background=c["field"], fieldbackground=c["field"],
                        foreground=c["text"], bordercolor=c["border"], **pixel_options[name])
        style.map(name, background=[("selected", c["selection"])],
                  foreground=[("selected", c["text"])], bordercolor=[("focus", c["focus"])])
    style.configure("Workspace.Treeview.Heading", background=c["raised"], foreground=c["text"],
                    font=section, **pixel_options["Workspace.Treeview.Heading"])
    vars(root)[_THEME_PIXEL_OPTIONS_ATTR] = pixel_options
    return MappingProxyType({"colors": COLORS, "layout": LAYOUT, "fonts": FONT_POINTS,
                             "family": family, "styles": STYLE_NAMES})


# OpenAI-Codex_VS-Designer01
# OpenAI-Codex_SourceCode05
# OpenAI-Codex_SourceCode04
