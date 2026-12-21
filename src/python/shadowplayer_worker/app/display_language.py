"""In-memory display language selection and exact-string translation. OpenAI-Codex."""

from collections import Counter
import re
from string import Formatter

from shadowplayer_worker.app.locale_shell import MESSAGES as _SHELL_MESSAGES
from shadowplayer_worker.app.locale_monitor import MESSAGES as _MONITOR_MESSAGES
from shadowplayer_worker.app.locale_teaching import MESSAGES as _TEACHING_MESSAGES
from shadowplayer_worker.app.locale_models import MESSAGES as _MODELS_MESSAGES
from shadowplayer_worker.app.locale_learning import MESSAGES as _LEARNING_MESSAGES
from shadowplayer_worker.app.locale_notice import MESSAGES as _NOTICE_MESSAGES
from shadowplayer_worker.app.locale_practice import MESSAGES as _PRACTICE_MESSAGES
from shadowplayer_worker.app.locale_workspace import MESSAGES as _WORKSPACE_MESSAGES
from shadowplayer_worker.app.locale_feedback import MESSAGES as _FEEDBACK_MESSAGES

LANGUAGE_NAMES: dict[str, str] = {
    "en-GB": "English (UK)",
    "en-US": "English (US)",
    "zh-HK": "繁體中文（香港）",
    "zh-TW": "繁體中文（台灣）",
    "zh-CN": "简体中文",
}

_SUPPORTED_CODES: frozenset[str] = frozenset({
    "en-GB",
    "en-US",
    "zh-HK",
    "zh-TW",
    "zh-CN",
})
_LANGUAGE_INDEX = {
    "en-GB": 0,
    "zh-HK": 1,
    "zh-TW": 2,
    "zh-CN": 3,
}
_CURRENT_LANGUAGE = "en-US"
_SELECTION_SERIAL = 0
_FORMATTER = Formatter()
_PLACEHOLDER_NAMES = frozenset(str(index) for index in range(16))
_DYNAMIC_PREFIX_LENGTH = 12
_DYNAMIC_BUCKET_LENGTH = 12
_MAX_DYNAMIC_TEXT_LENGTH = 4096
_MAX_DYNAMIC_TEMPLATE_LENGTH = 1024
_MAX_DYNAMIC_BUCKET_SIZE = 32
_MAX_DYNAMIC_MATCH_STEPS = 512
# Keep low-prefix matches limited to audited digit-strip formats and numeric captures.
_SHORT_DYNAMIC_CAPTURE_PATTERNS = {
    "Enter exactly {0} ASCII digits, one for each cell.": (r"[1-8]",),
    "Read {0}. Resume then pause on another frame to compare.": (r"[0-9]{1,8}",),
    "Read {0}. Choose Compare values to see the change.": (r"[0-9]{1,8}",),
    "Region: {0}": (
        r"\((?:0|[1-9][0-9]{0,3}), (?:0|[1-9][0-9]{0,3}), "
        r"(?:0|[1-9][0-9]{0,3}), (?:0|[1-9][0-9]{0,3})\) px",
    ),
    "Value change: {0} − {1} = {2}": (
        r"[0-9]{1,8}", r"[0-9]{1,8}", r"[+-][0-9]{1,8}",
    ),
}


def _placeholder_signature(value: str) -> Counter:
    fields = []
    try:
        parts = _FORMATTER.parse(value)
        for _, field_name, format_spec, conversion in parts:
            if field_name is None:
                continue
            if field_name not in _PLACEHOLDER_NAMES or format_spec or conversion is not None:
                raise ValueError("Display messages may use only plain numbered placeholders from {0} to {15}")
            fields.append(field_name)
    except ValueError as error:
        raise ValueError("Display message placeholders are invalid") from error
    used = set(fields)
    if used != {str(index) for index in range(len(used))}:
        raise ValueError("Display message placeholders must start at {0} and remain continuous")
    return Counter(fields)


def _merge_messages(*tables: dict[str, tuple[str, str, str, str]]) -> dict[str, tuple[str, str, str, str]]:
    merged: dict[str, tuple[str, str, str, str]] = {}
    for table in tables:
        if type(table) is not dict:
            raise TypeError("Locale MESSAGES must be dictionaries")
        if not table:
            raise ValueError("Locale MESSAGES must not be empty")
        for english, translated in table.items():
            if type(english) is not str or type(translated) is not tuple or len(translated) != 4:
                raise ValueError("Locale entries must contain an English key and four translations")
            if any(type(value) is not str for value in translated):
                raise ValueError("Locale translations must be strings")
            english_signature = _placeholder_signature(english)
            if any(_placeholder_signature(value) != english_signature for value in translated):
                raise ValueError("Locale translations must preserve the English placeholders")
            previous = merged.get(english)
            if previous is not None and previous != translated:
                raise ValueError("Locale dictionaries contain conflicting translations for one English string")
            merged[english] = translated
    return merged


MESSAGES: dict[str, tuple[str, str, str, str]] = _merge_messages(
    _SHELL_MESSAGES,
    _MONITOR_MESSAGES,
    _TEACHING_MESSAGES,
    _MODELS_MESSAGES,
    _LEARNING_MESSAGES,
    _NOTICE_MESSAGES,
    _PRACTICE_MESSAGES,
    _WORKSPACE_MESSAGES,
    _FEEDBACK_MESSAGES,
)


def _template_parts(value: str):
    """Return a conservative parse for an app-owned dynamic message template."""
    if len(value) > _MAX_DYNAMIC_TEMPLATE_LENGTH:
        return None
    parts = []
    try:
        parsed = _FORMATTER.parse(value)
        for literal, field_name, format_spec, conversion in parsed:
            if literal:
                if parts and parts[-1][0] == "literal":
                    parts[-1] = ("literal", parts[-1][1] + literal)
                else:
                    parts.append(("literal", literal))
            if field_name is not None:
                if field_name not in _PLACEHOLDER_NAMES or format_spec or conversion is not None:
                    return None
                parts.append(("field", int(field_name)))
    except (TypeError, ValueError):
        return None
    if not parts or parts[0][0] != "literal":
        return None
    if not any(kind == "field" for kind, _ in parts):
        return None
    if any(left[0] == right[0] == "field" for left, right in zip(parts, parts[1:])):
        return None
    fixed_prefix = parts[0][1]
    fixed_words = tuple(word for word in fixed_prefix.split() if any(character.isalpha() for character in word))
    if value not in _SHORT_DYNAMIC_CAPTURE_PATTERNS and (
        len(fixed_prefix) < _DYNAMIC_PREFIX_LENGTH
        or sum(character.isalpha() for character in fixed_prefix) < 8
        or len(fixed_words) < 3
    ):
        return None
    return tuple(parts)


def _build_dynamic_index(messages):
    """Build fixed-prefix buckets so runtime text never scans every locale entry."""
    buckets = {}
    for english, translated in messages.items():
        parts = _template_parts(english)
        if parts is None:
            continue
        prefix = parts[0][1][:_DYNAMIC_BUCKET_LENGTH]
        buckets.setdefault(prefix, []).append((parts, translated))
    return {prefix: tuple(entries) for prefix, entries in buckets.items()}


_DYNAMIC_TEMPLATES = _build_dynamic_index(MESSAGES)


def _dynamic_candidates(value: str):
    candidates = []
    for length in range(min(len(value), _DYNAMIC_BUCKET_LENGTH), 0, -1):
        candidates.extend(_DYNAMIC_TEMPLATES.get(value[:length], ()))
        if len(candidates) > _MAX_DYNAMIC_BUCKET_SIZE:
            return ()
    return tuple(candidates)


def _template_key(parts) -> str:
    return "".join(
        item if kind == "literal" else "{" + str(item) + "}"
        for kind, item in parts
    )


def _short_dynamic_captures_are_valid(parts, captured) -> bool:
    template = _template_key(parts)
    patterns = _SHORT_DYNAMIC_CAPTURE_PATTERNS.get(template)
    if patterns is None:
        return True
    if (len(captured) != len(patterns)
            or any(re.fullmatch(pattern, value) is None
                   for pattern, value in zip(patterns, captured))):
        return False
    if template == "Value change: {0} − {1} = {2}":
        first, second, signed_difference = captured
        if len(first) != len(second) or len(signed_difference) != len(first) + 1:
            return False
        difference = int(first) - int(second)
        return signed_difference == f"{difference:+0{len(first) + 1}d}"
    return True


class _DynamicMatchLimit(Exception):
    pass


def _match_template(parts, value: str, steps=None):
    """Return one unambiguous positional capture tuple, or None when uncertain."""
    if not value.startswith(parts[0][1]):
        return None
    matches = []
    captures = {}
    steps = [0] if steps is None else steps

    def visit(index, offset):
        steps[0] += 1
        if steps[0] > _MAX_DYNAMIC_MATCH_STEPS:
            raise _DynamicMatchLimit
        if len(matches) > 1:
            return
        if index == len(parts):
            if offset == len(value):
                count = max(captures, default=-1) + 1
                matches.append(tuple(captures.get(field, "") for field in range(count)))
            return
        kind, item = parts[index]
        if kind == "literal":
            if value.startswith(item, offset):
                visit(index + 1, offset + len(item))
            return
        next_literal = parts[index + 1][1] if index + 1 < len(parts) else None
        if next_literal is None:
            candidate_positions = (len(value),)
        else:
            found = value.find(next_literal, offset)
            positions = []
            while found >= 0:
                steps[0] += 1
                if steps[0] > _MAX_DYNAMIC_MATCH_STEPS:
                    raise _DynamicMatchLimit
                positions.append(found)
                if len(positions) > _MAX_DYNAMIC_MATCH_STEPS:
                    raise _DynamicMatchLimit
                found = value.find(next_literal, found + 1)
            candidate_positions = positions
        for end in candidate_positions:
            if len(matches) > 1:
                return
            captured = value[offset:end]
            previous = captures.get(item)
            if previous is not None and previous != captured:
                continue
            had_previous = item in captures
            if not had_previous:
                captures[item] = captured
            visit(index + 1, end)
            if not had_previous:
                captures.pop(item, None)

    try:
        visit(0, 0)
    except _DynamicMatchLimit:
        return None
    return matches[0] if len(matches) == 1 else None


def _translate_dynamic(value: str, code: str) -> str:
    if len(value) > _MAX_DYNAMIC_TEXT_LENGTH:
        return value
    candidates = _dynamic_candidates(value)
    if not candidates:
        return value
    selected = None
    steps = [0]
    for parts, translated in candidates:
        captured = _match_template(parts, value, steps)
        if captured is None or not _short_dynamic_captures_are_valid(parts, captured):
            continue
        if selected is not None:
            return value
        selected = (captured, translated)
    if selected is None:
        return value
    captured, translated = selected
    try:
        return translated[_LANGUAGE_INDEX[code]].format(*captured)
    except (IndexError, KeyError, ValueError):
        return value


_US_SPELLING = {
    "colour": "color",
    "cancelled": "canceled",
    "cancelling": "canceling",
}
_US_SPELLING_PATTERN = re.compile(r"\b(?:colour|cancelled|cancelling)\b", re.IGNORECASE)


def _americanize_registered_text(value: str) -> str:
    """Apply US spelling only to fixed text from a registered UI message."""
    def replace_word(match):
        source = match.group(0)
        replacement = _US_SPELLING[source.casefold()]
        if source.isupper():
            return replacement.upper()
        if source[0].isupper():
            return replacement[0].upper() + replacement[1:]
        return replacement

    return _US_SPELLING_PATTERN.sub(replace_word, value)


def _translate_us_dynamic(value: str) -> str:
    if len(value) > _MAX_DYNAMIC_TEXT_LENGTH:
        return value
    candidates = _dynamic_candidates(value)
    if not candidates:
        return value
    selected = None
    steps = [0]
    for parts, _translated in candidates:
        captured = _match_template(parts, value, steps)
        if captured is None or not _short_dynamic_captures_are_valid(parts, captured):
            continue
        if selected is not None:
            return value
        selected = (parts, captured)
    if selected is None:
        return value
    parts, captured = selected
    template = _template_key(parts)
    try:
        return _americanize_registered_text(template).format(*captured)
    except (IndexError, KeyError, ValueError):
        return value


def current() -> str:
    """Return the in-memory display language code."""
    return _CURRENT_LANGUAGE


def selection_serial() -> int:
    """Return the in-memory serial for successful display-language selections."""
    return _SELECTION_SERIAL


def select(code: str) -> None:
    """Select one supported language without changing application data or permissions."""
    global _CURRENT_LANGUAGE, _SELECTION_SERIAL
    if type(code) is not str or code not in _SUPPORTED_CODES:
        raise ValueError("Unsupported display language")
    _CURRENT_LANGUAGE = code
    _SELECTION_SERIAL += 1


def _resolve_code(code: str | None) -> str:
    resolved = _CURRENT_LANGUAGE if code is None else code
    if type(resolved) is not str or resolved not in _SUPPORTED_CODES:
        raise ValueError("Unsupported display language")
    return resolved


def _translate_exact(english: str, code: str) -> str:
    if type(english) is not str:
        raise TypeError("Display text must be a string")
    if code == "en-US":
        return _americanize_registered_text(english) if english in MESSAGES else english
    translations = MESSAGES.get(english)
    if translations is None:
        return english
    return translations[_LANGUAGE_INDEX[code]]


def text(english: str, code: str | None = None) -> str:
    """Translate exact text or one safe app-owned template and keep unknown text unchanged."""
    resolved = _resolve_code(code)
    exact = _translate_exact(english, resolved)
    if resolved == "en-US":
        return exact if english in MESSAGES else _translate_us_dynamic(english)
    if english in MESSAGES:
        return exact
    return _translate_dynamic(english, resolved)


def lines(english: str, code: str | None = None) -> str:
    """Translate exact lines while preserving each original newline sequence."""
    resolved = _resolve_code(code)
    if type(english) is not str:
        raise TypeError("Display text must be a string")
    result = []
    start = 0
    index = 0
    while index < len(english):
        character = english[index]
        if character not in "\r\n":
            index += 1
            continue
        result.append(text(english[start:index], resolved))
        if character == "\r" and index + 1 < len(english) and english[index + 1] == "\n":
            result.append("\r\n")
            index += 2
        else:
            result.append(character)
            index += 1
        start = index
    result.append(text(english[start:], resolved))
    return "".join(result)


__all__ = ("LANGUAGE_NAMES", "MESSAGES", "current", "select", "selection_serial", "text", "lines")
# Signature: OpenAI-Codex_SourceCode04
