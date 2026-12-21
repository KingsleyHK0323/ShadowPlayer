#!/usr/bin/env python3
"""Fetch the pinned Piper voice into this GitHub-hosted job's temporary directory."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import ssl
import stat
import sys
import urllib.error
import urllib.parse
import urllib.request


REPOSITORY = "rhasspy/piper-voices"
REVISION = "bae641dcb5a608cff81ccaf7ff018baaca1a33e1"
MODEL_RELATIVE = "en/en_US/ljspeech/high/en_US-ljspeech-high.onnx"
CONFIG_RELATIVE = f"{MODEL_RELATIVE}.json"
MODEL_SIZE = 114_199_011
MODEL_SHA256 = "5d4f08ba6a2a48c44592eed3ce56bf85e9de3dd4e20df90541ae68a8310c029a"
CONFIG_SIZE = 4_970


class FetchError(Exception):
    """A fixed-message failure that does not expose runner paths or response bodies."""


def require_hosted_scope() -> Path:
    expected = {
        "GITHUB_ACTIONS": "true",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer",
        "GITHUB_REF": "refs/heads/Website",
        "RUNNER_OS": "Linux",
    }
    if any(os.environ.get(name) != value for name, value in expected.items()):
        raise FetchError("hosted-scope")
    runner_temp_value = os.environ.get("RUNNER_TEMP", "")
    if not runner_temp_value or not Path(runner_temp_value).is_absolute():
        raise FetchError("runner-temp")
    runner_temp_input = Path(runner_temp_value)
    try:
        runner_temp_mode = runner_temp_input.lstat().st_mode
    except OSError as exc:
        raise FetchError("runner-temp") from exc
    if not stat.S_ISDIR(runner_temp_mode):
        raise FetchError("runner-temp")
    runner_temp = runner_temp_input.resolve(strict=True)
    destination_root = runner_temp / "piper"
    if destination_root.exists() or destination_root.is_symlink():
        raise FetchError("destination-exists")
    return destination_root


def sha256_file(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            size += len(block)
            digest.update(block)
    return size, digest.hexdigest()


def read_config_oid() -> str:
    query = urllib.parse.urlencode({"recursive": "false", "expand": "true"})
    url = (
        f"https://huggingface.co/api/models/{REPOSITORY}/tree/{REVISION}/"
        f"en/en_US/ljspeech/high?{query}"
    )
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "ShadowPlayer-film-build/1"})
    try:
        with urllib.request.urlopen(request, timeout=30, context=ssl.create_default_context()) as response:
            payload = response.read(256 * 1024 + 1)
    except (OSError, urllib.error.URLError, TimeoutError) as exc:
        raise FetchError("metadata-unavailable") from exc
    if len(payload) > 256 * 1024:
        raise FetchError("metadata-size")
    try:
        entries = json.loads(payload)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FetchError("metadata-invalid") from exc
    if not isinstance(entries, list):
        raise FetchError("metadata-invalid")
    matches = [entry for entry in entries if isinstance(entry, dict) and entry.get("path") == CONFIG_RELATIVE]
    if len(matches) != 1:
        raise FetchError("config-entry")
    oid = matches[0].get("oid")
    size = matches[0].get("size")
    if not isinstance(oid, str) or not re.fullmatch(r"[0-9a-f]{40}", oid) or size != CONFIG_SIZE:
        raise FetchError("config-entry")
    return oid


def git_blob_oid(path: Path) -> str:
    digest = hashlib.sha1()
    size = path.stat().st_size
    digest.update(f"blob {size}\0".encode("ascii"))
    with path.open("rb") as stream:
        while True:
            block = stream.read(1024 * 1024)
            if not block:
                break
            digest.update(block)
    return digest.hexdigest()


def download(url: str, destination: Path, maximum_size: int) -> None:
    partial = destination.with_name(f".{destination.name}.partial")
    request = urllib.request.Request(url, headers={"User-Agent": "ShadowPlayer-film-build/1"})
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=120, context=ssl.create_default_context()) as response:
                if response.status != 200:
                    raise FetchError("download-status")
                size = 0
                with partial.open("xb") as output:
                    while True:
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        size += len(block)
                        if size > maximum_size:
                            raise FetchError("download-size")
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
            if size != maximum_size:
                raise FetchError("download-size")
            os.replace(partial, destination)
            return
        except FetchError:
            try:
                partial.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        except (OSError, urllib.error.URLError, TimeoutError) as exc:
            last_error = exc
            try:
                partial.unlink(missing_ok=True)
            except OSError as cleanup_error:
                raise FetchError("partial-cleanup") from cleanup_error
            if attempt == 1:
                break
    raise FetchError("download-unavailable") from last_error


def main() -> int:
    try:
        if len(sys.argv) != 1:
            raise FetchError("arguments")
        destination_root = require_hosted_scope()
        destination_root.mkdir(mode=0o700)
        voice_root = destination_root / Path(MODEL_RELATIVE).parent
        voice_root.mkdir(parents=True, mode=0o700)
        model_path = voice_root / Path(MODEL_RELATIVE).name
        config_path = voice_root / Path(CONFIG_RELATIVE).name
        base = f"https://huggingface.co/{REPOSITORY}/resolve/{REVISION}/"
        config_oid = read_config_oid()
        download(base + MODEL_RELATIVE, model_path, MODEL_SIZE)
        size, digest = sha256_file(model_path)
        if size != MODEL_SIZE or digest != MODEL_SHA256:
            raise FetchError("model-digest")
        download(base + CONFIG_RELATIVE, config_path, CONFIG_SIZE)
        if git_blob_oid(config_path) != config_oid:
            raise FetchError("config-blob")
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise FetchError("config-invalid") from exc
        language = config.get("language") if isinstance(config, dict) else None
        if not isinstance(language, dict) or language.get("code") != "en_US":
            raise FetchError("config-language")

        github_env = os.environ.get("GITHUB_ENV", "")
        if not github_env or not Path(github_env).is_absolute():
            raise FetchError("github-env")
        with Path(github_env).open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(f"PIPER_MODEL={model_path}\n")
        print(f"PINNED_VOICE_OK model_bytes={MODEL_SIZE} model_sha256={MODEL_SHA256} config_bytes={CONFIG_SIZE} config_git_blob={config_oid}")
        return 0
    except FetchError as exc:
        print(f"pinned voice fetch failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

# OpenAI-Codex
