"""English and Chinese text for Game Monitor. OpenAI-Codex."""

# Values are ordered as British English, Hong Kong Traditional Chinese,
# Taiwan Traditional Chinese, and Simplified Chinese. Dynamic values use
# consecutive positional placeholders and remain unchanged by translation.
MESSAGES: dict[str, tuple[str, str, str, str]] = {
    # Monitor navigation and common actions
    "Game Monitor": ("Game Monitor", "遊戲監察", "遊戲監控", "游戏监控"),
    "Learning data": ("Learning data", "學習資料", "學習資料", "学习数据"),
    "Privacy & data use…": ("Privacy & data use…", "私隱與資料使用…", "隱私與資料使用…", "隐私与数据使用…"),
    "Configure AI…": ("Configure AI…", "設定 AI…", "設定 AI…", "配置 AI…"),
    "AI review selected scope…": (
        "AI review selected scope…", "用 AI 檢視所選範圍…", "用 AI 檢視所選範圍…", "用 AI 检查所选范围…",
    ),
    "Read selected region (vision)…": (
        "Read selected region (vision)…", "讀取所選區域（Vision）…", "讀取所選區域（Vision）…", "读取所选区域（Vision）…",
    ),
    "Compare confirmed numeric readings locally": (
        "Compare confirmed numeric readings locally", "在本機比較已確認的數字讀值", "在本機比較已確認的數字讀值", "在本地比较已确认的数字读数",
    ),
    "Compare scene categories locally": (
        "Compare scene categories locally", "在本機比較場景分類", "在本機比較場景分類", "在本地比较场景分类",
    ),
    "Accept training label…": ("Accept training label…", "接受訓練標籤…", "接受訓練標籤…", "接受训练标签…"),
    "Reject suggestion…": ("Reject suggestion…", "拒絕建議…", "拒絕建議…", "拒绝建议…"),
    "AI REVIEW": ("AI REVIEW", "AI 檢視", "AI 檢視", "AI 检查"),
    "AI RESPONSE / REVIEW STATE": (
        "AI RESPONSE / REVIEW STATE", "AI 回應／檢視狀態", "AI 回應／檢視狀態", "AI 回复／检查状态",
    ),
    "Apply": ("Apply", "套用", "套用", "应用"),
    "Cancel": ("Cancel", "取消", "取消", "取消"),
    "Close": ("Close", "關閉", "關閉", "关闭"),
    "Save": ("Save", "儲存", "儲存", "保存"),
    "Export selected…": ("Export selected…", "匯出已選取項目…", "匯出已選取項目…", "导出已选择项…"),
    "EXPORT": ("EXPORT", "匯出", "匯出", "导出"),
    "Model (included in learning ZIP)": (
        "Model (included in learning ZIP)", "模型（包含於學習 ZIP）", "模型（包含於學習 ZIP）", "模型（包含于学习 ZIP）",
    ),
    "AI operation / review log": ("AI operation / review log", "AI 操作／檢視記錄", "AI 操作／檢視紀錄", "AI 操作／检查记录"),
    "Current model format stores its training examples and KNN model together.": (
        "Current model format stores its training examples and KNN model together.",
        "目前模型格式會將訓練示範及 KNN 模型一併儲存。",
        "目前模型格式會將訓練示範及 KNN 模型一併儲存。",
        "当前模型格式会将训练示例及 KNN 模型一并保存。",
    ),
    "Confirm one direction": ("Confirm one direction", "確認一個方向", "確認一個方向", "确认一个方向"),

    # Selected-window preview and one-time direction controls
    "AUTHORIZED WINDOW": (
        "AUTHORISED WINDOW", "已授權視窗", "已授權視窗", "已授权窗口",
    ),
    "Refresh list": ("Refresh list", "重新整理清單", "重新整理清單", "刷新列表"),
    "Allow selected window": (
        "Allow selected window", "授權所選視窗", "授權所選視窗", "授权所选窗口",
    ),
    "Capture is limited to this window's client area. Select and allow it before monitoring.": (
        "Capture is limited to this window's client area. Select and allow it before monitoring.",
        "擷取範圍僅限此視窗的客戶區。請先選取並授權，然後再開始監察。",
        "擷取範圍僅限此視窗的客戶區。請先選取並授權，然後再開始監控。",
        "采集范围仅限此窗口的客户区。请先选择并授权，然后再开始监控。",
    ),
    "●  PREVIEW STOPPED": (
        "●  PREVIEW STOPPED", "●  預覽已停止", "●  預覽已停止", "●  预览已停止",
    ),
    "●  PREVIEW PAUSED": (
        "●  PREVIEW PAUSED", "●  預覽已暫停", "●  預覽已暫停", "●  预览已暂停",
    ),
    "Selected-window observation · one direction only after separate confirmation": (
        "Selected-window observation · one direction only after separate confirmation",
        "觀察所選視窗 · 另行確認後才會送出一次方向輸入",
        "觀察所選視窗 · 另行確認後才會送出一次方向輸入",
        "观察所选窗口 · 另行确认后才会发送一次方向输入",
    ),
    "Start preview": ("Start preview", "開始預覽", "開始預覽", "开始预览"),
    "Pause": ("Pause", "暫停", "暫停", "暂停"),
    "Stop and revoke": ("Stop and revoke", "停止並撤銷", "停止並撤銷", "停止并撤销"),
    "One-time selected-window direction": (
        "One-time selected-window direction",
        "所選視窗的一次性方向輸入",
        "所選視窗的一次性方向輸入",
        "所选窗口的一次性方向输入",
    ),
    "Each choice is one attempt for the selected window. Capture and AI access stop before the attempt.": (
        "Each choice is one attempt for the selected window. Capture and AI access stop before the attempt.",
        "每次選擇只會對所選視窗嘗試一次。執行前會停止擷取及 AI 存取。",
        "每次選擇只會對所選視窗嘗試一次。執行前會停止擷取及 AI 存取。",
        "每次选择只会对所选窗口尝试一次。执行前会停止采集及 AI 访问。",
    ),
    "Use keyboard suggestion": (
        "Use keyboard suggestion", "使用鍵盤方向建議", "使用鍵盤方向建議", "使用键盘方向建议",
    ),
    "Select a window, then allow it to capture.": (
        "Select a window, then allow it to capture.",
        "請先選取視窗，然後授權擷取。",
        "請先選取視窗，然後授權擷取。",
        "请先选择窗口，然后授权采集。",
    ),
    "Choose a window to begin.": ("Choose a window to begin.", "選擇視窗以開始。", "選擇視窗以開始。", "选择窗口以开始。"),
    "Select a window first.": ("Select a window first.", "請先選取視窗。", "請先選取視窗。", "请先选择窗口。"),
    "Window authorized. Start preview for continuous observation, or select a crop for analysis.": (
        "Window authorised. Start preview for continuous observation, or select a crop for analysis.",
        "視窗已授權。開始預覽以持續觀察，或選取裁切區域進行分析。",
        "視窗已授權。開始預覽以持續觀察，或選取裁切區域進行分析。",
        "窗口已授权。开始预览以持续观察，或选择裁剪区域进行分析。",
    ),
    "The authorized window changed. Select and authorize it again.": (
        "The authorised window changed. Select and authorise it again.",
        "已授權視窗已變更。請重新選取並授權。",
        "已授權視窗已變更。請重新選取並授權。",
        "已授权窗口已更改。请重新选择并授权。",
    ),
    "The primary display or DPI could not be verified. Move ShadowPlayer to the primary display, then select and authorize the region again.": (
        "The primary display or DPI could not be verified. Move ShadowPlayer to the primary display, then select and authorise the region again.",
        "無法驗證主螢幕或 DPI。請將 ShadowPlayer 移至主螢幕，再重新選取並授權區域。",
        "無法驗證主螢幕或 DPI。請將 ShadowPlayer 移至主螢幕，再重新選取並授權區域。",
        "无法验证主屏幕或 DPI。请将 ShadowPlayer 移至主屏幕，再重新选择并授权区域。",
    ),
    "Screen 2 UI test mode: external windows and display capture are disabled.": (
        "Screen 2 UI test mode: external windows and display capture are disabled.",
        "螢幕 2 UI 測試模式：外部視窗及螢幕擷取已停用。",
        "螢幕 2 UI 測試模式：外部視窗及螢幕擷取已停用。",
        "屏幕 2 UI 测试模式：外部窗口及屏幕采集已停用。",
    ),
    "Preview cleared": ("Preview cleared", "預覽已清除", "預覽已清除", "预览已清除"),
    "Monitoring stopped. Search results were cleared.": (
        "Monitoring stopped. Search results were cleared.",
        "監察已停止。搜尋結果已清除。",
        "監控已停止。搜尋結果已清除。",
        "监控已停止。搜索结果已清除。",
    ),

    # Visual teaching input sources. OpenAI-Codex_SourceCode03.
    "Keyboard · preview keys": ("Keyboard · preview keys", "鍵盤 · 預覽按鍵", "鍵盤 · 預覽按鍵", "键盘 · 预览按键"),
    "Mouse · in-app action buttons": (
        "Mouse · in-app action buttons", "滑鼠 · App 內動作按鈕", "滑鼠 · App 內動作按鈕", "鼠标 · 应用内动作按钮",
    ),
    "Controller · WinMM slot 0": (
        "Controller · WinMM slot 0", "控制器 · WinMM 插槽 0", "控制器 · WinMM 插槽 0", "控制器 · WinMM 插槽 0",
    ),
    "Controller · Linux index 0": (
        "Controller · Linux index 0", "控制器 · Linux 索引 0", "控制器 · Linux 索引 0", "控制器 · Linux 索引 0",
    ),
    ("Select allowed sources for this session. Click the preview to focus teaching keys. "
     "Left or A labels left, Right or D labels right, and Space or Down labels neutral. "
     "No keys are read outside this app."): (
        "Select allowed sources for this session. Click the preview to focus teaching keys. "
        "Left or A labels left, Right or D labels right, and Space or Down labels neutral. "
        "No keys are read outside this app.",
        "選擇本次使用階段允許的輸入來源。按一下預覽以聚焦教學按鍵。"
        "Left 或 A 標記向左，Right 或 D 標記向右，Space 或 Down 標記中立。"
        "App 不會讀取其介面以外的按鍵。",
        "選擇本次工作階段允許的輸入來源。點一下預覽，讓教學按鍵取得焦點。"
        "Left 或 A 標記向左，Right 或 D 標記向右，Space 或 Down 標記中立。"
        "App 不會讀取其介面以外的按鍵。",
        "选择本次会话允许的输入来源。点击预览以聚焦教学按键。"
        "Left 或 A 标记向左，Right 或 D 标记向右，Space 或 Down 标记中立。"
        "应用不会读取其界面之外的按键。",
    ),

    # Local comparison of two already captured frames
    "Local-only frame comparison": (
        "Local-only frame comparison", "僅限本機的影格比較", "僅限本機的影格比較", "仅限本地的帧比较",
    ),
    "Compare two frames already captured under this same selected-window authorization. This uses no new capture, sends nothing, and infers no action.": (
        "Compare two frames already captured under this same selected-window authorisation. This uses no new capture, sends nothing, and infers no action.",
        "只比較同一視窗授權下已擷取的兩張影格。此功能不會新增擷取、不會傳送資料，也不會推斷任何動作。",
        "只比較同一視窗授權下已擷取的兩張影格。此功能不會新增擷取、不會傳送資料，也不會推論任何動作。",
        "只比较同一窗口授权下已采集的两帧。此功能不会新增采集、不会发送数据，也不会推断任何动作。",
    ),
    "Use current frame as reference": (
        "Use current frame as reference", "將目前影格設為參照", "將目前影格設為參照", "将当前帧设为参考",
    ),
    "Compare current with reference": (
        "Compare current with reference", "將目前影格與參照比較", "將目前影格與參照比較", "将当前帧与参考帧比较",
    ),
    "Clear": ("Clear", "清除", "清除", "清除"),
    "Show comparison details": (
        "Show comparison details", "顯示比較詳情", "顯示比較詳情", "显示比较详情",
    ),
    "Hide comparison details": (
        "Hide comparison details", "隱藏比較詳情", "隱藏比較詳情", "隐藏比较详情",
    ),
    "No local reference. Save an already captured frame, then compare a later frame from the same authorized window.": (
        "No local reference. Save an already captured frame, then compare a later frame from the same authorised window.",
        "沒有本機參照。請先儲存已擷取的影格，再與同一已授權視窗中較晚的影格比較。",
        "沒有本機參照。請先儲存已擷取的影格，再與同一已授權視窗中較晚的影格比較。",
        "没有本地参考。请先保存已采集的帧，再与同一已授权窗口中较晚的帧比较。",
    ),
    "The authorized source changed. The saved local reference was discarded.": (
        "The authorised source changed. The saved local reference was discarded.",
        "已授權來源已變更。已捨棄儲存的本機參照。",
        "已授權來源已變更。已捨棄儲存的本機參照。",
        "已授权来源已更改。已丢弃保存的本地参考。",
    ),
    "Comparison remains tied to its chosen frame pair; newer frame {0} was not added to that comparison. Wait for its result or clear the reference.": (
        "Comparison remains tied to its chosen frame pair; newer frame {0} was not added to that comparison. Wait for its result or clear the reference.",
        "比較仍只使用原先選定的影格配對；較新的影格 {0} 未加入該次比較。請等待結果或清除參照。",
        "比較仍只使用原先選定的影格配對；較新的影格 {0} 未加入該次比較。請等待結果或清除參照。",
        "比较仍只使用原先选定的帧配对；较新的帧 {0} 未加入该次比较。请等待结果或清除参考。",
    ),
    "The visible result covers frames {0}. New frame {1} is ready for a separate explicit comparison.": (
        "The visible result covers frames {0}. New frame {1} is ready for a separate explicit comparison.",
        "目前結果涵蓋影格 {0}。新影格 {1} 已就緒，可另行明確啟動比較。",
        "目前結果涵蓋影格 {0}。新影格 {1} 已就緒，可另行明確啟動比較。",
        "当前结果涵盖帧 {0}。新帧 {1} 已就绪，可另行明确启动比较。",
    ),
    "Reference frame {0} remains saved. New authorized frame {1} is ready; compare explicitly.": (
        "Reference frame {0} remains saved. New authorised frame {1} is ready; compare explicitly.",
        "參照影格 {0} 仍已儲存。新授權影格 {1} 已就緒，請明確啟動比較。",
        "參照影格 {0} 仍已儲存。新授權影格 {1} 已就緒，請明確啟動比較。",
        "参考帧 {0} 仍已保存。新授权帧 {1} 已就绪，请明确启动比较。",
    ),
    "Local reference and comparison were cleared. No image was captured or sent.": (
        "Local reference and comparison were cleared. No image was captured or sent.",
        "本機參照及比較結果已清除。沒有擷取或傳送影像。",
        "本機參照及比較結果已清除。沒有擷取或傳送影像。",
        "本地参考及比较结果已清除。没有采集或发送图像。",
    ),
    "Select and authorize one window, then capture a later preview frame before saving a reference.": (
        "Select and authorise one window, then capture a later preview frame before saving a reference.",
        "請選取並授權一個視窗，再擷取較晚的預覽影格，然後才儲存參照。",
        "請選取並授權一個視窗，再擷取較晚的預覽影格，然後才儲存參照。",
        "请先选择并授权一个窗口，再采集较晚的预览帧，然后才保存参考。",
    ),
    "Selected-window authorization or foreground focus changed; the scope was cleared.": (
        "Selected-window authorisation or foreground focus changed; the scope was cleared.",
        "所選視窗授權或前景焦點已變更；範圍已清除。",
        "所選視窗授權或前景焦點已變更；範圍已清除。",
        "所选窗口授权或前台焦点已更改；范围已清除。",
    ),
    "The current authorized frame could not be retained safely; no comparison reference was saved.": (
        "The current authorised frame could not be retained safely; no comparison reference was saved.",
        "無法安全保留目前已授權影格；沒有儲存比較參照。",
        "無法安全保留目前已授權影格；沒有儲存比較參照。",
        "无法安全保留当前已授权帧；没有保存比较参考。",
    ),
    "The preview changed while saving. No reference was retained; review the latest frame.": (
        "The preview changed while saving. No reference was retained; review the latest frame.",
        "儲存期間預覽已變更。沒有保留參照；請檢查最新影格。",
        "儲存期間預覽已變更。沒有保留參照；請檢查最新影格。",
        "保存期间预览已更改。没有保留参考；请检查最新帧。",
    ),
    "Reference saved from authorized frame {0} at {1}. Wait for a distinct later frame, then compare explicitly.": (
        "Reference saved from authorised frame {0} at {1}. Wait for a distinct later frame, then compare explicitly.",
        "已儲存授權影格 {0}（時間 {1}）作為參照。請等待另一張較晚影格，再明確啟動比較。",
        "已儲存授權影格 {0}（時間 {1}）作為參照。請等待另一張較晚影格，再明確啟動比較。",
        "已保存授权帧 {0}（时间 {1}）作为参考。请等待另一张较晚帧，再明确启动比较。",
    ),
    "The comparison result could not be delivered to the window. No result was kept. Keep the reference and wait for a later frame to retry, or clear it.": (
        "The comparison result could not be delivered to the window. No result was kept. Keep the reference and wait for a later frame to retry, or clear it.",
        "無法將比較結果顯示在視窗中。結果未保留。你可保留參照並等待較晚影格重試，或清除參照。",
        "無法將比較結果顯示在視窗中。結果未保留。你可保留參照並等待較晚影格重試，或清除參照。",
        "无法在窗口中显示比较结果。结果未保留。你可保留参考并等待较晚帧重试，或清除参考。",
    ),
    "The local comparison result was invalid and was discarded.": (
        "The local comparison result was invalid and was discarded.",
        "本機比較結果無效，已捨棄。", "本機比較結果無效，已捨棄。", "本地比较结果无效，已丢弃。",
    ),
    "The authorized source changed before comparison completed; the result was discarded.": (
        "The authorised source changed before comparison completed; the result was discarded.",
        "比較完成前已授權來源發生變更；結果已捨棄。",
        "比較完成前已授權來源發生變更；結果已捨棄。",
        "比较完成前已授权来源发生更改；结果已丢弃。",
    ),
    "Local comparison failed safely. No frame result was kept; wait for a new captured frame before retrying.": (
        "Local comparison failed safely. No frame result was kept; wait for a new captured frame before retrying.",
        "本機比較已安全停止。沒有保留影格結果；請等待新擷取的影格再重試。",
        "本機比較已安全停止。沒有保留影格結果；請等待新擷取的影格再重試。",
        "本地比较已安全停止。没有保留帧结果；请等待新采集的帧再重试。",
    ),
    "The frame order could not be verified; comparison details were discarded.": (
        "The frame order could not be verified; comparison details were discarded.",
        "無法驗證影格先後次序；比較詳情已捨棄。",
        "無法驗證影格先後順序；比較詳情已捨棄。",
        "无法验证帧先后顺序；比较详情已丢弃。",
    ),
    "Save one authorized frame as the local reference first.": (
        "Save one authorised frame as the local reference first.",
        "請先將一張已授權影格儲存為本機參照。",
        "請先將一張已授權影格儲存為本機參照。",
        "请先将一张已授权帧保存为本地参考。",
    ),
    "The current scope differs from the saved reference. Save a new reference for this scope.": (
        "The current scope differs from the saved reference. Save a new reference for this scope.",
        "目前範圍與已儲存參照不同。請為此範圍另存參照。",
        "目前範圍與已儲存參照不同。請為此範圍另存參照。",
        "当前范围与已保存参考不同。请为此范围另存参考。",
    ),
    "A distinct later captured frame is required. No new frame was captured.": (
        "A distinct later captured frame is required. No new frame was captured.",
        "必須使用另一張較晚擷取的影格。沒有新增擷取影格。",
        "必須使用另一張較晚擷取的影格。沒有新增擷取影格。",
        "必须使用另一张较晚采集的帧。没有新增采集帧。",
    ),
    "This frame was already used or a comparison is still running. Wait for a new frame.": (
        "This frame was already used or a comparison is still running. Wait for a new frame.",
        "此影格已使用，或比較仍在進行。請等待新影格。",
        "此影格已使用，或比較仍在進行。請等待新影格。",
        "此帧已使用，或比较仍在进行。请等待新帧。",
    ),
    "The authorized frames could not be copied for local comparison. No result was produced.": (
        "The authorised frames could not be copied for local comparison. No result was produced.",
        "無法複製已授權影格以進行本機比較。沒有產生結果。",
        "無法複製已授權影格以進行本機比較。沒有產生結果。",
        "无法复制已授权帧以进行本地比较。没有生成结果。",
    ),
    "The selected source changed before comparison started. No comparison was run.": (
        "The selected source changed before comparison started. No comparison was run.",
        "比較開始前所選來源已變更。沒有執行比較。",
        "比較開始前所選來源已變更。沒有執行比較。",
        "比较开始前所选来源已更改。没有执行比较。",
    ),
    "Comparing frames {0} and {1} locally. No image is sent or retained by the comparison worker.": (
        "Comparing frames {0} and {1} locally. No image is sent or retained by the comparison worker.",
        "正在本機比較影格 {0} 與 {1}。比較工作程序不會傳送或保留影像。",
        "正在本機比較影格 {0} 與 {1}。比較工作程序不會傳送或保留影像。",
        "正在本地比较帧 {0} 与 {1}。比较工作进程不会发送或保留图像。",
    ),
    "Local comparison could not start safely. No image was sent or result applied.": (
        "Local comparison could not start safely. No image was sent or result applied.",
        "無法安全開始本機比較。沒有傳送影像或套用結果。",
        "無法安全開始本機比較。沒有傳送影像或套用結果。",
        "无法安全开始本地比较。没有发送图像或应用结果。",
    ),

    # Explicit local bar measurement
    "Measure bar fill…": ("Measure bar fill…", "量度長條填充…", "量測長條填充…", "测量条形填充…"),
    "Hide bar measurement": ("Hide bar measurement", "隱藏長條量度", "隱藏長條量測", "隐藏条形测量"),
    "Local bar measurement": ("Local bar measurement", "本機長條量度", "本機長條量測", "本地条形测量"),
    "Use only the currently retained selected-window image while preview updates are paused. This is a static snapshot, not a live reading. No new capture, AI request, input, or saved data is used. Single-frame screen selection cannot be compared across captures.": (
        "Use only the currently retained selected-window image while preview updates are paused. This is a static snapshot, not a live reading. No new capture, AI request, input, or saved data is used. Single-frame screen selection cannot be compared across captures.",
        "只使用預覽更新已暫停時目前保留的所選視窗影像。這是靜態快照，不是即時讀取。功能不會新增擷取、AI 請求或輸入，也不會儲存資料。單次螢幕選取不能跨擷取影格比較。",
        "只使用預覽更新已暫停時目前保留的所選視窗影像。這是靜態快照，不是即時讀取。功能不會新增擷取、AI 請求或輸入，也不會儲存資料。單次螢幕選取不能跨擷取影格比較。",
        "只使用预览更新已暂停时当前保留的所选窗口图像。这是静态快照，不是实时读取。功能不会新增采集、AI 请求或输入，也不会保存数据。单次屏幕选择不能跨采集帧比较。",
    ),
    "Fill starts at:": ("Fill starts at:", "填充起點：", "填充起點：", "填充起点："),
    "Left to right": ("Left to right", "由左至右", "由左至右", "从左到右"),
    "Right to left": ("Right to left", "由右至左", "由右至左", "从右到左"),
    "Top to bottom": ("Top to bottom", "由上至下", "由上至下", "从上到下"),
    "Bottom to top": ("Bottom to top", "由下至上", "由下至上", "从下到上"),
    "X": ("X", "X", "X", "X"),
    "Y": ("Y", "Y", "Y", "Y"),
    "Width": ("Width", "寬度", "寬度", "宽度"),
    "Height": ("Height", "高度", "高度", "高度"),
    "Draw inner rectangle": ("Draw inner rectangle", "繪製內部矩形", "繪製內部矩形", "绘制内部矩形"),
    "Apply X / Y / Width / Height": (
        "Apply X / Y / Width / Height", "套用 X／Y／寬度／高度", "套用 X／Y／寬度／高度", "应用 X／Y／宽度／高度",
    ),
    "Sample endpoint colors": (
        "Sample endpoint colours", "取樣兩端色彩", "取樣兩端色彩", "采样两端颜色",
    ),
    "Confirm colors and calibrate": (
        "Confirm colours and calibrate", "確認色彩並校準", "確認色彩並校準", "确认颜色并校准",
    ),
    "Measure current paused frame": (
        "Measure current paused frame", "量度目前已暫停影格", "量測目前已暫停影格", "测量当前已暂停帧",
    ),
    "Clear bar measurement": ("Clear bar measurement", "清除長條量度", "清除長條量測", "清除条形测量"),
    "I confirm the first edge is fill and the last edge is background": (
        "I confirm the first edge is fill and the last edge is background",
        "我確認第一端是填充色，最後一端是背景色",
        "我確認第一端是填充色，最後一端是背景色",
        "我确认第一端是填充色，最后一端是背景色",
    ),
    "No endpoint colors sampled.": (
        "No endpoint colours sampled.", "尚未取樣兩端色彩。", "尚未取樣兩端色彩。", "尚未采样两端颜色。",
    ),
    "Choose where the fill starts before drawing the rectangle.": (
        "Choose where the fill starts before drawing the rectangle.",
        "繪製矩形前，請先選擇填充方向。",
        "繪製矩形前，請先選擇填充方向。",
        "绘制矩形前，请先选择填充方向。",
    ),
    "Single-frame screen selection cannot be used for bar measurement.": (
        "Single-frame screen selection cannot be used for bar measurement.",
        "單次螢幕選取不能用於長條量度。",
        "單次螢幕選取不能用於長條量測。",
        "单次屏幕选择不能用于条形测量。",
    ),
    "New selection started. Previous endpoint roles and estimates were cleared.": (
        "New selection started. Previous endpoint roles and estimates were cleared.",
        "已開始新選取。先前的端點角色及估算已清除。",
        "已開始新選取。先前的端點角色及估算已清除。",
        "已开始新选择。先前的端点角色及估算已清除。",
    ),
    "The rectangle could not be displayed for the current authorized frame.": (
        "The rectangle could not be displayed for the current authorised frame.",
        "無法在目前已授權影格上顯示矩形。",
        "無法在目前已授權影格上顯示矩形。",
        "无法在当前已授权帧上显示矩形。",
    ),
    "Rectangle applied. Sampling endpoint colors is a separate action.": (
        "Rectangle applied. Sampling endpoint colours is a separate action.",
        "矩形已套用。取樣兩端色彩是另一項獨立操作。",
        "矩形已套用。取樣兩端色彩是另一項獨立操作。",
        "矩形已应用。采样两端颜色是另一项独立操作。",
    ),
    "Rectangle cancelled; no endpoint colors were sampled.": (
        "Rectangle cancelled; no endpoint colours were sampled.",
        "矩形選取已取消；沒有取樣端點色彩。",
        "矩形選取已取消；沒有取樣端點色彩。",
        "矩形选择已取消；没有采样端点颜色。",
    ),
    "Keep the complete drag inside the displayed image and try again.": (
        "Keep the complete drag inside the displayed image and try again.",
        "請將整段拖曳保持在顯示影像內，然後重試。",
        "請將整段拖曳保持在顯示影像內，然後重試。",
        "请将整段拖动保持在显示图像内，然后重试。",
    ),
    "Selection expired; no endpoint colors were sampled.": (
        "Selection expired; no endpoint colours were sampled.",
        "選取已逾期；沒有取樣端點色彩。",
        "選取已逾期；沒有取樣端點色彩。",
        "选择已过期；没有采样端点颜色。",
    ),
    "Rectangle rejected; no endpoint colors were sampled.": (
        "Rectangle rejected; no endpoint colours were sampled.",
        "矩形已拒絕；沒有取樣端點色彩。",
        "矩形已拒絕；沒有取樣端點色彩。",
        "矩形已拒绝；没有采样端点颜色。",
    ),
    "Rectangle selected. Sampling endpoint colors remains a separate explicit action.": (
        "Rectangle selected. Sampling endpoint colours remains a separate explicit action.",
        "矩形已選取。取樣端點色彩仍須另行明確操作。",
        "矩形已選取。取樣端點色彩仍須另行明確操作。",
        "矩形已选择。采样端点颜色仍须另行明确操作。",
    ),
    "Sampling in progress. No image will be retained by the result.": (
        "Sampling in progress. No image will be retained by the result.",
        "正在取樣。結果不會保留影像。",
        "正在取樣。結果不會保留影像。",
        "正在采样。结果不会保留图像。",
    ),
    "Inspecting the selected, already retained rectangle only.": (
        "Inspecting the selected, already retained rectangle only.",
        "只檢查已選取並已保留的矩形。",
        "只檢查已選取並已保留的矩形。",
        "只检查已选择并已保留的矩形。",
    ),
    "No endpoint colors were retained. Sample again on a valid paused frame.": (
        "No endpoint colours were retained. Sample again on a valid paused frame.",
        "沒有保留端點色彩。請在有效的暫停影格重新取樣。",
        "沒有保留端點色彩。請在有效的暫停影格重新取樣。",
        "没有保留端点颜色。请在有效的暂停帧重新采样。",
    ),
    "The sample and any previous calibration were cleared. Sample this frame again.": (
        "The sample and any previous calibration were cleared. Sample this frame again.",
        "取樣及任何先前校準均已清除。請重新取樣此影格。",
        "取樣及任何先前校準均已清除。請重新取樣此影格。",
        "采样及任何先前校准均已清除。请重新采样此帧。",
    ),
    "The calibration was cleared. Sample and confirm the current bar again.": (
        "The calibration was cleared. Sample and confirm the current bar again.",
        "校準已清除。請重新取樣並確認目前長條。",
        "校準已清除。請重新取樣並確認目前長條。",
        "校准已清除。请重新采样并确认当前条形。",
    ),
    "Bar selection, colors, and result cleared. No image was retained by this panel.": (
        "Bar selection, colours, and result cleared. No image was retained by this panel.",
        "長條選取、色彩及結果已清除。此面板沒有保留影像。",
        "長條選取、色彩及結果已清除。此面板沒有保留影像。",
        "条形选择、颜色及结果已清除。此面板没有保留图像。",
    ),
    "A newer authorized frame is still required before this tool can be used.": (
        "A newer authorised frame is still required before this tool can be used.",
        "使用此工具前仍須取得較新的授權影格。",
        "使用此工具前仍須取得較新的授權影格。",
        "使用此工具前仍须取得较新的授权帧。",
    ),
    "Selection or direction changed. Sample endpoint colors again; prior calibration was discarded.": (
        "Selection or direction changed. Sample endpoint colours again; prior calibration was discarded.",
        "選取或方向已變更。請重新取樣端點色彩；先前校準已捨棄。",
        "選取或方向已變更。請重新取樣端點色彩；先前校準已捨棄。",
        "选择或方向已更改。请重新采样端点颜色；先前校准已丢弃。",
    ),
    "The prior calibration and estimate were cleared. Apply or draw the rectangle, then sample explicitly.": (
        "The prior calibration and estimate were cleared. Apply or draw the rectangle, then sample explicitly.",
        "先前校準及估算已清除。請套用或繪製矩形，再明確取樣。",
        "先前校準及估算已清除。請套用或繪製矩形，再明確取樣。",
        "先前校准及估算已清除。请应用或绘制矩形，再明确采样。",
    ),

    # Bounded refusal reasons for bar measurement
    "Unknown — the retained image is unavailable. Re-select the window and pause on a new frame.": (
        "Unknown — the retained image is unavailable. Re-select the window and pause on a new frame.",
        "未知 — 保留影像不可用。請重新選取視窗，並在新影格暫停。",
        "未知 — 保留影像不可用。請重新選取視窗，並在新影格暫停。",
        "未知 — 保留图像不可用。请重新选择窗口，并在新帧暂停。",
    ),
    "Unknown — this frame format cannot be measured. Re-select the authorized window.": (
        "Unknown — this frame format cannot be measured. Re-select the authorised window.",
        "未知 — 無法量度此影格格式。請重新選取已授權視窗。",
        "未知 — 無法量測此影格格式。請重新選取已授權視窗。",
        "未知 — 无法测量此帧格式。请重新选择已授权窗口。",
    ),
    "Unknown — choose a fill direction before sampling.": (
        "Unknown — choose a fill direction before sampling.", "未知 — 取樣前請選擇填充方向。", "未知 — 取樣前請選擇填充方向。", "未知 — 采样前请选择填充方向。",
    ),
    "Unknown — draw or enter a valid inner rectangle inside the frame.": (
        "Unknown — draw or enter a valid inner rectangle inside the frame.",
        "未知 — 請在影格內繪製或輸入有效的內部矩形。",
        "未知 — 請在影格內繪製或輸入有效的內部矩形。",
        "未知 — 请在帧内绘制或输入有效的内部矩形。",
    ),
    "Unknown — keep the complete rectangle inside the retained image.": (
        "Unknown — keep the complete rectangle inside the retained image.",
        "未知 — 請將整個矩形保持在保留影像內。",
        "未知 — 請將整個矩形保持在保留影像內。",
        "未知 — 请将整个矩形保持在保留图像内。",
    ),
    "Unknown — the current exclusion-mask list is invalid. Re-select the authorized scope.": (
        "Unknown — the current exclusion-mask list is invalid. Re-select the authorised scope.",
        "未知 — 目前排除遮罩清單無效。請重新選取已授權範圍。",
        "未知 — 目前排除遮罩清單無效。請重新選取已授權範圍。",
        "未知 — 当前排除遮罩列表无效。请重新选择已授权范围。",
    ),
    "Unknown — the bar rectangle touches an exclusion mask. Choose a separate unmasked rectangle.": (
        "Unknown — the bar rectangle touches an exclusion mask. Choose a separate unmasked rectangle.",
        "未知 — 長條矩形與排除遮罩相交。請另選未遮罩矩形。",
        "未知 — 長條矩形與排除遮罩相交。請另選未遮罩矩形。",
        "未知 — 条形矩形与排除遮罩相交。请选择其他未遮罩矩形。",
    ),
    "Unknown — the bar axis must be 24 to 2,048 source pixels.": (
        "Unknown — the bar axis must be 24 to 2,048 source pixels.",
        "未知 — 長條軸長必須介乎 24 至 2,048 個來源像素。",
        "未知 — 長條軸長必須介於 24 至 2,048 個來源像素。",
        "未知 — 条形轴长必须介于 24 至 2,048 个源像素。",
    ),
    "Unknown — the bar thickness must be 4 to 128 source pixels.": (
        "Unknown — the bar thickness must be 4 to 128 source pixels.",
        "未知 — 長條厚度必須介乎 4 至 128 個來源像素。",
        "未知 — 長條厚度必須介於 4 至 128 個來源像素。",
        "未知 — 条形厚度必须介于 4 至 128 个源像素。",
    ),
    "Unknown — choose a rectangle at least three times longer than it is thick.": (
        "Unknown — choose a rectangle at least three times longer than it is thick.",
        "未知 — 請選擇長度至少為厚度三倍的矩形。",
        "未知 — 請選擇長度至少為厚度三倍的矩形。",
        "未知 — 请选择长度至少为厚度三倍的矩形。",
    ),
    "Unknown — choose a smaller rectangle within the pixel limit.": (
        "Unknown — choose a smaller rectangle within the pixel limit.",
        "未知 — 請選擇符合像素上限的較小矩形。",
        "未知 — 請選擇符合像素上限的較小矩形。",
        "未知 — 请选择符合像素上限的较小矩形。",
    ),
    "Unknown — transparent pixels are not measured. Choose a fully opaque frame area.": (
        "Unknown — transparent pixels are not measured. Choose a fully opaque frame area.",
        "未知 — 不會量度透明像素。請選擇完全不透明的影格區域。",
        "未知 — 不會量測透明像素。請選擇完全不透明的影格區域。",
        "未知 — 不会测量透明像素。请选择完全不透明的帧区域。",
    ),
    "Unknown — explicitly confirm which endpoint is fill and which is background.": (
        "Unknown — explicitly confirm which endpoint is fill and which is background.",
        "未知 — 請明確確認哪一端是填充色，哪一端是背景色。",
        "未知 — 請明確確認哪一端是填充色，哪一端是背景色。",
        "未知 — 请明确确认哪一端是填充色，哪一端是背景色。",
    ),
    "Unknown — both endpoint colors must be visible in a partially filled bar.": (
        "Unknown — both endpoint colours must be visible in a partially filled bar.",
        "未知 — 未填滿的長條中必須同時看見兩種端點色彩。",
        "未知 — 未填滿的長條中必須同時看見兩種端點色彩。",
        "未知 — 未填满的条形中必须同时看见两种端点颜色。",
    ),
    "Unknown — endpoint colors have insufficient contrast. Choose a clearer bar.": (
        "Unknown — endpoint colours have insufficient contrast. Choose a clearer bar.",
        "未知 — 端點色彩對比不足。請選擇更清晰的長條。",
        "未知 — 端點色彩對比不足。請選擇更清晰的長條。",
        "未知 — 端点颜色对比不足。请选择更清晰的条形。",
    ),
    "Unknown — endpoint colors are not consistent enough. Choose a flatter rectangle.": (
        "Unknown — endpoint colours are not consistent enough. Choose a flatter rectangle.",
        "未知 — 端點色彩不夠一致。請選擇色彩較均勻的矩形。",
        "未知 — 端點色彩不夠一致。請選擇色彩較均勻的矩形。",
        "未知 — 端点颜色不够一致。请选择颜色更均匀的矩形。",
    ),
    "Unknown — the color calibration is invalid. Clear it and sample the paused frame again.": (
        "Unknown — the colour calibration is invalid. Clear it and sample the paused frame again.",
        "未知 — 色彩校準無效。請清除校準，並重新取樣暫停影格。",
        "未知 — 色彩校準無效。請清除校準，並重新取樣暫停影格。",
        "未知 — 颜色校准无效。请清除校准，并重新采样暂停帧。",
    ),
    "Unknown — the selected rectangle changed. Re-select and calibrate it.": (
        "Unknown — the selected rectangle changed. Re-select and calibrate it.",
        "未知 — 所選矩形已變更。請重新選取並校準。",
        "未知 — 所選矩形已變更。請重新選取並校準。",
        "未知 — 所选矩形已更改。请重新选择并校准。",
    ),
    "Unknown — the fill boundary is reversed or has multiple segments. Check direction and rectangle.": (
        "Unknown — the fill boundary is reversed or has multiple segments. Check direction and rectangle.",
        "未知 — 填充邊界方向相反或分成多段。請檢查方向及矩形。",
        "未知 — 填充邊界方向相反或分成多段。請檢查方向及矩形。",
        "未知 — 填充边界方向相反或分成多段。请检查方向及矩形。",
    ),
    "Unknown — the transition could not be located. Wait for a partial fill and calibrate again.": (
        "Unknown — the transition could not be located. Wait for a partial fill and calibrate again.",
        "未知 — 找不到填充轉換位置。請等待部分填充，再重新校準。",
        "未知 — 找不到填充轉換位置。請等待部分填充，再重新校準。",
        "未知 — 找不到填充转换位置。请等待部分填充，再重新校准。",
    ),
    "Unknown — too many uncertain pixels occur at the boundary. Choose a clearer frame.": (
        "Unknown — too many uncertain pixels occur at the boundary. Choose a clearer frame.",
        "未知 — 邊界上有太多不確定像素。請選擇更清晰的影格。",
        "未知 — 邊界上有太多不確定像素。請選擇更清晰的影格。",
        "未知 — 边界上有太多不确定像素。请选择更清晰的帧。",
    ),
    "Unknown — uncertain pixels occur away from one boundary. Choose a clearer rectangle.": (
        "Unknown — uncertain pixels occur away from one boundary. Choose a clearer rectangle.",
        "未知 — 不確定像素位於邊界以外。請選擇更清晰的矩形。",
        "未知 — 不確定像素位於邊界以外。請選擇更清晰的矩形。",
        "未知 — 不确定像素位于边界以外。请选择更清晰的矩形。",
    ),
    "Unknown — too few pixels match the confirmed colors. Check the bar and resample.": (
        "Unknown — too few pixels match the confirmed colours. Check the bar and resample.",
        "未知 — 符合已確認色彩的像素不足。請檢查長條並重新取樣。",
        "未知 — 符合已確認色彩的像素不足。請檢查長條並重新取樣。",
        "未知 — 符合已确认颜色的像素不足。请检查条形并重新采样。",
    ),
    "Unknown — scan lines disagree. Check the rectangle and frame.": (
        "Unknown — scan lines disagree. Check the rectangle and frame.",
        "未知 — 掃描線結果不一致。請檢查矩形及影格。",
        "未知 — 掃描線結果不一致。請檢查矩形及影格。",
        "未知 — 扫描线结果不一致。请检查矩形及帧。",
    ),
    "Unknown — the fill boundary varies too much across the bar. Choose a more consistent frame.": (
        "Unknown — the fill boundary varies too much across the bar. Choose a more consistent frame.",
        "未知 — 長條各處的填充邊界差異過大。請選擇更一致的影格。",
        "未知 — 長條各處的填充邊界差異過大。請選擇更一致的影格。",
        "未知 — 条形各处的填充边界差异过大。请选择更一致的帧。",
    ),
    "Unknown — the measured boundary failed validation. No value was kept.": (
        "Unknown — the measured boundary failed validation. No value was kept.",
        "未知 — 量度邊界未通過驗證。沒有保留數值。",
        "未知 — 量測邊界未通過驗證。沒有保留數值。",
        "未知 — 测量边界未通过验证。没有保留数值。",
    ),
    "Unknown — the bar could not be verified. Clear the selection and choose a new paused frame.": (
        "Unknown — the bar could not be verified. Clear the selection and choose a new paused frame.",
        "未知 — 無法驗證長條。請清除選取，並選擇新的暫停影格。",
        "未知 — 無法驗證長條。請清除選取，並選擇新的暫停影格。",
        "未知 — 无法验证条形。请清除选择，并选择新的暂停帧。",
    ),

    # Retained-frame crop, mask and scope handling
    # OpenAI-Codex_SourceCode03
    # OpenAI-Codex_SourceCode01: optional mask guidance for the retained frame.
    "Open mask tools": ("Open mask tools", "開啟遮罩工具", "開啟遮罩工具", "打开遮罩工具"),
    "No masks applied. Masks are optional.": (
        "No masks applied. Masks are optional.",
        "尚未套用遮罩。遮罩是選用功能。",
        "尚未套用遮罩。遮罩是選用功能。",
        "尚未应用遮罩。遮罩为可选功能。",
    ),
    "Mask next drag": ("Mask next drag", "遮罩下次拖曳區域", "遮罩下次拖曳區域", "遮罩下次拖动区域"),
    "Cancel mask selection": ("Cancel mask selection", "取消選取遮罩", "取消選取遮罩", "取消选择遮罩"),
    "Finish or cancel mask selection in Game Monitor before using AI review.": (
        "Finish or cancel mask selection in Game Monitor before using AI review.",
        "使用 AI 檢視前，請在遊戲監察完成或取消遮罩選取。",
        "使用 AI 檢視前，請在遊戲監控完成或取消遮罩選取。",
        "使用 AI 检查前，请在游戏监控完成或取消遮罩选择。",
    ),
    "The selected image is not ready for AI review.": (
        "The selected image is not ready for AI review.",
        "所選影像尚未可供 AI 檢視。",
        "所選影像尚未準備好供 AI 檢視。",
        "所选图像尚未准备好供 AI 检查。",
    ),
    "The frame changed. Pause the preview and drag again, or cancel mask selection.": (
        "The frame changed. Pause the preview and drag again, or cancel mask selection.",
        "影格已變更。請暫停預覽後再次拖曳，或取消選取遮罩。",
        "影格已變更。請暫停預覽後再次拖曳，或取消選取遮罩。",
        "画面帧已改变。请暂停预览后重新拖动，或取消选择遮罩。",
    ),
    "Mask selection cancelled. Applied masks were kept. Review the image before giving new vision consent.": (
        "Mask selection cancelled. Applied masks were kept. Review the image before giving new vision consent.",
        "已取消選取遮罩，並保留已套用的遮罩。重新授權 AI 視覺檢視前，請先檢視影像。",
        "已取消選取遮罩，並保留已套用的遮罩。重新同意 AI 視覺檢視前，請先檢視影像。",
        "已取消选择遮罩，并保留已应用的遮罩。重新同意 AI 视觉检查前，请先查看图像。",
    ),
    "The selected scope was cleared safely after a display cleanup error.": (
        "The selected scope was cleared safely after a display cleanup error.",
        "顯示清理發生錯誤後，已安全清除所選範圍。",
        "顯示清理發生錯誤後，已安全清除所選範圍。",
        "显示清理发生错误后，已安全清除所选范围。",
    ),
    "The new area could not be verified. The retained frame is unchanged.": (
        "The new area could not be verified. The retained frame is unchanged.",
        "無法驗證新區域。保留影格維持不變。",
        "無法驗證新區域。保留影格維持不變。",
        "无法验证新区域。保留帧保持不变。",
    ),
    "The retained frame changed during selection. Choose an area again.": (
        "The retained frame changed during selection. Choose an area again.",
        "選取期間保留影格已變更。請重新選擇區域。",
        "選取期間保留影格已變更。請重新選擇區域。",
        "选择期间保留帧已更改。请重新选择区域。",
    ),
    "The retained area changed. A new local reference is required.": (
        "The retained area changed. A new local reference is required.",
        "保留區域已變更。必須建立新的本機參照。",
        "保留區域已變更。必須建立新的本機參照。",
        "保留区域已更改。必须建立新的本地参考。",
    ),
    "The retained area changed. Bar samples and calibration were cleared.": (
        "The retained area changed. Bar samples and calibration were cleared.",
        "保留區域已變更。長條取樣及校準已清除。",
        "保留區域已變更。長條取樣及校準已清除。",
        "保留区域已更改。条形采样及校准已清除。",
    ),
    "The retained area changed. Screen review results and prior frames were cleared.": (
        "The retained area changed. Screen review results and prior frames were cleared.",
        "保留區域已變更。螢幕檢視結果及先前影格已清除。",
        "保留區域已變更。螢幕檢視結果及先前影格已清除。",
        "保留区域已更改。屏幕检查结果及先前帧已清除。",
    ),
    "The source or page changed. Select current visual projects and review bounds again.": (
        "The source or page changed. Select current visual projects and review bounds again.",
        "來源或頁面已變更。請重新選取目前視覺專案並檢視邊界。",
        "來源或頁面已變更。請重新選取目前視覺專案並檢視邊界。",
        "来源或页面已更改。请重新选择当前视觉项目并检查边界。",
    ),
    "The retained scope changed during display. A newer selection was left untouched.": (
        "The retained scope changed during display. A newer selection was left untouched.",
        "顯示期間保留範圍已變更。較新的選取未受影響。",
        "顯示期間保留範圍已變更。較新的選取未受影響。",
        "显示期间保留范围已更改。较新的选择未受影响。",
    ),
    "Retain an authorized preview before selecting a smaller area.": (
        "Retain an authorised preview before selecting a smaller area.",
        "請先保留已授權預覽，再選取較小區域。",
        "請先保留已授權預覽，再選取較小區域。",
        "请先保留已授权预览，再选择较小区域。",
    ),
    "Crop offsets must be nonnegative integers.": (
        "Crop offsets must be non-negative integers.",
        "裁切偏移量必須是非負整數。", "裁切偏移量必須是非負整數。", "裁剪偏移量必须是非负整数。",
    ),
    "The full 480x300 crop must fit inside the retained frame.": (
        "The full 480x300 crop must fit inside the retained frame.",
        "完整的 480x300 裁切區必須位於保留影格內。",
        "完整的 480x300 裁切區必須位於保留影格內。",
        "完整的 480x300 裁剪区域必须位于保留帧内。",
    ),
    "Unknown — the paused selected-window frame changed. Clear and re-authorize before drawing.": (
        "Unknown — the paused selected-window frame changed. Clear and re-authorise before drawing.",
        "未知 — 已暫停的所選視窗影格已變更。請先清除並重新授權，再開始繪製。",
        "未知 — 已暫停的所選視窗影格已變更。請先清除並重新授權，再開始繪製。",
        "未知 — 已暂停的所选窗口帧已更改。请先清除并重新授权，再开始绘制。",
    ),
    "Click another upper-left point or clear the preview.": (
        "Click another upper-left point or clear the preview.",
        "請點選另一個左上角位置，或清除預覽。",
        "請點選另一個左上角位置，或清除預覽。",
        "请点击另一个左上角位置，或清除预览。",
    ),
    "Window changed. Select it again.": (
        "Window changed. Select it again.", "視窗已變更。請重新選取。", "視窗已變更。請重新選取。", "窗口已更改。请重新选择。",
    ),
    "No more than 64 exclusion masks can be applied to one selected image": (
        "No more than 64 exclusion masks can be applied to one selected image",
        "每張所選影像最多可套用 64 個排除遮罩",
        "每張所選影像最多可套用 64 個排除遮罩",
        "每张所选图像最多可应用 64 个排除遮罩",
    ),
    "The exclusion masks changed. Save a new local reference after reviewing this scope.": (
        "The exclusion masks changed. Save a new local reference after reviewing this scope.",
        "排除遮罩已變更。檢視此範圍後，請另存新的本機參照。",
        "排除遮罩已變更。檢視此範圍後，請另存新的本機參照。",
        "排除遮罩已更改。检查此范围后，请另存新的本地参考。",
    ),
    "An exclusion mask changed the visible pixels. Select the visual region and consent again.": (
        "An exclusion mask changed the visible pixels. Select the visual region and consent again.",
        "排除遮罩已改變可見像素。請重新選取視覺區域並再次同意。",
        "排除遮罩已改變可見像素。請重新選取視覺區域並再次同意。",
        "排除遮罩已更改可见像素。请重新选择视觉区域并再次同意。",
    ),
    "An exclusion mask changed. Select projects and review the masked frame again.": (
        "An exclusion mask changed. Select projects and review the masked frame again.",
        "排除遮罩已變更。請重新選取專案並檢視已遮罩影格。",
        "排除遮罩已變更。請重新選取專案並檢視已遮罩影格。",
        "排除遮罩已更改。请重新选择项目并检查已遮罩帧。",
    ),
    "Black exclusion mask {0} applied to this selected image. Review the black overlay, then separately confirm each vision request.": (
        "Black exclusion mask {0} applied to this selected image. Review the black overlay, then separately confirm each vision request.",
        "已對所選影像套用黑色排除遮罩 {0}。請檢視黑色遮罩，並為每次視覺請求另行確認。",
        "已對所選影像套用黑色排除遮罩 {0}。請檢視黑色遮罩，並為每次視覺請求另行確認。",
        "已对所选图像应用黑色排除遮罩 {0}。请检查黑色遮罩，并为每次视觉请求另行确认。",
    ),
    "Region selection failed; the previous selection and consent were revoked.": (
        "Region selection failed; the previous selection and consent were revoked.",
        "區域選取失敗；先前選取及同意已撤銷。",
        "區域選取失敗；先前選取及同意已撤銷。",
        "区域选择失败；先前选择及同意已撤销。",
    ),
    "No visual region is selected. Review the image and choose a smaller unmasked region.": (
        "No visual region is selected. Review the image and choose a smaller unmasked region.",
        "尚未選取視覺區域。請檢視影像並選擇較小的未遮罩區域。",
        "尚未選取視覺區域。請檢視影像並選擇較小的未遮罩區域。",
        "尚未选择视觉区域。请检查图像并选择较小的未遮罩区域。",
    ),
    "Retain a preview before selecting a crop.": (
        "Retain a preview before selecting a crop.", "選取裁切區前請先保留預覽。", "選取裁切區前請先保留預覽。", "选择裁剪区域前请先保留预览。",
    ),
    "The retained preview is smaller than 480x300 pixels.": (
        "The retained preview is smaller than 480x300 pixels.",
        "保留預覽小於 480x300 像素。", "保留預覽小於 480x300 像素。", "保留预览小于 480x300 像素。",
    ),
    "The crop selection changed. Select the visual region and consent again.": (
        "The crop selection changed. Select the visual region and consent again.",
        "裁切選取已變更。請重新選取視覺區域並再次同意。",
        "裁切選取已變更。請重新選取視覺區域並再次同意。",
        "裁剪选择已更改。请重新选择视觉区域并再次同意。",
    ),
    "Click the 480x300 box's upper-left corner, or enter exact x/y offsets below. Inherited black masks stay black and are clipped to the smaller area.": (
        "Click the 480x300 box's upper-left corner, or enter exact x/y offsets below. Inherited black masks stay black and are clipped to the smaller area.",
        "請點選 480x300 方框的左上角，或在下方輸入精確 x／y 偏移量。繼承的黑色遮罩會保持黑色，並裁切至較小區域。",
        "請點選 480x300 方框的左上角，或在下方輸入精確 x／y 偏移量。繼承的黑色遮罩會保持黑色，並裁切至較小區域。",
        "请点击 480x300 方框的左上角，或在下方输入精确 x／y 偏移量。继承的黑色遮罩会保持黑色，并裁剪至较小区域。",
    ),
    "Retain and select a local image region before adding an exclusion mask.": (
        "Retain and select a local image region before adding an exclusion mask.",
        "新增排除遮罩前，請先保留並選取本機影像區域。",
        "新增排除遮罩前，請先保留並選取本機影像區域。",
        "新增排除遮罩前，请先保留并选择本地图像区域。",
    ),
    "Mask selection started. Select the visual region and consent again after applying it.": (
        "Mask selection started. Select the visual region and consent again after applying it.",
        "已開始選取遮罩。套用後請重新選取視覺區域並再次同意。",
        "已開始選取遮罩。套用後請重新選取視覺區域並再次同意。",
        "已开始选择遮罩。应用后请重新选择视觉区域并再次同意。",
    ),
    "Drag over sensitive content to black it out before local analysis or vision. Masks are shown in black.": (
        "Drag over sensitive content to black it out before local analysis or vision. Masks are shown in black.",
        "進行本機分析或視覺檢視前，請拖曳遮黑敏感內容。遮罩會以黑色顯示。",
        "進行本機分析或視覺檢視前，請拖曳遮黑敏感內容。遮罩會以黑色顯示。",
        "进行本地分析或视觉检查前，请拖动遮黑敏感内容。遮罩会以黑色显示。",
    ),
    "There are no exclusion masks to clear.": (
        "There are no exclusion masks to clear.", "沒有可清除的排除遮罩。", "沒有可清除的排除遮罩。", "没有可清除的排除遮罩。",
    ),
    "Masked pixels cannot be recovered from this retained image. Re-select the source for a new unmasked capture.": (
        "Masked pixels cannot be recovered from this retained image. Re-select the source for a new unmasked capture.",
        "無法從此保留影像還原已遮罩像素。請重新選取來源以進行新的未遮罩擷取。",
        "無法從此保留影像還原已遮罩像素。請重新選取來源以進行新的未遮罩擷取。",
        "无法从此保留图像还原已遮罩像素。请重新选择来源以进行新的未遮罩采集。",
    ),
    "Retain a preview and select a crop first.": (
        "Retain a preview and select a crop first.", "請先保留預覽並選取裁切區。", "請先保留預覽並選取裁切區。", "请先保留预览并选择裁剪区域。",
    ),
    "Analysis used the retained image only; no game input was sent.": (
        "Analysis used the retained image only; no game input was sent.",
        "分析只使用保留影像；沒有送出遊戲輸入。",
        "分析只使用保留影像；沒有送出遊戲輸入。",
        "分析只使用保留图像；没有发送游戏输入。",
    ),
    "The learning data changed while choosing a file. Open it again.": (
        "The learning data changed while choosing a file. Open it again.",
        "選取檔案期間學習資料已變更。請重新開啟。",
        "選取檔案期間學習資料已變更。請重新開啟。",
        "选择文件期间学习数据已更改。请重新打开。",
    ),
    "The learning data changed while reading the file. Open it again.": (
        "The learning data changed while reading the file. Open it again.",
        "讀取檔案期間學習資料已變更。請重新開啟。",
        "讀取檔案期間學習資料已變更。請重新開啟。",
        "读取文件期间学习数据已更改。请重新打开。",
    ),

    # Local image analysis and result descriptions
    "Scope: {0}": ("Scope: {0}", "範圍：{0}", "範圍：{0}", "范围：{0}"),
    "Source pixels {0} of {1}; retained image 480×300.": (
        "Source pixels {0} of {1}; retained image 480×300.",
        "來源像素 {0}，來源總尺寸 {1}；保留影像為 480×300。",
        "來源像素 {0}，來源總尺寸 {1}；保留影像為 480×300。",
        "源像素 {0}，源总尺寸 {1}；保留图像为 480×300。",
    ),
    "Pixel observation: dx={0}, dy={1}": (
        "Pixel observation: dx={0}, dy={1}", "像素觀察：dx={0}，dy={1}", "像素觀察：dx={0}，dy={1}", "像素观察：dx={0}，dy={1}",
    ),
    "Visual rule (choose_action): {0}": (
        "Visual rule (choose_action): {0}", "視覺規則（choose_action）：{0}", "視覺規則（choose_action）：{0}", "视觉规则（choose_action）：{0}",
    ),
    "Local model prediction: no local model loaded.": (
        "Local model prediction: no local model loaded.", "本機模型預測：尚未載入本機模型。", "本機模型預測：尚未載入本機模型。", "本地模型预测：尚未加载本地模型。",
    ),
    "{0} prediction: {1}.": ("{0} prediction: {1}.", "{0} 預測：{1}。", "{0} 預測：{1}。", "{0} 预测：{1}。"),
    "Model source: {0} ({1} samples).": (
        "Model source: {0} ({1} samples).", "模型來源：{0}（{1} 個樣本）。", "模型來源：{0}（{1} 個樣本）。", "模型来源：{0}（{1} 个样本）。",
    ),
    "Source: this retained image only; no game state or input automation.": (
        "Source: this retained image only; no game state or input automation.",
        "來源：只使用此保留影像；不包含遊戲狀態或自動輸入。",
        "來源：只使用此保留影像；不包含遊戲狀態或自動輸入。",
        "来源：仅使用此保留图像；不包含游戏状态或自动输入。",
    ),
    "The selected-window direction is unavailable. Review the current frame.": (
        "The selected-window direction is unavailable. Review the current frame.",
        "所選視窗方向輸入不可用。請檢查目前影格。",
        "所選視窗方向輸入不可用。請檢查目前影格。",
        "所选窗口方向输入不可用。请检查当前帧。",
    ),
    "Select and authorize a window, then pause its current frame before choosing a direction.": (
        "Select and authorise a window, then pause its current frame before choosing a direction.",
        "請選取並授權視窗，然後暫停目前影格，再選擇方向。",
        "請選取並授權視窗，然後暫停目前影格，再選擇方向。",
        "请先选择并授权窗口，然后暂停当前帧，再选择方向。",
    ),
    "No current visual prediction. Preview the authorized region again.": (
        "No current visual prediction. Preview the authorised region again.",
        "目前沒有視覺預測。請重新預覽已授權範圍。",
        "目前沒有視覺預測。請重新預覽已授權範圍。",
        "当前没有视觉预测。请重新预览已授权区域。",
    ),
    "The one-time direction ended. The paused frame and its results were cleared.": (
        "The one-time direction ended. The paused frame and its results were cleared.",
        "一次性方向輸入已結束。暫停影格及其結果已清除。",
        "一次性方向輸入已結束。暫停影格及其結果已清除。",
        "一次性方向输入已结束。暂停帧及其结果已清除。",
    ),
    "A display image cannot receive a direction. Select and authorize a window instead.": (
        "A display image cannot receive a direction. Select and authorise a window instead.",
        "螢幕影像不能接收方向輸入。請改為選取並授權視窗。",
        "螢幕影像不能接收方向輸入。請改為選取並授權視窗。",
        "屏幕图像不能接收方向输入。请改为选择并授权窗口。",
    ),
    "Selected source authorization was cleared after a cleanup error.": (
        "Selected source authorisation was cleared after a cleanup error.",
        "清理發生錯誤後，已清除所選來源授權。",
        "清理發生錯誤後，已清除所選來源授權。",
        "清理发生错误后，已清除所选来源授权。",
    ),

    # Current-frame review and conservative taught-label search
    "Locate a result on the frame": ("Locate a result on the frame", "在影格上定位結果", "在影格上定位結果", "在帧上定位结果"),
    "Select a reviewed result to locate it.": (
        "Select a reviewed result to locate it.", "請選取已檢視的結果以定位。", "請選取已檢視的結果以定位。", "请选择已检查的结果以定位。",
    ),
    "Locate on frame": ("Locate on frame", "在影格上定位", "在影格上定位", "在帧上定位"),
    "Close preview": ("Close preview", "關閉預覽", "關閉預覽", "关闭预览"),
    "A paused authorized frame is required": (
        "A paused authorised frame is required", "需要已暫停並已授權的影格", "需要已暫停並已授權的影格", "需要已暂停并已授权的帧",
    ),
    "The retained frame changed": ("The retained frame changed", "保留影格已變更", "保留影格已變更", "保留帧已更改"),
    "The visual project data changed": ("The visual project data changed", "視覺專案資料已變更", "視覺專案資料已變更", "视觉项目数据已更改"),
    "Select exactly one fitted visual project": (
        "Select exactly one fitted visual project", "請只選取一個已訓練視覺專案", "請只選取一個已訓練視覺專案", "请只选择一个已训练视觉项目",
    ),
    "The visual project selection changed": (
        "The visual project selection changed", "視覺專案選取已變更", "視覺專案選取已變更", "视觉项目选择已更改",
    ),
    "The selected visual project is unavailable": (
        "The selected visual project is unavailable", "所選視覺專案不可用", "所選視覺專案不可用", "所选视觉项目不可用",
    ),
    "The selected visual project has no fitted examples": (
        "The selected visual project has no fitted examples", "所選視覺專案沒有已訓練示範", "所選視覺專案沒有已訓練示範", "所选视觉项目没有已训练示例",
    ),
    "Choose one currently taught label": (
        "Choose one currently taught label", "請選擇一個目前已教標籤", "請選擇一個目前已教標籤", "请选择一个当前已教标签",
    ),
    "A sensitive label cannot be shown": (
        "A sensitive label cannot be shown", "無法顯示敏感標籤", "無法顯示敏感標籤", "无法显示敏感标签",
    ),
    "The project or label selection changed": (
        "The project or label selection changed", "專案或標籤選取已變更", "專案或標籤選取已變更", "项目或标签选择已更改",
    ),
    "The authorized source is unavailable": (
        "The authorised source is unavailable", "已授權來源不可用", "已授權來源不可用", "已授权来源不可用",
    ),
    "Search could not be checked safely. No location is shown.": (
        "Search could not be checked safely. No location is shown.",
        "無法安全檢查搜尋結果。沒有顯示位置。",
        "無法安全檢查搜尋結果。沒有顯示位置。",
        "无法安全检查搜索结果。没有显示位置。",
    ),
    "Search result cleared.": ("Search result cleared.", "搜尋結果已清除。", "搜尋結果已清除。", "搜索结果已清除。"),
    "Search cancelled. No location is shown.": (
        "Search cancelled. No location is shown.", "搜尋已取消。沒有顯示位置。", "搜尋已取消。沒有顯示位置。", "搜索已取消。没有显示位置。",
    ),
    "The previous bounded search is still stopping. No new search was started.": (
        "The previous bounded search is still stopping. No new search was started.",
        "先前的有限搜尋仍在停止。沒有開始新搜尋。",
        "先前的有限搜尋仍在停止。沒有開始新搜尋。",
        "先前的有限搜索仍在停止。没有开始新搜索。",
    ),
    "Preparing one local search on the current paused frame.": (
        "Preparing one local search on the current paused frame.", "正在準備於目前暫停影格進行一次本機搜尋。", "正在準備於目前暫停影格進行一次本機搜尋。", "正在准备在当前暂停帧进行一次本地搜索。",
    ),
    "The frame search selection changed": (
        "The frame search selection changed", "影格搜尋選取已變更", "影格搜尋選取已變更", "帧搜索选择已更改",
    ),
    "Search could not start because the frame, project, label or authorization changed. No location is shown.": (
        "Search could not start because the frame, project, label or authorisation changed. No location is shown.",
        "影格、專案、標籤或授權已變更，因此無法開始搜尋。沒有顯示位置。",
        "影格、專案、標籤或授權已變更，因此無法開始搜尋。沒有顯示位置。",
        "帧、项目、标签或授权已更改，因此无法开始搜索。没有显示位置。",
    ),
    "Search stopped because its temporary frame could not be released.": (
        "Search stopped because its temporary frame could not be released.", "暫存影格無法釋放，因此搜尋已停止。", "暫存影格無法釋放，因此搜尋已停止。", "临时帧无法释放，因此搜索已停止。",
    ),
    "Searching for {0} in this paused frame. No action will be sent.": (
        "Searching for {0} in this paused frame. No action will be sent.",
        "正在此暫停影格搜尋 {0}。不會送出任何動作。",
        "正在此暫停影格搜尋 {0}。不會送出任何動作。",
        "正在此暂停帧搜索 {0}。不会发送任何动作。",
    ),
    "The frame, project, label or authorization changed. The search result was cleared.": (
        "The frame, project, label or authorisation changed. The search result was cleared.",
        "影格、專案、標籤或授權已變更。搜尋結果已清除。",
        "影格、專案、標籤或授權已變更。搜尋結果已清除。",
        "帧、项目、标签或授权已更改。搜索结果已清除。",
    ),
    "{0} is located in frame pixels {1}.": (
        "{0} is located in frame pixels {1}.", "{0} 位於影格像素位置 {1}。", "{0} 位於影格像素位置 {1}。", "{0} 位于帧像素位置 {1}。",
    ),
    "Project or label choices changed. Choose a label again.": (
        "Project or label choices changed. Choose a label again.", "專案或標籤選項已變更。請重新選擇標籤。", "專案或標籤選項已變更。請重新選擇標籤。", "项目或标签选项已更改。请重新选择标签。",
    ),
    "Label {0} · {1}": ("Label {0} · {1}", "標籤 {0} · {1}", "標籤 {0} · {1}", "标签 {0} · {1}"),
    "Choose a taught label, then press Search on this frame.": (
        "Choose a taught label, then press Search on this frame.", "請選擇已教標籤，然後按「在此畫面搜尋」。", "請選擇已教標籤，然後按「在此畫面搜尋」。", "请选择已教标签，然后按“在此画面搜索”。",
    ),
    "A label is unavailable because it matches a configured sensitive value.": (
        "A label is unavailable because it matches a configured sensitive value.",
        "標籤與已設定的敏感值相符，因此不可用。",
        "標籤與已設定的敏感值相符，因此不可用。",
        "标签与已设置的敏感值相符，因此不可用。",
    ),
    "This project has no label with enough reviewed examples for search.": (
        "This project has no label with enough reviewed examples for search.",
        "此專案沒有具備足夠已檢視示範的搜尋標籤。",
        "此專案沒有具備足夠已檢視示範的搜尋標籤。",
        "此项目没有具备足够已检查示例的搜索标签。",
    ),
    "Select exactly one fitted project to choose a taught label for this frame.": (
        "Select exactly one fitted project to choose a taught label for this frame.",
        "請只選取一個已訓練專案，再為此影格選擇已教標籤。",
        "請只選取一個已訓練專案，再為此影格選擇已教標籤。",
        "请只选择一个已训练项目，再为此帧选择已教标签。",
    ),
    "Target label changed. Search the current frame again.": (
        "Target label changed. Search the current frame again.",
        "目標標籤已變更。請重新搜尋目前影格。",
        "目標標籤已變更。請重新搜尋目前影格。",
        "目标标签已更改。请重新搜索当前帧。",
    ),
    # Frame search scope and outcome messages. OpenAI-Codex_SourceCode05
    "Choose one fitted project and a taught label, then search a paused frame.": (
        "Choose one fitted project and a taught label, then search a paused frame.",
        "請選擇一個已訓練專案及一個已教標籤，再搜尋暫停影格。",
        "請選擇一個已訓練專案及一個已教標籤，再搜尋暫停影格。",
        "请选择一个已训练项目和一个已教标签，再搜索暂停帧。",
    ),
    # OpenAI-Codex_SourceCode04: distinguish the teaching area from a separate search area.
    "Search teaching area": (
        "Search teaching area",
        "搜尋教學範圍",
        "搜尋教學區域",
        "搜索教学区域",
    ),
    "Use the teaching area on this frame, or choose a separate search area.": (
        "Use the teaching area on this frame, or choose a separate search area.",
        "使用此影格的教學範圍，或另選搜尋範圍。",
        "使用此影格的教學區域，或另選搜尋區域。",
        "使用当前帧的教学区域，或另选搜索区域。",
    ),
    # Search area picker labels and guidance. OpenAI-Codex_SourceCode03
    "Choose search area": (
        "Choose search area",
        "選擇搜尋範圍",
        "選擇搜尋區域",
        "选择搜索区域",
    ),
    "Drag over the preview to look here once. Your teaching area stays the same.": (
        "Drag over the preview to look here once. Your teaching area stays the same.",
        "在預覽上拖曳，僅在框內搜尋一次。教學範圍維持原樣。",
        "在預覽上拖曳，僅在框內搜尋一次。教學區域維持原樣。",
        "在预览上拖动，仅在框内搜索一次。教学区域保持不变。",
    ),
    (
        "Click the target inside your selection to preview a smaller area. "
        "Adjust the coordinates or restore the selection before searching."
    ): (
        "Click the target inside your selection to preview a smaller area. "
        "Adjust the coordinates or restore the selection before searching.",
        "在所選範圍內點按目標，預覽較小範圍。搜尋前可調整座標或還原選取範圍。",
        "在所選區域內點選目標，預覽較小區域。搜尋前可調整座標或還原選取區域。",
        "在所选区域内点击目标，预览较小的区域。搜索前可调整坐标或还原选区。",
    ),
    "Search here": ("Search here", "在此搜尋", "在此搜尋", "在此搜索"),
    "Coordinates": ("Coordinates", "座標", "座標", "坐标"),
    "Top": ("Top", "上", "上", "上"),
    "Bottom": ("Bottom", "下", "下", "下"),
    "Choose an area at least 16 pixels wide and high, outside the masks.": (
        "Choose an area at least 16 pixels wide and high, outside the masks.",
        "請選擇寬和高各至少 16 像素且不與遮罩重疊的範圍。",
        "請選擇寬和高各至少 16 像素且不與遮罩重疊的區域。",
        "请选择宽和高各至少 16 像素且不与遮罩重叠的区域。",
    ),
    "The frame or selection changed. Choose an area again.": (
        "The frame or selection changed. Choose an area again.",
        "影格或選取範圍已變更。請重新選擇搜尋範圍。",
        "影格或選取區域已變更。請重新選擇搜尋區域。",
        "帧或选区已更改。请重新选择搜索区域。",
    ),
    "Right and bottom edges are excluded. Frame size: {0} × {1}.": (
        "Right and bottom edges are excluded. Frame size: {0} × {1}.",
        "右邊界及下邊界不計入範圍。影格大小為 {0} × {1}。",
        "右邊界和下邊界不計入區域。影格大小為 {0} × {1}。",
        "右边界和下边界不计入区域。帧大小为 {0} × {1}。",
    ),
    # OpenAI-Codex_SourceCode02: area coverage guidance for the search picker.
    "{0} × {1} px · Fits {2} of {3} target scales.": (
        "{0} × {1} px · Fits {2} of {3} target scales.",
        "{0} × {1} 像素 · 目標的 {3} 種縮放比例中，有 {2} 種放得下。",
        "{0} × {1} 像素 · 目標在 {3} 種縮放比例中有 {2} 種可放入。",
        "{0} × {1} 像素 · 目标的 {3} 种缩放比例中，有 {2} 种放得下。",
    ),
    "The selected area is too small for the taught target. Draw a larger area.": (
        "The selected area is too small for the taught target. Draw a larger area.",
        "所選範圍太小，放不下已教目標。請框選較大的範圍。",
        "選取區域太小，無法容納已教學的目標。請框選較大的區域。",
        "选区太小，放不下已教学的目标。请框选更大的区域。",
    ),
    "Narrow around center": (
        "Narrow around centre",
        "向中心縮小",
        "向中心縮小",
        "向中心缩小",
    ),
    "Restore selection": (
        "Restore selection",
        "還原選取範圍",
        "還原選取區域",
        "恢复选区",
    ),
    "Keep the target and any lookalikes in view. A smaller area can help when a search hits its limit.": (
        "Keep the target and any lookalikes in view. A smaller area can help when a search hits its limit.",
        "請讓目標和相似物件留在範圍內。搜尋達到上限時，可嘗試縮小範圍。",
        "請將目標和外觀相似的物件保留在選區內。搜尋達到上限時，可試著縮小選區。",
        "请将目标和外观相似的物体保留在选区内。搜索达到上限时，可尝试缩小选区。",
    ),
    "Searching for {0} in the selected area. No action will be sent.": (
        "Searching for {0} in the selected area. No action will be sent.",
        "正在所選範圍搜尋 {0}。不會送出任何動作。",
        "正在所選區域搜尋 {0}。不會送出任何動作。",
        "正在所选区域搜索 {0}。不会发送任何动作。",
    ),
    "{0} is located in frame pixels {1}, {2}, {3}, {4}.": (
        "{0} is located in frame pixels {1}, {2}, {3}, {4}.",
        "{0} 位於影格像素座標 {1}, {2}, {3}, {4}。",
        "{0} 位於影格像素座標 {1}, {2}, {3}, {4}。",
        "{0} 位于帧像素坐标 {1}, {2}, {3}, {4}。",
    ),
    "One taught label was found away from its taught position.": (
        "One taught label was found away from its taught position.",
        "在教學位置以外找到一個已教標籤。",
        "在教學位置以外找到一個已教標籤。",
        "在教学位置以外找到一个已教标签。",
    ),
    "The selected label remains supported at its taught position.": (
        "The selected label remains supported at its taught position.",
        "原教學位置仍有足夠證據支持所選標籤。",
        "原教學位置仍有足夠證據支持所選標籤。",
        "原教学位置仍有足够证据支持所选标签。",
    ),
    "No location met the selected label's support checks.": (
        "No location met the selected label's support checks.",
        "沒有任何位置符合所選標籤的證據要求。",
        "沒有任何位置符合所選標籤的證據要求。",
        "没有任何位置符合所选标签的证据要求。",
    ),
    "Taught labels disagree at a possible location. No box is shown.": (
        "Taught labels disagree at a possible location. No box is shown.",
        "已教標籤在一個候選位置互相衝突。未顯示位置框。",
        "已教標籤在一個候選位置互相衝突。未顯示位置框。",
        "已教标签在一个候选位置相互冲突。未显示位置框。",
    ),
    "More than one possible location was found. No box is shown.": (
        "More than one possible location was found. No box is shown.",
        "找到多個候選位置。未顯示位置框。",
        "找到多個候選位置。未顯示位置框。",
        "找到多个候选位置。未显示位置框。",
    ),
    "The current frame or exclusion masks do not permit this search.": (
        "The current frame or exclusion masks do not permit this search.",
        "目前影格或排除遮罩不允許進行這次搜尋。",
        "目前影格或排除遮罩不允許進行這次搜尋。",
        "当前帧或排除遮罩不允许进行此次搜索。",
    ),
    "The bounded search did not finish. No location is shown.": (
        "The bounded search did not finish. No location is shown.",
        "搜尋未能在限制內完成。未顯示位置。",
        "搜尋未能在限制內完成。未顯示位置。",
        "搜索未能在限制内完成。未显示位置。",
    ),
    "Search could not be completed. No location is shown.": (
        "Search could not be completed. No location is shown.",
        "無法完成搜尋。未顯示位置。",
        "無法完成搜尋。未顯示位置。",
        "无法完成搜索。未显示位置。",
    ),
    "The frame or selection changed. The old result was cleared.": (
        "The frame or selection changed. The old result was cleared.",
        "影格或選取已變更。舊結果已清除。",
        "影格或選取已變更。舊結果已清除。",
        "帧或选区已更改。已清除旧结果。",
    ),
    "Support from {0} examples. Feature distance {1} and margin {2} are model measures, not probabilities.": (
        "Support from {0} examples. Feature distance {1} and margin {2} are model measures, not probabilities.",
        "有 {0} 個示例提供支持。特徵距離 {1} 和差距 {2} 是模型指標，並非機率。",
        "有 {0} 個範例提供支持。特徵距離 {1} 和差距 {2} 是模型指標，並非機率。",
        "有 {0} 个示例提供支持。特征距离 {1} 和差距 {2} 是模型指标，并非概率。",
    ),
    "Completed {0} of {1} search scales.": (
        "Completed {0} of {1} search scales.",
        "已完成 {0}/{1} 個搜尋尺度。",
        "已完成 {0}/{1} 個搜尋尺度。",
        "已完成 {0}/{1} 个搜索尺度。",
    ),
    "Selected area only.": (
        "Selected area only.",
        "僅搜尋所選範圍。",
        "僅搜尋所選區域。",
        "仅搜索所选区域。",
    ),
    # OpenAI-Codex_SourceCode01: fixed search-limit reasons for the frame search and area picker.
    "The search time limit was reached.": (
        "The search time limit was reached.",
        "已達搜尋時限。",
        "已達搜尋時限。",
        "已达到搜索时限。",
    ),
    "Too many candidate positions to check.": (
        "Too many candidate positions to check.",
        "候選位置太多，無法全部檢查。",
        "候選位置太多，無法全部檢查。",
        "候选位置太多，无法全部检查。",
    ),
    "Too many matches to compare in detail.": (
        "Too many matches to compare in detail.",
        "相符的結果太多，無法逐一詳細比較。",
        "相符的結果太多，無法逐一詳細比較。",
        "匹配项太多，无法逐一详细比较。",
    ),
    "A match outside the selected area cannot be ruled out.": (
        "A match outside the selected area cannot be ruled out.",
        "無法排除所選範圍以外也有相符結果。",
        "無法排除所選區域外也有相符結果。",
        "无法排除所选区域外也有匹配项。",
    ),
    # OpenAI-Codex_SourceCode03: the specific limit reason uses the standalone action.
    "Select a smaller area and search again.": (
        "Select a smaller area and search again.",
        "請選取較小範圍後再搜尋。",
        "請選取較小區域後再搜尋。",
        "请选择更小的区域后再搜索。",
    ),
    "The search limit was reached. Select a smaller area and search again.": (
        "The search limit was reached. Select a smaller area and search again.",
        "已達搜尋上限。請選取較小範圍後再搜尋。",
        "已達搜尋上限。請選取較小區域後再搜尋。",
        "已达到搜索上限。请选择更小的区域后再搜索。",
    ),
    "Search coverage completed {0} of {1} scales.": (
        "Search coverage completed {0} of {1} scales.", "搜尋已完成 {0}/{1} 個尺度。", "搜尋已完成 {0}/{1} 個尺度。", "搜索已完成 {0}/{1} 个尺度。",
    ),
    "The displayed frame search result is stale": (
        "The displayed frame search result is stale", "顯示的影格搜尋結果已過期", "顯示的影格搜尋結果已過期", "显示的帧搜索结果已过期",
    ),
    "Search result cleared because the frame or selection is no longer current.": (
        "Search result cleared because the frame or selection is no longer current.",
        "影格或選取已不是目前狀態，因此搜尋結果已清除。",
        "影格或選取已不是目前狀態，因此搜尋結果已清除。",
        "帧或选择已不是当前状态，因此搜索结果已清除。",
    ),
    "The view is cropped to show the selected pixels.": (
        "The view is cropped to show the selected pixels.", "檢視畫面已裁切，以顯示所選像素。", "檢視畫面已裁切，以顯示所選像素。", "视图已裁剪，以显示所选像素。",
    ),
    "The location preview could not be displayed safely.": (
        "The location preview could not be displayed safely.", "無法安全顯示位置預覽。", "無法安全顯示位置預覽。", "无法安全显示位置预览。",
    ),
    "Project {0}": ("Project {0}", "專案 {0}", "專案 {0}", "项目 {0}"),

    # Screen-review result guidance and short-lived appearance comparison
    "Search cleared because the frame, scope, selection or authorization changed.": (
        "Search cleared because the frame, scope, selection or authorisation changed.",
        "影格、範圍、選取或授權已變更，搜尋結果已清除。",
        "影格、範圍、選取或授權已變更，搜尋結果已清除。",
        "帧、范围、选择或授权已更改，搜索结果已清除。",
    ),
    "No pixel bounds are confirmed. Preview selected project bounds first.": (
        "No pixel bounds are confirmed. Preview selected project bounds first.",
        "尚未確認像素邊界。請先預覽所選專案邊界。",
        "尚未確認像素邊界。請先預覽所選專案邊界。",
        "尚未确认像素边界。请先预览所选项目边界。",
    ),
    "Visual project data changed. Review the projects and frame again.": (
        "Visual project data changed. Review the projects and frame again.",
        "視覺專案資料已變更。請重新檢視專案及影格。",
        "視覺專案資料已變更。請重新檢視專案及影格。",
        "视觉项目数据已更改。请重新检查项目及帧。",
    ),
    "Unavailable": ("Unavailable", "不可用", "不可用", "不可用"),
    "Not fitted; add reviewed examples": (
        "Not fitted; add reviewed examples", "尚未訓練；請新增已檢視示範", "尚未訓練；請新增已檢視示範", "尚未训练；请添加已检查示例",
    ),
    "Available for conservative review": (
        "Available for conservative review", "可供保守檢視", "可供保守檢視", "可供保守检查",
    ),
    "Project selection changed. Preview its exact pixel bounds before review.": (
        "Project selection changed. Preview its exact pixel bounds before review.",
        "專案選取已變更。檢視前請先預覽精確像素邊界。",
        "專案選取已變更。檢視前請先預覽精確像素邊界。",
        "项目选择已更改。检查前请先预览精确像素边界。",
    ),
    "Visual project data changed. Select the current project and preview its bounds again.": (
        "Visual project data changed. Select the current project and preview its bounds again.",
        "視覺專案資料已變更。請選取目前專案並重新預覽其邊界。",
        "視覺專案資料已變更。請選取目前專案並重新預覽其邊界。",
        "视觉项目数据已更改。请选择当前项目并重新预览其边界。",
    ),
    "Select one to eight fitted visual projects first": (
        "Select one to eight fitted visual projects first", "請先選取一至八個已訓練視覺專案", "請先選取一至八個已訓練視覺專案", "请先选择一至八个已训练视觉项目",
    ),
    "A selected visual project is not fitted": (
        "A selected visual project is not fitted", "所選視覺專案尚未訓練", "所選視覺專案尚未訓練", "所选视觉项目尚未训练",
    ),
    "Preview closed. Select a reviewed result to locate it.": (
        "Preview closed. Select a reviewed result to locate it.", "預覽已關閉。請選取已檢視結果以定位。", "預覽已關閉。請選取已檢視結果以定位。", "预览已关闭。请选择已检查结果以定位。",
    ),
    "Select an observation to locate it.": (
        "Select an observation to locate it.", "請選取觀察結果以定位。", "請選取觀察結果以定位。", "请选择观察结果以定位。",
    ),
    "Text-only requests have no image to locate.": (
        "Text-only requests have no image to locate.", "純文字請求沒有可定位影像。", "純文字請求沒有可定位影像。", "纯文本请求没有可定位图像。",
    ),
    "No usable image observations are available to locate.": (
        "No usable image observations are available to locate.", "沒有可用的影像觀察結果可供定位。", "沒有可用的影像觀察結果可供定位。", "没有可用的图像观察结果可供定位。",
    ),
    "The meaning of any pixel change is unknown.": (
        "The meaning of any pixel change is unknown.", "像素變化的含義未知。", "像素變化的含義未知。", "像素变化的含义未知。",
    ),
    "Manual review · small color detail": (
        "Manual review · small colour detail", "人工檢視 · 細小色彩細節", "人工檢視 · 細小色彩細節", "人工检查 · 细小颜色细节",
    ),
    "Manual review required": ("Manual review required", "需要人工檢視", "需要人工檢視", "需要人工检查"),
    "Review a later frame to compare this central 16×16 px area.": (
        "Review a later frame to compare this central 16×16 px area.",
        "請檢視較晚影格，以比較此中央 16×16 px 區域。",
        "請檢視較晚影格，以比較此中央 16×16 px 區域。",
        "请检查较晚帧，以比较此中央 16×16 px 区域。",
    ),
    "Central patch comparison is unavailable because the region overlaps an exclusion.": (
        "Central patch comparison is unavailable because the region overlaps an exclusion.",
        "區域與排除遮罩相交，因此無法比較中央小塊。",
        "區域與排除遮罩相交，因此無法比較中央小塊。",
        "区域与排除遮罩相交，因此无法比较中央小块。",
    ),
    "Central patch comparison needs a region at least 32×32 px.": (
        "Central patch comparison needs a region at least 32×32 px.",
        "中央小塊比較需要至少 32×32 px 的區域。",
        "中央小塊比較需要至少 32×32 px 的區域。",
        "中央小块比较需要至少 32×32 px 的区域。",
    ),
    "Central patch shift is unknown. A unique, detailed match within 8 px is required.": (
        "Central patch shift is unknown. A unique, detailed match within 8 px is required.",
        "中央小塊位移未知。必須在 8 px 範圍內找到唯一且細節充分的匹配。",
        "中央小塊位移未知。必須在 8 px 範圍內找到唯一且細節充分的匹配。",
        "中央小块位移未知。必须在 8 px 范围内找到唯一且细节充分的匹配。",
    ),
    "Central patch shift ({0}) px. Positive values mean right and down. This compares visible patterns in two reviews. Object identity and motion between frames are unknown.": (
        "Central patch shift ({0}) px. Positive values mean right and down. This compares visible patterns in two reviews. Object identity and motion between frames are unknown.",
        "中央小塊位移為 {0} px。正值代表向右及向下。此功能只比較兩次檢視中的可見圖樣，物件身分及影格間移動均未知。",
        "中央小塊位移為 {0} px。正值代表向右及向下。此功能只比較兩次檢視中的可見圖樣，物件身分及影格間移動均未知。",
        "中央小块位移为 {0} px。正值代表向右及向下。此功能只比较两次检查中的可见图样，物件身份及帧间移动均未知。",
    ),
    "These two explicit reviews compare only the selected regions. Label and appearance are checked separately.": (
        "These two explicit reviews compare only the selected regions. Label and appearance are checked separately.",
        "兩次明確檢視只比較所選區域。標籤及外觀會分開檢查。",
        "兩次明確檢視只比較所選區域。標籤及外觀會分開檢查。",
        "两次明确检查只比较所选区域。标签及外观会分开检查。",
    ),
    "No earlier comparable review is available. Review a later authorized frame to compare.": (
        "No earlier comparable review is available. Review a later authorised frame to compare.",
        "沒有較早的可比較檢視。請檢視較晚的授權影格以進行比較。",
        "沒有較早的可比較檢視。請檢視較晚的授權影格以進行比較。",
        "没有较早的可比较检查。请检查较晚的授权帧以进行比较。",
    ),
    "Screen review stopped because the current frame or foreground authorization is unavailable.": (
        "Screen review stopped because the current frame or foreground authorisation is unavailable.",
        "目前影格或前景授權不可用，螢幕檢視已停止。",
        "目前影格或前景授權不可用，螢幕檢視已停止。",
        "当前帧或前台授权不可用，屏幕检查已停止。",
    ),
    "Local screen review is unavailable because its isolated review module is not installed in this build.": (
        "Local screen review is unavailable because its isolated review module is not installed in this build.",
        "此版本未包含隔離檢視模組，因此無法使用本機螢幕檢視。",
        "此版本未包含隔離檢視模組，因此無法使用本機螢幕檢視。",
        "此版本未包含隔离检查模块，因此无法使用本地屏幕检查。",
    ),
    "No pixel region was prepared.": (
        "No pixel region was prepared.", "沒有準備像素區域。", "沒有準備像素區域。", "没有准备像素区域。",
    ),
    "Current retained frame and capture time {0} within this authorized source · {1}": (
        "Current retained frame and capture time {0} within this authorised source · {1}",
        "目前保留影格及擷取時間 {0}，來源為此已授權視窗 · {1}",
        "目前保留影格及擷取時間 {0}，來源為此已授權視窗 · {1}",
        "当前保留帧及采集时间 {0}，来源为此已授权窗口 · {1}",
    ),
    "Bounds only. No pixels have been inspected. Confirm the exact regions to run one local review.": (
        "Bounds only. No pixels have been inspected. Confirm the exact regions to run one local review.",
        "目前只顯示邊界，尚未檢查像素。請確認精確區域以執行一次本機檢視。",
        "目前只顯示邊界，尚未檢查像素。請確認精確區域以執行一次本機檢視。",
        "当前只显示边界，尚未检查像素。请确认精确区域以执行一次本地检查。",
    ),
    "This retained frame was already reviewed. Wait for a later captured frame or select a new authorized image.": (
        "This retained frame was already reviewed. Wait for a later captured frame or select a new authorised image.",
        "此保留影格已檢視。請等待較晚擷取的影格，或選取新的已授權影像。",
        "此保留影格已檢視。請等待較晚擷取的影格，或選取新的已授權影像。",
        "此保留帧已检查。请等待较晚采集的帧，或选择新的已授权图像。",
    ),
    "The confirmed frame is stale or no longer authorized.": (
        "The confirmed frame is stale or no longer authorised.",
        "已確認影格已過期或不再獲授權。", "已確認影格已過期或不再獲授權。", "已确认帧已过期或不再获授权。",
    ),
    "Foreground or source authorization expired; select the source again.": (
        "Foreground or source authorisation expired; select the source again.",
        "前景或來源授權已逾期；請重新選取來源。",
        "前景或來源授權已逾期；請重新選取來源。",
        "前台或来源授权已过期；请重新选择来源。",
    ),
    "The reviewed frame and capture time must both be newer": (
        "The reviewed frame and capture time must both be newer",
        "已檢視影格及擷取時間都必須較新",
        "已檢視影格及擷取時間都必須較新",
        "已检查帧及采集时间都必须较新",
    ),
    "No screen review result was shown. This frame cannot be retried.": (
        "No screen review result was shown. This frame cannot be retried.",
        "沒有顯示螢幕檢視結果。此影格不能重試。",
        "沒有顯示螢幕檢視結果。此影格不能重試。",
        "没有显示屏幕检查结果。此帧不能重试。",
    ),
    "Foreground or source authorization expired; screen review data was cleared.": (
        "Foreground or source authorisation expired; screen review data was cleared.",
        "前景或來源授權已逾期；螢幕檢視資料已清除。",
        "前景或來源授權已逾期；螢幕檢視資料已清除。",
        "前台或来源授权已过期；屏幕检查数据已清除。",
    ),

    # Monitor-side activity and result state
    "CONTROL / LEARNING LOG": (
        "CONTROL / LEARNING LOG", "控制／學習記錄", "控制／學習紀錄", "控制／学习记录",
    ),
    "Live status and review activity": (
        "Live status and review activity", "即時狀態及檢視活動", "即時狀態及檢視活動", "实时状态和检查活动",
    ),
    "LOCAL ANALYSIS": ("LOCAL ANALYSIS", "本機分析", "本機分析", "本地分析"),
    "AI model: not configured (offline by default)": (
        "AI model: not configured (offline by default)",
        "AI 模型：尚未設定（預設離線）", "AI 模型：尚未設定（預設離線）", "AI 模型：尚未设置（默认离线）",
    ),
    "No local analysis yet.": ("No local analysis yet.", "尚無本機分析。", "尚無本機分析。", "尚无本地分析。"),
    "Scope or model configuration changed. A request was authorized for sending and may have reached the provider; any late response will be discarded.": (
        "Scope or model configuration changed. A request was authorised for sending and may have reached the provider; any late response will be discarded.",
        "範圍或模型設定已變更。請求已獲准傳送，可能已送達服務；任何延遲回覆都會捨棄。",
        "範圍或模型設定已變更。請求已獲准傳送，可能已送達服務；任何延遲回覆都會捨棄。",
        "范围或模型设置已更改。请求已获准发送，可能已送达服务；任何延迟回复都会丢弃。",
    ),
    "The request permission changed. Any late response was discarded.": (
        "The request permission changed. Any late response was discarded.",
        "請求授權已變更。任何延遲回覆均已捨棄。",
        "請求授權已變更。任何延遲回覆均已捨棄。",
        "请求授权已更改。任何延迟回复均已丢弃。",
    ),
    "AI response could not be delivered to the review window. No result was applied.": (
        "AI response could not be delivered to the review window. No result was applied.",
        "無法將 AI 回應送到檢視視窗。沒有套用任何結果。",
        "無法將 AI 回應送到檢視視窗。沒有套用任何結果。",
        "无法将 AI 回复送到检查窗口。没有应用任何结果。",
    ),
    "AI response delivery failed closed.": (
        "AI response delivery failed closed.", "AI 回應傳送失敗，操作已安全停止。", "AI 回應傳送失敗，操作已安全停止。", "AI 回复发送失败，操作已安全停止。",
    ),
    "AI request failed closed: {0}": (
        "AI request failed closed: {0}", "AI 請求失敗，操作已安全停止：{0}", "AI 請求失敗，操作已安全停止：{0}", "AI 请求失败，操作已安全停止：{0}",
    ),
    "No suggestion was applied. Check configuration and the selected image.": (
        "No suggestion was applied. Check the configuration and selected image.",
        "沒有套用建議。請檢查設定及所選影像。",
        "沒有套用建議。請檢查設定及所選影像。",
        "没有应用建议。请检查配置和所选图像。",
    ),
    "AI response contained configured sensitive data; no result was shown or applied.": (
        "AI response contained configured sensitive data; no result was shown or applied.",
        "AI 回應含有已設定的敏感資料；沒有顯示或套用任何結果。",
        "AI 回應含有已設定的敏感資料；沒有顯示或套用任何結果。",
        "AI 回复包含已配置的敏感数据；没有显示或应用任何结果。",
    ),
    "No visual result was returned. The selected area remains unknown and requires manual review.": (
        "No visual result was returned. The selected area remains unknown and requires manual review.",
        "沒有傳回視覺結果。所選區域仍屬未知，需要人工檢視。",
        "沒有傳回視覺結果。所選區域仍屬未知，需要人工檢視。",
        "没有返回视觉结果。所选区域仍属未知，需要人工检查。",
    ),
    "Read-only vision response received. Check the text and region descriptions; completeness is not guaranteed. No action was proposed or executed.": (
        "Read-only vision response received. Check the text and region descriptions; completeness is not guaranteed. No action was proposed or executed.",
        "已收到唯讀視覺回覆。請檢查文字及區域描述；無法保證內容完整。沒有提出或執行任何動作。",
        "已收到唯讀視覺回覆。請檢查文字及區域描述；無法保證內容完整。沒有提出或執行任何動作。",
        "已收到只读视觉回复。请检查文本及区域描述；无法保证内容完整。没有提出或执行任何动作。",
    ),
    "One model response is ready for review. No game action was executed.": (
        "One model response is ready for review. No game action was executed.",
        "一則模型回覆已可檢視。沒有執行遊戲動作。",
        "一則模型回覆已可檢視。沒有執行遊戲動作。",
        "一条模型回复已可检查。没有执行游戏动作。",
    ),
    "Open Game Monitor or AI assist to review a request.": (
        "Open Game Monitor or AI assist to review a request.",
        "請開啟遊戲監察或 AI 輔助來檢視請求。",
        "請開啟遊戲監控或 AI 輔助來檢視請求。",
        "请打开游戏监控或 AI 辅助来检查请求。",
    ),
    "An AI request or review decision is already being prepared. Wait for it to finish.": (
        "An AI request or review decision is already being prepared. Wait for it to finish.",
        "AI 請求或檢視決定正在準備。請等待完成。",
        "AI 請求或檢視決定正在準備。請等待完成。",
        "AI 请求或检查决定正在准备。请等待完成。",
    ),
    "Retain and select one authorized image region first.": (
        "Retain and select one authorised image region first.",
        "請先保留並選取一個已授權的影像區域。",
        "請先保留並選取一個已授權的影像區域。",
        "请先保留并选择一个已授权的图像区域。",
    ),
    # OpenAI-Codex_SourceCode01: describe repair without extending capture permission.
    "For Signal Catch, open Game Monitor, expand the advanced crop controls, and choose Select 480x300 crop. If access was cleared, authorize the source again before cropping. Read-only vision can use the current authorized region.": (
        "For Signal Catch, open Game Monitor, expand the advanced crop controls, and choose Select 480x300 crop. If access was cleared, authorise the source again before cropping. Read-only vision can use the current authorised region.",
        "如要使用 Signal Catch，請開啟遊戲監察，展開進階裁剪及遮罩，然後選擇「選擇 480×300 裁剪區」。如存取權限已清除，請重新授權來源，再進行裁剪。唯讀視覺分析仍可使用目前已授權的區域。",
        "如要使用 Signal Catch，請開啟遊戲監控，展開進階裁切與遮罩，然後選擇「選擇 480×300 裁切區」。若存取權限已清除，請重新授權來源，再進行裁切。唯讀視覺分析仍可使用目前已授權的區域。",
        "如要使用 Signal Catch，请打开游戏监控，展开高级裁剪和遮罩，然后选择“选择 480×300 裁剪区域”。如果访问权限已清除，请重新授权来源，再进行裁剪。只读视觉分析仍可使用当前已授权的区域。",
    ),
    "The selected frame is too small for Signal Catch. In Game Monitor, authorize a source at least 480×300, then crop if needed. Read-only vision can use the current authorized region.": (
        "The selected frame is too small for Signal Catch. In Game Monitor, authorise a source at least 480×300, then crop if needed. Read-only vision can use the current authorised region.",
        "所選畫格太小，無法用於 Signal Catch。請在遊戲監察授權至少 480×300 的來源，再按需要裁剪。唯讀視覺分析仍可使用目前已授權的區域。",
        "所選影格太小，無法用於 Signal Catch。請在遊戲監控授權至少 480×300 的來源，再視需要裁切。唯讀視覺分析仍可使用目前已授權的區域。",
        "所选帧太小，无法用于 Signal Catch。请在游戏监控授权至少 480×300 的来源，再按需裁剪。只读视觉分析仍可使用当前已授权的区域。",
    ),
    "The retained frame was cleared. In Game Monitor, authorize a source at least 480×300 again, then crop if needed.": (
        "The retained frame was cleared. In Game Monitor, authorise a source at least 480×300 again, then crop if needed.",
        "保留的畫格已清除。請在遊戲監察重新授權至少 480×300 的來源，再按需要裁剪。",
        "保留的影格已清除。請在遊戲監控重新授權至少 480×300 的來源，再視需要裁切。",
        "保留的帧已清除。请在游戏监控重新授权至少 480×300 的来源，再按需裁剪。",
    ),
    "Select 480x300 crop": (
        "Select 480x300 crop",
        "選擇 480×300 裁剪區",
        "選擇 480×300 裁切區",
        "选择 480×300 裁剪区域",
    ),
    "Signal Catch review requires the exact 480×300 selected crop. No request was prepared.": (
        "Signal Catch review requires the exact 480×300 selected crop. No request was prepared.",
        "Signal Catch 檢視必須使用尺寸完全為 480×300 的所選裁切區。沒有準備請求。",
        "Signal Catch 檢視必須使用尺寸完全為 480×300 的所選裁切區。沒有準備請求。",
        "Signal Catch 检查必须使用尺寸恰为 480×300 的所选裁剪区域。没有准备请求。",
    ),
    "Read-only general scope analysis requires explicitly configured vision mode. No provider setting was changed.": (
        "Read-only general scope analysis requires explicitly configured vision mode. No provider setting was changed.",
        "唯讀一般範圍分析必須明確設定 Vision 模式。供應商設定沒有變更。",
        "唯讀一般範圍分析必須明確設定 Vision 模式。供應商設定沒有變更。",
        "只读的一般范围分析必须明确配置 Vision 模式。供应商设置没有更改。",
    ),
    "Review the selected image and blacked-out exclusions, then check the one-request vision consent box.": (
        "Review the selected image and blacked-out exclusions, then check the one-request vision consent box.",
        "請檢視所選影像及已遮黑的排除區域，再勾選單次 Vision 請求同意方塊。",
        "請檢視所選影像及已遮黑的排除區域，再勾選單次 Vision 請求同意方塊。",
        "请检查所选图像及已遮黑的排除区域，再勾选单次 Vision 请求同意框。",
    ),
    # OpenAI-Codex_SourceCode02
    "Open Game Monitor to review the retained image before allowing a vision request.": (
        "Open Game Monitor to review the retained image before allowing a vision request.",
        "請開啟「遊戲監察」，檢視保留的影像，再允許 Vision 請求。",
        "請開啟「遊戲監控」，檢視保留的影像後，再允許 Vision 請求。",
        "请打开“游戏监控”，查看保留的图像后，再允许 Vision 请求。",
    ),
    "No usable pixels are visible. Open Game Monitor and select a region with visible pixels.": (
        "No usable pixels are visible. Open Game Monitor and select a region with visible pixels.",
        "目前畫面沒有可用像素。請開啟「遊戲監察」並選取有可見像素的範圍。",
        "目前畫面沒有可用像素。請開啟「遊戲監控」並選取有可見像素的區域。",
        "当前画面没有可用像素。请打开“游戏监控”并选择有可见像素的区域。",
    ),
    "No vision request was prepared because the selected crop has no valid unmasked pixels.": (
        "No vision request was prepared because the selected crop has no valid unmasked pixels.",
        "所選裁切區沒有有效且未遮罩的像素，因此沒有準備 Vision 請求。",
        "所選裁切區沒有有效且未遮罩的像素，因此沒有準備 Vision 請求。",
        "所选裁剪区域没有有效且未遮罩的像素，因此没有准备 Vision 请求。",
    ),
    "AI request preparation could not update its controls. No request was sent.": (
        "AI request preparation could not update its controls. No request was sent.",
        "AI 請求準備程序無法更新控制項。沒有送出請求。",
        "AI 請求準備程序無法更新控制項。沒有送出請求。",
        "AI 请求准备程序无法更新控件。没有发送请求。",
    ),
    "Review closed. The selection or settings changed. No request was sent.": (
        "Review closed. The selection or settings changed. No request was sent.",
        "檢視已關閉。選取內容或設定已變更。沒有傳送請求。",
        "檢視已關閉。選取內容或設定已變更。沒有傳送請求。",
        "检查已关闭。选择内容或设置已更改。没有发送请求。",
    ),
    "AI request cancelled. No model request was sent.": (
        "AI request cancelled. No model request was sent.",
        "AI 請求已取消。沒有傳送模型請求。",
        "AI 請求已取消。沒有傳送模型請求。",
        "AI 请求已取消。没有发送模型请求。",
    ),
    "The selected scope changed during confirmation. No image was sent.": (
        "The selected scope changed during confirmation. No image was sent.",
        "確認期間所選範圍已變更。沒有傳送影像。",
        "確認期間所選範圍已變更。沒有傳送影像。",
        "确认期间所选范围已更改。没有发送图像。",
    ),
    "One explicitly confirmed model request is in progress…": (
        "One explicitly confirmed model request is in progress…",
        "一個已明確確認的模型請求正在處理…",
        "一個已明確確認的模型請求正在處理…",
        "一个已明确确认的模型请求正在处理…",
    ),
    "The confirmed request could not be prepared. No request was sent; the previous review remains available.": (
        "The confirmed request could not be prepared. No request was sent; the previous review remains available.",
        "無法準備已確認的請求。沒有傳送請求；先前的檢視仍可使用。",
        "無法準備已確認的請求。沒有傳送請求；先前的檢視仍可使用。",
        "无法准备已确认的请求。没有发送请求；先前的检查仍可使用。",
    ),
    # Explicit local digit-strip teaching and reading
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
    "Apply region": (
        "Apply region", "套用區域", "套用區域", "应用区域",
    ),
    "Cells": ("Cells", "格數", "格數", "格数"),
    "Digits (ASCII)": (
        "Digits (ASCII)", "數字（ASCII）", "數字（ASCII）", "数字（ASCII）",
    ),
    "Confirm sample": (
        "Confirm sample", "確認樣本", "確認樣本", "确认样本",
    ),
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
    "Region: {0}": (
        "Region: {0}", "區域：{0}", "區域：{0}", "区域：{0}",
    ),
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
}
# OpenAI-Codex_Source_Code_04
# OpenAI-Codex_SourceCode04
