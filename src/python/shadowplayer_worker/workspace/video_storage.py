"""Pure storage accounting and removal planning for video learning.

All evidence is supplied by a trusted caller. This module performs no filesystem
operations and cannot remove files or establish that a receipt is authentic.
"""

# OpenAI-Codex_SourceCode01

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import ntpath
from pathlib import PurePosixPath, PureWindowsPath
import re


@dataclass(frozen=True)
class FileEvidence:
    """A previously inspected file; reparse covers the path and all ancestors."""

    path: str
    device: int
    inode: int
    size: int
    digest: str
    links: int
    regular: bool
    reparse: bool
    platform: str


@dataclass(frozen=True)
class VideoReference:
    reference_id: str
    source: FileEvidence
    cache: FileEvidence | None = None


@dataclass(frozen=True)
class ResultReceipt:
    """Caller-verified independent result and its successful readback checks."""

    file: FileEvidence
    expected_digest: str
    reloaded: bool
    export_checked: bool
    prediction_checked: bool
    storage_kind: str = ""
    result_id: str = ""
    revision: int = 0
    source_reference_id: str = ""
    source_digest: str = ""
    prediction_label: str = ""
    prediction_support: int = 0


@dataclass(frozen=True)
class SpaceUsage:
    references: int
    unique_sources: int
    source_bytes: int
    cache_bytes: int
    shared_sources: int


@dataclass(frozen=True)
class RemovalPlan:
    action: str
    reference_id: str
    plan_id: str
    affected_references: tuple[str, ...]
    blockers: tuple[str, ...]
    reclaim_upper_bound: int


@dataclass(frozen=True)
class Approval:
    plan_id: str
    stage: str
    confirmed: bool


# OpenAI-Codex_VideoPathsAO: Match ntpath's Windows component rules on older Python.
def _windows_reserved_fallback(part: str) -> bool:
    if part.endswith((" ", ".")) or any(ord(c) < 32 or c in '<>:"/\\|?*' for c in part):
        return True
    stem = part.partition(".")[0].rstrip(" ").upper()
    return (stem in {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
            or len(stem) == 4 and stem[:3] in {"COM", "LPT"} and stem[3] in "123456789¹²³")


def windows_component_valid(part: str) -> bool:
    """Validate one Windows name independent of the host operating system."""
    if (type(part) is not str or not part or part in (".", "..") or part.endswith((" ", "."))
            or "/" in part or "\\" in part or ":" in part):
        return False
    isreserved = getattr(ntpath, "isreserved", None)
    return not (isreserved(part) if callable(isreserved) else _windows_reserved_fallback(part))


def _path_key(file: FileEvidence) -> str:
    if not isinstance(file.path, str) or not file.path or "\0" in file.path:
        raise ValueError("invalid_path")
    if file.platform == "windows":
        path = PureWindowsPath(file.path)
        if not path.is_absolute() or not re.fullmatch(r"[A-Za-z]:", path.drive):
            raise ValueError("invalid_path")
        parts = file.path.replace("\\", "/").split("/")
        if any(not windows_component_valid(part) for part in path.parts[1:]):
            raise ValueError("invalid_path")
        key = str(path).casefold()
    elif file.platform == "posix":
        path = PurePosixPath(file.path)
        if not path.is_absolute() or file.path.startswith("//"):
            raise ValueError("invalid_path")
        parts = file.path.split("/")
        key = str(path)
    else:
        raise ValueError("invalid_platform")
    if any(part in (".", "..") for part in parts):
        raise ValueError("invalid_path")
    return key


def _identity(file: FileEvidence) -> tuple[str, int, int]:
    _path_key(file)
    if (type(file.device) is not int or file.device < 0
            or type(file.inode) is not int or file.inode <= 0
            or type(file.size) is not int or file.size < 0
            or type(file.links) is not int or file.links < 1
            or file.regular is not True or file.reparse is not False
            or not isinstance(file.digest, str)
            or re.fullmatch(r"[0-9a-f]{64}", file.digest) is None):
        raise ValueError("unverified_file")
    return file.platform, file.device, file.inode


def _inventory(references: tuple[VideoReference, ...]):
    ids = set()
    identities = {}
    paths = {}
    for ref in references:
        if (not isinstance(ref.reference_id, str) or not ref.reference_id
                or ref.reference_id in ids):
            raise ValueError("invalid_reference")
        ids.add(ref.reference_id)
        for file in (ref.source, ref.cache):
            if file is None:
                continue
            identity = _identity(file)
            path = (file.platform, _path_key(file))
            metadata = (file.size, file.digest, file.links)
            if path in paths and paths[path] != identity:
                raise ValueError("path_identity_changed")
            if identity in identities and identities[identity] != metadata:
                raise ValueError("file_evidence_changed")
            paths[path] = identity
            identities[identity] = metadata
    sources = {_identity(ref.source) for ref in references}
    caches = {_identity(ref.cache) for ref in references if ref.cache is not None}
    if sources & caches:
        raise ValueError("cache_is_source")
    return sources, caches, identities


def space_usage(references: tuple[VideoReference, ...]) -> SpaceUsage:
    """Count each known file identity once, including shared references."""
    sources, caches, identities = _inventory(references)
    counts = {identity: 0 for identity in sources}
    for ref in references:
        counts[_identity(ref.source)] += 1
    return SpaceUsage(len(references), len(sources),
                      sum(identities[key][0] for key in sources),
                      sum(identities[key][0] for key in caches),
                      sum(count > 1 for count in counts.values()))


def _result_valid(receipt: ResultReceipt | None, files: tuple[FileEvidence, ...]) -> bool:
    if receipt is None:
        return False
    try:
        identity = _identity(receipt.file)
        return (receipt.storage_kind == "sqlite"
                and type(receipt.result_id) is str
                and re.fullmatch(r"[0-9a-f]{32}", receipt.result_id) is not None
                and type(receipt.revision) is int and receipt.revision > 0
                and type(receipt.source_reference_id) is str and bool(receipt.source_reference_id)
                and type(receipt.source_digest) is str
                and re.fullmatch(r"[0-9a-f]{64}", receipt.source_digest) is not None
                and type(receipt.prediction_label) is str
                and 0 < len(receipt.prediction_label.strip()) <= 200
                and type(receipt.prediction_support) is int and receipt.prediction_support > 0
                and receipt.file.digest == receipt.expected_digest
                and receipt.reloaded is True and receipt.export_checked is True
                and receipt.prediction_checked is True
                and all(identity != _identity(file)
                        and (receipt.file.platform, _path_key(receipt.file))
                        != (file.platform, _path_key(file)) for file in files))
    except ValueError:
        return False


def result_available(receipt: ResultReceipt | None, original: FileEvidence | None = None) -> bool:
    """Validate supplied readback evidence without requiring the original to exist."""
    return (_result_valid(receipt, () if original is None else (original,))
            and (original is None or receipt.source_digest == original.digest))


def plan_removal(references: tuple[VideoReference, ...], reference_id: str,
                 action: str, receipt: ResultReceipt | None = None) -> RemovalPlan:
    """Describe unlink_reference, clear_cache or delete_source without executing it.

    A source shared by another reference, or with additional hard links, cannot
    be proposed for physical deletion. Byte estimates are upper bounds only.
    """
    if action not in ("unlink_reference", "clear_cache", "delete_source"):
        raise ValueError("invalid_action")
    _inventory(references)
    matches = [ref for ref in references if ref.reference_id == reference_id]
    if len(matches) != 1:
        raise ValueError("unknown_reference")
    ref = matches[0]
    target = ref.cache if action == "clear_cache" else ref.source
    blockers = []
    affected = (reference_id,)
    reclaim = 0
    if action != "unlink_reference":
        if target is not None:
            identity = _identity(target)
            affected = tuple(sorted(item.reference_id for item in references
                                    if any(file is not None and _identity(file) == identity
                                           for file in (item.source, item.cache))))
            if len(affected) > 1:
                blockers.append("shared_file")
            if target.links != 1:
                blockers.append("additional_links")
            if action == "delete_source":
                files = tuple(file for item in references for file in (item.source, item.cache)
                              if file is not None)
                if (not _result_valid(receipt, files)
                        or receipt.source_reference_id != reference_id
                        or receipt.source_digest != ref.source.digest):
                    blockers.append("independent_result_unverified")
            if not blockers:
                reclaim = target.size
    # Bind approvals to the full reviewed evidence, not just a displayed path.
    evidence = {"action": action, "reference_id": reference_id,
                "references": [asdict(item) for item in sorted(references, key=lambda r: r.reference_id)],
                "receipt": asdict(receipt) if receipt is not None else None}
    encoded = json.dumps(evidence, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return RemovalPlan(action, reference_id, sha256(encoded).hexdigest(), affected,
                       tuple(blockers), reclaim)


def confirmations_valid(plan: RemovalPlan, approvals: tuple[Approval, ...] = ()) -> bool:
    """Check ordered explicit approvals for a plan; cancellation is the default.

    Callers must re-plan with fresh evidence before checking. This is not a
    deletion authorization or an implementation of physical removal.
    """
    stages = ("review", "delete_source") if plan.action == "delete_source" else ("confirm",)
    if plan.blockers or len(approvals) != len(stages):
        return False
    return all(approval.plan_id == plan.plan_id and approval.stage == stage
               and approval.confirmed is True for approval, stage in zip(approvals, stages))
