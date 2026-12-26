"""Keyboard-operable Tk dialogs for the desktop app notice and About view.

OpenAI-Codex
"""

# Signature: OpenAI-Codex_AppLinux

from __future__ import annotations

from datetime import datetime

from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app import display_language_ui as language_ui

try:
    from shadowplayer_worker.privacy.privacy_notice import (
        DEPENDENCY_LINKS, LEGAL_LINKS, PRODUCT_VERSION_LABEL,
        NOTICE_LAST_UPDATED, NOTICE_VERSION, build_identity_label,
        build_disclosure_text,
        notice_dialog_geometry, scaled_font_size,
    )
except ImportError:
    from shadowplayer_worker.privacy.privacy_notice import (
        DEPENDENCY_LINKS, LEGAL_LINKS, PRODUCT_VERSION_LABEL,
        NOTICE_LAST_UPDATED, NOTICE_VERSION, build_identity_label,
        build_disclosure_text,
        notice_dialog_geometry, scaled_font_size,
    )


_DISPLAY_LANGUAGE_CODES = ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")


def _localized_template(template, code, *values):
    return language.text(template, code).format(*values)


def _localized_disclosure_text(current_year, code=None):
    selected_code = language.current() if code is None else code
    source = build_disclosure_text(current_year)
    rendered = []
    identity = build_identity_label()
    for line in source.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        ending = line[len(content):]
        if content.startswith("Notice version: "):
            translated = _localized_template(
                "Notice version: {0} · Last updated: {1}",
                selected_code,
                NOTICE_VERSION,
                NOTICE_LAST_UPDATED,
            )
        elif content.startswith("Build: "):
            translated = _localized_template("Build: {0}", selected_code, identity)
        elif content.startswith(f"© {current_year} Kingsley."):
            template = content.replace(
                f"© {current_year} Kingsley.", "© {0} Kingsley.", 1,
            )
            translated = _localized_template(template, selected_code, current_year)
        else:
            translated = language.text(content, selected_code)
        rendered.append(translated + ending)
    return "".join(rendered)


def _install_language_ui(window):
    if getattr(window, "tk", None) is None:
        return None
    return language_ui.install(window)


def _geometry(window, tk, width, height):
    fitted_width, fitted_height, x, y = notice_dialog_geometry(width, height)
    window.geometry(f"{fitted_width}x{fitted_height}+{x}+{y}")
    window.minsize(min(640, fitted_width), min(500, fitted_height))
    window.resizable(True, True)


def _register_startup_window(tk, window):
    register_window = getattr(tk, "register_tk_window", None)
    if not callable(register_window):
        return True
    try:
        title = window.title()
        if type(title) is not str or not title:
            return False
        return register_window(window, title) is True
    except Exception:
        return False


def _text_area(parent, tk, ttk, text, font, *, label="Scrollable disclosure"):
    group = ttk.LabelFrame(parent, text=label, padding=6)
    group.grid(row=1, column=0, sticky="nsew", padx=12, pady=6)
    group.rowconfigure(0, weight=1)
    group.columnconfigure(0, weight=1)
    reader = tk.Text(
        group, wrap="word", font=font, padx=8, pady=8, takefocus=True,
        background="#111516", foreground="#E3ECEE", insertbackground="#FFFFFF",
        selectbackground="#315778", relief="flat", borderwidth=0,
    )
    scrollbar = ttk.Scrollbar(group, orient="vertical", command=reader.yview)
    reader.configure(yscrollcommand=scrollbar.set)
    reader.grid(row=0, column=0, sticky="nsew")
    scrollbar.grid(row=0, column=1, sticky="ns")
    reader.insert("1.0", text)
    reader.configure(state="disabled")

    def focus_next(_event=None):
        reader.tk_focusNext().focus_set()
        return "break"

    def focus_previous(_event=None):
        reader.tk_focusPrev().focus_set()
        return "break"

    reader.bind("<Tab>", focus_next)
    reader.bind("<Shift-Tab>", focus_previous)
    return reader


def _font_controls(parent, ttk, font, base_size, scale_state):
    controls = ttk.Frame(parent)
    ttk.Label(controls, text="Text size:").pack(side="left", padx=(0, 4))

    def adjust(delta):
        minimum_step = -((base_size - 9) // 2)
        maximum_step = (26 - base_size + 1) // 2
        scale_state[0] = max(minimum_step, min(maximum_step, scale_state[0] + delta))
        font.configure(size=scaled_font_size(base_size, scale_state[0]))

    ttk.Button(controls, text="A−", takefocus=True,
               command=lambda: adjust(-1)).pack(side="left", padx=2)
    ttk.Button(controls, text="A+", takefocus=True,
               command=lambda: adjust(1)).pack(side="left", padx=2)
    return controls


def _add_links(parent, ttk, link_open):
    links = ttk.Frame(parent)
    links.grid(row=2, column=0, sticky="ew", padx=12, pady=(2, 6))
    for index, (label, url) in enumerate((*LEGAL_LINKS, *DEPENDENCY_LINKS)):
        button = ttk.Button(links, text=label, takefocus=True,
                            command=lambda address=url: link_open(address))
        button.grid(row=index // 3, column=index % 3, sticky="ew", padx=3, pady=2)
    for column in range(3):
        links.columnconfigure(column, weight=1)
    return links


def run_startup_notice(tk, ttk, link_open):
    """Show the first-run notice in its own window before the app shell exists."""
    from tkinter import font as tkfont

    result = {"accepted": False, "remember": False}
    window = tk.Tk()
    selected_code = language.current()
    window.title(_localized_template(
        "{0} — Terms, privacy and data use", selected_code, PRODUCT_VERSION_LABEL,
    ))
    _geometry(window, tk, window.winfo_screenwidth(), window.winfo_screenheight())
    if not _register_startup_window(tk, window):
        try:
            window.withdraw()
        except Exception:
            pass
        try:
            window.destroy()
        except Exception:
            pass
        return False, False
    language_controller = _install_language_ui(window)
    window.configure(background="#0D0D0D")
    window.columnconfigure(0, weight=1)
    window.rowconfigure(1, weight=1)
    header = ttk.Frame(window, padding=(12, 10, 12, 4))
    header.grid(row=0, column=0, sticky="ew")
    header.columnconfigure(0, weight=1)
    ttk.Label(header, text=PRODUCT_VERSION_LABEL,
              font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w")
    version_label = ttk.Label(
        header,
        text=_localized_template(
            "Notice version {0} · Last updated {1} · {2}",
            selected_code,
            NOTICE_VERSION,
            NOTICE_LAST_UPDATED,
            build_identity_label(),
        ),
        wraplength=900, justify="left",
    )
    version_label.grid(row=1, column=0, sticky="w", pady=(4, 0))
    base_size = 11
    scale_state = [0]
    reader_font = tkfont.Font(window, family="Segoe UI", size=base_size)
    controls = _font_controls(header, ttk, reader_font, base_size, scale_state)
    controls.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
    reader = _text_area(
        window, tk, ttk, _localized_disclosure_text(datetime.now().year, selected_code), reader_font,
        label="Offline notice — scroll to read",
    )
    _add_links(window, ttk, link_open)

    consent = tk.BooleanVar(master=window, value=False)
    remember = tk.BooleanVar(master=window, value=False)
    choices = ttk.Frame(window, padding=(12, 0, 12, 4))
    choices.grid(row=3, column=0, sticky="ew")
    combobox_factory = getattr(ttk, "Combobox", None)
    if combobox_factory is not None:
        language_row = ttk.Frame(choices)
        language_row.pack(anchor="w", fill="x", pady=(2, 2))
        ttk.Label(language_row, text="Display language").pack(side="left", padx=(0, 6))
        language_names = tuple(language.LANGUAGE_NAMES[code] for code in _DISPLAY_LANGUAGE_CODES)
        code_by_name = dict(zip(language_names, _DISPLAY_LANGUAGE_CODES))
        language_selector = combobox_factory(
            language_row,
            name="display_language",
            state="readonly",
            values=language_names,
            width=28,
        )
        language_selector.pack(side="left", padx=(0, 8))
        if selected_code in _DISPLAY_LANGUAGE_CODES:
            language_selector.current(_DISPLAY_LANGUAGE_CODES.index(selected_code))
        language_note = ttk.Label(
            choices,
            text=language.text(
                "To remember this language, enable preference storage in Settings and select Save. "
                "Otherwise, it applies only to this session.",
                selected_code,
            ),
            wraplength=900,
            justify="left",
        )
        language_note.pack(anchor="w", pady=(0, 4))

        def change_display_language(_event=None):
            nonlocal selected_code
            code = code_by_name.get(language_selector.get())
            if code is None:
                return "break"
            language.select(code)
            selected_code = code
            if language_controller is not None:
                language_controller.refresh()
            language_note.configure(text=language.text(
                "To remember this language, enable preference storage in Settings and select Save. "
                "Otherwise, it applies only to this session.",
                selected_code,
            ))
            window.title(_localized_template(
                "{0} — Terms, privacy and data use", selected_code, PRODUCT_VERSION_LABEL,
            ))
            version_label.configure(text=_localized_template(
                "Notice version {0} · Last updated {1} · {2}",
                selected_code,
                NOTICE_VERSION,
                NOTICE_LAST_UPDATED,
                build_identity_label(),
            ))
            reader.configure(state="normal")
            reader.delete("1.0", "end")
            reader.insert("1.0", _localized_disclosure_text(datetime.now().year, selected_code))
            reader.configure(state="disabled")
            return "break"

        language_selector.bind("<<ComboboxSelected>>", change_display_language)

    agree = ttk.Checkbutton(
        choices, text="I have read and agree to the linked terms and privacy notice",
        variable=consent, takefocus=True,
    )
    agree.pack(anchor="w", pady=(2, 3))
    ttk.Checkbutton(
        choices, text="Remember this decision on this device",
        variable=remember, takefocus=True,
    ).pack(anchor="w", pady=(0, 4))

    actions = ttk.Frame(window, padding=(12, 4, 12, 12))
    actions.grid(row=4, column=0, sticky="ew")
    actions.columnconfigure(0, weight=1)
    actions.columnconfigure(1, weight=1)
    continue_button = ttk.Button(actions, text="Continue", takefocus=True,
                                 state="disabled")
    cancel_button = ttk.Button(actions, text="Cancel", takefocus=True)
    continue_button.grid(row=0, column=0, sticky="ew", padx=(0, 4))
    cancel_button.grid(row=0, column=1, sticky="ew", padx=(4, 0))

    def cancel(_event=None):
        result["accepted"] = False
        result["remember"] = False
        window.destroy()
        return "break"

    def accept():
        if not consent.get():
            return
        result["accepted"] = True
        result["remember"] = bool(remember.get())
        window.destroy()

    def update_continue(*_args):
        continue_button.configure(state="normal" if consent.get() else "disabled")

    consent.trace_add("write", update_continue)
    continue_button.configure(command=accept)
    cancel_button.configure(command=cancel)
    window.protocol("WM_DELETE_WINDOW", cancel)
    window.bind("<Escape>", cancel)
    window.after(0, reader.focus_set)
    window.mainloop()
    return result["accepted"], result["remember"]


def open_about_dialog(parent, tk, ttk, link_open, revoke_callback):
    """Open a resizable, scrollable About view with explicit local-decision reset."""
    from tkinter import font as tkfont

    dialog = tk.Toplevel(parent)
    language_controller = _install_language_ui(dialog)
    if language_controller is not None:
        dialog._display_language_controller = language_controller
    selected_code = language.current()
    dialog.title(_localized_template(
        "{0} — About, license and privacy", selected_code, PRODUCT_VERSION_LABEL,
    ))
    dialog.transient(parent)
    _geometry(dialog, tk, dialog.winfo_screenwidth(), dialog.winfo_screenheight())
    dialog.configure(background="#0D0D0D")
    dialog.columnconfigure(0, weight=1)
    dialog.rowconfigure(1, weight=1)
    header = ttk.Frame(dialog, padding=(12, 10, 12, 4))
    header.grid(row=0, column=0, sticky="ew")
    header.columnconfigure(0, weight=1)
    ttk.Label(header, text="About, license and privacy",
              font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w")
    ttk.Label(
        header,
        text=_localized_template(
            "{0} · Notice version {1} · Last updated {2} · {3}",
            selected_code,
            PRODUCT_VERSION_LABEL,
            NOTICE_VERSION,
            NOTICE_LAST_UPDATED,
            build_identity_label(),
        ),
        wraplength=720,
        justify="left",
    ).grid(row=1, column=0, sticky="w", pady=(3, 0))
    base_size = 11
    reader_font = tkfont.Font(dialog, family="Segoe UI", size=base_size)
    controls = _font_controls(header, ttk, reader_font, base_size, [0])
    controls.grid(row=0, column=1, rowspan=2, sticky="e", padx=(8, 0))
    reader = _text_area(
        dialog, tk, ttk, _localized_disclosure_text(datetime.now().year, selected_code), reader_font,
        label="About and local data practices — scroll to read",
    )
    _add_links(dialog, ttk, link_open)
    actions = ttk.Frame(dialog, padding=(12, 4, 12, 12))
    actions.grid(row=3, column=0, sticky="ew")
    ttk.Button(actions, text="Withdraw notice acceptance and close app",
               takefocus=True, command=revoke_callback).pack(side="left")
    ttk.Button(actions, text="Close", takefocus=True,
               command=dialog.destroy).pack(side="right")
    dialog.bind("<Escape>", lambda _event: dialog.destroy())
    dialog.after(0, reader.focus_set)
    return dialog


def build_settings_data_summary(current_year: int) -> str:
    """Return settings text with current copyright year and local retention facts."""
    selected_code = language.current()
    body = _localized_disclosure_text(current_year, selected_code)
    return "\n\n".join((
        language.text("Home panel selection is session-only unless you separately enable preference storage.", selected_code),
        language.text(
            "With preference storage enabled, the file can store your selected home panel, "
            "the display language you save in Settings, and up to ten local ZIP paths, "
            "names, sample counts, and dates.",
            selected_code,
        ),
        _localized_template(
            "Notice acceptance is a separate decision. The app stores only notice version {0} when you explicitly choose to remember it.",
            selected_code,
            NOTICE_VERSION,
        ),
        language.text(
            "Use ‘Withdraw notice acceptance and close app’ in About to invalidate that version. This does not delete projects or modify preference settings.",
            selected_code,
        ),
        body,
    ))


# OpenAI-Codex
# Signature: OpenAI-Codex_LinuxCore
