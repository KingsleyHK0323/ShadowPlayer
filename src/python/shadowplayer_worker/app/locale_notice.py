"""Display-only translations for the Windows notice and privacy views.

Each value is ordered as British English, Hong Kong Traditional Chinese,
Taiwan Traditional Chinese, and Simplified Chinese. Dynamic values use
continuous positional placeholders so callers can format them after lookup.

OpenAI-Codex
"""

MESSAGES: dict[str, tuple[str, str, str, str]] = {
    "Home": ("Home", "首頁", "首頁", "首页"),
    "Game Monitor": ("Game Monitor", "遊戲監察", "遊戲監控", "游戏监控"),
    "Teach": ("Teach", "示範教學", "示範教學", "示范教学"),
    "Imitate": ("Imitate", "模仿", "模仿", "模仿"),
    "AI assist": ("AI assist", "AI 輔助", "AI 輔助", "AI 辅助"),
    "Learning data": ("Learning data", "學習資料", "學習資料", "学习数据"),
    "Settings": ("Settings", "設定", "設定", "设置"),
    "Save": ("Save", "儲存", "儲存", "保存"),
    "Cancel": ("Cancel", "取消", "取消", "取消"),
    "Apply": ("Apply", "套用", "套用", "应用"),
    "Continue": ("Continue", "繼續", "繼續", "继续"),
    "Close": ("Close", "關閉", "關閉", "关闭"),
    "A−": ("A−", "A−", "A−", "A−"),
    "A+": ("A+", "A+", "A+", "A+"),
    "Display language": ("Display language", "顯示語言", "顯示語言", "显示语言"),
    "To remember this language, enable preference storage in Settings and select Save. Otherwise, it applies only to this session.": (
        "To remember this language, enable preference storage in Settings and select Save. Otherwise, it applies only to this session.",
        "如要記住此語言，請在設定中啟用偏好設定儲存並選擇「儲存」。否則，此語言只在本次工作階段生效。",
        "如要記住此語言，請在設定中啟用偏好設定儲存並選擇「儲存」。否則，此語言只在本次工作階段生效。",
        "如需记住此语言，请在设置中启用偏好设置存储并选择“保存”。否则，此语言仅在本次会话生效。",
    ),
    "Save home and display language preferences and recent local ZIP metadata on this device": (
        "Save home and display language preferences and recent local ZIP metadata on this device",
        "在此裝置儲存首頁及顯示語言偏好設定，以及最近的本機 ZIP 中繼資料",
        "在此裝置儲存首頁及顯示語言偏好設定，以及最近的本機 ZIP 中繼資料",
        "在此设备保存首页和显示语言偏好设置，以及最近的本地 ZIP 元数据",
    ),
    "Scrollable disclosure": (
        "Scrollable disclosure", "可捲動的告知內容", "可捲動的告知內容", "可滚动的告知内容",
    ),
    "Text size:": ("Text size:", "文字大小：", "文字大小：", "文字大小："),
    "Offline notice — scroll to read": (
        "Offline notice — scroll to read",
        "離線告知 — 捲動閱讀",
        "離線告知 — 捲動閱讀",
        "离线告知 — 滚动阅读",
    ),
    "About and local data practices — scroll to read": (
        "About and local data practices — scroll to read",
        "關於與本機資料處理方式 — 捲動閱讀",
        "關於與本機資料處理方式 — 捲動閱讀",
        "关于与本地数据处理方式 — 滚动阅读",
    ),
    "{0} — Terms, privacy and data use": (
        "{0} — Terms, privacy and data use",
        "{0} — 條款、私隱與資料使用",
        "{0} — 條款、隱私與資料使用",
        "{0} — 条款、隐私与数据使用",
    ),
    "{0} — About, license and privacy": (
        "{0} — About, licence and privacy",
        "{0} — 關於、授權與私隱",
        "{0} — 關於、授權與隱私",
        "{0} — 关于、许可与隐私",
    ),
    "About, license and privacy": (
        "About, licence and privacy",
        "關於、授權與私隱",
        "關於、授權與隱私",
        "关于、许可与隐私",
    ),
    "I have read and agree to the linked terms and privacy notice": (
        "I have read and agree to the linked terms and privacy notice",
        "我已閱讀並同意連結中的條款及私隱告知",
        "我已閱讀並同意連結中的條款及隱私告知",
        "我已阅读并同意链接中的条款和隐私告知",
    ),
    "Remember this decision on this device": (
        "Remember this decision on this device",
        "在此裝置記住此決定",
        "在此裝置記住此決定",
        "在此设备记住此决定",
    ),
    "Withdraw notice acceptance and close app": (
        "Withdraw notice acceptance and close app",
        "撤回告知同意並關閉應用程式",
        "撤回告知同意並關閉應用程式",
        "撤回告知同意并关闭应用程序",
    ),
    "Notice version: {0} · Last updated: {1}": (
        "Notice version: {0} · Last updated: {1}",
        "告知版本：{0} · 最後更新：{1}",
        "告知版本：{0} · 最後更新：{1}",
        "告知版本：{0} · 最后更新：{1}",
    ),
    "Notice version {0} · Last updated {1} · {2}": (
        "Notice version {0} · Last updated {1} · {2}",
        "告知版本 {0} · 最後更新 {1} · {2}",
        "告知版本 {0} · 最後更新 {1} · {2}",
        "告知版本 {0} · 最后更新 {1} · {2}",
    ),
    "{0} · Notice version {1} · Last updated {2} · {3}": (
        "{0} · Notice version {1} · Last updated {2} · {3}",
        "{0} · 告知版本 {1} · 最後更新 {2} · {3}",
        "{0} · 告知版本 {1} · 最後更新 {2} · {3}",
        "{0} · 告知版本 {1} · 最后更新 {2} · {3}",
    ),
    "Build: {0}": ("Build: {0}", "建置：{0}", "建置：{0}", "构建：{0}"),
    "Development build from source checkout": (
        "Development build from source checkout",
        "由原始碼檢出版本建置",
        "由原始碼檢出版本建置",
        "从源代码检出版本构建",
    ),
    "Acceptance build": ("Acceptance build", "驗收版本", "驗收版本", "验收版本"),
    "Build source not verified": (
        "Build source not verified", "建置來源未經驗證", "建置來源未經驗證", "构建来源未经验证",
    ),
    "source commit {0}": ("source commit {0}", "原始碼 commit {0}", "原始碼 commit {0}", "源代码 commit {0}"),
    "Terms of use": ("Terms of use", "使用條款", "使用條款", "使用条款"),
    "Privacy": ("Privacy", "私隱", "隱私", "隐私"),
    "Copyright and IP": (
        "Copyright and IP", "版權與知識產權", "著作權與智慧財產權", "版权与知识产权",
    ),
    "Accessibility": ("Accessibility", "無障礙", "無障礙", "无障碍"),
    "Python standard-library license": (
        "Python standard-library licence", "Python 標準程式庫授權", "Python 標準程式庫授權", "Python 标准库许可",
    ),
    "Tcl/Tk license": ("Tcl/Tk licence", "Tcl/Tk 授權", "Tcl/Tk 授權", "Tcl/Tk 许可"),
    "Pillow license information": (
        "Pillow licence information", "Pillow 授權資訊", "Pillow 授權資訊", "Pillow 许可信息",
    ),
    "PolyForm Noncommercial License 1.0.0": (
        "PolyForm Noncommercial License 1.0.0",
        "PolyForm Noncommercial License 1.0.0",
        "PolyForm Noncommercial License 1.0.0",
        "PolyForm Noncommercial License 1.0.0",
    ),
    "Home panel selection is session-only unless you separately enable preference storage.": (
        "Home panel selection is session-only unless you separately enable preference storage.",
        "首頁面板選擇只在本次工作階段有效，除非你另行啟用偏好設定儲存。",
        "首頁面板選擇只在本次工作階段有效，除非你另行啟用偏好設定儲存。",
        "首页面板选择仅在本次会话有效，除非你另行启用偏好设置存储。",
    ),
    "With preference storage enabled, the file can store your selected home panel, the display language you save in Settings, and up to ten local ZIP paths, names, sample counts, and dates.": (
        "With preference storage enabled, the file can store your selected home panel, the display language you save in Settings, and up to ten local ZIP paths, names, sample counts, and dates.",
        "啟用偏好設定儲存後，此檔案可儲存你選取的首頁面板、你在設定中儲存的顯示語言，以及最多十個本機 ZIP 路徑、檔名、樣本數量和日期。",
        "啟用偏好設定儲存後，此檔案可儲存你選取的首頁面板、你在設定中儲存的顯示語言，以及最多十個本機 ZIP 路徑、檔名、樣本數量和日期。",
        "启用偏好设置存储后，此文件可保存你选择的首页面板、你在设置中保存的显示语言，以及最多十个本地 ZIP 路径、文件名、样本数量和日期。",
    ),
    "Notice acceptance is a separate decision. The app stores only notice version {0} when you explicitly choose to remember it.": (
        "Notice acceptance is a separate decision. The app stores only notice version {0} when you explicitly choose to remember it.",
        "告知同意是獨立決定。只有在你明確選擇記住時，應用程式才會儲存告知版本 {0}。",
        "告知同意是獨立決定。只有在你明確選擇記住時，應用程式才會儲存告知版本 {0}。",
        "告知同意是单独的决定。只有在你明确选择记住时，应用程序才会保存告知版本 {0}。",
    ),
    "Use ‘Withdraw notice acceptance and close app’ in About to invalidate that version. This does not delete projects or modify preference settings.": (
        "Use ‘Withdraw notice acceptance and close app’ in About to invalidate that version. This does not delete projects or modify preference settings.",
        "如要使該版本失效，請在「關於」中使用「撤回告知同意並關閉應用程式」。這不會刪除專案或修改偏好設定。",
        "如要使該版本失效，請在「關於」中使用「撤回告知同意並關閉應用程式」。這不會刪除專案或修改偏好設定。",
        "如要使该版本失效，请在“关于”中使用“撤回告知同意并关闭应用程序”。这不会删除项目或修改偏好设置。",
    ),
    "By checking “I have read and agree to the linked terms and privacy notice”, you may continue. The box starts unchecked. Continue stays disabled until checked. Cancel, Escape, or closing this window exits without opening the six-page app. The optional “Remember this decision on this device” box is separate and starts unchecked.": (
        "By checking “I have read and agree to the linked terms and privacy notice”, you may continue. The box starts unchecked. Continue stays disabled until checked. Cancel, Escape, or closing this window exits without opening the six-page app. The optional “Remember this decision on this device” box is separate and starts unchecked.",
        "勾選「我已閱讀並同意連結中的條款及私隱告知」後，你便可繼續。此核取方塊預設不會勾選。勾選前，「繼續」會保持停用。選擇「取消」、按 Escape 或關閉此視窗，都會退出而不開啟六頁應用程式。可選的「在此裝置記住此決定」核取方塊是獨立選項，預設不會勾選。",
        "勾選「我已閱讀並同意連結中的條款及隱私告知」後，你便可繼續。此核取方塊預設不會勾選。勾選前，「繼續」會保持停用。選擇「取消」、按 Escape 或關閉此視窗，都會退出而不開啟六頁應用程式。可選的「在此裝置記住此決定」核取方塊是獨立選項，預設不會勾選。",
        "勾选“我已阅读并同意链接中的条款和隐私告知”后，你便可继续。此复选框默认不勾选。勾选前，“继续”会保持禁用。选择“取消”、按 Escape 或关闭此窗口，都会退出而不打开六页应用程序。可选的“在此设备记住此决定”复选框是独立选项，默认不勾选。",
    ),
    "ABOUT, LICENSE, AND CONTACT": (
        "ABOUT, LICENCE, AND CONTACT", "關於、授權與聯絡方式", "關於、授權與聯絡方式", "关于、许可与联系方式",
    ),
    "© {0} Kingsley. All rights reserved. Source code is available under the PolyForm Noncommercial License 1.0.0. This Windows development prototype has no account registration, subscription, or in-app purchase. It does not select a governing law or court. There is no ShadowPlayer account profile, and the app does not request location or collect device identifiers. Window titles and process IDs are read only after you choose to open Game Monitor or refresh its target list, and that list remains in memory. A one-time selected-window direction prompt may show a printable, whitespace-trimmed title shortened to 80 characters. Window identity and the requested direction are used only in memory to validate the action. The confirmation prompt is not included in learning examples or learning ZIPs. No company or Data Protection Officer is represented. Contact Kingsley at kingsleygithub@outlook.com; GitHub: KingsleyHK0323. For accessibility feedback, include “Accessibility” in the subject. For copyright or infringement reports, email the same address with the work, the material and location at issue, your contact details, and the requested action; reports are reviewed by the maintainer. Do not send passwords, API keys, identity documents, or unrelated personal data.": (
        "© {0} Kingsley. All rights reserved. Source code is available under the PolyForm Noncommercial License 1.0.0. This Windows development prototype has no account registration, subscription, or in-app purchase. It does not select a governing law or court. There is no ShadowPlayer account profile, and the app does not request location or collect device identifiers. Window titles and process IDs are read only after you choose to open Game Monitor or refresh its target list, and that list remains in memory. A one-time selected-window direction prompt may show a printable, whitespace-trimmed title shortened to 80 characters. Window identity and the requested direction are used only in memory to validate the action. The confirmation prompt is not included in learning examples or learning ZIPs. No company or Data Protection Officer is represented. Contact Kingsley at kingsleygithub@outlook.com; GitHub: KingsleyHK0323. For accessibility feedback, include “Accessibility” in the subject. For copyright or infringement reports, email the same address with the work, the material and location at issue, your contact details, and the requested action; reports are reviewed by the maintainer. Do not send passwords, API keys, identity documents, or unrelated personal data.",
        "© {0} Kingsley。保留一切權利。原始碼按 PolyForm Noncommercial License 1.0.0 提供。此 Windows 開發原型沒有帳戶註冊、訂閱或應用程式內購買。此原型不選定管轄法律或法院。沒有 ShadowPlayer 帳戶檔案，應用程式不會要求位置或收集裝置識別碼。只有在你選擇開啟「遊戲監察」或重新整理其目標清單後，才會讀取視窗標題及程序 ID，而且清單只保留在記憶體。一次性的已選視窗方向提示可能顯示經可列印字元篩選、去除首尾空白並縮短至 80 個字元的標題。視窗身分及所要求的方向只在記憶體中用於驗證操作。確認提示不會包含在學習範例或 learning ZIP 中。此處不代表任何公司或資料保障主任。請透過 kingsleygithub@outlook.com 聯絡 Kingsley；GitHub：KingsleyHK0323。提供無障礙意見時，請在主旨加入「Accessibility」。如要提交版權或侵權報告，請以同一電郵地址提供作品、涉及材料及位置、你的聯絡資料，以及要求的處理方式；維護者會審閱報告。請勿傳送密碼、API 金鑰、身分證明文件或無關個人資料。",
        "© {0} Kingsley。保留所有權利。原始碼依 PolyForm Noncommercial License 1.0.0 提供。此 Windows 開發原型沒有帳戶註冊、訂閱或應用程式內購買。此原型不選定管轄法律或法院。沒有 ShadowPlayer 帳戶檔案，應用程式不會要求位置或收集裝置識別碼。只有在你選擇開啟「遊戲監控」或重新整理其目標清單後，才會讀取視窗標題及程序 ID，而且清單只保留在記憶體。一次性的已選視窗方向提示可能顯示經可列印字元篩選、去除首尾空白並縮短至 80 個字元的標題。視窗身分及所要求的方向只在記憶體中用於驗證操作。確認提示不會包含在學習範例或 learning ZIP 中。此處不代表任何公司或資料保護主管。請透過 kingsleygithub@outlook.com 聯絡 Kingsley；GitHub：KingsleyHK0323。提供無障礙意見時，請在主旨加入「Accessibility」。如要提交著作權或侵權報告，請以同一電子郵件地址提供作品、涉及材料及位置、你的聯絡資料，以及要求的處理方式；維護者會審閱報告。請勿傳送密碼、API 金鑰、身分證明文件或無關個人資料。",
        "© {0} Kingsley。保留所有权利。源代码依据 PolyForm Noncommercial License 1.0.0 提供。此 Windows 开发原型没有账户注册、订阅或应用内购买。此原型不指定管辖法律或法院。没有 ShadowPlayer 账户资料，应用程序不会请求位置或收集设备标识符。只有在你选择打开“游戏监控”或刷新其目标列表后，才会读取窗口标题和进程 ID，并且列表只保留在内存中。一次性已选窗口方向提示可能显示经过可打印字符筛选、去除首尾空格并缩短至 80 个字符的标题。窗口身份和所请求的方向只在内存中用于验证操作。确认提示不会包含在学习示例或 learning ZIP 中。此处不代表任何公司或数据保护负责人。请通过 kingsleygithub@outlook.com 联系 Kingsley；GitHub：KingsleyHK0323。提供无障碍反馈时，请在主题中加入“Accessibility”。如要提交版权或侵权报告，请通过同一电子邮件地址提供作品、相关材料和位置、你的联系信息以及请求的处理方式；维护者会审阅报告。请勿发送密码、API 密钥、身份证件或无关个人数据。",
    ),
    "LOCAL CAPTURE AND LEARNING": (
        "LOCAL CAPTURE AND LEARNING", "本機擷取與學習", "本機擷取與學習", "本地捕获与学习",
    ),
    "The app does not enumerate windows until you open Game Monitor or choose Refresh. It lists visible window titles and process IDs in memory. If you explicitly allow a window, the app captures only that window’s client area with PrintWindow, at up to four frames per second when you start preview; it does not fall back to desktop capture. The current frame and crop remain in memory while needed for preview or a one-shot AI review, and are cleared when you choose Stop and revoke, change source/scope, lose app focus, leave the monitor/AI pages, or close the app. On supported display configurations, you can instead explicitly select one screen rectangle; anything visible inside it, including overlapping windows, may be included. The selected image is retained in memory for that session and is not automatically saved.": (
        "The app does not enumerate windows until you open Game Monitor or choose Refresh. It lists visible window titles and process IDs in memory. If you explicitly allow a window, the app captures only that window’s client area with PrintWindow, at up to four frames per second when you start preview; it does not fall back to desktop capture. The current frame and crop remain in memory while needed for preview or a one-shot AI review, and are cleared when you choose Stop and revoke, change source/scope, lose app focus, leave the monitor/AI pages, or close the app. On supported display configurations, you can instead explicitly select one screen rectangle; anything visible inside it, including overlapping windows, may be included. The selected image is retained in memory for that session and is not automatically saved.",
        "在你開啟「遊戲監察」或選擇「重新整理」前，應用程式不會列舉視窗。它會在記憶體中列出可見視窗標題及程序 ID。若你明確允許某個視窗，應用程式只會使用 PrintWindow 擷取該視窗的用戶端區域；開始預覽時每秒最多四幀，且不會退回桌面擷取。當預覽或一次性 AI 覆核需要時，當前影格與裁切會保留在記憶體；當你選擇「停止並撤銷」、更改來源／範圍、應用程式失去焦點、離開監察／AI 頁面或關閉應用程式時，資料會清除。在支援的顯示配置下，你也可明確選取一個螢幕矩形；其中任何可見內容，包括重疊視窗，都可能被包含。所選影像會在該工作階段保留於記憶體，不會自動儲存。",
        "在你開啟「遊戲監控」或選擇「重新整理」前，應用程式不會列舉視窗。它會在記憶體中列出可見視窗標題及程序 ID。若你明確允許某個視窗，應用程式只會使用 PrintWindow 擷取該視窗的用戶端區域；開始預覽時每秒最多四幀，且不會退回桌面擷取。當預覽或一次性 AI 覆核需要時，當前影格與裁切會保留在記憶體；當你選擇「停止並撤銷」、更改來源／範圍、應用程式失去焦點、離開監控／AI 頁面或關閉應用程式時，資料會清除。在支援的顯示配置下，你也可明確選取一個螢幕矩形；其中任何可見內容，包括重疊視窗，都可能被包含。所選影像會在該會話保留於記憶體，不會自動保存。",
        "在你打开“游戏监控”或选择“刷新”前，应用程序不会枚举窗口。它会在内存中列出可见窗口标题和进程 ID。若你明确允许某个窗口，应用程序只会使用 PrintWindow 捕获该窗口的客户区；开始预览时每秒最多四帧，且不会回退到桌面捕获。预览或一次性 AI 审核需要时，当前帧和裁剪会保留在内存中；当你选择“停止并撤销”、更改来源／范围、应用程序失去焦点、离开监控／AI 页面或关闭应用程序时，数据会清除。在受支持的显示配置下，你也可明确选择一个屏幕矩形；其中任何可见内容，包括重叠窗口，都可能被包含。所选图像会在该会话保留于内存中，不会自动保存。",
    ),
    "You can draw black exclusion masks over the selected preview. Mask pixels replace the retained image itself; the unmasked image is closed and cannot be restored. Continuous preview applies its fixed selection and masks before each image enters the UI queue. A masked image cannot be cropped again. Removing masks requires stopping and re-selecting the source, which clears the old image first. Read-only comparisons may keep one previous masked image in memory as a local baseline. This baseline is not sent to a provider and is cleared when you stop and revoke or change the selected scope, lose focus, leave the monitor/AI pages, or close the app.": (
        "You can draw black exclusion masks over the selected preview. Mask pixels replace the retained image itself; the unmasked image is closed and cannot be restored. Continuous preview applies its fixed selection and masks before each image enters the UI queue. A masked image cannot be cropped again. Removing masks requires stopping and re-selecting the source, which clears the old image first. Read-only comparisons may keep one previous masked image in memory as a local baseline. This baseline is not sent to a provider and is cleared when you stop and revoke or change the selected scope, lose focus, leave the monitor/AI pages, or close the app.",
        "你可在所選預覽上繪畫黑色排除遮罩。遮罩像素會直接取代保留影像中的像素；未遮罩影像會關閉，且無法還原。連續預覽會在每張影像進入 UI 佇列前套用固定選取範圍及遮罩。已遮罩影像不能再次裁切。若要移除遮罩，必須停止並重新選取來源，系統會先清除舊影像。唯讀比較可能在記憶體中保留一張先前已遮罩影像作本機基準。此基準不會傳送至供應商，並會在你停止並撤銷、更改所選範圍、失去焦點、離開監察／AI 頁面或關閉應用程式時清除。",
        "你可在所選預覽上繪製黑色排除遮罩。遮罩像素會直接取代保留影像中的像素；未遮罩影像會關閉，且無法還原。連續預覽會在每張影像進入 UI 佇列前套用固定選取範圍及遮罩。已遮罩影像不能再次裁切。若要移除遮罩，必須停止並重新選取來源，系統會先清除舊影像。唯讀比較可能在記憶體中保留一張先前已遮罩影像作本機基準。此基準不會傳送至供應商，並會在你停止並撤銷、更改所選範圍、失去焦點、離開監控／AI 頁面或關閉應用程式時清除。",
        "你可以在所选预览上绘制黑色排除遮罩。遮罩像素会直接替换保留图像中的像素；未遮罩图像会关闭，且无法恢复。连续预览会在每张图像进入 UI 队列前应用固定选择范围和遮罩。已遮罩图像不能再次裁剪。若要移除遮罩，必须停止并重新选择来源，系统会先清除旧图像。只读比较可能在内存中保留一张先前已遮罩图像作为本地基准。此基准不会发送给供应商，并会在你停止并撤销、更改所选范围、失去焦点、离开监控／AI 页面或关闭应用程序时清除。",
    ),
    "Signal Catch Teach records elapsed time, relative game positions, the label you confirm, and any action value and input source you explicitly provide. Visual examples store bounded luminance and chroma grids, aspect ratio, mean luminance, contrast, example and label IDs, confirmed labels, relative time, segment, normalized region, input source, and optional action. They do not store source-frame pixels. Numeric examples store sample IDs, dx/dy observations, action values, source categories, and available relative order and segment. A missing action remains unknown and distinct from an observed 0.0 action. A learning ZIP is written only when you choose an export location. Optional v8 review fields add only the original round-completion state (complete, incomplete, or unknown) and reviewed AI mode (local, cloud, or unknown) for selected rows. Those review fields do not add provider names, review reasons, raw events, images, file paths, or permissions. The fixed on-screen Imitate pane presents each bounded direction as one attempt. Before a user-started session, the app explicitly hands foreground focus to its own canvas. A direction attempt does not prove that a game received or followed it. Selected keyboard, pointer, touch, pen, and WinMM inputs are processed locally for the in-app canvas only; no global input listener is installed. Input mappings remain in memory for the app session. Stopping Teach or losing canvas focus releases active inputs and clears transient readings.": (
        "Signal Catch Teach records elapsed time, relative game positions, the label you confirm, and any action value and input source you explicitly provide. Visual examples store bounded luminance and chroma grids, aspect ratio, mean luminance, contrast, example and label IDs, confirmed labels, relative time, segment, normalized region, input source, and optional action. They do not store source-frame pixels. Numeric examples store sample IDs, dx/dy observations, action values, source categories, and available relative order and segment. A missing action remains unknown and distinct from an observed 0.0 action. A learning ZIP is written only when you choose an export location. Optional v8 review fields add only the original round-completion state (complete, incomplete, or unknown) and reviewed AI mode (local, cloud, or unknown) for selected rows. Those review fields do not add provider names, review reasons, raw events, images, file paths, or permissions. The fixed on-screen Imitate pane presents each bounded direction as one attempt. Before a user-started session, the app explicitly hands foreground focus to its own canvas. A direction attempt does not prove that a game received or followed it. Selected keyboard, pointer, touch, pen, and WinMM inputs are processed locally for the in-app canvas only; no global input listener is installed. Input mappings remain in memory for the app session. Stopping Teach or losing canvas focus releases active inputs and clears transient readings.",
        "Signal Catch 示範教學會記錄經過時間、相對遊戲位置、你確認的標籤，以及你明確提供的任何動作值及輸入來源。視覺範例會儲存有界的亮度及色度網格、長寬比、平均亮度、對比度、範例及標籤 ID、已確認標籤、相對時間、分段、標準化區域、輸入來源及可選動作。它們不會儲存來源影格像素。數值範例會儲存樣本 ID、dx/dy 觀察值、動作值、來源類別，以及可用的相對順序和分段。缺少的動作仍為 unknown，與已觀察到的 0.0 動作有別。只有在你選擇匯出位置時才會寫入 learning ZIP。選取列的可選 v8 覆核欄位只會加入原有回合完成狀態（complete、incomplete 或 unknown）及已覆核 AI 模式（local、cloud 或 unknown）。這些覆核欄位不會加入供應商名稱、覆核理由、原始事件、影像、檔案路徑或權限。畫面固定的「模仿」面板會把每個有界方向呈現為一次嘗試。在你啟動工作階段前，應用程式會明確把前景焦點交給自己的畫布。一次方向嘗試不能證明遊戲已接收或執行該方向。已選取的鍵盤、指標、觸控、觸控筆及 WinMM 輸入只會在應用程式內的畫布本機處理；不會安裝全域輸入監聽器。輸入對應只在應用程式工作階段保留於記憶體。停止示範教學或畫布失去焦點時，會釋放作用中的輸入並清除暫時讀值。",
        "Signal Catch 示範教學會記錄經過時間、相對遊戲位置、你確認的標籤，以及你明確提供的任何動作值及輸入來源。視覺範例會儲存有界的亮度及色度網格、長寬比、平均亮度、對比度、範例及標籤 ID、已確認標籤、相對時間、分段、標準化區域、輸入來源及可選動作。它們不會儲存來源影格像素。數值範例會儲存樣本 ID、dx/dy 觀察值、動作值、來源類別，以及可用的相對順序和分段。缺少的動作仍為 unknown，與已觀察到的 0.0 動作有別。只有在你選擇匯出位置時才會寫入 learning ZIP。選取列的可選 v8 覆核欄位只會加入原有回合完成狀態（complete、incomplete 或 unknown）及已覆核 AI 模式（local、cloud 或 unknown）。這些覆核欄位不會加入供應商名稱、覆核理由、原始事件、影像、檔案路徑或權限。畫面固定的「模仿」面板會把每個有界方向呈現為一次嘗試。在你啟動工作階段前，應用程式會明確把前景焦點交給自己的畫布。一次方向嘗試不能證明遊戲已接收或執行該方向。已選取的鍵盤、指標、觸控、觸控筆及 WinMM 輸入只會在應用程式內的畫布本機處理；不會安裝全域輸入監聽器。輸入對應只在應用程式工作階段保留於記憶體。停止示範教學或畫布失去焦點時，會釋放作用中的輸入並清除暫時讀值。",
        "Signal Catch 示范教学会记录经过时间、相对游戏位置、你确认的标签，以及你明确提供的任何动作值和输入来源。视觉示例会保存有界的亮度和色度网格、长宽比、平均亮度、对比度、示例和标签 ID、已确认标签、相对时间、分段、标准化区域、输入来源和可选动作。它们不会保存来源帧像素。数值示例会保存样本 ID、dx/dy 观察值、动作值、来源类别，以及可用的相对顺序和分段。缺少的动作仍为 unknown，与已观察到的 0.0 动作有别。只有在你选择导出位置时才会写入 learning ZIP。选中行的可选 v8 审核字段只会加入原有回合完成状态（complete、incomplete 或 unknown）和已审核 AI 模式（local、cloud 或 unknown）。这些审核字段不会加入供应商名称、审核理由、原始事件、图像、文件路径或权限。屏幕固定的“模仿”面板会把每个有界方向显示为一次尝试。在你启动会话前，应用程序会明确把前台焦点交给自己的画布。一次方向尝试不能证明游戏已接收或执行该方向。已选键盘、指针、触控、触控笔和 WinMM 输入只会在应用程序内的画布本地处理；不会安装全局输入监听器。输入映射只在应用程序会话期间保留在内存中。停止示范教学或画布失去焦点时，会释放活动输入并清除临时读值。",
    ),
    "Selected-window action is separate from Signal Catch and screen-rectangle review. With a currently selected, authorized window and a current paused window frame, you can choose one of the four visible directions or review a keyboard suggestion backed by at least two supported demonstrations. Each action requires a separate confirmation. The app then revokes existing capture and AI access, asks Windows to give foreground focus to the selected window, checks the same window and its uncovered area again, and tries one fixed key-down/key-up pair. This path is unavailable for a selected screen rectangle and requires an authorized target window. Windows or the game may ignore the messages. The app cannot confirm that a game acted on them, does not retry, and does not restart capture or AI access.": (
        "Selected-window action is separate from Signal Catch and screen-rectangle review. With a currently selected, authorised window and a current paused window frame, you can choose one of the four visible directions or review a keyboard suggestion backed by at least two supported demonstrations. Each action requires a separate confirmation. The app then revokes existing capture and AI access, asks Windows to give foreground focus to the selected window, checks the same window and its uncovered area again, and tries one fixed key-down/key-up pair. This path is unavailable for a selected screen rectangle and requires an authorised target window. Windows or the game may ignore the messages. The app cannot confirm that a game acted on them, does not retry, and does not restart capture or AI access.",
        "已選視窗動作與 Signal Catch 及螢幕矩形覆核分開。在目前已選取且已授權的視窗，以及目前已暫停的視窗影格下，你可選擇四個可見方向之一，或覆核由至少兩個受支援示範所支持的鍵盤建議。每次動作都需要另行確認。接著應用程式會撤銷現有擷取和 AI 存取權，要求 Windows 把前景焦點交給所選視窗，再次檢查同一視窗及其未被遮蔽區域，並嘗試一組固定的按鍵按下／放開訊息。已選螢幕矩形不能使用此路徑，而且必須有已授權的目標視窗。Windows 或遊戲可能忽略這些訊息。應用程式無法確認遊戲是否對訊息作出反應，不會重試，也不會重新啟動擷取或 AI 存取權。",
        "已選視窗動作與 Signal Catch 及螢幕矩形覆核分開。在目前已選取且已授權的視窗，以及目前已暫停的視窗影格下，你可選擇四個可見方向之一，或覆核由至少兩個支援示範所支持的鍵盤建議。每次動作都需要另行確認。接著應用程式會撤銷現有擷取和 AI 存取權，要求 Windows 把前景焦點交給所選視窗，再次檢查同一視窗及其未被遮蔽區域，並嘗試一組固定的按鍵按下／放開訊息。已選螢幕矩形不能使用此路徑，而且必須有已授權的目標視窗。Windows 或遊戲可能忽略這些訊息。應用程式無法確認遊戲是否對訊息作出反應，不會重試，也不會重新啟動擷取或 AI 存取權。",
        "已选窗口动作与 Signal Catch 和屏幕矩形审核分开。在当前已选且已授权的窗口，以及当前已暂停的窗口帧下，你可选择四个可见方向之一，或审核由至少两个受支持示范所支持的键盘建议。每次动作都需要单独确认。随后应用程序会撤销现有捕获和 AI 访问权限，要求 Windows 将前台焦点交给所选窗口，再次检查同一窗口及其未被遮挡区域，并尝试一组固定的按键按下／释放消息。已选屏幕矩形不能使用此路径，而且必须有已授权的目标窗口。Windows 或游戏可能忽略这些消息。应用程序无法确认游戏是否对消息作出反应，不会重试，也不会重新启动捕获或 AI 访问权限。",
    ),
    "LOCAL FILES AND RETENTION": (
        "LOCAL FILES AND RETENTION", "本機檔案與保留", "本機檔案與保留", "本地文件与保留",
    ),
    "Learning Data can read or edit local folders and files you select, including folders outside the app directory. Export destinations are local paths you choose and may also be outside the workspace. Recoverable edit backups and trash are kept inside the selected workspace under .shadowplayer-backups and .shadowplayer-trash. Delete moves items to recoverable trash; it does not permanently delete them. Use the visible restore controls or manage your own files. Exported ZIPs and JSON logs remain at the paths you choose until you remove them. A monitor/review log can include local timestamps, status text, selected-scope coordinates, provider/model names, and user- or AI-authored review reasons. Inspect an export before sharing it. The app does not claim a fixed retention period for user-created files. Recent learning-project metadata (up to ten local ZIP paths, file names, sample counts, and update dates) is saved in %LOCALAPPDATA%/ShadowPlayer/app-preferences.json only when the separate preference-storage setting is enabled. Without that preference, recent metadata is session-only. The startup notice decision is separate and stores only its version in %LOCALAPPDATA%/ShadowPlayer/notice-acceptance.json when you separately opt in to remembering it. The Settings page can clear that decision without deleting your projects or changing app preferences.": (
        "Learning Data can read or edit local folders and files you select, including folders outside the app directory. Export destinations are local paths you choose and may also be outside the workspace. Recoverable edit backups and trash are kept inside the selected workspace under .shadowplayer-backups and .shadowplayer-trash. Delete moves items to recoverable trash; it does not permanently delete them. Use the visible restore controls or manage your own files. Exported ZIPs and JSON logs remain at the paths you choose until you remove them. A monitor/review log can include local timestamps, status text, selected-scope coordinates, provider/model names, and user- or AI-authored review reasons. Inspect an export before sharing it. The app does not claim a fixed retention period for user-created files. Recent learning-project metadata (up to ten local ZIP paths, file names, sample counts, and update dates) is saved in %LOCALAPPDATA%/ShadowPlayer/app-preferences.json only when the separate preference-storage setting is enabled. Without that preference, recent metadata is session-only. The startup notice decision is separate and stores only its version in %LOCALAPPDATA%/ShadowPlayer/notice-acceptance.json when you separately opt in to remembering it. The Settings page can clear that decision without deleting your projects or changing app preferences.",
        "「學習資料」可讀取或編輯你選取的本機資料夾和檔案，包括應用程式目錄以外的資料夾。匯出目的地是你選擇的本機路徑，也可能位於工作區以外。可還原的編輯備份和回收項目會儲存在所選工作區內的 .shadowplayer-backups 和 .shadowplayer-trash。刪除會把項目移至可還原回收區，不會永久刪除。請使用可見的還原控制項或自行管理檔案。已匯出的 ZIP 和 JSON 記錄會留在你選擇的路徑，直到你將其移除。監察／覆核記錄可能包含本機時間戳記、狀態文字、所選範圍座標、供應商／模型名稱，以及使用者或 AI 撰寫的覆核理由。分享前請檢查匯出內容。應用程式不會聲稱使用者建立的檔案有固定保留期限。只有在另行啟用偏好設定儲存時，最近的學習專案中繼資料（最多十個本機 ZIP 路徑、檔名、樣本數量及更新日期）才會儲存在 %LOCALAPPDATA%/ShadowPlayer/app-preferences.json。未啟用該偏好設定時，最近中繼資料只在工作階段有效。啟動告知決定是另一項獨立設定；只有在你另行選擇記住時，才會把版本儲存在 %LOCALAPPDATA%/ShadowPlayer/notice-acceptance.json。「設定」頁面可清除該決定，不會刪除你的專案或更改應用程式偏好設定。",
        "「學習資料」可讀取或編輯你選取的本機資料夾和檔案，包括應用程式目錄以外的資料夾。匯出目的地是你選擇的本機路徑，也可能位於工作區以外。可還原的編輯備份和回收項目會儲存在所選工作區內的 .shadowplayer-backups 和 .shadowplayer-trash。刪除會把項目移至可還原回收區，不會永久刪除。請使用可見的還原控制項或自行管理檔案。已匯出的 ZIP 和 JSON 紀錄會留在你選擇的路徑，直到你將其移除。監控／覆核紀錄可能包含本機時間戳記、狀態文字、所選範圍座標、供應商／模型名稱，以及使用者或 AI 撰寫的覆核理由。分享前請檢查匯出內容。應用程式不會聲稱使用者建立的檔案有固定保留期限。只有在另行啟用偏好設定儲存時，最近的學習專案中繼資料（最多十個本機 ZIP 路徑、檔名、樣本數量及更新日期）才會儲存在 %LOCALAPPDATA%/ShadowPlayer/app-preferences.json。未啟用該偏好設定時，最近中繼資料只在工作階段有效。啟動告知決定是另一項獨立設定；只有在你另行選擇記住時，才會把版本儲存在 %LOCALAPPDATA%/ShadowPlayer/notice-acceptance.json。「設定」頁面可清除該決定，不會刪除你的專案或更改應用程式偏好設定。",
        "“学习数据”可读取或编辑你选择的本地文件夹和文件，包括应用程序目录以外的文件夹。导出目标是你选择的本地路径，也可能位于工作区以外。可恢复的编辑备份和回收项目会保存在所选工作区内的 .shadowplayer-backups 和 .shadowplayer-trash。删除会将项目移至可恢复回收区，不会永久删除。请使用可见的恢复控件或自行管理文件。已导出的 ZIP 和 JSON 记录会留在你选择的路径，直到你将其移除。监控／审核记录可能包含本地时间戳、状态文本、所选范围坐标、供应商／模型名称，以及用户或 AI 撰写的审核理由。分享前请检查导出内容。应用程序不声称用户创建的文件有固定保留期限。只有在另行启用偏好设置存储时，最近的学习项目元数据（最多十个本地 ZIP 路径、文件名、样本数量和更新日期）才会保存在 %LOCALAPPDATA%/ShadowPlayer/app-preferences.json。未启用该偏好设置时，最近元数据仅在会话期间有效。启动告知决定是另一项独立设置；只有在你另行选择记住时，才会将版本保存在 %LOCALAPPDATA%/ShadowPlayer/notice-acceptance.json。“设置”页面可清除此决定，不会删除你的项目或更改应用程序偏好设置。",
    ),
    "OPTIONAL AI AND DATA SHARING": (
        "OPTIONAL AI AND DATA SHARING", "可選 AI 與資料分享", "可選 AI 與資料分享", "可选 AI 与数据共享",
    ),
    "AI is offline and unconfigured by default, and every request requires its own on-screen confirmation. You may configure local Ollama or a cloud provider: DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), or Ollama Cloud. A custom OpenAI-compatible endpoint is also available and may be remote. A text request sends the displayed numeric dx/dy observation and request instructions only; it does not send an image, OCR text, UI events, or input history. Historical review is limited to an explicitly selected local Ollama text model. It receives the selected row's dx/dy values and review instructions, not the recorded action, sample ID, timestamp, file path, or adoption reason. Its response is a suggestion for manual review and does not operate a game. Signal Catch vision mode sends one selected 480×300 image after applying black masks, plus numeric dx/dy. The separate read-only selected-region mode sends one prepared masked image (up to 8,192 pixels per side, 16 million pixels and 2 MiB PNG) with reading instructions; it does not send Signal Catch offsets, filenames, window titles, app events, or input history, and it requests no action suggestion. The model may miss or misread visible content; this is not a guarantee of complete OCR or interface understanding. A fresh image-review checkbox and explicit confirmation are required for each vision request. Local masked-frame comparisons are not included in the request. A cloud API key is held in memory for the session and sent in the provider’s authentication header only for the request; it is not written to preferences, logs, or learning ZIPs. Changing providers clears the previous key and result. The app does not automatically switch providers or models. Cloud providers and any remote custom endpoint receive the data you confirm, apply their own retention and processing terms, and may process it outside your country. Check their policies and pricing before sending. Local Ollama uses a loopback endpoint; Ollama Cloud is a cloud service.": (
        "AI is offline and unconfigured by default, and every request requires its own on-screen confirmation. You may configure local Ollama or a cloud provider: DeepSeek, Anthropic, OpenAI, OpenRouter, Kimi (Moonshot), or Ollama Cloud. A custom OpenAI-compatible endpoint is also available and may be remote. A text request sends the displayed numeric dx/dy observation and request instructions only; it does not send an image, OCR text, UI events, or input history. Historical review is limited to an explicitly selected local Ollama text model. It receives the selected row's dx/dy values and review instructions, not the recorded action, sample ID, timestamp, file path, or adoption reason. Its response is a suggestion for manual review and does not operate a game. Signal Catch vision mode sends one selected 480×300 image after applying black masks, plus numeric dx/dy. The separate read-only selected-region mode sends one prepared masked image (up to 8,192 pixels per side, 16 million pixels and 2 MiB PNG) with reading instructions; it does not send Signal Catch offsets, filenames, window titles, app events, or input history, and it requests no action suggestion. The model may miss or misread visible content; this is not a guarantee of complete OCR or interface understanding. A fresh image-review checkbox and explicit confirmation are required for each vision request. Local masked-frame comparisons are not included in the request. A cloud API key is held in memory for the session and sent in the provider’s authentication header only for the request; it is not written to preferences, logs, or learning ZIPs. Changing providers clears the previous key and result. The app does not automatically switch providers or models. Cloud providers and any remote custom endpoint receive the data you confirm, apply their own retention and processing terms, and may process it outside your country. Check their policies and pricing before sending. Local Ollama uses a loopback endpoint; Ollama Cloud is a cloud service.",
        "AI 預設為離線且未設定，每項請求都需要各自的畫面確認。你可設定本機 Ollama 或雲端供應商：DeepSeek、Anthropic、OpenAI、OpenRouter、Kimi (Moonshot) 或 Ollama Cloud。亦可使用自訂 OpenAI 相容端點，該端點可能是遠端服務。文字請求只會傳送畫面顯示的數值 dx/dy 觀察值及請求指示；不會傳送影像、OCR 文字、UI 事件或輸入歷史。歷史覆核只限明確選取的本機 Ollama 文字模型。模型會收到所選列的 dx/dy 值及覆核指示，不會收到記錄的動作、樣本 ID、時間戳記、檔案路徑或採納理由。回覆只作人工覆核建議，不會操作遊戲。Signal Catch 視覺模式會在套用黑色遮罩後，傳送一張所選的 480×300 影像及數值 dx/dy。另一項唯讀所選區域模式會連同讀取指示傳送一張已準備並遮罩的影像（每邊最多 8,192 像素、總計 1,600 萬像素及 2 MiB PNG）；不會傳送 Signal Catch 偏移值、檔名、視窗標題、應用程式事件或輸入歷史，也不會要求動作建議。模型可能漏看或誤讀可見內容；這不保證完整 OCR 或介面理解。每次視覺請求都需要重新勾選影像覆核方塊並明確確認。本機已遮罩影格比較不會包含在請求中。雲端 API 金鑰會在工作階段內保留於記憶體，並只在請求時放入供應商驗證標頭；不會寫入偏好設定、記錄或 learning ZIP。更換供應商會清除先前金鑰及結果。應用程式不會自動切換供應商或模型。雲端供應商及任何遠端自訂端點都會收到你確認傳送的資料，並按其自身的保留和處理條款處理，亦可能在你所在國家以外處理。傳送前請查看其政策及價格。本機 Ollama 使用 loopback 端點；Ollama Cloud 是雲端服務。",
        "AI 預設為離線且未設定，每項請求都需要各自的畫面確認。你可設定本機 Ollama 或雲端供應商：DeepSeek、Anthropic、OpenAI、OpenRouter、Kimi (Moonshot) 或 Ollama Cloud。亦可使用自訂 OpenAI 相容端點，該端點可能是遠端服務。文字請求只會傳送畫面顯示的數值 dx/dy 觀察值及請求指示；不會傳送影像、OCR 文字、UI 事件或輸入歷史。歷史覆核只限明確選取的本機 Ollama 文字模型。模型會收到所選列的 dx/dy 值及覆核指示，不會收到記錄的動作、樣本 ID、時間戳記、檔案路徑或採納理由。回覆只作人工覆核建議，不會操作遊戲。Signal Catch 視覺模式會在套用黑色遮罩後，傳送一張所選的 480×300 影像及數值 dx/dy。另一項唯讀所選區域模式會連同讀取指示傳送一張已準備並遮罩的影像（每邊最多 8,192 像素、總計 1,600 萬像素及 2 MiB PNG）；不會傳送 Signal Catch 偏移值、檔名、視窗標題、應用程式事件或輸入歷史，也不會要求動作建議。模型可能漏看或誤讀可見內容；這不保證完整 OCR 或介面理解。每次視覺請求都需要重新勾選影像覆核方塊並明確確認。本機已遮罩影格比較不會包含在請求中。雲端 API 金鑰會在工作階段內保留於記憶體，並只在請求時放入供應商驗證標頭；不會寫入偏好設定、記錄或 learning ZIP。更換供應商會清除先前金鑰及結果。應用程式不會自動切換供應商或模型。雲端供應商及任何遠端自訂端點都會收到你確認傳送的資料，並按其自身的保留和處理條款處理，亦可能在你所在國家以外處理。傳送前請查看其政策及價格。本機 Ollama 使用 loopback 端點；Ollama Cloud 是雲端服務。",
        "AI 默认离线且未配置，每项请求都需要单独的屏幕确认。你可以配置本地 Ollama 或云端供应商：DeepSeek、Anthropic、OpenAI、OpenRouter、Kimi (Moonshot) 或 Ollama Cloud。也可使用自定义 OpenAI 兼容端点，该端点可能是远程服务。文本请求只会发送屏幕显示的数值 dx/dy 观察值和请求指示；不会发送图像、OCR 文本、UI 事件或输入历史。历史审核仅限明确选择的本地 Ollama 文本模型。模型会收到所选行的 dx/dy 值和审核指示，不会收到记录的动作、样本 ID、时间戳、文件路径或采纳理由。回复只是人工审核建议，不会操作游戏。Signal Catch 视觉模式会在应用黑色遮罩后，发送一张所选的 480×300 图像和数值 dx/dy。另一项只读所选区域模式会连同读取指示发送一张已准备并遮罩的图像（每边最多 8,192 像素、总计 1,600 万像素和 2 MiB PNG）；不会发送 Signal Catch 偏移值、文件名、窗口标题、应用程序事件或输入历史，也不会请求动作建议。模型可能漏看或误读可见内容；这不保证完整 OCR 或界面理解。每次视觉请求都需要重新勾选图像审核复选框并明确确认。本地已遮罩帧比较不会包含在请求中。云端 API 密钥会在会话期间保留于内存中，并仅在请求时放入供应商身份验证标头；不会写入偏好设置、记录或 learning ZIP。更换供应商会清除先前密钥和结果。应用程序不会自动切换供应商或模型。云端供应商及任何远程自定义端点都会收到你确认发送的数据，并按其自身的保留和处理条款处理，也可能在你所在国家/地区以外处理。发送前请查看其政策和价格。本地 Ollama 使用 loopback 端点；Ollama Cloud 是云服务。",
    ),
    "THIRD-PARTY SOFTWARE AND RIGHTS": (
        "THIRD-PARTY SOFTWARE AND RIGHTS", "第三方軟件與權利", "第三方軟體與權利", "第三方软件与权利",
    ),
    "The six-page interface uses the Python standard library, Tcl/Tk, and Pillow for image operations. Optional Playwright is used by separate worker/adapter commands and is not loaded by this six-page app. No analytics, advertising, payment, or push-notification SDK is integrated into this app. Use the dependency/license links below for current license information. You can inspect, edit, export, move to recoverable trash, and restore local learning data in Learning Data. Send requests to access, correct, export, or delete information you have provided to Kingsley at kingsleygithub@outlook.com; local files and exports can also be managed directly from their saved locations. Select a link to view the Windows app terms, privacy practices, copyright, or accessibility information in your browser.": (
        "The six-page interface uses the Python standard library, Tcl/Tk, and Pillow for image operations. Optional Playwright is used by separate worker/adapter commands and is not loaded by this six-page app. No analytics, advertising, payment, or push-notification SDK is integrated into this app. Use the dependency/licence links below for current licence information. You can inspect, edit, export, move to recoverable trash, and restore local learning data in Learning Data. Send requests to access, correct, export, or delete information you have provided to Kingsley at kingsleygithub@outlook.com; local files and exports can also be managed directly from their saved locations. Select a link to view the Windows app terms, privacy practices, copyright, or accessibility information in your browser.",
        "六頁介面使用 Python 標準程式庫、Tcl/Tk 和 Pillow 進行影像操作。獨立 worker／adapter 命令會使用可選的 Playwright，但此六頁應用程式不會載入它。此應用程式沒有整合分析、廣告、付款或推送通知 SDK。請使用下方相依套件／授權連結查看最新授權資訊。你可在「學習資料」檢視、編輯、匯出、移至可還原回收區及還原本機學習資料。如要要求存取、更正、匯出或刪除你提供予 Kingsley 的資料，請電郵至 kingsleygithub@outlook.com；本機檔案和匯出內容亦可直接在其儲存位置管理。選取連結即可在瀏覽器查看 Windows 應用程式條款、私隱做法、版權或無障礙資訊。",
        "六頁介面使用 Python 標準程式庫、Tcl/Tk 和 Pillow 進行影像操作。獨立 worker／adapter 命令會使用可選的 Playwright，但此六頁應用程式不會載入它。此應用程式沒有整合分析、廣告、付款或推送通知 SDK。請使用下方相依套件／授權連結查看最新授權資訊。你可在「學習資料」檢視、編輯、匯出、移至可還原回收區及還原本機學習資料。如要要求存取、更正、匯出或刪除你提供予 Kingsley 的資料，請電郵至 kingsleygithub@outlook.com；本機檔案和匯出內容亦可直接在其儲存位置管理。選取連結即可在瀏覽器查看 Windows 應用程式條款、隱私做法、著作權或無障礙資訊。",
        "六页界面使用 Python 标准库、Tcl/Tk 和 Pillow 进行图像操作。独立 worker／adapter 命令会使用可选的 Playwright，但此六页应用程序不会加载它。此应用程序没有集成分析、广告、付款或推送通知 SDK。请使用下方依赖项／许可链接查看当前许可信息。你可在“学习数据”查看、编辑、导出、移至可恢复回收区并恢复本地学习数据。如要请求访问、更正、导出或删除你提供给 Kingsley 的信息，请发送电子邮件至 kingsleygithub@outlook.com；本地文件和导出内容也可直接在其保存位置管理。选择链接即可在浏览器中查看 Windows 应用程序条款、隐私做法、版权或无障碍信息。",
    ),
    "ACCESSIBILITY": ("ACCESSIBILITY", "無障礙", "無障礙", "无障碍"),
    "The notice and About text can be scrolled and enlarged with the visible A− / A+ controls. Buttons and checkboxes are keyboard focusable. This code-only review does not establish screen-reader or rendered-contrast conformance. Report accessibility barriers to kingsleygithub@outlook.com.": (
        "The notice and About text can be scrolled and enlarged with the visible A− / A+ controls. Buttons and checkboxes are keyboard focusable. This code-only review does not establish screen-reader or rendered-contrast conformance. Report accessibility barriers to kingsleygithub@outlook.com.",
        "告知及「關於」文字可捲動閱讀，亦可使用可見的 A−／A+ 控制項放大。按鈕及核取方塊可透過鍵盤取得焦點。本程式碼檢視不能證明符合螢幕閱讀器或實際呈現對比度的要求。如遇無障礙障礙，請電郵至 kingsleygithub@outlook.com。",
        "告知及「關於」文字可捲動閱讀，亦可使用可見的 A−／A+ 控制項放大。按鈕及核取方塊可透過鍵盤取得焦點。本程式碼檢視不能證明符合螢幕閱讀器或實際呈現對比度的要求。如遇無障礙障礙，請電郵至 kingsleygithub@outlook.com。",
        "告知和“关于”文本可滚动阅读，也可使用可见的 A−／A+ 控件放大。按钮和复选框可通过键盘获得焦点。本代码审查不能证明符合屏幕阅读器或实际显示对比度要求。如遇无障碍障碍，请发送电子邮件至 kingsleygithub@outlook.com。",
    ),
}
