"""Local video review controller. Capture and storage are supplied by the host.

OpenAI-Codex_SourceCode02_Registry58
OpenAI-Codex_VideoBatchSession
OpenAI-Codex_VideoBatchSession_Proof
OpenAI-Codex_RecoveryServiceV
OpenAI-Codex_EvidenceServiceW
OpenAI-Codex_MomentServiceX
OpenAI-Codex_WindowProofX
OpenAI-Codex_InventoryServiceY
OpenAI-Codex_PostRemoveExportAA
OpenAI-Codex_CatalogNamesAE
OpenAI-Codex_StorageRowsAI
"""
# OpenAI-Codex_RecheckServiceAH
# OpenAI-Codex_UnlinkedInventoryAI
# OpenAI-Codex_EvidenceTimingAZ
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import re
import unicodedata
from time import monotonic
from uuid import uuid4

from shadowplayer_worker.workspace.video_storage_io import StorageError
from shadowplayer_worker.app.native_video_storage import NativeVideoStorage
from shadowplayer_worker.app.native_video_moments import align_input, annotation_window, available_moments
from shadowplayer_worker.app.native_video_review import (
    effective_link, review_projection, selected_evidence, visible_proposals,
)
from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame, VideoModel
from shadowplayer_worker.workspace.video_registry import VideoUseLeases
from shadowplayer_worker.workspace.game_bindings import BindingLibrary
from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
from shadowplayer_worker.workspace.video_evidence import (
    AuthorizedScope, Evidence, EvidenceBook, InputLink, Proposal, valid_link_id,
)

_GAME = re.compile(r"[0-9a-f]{32}\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}\Z")
_TIME = re.compile(r"(?:(\d{1,6}):([0-5]\d):([0-5]\d)(?:\.(\d{1,3}))?|(\d{1,12}))\Z", re.ASCII)
_LIMIT = 8 * 1024 * 1024
_EDITS = frozenset(("video_path", "clip_start", "clip_end", "region_left", "region_top",
                    "region_right", "region_bottom", "mask_left", "mask_top", "mask_right",
                    "mask_bottom", "annotation_time", "annotation_input_time", "annotation_label", "annotation_value",
                    "configuration_name", "configuration_value", "catalog_query", "sync_source_clip",
                    "sync_target_clip", "sync_source_time", "sync_target_time", "transfer_path"))
_LANG = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
_REVIEW_WORDS = {
    "trust": ("Trust the human reviews in this exact file only after checking its SHA-256. A checksum does not establish reviewer identity.",
              "Trust the human reviews in this exact file only after checking its SHA-256. A checksum does not establish reviewer identity.",
              "核對 SHA-256 後才明確信任此檔的人工審閱。校驗值無法證明審閱者身分。",
              "核對 SHA-256 後才明確信任此檔案的人工檢視。校驗值無法證明檢視者身分。",
              "核对 SHA-256 后才明确信任此文件的人工审阅。校验值无法证明审阅者身份。"),
    "game": ("Game", "Game", "遊戲", "遊戲", "游戏"),
    "clip": ("Clip", "Clip", "片段", "片段", "片段"),
    "source": ("Source path", "Source path", "來源路徑", "來源路徑", "来源路径"),
    "file": ("File path", "File path", "檔案路徑", "檔案路徑", "文件路径"),
    "start": ("Start (ms)", "Start (ms)", "開始（毫秒）", "開始（毫秒）", "开始（毫秒）"),
    "end": ("End (ms)", "End (ms)", "結束（毫秒）", "結束（毫秒）", "结束（毫秒）"),
    "region": ("Region (left, top, right, bottom)", "Region (left, top, right, bottom)",
               "區域（左、上、右、下）", "區域（左、上、右、下）", "区域（左、上、右、下）"),
    "masks": ("Masks (left, top, right, bottom)", "Masks (left, top, right, bottom)",
              "遮罩（左、上、右、下）", "遮罩（左、上、右、下）", "遮罩（左、上、右、下）"),
    "none": ("None", "None", "無", "無", "无"),
    "operation": ("Operation", "Operation", "操作", "操作", "操作"),
    "unlink": ("Unlink reference", "Unlink reference", "解除參照", "解除參照", "解除引用"),
    "clear-cache": ("Clear cache", "Clear cache", "清除快取", "清除快取", "清除缓存"),
}
_WORDS = {
    "clip": ("Clip", "Clip", "片段", "片段", "片段"),
    "mask": ("Mask", "Mask", "遮罩", "遮罩", "遮罩"),
    "authorized": ("Authorized", "Authorised", "已授權", "已授權", "已授权"),
    "not_authorized": ("Not authorized", "Not authorised", "尚未授權", "尚未授權", "尚未授权"),
    "pending": ("Pending review", "Pending review", "待審閱", "待檢視", "待审阅"),
    "confirm": ("Confirmed", "Confirmed", "已確認", "已確認", "已确认"),
    "correct": ("Corrected", "Corrected", "已修正", "已修正", "已修正"),
    "reject": ("Rejected", "Rejected", "已拒絕", "已拒絕", "已拒绝"),
}
_MESSAGES = {
    "ready": ("Review local video evidence.", "Review local video evidence.", "檢視本機影片證據。", "檢視本機影片證據。", "查看本地视频证据。"),
    "invalid": ("The request or evidence could not be verified.", "The request or evidence could not be verified.", "無法核實要求或證據。", "無法核實要求或證據。", "无法核实请求或证据。"),
    "confirm": ("Confirm the displayed operation before continuing.", "Confirm the displayed operation before continuing.", "繼續前請確認所顯示的操作。", "繼續前請確認顯示的操作。", "继续前请确认所显示的操作。"),
    "saved": ("Changes saved.", "Changes saved.", "已儲存變更。", "已儲存變更。", "已保存更改。"),
    "cancelled": ("Analysis cancelled. No partial samples were saved.", "Analysis cancelled. No partial samples were saved.", "已取消分析，未儲存部分樣本。", "已取消分析，未儲存部分樣本。", "已取消分析，未保存部分样本。"),
    "running": ("Analysis is in progress.", "Analysis is in progress.", "正在分析。", "正在分析。", "正在分析。"),
    "paused": ("Analysis is paused.", "Analysis is paused.", "分析已暫停。", "分析已暫停。", "分析已暂停。"),
    "expired": ("Analysis expired. Start a new authorized analysis.", "Analysis expired. Start a new authorised analysis.", "分析已逾時，請重新授權分析。", "分析已逾時，請重新授權分析。", "分析已超时，请重新授权分析。"),
    # OpenAI-Codex_SyncPreflightAM: This message requires a verified pre-write expiry.
    "sync_expired": (
        "The time mapping selection expired. No changes were saved. Select the mapping again and review it.",
        "The time mapping selection expired. No changes were saved. Select the mapping again and review it.",
        "時間對映的選取已逾時，未儲存變更。請重新選取並檢查。",
        "時間對映的選取已逾時，未儲存變更。請重新選取並檢查。",
        "时间映射的选择已超时，未保存更改。请重新选择并检查。"),
    "changed": ("The workspace changed. Review the operation again.", "The workspace changed. Review the operation again.", "工作區已變更，請重新檢視操作。", "工作區已變更，請重新檢視操作。", "工作区已更改，请重新查看操作。"),
    "capacity": ("Video review capacity is full (256 features). Existing reviews were kept.", "Video review capacity is full (256 features). Existing reviews were kept.", "影片審閱容量已滿（256 項特徵），現有審閱已保留。", "影片檢視容量已滿（256 項特徵），現有檢視已保留。", "视频审阅容量已满（256 项特征），现有审阅已保留。"),
    "analyzed": ("Processed {processed} frames; retained {retained} representative frames.", "Processed {processed} frames; retained {retained} representative frames.", "已處理 {processed} 幀，保留 {retained} 個代表幀。", "已處理 {processed} 幀，保留 {retained} 個代表幀。", "已处理 {processed} 帧，保留 {retained} 个代表帧。"),
    "storage": ("Storage management requires separate confirmation.", "Storage management requires separate confirmation.", "儲存管理需要另行確認。", "儲存管理需要另行確認。", "存储管理需要另行确认。"),
}

# OpenAI-Codex_SourceCode02_Registry58: labels for the exact storage challenge.
_STORAGE_WORDS = {
    "delete_source": ("Delete original", "Delete original", "刪除原片", "刪除原始影片", "删除原始视频"),
    "unlink_reference": ("Unlink reference", "Unlink reference", "解除參照", "解除參照", "解除引用"),
    "clear_cache": ("Clear in-memory cache", "Clear in-memory cache", "清除記憶體快取", "清除記憶體快取", "清除内存缓存"),
    "clear_cache_effect": (
        "This only clears session memory. It does not free disk space or delete the original video.",
        "This only clears session memory. It does not free disk space or delete the original video.",
        "此操作只清除工作階段記憶體，不會釋放磁碟空間或刪除原片。",
        "此操作只清除工作階段記憶體，不會釋放磁碟空間或刪除原始影片。",
        "此操作只清除会话内存，不会释放磁盘空间或删除原始视频。"),
    "recovery": ("Restore pending operation", "Restore pending operation", "還原未完成操作", "還原未完成操作", "恢复未完成操作"),
    "bytes": ("Bytes", "Bytes", "位元組", "位元組", "字节"),
    "references": ("References", "References", "參照數", "參照數", "引用数"),
    "unknown": ("Unknown", "Unknown", "未知", "未知", "未知"),
    "stage": ("Confirmation stage", "Confirmation stage", "確認階段", "確認階段", "确认阶段"),
    "staging": ("Staging path", "Staging path", "暫存路徑", "暫存路徑", "暂存路径"),
    "prepared": ("Prepared", "Prepared", "已準備", "已準備", "已准备"),
    "staged": ("Staged", "Staged", "已暫存", "已暫存", "已暂存"),
    "recovery_effect": (
        "This may cancel a prepared operation or restore a staged original. No file will be deleted.",
        "This may cancel a prepared operation or restore a staged original. No file will be deleted.",
        "這可能會取消已準備的操作或還原已暫存的原片，不會刪除檔案。",
        "這可能會取消已準備的操作或還原已暫存的原始影片，不會刪除檔案。",
        "这可能会取消已准备的操作或恢复已暂存的原始视频，不会删除文件。"),
    "manual": (
        "Keep the original, staging file and workspace. Inspect them manually before any further action.",
        "Keep the original, staging file and workspace. Inspect them manually before any further action.",
        "請保留原片、暫存檔及工作區，進一步操作前請先手動核對。",
        "請保留原始影片、暫存檔案及工作區，進一步操作前請先手動核對。",
        "请保留原始视频、暂存文件和工作区，进一步操作前请先手动核对。"),
}
# OpenAI-Codex_AnnotationUniqueAX: Report an exact duplicate without writing a review.
_MESSAGES["annotation_exists"] = (
    "This annotation already exists. Select it to make a correction.",
    "This annotation already exists. Select it to make a correction.",
    "已有相同標註。請選取該筆標註再改正。",
    "已有相同標註。請選取該筆標註再更正。",
    "已有相同标注。请选择该条标注再更正。",
)

_MESSAGES["export_uncertain"] = (
    "The export could not be verified. Check the destination before trying again.",
    "The export could not be verified. Check the destination before trying again.",
    "無法核實匯出結果。再次嘗試前請先檢查目的檔。",
    "無法核實匯出結果。再次嘗試前請先檢查目的檔案。",
    "无法核实导出结果。再次尝试前请先检查目标文件。",
)
# OpenAI-Codex_RecoveryNoticeAS: An ambiguous removal never establishes a retained stage.
_MESSAGES["recovery_required"] = (
    "Recovery could not be verified. Keep the original, staged file and workspace for manual inspection.",
    "Recovery could not be verified. Keep the original, staged file and workspace for manual inspection.",
    "無法核實復原。請保留原檔、暫存檔及工作區以供人工檢查。",
    "無法核實復原。請保留原始檔案、暫存檔案及工作區以供人工檢查。",
    "无法核实恢复。请保留原文件、暂存文件和工作区以供人工检查。",
)
_MESSAGES["save_uncertain"] = (
    "The write could not be verified. Keep the workspace and any original or staging files. Check them before trying again.",
    "The write could not be verified. Keep the workspace and any original or staging files. Check them before trying again.",
    "無法核實寫入結果。請保留工作區及原始或暫存檔案，檢查後再操作。",
    "無法核實寫入結果。請保留工作區及原始或暫存檔案，檢查後再操作。",
    "无法核实写入结果。请保留工作区及原始或临时文件，检查后再操作。",
)

_MESSAGES["busy"] = ("The decoder is still using this source. Wait for it to stop.",
                     "The decoder is still using this source. Wait for it to stop.",
                     "解碼器仍在使用此來源，請等候停止。", "解碼器仍在使用此來源，請等候停止。",
                     "解码器仍在使用此来源，请等待停止。")
_MESSAGES["source_required"] = (
    "Relink the verified source or analyse it again before reviewing local evidence.",
    "Relink the verified source or analyse it again before reviewing local evidence.",
    "審閱本機證據前，請重新連結並核實來源，或重新分析。",
    "檢視本機證據前，請重新連結並核實來源，或重新分析。",
    "审阅本地证据前，请重新关联并核实来源，或重新分析。",
)

_MESSAGES["reference_checked"] = (
    "File reference checked. No source permission was granted.",
    "File reference checked. No source permission was granted.",
    "已核對檔案參照，未授予來源權限。", "已核對檔案參照，未授予來源權限。", "已核对文件引用，未授予来源权限。",
)
_MESSAGES["inventory_export"] = (
    "References are checked. Export under a new name, then review the independent result.",
    "References are checked. Export under a new name, then review the independent result.",
    "參照已核對。請以新名稱匯出，再審閱獨立成果。",
    "參照已核對。請以新名稱匯出，再檢視獨立成果。",
    "引用已核对。请以新名称导出，再审阅独立成果。",
)

_MESSAGES["stopping"] = ("Waiting for the decoder to stop.", "Waiting for the decoder to stop.",
                         "正在等候解碼器停止。", "正在等候解碼器停止。", "正在等待解码器停止。")
_MESSAGES["export_portable"] = (
    "Portable export saved and read back. No verifiable source binding is available. Reload this file to review it. This export grants no deletion permission.",
    "Portable export saved and read back. No verifiable source binding is available. Reload this file to review it. This export grants no deletion permission.",
    "可攜成果已匯出並讀回。沒有可核實的來源綁定。可重載此檔以審閱；本次匯出不授予刪除權限。",
    "可攜成果已匯出並讀回。沒有可核實的來源綁定。可重新載入此檔案以檢視；本次匯出不授予刪除權限。",
    "可携成果已导出并读回。没有可核实的来源绑定。可重新加载此文件以审阅；本次导出不授予删除权限。",
)
_MESSAGES["export_unbound"] = (
    "Export saved and read back. Independent source binding could not be verified. Keep the export and inspect the source before managing it.",
    "Export saved and read back. Independent source binding could not be verified. Keep the export and inspect the source before managing it.",
    "成果已匯出並讀回，但無法核實獨立來源綁定。請保留匯出檔，管理來源前先檢查來源。",
    "成果已匯出並讀回，但無法核實獨立來源綁定。請保留匯出檔案，管理來源前先檢查來源。",
    "成果已导出并读回，但无法核实独立来源绑定。请保留导出文件，管理来源前先检查来源。",
)
_MESSAGES["unbound"] = (
    "Changes were saved, but storage could not be verified. Relink the source before managing it.",
    "Changes were saved, but storage could not be verified. Relink the source before managing it.",
    "變更已儲存，但無法核實儲存來源。管理前請重新連結來源。",
    "變更已儲存，但無法核實儲存來源。管理前請重新連結來源。",
    "更改已保存，但无法核实存储来源。管理前请重新关联来源。",
)


class _AnnotationExists(ValueError):
    """An independently verified, exact annotation already exists."""


def _need(condition, code="invalid"):
    if not condition:
        raise ValueError(code)


def _id(value):
    _need(type(value) is str and _ID.fullmatch(value))
    return value


def _game(value):
    _need(type(value) is str and _GAME.fullmatch(value))
    return value


def _sha(value):
    _need(type(value) is str and _SHA.fullmatch(value))
    return value


def _number(value, maximum=(1 << 63) - 1):
    _need(type(value) is int and 0 <= value <= maximum)
    return value


def _text(value, limit=4096):
    _need(type(value) is str and len(value) <= limit and "\x00" not in value)
    value.encode("utf-8", "strict")
    return value


def _display_path(value):
    # Keep paths verbatim while rejecting characters that can forge preview lines.
    _text(value)
    _need(not any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in value))
    return value


def _fields(value, fields):
    _need(type(value) is dict and set(value) == set(fields.split()))
    return value


def _rect(value):
    _need(type(value) in (list, tuple) and len(value) == 4)
    x, y, w, h = (_number(v, 65535) for v in value)
    _need(w > 0 and h > 0 and x + w <= 65535 and y + h <= 65535)
    return [x, y, w, h]


def _edges(edits, prefix):
    values = []
    for side in ("left", "top", "right", "bottom"):
        value = edits.get(prefix + "_" + side, "")
        _need(type(value) is str and value.isascii() and value.isdecimal() and len(value) <= 5)
        values.append(int(value))
    x, y, right, bottom = values
    return _rect((x, y, right - x, bottom - y))


def _time(value):
    match = _TIME.fullmatch(_text(value, 32))
    _need(match is not None)
    h, m, s, fraction, ms = match.groups()
    return _number(int(ms) if ms is not None else
                   ((int(h) * 60 + int(m)) * 60 + int(s)) * 1000 + int((fraction or "").ljust(3, "0")))


def _media_range(start, end):
    # Open only the same bounded intervals accepted by the native decoder.
    _number(start, 3_600_000)
    _number(end, 3_600_000)
    _need(start < end and end - start <= 120_000)


def _storage_number(value, *, positive=False):
    # Match the canonical unsigned decimal range accepted by the desktop.
    return type(value) is int and (1 if positive else 0) <= value <= (1 << 64) - 1


def _storage_inventory(info, clips, selected):
    """Project only a complete, internally consistent metadata inventory."""
    if (type(info) is not dict or type(info.get("reference_pending")) is not int
            or info["reference_pending"] != 0 or info.get("manual_recovery_required") is not False
            or type(info.get("recoveries")) is not list or info["recoveries"]
            or type(clips) is not list or len(clips) > 256 or type(selected) is not int
            or not 0 <= selected < len(clips)):
        return None
    inventory = info.get("clip_inventory")
    if (type(inventory) is not dict or type(clips[selected]) is not dict
            or info.get("path") != clips[selected].get("path")):
        return None
    expected, ids = {}, set()
    for clip in clips:
        if type(clip) is not dict:
            return None
        clip_id, path, digest = clip.get("id"), clip.get("path"), clip.get("sha256")
        if (type(clip_id) is not str or not _GAME.fullmatch(clip_id) or clip_id in ids
                or type(path) is not str or len(path) > 4096):
            return None
        ids.add(clip_id)
        if type(digest) is not str or not _SHA.fullmatch(digest):
            return None
        if not path:
            continue
        try:
            _display_path(path)
        except (ValueError, UnicodeError):
            return None
        expected[clip_id] = (path, digest)
    if set(inventory) != set(expected):
        return None
    by_path = {}
    for clip_id, (path, digest) in expected.items():
        row = inventory[clip_id]
        if (type(row) is not dict or set(row) != {"path", "sha256", "bytes", "shared_references"}
                or row["path"] != path or row["sha256"] != digest
                or not _storage_number(row["bytes"])
                or not _storage_number(row["shared_references"], positive=True)):
            return None
        # A repeated exact path must describe the same verified file.
        metadata = (digest, row["bytes"], row["shared_references"])
        if path in by_path and by_path[path] != metadata:
            return None
        by_path[path] = metadata
    selected_row = inventory.get(clips[selected]["id"])
    if selected_row is None:
        # An explicitly unlinked selection has no inventory row or source authority.
        if (clips[selected]["path"] != "" or info.get("bound") is not False
                or info.get("result_ready") is not False
                or any(key not in info or info[key] is not None for key in ("bytes", "shared_references"))):
            return None
        return inventory
    for key in ("bytes", "shared_references"):
        value = info.get(key)
        if value is not None and (not _storage_number(value, positive=key == "shared_references")
                                  or value != selected_row[key]):
            return None
    return inventory


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("ascii")


def _digest(value):
    return hashlib.sha256(_canonical(value)).hexdigest()


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _need(key not in result)
        result[key] = value
    return result


def _constant(_value):
    raise ValueError("invalid")


def _json(data):
    _need(type(data) is bytes and len(data) <= _LIMIT)
    return json.loads(data.decode("utf-8", "strict"), object_pairs_hook=_pairs, parse_constant=_constant)


def _new_id():
    return uuid4().hex


def _empty():
    return {"version": 1, "clips": [], "book": json.loads(EvidenceBook().to_json()),
            "features": [], "configurations": [], "sync": []}


def _feature_data(f):
    return {"evidence_id": f.evidence_id, "clip_id": f.clip_id, "clip_sha256": f.clip_sha256,
            "scope_id": f.scope_id, "masks": [list(r) for r in f.masks], "frame": f.frame.to_dict()}


def _feature(raw):
    f = _fields(raw, "evidence_id clip_id clip_sha256 scope_id masks frame")
    _need(type(f["masks"]) is list and len(f["masks"]) <= 64)
    return FeatureEvidence(f["evidence_id"], f["clip_id"], f["clip_sha256"], f["scope_id"],
                           tuple(tuple(_rect(r)) for r in f["masks"]), Frame.from_dict(f["frame"]))


def _model(state):
    book = EvidenceBook.from_json(_canonical(state["book"]).decode("ascii"))
    _need(type(state["features"]) is list and len(state["features"]) <= 256)
    features = tuple(_feature(f) for f in state["features"])
    return book, features, VideoModel(book, features)


def _state(raw, *, read_legacy_sync=False):
    _need(len(_canonical(raw)) <= _LIMIT)
    s = _fields(raw, "version clips book features configurations sync")
    _need(type(s["version"]) is int and s["version"] == 1)
    _need(type(s["clips"]) is list and len(s["clips"]) <= 256)
    clips = {}
    for c in s["clips"]:
        _fields(c, "id sha256 path start end masks area")
        cid = _id(c["id"])
        _need(cid not in clips and _number(c["start"]) < _number(c["end"]))
        _sha(c["sha256"])
        _display_path(c["path"])
        _need(type(c["masks"]) is list and len(c["masks"]) <= 64)
        masks = [_rect(r) for r in c["masks"]]
        _need(len({tuple(r) for r in masks}) == len(masks))
        if c["area"] is not None:
            area = _fields(c["area"], "scope_id authorization_id rect")
            _id(area["scope_id"])
            _id(area["authorization_id"])
            _rect(area["rect"])
        clips[cid] = c
    book, features, _ = _model(s)
    for scope in s["book"]["scopes"]:
        _need(scope["clip_id"] in clips)
        clip = clips[scope["clip_id"]]
        _need(scope["start_ms"] == clip["start"] and scope["end_ms"] == clip["end"])
    for f in features:
        _need(f.clip_id in clips and clips[f.clip_id]["sha256"] == f.clip_sha256)
    for c in clips.values():
        area = c["area"]
        if area:
            scope = book.get_scope(area["scope_id"])
            _need(scope is not None and scope.clip_id == c["id"] and
                  scope.authorization_id == area["authorization_id"] and
                  list(scope.rect) == area["rect"] and scope.start_ms == c["start"] and
                  scope.end_ms == c["end"])
    for group in ("configurations", "sync"):
        _need(type(s[group]) is list and len(s[group]) <= 256)
    for c in s["configurations"]:
        _fields(c, "id name binding_id object_id card_id")
        _id(c["id"])
        _text(c["name"], 80)
        InputLink(c["binding_id"], c["object_id"], 0, c["card_id"])
    for row in s["sync"]:
        if read_legacy_sync:
            # Keep malformed historical times opaque in read-only views.
            _need(type(row) is dict and {"id", "source", "target"} <= set(row)
                  <= {"id", "source", "target", "source_ms", "target_ms"})
        else:
            _fields(row, "id source target source_ms target_ms")
            _number(row["source_ms"])
            _number(row["target_ms"])
        _id(row["id"])
        _need(row["source"] in clips and row["target"] in clips and row["source"] != row["target"])
        if not read_legacy_sync:
            _need(_sync_times(row, clips) is not None)
    if not read_legacy_sync:
        _need(not _duplicate_sync_ids(s["sync"]))
    return s


# OpenAI-Codex_TimeMapAK
_SYNC_WORDS = {
    "source": ("Source", "Source", "來源", "來源", "来源"),
    "target": ("Target", "Target", "目標", "目標", "目标"),
    "anchor": ("anchor", "anchor", "錨點", "錨點", "锚点"),
    "offset": ("offset", "offset", "時間差", "時間差", "时间差"),
    "range": ("range", "range", "區間", "區間", "区间"),
    "read_only": ("Read-only · invalid time mapping. Correct the stored data before editing.",
                  "Read-only · invalid time mapping. Correct the stored data before editing.",
                  "唯讀 · 時間對映無效。修正已儲存資料後才能編輯。",
                  "唯讀 · 時間對映無效。修正已儲存資料後才能編輯。",
                  "只读 · 时间映射无效。修正已保存的数据后才能编辑。"),
    "frame_estimate": ("Selected frame estimate (unverified)", "Selected frame estimate (unverified)",
                       "已選影格估算（未核實）", "已選影格估算（未核實）", "所选帧估算（未核实）"),
    "estimate": ("Estimated, unverified · start included, end excluded",
                 "Estimated, unverified · start included, end excluded",
                 "估算、未核實 · 包含起點，不含終點",
                 "估算、未核實 · 包含起點，不含終點",
                 "估算、未核实 · 包含起点，不含终点"),
    "conflict": ("Unavailable · conflicting offsets", "Unavailable · conflicting offsets",
                 "無法估算 · 時間差互相衝突", "無法估算 · 時間差互相衝突", "无法估算 · 时间差互相冲突"),
    "invalid": ("Unavailable · invalid anchor or interval", "Unavailable · invalid anchor or interval",
                "無法估算 · 錨點或區間無效", "無法估算 · 錨點或區間無效", "无法估算 · 锚点或区间无效"),
}


# OpenAI-Codex_TimeMapAK
_MAPPING_READ_ONLY = (
    "Read-only. A time mapping is invalid. Check the clip times and keep the original data.",
    "Read-only. A time mapping is invalid. Check the clip times and keep the original data.",
    "時間對映無效，目前只供檢視。請核對片段時間並保留原資料。",
    "時間對映無效，目前只供檢視。請核對片段時間並保留原資料。",
    "时间映射无效，目前只读。请核对片段时间并保留原数据。",
)


def _sync_values(row):
    a, b = row.get("source_ms"), row.get("target_ms")
    if all(type(t) is int and 0 <= t <= (1 << 63) - 1 for t in (a, b)):
        return a, b
    return None


def _sync_times(row, clips):
    # Each timestamp belongs to its own clip's half-open interval.
    times = _sync_values(row)
    source, target = clips.get(row["source"]), clips.get(row["target"])
    if times is None or source is None or target is None or source is target:
        return None
    a, b = times
    return times if source["start"] <= a < source["end"] and target["start"] <= b < target["end"] else None


def _duplicate_sync_ids(rows):
    # OpenAI-Codex_SyncDataAL: Ambiguous IDs can be displayed but never edited.
    seen, duplicates = set(), set()
    for row in rows:
        if row["id"] in seen:
            duplicates.add(row["id"])
        seen.add(row["id"])
    return duplicates


def _invalid_sync(state):
    clips = {clip["id"]: clip for clip in state["clips"]}
    return (bool(_duplicate_sync_ids(state["sync"]))
            or any(_sync_times(row, clips) is None for row in state["sync"]))


# OpenAI-Codex_SyncDataAL: Project stored, validated anchors without granting access.
def _sync_display(clips, rows, language, selected=None):
    def word(key):
        return _SYNC_WORDS[key][_LANG.index(language)]

    clip_by_id = {clip["id"]: (i + 1, clip) for i, clip in enumerate(clips)}
    clips_by_id = {clip["id"]: clip for clip in clips}
    duplicates = _duplicate_sync_ids(rows)
    pairs = {}
    for row in rows:
        source, target = row["source"], row["target"]
        pair = tuple(sorted((source, target)))
        offsets, invalid = pairs.setdefault(pair, (set(), set()))
        times = None if row["id"] in duplicates else _sync_times(row, clips_by_id)
        if times is None:
            invalid.add(True)
        else:
            a, b = times
            offsets.add(b - a if source == pair[0] else a - b)

    result, projection = [], []
    for row in rows:
        source, target = row["source"], row["target"]
        si, src = clip_by_id[source]
        ti, dst = clip_by_id[target]
        offsets, invalid = pairs[tuple(sorted((source, target)))]
        times = None if row["id"] in duplicates else _sync_times(row, clips_by_id)
        location = f"{word('source')} {si} ({source}) → {word('target')} {ti} ({target})"
        detail, delta = location, 0
        interval = frame = None
        if times is not None:
            a, b = times
            delta = b - a
            detail += (f"\n{word('source')} {word('anchor')}: {a} ms · "
                       f"{word('target')} {word('anchor')}: {b} ms · {word('offset')}: {delta:+d} ms")
        kind = ("read_only" if row["id"] in duplicates or _sync_values(row) is None else "invalid" if invalid
                else "conflict" if len(offsets) != 1 else "estimate")
        if kind == "estimate":
            lo = max(src["start"], dst["start"] - delta)
            hi = min(src["end"], dst["end"] - delta)
            if lo >= hi:
                kind = "invalid"
            else:
                interval = [lo, hi]
                detail += (f"\n{word('source')} {word('range')}: [{lo}, {hi}) ms ↔ "
                           f"{word('target')} {word('range')}: [{lo + delta}, {hi + delta}) ms")
                if selected is not None and selected[0] in (source, target):
                    selected_id, at = selected
                    source_at = at if selected_id == source else at - delta
                    if lo <= source_at < hi:
                        frame = source_at
                        detail += (f"\n{word('frame_estimate')}: {word('source')} {source_at} ms ↔ "
                                   f"{word('target')} {source_at + delta} ms")
        status = word({"read_only": "read_only", "invalid": "invalid",
                       "conflict": "conflict", "estimate": "estimate"}[kind])
        result.append({"title": row["id"], "detail": detail, "status": status})
        projection.append({"id": row["id"], "source": source, "target": target, "kind": kind,
                           "anchors": list(times) if times is not None else None,
                           "interval": interval, "frame": frame})
    return result, projection


def _sync_maps(clips, rows, language, selected=None):
    return _sync_display(clips, rows, language, selected)[0]


def _portable(state):
    # Local paths and live authorization never cross the export boundary.
    result = json.loads(_canonical(state))
    for clip in result["clips"]:
        clip["path"] = ""
        clip["area"] = None
    return result


class NativeVideo:
    """One host session. Repository methods are the only storage boundary.

    The host verifies clip hashes and mask application before ingest. A job
    descriptor is not permission to read a different clip or region.
    """
    def __init__(self, *, clock=monotonic, storage=None):
        # Production storage issues the proof required by bind_checked_batch.
        self._storage = storage if storage is not None else NativeVideoStorage(use_leases=VideoUseLeases())
        self._inventory_context = None
        self._storage_pending = None
        # A failed final handoff requires manual inspection before a new session.
        self._storage_faults = []
        self._uses = {}
        # OpenAI-Codex_SizeServiceU: A size read uses the same joined preview lease.
        self._size_job = None
        self._clock = clock
        self._game_id = None
        self._revision = None
        self._selected = {k: -1 for k in ("clip", "mask", "observation", "configuration", "catalog", "sync", "storage")}
        self._sync_selection = None
        self._job = None
        self._pending = None
        self._permit = None
        self._area_revision = 0
        self._catalog_query = ""
        self._review_path = ""
        self._position = 0.0
        self._status = "ready"
        self._analysis_counts = None
        # Local evidence receipts are not permissions and never cross an export.
        self._local_features = {}
        self._recheck = None
        self._evidence_selection = None

    @staticmethod
    def _feature_receipt(book, feature):
        evidence = book.get_evidence(feature.evidence_id)
        scope = book.get_scope(feature.scope_id)
        if evidence is None or scope is None or evidence.scope_id != scope.id or scope.clip_id != feature.clip_id:
            return None
        return _digest((_feature_data(feature), asdict(evidence), asdict(scope)))

    @staticmethod
    def _valid_window(book, clip, feature):
        if not clip or feature.clip_id != clip["id"] or feature.clip_sha256 != clip["sha256"]:
            return False
        evidence = book.get_evidence(feature.evidence_id)
        scope = book.get_scope(feature.scope_id)
        at = feature.frame.at_ms
        if (evidence is None or scope is None or evidence.scope_id != scope.id
                or scope.clip_id != clip["id"] or (scope.start_ms, scope.end_ms) != (clip["start"], clip["end"])
                or not scope.start_ms <= at < scope.end_ms):
            return False
        return (evidence.start_ms, evidence.end_ms) in (
            (at, at + 1), annotation_window(at, clip["start"], clip["end"]))

    def _local_feature(self, game, book, feature):
        key = (game, feature.clip_id, feature.evidence_id)
        receipt = self._feature_receipt(book, feature)
        return receipt is not None and self._local_features.get(key) == receipt

    def _moment_verified(self, game, book, clip, feature):
        return self._valid_window(book, clip, feature) and self._local_feature(game, book, feature)

    def _recheck_ready(self, game, state, revision):
        proof = self._recheck
        clip = self._current(state)
        return bool(proof and proof["game"] == game and proof["revision"] == revision
                    and proof["epoch"] == self._area_revision and self._live(game, clip)
                    and proof["area"] == _digest(self._area_key(game, clip)))

    def _verify_recheck(self, proof, repository, game, state, revision):
        # The receipt contains hashes and identifiers only. It never grants a new area.
        clip = self._current(state)
        _need(proof and proof["repository"] is repository and proof["game"] == game
              and proof["revision"] == revision and proof["epoch"] == self._area_revision
              and self._live(game, clip) and proof["area"] == _digest(self._area_key(game, clip))
              and proof["state"] == _digest(state) and self._review_bound(repository, clip), "changed")
        book, features, _ = _model(state)
        by_id = {f.evidence_id: f for f in features}
        _need(0 < len(proof["frames"]) <= 48, "changed")
        for at, digest, evidence_id, receipt in proof["frames"]:
            feature = by_id.get(evidence_id)
            _need(feature is not None and feature.frame.at_ms == at
                  and _digest(feature.frame.to_dict()) == digest
                  and feature.scope_id == clip["area"]["scope_id"]
                  and [list(r) for r in feature.masks] == clip["masks"]
                  and self._valid_window(book, clip, feature)
                  and self._feature_receipt(book, feature) == receipt
                  and self._local_feature(game, book, feature), "changed")
        proposals = {p["id"]: p for p in state["book"]["proposals"]}
        evidence_ids = {row[2] for row in proof["frames"]}
        _need(len(proof["proposals"]) <= 48 and len(set(proof["proposals"])) == len(proof["proposals"])
              and all(p in proposals and proposals[p]["model_id"] == "local_model"
                      and proposals[p]["evidence_id"] in evidence_ids for p in proof["proposals"]), "changed")

    def _clear_reference_checks(self):
        if self._inventory_context is not None:
            self._inventory_context = None
            self._cancel_storage()
            self._storage.clear_reference_checks()

    def _cancel_storage(self):
        pending, self._storage_pending = self._storage_pending, None
        if pending:
            self._storage.handle("cancel-review", repository=pending["repository"],
                                 game_id=pending["game"], clip_id=pending["clip"],
                                 token=pending["inner"])

    def _acquire(self, repository, game, clip, job_id, kind):
        # Only a host acknowledgement after decoder join may release this lease.
        _need(not self._uses, "changed")
        self._clear_reference_checks()
        lease = self._storage.use(repository, game, clip)
        lease.__enter__()
        self._uses[job_id] = {"lease": lease, "game": game, "kind": kind, "cancelled": False}

    def _finish_use(self, game, job_id, kind):
        use = self._uses.get(job_id)
        if not use or use["game"] != game or use["kind"] != kind:
            return False
        use["lease"].__exit__(None, None, None)
        del self._uses[job_id]
        if self._size_job == job_id:
            self._size_job = None
        return True

    def _attest(self, repository, game, clip_id, review):
        if review is not None:
            reply = self._storage.attest_review(repository, game, clip_id,
                                                review.proposal_id, review.sequence)
            if reply["status"] != "ok":
                self._status = "unbound"

    def _storage_detail(self, pending, language):
        def word(key):
            return _STORAGE_WORDS[key][_LANG.index(language)]
        info = pending["info"]
        path = _display_path(pending["details"]["path"]) or _REVIEW_WORDS["none"][_LANG.index(language)]
        lines = [word(pending["kind"]), f'{word("stage")}: {pending["stage"]}',
                 f'{_REVIEW_WORDS["source"][_LANG.index(language)]}: {path}',
                 f'SHA-256: {pending["sha256"]}']
        for key in ("bytes", "references"):
            value = info.get(key)
            lines.append(f'{word(key)}: {value if type(value) is int else word("unknown")}')
        if info.get("staging_path"):
            lines.append(f'{word("staging")}: {_display_path(info["staging_path"])}')
        if pending["kind"] == "clear_cache":
            lines.append(word("clear_cache_effect"))
        if pending["kind"] == "recovery":
            lines.append(word(pending["details"]["intent_state"]))
            lines.append(word("recovery_effect"))
        return "\n".join(lines)

    def _storage_challenge(self, reply, repository, game, clip, index, revision, kind, stage, previous_token=""):
        _need(reply.get("status") == "confirm" and type(reply.get("token")) is str
              and reply["token"], "changed")
        inner = reply["token"]
        try:
            expected_stage = ("restore" if kind == "recovery" else
                              ("review" if stage == 1 else "delete_source") if kind == "delete_source"
                              else "confirm")
            _need(reply.get("stage") == expected_stage, "changed")
            info = reply["info"]
            _need(type(info) is dict and _display_path(clip["path"]) == clip["path"])
            if kind in ("delete_source", "unlink_reference", "recovery"):
                _need(info.get("path") == clip["path"], "changed")
            for key in ("bytes", "references"):
                _need(info.get(key) is None or type(info[key]) is int and info[key] >= 0)
            if info.get("staging_path"):
                _display_path(info["staging_path"])
            details = {"game_id": game, "clip_id": clip["id"], "path": clip["path"],
                       "index": index, "stage": stage}
            if kind == "recovery":
                intent_id, intent_state = info.get("intent_id"), info.get("intent_state")
                staging = _display_path(info.get("staging_path"))
                _need(type(intent_id) is str and re.fullmatch(r"[0-9a-f]{32}", intent_id)
                      and intent_state in ("prepared", "staged") and staging
                      and staging != clip["path"] and Path(staging).parent == Path(clip["path"]).parent,
                      "changed")
                details.update(intent_id=intent_id, staging_path=staging, intent_state=intent_state)
            token = _new_id()
            _need(token != previous_token, "changed")
            self._storage_pending = {"token": token, "inner": inner, "kind": kind, "stage": stage,
                                     "details": details, "info": dict(info), "revision": revision,
                                     "fingerprint": _digest(clip), "sha256": clip["sha256"], "repository": repository,
                                     "game": game, "clip": clip["id"], "deadline": self._clock() + 120}
            self._status = "confirm"
            return {"kind": {"delete_source": "review-delete", "unlink_reference": "review-unlink",
                             "clear_cache": "review-clear-cache", "recovery": "review-recovery"}[kind],
                    "token": token, "details": details}
        except (ValueError, TypeError, KeyError):
            self._storage.handle("cancel-review", repository=repository, game_id=game,
                                 clip_id=clip["id"], token=inner)
            raise

    @staticmethod
    def _delete_ready(info, clip):
        return (type(info) is dict and info.get("bound") is True and info.get("result_ready") is True
                and type(info.get("reference_pending")) is int and info["reference_pending"] == 0
                and info.get("path") == clip["path"] and type(info.get("bytes")) is int
                and info["bytes"] > 0 and type(info.get("shared_references")) is int
                and info["shared_references"] == 1)

    def _clear_clip_cache(self, game, clip, state):
        # OpenAI-Codex_CacheServiceAO: Receipts are session-only, never stored evidence.
        self._local_features = {key: receipt for key, receipt in self._local_features.items()
                                if key[:2] != (game, clip["id"])}
        current = self._current(state)
        if (current is not None and self._game_id == game
                and (current["id"], current["path"], current["sha256"])
                == (clip["id"], clip["path"], clip["sha256"])):
            # Revoke the live area and its preview/recheck/selection together.
            self._revoke()
            self._position = 0.0
        else:
            # Never revoke another clip's live grant or discard its draft.
            area = self._area_key(game, clip)
            if (area is not None and self._recheck and self._recheck["game"] == game
                    and self._recheck["area"] == _digest(area)):
                self._recheck = None
            selection = self._evidence_selection
            if selection and (selection["game"], selection["clip"]) == (game, clip["id"]):
                self._clear_observation()


    def _storage_fault_for(self, repository, game):
        return next((code for owner, target, code in self._storage_faults
                     if owner is repository and target == game), None)

    def _storage_fault(self, repository, game, code):
        # Do not retry or reuse any authority after an uncertain final operation.
        if self._storage_fault_for(repository, game) is None:
            self._storage_faults.append((repository, game, code))
        self._revoke()
        self._storage.revoke()
        self._local_features.clear()
        self._position = 0.0
        self._status = self._storage_fault_for(repository, game)

    def _storage_action(self, action, value, payload, repository, game, state, revision):
        _need(self._storage_fault_for(repository, game) is None, "changed")
        _need(not payload and not self._uses, "changed")
        index = self._selected["storage"]
        _need(0 <= index < len(state["clips"]), "changed")
        clip = state["clips"][index]
        if action in ("confirm-review", "cancel-review"):
            pending = self._storage_pending
            if action == "cancel-review":
                if pending and value == pending["token"]:
                    self._cancel_storage()
                    self._status = "ready"
                return {}
            _need(pending is not None and value == pending["token"], "changed")
            if (pending["repository"] is not repository or pending["game"] != game
                    or pending["clip"] != clip["id"] or pending["revision"] != revision
                    or pending["details"]["index"] != index or pending["fingerprint"] != _digest(clip)
                    or self._clock() >= pending["deadline"]):
                self._cancel_storage()
                raise ValueError("changed")
            if pending["kind"] == "delete_source":
                checked = self._storage.handle("info", repository=repository, game_id=game, clip_id=clip["id"])
                if checked.get("status") != "ok" or not self._delete_ready(checked.get("info"), clip):
                    self._cancel_storage()
                    raise ValueError("changed")
            self._storage_pending = None
            try:
                reply = self._storage.handle("confirm-review", repository=repository, game_id=game,
                                             clip_id=clip["id"], token=pending["inner"])
            except Exception:
                if pending["stage"] == (2 if pending["kind"] == "delete_source" else 1):
                    self._storage_fault(repository, game, "recovery_required" if pending["kind"] != "clear_cache"
                                        else "save_uncertain")
                    return {}
                raise
            if (type(reply) is dict and reply.get("status") == "confirm"
                    and pending["kind"] == "delete_source" and pending["stage"] == 1):
                _need(set(reply) == {"status", "stage", "token", "info", "error"}
                      and reply["error"] == "" and type(reply["token"]) is str
                      and reply["token"] != pending["inner"], "changed")
                return {"confirmation": self._storage_challenge(reply, repository, game, clip, index,
                                revision, pending["kind"], 2, pending["token"])}
            final = pending["stage"] == (2 if pending["kind"] == "delete_source" else 1)
            exact = (type(reply) is dict and set(reply) == {"status", "stage", "token", "info", "error"}
                     and reply["stage"] == reply["token"] == "")
            error = reply["error"] if exact and reply["status"] == "error" and reply["info"] == {} else None
            if error == "recovery_uncertain":
                self._storage_fault(repository, game, "save_uncertain")
                return {}
            expected = {
                "delete_source": {"operation": "delete_source"},
                "unlink_reference": {"operation": "unlink_reference", "persistent_cache": False},
                "clear_cache": {"operation": "clear_cache", "persistent_cache": False},
                "recovery": {"operation": "restore"},
            }[pending["kind"]]
            if not (final and exact and reply["status"] == "ok" and reply["error"] == ""
                    and type(reply["info"]) is dict and set(reply["info"]) == set(expected)
                    and all(type(reply["info"][k]) is type(v) and reply["info"][k] == v
                            for k, v in expected.items())):
                if final or error in ("committed_stage_retained", "removed_intent_pending",
                                      "recovery_required", "intent_state_unknown",
                                      "original_preserved_intent_pending"):
                    # The storage error omits the durable state and stage identity.
                    # Even committed_stage_retained can be raised for a finalized,
                    # restored or aborted intent. It cannot prove a retained stage.
                    self._storage_fault(repository, game, "recovery_required"
                                        if pending["kind"] != "clear_cache" else "save_uncertain")
                    return {}
                raise ValueError("changed")
            if pending["kind"] == "clear_cache":
                self._clear_clip_cache(game, clip, state)
            self._status = "saved"
            return {}
        mapping = {"review-delete": ("review-delete", "delete_source"),
                   "review-unlink": ("review-unlink", "unlink_reference"),
                   "review-clear-cache": ("review-cache", "clear_cache"),
                   "review-recovery": ("review-recovery", "recovery")}
        method, kind = mapping[action]
        info = self._storage.handle("info", repository=repository, game_id=game, clip_id=clip["id"])
        _need(info["status"] == "ok", "changed")
        info = info["info"]
        recovery = None
        if action == "review-recovery":
            matches = [r for r in info.get("recoveries", []) if r.get("id") == value]
            _need(info.get("manual_recovery_required") is False and len(info.get("recoveries", [])) == 1
                  and len(matches) == 1 and matches[0].get("state") in ("prepared", "staged"), "changed")
            recovery = matches[0]
            inner_token = value
        else:
            _need(not info.get("manual_recovery_required") and not info.get("recoveries"), "changed")
            _need(value.isascii() and value.isdecimal() and len(value) <= 4
                  and int(value) == index, "changed")
            inner_token = ""
        if action == "review-delete":
            _need(self._delete_ready(info, clip), "changed")
        self._cancel_storage()
        reply = self._storage.handle(method, repository=repository, game_id=game,
                                     clip_id=clip["id"], token=inner_token)
        if reply.get("status") == "confirm" and type(reply.get("info")) is dict:
            if recovery and (reply["info"].get("intent_id") != recovery["id"]
                             or reply["info"].get("intent_state") != recovery["state"]):
                self._storage.handle("cancel-review", repository=repository, game_id=game,
                                     clip_id=clip["id"], token=reply["token"])
                raise ValueError("changed")
            reply["info"] = {**reply["info"], "bytes": info.get("bytes"),
                             "references": info.get("shared_references")}
        return {"confirmation": self._storage_challenge(reply, repository, game, clip, index,
                                                         revision, kind, 1)}

    def _storage_view(self, repository, game, state, language, view, *, read_only=False):
        unknown = _STORAGE_WORDS["unknown"][_LANG.index(language)]
        selected = self._selected["storage"]
        info = {}
        if not read_only and 0 <= selected < len(state["clips"]):
            clip = state["clips"][selected]
            reply = self._storage.handle("info", repository=repository, game_id=game, clip_id=clip["id"])
            if reply.get("status") == "ok" and type(reply.get("info")) is dict:
                info = reply["info"]
            else:
                info = {"manual_recovery_required": True}
        if self._inventory_context is not None and (
                type(info.get("reference_pending")) is not int or info["reference_pending"] < 0
                or info.get("manual_recovery_required") or info.get("recoveries")):
            self._clear_reference_checks()
            info = {**info, "shared_references": None, "reference_pending": -1, "reference_suggestion": ""}
        pending = info.get("reference_pending", -1)
        suggestion = info.get("reference_suggestion", "")
        if type(pending) is not int or not 0 <= pending <= 2147483647:
            pending, suggestion = -1, ""
        if (type(suggestion) is not str or len(suggestion) > 255 or not suggestion.isprintable()
                or suggestion in (".", "..") or any(c in suggestion for c in "/\\:")):
            suggestion = ""
        # Inventory is display-only and never replaces the selected item's info.
        inventory = _storage_inventory(info, state["clips"], selected) if pending == 0 else None
        rows = []
        for index, clip in enumerate(state["clips"]):
            current = info if index == selected else (inventory or {}).get(clip["id"], {})
            size, refs = current.get("bytes"), current.get("shared_references")
            rows.append({"title": clip["id"], "path": clip["path"],
                         "size": str(size) if _storage_number(size) else unknown,
                         "references": str(refs) if pending == 0 and _storage_number(refs, positive=True) else unknown,
                         "delete_token": "", "clip_sha256": clip["sha256"]})
        view["storage_items"] = rows
        view["reference_pending"] = pending
        view["reference_suggestion"] = suggestion if pending > 0 else ""
        if (pending == 0 and info.get("bound") is True and info.get("result_ready") is False
                and not info.get("recoveries") and not info.get("manual_recovery_required")
                and view["status_code"] == "ready" and not view["busy"]
                and not self._pending and not self._storage_pending):
            view["status"] = _MESSAGES["inventory_export"][_LANG.index(language)]
        view["storage_recoveries"] = info.get("recoveries", [])
        view["manual_recovery_required"] = info.get("manual_recovery_required", False)
        enabled = (bool(info) and not self._uses and self._job is None
                   and not view["manual_recovery_required"] and not view["storage_recoveries"])
        view["can_unlink"] = enabled
        view["can_clear_cache"] = enabled
        view["can_delete_original"] = (enabled and self._delete_ready(info, state["clips"][selected]))
        if view["manual_recovery_required"] and view["status_code"] in ("ready", "changed"):
            view["status"] = _STORAGE_WORDS["manual"][_LANG.index(language)]
        pending = self._storage_pending
        if pending:
            view.update(review_stage=pending["stage"], review_kind=pending["kind"],
                        review_token=pending["token"], review_path=pending["details"]["path"],
                        review_detail=self._storage_detail(pending, language))
        view["stop_jobs"] = [{"job_id": key, "kind": use["kind"]} for key, use in self._uses.items()
                             if use["cancelled"]]
        fault = self._storage_fault_for(repository, game)
        if fault:
            view["status_code"] = fault
            view["status"] = _MESSAGES[fault][_LANG.index(language)]
            view["manual_recovery_required"] = True
            for key in ("can_edit", "can_analyze", "can_pause", "can_resume", "can_cancel",
                        "can_review", "can_configure", "can_transfer", "can_relink", "can_unlink",
                        "can_clear_cache", "can_delete_original", "region_authorized"):
                view[key] = False
            view.pop("can_recheck", None)
            view["selected_evidence"] = None
            view["moments"] = []
            view["region_summary"] = ""
        return view

    def _revoke(self):
        self._sync_selection = None
        self._recheck = None
        self._clear_reference_checks()
        self._cancel_storage()
        self._clear_observation()
        for use in self._uses.values():
            use["cancelled"] = True
        self._job = None
        self._size_job = None
        self._pending = None
        self._permit = None
        self._review_path = ""
        self._analysis_counts = None
        self._area_revision = (self._area_revision + 1) % 2147483647

    def close(self):
        # The host must join each returned decoder, acknowledge it, then close again.
        # Revocation never releases a lease while its decoder may still be reading.
        self._revoke()
        self._storage.revoke()
        self._game_id = None
        self._revision = None
        self._catalog_query = ""
        self._local_features.clear()
        return [{"job_id": key, "kind": use["kind"]} for key, use in self._uses.items()]

    @staticmethod
    def _area_key(game, clip):
        if not clip or not clip["area"] or not clip["path"]:
            return None
        area = clip["area"]
        return (game, clip["id"], clip["sha256"], clip["path"], clip["start"], clip["end"],
                area["scope_id"], area["authorization_id"], tuple(area["rect"]),
                tuple(tuple(r) for r in clip["masks"]))

    def _live(self, game, clip):
        key = self._area_key(game, clip)
        return key is not None and key == self._permit

    @staticmethod
    def _size_matches(edits, clip):
        # The editor fields can confirm the selected source but never select a path.
        if (not clip or not clip["path"] or edits.get("video_path") != clip["path"]
                or any(edits.get("mask_" + side, "") for side in ("left", "top", "right", "bottom"))):
            return False
        try:
            return (_time(edits.get("clip_start", "")) == clip["start"]
                    and _time(edits.get("clip_end", "")) == clip["end"])
        except (ValueError, TypeError, OverflowError):
            return False

    def _switch(self, game):
        if self._game_id != game:
            self.close()
            self._game_id = game
            self._selected = {k: -1 for k in self._selected}
            self._position = 0.0
            self._status = "ready"

    def _current(self, state):
        index = self._selected["clip"]
        return state["clips"][index] if 0 <= index < len(state["clips"]) else None

    def _clear_observation(self):
        self._evidence_selection = None
        self._selected["observation"] = -1

    def _review_bound(self, repository, clip):
        info = self._storage.handle("info", repository=repository, game_id=self._game_id, clip_id=clip["id"])
        data = info.get("info", {})
        return (info.get("status") == "ok" and data.get("bound") is True and data.get("path") == clip["path"]
                and not data.get("manual_recovery_required") and not data.get("recoveries"))

    def _project_observation(self, state, knowledge, language, revision, proposal_id, repository):
        book, features, _ = _model(state)
        clip = self._current(state)
        proposals = visible_proposals(book, state, clip)
        matches = [(i, p) for i, p in enumerate(proposals) if p.id == proposal_id]
        _need(clip is not None and len(matches) == 1, "changed")
        index, proposal = matches[0]
        matches = [f for f in features if f.evidence_id == proposal.evidence_id]
        _need(len(matches) == 1, "changed")
        feature = matches[0]
        local = self._moment_verified(self._game_id, book, clip, feature) and self._review_bound(repository, clip)
        live = local and self._live(self._game_id, clip)
        # OpenAI-Codex_EvidenceTimingAZ: Bind the display to the same live checks as review.
        projection = selected_evidence(book=book, state=state, features=features, clip=clip,
                                       proposal=proposal, knowledge=knowledge, language=language,
                                       game_id=self._game_id, revision=revision,
                                       locally_verified=live and revision == self._revision)
        # Imported evidence may be displayed without granting a local review capability.
        projection["can_confirm"] = projection["can_confirm"] and local
        projection["can_correct"] = projection["can_correct"] and live

        return index, proposal, feature, book, projection

    def _selected_projection(self, state, knowledge, language, revision):
        selection = self._evidence_selection
        clip = self._current(state)
        _need(selection is not None and clip is not None and self._game_id == selection["game"]
              and revision == selection["revision"] and clip["id"] == selection["clip"]
              and language == selection["language"] and self._clock() < selection["deadline"], "changed")
        index, proposal, feature, book, projection = self._project_observation(
            state, knowledge, language, revision, selection["proposal"], selection["repository"])
        _need(index == self._selected["observation"] and projection["receipt"] == selection["receipt"], "changed")
        return index, proposal, feature, book, projection

    @staticmethod
    def _knowledge(repository, game):
        revision, value = repository.read(game, "knowledge")
        result = {"binding_id": {}, "object_id": {}, "card_id": {}}
        if revision == 0:
            _need(value is None)
            return result
        _need(type(revision) is int and revision > 0)
        _fields(value, "schema game_id manual catalogue bindings steps")
        _need(value["schema"] == "shadowplayer-knowledge-domain/1" and value["game_id"] == game
              and type(value["steps"]) is list and len(value["steps"]) == revision)
        manual = GameKnowledge.from_dict(value["manual"])
        catalogue = GameKnowledge.from_dict(value["catalogue"])
        bindings = BindingLibrary.from_json(_canonical(value["bindings"]).decode("ascii"))
        _need(manual.game_id == catalogue.game_id == game and len(bindings.games) == 1
              and bindings.games[0].game_id == game)
        for field, records in (("object_id", manual.search()), ("card_id", catalogue.search())):
            for record in records:
                # Knowledge IDs may contain dots; validate them in their own namespace.
                _need(valid_link_id(field, record.id))
                result[field][record.id] = _text(record.values["name"], 200)
        for profile in bindings.games[0].profiles:
            for binding in profile.bindings:
                _need(binding.id not in result["binding_id"])
                result["binding_id"][_id(binding.id)] = _text(binding.action, 128)
        return result

    @staticmethod
    def _link(values, at, knowledge):
        _fields(values, "binding_id object_id card_id")
        for key, value in values.items():
            if value is not None:
                _need(valid_link_id(key, value) and value in knowledge[key])
        return InputLink(values["binding_id"], values["object_id"], at, values["card_id"])

    def _expire(self):
        now = self._clock()
        if self._storage_pending and now >= self._storage_pending["deadline"]:
            self._cancel_storage()
        if self._evidence_selection and now >= self._evidence_selection["deadline"]:
            self._clear_observation()
        sync_expired = bool(self._sync_selection and now >= self._sync_selection[5])
        if sync_expired:
            self._sync_selection = None
        if self._pending and now >= self._pending[4]:
            self._pending = None
            self._review_path = ""
        if self._job and now >= self._job["deadline"]:
            self._recheck = None
            use = self._uses.get(self._job["job_id"])
            if use:
                use["cancelled"] = True
            self._job = None
            self._status = "expired"
        return sync_expired

    def _confirm(self, kind, detail, revision, payload, apply):
        # Validate the exact preview before issuing or consuming a ticket.
        self._review_detail(detail, kind, "en-US")
        if not payload:
            token = _new_id()
            self._pending = (token, kind, _digest(detail), revision, self._clock() + 120, detail)
            self._review_path = detail["path"]
            self._status = "confirm"
            return {"token": token, "kind": kind, "details": detail}, False
        _fields(payload, "confirm")
        pending = self._pending
        self._pending = None
        _need(pending is not None and payload["confirm"] == pending[0] and kind == pending[1]
              and _digest(detail) == pending[2] and revision == pending[3] and self._clock() < pending[4],
              "changed")
        apply()
        return None, True

    @staticmethod
    def _review_detail(detail, kind, language):
        # Hash the structured data internally. Show every field as readable text.
        def word(key):
            return _REVIEW_WORDS[key][_LANG.index(language)]

        def bounds(value):
            x, y, w, h = _rect(value)
            return f"({x}, {y}, {x + w}, {y + h})"

        def line(key, value):
            return f"{word(key)}: {value}"

        if kind == "review-area":
            _fields(detail, "game_id clip_id clip_sha256 path start_ms end_ms rect masks")
            game, clip = _game(detail["game_id"]), _id(detail["clip_id"])
            sha, path = _sha(detail["clip_sha256"]), _display_path(detail["path"])
            start, end = _number(detail["start_ms"]), _number(detail["end_ms"])
            masks = detail["masks"]
            _need(path and start < end and type(masks) is list and len(masks) <= 64)
            rect = _rect(detail["rect"])
            x, y, w, h = rect
            checked = [_rect(mask) for mask in masks]
            _need(len({tuple(mask) for mask in checked}) == len(checked))
            _need(all(x <= a and y <= b and a + c <= x + w and b + d <= y + h
                      for a, b, c, d in checked))
            lines = [line("game", game), line("clip", clip), line("source", path),
                     f"SHA-256: {sha}", line("start", start), line("end", end),
                     line("region", bounds(rect)), line("masks", len(checked))]
            lines.extend(f"{i + 1}. {bounds(mask)}" for i, mask in enumerate(checked))
            if not checked:
                lines.append(word("none"))
        elif kind in ("reload", "merge"):
            _fields(detail, "game_id sha256 path")
            lines = [word("trust"), line("game", _game(detail["game_id"])),
                     line("file", _display_path(detail["path"])), f'SHA-256: {_sha(detail["sha256"])}']
        else:
            raise ValueError("invalid")
        return "\n".join(lines)

    def _view(self, state, knowledge, language, extra=None):
        def word(key):
            return _WORDS[key][_LANG.index(language)]

        book, features, _ = _model(state)
        clip = self._current(state)
        proposals = visible_proposals(book, state, clip)
        by_evidence = {f.evidence_id: f for f in features}
        links, statuses = review_projection(book, proposals)
        observations = []
        for proposal in proposals:
            link = links[proposal.id]
            _need(proposal.evidence_id in by_evidence, "changed")
            frame_ms = by_evidence[proposal.evidence_id].frame.at_ms
            observations.append({"title": proposal.id,
                                 "detail": f"{frame_ms} ms · {link.binding_id or link.object_id or link.card_id}",
                                 "status": word(statuses[proposal.id])})
        selected_evidence_view = None
        sync_frame = None
        if self._evidence_selection:
            try:
                _, _, feature, selected_book, selected_evidence_view = self._selected_projection(
                    state, knowledge, language, self._revision)
                if (self._live(self._game_id, clip) and self._moment_verified(
                        self._game_id, selected_book, clip, feature)
                        and self._review_bound(self._evidence_selection["repository"], clip)):
                    sync_frame = (clip["id"], feature.frame.at_ms)
            except (ValueError, KeyError, TypeError, IndexError, OverflowError, UnicodeError, RecursionError):
                self._clear_observation()
        clips = [{"title": f"{word('clip')} {i + 1}", "path": c["path"], "start": str(c["start"]),
                  "end": str(c["end"]), "status": word("authorized" if c["area"] else "not_authorized")}
                 for i, c in enumerate(state["clips"])]
        clip = self._current(state)
        masks = [{"title": f"{word('mask')} {i + 1}", "detail": ", ".join(map(str, r)), "status": ""}
                 for i, r in enumerate(clip["masks"] if clip else [])]
        catalog = [{"title": name, "detail": key, "status": kind}
                   for kind, table in knowledge.items() for key, name in table.items()]
        job_busy = self._job is not None
        busy = job_busy or bool(self._uses)
        capacity = 256 - len(state["features"])
        area = clip["area"] if clip else None
        live = self._live(self._game_id, clip)
        pending = self._pending
        query = self._catalog_query.casefold()
        catalog = [r for r in catalog if not query or query in (r["title"] + " " + r["detail"]).casefold()]
        selected_catalog = catalog[self._selected["catalog"]] if 0 <= self._selected["catalog"] < len(catalog) else None
        selected_config = (state["configurations"][self._selected["configuration"]]
                           if 0 <= self._selected["configuration"] < len(state["configurations"]) else None)
        moments = []
        if clip and clip["area"] and self._live(self._game_id, clip):
            scope = book.get_scope(clip["area"]["scope_id"])
            try:
                moments = available_moments(book=book, clip=clip, scope=scope, features=features,
                    authorization_id=clip["area"]["authorization_id"],
                    locally_verified=lambda f: self._moment_verified(self._game_id, book, clip, f))
            except (ValueError, KeyError, TypeError):
                moments = []  # Ambiguous or invalid evidence never becomes a selectable moment.
        sync_maps, sync_projection = _sync_display(state["clips"], state["sync"], language, sync_frame)
        view = {"clips": clips, "masks": masks, "observations": observations, "moments": moments,
                "selected_evidence": selected_evidence_view,
                "configurations": [{"title": c["name"], "detail": c["id"], "status": ""}
                                   for c in state["configurations"]],
                "catalog": catalog, "sync_maps": sync_maps,
                "storage_items": [],  # Populated from verified storage information below.
                "clip_index": self._selected["clip"], "mask_index": self._selected["mask"],
                "observation_index": self._selected["observation"],
                "configuration_index": self._selected["configuration"], "catalog_index": self._selected["catalog"],
                "sync_index": self._selected["sync"], "storage_index": self._selected["storage"],
                "position": self._position, "time_label": str(int(self._position * (clip["end"] - clip["start"])
                                       + clip["start"])) + " ms" if clip else "",
                "region_summary": ", ".join(map(str, area["rect"])) if area else "",
                "region_authorized": live, "area_revision": self._area_revision,
                "catalog_query": self._catalog_query, "game_selected": True,
                "selected_configuration_id": selected_config["id"] if selected_config else "",
                "selected_catalog_id": selected_catalog["detail"] if selected_catalog else "",
                "selected_catalog_kind": selected_catalog["status"] if selected_catalog else "",
                "selected_binding_id": (selected_catalog["detail"] if selected_catalog and
                                        selected_catalog["status"] == "binding_id" else
                                        selected_config["binding_id"] if selected_config else "") or "",
                "selected_card_id": (selected_catalog["detail"] if selected_catalog and
                                     selected_catalog["status"] == "card_id" else
                                     selected_config["card_id"] if selected_config else "") or "",
                "selected_object_id": (selected_catalog["detail"] if selected_catalog and
                                       selected_catalog["status"] == "object_id" else
                                       selected_config["object_id"] if selected_config else "") or "",
                "review_stage": 1 if pending else 0,
                "review_kind": ({"review-area": "area", "reload": "reload", "merge": "merge",
                                 }.get(pending[1], "")
                                if pending else ""),
                "review_token": pending[0] if pending else "",
                "review_path": self._review_path if pending else "",
                "review_detail": self._review_detail(pending[5], pending[1], language) if pending else "",
                # The portable file was verified, but no source capability was granted.
                "status_code": "saved" if self._status == "export_portable" else self._status,
                "status": (_MESSAGES["analyzed"][_LANG.index(language)].format(**self._analysis_counts)
                           if self._status == "analyzed" and self._analysis_counts else
                           _MESSAGES[self._status][_LANG.index(language)]),
                "analysis_counts": self._analysis_counts,
                "progress_label": (_MESSAGES["stopping" if any(u["cancelled"] for u in self._uses.values())
                    else "paused" if job_busy and self._job["paused"] else "running"][_LANG.index(language)]
                                   if busy else ""),
                "progress": 0.0, "verified": True, "busy": busy, "paused": job_busy and self._job["paused"],
                "can_edit": not busy, "can_analyze": bool(live and not busy and capacity > 0),
                "can_pause": job_busy and not self._job["paused"], "can_resume": job_busy and self._job["paused"],
                "can_cancel": job_busy, "can_review": bool(observations and not busy),
                "can_configure": not busy, "can_transfer": not busy, "can_relink": not busy,
                "can_unlink": not busy, "can_clear_cache": not busy, "can_delete_original": False}
        if sync_projection:
            view["sync_projection"] = sync_projection
        if extra:
            view.update(extra)
        if (not busy and not self._pending and not self._storage_pending and not self._evidence_selection
                and self._recheck_ready(self._game_id, state, self._revision)):
            view["can_recheck"] = True
        return view

    def handle(self, op: str, params: dict, *, repository) -> dict:
        try:
            return self._handle(op, params, repository=repository)
        except Exception:
            # Malformed requests may fail before the normal view/error path.
            self._clear_reference_checks()
            raise

    def _handle(self, op: str, params: dict, *, repository) -> dict:
        """Return a snake_case view. Extra job/confirmation fields are host intents.

        The host routes job descriptors to its authorized decoder, returns a
        complete batch through ingest, and cancels on navigation or revocation.
        """
        _need(op == "workspace_video")
        _fields(params, "action value edits language game_id payload")
        action = _text(params["action"], 64)
        requested_action = action
        value = _text(params["value"], 128)
        edits, language, game, payload = (params[k] for k in ("edits", "language", "game_id", "payload"))
        _game(game)
        _need(language in _LANG and type(edits) is dict and set(edits) <= _EDITS)
        for v in edits.values():
            _text(v)
        _need(type(payload) is dict and len(_canonical(payload)) <= _LIMIT)
        known_game = any(type(g) is dict and g.get("id") == game for g in repository.games())
        if not known_game and action in ("finish-preview", "cancel-job") and value:
            return {"released": False}
        _need(known_game)
        # A size read cannot switch sessions or accept another operation before its join.
        if (self._size_job is not None and not (action in ("finish-preview", "cancel-job") and value)
                and (game != self._game_id or action not in ("refresh", "leave"))):
            self._revoke()
            raise ValueError("changed")
        if action == "read-size" and (game != self._game_id or self._revision is None):
            self._revoke()
            raise ValueError("changed")
        # These acknowledgements are sent only after the host has joined the decoder.
        # A late acknowledgement must not switch the active game or release another job.
        if action == "ingest" and self._game_id != game:
            job_id = payload.get("job_id")
            released = type(job_id) is str and self._finish_use(game, job_id, "analysis")
            return {"released": released, "discarded": True}
        if action in ("finish-preview", "cancel-job") and value:
            if payload or not self._finish_use(game, value, "preview" if action == "finish-preview" else "analysis"):
                if self._size_job is not None:
                    self._revoke()
                return {"released": False}
            if self._job and self._job["job_id"] == value:
                self._job = None
            # A join acknowledgement never returns a view or changes the active game.
            return {"released": True}
        sync_blocked = bool(self._pending or self._storage_pending or self._job or self._uses
                            or self._size_job)
        if requested_action not in ("refresh", "correct-sync"):
            self._sync_selection = None
        recheck_blocked = bool(self._pending or self._storage_pending or self._job or self._uses
                               or self._size_job or self._evidence_selection)
        reference_blocked = bool(self._pending or self._storage_pending or self._job
                                 or self._uses or self._size_job or self._evidence_selection)
        if action == "check-reference" and (game != self._game_id or self._revision is None):
            self._clear_reference_checks()
            raise ValueError("changed")
        self._switch(game)
        # This call alone may classify an expired selection. It grants no authority.
        sync_attempt = (self._sync_selection, self._selected["sync"], self._area_revision,
                        self._evidence_selection, self._selected["observation"]) if requested_action == "correct-sync" else None
        sync_expired = self._expire()
        if self._recheck and self._recheck["repository"] is not repository:
            self._recheck = None
        if self._evidence_selection and self._evidence_selection["repository"] is not repository:
            self._clear_observation()
        if self._storage_pending and action not in ("refresh", "confirm-review", "cancel-review"):
            self._cancel_storage()
        # The UI confirms a host-issued ticket; a token alone never trusts imports.
        keep_pending = False
        if self._storage_pending and action in ("confirm-review", "cancel-review"):
            pass  # The storage boundary consumes its own independently bound ticket.
        elif action == "cancel-review":
            if self._pending and value == self._pending[0]:
                self._pending = None
                self._review_path = ""
            else:
                keep_pending = True
            action, value, payload = "refresh", "", {}
        elif action == "confirm-review":
            pending = self._pending
            trusted = (pending is not None and (pending[1] not in ("reload", "merge") and not payload
                       or pending[1] in ("reload", "merge") and type(payload) is dict
                       and set(payload) == {"trusted_sha256"} and payload["trusted_sha256"] == pending[5]["sha256"]))
            if not pending or value != pending[0] or not trusted:
                self._pending = None
                action, value, payload = "invalid-review", "", {}
            else:
                kind = pending[1]
                action, value, payload = kind, "", {"confirm": value}
                if kind in ("reload", "merge"):
                    payload["trusted_sha256"] = pending[5]["sha256"]
        if self._pending and self._pending[1] != action and not keep_pending:
            self._pending = None
        if (action in ("leave", "select-clip", "add-clip", "add-clips", "add-mask", "remove-mask", "relink")
                or action in ("reload", "merge") and not payload):
            self._revoke()
        query = _text(edits.get("catalog_query", self._catalog_query), 128)
        if query != self._catalog_query:
            self._selected["catalog"] = -1
        self._catalog_query = query
        revision, raw = repository.read(game, "video")
        _number(revision)
        if self._revision is not None and revision != self._revision:
            self._revoke()
            self._local_features.clear()
            self._storage.revoke()
            self._selected = {k: -1 for k in self._selected}
            self._position = 0.0
        self._revision = revision
        state = _state(json.loads(_canonical(raw)) if raw is not None else _empty(), read_legacy_sync=True)
        clip = self._current(state)
        if self._inventory_context is not None:
            owner, owner_game, owner_revision, owner_index, owner_clip, owner_path, owner_sha, epoch = self._inventory_context
            index = self._selected["storage"]
            selected = state["clips"][index] if 0 <= index < len(state["clips"]) else None
            if (owner is not repository or owner_game != game or owner_revision != revision
                    or owner_index != index or selected is None or selected["id"] != owner_clip
                    or selected["path"] != owner_path or selected["sha256"] != owner_sha
                    or self._area_revision != epoch):
                self._clear_reference_checks()
        if self._size_job is not None:
            valid = action == "refresh" and self._size_matches(edits, clip)
            if valid:
                try:
                    binding = self._storage.handle("info", repository=repository, game_id=game, clip_id=clip["id"])
                    info = binding.get("info", {})
                    valid = binding.get("status") == "ok" and info.get("bound") is True and info.get("path") == clip["path"]
                except (StorageError, ValueError, OSError, TypeError, AttributeError):
                    valid = False
            if not valid:
                self._revoke()
        if self._permit and clip:
            try:
                same_area = (not any(k.startswith("region_") for k in edits)
                             or _edges(edits, "region") == clip["area"]["rect"])
                same_time = (not any(k in edits for k in ("clip_start", "clip_end"))
                             or (_time(edits.get("clip_start", "")) == clip["start"]
                                 and _time(edits.get("clip_end", "")) == clip["end"]))
                same_path = "video_path" not in edits or edits["video_path"] == clip["path"]
                if not same_area or not same_time or not same_path or not self._live(game, clip):
                    self._revoke()
            except (ValueError, TypeError, KeyError):
                self._revoke()
        knowledge = self._knowledge(repository, game)
        extra = {}
        self._status = ("confirm" if self._pending or self._storage_pending else
                        "changed" if sync_expired and requested_action == "refresh" else "ready")

        write_started = False
        write_verified = False
        mapping_ok = False
        sync_expiry_evidence_view = None

        def save(*, sync_deadline=None):
            nonlocal revision, raw, write_started, write_verified
            _state(state)
            key = "analyze" if action == "ingest" else action
            if key == "correct-observation":
                key = "save-annotation"
            if key == "correct-sync":
                key = "save-sync"
            _need(key in ("add-clip", "add-clips", "review-area", "add-mask", "remove-mask",
                          "analyze", "save-annotation", "confirm-observation", "reject-observation",
                          "save-configuration", "save-sync", "relink", "reload", "merge"), "changed")
            # Check after full state validation and immediately before the write boundary.
            if sync_deadline is not None and self._clock() >= sync_deadline:
                return False
            before = revision
            write_verified = False
            self._recheck = None
            write_started = True
            revision = repository.write(game, "video", before, state, "video:" + key, expected_value=raw)
            _number(revision)
            actual_revision, actual = repository.read(game, "video")
            _need(revision in (before, before + 1) and actual_revision == revision
                  and _canonical(actual) == _canonical(state), "save_uncertain")
            # Keep the next write bound to the verified snapshot, never the mutable draft.
            raw = json.loads(_canonical(actual))
            write_verified = True
            self._revision = revision
            self._clear_observation()
            self._status = "saved"
            return True

        def current():
            clip = self._current(state)
            _need(clip is not None)
            return clip

        def index(text, size):
            _need(text.isascii() and text.isdecimal() and len(text) <= 4)
            i = int(text)
            _need(i < size)
            return i

        def no_payload():
            _need(not payload)

        def annotation_link(at):
            label = edits.get("annotation_label", "")
            correction = edits.get("annotation_value", "")
            if correction:
                values = _json(correction.encode("utf-8"))
            else:
                if not label and 0 <= self._selected["configuration"] < len(state["configurations"]):
                    label = state["configurations"][self._selected["configuration"]]["id"]
                config = next((c for c in state["configurations"] if c["id"] == label), None)
                _need(config is not None)
                values = {k: config[k] for k in ("binding_id", "object_id", "card_id")}
            return self._link(values, at, knowledge)

        def unique_annotation(book, evidence_id, link, clip_id, exclude=None):
            # OpenAI-Codex_AnnotationUniqueAX: Compare the complete effective link.
            if any(t.evidence_id == evidence_id and t.link == link and t.proposal_id != exclude
                   for t in book.confirmed_truths()):
                # Verify the current source and snapshot before reporting a duplicate.
                with self._storage.use(repository, game, clip_id):
                    latest, persisted = repository.read(game, "video")
                    _need(latest == revision and _canonical(persisted) == _canonical(raw), "changed")
                    raise _AnnotationExists()

        def verify_observation():
            selection = self._evidence_selection
            _fields(payload, "proposal_id receipt")
            _need(selection is not None and selection["repository"] is repository
                  and selection["game"] == game and payload["proposal_id"] == selection["proposal"]
                  and payload["receipt"] == selection["receipt"], "changed")
            latest, raw = repository.read(game, "video")
            _need(latest == revision == selection["revision"] and raw is not None, "changed")
            latest_state = _state(json.loads(_canonical(raw)))
            latest_knowledge = self._knowledge(repository, game)
            i, proposal, feature, book, projection = self._selected_projection(
                latest_state, latest_knowledge, language, latest)
            _need(value == str(i) and projection["receipt"] == payload["receipt"]
                  and self._moment_verified(game, book, self._current(latest_state), feature)
                  and self._review_bound(repository, self._current(latest_state)), "changed")
            return proposal, feature, book, projection

        try:
            # A new explicit session is required after an uncertain storage outcome.
            _need(self._storage_fault_for(repository, game) is None or action in ("refresh", "leave"),
                  "changed")
            if _invalid_sync(state):
                # Malformed legacy anchors remain inspectable but cannot be used for work.
                self._revoke()
                self._storage.revoke()
                self._local_features.clear()
                _need(requested_action in ("refresh", "leave", "select-sync"), "changed")
            if action in ("refresh", "leave"):
                no_payload()
                if action == "leave":
                    self._storage.revoke()
            elif action == "check-reference":
                _need(not reference_blocked and self._pending is None and self._storage_pending is None
                      and self._job is None and not self._uses and value == "", "busy")
                p = _fields(payload, "path")
                # This is a string comparison only. Storage verifies registered metadata
                # before opening the single explicitly requested file.
                path = _display_path(p["path"])
                _need(path and edits.get("transfer_path") == path, "changed")
                i = self._selected["storage"]
                _need(0 <= i < len(state["clips"]), "changed")
                target = state["clips"][i]
                _need(target["path"], "changed")
                self._inventory_context = (repository, game, revision, i, target["id"],
                                           target["path"], target["sha256"], self._area_revision)
                self._storage.check_reference(repository, game, target["id"], path, expected_revision=revision)
                self._status = "ready"
                extra["status"] = _MESSAGES["reference_checked"][_LANG.index(language)]
            elif action in ("review-delete", "review-unlink", "review-clear-cache", "review-recovery") or (
                    self._storage_pending and action in ("confirm-review", "cancel-review")):
                if self._uses or self._job is not None or self._size_job is not None:
                    self._status = "busy"  # Keep the decoder lease and accept its completion acknowledgement.
                else:
                    storage_pending = self._storage_pending
                    extra.update(self._storage_action(action, value, payload, repository, game, state, revision))
                    if (action == "confirm-review" and storage_pending is not None
                            and self._storage_pending is None):
                        try:
                            latest, committed = repository.read(game, "video")
                            _number(latest)
                            reread = _state(json.loads(_canonical(committed)) if committed is not None else _empty(),
                                            read_legacy_sync=True)
                            if self._status == "saved":
                                expected = json.loads(_canonical(state))
                                unlink = storage_pending["kind"] in ("delete_source", "unlink_reference")
                                if unlink:
                                    matches = [c for c in expected["clips"] if c["id"] == storage_pending["clip"]]
                                    _need(len(matches) == 1, "changed")
                                    matches[0]["path"], matches[0]["area"] = "", None
                                _need(latest == revision + int(unlink)
                                      and _canonical(reread) == _canonical(expected), "changed")
                            if latest != revision:
                                self._revoke()
                                self._selected = {k: -1 for k in self._selected}
                            revision, self._revision, state = latest, latest, reread
                        except Exception:
                            # A completed operation is never presented as saved without readback.
                            code = self._storage_fault_for(repository, game) or (
                                "save_uncertain" if storage_pending["kind"] == "clear_cache" else "recovery_required")
                            self._storage_fault(repository, game, code)
                            self._selected = {k: -1 for k in self._selected}
                            self._revision = None
                            state = _empty()
            elif action == "cancel-job":
                no_payload()
                if self._job:
                    job_id = self._job["job_id"]
                    self._uses[job_id]["cancelled"] = True
                    extra["job_control"] = {"job_id": job_id, "cancelled": True}
                    self._job = None
                self._status = "cancelled"
            elif action in ("pause", "resume"):
                no_payload()
                _need(self._job is not None and revision == self._job["revision"]
                      and self._live(game, self._current(state)), "changed")
                self._job["paused"] = action == "pause"
                self._status = "paused" if self._job["paused"] else "running"
                extra["job_control"] = {"job_id": self._job["job_id"], "paused": self._job["paused"]}
            elif action == "ingest":
                job = self._job
                _need(type(payload.get("job_id")) is str and
                      self._finish_use(game, payload["job_id"], "analysis"), "changed")
                if job is not None and job["job_id"] == payload["job_id"]:
                    self._job = None
                _need(job is not None and job["job_id"] == payload["job_id"] and not job["paused"] and revision == job["revision"]
                      and self._live(game, self._current(state)), "changed")
                p = _fields(payload, "job_id game_id clip_id clip_sha256 scope_id authorization_id rect masks review_budget complete processed_frames frames")
                _need(p["complete"] is True and all(_canonical(p[k]) == _canonical(job[k]) for k in
                      ("job_id", "game_id", "clip_id", "clip_sha256", "scope_id",
                       "authorization_id", "rect", "masks", "review_budget")))
                clip = current()
                _need(clip["id"] == job["clip_id"] and clip["sha256"] == job["clip_sha256"]
                      and clip["area"] is not None and clip["area"]["scope_id"] == job["scope_id"])
                frames = p["frames"]
                processed = _number(p["processed_frames"], (1 << 53) - 1)
                _need(processed > 0 and type(frames) is list and
                      len(frames) == min(processed, job["review_budget"]))
                parsed = tuple(Frame.from_dict(f) for f in frames)
                _need(all(clip["start"] <= f.at_ms < clip["end"] for f in parsed))
                _need(all(a.at_ms < b.at_ms for a, b in zip(parsed, parsed[1:])))
                if job.get("review_only") is True:
                    proof = job["proof"]
                    self._verify_recheck(proof, repository, game, state, revision)
                    _need(processed == proof["processed"] and
                          tuple((f.at_ms, _digest(f.to_dict())) for f in parsed)
                          == tuple((at, digest) for at, digest, _, _ in proof["frames"]), "changed")
                    self._analysis_counts = {"processed": processed, "retained": len(parsed)}
                    self._status = "analyzed"
                    extra.update(ingested=0, review_only=True, verified_proposals=list(proof["proposals"]))
                else:

                    book, features, model = _model(state)
                    existing = {(f.clip_id, f.frame.at_ms, f.scope_id): f for f in features}
                    added = 0
                    receipts = {}
                    created = []
                    for frame in parsed:
                        key = (clip["id"], frame.at_ms, job["scope_id"])
                        if key in existing:
                            _need(existing[key].frame == frame and
                                  [list(r) for r in existing[key].masks] == job["masks"])
                            f = existing[key]
                            _need(self._valid_window(book, clip, f), "changed")
                            receipts[game, f.clip_id, f.evidence_id] = self._feature_receipt(book, f)
                            continue
                        _need(len(state["features"]) < 256)
                        evidence_id = _new_id()
                        start, end = annotation_window(frame.at_ms, clip["start"], clip["end"])
                        book.add_evidence(Evidence(evidence_id, job["scope_id"], start, end))
                        f = FeatureEvidence(evidence_id, clip["id"], clip["sha256"], job["scope_id"],
                                            tuple(tuple(r) for r in job["masks"]), frame)
                        state["features"].append(_feature_data(f))
                        receipts[game, f.clip_id, f.evidence_id] = self._feature_receipt(book, f)
                        existing[key] = f
                        scope = book.get_scope(job["scope_id"])
                        prediction = model.predict(frame, scope, f.masks)
                        if prediction.status == "predicted":
                            link_values = dict(zip(("binding_id", "object_id", "card_id"), prediction.label))
                            try:
                                link = self._link(link_values, frame.at_ms, knowledge)
                            except ValueError:
                                link = None
                            if link is not None:
                                proposal = Proposal(_new_id(), evidence_id, "local_model", link)
                                book.add_proposal(proposal)
                                created.append(proposal.id)
                        added += 1
                    state["book"] = json.loads(book.to_json())
                    save()
                    # Publish only after the complete authorized batch was verified.
                    self._local_features.update(receipts)
                    if len(self._local_features) > 256:
                        live_ids = {f.evidence_id for f in _model(state)[1]}
                        self._local_features = {k: v for k, v in self._local_features.items() if k[2] in live_ids}
                    self._analysis_counts = {"processed": processed, "retained": len(parsed)}
                    self._status = "analyzed"
                    extra["ingested"] = added
                    manifest = tuple((f.at_ms, _digest(f.to_dict()),
                                      existing[clip["id"], f.at_ms, job["scope_id"]].evidence_id,
                                      receipts[game, clip["id"],
                                               existing[clip["id"], f.at_ms, job["scope_id"]].evidence_id])
                                     for f in parsed)
                    self._recheck = {"repository": repository, "game": game, "revision": revision,
                                     "epoch": self._area_revision, "area": _digest(self._area_key(game, clip)),
                                     "state": _digest(state), "processed": processed, "frames": manifest,
                                     "proposals": tuple(created), "budget": job["review_budget"]}
            else:
                _need(self._job is None and (not self._uses or action == "select-clip"
                      or action == "predict" and all(u["kind"] == "preview" and not u["cancelled"]
                                                    for u in self._uses.values())), "busy")
                if action == "clear-observation":
                    no_payload()
                    _need(value == "")
                    self._clear_observation()
                elif action == "select-observation":
                    self._clear_observation()
                    _fields(payload, "proposal_id")
                    book, _, _ = _model(state)
                    proposals = visible_proposals(book, state, current())
                    i = index(value, len(proposals))
                    _need(payload["proposal_id"] == proposals[i].id, "changed")
                    _, _, _, _, projection = self._project_observation(
                        state, knowledge, language, revision, proposals[i].id, repository)
                    self._selected["observation"] = i
                    self._evidence_selection = {"repository": repository, "game": game, "revision": revision,
                        "clip": current()["id"], "proposal": proposals[i].id, "receipt": projection["receipt"],
                        "language": language, "deadline": self._clock() + 120}
                elif action.startswith("select-"):
                    no_payload()
                    group = action[7:]
                    # OpenAI-Codex_SyncPreflightAM: A blocked selection cannot issue a receipt.
                    if group == "sync" and sync_blocked:
                        self._selected["sync"] = -1
                        raise ValueError("changed")
                    query = self._catalog_query.casefold()
                    catalog_size = sum(1 for table in knowledge.values() for key, name in table.items()
                                       if not query or query in (name + " " + key).casefold())
                    sizes = {"clip": len(state["clips"]), "configuration": len(state["configurations"]),
                             "catalog": catalog_size, "sync": len(state["sync"]),
                             "storage": len(state["clips"]), "mask": len(current()["masks"]) if group == "mask" else 0}
                    _need(group in sizes)
                    selected_index = index(value, sizes[group])
                    if group == "storage" and selected_index != self._selected[group]:
                        self._clear_reference_checks()
                    self._selected[group] = selected_index
                    if group == "sync" and not sync_blocked and not _invalid_sync(state):
                        row = state["sync"][selected_index]
                        # OpenAI-Codex_SyncDataAL: Selection expires without renewing on refresh.
                        self._sync_selection = (repository, game, revision, row["id"], _digest(row), self._clock() + 120, language)
                    if group == "clip":
                        self._selected["mask"] = -1
                        self._selected["observation"] = -1
                        self._position = 0.0
                elif action == "read-size":
                    no_payload()
                    _need(value == "")
                    clip = current()
                    if not self._size_matches(edits, clip):
                        self._revoke()
                        raise ValueError("changed")
                    job_id = _new_id()
                    self._acquire(repository, game, clip["id"], job_id, "preview")
                    self._size_job = job_id
                    extra["size_job"] = {"job_id": job_id, "game_id": game, "clip_id": clip["id"],
                                         "clip_sha256": clip["sha256"]}
                elif action == "seek":
                    no_payload()
                    position = float(value)
                    _need(math.isfinite(position) and 0 <= position <= 1)
                    self._position = position
                    clip = self._current(state)
                    if (self._live(game, clip) and all("region_" + edge in edits for edge in
                            ("left", "top", "right", "bottom"))
                            and _edges(edits, "region") == clip["area"]["rect"]):
                        area = clip["area"]
                        descriptor = {"job_id": _new_id(), "game_id": game, "clip_id": clip["id"],
                                      "clip_sha256": clip["sha256"], "scope_id": area["scope_id"],
                                      "authorization_id": area["authorization_id"], "rect": area["rect"],
                                      "masks": clip["masks"], "review_budget": 1}
                        self._acquire(repository, game, clip["id"], descriptor["job_id"], "preview")
                        extra["preview_job"] = json.loads(_canonical(descriptor))
                        extra["preview_at_ms"] = min(clip["end"] - 1, clip["start"]
                            + int(position * (clip["end"] - clip["start"])))
                elif action in ("add-clip", "add-clips"):
                    _need(value == "")
                    start, end = _time(edits.get("clip_start", "")), _time(edits.get("clip_end", ""))
                    _media_range(start, end)
                    single = action == "add-clip"
                    if single:
                        p = _fields(payload, "clip_sha256")
                        batch = {"clips": [{"path": edits.get("video_path", ""), "clip_sha256": p["clip_sha256"]}]}
                    else:
                        batch = _fields(payload, "clips")
                        _need("video_path" not in edits)
                    # Hold the exact newly selected sources through the single write.
                    attempted = False
                    try:
                        with self._storage.checked_batch(batch, repository=repository, game=game,
                                expected_revision=revision, start_ms=start, end_ms=end,
                                existing=state["clips"], single=single) as checked:
                            _need(len(checked) == len(batch["clips"]))
                            rows = []
                            for file, request in zip(checked, batch["clips"]):
                                _need(file.digest == _sha(request["clip_sha256"]))
                                rows.append({"id": _new_id(), "sha256": file.digest, "path": _display_path(file.path),
                                             "start": start, "end": end, "masks": [], "area": None})
                            first = len(state["clips"])
                            with self._storage.bind_checked_batch(repository, game, revision, rows, checked):
                                state["clips"].extend(rows)
                                _state(state)
                                attempted = True
                                save()
                    except Exception as exc:
                        if not attempted:
                            if isinstance(exc, StorageError):
                                code = ("busy" if exc.code == "source_in_use" else
                                        "invalid" if exc.code == "invalid_binding" else "changed")
                                raise ValueError(code) from None
                            raise
                        # A write may have committed. Never retry or bind this batch.
                        self._storage.revoke()
                        self._status = "save_uncertain"
                        _, committed = repository.read(game, "video")
                        state = _state(json.loads(_canonical(committed)) if committed is not None else _empty())
                        self._selected["clip"] = -1
                    else:
                        self._selected["clip"] = first
                elif action == "review-area":
                    clip = current()
                    _media_range(clip["start"], clip["end"])
                    if not payload:
                        self._revoke()
                    _need(clip["path"])
                    binding = self._storage.handle("info", repository=repository, game_id=game,
                                                   clip_id=clip["id"])
                    info = binding.get("info", {})
                    _need(binding.get("status") == "ok" and info.get("bound") is True
                          and info.get("path") == clip["path"] and type(info.get("bytes")) is int
                          and info["bytes"] > 0, "source_required")
                    if "video_path" in edits:
                        _need(edits["video_path"] == clip["path"])
                    if "clip_start" in edits or "clip_end" in edits:
                        _need(_time(edits.get("clip_start", "")) == clip["start"] and
                              _time(edits.get("clip_end", "")) == clip["end"])
                    rect = _edges(edits, "region")
                    x, y, w, h = rect
                    _need(all(x <= a and y <= b and a + c <= x + w and b + d <= y + h
                              for a, b, c, d in clip["masks"]))
                    detail = {"game_id": game, "clip_id": clip["id"], "clip_sha256": clip["sha256"],
                              "path": clip["path"], "start_ms": clip["start"], "end_ms": clip["end"],
                              "rect": rect, "masks": clip["masks"]}
                    def authorize():
                        book, _, _ = _model(state)
                        scope = AuthorizedScope(_new_id(), clip["id"], _new_id(), clip["start"], clip["end"], tuple(rect))
                        book.add_scope(scope)
                        clip["area"] = {"scope_id": scope.id, "authorization_id": scope.authorization_id, "rect": rect}
                        state["book"] = json.loads(book.to_json())
                        save()
                        self._permit = self._area_key(game, clip)
                        self._area_revision = (self._area_revision + 1) % 2147483647
                    confirmation, _ = self._confirm(action, detail, revision, payload, authorize)
                    if confirmation:
                        extra["confirmation"] = confirmation
                elif action in ("add-mask", "remove-mask"):
                    no_payload()
                    clip = current()
                    masks = clip["masks"]
                    if action == "add-mask":
                        rect = _edges(edits, "mask")
                        _need(len(masks) < 64 and rect not in masks)
                        masks.append(rect)
                    else:
                        masks.pop(index(value, len(masks)))
                    clip["area"] = None
                    self._selected["mask"] = -1
                    save()
                elif action == "analyze":
                    review_only = bool(payload)
                    if review_only:
                        _fields(payload, "review_only")
                        _need(not recheck_blocked and payload["review_only"] is True and value == ""
                              and self._recheck_ready(game, state, revision), "changed")
                    clip = current()
                    _media_range(clip["start"], clip["end"])
                    area = clip["area"]
                    _need(self._live(game, clip) and _edges(edits, "region") == area["rect"])
                    proof = self._recheck if review_only else None
                    if review_only:
                        self._recheck = None
                        self._verify_recheck(proof, repository, game, state, revision)
                        budget = proof["budget"]
                    else:
                        _need(len(state["features"]) < 256, "capacity")
                        budget = min(48, 256 - len(state["features"]))
                    self._recheck = None
                    self._analysis_counts = None
                    descriptor = {"job_id": _new_id(), "game_id": game, "clip_id": clip["id"],
                                  "clip_sha256": clip["sha256"], "scope_id": area["scope_id"],
                                  "authorization_id": area["authorization_id"], "rect": area["rect"],
                                  "masks": clip["masks"], "review_budget": budget}
                    self._acquire(repository, game, clip["id"], descriptor["job_id"], "analysis")
                    self._job = {**json.loads(_canonical(descriptor)), "revision": revision,
                                 "deadline": self._clock() + 1800, "paused": False}
                    if review_only:
                        self._job.update(review_only=True, proof=proof)
                        extra["review_only"] = True
                    self._status = "running"
                    extra["job"] = descriptor
                elif action == "predict":
                    clip = current()
                    book, features, model = _model(state)
                    if set(payload) == {"evidence_id"}:
                        feature = next((f for f in features if f.evidence_id == payload["evidence_id"]
                                        and f.clip_id == clip["id"] and f.clip_sha256 == clip["sha256"]), None)
                        _need(feature is not None)
                        frame, scope, masks = feature.frame, book.get_scope(feature.scope_id), feature.masks
                    else:
                        p = _fields(payload, "clip_id clip_sha256 scope_id authorization_id frame")
                        area = clip["area"]
                        _need(self._live(game, clip) and p["clip_id"] == clip["id"] and
                              p["clip_sha256"] == clip["sha256"] and p["scope_id"] == area["scope_id"]
                              and p["authorization_id"] == area["authorization_id"])
                        frame, scope = Frame.from_dict(p["frame"]), book.get_scope(area["scope_id"])
                        masks = tuple(tuple(r) for r in clip["masks"])
                    prediction = model.predict(frame, scope, masks)
                    label = prediction.label
                    if label is not None:
                        self._link(dict(zip(("binding_id", "object_id", "card_id"), label)),
                                   frame.at_ms, knowledge)
                    extra["prediction"] = {"status": prediction.status, "label": list(label) if label else None,
                                           "support": prediction.support}
                elif action == "save-annotation":
                    no_payload()
                    _need(value == "" and self._evidence_selection is None, "changed")
                    clip = current()
                    area = clip["area"]
                    _need(self._live(game, clip) and area is not None, "source_required")
                    frame_ms = _time(edits.get("annotation_time", ""))
                    book, features, _ = _model(state)
                    # New annotations never modify an existing proposal.
                    matches = [f for f in features if f.clip_id == clip["id"]
                               and f.clip_sha256 == clip["sha256"] and f.frame.at_ms == frame_ms
                               and f.scope_id == area["scope_id"] and [list(r) for r in f.masks] == clip["masks"]
                               and self._moment_verified(game, book, clip, f)]
                    _need(len(matches) == 1, "source_required")
                    evidence = book.get_evidence(matches[0].evidence_id)
                    _need(evidence is not None and evidence.scope_id == area["scope_id"], "changed")
                    at = align_input(frame_ms, evidence.start_ms, evidence.end_ms, edits.get("annotation_input_time", ""))
                    link = annotation_link(at)
                    unique_annotation(book, matches[0].evidence_id, link, clip["id"])
                    proposal = Proposal(_new_id(), matches[0].evidence_id, "manual", link)
                    book.add_proposal(proposal)
                    review = book.review(proposal.id, "local_user", "confirm", at)
                    state["book"] = json.loads(book.to_json())
                    with self._storage.review_guard(repository, game, clip["id"], revision, state,
                                                    review.proposal_id, review.sequence):
                        save()
                        self._attest(repository, game, clip["id"], review)
                elif action in ("confirm-observation", "reject-observation", "correct-observation"):
                    proposal, feature, book, projection = verify_observation()
                    link = effective_link(book, proposal)
                    if action == "correct-observation":
                        _need(projection["can_correct"] is True, "changed")
                        clip = current()
                        _need(self._live(game, clip), "source_required")
                        # The selected evidence supplies the frame; an optional draft must match it.
                        raw_time = edits.get("annotation_time", "")
                        _need(type(raw_time) is str and (raw_time == "" or _time(raw_time) == feature.frame.at_ms),
                              "changed")
                        evidence = book.get_evidence(proposal.evidence_id)
                        _need(evidence is not None and evidence.scope_id == feature.scope_id, "changed")
                        at = align_input(feature.frame.at_ms, evidence.start_ms, evidence.end_ms,
                                         edits.get("annotation_input_time", ""), correction=True,
                                         previous_input_ms=link.input_ms)
                        # Corrections require an explicit link, never a selected editor default.
                        _need(type(edits.get("annotation_value")) is str
                              and bool(edits["annotation_value"].strip()), "changed")
                        link = annotation_link(at)
                        decision = "correct"
                    elif action == "confirm-observation":
                        _need(projection["can_confirm"] is True, "changed")
                        self._link(dict(zip(("binding_id", "object_id", "card_id"),
                                            (link.binding_id, link.object_id, link.card_id))), link.input_ms, knowledge)
                        decision = "correct" if link != proposal.link else "confirm"
                    else:
                        decision = "reject"
                    if decision != "reject":
                        unique_annotation(book, feature.evidence_id, link, feature.clip_id, exclude=proposal.id)
                    review = book.review(proposal.id, "local_user", decision, link.input_ms,
                                         link if decision == "correct" else None)
                    state["book"] = json.loads(book.to_json())
                    with self._storage.review_guard(repository, game, feature.clip_id, revision, state,
                                                    review.proposal_id, review.sequence,
                                                    rejected=decision == "reject"):
                        # Recheck the visible receipt and knowledge after source verification.
                        verify_observation()
                        save()
                        if decision != "reject":
                            self._attest(repository, game, feature.clip_id, review)
                elif action == "save-configuration":
                    no_payload()
                    name = _text(edits.get("configuration_name", ""), 80)
                    _need(name.strip() and len(state["configurations"]) < 256)
                    values = _json(edits.get("configuration_value", "").encode("utf-8"))
                    self._link(values, 0, knowledge)
                    state["configurations"].append({"id": _new_id(), "name": name, **values})
                    save()
                elif action == "correct-sync":
                    no_payload()
                    _need(not sync_blocked and self._pending is None and self._storage_pending is None
                          and self._job is None and not self._uses and self._size_job is None, "changed")
                    _id(value)
                    i = self._selected["sync"]
                    _need(sync_attempt is not None and 0 <= i < len(state["sync"]), "changed")
                    selection, selected_index, epoch, evidence, observation_index = sync_attempt
                    _need(selection is not None and i == selected_index and self._area_revision == epoch
                          and (self._sync_selection is selection or
                               sync_expired and self._sync_selection is None), "changed")
                    row = state["sync"][i]
                    owner, selected_game, selected_revision, selected_id, selected_digest, deadline, selected_language = selection
                    _need(owner is repository and selected_game == game and selected_revision == revision
                          and selected_language == language and selected_id == value == row["id"]
                          and selected_digest == _digest(row)
                          and sum(r["id"] == value for r in state["sync"]) == 1, "changed")
                    source, target = (edits.get("sync_" + k + "_clip", "") for k in ("source", "target"))
                    _need((source, target) == (row["source"], row["target"]), "changed")
                    a, b = (_time(edits.get("sync_" + k + "_time", "")) for k in ("source", "target"))
                    clips = {c["id"]: c for c in state["clips"]}
                    updated = {**row, "source_ms": a, "target_ms": b}
                    _need(_sync_times(updated, clips) is not None)
                    _need((a, b) != (row["source_ms"], row["target_ms"]))
                    self._sync_selection = None
                    state["sync"][i] = updated
                    if save(sync_deadline=deadline):
                        # A verified write may retain the selection only until its original deadline.
                        if self._clock() < deadline:
                            self._sync_selection = (repository, game, revision, value, _digest(updated), deadline, language)
                    else:
                        # No write was entered. Revalidate the original snapshot before describing expiry.
                        state["sync"][i] = row
                        _need(not write_started and self._area_revision == epoch
                              and self._selected["sync"] == selected_index
                              and self._evidence_selection is evidence
                              and self._selected["observation"] == observation_index, "changed")
                        latest, committed = repository.read(game, "video")
                        _number(latest)
                        _need(latest == revision and _canonical(committed) == _canonical(raw), "changed")
                        if evidence is not None:
                            _need(evidence["repository"] is repository, "changed")
                            sync_expiry_evidence_view = self._selected_projection(state, knowledge, language, revision)[4]
                        self._selected["sync"] = -1
                        self._status = "sync_expired"
                elif action == "save-sync":
                    no_payload()
                    source, target = (edits.get("sync_" + k + "_clip", "") for k in ("source", "target"))
                    clips = {c["id"]: c for c in state["clips"]}
                    _need(source in clips and target in clips and source != target and len(state["sync"]) < 256)
                    a, b = (_time(edits.get("sync_" + k + "_time", "")) for k in ("source", "target"))
                    _need(clips[source]["start"] <= a < clips[source]["end"] and
                          clips[target]["start"] <= b < clips[target]["end"])
                    state["sync"].append({"id": _new_id(), "source": source, "target": target,
                                          "source_ms": a, "target_ms": b})
                    save()
                elif action == "relink":
                    clip = state["clips"][self._selected["storage"]] if self._selected["storage"] >= 0 else None
                    p = _fields(payload, "clip_sha256 path")
                    _need(clip is not None and p["clip_sha256"] == clip["sha256"] and _display_path(p["path"]))
                    with self._storage.relink_guard(repository, game, clip["id"], p["path"], p["clip_sha256"]):
                        clip["path"] = p["path"]
                        clip["area"] = None
                        save()
                        self._local_features.clear()
                elif action in ("export", "reload", "merge"):
                    path = _display_path(edits.get("transfer_path", ""))
                    _need(path)
                    if action == "export":
                        no_payload()
                        _need(value == "")
                        portable = _portable(state)
                        _, _, model = _model(portable)
                        body = {"format": "shadowplayer-video-v1", "game_id": game, "state": portable,
                                "model_sha256": hashlib.sha256(model.to_bytes()).hexdigest()}
                        data = _canonical({"body": body, "sha256": _digest(body)})
                        _need(len(data) <= _LIMIT)
                        # Export is game-wide and exclusive. An uncertain write is never retried.
                        try:
                            repository.write_export(path, data)
                            written = repository.read_import(path)
                            _need(type(written) is bytes and written == data)
                        except Exception:
                            self._status = "export_uncertain"
                        else:
                            # A missing binding does not establish that an original was deleted.
                            # Keep the verified portable file separate from a failed binding check.
                            try:
                                bound = self._storage.bind_result(repository, game, path)
                            except Exception:
                                bound = {}
                            if type(bound) is dict and bound.get("status") == "ok":
                                self._status = "saved"
                            elif (type(bound) is dict and bound.get("status") == "error"
                                  and bound.get("error") == "source_not_bound"):
                                self._status = "export_portable"
                            else:
                                self._status = "export_unbound"
                    else:
                        data = repository.read_import(path)
                        outer = _fields(_json(data), "body sha256")
                        body = _fields(outer["body"], "format game_id state model_sha256")
                        _need(outer["sha256"] == _digest(body) and body["format"] == "shadowplayer-video-v1"
                              and body["game_id"] == game)
                        imported = _state(body["state"])
                        _need(all(c["path"] == "" and c["area"] is None for c in imported["clips"]))
                        incoming_book, _, incoming = _model(imported)
                        for truth in incoming_book.confirmed_truths():
                            link = truth.link
                            self._link({"binding_id": link.binding_id, "object_id": link.object_id,
                                        "card_id": link.card_id}, link.input_ms, knowledge)
                        _need(hashlib.sha256(incoming.to_bytes()).hexdigest() == body["model_sha256"])
                        detail = {"game_id": game, "sha256": hashlib.sha256(data).hexdigest(), "path": path}
                        def merge():
                            _, _, existing_model = _model(state)
                            combined = existing_model.merge(incoming)
                            packed = json.loads(combined.to_bytes())["body"]
                            state["book"] = packed["book"]
                            state["features"] = [{k: v for k, v in f.items() if k != "sha256"}
                                                 for f in packed["features"]]
                            for group in ("clips", "configurations", "sync"):
                                by_id = {row["id"]: row for row in state[group]}
                                for row in imported[group]:
                                    old = by_id.get(row["id"])
                                    if old is not None:
                                        if group == "clips":
                                            _need(all(old[k] == row[k] for k in ("sha256", "start", "end")))
                                        else:
                                            _need(old == row)
                                    else:
                                        state[group].append(row)
                                        by_id[row["id"]] = row
                            save()
                            self._local_features.clear()
                            self._storage.revoke()
                            self._selected = {k: -1 for k in self._selected}
                        self._review_path = path
                        if payload and "trusted_sha256" in payload:
                            _fields(payload, "confirm trusted_sha256")
                            _need(payload["trusted_sha256"] == detail["sha256"], "changed")
                            payload = {"confirm": payload["confirm"]}
                        elif payload:
                            raise ValueError("untrusted_reviews")
                        confirmation, _ = self._confirm(action, detail, revision, payload, merge)
                        if confirmation:
                            confirmation["requires_trust_reviews"] = True
                            confirmation["trusted_sha256"] = detail["sha256"]
                            extra["confirmation"] = confirmation
                else:
                    raise ValueError("invalid")
        except Exception as exc:
            self._clear_reference_checks()
            if write_started:
                # Never retry a write or present an unverified result as saved.
                self._status = "unbound" if write_verified else "save_uncertain"
                self._local_features.clear()
                self._permit = None
                self._storage.revoke()
            elif isinstance(exc, _AnnotationExists):
                self._status = "annotation_exists"
            elif isinstance(exc, StorageError):
                # A newly selected relink target failed verification before any write.
                # It must not be reported as a missing previously bound source.
                self._status = ("busy" if exc.code == "source_in_use"
                                else "changed" if action == "relink"
                                else "source_required" if exc.code in ("source_not_bound", "file_identity")
                                else "changed")
            else:
                self._status = (str(exc) if str(exc) in ("changed", "capacity", "source_required", "busy")
                                else "invalid" if isinstance(exc, (ValueError, TypeError, KeyError,
                                    IndexError, OverflowError, UnicodeError, RecursionError)) else "changed")
            self._pending = None
            if requested_action == "correct-sync":
                self._sync_selection = None
            if action in ("select-observation", "confirm-observation", "reject-observation", "correct-observation"):
                self._clear_observation()
            extra = {}
            # Only a committed snapshot may replace the view after a failure.
            try:
                latest, committed = repository.read(game, "video")
                if latest != self._revision:
                    self._revoke()
                    self._local_features.clear()
                    self._storage.revoke()
                    self._selected = {k: -1 for k in self._selected}
                self._revision = latest
                state = _state(json.loads(_canonical(committed)) if committed is not None else _empty(), read_legacy_sync=True)
            except Exception:
                self._revoke()
                self._storage.revoke()
                self._selected = {k: -1 for k in self._selected}
                state = _empty()
                self._status = "save_uncertain" if write_started else "changed"
        else:
            mapping_ok = requested_action in ("refresh", "leave", "select-sync") and not extra
        view = self._view(state, knowledge, language, extra)
        read_only = _invalid_sync(state)
        view = self._storage_view(repository, game, state, language, view, read_only=read_only)
        # Projection may revoke evidence. Do not describe that case as a clean expiry.
        if self._status == "sync_expired" and (
                self._evidence_selection is not evidence or self._area_revision != epoch
                or _canonical(view["selected_evidence"]) != _canonical(sync_expiry_evidence_view)
                or view["status_code"] != "sync_expired"):
            self._status = "changed"
            view["status_code"] = "changed"
            view["status"] = _MESSAGES["changed"][_LANG.index(language)]
        if read_only:
            # Apply after storage projection so it cannot re-enable management actions.
            for key in ("can_edit", "can_analyze", "can_pause", "can_resume", "can_cancel",
                        "can_review", "can_configure", "can_transfer", "can_relink", "can_unlink",
                        "can_clear_cache", "can_delete_original", "region_authorized"):
                view[key] = False
            # Optional affirmative-only fields must be absent when disabled.
            view.pop("can_recheck", None)
            view["selected_evidence"] = None
            view["moments"] = []
            view["region_summary"] = ""
            # An outstanding decoder must still be joined before read-only status is emitted.
            if (mapping_ok and self._storage_fault_for(repository, game) is None
                    and view["sync_maps"] and view["verified"] is True
                    and not self._uses and not self._job and not self._size_job
                    and not self._pending and not self._storage_pending
                    and not self._permit and not self._evidence_selection):
                view["status_code"] = "mapping_read_only"
                view["status"] = _MAPPING_READ_ONLY[_LANG.index(language)]
                view["observations"] = []
                view["review_stage"] = 0
                view["review_kind"] = view["review_token"] = view["review_path"] = view["review_detail"] = ""
                view["analysis_counts"] = None
                view["busy"] = view["paused"] = False
                view["stop_jobs"] = []
                view["progress_label"] = ""
                view["progress"] = 0.0
                # This is a journal reminder only. A missing or failed reader stays conservative.
                try:
                    from shadowplayer_worker.workspace import video_registry
                    reminder = video_registry.mapping_needs_manual_recovery(repository, game, self._revision)
                    view["manual_recovery_required"] = reminder if type(reminder) is bool else True
                except Exception:
                    view["manual_recovery_required"] = True
            elif view["status_code"] not in ("invalid", "changed", "busy", "save_uncertain", "recovery_required", "unbound"):
                view["status_code"] = "changed"
                view["status"] = _MESSAGES["changed"][_LANG.index(language)]
        # OpenAI-Codex_RecheckStatusAP: The host accepts this capability only
        # on an idle ready/analyzed view. Keep the proof for a later refresh.
        if (view["status_code"] not in ("ready", "analyzed") or view["busy"] or view["paused"]
                or view["stop_jobs"] or "confirmation" in view):
            view.pop("can_recheck", None)
        return view

# OpenAI-Codex_SizeServiceU
