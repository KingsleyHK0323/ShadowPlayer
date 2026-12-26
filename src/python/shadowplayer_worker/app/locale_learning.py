"""Exact display translations for the Learning data page. OpenAI-Codex."""

# Values are ordered as en-GB, zh-HK, zh-TW, and zh-CN.
# Model names, data identifiers, file extensions, and user-provided values stay unchanged.
MESSAGES: dict[str, tuple[str, str, str, str]] = {
    # Shared application navigation and common controls.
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
    "Close": ("Close", "關閉", "關閉", "关闭"),
    "Model": ("Model", "模型", "模型", "模型"),
    "Source": ("Source", "來源", "來源", "来源"),
    "Learning ZIP": ("Learning ZIP", "學習 ZIP", "學習 ZIP", "学习 ZIP"),

    # Numeric learning review and selection.
    "Learning data workspace": (
        "Learning data workspace", "學習資料工作區", "學習資料工作區", "学习数据工作区",
    ),
    "Visual teaching projects": (
        "Visual teaching projects", "視覺示範教學專案", "視覺示範教學專案", "视觉示范教学项目",
    ),
    "No Signal Catch demonstration is loaded or trained yet.": (
        "No Signal Catch demonstration is loaded or trained yet.",
        "尚未載入或訓練 Signal Catch 示範資料。",
        "尚未載入或訓練 Signal Catch 示範資料。",
        "尚未加载或训练 Signal Catch 示例数据。",
    ),
    "CURRENT LOCAL DEMONSTRATION": (
        "CURRENT LOCAL DEMONSTRATION", "目前本機示範資料", "目前本機示範資料", "当前本地示例数据",
    ),
    "Privacy & local file use…": (
        "Privacy & local file use…", "私隱與本機檔案使用方式…", "隱私與本機檔案使用方式…", "隐私与本地文件使用方式…",
    ),
    "Teach samples and the nearest-neighbor model share one local ZIP. Loading replaces the in-memory model only after confirmation. Exports create a new file and preserve existing files.": (
        "Teach samples and the nearest-neighbour model share one local ZIP. Loading replaces the in-memory model only after confirmation. Exports create a new file and preserve existing files.",
        "Teach 示範資料與最近鄰模型共用一個本機 ZIP。只有確認後才會以載入內容取代記憶體中的模型。匯出會建立新檔案並保留現有檔案。",
        "Teach 示範資料與最近鄰模型共用一個本機 ZIP。只有確認後才會以載入內容取代記憶體中的模型。匯出會建立新檔案並保留現有檔案。",
        "Teach 示例数据与最近邻模型共用一个本地 ZIP。只有确认后才会用加载内容替换内存中的模型。导出会创建新文件并保留现有文件。",
    ),
    "Include round status and AI mode in the learning ZIP": (
        "Include round status and AI mode in the learning ZIP",
        "在學習 ZIP 中包含回合狀態及 AI 模式",
        "在學習 ZIP 中包含回合狀態及 AI 模式",
        "在学习 ZIP 中包含回合状态和 AI 模式",
    ),
    "Load local learning ZIP…": (
        "Load local learning ZIP…", "載入本機學習 ZIP…", "載入本機學習 ZIP…", "加载本地学习 ZIP…",
    ),
    "Review local examples": (
        "Review local examples", "檢視本機示範資料", "檢視本機示範資料", "检查本地示例",
    ),
    "Rows show numeric observations, action labels and known/unknown source. Select examples to remove; replacement models are built before any change. Retracting an AI label removes its training row while keeping the review history.": (
        "Rows show numeric observations, action labels and known/unknown source. Select examples to remove; replacement models are built before any change. Retracting an AI label removes its training row while keeping the review history.",
        "資料列會顯示數值觀察、動作標籤及已知／未知來源。選取要移除的示範資料；系統會先建立替代模型，再進行任何變更。撤回 AI 標籤會移除其訓練資料列，但保留檢視記錄。",
        "資料列會顯示數值觀察、動作標籤及已知／未知來源。選取要移除的示範資料；系統會先建立替代模型，再進行任何變更。撤回 AI 標籤會移除其訓練資料列，但保留檢視紀錄。",
        "数据行会显示数值观察、动作标签及已知／未知来源。选择要移除的示例数据；系统会先建立替代模型，再进行任何更改。撤回 AI 标签会移除其训练数据行，但保留检查记录。",
    ),
    "No reviewable examples.": (
        "No reviewable examples.", "沒有可檢視的示範資料。", "沒有可檢視的示範資料。", "没有可检查的示例数据。",
    ),
    "Sample ID": ("Sample ID", "樣本 ID", "樣本 ID", "样本 ID"),
    "AI mode": ("AI mode", "AI 模式", "AI 模式", "AI 模式"),
    "Included in": ("Included in", "納入項目", "納入項目", "包含於"),
    "Elapsed seconds": ("Elapsed seconds", "經過秒數", "經過秒數", "经过秒数"),
    "dx": ("dx", "dx", "dx", "dx"),
    "dy": ("dy", "dy", "dy", "dy"),
    "Action": ("Action", "動作", "動作", "动作"),
    "Remove selected and retrain…": (
        "Remove selected and retrain…", "移除所選項目並重新訓練…", "移除所選項目並重新訓練…", "移除所选项目并重新训练…",
    ),
    "Export selected examples…": (
        "Export selected examples…", "匯出所選示範資料…", "匯出所選示範資料…", "导出所选示例数据…",
    ),
    "Include original round status and AI mode in selected ZIP": (
        "Include original round status and AI mode in selected ZIP",
        "在所選 ZIP 中包含原始回合狀態及 AI 模式",
        "在所選 ZIP 中包含原始回合狀態及 AI 模式",
        "在所选 ZIP 中包含原始回合状态和 AI 模式",
    ),
    "Export builds a separate PlayStyle copy from the selected training rows. It excludes Temporal, visual projects, logs, unselected rows and comparison holdout rows. The active model and strategy stay unchanged. The optional status describes the original round, which may be partly selected.": (
        "Export builds a separate PlayStyle copy from the selected training rows. It excludes Temporal, visual projects, logs, unselected rows and comparison holdout rows. The active model and strategy stay unchanged. The optional status describes the original round, which may be partly selected.",
        "匯出會以所選訓練資料列建立獨立 PlayStyle 副本。副本不包含 Temporal、視覺專案、記錄、未選資料列或比較保留資料列。現用模型與策略維持不變。可選的狀態欄描述原回合，即使只選取其中部分資料列亦然。",
        "匯出會以所選訓練資料列建立獨立 PlayStyle 副本。副本不包含 Temporal、視覺專案、紀錄、未選資料列或比較保留資料列。現用模型與策略維持不變。可選的狀態欄描述原回合，即使只選取其中部分資料列亦然。",
        "导出会用所选训练数据行建立独立 PlayStyle 副本。副本不包含 Temporal、视觉项目、记录、未选数据行或比较保留数据行。当前模型和策略保持不变。可选状态栏描述原回合，即使只选择其中部分数据行也是如此。",
    ),
    "Compare selected completed human examples as a retrospective holdout. This is not a pre-hidden independent test set. Each run rebuilds separate models and does not change the active strategy. AI labels are never holdout answers. Only completed manual rows are eligible for comparison training or holdout. Save a comparison set before exporting a learning ZIP to keep its declared partitions.": (
        "Compare selected completed human examples as a retrospective holdout. This is not a pre-hidden independent test set. Each run rebuilds separate models and does not change the active strategy. AI labels are never holdout answers. Only completed manual rows are eligible for comparison training or holdout. Save a comparison set before exporting a learning ZIP to keep its declared partitions.",
        "將所選已完成的人手示範資料作為回溯保留集進行比較。這不是預先隱藏的獨立測試集。每次比較都會重建獨立模型，不會變更現用策略。AI 標籤絕不會作為保留集答案。只有已完成的人手資料列可用於比較訓練或保留集。匯出學習 ZIP 前請先儲存比較資料，以保留已宣告的資料分區。",
        "將所選已完成的人手示範資料作為回溯保留集進行比較。這不是預先隱藏的獨立測試集。每次比較都會重建獨立模型，不會變更現用策略。AI 標籤絕不會作為保留集答案。只有已完成的人手資料列可用於比較訓練或保留集。匯出學習 ZIP 前請先儲存比較資料，以保留已宣告的資料分區。",
        "将所选已完成的人工示例数据作为回溯保留集进行比较。这不是预先隐藏的独立测试集。每次比较都会重建独立模型，不会更改当前策略。AI 标签绝不会作为保留集答案。只有已完成的人工数据行可用于比较训练或保留集。导出学习 ZIP 前请先保存比较数据，以保留已声明的数据分区。",
    ),
    "Select manual rows marked Completed to use as human holdout. Interrupted and Not recorded rows remain available for imitation.": (
        "Select manual rows marked Completed to use as human holdout. Interrupted and Not recorded rows remain available for imitation.",
        "選取標示為 Completed 的人手資料列作為人工保留集。Interrupted 及 Not recorded 資料列仍可用於模仿。",
        "選取標示為 Completed 的人手資料列作為人工保留集。Interrupted 及 Not recorded 資料列仍可用於模仿。",
        "选择标记为 Completed 的人工数据行作为人工保留集。Interrupted 和 Not recorded 数据行仍可用于模仿。",
    ),
    "Compare selected human holdout…": (
        "Compare selected human holdout…", "比較所選人工保留集…", "比較所選人工保留集…", "比较所选人工保留集…",
    ),
    "Preview and export comparison set…": (
        "Preview and export comparison set…", "預覽並匯出比較資料…", "預覽並匯出比較資料…", "预览并导出比较数据…",
    ),
    "Load and compare saved set…": (
        "Load and compare saved set…", "載入並比較已儲存資料…", "載入並比較已儲存資料…", "加载并比较已保存数据…",
    ),

    # Comparison status and saved comparison data.
    "Selected completed rows will be withheld from all training groups and used only as human holdout answers.": (
        "Selected completed rows will be withheld from all training groups and used only as human holdout answers.",
        "所選已完成資料列會從所有訓練組別中排除，只用作人工保留集答案。",
        "所選已完成資料列會從所有訓練組別中排除，只用作人工保留集答案。",
        "所选已完成数据行会从所有训练组中排除，仅用作人工保留集答案。",
    ),
    # OpenAI-Codex_SourceCode01: the historical review uses the local configuration entry here.
    "Before this review, choose Configure AI… here to verify a text-only Ollama local model. No screen permission or new frame is needed. Then compare completed manual rows with at least one human holdout. Select one completed, unused manual direction from training. Its dx/dy must be unique across training, holdout and accepted AI rows. The full and answer-excluded groups each need at least 12 rows and two directions, so keep at least 13 manual training rows. The request sends fixed instructions and only dx and dy. It excludes the original action and does not change the active model. An adopted suggestion affects a separate comparison copy only.": (
        "Before this review, choose Configure AI… here to verify a text-only Ollama local model. No screen permission or new frame is needed. Then compare completed manual rows with at least one human holdout. Select one completed, unused manual direction from training. Its dx/dy must be unique across training, holdout and accepted AI rows. The full and answer-excluded groups each need at least 12 rows and two directions, so keep at least 13 manual training rows. The request sends fixed instructions and only dx and dy. It excludes the original action and does not change the active model. An adopted suggestion affects a separate comparison copy only.",
        "檢視前，請在此選擇「設定 AI…」，核實純文字 Ollama local 模型。不需要螢幕權限或新畫面。接著比較已完成的手動資料列，並至少保留一列人工保留資料。從訓練資料選取一個已完成且未使用的手動方向；其 dx/dy 不得與訓練、保留或已接受的 AI 資料列重複。完整組及排除答案組都必須至少有 12 列及兩種方向，因此請保留至少 13 列手動訓練資料。請求只會傳送固定指示及 dx、dy，不包含原始動作，也不會變更目前模型。採納建議只影響獨立比較副本。",
        "檢視前，請在此選擇「設定 AI…」，核實純文字 Ollama local 模型。不需要螢幕權限或新畫面。接著比較已完成的手動資料列，並至少保留一列人工保留資料。從訓練資料選取一個已完成且未使用的手動方向；其 dx/dy 不得與訓練、保留或已接受的 AI 資料列重複。完整組及排除答案組都必須至少有 12 列及兩種方向，因此請保留至少 13 列手動訓練資料。請求只會傳送固定指示及 dx、dy，不包含原始動作，也不會變更目前模型。採納建議只影響獨立比較副本。",
        "检查前，请在此选择“配置 AI…”，核实纯文本 Ollama local 模型。不需要屏幕权限或新画面。接着比较已完成的手动行，并至少保留一条人工保留数据。从训练数据选择一个已完成且未使用的手动方向；其 dx/dy 不得与训练、保留或已接受的 AI 数据行重复。完整组及排除答案组都必须至少有 12 行及两种方向，因此请保留至少 13 行手动训练数据。请求只会发送固定指示及 dx、dy，不包含原始动作，也不会更改当前模型。采纳建议只影响独立比较副本。",
    ),
    "Choose Configure AI… here to verify a text-only Ollama local model. Then compare completed manual rows with a human holdout here.": (
        "Choose Configure AI… here to verify a text-only Ollama local model. Then compare completed manual rows with a human holdout here.",
        "請先在此選擇「設定 AI…」，核實純文字 Ollama local 模型。接著使用人工保留資料比較已完成的手動列。",
        "請先在此選擇「設定 AI…」，核實純文字 Ollama local 模型。接著使用人工保留資料比較已完成的手動列。",
        "请先在此选择“配置 AI…”，核实纯文本 Ollama local 模型。接着使用人工保留数据比较已完成的手动行。",
    ),
    "The comparison did not finish. Run a new comparison before requesting historical review.": (
        "The comparison did not finish. Run a new comparison before requesting historical review.",
        "比較未能完成。請先重新執行比較，再要求歷史檢視。",
        "比較未能完成。請先重新執行比較，再要求歷史檢視。",
        "比较未能完成。请先重新运行比较，再请求历史检查。",
    ),
    "The offline comparison could not be completed. No active model or strategy was changed.": (
        "The offline comparison could not be completed. No active model or strategy was changed.",
        "無法完成離線比較。現用模型與策略均沒有變更。",
        "無法完成離線比較。現用模型與策略均沒有變更。",
        "无法完成离线比较。当前模型和策略均未更改。",
    ),
    "Comparison completed for the current data selection.": (
        "Comparison completed for the current data selection.",
        "已完成目前所選資料的比較。", "已完成目前所選資料的比較。", "已完成当前所选数据的比较。",
    ),
    "A completed comparison is ready. Select one unused completed manual direction to review.": (
        "A completed comparison is ready. Select one unused completed manual direction to review.",
        "比較已完成。請選取一筆未使用且已完成的人手方向資料列進行檢視。",
        "比較已完成。請選取一筆未使用且已完成的人手方向資料列進行檢視。",
        "比较已完成。请选择一条未使用且已完成的人工方向数据行进行检查。",
    ),
    "A comparison is already running. No second calculation was started.": (
        "A comparison is already running. No second calculation was started.",
        "比較正在進行。沒有啟動第二次計算。", "比較正在進行。沒有啟動第二次計算。", "比较正在进行。没有启动第二次计算。",
    ),
    "The offline comparison could not be started. The active model and strategy were unchanged.": (
        "The offline comparison could not be started. The active model and strategy were unchanged.",
        "無法開始離線比較。現用模型與策略維持不變。",
        "無法開始離線比較。現用模型與策略維持不變。",
        "无法开始离线比较。当前模型和策略保持不变。",
    ),
    "Comparison is running locally on an independent data snapshot. The active model is unchanged.": (
        "Comparison is running locally on an independent data snapshot. The active model is unchanged.",
        "正在本機使用獨立資料快照進行比較。現用模型維持不變。",
        "正在本機使用獨立資料快照進行比較。現用模型維持不變。",
        "正在本地使用独立数据快照进行比较。当前模型保持不变。",
    ),
    "The current comparison is ready. Choose one recorded input family on Imitate to preview it.": (
        "The current comparison is ready. Choose one recorded input family on Imitate to preview it.",
        "目前比較已就緒。請在 Imitate 選擇一種已記錄輸入類別以預覽。",
        "目前比較已就緒。請在 Imitate 選擇一種已記錄輸入類別以預覽。",
        "当前比较已就绪。请在 Imitate 选择一种已记录输入类别以预览。",
    ),
    "The current comparison could not authorize a source preview.": (
        "The current comparison could not authorise a source preview.",
        "目前比較無法授權來源策略預覽。", "目前比較無法授權來源策略預覽。", "当前比较无法授权来源策略预览。",
    ),
    "Saved comparison data cannot authorize a source preview.": (
        "Saved comparison data cannot authorise a source preview.",
        "已儲存的比較資料不能授權來源策略預覽。",
        "已儲存的比較資料不能授權來源策略預覽。",
        "已保存的比较数据不能授权来源策略预览。",
    ),
    "The active trained rows could not be matched to the completed comparison. Compare again.": (
        "The active trained rows could not be matched to the completed comparison. Compare again.",
        "無法將現用訓練資料列與已完成的比較配對。請重新比較。",
        "無法將現用訓練資料列與已完成的比較配對。請重新比較。",
        "无法将当前训练数据行与已完成的比较匹配。请重新比较。",
    ),
    "Offline comparison only. Calculations do not replace the active model or strategy. Any required teaching stop or preview pause remains in effect.": (
        "Offline comparison only. Calculations do not replace the active model or strategy. Any required teaching stop or preview pause remains in effect.",
        "只進行離線比較。計算不會取代現用模型或策略。任何所需的示範停止或預覽暫停狀態都會維持。",
        "只進行離線比較。計算不會取代現用模型或策略。任何所需的示範停止或預覽暫停狀態都會維持。",
        "仅进行离线比较。计算不会替换当前模型或策略。任何所需的示范停止或预览暂停状态都会保持。",
    ),
    "Open the Learning data workspace before starting a comparison.": (
        "Open the Learning data workspace before starting a comparison.",
        "請先開啟學習資料工作區，再開始比較。", "請先開啟學習資料工作區，再開始比較。", "请先打开学习数据工作区，再开始比较。",
    ),
    "The current examples could not be verified. No comparison was started.": (
        "The current examples could not be verified. No comparison was started.",
        "無法驗證目前的示範資料。沒有開始比較。", "無法驗證目前的示範資料。沒有開始比較。", "无法验证当前示例数据。没有开始比较。",
    ),
    "Comparison was not run. {0}": (
        "Comparison was not run. {0}", "沒有執行比較。{0}", "沒有執行比較。{0}", "未运行比较。{0}",
    ),
    "Review human holdout comparison": (
        "Review human holdout comparison", "檢視人工保留集比較", "檢視人工保留集比較", "检查人工保留集比较",
    ),
    "Fixed dx rule": ("Fixed dx rule", "固定 dx 規則", "固定 dx 規則", "固定 dx 规则"),
    "All rows": ("All rows", "所有資料列", "所有資料列", "所有数据行"),
    "Direction changes": ("Direction changes", "方向變更", "方向變更", "方向变化"),
    "Direct reversals": ("Direct reversals", "直接反向", "直接反向", "直接反向"),
    "Zero starts": ("Zero starts", "零值起始", "零值起始", "零值开始"),
    "Zero rows": ("Zero rows", "零值資料列", "零值資料列", "零值数据行"),
    "All sources": ("All sources", "所有來源", "所有來源", "所有来源"),
    "Pointer": ("Pointer", "指標", "指標", "指针"),
    "Mixed sources": ("Mixed sources", "混合來源", "混合來源", "混合来源"),
    "Confirm to compare these rows and exclude their positions from selected numeric exports for this app session. The active model, review rows and strategy remain unchanged.": (
        "Confirm to compare these rows and exclude their positions from selected numeric exports for this app session. The active model, review rows and strategy remain unchanged.",
        "確認後會比較這些資料列，並在本應用程式工作階段的數值選取匯出中排除其位置。現用模型、檢視資料列及策略維持不變。",
        "確認後會比較這些資料列，並在本應用程式工作階段的數值選取匯出中排除其位置。現用模型、檢視資料列及策略維持不變。",
        "确认后会比较这些数据行，并在本应用程序会话的数值选择导出中排除其位置。当前模型、检查数据行和策略保持不变。",
    ),
    "Comparison cancelled. The previous export protection remains in place.": (
        "Comparison cancelled. The previous export protection remains in place.",
        "已取消比較。先前的匯出保護仍然生效。", "已取消比較。先前的匯出保護仍然生效。", "已取消比较。先前的导出保护仍然生效。",
    ),
    "The selection changed. The previous export protection remains in place.": (
        "The selection changed. The previous export protection remains in place.",
        "所選項目已變更。先前的匯出保護仍然生效。", "所選項目已變更。先前的匯出保護仍然生效。", "所选项目已更改。先前的导出保护仍然生效。",
    ),
    "Wait for the current comparison to finish before exporting.": (
        "Wait for the current comparison to finish before exporting.",
        "請等待目前的比較完成後再匯出。", "請等待目前的比較完成後再匯出。", "请等待当前比较完成后再导出。",
    ),
    "Open the Learning data workspace before exporting a comparison set.": (
        "Open the Learning data workspace before exporting a comparison set.",
        "請先開啟學習資料工作區，再匯出比較資料。", "請先開啟學習資料工作區，再匯出比較資料。", "请先打开学习数据工作区，再导出比较数据。",
    ),
    "The selected examples or workspace changed while capture was stopped; no comparison file was exported.": (
        "The selected examples or workspace changed while capture was stopped; no comparison file was exported.",
        "暫停擷取期間，所選示範資料或工作區已變更；沒有匯出比較檔案。",
        "暫停擷取期間，所選示範資料或工作區已變更；沒有匯出比較檔案。",
        "暂停采集期间，所选示例数据或工作区已更改；没有导出比较文件。",
    ),
    "Comparison data preview failed; no file was written. {0}": (
        "Comparison data preview failed; no file was written. {0}",
        "比較資料預覽失敗；沒有寫入檔案。{0}", "比較資料預覽失敗；沒有寫入檔案。{0}", "比较数据预览失败；未写入文件。{0}",
    ),
    "The selected examples changed during preview; no comparison file was exported.": (
        "The selected examples changed during preview; no comparison file was exported.",
        "預覽期間，所選示範資料已變更；沒有匯出比較檔案。",
        "預覽期間，所選示範資料已變更；沒有匯出比較檔案。",
        "预览期间，所选示例数据已更改；没有导出比较文件。",
    ),
    "Export offline comparison data": (
        "Export offline comparison data", "匯出離線比較資料", "匯出離線比較資料", "导出离线比较数据",
    ),
    "ShadowPlayer comparison data": (
        "ShadowPlayer comparison data", "ShadowPlayer 比較資料", "ShadowPlayer 比較資料", "ShadowPlayer 比较数据",
    ),
    "The selected examples or workspace changed after file selection; no comparison file was exported.": (
        "The selected examples or workspace changed after file selection; no comparison file was exported.",
        "選取檔案後，所選示範資料或工作區已變更；沒有匯出比較檔案。",
        "選取檔案後，所選示範資料或工作區已變更；沒有匯出比較檔案。",
        "选择文件后，所选示例数据或工作区已更改；没有导出比较文件。",
    ),
    "Comparison data export cancelled; no file was written.": (
        "Comparison data export cancelled; no file was written.",
        "已取消匯出比較資料；沒有寫入檔案。", "已取消匯出比較資料；沒有寫入檔案。", "已取消导出比较数据；未写入文件。",
    ),
    "That comparison file already exists. Choose a new name; existing files were preserved.": (
        "That comparison file already exists. Choose a new name; existing files were preserved.",
        "比較檔案已存在。請選擇新名稱；現有檔案已保留。",
        "比較檔案已存在。請選擇新名稱；現有檔案已保留。",
        "比较文件已存在。请选择新名称；现有文件已保留。",
    ),
    "Review comparison data export": (
        "Review comparison data export", "檢視比較資料匯出", "檢視比較資料匯出", "检查比较数据导出",
    ),
    "Destination: {0}\n\n{1}": (
        "Destination: {0}\n\n{1}", "目的地：{0}\n\n{1}", "目的地：{0}\n\n{1}", "目标位置：{0}\n\n{1}",
    ),
    "The selected examples or workspace changed during confirmation; no comparison file was written.": (
        "The selected examples or workspace changed during confirmation; no comparison file was written.",
        "確認期間，所選示範資料或工作區已變更；沒有寫入比較檔案。",
        "確認期間，所選示範資料或工作區已變更；沒有寫入比較檔案。",
        "确认期间，所选示例数据或工作区已更改；未写入比较文件。",
    ),
    "Comparison data export declined; no file was written.": (
        "Comparison data export declined; no file was written.",
        "已拒絕匯出比較資料；沒有寫入檔案。", "已拒絕匯出比較資料；沒有寫入檔案。", "已拒绝导出比较数据；未写入文件。",
    ),
    "The confirmed comparison snapshot or destination is no longer valid; no file was written.": (
        "The confirmed comparison snapshot or destination is no longer valid; no file was written.",
        "已確認的比較快照或目的地已失效；沒有寫入檔案。",
        "已確認的比較快照或目的地已失效；沒有寫入檔案。",
        "已确认的比较快照或目标位置已失效；未写入文件。",
    ),
    "Export refused because the destination already exists; no file was overwritten.": (
        "Export refused because the destination already exists; no file was overwritten.",
        "目的地已存在檔案，因此拒絕匯出；沒有覆寫檔案。",
        "目的地已存在檔案，因此拒絕匯出；沒有覆寫檔案。",
        "目标位置已有文件，因此拒绝导出；未覆盖文件。",
    ),
    "Comparison data export failed; in-memory examples were preserved.": (
        "Comparison data export failed; in-memory examples were preserved.",
        "匯出比較資料失敗；記憶體中的示範資料已保留。",
        "匯出比較資料失敗；記憶體中的示範資料已保留。",
        "导出比较数据失败；内存中的示例数据已保留。",
    ),
    "The comparison writer returned, but its output could not be read back; it was left untouched.": (
        "The comparison writer returned, but its output could not be read back; it was left untouched.",
        "比較資料寫入程序已返回，但無法讀回輸出；輸出檔案沒有變更。",
        "比較資料寫入程序已返回，但無法讀回輸出；輸出檔案沒有變更。",
        "比较数据写入程序已返回，但无法读回输出；输出文件未更改。",
    ),
    "The comparison writer returned, but its output did not match the reviewed snapshot; it was left untouched.": (
        "The comparison writer returned, but its output did not match the reviewed snapshot; it was left untouched.",
        "比較資料寫入程序已返回，但輸出與已檢視快照不符；輸出檔案沒有變更。",
        "比較資料寫入程序已返回，但輸出與已檢視快照不符；輸出檔案沒有變更。",
        "比较数据写入程序已返回，但输出与已检查快照不符；输出文件未更改。",
    ),
    "The confirmed comparison file was byte-verified, but the selected examples changed during writing.": (
        "The confirmed comparison file was byte-verified, but the selected examples changed during writing.",
        "已確認的比較檔案已逐位元組驗證，但所選示範資料在寫入期間變更。",
        "已確認的比較檔案已逐位元組驗證，但所選示範資料在寫入期間變更。",
        "已确认的比较文件已逐字节验证，但所选示例数据在写入期间更改。",
    ),
    "Saved a new local comparison set ({0} bytes). Existing files were not overwritten.": (
        "Saved a new local comparison set ({0} bytes). Existing files were not overwritten.",
        "已儲存新的本機比較資料（{0} 位元組）。沒有覆寫現有檔案。",
        "已儲存新的本機比較資料（{0} 位元組）。沒有覆寫現有檔案。",
        "已保存新的本地比较数据（{0} 字节）。未覆盖现有文件。",
    ),
    "Wait for the current comparison to finish before loading a saved set.": (
        "Wait for the current comparison to finish before loading a saved set.",
        "請等待目前比較完成後再載入已儲存資料。", "請等待目前比較完成後再載入已儲存資料。", "请等待当前比较完成后再加载已保存数据。",
    ),
    "Open the Learning data workspace before loading a comparison set.": (
        "Open the Learning data workspace before loading a comparison set.",
        "請先開啟學習資料工作區，再載入比較資料。", "請先開啟學習資料工作區，再載入比較資料。", "请先打开学习数据工作区，再加载比较数据。",
    ),
    "Load an offline comparison set": (
        "Load an offline comparison set", "載入離線比較資料", "載入離線比較資料", "加载离线比较数据",
    ),
    "Comparison data load cancelled; active models and examples were unchanged.": (
        "Comparison data load cancelled; active models and examples were unchanged.",
        "已取消載入比較資料；現用模型及示範資料均沒有變更。",
        "已取消載入比較資料；現用模型及示範資料均沒有變更。",
        "已取消加载比较数据；当前模型和示例数据均未更改。",
    ),
    "Comparison data was rejected; active models and examples were unchanged. {0}": (
        "Comparison data was rejected; active models and examples were unchanged. {0}",
        "比較資料已被拒絕；現用模型及示範資料均沒有變更。{0}",
        "比較資料已被拒絕；現用模型及示範資料均沒有變更。{0}",
        "比较数据已被拒绝；当前模型和示例数据均未更改。{0}",
    ),
    "Review saved comparison data": (
        "Review saved comparison data", "檢視已儲存的比較資料", "檢視已儲存的比較資料", "检查已保存的比较数据",
    ),
    "Confirm to recalculate this saved dataset and exclude its human holdout positions from selected numeric exports for this app session. The active model, review rows, strategy and original file remain unchanged. Teaching and preview remain stopped or paused.": (
        "Confirm to recalculate this saved dataset and exclude its human holdout positions from selected numeric exports for this app session. The active model, review rows, strategy and original file remain unchanged. Teaching and preview remain stopped or paused.",
        "確認後會重新計算已儲存的資料集，並在本應用程式工作階段的數值選取匯出中排除其人工保留位置。現用模型、檢視資料列、策略及原始檔案均維持不變。示範與預覽仍會停止或暫停。",
        "確認後會重新計算已儲存的資料集，並在本應用程式工作階段的數值選取匯出中排除其人工保留位置。現用模型、檢視資料列、策略及原始檔案均維持不變。示範與預覽仍會停止或暫停。",
        "确认后会重新计算已保存的数据集，并在本应用程序会话的数值选择导出中排除其人工保留位置。当前模型、检查数据行、策略和原始文件均保持不变。示范和预览仍会停止或暂停。",
    ),
    "Saved comparison data was not evaluated; active models and examples were unchanged.": (
        "Saved comparison data was not evaluated; active models and examples were unchanged.",
        "沒有評估已儲存的比較資料；現用模型及示範資料均沒有變更。",
        "沒有評估已儲存的比較資料；現用模型及示範資料均沒有變更。",
        "未评估已保存的比较数据；当前模型和示例数据均未更改。",
    ),
    "The workspace changed. The previous export protection remains in place.": (
        "The workspace changed. The previous export protection remains in place.",
        "工作區已變更。先前的匯出保護仍然生效。", "工作區已變更。先前的匯出保護仍然生效。", "工作区已更改。先前的导出保护仍然生效。",
    ),

    # Bounded package previews and safety information.
    "Review the exact local ZIP snapshot below. Nothing is saved until you confirm.": (
        "Review the exact local ZIP snapshot below. Nothing is saved until you confirm.",
        "請檢視以下確切的本機 ZIP 快照。確認前不會儲存任何內容。",
        "請檢視以下確切的本機 ZIP 快照。確認前不會儲存任何內容。",
        "请检查以下确切的本地 ZIP 快照。确认前不会保存任何内容。",
    ),
    "Archive: {0} bytes · SHA-256 {1}": (
        "Archive: {0} bytes · SHA-256 {1}", "封存檔：{0} 位元組 · SHA-256 {1}", "封存檔：{0} 位元組 · SHA-256 {1}", "压缩包：{0} 字节 · SHA-256 {1}",
    ),
    "Format v8 preserves the numeric project from v{0}.": (
        "Format v8 preserves the numeric project from v{0}.",
        "v8 格式會保留來自 v{0} 的數值專案。", "v8 格式會保留來自 v{0} 的數值專案。", "v8 格式会保留来自 v{0} 的数值项目。",
    ),
    "Round status and AI mode will be included. {0} completed, {1} interrupted, {2} not recorded. AI modes include {3} local, {4} cloud and {5} not recorded. Older app versions cannot read v8.": (
        "Round status and AI mode will be included. {0} completed, {1} interrupted, {2} not recorded. AI modes include {3} local, {4} cloud and {5} not recorded. Older app versions cannot read v8.",
        "將包含回合狀態及 AI 模式。已完成 {0} 筆、中斷 {1} 筆、未記錄 {2} 筆。AI 模式包括本機 {3} 筆、雲端 {4} 筆及未記錄 {5} 筆。較舊版本的應用程式無法讀取 v8。",
        "將包含回合狀態及 AI 模式。已完成 {0} 筆、中斷 {1} 筆、未記錄 {2} 筆。AI 模式包括本機 {3} 筆、雲端 {4} 筆及未記錄 {5} 筆。較舊版本的應用程式無法讀取 v8。",
        "将包含回合状态和 AI 模式。已完成 {0} 条、中断 {1} 条、未记录 {2} 条。AI 模式包括本地 {3} 条、云端 {4} 条及未记录 {5} 条。较旧版本的应用程序无法读取 v8。",
    ),
    "{0}: {1} bytes · SHA-256 {2}": (
        "{0}: {1} bytes · SHA-256 {2}", "{0}：{1} 位元組 · SHA-256 {2}", "{0}：{1} 位元組 · SHA-256 {2}", "{0}：{1} 字节 · SHA-256 {2}",
    ),
    "Format: v{0} · algorithm {1} · {2} demonstration row(s)": (
        "Format: v{0} · algorithm {1} · {2} demonstration row(s)",
        "格式：v{0} · 演算法 {1} · {2} 筆示範資料列",
        "格式：v{0} · 演算法 {1} · {2} 筆示範資料列",
        "格式：v{0} · 算法 {1} · {2} 条示例数据行",
    ),
    "Fields: elapsed_seconds, dx, dy, action. The package contains numeric demonstrations and local model data; it contains no screenshots, API keys, device identifiers, or operation log.": (
        "Fields: elapsed_seconds, dx, dy, action. The package contains numeric demonstrations and local model data; it contains no screenshots, API keys, device identifiers, or operation log.",
        "欄位：elapsed_seconds、dx、dy、action。套件包含數值示範與本機模型資料，不包含螢幕截圖、API 金鑰、裝置識別碼或操作記錄。",
        "欄位：elapsed_seconds、dx、dy、action。套件包含數值示範與本機模型資料，不包含螢幕截圖、API 金鑰、裝置識別碼或操作紀錄。",
        "字段：elapsed_seconds、dx、dy、action。软件包包含数值示例和本地模型数据，不包含屏幕截图、API 密钥、设备标识符或操作记录。",
    ),
    "Recorded source category: {0}; export consent scope: {1}.": (
        "Recorded source category: {0}; export consent scope: {1}.",
        "已記錄來源類別：{0}；匯出同意範圍：{1}。",
        "已紀錄來源類別：{0}；匯出同意範圍：{1}。",
        "已记录来源类别：{0}；导出同意范围：{1}。",
    ),
    "Opt-in temporal policy: {0} · {1} sequential demonstration row(s). It is stored beside the PlayStyle model and is never selected automatically.": (
        "Opt-in temporal policy: {0} · {1} sequential demonstration row(s). It is stored beside the PlayStyle model and is never selected automatically.",
        "明確啟用的 Temporal 策略：{0} · {1} 筆連續示範資料列。它會與 PlayStyle 模型一併儲存，但不會自動選用。",
        "明確啟用的 Temporal 策略：{0} · {1} 筆連續示範資料列。它會與 PlayStyle 模型一併儲存，但不會自動選用。",
        "明确启用的 Temporal 策略：{0} · {1} 条连续示例数据行。它会与 PlayStyle 模型一并保存，但不会自动选择。",
    ),
    "This v5 package preserves per-sample provenance but does not include a temporal policy.": (
        "This v5 package preserves per-sample provenance but does not include a temporal policy.",
        "此 v5 套件會保留每個樣本的來源資料，但不包含 Temporal 策略。",
        "此 v5 套件會保留每個樣本的來源資料，但不包含 Temporal 策略。",
        "此 v5 软件包会保留每个样本的来源数据，但不包含 Temporal 策略。",
    ),
    "Examples: {0} total · {1} non-AI · {2} explicitly reviewed AI label(s).": (
        "Examples: {0} total · {1} non-AI · {2} explicitly reviewed AI label(s).",
        "示範資料：共 {0} 筆 · 非 AI {1} 筆 · 已明確檢視的 AI 標籤 {2} 筆。",
        "示範資料：共 {0} 筆 · 非 AI {1} 筆 · 已明確檢視的 AI 標籤 {2} 筆。",
        "示例数据：共 {0} 条 · 非 AI {1} 条 · 已明确检查的 AI 标签 {2} 条。",
    ),
    "The chronological holdout below evaluates only the PlayStyle model; the temporal policy has not been separately evaluated in this package.": (
        "The chronological holdout below evaluates only the PlayStyle model; the temporal policy has not been separately evaluated in this package.",
        "以下按時間排序的保留集只評估 PlayStyle 模型；此套件沒有對 Temporal 策略作獨立評估。",
        "以下按時間排序的保留集只評估 PlayStyle 模型；此套件沒有對 Temporal 策略作獨立評估。",
        "以下按时间排序的保留集仅评估 PlayStyle 模型；此软件包未对 Temporal 策略进行独立评估。",
    ),
    "Internal chronological PlayStyle holdout: {0} train / {1} test, {2} unknown; MAE {3}/10000.": (
        "Internal chronological PlayStyle holdout: {0} train / {1} test, {2} unknown; MAE {3}/10000.",
        "內部按時間排序的 PlayStyle 保留集：訓練 {0} 筆／測試 {1} 筆、未知 {2} 筆；MAE {3}/10000。",
        "內部按時間排序的 PlayStyle 保留集：訓練 {0} 筆／測試 {1} 筆、未知 {2} 筆；MAE {3}/10000。",
        "内部按时间排序的 PlayStyle 保留集：训练 {0} 条／测试 {1} 条、未知 {2} 条；MAE {3}/10000。",
    ),
    "Internal chronological holdout unavailable: {0}.": (
        "Internal chronological holdout unavailable: {0}.",
        "無法使用內部按時間排序的保留集：{0}。", "無法使用內部按時間排序的保留集：{0}。", "内部按时间排序的保留集不可用：{0}。",
    ),
    "Sample preview (first {0} row(s) only):": (
        "Sample preview (first {0} row(s) only):", "樣本預覽（只顯示首 {0} 筆資料列）：", "樣本預覽（只顯示首 {0} 筆資料列）：", "样本预览（仅显示前 {0} 条数据行）：",
    ),
    "{0} remaining row(s) are not shown here.": (
        "{0} remaining row(s) are not shown here.", "此處不會顯示其餘 {0} 筆資料列。", "此處不會顯示其餘 {0} 筆資料列。", "此处不会显示其余 {0} 条数据行。",
    ),
    "Inspect the selected values before sharing; ZIP exports are not encrypted.": (
        "Inspect the selected values before sharing; ZIP exports are not encrypted.",
        "分享前請檢查所選內容；ZIP 匯出檔案沒有加密。",
        "分享前請檢查所選內容；ZIP 匯出檔案沒有加密。",
        "分享前请检查所选内容；ZIP 导出文件未加密。",
    ),

    # Reviewed visual projects and their export previews.
    "LOCAL VISUAL TEACHING": (
        "LOCAL VISUAL TEACHING", "本機視覺示範教學", "本機視覺示範教學", "本地视觉示范教学",
    ),
    "Each project contains one user-selected visible region. Only reduced numeric features, confirmed labels, relative times and selected action labels are retained; source images, window names, file paths and permissions are not stored in the bundle.": (
        "Each project contains one user-selected visible region. Only reduced numeric features, confirmed labels, relative times and selected action labels are retained; source images, window names, file paths and permissions are not stored in the bundle.",
        "每個專案包含一個由使用者選取的可見範圍。套件只保留精簡數值特徵、已確認標籤、相對時間及所選動作標籤；不會儲存原始影像、視窗名稱、檔案路徑或權限。",
        "每個專案包含一個由使用者選取的可見範圍。套件只保留精簡數值特徵、已確認標籤、相對時間及所選動作標籤；不會儲存原始影像、視窗名稱、檔案路徑或權限。",
        "每个项目包含一个由用户选择的可见区域。软件包仅保留精简数值特征、已确认标签、相对时间及所选动作标签；不会保存原始图像、窗口名称、文件路径或权限。",
    ),
    "In-memory region project": (
        "In-memory region project", "記憶體中的範圍專案", "記憶體中的範圍專案", "内存中的区域项目",
    ),
    "New region project": (
        "New region project", "新增範圍專案", "新增範圍專案", "新建区域项目",
    ),
    "Load visual rows…": (
        "Load visual rows…", "載入視覺資料列…", "載入視覺資料列…", "加载视觉数据行…",
    ),
    "Review last segment…": (
        "Review last segment…", "檢視上一段資料…", "檢視上一段資料…", "检查上一段数据…",
    ),
    "Held-out segment review · temporary model": (
        "Held-out segment review · temporary model", "保留片段檢視 · 暫時模型", "保留片段檢視 · 暫時模型", "保留片段检查 · 临时模型",
    ),
    "Example": ("Example", "示範項目", "示範項目", "示例"),
    "Confirmed label": ("Confirmed label", "已確認標籤", "已確認標籤", "已确认标签"),
    "Predicted label": ("Predicted label", "預測標籤", "預測標籤", "预测标签"),
    "Result": ("Result", "結果", "結果", "结果"),
    "Action label": ("Action label", "動作標籤", "動作標籤", "动作标签"),
    "Combined result": ("Combined result", "合併結果", "合併結果", "合并结果"),
    "Training descriptor": ("Training descriptor", "訓練描述資料", "訓練描述資料", "训练描述数据"),
    "Cancel or clear review": (
        "Cancel or clear review", "取消或清除檢視", "取消或清除檢視", "取消或清除检查",
    ),
    "Choose a project and review its last segment.": (
        "Choose a project and review its last segment.",
        "請選擇專案並檢視上一段資料。", "請選擇專案並檢視上一段資料。", "请选择项目并检查上一段数据。",
    ),
    "Reviewing the last segment with a temporary model.": (
        "Reviewing the last segment with a temporary model.",
        "正在使用暫時模型檢視上一段資料。", "正在使用暫時模型檢視上一段資料。", "正在使用临时模型检查上一段数据。",
    ),
    "The review could not be completed. Check the project and try again.": (
        "The review could not be completed. Check the project and try again.",
        "無法完成檢視。請檢查專案後重試。", "無法完成檢視。請檢查專案後重試。", "无法完成检查。请检查项目后重试。",
    ),
    "No prediction": ("No prediction", "沒有預測", "沒有預測", "没有预测"),
    "Supported": ("Supported", "有足夠支援", "有足夠支援", "有足够支持"),
    "Unknown": ("Unknown", "未知", "未知", "未知"),
    "Conflict": ("Conflict", "衝突", "衝突", "冲突"),
    "Not evaluated": ("Not evaluated", "未評估", "未評估", "未评估"),
    "Not labeled": ("Not labeled", "未標記", "未標記", "未标记"),
    "Labeled": ("Labeled", "已標記", "已標記", "已标记"),
    "Duplicate with conflicting answers": (
        "Duplicate with conflicting answers", "重複資料且答案衝突", "重複資料且答案衝突", "重复数据且答案冲突",
    ),
    "Duplicate": ("Duplicate", "重複資料", "重複資料", "重复数据"),
    "No exact duplicate": ("No exact duplicate", "沒有完全相同的重複資料", "沒有完全相同的重複資料", "没有完全相同的重复数据"),
    "New in-memory visual project created. No view, input, or teaching permission was restored.": (
        "New in-memory visual project created. No view, input, or teaching permission was restored.",
        "已建立新的記憶體視覺專案。沒有恢復視窗、輸入或示範教學權限。",
        "已建立新的記憶體視覺專案。沒有恢復視窗、輸入或示範教學權限。",
        "已创建新的内存视觉项目。没有恢复窗口、输入或示范教学权限。",
    ),
    "The v7 visual project boundaries are invalid": (
        "The v7 visual project boundaries are invalid", "v7 視覺專案分界無效", "v7 視覺專案分界無效", "v7 视觉项目边界无效",
    ),
    "A visual project name is already in use": (
        "A visual project name is already in use", "視覺專案名稱已使用", "視覺專案名稱已使用", "视觉项目名称已被使用",
    ),
    "The visual project selection changed before restoration.": (
        "The visual project selection changed before restoration.",
        "還原前，視覺專案選取項目已變更。", "還原前，視覺專案選取項目已變更。", "恢复前，视觉项目选择已更改。",
    ),
    "Visual project changed. Re-select and authorize a region; no permission carries between projects.": (
        "Visual project changed. Re-select and authorise a region; no permission carries between projects.",
        "視覺專案已變更。請重新選取並授權範圍；權限不會在專案間延續。",
        "視覺專案已變更。請重新選取並授權範圍；權限不會在專案間延續。",
        "视觉项目已更改。请重新选择并授权区域；权限不会在项目间延续。",
    ),
    "Visual project changed. Select and authorize its region again before use.": (
        "Visual project changed. Select and authorise its region again before use.",
        "視覺專案已變更。使用前請重新選取並授權其範圍。",
        "視覺專案已變更。使用前請重新選取並授權其範圍。",
        "视觉项目已更改。使用前请重新选择并授权其区域。",
    ),
    "Confirmed visible state / item": (
        "Confirmed visible state / item", "已確認的可見狀態／項目", "已確認的可見狀態／項目", "已确认的可见状态／项目",
    ),
    "Teaching input": ("Teaching input", "示範輸入", "示範輸入", "示范输入"),
    "Relative time (ms)": ("Relative time (ms)", "相對時間（ms）", "相對時間（ms）", "相对时间（ms）"),
    "Segment": ("Segment", "片段", "片段", "片段"),
    "Remove selected visual examples…": (
        "Remove selected visual examples…", "移除所選視覺示範資料…", "移除所選視覺示範資料…", "移除所选视觉示例数据…",
    ),
    "Preview and export v6 visual bundle…": (
        "Preview and export v6 visual bundle…", "預覽並匯出 v6 視覺套件…", "預覽並匯出 v6 視覺套件…", "预览并导出 v6 视觉软件包…",
    ),
    "Privacy & local data use…": (
        "Privacy & local data use…", "私隱與本機資料使用方式…", "隱私與本機資料使用方式…", "隐私与本地数据使用方式…",
    ),
    "Optional projects for the next general learning ZIP. Select one or more reviewed projects. Nothing is selected by default, and project names are not stored in the bundle.": (
        "Optional projects for the next general learning ZIP. Select one or more reviewed projects. Nothing is selected by default, and project names are not stored in the bundle.",
        "可選擇將專案加入下一個一般學習 ZIP。請選取一個或多個已檢視專案。預設不會選取任何專案，套件亦不會儲存專案名稱。",
        "可選擇將專案加入下一個一般學習 ZIP。請選取一個或多個已檢視專案。預設不會選取任何專案，套件亦不會儲存專案名稱。",
        "可选择将项目加入下一个通用学习 ZIP。请选择一个或多个已检查项目。默认不会选择任何项目，软件包也不会保存项目名称。",
    ),
    "Reviewed visual project": (
        "Reviewed visual project", "已檢視的視覺專案", "已檢視的視覺專案", "已检查的视觉项目",
    ),
    "Examples": ("Examples", "示範資料", "示範資料", "示例数据"),
    "Labels": ("Labels", "標籤", "標籤", "标签"),
    "Input sources": ("Input sources", "輸入來源", "輸入來源", "输入来源"),
    "Clear selection": ("Clear selection", "清除選取項目", "清除選取項目", "清除选择"),
    "{0} reviewed visual project(s) selected for the next general ZIP export.": (
        "{0} reviewed visual project(s) selected for the next general ZIP export.",
        "已選取 {0} 個已檢視視覺專案，供下一次一般 ZIP 匯出使用。",
        "已選取 {0} 個已檢視視覺專案，供下一次一般 ZIP 匯出使用。",
        "已选择 {0} 个已检查视觉项目，供下次通用 ZIP 导出使用。",
    ),
    "No visual projects selected for the next general ZIP export.": (
        "No visual projects selected for the next general ZIP export.",
        "下一次一般 ZIP 匯出沒有選取視覺專案。", "下一次一般 ZIP 匯出沒有選取視覺專案。", "下次通用 ZIP 导出未选择视觉项目。",
    ),
    "Review this exact v{0} local ZIP snapshot. It is not saved until you confirm.": (
        "Review this exact v{0} local ZIP snapshot. It is not saved until you confirm.",
        "請檢視此 v{0} 本機 ZIP 的確切快照。確認前不會儲存。",
        "請檢視此 v{0} 本機 ZIP 的確切快照。確認前不會儲存。",
        "请检查此 v{0} 本地 ZIP 的确切快照。确认前不会保存。",
    ),
    "Entries:": ("Entries:", "封存項目：", "封存項目：", "压缩包条目："),
    "Format: v6 · {0} PlayStyle row(s) · {1} temporal row(s) · {2} visual example(s) · {3} region group(s).": (
        "Format: v6 · {0} PlayStyle row(s) · {1} temporal row(s) · {2} visual example(s) · {3} region group(s).",
        "格式：v6 · PlayStyle 資料列 {0} 筆 · Temporal 資料列 {1} 筆 · 視覺示範 {2} 筆 · 範圍組別 {3} 組。",
        "格式：v6 · PlayStyle 資料列 {0} 筆 · Temporal 資料列 {1} 筆 · 視覺示範 {2} 筆 · 範圍組別 {3} 組。",
        "格式：v6 · PlayStyle 数据行 {0} 条 · Temporal 数据行 {1} 条 · 视觉示例 {2} 条 · 区域组 {3} 组。",
    ),
    "Fields: reduced brightness and colour grids, aspect/contrast summaries, confirmed label, normalized selected-region bounds, per-segment relative milliseconds, segment, action and input source.": (
        "Fields: reduced brightness and colour grids, aspect/contrast summaries, confirmed label, normalized selected-region bounds, per-segment relative milliseconds, segment, action and input source.",
        "欄位：精簡亮度與色彩格、長寬比例／對比摘要、已確認標籤、正規化所選範圍邊界、各片段相對毫秒數、片段、動作及輸入來源。",
        "欄位：精簡亮度與色彩格、長寬比例／對比摘要、已確認標籤、正規化所選範圍邊界、各片段相對毫秒數、片段、動作及輸入來源。",
        "字段：精简亮度与色彩网格、宽高比／对比度摘要、已确认标签、归一化所选区域边界、各片段相对毫秒数、片段、动作及输入来源。",
    ),
    "Each project keeps its own region, labels, actions, relative times, segments and input sources.": (
        "Each project keeps its own region, labels, actions, relative times, segments and input sources.",
        "每個專案會保留各自的範圍、標籤、動作、相對時間、片段及輸入來源。",
        "每個專案會保留各自的範圍、標籤、動作、相對時間、片段及輸入來源。",
        "每个项目会保留各自的区域、标签、动作、相对时间、片段及输入来源。",
    ),
    "Source category: {0} (describes PlayStyle rows only); consent scope: {1}.": (
        "Source category: {0} (describes PlayStyle rows only); consent scope: {1}.",
        "來源類別：{0}（只描述 PlayStyle 資料列）；同意範圍：{1}。",
        "來源類別：{0}（只描述 PlayStyle 資料列）；同意範圍：{1}。",
        "来源类别：{0}（仅描述 PlayStyle 数据行）；同意范围：{1}。",
    ),
    "The selected region's reduced numeric values and labels may reveal visible details. Original images, unselected areas, window titles, file paths, API keys and device IDs are not included. ZIPs are not encrypted and no capture, input or AI permission is restored by loading.": (
        "The selected region's reduced numeric values and labels may reveal visible details. Original images, unselected areas, window titles, file paths, API keys and device IDs are not included. ZIPs are not encrypted and no capture, input or AI permission is restored by loading.",
        "所選範圍的精簡數值及標籤可能揭示可見內容。套件不包含原始影像、未選區域、視窗標題、檔案路徑、API 金鑰或裝置 ID。ZIP 檔案沒有加密，載入時亦不會恢復擷取、輸入或 AI 權限。",
        "所選範圍的精簡數值及標籤可能揭示可見內容。套件不包含原始影像、未選區域、視窗標題、檔案路徑、API 金鑰或裝置 ID。ZIP 檔案沒有加密，載入時亦不會恢復擷取、輸入或 AI 權限。",
        "所选区域的精简数值和标签可能揭示可见内容。软件包不包含原始图像、未选区域、窗口标题、文件路径、API 密钥或设备 ID。ZIP 文件未加密，加载时也不会恢复采集、输入或 AI 权限。",
    ),
    "Visual model evaluation is unavailable for this bundle; the saved rows are user-reviewed examples, not a live model result.": (
        "Visual model evaluation is unavailable for this bundle; the saved rows are user-reviewed examples, not a live model result.",
        "此套件不提供視覺模型評估；已儲存資料列是由使用者檢視的示範資料，不是即時模型結果。",
        "此套件不提供視覺模型評估；已儲存資料列是由使用者檢視的示範資料，不是即時模型結果。",
        "此软件包不提供视觉模型评估；已保存数据行是由用户检查的示例数据，不是实时模型结果。",
    ),

    # Loading and removing reviewed examples.
    "Remove examples and retrain": (
        "Remove examples and retrain", "移除示範資料並重新訓練", "移除示範資料並重新訓練", "移除示例数据并重新训练",
    ),
    "Remove {0} selected rows and replace the local models with {1} {2} reviewed AI labels will be retracted. The session review history remains.": (
        "Remove {0} selected rows and replace the local models with {1} {2} reviewed AI labels will be retracted. The session review history remains.",
        "移除所選 {0} 筆資料列，並以{1}取代本機模型。另會撤回 {2} 個已檢視的 AI 標籤。本次工作階段的檢視記錄會保留。",
        "移除所選 {0} 筆資料列，並以{1}取代本機模型。另會撤回 {2} 個已檢視的 AI 標籤。本次工作階段的檢視紀錄會保留。",
        "移除所选 {0} 条数据行，并用{1}替换本地模型。另会撤回 {2} 个已检查的 AI 标签。本次会话的检查记录会保留。",
    ),
    "the empty, untrained state. Imitate will be disabled.": (
        "the empty, untrained state. Imitate will be disabled.",
        "空白且未訓練的狀態。Imitate 會停用。", "空白且未訓練的狀態。Imitate 會停用。", "空白且未训练的状态。Imitate 会停用。",
    ),
    "an untrained PlayStyle. The remaining examples will be kept.": (
        "an untrained PlayStyle. The remaining examples will be kept.",
        "未訓練的 PlayStyle。其餘示範資料會保留。", "未訓練的 PlayStyle。其餘示範資料會保留。", "未训练的 PlayStyle。其余示例数据会保留。",
    ),
    "the retrained model.": (
        "the retrained model.", "重新訓練後的模型。", "重新訓練後的模型。", "重新训练后的模型。",
    ),
    "Example removal cancelled. The current rows were kept.": (
        "Example removal cancelled. The current rows were kept.",
        "已取消移除示範資料。現有資料列已保留。", "已取消移除示範資料。現有資料列已保留。", "已取消移除示例数据。现有数据行已保留。",
    ),
    "The update could not be fully restored. Reopen the stopped controller or project.": (
        "The update could not be fully restored. Reopen the stopped controller or project.",
        "無法完整還原變更。請重新開啟已停止的控制器或專案。",
        "無法完整還原變更。請重新開啟已停止的控制器或專案。",
        "无法完整恢复更改。请重新打开已停止的控制器或项目。",
    ),
    "Example removal was not applied. {0}": (
        "Example removal was not applied. {0}", "沒有套用示範資料移除。{0}", "沒有套用示範資料移除。{0}", "未应用示例数据移除。{0}",
    ),
    "Examples were removed. The status could not refresh. Reopen the page.": (
        "Examples were removed. The status could not refresh. Reopen the page.",
        "已移除示範資料，但無法更新狀態。請重新開啟頁面。",
        "已移除示範資料，但無法更新狀態。請重新開啟頁面。",
        "已移除示例数据，但无法更新状态。请重新打开页面。",
    ),
    "Select one or more examples to remove.": (
        "Select one or more examples to remove.", "請選取一筆或多筆要移除的示範資料。", "請選取一筆或多筆要移除的示範資料。", "请选择一条或多条要移除的示例数据。",
    ),

    # Selected numeric ZIP export and general local export.
    "Open the numeric review and wait for other operations to finish.": (
        "Open the numeric review and wait for other operations to finish.",
        "請開啟數值檢視，並等待其他作業完成。", "請開啟數值檢視，並等待其他作業完成。", "请打开数值检查，并等待其他操作完成。",
    ),
    "The current training and review rows do not match. No copy was exported.": (
        "The current training and review rows do not match. No copy was exported.",
        "目前訓練資料列與檢視資料列不相符。沒有匯出副本。",
        "目前訓練資料列與檢視資料列不相符。沒有匯出副本。",
        "当前训练数据行与检查数据行不匹配。没有导出副本。",
    ),
    "The learning state changed or could not be paused. No copy was exported.": (
        "The learning state changed or could not be paused. No copy was exported.",
        "學習狀態已變更或無法暫停。沒有匯出副本。", "學習狀態已變更或無法暫停。沒有匯出副本。", "学习状态已更改或无法暂停。没有导出副本。",
    ),
    "The current selection could not be verified. No copy was exported.": (
        "The current selection could not be verified. No copy was exported.",
        "無法驗證目前選取項目。沒有匯出副本。", "無法驗證目前選取項目。沒有匯出副本。", "无法验证当前选择。没有导出副本。",
    ),
    "The selected examples cannot be exported. {0}": (
        "The selected examples cannot be exported. {0}", "無法匯出所選示範資料。{0}", "無法匯出所選示範資料。{0}", "无法导出所选示例数据。{0}",
    ),
    "Export selected examples": (
        "Export selected examples", "匯出所選示範資料", "匯出所選示範資料", "导出所选示例数据",
    ),
    "Review selected numeric examples": (
        "Review selected numeric examples", "檢視所選數值示範資料", "檢視所選數值示範資料", "检查所选数值示例数据",
    ),
    "The selected examples changed during preview. No copy was exported.": (
        "The selected examples changed during preview. No copy was exported.",
        "預覽期間，所選示範資料已變更。沒有匯出副本。", "預覽期間，所選示範資料已變更。沒有匯出副本。", "预览期间，所选示例数据已更改。没有导出副本。",
    ),
    "The selected examples changed during file selection. No copy was exported.": (
        "The selected examples changed during file selection. No copy was exported.",
        "選取檔案期間，所選示範資料已變更。沒有匯出副本。", "選取檔案期間，所選示範資料已變更。沒有匯出副本。", "选择文件期间，所选示例数据已更改。没有导出副本。",
    ),
    "Export cancelled. No copy was saved.": (
        "Export cancelled. No copy was saved.", "已取消匯出。沒有儲存副本。", "已取消匯出。沒有儲存副本。", "已取消导出。没有保存副本。",
    ),
    "That file already exists. Choose a new name.": (
        "That file already exists. Choose a new name.", "檔案已存在。請選擇新名稱。", "檔案已存在。請選擇新名稱。", "文件已存在。请选择新名称。",
    ),
    "Destination {0}\n\n{1}": (
        "Destination {0}\n\n{1}", "目的地 {0}\n\n{1}", "目的地 {0}\n\n{1}", "目标位置 {0}\n\n{1}",
    ),
    "The selection or destination changed. No copy was saved.": (
        "The selection or destination changed. No copy was saved.",
        "選取項目或目的地已變更。沒有儲存副本。", "選取項目或目的地已變更。沒有儲存副本。", "选择或目标位置已更改。没有保存副本。",
    ),
    "The copy could not be confirmed as saved. Check the chosen destination. The active model was preserved.": (
        "The copy could not be confirmed as saved. Check the chosen destination. The active model was preserved.",
        "無法確認副本已儲存。請檢查所選目的地。現用模型已保留。",
        "無法確認副本已儲存。請檢查所選目的地。現用模型已保留。",
        "无法确认副本已保存。请检查所选目标位置。当前模型已保留。",
    ),
    "The writer returned, but the copy could not be verified. The output was left untouched.": (
        "The writer returned, but the copy could not be verified. The output was left untouched.",
        "寫入程序已返回，但無法驗證副本。輸出檔案沒有變更。",
        "寫入程序已返回，但無法驗證副本。輸出檔案沒有變更。",
        "写入程序已返回，但无法验证副本。输出文件未更改。",
    ),
    "The reviewed copy was saved and verified, but the current selection changed.": (
        "The reviewed copy was saved and verified, but the current selection changed.",
        "已儲存並驗證檢視副本，但目前選取項目已變更。",
        "已儲存並驗證檢視副本，但目前選取項目已變更。",
        "已保存并验证检查副本，但当前选择已更改。",
    ),
    "The selected PlayStyle copy was saved and verified. The active model and strategy are unchanged.": (
        "The selected PlayStyle copy was saved and verified. The active model and strategy are unchanged.",
        "已儲存並驗證所選 PlayStyle 副本。現用模型與策略均沒有變更。",
        "已儲存並驗證所選 PlayStyle 副本。現用模型與策略均沒有變更。",
        "已保存并验证所选 PlayStyle 副本。当前模型和策略均未更改。",
    ),
    "Round status and AI mode require a selected, trained PlayStyle. Clear the option or select a trained model.": (
        "Round status and AI mode require a selected, trained PlayStyle. Clear the option or select a trained model.",
        "回合狀態及 AI 模式需要已選取並訓練的 PlayStyle。請取消選項或選取已訓練模型。",
        "回合狀態及 AI 模式需要已選取並訓練的 PlayStyle。請取消選項或選取已訓練模型。",
        "回合状态和 AI 模式需要已选择并训练的 PlayStyle。请取消选项或选择已训练模型。",
    ),
    "No recorded round status or AI mode is available. Clear the option to export the ordinary ZIP.": (
        "No recorded round status or AI mode is available. Clear the option to export the ordinary ZIP.",
        "沒有可用的已記錄回合狀態或 AI 模式。請取消選項以匯出一般 ZIP。",
        "沒有可用的已紀錄回合狀態或 AI 模式。請取消選項以匯出一般 ZIP。",
        "没有可用的已记录回合状态或 AI 模式。请取消选项以导出普通 ZIP。",
    ),
    "Select at least one export type.": (
        "Select at least one export type.", "請至少選擇一種匯出類型。", "請至少選擇一種匯出類型。", "请至少选择一种导出类型。",
    ),
    "Learning data and the KNN model share one ZIP; load or train a supported model first.": (
        "Learning data and the KNN model share one ZIP; load or train a supported model first.",
        "學習資料與 KNN 模型共用一個 ZIP；請先載入或訓練受支援的模型。",
        "學習資料與 KNN 模型共用一個 ZIP；請先載入或訓練受支援的模型。",
        "学习数据与 KNN 模型共用一个 ZIP；请先加载或训练受支持的模型。",
    ),
    "Temporal remains selected but unavailable. No fallback package was prepared.": (
        "Temporal remains selected but unavailable. No fallback package was prepared.",
        "Temporal 仍為所選策略，但目前不可用。沒有準備替代套件。",
        "Temporal 仍為所選策略，但目前不可用。沒有準備替代套件。",
        "Temporal 仍为所选策略，但当前不可用。未准备替代软件包。",
    ),
    "There is no monitor or AI review activity to export.": (
        "There is no monitor or AI review activity to export.",
        "沒有可匯出的監察或 AI 檢視活動。", "沒有可匯出的監控或 AI 檢視活動。", "没有可导出的监控或 AI 检查活动。",
    ),
    "The selected learning or visual data could not be validated; no file was exported.": (
        "The selected learning or visual data could not be validated; no file was exported.",
        "無法驗證所選學習或視覺資料；沒有匯出檔案。", "無法驗證所選學習或視覺資料；沒有匯出檔案。", "无法验证所选学习或视觉数据；没有导出文件。",
    ),
    "Learning data or export choices changed while capture was stopped; no file was exported.": (
        "Learning data or export choices changed while capture was stopped; no file was exported.",
        "暫停擷取期間，學習資料或匯出選項已變更；沒有匯出檔案。",
        "暫停擷取期間，學習資料或匯出選項已變更；沒有匯出檔案。",
        "暂停采集期间，学习数据或导出选项已更改；没有导出文件。",
    ),
    "The selected export state is not valid; no files were saved.": (
        "The selected export state is not valid; no files were saved.",
        "所選匯出狀態無效；沒有儲存檔案。", "所選匯出狀態無效；沒有儲存檔案。", "所选导出状态无效；未保存文件。",
    ),
    "Operation log preview failed; no files were saved. Check the selected log data and try again.": (
        "Operation log preview failed; no files were saved. Check the selected log data and try again.",
        "操作記錄預覽失敗；沒有儲存檔案。請檢查所選記錄資料後重試。",
        "操作紀錄預覽失敗；沒有儲存檔案。請檢查所選紀錄資料後重試。",
        "操作记录预览失败；未保存文件。请检查所选记录数据后重试。",
    ),
    "The selected export content changed during preview; no files were saved.": (
        "The selected export content changed during preview; no files were saved.",
        "預覽期間，所選匯出內容已變更；沒有儲存檔案。",
        "預覽期間，所選匯出內容已變更；沒有儲存檔案。",
        "预览期间，所选导出内容已更改；未保存文件。",
    ),
    "The prepared learning ZIP did not match its displayed preview; no files were saved.": (
        "The prepared learning ZIP did not match its displayed preview; no files were saved.",
        "已準備的學習 ZIP 與畫面顯示的預覽不符；沒有儲存檔案。",
        "已準備的學習 ZIP 與畫面顯示的預覽不符；沒有儲存檔案。",
        "已准备的学习 ZIP 与显示的预览不匹配；未保存文件。",
    ),
    "Export selected learning data": (
        "Export selected learning data", "匯出所選學習資料", "匯出所選學習資料", "导出所选学习数据",
    ),
    "ShadowPlayer learning ZIP": (
        "ShadowPlayer learning ZIP", "ShadowPlayer 學習 ZIP", "ShadowPlayer 學習 ZIP", "ShadowPlayer 学习 ZIP",
    ),
    "Export monitor operation and review log": (
        "Export monitor operation and review log", "匯出監察操作及檢視記錄", "匯出監控操作及檢視紀錄", "导出监控操作和检查记录",
    ),
    "Review v8 learning export": (
        "Review v8 learning export", "檢視 v8 學習匯出", "檢視 v8 學習匯出", "检查 v8 学习导出",
    ),
    "Review multi-project learning export": (
        "Review multi-project learning export", "檢視多專案學習匯出", "檢視多專案學習匯出", "检查多项目学习导出",
    ),
    "Review local export": (
        "Review local export", "檢視本機匯出", "檢視本機匯出", "检查本地导出",
    ),
    "Export path already exists. Choose new names; existing files were preserved.": (
        "Export path already exists. Choose new names; existing files were preserved.",
        "匯出路徑已有檔案。請選擇新名稱；現有檔案已保留。",
        "匯出路徑已有檔案。請選擇新名稱；現有檔案已保留。",
        "导出路径已有文件。请选择新名称；现有文件已保留。",
    ),
    "Export cancelled. No files were saved.": (
        "Export cancelled. No files were saved.", "已取消匯出。沒有儲存檔案。", "已取消匯出。沒有儲存檔案。", "已取消导出。未保存文件。",
    ),
    "Saved new {0}. Each file contains only its confirmed snapshot.": (
        "Saved new {0}. Each file contains only its confirmed snapshot.",
        "已儲存新的{0}。每個檔案只包含已確認的快照。",
        "已儲存新的{0}。每個檔案只包含已確認的快照。",
        "已保存新的{0}。每个文件仅包含已确认的快照。",
    ),
    "The selected export data or workspace changed before confirmation; no files were saved.": (
        "The selected export data or workspace changed before confirmation; no files were saved.",
        "確認前，所選匯出資料或工作區已變更；沒有儲存檔案。",
        "確認前，所選匯出資料或工作區已變更；沒有儲存檔案。",
        "确认前，所选导出数据或工作区已更改；未保存文件。",
    ),
    "The selected export data, review ledger, or workspace changed during confirmation; no files were saved.": (
        "The selected export data, review ledger, or workspace changed during confirmation; no files were saved.",
        "確認期間，所選匯出資料、檢視帳冊或工作區已變更；沒有儲存檔案。",
        "確認期間，所選匯出資料、檢視帳冊或工作區已變更；沒有儲存檔案。",
        "确认期间，所选导出数据、检查账册或工作区已更改；未保存文件。",
    ),
    "The selected export data or workspace changed after ZIP path selection; no files were saved.": (
        "The selected export data or workspace changed after ZIP path selection; no files were saved.",
        "選取 ZIP 路徑後，所選匯出資料或工作區已變更；沒有儲存檔案。",
        "選取 ZIP 路徑後，所選匯出資料或工作區已變更；沒有儲存檔案。",
        "选择 ZIP 路径后，所选导出数据或工作区已更改；未保存文件。",
    ),
    "Learning ZIP path selection was cancelled; no files were saved.": (
        "Learning ZIP path selection was cancelled; no files were saved.",
        "已取消選擇學習 ZIP 路徑；沒有儲存檔案。",
        "已取消選擇學習 ZIP 路徑；沒有儲存檔案。",
        "已取消选择学习 ZIP 路径；未保存文件。",
    ),
    "The selected export data or workspace changed after JSON path selection; no files were saved.": (
        "The selected export data or workspace changed after JSON path selection; no files were saved.",
        "選取 JSON 路徑後，所選匯出資料或工作區已變更；沒有儲存檔案。",
        "選取 JSON 路徑後，所選匯出資料或工作區已變更；沒有儲存檔案。",
        "选择 JSON 路径后，所选导出数据或工作区已更改；未保存文件。",
    ),
    "The JSON log path was cancelled; neither selected file was written. Choose both paths again to continue.": (
        "The JSON log path was cancelled; neither selected file was written. Choose both paths again to continue.",
        "已取消選擇 JSON 記錄路徑；兩個所選檔案都沒有寫入。請重新選擇兩個路徑以繼續。",
        "已取消選擇 JSON 紀錄路徑；兩個所選檔案都沒有寫入。請重新選擇兩個路徑以繼續。",
        "已取消选择 JSON 记录路径；两个所选文件均未写入。请重新选择两个路径以继续。",
    ),
    "Choose separate paths for the ZIP and JSON log; no files were saved.": (
        "Choose separate paths for the ZIP and JSON log; no files were saved.",
        "請為 ZIP 與 JSON 記錄選擇不同路徑；沒有儲存檔案。",
        "請為 ZIP 與 JSON 紀錄選擇不同路徑；沒有儲存檔案。",
        "请为 ZIP 和 JSON 记录选择不同路径；未保存文件。",
    ),
    "An export destination could not be validated; no files were saved.": (
        "An export destination could not be validated; no files were saved.",
        "無法驗證匯出目的地；沒有儲存檔案。", "無法驗證匯出目的地；沒有儲存檔案。", "无法验证导出目标位置；未保存文件。",
    ),
    "An export path already exists. Choose new names; existing files were preserved.": (
        "An export path already exists. Choose new names; existing files were preserved.",
        "匯出路徑已有檔案。請選擇新名稱；現有檔案已保留。",
        "匯出路徑已有檔案。請選擇新名稱；現有檔案已保留。",
        "导出路径已有文件。请选择新名称；现有文件已保留。",
    ),
    "The learning ZIP was saved and byte-verified, but the JSON log was not written because its confirmed snapshot changed.": (
        "The learning ZIP was saved and byte-verified, but the JSON log was not written because its confirmed snapshot changed.",
        "學習 ZIP 已儲存並逐位元組驗證，但已確認快照有變更，因此沒有寫入 JSON 記錄。",
        "學習 ZIP 已儲存並逐位元組驗證，但已確認快照有變更，因此沒有寫入 JSON 紀錄。",
        "学习 ZIP 已保存并逐字节验证，但已确认快照发生更改，因此未写入 JSON 记录。",
    ),
    "The confirmed JSON log snapshot changed before writing; no file was written.": (
        "The confirmed JSON log snapshot changed before writing; no file was written.",
        "已確認的 JSON 記錄快照在寫入前變更；沒有寫入檔案。",
        "已確認的 JSON 紀錄快照在寫入前變更；沒有寫入檔案。",
        "已确认的 JSON 记录快照在写入前更改；未写入文件。",
    ),
    "The JSON log destination already exists; the existing file was preserved.": (
        "The JSON log destination already exists; the existing file was preserved.",
        "JSON 記錄目的地已有檔案；現有檔案已保留。",
        "JSON 紀錄目的地已有檔案；現有檔案已保留。",
        "JSON 记录目标位置已有文件；现有文件已保留。",
    ),
    "Export failed; in-memory data remains available. No output was removed.": (
        "Export failed; in-memory data remains available. No output was removed.",
        "匯出失敗；記憶體中的資料仍可使用。沒有移除任何輸出。",
        "匯出失敗；記憶體中的資料仍可使用。沒有移除任何輸出。",
        "导出失败；内存中的数据仍可使用。未移除任何输出。",
    ),

    # Visual project import and removal messages.
    "Select one or more visual examples to remove.": (
        "Select one or more visual examples to remove.",
        "請選取一筆或多筆要移除的視覺示範資料。", "請選取一筆或多筆要移除的視覺示範資料。", "请选择一条或多条要移除的视觉示例数据。",
    ),
    "Remove reviewed visual examples": (
        "Remove reviewed visual examples", "移除已檢視的視覺示範資料", "移除已檢視的視覺示範資料", "移除已检查的视觉示例数据",
    ),
    "Remove {0} selected visual example(s) from this in-memory project? The remaining rows will be revalidated and the local model refitted only if supported. No ZIP or source image will be changed.": (
        "Remove {0} selected visual example(s) from this in-memory project? The remaining rows will be revalidated and the local model refitted only if supported. No ZIP or source image will be changed.",
        "要從此記憶體專案移除所選 {0} 筆視覺示範資料嗎？其餘資料列會重新驗證，只有在受支援時才會重新訓練本機模型。ZIP 及原始影像均不會變更。",
        "要從此記憶體專案移除所選 {0} 筆視覺示範資料嗎？其餘資料列會重新驗證，只有在受支援時才會重新訓練本機模型。ZIP 及原始影像均不會變更。",
        "要从此内存项目移除所选 {0} 条视觉示例数据吗？其余数据行会重新验证，仅在受支持时才会重新训练本地模型。ZIP 和原始图像均不会更改。",
    ),
    "Visual example removal cancelled; rows and model were kept.": (
        "Visual example removal cancelled; rows and model were kept.",
        "已取消移除視覺示範資料；資料列及模型均已保留。",
        "已取消移除視覺示範資料；資料列及模型均已保留。",
        "已取消移除视觉示例数据；数据行和模型均已保留。",
    ),
    "This ZIP contains no visual teaching projects": (
        "This ZIP contains no visual teaching projects", "此 ZIP 不包含視覺示範教學專案", "此 ZIP 不包含視覺示範教學專案", "此 ZIP 不包含视觉示范教学项目",
    ),
    "This ZIP contains no visual examples": (
        "This ZIP contains no visual examples", "此 ZIP 不包含視覺示範資料", "此 ZIP 不包含視覺示範資料", "此 ZIP 不包含视觉示例数据",
    ),
    "Import {0} validated visual example(s) into {1} review project(s)?\nLabels: {2}\nThe visual rows are review data only. No PlayStyle or temporal model is activated by this action. No capture, input or AI permission is restored.": (
        "Import {0} validated visual example(s) into {1} review project(s)?\nLabels: {2}\nThe visual rows are review data only. No PlayStyle or temporal model is activated by this action. No capture, input or AI permission is restored.",
        "要將 {0} 筆已驗證視覺示範資料匯入 {1} 個檢視專案嗎？\n標籤：{2}\n視覺資料列只供檢視。此操作不會啟用 PlayStyle 或 Temporal 模型，也不會恢復擷取、輸入或 AI 權限。",
        "要將 {0} 筆已驗證視覺示範資料匯入 {1} 個檢視專案嗎？\n標籤：{2}\n視覺資料列只供檢視。此操作不會啟用 PlayStyle 或 Temporal 模型，也不會恢復擷取、輸入或 AI 權限。",
        "要将 {0} 条已验证视觉示例数据导入 {1} 个检查项目吗？\n标签：{2}\n视觉数据行仅供检查。此操作不会启用 PlayStyle 或 Temporal 模型，也不会恢复采集、输入或 AI 权限。",
    ),
    "Review v7 visual projects": (
        "Review v7 visual projects", "檢視 v7 視覺專案", "檢視 v7 視覺專案", "检查 v7 视觉项目",
    ),
    "Review visual learning bundle": (
        "Review visual learning bundle", "檢視視覺學習套件", "檢視視覺學習套件", "检查视觉学习软件包",
    ),
    "Visual examples were rejected; existing projects were kept. Teaching consent was revoked and preview remains paused. {0}": (
        "Visual examples were rejected; existing projects were kept. Teaching consent was revoked and preview remains paused. {0}",
        "視覺示範資料已被拒絕；現有專案已保留。示範權限已撤回，預覽仍然暫停。{0}",
        "視覺示範資料已被拒絕；現有專案已保留。示範權限已撤回，預覽仍然暫停。{0}",
        "视觉示例数据已被拒绝；现有项目已保留。示范权限已撤回，预览仍然暂停。{0}",
    ),
    "Visual example import cancelled; existing projects and models were kept. Teaching consent was revoked before file access; preview remains paused.": (
        "Visual example import cancelled; existing projects and models were kept. Teaching consent was revoked before file access; preview remains paused.",
        "已取消匯入視覺示範資料；現有專案及模型已保留。讀取檔案前已撤回示範權限；預覽仍然暫停。",
        "已取消匯入視覺示範資料；現有專案及模型已保留。讀取檔案前已撤回示範權限；預覽仍然暫停。",
        "已取消导入视觉示例数据；现有项目和模型已保留。读取文件前已撤回示范权限；预览仍然暂停。",
    ),
    "Visual import stopped because a label matches configured sensitive data; no project was added.": (
        "Visual import stopped because a label matches configured sensitive data; no project was added.",
        "由於標籤符合已設定的敏感資料，視覺匯入已停止；沒有新增專案。",
        "由於標籤符合已設定的敏感資料，視覺匯入已停止；沒有新增專案。",
        "由于标签匹配已配置的敏感数据，视觉导入已停止；未添加项目。",
    ),
    "Visual data import confirmed. Select and authorize the region before any new capture.": (
        "Visual data import confirmed. Select and authorise the region before any new capture.",
        "已確認匯入視覺資料。進行任何新擷取前，請先選取並授權範圍。",
        "已確認匯入視覺資料。進行任何新擷取前，請先選取並授權範圍。",
        "已确认导入视觉数据。进行任何新采集前，请先选择并授权区域。",
    ),
    "The visual review list could not be refreshed": (
        "The visual review list could not be refreshed", "無法重新整理視覺檢視清單", "無法重新整理視覺檢視清單", "无法刷新视觉检查列表",
    ),
    "Visual projects could not be installed; existing projects and models were kept. {0}": (
        "Visual projects could not be installed; existing projects and models were kept. {0}",
        "無法加入視覺專案；現有專案及模型已保留。{0}",
        "無法加入視覺專案；現有專案及模型已保留。{0}",
        "无法加入视觉项目；现有项目和模型已保留。{0}",
    ),
    "Imported {0} reviewed visual example(s) into {1} project(s). No capture, input, or AI permission was restored.": (
        "Imported {0} reviewed visual example(s) into {1} project(s). No capture, input, or AI permission was restored.",
        "已將 {0} 筆已檢視視覺示範資料匯入 {1} 個專案。沒有恢復擷取、輸入或 AI 權限。",
        "已將 {0} 筆已檢視視覺示範資料匯入 {1} 個專案。沒有恢復擷取、輸入或 AI 權限。",
        "已将 {0} 条已检查视觉示例数据导入 {1} 个项目。未恢复采集、输入或 AI 权限。",
    ),

    # Validated package loading and safe model replacement.
    "Review validated v8 from v{0}. {1} completed, {2} interrupted and {3} with unknown round status. AI modes include {4} local, {5} cloud and {6} not recorded. These fields are unverified claims from the saved file.\n\n": (
        "Review validated v8 from v{0}. {1} completed, {2} interrupted and {3} with unknown round status. AI modes include {4} local, {5} cloud and {6} not recorded. These fields are unverified claims from the saved file.\n\n",
        "檢視已驗證的 v8（基於 v{0}）。已完成 {1} 筆、中斷 {2} 筆、回合狀態未知 {3} 筆。AI 模式包括本機 {4} 筆、雲端 {5} 筆及未記錄 {6} 筆。這些欄位是儲存檔案中未經核實的陳述。\n\n",
        "檢視已驗證的 v8（基於 v{0}）。已完成 {1} 筆、中斷 {2} 筆、回合狀態未知 {3} 筆。AI 模式包括本機 {4} 筆、雲端 {5} 筆及未記錄 {6} 筆。這些欄位是儲存檔案中未經核實的陳述。\n\n",
        "检查已验证的 v8（基于 v{0}）。已完成 {1} 条、中断 {2} 条、回合状态未知 {3} 条。AI 模式包括本地 {4} 条、云端 {5} 条及未记录 {6} 条。这些字段是保存文件中未经核实的声明。\n\n",
    ),
    "Per-row round status and AI mode were not recorded in this format.\n\n": (
        "Per-row round status and AI mode were not recorded in this format.\n\n",
        "此格式沒有記錄每筆資料列的回合狀態及 AI 模式。\n\n",
        "此格式沒有紀錄每筆資料列的回合狀態及 AI 模式。\n\n",
        "此格式未记录每条数据行的回合状态和 AI 模式。\n\n",
    ),
    "Review validated {0} learning bundle: {1}": (
        "Review validated {0} learning bundle: {1}", "檢視已驗證的 {0} 學習套件：{1}", "檢視已驗證的 {0} 學習套件：{1}", "检查已验证的 {0} 学习软件包：{1}",
    ),
    "PlayStyle: {0} row(s).": (
        "PlayStyle: {0} row(s).", "PlayStyle：{0} 筆資料列。", "PlayStyle：{0} 筆資料列。", "PlayStyle：{0} 条数据行。",
    ),
    "Temporal mapping: {0} row(s); temporal policy: {1}.": (
        "Temporal mapping: {0} row(s); temporal policy: {1}.",
        "Temporal 對應資料列：{0} 筆；Temporal 策略：{1}。",
        "Temporal 對應資料列：{0} 筆；Temporal 策略：{1}。",
        "Temporal 映射数据行：{0} 条；Temporal 策略：{1}。",
    ),
    "Visual projects: {0} independent project(s) · {1} reviewed row(s).": (
        "Visual projects: {0} independent project(s) · {1} reviewed row(s).",
        "視覺專案：{0} 個獨立專案 · {1} 筆已檢視資料列。",
        "視覺專案：{0} 個獨立專案 · {1} 筆已檢視資料列。",
        "视觉项目：{0} 个独立项目 · {1} 条已检查数据行。",
    ),
    "Visual project {0}: {1} reviewed row(s), {2} confirmed label(s).": (
        "Visual project {0}: {1} reviewed row(s), {2} confirmed label(s).",
        "視覺專案 {0}：已檢視資料列 {1} 筆，已確認標籤 {2} 個。",
        "視覺專案 {0}：已檢視資料列 {1} 筆，已確認標籤 {2} 個。",
        "视觉项目 {0}：已检查数据行 {1} 条，已确认标签 {2} 个。",
    ),
    "Algorithms: {0}": ("Algorithms: {0}", "演算法：{0}", "演算法：{0}", "算法：{0}"),
    "PlayStyle source category: {0}; export scope: {1}.": (
        "PlayStyle source category: {0}; export scope: {1}.",
        "PlayStyle 來源類別：{0}；匯出範圍：{1}。",
        "PlayStyle 來源類別：{0}；匯出範圍：{1}。",
        "PlayStyle 来源类别：{0}；导出范围：{1}。",
    ),
    "Current selected imitation strategy remains {0}; loading will not switch it.": (
        "Current selected imitation strategy remains {0}; loading will not switch it.",
        "目前選取的模仿策略仍為 {0}；載入不會切換策略。",
        "目前選取的模仿策略仍為 {0}；載入不會切換策略。",
        "当前所选模仿策略仍为 {0}；加载不会切换策略。",
    ),
    "Loading does not restore capture, input or AI permission. Existing files are not changed.": (
        "Loading does not restore capture, input or AI permission. Existing files are not changed.",
        "載入不會恢復擷取、輸入或 AI 權限。現有檔案不會變更。",
        "載入不會恢復擷取、輸入或 AI 權限。現有檔案不會變更。",
        "加载不会恢复采集、输入或 AI 权限。现有文件不会更改。",
    ),
    "Visual teaching: {0} reviewed example(s) across {1} region group(s).": (
        "Visual teaching: {0} reviewed example(s) across {1} region group(s).",
        "視覺示範教學：{0} 筆已檢視示範資料，分布於 {1} 組範圍。",
        "視覺示範教學：{0} 筆已檢視示範資料，分布於 {1} 組範圍。",
        "视觉示范教学：{0} 条已检查示例数据，分布于 {1} 组区域。",
    ),
    "Visual labels: {0}": ("Visual labels: {0}", "視覺標籤：{0}", "視覺標籤：{0}", "视觉标签：{0}"),
    "Only confirmed rows and reduced numeric features are included. The ZIP is not encrypted. Loading does not restore capture, input or AI permission.": (
        "Only confirmed rows and reduced numeric features are included. The ZIP is not encrypted. Loading does not restore capture, input or AI permission.",
        "只會包含已確認資料列及精簡數值特徵。ZIP 沒有加密。載入不會恢復擷取、輸入或 AI 權限。",
        "只會包含已確認資料列及精簡數值特徵。ZIP 沒有加密。載入不會恢復擷取、輸入或 AI 權限。",
        "仅包含已确认数据行和精简数值特征。ZIP 未加密。加载不会恢复采集、输入或 AI 权限。",
    ),
    "Review validated local learning package: {0} · {1}": (
        "Review validated local learning package: {0} · {1}",
        "檢視已驗證的本機學習套件：{0} · {1}", "檢視已驗證的本機學習套件：{0} · {1}", "检查已验证的本地学习软件包：{0} · {1}",
    ),
    "PlayStyle: {0} sample(s).": (
        "PlayStyle: {0} sample(s).", "PlayStyle：{0} 個樣本。", "PlayStyle：{0} 個樣本。", "PlayStyle：{0} 个样本。",
    ),
    "legacy compatible format": (
        "legacy compatible format", "舊版相容格式", "舊版相容格式", "旧版兼容格式",
    ),
    "Load local learning ZIP": (
        "Load local learning ZIP", "載入本機學習 ZIP", "載入本機學習 ZIP", "加载本地学习 ZIP",
    ),
    "Learning ZIP load cancelled; current models and examples were kept. The source frame remains, but visual region selection and teaching consent were cleared. Preview remains paused; select and authorize the region again to teach.": (
        "Learning ZIP load cancelled; current models and examples were kept. The source frame remains, but visual region selection and teaching consent were cleared. Preview remains paused; select and authorise the region again to teach.",
        "已取消載入學習 ZIP；現用模型及示範資料均已保留。來源畫面仍會保留，但視覺範圍選取及示範權限已清除。預覽仍然暫停；如要示範教學，請重新選取並授權範圍。",
        "已取消載入學習 ZIP；現用模型及示範資料均已保留。來源畫面仍會保留，但視覺範圍選取及示範權限已清除。預覽仍然暫停；如要示範教學，請重新選取並授權範圍。",
        "已取消加载学习 ZIP；当前模型和示例数据均已保留。来源画面仍会保留，但视觉区域选择及示范权限已清除。预览仍然暂停；如要示范教学，请重新选择并授权区域。",
    ),
    "Local learning ZIP was rejected; current models and examples remain unchanged. The source frame remains, but visual region selection and teaching consent were cleared. Preview remains paused and is not resumed automatically.": (
        "Local learning ZIP was rejected; current models and examples remain unchanged. The source frame remains, but visual region selection and teaching consent were cleared. Preview remains paused and is not resumed automatically.",
        "本機學習 ZIP 已被拒絕；現用模型及示範資料維持不變。來源畫面仍會保留，但視覺範圍選取及示範權限已清除。預覽仍然暫停，不會自動恢復。",
        "本機學習 ZIP 已被拒絕；現用模型及示範資料維持不變。來源畫面仍會保留，但視覺範圍選取及示範權限已清除。預覽仍然暫停，不會自動恢復。",
        "本地学习 ZIP 已被拒绝；当前模型和示例数据保持不变。来源画面仍会保留，但视觉区域选择及示范权限已清除。预览仍然暂停，不会自动恢复。",
    ),
    # OpenAI-Codex_SourceCode02: ZIP review, integrity details, and file-operation feedback.
    "ZIP format: v{0} · {1} bytes": (
        "ZIP format: v{0} · {1} bytes",
        "ZIP 格式：v{0} · {1} 位元組",
        "ZIP 格式：v{0} · {1} 位元組",
        "ZIP 格式：v{0} · {1} 字节",
    ),
    "Show SHA-256 details": (
        "Show SHA-256 details",
        "顯示 SHA-256 詳情",
        "顯示 SHA-256 詳細資料",
        "显示 SHA-256 详情",
    ),
    "Hide SHA-256 details": (
        "Hide SHA-256 details",
        "隱藏 SHA-256 詳情",
        "隱藏 SHA-256 詳細資料",
        "隐藏 SHA-256 详情",
    ),
    "Export could not start. No files were saved.": (
        "Export could not start. No files were saved.",
        "無法開始匯出，沒有儲存檔案。",
        "無法開始匯出，未儲存檔案。",
        "无法开始导出，未保存文件。",
    ),
    "The learning ZIP preview could not be verified; no files were saved.": (
        "The learning ZIP preview could not be verified; no files were saved.",
        "無法核實學習 ZIP 預覽，沒有儲存檔案。",
        "無法驗證學習 ZIP 預覽，未儲存檔案。",
        "无法验证学习 ZIP 预览，未保存文件。",
    ),
    "The visual ZIP preview could not be verified; no file was written.": (
        "The visual ZIP preview could not be verified; no file was written.",
        "無法核實視覺 ZIP 預覽，沒有寫入檔案。",
        "無法驗證視覺 ZIP 預覽，未寫入檔案。",
        "无法验证视觉 ZIP 预览，未写入文件。",
    ),
    "Only visual projects are imported. The active models are kept.": (
        "Only visual projects are imported. The active models are kept.",
        "只會匯入視覺專案，現用模型會保留。",
        "只會匯入視覺專案，現用模型會保留。",
        "仅导入视觉项目，保留当前模型。",
    ),
    "The selected ZIP contains only the reviewed visual projects; no trained PlayStyle model was included.": (
        "The selected ZIP contains only the reviewed visual projects; no trained PlayStyle model was included.",
        "所選 ZIP 只包含已檢視的視覺專案，沒有包含已訓練的 PlayStyle 模型。",
        "所選 ZIP 只包含已檢視的視覺專案，未包含已訓練的 PlayStyle 模型。",
        "所选 ZIP 仅包含已检查的视觉项目，未包含已训练的 PlayStyle 模型。",
    ),
    "Visual examples were rejected; existing projects were kept. Teaching consent was revoked and preview remains paused.": (
        "Visual examples were rejected; existing projects were kept. Teaching consent was revoked and preview remains paused.",
        "視覺示範資料已被拒絕，現有專案已保留。示範權限已撤回，預覽仍然暫停。",
        "視覺示範資料已遭拒絕，現有專案已保留。示範權限已撤銷，預覽仍然暫停。",
        "视觉示例数据已被拒绝，现有项目已保留。示范权限已撤销，预览仍然暂停。",
    ),
    "The visual projects changed during review. Open the ZIP again.": (
        "The visual projects changed during review. Open the ZIP again.",
        "視覺專案在檢視期間已變更。請重新開啟 ZIP。",
        "視覺專案在檢視期間已變更。請重新開啟 ZIP。",
        "视觉项目在检查期间已更改。请重新打开 ZIP。",
    ),
    "The learning data changed before review. Open the ZIP again.": (
        "The learning data changed before review. Open the ZIP again.",
        "學習資料在檢視前已變更。請重新開啟 ZIP。",
        "學習資料在檢視前已變更。請重新開啟 ZIP。",
        "学习数据在检查前已更改。请重新打开 ZIP。",
    ),
    "The learning data changed during review. Open the ZIP again.": (
        "The learning data changed during review. Open the ZIP again.",
        "學習資料在檢視期間已變更。請重新開啟 ZIP。",
        "學習資料在檢視期間已變更。請重新開啟 ZIP。",
        "学习数据在检查期间已更改。请重新打开 ZIP。",
    ),
    "Exported the confirmed v6 visual bundle ({0} bytes). Existing files were not overwritten.": (
        "Exported the confirmed v6 visual bundle ({0} bytes). Existing files were not overwritten.",
        "已匯出經確認的 v6 視覺套件（{0} 位元組）。沒有覆寫現有檔案。",
        "已匯出經確認的 v6 視覺套件（{0} 位元組）。未覆寫現有檔案。",
        "已导出确认的 v6 视觉软件包（{0} 字节）。未覆盖现有文件。",
    ),
    "Selected output: learning ZIP (.zip). The current ZIP format keeps the trained model and numeric learning rows together; they cannot be separated. Pending or unreviewed Teach rows are excluded and must be reviewed separately.": (
        "Selected output: learning ZIP (.zip). The current ZIP format keeps the trained model and numeric learning rows together; they cannot be separated. Pending or unreviewed Teach rows are excluded and must be reviewed separately.",
        "所選輸出為學習 ZIP（.zip）。目前的 ZIP 格式會一併保存已訓練模型與數值學習資料列，兩者無法分開。待處理或未檢視的示範資料列不會納入，必須另行檢視。",
        "所選輸出為學習 ZIP（.zip）。目前的 ZIP 格式會一併儲存已訓練模型與數值學習資料列，兩者無法分開。待處理或未檢視的示範資料列不會納入，必須另行檢視。",
        "所选输出为学习 ZIP（.zip）。当前 ZIP 格式会一并保存已训练模型与数值学习数据行，二者无法分开。待处理或未检查的示范数据行不会纳入，必须另行检查。",
    ),
    "Known Teach round-status rows: {0} ({1} known interrupted). ZIP versions 1–7 do not store each row's round-completion flag; completion status is unknown after reload.": (
        "Known Teach round-status rows: {0} ({1} known interrupted). ZIP versions 1–7 do not store each row's round-completion flag; completion status is unknown after reload.",
        "已知示範回合狀態的資料列：{0}（其中 {1} 列已知中斷）。ZIP 第 1 至 7 版不儲存每列的回合完成標記，因此重新載入後的完成狀態為未知。",
        "已知示範回合狀態的資料列：{0}（其中 {1} 列已知中斷）。ZIP 第 1 至 7 版不儲存每列的回合完成標記，因此重新載入後的完成狀態為未知。",
        "示范回合状态已知的数据行：{0}（其中 {1} 行已知中断）。ZIP 第 1 至 7 版不保存每行的回合完成标记，因此重新加载后的完成状态为未知。",
    ),
    "Reviewed AI annotations retain their source category in an ordinary learning ZIP, but their local/cloud mode reloads as unknown. Use Learning data > Preview and export comparison set to preserve known modes for comparison; that file does not save a model.": (
        "Reviewed AI annotations retain their source category in an ordinary learning ZIP, but their local/cloud mode reloads as unknown. Use Learning data > Preview and export comparison set to preserve known modes for comparison; that file does not save a model.",
        "一般學習 ZIP 會保留已檢視 AI 標註的來源類別，但重新載入後，本機或雲端模式會顯示為未知。如要保留已知模式供比較，請使用「學習資料 > 預覽並匯出比較資料」。該檔案不會儲存模型。",
        "一般學習 ZIP 會保留已檢視 AI 標註的來源類別，但重新載入後，本機或雲端模式會顯示為未知。若要保留已知模式供比較，請使用「學習資料 > 預覽並匯出比較資料」。該檔案不會儲存模型。",
        "普通学习 ZIP 会保留已检查 AI 标注的来源类别，但重新加载后，本地或云端模式会显示为未知。如需保留已知模式供比较，请使用“学习数据 > 预览并导出比较数据”。该文件不会保存模型。",
    ),
    "A separate operation/review log (.json) is also selected. It may contain timestamps, status, selected rectangle coordinates, model names, and review reasons. Inspect it before sharing; it is not part of the learning ZIP.": (
        "A separate operation/review log (.json) is also selected. It may contain timestamps, status, selected rectangle coordinates, model names, and review reasons. Inspect it before sharing; it is not part of the learning ZIP.",
        "另已選取獨立的操作／審核紀錄（.json）。紀錄可能包含時間戳記、狀態、所選矩形座標、模型名稱及審核理由。分享前請先檢視。該紀錄不屬於學習 ZIP。",
        "另已選取獨立的操作／審核記錄（.json）。記錄可能包含時間戳記、狀態、所選矩形座標、模型名稱及審核理由。分享前請先檢視。該記錄不屬於學習 ZIP。",
        "另已选中独立的操作／审核日志（.json）。日志可能包含时间戳、状态、所选矩形坐标、模型名称及审核理由。共享前请先检查。该日志不属于学习 ZIP。",
    ),
    "Save only the separate local operation/review log (.json)? It may contain timestamps, status, selected rectangle coordinates, model names, and review reasons. Inspect it before sharing.": (
        "Save only the separate local operation/review log (.json)? It may contain timestamps, status, selected rectangle coordinates, model names, and review reasons. Inspect it before sharing.",
        "只儲存獨立的本機操作／審核紀錄（.json）？紀錄可能包含時間戳記、狀態、所選矩形座標、模型名稱及審核理由。分享前請先檢視。",
        "只儲存獨立的本機操作／審核記錄（.json）？記錄可能包含時間戳記、狀態、所選矩形座標、模型名稱及審核理由。分享前請先檢視。",
        "仅保存独立的本地操作／审核日志（.json）？日志可能包含时间戳、状态、所选矩形坐标、模型名称及审核理由。共享前请先检查。",
    ),
    "Destination {0}": (
        "Destination {0}", "目的地：{0}", "目的地：{0}", "目标位置：{0}",
    ),
    "Selected JSON destination: {0} (.json).": (
        "Selected JSON destination: {0} (.json).",
        "所選 JSON 目的地：{0}（.json）。",
        "所選 JSON 目的地：{0}（.json）。",
        "所选 JSON 目标位置：{0}（.json）。",
    ),

    "Labels: {0}": (
        "Labels: {0}",
        "標籤：{0}",
        "標籤：{0}",
        "标签：{0}",
    ),
    "; and {0} more": (
        "; and {0} more",
        "；另有 {0} 項",
        "；另有 {0} 項",
        "；另有 {0} 项",
    ),
    "Action labels: {0}": (
        "Action labels: {0}",
        "動作標籤：{0}",
        "動作標籤：{0}",
        "动作标签：{0}",
    ),
    "Format: v7 · {0} PlayStyle row(s) · {1} temporal row(s) · {2} independent visual project(s) · {3} visual example(s).": (
        "Format: v7 · {0} PlayStyle row(s) · {1} temporal row(s) · {2} independent visual project(s) · {3} visual example(s).",
        "格式：v7 · {0} 列 PlayStyle 資料 · {1} 列時序資料 · {2} 個獨立視覺專案 · {3} 個視覺示範。",
        "格式：v7 · {0} 列 PlayStyle 資料 · {1} 列時序資料 · {2} 個獨立視覺專案 · {3} 個視覺示範。",
        "格式：v7 · {0} 行 PlayStyle 数据 · {1} 行时序数据 · {2} 个独立视觉项目 · {3} 个视觉示例。",
    ),
    ", and {0} more": (
        ", and {0} more",
        "，另有 {0} 項",
        "，另有 {0} 項",
        "，另有 {0} 项",
    ),
    "Visual project {0}: {1} example(s) · {2} label(s) · labels {3} · actions {4} · sources {5}.": (
        "Visual project {0}: {1} example(s) · {2} label(s) · labels {3} · actions {4} · sources {5}.",
        "視覺專案 {0}：{1} 個示範 · {2} 個標籤 · 標籤 {3} · 動作 {4} · 來源 {5}。",
        "視覺專案 {0}：{1} 個示範 · {2} 個標籤 · 標籤 {3} · 動作 {4} · 來源 {5}。",
        "视觉项目 {0}：{1} 个示例 · {2} 个标签 · 标签 {3} · 动作 {4} · 来源 {5}。",
    ),
    "v8 with v7 projects": (
        "v8 with v7 projects",
        "v8（含 v7 專案）",
        "v8（含 v7 專案）",
        "v8（含 v7 项目）",
    ),
    "included": (
        "included",
        "已包含",
        "已包含",
        "已包含",
    ),
    "not recorded": (
        "not recorded",
        "未記錄",
        "未記錄",
        "未记录",
    ),
    "v8 with v6 visual data": (
        "v8 with v6 visual data",
        "v8（含 v6 視覺資料）",
        "v8（含 v6 視覺資料）",
        "v8（含 v6 视觉数据）",
    ),
    "Review validated v{0} learning bundle": (
        "Review validated v{0} learning bundle",
        "檢視已驗證的 v{0} 學習套件",
        "檢視已驗證的 v{0} 學習套件",
        "检查已验证的 v{0} 学习软件包",
    ),
    "Selected output: operation/review log (.json) · {0} status event(s) · {1} review record(s) · {2} bytes.": (
        "Selected output: operation/review log (.json) · {0} status event(s) · {1} review record(s) · {2} bytes.",
        "所選輸出：操作／審核紀錄（.json）· {0} 項狀態事件 · {1} 項審核紀錄 · {2} 位元組。",
        "所選輸出：操作／審核記錄（.json）· {0} 項狀態事件 · {1} 項審核記錄 · {2} 位元組。",
        "所选输出：操作／审核日志（.json）· {0} 个状态事件 · {1} 条审核记录 · {2} 字节。",
    ),
    "This is separate from the learning ZIP and contains only the frozen entries above.": (
        "This is separate from the learning ZIP and contains only the frozen entries above.",
        "此紀錄與學習 ZIP 分開，只包含上述已鎖定的項目。",
        "此記錄與學習 ZIP 分開，只包含上述已固定的項目。",
        "此日志与学习 ZIP 分开，仅包含上述已固定的条目。",
    ),
    "Operation/review log (.json) · SHA-256 {0}": (
        "Operation/review log (.json) · SHA-256 {0}",
        "操作／審核紀錄（.json）· SHA-256 {0}",
        "操作／審核記錄（.json）· SHA-256 {0}",
        "操作／审核日志（.json）· SHA-256 {0}",
    ),
    "Internal chronological holdout: {0} train / {1} test, {2} unknown; MAE {3}/10000.": (
        "Internal chronological holdout: {0} train / {1} test, {2} unknown; MAE {3}/10000.",
        "內部依時間保留的評估：{0} 筆訓練資料／{1} 筆測試資料，{2} 筆未知；MAE {3}/10000。",
        "內部依時間保留的評估：{0} 筆訓練資料／{1} 筆測試資料，{2} 筆未知；MAE {3}/10000。",
        "内部按时间留出的评估：{0} 条训练数据／{1} 条测试数据，{2} 条未知；MAE {3}/10000。",
    ),
    "Internal chronological PlayStyle holdout unavailable: {0}.": (
        "Internal chronological PlayStyle holdout unavailable: {0}.",
        "未能提供 PlayStyle 內部依時間保留的評估：{0}。",
        "無法提供 PlayStyle 內部依時間保留的評估：{0}。",
        "无法提供 PlayStyle 内部按时间留出的评估：{0}。",
    ),
    "not included": (
        "not included",
        "未包含",
        "未包含",
        "未包含",
    ),
    "v7 multi-project": (
        "v7 multi-project",
        "v7 多專案",
        "v7 多專案",
        "v7 多项目",
    ),

    # Numeric selection preview. Insert source data only after translating these templates.
    "Export {0} of {1} numeric examples as a separate PlayStyle copy.": (
        "Export {0} of {1} numeric examples as a separate PlayStyle copy.",
        "將 {1} 個數值示範資料中的 {0} 個匯出為獨立的 PlayStyle 副本。",
        "將 {1} 個數值示範資料中的 {0} 個匯出為獨立的 PlayStyle 副本。",
        "将 {1} 个数值示例数据中的 {0} 个导出为独立的 PlayStyle 副本。",
    ),
    "Sources {0}.": (
        "Sources {0}.",
        "來源：{0}。",
        "來源：{0}。",
        "来源：{0}。",
    ),
    "The active model and strategy stay unchanged. No Temporal model, visual projects, logs or unselected rows are included.": (
        "The active model and strategy stay unchanged. No Temporal model, visual projects, logs or unselected rows are included.",
        "現用模型及策略維持不變。不包含 Temporal 模型、視覺專案、紀錄或未選取的資料列。",
        "現用模型及策略維持不變。不包含 Temporal 模型、視覺專案、記錄或未選取的資料列。",
        "当前模型及策略保持不变。不包含 Temporal 模型、视觉项目、日志或未选中的数据行。",
    ),
    "This selection may contain part of a round. Round status and AI mode are not stored in this ZIP.": (
        "This selection may contain part of a round. Round status and AI mode are not stored in this ZIP.",
        "所選資料可能只包含回合的一部分。此 ZIP 不儲存回合狀態或 AI 模式。",
        "所選資料可能只包含回合的一部分。此 ZIP 不儲存回合狀態或 AI 模式。",
        "所选数据可能仅包含回合的一部分。此 ZIP 不保存回合状态或 AI 模式。",
    ),
    "Status describes the original round, which may be only partly selected.": (
        "Status describes the original round, which may be only partly selected.",
        "狀態描述原本的回合，所選資料可能只涵蓋其中一部分。",
        "狀態描述原本的回合，所選資料可能只涵蓋其中一部分。",
        "状态描述原始回合，所选数据可能仅覆盖其中一部分。",
    ),
    "Non-AI round status among {0} selected rows: completed {1}, interrupted {2}, not recorded {3}.": (
        "Non-AI round status among {0} selected rows: completed {1}, interrupted {2}, not recorded {3}.",
        "{0} 列所選資料中的非 AI 回合狀態：已完成 {1}，已中斷 {2}，未記錄 {3}。",
        "{0} 列所選資料中的非 AI 回合狀態：已完成 {1}，已中斷 {2}，未記錄 {3}。",
        "{0} 行所选数据中的非 AI 回合状态：已完成 {1}，已中断 {2}，未记录 {3}。",
    ),
    "Reviewed AI among {0} selected rows: local {1}, cloud {2}, not recorded {3}.": (
        "Reviewed AI among {0} selected rows: local {1}, cloud {2}, not recorded {3}.",
        "{0} 列所選資料中已檢視的 AI 資料：本機 {1}，雲端 {2}，未記錄 {3}。",
        "{0} 列所選資料中已檢視的 AI 資料：本機 {1}，雲端 {2}，未記錄 {3}。",
        "{0} 行所选数据中已检查的 AI 数据：本地 {1}，云端 {2}，未记录 {3}。",
    ),
    "Relative time runs from 0 to {0} seconds. This does not establish a complete selected round.": (
        "Relative time runs from 0 to {0} seconds. This does not establish a complete selected round.",
        "相對時間範圍為 0 至 {0} 秒。這無法證明所選資料涵蓋完整回合。",
        "相對時間範圍為 0 至 {0} 秒。這無法證明所選資料涵蓋完整回合。",
        "相对时间范围为 0 至 {0} 秒。这无法证明所选数据涵盖完整回合。",
    ),
    "First selected position prediction after reload {0} ({1}). The copy matched before saving.": (
        "First selected position prediction after reload {0} ({1}). The copy matched before saving.",
        "重新載入後，第一個所選位置的預測為 {0}（{1}）。副本在儲存前已核對相符。",
        "重新載入後，第一個所選位置的預測為 {0}（{1}）。副本在儲存前已核對相符。",
        "重新加载后，第一个所选位置的预测为 {0}（{1}）。副本在保存前已核对一致。",
    ),
    "ZIP v{0} · {1} bytes": (
        "ZIP v{0} · {1} bytes",
        "ZIP v{0} · {1} 位元組",
        "ZIP v{0} · {1} 位元組",
        "ZIP v{0} · {1} 字节",
    ),
    "ZIP v{0} · {1} bytes · SHA-256 {2}": (
        "ZIP v{0} · {1} bytes · SHA-256 {2}",
        "ZIP v{0} · {1} 位元組 · SHA-256 {2}",
        "ZIP v{0} · {1} 位元組 · SHA-256 {2}",
        "ZIP v{0} · {1} 字节 · SHA-256 {2}",
    ),
    "ZIP entries": (
        "ZIP entries",
        "ZIP 封存項目",
        "ZIP 封存項目",
        "ZIP 压缩包条目",
    ),
    "{0} · {1} bytes · SHA-256 {2}": (
        "{0} · {1} bytes · SHA-256 {2}",
        "{0} · {1} 位元組 · SHA-256 {2}",
        "{0} · {1} 位元組 · SHA-256 {2}",
        "{0} · {1} 字节 · SHA-256 {2}",
    ),
}

# OpenAI-Codex
