"""Display text for workspace imports and exports. OpenAI-Codex_SourceCode04."""

from . import display_language


_LANGUAGE_INDEX = {"en-GB": 0, "zh-HK": 1, "zh-TW": 2, "zh-CN": 3}

_MESSAGES: dict[str, tuple[str, str, str, str]] = {
    # OpenAI-Codex_SourceCode04: fixed text for reviewing and committing workspace exports.
    "Export learning data": (
        "Export learning data",
        "匯出學習資料",
        "匯出學習資料",
        "导出学习数据",
    ),
    "Checking items to export…": (
        "Checking items to export…",
        "正在核對要匯出的項目…",
        "正在檢查要匯出的項目…",
        "正在检查要导出的项目…",
    ),
    "Review the copies before exporting.": (
        "Review the copies before exporting.",
        "請在匯出前覆核要複製的項目。",
        "請在匯出前確認要複製的項目。",
        "请在导出前确认要复制的项目。",
    ),
    "Only saved versions on disk are exported.": (
        "Only saved versions on disk are exported.",
        "只會匯出已儲存到磁碟的版本。",
        "只會匯出磁碟上已儲存的版本。",
        "只会导出磁盘上已保存的版本。",
    ),
    "This selection contains unsaved changes. Your drafts will stay open and will not be exported.": (
        "This selection contains unsaved changes. Your drafts will stay open and will not be exported.",
        "所選項目有未儲存的變更。草稿會保持開啟，不會匯出。",
        "所選項目含有未儲存的變更。草稿會保持開啟，不會匯出。",
        "所选项目包含未保存的更改。草稿将保持打开，不会导出。",
    ),
    "A workspace transfer is already in progress.": (
        "A workspace transfer is already in progress.",
        "工作區已有檔案傳輸正在進行。",
        "工作區已有檔案傳輸作業正在進行。",
        "工作区已有文件传输操作正在进行。",
    ),
    "Workspace exports must start on the main thread.": (
        "Workspace exports must start on the main thread.",
        "工作區匯出須由主執行緒啟動。",
        "工作區匯出必須從主執行緒啟動。",
        "工作区导出必须从主线程启动。",
    ),
    "The export worker could not start.": (
        "The export worker could not start.",
        "未能啟動匯出背景工作。",
        "無法啟動匯出背景作業。",
        "无法启动导出后台任务。",
    ),
    "The export destination or view changed. Start the export again.": (
        "The export destination or view changed. Start the export again.",
        "匯出目的地或檢視畫面已變更。請重新開始匯出。",
        "匯出目的地或檢視已變更。請重新匯出。",
        "导出目标位置或视图已更改。请重新导出。",
    ),
    "No valid items are available to export.": (
        "No valid items are available to export.",
        "沒有可匯出的有效項目。",
        "沒有可匯出的有效項目。",
        "没有可导出的有效项目。",
    ),
    "The export result could not be verified. Check the destination before exporting again.": (
        "The export result could not be verified. Check the destination before exporting again.",
        "無法核實匯出結果。再次匯出前，請先檢查目的地。",
        "無法驗證匯出結果。再次匯出前，請先檢查目的地。",
        "无法验证导出结果。再次导出前，请先检查目标位置。",
    ),
    "Export copies are saved. Review history and check the destination.": (
        "Export copies are saved. Review history and check the destination.",
        "匯出副本已儲存。請查看記錄並檢查目的地。",
        "匯出副本已儲存。請檢查紀錄與目的地。",
        "导出副本已保存。请检查记录和目标位置。",
    ),
    "Import learning data": (
        "Import learning data",
        "匯入學習資料",
        "匯入學習資料",
        "导入学习数据",
    ),
    "Checking items to import…": (
        "Checking items to import…",
        "正在核對要匯入的項目…",
        "正在檢查要匯入的項目…",
        "正在检查要导入的项目…",
    ),
    "Review the copies before importing.": (
        "Review the copies before importing.",
        "請先覆核要複製的項目。",
        "請先確認要複製的項目。",
        "请先确认要复制的项目。",
    ),
    "Copy items": (
        "Copy items",
        "複製項目",
        "複製項目",
        "复制项目",
    ),
    "Copying reviewed items…": (
        "Copying reviewed items…",
        "正在複製已覆核的項目…",
        "正在複製已確認的項目…",
        "正在复制已确认的项目…",
    ),
    "Refreshing the workspace…": (
        "Refreshing the workspace…",
        "正在重新整理工作區…",
        "正在重新整理工作區…",
        "正在刷新工作区…",
    ),
    "Destination: {0}": (
        "Destination: {0}",
        "目的地：{0}",
        "目的地：{0}",
        "目标位置：{0}",
    ),
    "Items: {0} · Files: {1} · Bytes: {2}": (
        "Items: {0} · Files: {1} · Bytes: {2}",
        "項目：{0} · 檔案：{1} · 位元組：{2}",
        "項目：{0} · 檔案：{1} · 位元組：{2}",
        "项目：{0} · 文件：{1} · 字节：{2}",
    ),
    "Sources stay in place. Existing items will not be overwritten.": (
        "Sources stay in place. Existing items will not be overwritten.",
        "來源會留在原處，現有項目不會被覆蓋。",
        "來源會保留在原處，現有項目不會被覆寫。",
        "来源将保留在原处，现有项目不会被覆盖。",
    ),
    "Source: {0}\nCopy to: {1}": (
        "Source: {0}\nCopy to: {1}",
        "來源：{0}\n複製至：{1}",
        "來源：{0}\n複製到：{1}",
        "来源：{0}\n复制到：{1}",
    ),
    "A workspace import is already in progress.": (
        "A workspace import is already in progress.",
        "工作區已有匯入作業正在進行。",
        "工作區已有匯入作業正在進行。",
        "工作区已有导入操作正在进行。",
    ),
    # OpenAI-Codex_SourceCode02
    "The import worker could not start.": (
        "The import worker could not start.",
        "未能啟動匯入背景工作。",
        "無法啟動匯入背景作業。",
        "无法启动导入后台任务。",
    ),
    "Workspace imports must start on the main thread.": (
        "Workspace imports must start on the main thread.",
        "工作區匯入須由主執行緒啟動。",
        "工作區匯入必須從主執行緒啟動。",
        "工作区导入必须从主线程启动。",
    ),
    "The import destination or view changed. Start the import again.": (
        "The import destination or view changed. Start the import again.",
        "匯入目的地或檢視畫面已變更。請重新開始匯入。",
        "匯入目的地或檢視已變更。請重新匯入。",
        "导入目标位置或视图已更改。请重新导入。",
    ),
    "No valid items are available to import.": (
        "No valid items are available to import.",
        "沒有可匯入的有效項目。",
        "沒有可匯入的有效項目。",
        "没有可导入的有效项目。",
    ),
    "The import result could not be verified. Check the destination before importing again.": (
        "The import result could not be verified. Check the destination before importing again.",
        "無法核實匯入結果。再次匯入前，請先檢查目的地。",
        "無法驗證匯入結果。再次匯入前，請先檢查目的地。",
        "无法验证导入结果。再次导入前，请先检查目标位置。",
    ),
    "Import copies are saved. Review history and refresh the workspace.": (
        "Import copies are saved. Review history and refresh the workspace.",
        "匯入副本已儲存。請查看記錄並重新整理工作區。",
        "匯入副本已儲存。請檢查紀錄並重新整理工作區。",
        "导入副本已保存。请检查记录并刷新工作区。",
    ),
    "The workspace view changed during import.": (
        "The workspace view changed during import.",
        "匯入期間，工作區的檢視畫面已變更。",
        "匯入期間，工作區檢視已變更。",
        "导入期间，工作区视图已更改。",
    ),
    "Imported {0} item(s). Copies are saved. Review Steps and refresh the workspace.": (
        "Imported {0} item(s). Copies are saved. Review Steps and refresh the workspace.",
        "已匯入 {0} 個項目，副本已儲存。請查看步驟記錄並重新整理工作區。",
        "已匯入 {0} 個項目，副本已儲存。請檢查步驟紀錄並重新整理工作區。",
        "已导入 {0} 个项目，副本已保存。请检查步骤记录并刷新工作区。",
    ),
    "Import cancelled; sources and workspace files were unchanged.": (
        "Import cancelled; sources and workspace files were unchanged.",
        "已取消匯入，來源和工作區檔案均沒有改動。",
        "已取消匯入，來源與工作區檔案均未變更。",
        "已取消导入，来源和工作区文件均未更改。",
    ),
    "Imported {0} item(s) into {1}; sources remain in place.": (
        "Imported {0} item(s) into {1}; sources remain in place.",
        "已將 {0} 個項目匯入至 {1}，來源仍留在原處。",
        "已將 {0} 個項目匯入至 {1}，來源仍保留在原處。",
        "已将 {0} 个项目导入 {1}，来源仍保留在原处。",
    ),
    "Another learning import is in progress. Wait for it to finish.": (
        "Another learning import is in progress. Wait for it to finish.",
        "另一項學習資料匯入正在進行。請等候完成。",
        "另一項學習資料匯入正在進行。請等候匯入完成。",
        "另一项学习数据导入正在进行。请等待导入完成。",
    ),
    "The selected game folder is no longer connected": (
        "The selected game folder is no longer connected",
        "所選遊戲資料夾已中斷連接",
        "所選遊戲資料夾已中斷連線",
        "所选游戏文件夹已断开连接",
    ),
    "The selected import destination changed.": (
        "The selected import destination changed.",
        "所選的匯入目的地已變更。",
        "所選的匯入目的地已變更。",
        "所选的导入目标位置已更改。",
    ),
    "The import preview changed. Review the current items again.": (
        "The import preview changed. Review the current items again.",
        "匯入預覽已變更。請重新覆核目前的項目。",
        "匯入預覽已變更。請重新確認目前的項目。",
        "导入预览已更改。请重新确认当前项目。",
    ),
    ("Transfers from or containing another open game folder are blocked. "
     "Choose a file outside all other open games or close that game first."): (
        "Transfers from or containing another open game folder are blocked. "
        "Choose a file outside all other open games or close that game first.",
        "不可從其他已開啟的遊戲資料夾匯入，也不可匯入包含該資料夾的項目。請選擇所有其他已開啟遊戲資料夾以外的檔案，或先關閉該遊戲。",
        "無法從其他已開啟的遊戲資料夾匯入，也無法匯入包含該資料夾的項目。請選擇位於其他所有已開啟遊戲資料夾之外的檔案，或先關閉該遊戲。",
        "无法从其他已打开的游戏文件夹导入，也无法导入包含该文件夹的项目。请选择其他所有已打开的游戏文件夹之外的文件，或先关闭该游戏。",
    ),
    "Import could not be completed. {0}": (
        "Import could not be completed. {0}",
        "未能完成匯入。{0}",
        "無法完成匯入。{0}",
        "无法完成导入。{0}",
    ),
    "Import copies into the selected workspace": (
        "Import copies into the selected workspace",
        "將副本匯入所選工作區",
        "將副本匯入所選工作區",
        "将副本导入所选工作区",
    ),
    "Learning data and package files": (
        "Learning data and package files",
        "學習資料及套件檔案",
        "學習資料與套件檔案",
        "学习数据和数据包文件",
    ),
}


def text(key: str, *args: object) -> str:
    """Translate an exact app key and insert arguments once as literal text."""
    code = display_language.current()
    translations = _MESSAGES.get(key)
    if translations is None:
        # Permit registered shared labels without matching against dynamic text.
        if key not in display_language.MESSAGES:
            return key
        template = display_language.text(key, code)
    else:
        index = _LANGUAGE_INDEX.get(code)
        template = key if index is None else translations[index]
    return template.format(*args) if args else template
