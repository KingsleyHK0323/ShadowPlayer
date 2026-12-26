"""Non-GUI checks for localized notice and privacy text.

OpenAI-Codex
"""

from __future__ import annotations

import sys
import string
import unittest
from types import ModuleType
from unittest.mock import call, patch

from shadowplayer_worker.app import display_language, locale_notice, privacy_notice_ui


class FakeVariable:
    def __init__(self, value=False):
        self.value = value
        self.traces = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in self.traces:
            callback("", "", "write")

    def trace_add(self, _mode, callback):
        self.traces.append(callback)


class FakeWidget:
    def __init__(self, master=None, **options):
        self.master = master
        self.options = dict(options)
        self.text = options.get("text", "")
        self.bindings = {}
        self.protocols = {}
        self.destroyed = False
        self.content = ""
        self.children = []
        self.mapped = False
        if master is not None and hasattr(master, "children"):
            master.children.append(self)

    def grid(self, **_options):
        self.mapped = True

    def grid_remove(self):
        self.mapped = False

    def winfo_children(self):
        return self.children

    def pack(self, **_options):
        return None

    def configure(self, **options):
        self.options.update(options)
        if "text" in options:
            self.text = options["text"]

    config = configure

    def bind(self, event, callback, **_options):
        self.bindings[event] = callback

    def rowconfigure(self, *_args, **_options):
        return None

    def columnconfigure(self, *_args, **_options):
        return None

    def insert(self, _index, value):
        self.content += value

    def delete(self, *_args):
        self.content = ""

    def yview(self, *_args):
        return None

    def set(self, *_args):
        return None

    def focus_set(self):
        return None

    def tk_focusNext(self):
        return self

    def tk_focusPrev(self):
        return self

    def protocol(self, event, callback):
        self.protocols[event] = callback

    def after(self, _delay, callback):
        callback()

    def title(self, value):
        self.title_value = value

    def geometry(self, _value):
        return None

    def minsize(self, *_args):
        return None

    def resizable(self, *_args):
        return None

    def winfo_screenwidth(self):
        return 1600

    def winfo_screenheight(self):
        return 900

    def destroy(self):
        self.destroyed = True

    def mainloop(self):
        if self.mainloop_action is not None:
            self.mainloop_action(self)


class FakeCanvas(FakeWidget):
    def create_window(self, _x, _y, *, window, anchor):
        self.embedded_window = window
        return 1

    def itemconfigure(self, item, **options):
        if item != 1:
            raise ValueError("Unknown test canvas item")
        self.embedded_window.configure(**options)

    def bbox(self, _item):
        return (0, 0, 320, 600)


class FakeButton(FakeWidget):
    def invoke(self):
        if self.options.get("state") == "disabled":
            return None
        command = self.options.get("command")
        return command() if command is not None else None


class FakeCombobox(FakeWidget):
    def __init__(self, master=None, **options):
        super().__init__(master, **options)
        self.values = tuple(options.get("values", ()))
        self.value = ""

    def current(self, index):
        self.value = self.values[index]

    def get(self):
        return self.value

    def choose(self, value):
        if value not in self.values:
            raise ValueError("The test selected an unavailable language")
        self.value = value


class FakeTtk:
    def __init__(self):
        self.widgets = []

    def _widget(self, widget_type, *args, **options):
        factory = FakeButton if widget_type == "Button" else FakeWidget
        widget = factory(args[0] if args else None, **options)
        self.widgets.append(widget)
        return widget

    def Frame(self, *args, **options):
        return self._widget("Frame", *args, **options)

    def LabelFrame(self, *args, **options):
        return self._widget("LabelFrame", *args, **options)

    def Label(self, *args, **options):
        return self._widget("Label", *args, **options)

    def Button(self, *args, **options):
        return self._widget("Button", *args, **options)

    def Checkbutton(self, *args, **options):
        return self._widget("Checkbutton", *args, **options)

    def Scrollbar(self, *args, **options):
        return self._widget("Scrollbar", *args, **options)

    def Combobox(self, *args, **options):
        widget = FakeCombobox(args[0] if args else None, **options)
        self.widgets.append(widget)
        return widget


class FakeTk:
    def __init__(self, action):
        self.action = action
        self.variables = []
        self.text_widgets = []
        self.root = None

    def Tk(self):
        root = FakeWidget()
        root.children = []
        root.mainloop_action = self.action
        self.root = root
        return root

    def BooleanVar(self, master=None, value=False):
        variable = FakeVariable(value)
        self.variables.append(variable)
        return variable

    def Canvas(self, parent, **options):
        return FakeCanvas(parent, **options)

    def Text(self, *args, **options):
        widget = FakeWidget(args[0] if args else None, **options)
        self.text_widgets.append(widget)
        return widget


class FakeFont:
    def __init__(self, *_args, **options):
        self.options = dict(options)

    def configure(self, **options):
        self.options.update(options)


def fake_font_module():
    tkinter_module = ModuleType("tkinter")
    tkinter_module.__path__ = []
    font_module = ModuleType("tkinter.font")
    font_module.Font = FakeFont
    tkinter_module.font = font_module
    return patch.dict(
        sys.modules,
        {"tkinter": tkinter_module, "tkinter.font": font_module},
    )


class LanguageDisclosureTests(unittest.TestCase):
    def test_translation_entries_have_four_matching_positional_slots(self):
        codes = ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")
        self.assertEqual(tuple(display_language.LANGUAGE_NAMES), codes)
        formatter = string.Formatter()
        for key, values in locale_notice.MESSAGES.items():
            with self.subTest(key=key[:80]):
                self.assertIs(type(values), tuple)
                self.assertEqual(len(values), 4)
                expected = tuple(
                    field for _literal, field, _format, _conversion in formatter.parse(key)
                    if field is not None
                )
                self.assertEqual(expected, tuple(str(index) for index in range(len(expected))))
                for value in values:
                    actual = tuple(
                        field for _literal, field, _format, _conversion in formatter.parse(value)
                        if field is not None
                    )
                    self.assertEqual(actual, expected)

    def test_settings_summary_describes_saved_language_in_same_preference_file(self):
        previous = display_language.current()
        note_expected = {
            "en-GB": "To remember this language, enable preference storage in Settings and select Save. Otherwise, it applies only to this session.",
            "en-US": "To remember this language, enable preference storage in Settings and select Save. Otherwise, it applies only to this session.",
            "zh-HK": "如要記住此語言，請在設定中啟用偏好設定儲存並選擇「儲存」。否則，此語言只在本次工作階段生效。",
            "zh-TW": "如要記住此語言，請在設定中啟用偏好設定儲存並選擇「儲存」。否則，此語言只在本次工作階段生效。",
            "zh-CN": "如需记住此语言，请在设置中启用偏好设置存储并选择“保存”。否则，此语言仅在本次会话生效。",
        }
        expected = {
            "en-GB": "With preference storage enabled, the file can store your selected home panel, the display language you save in Settings, and up to ten local ZIP paths, names, sample counts, and dates.",
            "en-US": "With preference storage enabled, the file can store your selected home panel, the display language you save in Settings, and up to ten local ZIP paths, names, sample counts, and dates.",
            "zh-HK": "啟用偏好設定儲存後，此檔案可儲存你選取的首頁面板、你在設定中儲存的顯示語言，以及最多十個本機 ZIP 路徑、檔名、樣本數量和日期。",
            "zh-TW": "啟用偏好設定儲存後，此檔案可儲存你選取的首頁面板、你在設定中儲存的顯示語言，以及最多十個本機 ZIP 路徑、檔名、樣本數量和日期。",
            "zh-CN": "启用偏好设置存储后，此文件可保存你选择的首页面板、你在设置中保存的显示语言，以及最多十个本地 ZIP 路径、文件名、样本数量和日期。",
        }
        try:
            for code, phrase in note_expected.items():
                self.assertEqual(
                    display_language.text(
                        "To remember this language, enable preference storage in Settings and select Save. "
                        "Otherwise, it applies only to this session.",
                        code,
                    ),
                    phrase,
                )
            for code, phrase in expected.items():
                with self.subTest(code=code):
                    display_language.select(code)
                    summary = privacy_notice_ui.build_settings_data_summary(2026)
                    self.assertIn(phrase, summary)
        finally:
            display_language.select(previous)

    def test_startup_language_choice_does_not_accept_or_remember_notice(self):
        previous = display_language.current()
        display_language.select("en-US")
        ttk = FakeTtk()
        tk = None

        def choose_language(root):
            selector = next(widget for widget in ttk.widgets if isinstance(widget, FakeCombobox))
            language_note = next(
                widget for widget in ttk.widgets
                if widget.text == "To remember this language, enable preference storage in Settings and select Save. Otherwise, it applies only to this session."
            )
            expected_names = tuple(
                display_language.LANGUAGE_NAMES[code]
                for code in ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")
            )
            self.assertEqual(selector.options["name"], "display_language")
            self.assertEqual(selector.options["state"], "readonly")
            self.assertEqual(selector.values, expected_names)
            self.assertNotIn("Off", language_note.text)
            continue_button = next(widget for widget in ttk.widgets if widget.text == "Continue")
            cancel_button = next(widget for widget in ttk.widgets if widget.text == "Cancel")
            details_button = next(widget for widget in ttk.widgets if widget.text == "Show full notice")
            reader = tk.text_widgets[0]
            self.assertFalse(reader.master.master.mapped)
            self.assertEqual(continue_button.options["state"], "disabled")
            self.assertEqual([variable.get() for variable in tk.variables], [False, False])
            selector.choose(display_language.LANGUAGE_NAMES["zh-HK"])
            selector.bindings["<<ComboboxSelected>>"](None)
            self.assertEqual(display_language.current(), "zh-HK")
            self.assertEqual(continue_button.text, "繼續")
            self.assertEqual(continue_button.options["state"], "disabled")
            self.assertEqual(cancel_button.text, "取消")
            self.assertEqual(details_button.text, "顯示完整告知")
            details_button.invoke()
            self.assertTrue(reader.master.master.mapped)
            self.assertIn("遊戲監察", reader.content)
            self.assertIn("條款、私隱與資料使用", root.title_value)
            self.assertEqual(
                language_note.text,
                "如要記住此語言，請在設定中啟用偏好設定儲存並選擇「儲存」。否則，此語言只在本次工作階段生效。",
            )
            self.assertEqual([variable.get() for variable in tk.variables], [False, False])
            cancel_button.invoke()

        try:
            tk = FakeTk(choose_language)
            with fake_font_module(), patch.object(
                privacy_notice_ui, "_apply_notice_theme", return_value="Fixture Font",
            ) as apply_theme:
                result = privacy_notice_ui.run_startup_notice(tk, ttk, lambda _url: None)
            self.assertEqual(apply_theme.call_args_list, [call(tk.root, "en-US"), call(tk.root, "zh-HK")])
            self.assertEqual(result, (False, False))
            self.assertTrue(tk.root.destroyed)
            self.assertEqual(display_language.current(), "zh-HK")
        finally:
            display_language.select(previous)


if __name__ == "__main__":
    unittest.main()

# Signature: OpenAI-Codex_SC01c
