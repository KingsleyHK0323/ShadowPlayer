"""Linux startup notice window registration tests. OpenAI-Codex_AppLinux."""

from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import privacy_notice_ui as notice_ui
from shadowplayer_worker.app import scope_preview as scope_module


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
        stop_after_registration = RuntimeError("stop before constructing notice content")

        with patch.dict(sys.modules, {
            "tkinter": tkinter_module,
            "tkinter.font": font_module,
        }):
            with patch.object(notice_ui.language, "current", return_value="zh-HK"):
                with patch.object(
                        notice_ui, "_install_language_ui",
                        side_effect=stop_after_registration) as install:
                    with self.assertRaisesRegex(RuntimeError, "before constructing notice content"):
                        notice_ui.run_startup_notice(registered_tk, Mock(), Mock())

        tkinter_module.Tk.assert_called_once_with(className="ShadowPlayer")
        api.register_application_window.assert_called_once_with(root)
        self.assertTrue(registered_tk.last_registered)
        self.assertEqual(
            current_title[0],
            f"{notice_ui.PRODUCT_VERSION_LABEL} — 條款、私隱與資料使用",
        )
        install.assert_called_once_with(root)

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
        root.winfo_class.return_value = "Shadowplayer"
        root.winfo_ismapped.return_value = 1
        tkinter_module, font_module = self._fake_tkinter_modules()
        tkinter_module.Tk = Mock(return_value=root)
        api = SimpleNamespace(register_application_window=Mock(return_value=False))
        registered_tk = scope_module._RegisteredTkModule(tkinter_module, api)

        with patch.dict(sys.modules, {
            "tkinter": tkinter_module,
            "tkinter.font": font_module,
        }):
            with patch.object(notice_ui.language, "current", return_value="en-US"):
                with patch.object(notice_ui, "_install_language_ui") as install:
                    result = notice_ui.run_startup_notice(
                        registered_tk, Mock(), Mock(),
                    )

        api.register_application_window.assert_called_once_with(root)
        root.withdraw.assert_called_once_with()
        root.destroy.assert_called_once_with()
        install.assert_not_called()
        self.assertEqual(result, (False, False))


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex_AppLinux
# Signature: OpenAI-Codex_LinuxCore
# Signature: OpenAI-Codex_SourceCode03
