"""Linux startup notice window registration tests. OpenAI-Codex_AppLinux."""

from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import privacy_notice_ui as notice_ui
from shadowplayer_worker.app import scope_preview as scope_module


# OpenAI-Codex_SourceCode05
class StartupNoticeWindowRegistrationTests(unittest.TestCase):
    def _fake_tkinter_modules(self):
        tkinter_module = ModuleType("tkinter")
        tkinter_module.__path__ = []
        font_module = ModuleType("tkinter.font")
        font_module.Font = Mock()
        tkinter_module.font = font_module
        return tkinter_module, font_module

    def test_notice_registers_its_own_root_before_building_dialog_content(self):
        root = Mock()
        current_title = [None]

        def title(*values):
            if values:
                current_title[0] = values[0]
            return current_title[0]

        root.title.side_effect = title
        root.winfo_screenwidth.return_value = 1600
        root.winfo_screenheight.return_value = 900
        root.winfo_class.return_value = "Shadowplayer"
        root.winfo_ismapped.return_value = 1
        tkinter_module, font_module = self._fake_tkinter_modules()
        tkinter_module.Tk = Mock(return_value=root)
        api = SimpleNamespace(register_application_window=Mock(return_value=True))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        link_open = Mock()

        def stop_after_registration(window):
            api.register_application_window.assert_called_once_with(window)
            self.assertIs(window, root)
            raise RuntimeError("stop before constructing notice content")

        with patch.dict(sys.modules, {
            "tkinter": tkinter_module,
            "tkinter.font": font_module,
        }):
            with patch.object(notice_ui.language, "current", return_value="zh-HK"):
                with patch.object(
                        notice_ui, "_install_language_ui",
                        side_effect=stop_after_registration) as install:
                    with self.assertRaisesRegex(RuntimeError, "before constructing notice content"):
                        notice_ui.run_startup_notice(registered_tk, Mock(), link_open)

        tkinter_module.Tk.assert_called_once_with(className="ShadowPlayer")
        api.register_application_window.assert_called_once_with(root)
        self.assertTrue(registered_tk.last_registered)
        self.assertEqual(
            current_title[0],
            f"{notice_ui.PRODUCT_VERSION_LABEL} — 條款、私隱與資料使用",
        )
        install.assert_called_once_with(root)
        link_open.assert_not_called()

    def test_unregistered_notice_root_is_destroyed_before_notice_content_is_built(self):
        root = Mock()
        current_title = [None]

        def title(*values):
            if values:
                current_title[0] = values[0]
            return current_title[0]

        root.title.side_effect = title
        root.winfo_screenwidth.return_value = 1600
        root.winfo_screenheight.return_value = 900
        root.winfo_class.return_value = "ShadowPlayer"
        root.winfo_ismapped.return_value = 1
        tkinter_module, font_module = self._fake_tkinter_modules()
        tkinter_module.Tk = Mock(return_value=root)
        api = SimpleNamespace(register_application_window=Mock(return_value=False))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        ttk = Mock()
        link_open = Mock()

        with patch.dict(sys.modules, {
            "tkinter": tkinter_module,
            "tkinter.font": font_module,
        }):
            with patch.object(notice_ui.language, "current", return_value="en-US"):
                with patch.object(notice_ui, "_install_language_ui") as install:
                    with self.assertRaises(notice_ui.StartupNoticeWindowError) as failure:
                        notice_ui.run_startup_notice(registered_tk, ttk, link_open)

        self.assertFalse(failure.exception.display_unavailable)
        root.mainloop.assert_not_called()
        api.register_application_window.assert_called_once_with(root)
        root.withdraw.assert_called_once_with()
        root.destroy.assert_called_once_with()
        self.assertEqual(registered_tk.last_registration_reason, "native_rejected")
        install.assert_not_called()
        self.assertEqual(ttk.mock_calls, [])
        link_open.assert_not_called()

    # OpenAI-Codex_SourceCode03
    def test_linux_tk_startup_failure_remains_distinct_from_cancellation(self):
        tkinter_module, font_module = self._fake_tkinter_modules()
        tkinter_module.TclError = type("FakeTclError", (Exception,), {})
        tkinter_module.Tk = Mock(side_effect=tkinter_module.TclError("private display details"))
        api = SimpleNamespace(register_application_window=Mock())
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)
        ttk, link_open = Mock(), Mock()

        with patch.dict(sys.modules, {"tkinter": tkinter_module, "tkinter.font": font_module}):
            with self.assertRaises(notice_ui.StartupNoticeWindowError) as failure:
                notice_ui.run_startup_notice(registered_tk, ttk, link_open)
            with self.assertRaises(tkinter_module.TclError):
                notice_ui.run_startup_notice(tkinter_module, ttk, link_open)

        self.assertTrue(failure.exception.display_unavailable)
        self.assertTrue(failure.exception.__suppress_context__)
        self.assertNotIn("private display details", str(failure.exception))
        api.register_application_window.assert_not_called()
        self.assertEqual(ttk.mock_calls, [])
        link_open.assert_not_called()


class _NoticeVariable:
    def __init__(self, *, master, value):
        self.value = value
        self.callbacks = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in self.callbacks:
            callback()

    def trace_add(self, _mode, callback):
        self.callbacks.append(callback)


class _NoticeWidget:
    def __init__(self, kind, parent=None, **options):
        self.kind = kind
        self.parent = parent
        self.children = []
        self.options = options
        self.bindings = {}
        self.visible = True
        self.root_y = 0
        self.height = 20
        self.contents = ""
        self.window = None
        self.last_fraction = None
        self.last_scroll = None
        self.view_top = 0
        self.title_value = ""
        self.on_loop = None
        if parent is not None:
            parent.children.append(self)

    def configure(self, **options):
        self.options.update(options)

    def grid(self, **_options):
        self.visible = True

    def grid_remove(self):
        self.visible = False

    def pack(self, **_options):
        pass

    def columnconfigure(self, *_args, **_options):
        pass

    def rowconfigure(self, *_args, **_options):
        pass

    def bind(self, sequence, callback, **_options):
        self.bindings[sequence] = callback

    def protocol(self, _name, callback):
        self.close_callback = callback

    def after(self, _delay, callback):
        self.after_callback = callback

    def title(self, *values):
        if values:
            self.title_value = values[0]
        return self.title_value

    def geometry(self, _value):
        pass

    def minsize(self, *_values):
        pass

    def resizable(self, *_values):
        pass

    def winfo_screenwidth(self):
        return 800

    def winfo_screenheight(self):
        return 600

    def winfo_children(self):
        return self.children

    def winfo_exists(self):
        return True

    def winfo_rooty(self):
        return self.root_y

    def winfo_height(self):
        return self.height

    def create_window(self, *_args, **options):
        self.window = options["window"]
        return 1

    def itemconfigure(self, _item, **options):
        self.window_options = options

    def bbox(self, _item):
        return (0, 0, 320, 600)

    def yview(self, *_args):
        pass

    def set(self, *_args):
        pass

    def canvasy(self, value):
        return self.view_top + value - self.options["highlightthickness"]

    def _scroll_height(self):
        return max(1, self.height - 2 * self.options["highlightthickness"])

    def _scroll_to(self, top):
        self.view_top = max(0, min(top, self.window.height - self._scroll_height()))

    def yview_moveto(self, fraction):
        self.last_fraction = fraction
        self._scroll_to(round(fraction * self.window.height))

    def yview_scroll(self, count, units):
        self.last_scroll = (count, units)
        self._scroll_to(self.view_top + count * int(0.9 * self._scroll_height()))

    def current(self, index):
        self.choice = self.options["values"][index]

    def get(self):
        return getattr(self, "choice", "")

    def insert(self, _where, value):
        self.contents = value

    def delete(self, *_args):
        self.contents = ""

    def focus_set(self):
        pass

    def destroy(self):
        self.destroyed = True

    def mainloop(self):
        self.on_loop()


class NoticeGuidanceInteractionTests(unittest.TestCase):
    def _run_notice(self, interaction, *, link_open=None, **notice_options):
        root = _NoticeWidget("Tk")
        widgets = [root]

        def factory(kind):
            def create(parent, **options):
                widget = _NoticeWidget(kind, parent, **options)
                widgets.append(widget)
                return widget
            return create

        tk = SimpleNamespace(
            Tk=lambda: root, Canvas=factory("Canvas"), Text=factory("Text"),
            BooleanVar=_NoticeVariable,
        )
        ttk = SimpleNamespace(**{
            kind: factory(kind) for kind in (
                "Frame", "Label", "LabelFrame", "Scrollbar", "Button",
                "Checkbutton", "Combobox",
            )
        })
        tkinter_module = ModuleType("tkinter")
        tkinter_module.__path__ = []
        font_module = ModuleType("tkinter.font")
        font_module.Font = Mock()
        tkinter_module.font = font_module
        root.font = font_module.Font.return_value
        root.font_factory = font_module.Font
        root.language_controller = Mock()
        root.on_loop = lambda: interaction(root, widgets)
        with patch.dict(sys.modules, {
            "tkinter": tkinter_module, "tkinter.font": font_module,
        }), patch.object(notice_ui.language, "_CURRENT_LANGUAGE", "en-US"), \
                patch.object(notice_ui.language, "_SELECTION_SERIAL", 0), \
                patch.object(notice_ui.language, "select", wraps=notice_ui.language.select) as select, \
                patch.object(notice_ui, "_install_language_ui", return_value=root.language_controller), \
                patch.object(notice_ui, "_apply_notice_theme", return_value="Test Font") as theme:
            opener = Mock() if link_open is None else link_open
            result = notice_ui.run_startup_notice(tk, ttk, opener, **notice_options)
        return result, select, theme

    def _widget(self, widgets, kind, text):
        return next(w for w in widgets if w.kind == kind and w.options.get("text") == text)

    # OpenAI-Codex_SourceCode05: preserve the full disclosure across languages.
    def test_ai_build_notice_preserves_original_disclosure_in_each_language(self):
        notes = {
            "en-US": "AI assist is coming soon in this build. The following describes AI-enabled versions only. No local or cloud model requests are sent.",
            "en-GB": "AI assist is coming soon in this build. The following describes AI-enabled versions only. No local or cloud model requests are sent.",
            "zh-HK": "此版本的 AI 輔助即將推出。以下內容僅適用於已啟用 AI 的版本。此版本不會傳送本機或雲端模型要求。",
            "zh-TW": "此版本的 AI 輔助即將推出。以下內容僅適用於已啟用 AI 的版本。此版本不會傳送本機或雲端模型請求。",
            "zh-CN": "此版本的 AI 辅助即将推出。以下内容仅适用于已启用 AI 的版本。此版本不会发送本地或云端模型请求。",
        }
        year = 2026
        source = notice_ui.build_disclosure_text(year)
        legacy = next(line for line in source.splitlines()
                      if line.startswith("AI is offline and unconfigured by default,"))
        for code, note in notes.items():
            with self.subTest(code=code):
                body = notice_ui._localized_disclosure_text(year, code)
                heading = notice_ui.language.text("OPTIONAL AI AND DATA SHARING", code)
                lines = body.splitlines()
                self.assertEqual(body.count(note), 1)
                self.assertEqual(lines[lines.index(heading) + 1], note)
                self.assertIn(notice_ui.language.text(legacy, code), body)
                if code == "en-US":
                    self.assertEqual(body.replace(note + chr(10), "", 1), source)

    def test_summary_expansion_language_and_full_disclosure(self):
        def interact(_root, widgets):
            show = self._widget(widgets, "Button", "Show full notice")
            details = show.parent.children[-2]
            self.assertFalse(details.visible)
            show.options["command"]()
            self.assertTrue(details.visible)
            self.assertEqual(show.options["text"], "Hide full notice")
            reader = next(w for w in widgets if w.kind == "Text")
            self.assertIn("LOCAL CAPTURE AND LEARNING", reader.contents)
            self.assertIn("OPTIONAL AI AND DATA SHARING", reader.contents)
            self._widget(widgets, "Button", "A+").options["command"]()
            _root.font.configure.assert_called_with(size=13)
            selector = next(w for w in widgets if w.kind == "Combobox")
            selector.current(2)
            selector.bindings["<<ComboboxSelected>>"]()
            self.assertEqual(show.options["text"], notice_ui._notice_guidance("zh-HK")[3])
            self.assertEqual(
                reader.contents,
                notice_ui._localized_disclosure_text(notice_ui.datetime.now().year, "zh-HK"),
            )
            show.options["command"]()
            self.assertFalse(details.visible)
            self.assertEqual(show.options["text"], notice_ui._notice_guidance("zh-HK")[2])
            _root.bindings["<Escape>"]()

        result, select, theme = self._run_notice(interact)
        self.assertEqual(result, (False, False))
        select.assert_called_once_with("zh-HK")
        self.assertEqual(theme.call_args.args[1], "zh-HK")

    # OpenAI-Codex_SourceCode03: exercise the real notice callbacks with a short simulated viewport.
    def test_outer_notice_keys_preserve_full_text_language_and_cancel(self):
        def interact(root, widgets):
            canvas = next(widget for widget in widgets if widget.kind == "Canvas")
            reader = next(widget for widget in widgets if widget.kind == "Text")
            selector = next(widget for widget in widgets if widget.kind == "Combobox")
            agree, remember = [widget for widget in widgets if widget.kind == "Checkbutton"]
            cancel = self._widget(widgets, "Button", "Cancel")
            proceed = self._widget(widgets, "Button", "Continue")
            self.assertIs(root.after_callback.__self__, cancel)
            self.assertIs(canvas.options["takefocus"], True)
            self.assertGreater(canvas.options["highlightthickness"], 0)
            self.assertEqual(canvas.options["highlightcolor"], notice_ui.COLORS["focus"])
            self.assertNotEqual(canvas.options["highlightcolor"], canvas.options["highlightbackground"])

            canvas.height = 100
            canvas.window.height = 600
            canvas.bindings["<Configure>"](SimpleNamespace(width=360))
            self.assertEqual(canvas.window_options["width"], 356)
            self.assertNotIn("<Tab>", canvas.bindings)
            self.assertNotIn("<Shift-Tab>", canvas.bindings)
            self.assertNotIn("<Escape>", canvas.bindings)
            self.assertIn("<Tab>", reader.bindings)
            self.assertIn("<Shift-Tab>", reader.bindings)

            def press(key):
                sequence = f"<{key}>"
                for widget in (reader, root, selector, agree, remember):
                    self.assertNotIn(sequence, widget.bindings)
                self.assertEqual(
                    canvas.bindings[sequence](SimpleNamespace(keysym=key, widget=canvas)),
                    "break",
                )

            english_summary = notice_ui._notice_guidance("en-US")[1]
            summary = self._widget(widgets, "Label", english_summary)
            english_text = reader.contents
            press("Next")
            self.assertEqual(canvas.last_scroll, (1, "pages"))
            after_next = canvas.view_top
            self.assertGreater(after_next, 0)
            press("Prior")
            self.assertEqual(canvas.last_scroll, (-1, "pages"))
            self.assertLess(canvas.view_top, after_next)
            press("End")
            self.assertEqual(canvas.last_fraction, 1.0)
            self.assertEqual(canvas.view_top, 504)
            press("Home")
            self.assertEqual(canvas.last_fraction, 0.0)
            self.assertEqual(canvas.view_top, 0)
            self.assertEqual(summary.options["text"], english_summary)
            self.assertEqual(reader.contents, english_text)
            self.assertEqual(notice_ui.language.current(), "en-US")

            self._widget(widgets, "Button", "Show full notice").options["command"]()
            selector.current(notice_ui._DISPLAY_LANGUAGE_CODES.index("zh-HK"))
            selector.bindings["<<ComboboxSelected>>"]()
            self._widget(widgets, "Button", "A+").options["command"]()
            localized_text = reader.contents
            self.assertNotEqual(localized_text, english_text)
            self.assertEqual(
                localized_text,
                notice_ui._localized_disclosure_text(notice_ui.datetime.now().year, "zh-HK"),
            )
            self.assertEqual(root.font.configure.call_args.kwargs["size"], 13)

            canvas.window.height = 900
            press("End")
            self.assertEqual(canvas.view_top, 804)
            press("Prior")
            self.assertLess(canvas.view_top, 804)
            self.assertEqual(summary.options["text"], notice_ui._notice_guidance("zh-HK")[1])
            self.assertEqual(reader.contents, localized_text)
            self.assertEqual(reader.options["state"], "disabled")
            self.assertEqual(notice_ui.language.current(), "zh-HK")
            self.assertFalse(agree.options["variable"].get())
            self.assertFalse(remember.options["variable"].get())
            self.assertEqual(proceed.options["state"], "disabled")
            self.assertEqual(root.bindings["<Escape>"](), "break")
            self.assertTrue(root.destroyed)

        link_open = Mock()
        result, select, _theme = self._run_notice(interact, link_open=link_open)
        self.assertEqual(result, (False, False))
        select.assert_called_once_with("zh-HK")
        link_open.assert_not_called()

    def test_language_changes_refresh_actions_without_changing_decisions(self):
        def interact(root, widgets):
            checks = [widget for widget in widgets if widget.kind == "Checkbutton"]
            agree, remember = checks
            proceed = self._widget(widgets, "Button", "Continue")
            cancel = self._widget(widgets, "Button", "Cancel")
            selector = next(widget for widget in widgets if widget.kind == "Combobox")
            self.assertIs(root.after_callback.__self__, cancel)
            agree.options["variable"].set(True)
            remember.options["variable"].set(True)
            keys = (
                "I have read and agree to the linked terms and privacy notice",
                "Remember this decision on this device", "Continue", "Cancel",
            )
            for index, code in enumerate(notice_ui._DISPLAY_LANGUAGE_CODES):
                selector.current(index)
                selector.bindings["<<ComboboxSelected>>"]()
                self.assertEqual(notice_ui.language.current(), code)
                for widget, key in zip((agree, remember, proceed, cancel), keys):
                    self.assertEqual(widget.options["text"], notice_ui.language.text(key, code))
                self.assertTrue(agree.options["variable"].get())
                self.assertTrue(remember.options["variable"].get())
                self.assertEqual(proceed.options["state"], "normal")
                root.font.configure.assert_called_with(family="Test Font")
            self.assertEqual(root.language_controller.refresh.call_count, 5)
            self.assertEqual(root.font_factory.call_args.kwargs["family"], "Test Font")
            root.bindings["<Escape>"]()

        result, select, _theme = self._run_notice(interact)
        self.assertEqual(result, (False, False))
        self.assertEqual(select.call_count, 5)

    def test_consent_and_remember_are_independent_and_focus_is_revealed(self):
        def interact(_root, widgets):
            agree = self._widget(
                widgets, "Checkbutton", "I have read and agree to the linked terms and privacy notice",
            )
            remember = self._widget(widgets, "Checkbutton", "Remember this decision on this device")
            proceed = self._widget(widgets, "Button", "Continue")
            self.assertFalse(agree.options["variable"].get())
            self.assertFalse(remember.options["variable"].get())
            self.assertEqual(proceed.options["state"], "disabled")
            proceed.options["command"]()
            self.assertFalse(getattr(_root, "destroyed", False))
            canvas = next(w for w in widgets if w.kind == "Canvas")
            canvas.height = 100
            canvas.window.height = 600
            agree.root_y = 500
            agree.bindings["<FocusIn>"](SimpleNamespace(widget=agree))
            self.assertGreater(canvas.last_fraction, 0)
            agree.options["variable"].set(True)
            self.assertEqual(proceed.options["state"], "normal")
            self.assertFalse(remember.options["variable"].get())
            proceed.options["command"]()

        result, _select, _theme = self._run_notice(interact)
        self.assertEqual(result, (True, False))

    def test_remember_requires_separate_opt_in(self):
        def interact(_root, widgets):
            agree = self._widget(
                widgets, "Checkbutton", "I have read and agree to the linked terms and privacy notice",
            )
            remember = self._widget(widgets, "Checkbutton", "Remember this decision on this device")
            proceed = self._widget(widgets, "Button", "Continue")
            remember.options["variable"].set(True)
            proceed.options["command"]()
            self.assertFalse(getattr(_root, "destroyed", False))
            agree.options["variable"].set(True)
            proceed.options["command"]()

        result, _select, _theme = self._run_notice(interact)
        self.assertEqual(result, (True, True))

    def test_unavailable_storage_disables_remember_and_localizes_the_session_note(self):
        expected = {
            "en-US": "Storage is unavailable. Your choice and display language apply only to this session.",
            "en-GB": "Storage is unavailable. Your choice and display language apply only to this session.",
            "zh-HK": "儲存功能無法使用。你的選擇和顯示語言只適用於本次工作階段。",
            "zh-TW": "儲存功能無法使用。你的選擇和顯示語言只適用於本次工作階段。",
            "zh-CN": "存储功能无法使用。你的选择和显示语言仅适用于本次会话。",
        }
        self.assertEqual(set(expected), set(notice_ui._DISPLAY_LANGUAGE_CODES))

        def interact(root, widgets):
            agree, remember = [widget for widget in widgets if widget.kind == "Checkbutton"]
            proceed = self._widget(widgets, "Button", "Continue")
            note = self._widget(widgets, "Label", expected["en-US"])
            selector = next(widget for widget in widgets if widget.kind == "Combobox")
            self.assertFalse(remember.options["variable"].get())
            self.assertEqual(remember.options["state"], "disabled")
            remember.options["variable"].set(True)
            proceed.options["command"]()
            self.assertFalse(getattr(root, "destroyed", False))

            for index, code in enumerate(notice_ui._DISPLAY_LANGUAGE_CODES):
                with self.subTest(code=code):
                    selector.current(index)
                    selector.bindings["<<ComboboxSelected>>"]()
                    self.assertEqual(note.options["text"], expected[code])
                    self.assertEqual(notice_ui.language.current(), code)
                    self.assertTrue(remember.visible)
                    self.assertEqual(remember.options["state"], "disabled")
                    self.assertFalse(remember.options["takefocus"])
                    self.assertFalse(agree.options["variable"].get())
                    self.assertEqual(proceed.options["state"], "disabled")

            agree.options["variable"].set(True)
            self.assertEqual(proceed.options["state"], "normal")
            proceed.options["command"]()

        for availability in (False, None, 1):
            with self.subTest(storage_available=availability):
                result, _select, _theme = self._run_notice(
                    interact, storage_available=availability,
                )
                self.assertEqual(result, (True, False))

    def test_cancel_and_escape_reject_even_when_remember_is_selected(self):
        for use_escape in (False, True):
            with self.subTest(use_escape=use_escape):
                def interact(root, widgets):
                    agree = self._widget(
                        widgets, "Checkbutton",
                        "I have read and agree to the linked terms and privacy notice",
                    )
                    remember = self._widget(
                        widgets, "Checkbutton", "Remember this decision on this device",
                    )
                    agree.options["variable"].set(True)
                    remember.options["variable"].set(True)
                    if use_escape:
                        root.bindings["<Escape>"]()
                    else:
                        self._widget(widgets, "Button", "Cancel").options["command"]()

                link_open = Mock()
                result, _select, _theme = self._run_notice(interact, link_open=link_open)
                self.assertEqual(result, (False, False))
                link_open.assert_not_called()

    def test_guidance_covers_each_supported_language(self):
        for code in notice_ui._DISPLAY_LANGUAGE_CODES:
            with self.subTest(code=code):
                heading, summary, show, hide = notice_ui._notice_guidance(code)
                self.assertTrue(all((heading, summary, show, hide)))
                self.assertNotEqual(show, hide)
                self.assertGreaterEqual(len(summary.splitlines()), 4)


    def test_about_header_localizes_and_wraps_to_available_width(self):
        for code in notice_ui._DISPLAY_LANGUAGE_CODES:
            with self.subTest(code=code):
                dialog = _NoticeWidget("Toplevel")
                widgets = []

                def factory(kind):
                    def create(parent, **options):
                        widget = _NoticeWidget(kind, parent, **options)
                        widgets.append(widget)
                        return widget
                    return create

                tk = SimpleNamespace(Toplevel=lambda _parent: dialog, Text=factory("Text"))
                ttk = SimpleNamespace(**{
                    kind: factory(kind)
                    for kind in ("Frame", "Label", "LabelFrame", "Scrollbar", "Button")
                })
                font_module = ModuleType("tkinter.font")
                font_module.Font = Mock()
                tkinter_module = ModuleType("tkinter")
                tkinter_module.__path__ = []
                tkinter_module.font = font_module
                with patch.dict(sys.modules, {
                    "tkinter": tkinter_module, "tkinter.font": font_module,
                }), patch.object(_NoticeWidget, "transient", create=True), \
                        patch.object(notice_ui.language, "current", return_value=code), \
                        patch.object(notice_ui, "_apply_notice_theme", return_value="Test Font"), \
                        patch.object(notice_ui, "_install_language_ui", return_value=None), \
                        patch.object(notice_ui, "_localized_disclosure_text", return_value="Disclosure"), \
                        patch.object(notice_ui, "build_identity_label", return_value="Build source not verified"):
                    result = notice_ui.open_about_dialog(Mock(), tk, ttk, Mock(), Mock())

                self.assertIs(result, dialog)
                title = next(w for w in widgets if w.options.get("style") == "Title.TLabel")
                version = next(w for w in widgets if w.options.get("style") == "Muted.TLabel")
                self.assertEqual(title.options["text"], notice_ui.language.text("About, license and privacy", code))
                self.assertEqual(version.options["text"], notice_ui._localized_template(
                    "{0} · Notice version {1} · Last updated {2} · {3}", code,
                    notice_ui.PRODUCT_VERSION_LABEL, notice_ui.NOTICE_VERSION,
                    notice_ui.NOTICE_LAST_UPDATED, "Build source not verified",
                ))
                resize = title.parent.bindings["<Configure>"]
                for width in (320, 900):
                    resize(SimpleNamespace(width=width))
                    self.assertEqual(title.options["wraplength"], width - 24)
                    self.assertEqual(version.options["wraplength"], width - 24)


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_AppLinux
# Signature: OpenAI-Codex_LinuxCore

# Signature: OpenAI-Codex_SourceCode01

# Signature: OpenAI-Codex_ConsentRev49

# Signature: OpenAI-Codex_SC01
# Signature: OpenAI-Codex_SourceCode03
# Signature: OpenAI-Codex_SC01b
# Signature: OpenAI-Codex_SC04n
