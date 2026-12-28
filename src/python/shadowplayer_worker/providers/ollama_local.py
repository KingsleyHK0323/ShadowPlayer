"""Bounded checks for installed Ollama local models. OpenAI-Codex."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import http.client
import ipaddress
import json
import math
import re
from urllib.parse import urlsplit

from shadowplayer_worker import providers as _providers


MAX_METADATA_BYTES = 256 * 1024
MAX_SHOW_BYTES = 4 * 1024 * 1024
MAX_MODEL_COUNT = 512
MAX_JSON_DEPTH = 24
MAX_TIMEOUT_SECONDS = 3.0
_MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}\Z")
_SHA256 = re.compile(r"[0-9a-fA-F]{64}\Z")
_REMOTE_MARKERS = frozenset({"remote_model", "remote_host"})
_CAPABILITY_ID = re.compile(r"[a-z][a-z0-9_-]{0,31}\Z")


class OllamaLocalErrorCode(str, Enum):
    """Stable, non-sensitive local metadata check outcomes."""

    ENDPOINT_INVALID = "endpoint_invalid"
    REQUEST_INVALID = "request_invalid"
    METADATA_TIMEOUT = "metadata_timeout"
    METADATA_UNAVAILABLE = "metadata_unavailable"
    METADATA_INVALID = "metadata_invalid"
    MODEL_REJECTED = "model_rejected"
    STATE_EXPIRED = "state_expired"
    CHECK_UNKNOWN = "check_unknown"


class OllamaLocalDiagnosticReason(str, Enum):
    """Stable, non-sensitive details for local metadata checks."""

    CONNECTION_FAILED = "connection_failed"
    TIMED_OUT = "timed_out"
    HTTP_REJECTED = "http_rejected"
    RESPONSE_INVALID = "response_invalid"
    MODEL_NOT_UNIQUELY_VERIFIED = "model_not_uniquely_verified"
    MODEL_NOT_FOUND = "model_not_found"
    MODEL_MATCH_AMBIGUOUS = "model_match_ambiguous"
    MODEL_IDENTITY_CHANGED = "model_identity_changed"
    LOCALITY_UNVERIFIED = "locality_unverified"
    REQUIRED_CAPABILITY_MISSING = "required_capability_missing"
    CHECK_UNKNOWN = "check_unknown"


_OLLAMA_LOCAL_DIAGNOSTIC_MESSAGES = {
    OllamaLocalDiagnosticReason.CONNECTION_FAILED:
        "The local connection failed during model verification. No chat request was sent.",
    OllamaLocalDiagnosticReason.TIMED_OUT:
        "The local metadata check timed out. No chat request was sent.",
    OllamaLocalDiagnosticReason.HTTP_REJECTED:
        "The local endpoint returned a non-success HTTP status during model verification. No chat request was sent.",
    OllamaLocalDiagnosticReason.RESPONSE_INVALID:
        "The local endpoint returned invalid or unsupported model metadata, or exceeded a response limit. "
        "No chat request was sent.",
    OllamaLocalDiagnosticReason.MODEL_NOT_UNIQUELY_VERIFIED:
        "No unique verified matching model was found in the installed model list. No chat request was sent.",
    OllamaLocalDiagnosticReason.MODEL_NOT_FOUND:
        "The selected model was not found in the local model list. Refresh the list and check the model name and tag. "
        "No chat request was sent.",
    OllamaLocalDiagnosticReason.MODEL_MATCH_AMBIGUOUS:
        "More than one model entry matched the local selection. Refresh the local model list and choose a unique name with its tag. "
        "No chat request was sent.",
    OllamaLocalDiagnosticReason.MODEL_IDENTITY_CHANGED:
        "The selected model identity changed after verification. Select it again before sending. No chat request was sent.",
    OllamaLocalDiagnosticReason.LOCALITY_UNVERIFIED:
        "The selected model could not be verified as local. No chat request was sent.",
    OllamaLocalDiagnosticReason.REQUIRED_CAPABILITY_MISSING:
        "The selected local model does not support a required capability for this request. No chat request was sent.",
    OllamaLocalDiagnosticReason.CHECK_UNKNOWN:
        "The local model check failed without a safe classification. No chat request was sent.",
}


def ollama_local_diagnostic_message(reason: OllamaLocalDiagnosticReason) -> str:
    """Return the fixed message for a trusted local metadata reason."""
    if type(reason) is not OllamaLocalDiagnosticReason:
        reason = OllamaLocalDiagnosticReason.CHECK_UNKNOWN
    return _OLLAMA_LOCAL_DIAGNOSTIC_MESSAGES[reason]



class OllamaLocalError(ValueError):
    """A fixed, safe message for a local model check failure."""

    def __init__(
        self, message: str, *, code=OllamaLocalErrorCode.CHECK_UNKNOWN,
        diagnostic_reason: OllamaLocalDiagnosticReason | None = None,
    ):
        if type(code) is not OllamaLocalErrorCode:
            code = OllamaLocalErrorCode.CHECK_UNKNOWN
        if (diagnostic_reason is not None
                and type(diagnostic_reason) is not OllamaLocalDiagnosticReason):
            diagnostic_reason = OllamaLocalDiagnosticReason.CHECK_UNKNOWN
        self.code = code
        self.diagnostic_reason = diagnostic_reason
        safe_message = (
            ollama_local_diagnostic_message(diagnostic_reason)
            if diagnostic_reason is not None else message
        )
        super().__init__(safe_message)


@dataclass(frozen=True)
class LocalModelIdentity:
    name: str
    digest: str = field(repr=False)
    size: int


@dataclass(frozen=True)
class LocalModelList:
    models: tuple[LocalModelIdentity, ...]
    omitted_count: int
    # OpenAI-Codex_SourceCode03: keep bounded collision evidence out of the displayed list.
    _ambiguous_names: frozenset[str] = field(default_factory=frozenset, repr=False, compare=False)


@dataclass(frozen=True)
class VerifiedLocalModel:
    identity: LocalModelIdentity = field(repr=False)
    capabilities: tuple[str, ...] = field(repr=False)
    modality: str = field(repr=False)
    endpoint: str = field(repr=False)


@dataclass(frozen=True)
class _Endpoint:
    host: str
    port: int
    chat_path: str
    api_prefix: str


def _endpoint(endpoint: str) -> _Endpoint:
    if (type(endpoint) is not str or not endpoint or len(endpoint) > 2048
            or endpoint != endpoint.strip()
            or any(ord(character) < 0x21 or ord(character) > 0x7E for character in endpoint)):
        raise OllamaLocalError("The local model endpoint could not be verified.", code=OllamaLocalErrorCode.ENDPOINT_INVALID)
    try:
        parsed = urlsplit(endpoint)
        host = parsed.hostname
        explicit_port = parsed.port
        port = 80 if explicit_port is None else explicit_port
        address = ipaddress.ip_address(host) if host else None
    except (ValueError, TypeError):
        raise OllamaLocalError("The local model endpoint could not be verified.", code=OllamaLocalErrorCode.ENDPOINT_INVALID) from None
    if (parsed.scheme != "http" or address is None or not address.is_loopback
            or address.version not in (4, 6) or "%" in parsed.netloc
            or "@" in parsed.netloc or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or parsed.netloc.endswith(":")):
        raise OllamaLocalError("The local model endpoint could not be verified.", code=OllamaLocalErrorCode.ENDPOINT_INVALID)
    path = parsed.path
    if (not path.startswith("/") or len(path) > 512 or "%" in path or "\\" in path
            or any(ord(character) < 0x21 or ord(character) > 0x7E for character in path)):
        raise OllamaLocalError("The local model endpoint could not be verified.", code=OllamaLocalErrorCode.ENDPOINT_INVALID)
    parts = path.split("/")
    if (parts[0] != "" or any(not part or part in (".", "..") for part in parts[1:])
            or parts[-2:] != ["api", "chat"] or not 1 <= port <= 65535):
        raise OllamaLocalError("The local model endpoint could not be verified.", code=OllamaLocalErrorCode.ENDPOINT_INVALID)
    api_prefix = "/".join(parts[1:-2])
    return _Endpoint(str(address), port, path, api_prefix)


def validate_local_endpoint(endpoint: str) -> None:
    """Apply the same endpoint rules before saving and before metadata access."""
    _endpoint(endpoint)


def _request_url(endpoint: _Endpoint, suffix: str) -> str:
    host = f"[{endpoint.host}]" if ":" in endpoint.host else endpoint.host
    prefix = f"/{endpoint.api_prefix}" if endpoint.api_prefix else ""
    return f"http://{host}:{endpoint.port}{prefix}/api/{suffix}"


def _reject_constant(_value):
    raise ValueError("non-finite JSON number")


def _parse_integer(value: str) -> int:
    if len(value.lstrip("-")) > 20:
        raise ValueError("oversized JSON integer")
    return int(value)


def _parse_float(value: str) -> float:
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("non-finite JSON number")
    return parsed


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON member")
        result[key] = value
    return result


def _check_json_depth(text: str) -> None:
    depth = 0
    in_string = False
    escaped = False
    for character in text:
        if in_string:
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character in "[{":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ValueError("JSON nesting limit exceeded")
        elif character in "]}":
            depth -= 1


def _decode_json(raw: bytes, limit: int):
    if type(raw) is not bytes or not raw or len(raw) > limit:
        raise OllamaLocalError(
            "The local model check returned an unusable response.",
            code=OllamaLocalErrorCode.METADATA_INVALID,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    try:
        text = raw.decode("utf-8")
        _check_json_depth(text)
        return json.loads(
            text, object_pairs_hook=_unique_object,
            parse_constant=_reject_constant, parse_int=_parse_integer,
            parse_float=_parse_float,
        )
    except (UnicodeError, ValueError, RecursionError, json.JSONDecodeError):
        raise OllamaLocalError(
            "The local model check returned an unusable response.",
            code=OllamaLocalErrorCode.METADATA_INVALID,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        ) from None


def _metadata_transport_error(error: OSError | http.client.HTTPException) -> OllamaLocalError:
    # OpenAI-Codex_SourceCode05: RemoteDisconnected is also a BadStatusLine.
    if isinstance(error, TimeoutError):
        return OllamaLocalError(
            "The local model check timed out.",
            code=OllamaLocalErrorCode.METADATA_TIMEOUT,
            diagnostic_reason=OllamaLocalDiagnosticReason.TIMED_OUT,
        )
    if not isinstance(error, http.client.RemoteDisconnected) and isinstance(
        error, (http.client.BadStatusLine, http.client.IncompleteRead,
                http.client.LineTooLong, http.client.UnknownProtocol),
    ):
        return OllamaLocalError(
            "The local model check returned an unusable response.",
            code=OllamaLocalErrorCode.METADATA_INVALID,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    return OllamaLocalError(
        "The local model check could not be completed.",
        code=OllamaLocalErrorCode.METADATA_UNAVAILABLE,
        diagnostic_reason=OllamaLocalDiagnosticReason.CONNECTION_FAILED,
    )



def _http_json_transport(url: str, body: bytes | None, timeout: float, response_limit: int) -> bytes:
    # OpenAI-Codex_SourceCode02: The default metadata transport must never query a disabled provider.
    if _providers.AI_ASSIST_AVAILABLE is not True:
        raise OllamaLocalError("AI assist is not available.", code=OllamaLocalErrorCode.REQUEST_INVALID)
    try:
        parsed = urlsplit(url)
        address = ipaddress.ip_address(parsed.hostname or "")
        port = parsed.port
        if (parsed.scheme != "http" or not address.is_loopback or parsed.username is not None
                or parsed.password is not None or parsed.query or parsed.fragment or port is None
                or timeout != MAX_TIMEOUT_SECONDS or not 0 < response_limit <= MAX_SHOW_BYTES):
            raise ValueError
        target = parsed.path
        if not target.startswith("/" ) or "?" in target or "#" in target:
            raise ValueError
        connection = http.client.HTTPConnection(str(address), port, timeout=timeout)
    except (ValueError, TypeError):
        raise OllamaLocalError("The local model endpoint could not be verified.", code=OllamaLocalErrorCode.ENDPOINT_INVALID) from None
    headers = {"Accept": "application/json"}
    if body is not None:
        if type(body) is not bytes or len(body) > 1024:
            connection.close()
            raise OllamaLocalError("The local model check could not be prepared.", code=OllamaLocalErrorCode.REQUEST_INVALID)
        headers["Content-Type"] = "application/json"
    try:
        connection.request("GET" if body is None else "POST", target, body=body, headers=headers)
        response = connection.getresponse()
        # OpenAI-Codex_SourceCode01: classify HTTP refusal before reading its body.
        if response.status != 200:
            raise OllamaLocalError(
                "The local model check could not be completed.",
                code=OllamaLocalErrorCode.METADATA_UNAVAILABLE,
                diagnostic_reason=OllamaLocalDiagnosticReason.HTTP_REJECTED,
            )
        content_type = response.getheader("Content-Type", "").split(";", 1)[0].strip().casefold()
        if content_type == "application/json":
            # A sized read can return early at EOF without raising IncompleteRead.
            expected_length = getattr(response, "length", None)
            raw = response.read(response_limit + 1)
            if (len(raw) <= response_limit
                    and (type(expected_length) is not int or len(raw) == expected_length)):
                return raw
        raise OllamaLocalError(
            "The local model check returned an unusable response.",
            code=OllamaLocalErrorCode.METADATA_INVALID,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    except OllamaLocalError:
        raise
    except (OSError, http.client.HTTPException) as error:
        raise _metadata_transport_error(error) from None
    finally:
        connection.close()


def _exchange(transport, url: str, body: bytes | None, response_limit: int) -> bytes:
    try:
        raw = transport(url, body, MAX_TIMEOUT_SECONDS, response_limit)
    except OllamaLocalError:
        raise
    except (OSError, http.client.HTTPException) as error:
        raise _metadata_transport_error(error) from None
    except Exception:
        raise OllamaLocalError(
            "The local model check could not be completed.",
            code=OllamaLocalErrorCode.CHECK_UNKNOWN,
            diagnostic_reason=OllamaLocalDiagnosticReason.CHECK_UNKNOWN,
        ) from None
    if type(raw) is not bytes or len(raw) > response_limit:
        raise OllamaLocalError(
            "The local model check returned an unusable response.",
            code=OllamaLocalErrorCode.METADATA_INVALID,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    return raw


def _contains_remote_marker(value) -> bool:
    if isinstance(value, dict):
        for key, child in value.items():
            normalized = key.casefold().replace("-", "_") if isinstance(key, str) else ""
            if normalized in _REMOTE_MARKERS or _contains_remote_marker(child):
                return True
    elif isinstance(value, list):
        return any(_contains_remote_marker(child) for child in value)
    return False


def has_cloud_model_marker(name: str, *, include_bare_alias: bool = True) -> bool:
    """Identify explicit cloud markers and, for requests, the bare cloud alias."""
    if not isinstance(name, str):
        return False
    folded = name.strip().casefold()
    model, _, tag = folded.rsplit("/", 1)[-1].partition(":")
    return (
        (include_bare_alias and folded == "cloud")
        or folded == "cloud:latest"
        or folded.endswith((":cloud", "-cloud"))
        or (tag == "latest" and model.endswith("-cloud"))
    )


def _valid_model_reference(name: str) -> bool:
    """Check Ollama name components without treating a registry port as a tag."""
    if type(name) is not str or not _MODEL_ID.fullmatch(name):
        return False
    parts = name.split("/")
    if not 1 <= len(parts) <= 3:
        return False
    if len(parts) == 3:
        host, separator, port = parts[0].partition(":")
        if (not re.fullmatch(r"[A-Za-z0-9_](?:[A-Za-z0-9_-]*[A-Za-z0-9_])?(?:\.[A-Za-z0-9_](?:[A-Za-z0-9_-]*[A-Za-z0-9_])?)*", host)
                or (separator and (not re.fullmatch(r"[0-9]{1,5}", port)
                                   or not 1 <= int(port) <= 65535))):
            return False
    if len(parts) >= 2 and not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]{0,79}", parts[-2]):
        return False
    model, separator, tag = parts[-1].partition(":")
    component = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}"
    return bool(re.fullmatch(component, model)
                and (not separator or re.fullmatch(component, tag)))


def is_local_model_reference(name: str) -> bool:
    """Apply the same bounded name and cloud exclusions used by discovery."""
    return _valid_model_reference(name) and not has_cloud_model_marker(name)


def _model_identity(row) -> LocalModelIdentity:
    if not isinstance(row, dict) or _contains_remote_marker(row):
        raise ValueError("model row is not a verified local entry")
    name = row.get("name")
    model = row.get("model")
    digest = row.get("digest")
    size = row.get("size")
    if (not is_local_model_reference(name)
            or model != name or type(model) is not str or not _SHA256.fullmatch(digest or "")
            or type(size) is not int or not 1 <= size <= (1 << 63) - 1):
        raise ValueError("model row is not a verified local entry")
    details = row.get("details", {})
    if details is not None and not isinstance(details, dict):
        raise ValueError("model details are ambiguous")
    return LocalModelIdentity(name, digest.casefold(), size)


def _parse_tags(raw: bytes) -> LocalModelList:
    payload = _decode_json(raw, MAX_METADATA_BYTES)
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise OllamaLocalError(
            "The installed model list could not be verified.",
            code=OllamaLocalErrorCode.METADATA_INVALID,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    rows = payload["models"]
    if len(rows) > MAX_MODEL_COUNT:
        raise OllamaLocalError(
            "The installed model list exceeds the supported limit.",
            code=OllamaLocalErrorCode.METADATA_INVALID,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    candidates = {}
    omitted = 0
    for row in rows:
        row_name = row.get("name") if isinstance(row, dict) else None
        valid_name = type(row_name) is str and _MODEL_ID.fullmatch(row_name) is not None
        if valid_name:
            candidates.setdefault(row_name, []).append(False)
        try:
            identity = _model_identity(row)
        except (TypeError, ValueError, AttributeError):
            omitted += 1
            continue
        candidates[identity.name][-1] = identity
    by_casefold = {}
    for name, occurrences in candidates.items():
        by_casefold.setdefault(name.casefold(), []).append(occurrences)
    verified = []
    ambiguous_names = set()
    for folded_name, groups in by_casefold.items():
        if (len(groups) == 1 and len(groups[0]) == 1
                and isinstance(groups[0][0], LocalModelIdentity)):
            verified.append(groups[0][0])
        else:
            if len(groups) > 1 or len(groups[0]) > 1:
                ambiguous_names.add(folded_name)
            omitted += sum(
                isinstance(item, LocalModelIdentity)
                for occurrences in groups for item in occurrences
            )
    return LocalModelList(tuple(verified), omitted, frozenset(ambiguous_names))


def _find_selected_identity(listing: LocalModelList, model: str) -> LocalModelIdentity:
    names = (model,) if ":" in model.rsplit("/", 1)[-1] else (model, model + ":latest")
    candidates = tuple(item for item in listing.models if item.name in names)
    if len(candidates) > 1 or any(name.casefold() in listing._ambiguous_names for name in names):
        reason = OllamaLocalDiagnosticReason.MODEL_MATCH_AMBIGUOUS
    elif candidates:
        return candidates[0]
    elif listing.omitted_count:
        reason = OllamaLocalDiagnosticReason.MODEL_NOT_UNIQUELY_VERIFIED
    else:
        reason = OllamaLocalDiagnosticReason.MODEL_NOT_FOUND
    raise OllamaLocalError(
        "The selected model could not be verified.",
        code=OllamaLocalErrorCode.MODEL_REJECTED,
        diagnostic_reason=reason,
    )


def _parse_show(raw: bytes, model: str, modality: str) -> tuple[str, ...]:
    payload = _decode_json(raw, MAX_SHOW_BYTES)
    if not isinstance(payload, dict):
        raise OllamaLocalError(
            "The selected model capabilities could not be verified.",
            code=OllamaLocalErrorCode.MODEL_REJECTED,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    if _contains_remote_marker(payload):
        raise OllamaLocalError(
            "This model could not be confirmed as local.",
            code=OllamaLocalErrorCode.MODEL_REJECTED,
            diagnostic_reason=OllamaLocalDiagnosticReason.LOCALITY_UNVERIFIED,
        )
    if "model" in payload and (type(payload["model"]) is not str or payload["model"] != model):
        raise OllamaLocalError(
            "The selected model identity changed during verification.",
            code=OllamaLocalErrorCode.MODEL_REJECTED,
            diagnostic_reason=OllamaLocalDiagnosticReason.MODEL_IDENTITY_CHANGED,
        )
    capabilities = payload.get("capabilities")
    if type(capabilities) is not list or not capabilities:
        raise OllamaLocalError(
            "The selected model capabilities could not be verified.",
            code=OllamaLocalErrorCode.MODEL_REJECTED,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    if (any(type(item) is not str or _CAPABILITY_ID.fullmatch(item) is None for item in capabilities)
            or len(set(capabilities)) != len(capabilities)):
        raise OllamaLocalError(
            "The selected model capabilities could not be verified.",
            code=OllamaLocalErrorCode.MODEL_REJECTED,
            diagnostic_reason=OllamaLocalDiagnosticReason.RESPONSE_INVALID,
        )
    allowed = set(capabilities)
    if "completion" not in allowed or (modality == "vision" and "vision" not in allowed):
        raise OllamaLocalError(
            "The selected local model does not support this request mode.",
            code=OllamaLocalErrorCode.MODEL_REJECTED,
            diagnostic_reason=OllamaLocalDiagnosticReason.REQUIRED_CAPABILITY_MISSING,
        )
    return tuple(capabilities)


def _current(callback) -> None:
    if callback is None:
        return
    try:
        current = callback()
    except Exception:
        raise OllamaLocalError(
            "The local model check could not be classified safely.",
            code=OllamaLocalErrorCode.CHECK_UNKNOWN,
        ) from None
    if current is True:
        return
    if current is False:
        raise OllamaLocalError(
            "The local model check became outdated. No model request was sent.",
            code=OllamaLocalErrorCode.STATE_EXPIRED,
        )
    raise OllamaLocalError(
        "The local model check could not be classified safely.",
        code=OllamaLocalErrorCode.CHECK_UNKNOWN,
    )


class OllamaLocalClient:
    """Read bounded metadata from one numeric loopback endpoint without proxies."""

    def __init__(self, transport=None):
        self._transport = _http_json_transport if transport is None else transport

    def list_models(self, endpoint: str, *, is_current=None) -> LocalModelList:
        parsed = _endpoint(endpoint)
        _current(is_current)
        raw = _exchange(
            self._transport, _request_url(parsed, "tags"), None, MAX_METADATA_BYTES,
        )
        _current(is_current)
        return _parse_tags(raw)

    def verify_model(
        self, endpoint: str, model: str, modality: str, *,
        expected_identity: LocalModelIdentity | None = None, is_current=None,
    ) -> VerifiedLocalModel:
        if not is_local_model_reference(model) or modality not in ("text", "vision"):
            raise OllamaLocalError("The selected model could not be verified as a local model.", code=OllamaLocalErrorCode.REQUEST_INVALID)
        parsed = _endpoint(endpoint)
        listing = self.list_models(endpoint, is_current=is_current)
        identity = _find_selected_identity(listing, model)
        if expected_identity is not None and identity != expected_identity:
            raise OllamaLocalError(
                "The selected local model changed. List and confirm it again.",
                code=OllamaLocalErrorCode.MODEL_REJECTED,
                diagnostic_reason=OllamaLocalDiagnosticReason.MODEL_IDENTITY_CHANGED,
            )
        _current(is_current)
        body = json.dumps({"model": identity.name}, separators=(",", ":")).encode("utf-8")
        raw = _exchange(
            self._transport, _request_url(parsed, "show"), body, MAX_SHOW_BYTES,
        )
        _current(is_current)
        capabilities = _parse_show(raw, identity.name, modality)
        _current(is_current)
        return VerifiedLocalModel(identity, capabilities, modality, endpoint)


__all__ = (
    "MAX_METADATA_BYTES", "MAX_SHOW_BYTES", "MAX_TIMEOUT_SECONDS", "MAX_MODEL_COUNT",
    "LocalModelIdentity", "LocalModelList", "OllamaLocalClient",
    "OllamaLocalDiagnosticReason", "OllamaLocalError", "OllamaLocalErrorCode",
    "VerifiedLocalModel", "has_cloud_model_marker", "is_local_model_reference",
    "ollama_local_diagnostic_message", "validate_local_endpoint",
)

# OpenAI-Codex_Source_Code_04
# Signature: OpenAI-Codex_AppReady49_SC01
# Signature: OpenAI-Codex_SourceCode03
