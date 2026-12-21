"""Static cross-film dependency guard for the ShadowPlayer video sources."""
from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

FILM_IDS = ("01-tour", "02-website", "03-trailer", "04-tutorial", "05-hero")
SOURCE_SUFFIXES = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".css", ".svg"}
PACKAGE_ROOTS = ("react", "react-dom", "remotion", "gsap")
MEDIA_SUFFIXES = (".mp4", ".webm", ".mov", ".m4v", ".avi", ".mkv")
RESOURCE_SUFFIXES = (
    ".jsx", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".css", ".json",
    ".png", ".webp", ".jpg", ".jpeg", ".gif", ".svg", ".avif",
    ".mp4", ".webm", ".mov", ".m4v", ".avi", ".mkv",
)
PATH_KEYS = {
    "asset", "assetpath", "capture", "capturepath", "document", "file",
    "filepath", "html", "htmlpath", "page", "pagepath", "path", "route",
    "source", "sourcepath", "src", "url", "media",
}


def _within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _is_reparse(path: Path) -> bool:
    try:
        details = path.lstat()
    except OSError:
        return False
    return path.is_symlink() or bool(getattr(details, "st_file_attributes", 0) & 0x400)


def _relative_label(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def _walk_files(base: Path, root: Path, problems: list[str]) -> list[Path]:
    found: list[Path] = []
    if not base.exists():
        return found
    if _is_reparse(base):
        problems.append(f"{_relative_label(base, root)}: reparse point is forbidden")
        return found
    for current, directories, files in os.walk(base, topdown=True, followlinks=False):
        current_path = Path(current)
        kept: list[str] = []
        for name in directories:
            if name == "node_modules":
                continue
            child = current_path / name
            if _is_reparse(child):
                problems.append(f"{_relative_label(child, root)}: reparse point is forbidden")
            else:
                kept.append(name)
        directories[:] = kept
        for name in files:
            child = current_path / name
            if _is_reparse(child):
                problems.append(f"{_relative_label(child, root)}: reparse point is forbidden")
            elif child.is_file():
                found.append(child)
    return found


def _strip_comments(source: str) -> str:
    """Replace JS comments with spaces while preserving quoted strings and offsets."""
    chars = list(source)
    index = 0
    quote: str | None = None
    escaped = False
    while index < len(source):
        char = source[index]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            index += 1
            continue
        if char in ("'", '"', chr(96)):
            quote = char
            index += 1
            continue
        if source.startswith("//", index):
            end = source.find("\n", index)
            if end < 0:
                end = len(source)
            for position in range(index, end):
                chars[position] = " "
            index = end
            continue
        if source.startswith("/*", index):
            end = source.find("*/", index + 2)
            end = len(source) if end < 0 else end + 2
            for position in range(index, end):
                if chars[position] not in "\r\n":
                    chars[position] = " "
            index = end
            continue
        index += 1
    return "".join(chars)


def _mask_strings(source: str) -> str:
    """Blank quoted text so code checks do not match ordinary UI copy."""
    chars = list(source)
    index = 0
    while index < len(source):
        quote = source[index]
        if quote not in ("'", '"', chr(96)):
            index += 1
            continue
        start = index
        index += 1
        escaped = False
        while index < len(source):
            char = source[index]
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                index += 1
                break
            index += 1
        for position in range(start, index):
            if chars[position] not in "\r\n":
                chars[position] = " "
    return "".join(chars)


def _string_literals(source: str) -> list[tuple[str, int, int]]:
    values: list[tuple[str, int, int]] = []
    index = 0
    while index < len(source):
        quote = source[index]
        if quote not in ("'", '"', chr(96)):
            index += 1
            continue
        start = index
        index += 1
        value: list[str] = []
        escaped = False
        while index < len(source):
            char = source[index]
            if escaped:
                value.append(char)
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                index += 1
                break
            else:
                value.append(char)
            index += 1
        values.append(("".join(value), start, index))
    return values


def _read_quoted(source: str, position: int) -> tuple[str, int] | None:
    while position < len(source) and source[position].isspace():
        position += 1
    if position >= len(source) or source[position] not in ("'", '"'):
        return None
    quote = source[position]
    position += 1
    value: list[str] = []
    escaped = False
    while position < len(source):
        char = source[position]
        if escaped:
            value.append(char)
            escaped = False
        elif char == "\\":
            escaped = True
        elif char == quote:
            return "".join(value), position + 1
        else:
            value.append(char)
        position += 1
    return None


def _module_specifiers(source: str, code: str) -> list[tuple[str, int, int, str]]:
    """Return static import/export specifiers; dynamic forms are rejected separately."""
    result: list[tuple[str, int, int, str]] = []
    keyword = re.compile(r"\b(import|export)\b")
    for match in keyword.finditer(code):
        kind = match.group(1)
        cursor = match.end()
        # Use the uncommented source for whitespace traversal. Masked string
        # contents also look like whitespace in code and may contain a bare
        # side-effect import specifier.
        while cursor < len(source) and source[cursor].isspace():
            cursor += 1
        if kind == "import" and cursor < len(code) and code[cursor] == "(":
            continue
        if kind == "import":
            direct = _read_quoted(source, cursor)
            if direct is not None:
                specifier, end = direct
                start = cursor
                while start < len(source) and source[start].isspace():
                    start += 1
                result.append((specifier, start, end, kind))
                continue
        next_keyword = keyword.search(code, cursor)
        limit = min(len(code), cursor + 2048)
        if next_keyword is not None:
            limit = min(limit, next_keyword.start())
        semicolon = code.find(";", cursor, limit)
        if semicolon >= 0:
            limit = semicolon
        body = code[cursor:limit]
        # The masked code locates the `from` token; the uncommented source
        # confirms the following quoted specifier and supplies its value.
        for from_match in re.finditer(r"\bfrom\b", body):
            quote_position = cursor + from_match.end()
            quoted = _read_quoted(source, quote_position)
            if quoted is None:
                continue
            specifier, end = quoted
            start = quote_position
            while start < len(source) and source[start].isspace():
                start += 1
            result.append((specifier, start, end, kind))
            break
    unique: list[tuple[str, int, int, str]] = []
    seen: set[tuple[int, int]] = set()
    for item in result:
        key = (item[1], item[2])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _call_arguments(source: str, start: int) -> tuple[str, int] | None:
    opening = source.find("(", start)
    if opening < 0:
        return None
    depth = 0
    quote: str | None = None
    escaped = False
    for position in range(opening, len(source)):
        char = source[position]
        if quote is not None:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ("'", '"', chr(96)):
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return source[opening + 1:position], position + 1
    return None


def _allowed_static_file_argument(
    argument: str, source: str, capture_ids: set[str], current_film: str | None
) -> bool:
    compact = re.sub(r"\s+", "", argument)
    fixed = {
        "'shadowplayer-app-icon.png'",
        '"shadowplayer-app-icon.png"',
        "'kingsley-watermark.webp'",
        '"kingsley-watermark.webp"',
    }
    if compact in fixed:
        return True
    if current_film != "02-website" or not capture_ids:
        return False
    dynamic = {
        "'site/'+scene.capture+'.png'",
        '"site/"+scene.capture+".png"',
        chr(96) + "site/" + chr(36) + "{scene.capture}.png" + chr(96),
    }
    if compact in dynamic:
        return True
    capture_id_template = chr(96) + "site/" + chr(36) + "{captureId}.png" + chr(96)
    if compact != capture_id_template:
        return False
    assignment = re.search(
        r"\bcaptureId\s*=\s*typeof\s+activeScene\.capture\s*===\s*['\"]string['\"]"
        r"\s*\?\s*activeScene\.capture\s*:\s*['\"]([^'\"]+)['\"]",
        source,
    )
    return bool(assignment and assignment.group(1) in capture_ids)


def _validate_img_sources(
    code: str, approved_variables: set[str], label: str, problems: list[str]
) -> None:
    for tag in re.finditer(r"<\s*([A-Za-z][A-Za-z0-9_.:-]*)\b[^>]*>", code, re.S):
        tag_name = tag.group(1)
        tag_text = tag.group()
        if not re.search(r"\bsrc(?:Set|set)?\s*=", tag_text):
            continue
        if tag_name != "Img" or re.search(r"\bsrc(?:Set|set)\s*=", tag_text):
            problems.append(f"{label}: resource source must use Remotion Img with an approved staticFile(...)")
            continue
        source_match = re.search(r"\bsrc\s*=\s*\{([^}]*)\}", tag_text)
        if source_match is None:
            problems.append(f"{label}: resource source must use Remotion Img with an approved staticFile(...)")
            continue
        expression = source_match.group(1).strip()
        if expression.startswith("staticFile("):
            continue
        if re.fullmatch(r"[A-Za-z_$][\w$]*", expression) and expression in approved_variables:
            continue
        problems.append(f"{label}: resource source must use Remotion Img with an approved staticFile(...)")


def _allowed_package(specifier: str) -> bool:
    if specifier == "@remotion/media" or specifier.startswith(
        ("@remotion/media-utils", "@remotion/media/")
    ):
        return False
    return any(
        specifier == root or specifier.startswith(root + "/")
        for root in PACKAGE_ROOTS
    ) or specifier.startswith("@remotion/")


def _resolve_local_import(source_file: Path, specifier: str) -> Path:
    candidate = (source_file.parent / specifier).resolve(strict=False)
    if candidate.is_file():
        return candidate
    if candidate.is_dir():
        for name in ("index.jsx", "index.js", "index.tsx", "index.ts"):
            entry = candidate / name
            if entry.is_file():
                return entry.resolve(strict=False)
    if candidate.suffix == "":
        for suffix in (".jsx", ".js", ".tsx", ".ts", ".mjs", ".json", ".css", ".svg"):
            entry = candidate.with_suffix(suffix)
            if entry.is_file():
                return entry.resolve(strict=False)
    return candidate


def _path_segments(value: str) -> list[str]:
    clean = value.replace("\\", "/").split("?", 1)[0].split("#", 1)[0]
    return [segment for segment in clean.split("/") if segment not in ("", ".")]


def _other_film_references(value: str, current_film: str | None) -> list[str]:
    segments = _path_segments(value)
    exact = value.strip()
    return [
        film for film in FILM_IDS
        if film != current_film
        and (
            exact == film
            or any(segment == film or segment.startswith(film + ".") for segment in segments)
        )
    ]


def _has_media_path(value: str) -> bool:
    clean = value.replace("\\", "/").split("?", 1)[0].split("#", 1)[0].lower()
    has_media_suffix = any(segment.endswith(MEDIA_SUFFIXES) for segment in clean.split("/"))
    if not has_media_suffix:
        return False
    return (
        not any(char.isspace() for char in clean)
        or "/" in clean
        or clean.startswith(("file:", "http:"))
    )


def _looks_path_like(value: str) -> bool:
    clean = value.strip().replace("\\", "/")
    if not clean:
        return False
    return (
        clean.startswith(("./", "../", "/", "site/", "file:"))
        or bool(re.search(
            r"\.(?:jsx?|tsx?|mjs|cjs|css|json|html?|png|webp|jpe?g|gif|svg|avif|mp4|webm|mov|m4v|avi|mkv)(?:$|[?#])",
            clean,
            re.I,
        ))
    )


def _check_source_file(
    file_path: Path,
    site_root: Path,
    video_root: Path,
    film_root: Path | None,
    capture_ids: set[str],
    problems: list[str],
) -> None:
    label = _relative_label(file_path, site_root)
    try:
        source = file_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        problems.append(f"{label}: cannot read UTF-8 source ({type(error).__name__})")
        return
    uncommented = _strip_comments(source)
    code = _mask_strings(uncommented)
    if re.search(r"\b(?:import|require)\s*\(", code):
        problems.append(f"{label}: dynamic import/require is forbidden")
    if re.search(
        r"\bimport\s*\.\s*meta\s*\.\s*glob\b|\brequire\s*\.\s*(?:context|resolve)\b|\bSystem\s*\.\s*import\s*\(",
        code,
    ):
        problems.append(f"{label}: module-context dynamic loading is forbidden")
    if re.search(
        r"\b(?:require|importScripts|eval|Function)\s*\(|\b(?:fetch|XMLHttpRequest|WebSocket|Worker)\b|new\s+Image\s*\(|\burl\s*\(|\b(?:innerHTML|insertAdjacentHTML|dangerouslySetInnerHTML)\b",
        code,
    ):
        problems.append(f"{label}: dynamic or external resource loader is forbidden")
    if re.search(
        r"\b(?:OffthreadVideo|Html5Video|preloadVideo|getVideoMetadata|extractFrame|extractFrames|trimBefore|trimAfter)\b|<\s*(?:video|img|Video|Image|iframe|image|script)\b",
        code,
    ):
        problems.append(f"{label}: preloaded video or clip processing is forbidden")
    if re.search(
        r"\b(?:document|window)\s*\.\s*createElement\s*\(\s*['\"](?:video|img|script|iframe)['\"]",
        uncommented,
        re.I,
    ):
        problems.append(f"{label}: imperative video or image loading is forbidden")

    import_spans: set[tuple[int, int]] = set()
    for specifier, start, end, _kind in _module_specifiers(uncommented, code):
        import_spans.add((start, end))
        if _allowed_package(specifier):
            continue
        if not specifier.startswith("."):
            problems.append(f"{label}: unapproved package or absolute import {specifier!r}")
            continue
        allowed_roots = (
            (video_root / "shared",)
            if film_root is None
            else (film_root, video_root / "shared")
        )
        target = _resolve_local_import(file_path, specifier)
        if not any(_within(target, root.resolve(strict=False)) for root in allowed_roots):
            problems.append(f"{label}: local import escapes its film and shared folders: {specifier!r}")
        elif not target.is_file():
            problems.append(f"{label}: local import target does not exist: {specifier!r}")

    current_film = film_root.name if film_root is not None else None
    static_spans: list[tuple[int, int]] = []
    approved_variables: set[str] = set()
    for match in re.finditer(r"\bstaticFile\s*\(", code):
        call = _call_arguments(uncommented, match.start())
        if call is None:
            problems.append(f"{label}: malformed staticFile call")
            continue
        argument, end = call
        static_spans.append((match.start(), end))
        if not _allowed_static_file_argument(argument, uncommented, capture_ids, current_film):
            problems.append(f"{label}: staticFile must name an approved Site capture or static image")
            continue
        binding = re.search(
            r"(?:^|[;\n])\s*(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*$",
            uncommented[:match.start()],
        )
        if binding is not None:
            approved_variables.add(binding.group(1))

    _validate_img_sources(code, approved_variables, label, problems)

    template_expression_pattern = chr(36) + r"\{([^{}]*)\}"
    for expression in re.finditer(template_expression_pattern, uncommented):
        if re.search(r"\b(?:import|require)\s*\(", expression.group(1)):
            problems.append(f"{label}: dynamic loader inside a template expression is forbidden")

    for value, start, end in _string_literals(uncommented):
        path_like = _looks_path_like(value)
        for referenced_film in _other_film_references(value, current_film):
            problems.append(f"{label}: cross-film path or symbol reference to {referenced_film}")
        if _has_media_path(value):
            problems.append(f"{label}: pre-rendered video input is forbidden")
        if not path_like:
            continue
        if any(start >= left and end <= right for left, right in static_spans):
            continue
        if any(start >= left and end <= right for left, right in import_spans):
            continue
        normalized = value.strip().replace("\\", "/")
        if normalized.startswith("site/") or normalized in {
            "shadowplayer-app-icon.png",
            "kingsley-watermark.webp",
        }:
            problems.append(f"{label}: approved static image paths must use staticFile(...)")
        suffix = Path(normalized.split("?", 1)[0].split("#", 1)[0]).suffix.lower()
        if normalized.startswith(("./", "../")) and suffix in RESOURCE_SUFFIXES and film_root is not None:
            target = (file_path.parent / normalized).resolve(strict=False)
            allowed_roots = (
                film_root.resolve(strict=False),
                (video_root / "shared").resolve(strict=False),
            )
            if not any(_within(target, root) for root in allowed_roots):
                problems.append(f"{label}: relative resource path escapes its film and shared folders")


def _walk_json_strings(value: object, key: str = ""):
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield from _walk_json_strings(child, str(child_key))
    elif isinstance(value, list):
        for child in value:
            yield from _walk_json_strings(child, key)
    elif isinstance(value, str):
        yield key.lower(), value


def _validate_json_resources(
    path: Path,
    film_id: str | None,
    film_root: Path | None,
    video_root: Path,
    problems: list[str],
) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        problems.append(f"{path.name}: invalid UTF-8 JSON ({type(error).__name__})")
        return
    for key, text in _walk_json_strings(data):
        if _has_media_path(text):
            problems.append(f"{path.name}: pre-rendered video path in JSON data is forbidden")
        if film_id is None or _looks_path_like(text):
            for referenced in _other_film_references(text, film_id):
                problems.append(f"{path.name}: cross-film path reference to {referenced}")
                break
        if key not in PATH_KEYS or not _looks_path_like(text):
            continue
        clean = text.strip().replace("\\", "/")
        if key == "capture" and clean.startswith("site/") and clean.lower().endswith(".png"):
            continue
        if clean.startswith(("http:", "https:", "file:", "/")):
            problems.append(f"{path.name}: JSON resource path must stay inside its film or shared folder")
            continue
        allowed_roots = (
            (video_root / "shared",)
            if film_root is None
            else (film_root, video_root / "shared")
        )
        target = (path.parent / clean).resolve(strict=False)
        if not any(_within(target, root.resolve(strict=False)) for root in allowed_roots):
            problems.append(f"{path.name}: JSON resource path escapes its film and shared folders")


def _validate_storyboard(
    path: Path, film_id: str, video_root: Path, capture_ids: set[str], problems: list[str]
) -> None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        problems.append(f"{path.name}: invalid UTF-8 JSON ({type(error).__name__})")
        return
    if not isinstance(data, dict):
        problems.append(f"{path.name}: storyboard root must be an object")
        return
    if data.get("id") != film_id:
        problems.append(f"{path.name}: id must match {film_id}")
    if not isinstance(data.get("title"), str) or not data["title"].strip():
        problems.append(f"{path.name}: title must be a non-empty string")
    bpm = data.get("bpm")
    if isinstance(bpm, bool) or not isinstance(bpm, (int, float)) or not math.isfinite(bpm) or bpm <= 0:
        problems.append(f"{path.name}: bpm must be a positive finite number")
    if not isinstance(data.get("modifiedBy"), str) or not data["modifiedBy"].strip():
        problems.append(f"{path.name}: modifiedBy must be a non-empty string")
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        problems.append(f"{path.name}: scenes must be a non-empty array")
        return
    scene_ids: set[str] = set()
    speeches: list[str] = []
    captions: list[str] = []
    for index, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            problems.append(f"{path.name}: scene {index} must be an object")
            continue
        for field in ("id", "title", "speech", "caption", "beats", "visual"):
            if field not in scene:
                problems.append(f"{path.name}: scene {index} is missing {field}")
        scene_id = scene.get("id")
        if not isinstance(scene_id, str) or not scene_id.strip():
            problems.append(f"{path.name}: scene {index} id must be a non-empty string")
        elif scene_id in scene_ids:
            problems.append(f"{path.name}: duplicate scene id {scene_id!r}")
        else:
            scene_ids.add(scene_id)
        if not isinstance(scene.get("title"), str):
            problems.append(f"{path.name}: scene {index} title must be a string")
        for field, collected in (("speech", speeches), ("caption", captions)):
            item = scene.get(field)
            if not isinstance(item, str):
                problems.append(f"{path.name}: scene {index} {field} must be a string")
            else:
                collected.append(item.strip())
        if film_id == "02-website" and isinstance(scene.get("capture"), str):
            if scene["capture"] not in capture_ids:
                problems.append(f"{path.name}: unknown Site capture id {scene['capture']!r}")
    if film_id == "05-hero":
        if len(scenes) != 1:
            problems.append(f"{path.name}: 05-hero must contain exactly one scene")
        if any(speech or caption for speech, caption in zip(speeches, captions)):
            problems.append(f"{path.name}: 05-hero speech and caption must be empty")
        if any(isinstance(scene, dict) and "chapter" in scene for scene in scenes):
            problems.append(f"{path.name}: 05-hero must not define chapters")
    elif film_id == "03-trailer":
        if any(speeches):
            problems.append(f"{path.name}: 03-trailer must not contain speech")
        if len(captions) != len(scenes) or any(not caption for caption in captions):
            problems.append(f"{path.name}: every 03-trailer scene must have a caption")
    elif film_id in {"01-tour", "02-website", "04-tutorial"}:
        if not any(speeches):
            problems.append(f"{path.name}: this film must contain narration")
    _validate_json_resources(path, film_id, path.parent, video_root, problems)


def _capture_target(site_root: Path, captures_file: Path, raw: str) -> Path | None:
    text = unquote(raw.strip().replace("\\", "/"))
    split = urlsplit(text)
    if split.scheme or split.netloc or text.startswith("//"):
        return None
    path_text = split.path
    if re.match(r"^[A-Za-z]:", path_text):
        return None
    if path_text.startswith("/"):
        candidate = site_root / path_text.lstrip("/")
    elif path_text.startswith("./") or path_text.startswith("../"):
        candidate = captures_file.parent / path_text
    else:
        candidate = site_root / path_text
    resolved = candidate.resolve(strict=False)
    root = site_root.resolve(strict=False)
    if not _within(resolved, root):
        return None
    candidates = [resolved]
    if not resolved.suffix:
        candidates.extend((resolved / "index.html", resolved.with_suffix(".html")))
    return next(
        (item for item in candidates if item.is_file() and item.suffix.lower() in {".html", ".htm"}),
        None,
    )


def _validate_captures(site_root: Path, path: Path, problems: list[str]) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        problems.append(f"{_relative_label(path, site_root)}: invalid UTF-8 JSON ({type(error).__name__})")
        return set()
    captures = data.get("captures") if isinstance(data, dict) else None
    if not isinstance(captures, list) or not captures:
        problems.append(f"{_relative_label(path, site_root)}: captures must be a non-empty array")
        return set()
    capture_ids: set[str] = set()
    for index, entry in enumerate(captures):
        if not isinstance(entry, dict):
            problems.append(f"{_relative_label(path, site_root)}: capture {index} must be an object")
            continue
        capture_id = entry.get("id")
        if not isinstance(capture_id, str) or not capture_id.strip():
            problems.append(f"{_relative_label(path, site_root)}: capture {index} needs an id")
        elif capture_id in capture_ids:
            problems.append(f"{_relative_label(path, site_root)}: duplicate capture id {capture_id!r}")
        else:
            capture_ids.add(capture_id)
        raw_path = entry.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            problems.append(f"{_relative_label(path, site_root)}: capture {index} needs a Site HTML path")
            continue
        target = _capture_target(site_root, path, raw_path)
        if target is None:
            problems.append(
                f"{_relative_label(path, site_root)}: Site HTML path escapes Website or does not exist: {raw_path!r}"
            )
            continue
        current = target
        root = site_root.resolve(strict=False)
        while _within(current, root):
            if _is_reparse(current):
                problems.append(
                    f"{_relative_label(path, site_root)}: Site HTML path crosses a reparse point: {raw_path!r}"
                )
                break
            if current == root:
                break
            current = current.parent
    return capture_ids


def audit_video_tree(site_root: str | os.PathLike[str]) -> list[str]:
    """Return isolation and contract violations without executing film source."""
    supplied_root = Path(site_root)
    problems: list[str] = []
    if not supplied_root.exists() or not supplied_root.is_dir():
        return ["Website root does not exist or is not a directory"]
    if _is_reparse(supplied_root):
        return ["Website root must not be a reparse point"]
    root = supplied_root.resolve(strict=False)
    video_root = root / "videos"
    if not video_root.is_dir():
        return ["videos/: missing video source root"]
    all_video_files = _walk_files(video_root, root, problems)
    if _is_reparse(video_root):
        return sorted(set(problems))
    shared_root = video_root / "shared"
    if not shared_root.is_dir():
        problems.append("videos/shared/: shared helper folder is missing")
    capture_file = video_root / "02-website" / "captures.json"
    capture_ids = (
        _validate_captures(root, capture_file, problems)
        if capture_file.is_file()
        else set()
    )
    if not capture_file.is_file():
        problems.append("videos/02-website/captures.json: required capture manifest is missing")

    for film_id in FILM_IDS:
        film_root = video_root / film_id
        if not film_root.is_dir():
            problems.append(f"videos/{film_id}/: film folder is missing")
            continue
        for name in ("index.jsx", "script.md", "storyboard.json"):
            if not (film_root / name).is_file():
                problems.append(f"videos/{film_id}/{name}: required film file is missing")
        storyboard = film_root / "storyboard.json"
        if storyboard.is_file():
            _validate_storyboard(storyboard, film_id, video_root, capture_ids, problems)
        for item in all_video_files:
            if _within(item, film_root) and item.suffix.lower() in SOURCE_SUFFIXES:
                _check_source_file(item, root, video_root, film_root, capture_ids, problems)
            if (
                _within(item, film_root)
                and item.suffix.lower() == ".json"
                and item.name != "storyboard.json"
            ):
                _validate_json_resources(item, film_id, film_root, video_root, problems)

    if shared_root.is_dir():
        for item in all_video_files:
            if not _within(item, shared_root):
                continue
            if item.suffix.lower() in SOURCE_SUFFIXES:
                _check_source_file(item, root, video_root, None, capture_ids, problems)
                try:
                    shared_source = _strip_comments(item.read_text(encoding="utf-8"))
                except (OSError, UnicodeError):
                    continue
                for value, _start, _end in _string_literals(shared_source):
                    if _other_film_references(value, None):
                        problems.append(f"{_relative_label(item, root)}: shared code must not reference a film")
            elif item.suffix.lower() == ".json":
                _validate_json_resources(item, None, None, video_root, problems)
    return sorted(set(problems))


def main() -> int:
    website_root = Path(__file__).resolve().parents[2]
    problems = audit_video_tree(website_root)
    if problems:
        for problem in problems:
            print(f"FAIL: {problem}")
        print(f"Isolation guard rejected the source tree ({len(problems)} issue(s)).")
        return 1
    print("Isolation guard passed: film and shared source boundaries are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
# OpenAI-Codex_film44_isolation_qa
