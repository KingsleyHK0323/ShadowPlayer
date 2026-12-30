"""Pure projections for explicit, local video evidence review.

OpenAI-Codex_SourceCode03
OpenAI-Codex_MomentServiceX
OpenAI-Codex_TimingInsightZ
OpenAI-Codex_SavedPredictionAB
OpenAI-Codex_PredictionReview
OpenAI-Codex_PredictionBudget
OpenAI-Codex_ArchiveEvidenceAC
OpenAI-Codex_ReviewNamesAE
OpenAI-Codex_EvidenceTimingAZ
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata

from shadowplayer_worker.app.native_video_moments import annotation_window
from shadowplayer_worker.learning.video_learning import FeatureEvidence, VideoModel
from shadowplayer_worker.workspace.video_evidence import EvidenceBook, InputLink, Proposal, valid_link_id

_LANGUAGES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,95}", re.ASCII)
_GAME = re.compile(r"[0-9a-f]{32}", re.ASCII)
_SHA = re.compile(r"[0-9a-f]{64}", re.ASCII)
_KINDS = ("binding_id", "object_id", "card_id")
_LIMIT = 8 * 1024 * 1024
_WORDS = {
    "clip": ("Clip", "Clip", "片段", "片段", "片段"),
    "source": ("Source SHA-256", "Source SHA-256", "來源 SHA-256", "來源 SHA-256", "来源 SHA-256"),
    "scope": ("Authorized scope", "Authorised scope", "授權範圍", "授權範圍", "授权范围"),
    "authorization": ("Authorization", "Authorisation", "授權", "授權", "授权"),
    "range": ("Clip interval (ms)", "Clip interval (ms)", "片段範圍（毫秒）", "片段範圍（毫秒）", "片段范围（毫秒）"),
    "region": ("Region (x, y, width, height)", "Region (x, y, width, height)", "區域（x、y、寬、高）", "區域（x、y、寬、高）", "区域（x、y、宽、高）"),
    "masks": ("Masks (x, y, width, height)", "Masks (x, y, width, height)", "遮罩（x、y、寬、高）", "遮罩（x、y、寬、高）", "遮罩（x、y、宽、高）"),
    "time": ("Input time (ms)", "Input time (ms)", "輸入時間（毫秒）", "輸入時間（毫秒）", "输入时间（毫秒）"),
    "frame": ("Frame PTS (ms)", "Frame PTS (ms)", "畫面時間（毫秒）", "畫面時間（毫秒）", "画面时间（毫秒）"),
    "offset": ("Input minus frame (ms; earlier negative, later positive)", "Input minus frame (ms; earlier negative, later positive)", "輸入減畫面（毫秒；較早為負，較晚為正）", "輸入減畫面（毫秒；較早為負，較晚為正）", "输入减画面（毫秒；较早为负，较晚为正）"),
    "window": ("Available input window (ms, inclusive)", "Available input window (ms, inclusive)", "可標註輸入範圍（毫秒，含兩端）", "可標註輸入範圍（毫秒，含兩端）", "可标注输入范围（毫秒，含两端）"),
    "proposed": ("Original suggestion", "Original suggestion", "原建議", "原建議", "原建议"),
    "effective": ("Latest non-rejected link", "Latest non-rejected link", "最近未拒絕的關聯", "最近未拒絕的關聯", "最近未拒绝的关联"),
    "observed": ("Observed input", "Observed input", "觀察到的輸入", "觀察到的輸入", "观察到的输入"),
    "status": ("Review status", "Review status", "審閱狀態", "檢視狀態", "审阅状态"),
    "pending": ("Pending suggestion", "Pending suggestion", "待審建議", "待檢視建議", "待审建议"),
    "confirm": ("Confirmed truth", "Confirmed truth", "已確認真值", "已確認真值", "已确认真值"),
    "correct": ("Corrected truth", "Corrected truth", "已修正真值", "已修正真值", "已修正真值"),
    "reject": ("Rejected, not training truth", "Rejected, not training truth", "已拒絕，不作訓練真值", "已拒絕，不作訓練真值", "已拒绝，不作训练真值"),
    "history": ("Review count", "Review count", "審閱次數", "檢視次數", "审阅次数"),
    "binding_id": ("Binding", "Binding", "按鍵配置", "按鍵設定", "按键配置"),
    "object_id": ("Object", "Object", "物件", "物件", "对象"),
    "card_id": ("Card", "Card", "卡片", "卡片", "卡片"),
    "missing": ("Name unavailable", "Name unavailable", "名稱無法核實", "名稱無法核實", "名称无法核实"),
    "none": ("None", "None", "無", "無", "无"),
    "sync": ("Saved sync anchors (unverified, none selected)", "Saved sync anchors (unverified, none selected)", "已儲存同步錨點數（未核實、未選取）", "已儲存同步錨點數（未核實、未選取）", "已保存同步锚点数（未核实、未选择）"),
    "no_sync": ("No verified time conversion", "No verified time conversion", "無已核實的時間換算", "無已核實的時間換算", "无已核实的时间换算"),
}


def _need(condition):
    if not condition:
        raise ValueError("invalid_evidence")


def _canonical(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("ascii")


def _id(value):
    _need(type(value) is str and _ID.fullmatch(value))
    return value


def _number(value):
    _need(type(value) is int and 0 <= value <= (1 << 63) - 1)
    return value


def _rect(value):
    _need(type(value) in (list, tuple) and len(value) == 4)
    x, y, w, h = (_number(v) for v in value)
    _need(w > 0 and h > 0 and x + w <= 65535 and y + h <= 65535)
    return x, y, w, h


def _inside(rect, region):
    x, y, w, h = _rect(rect)
    a, b, c, d = _rect(region)
    return a <= x and b <= y and x + w <= a + c and y + h <= b + d


def _state_book(book, state):
    _need(type(book) is EvidenceBook and type(state) is dict
          and set(state) == {"version", "clips", "book", "features", "configurations", "sync"}
          and type(state["version"]) is int and state["version"] == 1)
    _need(_canonical(state["book"]) == book.to_json().encode("ascii"))
    _need(type(state["clips"]) is list and len(state["clips"]) <= 256)
    _need(type(state["features"]) is list and len(state["features"]) <= 256)
    _need(type(state["sync"]) is list and len(state["sync"]) <= 256)


def _clip_record(book, state, clip):
    _need(type(clip) is dict and set(clip) == {"id", "sha256", "path", "start", "end", "masks", "area"})
    cid = _id(clip["id"])
    matches = [c for c in state["clips"] if type(c) is dict and c.get("id") == cid]
    _need(len(matches) == 1 and _canonical(matches[0]) == _canonical(clip))
    _need(type(clip["sha256"]) is str and _SHA.fullmatch(clip["sha256"]))
    _need(_number(clip["start"]) < _number(clip["end"]) and type(clip["path"]) is str)
    _need(type(clip["masks"]) is list and len(clip["masks"]) <= 64)
    masks = tuple(_rect(r) for r in clip["masks"])
    _need(len(set(masks)) == len(masks))
    area = clip["area"]
    if area is not None:
        _need(type(area) is dict and set(area) == {"scope_id", "authorization_id", "rect"})
        scope = book.get_scope(_id(area["scope_id"]))
        _need(scope is not None and scope.clip_id == cid
              and scope.authorization_id == _id(area["authorization_id"])
              and scope.rect == _rect(area["rect"])
              and scope.start_ms == clip["start"] and scope.end_ms == clip["end"]
              and all(_inside(r, scope.rect) for r in masks))
    return masks


def _evidence(book, proposal, clip=None):
    _need(type(proposal) is Proposal and book.get_proposal(proposal.id) == proposal)
    evidence = book.get_evidence(proposal.evidence_id)
    _need(evidence is not None)
    scope = book.get_scope(evidence.scope_id)
    _need(scope is not None and scope.start_ms <= evidence.start_ms < evidence.end_ms <= scope.end_ms)
    _need(evidence.start_ms <= proposal.link.input_ms < evidence.end_ms)
    if clip is not None:
        _need(scope.clip_id == clip["id"] and scope.start_ms == clip["start"]
              and scope.end_ms == clip["end"])
    return evidence, scope


def visible_proposals(book, state, clip) -> tuple[Proposal, ...]:
    """Return only the selected clip's proposals in persisted order."""
    if clip is None:
        return ()
    try:
        _state_book(book, state)
        _clip_record(book, state, clip)
        result = []
        for raw in state["book"]["proposals"]:
            p = book.get_proposal(_id(raw["id"]))
            _need(p is not None)
            evidence, scope = _evidence(book, p)
            if scope.clip_id == clip["id"]:
                _evidence(book, p, clip)
                result.append(p)
        return tuple(result)
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, UnicodeError, RecursionError):
        raise ValueError("invalid_evidence") from None


def _effective(proposal, history):
    for review in reversed(history):
        if review.decision == "correct":
            return review.replacement
        if review.decision == "confirm":
            return proposal.link
    return proposal.link


def effective_link(book, proposal) -> InputLink:
    """Preserve the last correction even when a later review rejects it."""
    _need(type(book) is EvidenceBook)
    _evidence(book, proposal)
    return _effective(proposal, book.review_history(proposal.id))


def review_projection(book, proposals):
    """Project links and statuses in one review pass for a visible list."""
    _need(type(book) is EvidenceBook and type(proposals) is tuple)
    wanted = {}
    for p in proposals:
        _evidence(book, p)
        _need(p.id not in wanted)
        wanted[p.id] = p
    links = {key: p.link for key, p in wanted.items()}
    statuses = dict.fromkeys(wanted, "pending")
    for review in json.loads(book.to_json())["reviews"]:
        key = review["proposal_id"]
        if key not in wanted:
            continue
        decision = review["decision"]
        statuses[key] = decision
        if decision == "confirm":
            links[key] = wanted[key].link
        elif decision == "correct":
            links[key] = InputLink(**review["replacement"])
    return links, statuses


def _safe_name(value, kind):
    # Binding names retain their original limit; object and card names use
    # the same 200-character limit as their manually maintained records.
    limit = 128 if kind == "binding_id" else 200
    return (kind in _KINDS and type(value) is str and 0 < len(value) <= limit and value.strip() == value
            and all(ch.isprintable() and not unicodedata.category(ch).startswith("C")
                    and ch not in "/\\:" for ch in value))


def _link_text(link, knowledge, word):
    _need(type(link) is InputLink)
    parts = [f"{word('time')}: {link.input_ms}"]
    known = True
    for kind in _KINDS:
        key = getattr(link, kind)
        if key is None:
            parts.append(f"{word(kind)}: {word('none')}")
            continue
        _need(valid_link_id(kind, key))
        name = knowledge[kind].get(key)
        if not _safe_name(name, kind):
            known = False
            name = word("missing")
        parts.append(f"{word(kind)}: {name} [{key}]")
    return "; ".join(parts), known


def _feature_record(f):
    return {"evidence_id": f.evidence_id, "clip_id": f.clip_id, "clip_sha256": f.clip_sha256,
            "scope_id": f.scope_id, "masks": [list(r) for r in f.masks], "frame": f.frame.to_dict()}


def _feature_for(book, state, features, proposal, clip, evidence, scope):
    _need(type(features) is tuple and len(features) <= 256
          and all(type(f) is FeatureEvidence for f in features))
    _need(len({f.evidence_id for f in features}) == len(features))
    _need(_canonical([_feature_record(f) for f in features]) == _canonical(state["features"]))
    # The public model constructor checks scope geometry and evidence consistency.
    model = VideoModel(book, features)
    matches = [f for f in features if f.evidence_id == proposal.evidence_id]
    _need(len(matches) == 1)
    f = matches[0]
    legacy = (f.frame.at_ms, f.frame.at_ms + 1)
    window = annotation_window(f.frame.at_ms, scope.start_ms, scope.end_ms)
    _need(f.clip_id == clip["id"] and f.clip_sha256 == clip["sha256"] and f.scope_id == scope.id
          and (evidence.start_ms, evidence.end_ms) in (legacy, window))
    return f, model


def _anchors(book, state, clip_id):
    """Saved sync rows have no trust or explicit-selection provenance."""
    clips = {}
    for c in state["clips"]:
        _need(type(c) is dict)
        cid = _id(c.get("id"))
        _need(cid not in clips)
        clips[cid] = c
    rows = []
    seen = set()
    for row in state["sync"]:
        _need(type(row) is dict and set(row) == {"id", "source", "target", "source_ms", "target_ms"})
        rid = _id(row["id"])
        source, target = _id(row["source"]), _id(row["target"])
        _need(rid not in seen and source != target and source in clips and target in clips)
        seen.add(rid)
        a, b = _number(row["source_ms"]), _number(row["target_ms"])
        _need(_number(clips[source]["start"]) <= a < _number(clips[source]["end"])
              and _number(clips[target]["start"]) <= b < _number(clips[target]["end"]))
        if clip_id in (source, target):
            rows.append((source, a, target, b))
    return rows


_TIMING = (
    "Human annotation timing (not measured key presses; equal may be the default): "
    "earlier={earlier}, same={same}, later={later}, range={low:+d}..{high:+d} ms",
    "Human annotation timing (not measured key presses; equal may be the default): "
    "earlier={earlier}, same={same}, later={later}, range={low:+d}..{high:+d} ms",
    "人工標註時間比較（非實際按鍵量測，同刻可能是預設時間）："
    "較早={earlier}，同刻={same}，較晚={later}，範圍={low:+d}..{high:+d} 毫秒",
    "人工標註時間比較（非實際按鍵量測，同刻可能是預設時間）："
    "較早={earlier}，同刻={same}，較晚={later}，範圍={low:+d}..{high:+d} 毫秒",
    "人工标注时间比较（非实际按键测量，同刻可能是默认时间）："
    "较早={earlier}，同刻={same}，较晚={later}，范围={low:+d}..{high:+d} 毫秒",
)


# OpenAI-Codex_EvidenceTimingAZ: Timing describes a reviewed timestamp, not visual causality.
_CURRENT_TIMING = (
    ("This session's verified, human-reviewed input time is {ms} ms earlier than this frame (visual attribution unverified).",
     "This session's verified, human-reviewed input time is {ms} ms later than this frame (visual attribution unverified).",
     "This session's verified, human-reviewed input time is simultaneous with this frame (visual attribution unverified)."),
    ("This session's verified, human-reviewed input time is {ms} ms earlier than this frame (visual attribution unverified).",
     "This session's verified, human-reviewed input time is {ms} ms later than this frame (visual attribution unverified).",
     "This session's verified, human-reviewed input time is simultaneous with this frame (visual attribution unverified)."),
    ("本次核對的人工覆核輸入時間比此畫面早 {ms} 毫秒（未核實畫面歸屬）。",
     "本次核對的人工覆核輸入時間比此畫面晚 {ms} 毫秒（未核實畫面歸屬）。",
     "本次核對的人工覆核輸入時間與此畫面同時（未核實畫面歸屬）。"),
    ("本次核對的人工檢視輸入時間比此畫面早 {ms} 毫秒（未核實畫面歸屬）。",
     "本次核對的人工檢視輸入時間比此畫面晚 {ms} 毫秒（未核實畫面歸屬）。",
     "本次核對的人工檢視輸入時間與此畫面同時（未核實畫面歸屬）。"),
    ("本次核对的人工审核输入时间比此画面早 {ms} 毫秒（未核实画面归属）。",
     "本次核对的人工审核输入时间比此画面晚 {ms} 毫秒（未核实画面归属）。",
     "本次核对的人工审核输入时间与此画面同时（未核实画面归属）。"),
)
_SAVED_REVIEW = (
    "Saved review only; current association not verified.",
    "Saved review only; current association not verified.",
    "僅為已儲存覆核；未核實本次關聯。",
    "僅為已儲存檢視；未核實本次關聯。",
    "仅为已保存审核；未核实本次关联。",
)


def _confirmed_timing_line(book, proposal, history, link, frame_ms, language, verified):
    if not history or history[-1].decision not in ("confirm", "correct"):
        return None
    index = _LANGUAGES.index(language)
    latest = history[-1]
    if verified is not True or latest.reviewer_id != "local_user":
        return _SAVED_REVIEW[index]
    truths = [t for t in book.confirmed_truths()
              if t.proposal_id == proposal.id and t.evidence_id == proposal.evidence_id
              and t.review_sequence == latest.sequence and t.link == link]
    if len(truths) != 1:
        return _SAVED_REVIEW[index]
    delta = link.input_ms - frame_ms
    direction = 0 if delta < 0 else 1 if delta > 0 else 2
    return _CURRENT_TIMING[index][direction].format(ms=abs(delta))
def _timing_counts(book, state, features, clip, scope, selected_link):
    """Compare recorded local reviews, never sync anchors or predicted inputs."""
    if selected_link.binding_id is None:
        return None
    by_evidence = {f.evidence_id: f for f in features}
    latest = {r["proposal_id"]: r for r in state["book"]["reviews"]}
    target = tuple(getattr(selected_link, k) for k in _KINDS)
    at_times = {}
    for truth in book.confirmed_truths():
        review = latest.get(truth.proposal_id)
        if (review is None or review["sequence"] != truth.review_sequence
                or review["reviewer_id"] != "local_user"
                or review["decision"] not in ("confirm", "correct")):
            continue
        f = by_evidence.get(truth.evidence_id)
        if (f is None or f.clip_id != clip["id"] or f.clip_sha256 != clip["sha256"]
                or f.scope_id != scope.id or f.masks != tuple(tuple(r) for r in clip["masks"])):
            continue
        evidence = book.get_evidence(truth.evidence_id)
        at = f.frame.at_ms
        if (evidence is None or evidence.scope_id != scope.id
                or not scope.start_ms <= at < scope.end_ms
                or (evidence.start_ms, evidence.end_ms) not in (
                    (at, at + 1), annotation_window(at, scope.start_ms, scope.end_ms))
                or not evidence.start_ms <= truth.link.input_ms < evidence.end_ms):
            continue
        label = tuple(getattr(truth.link, k) for k in _KINDS)
        # Keep conflicting labels and offsets until the entire timestamp is checked.
        at_times.setdefault(at, set()).add((label, truth.link.input_ms - at))
    offsets = []
    for values in at_times.values():
        if len(values) == 1:
            label, offset = next(iter(values))
            if label == target:
                offsets.append(offset)
    if len(offsets) < 2:
        return None
    return {"earlier": sum(v < 0 for v in offsets), "same": sum(v == 0 for v in offsets),
            "later": sum(v > 0 for v in offsets), "low": min(offsets), "high": max(offsets)}


def _append_timing(description, line):
    # Optional information must never displace an otherwise valid review.
    if line is None or len(description) + 1 + len(line) > 4096:
        return description
    return description + "\n" + line

# Saved frame measurements describe the whole image only. No media is opened.
_FRAME_LINES = (
    "Saved image change {change}; whole-image shift estimate (x, y): {motion}. "
    "Not object or key detection or speed; first-frame zero does not imply a still game.",
    "Saved image change {change}; whole-image shift estimate (x, y): {motion}. "
    "Not object or key detection or speed; first-frame zero does not imply a still game.",
    "已儲存畫面變化 {change}；整幅畫面位移估算（x、y）：{motion}。非物件或按鍵偵測，亦非速度；首幀為零不代表遊戲靜止。",
    "已儲存畫面變化 {change}；整幅畫面位移估算（x、y）：{motion}。非物件或按鍵偵測，亦非速度；首幀為零不代表遊戲靜止。",
    "已保存画面变化 {change}；整幅画面位移估算（x、y）：{motion}。并非物体或按键检测，也不是速度；首帧为零不代表游戏静止。",
)
_NO_MOTION = ("no displacement estimate", "no displacement estimate",
              "無位移估算", "無位移估算", "无位移估算")


def _saved_frame_line(frame, language):
    # The caller has already validated the saved Frame through _feature_for.
    index = _LANGUAGES.index(language)
    change = f"{frame.change_milli // 1000}.{frame.change_milli % 1000:03d}"
    motion = (_NO_MOTION[index] if frame.dx is None else
              f"{frame.dx:+d}, {frame.dy:+d} px")
    return _FRAME_LINES[index].format(change=change, motion=motion)



# These labels describe suggestions only. The model never receives the selected
# proposal's link as an inference input.
_PREDICTION_WORDS = {
    "replay": ("Saved replay", "Saved replay", "已儲存重播", "已儲存重播", "已保存重放"),
    "other": ("Other sources", "Other sources", "其他來源", "其他來源", "其他来源"),
    "original": ("may include original samples", "may include original samples",
                 "可能包含原樣本", "可能包含原樣本", "可能包含原样本"),
    "predicted": ("suggestion", "suggestion", "建議", "建議", "建议"),
    "insufficient": ("insufficient", "insufficient", "資料不足", "資料不足", "数据不足"),
    "unfamiliar": ("unfamiliar", "unfamiliar", "場景陌生", "場景陌生", "场景陌生"),
    "conflict": ("conflict", "conflict", "資料衝突", "資料衝突", "数据冲突"),
    "unavailable": ("unavailable", "unavailable", "無法使用", "無法使用", "无法使用"),
    "shortened": ("details shortened to fit", "details shortened to fit",
                  "因篇幅縮短明細", "因篇幅縮短明細", "因篇幅缩短明细"),
    "identity": ("Counted by distinct file SHA-256; re-recordings or re-encodes may be the same session",
                 "Counted by distinct file SHA-256; re-recordings or re-encodes may be the same session",
                 "按不同檔案 SHA-256 計數；翻錄或重新編碼可能來自同一場次",
                 "按不同檔案 SHA-256 計數；翻錄或重新編碼可能來自同一場次",
                 "按不同文件 SHA-256 计数；翻录或重新编码可能来自同一场次"),
    "support": ("support", "support", "支持數", "支持數", "支持数"),
    "sources": ("sources", "sources", "來源數", "來源數", "来源数"),
    "estimate": ("estimated human annotation offset (ms; not measured)", "estimated human annotation offset (ms; not measured)",
                 "標註偏移估計（毫秒）", "標註偏移估計（毫秒）", "标注偏移估计（毫秒）"),
}


def _prediction_line(result, *, other, knowledge, language, compact=False):
    index = _LANGUAGES.index(language)
    word = lambda key: _PREDICTION_WORDS[key][index]
    name = lambda key: _WORDS[key][index]
    heading = word("other" if other else "replay")
    status = getattr(result, "status", None)
    label = getattr(result, "label", None)
    count = getattr(result, "sources" if other else "support", None)
    offset = getattr(result, "offset_ms", None) if other else None
    valid = (type(status) is str and status in ("predicted", "insufficient", "unfamiliar", "conflict")
             and type(count) is int and 0 <= count <= 256
             and (offset is None or (status == "predicted" and type(offset) is int
                                     and -1000 <= offset <= 1000)))
    if status == "predicted":
        valid = (valid and type(label) is tuple and len(label) == len(_KINDS)
                 and all(v is None or valid_link_id(kind, v) for kind, v in zip(_KINDS, label)))
    else:
        valid = valid and label is None
    parts = [heading, word(status) if valid else word("unavailable")]
    if not other:
        parts.append(word("original"))
    if not valid:
        if other:
            parts.append(word("identity"))
            if compact:
                parts.append(word("shortened"))
        return " · ".join(parts)
    if label is not None and not compact:
        for kind, key in zip(_KINDS, label):
            value = name("none") if key is None else knowledge[kind].get(key)
            if key is not None and not _safe_name(value, kind):
                value = name("missing")
            parts.append(f"{name(kind)}: {value}")
    parts.append(f"{word('sources' if other else 'support')}: {count}")
    if other:
        parts.append(word("identity"))
        if compact:
            parts.append(word("shortened"))
    if not compact and offset is not None and label is not None and label[0] is not None:
        parts.append(f"{word('estimate')}: {offset:+d}")
    return " · ".join(parts)


def _saved_prediction_lines(model, feature, scope, knowledge, language):
    # No media access or selected label is needed. Missing API is explicit so
    # an older engine cannot prevent the existing review from being bound.
    replay = model.predict(feature.frame, scope, feature.masks)
    predict_other = getattr(model, "predict_other_sources", None)
    independent = None
    if callable(predict_other):
        try:
            independent = predict_other(feature.evidence_id)
        except ValueError:
            pass
    def lines(compact):
        return (_prediction_line(replay, other=False, knowledge=knowledge, language=language, compact=compact),
                _prediction_line(independent, other=True, knowledge=knowledge, language=language, compact=compact))

    return lines(False), lines(True)


def _append_predictions(description, full, compact):
    # Preserve every existing review and timing character. The shorter pair
    # drops only optional prediction detail, never review evidence.
    for pair in (full, compact):
        result = _append_timing(description, "\n".join(pair))
        if result != description:
            return result
    return description



def selected_evidence(*, book, state, features, clip, proposal, knowledge,
                      language, game_id, revision, locally_verified=False) -> dict:
    """Build a bounded display and a comparison receipt for one selected proposal.

    The caller must re-read the same game and revision before using the receipt.
    Set locally_verified only after checking the live game, revision, source,
    authorization, scope, masks and evidence in the host session.
    The repository supplies the verified game association and authorization.
    """
    try:
        _need(type(language) is str and language in _LANGUAGES)
        _need(type(game_id) is str and _GAME.fullmatch(game_id) and _number(revision) > 0)
        _state_book(book, state)
        _need(type(knowledge) is dict and set(knowledge) == set(_KINDS)
              and all(type(knowledge[k]) is dict for k in _KINDS))
        masks = _clip_record(book, state, clip)
        evidence, scope = _evidence(book, proposal, clip)
        f, model = _feature_for(book, state, features, proposal, clip, evidence, scope)
        history = book.review_history(proposal.id)
        link = _effective(proposal, history)
        _need(evidence.start_ms <= link.input_ms < evidence.end_ms)
        status = history[-1].decision if history else "pending"
        word = lambda key: _WORDS[key][_LANGUAGES.index(language)]
        original_text, original_known = _link_text(proposal.link, knowledge, word)
        effective_text, effective_known = _link_text(link, knowledge, word)
        start, end = annotation_window(f.frame.at_ms, evidence.start_ms, evidence.end_ms)
        lines = [
            f"{word('frame')}: {f.frame.at_ms}",
            f"{word('offset')}: {link.input_ms - f.frame.at_ms:+d}",
            f"{word('window')}: {start}..{end - 1}",
            f"{word('clip')}: {clip['id']}",
            f"{word('source')}: {clip['sha256']}",
            f"{word('range')}: {clip['start']}–{clip['end']}",
            f"{word('scope')}: {scope.id}; {word('authorization')}: {scope.authorization_id}",
            f"{word('region')}: {', '.join(map(str, scope.rect))}",
            f"{word('masks')}: " + ("; ".join(", ".join(map(str, r)) for r in f.masks) or word("none")),
            f"{word('status')}: {word(status)}; {word('history')}: {len(history)}",
            f"{word('proposed')}: {original_text}",
            f"{word('effective')}: {effective_text}",
        ]
        known = original_known and effective_known
        for observed in evidence.observations:
            detail, complete = _link_text(observed, knowledge, word)
            known = known and complete
            lines.append(f"{word('observed')}: {detail}")
        anchors = _anchors(book, state, clip["id"])
        if anchors:
            lines.append(f"{word('sync')}: {len(anchors)}")
        # Imported sync rows carry no verified selection or trust provenance.
        lines.append(word("no_sync"))
        description = "\n".join(lines)
        _need(len(description) <= 4096)
        area = clip["area"]
        can_correct = (known and area is not None and area["scope_id"] == scope.id
                       and area["authorization_id"] == scope.authorization_id
                       and _rect(area["rect"]) == scope.rect and masks == f.masks
                       and start <= link.input_ms < end)
        # A saved area is not proof of a live authorization.
        confirmed_line = _confirmed_timing_line(
            book, proposal, history, link, f.frame.at_ms, language, locally_verified is True and can_correct)
        description = _append_timing(description, confirmed_line)
        # Only the selected current scope can contribute historical comparisons.
        counts = (_timing_counts(book, state, features, clip, scope, link)
                  if can_correct else None)
        line = (_TIMING[_LANGUAGES.index(language)].format(**counts)
                if counts is not None else None)
        description = _append_timing(description, line)
        full, compact = _saved_prediction_lines(model, f, scope, knowledge, language)
        description = _append_predictions(description, full, compact)
        description = _append_timing(description, _saved_frame_line(f.frame, language))
        state_bytes = _canonical(state)
        _need(len(state_bytes) <= _LIMIT)
        receipt = hashlib.sha256(_canonical({
            "game_id": game_id, "revision": revision, "state_sha256": hashlib.sha256(state_bytes).hexdigest(),
            "proposal_id": proposal.id, "clip_id": clip["id"], "language": language,
            "description": description, "can_confirm": known, "can_correct": can_correct,
        })).hexdigest()
        return {"proposal_id": proposal.id, "clip_id": clip["id"], "receipt": receipt,
                "description": description, "can_confirm": known, "can_correct": can_correct}
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, UnicodeError, RecursionError):
        raise ValueError("invalid_evidence") from None
