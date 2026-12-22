"""Digit-strip language registration and interpolation tests. OpenAI-Codex_Source_Code_04."""

from pathlib import Path
import sys
import unittest

SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app.locale_monitor import MESSAGES as monitor_messages


_CODES = ("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN")
_LANGUAGE_INDEX = {"en-GB": 0, "zh-HK": 1, "zh-TW": 2, "zh-CN": 3}
_EN_US_EXPECTED_OVERRIDES = {
    "Region selection was cancelled.": "Region selection was canceled.",
}

_EXPECTED_MESSAGES = {
    "Read digit strip locally": (
        "Read digit strip locally", "在本機讀取數字列", "在本機讀取數字列", "在本地读取数字带",
    ),
    "Hide digit strip": (
        "Hide digit strip", "隱藏數字列", "隱藏數字列", "隐藏数字带",
    ),
    "Choose a fixed, equal-width digit strip in the current paused, masked frame. Bounds include x0/y0 and exclude x1/y1. This is not general OCR. No image is saved or sent.": (
        "Choose a fixed, equal-width digit strip in the current paused, masked frame. Bounds include x0/y0 and exclude x1/y1. This is not general OCR. No image is saved or sent.",
        "請在目前已暫停並已套用遮罩的影格中選取固定等寬數字列。範圍包括 x0/y0，但不包括 x1/y1。這不是通用 OCR。影像不會儲存或傳送。",
        "請在目前已暫停且已套用遮罩的影格中選取固定等寬數字列。範圍包含 x0/y0，不包含 x1/y1。這不是通用 OCR。影像不會儲存或傳送。",
        "请在当前已暂停且已应用遮罩的帧中选择固定等宽数字带。边界包括 x0/y0，不包括 x1/y1。这不是通用 OCR。图像不会保存或发送。",
    ),
    "Select digit region…": (
        "Select digit region…", "選取數字區域…", "選取數字區域…", "选择数字区域…",
    ),
    "Region: not selected": (
        "Region: not selected", "區域：尚未選取", "區域：尚未選取", "区域：尚未选择",
    ),
    "Apply region": ("Apply region", "套用區域", "套用區域", "应用区域"),
    "Coordinates changed. Apply the region before confirming, reading or comparing digits.": (
        "Coordinates changed. Apply the region before confirming, reading or comparing digits.",
        "座標已變更。確認樣本、讀取數字或比較數值前，請先套用區域。",
        "座標已變更。確認樣本、讀取數字或比較數值前，請先套用區域。",
        "坐标已更改。确认样本、读取数字或比较数值前，请先应用区域。",
    ),
    "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.": (
        "Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.",
        "座標已變更。請還原座標以保留樣本。套用區域會清除樣本。",
        "座標已變更。請還原座標以保留樣本。套用區域會清除樣本。",
        "坐标已更改。请还原坐标以保留样本。应用区域会清除样本。",
    ),
    "Cells": ("Cells", "格數", "格數", "格数"),
    "Digits (ASCII)": (
        "Digits (ASCII)", "數字（ASCII）", "數字（ASCII）", "数字（ASCII）",
    ),
    "Confirm sample": ("Confirm sample", "確認樣本", "確認樣本", "确认样本"),
    "Undo last sample": (
        "Undo last sample", "撤回最後一筆樣本", "撤回最後一筆樣本", "撤销最后一条样本",
    ),
    "Confirmed frames per digit": (
        "Confirmed frames per digit",
        "每個數字的已確認影格數",
        "每個數字的已確認影格數",
        "每个数字的已确认帧数",
    ),
    "Counts do not guarantee a match. Each digit needs matching samples from two different frames.": (
        "Counts do not guarantee a match. Each digit needs matching samples from two different frames.",
        "樣本數不保證匹配。每個數字都需要來自兩個不同影格的相符樣本。",
        "樣本數不保證匹配。每個數字都需要來自兩個不同影格的相符樣本。",
        "样本数量不保证匹配。每个数字都需要来自两个不同帧的匹配样本。",
    ),
    "Unknown cells from left": (
        "Unknown cells from left", "從左起算的未知格數", "從左起算的未知格數", "从左起算的未知格数",
    ),
    "Conflicting cells from left": (
        "Conflicting cells from left", "從左起算的衝突格數", "從左起算的衝突格數", "从左起算的冲突格数",
    ),
    "Read digits": ("Read digits", "讀取數字", "讀取數字", "读取数字"),
    "Compare values": ("Compare values", "比較數值", "比較數值", "比较数值"),
    "Select a region in the paused preview before teaching or reading.": (
        "Select a region in the paused preview before teaching or reading.",
        "請先在已暫停的預覽中選取區域，再進行教學或讀取。",
        "請先在已暫停的預覽中選取區域，再進行教學或讀取。",
        "请先在已暂停的预览中选择区域，再进行教学或读取。",
    ),
    "The current paused frame is unavailable.": (
        "The current paused frame is unavailable.",
        "目前已暫停的影格無法使用。",
        "目前已暫停的影格無法使用。",
        "当前已暂停的帧无法使用。",
    ),
    "Region selection was cancelled.": (
        "Region selection was cancelled.",
        "區域選取已取消。",
        "區域選取已取消。",
        "区域选择已取消。",
    ),
    "Start region selection before applying a selected region.": (
        "Start region selection before applying a selected region.",
        "套用所選區域前，請先開始區域選取。",
        "套用所選區域前，請先開始區域選取。",
        "应用所选区域前，请先开始区域选择。",
    ),
    "The frame changed during region selection. Select the region again.": (
        "The frame changed during region selection. Select the region again.",
        "區域選取期間影格已變更。請重新選取區域。",
        "區域選取期間影格已變更。請重新選取區域。",
        "区域选择期间帧已更改。请重新选择区域。",
    ),
    "Use a valid pixel region with 8–128 px cells and an 8–128 px height.": (
        "Use a valid pixel region with 8–128 px cells and an 8–128 px height.",
        "請使用有效的像素區域，每格寬度須為 8–128 px，高度須為 8–128 px。",
        "請使用有效的像素區域，每格寬度須為 8–128 px，高度須為 8–128 px。",
        "请使用有效像素区域，每格宽度须为 8–128 px，高度须为 8–128 px。",
    ),
    "The selected region overlaps a masked area.": (
        "The selected region overlaps a masked area.",
        "所選區域與已遮罩區域重疊。",
        "所選區域與已遮罩區域重疊。",
        "所选区域与已遮罩区域重叠。",
    ),
    "Enter four non-negative ASCII pixel coordinates.": (
        "Enter four non-negative ASCII pixel coordinates.",
        "請輸入四個非負 ASCII 像素座標。",
        "請輸入四個非負 ASCII 像素座標。",
        "请输入四个非负 ASCII 像素坐标。",
    ),
    "Choose the cell count and direction explicitly.": (
        "Choose the cell count and direction explicitly.",
        "請明確選擇格數及方向。",
        "請明確選擇格數及方向。",
        "请明确选择格数和方向。",
    ),
    "The region width must divide evenly into supported cells.": (
        "The region width must divide evenly into supported cells.",
        "區域寬度須可平均分成支援的格數。",
        "區域寬度須可平均分成支援的格數。",
        "区域宽度须能平均分成支持的格数。",
    ),
    "Enter exactly {0} ASCII digits, one for each cell.": (
        "Enter exactly {0} ASCII digits, one for each cell.",
        "請輸入剛好 {0} 個 ASCII 數字，每格一個。",
        "請輸入剛好 {0} 個 ASCII 數字，每格一個。",
        "请输入恰好 {0} 个 ASCII 数字，每格一个。",
    ),
    "The sample could not be confirmed. No result was kept.": (
        "The sample could not be confirmed. No result was kept.",
        "樣本無法確認。未保留任何結果。",
        "樣本無法確認。未保留任何結果。",
        "样本无法确认。未保留任何结果。",
    ),
    "Resume then pause on a newer frame before confirming a sample.": (
        "Resume then pause on a newer frame before confirming a sample.",
        "確認樣本前，請恢復預覽並暫停於較新的影格。",
        "確認樣本前，請恢復預覽並暫停於較新的影格。",
        "确认样本前，请恢复预览并暂停于较新的帧。",
    ),
    "One sample confirmed in memory. Confirm a second, newer frame.": (
        "One sample confirmed in memory. Confirm a second, newer frame.",
        "已在記憶體中確認一個樣本。請在較新的影格再確認一個。",
        "已在記憶體中確認一個樣本。請在較新的影格再確認一次。",
        "已在内存中确认一个样本。请在较新的帧再确认一个。",
    ),
    "At least two samples confirmed. Resume then pause on another frame before reading.": (
        "At least two samples confirmed. Resume then pause on another frame before reading.",
        "已確認至少兩個樣本。請恢復預覽，再暫停於另一影格後讀取。",
        "已確認至少兩個樣本。請恢復預覽，再暫停於另一個影格後讀取。",
        "已确认至少两个样本。请恢复预览，再暂停于另一帧后读取。",
    ),
    "Confirm samples from two newer frames before reading.": (
        "Confirm samples from two newer frames before reading.",
        "讀取前，請在兩個較新的影格確認樣本。",
        "讀取前，請在兩個較新的影格確認樣本。",
        "读取前，请在两个较新的帧中确认样本。",
    ),
    "Resume then pause on another frame before reading.": (
        "Resume then pause on another frame before reading.",
        "請恢復預覽，再暫停於另一影格後讀取。",
        "請恢復預覽，再暫停於另一影格後讀取。",
        "请恢复预览，再暂停于另一帧后读取。",
    ),
    "Resume then pause on a later frame before comparing values.": (
        "Resume then pause on a later frame before comparing values.",
        "比較數值前，請恢復預覽並暫停於較新的影格。",
        "比較數值前，請恢復預覽並暫停於較新的影格。",
        "比较数值前，请恢复预览并暂停于较新的帧。",
    ),
    "The digits could not be read from this frame.": (
        "The digits could not be read from this frame.",
        "無法從此影格讀取數字。",
        "無法從此影格讀取數字。",
        "无法从此帧读取数字。",
    ),
    "Digit samples conflict. Confirm samples again for this region.": (
        "Digit samples conflict. Confirm samples again for this region.",
        "數字樣本互相矛盾。請重新確認此區域的樣本。",
        "數字樣本互相矛盾。請重新確認此區域的樣本。",
        "数字样本互相矛盾。请重新确认此区域的样本。",
    ),
    "Last sample removed. Resume and pause on a newer frame.": (
        "Last sample removed. Resume and pause on a newer frame.",
        "最後一筆樣本已撤回。請恢復預覽，並在較新的影格暫停。",
        "最後一筆樣本已撤回。請恢復預覽，並在較新的影格暫停。",
        "最后一条样本已撤销。请恢复预览，并在较新的帧暂停。",
    ),
    "Digit samples conflict. Undo a mistaken sample or clear and teach this region again.": (
        "Digit samples conflict. Undo a mistaken sample or clear and teach this region again.",
        "數字樣本互相矛盾。請撤回錯誤樣本，或清除後重新教學此區域。",
        "數字樣本互相矛盾。請撤回錯誤樣本，或清除後重新教學此區域。",
        "数字样本互相矛盾。请撤销错误样本，或清除后重新教学此区域。",
    ),
    "One or more digits are unknown. Confirm more samples before comparing.": (
        "One or more digits are unknown. Confirm more samples before comparing.",
        "一個或多個數字仍未知。比較前請確認更多樣本。",
        "一個或多個數字仍未知。比較前請確認更多樣本。",
        "一个或多个数字仍未知。比较前请确认更多样本。",
    ),
    "The reading scope changed. Confirm samples again.": (
        "The reading scope changed. Confirm samples again.",
        "讀取範圍已變更。請重新確認樣本。",
        "讀取範圍已變更。請重新確認樣本。",
        "读取范围已更改。请重新确认样本。",
    ),
    "Read {0}. Resume then pause on another frame to compare.": (
        "Read {0}. Resume then pause on another frame to compare.",
        "讀取結果：{0}。請恢復預覽，再暫停於另一影格以進行比較。",
        "讀取結果：{0}。請恢復預覽，再暫停於另一影格以進行比較。",
        "读取结果：{0}。请恢复预览，再暂停于另一帧以进行比较。",
    ),
    "Read {0}. Choose Compare values to see the change.": (
        "Read {0}. Choose Compare values to see the change.",
        "讀取結果：{0}。請選擇「比較數值」查看變化。",
        "讀取結果：{0}。請選擇「比較數值」查看變化。",
        "读取结果：{0}。请选择“比较数值”查看变化。",
    ),
    "The value is a local reading, not general OCR or an event history.": (
        "The value is a local reading, not general OCR or an event history.",
        "此數值是本機讀取結果，不是通用 OCR 或事件歷程。",
        "此數值是本機讀取結果，不是通用 OCR 或事件歷程。",
        "此数值是本地读取结果，不是通用 OCR 或事件历史。",
    ),
    "The reading scope changed. Read a new frame after confirming samples.": (
        "The reading scope changed. Read a new frame after confirming samples.",
        "讀取範圍已變更。請重新確認樣本後讀取新影格。",
        "讀取範圍已變更。請重新確認樣本後讀取新影格。",
        "读取范围已更改。请重新确认样本后读取新帧。",
    ),
    "Value change: {0} − {1} = {2}": (
        "Value change: {0} − {1} = {2}",
        "數值變化：{0} − {1} = {2}",
        "數值變化：{0} − {1} = {2}",
        "数值变化：{0} − {1} = {2}",
    ),
    "Both values were read from separate, newer frames in this scope.": (
        "Both values were read from separate, newer frames in this scope.",
        "兩個數值分別從此範圍內較新的不同影格讀取。",
        "兩個數值分別從此範圍內較新的不同影格讀取。",
        "两个数值分别从此范围内较新的不同帧读取。",
    ),
    "Digit samples, region, and readings were cleared from memory.": (
        "Digit samples, region, and readings were cleared from memory.",
        "數字樣本、區域及讀取結果已從記憶體清除。",
        "數字樣本、區域及讀取結果已從記憶體清除。",
        "数字样本、区域及读取结果已从内存清除。",
    ),
    "Cell count or direction changed. Confirm samples again.": (
        "Cell count or direction changed. Confirm samples again.",
        "格數或方向已變更。請重新確認樣本。",
        "格數或方向已變更。請重新確認樣本。",
        "格数或方向已更改。请重新确认样本。",
    ),
    "Region: {0}": ("Region: {0}", "區域：{0}", "區域：{0}", "区域：{0}"),
    "Region selected. Choose cells and direction, then confirm samples.": (
        "Region selected. Choose cells and direction, then confirm samples.",
        "已選取區域。請選擇格數及方向，再確認樣本。",
        "已選取區域。請選擇格數及方向，再確認樣本。",
        "已选择区域。请选择格数和方向，再确认样本。",
    ),
    "Select a digit region in the paused preview first.": (
        "Select a digit region in the paused preview first.",
        "請先在已暫停的預覽中選取數字區域。",
        "請先在已暫停的預覽中選取數字區域。",
        "请先在已暂停的预览中选择数字区域。",
    ),
    "The reading scope changed. Select a region and confirm samples again.": (
        "The reading scope changed. Select a region and confirm samples again.",
        "讀取範圍已變更。請重新選取區域並確認樣本。",
        "讀取範圍已變更。請重新選取區域並確認樣本。",
        "读取范围已更改。请重新选择区域并确认样本。",
    ),
    "The selected region no longer fits the current frame.": (
        "The selected region no longer fits the current frame.",
        "所選區域已不再符合目前影格。",
        "所選區域已不再符合目前影格。",
        "所选区域已不再适用于当前帧。",
    ),
    "The frame or scope changed. Results were cleared.": (
        "The frame or scope changed. Results were cleared.",
        "影格或範圍已變更。結果已清除。",
        "影格或範圍已變更。結果已清除。",
        "帧或范围已更改。结果已清除。",
    ),
    "The selected digit region is invalid.": (
        "The selected digit region is invalid.",
        "所選數字區域無效。",
        "所選數字區域無效。",
        "所选数字区域无效。",
    ),
    "Enter exactly one ASCII digit for each cell.": (
        "Enter exactly one ASCII digit for each cell.",
        "每格請輸入剛好一個 ASCII 數字。",
        "每格請輸入剛好一個 ASCII 數字。",
        "每格请输入恰好一个 ASCII 数字。",
    ),
    "Resume then pause on a newer frame before this operation.": (
        "Resume then pause on a newer frame before this operation.",
        "執行此操作前，請恢復預覽並暫停於較新的影格。",
        "執行此操作前，請恢復預覽並暫停於較新的影格。",
        "执行此操作前，请恢复预览并暂停于较新的帧。",
    ),
    "Only 1–8 cells with supported pixel dimensions are available.": (
        "Only 1–8 cells with supported pixel dimensions are available.",
        "只支援 1–8 格及指定像素尺寸。",
        "只支援 1–8 格及指定像素尺寸。",
        "仅支持 1–8 格及指定像素尺寸。",
    ),
    "The digit-strip operation was not accepted.": (
        "The digit-strip operation was not accepted.",
        "數字列操作未獲接受。",
        "數字列操作未獲接受。",
        "数字带操作未获接受。",
    ),
}

_REUSED_MESSAGES = {
    "Clear": ("Clear", "清除", "清除", "清除"),
    "Direction": ("Direction", "方向", "方向", "方向"),
    "Left to right": ("Left to right", "由左至右", "由左至右", "从左到右"),
    "Right to left": ("Right to left", "由右至左", "由右至左", "从右到左"),
}


class DigitStripLanguageTests(unittest.TestCase):
    def test_all_digit_strip_messages_are_registered_for_five_languages(self):
        self.assertEqual(len(_CODES), 5)
        self.assertFalse(set(_EXPECTED_MESSAGES).intersection(_REUSED_MESSAGES))
        self.assertNotIn(
            "Confirmed {0} cells in memory. Resume then pause on another frame before reading.",
            monitor_messages,
        )
        self.assertNotIn(
            "Confirmed {0} cells in memory. Resume then pause on another frame before reading.",
            language.MESSAGES,
        )
        self.assertFalse(set(_EXPECTED_MESSAGES) - set(monitor_messages))
        self.assertFalse(set(_EXPECTED_MESSAGES) - set(language.MESSAGES))
        self.assertFalse(set(_REUSED_MESSAGES) - set(language.MESSAGES))

        for english, translations in _EXPECTED_MESSAGES.items():
            with self.subTest(english=english):
                self.assertEqual(monitor_messages[english], translations)
                self.assertEqual(len(translations), 4)
                for code in _CODES:
                    expected = (
                        _EN_US_EXPECTED_OVERRIDES.get(english, english)
                        if code == "en-US" else translations[_LANGUAGE_INDEX[code]]
                    )
                    with self.subTest(language=code):
                        self.assertEqual(language.text(english, code), expected)
        for english, translations in _REUSED_MESSAGES.items():
            with self.subTest(reused=english):
                self.assertEqual(language.MESSAGES[english], translations)
                for code in _CODES:
                    expected = english if code == "en-US" else translations[_LANGUAGE_INDEX[code]]
                    with self.subTest(language=code):
                        self.assertEqual(language.text(english, code), expected)

    def test_digit_templates_preserve_dynamic_values_and_leading_zeroes(self):
        cases = (
            ("Enter exactly {0} ASCII digits, one for each cell.", ("4",)),
            ("Read {0}. Resume then pause on another frame to compare.", ("0007",)),
            ("Read {0}. Choose Compare values to see the change.", ("0007",)),
            ("Region: {0}", ("(12, 20, 84, 40) px",)),
            ("Value change: {0} − {1} = {2}", ("0012", "0007", "+0005")),
            ("Value change: {0} − {1} = {2}", ("0001", "0011", "-0010")),
            ("Value change: {0} − {1} = {2}", ("0000", "0000", "+0000")),
        )
        for code in _CODES:
            for template, values in cases:
                english = template.format(*values)
                localized_template = language.text(template, code)
                expected = localized_template.format(*values)
                with self.subTest(language=code, template=template):
                    self.assertEqual(language.text(english, code), expected)

        for code in _CODES:
            with self.subTest(language=code, raw_digits=True):
                self.assertEqual(language.text("0007", code), "0007")
                for coordinate_label in ("x0", "y0", "x1", "y1"):
                    self.assertEqual(language.text(coordinate_label, code), coordinate_label)

    def test_digit_templates_follow_sequential_language_changes(self):
        previous = language.current()
        cases = (
            ("Enter exactly {0} ASCII digits, one for each cell.", ("4",)),
            ("Read {0}. Resume then pause on another frame to compare.", ("0007",)),
            ("Read {0}. Choose Compare values to see the change.", ("0007",)),
            ("Region: {0}", ("(12, 20, 84, 40) px",)),
            ("Value change: {0} − {1} = {2}", ("0012", "0007", "+0005")),
            ("Value change: {0} − {1} = {2}", ("0001", "0011", "-0010")),
            ("Value change: {0} − {1} = {2}", ("0000", "0000", "+0000")),
            ("Coordinates changed. Apply the region before confirming, reading or comparing digits.", ()),
            ("Digit samples conflict. Undo a mistaken sample or clear and teach this region again.", ()),
            ("Coordinates changed. Restore them to keep the samples. Applying a region clears the samples.", ()),
        )
        try:
            for code in _CODES:
                language.select(code)
                for template, values in cases:
                    with self.subTest(language=code, template=template):
                        expected = language.text(template).format(*values)
                        self.assertEqual(language.text(template.format(*values)), expected)
        finally:
            language.select(previous)

    def test_short_templates_reject_non_numeric_or_unbounded_values(self):
        invalid = (
            "Enter exactly 9 ASCII digits, one for each cell.",
            "Enter exactly ９ ASCII digits, one for each cell.",
            "Read confidential. Resume then pause on another frame to compare.",
            "Region: personal notes",
            "Region: (12, 20, 10000, 40) px",
            "Value change: 0012 − 0007 = +0004",
        )
        for code in _CODES:
            for value in invalid:
                with self.subTest(language=code, value=value):
                    self.assertEqual(language.text(value, code), value)

    def test_region_cancel_key_matches_panel_source_and_us_display(self):
        source = (
            SOURCE_ROOT / "src" / "python" / "shadowplayer_worker" / "app"
            / "digit_strip_ui.py"
        )
        panel_text = source.read_text(encoding="utf-8")
        message = "Region selection was cancelled."
        self.assertIn('self._set_status("Region selection was cancelled.")', panel_text)
        self.assertIn(message, language.MESSAGES)
        self.assertEqual(language.text(message, "en-US"), "Region selection was canceled.")

    def test_new_templates_use_matching_contiguous_plain_placeholders(self):
        for english, translations in _EXPECTED_MESSAGES.items():
            signature = language._placeholder_signature(english)
            expected = tuple(str(index) for index in range(len(signature)))
            self.assertEqual(tuple(sorted(signature, key=int)), expected)
            for translated in translations:
                with self.subTest(english=english, translated=translated):
                    self.assertEqual(language._placeholder_signature(translated), signature)


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_SourceCode04
