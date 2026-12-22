#!/usr/bin/env python3
"""Build deterministic scene timing, original score, voiceover, and captions."""

from __future__ import annotations

import argparse
import html
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from typing import Any

# OpenAI-Codex_film44_audio
# OpenAI-Codex_Website03

FPS = 60
SAMPLE_RATE = 48_000
SAMPLES_PER_FRAME = 800
VOICE_LEAD_SECONDS = 0.12
VOICE_GAP_SECONDS = 0.16
VOICE_TAIL_SECONDS = 0.24
VISUAL_SETTLE_SECONDS = 0.60
DUCK_LEVEL = 0.22
DUCK_ATTACK_SECONDS = 0.08
DUCK_RELEASE_SECONDS = 0.28
MAX_SCENES = 200
MAX_TEXT_CHARS = 8_000
MAX_TOTAL_SECONDS = 900
MAX_SCENE_BEATS = 4_096
LOUDNESS_I = -15.0
LOUDNESS_TP = -1.5
LOUDNESS_LRA = 11.0
MIX_OUTPUT_ATTENUATION_DB = -12.0
SOFT_SLUGS = {"01-tour", "02-website", "04-tutorial"}
ALL_SLUGS = SOFT_SLUGS | {"03-trailer", "05-hero"}
MAJOR_SCALE = (0, 2, 4, 5, 7, 9, 11)
MINOR_SCALE = (0, 2, 3, 5, 7, 8, 10)

SOFT_PRESETS: dict[str, dict[str, Any]] = {
    "01-tour": {
        "tonic": 60, "mode": "major", "progression": (0, 5, 3, 4),
        "melody": (0, 2, 4, 2, 5, 4, 2, 1), "pad": 0.038,
        "melody_gain": 0.026, "chime": 0.012, "pulse": 0.0012, "harmonic": 0.13,
    },
    "02-website": {
        "tonic": 62, "mode": "major", "progression": (0, 3, 5, 4),
        "melody": (0, 4, 2, 5, 4, 2, 1, 2), "pad": 0.031,
        "melody_gain": 0.034, "chime": 0.018, "pulse": 0.0010, "harmonic": 0.20,
    },
    "04-tutorial": {
        "tonic": 67, "mode": "major", "progression": (0, 4, 1, 5),
        "melody": (0, 2, 3, 4, 2, 5, 4, 2), "pad": 0.030,
        "melody_gain": 0.023, "chime": 0.010, "pulse": 0.0020, "harmonic": 0.10,
    },
}


class ScoreError(Exception):
    """Raised when a storyboard cannot be rendered safely."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ScoreError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _read_storyboard(project_root: Path, slug: str) -> dict[str, Any]:
    path = project_root / "videos" / slug / "storyboard.json"
    if path.is_symlink() or not path.is_file():
        raise ScoreError(f"Storyboard is missing or is a symbolic link: {path}")
    resolved = path.resolve(strict=True)
    if not resolved.is_relative_to(project_root):
        raise ScoreError("Storyboard resolves outside the Website workspace.")
    try:
        with resolved.open("r", encoding="utf-8") as source:
            data = json.load(source, object_pairs_hook=_unique_object)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ScoreError(f"Unable to read storyboard JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("id") != slug:
        raise ScoreError("Storyboard root must be an object with the requested id.")
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        raise ScoreError("Storyboard title must be a non-empty string.")
    bpm = data.get("bpm")
    if isinstance(bpm, bool) or not isinstance(bpm, (int, float)):
        raise ScoreError("Storyboard bpm must be numeric.")
    if not math.isfinite(float(bpm)) or not 20 <= float(bpm) <= 240:
        raise ScoreError("Storyboard bpm must be finite and between 20 and 240.")
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes or len(scenes) > MAX_SCENES:
        raise ScoreError(f"Storyboard scenes must contain 1 to {MAX_SCENES} entries.")
    scene_ids: set[str] = set()
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            raise ScoreError(f"Scene {index + 1} must be an object.")
        scene_id = scene.get("id")
        if not isinstance(scene_id, str) or not scene_id.strip() or scene_id in scene_ids:
            raise ScoreError(f"Scene {index + 1} needs a unique, non-empty id.")
        scene_ids.add(scene_id)
        if not isinstance(scene.get("title"), str) or not scene["title"].strip():
            raise ScoreError(f"Scene {scene_id} needs a non-empty title.")
        if "from" in scene or "durationInFrames" in scene:
            raise ScoreError(
                f"Scene {scene_id} already has a generated timing field; refusing to replace it."
            )
        for key in ("speech", "caption"):
            value = scene.get(key, "")
            if not isinstance(value, str) or len(value) > MAX_TEXT_CHARS:
                raise ScoreError(f"Scene {scene_id} {key} must be text within the size limit.")
    return data


def _beat_count(value: Any, scene_id: str) -> int:
    if isinstance(value, bool):
        raise ScoreError(f"Scene {scene_id} beats must not be boolean.")
    if isinstance(value, int):
        count = value
    elif isinstance(value, float) and math.isfinite(value) and value.is_integer():
        count = int(value)
    elif isinstance(value, list):
        if not value:
            raise ScoreError(f"Scene {scene_id} beats must not be empty.")
        if all(isinstance(item, (int, float)) and not isinstance(item, bool) for item in value):
            positions = [float(item) for item in value]
            if not all(math.isfinite(item) and item >= 0 for item in positions):
                raise ScoreError(f"Scene {scene_id} beat positions must be finite and non-negative.")
            count = math.floor(max(positions)) + 1
        elif all(isinstance(item, dict) and "beat" in item for item in value):
            positions = [item["beat"] for item in value]
            if any(isinstance(item, bool) or not isinstance(item, (int, float)) for item in positions):
                raise ScoreError(f"Scene {scene_id} beat positions must be numbers.")
            if not all(math.isfinite(float(item)) and float(item) >= 0 for item in positions):
                raise ScoreError(f"Scene {scene_id} beat positions must be finite and non-negative.")
            count = math.floor(max(float(item) for item in positions)) + 1
        else:
            count = len(value)
    elif isinstance(value, dict) and "count" in value:
        raw = value["count"]
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise ScoreError(f"Scene {scene_id} beats.count must be numeric.")
        if not math.isfinite(float(raw)) or not float(raw).is_integer():
            raise ScoreError(f"Scene {scene_id} beats.count must be a finite integer.")
        count = int(raw)
    else:
        raise ScoreError(f"Scene {scene_id} must define beats as a count or list.")
    if not 1 <= count <= MAX_SCENE_BEATS:
        raise ScoreError(f"Scene {scene_id} beat count must be between 1 and {MAX_SCENE_BEATS}.")
    return int(count)


def _segments(text: str) -> list[str]:
    normalized = " ".join(text.split())
    if not normalized:
        return []
    return [sentence for sentence in re.split(r"(?<=[.!?])\s+", normalized) if sentence]


def _split_caption_sentence(sentence: str, max_chars: int = 88) -> list[str]:
    words = sentence.split()
    result: list[str] = []
    while words:
        remaining = " ".join(words)
        if len(remaining) <= max_chars:
            result.append(remaining)
            break
        group_count = max(2, math.ceil(len(remaining) / max_chars))
        target_length = len(remaining) / group_count
        candidates: list[tuple[float, int]] = []
        for split_at in range(1, len(words)):
            left = " ".join(words[:split_at])
            right = " ".join(words[split_at:])
            if len(left) > max_chars:
                break
            if len(right) > max_chars * (group_count - 1):
                continue
            clause_end = words[split_at - 1].endswith((",", ";", ":", "—", "–"))
            score = abs(len(left) - target_length) - (8 if clause_end else 0)
            candidates.append((score, split_at))
        if candidates:
            split_at = min(candidates, key=lambda candidate: candidate[0])[1]
        else:
            split_at = max(
                (
                    index
                    for index in range(1, len(words) + 1)
                    if len(" ".join(words[:index])) <= max_chars
                ),
                default=0,
            )
            if split_at == 0:
                result.append(words.pop(0))
                continue
        result.append(" ".join(words[:split_at]))
        words = words[split_at:]
    return result


def _caption_segments(text: str, max_chars: int = 88) -> list[str]:
    result: list[str] = []
    for sentence in _segments(text):
        result.extend(_split_caption_sentence(sentence, max_chars))
    return result


def _wrap_caption(text: str, max_chars: int = 44) -> str:
    if len(text) <= max_chars:
        return text
    words = text.split()
    candidates: list[tuple[float, int]] = []
    for split_at in range(1, len(words)):
        left = " ".join(words[:split_at])
        right = " ".join(words[split_at:])
        if len(left) > max_chars or len(right) > max_chars:
            continue
        clause_end = words[split_at - 1].endswith((",", ";", ":", "—", "–"))
        score = abs(len(left) - len(right)) - (4 if clause_end else 0)
        candidates.append((score, split_at))
    if candidates:
        split_at = min(candidates, key=lambda candidate: candidate[0])[1]
        return " ".join(words[:split_at]) + "\n" + " ".join(words[split_at:])
    return text


def _work_directory(raw: str) -> Path:
    candidate = Path(raw)
    if not candidate.is_absolute() or candidate.is_symlink() or not candidate.is_dir():
        raise ScoreError("WORK must be an existing absolute, non-symbolic-link directory.")
    try:
        return candidate.resolve(strict=True)
    except OSError as exc:
        raise ScoreError(f"Unable to resolve WORK: {exc}") from exc


def _outputs(work: Path, slug: str) -> dict[str, Path]:
    names = ["timeline.json"] if slug == "05-hero" else [
        "timeline.json", "mix.wav", "captions.vtt", "captions.json"
    ]
    result = {name: work / name for name in names}
    for name, path in result.items():
        if os.path.lexists(path):
            raise ScoreError(f"Refusing to replace existing output: {name}")
    return result


def _stage_json(directory: Path, name: str, data: Any) -> Path:
    path = directory / name
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as target:
        target.write(text)
    return path


def _publish(artifacts: dict[Path, Path]) -> None:
    created: list[Path] = []
    try:
        for staged, destination in artifacts.items():
            os.link(staged, destination)
            created.append(destination)
    except Exception:
        for path in reversed(created):
            try:
                path.unlink()
            except OSError:
                pass
        raise


def _voice() -> tuple[Any, Any]:
    raw_model = os.environ.get("PIPER_MODEL", "")
    model = Path(raw_model)
    config = Path(str(model) + ".json")
    if (
        not raw_model
        or not model.is_absolute()
        or model.name != "en_US-ljspeech-high.onnx"
        or model.suffix.lower() != ".onnx"
        or not model.is_file()
        or not config.is_file()
    ):
        raise ScoreError("PIPER_MODEL and its adjacent .onnx.json configuration are required.")
    try:
        from piper import PiperVoice, SynthesisConfig
    except ImportError as exc:
        raise ScoreError("Piper 1.3.0 is unavailable in the configured Python environment.") from exc
    try:
        loaded = PiperVoice.load(str(model), config_path=str(config), use_cuda=False)
    except Exception as exc:
        raise ScoreError(f"Piper could not load the configured local voice: {exc}") from exc
    return loaded, SynthesisConfig(volume=0.95, normalize_audio=False)


def _resample_phrase(chunk: Any, np: Any) -> Any:
    source_rate = int(chunk.sample_rate)
    channels = int(chunk.sample_channels)
    if source_rate <= 0 or channels <= 0:
        raise ScoreError("Piper returned an invalid audio format.")
    audio = np.asarray(chunk.audio_float_array, dtype=np.float32)
    if audio.size == 0:
        raise ScoreError("Piper returned an empty speech phrase.")
    if audio.ndim > 1:
        audio = audio.reshape(-1, channels).mean(axis=1, dtype=np.float32)
    elif channels > 1:
        if audio.size % channels:
            raise ScoreError("Piper returned a malformed channel layout.")
        audio = audio.reshape(-1, channels).mean(axis=1, dtype=np.float32)
    audio = audio.reshape(-1)
    if not bool(np.isfinite(audio).all()):
        raise ScoreError("Piper returned non-finite speech samples.")
    if float(np.max(np.abs(audio))) <= 1e-8:
        raise ScoreError("Piper returned silent speech; refusing to replace narration.")
    count = max(1, int(round(audio.size * SAMPLE_RATE / source_rate)))
    positions = np.arange(count, dtype=np.float64) * source_rate / SAMPLE_RATE
    converted = np.interp(positions, np.arange(audio.size, dtype=np.float64), audio)
    return converted.astype(np.float32)


def _silence(target: wave.Wave_write, count: int) -> None:
    if count > 0:
        target.writeframesraw(b"\x00\x00" * count)


def _synthesize_scene(
    voice: Any,
    config: Any,
    scene: dict[str, Any],
    index: int,
    temp: Path,
    np: Any,
) -> dict[str, Any]:
    speech = " ".join(scene["speech"].split())
    caption = scene["caption"].strip()
    caption_parts = _caption_segments(caption)
    if not speech or not caption_parts:
        raise ScoreError(f"Scene {scene['id']} requires speech and caption text.")

    path = temp / f"voice-{index:03d}.wav"
    cursor = round(VOICE_LEAD_SECONDS * SAMPLE_RATE)
    gap = round(VOICE_GAP_SECONDS * SAMPLE_RATE)
    intervals: list[tuple[int, int]] = []
    try:
        with wave.open(str(path), "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(SAMPLE_RATE)
            _silence(audio_file, cursor)
            phrase_index = 0
            try:
                for chunk in voice.synthesize(speech, syn_config=config):
                    if phrase_index:
                        _silence(audio_file, gap)
                        cursor += gap
                    start = cursor
                    audio = _resample_phrase(chunk, np)
                    pcm = np.rint(np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2", copy=False)
                    audio_file.writeframesraw(pcm.tobytes())
                    phrase_samples = int(pcm.size)
                    if phrase_samples <= 0:
                        raise ScoreError(f"Piper produced no audio in scene {scene['id']}.")
                    end = start + phrase_samples
                    intervals.append((start, end))
                    cursor = end
                    phrase_index += 1
            except ScoreError:
                raise
            except Exception as exc:
                raise ScoreError(f"Piper synthesis failed in scene {scene['id']}: {exc}") from exc
    except (OSError, wave.Error) as exc:
        raise ScoreError(f"Unable to stage Piper audio: {exc}") from exc
    if not intervals or cursor <= intervals[0][0]:
        raise ScoreError(f"Scene {scene['id']} contains no synthesized speech.")

    captions: list[tuple[str, int, int]] = []
    if len(caption_parts) == len(intervals):
        captions = [
            (part, start, end)
            for part, (start, end) in zip(caption_parts, intervals)
        ]
    else:
        first = intervals[0][0]
        last = intervals[-1][1]
        span = last - first
        weights = [max(1, len(part.split())) for part in caption_parts]
        total = sum(weights)
        consumed = 0
        for part, weight in zip(caption_parts, weights):
            start = first + round(span * consumed / total)
            consumed += weight
            end = first + round(span * consumed / total)
            if end <= start:
                end = min(last, start + 1)
            if end <= start:
                raise ScoreError(f"Caption interval is too short in scene {scene['id']}.")
            captions.append((part, start, end))
    return {
        "path": path,
        "sample_count": cursor,
        "phrase_intervals": intervals,
        "caption_intervals": captions,
    }


def _voice_frames(samples: int, bpm: float) -> int:
    beat_seconds = 60.0 / bpm
    required = samples / SAMPLE_RATE + VOICE_TAIL_SECONDS + VISUAL_SETTLE_SECONDS
    beats = max(1, math.ceil(required / beat_seconds - 1e-12))
    by_beats = math.ceil(beats * beat_seconds * FPS - 1e-9)
    by_content = math.ceil(required * FPS - 1e-9)
    return max(by_beats, by_content, 1)


def _beat_frames(beats: int, bpm: float) -> int:
    return max(1, math.ceil(beats * 60.0 / bpm * FPS - 1e-9))


def _frames_for_sample_duration(samples: int, bpm: float) -> int:
    if samples <= 0:
        return 0
    beats = max(1, math.ceil(samples / SAMPLE_RATE * bpm / 60.0 - 1e-12))
    return _beat_frames(beats, bpm)


def _caption_required_frames(
    intervals: list[tuple[str, int, int]],
    bpm: float,
) -> int:
    minimum_cue_samples = SAMPLE_RATE
    required_samples = sum(
        max(minimum_cue_samples, end - start)
        for _, start, end in intervals
    )
    return _frames_for_sample_duration(required_samples, bpm)


def _schedule_caption_intervals(
    anchors: list[tuple[str, int, int]],
    scene_samples: int,
    minimum_samples: int = SAMPLE_RATE,
) -> list[tuple[str, int, int]]:
    if scene_samples < 0 or minimum_samples <= 0:
        raise ScoreError("Invalid scene or caption sample duration.")
    durations: list[int] = []
    for _, start, end in anchors:
        if start < 0 or end <= start or end > scene_samples:
            raise ScoreError("Caption anchor falls outside its scene.")
        durations.append(max(minimum_samples, end - start))
    if sum(durations) > scene_samples:
        raise ScoreError("Scene is too short for readable, non-overlapping captions.")

    scheduled: list[tuple[str, int, int]] = []
    previous_end = 0
    for index, ((text, anchor_start, anchor_end), duration) in enumerate(
        zip(anchors, durations)
    ):
        remaining = sum(durations[index + 1 :])
        latest_start = scene_samples - duration - remaining
        center = (anchor_start + anchor_end) / 2.0
        target_start = round(center - duration / 2.0)
        start = max(previous_end, min(target_start, latest_start))
        end = start + duration
        scheduled.append((text, start, end))
        previous_end = end
    return scheduled


def _timeline(slug: str, scenes: list[dict[str, Any]], durations: list[int]) -> dict[str, Any]:
    if len(scenes) != len(durations):
        raise ScoreError("Internal scene duration count mismatch.")
    entries: list[dict[str, Any]] = []
    cursor = 0
    for scene, duration in zip(scenes, durations):
        if isinstance(duration, bool) or not isinstance(duration, int) or duration < 1:
            raise ScoreError(f"Invalid duration for scene {scene.get('id')}.")
        entry = dict(scene)
        entry["from"] = cursor
        entry["durationInFrames"] = duration
        entries.append(entry)
        cursor += duration
    if cursor / FPS > MAX_TOTAL_SECONDS:
        raise ScoreError(f"Timeline exceeds the {MAX_TOTAL_SECONDS}-second limit.")
    return {"id": slug, "fps": FPS, "totalFrames": cursor, "scenes": entries}


def _beats(scene: dict[str, Any]) -> int:
    return _beat_count(scene.get("beats"), str(scene.get("id", "unknown")))


def _validate(slug: str, data: dict[str, Any]) -> None:
    scenes = data["scenes"]
    if slug in SOFT_SLUGS:
        for scene in scenes:
            if not scene.get("speech", "").strip() or not scene.get("caption", "").strip():
                raise ScoreError(f"Every {slug} scene needs English speech and a matching caption.")
    elif slug == "03-trailer":
        for scene in scenes:
            if scene.get("speech", "").strip():
                raise ScoreError("The trailer must not contain narrated speech.")
            _beats(scene)
    elif slug == "05-hero":
        if (
            len(scenes) != 1
            or float(data["bpm"]) != 80.0
            or _beats(scenes[0]) != 16
            or scenes[0].get("speech", "").strip()
            or scenes[0].get("caption", "").strip()
        ):
            raise ScoreError("The hero must be one silent, caption-free 80 bpm, 16-beat scene.")


def _caption_intervals(scene: dict[str, Any], duration: int) -> list[tuple[str, int, int]]:
    parts = _caption_segments(scene.get("caption", ""))
    if not parts:
        return []
    result: list[tuple[str, int, int]] = []
    for index, part in enumerate(parts):
        start = round(duration * index / len(parts))
        end = round(duration * (index + 1) / len(parts))
        if end <= start:
            raise ScoreError(f"Caption interval is too short in scene {scene.get('id')}.")
        result.append((part, start, end))
    return result


def _build_captions(
    slug: str,
    timeline: dict[str, Any],
    voice_plans: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    raw: list[tuple[str, int, int]] = []
    for index, scene in enumerate(timeline["scenes"]):
        origin = scene["from"] * SAMPLES_PER_FRAME
        duration = scene["durationInFrames"] * SAMPLES_PER_FRAME
        local = (
            _schedule_caption_intervals(
                voice_plans[index]["caption_intervals"],
                duration,
            )
            if slug in SOFT_SLUGS
            else _caption_intervals(scene, duration)
        )
        raw.extend((text, origin + start, origin + end) for text, start, end in local)
    total_ms = timeline["totalFrames"] * SAMPLES_PER_FRAME * 1000 // SAMPLE_RATE
    result: list[dict[str, Any]] = []
    last_end = 0
    for text, start_sample, end_sample in raw:
        start_ms = max(last_end, start_sample * 1000 // SAMPLE_RATE)
        end_ms = min(total_ms, max(end_sample * 1000 // SAMPLE_RATE, start_ms + 1))
        if end_ms <= start_ms:
            raise ScoreError("Caption interval falls outside the soundtrack.")
        result.append({
            "text": text,
            "startMs": int(start_ms),
            "endMs": int(end_ms),
            "timestampMs": None,
            "confidence": None,
        })
        last_end = end_ms
    return result


def _vtt_time(milliseconds: int) -> str:
    hours, rest = divmod(milliseconds, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{millis:03d}"


def _vtt(cues: list[dict[str, Any]]) -> str:
    blocks = ["WEBVTT"]
    for index, cue in enumerate(cues, start=1):
        text = html.escape(_wrap_caption(str(cue["text"])), quote=False).replace("-->", "—")
        blocks.append(
            f"{index}\n{_vtt_time(cue['startMs'])} --> {_vtt_time(cue['endMs'])}\n{text}"
        )
    return "\n\n".join(blocks) + "\n"


def _frequency(np: Any, midi: Any) -> Any:
    return 440.0 * np.power(2.0, (np.asarray(midi, dtype=np.float64) - 69.0) / 12.0)


def _music(
    slug: str,
    scene_index: int,
    bpm: float,
    start_sample: int,
    count: int,
    np: Any,
) -> Any:
    absolute = np.arange(start_sample, start_sample + count, dtype=np.float64)
    time = absolute / SAMPLE_RATE
    beat = time * bpm / 60.0
    beat_index = np.floor(beat).astype(np.int64)
    beat_phase = beat - beat_index
    bars = np.floor(beat / 4.0).astype(np.int64)
    in_bar = beat - bars * 4.0
    left = np.zeros(count, dtype=np.float64)
    right = np.zeros(count, dtype=np.float64)

    if slug == "03-trailer":
        scale = np.asarray(MINOR_SCALE, dtype=np.int64)
        progression = np.asarray((0, 5, 2, 6), dtype=np.int64)
        chord = progression[(bars + scene_index) % progression.size]
        beat_seconds = 60.0 / bpm
        edge = np.minimum(
            np.clip(in_bar * beat_seconds / 0.16, 0.0, 1.0),
            np.clip((4.0 - in_bar) * beat_seconds / 0.20, 0.0, 1.0),
        )
        pad = np.zeros(count, dtype=np.float64)
        for voice_index, offset in enumerate((0, 2, 4)):
            degree = chord + offset
            midi = 48 + scale[degree % 7] + (degree // 7) * 12
            frequency = _frequency(np, midi)
            pad += np.sin(2.0 * np.pi * frequency * time + voice_index * 0.13) * (0.029 * edge)
        left += pad * 0.86
        right += pad * 0.86

        bass_frequency = _frequency(np, 36 + scale[chord % 7])
        bass = np.sin(2.0 * np.pi * bass_frequency * time) * (
            0.72 + 0.28 * np.cos(2.0 * np.pi * beat_phase)
        ) * 0.085
        left += bass
        right += bass

        beat_in_bar = beat_index % 4
        kick_gate = np.isin(beat_in_bar, (0, 2))
        kick_env = np.exp(-beat_phase * 9.0) * kick_gate
        kick_frequency = 50.0 + 17.0 * np.exp(-beat_phase * 7.0)
        kick = np.sin(2.0 * np.pi * kick_frequency * time) * kick_env * 0.17
        left += kick
        right += kick

        snare_gate = np.isin(beat_in_bar, (1, 3))
        snare_env = np.exp(-beat_phase * 12.0) * snare_gate
        snare = (
            np.sin(2.0 * np.pi * 185.0 * time)
            + 0.52 * np.sin(2.0 * np.pi * 340.0 * time + 0.3)
            + 0.28 * np.sin(2.0 * np.pi * 1_150.0 * time + 0.7)
        ) * snare_env * 0.040
        left += snare * 0.92
        right += snare * 1.08

        eighth_phase = beat * 2.0 - np.floor(beat * 2.0)
        hat = (
            np.sin(2.0 * np.pi * 5_300.0 * time)
            + 0.48 * np.sin(2.0 * np.pi * 7_900.0 * time + 0.6)
        ) * np.exp(-eighth_phase * 62.0) * 0.008
        left += hat * 0.75
        right += hat

        pattern = np.asarray((0, 2, 4, 6, 5, 4, 2, 1, 0, 2, 5, 6, 4, 2, 1, 4))
        step = np.floor(beat * 4.0).astype(np.int64)
        step_phase = beat * 4.0 - step
        degree = chord + pattern[(step + scene_index * 3) % pattern.size]
        midi = 60 + scale[degree % 7] + (degree // 7) * 12
        frequency = _frequency(np, midi)
        arp = np.sin(2.0 * np.pi * frequency * time) * (
            np.exp(-step_phase * 5.0) * np.sin(np.pi * step_phase)
        ) * 0.041
        left += arp * 0.72
        right += arp * 0.92
    else:
        preset = SOFT_PRESETS[slug]
        scale = np.asarray(
            MAJOR_SCALE if preset["mode"] == "major" else MINOR_SCALE,
            dtype=np.int64,
        )
        progression = np.asarray(preset["progression"], dtype=np.int64)
        chord = progression[(bars + scene_index) % progression.size]
        beat_seconds = 60.0 / bpm
        edge = np.minimum(
            np.clip(in_bar * beat_seconds / 0.20, 0.0, 1.0),
            np.clip((4.0 - in_bar) * beat_seconds / 0.24, 0.0, 1.0),
        )
        pad_left = np.zeros(count, dtype=np.float64)
        pad_right = np.zeros(count, dtype=np.float64)
        for voice_index, offset in enumerate((0, 2, 4)):
            degree = chord + offset
            midi = preset["tonic"] + scale[degree % 7] + (degree // 7) * 12
            frequency = _frequency(np, midi)
            phase = voice_index * 0.19
            gain = preset["pad"] * edge
            pad_left += (
                np.sin(2.0 * np.pi * frequency * time + phase)
                + preset["harmonic"] * np.sin(4.0 * np.pi * frequency * time + phase)
            ) * gain
            pad_right += (
                np.sin(2.0 * np.pi * frequency * time + phase + 0.08)
                + preset["harmonic"] * np.sin(4.0 * np.pi * frequency * time + phase + 0.12)
            ) * gain
        left += pad_left
        right += pad_right

        bass_frequency = _frequency(np, preset["tonic"] - 12 + scale[chord % 7])
        bass = np.sin(2.0 * np.pi * bass_frequency * time) * (
            0.78 + 0.22 * np.cos(2.0 * np.pi * beat_phase)
        ) * 0.050
        left += bass * 0.94
        right += bass

        pattern = np.asarray(preset["melody"], dtype=np.int64)
        step = np.floor(beat * 2.0).astype(np.int64)
        step_phase = beat * 2.0 - step
        degree = chord + pattern[(step + scene_index * 2) % pattern.size]
        midi = preset["tonic"] + 12 + scale[degree % 7] + (degree // 7) * 12
        frequency = _frequency(np, midi)
        melody = (
            np.sin(2.0 * np.pi * frequency * time)
            + 0.12 * np.sin(4.0 * np.pi * frequency * time + 0.2)
        ) * np.exp(-step_phase * 4.2) * np.sin(np.pi * step_phase) * preset["melody_gain"]
        left += melody * 0.72
        right += melody * 0.91

        chime_frequency = _frequency(
            np, preset["tonic"] + 24 + scale[(chord + 2) % 7]
        )
        chime = (
            np.sin(2.0 * np.pi * chime_frequency * time)
            + 0.19 * np.sin(4.0 * np.pi * chime_frequency * time + 0.1)
        ) * np.exp(-in_bar * 3.0) * preset["chime"]
        left += chime * 0.55
        right += chime * 0.78

        pulse = (
            np.sin(2.0 * np.pi * 3_200.0 * time)
            + 0.42 * np.sin(2.0 * np.pi * 4_900.0 * time + 0.4)
        ) * np.exp(-beat_phase * 72.0) * preset["pulse"]
        left += pulse * 0.75
        right += pulse

    return np.column_stack((left, right)).astype(np.float32, copy=False)


def _merged_intervals(
    intervals: list[tuple[int, int]],
    total: int,
    release: int,
) -> list[tuple[int, int]]:
    result: list[tuple[int, int]] = []
    for start, end in sorted((max(0, a), min(total, b)) for a, b in intervals):
        if end <= start:
            continue
        if result and start <= result[-1][1] + release:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return result


def _duck(
    np: Any,
    block_start: int,
    count: int,
    scene_samples: int,
    intervals: list[tuple[int, int]],
) -> Any:
    positions = block_start + np.arange(count, dtype=np.int64)
    gain = np.ones(count, dtype=np.float32)
    attack = max(1, round(DUCK_ATTACK_SECONDS * SAMPLE_RATE))
    release = max(1, round(DUCK_RELEASE_SECONDS * SAMPLE_RATE))
    for start, end in _merged_intervals(intervals, scene_samples, release):
        attack_end = min(end, start + attack)
        mask = (positions >= start) & (positions < attack_end)
        if attack_end > start:
            progress = (positions[mask] - start) / (attack_end - start)
            gain[mask] = 1.0 - (1.0 - DUCK_LEVEL) * progress
        mask = (positions >= attack_end) & (positions <= end)
        gain[mask] = DUCK_LEVEL
        release_end = min(scene_samples, end + release)
        mask = (positions > end) & (positions < release_end)
        if release_end > end:
            progress = (positions[mask] - end) / (release_end - end)
            gain[mask] = DUCK_LEVEL + (1.0 - DUCK_LEVEL) * progress
    return gain


def _source_mix(
    slug: str,
    timeline: dict[str, Any],
    voice_plans: dict[int, dict[str, Any]],
    destination: Path,
    bpm: float,
    np: Any,
) -> None:
    total_samples = timeline["totalFrames"] * SAMPLES_PER_FRAME
    fade_samples = min(round(0.8 * SAMPLE_RATE), max(1, total_samples // 2))
    with wave.open(str(destination), "wb") as output:
        output.setnchannels(2)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        for index, scene in enumerate(timeline["scenes"]):
            scene_samples = scene["durationInFrames"] * SAMPLES_PER_FRAME
            scene_start = scene["from"] * SAMPLES_PER_FRAME
            voice = None
            intervals: list[tuple[int, int]] = []
            if slug in SOFT_SLUGS:
                plan = voice_plans[index]
                try:
                    with wave.open(str(plan["path"]), "rb") as speech:
                        if (
                            speech.getnchannels() != 1
                            or speech.getsampwidth() != 2
                            or speech.getframerate() != SAMPLE_RATE
                        ):
                            raise ScoreError("Temporary Piper audio has an unexpected format.")
                        voice = np.frombuffer(
                            speech.readframes(speech.getnframes()), dtype="<i2"
                        ).astype(np.float32) / 32768.0
                except (OSError, wave.Error) as exc:
                    raise ScoreError(f"Unable to read temporary Piper audio: {exc}") from exc
                if voice.size != plan["sample_count"]:
                    raise ScoreError("Temporary Piper audio length changed unexpectedly.")
                peak = float(np.max(np.abs(voice))) if voice.size else 0.0
                if peak <= 1e-8:
                    raise ScoreError(f"Scene {scene['id']} has silent narration.")
                voice *= min(3.0, 0.80 / peak)
                intervals = plan["phrase_intervals"]

            offset = 0
            while offset < scene_samples:
                count = min(2 * SAMPLE_RATE, scene_samples - offset)
                music = _music(slug, index, bpm, scene_start + offset, count, np)
                global_positions = scene_start + offset + np.arange(count, dtype=np.int64)
                fade_in = np.clip(global_positions / fade_samples, 0.0, 1.0)
                fade_out = np.clip((total_samples - global_positions) / fade_samples, 0.0, 1.0)
                music *= np.minimum(fade_in, fade_out).astype(np.float32)[:, None]
                if voice is not None:
                    duck = _duck(np, offset, count, scene_samples, intervals)
                    music *= duck[:, None]
                    available = max(0, min(count, voice.size - offset))
                    if available:
                        part = voice[offset : offset + available] * 0.96
                        music[:available, 0] += part
                        music[:available, 1] += part
                music *= 0.94
                pcm = np.rint(np.clip(music, -0.98, 0.98) * 32767.0).astype("<i2", copy=False)
                output.writeframesraw(pcm.tobytes())
                offset += count


def _loudnorm_report(stderr: str) -> dict[str, str]:
    match = re.search(r'\{\s*"input_i".*?\}', stderr, flags=re.DOTALL)
    if not match:
        raise ScoreError("FFmpeg loudnorm did not return measurement data.")
    try:
        report = json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise ScoreError("FFmpeg loudnorm returned invalid measurement data.") from exc
    if not isinstance(report, dict):
        raise ScoreError("FFmpeg loudnorm returned an invalid report.")
    return {str(key): str(value) for key, value in report.items()}


def _report_value(report: dict[str, str], key: str) -> float:
    try:
        value = float(report[key])
    except (KeyError, ValueError) as exc:
        raise ScoreError(f"FFmpeg loudnorm is missing a usable {key} value.") from exc
    if not math.isfinite(value):
        raise ScoreError(f"FFmpeg loudnorm returned non-finite {key}.")
    return value


def _ffmpeg(command: list[str], label: str) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=600,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ScoreError(f"FFmpeg {label} failed to start or timed out: {exc}") from exc
    if result.returncode:
        raise ScoreError(f"FFmpeg {label} failed: {result.stderr[-4_000:].strip()}")
    return result


def _normalized_mix_filter(values: dict[str, float], total_samples: int) -> str:
    return (
        f"loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}:"
        f"measured_I={values['input_i']}:measured_TP={values['input_tp']}:"
        f"measured_LRA={values['input_lra']}:measured_thresh={values['input_thresh']}:"
        f"offset={values['target_offset']}:linear=true:print_format=json,"
        f"volume={MIX_OUTPUT_ATTENUATION_DB:g}dB:precision=double,"
        f"aresample={SAMPLE_RATE},apad=whole_len={total_samples},"
        f"atrim=end_sample={total_samples}"
    )


def _validate_normalized_wav(destination: Path, total_samples: int) -> None:
    try:
        with wave.open(str(destination), "rb") as result:
            if (
                result.getnchannels() != 2
                or result.getsampwidth() != 2
                or result.getframerate() != SAMPLE_RATE
                or result.getnframes() != total_samples
            ):
                raise ScoreError("Normalized WAV did not retain exact 48 kHz stereo duration.")
    except (OSError, wave.Error) as exc:
        raise ScoreError(f"Unable to validate normalized WAV: {exc}") from exc


def _normalize(source: Path, destination: Path, total_samples: int, executable: str) -> None:
    analysis = _ffmpeg(
        [
            executable, "-nostdin", "-hide_banner", "-loglevel", "info",
            "-i", str(source),
            "-af", f"loudnorm=I={LOUDNESS_I}:TP={LOUDNESS_TP}:LRA={LOUDNESS_LRA}:print_format=json",
            "-f", "null", "-",
        ],
        "loudness analysis",
    )
    measured = _loudnorm_report(analysis.stderr)
    values = {
        key: _report_value(measured, key)
        for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")
    }
    if os.path.lexists(destination):
        raise ScoreError("Temporary normalized output unexpectedly exists.")
    audio_filter = _normalized_mix_filter(values, total_samples)
    normalized = _ffmpeg(
        [
            executable, "-nostdin", "-hide_banner", "-loglevel", "info",
            "-i", str(source), "-af", audio_filter,
            "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le",
            "-f", "wav", "-n", str(destination),
        ],
        "two-pass loudness normalization",
    )
    report = _loudnorm_report(normalized.stderr)
    if abs(_report_value(report, "output_i") - LOUDNESS_I) > 1.0:
        raise ScoreError("FFmpeg could not reach the requested -15 LUFS target.")
    if _report_value(report, "output_tp") > LOUDNESS_TP + 0.2:
        raise ScoreError("FFmpeg output exceeded the true-peak ceiling.")
    _validate_normalized_wav(destination, total_samples)


def _hero(slug: str, data: dict[str, Any]) -> dict[str, Any]:
    scenes = data["scenes"]
    if (
        slug != "05-hero"
        or len(scenes) != 1
        or float(data["bpm"]) != 80.0
        or _beats(scenes[0]) != 16
        or scenes[0].get("speech", "").strip()
        or scenes[0].get("caption", "").strip()
    ):
        raise ScoreError("The hero must be one silent, caption-free 80 bpm, 16-beat scene.")
    frames = _beat_frames(16, 80.0)
    if frames != 720:
        raise ScoreError("The hero timing did not resolve to 720 frames.")
    return _timeline(slug, scenes, [frames])


def _render(slug: str, work: Path) -> None:
    root = Path(__file__).resolve().parents[2]
    if Path.cwd().resolve() != root:
        raise ScoreError("Run score.py with Website as the current working directory.")
    storyboard = _read_storyboard(root, slug)
    _validate(slug, storyboard)
    outputs = _outputs(work, slug)

    if slug == "05-hero":
        timeline = _hero(slug, storyboard)
        with tempfile.TemporaryDirectory(prefix=".score-stage-", dir=work) as temp_name:
            staged = _stage_json(Path(temp_name), "timeline.json", timeline)
            _publish({staged: outputs["timeline.json"]})
        return

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise ScoreError("FFmpeg is required but was not found.")
    try:
        import numpy as np
    except ImportError as exc:
        raise ScoreError("NumPy is required for the original score.") from exc

    if slug in SOFT_SLUGS:
        voice, config = _voice()
    else:
        voice, config = None, None
    bpm = float(storyboard["bpm"])

    with tempfile.TemporaryDirectory(prefix=".score-stage-", dir=work) as temp_name:
        temp = Path(temp_name)
        plans: dict[int, dict[str, Any]] = {}
        durations: list[int] = []
        voice_timing: list[dict[str, Any]] = []
        for index, scene in enumerate(storyboard["scenes"]):
            if slug in SOFT_SLUGS:
                plan = _synthesize_scene(voice, config, scene, index, temp, np)
                plans[index] = plan
                beat_count = _beats(scene)
                minimum_beat_frames = _beat_frames(beat_count, bpm)
                voice_required_frames = _voice_frames(plan["sample_count"], bpm)
                caption_minimum_frames = _caption_required_frames(
                    plan["caption_intervals"],
                    bpm,
                )
                resolved_frames = max(
                    minimum_beat_frames,
                    voice_required_frames,
                    caption_minimum_frames,
                )
                durations.append(resolved_frames)
                voice_timing.append({
                    "sceneId": scene["id"],
                    "sampleRate": SAMPLE_RATE,
                    "speechSamples": sum(
                        end - start for start, end in plan["phrase_intervals"]
                    ),
                    "leadingBufferSamples": round(VOICE_LEAD_SECONDS * SAMPLE_RATE),
                    "phraseGapSamples": max(0, len(plan["phrase_intervals"]) - 1)
                    * round(VOICE_GAP_SECONDS * SAMPLE_RATE),
                    "trailingBufferSamples": round(VOICE_TAIL_SECONDS * SAMPLE_RATE),
                    "visualSettleSamples": round(VISUAL_SETTLE_SECONDS * SAMPLE_RATE),
                    "minimumBeats": beat_count,
                    "minimumBeatFrames": minimum_beat_frames,
                    "voiceRequiredFrames": voice_required_frames,
                    "captionCueCount": len(plan["caption_intervals"]),
                    "captionMinimumFrames": caption_minimum_frames,
                    "resolvedFrames": resolved_frames,
                })
            else:
                minimum_beat_frames = _beat_frames(_beats(scene), bpm)
                caption_count = len(_caption_segments(scene.get("caption", "")))
                caption_minimum_frames = _frames_for_sample_duration(
                    caption_count * SAMPLE_RATE,
                    bpm,
                )
                durations.append(max(minimum_beat_frames, caption_minimum_frames))

        timeline = _timeline(slug, storyboard["scenes"], durations)
        if slug in SOFT_SLUGS:
            timeline["voiceTiming"] = voice_timing
        total_samples = timeline["totalFrames"] * SAMPLES_PER_FRAME
        if total_samples / SAMPLE_RATE > MAX_TOTAL_SECONDS:
            raise ScoreError(f"Timeline exceeds the {MAX_TOTAL_SECONDS}-second limit.")
        cues = _build_captions(slug, timeline, plans)
        source = temp / "mix-source.wav"
        normalized = temp / "mix-normalized.wav"
        _source_mix(slug, timeline, plans, source, bpm, np)
        _normalize(source, normalized, total_samples, ffmpeg)

        staged_timeline = _stage_json(temp, "timeline.json", timeline)
        staged_captions = _stage_json(temp, "captions.json", cues)
        staged_vtt = temp / "captions.vtt"
        with staged_vtt.open("x", encoding="utf-8", newline="\n") as target:
            target.write(_vtt(cues))
        _publish({
            staged_timeline: outputs["timeline.json"],
            normalized: outputs["mix.wav"],
            staged_vtt: outputs["captions.vtt"],
            staged_captions: outputs["captions.json"],
        })


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a Website video score and timeline.")
    parser.add_argument("slug", choices=sorted(ALL_SLUGS))
    parser.add_argument("work", help="Existing absolute GitHub temporary output directory")
    arguments = parser.parse_args(argv)
    try:
        work = _work_directory(arguments.work)
        _render(arguments.slug, work)
    except (ScoreError, OSError, ValueError, RuntimeError, wave.Error) as exc:
        print(f"score.py: {exc}", file=sys.stderr)
        return 1
    print(f"score.py: generated {arguments.slug} assets in {work}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
