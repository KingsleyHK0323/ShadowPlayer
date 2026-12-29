"""Local, consent-gated profile operations for the native desktop. OpenAI-Codex_ProfileAtomic."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import math
import sys

from shadowplayer_worker.app import upgrade_reset as reset
from shadowplayer_worker.privacy import privacy_notice as notice


_LANGUAGES = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
_REQUEST_LIMIT = 1024 * 1024
_RESPONSE_LIMIT = 8 * 1024 * 1024
_active_profile = None


class ProfileError(Exception):
    """A bounded IPC error. No paths, state contents, or exception text are exposed."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def _params(value, keys):
    if type(value) is not dict or set(value) != set(keys):
        raise ProfileError("invalid_params")


def _boolean(value):
    if type(value) is not bool:
        raise ProfileError("invalid_params")
    return value


def _language(value):
    if type(value) is not int or not 0 <= value < len(_LANGUAGES):
        raise ProfileError("invalid_params")
    return value


def _confirmed(value):
    if _boolean(value) is not True:
        raise ProfileError("confirmation_required")


class _Preferences(dict):
    """Carry verified file identities without persisting additional fields."""


def _read_profile_files(store):
    values, items = [], []
    for name in reset._NAMES:
        file = store.read(name)
        items.append(None if file is None else file.item(name))
        if file is None:
            values.append(None)
        else:
            if not reset._valid_state(name, file.data):
                raise ProfileError("storage_unavailable")
            values.append(reset._json(file.data))
    preferences = _Preferences(values[0] or {})
    preferences.preference_item, preferences.notice_item = items
    return preferences, values[1]


def _notice_marker(preferences, decision):
    return decision, getattr(preferences, "notice_item", None)


# OpenAI-Codex_UpdateRecheck: bind consent to the exact local files, including replacement.
def _state_stamp(plan, preferences, decision):
    identity = (str(plan.directory), plan.directory_identity, plan.read_only, plan.completed,
                plan.items, plan.journal, getattr(preferences, "preference_item", None),
                getattr(preferences, "notice_item", None), decision)
    return hashlib.sha256(repr(identity).encode("utf-8", "surrogatepass")).hexdigest()


def require_update_authority(*, automatic=False):
    """Recheck the active engine's notice and, for automatic checks, its network choice."""
    if _active_profile is None:
        raise ProfileError("consent_required")
    return _active_profile.authorize_update(automatic=automatic)


def _snapshot():
    """Inspect without recovering, creating, or deleting any state."""
    plan = reset.prepare_upgrade_reset()
    if plan.read_only:
        preferences = reset.read_only_preferences(plan)
        decision = {"version": notice.NOTICE_VERSION} if preferences.get("notice_current") is True else None
        return plan, preferences, decision
    if plan.items:
        return plan, {}, None
    with reset._Store(plan.directory) as store:
        if reset._inspect(store) != plan:
            raise ProfileError("storage_unavailable")
        preferences, decision = _read_profile_files(store)
        return plan, preferences, decision


def _writable_snapshot(expected_plan, expected_preferences, expected_decision):
    plan, preferences, decision = _snapshot()
    if plan.read_only:
        raise ProfileError("read_only")
    if plan.items:
        raise ProfileError("reset_required")
    if (plan.directory != expected_plan.directory
            or plan.directory_identity != expected_plan.directory_identity):
        raise ProfileError("storage_unavailable")
    if (_notice_marker(preferences, decision) != _notice_marker(expected_preferences, expected_decision)
            or (preferences.get("storage_consent") is True)
            != (expected_preferences.get("storage_consent") is True)):
        raise ProfileError("consent_changed")
    if not plan.completed:
        # Apply this exact reviewed plan; a replaced directory must not receive a receipt.
        if reset.complete_upgrade_reset(plan, confirmed=False) is not True:
            raise ProfileError("storage_unavailable")
        plan, preferences, decision = _snapshot()
        if not plan.completed or plan.read_only:
            raise ProfileError("storage_unavailable")
    return preferences, decision

@contextmanager
def _profile_transaction(plan, preferences, decision, *, create=False, grant_updates=False, expected_stamp=None):
    """Serialize native writers and merge only after rechecking the reviewed state."""
    if plan.read_only:
        raise ProfileError("read_only")
    if create:
        # Receipt creation acquires its own store lock; never nest the locks.
        _writable_snapshot(plan, preferences, decision)
    directory, restricted = reset._startup_profile_directory()
    if restricted or directory != plan.directory:
        raise ProfileError("storage_unavailable")
    reset._require_standard_user()
    with reset._Store(directory) as store:
        actual = reset._inspect(store)
        if (actual.read_only or actual.directory != plan.directory
                or (plan.directory_identity is not None
                    and actual.directory_identity != plan.directory_identity)
                or actual.items or (create and not actual.completed)):
            raise ProfileError("storage_unavailable")
        latest, current_decision = _read_profile_files(store)
        if (_notice_marker(latest, current_decision) != _notice_marker(preferences, decision)
                or (latest.get("storage_consent") is True)
                != (preferences.get("storage_consent") is True)):
            raise ProfileError("consent_changed")
        if (grant_updates and getattr(latest, "preference_item", None)
                != getattr(preferences, "preference_item", None)):
            # Even a repeated withdrawal replaces the file and invalidates a pending grant.
            raise ProfileError("preferences_changed")
        if expected_stamp is not None and _state_stamp(actual, latest, current_decision) != expected_stamp:
            raise ProfileError("consent_changed")
        store._check_directory()
        yield latest, current_decision
        store._check_directory()


def _save_preferences(document, *, remember, language, updates):
    # Use the application's existing serializer and preserve unrelated preferences.
    from shadowplayer_worker.app.scope_preview import save_app_preferences

    directory = reset._profile_directory()
    path = directory / "app-preferences.json"
    if sys.platform == "linux":
        from shadowplayer_worker.privacy.linux_storage import ensure_private_directory

        ensure_private_directory(directory)
    saved = save_app_preferences(
        path, document.get("sidebar_mode", "quick_links"), remember,
        document.get("recent_projects", ()),
        display_language=_LANGUAGES[language] if remember and language is not None else None,
        update_check_permission=updates,
    )
    if saved is not True:
        raise ProfileError("storage_unavailable")


class NativeProfile:
    """One engine session. Notice consent and preference storage are independent."""

    def __init__(self):
        self._language_blocked = False
        self._plan = None
        self._accepted = False
        self._session_notice = None
        self._language = None
        self._closed = False
        self._authority = None
        self._observed = None

    def _publish_view(self, plan, preferences, decision):
        global _active_profile
        view = self._view(plan, preferences, decision)
        stamp = _state_stamp(plan, preferences, decision)
        view["stamp"] = stamp
        self._observed = stamp
        self._authority = stamp if view["accepted"] and not plan.read_only else None
        _active_profile = self
        return view

    def authorize_update(self, *, automatic=False):
        if self._closed or self._authority is None:
            raise ProfileError("consent_required")
        plan, preferences, decision = _snapshot()
        view = self._view(plan, preferences, decision)
        if (plan.read_only or plan.items or not view["accepted"]
                or (automatic and not view["updates"])
                or _state_stamp(plan, preferences, decision) != self._authority):
            raise ProfileError("consent_changed")
        return self._authority

    def close(self):
        """Revoke session-only consent and any unconfirmed reset plan."""
        global _active_profile
        if _active_profile is self:
            _active_profile = None
        self._authority = None
        self._observed = None
        self._plan = None
        self._accepted = False
        self._session_notice = None
        self._language = None
        self._closed = True

    def _view(self, plan, preferences, decision):
        if plan.items:
            return {"reset": True, "accepted": False, "updates": False,
                    "lang": 0, "remember": False}
        remembered_notice = decision is not None and decision["version"] == notice.NOTICE_VERSION
        accepted = remembered_notice or (
            self._accepted and self._session_notice == _notice_marker(preferences, decision)
        )
        saved_language = preferences.get("display_language")
        lang = self._language
        if lang is None:
            lang = _LANGUAGES.index(saved_language) if saved_language in _LANGUAGES else 0
        return {
            "reset": False,
            "accepted": accepted,
            "updates": not plan.read_only and accepted and preferences.get("update_check_permission") is True,
            "lang": lang,
            "remember": preferences.get("storage_consent") is True,
        }

    def handle(self, op: str, params: dict) -> dict:
        if self._closed:
            raise ProfileError("closed")
        if type(op) is not str:
            raise ProfileError("invalid_operation")
        try:
            return self._handle(op, params)
        except ProfileError as error:
            if error.code in ("storage_unavailable", "consent_changed", "preferences_changed"):
                self._authority = self._observed = None
                self._plan = None
                self._accepted = False
                self._language = None
            raise
        except (OSError, ValueError, TypeError, OverflowError, reset.ResetError) as error:
            self._authority = self._observed = None
            self._plan = None
            self._accepted = False
            self._language = None
            raise ProfileError("storage_unavailable") from error

    def _handle(self, op, params):
        if op == "stop":
            _params(params, ())
            self.close()
            return {}
        if op == "profile_check":
            _params(params, ())
            plan, preferences, decision = _snapshot()
            self._language_blocked = False
            self._plan = plan if plan.items else None
            if plan.items:
                self._accepted = False
                self._language = None
            return self._publish_view(plan, preferences, decision)
        if op == "profile_reset":
            # OpenAI-Codex_ResetOnceAS: Every attempt consumes the reviewed plan.
            plan, self._plan = self._plan, None
            _params(params, ("confirmed",))
            _confirmed(params["confirmed"])
            if plan is None or not plan.items:
                raise ProfileError("no_pending_reset")
            if reset.complete_upgrade_reset(plan, confirmed=True) is not True:
                raise ProfileError("storage_unavailable")
            self._accepted = False
            self._language = None
            return self._publish_view(*_snapshot())
        if op == "profile_accept":
            _params(params, ("remember", "lang"))
            remember = _boolean(params["remember"])
            lang = _language(params["lang"])
            plan, preferences, decision = _snapshot()
            if plan.items:
                raise ProfileError("reset_required")
            if self._observed is None or self._observed != _state_stamp(plan, preferences, decision):
                raise ProfileError("consent_changed")
            if not remember and decision is not None and decision["version"] == notice.NOTICE_VERSION:
                # A remembered decision can only be revoked through the confirmed forget operation.
                raise ProfileError("forget_required")
            if remember:
                if plan.read_only:
                    raise ProfileError("read_only")
                with _profile_transaction(plan, preferences, decision, create=True):
                    decision_result = notice.complete_notice_decision(
                        plan.directory / "notice-acceptance.json", True, True,
                    )
                    if not decision_result.persistence_succeeded:
                        raise ProfileError("storage_unavailable")
            self._accepted = not remember
            self._session_notice = _notice_marker(preferences, decision) if not remember else None
            self._language = lang
            self._plan = None
            snapshot = _snapshot()
            result = self._publish_view(*snapshot)
            # A notice decision may change here, but a replaced preference file or plan
            # must not authorize a language-only save based on the earlier choice.
            if (snapshot[0] != plan or getattr(snapshot[1], "preference_item", None)
                    != getattr(preferences, "preference_item", None)):
                self._language_blocked = True
            return result
        if op not in ("profile_forget", "profile_updates", "profile_preferences"):
            raise ProfileError("invalid_operation")
        if op == "profile_forget":
            _params(params, ("confirmed",))
            _confirmed(params["confirmed"])
        elif op == "profile_updates":
            _params(params, ("enabled",))
            _boolean(params["enabled"])
        else:
            language_only = type(params) is dict and "language_only" in params
            _params(params, ("remember", "lang", "language_only") if language_only else ("remember", "lang"))
            _boolean(params["remember"])
            _language(params["lang"])
            if language_only and (params["language_only"] is not True or params["remember"] is not True):
                raise ProfileError("invalid_params")

        plan, preferences, decision = _snapshot()
        if plan.items:
            raise ProfileError("reset_required")
        if not self._view(plan, preferences, decision)["accepted"]:
            raise ProfileError("consent_required")
        if op == "profile_forget":
            if plan.read_only:
                if decision is not None:
                    raise ProfileError("read_only")
            else:
                with _profile_transaction(plan, preferences, decision, create=decision is not None):
                    if decision is not None and notice.invalidate_notice_decision(
                        plan.directory / "notice-acceptance.json"
                    ) is not True:
                        raise ProfileError("storage_unavailable")
            self._accepted = False
            self._session_notice = None
            self._language = None
            return self._publish_view(*_snapshot())
        if plan.read_only:
            raise ProfileError("read_only")
        if op == "profile_updates" and params["enabled"]:
            # A grant must still refer to the state shown before confirmation.
            if self._authority != _state_stamp(plan, preferences, decision):
                raise ProfileError("consent_changed")
        if op == "profile_updates":
            enabled = params["enabled"]
            # Persist withdrawals even when already disabled, so a pending grant cannot win.
            with _profile_transaction(
                    plan, preferences, decision, create=True, grant_updates=enabled) as (latest, _):
                saved_language = latest.get("display_language")
                language = (_LANGUAGES.index(saved_language) if saved_language in _LANGUAGES
                            else (None if latest.get("storage_consent") is True
                                  else self._view(plan, latest, decision)["lang"]))
                _save_preferences(
                    latest, remember=latest.get("storage_consent") is True,
                    language=language, updates=enabled,
                )
        elif language_only:
            # OpenAI-Codex_ConsentLanguageAI: A language change cannot grant or restore storage consent.
            stamp = _state_stamp(plan, preferences, decision)
            if (self._language_blocked or self._authority is None or self._authority != stamp
                    or preferences.get("storage_consent") is not True):
                raise ProfileError("consent_changed")
            with _profile_transaction(plan, preferences, decision, expected_stamp=stamp) as (latest, _):
                if latest.get("storage_consent") is not True:
                    raise ProfileError("consent_changed")
                _save_preferences(latest, remember=True, language=params["lang"],
                                  updates=latest.get("update_check_permission"))
            self._language = params["lang"]
        else:
            remember, language = params["remember"], params["lang"]
            write = remember or preferences.get("storage_consent") is True
            with _profile_transaction(plan, preferences, decision, create=write) as (latest, _):
                # A session-only language choice never creates a preference file.
                if write:
                    _save_preferences(
                        latest, remember=remember, language=language,
                        updates=latest.get("update_check_permission"),
                    )
            self._language = language
        return self._publish_view(*_snapshot())


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result


def _finite(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("non-finite number")
    return number


def _reject_constant(_value):
    raise ValueError("non-finite number")


def _decode(payload):
    return json.loads(
        payload.decode("utf-8", errors="strict"), object_pairs_hook=_unique,
        parse_float=_finite, parse_constant=_reject_constant,
    )


def serve_native_profile(input_stream=None, output_stream=None):
    """Serve binary UTF-8 JSON lines until EOF or stop. The engine owns this loop."""
    incoming = sys.stdin.buffer if input_stream is None else input_stream
    outgoing = sys.stdout.buffer if output_stream is None else output_stream
    profile = NativeProfile()
    try:
        while True:
            line = incoming.readline(_REQUEST_LIMIT + 2)
            if not line:
                break
            if not line.endswith(b"\n") or len(line) - 1 > _REQUEST_LIMIT:
                break
            try:
                request = _decode(line[:-1])
            except (ValueError, UnicodeError, RecursionError):
                break
            if type(request) is not dict:
                break
            identity = request.get("id")
            if type(identity) is not int or not 0 < identity <= 0xFFFFFFFFFFFFFFFF:
                break
            stop = False
            try:
                if set(request) != {"id", "op", "params"}:
                    raise ProfileError("invalid_request")
                op = request["op"]
                if type(op) is not str or not 0 < len(op) <= 64 or not all(
                    char in "abcdefghijklmnopqrstuvwxyz_" for char in op
                ):
                    raise ProfileError("invalid_operation")
                result = profile.handle(op, request["params"])
                stop = op == "stop"
                response = {"id": identity, "ok": True, "result": result}
            except ProfileError as error:
                response = {"id": identity, "ok": False, "error": error.code}
            except Exception:
                response = {"id": identity, "ok": False, "error": "internal_error"}
                profile.close()
                stop = True
            encoded = json.dumps(
                response, ensure_ascii=True, allow_nan=False, separators=(",", ":"),
            ).encode("utf-8")
            if len(encoded) > _RESPONSE_LIMIT:
                encoded = json.dumps(
                    {"id": identity, "ok": False, "error": "response_too_large"},
                    separators=(",", ":"),
                ).encode("ascii")
            outgoing.write(encoded + b"\n")
            outgoing.flush()
            if stop:
                break
    finally:
        profile.close()
