#!/usr/bin/env python3
"""Offline artifact verification for the ShadowPlayer five-video release."""
# Modified by: OpenAI-Codex_Website02

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from fractions import Fraction
from io import BytesIO
from pathlib import Path, PurePosixPath


FPS = 60
MODIFIED_BY = "OpenAI-Codex_candidate_quality_review"
MANIFEST_MODIFIED_BY = "OpenAI-Codex"
SLUGS = {
    "01-tour": "shadowplayer_01_project-tour_v1",
    "02-website": "shadowplayer_02_website-walkthrough_v1",
    "03-trailer": "shadowplayer_03_app-trailer_v1",
    "04-tutorial": "shadowplayer_04_app-tutorial_v1",
    "05-hero": "shadowplayer_05_hero-loop_v1",
}
MAX_SECONDS = {"01-tour": 300, "02-website": 210, "03-trailer": 75, "04-tutorial": 600}
CHAPTER_SLUGS = {"01-tour", "02-website", "04-tutorial"}
BLACK_PIX_THRESHOLD = 0.02
BLACK_PICTURE_THRESHOLD = 0.995
BLACK_MIN_SECONDS = 0.25
FREEZE_MIN_SECONDS = 5.0
SILENCE_DB = -55.0
SILENCE_MIN_SECONDS = 3.0
AUDIO_LUFS_MIN = -28.0
AUDIO_LUFS_MAX = -26.0
MAX_SCENES = 2000
MAX_SAMPLES = 4096
PUBLIC_VIDEO_IDS = ("SP44-01", "SP44-02", "SP44-03", "SP44-04", "SP44-05")
SLUG_PUBLIC_IDS = dict(zip(SLUGS, PUBLIC_VIDEO_IDS, strict=True))
WATERMARK_ROWS = 16
WATERMARK_COLUMNS = 30
WATERMARK_SAMPLE_COUNT = 15
WATERMARK_MIN_SAMPLES = 9
WATERMARK_MAX_SAMPLES = 17
WATERMARK_CONTRAST_CLIP = 2.0
WATERMARK_MIN_SCORE = 0.12
WATERMARK_MIN_MARGIN = 0.06
WATERMARK_MIN_WINNER_FRACTION = 0.60
WATERMARK_FRAME_WIDTH = 1920
WATERMARK_FRAME_HEIGHT = 1080
WATERMARK_GRID_HEIGHT = 1024
VISIBLE_MARK_REGION = (1744, 22, 112, 112)
VISIBLE_MARK_CONTRAST = 16.0
VISIBLE_MARK_FRACTION = 0.25
MAX_READ_ID_BYTES = 100_000_000
MAX_READ_ID_FRAMES = 36_000
SOURCE_FILES = (
    ".gitattributes",
    "package.json",
    "shared/kit.jsx",
    "01-tour/index.jsx",
    "01-tour/script.md",
    "01-tour/storyboard.json",
    "02-website/index.jsx",
    "02-website/script.md",
    "02-website/storyboard.json",
    "02-website/captures.json",
    "03-trailer/index.jsx",
    "03-trailer/script.md",
    "03-trailer/storyboard.json",
    "04-tutorial/index.jsx",
    "04-tutorial/script.md",
    "04-tutorial/storyboard.json",
    "05-hero/index.jsx",
    "05-hero/script.md",
    "05-hero/storyboard.json",
    "tools/guard.py",
    "tools/render.mjs",
    "tools/score.py",
    "tools/verify.py",
)


class VerificationError(Exception):
    """A bounded, user-facing verification failure."""


def _failure_code(exc: BaseException) -> str:
    if isinstance(exc, VerificationError):
        return "verification_failed"
    if isinstance(exc, OSError):
        return "filesystem_error"
    if isinstance(exc, (TypeError, KeyError)):
        return "invalid_structure"
    if isinstance(exc, OverflowError):
        return "numeric_limit"
    if isinstance(exc, ValueError):
        return "invalid_value"
    return "unexpected_error"


def _safe_failure(exc: BaseException) -> str:
    code = _failure_code(exc)
    if isinstance(exc, OSError):
        return f"{code}: filesystem access failed."
    if isinstance(exc, TypeError):
        return f"{code}: input structure is invalid."
    if isinstance(exc, KeyError):
        return f"{code}: required structure is missing."
    if isinstance(exc, OverflowError):
        return f"{code}: numeric value exceeds the supported range."
    if isinstance(exc, ValueError):
        return f"{code}: input value is invalid."
    if not isinstance(exc, VerificationError):
        return f"{code}: verification operation failed."
    message = " ".join(str(exc).replace("\x00", " ").splitlines())
    message = re.sub(
        r"(?i)\b(api[-_ ]?key|token|password|secret|authorization|bearer)\b\s*[:=]\s*(?:bearer\s+)?[^\s,;]+",
        r"\1=[redacted]",
        message,
    )
    message = re.sub(r"(?i)\bbearer\s+[^\s,;]+", "Bearer [redacted]", message)
    message = re.sub(r"(?i)(Invalid [^:]{1,80}:)\s+[^,;]+", r"\1 [value omitted]", message)
    message = re.sub(r"(?s)(?:::|##\[).*", "[instruction removed]", message)
    message = re.sub(r"https?://[^\s]+", "[url]", message, flags=re.IGNORECASE)
    message = re.sub(r"(?<![\w])/(?:[\w.-]+/)*[\w.-]+", "[path]", message)
    message = re.sub(r"\b[A-Za-z]:[\\/][^,;]+", "[path]", message)
    message = re.sub(r"(?<![\w])(?:\.\.?[\\/]|[\w.-]+[\\/])[\w./\\-]+", "[path]", message)
    message = re.sub(r"(?i)\b[\w.-]+\.(?:mp4|webm|vtt|webp|json|mjs|py|md|jsx)\b", "[artifact]", message)
    message = re.sub(r"\s+", " ", message).strip(" .")
    if not message:
        message = "No safe detail available."
    return f"{code}: {message[:220]}"


def _emit_failure(scope: str, details: list[str]) -> None:
    summary = " | ".join(details)
    if len(summary) > 520:
        summary = summary[:517] + "..."
    print(f"verify {scope}: {summary}", file=sys.stderr)



def _source_commit() -> str:
    value = os.environ.get("GITHUB_SHA", "")
    if not re.fullmatch(r"[0-9a-f]{40}", value):
        raise VerificationError("GITHUB_SHA must be a full lowercase 40-character commit id")
    return value


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def _write_json_atomic(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = _json_bytes(value)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink()
        except FileNotFoundError:
            pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _inside(path: Path, root: Path) -> Path:
    root_real = root.resolve(strict=True)
    path_real = path.resolve(strict=True)
    try:
        path_real.relative_to(root_real)
    except ValueError as exc:
        raise VerificationError(f"Path escapes its allowed directory: {path}") from exc
    current = path
    while current != root and current != current.parent:
        if current.is_symlink():
            raise VerificationError(f"Symbolic links are not allowed in artifact paths: {current}")
        current = current.parent
    return path_real


def _artifact_path(root: Path, relative: str) -> Path:
    if not isinstance(relative, str) or not relative or "\\" in relative:
        raise VerificationError("Artifact path must be a non-empty POSIX relative path")
    item = PurePosixPath(relative)
    if item.is_absolute() or any(part in ("", ".", "..") for part in item.parts):
        raise VerificationError(f"Unsafe artifact path: {relative}")
    return _inside(root.joinpath(*item.parts), root)


def _require_file(path: Path, root: Path | None = None) -> Path:
    if root is not None:
        path = _inside(path, root)
    if not path.is_file():
        raise VerificationError(f"Required file is missing: {path}")
    if path.stat().st_size <= 0:
        raise VerificationError(f"Required file is empty: {path}")
    return path


def _file_record(path: Path, root: Path) -> dict[str, object]:
    path = _require_file(path, root)
    return {"path": path.relative_to(root.resolve()).as_posix(), "bytes": path.stat().st_size, "sha256": _sha256(path)}


def _run(command: list[str], timeout: float, *, capture: bool = True) -> subprocess.CompletedProcess[bytes]:
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            check=False,
            timeout=timeout,
            shell=False,
        )
    except FileNotFoundError as exc:
        raise VerificationError(f"Required executable is unavailable: {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise VerificationError(f"Media check exceeded its {timeout:g}s time limit: {command[0]}") from exc
    if result.returncode != 0:
        raise VerificationError(f"Media check failed with exit code {result.returncode}: {command[0]}")
    return result


def _tool_version(command: str) -> str:
    result = _run([command, "-version"], 10)
    first = (result.stdout or result.stderr).decode("utf-8", "replace").splitlines()
    return first[0][:200] if first else "unknown"


def _read_json(path: Path, root: Path | None = None) -> object:
    _require_file(path, root)
    try:
        with path.open("r", encoding="utf-8") as stream:
            return json.load(stream, parse_constant=lambda token: (_ for _ in ()).throw(ValueError(token)))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise VerificationError(f"Invalid JSON file: {path}") from exc


def _finite_number(value: object, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise VerificationError(f"{name} must be a finite number")
    return float(value)


def _integer(value: object, name: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise VerificationError(f"{name} must be an integer >= {minimum}")
    return value


def _probe(path: Path, timeout: float) -> dict[str, object]:
    result = _run(
        [
            "ffprobe", "-v", "error", "-count_frames", "-show_streams", "-show_format",
            "-of", "json", str(path),
        ],
        timeout,
    )
    try:
        data = json.loads(result.stdout.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise VerificationError(f"ffprobe returned invalid JSON for {path.name}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("streams"), list) or not isinstance(data.get("format"), dict):
        raise VerificationError(f"ffprobe metadata is incomplete for {path.name}")
    return data


def _fraction(value: object, name: str) -> Fraction:
    if not isinstance(value, str) or not value or value == "0/0":
        raise VerificationError(f"Missing or invalid {name}")
    try:
        return Fraction(value)
    except (ValueError, ZeroDivisionError) as exc:
        raise VerificationError(f"Invalid {name}: {value}") from exc


def _stream_duration(stream: dict[str, object], container: dict[str, object], name: str, *, allow_container: bool = True) -> float:
    candidates: list[object] = [stream.get("duration")]
    duration_ts = stream.get("duration_ts")
    time_base = stream.get("time_base")
    if duration_ts is not None and time_base is not None:
        try:
            candidates.append(int(duration_ts) * float(Fraction(str(time_base))))
        except (TypeError, ValueError, ZeroDivisionError):
            pass
    if allow_container:
        candidates.append(container.get("duration"))
    for raw in candidates:
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value) and value > 0:
            return value
    raise VerificationError(f"Missing or invalid duration in {name}")


def _frame_count(stream: dict[str, object], name: str) -> int:
    value = stream.get("nb_read_frames", stream.get("nb_frames"))
    try:
        count = int(value)
    except (TypeError, ValueError) as exc:
        raise VerificationError(f"ffprobe did not provide a decoded frame count for {name}") from exc
    if count <= 0:
        raise VerificationError(f"Invalid decoded frame count for {name}")
    return count


def _frame_timestamps(path: Path, timeout: float) -> list[float]:
    result = _run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_entries", "frame=best_effort_timestamp_time,pts_time", "-of", "json", str(path)],
        timeout,
    )
    try:
        data = json.loads(result.stdout.decode("utf-8"))
        frames = data.get("frames")
        if not isinstance(frames, list):
            raise ValueError("missing frame list")
        timestamps: list[float] = []
        for frame in frames:
            if not isinstance(frame, dict):
                raise ValueError("invalid frame record")
            raw = frame.get("best_effort_timestamp_time")
            if raw in (None, "N/A"):
                raw = frame.get("pts_time")
            value = float(raw)
            if not math.isfinite(value):
                raise ValueError("non-finite frame timestamp")
            timestamps.append(value)
        return timestamps
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        raise VerificationError(f"ffprobe returned incomplete frame timestamps for {path.name}") from exc


def _check_mp4_faststart(path: Path) -> dict[str, int]:
    first_mdat: int | None = None
    first_moov: int | None = None
    size = path.stat().st_size
    with path.open("rb") as stream:
        offset = 0
        while offset + 8 <= size:
            stream.seek(offset)
            header = stream.read(8)
            if len(header) != 8:
                break
            box_size, kind = struct.unpack(">I4s", header)
            header_size = 8
            if box_size == 1:
                extended = stream.read(8)
                if len(extended) != 8:
                    raise VerificationError("Truncated extended MP4 box header")
                box_size = struct.unpack(">Q", extended)[0]
                header_size = 16
            elif box_size == 0:
                box_size = size - offset
            if box_size < header_size or offset + box_size > size:
                raise VerificationError("Invalid top-level MP4 box size")
            label = kind.decode("ascii", "replace")
            if label == "moov" and first_moov is None:
                first_moov = offset
            if label == "mdat" and first_mdat is None:
                first_mdat = offset
            offset += box_size
        if offset != size:
            raise VerificationError("MP4 top-level boxes do not cover the complete file")
    if first_moov is None or first_mdat is None or first_moov >= first_mdat:
        raise VerificationError("MP4 faststart check failed: moov must precede mdat")
    return {"moovOffset": first_moov, "mdatOffset": first_mdat}


def _check_vtt(path: Path, duration: float) -> dict[str, object]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except (UnicodeDecodeError, OSError) as exc:
        raise VerificationError("Cannot read WebVTT file.") from exc
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines or lines[0].strip() != "WEBVTT":
        raise VerificationError("WebVTT must begin with WEBVTT.")
    time_re = re.compile(r"^(?:(\d{2,}):)?(\d{2}):(\d{2})\.(\d{3})\s+-->\s+(?:(\d{2,}):)?(\d{2}):(\d{2})\.(\d{3})(?:\s+.*)?$", re.ASCII)

    def stamp(groups: tuple[str | None, ...], start: int) -> float:
        hours = int(groups[start] or 0)
        minutes, seconds, millis = (int(groups[start + i] or 0) for i in (1, 2, 3))
        if minutes > 59 or seconds > 59:
            raise VerificationError("WebVTT contains an invalid timestamp.")
        return hours * 3600 + minutes * 60 + seconds + millis / 1000.0

    body_start = 1
    while body_start < len(lines) and lines[body_start].strip():
        body_start += 1
    if body_start == len(lines):
        raise VerificationError("WebVTT header separator is missing.")
    header_metadata = [line.strip() for line in lines[1:body_start] if line.strip()]
    if any(":" not in line or "-->" in line for line in header_metadata):
        raise VerificationError("WebVTT header metadata is malformed.")

    blocks: list[list[str]] = []
    current: list[str] = []
    for raw_line in lines[body_start + 1:]:
        if not raw_line.strip():
            if current:
                blocks.append(current)
                current = []
        else:
            current.append(raw_line.strip())
    if current:
        blocks.append(current)

    cues: list[tuple[float, float]] = []
    seen_cue = False
    for block in blocks:
        marker = block[0]
        if re.fullmatch(r"NOTE(?:[ \t].*)?", marker):
            continue
        first_time = time_re.fullmatch(block[0])
        second_time = time_re.fullmatch(block[1]) if len(block) > 1 else None
        if first_time is not None:
            timing_index = 0
            match = first_time
        elif second_time is not None:
            if "-->" in block[0]:
                raise VerificationError("WebVTT cue identifier is malformed.")
            timing_index = 1
            match = second_time
        else:
            if marker == "STYLE":
                if seen_cue or len(block) < 2 or "{" not in " ".join(block[1:]) or "}" not in " ".join(block[1:]):
                    raise VerificationError("WebVTT STYLE block is malformed or misplaced.")
                continue
            if marker == "REGION":
                if seen_cue or len(block) < 2:
                    raise VerificationError("WebVTT REGION block is malformed or misplaced.")
                region_fields: dict[str, str] = {}
                for line in block[1:]:
                    if ":" not in line:
                        raise VerificationError("WebVTT REGION field is malformed.")
                    key, value = line.split(":", 1)
                    key = key.strip().lower()
                    value = value.strip()
                    if not key or not value or key in region_fields:
                        raise VerificationError("WebVTT REGION field is malformed.")
                    region_fields[key] = value
                if not region_fields.get("id"):
                    raise VerificationError("WebVTT REGION requires an id.")
                allowed_region_fields = {"id", "width", "lines", "regionanchor", "viewportanchor", "scroll"}
                if set(region_fields).difference(allowed_region_fields):
                    raise VerificationError("WebVTT REGION contains an unsupported field.")
                if "width" in region_fields:
                    width_text = region_fields["width"]
                    if not re.fullmatch(r"(?:100|[1-9]?\d)(?:\.\d+)?%", width_text) or not 0 <= float(width_text[:-1]) <= 100:
                        raise VerificationError("WebVTT REGION width is invalid.")
                if "lines" in region_fields and not re.fullmatch(r"[1-9]\d*", region_fields["lines"]):
                    raise VerificationError("WebVTT REGION line count is invalid.")
                for anchor_name in ("regionanchor", "viewportanchor"):
                    if anchor_name in region_fields:
                        anchor = region_fields[anchor_name].split(",")
                        if len(anchor) != 2 or any(not re.fullmatch(r"(?:100|[1-9]?\d)%", part.strip()) for part in anchor):
                            raise VerificationError("WebVTT REGION anchor is invalid.")
                if "scroll" in region_fields and region_fields["scroll"] != "up":
                    raise VerificationError("WebVTT REGION scroll setting is invalid.")
                continue
            if any("-->" in line for line in block):
                raise VerificationError("WebVTT cue timing is malformed.")
            raise VerificationError("WebVTT contains an unrecognized block.")

        start_time = stamp(match.groups(), 0)
        end_time = stamp(match.groups(), 4)
        if start_time >= end_time:
            raise VerificationError("WebVTT cue has a non-positive duration.")
        if end_time > duration + 1e-6:
            raise VerificationError("WebVTT cue exceeds the video duration.")
        cue_text = block[timing_index + 1:]
        if any(time_re.fullmatch(line) for line in cue_text):
            raise VerificationError("WebVTT has another cue timestamp without a blank separator.")
        if not cue_text or not any(line.strip() for line in cue_text):
            raise VerificationError("WebVTT cue text is empty.")
        if cues and (start_time <= cues[-1][0] or start_time < cues[-1][1] - 1e-6):
            raise VerificationError("WebVTT cues overlap or are not strictly ordered.")
        cues.append((start_time, end_time))
        seen_cue = True
    if not cues:
        raise VerificationError("WebVTT contains no cues.")
    return {"cueCount": len(cues), "firstCue": cues[0][0], "lastCueEnd": cues[-1][1]}


def _thumbnail_stats(path: Path) -> dict[str, object]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise VerificationError("Pillow is required for single-video artifact checks") from exc
    try:
        with Image.open(path) as source:
            source.verify()
        with Image.open(path) as source:
            if source.format != "WEBP":
                raise VerificationError(f"Expected WebP image: {path.name}")
            if source.width <= 0 or source.height <= 0 or source.width > 8192 or source.height > 8192 or source.width * source.height > 40_000_000:
                raise VerificationError(f"Image dimensions exceed safe limits: {path.name}")
            image = source.convert("RGBA")
            background = Image.new("RGBA", image.size, (16, 24, 32, 255))
            background.alpha_composite(image)
            small = background.convert("RGB")
            small.thumbnail((256, 144))
            pixels = list(small.getdata())
    except VerificationError:
        raise
    except Exception as exc:
        raise VerificationError(f"Cannot decode WebP image: {path.name}") from exc
    if not pixels:
        raise VerificationError(f"Image has no pixels: {path.name}")
    non_dark = sum(1 for red, green, blue in pixels if 0.2126 * red + 0.7152 * green + 0.0722 * blue > 8.0)
    ratio = non_dark / len(pixels)
    if ratio < 0.005:
        raise VerificationError(f"Image is effectively black: {path.name}")
    return {"width": image.width, "height": image.height, "nonDarkPixelRatio": ratio}


def _timeline_and_title(slug: str, out_root: Path) -> tuple[dict[str, object], str, dict[str, object]]:
    project_root = Path(__file__).resolve().parents[1]
    source_path = project_root / slug / "storyboard.json"
    review_dir = out_root / "review" / slug
    timeline_path = review_dir / "timeline.json"
    source = _read_json(source_path)
    timeline = _read_json(timeline_path, out_root)
    if not isinstance(source, dict) or not isinstance(timeline, dict):
        raise VerificationError(f"Storyboard and timeline must be JSON objects for {slug}")
    title = source.get("title")
    scenes = source.get("scenes")
    timeline_scenes = timeline.get("scenes")
    if not isinstance(title, str) or not title.strip():
        raise VerificationError(f"Storyboard title is missing for {slug}")
    if not isinstance(scenes, list) or not scenes or len(scenes) > MAX_SCENES:
        raise VerificationError(f"Storyboard must contain 1..{MAX_SCENES} scenes for {slug}")
    if not isinstance(timeline_scenes, list) or len(timeline_scenes) != len(scenes):
        raise VerificationError(f"Timeline scene count does not match storyboard for {slug}")
    if timeline.get("id") != slug or _integer(timeline.get("fps"), "timeline.fps", 1) != FPS:
        raise VerificationError(f"Timeline id or fps is invalid for {slug}")
    total = _integer(timeline.get("totalFrames"), "timeline.totalFrames", 1)
    cursor = 0
    normalized: list[dict[str, object]] = []
    for index, (original, resolved) in enumerate(zip(scenes, timeline_scenes, strict=True)):
        if not isinstance(original, dict) or not isinstance(resolved, dict):
            raise VerificationError(f"Scene {index} must be an object for {slug}")
        _integer(original.get("beats"), f"storyboard.scene[{index}].beats", 1)
        if any(resolved.get(key) != value for key, value in original.items()):
            raise VerificationError(f"Timeline scene {index} changed storyboard source fields for {slug}")
        start = _integer(resolved.get("from"), f"scene[{index}].from")
        length = _integer(resolved.get("durationInFrames"), f"scene[{index}].durationInFrames", 1)
        if start != cursor:
            raise VerificationError(f"Timeline has a gap or overlap at scene {index} for {slug}")
        cursor += length
        normalized.append(resolved)
    if cursor != total:
        raise VerificationError(f"Timeline totalFrames does not equal scene lengths for {slug}")
    if slug == "05-hero":
        if not 10 * FPS <= total <= 15 * FPS:
            raise VerificationError("Hero duration must be between 10 and 15 seconds")
    elif total / FPS > MAX_SECONDS[slug]:
        raise VerificationError(f"Video exceeds the {MAX_SECONDS[slug]} second duration limit")
    return {**timeline, "scenes": normalized}, title.strip(), {"storyboard": source_path, "timeline": timeline_path}


def _detect_events(path: Path, stream_kind: str, filter_name: str, expression: str, timeout: float, media_duration: float) -> list[dict[str, float]]:
    if stream_kind == "audio":
        command = ["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-i", str(path), "-map", "0:a:0", "-af", expression, "-vn", "-f", "null", "-"]
    else:
        command = ["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-i", str(path), "-map", "0:v:0", "-vf", expression, "-an", "-f", "null", "-"]
    result = _run(command, timeout)
    text = result.stderr.decode("utf-8", "replace")
    events: list[dict[str, float]] = []
    if filter_name == "blackdetect":
        pattern = re.compile(r"black_start\s*[:=]\s*([0-9.]+)\s+black_end\s*[:=]\s*([0-9.]+)\s+black_duration\s*[:=]\s*([0-9.]+)")
        for match in pattern.finditer(text):
            events.append({"start": float(match.group(1)), "end": float(match.group(2)), "duration": float(match.group(3))})
    elif filter_name == "freezedetect":
        starts = [float(match.group(1)) for match in re.finditer(r"(?:freezedetect\.)?freeze_start\s*[:=]\s*([0-9.]+)", text)]
        durations = [float(match.group(1)) for match in re.finditer(r"(?:freezedetect\.)?freeze_duration\s*[:=]\s*([0-9.]+)", text)]
        for index, start in enumerate(starts):
            length = durations[index] if index < len(durations) else max(0.0, media_duration - start)
            events.append({"start": start, "end": start + length, "duration": length})
    elif filter_name == "silencedetect":
        starts = [float(match.group(1)) for match in re.finditer(r"(?:silencedetect\.)?silence_start\s*[:=]\s*([0-9.]+)", text)]
        durations = [float(match.group(1)) for match in re.finditer(r"(?:silencedetect\.)?silence_duration\s*[:=]\s*([0-9.]+)", text)]
        for index, start in enumerate(starts):
            length = durations[index] if index < len(durations) else max(0.0, media_duration - start)
            events.append({"start": start, "end": start + length, "duration": length})
    return events


def _event_summary(events: object, scenes: object, media_duration: object, fps: object = FPS) -> str:
    """Return a bounded numeric summary without copying tool logs or identifiers."""
    if not isinstance(events, list):
        raise VerificationError("Event diagnostic data is invalid")
    if isinstance(fps, bool) or not isinstance(fps, int) or fps <= 0:
        raise VerificationError("Event diagnostic frame rate is invalid")
    if isinstance(media_duration, bool) or not isinstance(media_duration, (int, float)):
        raise VerificationError("Event diagnostic duration is invalid")
    try:
        duration_limit = float(media_duration)
    except (OverflowError, ValueError):
        raise VerificationError("Event diagnostic duration is invalid") from None
    if not math.isfinite(duration_limit) or not 0 < duration_limit <= 86400:
        raise VerificationError("Event diagnostic duration is invalid")
    if not isinstance(scenes, list) or len(scenes) > MAX_SCENES:
        raise VerificationError("Event diagnostic scene data is invalid")

    scene_ranges: list[tuple[int, int]] = []
    for scene in scenes:
        if not isinstance(scene, dict):
            raise VerificationError("Event diagnostic scene data is invalid")
        start_frame = scene.get("from")
        frame_count = scene.get("durationInFrames")
        if (
            isinstance(start_frame, bool)
            or not isinstance(start_frame, int)
            or start_frame < 0
            or isinstance(frame_count, bool)
            or not isinstance(frame_count, int)
            or frame_count <= 0
        ):
            raise VerificationError("Event diagnostic scene data is invalid")
        scene_ranges.append((start_frame, start_frame + frame_count))

    first_events: list[tuple[float, float, float]] = []
    scene_indices: set[int] = set()
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise VerificationError("Event diagnostic measurement is invalid")
        values: list[float] = []
        for key in ("start", "end", "duration"):
            value = event.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise VerificationError("Event diagnostic measurement is invalid")
            try:
                number = float(value)
            except (OverflowError, ValueError):
                raise VerificationError("Event diagnostic measurement is invalid") from None
            if not math.isfinite(number):
                raise VerificationError("Event diagnostic measurement is invalid")
            values.append(number)
        start, end, length = values
        if (
            start < 0
            or end <= start
            or length <= 0
            or end > duration_limit + (1.0 / fps)
            or not math.isclose(end - start, length, rel_tol=0.0, abs_tol=0.01)
        ):
            raise VerificationError("Event diagnostic measurement is invalid")
        if index < 3:
            first_events.append((start, end, length))
        start_frame = max(0, math.floor(start * fps))
        end_frame = max(start_frame + 1, math.ceil(end * fps))
        for scene_index, (scene_start, scene_end) in enumerate(scene_ranges):
            if start_frame < scene_end and end_frame > scene_start:
                scene_indices.add(scene_index)

    samples = ";".join(f"{start:.3f},{end:.3f},{length:.3f}" for start, end, length in first_events)
    scene_values = sorted(scene_indices)
    shown_scenes = ",".join(str(index) for index in scene_values[:12])
    if len(scene_values) > 12:
        shown_scenes += f",+{len(scene_values) - 12}"
    if not samples:
        samples = "none"
    return f"events={len(events)}; first=start,end,duration s [{samples}]; scenes0=[{shown_scenes}]"


def _event_failure_details(events: object, scenes: object, media_duration: object) -> str:
    count = len(events) if isinstance(events, list) else 0
    try:
        return _event_summary(events, scenes, media_duration)
    except VerificationError:
        return f"events={count}; numeric details unavailable"


def _parse_integrated_lufs(text: str, media_name: str) -> float:
    values = re.findall(
        r"\bI:\s*([+-]?(?:inf|nan)|[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?)\s+LUFS",
        text,
        flags=re.IGNORECASE,
    )
    if not values:
        raise VerificationError(f"Could not measure finite integrated loudness for {media_name}")
    try:
        lufs = float(values[-1])
    except (OverflowError, ValueError) as exc:
        raise VerificationError(f"Could not measure finite integrated loudness for {media_name}") from exc
    if not math.isfinite(lufs):
        raise VerificationError(f"Could not measure finite integrated loudness for {media_name}")
    return lufs


def _validate_integrated_lufs(value: object, media_name: str) -> float:
    try:
        lufs = float(value)
    except (OverflowError, TypeError, ValueError) as exc:
        raise VerificationError(f"Integrated loudness measurement is invalid for {media_name}") from exc
    if not math.isfinite(lufs):
        raise VerificationError(f"Integrated loudness measurement is not finite for {media_name}")
    if not AUDIO_LUFS_MIN <= lufs <= AUDIO_LUFS_MAX:
        raise VerificationError(
            f"Integrated loudness is outside {AUDIO_LUFS_MIN:g}..{AUDIO_LUFS_MAX:g} LUFS: {lufs:.2f}"
        )
    return lufs


def _validate_audio_streams(slug: str, audio_streams: list[dict[str, object]], media_name: str) -> None:
    if slug == "05-hero":
        if audio_streams:
            raise VerificationError("Hero MP4 must not contain an audio stream")
    elif len(audio_streams) != 1 or audio_streams[0].get("codec_name") != "aac":
        raise VerificationError(f"Expected exactly one AAC audio stream in {media_name}")


def _integrated_lufs(path: Path, timeout: float) -> float:
    result = _run(
        ["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-i", str(path), "-map", "0:a:0", "-af", "ebur128=framelog=verbose", "-vn", "-f", "null", "-"],
        timeout,
    )
    text = result.stderr.decode("utf-8", "replace")
    return _parse_integrated_lufs(text, path.name)


def _decode_selected_frames(path: Path, frames: list[int], width: int, height: int, timeout: float, pixel_format: str = "rgb24") -> list[bytes]:
    if not frames or len(frames) > MAX_SAMPLES:
        raise VerificationError("Contact sheet sample count is outside the safe limit")
    channels = {"rgb24": 3, "gray": 1}.get(pixel_format)
    if channels is None:
        raise VerificationError("Unsupported raw frame format")
    selection = "+".join(f"eq(n\\,{frame})" for frame in sorted(set(frames)))
    expected = len(set(frames)) * width * height * channels
    result = _run(
        [
            "ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-i", str(path), "-map", "0:v:0",
            "-vf", f"select='{selection}',scale={width}:{height}:force_original_aspect_ratio=decrease,pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x101820",
            "-fps_mode", "passthrough", "-frames:v", str(len(set(frames))), "-pix_fmt", pixel_format, "-f", "rawvideo", "pipe:1",
        ],
        timeout,
    )
    if len(result.stdout) != expected:
        raise VerificationError("ffmpeg returned an unexpected number of contact-sheet pixels")
    frame_bytes = width * height * channels
    return [result.stdout[offset:offset + frame_bytes] for offset in range(0, expected, frame_bytes)]


def _embedded_watermark_code(public_id: str, rows: int = WATERMARK_ROWS, columns: int = WATERMARK_COLUMNS) -> tuple[int, ...]:
    if public_id not in PUBLIC_VIDEO_IDS:
        raise VerificationError("Unknown public watermark id")
    rows = _integer(rows, "watermark rows", 1)
    columns = _integer(columns, "watermark columns", 1)
    if rows * columns > MAX_SAMPLES:
        raise VerificationError("Watermark code length exceeds the safe limit")
    prefix = f"ShadowPlayer/KingsleyHK0323/{public_id}/v1/"
    signs = []
    for index in range(rows * columns):
        bit = hashlib.sha256(f"{prefix}{index}".encode("utf-8")).digest()[0] & 1
        signs.append(1 if bit else -1)
    return tuple(signs)


def _watermark_sample_indices(frame_count: int, sample_count: int = WATERMARK_SAMPLE_COUNT) -> tuple[int, ...]:
    frame_count = _integer(frame_count, "watermark frame count", 1)
    sample_count = _integer(sample_count, "watermark sample count", 1)
    if not WATERMARK_MIN_SAMPLES <= sample_count <= WATERMARK_MAX_SAMPLES or frame_count < sample_count:
        raise VerificationError("Watermark sample count is outside the supported frame range")
    indices = tuple((index * (frame_count - 1) + (sample_count - 1) // 2) // (sample_count - 1) for index in range(sample_count))
    if len(set(indices)) != sample_count:
        raise VerificationError("Watermark sample frame indices are not unique")
    return indices


def _checker_contrasts(gray_frame: bytes, width: int, height: int, rows: int = WATERMARK_ROWS, columns: int = WATERMARK_COLUMNS) -> tuple[float, ...]:
    if not isinstance(gray_frame, (bytes, bytearray, memoryview)):
        raise VerificationError("Watermark frame must be grayscale bytes")
    width = _integer(width, "watermark frame width", 1)
    height = _integer(height, "watermark frame height", 1)
    rows = _integer(rows, "watermark rows", 1)
    columns = _integer(columns, "watermark columns", 1)
    if len(gray_frame) != width * height or width % columns or height % rows:
        raise VerificationError("Watermark frame dimensions do not match the checker grid")
    cell_width = width // columns
    cell_height = height // rows
    if cell_width % 2 or cell_height % 2:
        raise VerificationError("Watermark cells must have four equal quadrants")
    half_width = cell_width // 2
    half_height = cell_height // 2
    quadrant_area = half_width * half_height
    if quadrant_area <= 0:
        raise VerificationError("Watermark cell quadrants are empty")
    pixels = memoryview(gray_frame)
    contrasts: list[float] = []
    for cell_y in range(rows):
        cell_top = cell_y * cell_height
        for cell_x in range(columns):
            cell_left = cell_x * cell_width
            totals = [0, 0, 0, 0]
            for y in range(half_height):
                row_top = (cell_top + y) * width + cell_left
                row_bottom = (cell_top + half_height + y) * width + cell_left
                for x in range(half_width):
                    totals[0] += pixels[row_top + x]
                    totals[1] += pixels[row_top + half_width + x]
                    totals[2] += pixels[row_bottom + x]
                    totals[3] += pixels[row_bottom + half_width + x]
            top_left, top_right, bottom_left, bottom_right = (total / quadrant_area for total in totals)
            contrasts.append((top_left + bottom_right - top_right - bottom_left) / 2.0)
    return tuple(contrasts)


def _watermark_grid_sample(gray_frame: bytes) -> tuple[float, ...]:
    expected = WATERMARK_FRAME_WIDTH * WATERMARK_FRAME_HEIGHT
    if not isinstance(gray_frame, (bytes, bytearray, memoryview)) or len(gray_frame) != expected:
        raise VerificationError("Watermark sample must be a full native 1920x1080 grayscale frame")
    grid_end = WATERMARK_FRAME_WIDTH * WATERMARK_GRID_HEIGHT
    return _checker_contrasts(gray_frame[:grid_end], WATERMARK_FRAME_WIDTH, WATERMARK_GRID_HEIGHT)


def _watermark_code_correlation(observed: object, signs: object) -> float:
    if not isinstance(observed, (tuple, list)) or not isinstance(signs, (tuple, list)) or not observed or len(observed) != len(signs):
        raise VerificationError("Watermark observations and code lengths disagree")
    values: list[float] = []
    code: list[float] = []
    for value, sign in zip(observed, signs, strict=True):
        measured = _finite_number(value, "watermark contrast")
        if isinstance(sign, bool) or not isinstance(sign, int) or sign not in (-1, 1):
            raise VerificationError("Watermark code signs must be exactly -1 or 1")
        values.append(max(-WATERMARK_CONTRAST_CLIP, min(WATERMARK_CONTRAST_CLIP, measured)))
        code.append(float(sign))
    value_mean = sum(values) / len(values)
    code_mean = sum(code) / len(code)
    centered_values = [value - value_mean for value in values]
    centered_code = [sign - code_mean for sign in code]
    value_norm = math.sqrt(sum(value * value for value in centered_values))
    code_norm = math.sqrt(sum(sign * sign for sign in centered_code))
    if value_norm <= 1e-12 or code_norm <= 1e-12:
        return 0.0
    correlation = sum(value * sign for value, sign in zip(centered_values, centered_code, strict=True)) / (value_norm * code_norm)
    if not math.isfinite(correlation):
        raise VerificationError("Watermark correlation is not finite")
    return max(-1.0, min(1.0, correlation))


def _score_watermark_samples(samples: object, codebooks: object) -> dict[str, object]:
    if not isinstance(samples, (tuple, list)) or not isinstance(codebooks, dict) or not codebooks:
        raise VerificationError("Watermark samples and codebooks are required")
    if not samples:
        raise VerificationError("Watermark samples cannot be empty")
    if len(samples) > WATERMARK_MAX_SAMPLES:
        raise VerificationError("Watermark sample count exceeds the safe limit")
    if any(not isinstance(code_id, str) or not code_id for code_id in codebooks):
        raise VerificationError("Watermark candidate ids must be non-empty strings")
    code_lengths = {len(code) for code in codebooks.values() if isinstance(code, (tuple, list))}
    if len(code_lengths) != 1 or any(not isinstance(code, (tuple, list)) for code in codebooks.values()):
        raise VerificationError("Watermark candidate code lengths disagree")
    code_length = next(iter(code_lengths))
    if code_length <= 0:
        raise VerificationError("Watermark candidate codes are empty")
    correlations: dict[str, list[float]] = {code_id: [] for code_id in codebooks}
    for sample in samples:
        if not isinstance(sample, (tuple, list)) or len(sample) != code_length:
            raise VerificationError("Watermark sample has an invalid checker-grid length")
        for code_id, code in codebooks.items():
            correlations[code_id].append(_watermark_code_correlation(sample, code))
    aggregate_scores = {
        code_id: sorted(values)[len(values) // 2] if len(values) % 2 else (sorted(values)[len(values) // 2 - 1] + sorted(values)[len(values) // 2]) / 2.0
        for code_id, values in correlations.items()
    }
    ranked = sorted(aggregate_scores.items(), key=lambda pair: (-pair[1], pair[0]))
    top_id, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else -1.0
    margin = top_score - second_score
    winner_votes = 0
    for sample_index in range(len(samples)):
        per_sample = sorted(((values[sample_index], code_id) for code_id, values in correlations.items()), key=lambda pair: (-pair[0], pair[1]))
        if len(per_sample) == 1 or per_sample[0][0] > per_sample[1][0] + 1e-12:
            if per_sample[0][1] == top_id:
                winner_votes += 1
    required_votes = math.ceil(len(samples) * WATERMARK_MIN_WINNER_FRACTION)
    reason = "identified"
    if len(samples) < WATERMARK_MIN_SAMPLES:
        reason = "insufficient-samples"
    elif top_score < WATERMARK_MIN_SCORE:
        reason = "weak-signal"
    elif margin < WATERMARK_MIN_MARGIN:
        reason = "ambiguous-codebook"
    elif winner_votes < required_votes:
        reason = "inconsistent-samples"
    return {
        "status": "identified" if reason == "identified" else "unknown",
        "detectedId": top_id if reason == "identified" else None,
        "topCandidateId": top_id,
        "sampleCount": len(samples),
        "minimumSamples": WATERMARK_MIN_SAMPLES,
        "score": round(top_score, 6),
        "margin": round(margin, 6),
        "winnerSamples": winner_votes,
        "requiredWinnerSamples": required_votes,
        "thresholds": {
            "scoreMinimum": WATERMARK_MIN_SCORE,
            "marginMinimum": WATERMARK_MIN_MARGIN,
            "winnerFractionMinimum": WATERMARK_MIN_WINNER_FRACTION,
            "contrastClipLuma": WATERMARK_CONTRAST_CLIP,
        },
        "candidateScores": [{"id": code_id, "score": round(score, 6)} for code_id, score in ranked],
        "reason": reason,
    }


def _decode_watermark_frames(path: Path, frames: tuple[int, ...], timeout: float) -> list[bytes]:
    if not frames or len(frames) > WATERMARK_MAX_SAMPLES or any(isinstance(frame, bool) or not isinstance(frame, int) or frame < 0 for frame in frames):
        raise VerificationError("Watermark frame selection is outside the safe limit")
    selection = "+".join(f"eq(n\\,{frame})" for frame in sorted(set(frames)))
    frame_bytes = WATERMARK_FRAME_WIDTH * WATERMARK_FRAME_HEIGHT
    result = _run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-v", "error", "-i", str(path), "-map", "0:v:0",
            "-vf", f"select='{selection}'", "-fps_mode", "passthrough", "-frames:v", str(len(set(frames))),
            "-pix_fmt", "gray", "-f", "rawvideo", "pipe:1",
        ],
        timeout,
    )
    expected = len(set(frames)) * frame_bytes
    if len(result.stdout) != expected:
        raise VerificationError("ffmpeg returned an unexpected number of watermark samples")
    return [result.stdout[offset:offset + frame_bytes] for offset in range(0, expected, frame_bytes)]


def _load_visible_mark_masks(path: Path) -> tuple[tuple[int, ...], tuple[int, ...], dict[str, int]]:
    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise VerificationError("Pillow is required for visible watermark checks") from exc
    try:
        with Image.open(path) as source:
            source.verify()
        with Image.open(path) as source:
            if source.format != "WEBP" or source.width <= 0 or source.height <= 0 or source.width > 8192 or source.height > 8192 or source.width * source.height > 40_000_000:
                raise VerificationError("Visible watermark reference image is invalid")
            source_width, source_height = source.size
            reference = source.convert("RGBA")
            fitted = ImageOps.contain(reference, (VISIBLE_MARK_REGION[2], VISIBLE_MARK_REGION[3]), method=Image.Resampling.LANCZOS)
            canvas = Image.new("RGBA", (VISIBLE_MARK_REGION[2], VISIBLE_MARK_REGION[3]), (0, 0, 0, 0))
            canvas.alpha_composite(fitted, ((canvas.width - fitted.width) // 2, (canvas.height - fitted.height) // 2))
            pixels = list(canvas.getdata())
    except VerificationError:
        raise
    except Exception as exc:
        raise VerificationError("Visible watermark reference image could not be decoded") from exc
    bright: list[int] = []
    dark: list[int] = []
    for index, (red, green, blue, alpha) in enumerate(pixels):
        luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        if alpha >= 32 and luminance >= 160.0:
            bright.append(index)
        if alpha <= 16 or (alpha >= 32 and luminance <= 96.0):
            dark.append(index)
    if len(bright) < 20 or len(dark) < 20:
        raise VerificationError("Visible watermark reference does not contain usable bright and dark masks")
    return tuple(bright), tuple(dark), {"sourceWidth": source_width, "sourceHeight": source_height, "brightPixels": len(bright), "darkPixels": len(dark)}


def _visible_mark_contrast(gray_frame: bytes, bright_mask: tuple[int, ...], dark_mask: tuple[int, ...], *, width: int = WATERMARK_FRAME_WIDTH, height: int = WATERMARK_FRAME_HEIGHT, region: tuple[int, int, int, int] = VISIBLE_MARK_REGION) -> float:
    if not isinstance(gray_frame, (bytes, bytearray, memoryview)):
        raise VerificationError("Visible watermark frame must be grayscale bytes")
    width = _integer(width, "visible watermark frame width", 1)
    height = _integer(height, "visible watermark frame height", 1)
    if len(gray_frame) != width * height or not isinstance(region, tuple) or len(region) != 4:
        raise VerificationError("Visible watermark frame geometry is invalid")
    x, y, region_width, region_height = region
    x = _integer(x, "visible watermark x", 0)
    y = _integer(y, "visible watermark y", 0)
    region_width = _integer(region_width, "visible watermark width", 1)
    region_height = _integer(region_height, "visible watermark height", 1)
    if x + region_width > width or y + region_height > height:
        raise VerificationError("Visible watermark region exceeds the frame")
    area = region_width * region_height
    if not bright_mask or not dark_mask or any(index < 0 or index >= area for index in (*bright_mask, *dark_mask)):
        raise VerificationError("Visible watermark masks are empty or out of bounds")
    pixels = memoryview(gray_frame)

    def mean(mask: tuple[int, ...]) -> float:
        total = 0
        for index in mask:
            row, column = divmod(index, region_width)
            total += pixels[(y + row) * width + x + column]
        return total / len(mask)

    result = mean(bright_mask) - mean(dark_mask)
    if not math.isfinite(result):
        raise VerificationError("Visible watermark contrast is not finite")
    return result


def _visible_mark_summary(contrasts: object, expected_visible: bool) -> dict[str, object]:
    if not isinstance(contrasts, (tuple, list)) or not contrasts or len(contrasts) > WATERMARK_MAX_SAMPLES or not isinstance(expected_visible, bool):
        raise VerificationError("Visible watermark measurements are invalid")
    values = sorted(_finite_number(value, "visible watermark contrast") for value in contrasts)
    required = max(3, math.ceil(len(values) * VISIBLE_MARK_FRACTION))
    above = sum(value >= VISIBLE_MARK_CONTRAST for value in values)
    detected = above >= required
    median = values[len(values) // 2] if len(values) % 2 else (values[len(values) // 2 - 1] + values[len(values) // 2]) / 2.0
    upper_quartile = values[math.ceil(0.75 * len(values)) - 1]
    return {
        "status": "visible" if detected else "not-visible",
        "expectedVisible": expected_visible,
        "passed": detected is expected_visible,
        "sampleCount": len(values),
        "visibleSamples": above,
        "requiredVisibleSamples": required,
        "medianContrastLuma": round(median, 4),
        "upperQuartileContrastLuma": round(upper_quartile, 4),
        "thresholds": {"contrastLumaMinimum": VISIBLE_MARK_CONTRAST, "sampleFractionMinimum": VISIBLE_MARK_FRACTION},
    }


def _watermark_frame_report(frames: list[bytes], frame_indices: tuple[int, ...], expected_id: str, logo_masks: tuple[tuple[int, ...], tuple[int, ...], dict[str, int]] | None, expected_logo: bool) -> dict[str, object]:
    if len(frames) != len(frame_indices):
        raise VerificationError("Watermark sample frame and index counts disagree")
    codebooks = {public_id: _embedded_watermark_code(public_id) for public_id in PUBLIC_VIDEO_IDS}
    grid_samples = [_watermark_grid_sample(frame) for frame in frames]
    identity = _score_watermark_samples(grid_samples, codebooks)
    if logo_masks is None:
        visible_logo = {
            "status": "unavailable",
            "expectedVisible": expected_logo,
            "passed": False,
            "sampleCount": len(frames),
            "visibleSamples": 0,
            "reason": "reference-unavailable",
        }
    else:
        bright_mask, dark_mask, mask_info = logo_masks
        logo_contrasts = [_visible_mark_contrast(frame, bright_mask, dark_mask) for frame in frames]
        visible_logo = {**_visible_mark_summary(logo_contrasts, expected_logo), "referenceMask": mask_info}
    identity_passed = identity["detectedId"] == expected_id
    return {
        "expectedId": expected_id,
        "identity": identity,
        "visibleK": visible_logo,
        "sampleFrameIndices": list(frame_indices),
        "passed": identity_passed and visible_logo["passed"],
    }


def _read_watermark_identity(path: Path) -> dict[str, object]:
    try:
        media_path = path.resolve(strict=True)
    except OSError as exc:
        raise VerificationError("Input video cannot be resolved") from exc
    if not media_path.is_file():
        raise VerificationError("Input path must be a video file")
    size = media_path.stat().st_size
    if size <= 0 or size > MAX_READ_ID_BYTES:
        raise VerificationError("Input video size is outside the safe readback limit")
    timeout = 180.0
    try:
        data = _probe(media_path, timeout)
    except Exception as exc:
        raise VerificationError("Input video metadata could not be read") from exc
    streams = data["streams"]
    video_streams = [stream for stream in streams if isinstance(stream, dict) and stream.get("codec_type") == "video"]
    if len(video_streams) != 1:
        raise VerificationError("Input video must contain exactly one video stream")
    video = video_streams[0]
    if (_integer(video.get("width"), "input width", 1), _integer(video.get("height"), "input height", 1)) != (WATERMARK_FRAME_WIDTH, WATERMARK_FRAME_HEIGHT):
        raise VerificationError("Readback supports native 1920x1080 video only")
    if _fraction(video.get("avg_frame_rate"), "input frame rate") != Fraction(FPS, 1):
        raise VerificationError("Readback supports fixed 60fps video only")
    format_name = data["format"].get("format_name")
    if not isinstance(format_name, str):
        raise VerificationError("Input video container format is missing")
    format_names = {name.strip().lower() for name in format_name.split(",")}
    codec_name = video.get("codec_name")
    if "webm" in format_names and codec_name == "vp9":
        media_format = "webm"
    elif format_names.intersection({"mov", "mp4"}) and codec_name == "h264":
        media_format = "mp4"
    else:
        raise VerificationError("Readback supports the fixed H.264 MP4 or VP9 WebM outputs only")
    frame_count = _frame_count(video, "input video")
    if frame_count > MAX_READ_ID_FRAMES:
        raise VerificationError("Input video exceeds the safe readback frame limit")
    duration = _stream_duration(video, data["format"], "input video")
    if duration > MAX_READ_ID_FRAMES / FPS:
        raise VerificationError("Input video duration exceeds the safe readback limit")
    indices = _watermark_sample_indices(frame_count)
    frames = _decode_watermark_frames(media_path, indices, timeout)
    samples = [_watermark_grid_sample(frame) for frame in frames]
    identity = _score_watermark_samples(samples, {public_id: _embedded_watermark_code(public_id) for public_id in PUBLIC_VIDEO_IDS})
    return {
        "schemaVersion": 1,
        "scheme": "SP44 checker-grid/1",
        "mediaFormat": media_format,
        "status": identity["status"],
        "detectedId": identity["detectedId"],
        "sampleCount": identity["sampleCount"],
        "sampleFrameIndices": list(indices),
        "score": identity["score"],
        "margin": identity["margin"],
        "winnerSamples": identity["winnerSamples"],
        "candidateScores": identity["candidateScores"],
        "thresholds": identity["thresholds"],
        "reason": identity["reason"],
    }


def _watermark_cli_exit_code(result: object) -> int:
    return 0 if isinstance(result, dict) and result.get("status") == "identified" and isinstance(result.get("detectedId"), str) else 1


def _contact_sheets(path: Path, frames: list[int], total: int, review_dir: Path, timeout: float) -> list[Path]:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise VerificationError("Pillow is required to produce contact sheets") from exc
    selected = sorted(set(frame for frame in frames if 0 <= frame < total))
    if len(selected) > MAX_SAMPLES:
        raise VerificationError("Too many contact-sheet samples")
    raw = _decode_selected_frames(path, selected, 320, 180, timeout, "rgb24")
    if len(raw) != len(selected):
        raise VerificationError("Contact-sheet decoded frame count is incomplete")
    review_dir.mkdir(parents=True, exist_ok=True)
    pages: list[Path] = []
    font = ImageFont.load_default()
    for page_number, start in enumerate(range(0, len(raw), 12), 1):
        page_frames = selected[start:start + 12]
        sheet = Image.new("RGB", (960, 816), (16, 24, 32))
        draw = ImageDraw.Draw(sheet)
        for local, (frame_number, pixels) in enumerate(zip(page_frames, raw[start:start + 12], strict=True)):
            image = Image.frombytes("RGB", (320, 180), pixels)
            x = (local % 3) * 320
            y = (local // 3) * 204
            sheet.paste(image, (x, y))
            draw.rectangle((x, y + 180, x + 319, y + 203), fill=(16, 24, 32))
            seconds = frame_number / FPS
            hh = int(seconds // 3600)
            mm = int((seconds % 3600) // 60)
            ss = seconds % 60
            draw.text((x + 7, y + 184), f"frame={frame_number}  {hh:02d}:{mm:02d}:{ss:06.3f}", font=font, fill=(240, 245, 250))
        name = "contact.webp" if page_number == 1 else f"contact-{page_number:02d}.webp"
        destination = review_dir / name
        sheet.save(destination, format="WEBP", quality=82, method=4)
        pages.append(destination)
    return pages


def _luma_ssim_psnr(first: bytes, last: bytes, width: int, height: int) -> dict[str, object]:
    from PIL import Image, ImageChops

    image_a = Image.frombytes("RGB", (width, height), first)
    image_b = Image.frombytes("RGB", (width, height), last)
    diff_hist = ImageChops.difference(image_a, image_b).histogram()
    samples = width * height * 3
    squared_sum = sum((index % 256) ** 2 * count for index, count in enumerate(diff_hist))
    if squared_sum == 0:
        psnr: float | str = "infinity"
        identical = True
    else:
        mse = squared_sum / samples
        psnr = 10.0 * math.log10((255.0 * 255.0) / mse)
        identical = False
    gray_a = image_a.convert("L").resize((320, 180), Image.Resampling.LANCZOS)
    gray_b = image_b.convert("L").resize((320, 180), Image.Resampling.LANCZOS)
    a = gray_a.tobytes()
    b = gray_b.tobytes()
    block_ssim: list[float] = []
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    for top in range(0, 180, 8):
        for left in range(0, 320, 8):
            xs: list[int] = []
            ys: list[int] = []
            for row in range(top, min(top + 8, 180)):
                offset = row * 320 + left
                length = min(8, 320 - left)
                xs.extend(a[offset:offset + length])
                ys.extend(b[offset:offset + length])
            count = len(xs)
            mean_a = sum(xs) / count
            mean_b = sum(ys) / count
            var_a = sum((value - mean_a) ** 2 for value in xs) / count
            var_b = sum((value - mean_b) ** 2 for value in ys) / count
            cov = sum((x - mean_a) * (y - mean_b) for x, y in zip(xs, ys, strict=True)) / count
            numerator = (2 * mean_a * mean_b + c1) * (2 * cov + c2)
            denominator = (mean_a * mean_a + mean_b * mean_b + c1) * (var_a + var_b + c2)
            block_ssim.append(numerator / denominator if denominator else 1.0)
    return {"ssim": sum(block_ssim) / len(block_ssim), "psnrDb": psnr, "identical": identical, "ssimMethod": "8x8 grayscale SSIM blocks after 320x180 Lanczos downsample", "psnrMethod": "full-resolution RGB mean squared error"}


def _first_last_rgb(path: Path, last_frame: int, width: int, height: int, timeout: float) -> tuple[bytes, bytes]:
    expression = f"select='eq(n\\,0)+eq(n\\,{last_frame})'"
    result = _run(
        [
            "ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-i", str(path), "-map", "0:v:0",
            "-vf", f"{expression},format=rgb24", "-fps_mode", "passthrough", "-frames:v", "2", "-f", "rawvideo", "pipe:1",
        ],
        timeout,
    )
    frame_size = width * height * 3
    if len(result.stdout) != frame_size * 2:
        raise VerificationError(f"Could not decode exact first and last frames of {path.name}")
    return result.stdout[:frame_size], result.stdout[frame_size:]


def _hero_middle_change(path: Path, total_frames: int, timeout: float) -> dict[str, object]:
    sample_frames = list(range(FPS // 2, total_frames - FPS // 2, FPS // 2))
    if len(sample_frames) < 3:
        raise VerificationError("Hero needs at least three middle samples")
    samples = _decode_selected_frames(path, sample_frames, 640, 360, timeout, "gray")
    if len(samples) != len(sample_frames):
        raise VerificationError("Hero middle samples are incomplete")
    grid_width = 80
    grid_height = 45
    tile_size = 8
    comparisons: list[dict[str, object]] = []
    active_tiles: set[tuple[int, int]] = set()
    for left, right in zip(samples, samples[1:]):
        tile_sums = [0] * (grid_width * grid_height)
        total = 0
        pixels = 640 * 360
        for y in range(360):
            row_offset = y * 640
            tile_y = min(y // tile_size, grid_height - 1)
            for x in range(640):
                delta = abs(left[row_offset + x] - right[row_offset + x])
                total += delta
                tile_x = min(x // tile_size, grid_width - 1)
                tile_sums[tile_y * grid_width + tile_x] += delta
        global_mad = total / pixels
        tile_mads = [value / (tile_size * tile_size) for value in tile_sums]
        peak = max(tile_mads)
        pair_tiles = [index for index, value in enumerate(tile_mads) if value >= 0.5]
        active_tiles.update((index % grid_width, index // grid_width) for index in pair_tiles)
        comparisons.append({"globalLumaMad": global_mad, "maxTileLumaMad": peak, "changedTileCount": len(pair_tiles), "active": peak >= 0.5 and global_mad >= 0.01})
    active_pairs = sum(1 for item in comparisons if item["active"] is True)
    peak_local = max(float(item["maxTileLumaMad"]) for item in comparisons)
    peak_global = max(float(item["globalLumaMad"]) for item in comparisons)
    if active_pairs < 2 or (len(active_tiles) < 2 and active_pairs < 3):
        raise VerificationError("Hero middle does not show repeated, spatially supported frame change")
    return {
        "sampleRateHz": 2,
        "sampleCount": len(samples),
        "comparisonCount": len(comparisons),
        "activeComparisonCount": active_pairs,
        "distinctChangedTiles": len(active_tiles),
        "maxTileLumaMad": peak_local,
        "maxGlobalLumaMad": peak_global,
        "thresholds": {"tileMad": 0.5, "globalMad": 0.01, "minimumActiveComparisons": 2},
        "method": "640x360 luma; 8x8 local grid plus whole-frame MAD at exact half-second frames",
    }


def _seek_samples(path: Path, duration: float, timeout: float) -> list[dict[str, float]]:
    results: list[dict[str, float]] = []
    for fraction in (0.25, 0.5, 0.75):
        target = duration * fraction
        probe = _run(
            ["ffmpeg", "-hide_banner", "-nostats", "-v", "info", "-copyts", "-ss", f"{target:.6f}", "-i", str(path), "-map", "0:v:0", "-vf", "showinfo", "-frames:v", "1", "-f", "null", "-"],
            min(timeout, 45.0),
        )
        timestamps = re.findall(r"\bpts_time:([0-9.]+)", probe.stderr.decode("utf-8", "replace"))
        if not timestamps:
            raise VerificationError(f"WebM cannot seek and decode its {fraction:.0%} sample")
        actual = float(timestamps[-1])
        if not math.isfinite(actual) or abs(actual - target) > 0.25:
            raise VerificationError(f"WebM seek landed outside tolerance at {fraction:.0%}")
        results.append({"targetSeconds": target, "decodedSeconds": actual, "toleranceSeconds": 0.25})
    return results


def _check_video(path: Path, slug: str, expected_frames: int, timeout: float, *, webm: bool = False) -> dict[str, object]:
    size = path.stat().st_size
    if slug == "05-hero":
        if size > 5_000_000:
            raise VerificationError(f"Hero output exceeds 5,000,000 bytes: {path.name}")
        size_notice = "below-2MB-target" if size < 2_000_000 else "within-2-to-5MB-target"
    else:
        if size >= 89_000_000:
            raise VerificationError(f"Video exceeds the strict 89,000,000 byte limit: {path.name}")
        size_notice = "within-size-limit"
    data = _probe(path, timeout)
    streams = data["streams"]
    video_streams = [item for item in streams if isinstance(item, dict) and item.get("codec_type") == "video"]
    audio_streams = [item for item in streams if isinstance(item, dict) and item.get("codec_type") == "audio"]
    if len(video_streams) != 1:
        raise VerificationError(f"Expected exactly one video stream in {path.name}")
    video = video_streams[0]
    container = data["format"]
    width = _integer(video.get("width"), f"{path.name} width", 1)
    height = _integer(video.get("height"), f"{path.name} height", 1)
    if (width, height) != (1920, 1080):
        raise VerificationError(f"Expected 1920x1080 in {path.name}, received {width}x{height}")
    if _fraction(video.get("avg_frame_rate"), f"{path.name} average frame rate") != Fraction(FPS, 1):
        raise VerificationError(f"Expected exactly 60fps in {path.name}")
    frames = _frame_count(video, path.name)
    if frames != expected_frames:
        raise VerificationError(f"Decoded frame count mismatch in {path.name}: {frames} != {expected_frames}")
    timestamps = _frame_timestamps(path, timeout)
    if len(timestamps) != frames:
        raise VerificationError(f"Decoded timestamp count mismatch in {path.name}")
    max_timestamp_error = 0.0
    previous_timestamp = -math.inf
    for index, timestamp in enumerate(timestamps):
        if timestamp <= previous_timestamp:
            raise VerificationError(f"Video timestamps are not strictly increasing in {path.name}")
        error = abs(timestamp - index / FPS)
        if error > 0.5 / FPS + 1e-6:
            raise VerificationError(f"Video frame timestamp is outside the fixed 60fps clock in {path.name}")
        max_timestamp_error = max(max_timestamp_error, error)
        previous_timestamp = timestamp
    duration = _stream_duration(video, container, path.name)
    expected_duration = expected_frames / FPS
    if abs(duration - expected_duration) > 1.0 / FPS + 1e-6:
        raise VerificationError(f"Duration differs from timeline by more than one frame in {path.name}")
    if webm:
        if video.get("codec_name") != "vp9" or audio_streams:
            raise VerificationError("Hero WebM must contain VP9 video and no audio stream")
    elif video.get("codec_name") != "h264" or video.get("pix_fmt") != "yuv420p":
        raise VerificationError(f"Expected H.264 yuv420p video in {path.name}")
    else:
        _validate_audio_streams(slug, audio_streams, path.name)
    audio_format: dict[str, object] | None = None
    audio_tolerance = 2 * 1024 / 48000
    try:
        format_duration = float(container.get("duration"))
    except (TypeError, ValueError):
        format_duration = duration
    if not math.isfinite(format_duration) or abs(format_duration - duration) > (audio_tolerance if audio_streams else 1.0 / FPS) + 1e-6:
        raise VerificationError(f"Container and video stream duration disagree in {path.name}")
    if not webm and slug != "05-hero":
        audio = audio_streams[0]
        if str(audio.get("sample_rate")) != "48000" or audio.get("channels") != 2:
            raise VerificationError(f"Expected 48 kHz stereo AAC in {path.name}")
        if audio.get("channel_layout") not in (None, "stereo"):
            raise VerificationError(f"Expected stereo AAC channel layout in {path.name}")
        audio_duration = _stream_duration(audio, container, path.name, allow_container=False)
        if abs(audio_duration - duration) > audio_tolerance + 1e-6 or abs(audio_duration - expected_duration) > audio_tolerance + 1e-6:
            raise VerificationError(f"AAC and video durations disagree by more than two AAC packets in {path.name}")
        try:
            audio_start = float(audio.get("start_time", 0.0))
        except (TypeError, ValueError) as exc:
            raise VerificationError(f"AAC start time is invalid in {path.name}") from exc
        if not math.isfinite(audio_start) or abs(audio_start) > audio_tolerance:
            raise VerificationError(f"AAC starts outside the allowed timeline tolerance in {path.name}")
        audio_format = {
            "sampleRate": 48000,
            "channels": 2,
            "channelLayout": audio.get("channel_layout", "stereo"),
            "duration": audio_duration,
            "startTime": audio_start,
            "durationToleranceSeconds": audio_tolerance,
        }
    return {
        "path": path.name,
        "bytes": size,
        "width": width,
        "height": height,
        "fps": FPS,
        "duration": duration,
        "frames": frames,
        "timestampCount": len(timestamps),
        "maxTimestampErrorSeconds": max_timestamp_error,
        "videoCodec": video.get("codec_name"),
        "pixelFormat": video.get("pix_fmt"),
        "audioCodecs": [item.get("codec_name") for item in audio_streams],
        "audioFormat": audio_format,
        "containerDuration": format_duration,
        "sizeStatus": size_notice,
    }


def _verify_slug(slug: str, out_root: Path) -> dict[str, object]:
    basename = SLUGS[slug]
    folder = out_root / slug
    review_dir = out_root / "review" / slug
    timeline, title, source_paths = _timeline_and_title(slug, out_root)
    source_commit = _source_commit()
    total_frames = int(timeline["totalFrames"])
    expected_duration = total_frames / FPS
    timeout = max(90.0, min(2400.0, expected_duration * 8.0 + 90.0))
    layout_path: Path | None = None
    layout_summary: dict[str, object] | None = None
    if slug != "05-hero":
        layout_path = review_dir / "layout.json"
        layout = _read_json(layout_path, out_root)
        if not isinstance(layout, dict) or layout.get("version") != 1 or layout.get("width") != 1920 or layout.get("height") != 1080 or layout.get("fps") != FPS:
            raise VerificationError(f"Layout report header is invalid for {slug}")
        layout_scenes = layout.get("scenes")
        if not isinstance(layout_scenes, list) or len(layout_scenes) != len(timeline["scenes"]):
            raise VerificationError(f"Layout report scene count does not match timeline for {slug}")
        issue_totals: dict[str, int] = {}
        for index, (layout_scene, timeline_scene) in enumerate(zip(layout_scenes, timeline["scenes"], strict=True)):
            if not isinstance(layout_scene, dict) or layout_scene.get("id") != timeline_scene.get("id") or layout_scene.get("index") != index:
                raise VerificationError(f"Layout report scene identity is invalid at index {index} for {slug}")
            if layout_scene.get("measured") is not True:
                raise VerificationError(f"Layout report has an unmeasured scene at index {index} for {slug}")
            counts = layout_scene.get("issueCounts")
            if not isinstance(counts, dict):
                raise VerificationError(f"Layout report has no issue counts at index {index} for {slug}")
            for key, count in counts.items():
                value = _integer(count, f"layout scene {index} issue count", 0)
                issue_totals[key] = issue_totals.get(key, 0) + value
        layout_summary = {"sceneCount": len(layout_scenes), "malformedProbeRecords": _integer(layout.get("malformedProbeRecords"), "layout.malformedProbeRecords", 0), "issueTotals": issue_totals}
    mp4 = _require_file(folder / f"{basename}.mp4", out_root)
    outputs: dict[str, object] = {"mp4": _check_video(mp4, slug, total_frames, timeout)}
    if layout_summary is not None:
        outputs["layout"] = layout_summary
    outputs["mp4Faststart"] = _check_mp4_faststart(mp4)
    webm: Path | None = None
    if slug == "05-hero":
        webm = _require_file(folder / f"{basename}.webm", out_root)
        outputs["webm"] = _check_video(webm, slug, total_frames, timeout, webm=True)

    vtt: Path | None = None
    poster: Path
    chapters: Path | None = None
    thumb_records: dict[str, dict[str, object]] = {}
    if slug == "05-hero":
        poster = _require_file(folder / "shadowplayer_05_hero-poster.webp", out_root)
    else:
        vtt = _require_file(folder / f"{basename}.vtt", out_root)
        outputs["vtt"] = _check_vtt(vtt, expected_duration)
        poster = _require_file(folder / "poster.webp", out_root)
    outputs["poster"] = _thumbnail_stats(poster)
    if slug in CHAPTER_SLUGS:
        chapters = _require_file(folder / "chapters.json", out_root)
        chapter_data = _read_json(chapters, out_root)
        if not isinstance(chapter_data, list) or not chapter_data:
            raise VerificationError(f"chapters.json must be a non-empty array for {slug}")
        previous = -1.0
        checked_chapters: list[dict[str, object]] = []
        for index, chapter in enumerate(chapter_data):
            if not isinstance(chapter, dict) or not isinstance(chapter.get("title"), str) or not chapter["title"].strip():
                raise VerificationError(f"Chapter {index} needs a non-empty title")
            at = _finite_number(chapter.get("time"), f"chapter[{index}].time")
            if at < 0 or at >= expected_duration or at <= previous:
                raise VerificationError(f"Chapter times must be strictly increasing and within the video for {slug}")
            thumb_rel = chapter.get("thumbnail")
            if not isinstance(thumb_rel, str) or not thumb_rel.lower().endswith(".webp"):
                raise VerificationError(f"Chapter {index} needs a relative WebP thumbnail")
            thumb_path = _artifact_path(folder, thumb_rel)
            thumb_stats = _thumbnail_stats(_require_file(thumb_path, out_root))
            thumb_records[thumb_rel] = thumb_stats
            checked_chapters.append({"time": at, "thumbnail": thumb_rel, **thumb_stats})
            previous = at
        outputs["chapters"] = {"count": len(checked_chapters), "items": checked_chapters}

    event_checks: dict[str, object] = {}
    media_paths = [("mp4", mp4, outputs["mp4"])]
    if webm is not None:
        media_paths.append(("webm", webm, outputs["webm"]))
    watermark_results: dict[str, object] = {}
    watermark_errors: list[str] = []
    logo_masks: tuple[tuple[int, ...], tuple[int, ...], dict[str, int]] | None = None
    logo_reference_error: str | None = None
    try:
        logo_masks = _load_visible_mark_masks(Path(__file__).resolve().parents[2] / "assets" / "brand" / "kingsley-watermark.webp")
    except Exception as exc:
        logo_reference_error = _safe_failure(exc)
    expected_public_id = SLUG_PUBLIC_IDS[slug]
    for media_label, media_path, media_metrics in media_paths:
        try:
            if not isinstance(media_metrics, dict):
                raise VerificationError("Video measurements are unavailable for watermark sampling")
            frame_indices = _watermark_sample_indices(_integer(media_metrics.get("frames"), f"{media_label}.frames", 1))
            sampled_frames = _decode_watermark_frames(media_path, frame_indices, timeout)
            readback = _watermark_frame_report(sampled_frames, frame_indices, expected_public_id, logo_masks, slug != "05-hero")
            if logo_reference_error is not None:
                readback["visibleK"]["referenceError"] = logo_reference_error
        except Exception as exc:
            readback = {
                "expectedId": expected_public_id,
                "identity": {"status": "unavailable", "detectedId": None, "sampleCount": 0, "reason": "readback-failed"},
                "visibleK": {"status": "unavailable", "expectedVisible": slug != "05-hero", "passed": False, "sampleCount": 0},
                "sampleFrameIndices": [],
                "passed": False,
                "error": _safe_failure(exc),
            }
        watermark_results[media_label] = readback
        identity_result = readback.get("identity")
        logo_result = readback.get("visibleK")
        if not isinstance(identity_result, dict) or identity_result.get("detectedId") != expected_public_id:
            detected = identity_result.get("detectedId") if isinstance(identity_result, dict) else None
            score = identity_result.get("score") if isinstance(identity_result, dict) else None
            margin = identity_result.get("margin") if isinstance(identity_result, dict) else None
            watermark_errors.append(f"{media_label}: expected hidden id {expected_public_id}; detected={detected!r}, score={score}, margin={margin}.")
        if not isinstance(logo_result, dict) or logo_result.get("passed") is not True:
            status = logo_result.get("status") if isinstance(logo_result, dict) else "unavailable"
            count = logo_result.get("visibleSamples") if isinstance(logo_result, dict) else 0
            watermark_errors.append(f"{media_label}: visible K watermark expectation failed; status={status}, visibleSamples={count}.")
    outputs["watermarkReadback"] = watermark_results
    for media_label, media_path, media_metrics in media_paths:
        if not isinstance(media_metrics, dict):
            raise VerificationError(f"Missing probed measurements for {media_label}")
        media_duration = float(media_metrics["duration"])
        black = _detect_events(media_path, "video", "blackdetect", f"blackdetect=d={BLACK_MIN_SECONDS}:pix_th={BLACK_PIX_THRESHOLD}:pic_th={BLACK_PICTURE_THRESHOLD}", timeout, media_duration)
        if black:
            details = _event_failure_details(black, timeline["scenes"], media_duration)
            raise VerificationError(f"Sustained near-black frames detected; {details}")
        freeze = _detect_events(media_path, "video", "freezedetect", f"freezedetect=n=-60dB:d={FREEZE_MIN_SECONDS}", timeout, media_duration)
        if freeze:
            details = _event_failure_details(freeze, timeline["scenes"], media_duration)
            raise VerificationError(f"Freeze of at least {FREEZE_MIN_SECONDS:g}s detected; {details}")
        event_checks[media_label] = {
            "black": {"thresholdSeconds": BLACK_MIN_SECONDS, "events": black},
            "freeze": {"thresholdSeconds": FREEZE_MIN_SECONDS, "events": freeze},
        }
    outputs["visualEvents"] = event_checks
    if slug != "05-hero":
        silence = _detect_events(mp4, "audio", "silencedetect", f"silencedetect=noise={SILENCE_DB}dB:d={SILENCE_MIN_SECONDS}", timeout, expected_duration)
        if silence:
            details = _event_failure_details(silence, timeline["scenes"], expected_duration)
            raise VerificationError(f"Sustained silence of at least {SILENCE_MIN_SECONDS:g}s detected; {details}")
        outputs["silenceEvents"] = {"noiseDb": SILENCE_DB, "thresholdSeconds": SILENCE_MIN_SECONDS, "events": silence}
        lufs = _validate_integrated_lufs(_integrated_lufs(mp4, timeout), mp4.name)
        outputs["integratedLufs"] = lufs

    for media in [mp4] + ([webm] if webm else []):
        if media is None:
            continue
        result = _run(["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-xerror", "-i", str(media), "-map", "0:v:0", "-map", "0:a?", "-f", "null", "-"], timeout)
        del result
    if webm is not None:
        outputs["webmSeek"] = _seek_samples(webm, expected_duration, timeout)
        comparisons: dict[str, object] = {}
        for media in (mp4, webm):
            first, last = _first_last_rgb(media, total_frames - 1, 1920, 1080, timeout)
            score = _luma_ssim_psnr(first, last, 1920, 1080)
            ssim = float(score["ssim"])
            psnr_ok = score["psnrDb"] == "infinity" or float(score["psnrDb"]) >= 30.0
            if not (bool(score["identical"]) or (ssim >= 0.95 and psnr_ok)):
                raise VerificationError(f"Hero first/last frame similarity failed for {media.name}")
            comparisons[media.suffix.lstrip(".")] = score
        outputs["heroFirstLast"] = comparisons
        outputs["heroMiddleChange"] = {
            "mp4": _hero_middle_change(mp4, total_frames, timeout),
            "webm": _hero_middle_change(webm, total_frames, timeout),
        }

    sample_frames = {0, total_frames - 1}
    sample_frames.update(range(0, total_frames, 10 * FPS))
    sample_frames.update(int(scene["from"]) for scene in timeline["scenes"])
    contact_paths = _contact_sheets(mp4, sorted(sample_frames), total_frames, review_dir, timeout)
    artifacts: dict[str, dict[str, object]] = {}
    for path in [mp4, *([webm] if webm else []), *([vtt] if vtt else []), poster, *([chapters] if chapters else []), *[folder / relative for relative in thumb_records], source_paths["timeline"], *([layout_path] if layout_path else []), *contact_paths]:
        if path is None:
            continue
        record = _file_record(path, out_root)
        artifacts[str(record["path"])] = {"bytes": record["bytes"], "sha256": record["sha256"]}
    result = {
        "schemaVersion": 1,
        "modifiedBy": MANIFEST_MODIFIED_BY,
        "verifiedBy": MODIFIED_BY,
        "sourceCommit": source_commit,
        "id": slug,
        "title": title,
        "passed": not watermark_errors,
        **({"errors": watermark_errors} if watermark_errors else {}),
        "metrics": {
            "width": 1920,
            "height": 1080,
            "fps": FPS,
            "duration": expected_duration,
            "frames": total_frames,
            "media": outputs,
            "thresholds": {
                "blackdetect": {"pixTh": BLACK_PIX_THRESHOLD, "picTh": BLACK_PICTURE_THRESHOLD, "minSeconds": BLACK_MIN_SECONDS},
                "freezedetect": {"minSeconds": FREEZE_MIN_SECONDS},
                "silencedetect": {"noiseDb": SILENCE_DB, "minSeconds": SILENCE_MIN_SECONDS},
                "heroFirstLast": {"ssimMinimum": 0.95, "psnrDbMinimum": 30.0, "allowExactIdentity": True},
                "heroMiddleLocalTileMadMinimum": 0.5,
                "heroMiddleGlobalMadMinimum": 0.01,
                "frameClockToleranceSeconds": 0.5 / FPS + 1e-6,
                "audioDurationToleranceSeconds": 2 * 1024 / 48000,
                "webmSeekToleranceSeconds": 0.25,
                "watermarkGrid": {"rows": WATERMARK_ROWS, "columns": WATERMARK_COLUMNS, "cellPixels": 64, "scoredHeight": WATERMARK_GRID_HEIGHT, "ignoredBottomPixels": WATERMARK_FRAME_HEIGHT - WATERMARK_GRID_HEIGHT},
                "watermarkReadback": {"sampleCount": WATERMARK_SAMPLE_COUNT, "scoreMinimum": WATERMARK_MIN_SCORE, "marginMinimum": WATERMARK_MIN_MARGIN, "winnerFractionMinimum": WATERMARK_MIN_WINNER_FRACTION},
                "visibleK": {"region": list(VISIBLE_MARK_REGION), "contrastLumaMinimum": VISIBLE_MARK_CONTRAST, "sampleFractionMinimum": VISIBLE_MARK_FRACTION},
            },
            "heuristicNotice": "Black, freeze, silence, and temporal-change checks are objective heuristics; they do not replace human content review.",
        },
        "artifacts": artifacts,
        "contactSheets": [item.relative_to(out_root).as_posix() for item in contact_paths],
        "sourceInputs": {"storyboardSha256": _sha256(source_paths["storyboard"])},
        "tools": {"ffmpeg": _tool_version("ffmpeg"), "ffprobe": _tool_version("ffprobe")},
    }
    return result


def _verify_single(slug: str, out_root: Path) -> bool:
    review_dir = out_root / "review" / slug
    review_dir.mkdir(parents=True, exist_ok=True)
    error_emitted = False
    try:
        result = _verify_slug(slug, out_root)
    except (VerificationError, OSError, ValueError, TypeError, KeyError, OverflowError) as exc:
        safe_error = _safe_failure(exc)
        _emit_failure(f"single {slug}", [safe_error])
        error_emitted = True
        result = {"schemaVersion": 1, "modifiedBy": MANIFEST_MODIFIED_BY, "verifiedBy": MODIFIED_BY, "id": slug, "passed": False, "errors": [safe_error]}
        try:
            timeline_path = review_dir / "timeline.json"
            try:
                timeline = _read_json(timeline_path, out_root)
            except (VerificationError, OSError):
                timeline = None
            total = timeline.get("totalFrames") if isinstance(timeline, dict) else None
            if isinstance(total, bool) or not isinstance(total, int) or total <= 0:
                media_path = out_root / slug / f"{SLUGS[slug]}.mp4"
                media_meta = _probe(_require_file(media_path, out_root), 120.0)
                video = next(item for item in media_meta["streams"] if isinstance(item, dict) and item.get("codec_type") == "video")
                total = _frame_count(video, media_path.name)
            candidates = {0, total - 1}
            candidates.update(range(0, total, 10 * FPS))
            if isinstance(timeline, dict) and isinstance(timeline.get("scenes"), list):
                for scene in timeline["scenes"]:
                    if isinstance(scene, dict) and isinstance(scene.get("from"), int) and not isinstance(scene.get("from"), bool):
                        candidates.add(scene["from"])
            media_path = _require_file(out_root / slug / f"{SLUGS[slug]}.mp4", out_root)
            pages = _contact_sheets(media_path, sorted(candidates), total, review_dir, max(90.0, min(2400.0, total / FPS * 8.0 + 90.0)))
            result["contactSheets"] = [page.relative_to(out_root).as_posix() for page in pages]
            result["artifacts"] = {str(record["path"]): {"bytes": record["bytes"], "sha256": record["sha256"]} for record in (_file_record(page, out_root) for page in pages)}
        except (VerificationError, OSError, ValueError, TypeError, KeyError, StopIteration) as contact_exc:
            result["contactError"] = _safe_failure(contact_exc)
    if not error_emitted and result.get("passed") is not True:
        errors = result.get("errors")
        if isinstance(errors, list):
            safe_details = [detail for detail in errors if isinstance(detail, str)]
            _emit_failure(f"single {slug}", safe_details or ["verification_failed: one or more quality checks failed."])
    _write_json_atomic(review_dir / "qa.json", result)
    return bool(result.get("passed"))


def _validate_watermark_report(report: dict[str, object], slug: str) -> None:
    metrics = report.get("metrics")
    media = metrics.get("media") if isinstance(metrics, dict) else None
    readbacks = media.get("watermarkReadback") if isinstance(media, dict) else None
    thresholds = metrics.get("thresholds") if isinstance(metrics, dict) else None
    grid = thresholds.get("watermarkGrid") if isinstance(thresholds, dict) else None
    if not isinstance(grid, dict) or grid.get("rows") != WATERMARK_ROWS or grid.get("columns") != WATERMARK_COLUMNS or grid.get("cellPixels") != 64 or grid.get("scoredHeight") != WATERMARK_GRID_HEIGHT or grid.get("ignoredBottomPixels") != WATERMARK_FRAME_HEIGHT - WATERMARK_GRID_HEIGHT:
        raise VerificationError("Watermark grid geometry is missing or differs from the release specification")
    expected_labels = {"mp4", "webm"} if slug == "05-hero" else {"mp4"}
    if not isinstance(readbacks, dict) or set(readbacks) != expected_labels:
        raise VerificationError(f"Watermark readback entries are missing or invalid for {slug}")
    expected_id = SLUG_PUBLIC_IDS[slug]
    expected_visible = slug != "05-hero"
    for media_label in expected_labels:
        item = readbacks[media_label]
        if not isinstance(item, dict) or item.get("passed") is not True or item.get("expectedId") != expected_id:
            raise VerificationError(f"Watermark readback did not pass for {slug} {media_label}")
        identity = item.get("identity")
        if not isinstance(identity, dict) or identity.get("status") != "identified" or identity.get("detectedId") != expected_id:
            raise VerificationError(f"Embedded watermark id was not independently identified for {slug} {media_label}")
        sample_count = _integer(identity.get("sampleCount"), "watermark.sampleCount", WATERMARK_MIN_SAMPLES)
        if sample_count > WATERMARK_MAX_SAMPLES:
            raise VerificationError("Watermark sample count exceeds its release limit")
        video_measure = media.get(media_label)
        if not isinstance(video_measure, dict):
            raise VerificationError(f"Video sample timing is missing for {slug} {media_label}")
        frame_count = _integer(video_measure.get("frames"), f"{media_label}.frames", sample_count)
        indices = item.get("sampleFrameIndices")
        if not isinstance(indices, list) or len(indices) != sample_count or len(set(indices)) != sample_count or indices != list(_watermark_sample_indices(frame_count, sample_count)):
            raise VerificationError("Watermark sample frame index report is incomplete")
        for index in indices:
            _integer(index, "watermark.sampleFrameIndex", 0)
        candidates = identity.get("candidateScores")
        if not isinstance(candidates, list) or len(candidates) != len(PUBLIC_VIDEO_IDS):
            raise VerificationError("Watermark candidate scores are incomplete")
        candidate_scores: dict[str, float] = {}
        for candidate in candidates:
            if not isinstance(candidate, dict) or not isinstance(candidate.get("id"), str) or candidate["id"] not in PUBLIC_VIDEO_IDS:
                raise VerificationError("Watermark candidate score identity is invalid")
            if candidate["id"] in candidate_scores:
                raise VerificationError("Watermark candidate score ids are duplicated")
            candidate_score = _finite_number(candidate.get("score"), "watermark.candidateScore")
            if candidate_score < -1.0 or candidate_score > 1.0:
                raise VerificationError("Watermark candidate correlation is outside [-1, 1]")
            candidate_scores[candidate["id"]] = candidate_score
        if set(candidate_scores) != set(PUBLIC_VIDEO_IDS):
            raise VerificationError("Watermark candidate score ids do not match the five fixed ids")
        top_score = candidate_scores[expected_id]
        runner_up_score = max(score for code_id, score in candidate_scores.items() if code_id != expected_id)
        reported_score = _finite_number(identity.get("score"), "watermark.score")
        reported_margin = _finite_number(identity.get("margin"), "watermark.margin")
        if top_score < max(candidate_scores.values()) or identity.get("topCandidateId") != expected_id:
            raise VerificationError("Expected watermark id is not the highest-scoring candidate")
        if reported_score < -1.0 or reported_score > 1.0 or reported_margin < 0.0 or reported_margin > 2.0:
            raise VerificationError("Watermark score or margin is outside its correlation bounds")
        if reported_score < WATERMARK_MIN_SCORE or reported_margin < WATERMARK_MIN_MARGIN:
            raise VerificationError("Watermark score or margin is below the release threshold")
        score_units = round(reported_score * 1_000_000)
        expected_score_units = round(top_score * 1_000_000)
        margin_units = round(reported_margin * 1_000_000)
        expected_margin_units = round((top_score - runner_up_score) * 1_000_000)
        if abs(score_units - expected_score_units) > 1 or abs(margin_units - expected_margin_units) > 1:
            raise VerificationError("Watermark aggregate score does not match candidate scores")
        winner_samples = _integer(identity.get("winnerSamples"), "watermark.winnerSamples", 0)
        if winner_samples < math.ceil(sample_count * WATERMARK_MIN_WINNER_FRACTION) or winner_samples > sample_count:
            raise VerificationError("Watermark winner is inconsistent across sampled frames")
        visible = item.get("visibleK")
        expected_status = "visible" if expected_visible else "not-visible"
        if not isinstance(visible, dict) or visible.get("passed") is not True or visible.get("expectedVisible") is not expected_visible or visible.get("status") != expected_status:
            raise VerificationError(f"Visible K watermark expectation failed for {slug} {media_label}")
        if visible.get("sampleCount") != sample_count:
            raise VerificationError("Visible K check does not use the same sampled frames as the hidden id")
        visible_samples = _integer(visible.get("visibleSamples"), "visibleK.visibleSamples", 0)
        required_visible = _integer(visible.get("requiredVisibleSamples"), "visibleK.requiredVisibleSamples", 1)
        if visible_samples > sample_count or required_visible > sample_count:
            raise VerificationError("Visible K sample counts are outside their frame range")
        if (expected_visible and visible_samples < required_visible) or (not expected_visible and visible_samples >= required_visible):
            raise VerificationError("Visible K sample evidence does not match the expected presence")


def _validate_shard(slug: str, out_root: Path) -> dict[str, object]:
    report_path = out_root / "review" / slug / "qa.json"
    report = _read_json(report_path, out_root)
    if not isinstance(report, dict) or report.get("schemaVersion") != 1 or report.get("id") != slug or report.get("passed") is not True:
        raise VerificationError(f"Shard QA report is missing, invalid, or failed for {slug}")
    if report.get("sourceCommit") != _source_commit():
        raise VerificationError(f"Shard source commit differs from this GitHub run for {slug}")
    _validate_watermark_report(report, slug)
    artifacts = report.get("artifacts")
    if not isinstance(artifacts, dict) or not artifacts:
        raise VerificationError(f"Shard artifact hash map is missing for {slug}")
    for relative, expected in artifacts.items():
        if not isinstance(expected, dict):
            raise VerificationError(f"Invalid artifact record in {slug} QA report")
        path = _artifact_path(out_root, relative)
        _require_file(path, out_root)
        if path.stat().st_size != expected.get("bytes") or _sha256(path) != expected.get("sha256"):
            raise VerificationError(f"Artifact changed after single-video QA: {relative}")
    return report


def _source_file_records() -> dict[str, dict[str, object]]:
    source_root = Path(__file__).resolve().parents[1]
    records: dict[str, dict[str, object]] = {}
    for relative in SOURCE_FILES:
        path = _artifact_path(source_root, relative)
        record = _file_record(path, source_root)
        records[relative] = {"bytes": record["bytes"], "sha256": record["sha256"]}
    return records


def _manifest_entry(slug: str, report: dict[str, object]) -> tuple[dict[str, object], dict[str, dict[str, object]]]:
    basename = SLUGS[slug]
    artifacts = report["artifacts"]
    assert isinstance(artifacts, dict)
    folder = slug
    mp4_rel = f"{folder}/{basename}.mp4"
    poster_rel = f"{folder}/shadowplayer_05_hero-poster.webp" if slug == "05-hero" else f"{folder}/poster.webp"
    vtt_rel = None if slug == "05-hero" else f"{folder}/{basename}.vtt"
    chapters_rel = f"{folder}/chapters.json" if slug in CHAPTER_SLUGS else None
    webm_rel = f"{folder}/{basename}.webm" if slug == "05-hero" else None
    required = [mp4_rel, poster_rel] + ([vtt_rel] if vtt_rel else []) + ([chapters_rel] if chapters_rel else []) + ([webm_rel] if webm_rel else [])
    for relative in required:
        if relative not in artifacts:
            raise VerificationError(f"Shard is missing consumer artifact hash: {relative}")
    metrics = report.get("metrics")
    if not isinstance(metrics, dict) or not isinstance(metrics.get("media"), dict):
        raise VerificationError(f"Shard measurements are missing for {slug}")
    media = metrics["media"]
    mp4_measure = media.get("mp4")
    if not isinstance(mp4_measure, dict):
        raise VerificationError(f"MP4 measurements are missing for {slug}")
    mp4_record = artifacts[mp4_rel]
    webm_record = artifacts[webm_rel] if webm_rel else None
    entry = {
        "id": slug,
        "title": report.get("title"),
        "src": mp4_rel,
        "poster": poster_rel,
        "vtt": vtt_rel,
        "chapters": chapters_rel,
        "webm": webm_rel,
        "width": mp4_measure.get("width"),
        "height": mp4_measure.get("height"),
        "fps": mp4_measure.get("fps"),
        "duration": mp4_measure.get("duration"),
        "frames": mp4_measure.get("frames"),
        "bytes": mp4_record.get("bytes"),
        "sha256": mp4_record.get("sha256"),
        "webmBytes": webm_record.get("bytes") if isinstance(webm_record, dict) else None,
        "webmSha256": webm_record.get("sha256") if isinstance(webm_record, dict) else None,
    }
    consumer_files: dict[str, dict[str, object]] = {}
    for relative, record in artifacts.items():
        if relative.startswith(f"{folder}/") and (relative == mp4_rel or relative == poster_rel or relative == vtt_rel or relative == chapters_rel or relative == webm_rel or relative.lower().endswith(".webp")):
            consumer_files[relative] = {"bytes": record["bytes"], "sha256": record["sha256"]}
    if not isinstance(entry.get("id"), str) or not isinstance(entry.get("title"), str) or not entry["title"].strip():
        raise VerificationError(f"Manifest identity fields are invalid for {slug}")
    if entry.get("width") != 1920 or entry.get("height") != 1080 or entry.get("fps") != FPS:
        raise VerificationError(f"Manifest video measurements are invalid for {slug}")
    if isinstance(entry.get("frames"), bool) or not isinstance(entry.get("frames"), int) or entry["frames"] <= 0:
        raise VerificationError(f"Manifest frame count is invalid for {slug}")
    _finite_number(entry.get("duration"), f"{slug}.duration")
    return entry, consumer_files


def _verify_all(out_root: Path) -> bool:
    reports: list[dict[str, object]] = []
    entries: list[dict[str, object]] = []
    file_map: dict[str, dict[str, object]] = {}
    errors: list[str] = []
    for slug in SLUGS:
        try:
            report = _validate_shard(slug, out_root)
            entry, files = _manifest_entry(slug, report)
            reports.append(report)
            entries.append(entry)
            overlap = set(file_map).intersection(files)
            if overlap:
                raise VerificationError(f"Duplicate publication paths: {sorted(overlap)}")
            file_map.update(files)
        except (VerificationError, OSError, ValueError, TypeError, KeyError) as exc:
            errors.append(f"{slug}: {_safe_failure(exc)}")
    source_commit: str | None = None
    source_files: dict[str, dict[str, object]] = {}
    if not errors:
        try:
            source_commit = _source_commit()
            if any(report.get("sourceCommit") != source_commit for report in reports):
                raise VerificationError("Video shards were not verified from the same GitHub commit")
            source_files = _source_file_records()
        except (VerificationError, OSError, ValueError, TypeError, KeyError) as exc:
            errors.append(f"source files: {_safe_failure(exc)}")
    if errors:
        _emit_failure("all", errors)
        _write_json_atomic(out_root / "qa_report.json", {"schemaVersion": 1, "passed": False, "modifiedBy": MANIFEST_MODIFIED_BY, "verifiedBy": MODIFIED_BY, "errors": errors})
        return False
    if set(source_files).intersection(file_map):
        failure = "verification_failed: Source and consumer file paths overlap."
        _emit_failure("all", [failure])
        _write_json_atomic(out_root / "qa_report.json", {"schemaVersion": 1, "passed": False, "modifiedBy": MANIFEST_MODIFIED_BY, "verifiedBy": MODIFIED_BY, "errors": [failure]})
        return False
    manifest = {"version": 1, "fps": FPS, "modifiedBy": MANIFEST_MODIFIED_BY, "verifiedBy": MODIFIED_BY, "sourceCommit": source_commit, "videos": entries, "files": file_map, "sourceFiles": source_files}
    qa_report = {
        "schemaVersion": 1,
        "passed": True,
        "modifiedBy": MANIFEST_MODIFIED_BY,
        "verifiedBy": MODIFIED_BY,
        "videos": [{"id": report["id"], "title": report["title"], "metrics": report["metrics"]} for report in reports],
        "sourceCommit": source_commit,
        "sourceFiles": len(source_files),
        "thresholds": {
            "durationSecondsMax": MAX_SECONDS,
            "heroDurationSeconds": [10, 15],
            "mainVideoBytesStrictMax": 89_000_000,
            "heroBytesHardMax": 5_000_000,
            "heroBytesCompressionTarget": [2_000_000, 5_000_000],
            "lufs": [AUDIO_LUFS_MIN, AUDIO_LUFS_MAX],
            "blackDetectSeconds": BLACK_MIN_SECONDS,
            "freezeDetectSeconds": FREEZE_MIN_SECONDS,
            "silenceDb": SILENCE_DB,
            "silenceSeconds": SILENCE_MIN_SECONDS,
            "heroSsimMin": 0.95,
            "heroPsnrDbMin": 30.0,
            "frameClockToleranceSeconds": 0.5 / FPS + 1e-6,
            "audioDurationToleranceSeconds": 2 * 1024 / 48000,
            "webmSeekToleranceSeconds": 0.25,
        },
    }
    _write_json_atomic(out_root / "manifest.json", manifest)
    _write_json_atomic(out_root / "qa_report.json", qa_report)
    return True


def _published_path(root: Path, relative: object) -> Path:
    if not isinstance(relative, str):
        raise VerificationError("Manifest artifact path is not a string")
    return _artifact_path(root, relative)


def _verify_published(root: Path) -> dict[str, object]:
    root = root.resolve(strict=True)
    if not root.is_dir():
        raise VerificationError("Published video path must be a directory")
    if (root / "review").exists() or (root / "qa_report.json").exists():
        raise VerificationError("Review artifacts and qa_report.json must not be published")
    manifest = _read_json(root / "manifest.json", root)
    if not isinstance(manifest, dict) or manifest.get("version") != 1 or manifest.get("fps") != FPS or manifest.get("modifiedBy") != MANIFEST_MODIFIED_BY or manifest.get("verifiedBy") != MODIFIED_BY:
        raise VerificationError("Published manifest header is invalid")
    if not isinstance(manifest.get("sourceCommit"), str) or not re.fullmatch(r"[0-9a-f]{40}", manifest["sourceCommit"]):
        raise VerificationError("Published manifest source commit is invalid")
    if manifest["sourceCommit"] != _source_commit():
        raise VerificationError("Published manifest commit does not match this GitHub run")
    videos = manifest.get("videos")
    files = manifest.get("files")
    source_files = manifest.get("sourceFiles")
    if not isinstance(videos, list) or len(videos) != len(SLUGS) or not isinstance(files, dict) or not isinstance(source_files, dict):
        raise VerificationError("Published manifest must list five videos and separate consumer/source hash maps")
    if set(source_files) != set(SOURCE_FILES):
        raise VerificationError("Published manifest source file inventory differs from the fixed release list")
    by_id: dict[str, dict[str, object]] = {}
    expected_paths: set[str] = set()
    for item in videos:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or item["id"] not in SLUGS or item["id"] in by_id:
            raise VerificationError("Published manifest contains an unknown or duplicate video id")
        slug = item["id"]
        by_id[slug] = item
        if not isinstance(item.get("title"), str) or not item["title"].strip():
            raise VerificationError(f"Published title is missing for {slug}")
        if item.get("fps") != FPS or item.get("width") != 1920 or item.get("height") != 1080:
            raise VerificationError(f"Published stream metadata is invalid for {slug}")
        frames = _integer(item.get("frames"), f"{slug}.frames", 1)
        duration = _finite_number(item.get("duration"), f"{slug}.duration")
        if abs(duration - frames / FPS) > 1.0 / FPS + 1e-6:
            raise VerificationError(f"Published duration/frame metadata disagree for {slug}")
        if slug == "05-hero":
            if not 10 * FPS <= frames <= 15 * FPS:
                raise VerificationError("Published Hero duration is outside 10–15 seconds")
        elif frames / FPS > MAX_SECONDS[slug]:
            raise VerificationError(f"Published duration limit exceeded for {slug}")
        basename = SLUGS[slug]
        expected_paths_for_slug = {
            "src": f"{slug}/{basename}.mp4",
            "poster": f"{slug}/shadowplayer_05_hero-poster.webp" if slug == "05-hero" else f"{slug}/poster.webp",
            "vtt": None if slug == "05-hero" else f"{slug}/{basename}.vtt",
            "chapters": f"{slug}/chapters.json" if slug in CHAPTER_SLUGS else None,
            "webm": f"{slug}/{basename}.webm" if slug == "05-hero" else None,
        }
        for field, expected_path in expected_paths_for_slug.items():
            if item.get(field) != expected_path:
                raise VerificationError(f"Published {field} path does not match the fixed name for {slug}")
        required = ["src", "poster"] + ([] if slug == "05-hero" else ["vtt"])
        required += ["chapters"] if slug in CHAPTER_SLUGS else []
        required += ["webm"] if slug == "05-hero" else []
        for field in ("src", "poster", "vtt", "chapters", "webm"):
            value = item.get(field)
            if field in required and value is None:
                raise VerificationError(f"Published {field} path is required for {slug}")
            if value is not None:
                path = _published_path(root, value)
                _require_file(path, root)
                expected_paths.add(PurePosixPath(value).as_posix())
        mp4_record = files.get(item.get("src"))
        if not isinstance(mp4_record, dict) or mp4_record.get("bytes") != item.get("bytes") or mp4_record.get("sha256") != item.get("sha256"):
            raise VerificationError(f"Published MP4 manifest/hash map disagree for {slug}")
        if slug == "05-hero":
            webm_record = files.get(item.get("webm"))
            if not isinstance(webm_record, dict) or webm_record.get("bytes") != item.get("webmBytes") or webm_record.get("sha256") != item.get("webmSha256"):
                raise VerificationError("Published Hero WebM manifest/hash map disagree")
        if slug in CHAPTER_SLUGS:
            chapter_path = _published_path(root, item.get("chapters"))
            chapters = _read_json(chapter_path, root)
            if not isinstance(chapters, list) or not chapters:
                raise VerificationError(f"Published chapters are invalid for {slug}")
            previous = -1.0
            for chapter in chapters:
                if not isinstance(chapter, dict) or not isinstance(chapter.get("title"), str) or not chapter["title"].strip():
                    raise VerificationError(f"Published chapter entry is invalid for {slug}")
                at = _finite_number(chapter.get("time"), "chapter.time")
                if at < 0 or at >= duration or at <= previous:
                    raise VerificationError(f"Published chapter time is invalid for {slug}")
                thumbnail = chapter.get("thumbnail")
                if not isinstance(thumbnail, str) or not thumbnail.lower().endswith(".webp"):
                    raise VerificationError(f"Published thumbnail path is invalid for {slug}")
                thumbnail_relative = PurePosixPath(thumbnail).as_posix()
                thumb_path = _published_path(root / slug, thumbnail_relative)
                _require_file(thumb_path, root)
                expected_paths.add(f"{slug}/{thumbnail_relative}")
                previous = at
        if slug != "05-hero":
            vtt_path = _published_path(root, item.get("vtt"))
            _check_vtt(vtt_path, duration)
    if set(by_id) != set(SLUGS):
        raise VerificationError("Published manifest does not contain all five required ids")
    if set(files) != expected_paths:
        raise VerificationError("Published files hash map does not exactly match referenced consumer artifacts")
    for slug in SLUGS:
        folder = root / slug
        for path in folder.rglob("*"):
            if path.is_symlink():
                raise VerificationError(f"Published slug contains a symbolic link: {path.relative_to(root).as_posix()}")
            if not path.is_file():
                continue
            if path.suffix.lower() in {".mp4", ".webm", ".vtt", ".webp"} or path.name == "chapters.json":
                relative = path.relative_to(root).as_posix()
                if relative not in expected_paths:
                    raise VerificationError(f"Unmanifested consumer media file is present: {relative}")
    checked: list[dict[str, object]] = []
    for relative, record in files.items():
        if not isinstance(record, dict):
            raise VerificationError(f"Invalid published file record: {relative}")
        path = _published_path(root, relative)
        _require_file(path, root)
        size = path.stat().st_size
        digest = _sha256(path)
        if size != record.get("bytes") or digest != record.get("sha256"):
            raise VerificationError(f"Published content hash or size mismatch: {relative}")
        checked.append({"path": relative, "bytes": size, "sha256": digest})
    checked_sources: list[dict[str, object]] = []
    for relative, record in source_files.items():
        if not isinstance(record, dict):
            raise VerificationError(f"Invalid published source record: {relative}")
        path = _published_path(root, relative)
        _require_file(path, root)
        size = path.stat().st_size
        digest = _sha256(path)
        if size != record.get("bytes") or digest != record.get("sha256"):
            raise VerificationError(f"Published source hash or size mismatch: {relative}")
        checked_sources.append({"path": relative, "bytes": size, "sha256": digest})
    for slug, item in by_id.items():
        mp4_path = _published_path(root, item["src"])
        mp4_size = mp4_path.stat().st_size
        if slug == "05-hero":
            if mp4_size > 5_000_000 or mp4_size != item["bytes"]:
                raise VerificationError("Published Hero MP4 exceeds its byte cap or metadata differs")
            webm_path = _published_path(root, item["webm"])
            if webm_path.stat().st_size > 5_000_000 or webm_path.stat().st_size != item["webmBytes"]:
                raise VerificationError("Published Hero WebM exceeds its byte cap or metadata differs")
        elif mp4_size >= 89_000_000 or mp4_size != item["bytes"]:
            raise VerificationError(f"Published MP4 exceeds its byte cap or metadata differs for {slug}")
    return {"passed": True, "sourceCommit": manifest["sourceCommit"], "videos": len(videos), "consumerFiles": len(checked), "sourceFiles": len(checked_sources), "checked": checked, "mode": "stdlib-only; no ffmpeg, Pillow, or review artifacts required"}


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Verify ShadowPlayer video artifacts without lowering configured checks.")
    parser.add_argument("command", choices=[*SLUGS, "all", "published", "read-id"])
    parser.add_argument("path", help="Output directory, published video directory, or one video file for read-id")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    path = Path(args.path)
    try:
        if args.command == "read-id":
            result = _read_watermark_identity(path)
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
            return _watermark_cli_exit_code(result)
        if args.command == "published":
            result = _verify_published(path)
            print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
            return 0
        out_root = path.resolve(strict=True)
        if not out_root.is_dir():
            raise VerificationError("Output path must be an existing directory")
        if args.command == "all":
            ok = _verify_all(out_root)
            print("All five video shards passed and final manifest/report were written." if ok else "Final verification failed; see qa_report.json.", file=sys.stderr if not ok else sys.stdout)
            return 0 if ok else 1
        ok = _verify_single(args.command, out_root)
        print(f"{args.command}: {'PASS' if ok else 'FAIL'}", file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1
    except (VerificationError, OSError) as exc:
        print(f"verify: {_safe_failure(exc)}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
