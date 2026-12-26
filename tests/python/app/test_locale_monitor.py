"""Monitor source labels and safety copy. OpenAI-Codex_SourceCode03."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.app import display_language


class MonitorSourceLocaleTests(unittest.TestCase):
    def test_source_captions_keep_backend_slot_and_panel_state_in_five_languages(self):
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            with self.subTest(code=code):
                translate = lambda label: display_language.text(label, code)
                windows = translate("Controller · WinMM slot 0")
                linux = translate("Controller · Linux index 0")
                self.assertIn("WinMM", windows)
                self.assertNotIn("WinMM", linux)
                self.assertIn("Linux", linux)
                self.assertTrue(windows.endswith("0"))
                self.assertTrue(linux.endswith("0"))
                expanded = translate("Input sources  ▾")
                collapsed = translate("Input sources  ▸")
                self.assertEqual(expanded[:-1], collapsed[:-1])
                self.assertTrue(expanded.endswith("▾"))
                self.assertTrue(collapsed.endswith("▸"))
                for label in ("Keyboard · preview keys", "Mouse · in-app action buttons",
                              "Controller · WinMM slot 0", "Controller · Linux index 0",
                              "Input sources  ▾", "Input sources  ▸"):
                    if code.startswith("zh-"):
                        self.assertNotEqual(translate(label), label)
                    else:
                        self.assertEqual(translate(label), label)

    def test_teaching_hint_preserves_the_exact_key_names_and_local_scope(self):
        source = (
            "Select allowed sources for this session. Click the preview to focus teaching keys. "
            "Left or A labels left, Right or D labels right, and Space or Down labels neutral. "
            "No keys are read outside this app."
        )
        for code, safety_boundary in (
            ("en-US", "No keys are read outside this app."),
            ("en-GB", "No keys are read outside this app."),
            ("zh-HK", "App 不會讀取其介面以外的按鍵。"),
            ("zh-TW", "App 不會讀取其介面以外的按鍵。"),
            ("zh-CN", "应用不会读取其界面之外的按键。"),
        ):
            with self.subTest(code=code):
                text = display_language.text(source, code)
                for key in ("Left", "A", "Right", "D", "Space", "Down"):
                    self.assertRegex(text, rf"(?<![A-Za-z]){key}(?![A-Za-z])")
                self.assertIn(safety_boundary, text)
                if code.startswith("zh-"):
                    self.assertNotEqual(text, source)
                else:
                    self.assertEqual(text, source)


if __name__ == "__main__":
    unittest.main()
