"""Pure, portable game binding profiles. No input is captured or dispatched.

OpenAI-Codex_SourceCode02
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import json
import re
from uuid import uuid4

_MAX_JSON_BYTES = 2 * 1024 * 1024
_ID = re.compile(r"[0-9a-f]{32}\Z")
_KEYS = frozenset(
    list("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")
    + [f"F{i}" for i in range(1, 25)]
    + ["Shift", "Control", "Alt", "Meta", "Space", "Enter", "Escape",
       "Tab", "Backspace", "Delete", "Insert", "Home", "End", "PageUp",
       "PageDown", "Left", "Right", "Up", "Down"]
)
_MOUSE = frozenset(("left", "right", "middle", "x1", "x2", "wheel_up", "wheel_down"))
_CONTROLLER = frozenset(
    ["a", "b", "x", "y", "left_bumper", "right_bumper", "left_trigger",
     "right_trigger", "start", "back", "left_stick", "right_stick",
     "dpad_up", "dpad_down", "dpad_left", "dpad_right"]
    + [f"{axis}_{sign}" for axis in ("left_x", "left_y", "right_x", "right_y")
       for sign in ("negative", "positive")]
)


def _id() -> str:
    return uuid4().hex


def _check_id(value: str) -> None:
    if type(value) is not str or not _ID.fullmatch(value):
        raise ValueError("invalid_id")


def _text(value: str, limit: int) -> None:
    if (type(value) is not str or not value.strip() or len(value) > limit
            or any(ord(char) < 32 or ord(char) == 127 for char in value)):
        raise ValueError("invalid_text")
    try:
        value.encode("utf-8", "strict")
    except UnicodeError:
        raise ValueError("invalid_text") from None


def _items(value: tuple, item_type: type, maximum: int, minimum: int = 0) -> None:
    if (type(value) is not tuple or not minimum <= len(value) <= maximum
            or any(type(item) is not item_type for item in value)):
        raise ValueError("invalid_items")


def _unique_ids(items: tuple) -> None:
    if len({item.id for item in items}) != len(items):
        raise ValueError("duplicate_id")


@dataclass(frozen=True, order=True)
class Control:
    """A logical control. Controller slots are portable user-assigned indices."""
    source: str
    code: str
    slot: int | None = None

    def __post_init__(self) -> None:
        if type(self.source) is not str or type(self.code) is not str:
            raise ValueError("invalid_control")
        allowed = {"keyboard": _KEYS, "mouse": _MOUSE, "controller": _CONTROLLER}
        if self.source not in allowed or self.code not in allowed[self.source]:
            raise ValueError("invalid_control")
        if self.source == "controller":
            if type(self.slot) is not int or not 0 <= self.slot <= 15:
                raise ValueError("invalid_controller_slot")
        elif self.slot is not None:
            raise ValueError("unexpected_slot")


@dataclass(frozen=True)
class Stroke:
    """One simultaneous chord and its duration; strokes retain sequence order."""
    controls: tuple[Control, ...]
    duration_ms: int

    def __post_init__(self) -> None:
        _items(self.controls, Control, 8, 1)
        if len(set(self.controls)) != len(self.controls):
            raise ValueError("duplicate_control")
        if type(self.duration_ms) is not int or not 1 <= self.duration_ms <= 60000:
            raise ValueError("invalid_duration")

    def chord(self) -> frozenset[Control]:
        return frozenset(self.controls)


@dataclass(frozen=True)
class Binding:
    id: str
    action: str
    strokes: tuple[Stroke, ...]

    def __post_init__(self) -> None:
        _check_id(self.id)
        _text(self.action, 128)
        _items(self.strokes, Stroke, 32, 1)

    @classmethod
    def create(cls, action: str, strokes: tuple[Stroke, ...]) -> Binding:
        return cls(_id(), action, strokes)


@dataclass(frozen=True)
class Conflict:
    """Binding IDs locate both entries; step is the first overlapping chord."""
    first_id: str
    second_id: str
    step: int


@dataclass(frozen=True)
class Profile:
    id: str
    name: str
    bindings: tuple[Binding, ...] = ()

    def __post_init__(self) -> None:
        _check_id(self.id)
        _text(self.name, 80)
        _items(self.bindings, Binding, 256)
        _unique_ids(self.bindings)

    def conflicts(self) -> tuple[Conflict, ...]:
        """Report equal or subset chords along a shared sequence prefix.

        Durations do not hide a conflict. Distinct controller slots stay distinct.
        """
        found = []
        for index, first in enumerate(self.bindings):
            for second in self.bindings[index + 1:]:
                for step, (left, right) in enumerate(zip(first.strokes, second.strokes)):
                    a, b = left.chord(), right.chord()
                    if a == b:
                        if step == min(len(first.strokes), len(second.strokes)) - 1:
                            found.append(Conflict(first.id, second.id, step))
                        continue
                    if a < b or b < a:
                        found.append(Conflict(first.id, second.id, step))
                    break
        return tuple(found)


@dataclass(frozen=True)
class GameBindings:
    """Immutable editing: retain the original until the replacement is accepted."""
    game_id: str
    profiles: tuple[Profile, ...] = ()
    active_profile_id: str | None = None

    def __post_init__(self) -> None:
        _text(self.game_id, 128)
        _items(self.profiles, Profile, 32)
        _unique_ids(self.profiles)
        if self.active_profile_id is not None:
            _check_id(self.active_profile_id)
            if not any(p.id == self.active_profile_id for p in self.profiles):
                raise ValueError("unknown_profile")

    def profile(self, profile_id: str) -> Profile:
        _check_id(profile_id)
        for profile in self.profiles:
            if profile.id == profile_id:
                return profile
        raise ValueError("unknown_profile")

    def create_profile(self, name: str) -> tuple[GameBindings, str]:
        profile = Profile(_id(), name)
        return (replace(self, profiles=self.profiles + (profile,),
                        active_profile_id=self.active_profile_id or profile.id), profile.id)

    def copy_profile(self, profile_id: str, name: str) -> tuple[GameBindings, str]:
        original = self.profile(profile_id)
        copied = Profile(_id(), name, tuple(replace(b, id=_id()) for b in original.bindings))
        return replace(self, profiles=self.profiles + (copied,)), copied.id

    def select_profile(self, profile_id: str) -> GameBindings:
        self.profile(profile_id)
        return replace(self, active_profile_id=profile_id)

    def edit_profile(self, profile_id: str, *, name: str | None = None,
                     bindings: tuple[Binding, ...] | None = None) -> GameBindings:
        original = self.profile(profile_id)
        edited = replace(original, name=original.name if name is None else name,
                         bindings=original.bindings if bindings is None else bindings)
        return replace(self, profiles=tuple(edited if p.id == profile_id else p for p in self.profiles))


def _object(value: object, keys: set[str]) -> dict:
    if type(value) is not dict or set(value) != keys:
        raise ValueError("invalid_fields")
    return value


def _array(value: object, limit: int) -> list:
    if type(value) is not list or len(value) > limit:
        raise ValueError("invalid_array")
    return value


def _pairs(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_key")
        result[key] = value
    return result


def _no_constant(_: str) -> None:
    raise ValueError("invalid_number")


@dataclass(frozen=True)
class BindingLibrary:
    games: tuple[GameBindings, ...] = ()

    def __post_init__(self) -> None:
        _items(self.games, GameBindings, 64)
        if len({game.game_id for game in self.games}) != len(self.games):
            raise ValueError("duplicate_game")

    def with_game(self, game: GameBindings) -> BindingLibrary:
        if type(game) is not GameBindings:
            raise ValueError("invalid_game")
        if any(g.game_id == game.game_id for g in self.games):
            return replace(self, games=tuple(game if g.game_id == game.game_id else g for g in self.games))
        return replace(self, games=self.games + (game,))

    def to_json(self) -> str:
        data = {"version": 1, "games": [
            {"game_id": g.game_id, "active_profile_id": g.active_profile_id, "profiles": [
                {"id": p.id, "name": p.name, "bindings": [
                    {"id": b.id, "action": b.action, "strokes": [
                        {"duration_ms": s.duration_ms, "controls": [
                            {"source": c.source, "code": c.code, "slot": c.slot}
                            for c in s.controls]} for s in b.strokes]} for b in p.bindings]}
                for p in g.profiles]} for g in self.games]}
        result = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        if len(result.encode("utf-8")) > _MAX_JSON_BYTES:
            raise ValueError("export_too_large")
        return result

    @classmethod
    def from_json(cls, text: str) -> BindingLibrary:
        if type(text) is not str:
            raise ValueError("invalid_json")
        try:
            if len(text.encode("utf-8", "strict")) > _MAX_JSON_BYTES:
                raise ValueError("export_too_large")
            data = json.loads(text, object_pairs_hook=_pairs, parse_constant=_no_constant)
        except (UnicodeError, RecursionError, json.JSONDecodeError):
            raise ValueError("invalid_json") from None
        root = _object(data, {"version", "games"})
        if type(root["version"]) is not int or root["version"] != 1:
            raise ValueError("unsupported_version")
        games = []
        for raw_game in _array(root["games"], 64):
            g = _object(raw_game, {"game_id", "active_profile_id", "profiles"})
            profiles = []
            for raw_profile in _array(g["profiles"], 32):
                p = _object(raw_profile, {"id", "name", "bindings"})
                bindings = []
                for raw_binding in _array(p["bindings"], 256):
                    b = _object(raw_binding, {"id", "action", "strokes"})
                    strokes = []
                    for raw_stroke in _array(b["strokes"], 32):
                        s = _object(raw_stroke, {"duration_ms", "controls"})
                        controls = []
                        for raw_control in _array(s["controls"], 8):
                            c = _object(raw_control, {"source", "code", "slot"})
                            controls.append(Control(c["source"], c["code"], c["slot"]))
                        strokes.append(Stroke(tuple(controls), s["duration_ms"]))
                    bindings.append(Binding(b["id"], b["action"], tuple(strokes)))
                profiles.append(Profile(p["id"], p["name"], tuple(bindings)))
            games.append(GameBindings(g["game_id"], tuple(profiles), g["active_profile_id"]))
        return cls(tuple(games))
