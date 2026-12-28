"""Display language core and UI adapter contract tests. OpenAI-Codex."""

from collections import Counter
from pathlib import Path
from string import Formatter
import sys
import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest

SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app import display_language as language
from shadowplayer_worker.app import display_language_ui as language_ui


class DisplayLanguageCoreTests(unittest.TestCase):
    def setUp(self):
        self.previous_language = language.current()

    def tearDown(self):
        language.select(self.previous_language)

    def test_default_language_and_exact_option_names(self):
        source = Path(language.__file__).read_text(encoding="utf-8")
        self.assertIn('_CURRENT_LANGUAGE = "en-US"', source)
        self.assertEqual(
            tuple(language.LANGUAGE_NAMES.items()),
            (
                ("en-GB", "English (UK)"),
                ("en-US", "English (US)"),
                ("zh-HK", "繁體中文（香港）"),
                ("zh-TW", "繁體中文（台灣）"),
                ("zh-CN", "简体中文"),
            ),
        )

    def test_home_guidance_switches_languages_without_translating_user_values(self):
        # OpenAI-Codex_SourceCode03: only the four fixed Home messages are localized.
        expected = {
            (
                "Teach a local model in Signal Catch and try it without "
                "sharing your screen or connecting to AI."
            ): (
                "在 Signal Catch 用示範訓練本機模型並試用，無需分享畫面或連接 AI。",
                "在 Signal Catch 透過示範訓練本機模型並試用，無須分享畫面或連線至 AI。",
                "在 Signal Catch 通过示范训练并试用本地模型，无需共享屏幕或连接 AI。",
            ),
            (
                "Game Monitor uses one window you approve or, where supported, "
                "one image of a selected screen area. It does not record controls from other apps."
            ): (
                "遊戲監察會使用你授權的一個視窗，或在支援的環境下使用所選螢幕範圍的一張影像。它不會記錄其他應用程式的操作。",
                "遊戲監控會使用你授權的一個視窗，或在支援的環境下使用選取螢幕區域的一張影像。它不會記錄其他應用程式的操作。",
                "游戏监控会使用你授权的一个窗口，或在支持的环境下使用所选屏幕区域的一张图像。它不会记录其他应用的操作。",
            ),
            (
                "Teach Signal Catch locally, or label examples in an approved view. "
                "AI reviews need your confirmation. ShadowPlayer does not take over a game."
            ): (
                "可在本機為 Signal Catch 示範，或在已授權的畫面中標註示例。AI 覆核須由你確認。ShadowPlayer 不會接管遊戲。",
                "可在本機為 Signal Catch 示範，或在已授權的畫面中標註範例。AI 檢閱須經你確認。ShadowPlayer 不會接管遊戲。",
                "可在本地为 Signal Catch 进行示范，或在已授权的画面中标注示例。AI 审阅需要你确认。ShadowPlayer 不会接管游戏。",
            ),
            (
                "For a selected window, you can confirm one direction at a time. "
                "The game may ignore it. AI suggestions never send input."
            ): (
                "對於已選視窗，每次只可確認一個方向。遊戲可能會忽略該方向。AI 建議不會送出任何輸入。",
                "針對選取的視窗，每次只能確認一個方向。遊戲可能會忽略該方向。AI 建議不會送出任何輸入。",
                "对于选定的窗口，每次只能确认一个方向。游戏可能会忽略该方向。AI 建议不会发送任何输入。",
            ),
        }
        for english, chinese in expected.items():
            self.assertEqual(language.MESSAGES[english], (english, *chinese))
        locales = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN", "en-US")
        for code in locales:
            language.select(code)
            self.assertEqual(language.current(), code)
            for english, chinese in expected.items():
                with self.subTest(language=code, source=english):
                    localized = {
                        "zh-HK": chinese[0], "zh-TW": chinese[1], "zh-CN": chinese[2],
                    }.get(code, english)
                    self.assertEqual(language.text(english), localized)
                    self.assertEqual(language.text(english, code), localized)
                    self.assertTrue(localized.strip())
                    self.assertNotIn("{", localized)
                    user_value = english + " · visitor colour-cancelled {0}"
                    self.assertEqual(language.text(user_value), user_value)
                    self.assertEqual(
                        language.lines(english + "\r\n" + user_value),
                        localized + "\r\n" + user_value,
                    )

    def test_required_navigation_and_action_terms(self):
        expected = {
            "Home": ("Home", "首頁", "首頁", "首页"),
            "Game Monitor": ("Game Monitor", "遊戲監察", "遊戲監控", "游戏监控"),
            "Teach": ("Teach", "示範教學", "示範教學", "示范教学"),
            "Imitate": ("Imitate", "模仿", "模仿", "模仿"),
            "AI assist": ("AI assist", "AI 輔助", "AI 輔助", "AI 辅助"),
            # OpenAI-Codex_SourceCode05: verify optional AI labels.
            "Coming soon": ("Coming soon", "即將推出", "即將推出", "即将推出"),
            "Teach Signal Catch locally, or label examples in an approved view. AI assist is coming soon. ShadowPlayer does not take over a game.": (
                "Teach Signal Catch locally, or label examples in an approved view. AI assist is coming soon. ShadowPlayer does not take over a game.",
                "在本機進行 Signal Catch 示範教學，或在已授權的畫面中標註範例。AI 輔助即將推出。ShadowPlayer 不會接管遊戲。",
                "在本機進行 Signal Catch 示範教學，或在經授權的畫面中標記範例。AI 輔助即將推出。ShadowPlayer 不會接管遊戲。",
                "在本地进行 Signal Catch 示范教学，或在已授权的画面中标注示例。AI 辅助即将推出。ShadowPlayer 不会接管游戏。",
            ),
            "AI assist · Coming soon": ("AI assist · Coming soon", "AI 輔助 · 即將推出", "AI 輔助 · 即將推出", "AI 辅助 · 即将推出"),
            "AI assist is optional. Teach, Imitate and Learning data work without a local or cloud AI model.": ("AI assist is optional. Teach, Imitate and Learning data work without a local or cloud AI model.", "AI 輔助為選用功能。示範教學、模仿及學習資料無需本機或雲端 AI 模型亦可使用。", "AI 輔助為選用功能。示範教學、模仿與學習資料無須本機或雲端 AI 模型即可使用。", "AI 辅助为可选功能。示范教学、模仿和学习数据无需本地或云端 AI 模型即可使用。"),
            "Learning data": ("Learning data", "學習資料", "學習資料", "学习数据"),
            "Settings": ("Settings", "設定", "設定", "设置"),
            "Save": ("Save", "儲存", "儲存", "保存"),
            "Cancel": ("Cancel", "取消", "取消", "取消"),
            "Apply": ("Apply", "套用", "套用", "应用"),
        }
        for english, translations in expected.items():
            with self.subTest(english=english):
                self.assertEqual(language.MESSAGES[english], translations)

    # OpenAI-Codex_SourceCode04: check the exact editor labels and shortcut hint in all five locales.
    def test_workspace_editor_menu_and_focus_hint_are_localized(self):
        from shadowplayer_worker.app.locale_workspace import MESSAGES as workspace_messages

        expected = {
            "Undo": ("Undo", "復原", "復原", "撤销"),
            "Redo": ("Redo", "重做", "重做", "重做"),
            "Cut": ("Cut", "剪下", "剪下", "剪切"),
            "Copy": ("Copy", "複製", "複製", "复制"),
            "Paste": ("Paste", "貼上", "貼上", "粘贴"),
            "Select all": ("Select all", "全選", "全選", "全选"),
            "Tab indents. Ctrl+Tab moves forward. Ctrl+Shift+Tab moves back.": (
                "Tab indents. Ctrl+Tab moves forward. Ctrl+Shift+Tab moves back.",
                "按 Tab 縮排。按 Ctrl+Tab 將焦點移到下一個控制項。按 Ctrl+Shift+Tab 將焦點移回上一個控制項。",
                "按 Tab 縮排。按 Ctrl+Tab 將焦點移至下一個控制項。按 Ctrl+Shift+Tab 將焦點移至上一個控制項。",
                "按 Tab 缩进。按 Ctrl+Tab 将焦点移到下一个控件。按 Ctrl+Shift+Tab 将焦点移到上一个控件。",
            ),
        }
        codes = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        for key, translations in expected.items():
            self.assertEqual(workspace_messages[key], translations)
            for code, text in zip(codes, (key, *translations), strict=True):
                with self.subTest(key=key, code=code):
                    self.assertEqual(language.text(key, code), text)

    def test_stale_numeric_reading_uses_the_shared_feedback_translation(self):
        # Exercise the full merged display catalogue. OpenAI-Codex_SourceCode05.
        english = "This reading is older than the latest confirmed reading. The newer baseline was kept."
        expected = {
            "en-US": english,
            "en-GB": english,
            "zh-HK": "此讀數早於最新已確認讀數。已保留較新的基準。",
            "zh-TW": "此讀數早於最新已確認讀數。已保留較新的基準。",
            "zh-CN": "此读数早于最新已确认读数。已保留较新的基准。",
        }
        for code, translated in expected.items():
            with self.subTest(code=code):
                self.assertEqual(language.text(english, code), translated)

    # OpenAI-Codex_SourceCode02
    def test_vision_and_provider_guidance_is_registered_in_all_five_languages(self):
        codes = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        expected = {
            "Open Game Monitor to review the retained image before allowing a vision request.": (
                "Open Game Monitor to review the retained image before allowing a vision request.",
                "Open Game Monitor to review the retained image before allowing a vision request.",
                "請開啟「遊戲監察」，檢視保留的影像，再允許 Vision 請求。",
                "請開啟「遊戲監控」，檢視保留的影像後，再允許 Vision 請求。",
                "请打开“游戏监控”，查看保留的图像后，再允许 Vision 请求。",
            ),
            "No usable pixels are visible. Open Game Monitor and select a region with visible pixels.": (
                "No usable pixels are visible. Open Game Monitor and select a region with visible pixels.",
                "No usable pixels are visible. Open Game Monitor and select a region with visible pixels.",
                "目前畫面沒有可用像素。請開啟「遊戲監察」並選取有可見像素的範圍。",
                "目前畫面沒有可用像素。請開啟「遊戲監控」並選取有可見像素的區域。",
                "当前画面没有可用像素。请打开“游戏监控”并选择有可见像素的区域。",
            ),
            "To use the ready PlayStyle model, open Imitate and select PlayStyle (position model).": (
                "To use the ready PlayStyle model, open Imitate and select PlayStyle (position model).",
                "To use the ready PlayStyle model, open Imitate and select PlayStyle (position model).",
                "如要使用已就緒的 PlayStyle 模型，請開啟「模仿」並選擇「PlayStyle（位置模型）」。",
                "若要使用已就緒的 PlayStyle 模型，請開啟「模仿」並選擇「PlayStyle（位置模型）」。",
                "要使用已就绪的 PlayStyle 模型，请打开“模仿”并选择“PlayStyle（位置模型）”。",
            ),
            "Check that a supported local model is installed for this Ollama endpoint, then choose List installed local models again.": (
                "Check that a supported local model is installed for this Ollama endpoint, then choose List installed local models again.",
                "Check that a supported local model is installed for this Ollama endpoint, then choose List installed local models again.",
                "請確認已為此 Ollama 端點安裝受支援的本機模型，再選擇「列出已安裝的本機模型」。",
                "請確認此 Ollama 端點已安裝支援的本機模型，再選擇「列出已安裝的本機模型」。",
                "请确认此 Ollama 端点已安装受支持的本地模型，再选择“列出已安装的本地模型”。",
            ),
            "The AI review timed out before sending. No image or observation was sent.": (
                "The AI review timed out before sending. No image or observation was sent.",
                "The AI review timed out before sending. No image or observation was sent.",
                "AI 檢視在傳送前已逾時。未傳送影像或觀察資料。",
                "AI 檢視在送出前已逾時。未送出影像或觀察資料。",
                "AI 检查在发送前已超时。未发送图像或观察数据。",
            ),
            "ShadowPlayer stopped waiting for the AI review. The provider may have received this request. Late replies will be ignored.": (
                "ShadowPlayer stopped waiting for the AI review. The provider may have received this request. Late replies will be ignored.",
                "ShadowPlayer stopped waiting for the AI review. The provider may have received this request. Late replies will be ignored.",
                "ShadowPlayer 已停止等候 AI 檢視結果。供應商可能已收到這項請求。稍後收到的回應會被忽略。",
                "ShadowPlayer 已停止等待 AI 檢視結果。供應商可能已收到這項請求。稍後收到的回應會被忽略。",
                "ShadowPlayer 已停止等待 AI 检查结果。供应商可能已收到此请求。之后收到的回复将被忽略。",
            ),
            "Previous authorized requests are still completing. No request was sent.": (
                "Previous authorized requests are still completing. No request was sent.",
                "Previous authorised requests are still completing. No request was sent.",
                "先前已授權的請求仍在處理中。本次請求未傳送。",
                "先前已授權的請求仍在處理中。本次請求未送出。",
                "先前已授权的请求仍在处理中。本次请求未发送。",
            ),
        }
        for english, translations in expected.items():
            self.assertIn(english, language.MESSAGES)
            for code, translated in zip(codes, translations, strict=True):
                with self.subTest(message=english, language=code):
                    self.assertEqual(language.text(english, code), translated)


    # OpenAI-Codex_SourceCode02
    def test_ai_assist_next_steps_use_exact_copy_in_all_five_languages(self):
        codes = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        expected = {
            "Text mode is configured. Reading an image requires Vision mode.": (
                "Text mode is configured. Reading an image requires Vision mode.",
                "Text mode is configured. Reading an image requires Vision mode.",
                "已設定文字模式。讀取影像需要 Vision 模式。",
                "已設定文字模式。讀取影像須使用 Vision 模式。",
                "已配置文本模式。读取图像需要 Vision 模式。",
            ),
            "No AI result yet. Review the current frame and confirm each request.": (
                "No AI result yet. Review the current frame and confirm each request.",
                "No AI result yet. Review the current frame and confirm each request.",
                "尚未有 AI 結果。請檢視目前的影格，並逐次確認每項請求。",
                "尚無 AI 結果。請檢視目前影格，並逐次確認每個請求。",
                "尚无 AI 结果。请查看当前帧，并逐一确认每个请求。",
            ),
            "Choose a model in Configure AI… before requesting a review.": (
                "Choose a model in Configure AI… before requesting a review.",
                "Choose a model in Configure AI… before requesting a review.",
                "請先在「設定 AI…」選擇模型，再提出檢視請求。",
                "請先在「設定 AI…」選取模型，再提出檢視請求。",
                "请先在“配置 AI…”中选择模型，再请求检查。",
            ),
            "No AI result. Configure a provider and explicitly confirm each request.": (
                "No AI result. Configure a provider and explicitly confirm each request.",
                "No AI result. Configure a provider and explicitly confirm each request.",
                "尚無 AI 結果。請設定供應商，並逐次明確確認每個請求。",
                "尚無 AI 結果。請設定供應商，並逐次明確確認每個請求。",
                "尚无 AI 结果。请配置供应商，并逐次明确确认每个请求。",
            ),
        }
        for english, translations in expected.items():
            self.assertIn(english, language.MESSAGES)
            for code, translated in zip(codes, translations, strict=True):
                with self.subTest(message=english, language=code):
                    self.assertEqual(language.text(english, code), translated)
                    language.select(code)
                    self.assertEqual(language.text(english), translated)

    def test_local_model_diagnostics_are_registered_and_fixed_for_all_languages(self):
        # OpenAI-Codex_SourceCode03: compare settings and historical status in all locales.
        from shadowplayer_worker.app.locale_models import MESSAGES as model_messages
        from shadowplayer_worker.providers.ai_assist import (
            HistoricalReviewFailureCode,
            historical_review_failure_message,
        )
        from shadowplayer_worker.providers.ollama_local import (
            OllamaLocalDiagnosticReason,
            OllamaLocalError,
        )

        expected = {
            OllamaLocalDiagnosticReason.CONNECTION_FAILED: (
                "The local connection failed during model verification. No chat request was sent.",
                "本機連線在模型核實期間失敗。未發出聊天請求。",
                "本機連線在模型驗證期間失敗。未送出聊天請求。",
                "本地连接在模型核验期间失败。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.TIMED_OUT: (
                "The local metadata check timed out. No chat request was sent.",
                "本機模型中繼資料核實逾時。未發出聊天請求。",
                "本機模型中繼資料驗證逾時。未送出聊天請求。",
                "本地模型元数据核验超时。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.HTTP_REJECTED: (
                "The local endpoint returned a non-success HTTP status during model verification. No chat request was sent.",
                "本機端點在模型核實期間回傳非成功的 HTTP 狀態。未發出聊天請求。",
                "本機端點在模型驗證期間回傳非成功的 HTTP 狀態。未送出聊天請求。",
                "本地端点在模型核验期间返回非成功 HTTP 状态。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.RESPONSE_INVALID: (
                "The local endpoint returned invalid or unsupported model metadata, or exceeded a response limit. No chat request was sent.",
                "本機端點回傳無效或不支援的模型中繼資料，或回應超出限制。未發出聊天請求。",
                "本機端點回傳無效或不支援的模型中繼資料，或回應超出限制。未送出聊天請求。",
                "本地端点返回无效或不支持的模型元数据，或响应超出限制。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.MODEL_NOT_UNIQUELY_VERIFIED: (
                "No unique verified matching model was found in the installed model list. No chat request was sent.",
                "在已安裝模型清單中找不到唯一可核實的相符模型。未發出聊天請求。",
                "在已安裝模型清單中找不到唯一可驗證的相符模型。未送出聊天請求。",
                "在已安装模型列表中找不到唯一可验证的匹配模型。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.MODEL_NOT_FOUND: (
                "The selected model was not found in the local model list. "
                "Refresh the list and check the model name and tag. No chat request was sent.",
                "本機模型清單沒有相符項目。請重新列出本機模型，核對模型名稱和標籤。未發出聊天請求。",
                "本機模型清單中沒有相符的項目。請重新列出本機模型，確認模型名稱與標籤。未送出聊天請求。",
                "本地模型列表中没有匹配项。请重新列出本地模型，核对模型名称和标签。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.MODEL_MATCH_AMBIGUOUS: (
                "More than one model entry matched the local selection. "
                "Refresh the local model list and choose a unique name with its tag. No chat request was sent.",
                "本機模型清單有多個相符項目。請重新列出本機模型，選擇唯一且含標籤的完整名稱。未發出聊天請求。",
                "本機模型清單中有多個相符的項目。請重新列出本機模型，選擇唯一且包含標籤的完整名稱。未送出聊天請求。",
                "本地模型列表中有多个匹配项。请重新列出本地模型，选择唯一且包含标签的完整名称。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.MODEL_IDENTITY_CHANGED: (
                "The selected model identity changed after verification. Select it again before sending. No chat request was sent.",
                "核實後所選模型的身分已變更。請在傳送前重新選取。未發出聊天請求。",
                "驗證後所選模型的身分已變更。請在送出前重新選取。未送出聊天請求。",
                "核验后所选模型的身份已更改。请在发送前重新选择。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.LOCALITY_UNVERIFIED: (
                "The selected model could not be verified as local. No chat request was sent.",
                "無法核實所選模型為本機模型。未發出聊天請求。",
                "無法驗證所選模型為本機模型。未送出聊天請求。",
                "无法核实所选模型为本地模型。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.REQUIRED_CAPABILITY_MISSING: (
                "The selected local model does not support a required capability for this request. No chat request was sent.",
                "所選本機模型不支援此請求所需的能力。未發出聊天請求。",
                "所選本機模型不支援此請求所需的能力。未送出聊天請求。",
                "所选本地模型缺少此请求所需的能力。未发送聊天请求。",
            ),
            OllamaLocalDiagnosticReason.CHECK_UNKNOWN: (
                "The local model check failed without a safe classification. No chat request was sent.",
                "本機模型核實失敗，無法安全分類。未發出聊天請求。",
                "本機模型驗證失敗，無法安全分類。未送出聊天請求。",
                "本地模型核验失败，无法安全分类。未发送聊天请求。",
            ),
        }
        self.assertEqual(set(OllamaLocalDiagnosticReason), set(expected))
        codes = {
            "en-US": None,
            "en-GB": 0,
            "zh-HK": 1,
            "zh-TW": 2,
            "zh-CN": 3,
        }
        for reason, translations in expected.items():
            with self.subTest(reason=reason):
                error = OllamaLocalError(
                    "synthetic detail must not appear",
                    diagnostic_reason=reason,
                )
                english = str(error)
                self.assertEqual(model_messages[english], translations)
                self.assertIn("No chat request was sent.", english)
                self.assertNotIn("synthetic detail must not appear", english)
                for code, index in codes.items():
                    expected_text = english if index is None else translations[index]
                    with self.subTest(language=code):
                        self.assertEqual(language.text(english, code), expected_text)
                        self.assertNotIn("synthetic detail must not appear", expected_text)

        history_codes = {
            OllamaLocalDiagnosticReason.MODEL_NOT_FOUND: HistoricalReviewFailureCode.PRE_SEND_MODEL_NOT_FOUND,
            OllamaLocalDiagnosticReason.MODEL_MATCH_AMBIGUOUS:
                HistoricalReviewFailureCode.PRE_SEND_MODEL_MATCH_AMBIGUOUS,
        }
        history_suffixes = {
            "zh-HK": "資料沒有變更。",
            "zh-TW": "資料沒有變更。",
            "zh-CN": "数据未更改。",
        }
        for reason, failure_code in history_codes.items():
            english = historical_review_failure_message(failure_code.value)
            self.assertEqual(english, expected[reason][0])
            message = english + " No data was changed."
            self.assertIn(message, language.MESSAGES)
            for code, index in codes.items():
                rendered = english if index is None else expected[reason][index]
                with self.subTest(reason=reason, language=code, historical=True):
                    self.assertEqual(
                        language.text(message, code),
                        rendered + history_suffixes.get(code, " No data was changed."),
                    )

        user_text = "Unregistered local model text: synthetic-value"
        self.assertNotIn(user_text, model_messages)
        for code in codes:
            with self.subTest(language=code, unknown=True):
                self.assertEqual(language.text(user_text, code), user_text)

    def test_ollama_local_list_distinguishes_empty_and_withheld_entries_in_all_languages(self):
        # OpenAI-Codex_SourceCode03: verify complete output from the Configure AI formatter.
        from shadowplayer_worker.app.scope_preview import _ollama_local_list_status

        english = (
            "Installed local models verified: 2. Select one and choose Use selected local model. "
            "No model was selected automatically.",
            "No installed models were reported. No model was selected.",
            "No installed model could be verified as local. No model was selected.",
            "One unverified entry was withheld.",
            "3 unverified entries were withheld.",
            "Check that a supported local model is installed for this Ollama endpoint, "
            "then choose List installed local models again.",
        )
        expected = {
            "en-US": english,
            "en-GB": english,
            "zh-HK": (
                "已核實 2 個已安裝的本機模型。請選取一個，再選擇「使用所選本機模型」。系統沒有自動選取模型。",
                "未收到任何已安裝模型的資料。沒有選取任何模型。",
                "沒有任何已安裝模型可核實為本機模型。沒有選取任何模型。",
                "有 1 個未能核實的項目未列出。",
                "有 3 個未能核實的項目未列出。",
                "請確認已為此 Ollama 端點安裝受支援的本機模型，再選擇「列出已安裝的本機模型」。",
            ),
            "zh-TW": (
                "已驗證 2 個已安裝的本機模型。請選取一個，再選擇「使用所選本機模型」。系統沒有自動選取模型。",
                "未回報任何已安裝的模型。沒有選取任何模型。",
                "沒有任何已安裝模型可核實為本機模型。沒有選取任何模型。",
                "有 1 個未通過驗證的項目未列出。",
                "有 3 個未通過驗證的項目未列出。",
                "請確認此 Ollama 端點已安裝支援的本機模型，再選擇「列出已安裝的本機模型」。",
            ),
            "zh-CN": (
                "已核验 2 个已安装的本地模型。请选择一个，再选择“使用所选本地模型”。系统没有自动选择模型。",
                "未报告任何已安装的模型。没有选择任何模型。",
                "没有任何已安装模型可核实为本地模型。没有选择任何模型。",
                "有 1 个未能核验的条目未列出。",
                "有 3 个未能核验的条目未列出。",
                "请确认此 Ollama 端点已安装受支持的本地模型，再选择“列出已安装的本地模型”。",
            ),
        }
        self.assertEqual(set(expected), set(language.LANGUAGE_NAMES))
        # OpenAI-Codex_SourceCode02: keep guidance on all zero-result paths only.
        for code, (listed, empty, unverified, single, multiple, guidance) in expected.items():
            cases = (
                (2, 0, listed), (2, 1, f"{listed} {single}"), (2, 3, f"{listed} {multiple}"),
                (0, 0, f"{empty} {guidance}"),
                (0, 1, f"{unverified} {single} {guidance}"),
                (0, 3, f"{unverified} {multiple} {guidance}"),
            )
            for verified_count, withheld_count, message in cases:
                with self.subTest(language=code, verified=verified_count, withheld=withheld_count):
                    actual = _ollama_local_list_status(
                        verified_count, withheld_count, lambda key: language.text(key, code),
                    )
                    self.assertEqual(actual, message)

    def test_selection_rejects_invalid_codes_without_changing_current(self):
        language.select("zh-HK")
        for invalid in ("en", "EN-US", "", None, True, 1):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    language.select(invalid)
                self.assertEqual(language.current(), "zh-HK")

    def test_selection_uses_fixed_supported_codes(self):
        sentinel = object()
        previous_name = language.LANGUAGE_NAMES.get("fr-FR", sentinel)
        previous_language = language.current()
        language.LANGUAGE_NAMES["fr-FR"] = "Français"
        try:
            with self.assertRaises(ValueError):
                language.select("fr-FR")
            self.assertEqual(language.current(), previous_language)
        finally:
            if previous_name is sentinel:
                language.LANGUAGE_NAMES.pop("fr-FR", None)
            else:
                language.LANGUAGE_NAMES["fr-FR"] = previous_name

    def test_placeholder_signature_accepts_continuous_plain_indices_zero_through_fifteen(self):
        template = "Values " + " ".join("{" + str(index) + "}" for index in range(16))
        self.assertEqual(language._placeholder_signature(template), Counter(str(index) for index in range(16)))
        for invalid in ("{0} {2}", "{0!r}", "{0:>4}", "{name}", "{16}"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    language._placeholder_signature(invalid)

    def test_text_and_lines_preserve_unknown_strings_parameters_and_newlines(self):
        self.assertEqual(language.text("Home", "zh-HK"), "首頁")
        unknown = "External text {0} / {1}"
        self.assertNotIn(unknown, language.MESSAGES)
        self.assertEqual(language.text(unknown, "zh-TW"), unknown)
        source = "Home\r\nExternal text {0}\nCancel\r"
        expected = "首頁\r\nExternal text {0}\n取消\r"
        self.assertEqual(language.lines(source, "zh-HK"), expected)

    def test_selection_serial_advances_for_success_and_not_for_rejection(self):
        before = language.selection_serial()
        selected = language.current()
        language.select(selected)
        self.assertEqual(language.selection_serial(), before + 1)
        language.select(selected)
        self.assertEqual(language.selection_serial(), before + 2)
        with self.assertRaises(ValueError):
            language.select("fr-FR")
        self.assertEqual(language.selection_serial(), before + 2)

    def test_us_spelling_is_limited_to_registered_fixed_ui_text(self):
        colour_key = (
            "Fields: reduced brightness and colour grids, aspect/contrast summaries, confirmed label, "
            "normalized selected-region bounds, per-segment relative milliseconds, segment, action and input source."
        )
        cancelled_key = "Example removal cancelled. The current rows were kept."
        cancelling_key = "Closing or cancelling keeps the pending round. No data is saved or appended."
        self.assertIn(colour_key, language.MESSAGES)
        self.assertIn(cancelled_key, language.MESSAGES)
        self.assertIn(cancelling_key, language.MESSAGES)
        self.assertIn("color grids", language.text(colour_key, "en-US"))
        self.assertEqual(
            language.text(cancelled_key, "en-US"),
            "Example removal canceled. The current rows were kept.",
        )
        self.assertIn("canceling keeps", language.text(cancelling_key, "en-US"))
        self.assertIn("cancelling", language.text(cancelling_key, "en-GB"))
        unknown = "An unregistered colour was cancelled while cancelling."
        file_name = "colour-cancelled-cancelling.zip"
        self.assertEqual(language.text(unknown, "en-US"), unknown)
        self.assertEqual(language.text(file_name, "en-US"), file_name)

    def test_us_dynamic_spelling_changes_registered_literals_only(self):
        template = "A registered colour item was cancelled while cancelling: {0}."
        translations = (
            template,
            "已登記的顏色項目已取消：{0}。",
            "已登錄的顏色項目已取消：{0}。",
            "已登记的颜色项目已取消：{0}。",
        )
        previous_messages = language.MESSAGES
        previous_index = language._DYNAMIC_TEMPLATES
        try:
            language.MESSAGES = dict(previous_messages)
            language.MESSAGES[template] = translations
            language._DYNAMIC_TEMPLATES = language._build_dynamic_index(language.MESSAGES)
            dynamic_value = r"C:\Games\colour-cancelled-cancelling-{0}.zip"
            expected_template = "A registered color item was canceled while canceling: {0}."
            self.assertEqual(language.text(template, "en-US"), expected_template)
            self.assertEqual(
                language.text(template.format(dynamic_value), "en-US"),
                expected_template.format(dynamic_value),
            )
        finally:
            language.MESSAGES = previous_messages
            language._DYNAMIC_TEMPLATES = previous_index

    def test_locale_tables_are_strict_and_keep_matching_placeholders(self):
        self.assertIs(type(language.MESSAGES), dict)
        self.assertGreater(len(language.MESSAGES), 0)
        for english, translations in language.MESSAGES.items():
            with self.subTest(english=english):
                self.assertIs(type(english), str)
                self.assertIs(type(translations), tuple)
                self.assertEqual(len(translations), 4)
                self.assertTrue(all(type(value) is str for value in translations))
                expected = self._placeholder_signature(english)
                for translated in translations:
                    self.assertEqual(self._placeholder_signature(translated), expected)

    # OpenAI-Codex_SourceCode02: keep ZIP consent and disclosure keys available to the preview.
    def test_zip_preview_disclosures_and_integrity_templates_cover_all_languages(self):
        cases = (
            (
                "ZIP format: v{0} · {1} bytes", (8, "2,048"),
                "ZIP 格式：v8 · 2,048 位元組", "ZIP 格式：v8 · 2,048 位元組",
                "ZIP 格式：v8 · 2,048 字节",
            ),
            (
                "Only visual projects are imported. The active models are kept.", (),
                "只會匯入視覺專案，現用模型會保留。", "只會匯入視覺專案，現用模型會保留。",
                "仅导入视觉项目，保留当前模型。",
            ),
            (
                "Visual examples were rejected; existing projects were kept. "
                "Teaching consent was revoked and preview remains paused.", (),
                "視覺示範資料已被拒絕，現有專案已保留。示範權限已撤回，預覽仍然暫停。",
                "視覺示範資料已遭拒絕，現有專案已保留。示範權限已撤銷，預覽仍然暫停。",
                "视觉示例数据已被拒绝，现有项目已保留。示范权限已撤销，预览仍然暂停。",
            ),
        )
        for template, values, hong_kong, taiwan, simplified in cases:
            english = template.format(*values)
            for code, expected in zip(
                ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"),
                (english, english, hong_kong, taiwan, simplified),
                strict=True,
            ):
                with self.subTest(template=template, code=code):
                    self.assertEqual(language.text(template, code).format(*values), expected)

        name = "colour {0} 原樣.zip"
        digest = "a" * 64
        for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
            detail = language.text("{0} · {1} bytes · SHA-256 {2}", code).format(name, 24, digest)
            self.assertTrue(detail.startswith(f"{name} · 24 "))
            self.assertTrue(detail.endswith(f" · SHA-256 {digest}"))

    def test_historical_comparison_uses_translated_templates_before_formatting(self):
        from shadowplayer_worker.app.locale_feedback import MESSAGES as feedback_messages
        from shadowplayer_worker.providers.historical_review import (
            HistoricalComparison,
            format_historical_comparison,
        )

        expected = {
            "Direction accuracy among answered rows: {0}/{1}.": (
                "Direction accuracy among answered rows: {0}/{1}.",
                "已回答資料列的方向正確率：{0}/{1}。",
                "已回答資料列的方向正確率：{0}/{1}。",
                "已回答数据行的方向准确率：{0}/{1}。",
            ),
            "Direction accuracy is not available.": (
                "Direction accuracy is not available.",
                "方向正確率無法提供。",
                "方向正確率無法提供。",
                "方向准确率不可用。",
            ),
            "Local historical Teach review · retrospective comparison only": (
                "Local historical Teach review · retrospective comparison only",
                "本機歷史示範教學覆核 · 僅作回顧比較",
                "本機歷史示範教學覆核 · 僅供回顧比較",
                "本地历史示范教学复核 · 仅作回顾比较",
            ),
            "The same manually selected human holdout was used for all three groups ({0} rows).": (
                "The same manually selected human holdout was used for all three groups ({0} rows).",
                "三個組別均使用相同的人工選取保留集（{0} 列）。",
                "三個組別均使用相同的人工選取保留集（{0} 列）。",
                "三个组别均使用相同的人工选取保留集（{0} 行）。",
            ),
            "Original human-only data · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}": (
                "Original human-only data · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                "原始純人工資料 · 手動訓練資料列 {0} 筆 · 保留集 {1} · 正確 {2} · 錯誤 {3} · 未知 {4} · {5}",
                "原始純人工資料 · 手動訓練資料列 {0} 筆 · 保留集 {1} · 正確 {2} · 錯誤 {3} · 未知 {4} · {5}",
                "原始纯人工数据 · 手动训练数据行 {0} 条 · 保留集 {1} · 正确 {2} · 错误 {3} · 未知 {4} · {5}",
            ),
            "After excluding the selected human label · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}": (
                "After excluding the selected human label · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                "排除所選人工標籤後 · 手動訓練資料列 {0} 筆 · 保留集 {1} · 正確 {2} · 錯誤 {3} · 未知 {4} · {5}",
                "排除所選人工標籤後 · 手動訓練資料列 {0} 筆 · 保留集 {1} · 正確 {2} · 錯誤 {3} · 未知 {4} · {5}",
                "排除所选人工标签后 · 手动训练数据行 {0} 条 · 保留集 {1} · 正确 {2} · 错误 {3} · 未知 {4} · {5}",
            ),
            "With the accepted local annotation · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}": (
                "With the accepted local annotation · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                "加入已採納的本機標註後 · 手動訓練資料列 {0} 筆 · 保留集 {1} · 正確 {2} · 錯誤 {3} · 未知 {4} · {5}",
                "加入已採納的本機標註後 · 手動訓練資料列 {0} 筆 · 保留集 {1} · 正確 {2} · 錯誤 {3} · 未知 {4} · {5}",
                "加入已采纳的本地标注后 · 手动训练数据行 {0} 条 · 保留集 {1} · 正确 {2} · 错误 {3} · 未知 {4} · {5}",
            ),
            "Assisted versus label-excluded manual reference · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.": (
                "Assisted versus label-excluded manual reference · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.",
                "採納標註與排除所選標籤後人工基準的比較 · 相同分母為 {0} 筆人工保留資料列 · 改善 {1} · 持平 {2} · 退步 {3}。",
                "採納標註與排除所選標籤後人工基準的比較 · 相同分母為 {0} 筆人工保留資料列 · 改善 {1} · 持平 {2} · 退步 {3}。",
                "采纳标注与排除所选标签后人工基准的比较 · 相同分母为 {0} 条人工保留数据行 · 改善 {1} · 持平 {2} · 退步 {3}。",
            ),
            "Assisted versus original human-only data · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.": (
                "Assisted versus original human-only data · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.",
                "採納標註與原始純人工資料的比較 · 相同分母為 {0} 筆人工保留資料列 · 改善 {1} · 持平 {2} · 退步 {3}。",
                "採納標註與原始純人工資料的比較 · 相同分母為 {0} 筆人工保留資料列 · 改善 {1} · 持平 {2} · 退步 {3}。",
                "采纳标注与原始纯人工数据的比较 · 相同分母为 {0} 条人工保留数据行 · 改善 {1} · 持平 {2} · 退步 {3}。",
            ),
            "Paired direction outcomes rank correct above unknown above incorrect on the same human holdout. These are not game success rates.": (
                "Paired direction outcomes rank correct above unknown above incorrect on the same human holdout. These are not game success rates.",
                "配對方向結果在相同人工保留集上以正確高於未知、未知高於錯誤的次序排列。這些不是遊戲成功率。",
                "配對方向結果在相同人工保留集上以正確高於未知、未知高於錯誤的次序排列。這些不是遊戲成功率。",
                "配对方向结果在相同人工保留集上按正确高于未知、未知高于错误的次序排列。这些不是游戏成功率。",
            ),
            "Older AI rows were excluded from every variant · local {0} · cloud {1} · mode not recorded {2}.": (
                "Older AI rows were excluded from every variant · local {0} · cloud {1} · mode not recorded {2}.",
                "較舊 AI 資料列已從所有變體排除 · 本機 {0} · 雲端 {1} · 未記錄模式 {2}。",
                "較舊 AI 資料列已從所有變體排除 · 本機 {0} · 雲端 {1} · 未記錄模式 {2}。",
                "较旧 AI 数据行已从所有变体排除 · 本地 {0} · 云端 {1} · 未记录模式 {2}。",
            ),
            "The three variants compare direction only. Other continuous control values remain in the comparison data, but their magnitude, game response, and independent test performance are not measured.": (
                "The three variants compare direction only. Other continuous control values remain in the comparison data, but their magnitude, game response, and independent test performance are not measured.",
                "三個變體只比較方向。比較資料仍保留其他連續控制值，但沒有評估其幅度、遊戲反應或獨立測試表現。",
                "三個變體只比較方向。比較資料仍保留其他連續控制值，但沒有評估其幅度、遊戲反應或獨立測試表現。",
                "三个变体仅比较方向。比较数据仍保留其他连续控制值，但未测量其幅度、游戏反应或独立测试表现。",
            ),
            "The active model and original Teach rows were not changed. The AI annotation exists only in this separate comparison copy.": (
                "The active model and original Teach rows were not changed. The AI annotation exists only in this separate comparison copy.",
                "啟用中的模型和原始示範教學資料列均未變更。AI 標註只存在於這份獨立比較副本。",
                "啟用中的模型和原始示範教學資料列均未變更。AI 標註只存在於這份獨立比較副本。",
                "当前模型和原始示范教学数据行均未更改。AI 标注仅存在于这份独立比较副本。",
            ),
            "Reload compares the label-excluded reference with one accepted local annotation on the same human holdout. The original human-only group is not saved.": (
                "Reload compares the label-excluded reference with one accepted local annotation on the same human holdout. The original human-only group is not saved.",
                "重新載入時會在相同人工保留集上比較排除所選標籤的基準與一筆已採納的本機標註。檔案不會儲存原始純人工組別。",
                "重新載入時會在相同人工保留集上比較排除所選標籤的基準與一筆已採納的本機標註。檔案不會儲存原始純人工組別。",
                "重新加载时会在相同人工保留集上比较排除所选标签后的基准与一条已采纳的本地标注。文件不会保存原始纯人工组别。",
            ),
        }
        self.assertEqual(len(expected), 14)
        for english, translations in expected.items():
            with self.subTest(message=english):
                self.assertEqual(feedback_messages.get(english), translations)
                self.assertEqual(language.MESSAGES.get(english), translations)
                signature = self._placeholder_signature(english)
                for translated in translations:
                    self.assertEqual(self._placeholder_signature(translated), signature)

        result = HistoricalComparison(
            original_training_count=14,
            reference_training_count=13,
            existing_local_ai_count=2,
            existing_cloud_ai_count=3,
            existing_unknown_ai_count=4,
            holdout_count=5,
            original_correct=0,
            original_incorrect=0,
            original_unknown=5,
            reference_correct=0,
            reference_incorrect=2,
            reference_unknown=3,
            assisted_correct=1,
            assisted_incorrect=1,
            assisted_unknown=3,
            improved_count=3,
            tied_count=1,
            regressed_count=1,
            dataset=None,
            original_improved_count=1,
            original_tied_count=3,
            original_regressed_count=1,
        )
        formatter_keys = tuple(expected)[:-1]
        codes = (("en-GB", 0), ("en-US", 0), ("zh-HK", 1), ("zh-TW", 2), ("zh-CN", 3))
        for code, index in codes:
            with self.subTest(language=code):
                translated_templates = []

                def translate(template):
                    translated_templates.append(template)
                    return language.text(template, code)

                rendered = format_historical_comparison(result, translate=translate)
                self.assertEqual(set(translated_templates), set(formatter_keys))
                self.assertEqual(
                    translated_templates.count("Direction accuracy among answered rows: {0}/{1}."),
                    2,
                )
                self.assertEqual(
                    translated_templates.count("Direction accuracy is not available."),
                    1,
                )
                accuracy_unavailable = language.text(
                    "Direction accuracy is not available.", code,
                )
                accuracy_reference = language.text(
                    "Direction accuracy among answered rows: {0}/{1}.", code,
                ).format(0, 2)
                accuracy_assisted = language.text(
                    "Direction accuracy among answered rows: {0}/{1}.", code,
                ).format(1, 2)
                expected_lines = [
                    language.text("Local historical Teach review · retrospective comparison only", code),
                    language.text(
                        "The same manually selected human holdout was used for all three groups ({0} rows).",
                        code,
                    ).format(5),
                    language.text(
                        "Original human-only data · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                        code,
                    ).format(14, 5, 0, 0, 5, accuracy_unavailable),
                    language.text(
                        "After excluding the selected human label · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                        code,
                    ).format(13, 5, 0, 2, 3, accuracy_reference),
                    language.text(
                        "With the accepted local annotation · {0} manual training rows · holdout {1} · correct {2} · incorrect {3} · unknown {4} · {5}",
                        code,
                    ).format(13, 5, 1, 1, 3, accuracy_assisted),
                    language.text(
                        "Assisted versus label-excluded manual reference · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.",
                        code,
                    ).format(5, 3, 1, 1),
                    language.text(
                        "Assisted versus original human-only data · same denominator {0} human holdout rows · {1} improved · {2} tied · {3} regressed.",
                        code,
                    ).format(5, 1, 3, 1),
                    language.text(
                        "Paired direction outcomes rank correct above unknown above incorrect on the same human holdout. These are not game success rates.",
                        code,
                    ),
                    language.text(
                        "Older AI rows were excluded from every variant · local {0} · cloud {1} · mode not recorded {2}.",
                        code,
                    ).format(2, 3, 4),
                    language.text(
                        "The three variants compare direction only. Other continuous control values remain in the comparison data, but their magnitude, game response, and independent test performance are not measured.",
                        code,
                    ),
                    language.text(
                        "The active model and original Teach rows were not changed. The AI annotation exists only in this separate comparison copy.",
                        code,
                    ),
                ]
                self.assertEqual(rendered.splitlines(), expected_lines)
                export_hint = next(reversed(expected))
                self.assertEqual(language.text(export_hint, code), expected[export_hint][index])
                private_text = "Unregistered private review note; keep it unchanged."
                self.assertNotIn(private_text, language.MESSAGES)
                self.assertEqual(language.text(private_text, code), private_text)

    def test_conflicting_duplicate_locale_entries_are_rejected(self):
        first = {"A sufficiently long fixed label {0}": ("A sufficiently long fixed label {0}", "甲{0}", "甲{0}", "甲{0}")}
        second = {"A sufficiently long fixed label {0}": ("A sufficiently long fixed label {0}", "乙{0}", "乙{0}", "乙{0}")}
        with self.assertRaises(ValueError):
            language._merge_messages(first, second)

    def test_registered_dynamic_template_translates_values_without_reformatting_them(self):
        template = "The selected file could not be opened: {0}."
        translated = (
            template,
            "無法開啟所選檔案：{0}。",
            "無法開啟所選檔案：{0}。",
            "无法打开所选文件：{0}。",
        )
        previous_messages = language.MESSAGES
        previous_index = language._DYNAMIC_TEMPLATES
        try:
            language.MESSAGES = dict(previous_messages)
            language.MESSAGES[template] = translated
            language._DYNAMIC_TEMPLATES = language._build_dynamic_index(language.MESSAGES)
            dynamic_value = r"C:\Games\{0}\save.v2"
            localized_template = language.text(template, "zh-HK")
            self.assertEqual(localized_template.format(dynamic_value), "無法開啟所選檔案：" + dynamic_value + "。")
            self.assertEqual(
                language.text(template.format(dynamic_value), "zh-HK"),
                "無法開啟所選檔案：" + dynamic_value + "。",
            )
            self.assertEqual(
                language.lines(template.format(dynamic_value) + "\r\nHome", "zh-HK"),
                "無法開啟所選檔案：" + dynamic_value + "。\r\n首頁",
            )
        finally:
            language.MESSAGES = previous_messages
            language._DYNAMIC_TEMPLATES = previous_index

    def test_dynamic_template_matching_rejects_generic_short_and_ambiguous_patterns(self):
        self.assertIsNone(language._template_parts("{0}: {1} ({2})"))
        self.assertIsNone(language._template_parts("Item {0}"))
        parts = language._template_parts("The selected item changed from {0} to {1}.")
        self.assertIsNotNone(parts)
        self.assertIsNone(language._match_template(parts, "The selected item changed from A to B to C."))

    def test_actual_locale_template_values_round_trip(self):
        entries = [
            (english, translations)
            for english, translations in language.MESSAGES.items()
            if language._template_parts(english) is not None
        ]
        self.assertTrue(entries, "The application locale tables must include a safe dynamic message example")
        english, translations = entries[0]
        indices = language._placeholder_signature(english)
        arguments = tuple("sample-value-" + str(index) for index in range(len(indices)))
        rendered = english.format(*arguments)
        self.assertEqual(language.text(rendered, "zh-HK"), translations[1].format(*arguments))

    def test_visual_frame_search_localizes_distinct_outcomes_and_preserves_arguments(self):
        # Keep these in sync with the frame search UI's fixed keys. OpenAI-Codex_SourceCode05
        outcomes = (
            "One taught label was found away from its taught position.",
            "The selected label remains supported at its taught position.",
            "No location met the selected label's support checks.",
            "Taught labels disagree at a possible location. No box is shown.",
            "More than one possible location was found. No box is shown.",
            "The current frame or exclusion masks do not permit this search.",
            "Search cancelled. No location is shown.",
            "The bounded search did not finish. No location is shown.",
            "Search could not be completed. No location is shown.",
            "The frame or selection changed. The old result was cleared.",
        )
        controls_and_feedback = (
            "Search taught labels on this frame",
            "Choose one fitted project and one label. Search uses only this paused, "
            "authorized frame with its current masks. It does not capture another frame, "
            "send an image to AI, send input, or change the model.",
            "Choose one fitted project and a taught label, then search a paused frame.",
            "Target label",
            "Search on this frame",
            "Search teaching area",
            "Use the teaching area on this frame, or choose a separate search area.",
            "Cancel search",
            "Clear result",
            "Search result cleared.",
            "Choose a taught label, then press Search on this frame.",
            "A label is unavailable because it matches a configured sensitive value.",
            "This project has no label with enough reviewed examples for search.",
            "Select exactly one fitted project to choose a taught label for this frame.",
            "Project or label choices changed. Choose a label again.",
            "Target label changed. Search the current frame again.",
            "Preparing one local search on the current paused frame.",
            "The previous bounded search is still stopping. No new search was started.",
            "Search could not be checked safely. No location is shown.",
            "Search could not start because the frame, project, label or authorization changed. "
            "No location is shown.",
            "Search stopped because its temporary frame could not be released.",
            "The frame, project, label or authorization changed. The search result was cleared.",
            "Search result cleared because the frame or selection is no longer current.",
            "Selected area only.",
            "The search limit was reached. Select a smaller area and search again.",
        )
        label = "Red {0} · 紅色"
        coordinates = "{0} is located in frame pixels {1}, {2}, {3}, {4}."
        templates = {
            "Label {0} · {1}": (9, label),
            "Searching for {0} in this paused frame. No action will be sent.": (label,),
            "Searching for {0} in the selected area. No action will be sent.": (label,),
            coordinates: (label, 13, 27, 61, 89),
            "Support from {0} examples. Feature distance {1} and margin {2} "
            "are model measures, not probabilities.": (9, "0.013", "0.241"),
            "Completed {0} of {1} search scales.": (3, 7),
            "Search coverage completed {0} of {1} scales.": (3, 7),
        }
        expected_coordinates = {
            "en-GB": f"{label} is located in frame pixels 13, 27, 61, 89.",
            "en-US": f"{label} is located in frame pixels 13, 27, 61, 89.",
            "zh-HK": f"{label} 位於影格像素座標 13, 27, 61, 89。",
            "zh-TW": f"{label} 位於影格像素座標 13, 27, 61, 89。",
            "zh-CN": f"{label} 位于帧像素坐标 13, 27, 61, 89。",
        }
        for code in language.LANGUAGE_NAMES:
            with self.subTest(code=code):
                translated_outcomes = {language.text(key, code) for key in outcomes}
                self.assertEqual(len(translated_outcomes), len(outcomes))
                for key in (*outcomes, *controls_and_feedback, *templates):
                    with self.subTest(key=key):
                        self.assertIn(key, language.MESSAGES)
                        translated = language.text(key, code)
                        if code.startswith("zh-"):
                            self.assertNotEqual(translated, key)
                            self.assertRegex(translated, r"[\u4e00-\u9fff]")
                        self.assertEqual(
                            language._placeholder_signature(translated),
                            language._placeholder_signature(key),
                        )
                for key, arguments in templates.items():
                    rendered = language.text(key, code).format(*arguments)
                    for value in arguments:
                        self.assertEqual(rendered.count(str(value)), 1)
                self.assertEqual(
                    language.text(coordinates, code).format(*templates[coordinates]),
                    expected_coordinates[code],
                )


    def test_search_area_picker_localizes_labels_and_frame_dimensions(self):
        # Check the fixed picker keys, including shared labels. OpenAI-Codex_SourceCode03
        expected = {
            # OpenAI-Codex_SourceCode04: verify both search entry points and their shared hint.
            "Search teaching area": ("搜尋教學範圍", "搜尋教學區域", "搜索教学区域"),
            "Use the teaching area on this frame, or choose a separate search area.": (
                "使用此影格的教學範圍，或另選搜尋範圍。",
                "使用此影格的教學區域，或另選搜尋區域。",
                "使用当前帧的教学区域，或另选搜索区域。",
            ),
            "Choose search area": ("選擇搜尋範圍", "選擇搜尋區域", "选择搜索区域"),
            "Drag over the preview to look here once. Your teaching area stays the same.": (
                "在預覽上拖曳，僅在框內搜尋一次。教學範圍維持原樣。",
                "在預覽上拖曳，僅在框內搜尋一次。教學區域維持原樣。",
                "在预览上拖动，仅在框内搜索一次。教学区域保持不变。",
            ),
            "Search here": ("在此搜尋", "在此搜尋", "在此搜索"),
            "Cancel": ("取消", "取消", "取消"),
            "Coordinates": ("座標", "座標", "坐标"),
            "Left": ("左", "左", "左"),
            "Top": ("上", "上", "上"),
            "Right": ("右", "右", "右"),
            "Bottom": ("下", "下", "下"),
            "Choose an area at least 16 pixels wide and high, outside the masks.": (
                "請選擇寬和高各至少 16 像素且不與遮罩重疊的範圍。",
                "請選擇寬和高各至少 16 像素且不與遮罩重疊的區域。",
                "请选择宽和高各至少 16 像素且不与遮罩重叠的区域。",
            ),
            "The frame or selection changed. Choose an area again.": (
                "影格或選取範圍已變更。請重新選擇搜尋範圍。",
                "影格或選取區域已變更。請重新選擇搜尋區域。",
                "帧或选区已更改。请重新选择搜索区域。",
            ),
            "Right and bottom edges are excluded. Frame size: {0} × {1}.": (
                "右邊界及下邊界不計入範圍。影格大小為 {0} × {1}。",
                "右邊界和下邊界不計入區域。影格大小為 {0} × {1}。",
                "右边界和下边界不计入区域。帧大小为 {0} × {1}。",
            ),
        }
        codes = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        for key, chinese in expected.items():
            self.assertIn(key, language.MESSAGES)
            for code, translated in zip(codes, (key, key, *chinese), strict=True):
                with self.subTest(code=code, key=key):
                    self.assertEqual(language.text(key, code), translated)

        dimensions = "Right and bottom edges are excluded. Frame size: {0} × {1}."
        rendered = (
            "Right and bottom edges are excluded. Frame size: 1280 × 720.",
            "Right and bottom edges are excluded. Frame size: 1280 × 720.",
            "右邊界及下邊界不計入範圍。影格大小為 1280 × 720。",
            "右邊界和下邊界不計入區域。影格大小為 1280 × 720。",
            "右边界和下边界不计入区域。帧大小为 1280 × 720。",
        )
        for code, expected_text in zip(codes, rendered, strict=True):
            with self.subTest(code=code):
                self.assertEqual(language.text(dimensions, code).format(1280, 720), expected_text)


    def test_search_area_guide_localizes_controls_and_fitting_scale_counts(self):
        # OpenAI-Codex_SourceCode02: use the picker’s translate-then-format order.
        fit = "{0} × {1} px · Fits {2} of {3} target scales."
        codes = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        expected = {
            fit: (
                fit, fit,
                "{0} × {1} 像素 · 目標的 {3} 種縮放比例中，有 {2} 種放得下。",
                "{0} × {1} 像素 · 目標在 {3} 種縮放比例中有 {2} 種可放入。",
                "{0} × {1} 像素 · 目标的 {3} 种缩放比例中，有 {2} 种放得下。",
            ),
            "The selected area is too small for the taught target. Draw a larger area.": (
                "The selected area is too small for the taught target. Draw a larger area.",
                "The selected area is too small for the taught target. Draw a larger area.",
                "所選範圍太小，放不下已教目標。請框選較大的範圍。",
                "選取區域太小，無法容納已教學的目標。請框選較大的區域。",
                "选区太小，放不下已教学的目标。请框选更大的区域。",
            ),
            "Narrow around center": (
                "Narrow around center",
                "Narrow around centre",
                "向中心縮小",
                "向中心縮小",
                "向中心缩小",
            ),
            "Restore selection": (
                "Restore selection",
                "Restore selection",
                "還原選取範圍",
                "還原選取區域",
                "恢复选区",
            ),
            "Keep the target and any lookalikes in view. A smaller area can help when a search hits its limit.": (
                "Keep the target and any lookalikes in view. A smaller area can help when a search hits its limit.",
                "Keep the target and any lookalikes in view. A smaller area can help when a search hits its limit.",
                "請讓目標和相似物件留在範圍內。搜尋達到上限時，可嘗試縮小範圍。",
                "請將目標和外觀相似的物件保留在選區內。搜尋達到上限時，可試著縮小選區。",
                "请将目标和外观相似的物体保留在选区内。搜索达到上限时，可尝试缩小选区。",
            ),
        }
        for key, translations in expected.items():
            self.assertIn(key, language.MESSAGES)
            placeholders = Counter("0123") if key == fit else Counter()
            for code, expected_text in zip(codes, translations, strict=True):
                with self.subTest(code=code, key=key):
                    translated = language.text(key, code)
                    self.assertEqual(translated, expected_text)
                    self.assertEqual(language._placeholder_signature(translated), placeholders)

        rendered = (
            "176 × 152 px · Fits 5 of 7 target scales.",
            "176 × 152 px · Fits 5 of 7 target scales.",
            "176 × 152 像素 · 目標的 7 種縮放比例中，有 5 種放得下。",
            "176 × 152 像素 · 目標在 7 種縮放比例中有 5 種可放入。",
            "176 × 152 像素 · 目标的 7 种缩放比例中，有 5 种放得下。",
        )
        for code, expected_text in zip(codes, rendered, strict=True):
            with self.subTest(code=code):
                self.assertEqual(language.text(fit, code).format(176, 152, 5, 7), expected_text)


    def test_keyboard_teaching_strings_are_registered_and_interpolate_all_languages(self):
        from shadowplayer_worker.app.locale_teaching import MESSAGES as teaching_messages

        expected = {
            "Focus preview": (
                "Focus preview", "將焦點移至預覽", "將焦點移至預覽", "将焦点移至预览",
            ),
            "Hold Left or A for left, Right or D for right, or Space or Down for neutral. Press Enter once per example.": (
                "Hold Left or A for left, Right or D for right, or Space or Down for neutral. Press Enter once per example.",
                "按住 Left 或 A 表示向左，Right 或 D 表示向右，Space 或 Down 表示中立。每個示例按一次 Enter。",
                "按住 Left 或 A 表示向左，Right 或 D 表示向右，Space 或 Down 表示中立。每個示例按一次 Enter。",
                "按住 Left 或 A 表示向左，Right 或 D 表示向右，Space 或 Down 表示中立。每个示例按一次 Enter。",
            ),
            "Keyboard recording needs a current frame, consent and an active teaching region.": (
                "Keyboard recording needs a current frame, consent and an active teaching region.",
                "鍵盤記錄需要目前影格、有效同意及已啟用的教學範圍。",
                "鍵盤紀錄需要目前影格、有效同意及已啟用的教學範圍。",
                "键盘记录需要当前帧、有效同意及已启用的教学区域。",
            ),
            "Keyboard recording active · {0} reviewed example(s) retained. Choose Record shown example or press Enter in the focused preview.": (
                "Keyboard recording active · {0} reviewed example(s) retained. Choose Record shown example or press Enter in the focused preview.",
                "鍵盤記錄進行中 · 已保留 {0} 個已覆核示例。請選擇「記錄目前畫面示範」，或在已聚焦的預覽中按 Enter。",
                "鍵盤紀錄進行中 · 已保留 {0} 個已覆核範例。請選擇「紀錄目前畫面示範」，或在已聚焦的預覽中按 Enter。",
                "键盘记录进行中 · 已保留 {0} 个已复核示例。请选择“记录当前画面示范”，或在已聚焦的预览中按 Enter。",
            ),
        }
        codes = (("en-GB", 0), ("en-US", None), ("zh-HK", 1), ("zh-TW", 2), ("zh-CN", 3))
        for english, translations in expected.items():
            with self.subTest(message=english):
                self.assertEqual(teaching_messages[english], translations)
                self.assertEqual(language.MESSAGES[english], translations)
                if "{0}" in english:
                    self.assertEqual(language._placeholder_signature(english), Counter({"0": 1}))
                for code, index in codes:
                    expected_text = english if index is None else translations[index]
                    with self.subTest(language=code):
                        localized_template = language.text(english, code)
                        self.assertEqual(localized_template, expected_text)
                        if "{0}" in english:
                            for count in (0, 1, 12):
                                with self.subTest(count=count):
                                    self.assertEqual(
                                        localized_template.format(count),
                                        expected_text.format(count),
                                    )
                                    self.assertEqual(
                                        language.text(english.format(count), code),
                                        expected_text.format(count),
                                    )

    def test_mouse_strength_messages_are_registered_and_interpolate_all_languages(self):
        from shadowplayer_worker.app.locale_teaching import MESSAGES as teaching_messages

        expected = {
            "Mouse strength (%)": (
                "Mouse strength (%)", "滑鼠力度 (%)", "滑鼠力度 (%)", "鼠标力度 (%)",
            ),
            "Left -100 · Stop 0 · Right +100": (
                "Left -100 · Stop 0 · Right +100",
                "向左 -100 · 停止 0 · 向右 +100",
                "向左 -100 · 停止 0 · 向右 +100",
                "向左 -100 · 停止 0 · 向右 +100",
            ),
            "Record strength": ("Record strength", "記錄力度", "紀錄力度", "记录力度"),
            "Choose a whole number from -100 to +100 for mouse strength.": (
                "Choose a whole number from -100 to +100 for mouse strength.",
                "請選擇 -100 至 +100 之間的整數滑鼠力度。",
                "請選擇 -100 至 +100 之間的整數滑鼠力度。",
                "请选择 -100 至 +100 之间的整数鼠标力度。",
            ),
            "Recorded mouse strength of {0}%. No source image was saved.": (
                "Recorded mouse strength of {0}%. No source image was saved.",
                "已記錄滑鼠力度 {0}%。沒有儲存來源影像。",
                "已紀錄滑鼠力度 {0}%。沒有儲存來源影像。",
                "已记录鼠标力度 {0}%。未保存来源图像。",
            ),
            "Recorded mouse strength of {0}% and stopped. Select a new image to continue.": (
                "Recorded mouse strength of {0}% and stopped. Select a new image to continue.",
                "已記錄滑鼠力度 {0}% 並停止。請選取新影格以繼續。",
                "已紀錄滑鼠力度 {0}% 並停止。請選取新影格以繼續。",
                "已记录鼠标力度 {0}% 并停止。请选择新帧以继续。",
            ),
        }
        codes = (("en-GB", 0), ("en-US", None), ("zh-HK", 1), ("zh-TW", 2), ("zh-CN", 3))
        for english, translations in expected.items():
            with self.subTest(message=english):
                self.assertEqual(teaching_messages[english], translations)
                self.assertEqual(language.MESSAGES[english], translations)
                if "{0}" in english:
                    self.assertEqual(language._placeholder_signature(english), Counter({"0": 1}))
                for code, index in codes:
                    expected_text = english if index is None else translations[index]
                    with self.subTest(language=code):
                        self.assertEqual(language.text(english, code), expected_text)
                        if "{0}" in english:
                            for strength in (-35, 0, 65):
                                with self.subTest(language=code, strength=strength):
                                    self.assertEqual(
                                        language.text(english.format(strength), code),
                                        expected_text.format(strength),
                                    )
    def test_preview_click_strings_are_registered_and_switch_all_languages(self):
        from shadowplayer_worker.app.locale_teaching import MESSAGES as teaching_messages

        expected = {
            "Record next preview click": (
                "Record next preview click", "記錄下次預覽點擊", "紀錄下次預覽點擊", "记录下次预览点击",
            ),
            "Cancel preview click": (
                "Cancel preview click", "取消預覽點擊", "取消預覽點擊", "取消预览点击",
            ),
            "Click once inside the teaching box. Left −100%, center 0%, right +100%. Only strength is saved.": (
                "Click once inside the teaching box. Left −100%, center 0%, right +100%. Only strength is saved.",
                "請在教學方框內點擊一次。左側 −100%、中央 0%、右側 +100%。只會儲存力度。",
                "請在教學方框內點擊一次。左側 −100%、中央 0%、右側 +100%。只會儲存力度。",
                "请在教学框内点击一次。左侧 −100%、中央 0%、右侧 +100%。只保存力度。",
            ),
            "Click not recorded. Use a fresh frame and click once inside the teaching box.": (
                "Click not recorded. Use a fresh frame and click once inside the teaching box.",
                "沒有記錄這次點擊。請使用新影格，並在教學方框內點擊一次。",
                "沒有紀錄這次點擊。請使用新影格，並在教學方框內點擊一次。",
                "未记录这次点击。请使用新帧，并在教学框内点击一次。",
            ),
        }
        codes = (("en-GB", 0), ("en-US", None), ("zh-HK", 1), ("zh-TW", 2), ("zh-CN", 3))
        for code, _ in codes:
            language.select(code)
            self.assertEqual(language.current(), code)
            for english, translations in expected.items():
                with self.subTest(language=code, message=english):
                    self.assertEqual(teaching_messages[english], translations)
                    self.assertEqual(language.MESSAGES[english], translations)
                    expected_text = english if code == "en-US" else translations[dict(codes)[code]]
                    self.assertEqual(language.text(english), expected_text)
                    self.assertEqual(language.text(english, code), expected_text)

    def _placeholder_signature(self, value):
        fields = []
        for _, name, format_spec, conversion in Formatter().parse(value):
            if name is None:
                continue
            self.assertIn(name, {str(index) for index in range(16)})
            self.assertEqual(format_spec, "")
            self.assertIsNone(conversion)
            fields.append(name)
        used = set(fields)
        self.assertEqual(used, {str(index) for index in range(len(used))})
        return Counter(fields)


class DisplayLanguageUiAdapterTests(unittest.TestCase):
    def setUp(self):
        self.previous_language = language.current()
        language.select("zh-HK")

    def tearDown(self):
        language.select(self.previous_language)

    def test_dialog_proxy_translates_exact_title_and_message_without_mutation(self):
        calls = []
        sentinel = object()

        def showinfo(title, message, **options):
            calls.append((title, message, options))
            return sentinel

        module = SimpleNamespace(showinfo=showinfo, custom=object())
        proxy = language_ui.localized_dialogs(module)
        result = proxy.showinfo("Home", "Cancel", parent="fake-parent")
        self.assertIs(result, sentinel)
        self.assertEqual(calls, [("首頁", "取消", {"parent": "fake-parent"})])
        self.assertIs(module.showinfo, showinfo)
        self.assertIs(proxy.custom, module.custom)

    def test_dialog_proxy_keeps_dynamic_or_unlisted_text_unchanged(self):
        calls = []
        module = SimpleNamespace(showerror=lambda title, message: calls.append((title, message)))
        proxy = language_ui.localized_dialogs(module)
        proxy.showerror("Settings", "External value {0}")
        self.assertEqual(calls, [("設定", "External value {0}")])

    def test_file_and_prompt_dialogs_translate_owned_fields_only(self):
        calls = []

        def askopenfilename(**options):
            calls.append(("file", options))
            return "selected-path"

        def askstring(title, prompt, **options):
            calls.append(("prompt", title, prompt, options))
            return "typed-value"

        proxy = language_ui.localized_dialogs(
            SimpleNamespace(askopenfilename=askopenfilename, askstring=askstring)
        )
        self.assertEqual(
            proxy.askopenfilename(title="Settings", initialfile="Save", initialdir="Home"),
            "selected-path",
        )
        self.assertEqual(
            proxy.askstring("Settings", "Home", initialvalue="Save"),
            "typed-value",
        )
        self.assertEqual(calls[0], ("file", {"title": "設定", "initialfile": "Save", "initialdir": "Home"}))
        self.assertEqual(calls[1], ("prompt", "設定", "首頁", {"initialvalue": "Save"}))

    def test_file_dialog_translates_only_registered_filetype_labels(self):
        calls = []

        def askopenfilename(**options):
            calls.append(options)
            return "selected-path"

        proxy = language_ui.localized_dialogs(SimpleNamespace(askopenfilename=askopenfilename))
        filetypes = [("Home", "*.sp", "stable-id"), ["Other", "*.raw", "marker"], [], ("Save", "*.zip")]
        self.assertEqual(proxy.askopenfilename(filetypes=filetypes, initialfile="colour-cancelled.zip"), "selected-path")
        self.assertEqual(
            calls[0]["filetypes"],
            [("首頁", "*.sp", "stable-id"), ["Other", "*.raw", "marker"], [], ("儲存", "*.zip")],
        )
        self.assertEqual(filetypes, [("Home", "*.sp", "stable-id"), ["Other", "*.raw", "marker"], [], ("Save", "*.zip")])
        tuple_filetypes = (("Cancel", ("*.zip", "*.sp")),)
        proxy.askopenfilename(filetypes=tuple_filetypes)
        self.assertEqual(calls[1]["filetypes"], (("取消", ("*.zip", "*.sp")),))
        self.assertEqual(tuple_filetypes, (("Cancel", ("*.zip", "*.sp")),))

    def test_widget_scope_excludes_editable_and_data_controls(self):
        for widget_type in (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text):
            with self.subTest(widget_type=widget_type):
                self.assertNotIn(widget_type, language_ui._STATIC_TEXT_WIDGETS)

    def test_textvariable_cget_tcl_name_is_stringified_and_empty_names_stay_static(self):
        captured = []

        class FakeTclName:
            def __str__(self):
                return "app-owned-title"

        class FakeWidget:
            def __init__(self, variable_name):
                self.variable_name = variable_name
                self.configured = []

            def cget(self, option):
                return self.variable_name if option == "textvariable" else "Home"

            def configure(self, **options):
                self.configured.append(options)

        controller = object.__new__(language_ui._RootLanguageController)
        controller._widget_text = language_ui.WeakKeyDictionary()
        controller._refresh_textvariable = lambda widget, name, code: captured.append(name)
        controller._remove_variable_binding = lambda widget: None
        tcl_widget = FakeWidget(FakeTclName())
        controller._refresh_static_text(tcl_widget, "zh-HK")
        self.assertEqual(captured, ["app-owned-title"])
        self.assertEqual(tcl_widget.configured, [])

        for empty_name in (None, ""):
            static_widget = FakeWidget(empty_name)
            controller._refresh_static_text(static_widget, "zh-HK")
            self.assertEqual(static_widget.configured, [{"text": "首頁"}])
        self.assertEqual(captured, ["app-owned-title"])

    def test_refresh_calls_only_an_explicit_choice_label_callback(self):
        calls = []

        class FakeWidget:
            def _shadowplayer_refresh_choice_labels(self, code):
                calls.append(code)

        widget = FakeWidget()
        controller = object.__new__(language_ui._RootLanguageController)
        controller._belongs_to_root = lambda item: item is widget
        controller._refresh_widget(widget, "zh-TW")
        self.assertEqual(calls, ["zh-TW"])

        foreign_widget = FakeWidget()
        controller._belongs_to_root = lambda item: item is widget
        controller._refresh_widget(foreign_widget, "zh-CN")
        self.assertEqual(calls, ["zh-TW"])

    def test_widget_adapter_is_root_scoped_and_cleans_variable_traces(self):
        source = Path(language_ui.__file__).read_text(encoding="utf-8")
        self.assertIn('root.bind_class("all", sequence, callback, add="+")', source)
        self.assertIn('root._unbind(("bind", "all", sequence), binding_id)', source)
        self.assertIn("while current is not None:", source)
        self.assertIn("current.tk is not root.tk", source)
        self.assertIn("if current is root:", source)
        self.assertIn("self._refresh_widget(widget, code)", source)
        map_handler = source.split("def _on_map", 1)[1].split("def _on_destroy", 1)[0]
        self.assertNotIn("self.refresh()", map_handler)
        self.assertIn("isinstance(widget, (tk.Tk, tk.Toplevel))", source)
        self.assertNotIn("bind_all(", source)
        self.assertIn('"trace", "add", "variable"', source)
        self.assertIn('"trace", "remove", "variable"', source)
        self.assertIn("root.getvar(binding.source_name)", source)
        self.assertIn("binding.mirror.set(visible)", source)
        self.assertIn('widget.configure(textvariable=binding.mirror)', source)
        self.assertNotIn("root.setvar(", source)
        self.assertIn("window.title()", source)
        self.assertIn("window.title(visible_title)", source)
        self.assertIn("self._refresh_window_title(root, code)", source)
        self.assertIn("self._refresh_window_title(widget, code)", source)
        self.assertIn("def refresh(self):", source)
        self.assertIn("if not table:", Path(language.__file__).read_text(encoding="utf-8"))

    def test_dispose_removes_only_its_bind_scripts(self):
        class FakeRoot:
            def __init__(self):
                self.removed = []

            def _unbind(self, what, funcid):
                self.removed.append((what, funcid))

        root = FakeRoot()
        controller = object.__new__(language_ui._RootLanguageController)
        controller._root_ref = lambda: root
        controller._disposed = False
        controller._variable_text = language_ui.WeakKeyDictionary()
        controller._bind_ids = {"<Map>": "map-handler", "<Destroy>": "destroy-handler"}
        controller._dispose()
        self.assertEqual(
            root.removed,
            [
                (("bind", "all", "<Map>"), "map-handler"),
                (("bind", "all", "<Destroy>"), "destroy-handler"),
            ],
        )

    def test_child_window_destroy_removes_only_its_mirror_trace(self):
        class FakeInterpreter:
            def __init__(self):
                self.calls = []

            def call(self, *arguments):
                self.calls.append(arguments)

        class FakeRoot:
            def __init__(self, interpreter):
                self.tk = interpreter
                self.master = None
                self._w = "."
                self.deleted = []

            def deletecommand(self, command_name):
                self.deleted.append(command_name)

        interpreter = FakeInterpreter()
        root = FakeRoot(interpreter)

        class FakeWindow:
            def __init__(self, master):
                self.tk = master.tk
                self.master = master
                self._w = ".!settings"

        child_window = FakeWindow(root)
        controller = object.__new__(language_ui._RootLanguageController)
        controller._root_ref = lambda: root
        controller._disposed = False
        controller._variable_text = language_ui.WeakKeyDictionary()
        controller._widget_text = language_ui.WeakKeyDictionary()
        controller._notebook_text = language_ui.WeakKeyDictionary()
        controller._tree_heading_text = language_ui.WeakKeyDictionary()
        controller._menu_text = language_ui.WeakKeyDictionary()
        controller._variable_text[child_window] = language_ui._VariableBinding(
            "app-owned-title", object(), "display-trace-command"
        )
        controller._on_destroy(SimpleNamespace(widget=child_window))
        self.assertEqual(
            interpreter.calls,
            [("trace", "remove", "variable", "app-owned-title", "write", "display-trace-command")],
        )
        self.assertEqual(root.deleted, ["display-trace-command"])
        self.assertNotIn(child_window, controller._variable_text)

    def test_membership_walk_covers_child_toplevels_without_crossing_roots(self):
        interpreter = object()
        other_interpreter = object()
        root = SimpleNamespace(tk=interpreter, master=None, _w=".")
        dialog = SimpleNamespace(tk=interpreter, master=root, _w=".!toplevel")
        child = SimpleNamespace(tk=interpreter, master=dialog, _w=".!toplevel.!label")
        foreign_root = SimpleNamespace(tk=interpreter, master=None, _w=".other")
        foreign_widget = SimpleNamespace(tk=other_interpreter, master=root, _w=".foreign")
        controller = object.__new__(language_ui._RootLanguageController)
        controller._root_ref = lambda: root
        controller._disposed = False
        self.assertTrue(controller._belongs_to_root(dialog))
        self.assertTrue(controller._belongs_to_root(child))
        self.assertFalse(controller._belongs_to_root(foreign_root))
        self.assertFalse(controller._belongs_to_root(foreign_widget))


# Signature: OpenAI-Codex
# Signature: OpenAI-Codex_Source_Code_04

# Signature: OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_SourceCode03
