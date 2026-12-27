"""Check exact import templates and literal argument formatting. OpenAI-Codex_SourceCode04."""

from pathlib import PurePosixPath, PureWindowsPath
from string import Formatter
import unittest
from unittest.mock import patch

from shadowplayer_worker.app import display_language, locale_import


_LANGUAGES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
_COPY_KEY = "Source: {0}\nCopy to: {1}"
_COUNTS_KEY = "Items: {0} · Files: {1} · Bytes: {2}"
_SAVED_KEY = "Imported {0} item(s). Copies are saved. Review Steps and refresh the workspace."
_SHARED_KEYS = ("Cancel", "Select a workspace root first.", "All files", "Choose a folder to copy")


class ImportLocaleTests(unittest.TestCase):
    def test_every_owned_template_preserves_plain_arguments_on_the_same_lines(self):
        formatter = Formatter()
        for key in locale_import._MESSAGES:
            for code in _LANGUAGES:
                with self.subTest(key=key, code=code), patch.object(display_language, "current", return_value=code):
                    template = locale_import.text(key)
                    self.assertEqual(len(template.split("\n")), len(key.split("\n")))
                    for source_line, translated_line in zip(key.split("\n"), template.split("\n"), strict=True):
                        source_fields = [field for _, field, _, _ in formatter.parse(source_line) if field is not None]
                        translated_fields = []
                        for _, field, spec, conversion in formatter.parse(translated_line):
                            if field is not None:
                                self.assertEqual(spec, "")
                                self.assertIsNone(conversion)
                                translated_fields.append(field)
                        self.assertEqual(translated_fields, source_fields)
                    if code == "en-US":
                        self.assertEqual(template, key)
                    elif code.startswith("zh-"):
                        self.assertNotEqual(template, key)

    def test_paths_and_the_source_copy_newline_are_kept_verbatim(self):
        source = PureWindowsPath(r"C:\Synthetic {1}\學習資料.json")
        target = PurePosixPath("/synthetic/學習/{0}.json")
        labels = {
            "en-US": ("Source: ", "Copy to: "),
            "en-GB": ("Source: ", "Copy to: "),
            "zh-HK": ("來源：", "複製至："),
            "zh-TW": ("來源：", "複製到："),
            "zh-CN": ("来源：", "复制到："),
        }
        for code, (source_label, target_label) in labels.items():
            with self.subTest(code=code), patch.object(display_language, "current", return_value=code):
                self.assertEqual(locale_import.text(_COPY_KEY, source, target),
                                 f"{source_label}{source}\n{target_label}{target}")
                self.assertEqual(locale_import.text("Destination: {0}", target).split(str(target)), [
                    {"en-US": "Destination: ", "en-GB": "Destination: ", "zh-HK": "目的地：",
                     "zh-TW": "目的地：", "zh-CN": "目标位置："}[code],
                    "",
                ])

    def test_counts_and_regional_steps_wording(self):
        cases = {
            "en-US": ("Items: 2 · Files: 0 · Bytes: 128", "Review Steps"),
            "en-GB": ("Items: 2 · Files: 0 · Bytes: 128", "Review Steps"),
            "zh-HK": ("項目：2 · 檔案：0 · 位元組：128", "步驟記錄"),
            "zh-TW": ("項目：2 · 檔案：0 · 位元組：128", "步驟紀錄"),
            "zh-CN": ("项目：2 · 文件：0 · 字节：128", "步骤记录"),
        }
        for code, (counts, steps) in cases.items():
            with self.subTest(code=code), patch.object(display_language, "current", return_value=code):
                self.assertEqual(locale_import.text(_COUNTS_KEY, 2, 0, 128), counts)
                self.assertIn(steps, locale_import.text(_SAVED_KEY, 2))

    def test_uses_the_shared_catalog_only_for_registered_exact_keys(self):
        for code in _LANGUAGES:
            with self.subTest(code=code), patch.object(display_language, "current", return_value=code):
                for key in _SHARED_KEYS:
                    self.assertIn(key, display_language.MESSAGES)
                    self.assertEqual(locale_import.text(key), display_language.text(key, code))

        unregistered = "Unregistered diagnostic at /synthetic/{0}/cancel"
        with patch.object(display_language, "text", side_effect=AssertionError("Dynamic translation called")):
            self.assertEqual(locale_import.text(unregistered, object()), unregistered)

    def test_error_detail_is_inserted_once_and_other_arguments_are_not_rendered(self):
        class Unused:
            def __str__(self):
                raise AssertionError("An unused value was rendered")

        detail = r"Source changed: C:\Synthetic\{0}.zip"
        key = "Import could not be completed. {0}"
        with patch.object(display_language, "current", return_value="zh-TW"):
            self.assertEqual(locale_import.text(key, detail), "無法完成匯入。" + detail)
            self.assertEqual(locale_import.text("Copy items", Unused()), "複製項目")


if __name__ == "__main__":
    unittest.main()
