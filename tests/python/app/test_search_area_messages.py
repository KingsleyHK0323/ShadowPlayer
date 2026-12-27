"""Fixed area-search message contracts. OpenAI-Codex_SourceCode01."""

import unittest

from shadowplayer_worker.app import display_language


_LANGUAGE_CODES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
# OpenAI-Codex_SourceCode03: keep the known reason and the recovery action independent.
_RECOVERY = "Select a smaller area and search again."
_RECOVERY_COPY = ("請選取較小範圍後再搜尋。", "請選取較小區域後再搜尋。", "请选择更小的区域后再搜索。")
_MESSAGES = (
    (
        "The search time limit was reached.",
        "已達搜尋時限。",
        "已達搜尋時限。",
        "已达到搜索时限。",
    ),
    (
        "Too many candidate positions to check.",
        "候選位置太多，無法全部檢查。",
        "候選位置太多，無法全部檢查。",
        "候选位置太多，无法全部检查。",
    ),
    (
        "Too many matches to compare in detail.",
        "相符的結果太多，無法逐一詳細比較。",
        "相符的結果太多，無法逐一詳細比較。",
        "匹配项太多，无法逐一详细比较。",
    ),
    (
        "A match outside the selected area cannot be ruled out.",
        "無法排除所選範圍以外也有相符結果。",
        "無法排除所選區域外也有相符結果。",
        "无法排除所选区域外也有匹配项。",
    ),
    (
        "Click the target inside your selection to preview a smaller area. "
        "Adjust the coordinates or restore the selection before searching.",
        "在所選範圍內點按目標，預覽較小範圍。搜尋前可調整座標或還原選取範圍。",
        "在所選區域內點選目標，預覽較小區域。搜尋前可調整座標或還原選取區域。",
        "在所选区域内点击目标，预览较小的区域。搜索前可调整坐标或还原选区。",
    ),
    (_RECOVERY, *_RECOVERY_COPY),
)
_GENERIC_LIMIT = "The search limit was reached. Select a smaller area and search again."


class SearchAreaMessageTests(unittest.TestCase):
    def test_all_five_languages_have_complete_fixed_messages(self):
        for english, hong_kong, taiwan, simplified in _MESSAGES:
            expected = (english, english, hong_kong, taiwan, simplified)
            for code, translated in zip(_LANGUAGE_CODES, expected, strict=True):
                with self.subTest(code=code, source=english):
                    actual = display_language.text(english, code)
                    self.assertEqual(actual, translated)
                    self.assertEqual(actual, actual.strip())
                    self.assertNotIn("\n", actual)
                    self.assertNotIn("\r", actual)
                    self.assertNotIn("{", actual)
                    self.assertNotIn("}", actual)
                    if code.startswith("zh-"):
                        self.assertFalse(any(char.isascii() and char.isalpha() for char in actual))
                        self.assertTrue(actual.endswith("。"))
                    else:
                        self.assertTrue(actual.endswith("."))

    def test_reason_and_existing_action_message_keep_their_line_breaks(self):
        generic_expected = (
            _GENERIC_LIMIT,
            _GENERIC_LIMIT,
            "已達搜尋上限。請選取較小範圍後再搜尋。",
            "已達搜尋上限。請選取較小區域後再搜尋。",
            "已达到搜索上限。请选择更小的区域后再搜索。",
        )
        for language_index, (code, generic) in enumerate(zip(_LANGUAGE_CODES, generic_expected, strict=True)):
            with self.subTest(code=code):
                self.assertIn(_GENERIC_LIMIT, display_language.MESSAGES)
                self.assertIn(_RECOVERY, display_language.MESSAGES)
                self.assertEqual(display_language.text(_GENERIC_LIMIT, code), generic)
                recovery = (_RECOVERY, _RECOVERY, *_RECOVERY_COPY)[language_index]
                self.assertEqual(display_language.text(_RECOVERY, code), recovery)
                for english, hong_kong, taiwan, simplified in _MESSAGES[:3]:
                    reason = (english, english, hong_kong, taiwan, simplified)[language_index]
                    self.assertEqual(
                        display_language.lines(english + "\r\n" + _GENERIC_LIMIT + "\n", code),
                        reason + "\r\n" + generic + "\n",
                    )
                    self.assertEqual(
                        display_language.lines(english + "\r\n" + _RECOVERY + "\n", code),
                        reason + "\r\n" + recovery + "\n",
                    )
