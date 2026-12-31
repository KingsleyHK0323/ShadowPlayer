"""Build bounded, verified release metadata for the ShadowPlayer Pages site."""

# Modified by: OpenAI-Codex_GitHubREPOManager01

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.sax.saxutils import escape


OWNER = "KingsleyHK0323"
REPOSITORY = "ShadowPlayer"
API_ROOT = f"https://api.github.com/repos/{OWNER}/{REPOSITORY}"
REPOSITORY_URL = f"https://github.com/{OWNER}/{REPOSITORY}"
RELEASES_URL = f"{REPOSITORY_URL}/releases"
WEBSITE_URL = "https://kingsleyhk0323.github.io/ShadowPlayer/"
MODIFIED_BY = "OpenAI-Codex_release_data45"
SCHEMA_VERSION = 1
API_MAX_BYTES = 4 * 1024 * 1024
CHECKSUM_MAX_BYTES = 64 * 1024
HTTP_TIMEOUT_SECONDS = 12
API_PATH_LATEST = "/releases/latest"
API_PATH_LIST = "/releases?per_page=100"
SNAPSHOT_110_TAG = "Snapshot-v1.1.0"
SNAPSHOT_110_DISPLAY_TITLE = "Snapshot Version 1.1.0"

# OpenAI-Codex_SourceCode03: Pin the complete Linux asset group for this release only.
SNAPSHOT_110_LINUX_RELEASE = {
    "id": 501109956,
    "tag": SNAPSHOT_110_TAG,
    "version": "1.1.0",
    "channel": "snapshot",
    "linuxAssets": (
        {"kind": "deb", "name": "ShadowPlayer_1.1.0_amd64.deb",
         "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/ShadowPlayer_1.1.0_amd64.deb",
         "sha256": "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf", "size": 36046960},
        {"kind": "tar", "name": "ShadowPlayer_1.1.0_linux-x86_64.tar.gz",
         "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/ShadowPlayer_1.1.0_linux-x86_64.tar.gz",
         "sha256": "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f", "size": 49760598},
        {"kind": "linuxChecksums", "name": "SHA256SUMS-linux-x86_64.txt",
         "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.0/SHA256SUMS-linux-x86_64.txt",
         "sha256": "017cbfb51c13a50acf4f4deed056fcb35697ffa6fab61141154778b2646b8dc3", "size": 200},
    ),
}

# OpenAI-Codex_SourceCode03: Pin the published Windows and Linux asset groups.
SNAPSHOT_111_TAG = "Snapshot-v1.1.1"
SNAPSHOT_111_DISPLAY_TITLE = "Snapshot Version 1.1.1"
SNAPSHOT_111_RELEASE = {
    "id": 504926432,
    "tag": SNAPSHOT_111_TAG,
    "version": "1.1.1",
    "channel": "snapshot",
    "linuxSource": "7c5903dc9f9cbd2a765df3c583ec6f365c2d99bd",
    "windowsSource": "480c014071d300a2af8c08b9b39ba3de62262803",
    "assetIds": {"ShadowPlayer_1.1.1_x64-setup.exe": 976033528, "ShadowPlayer_1.1.1_x64_en-US.msi": 976033540, "SHA256SUMS.txt": 976033536, "ShadowPlayer_1.1.1_amd64.deb": 976033535, "ShadowPlayer_1.1.1_linux-x86_64.tar.gz": 976033542, "SHA256SUMS-linux-x86_64.txt": 976033771},
    "windowsAssets": (
        {"kind": "setup", "name": "ShadowPlayer_1.1.1_x64-setup.exe", "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64-setup.exe", "sha256": "1276600bfd384014e0e83ad11eb8cfbc30d1518cac69b6e185fa7ddaa3c60efb", "size": 145560120},
        {"kind": "msi", "name": "ShadowPlayer_1.1.1_x64_en-US.msi", "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_x64_en-US.msi", "sha256": "1476632b1b7020e06893c8d0d9f0f10ed75026871f2ae251db06ec50cc3a1ec7", "size": 145522688},
        {"kind": "checksums", "name": "SHA256SUMS.txt", "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS.txt", "sha256": "503f0e13acc277d07e0b9b4c8a923e93724c979bf062d4d1747754055c61cef9", "size": 198},
    ),
    "linuxAssets": (
        {"kind": "deb", "name": "ShadowPlayer_1.1.1_amd64.deb", "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_amd64.deb", "sha256": "6a92bd79d5286b31653307b1829102f88f9d4b2dcb7d6a771f5a3ca302468451", "size": 65888130},
        {"kind": "tar", "name": "ShadowPlayer_1.1.1_linux-x86_64.tar.gz", "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/ShadowPlayer_1.1.1_linux-x86_64.tar.gz", "sha256": "9ddfae1b473969205ac9904f3602f6c789f3c1379c6412133044c98075f50c93", "size": 86511512},
        {"kind": "linuxChecksums", "name": "SHA256SUMS-linux-x86_64.txt", "url": "https://github.com/KingsleyHK0323/ShadowPlayer/releases/download/Snapshot-v1.1.1/SHA256SUMS-linux-x86_64.txt", "sha256": "045f14d17c755a6a8d456915a70b400072e4f7ac03fe2118142e052cad3fad3d", "size": 200},
    ),
}

IDENTITIES = {
    "Snapshot-v1.0.1": ("Snapshot v1.0.1", "1.0.1", "snapshot", "ShadowPlayer_1.0.1_x64-setup.exe", "ShadowPlayer_1.0.1_x64_en-US.msi"),
    "v1.0.0": ("ShadowPlayer 1.0.0 testing Version", "1.0.0", "release", "ShadowPlayer_1.0.0_x64-setup.exe", "ShadowPlayer_1.0.0_x64_en-US.msi"),
    "latest": ("Error Version 0.0.1 Public Beta", "0.0.1", "legacy", "ShadowPlayer_0.0.1_win-setup.exe", "ShadowPlayer_0.0.1_win_en-US.msi"),
}


class ReleaseDataError(Exception):
    """Release metadata is incomplete or inconsistent."""


def _positive_int(value: object) -> bool:
    return type(value) is int and value > 0


def _tag(value: object) -> str:
    if not isinstance(value, str) or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", value) is None:
        raise ReleaseDataError("A release tag is missing or unsafe.")
    return value


def _timestamp(value: object) -> tuple[str, dt.datetime]:
    if not isinstance(value, str) or len(value) > 40:
        raise ReleaseDataError("A public release has no valid published_at value.")
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ReleaseDataError("A public release has an invalid published_at value.") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ReleaseDataError("A release timestamp must include a timezone.")
    utc = parsed.astimezone(dt.timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ"), utc


def _identity(tag: str, title: object) -> dict[str, str | None]:
    historical = IDENTITIES.get(tag)
    if historical is not None:
        known_title, version, channel, setup, msi = historical
        if title != known_title:
            raise ReleaseDataError(f"The allowlisted release title does not match tag {tag}.")
        return {"version": version, "channel": channel, "setup": setup, "msi": msi}

    match = re.fullmatch(
        r"(Snapshot-)?v(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,2})\.(0|[1-9][0-9]{0,3})",
        tag,
    )
    if match is None:
        return {"version": None, "channel": "unknown", "setup": None, "msi": None}
    snapshot, major, minor, patch = match.groups()
    version = f"{major}.{minor}.{patch}"
    channel = "snapshot" if snapshot else "release"
    expected_title = f"Snapshot v{version}" if snapshot else f"ShadowPlayer {version}"
    accepted_title = title == expected_title or (
        (tag == SNAPSHOT_110_TAG and title == SNAPSHOT_110_DISPLAY_TITLE)
        or (tag == SNAPSHOT_111_TAG and title == SNAPSHOT_111_DISPLAY_TITLE)
    )
    if not accepted_title:
        raise ReleaseDataError(f"The allowlisted release title does not match tag {tag}.")
    return {
        "version": version,
        "channel": channel,
        "setup": f"ShadowPlayer_{version}_x64-setup.exe",
        "msi": f"ShadowPlayer_{version}_x64_en-US.msi",
    }


def _asset_url(tag: str, name: str) -> str:
    return f"{REPOSITORY_URL}/releases/download/{quote(tag, safe='')}/{quote(name, safe='')}"


def _digest(value: object, context: str) -> str | None:
    if value is None or value == "":
        return None
    if not isinstance(value, str) or re.fullmatch(r"sha256:[0-9a-fA-F]{64}", value) is None:
        raise ReleaseDataError(f"{context} has an unsupported GitHub digest.")
    return value[7:].lower()


def _checksum_url_safe(url: str) -> bool:
    # OpenAI-Codex_SourceCode03: Only this exact additional checksum URL is allowed.
    if url == SNAPSHOT_111_RELEASE["linuxAssets"][2]["url"]:
        return True
    try:
        parsed = urlsplit(url)
        port = parsed.port
    except ValueError:
        return False
    return (
        parsed.scheme == "https"
        and parsed.hostname == "github.com"
        and parsed.username is None
        and parsed.password is None
        and port is None
        and not parsed.query
        and not parsed.fragment
        and re.fullmatch(
            rf"/{OWNER}/{REPOSITORY}/releases/download/[A-Za-z0-9][A-Za-z0-9._-]{{0,99}}/SHA256SUMS\.txt",
            parsed.path,
        ) is not None
    )


def _parse_sums(data: bytes, expected: set[str]) -> dict[str, str]:
    if not isinstance(data, bytes) or not data or len(data) > CHECKSUM_MAX_BYTES:
        raise ReleaseDataError("SHA256SUMS.txt is empty or exceeds its size limit.")
    try:
        text = data.decode("ascii", errors="strict")
    except UnicodeDecodeError:
        raise ReleaseDataError("SHA256SUMS.txt must contain ASCII checksum rows.") from None
    result: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r"([0-9a-fA-F]{64})  ([A-Za-z0-9._-]{1,160})", line)
        if match is None:
            raise ReleaseDataError("SHA256SUMS.txt contains a malformed row.")
        checksum, name = match.groups()
        if name not in expected or name in result:
            raise ReleaseDataError("SHA256SUMS.txt contains an unexpected or duplicate filename.")
        result[name] = checksum.lower()
    if set(result) != expected:
        raise ReleaseDataError("SHA256SUMS.txt does not list both expected installers.")
    return result


def _asset_metadata(raw: object, tag: str, name: str) -> dict[str, object]:
    if not isinstance(raw, dict) or raw.get("name") != name:
        raise ReleaseDataError("An allowlisted release asset record is malformed.")
    if not _positive_int(raw.get("id")) or not _positive_int(raw.get("size")):
        raise ReleaseDataError(f"Release asset {name} has an invalid id or size.")
    url = _asset_url(tag, name)
    if raw.get("browser_download_url") != url:
        raise ReleaseDataError(f"Release asset {name} has an unexpected download URL.")
    return {"name": name, "url": url, "sha256": _digest(raw.get("digest"), name), "size": raw["size"]}

def _build_assets(
    release: dict[str, object],
    identity: dict[str, str | None],
    checksum_get: Callable[[str, int], bytes],
) -> tuple[list[dict[str, object]], bool]:
    tag = _tag(release.get("tag_name"))
    setup = identity["setup"]
    msi = identity["msi"]
    if not isinstance(setup, str) or not isinstance(msi, str):
        return [], False
    kinds = {setup: "setup", msi: "msi", "SHA256SUMS.txt": "checksums"}
    raw_assets = release.get("assets")
    if not isinstance(raw_assets, list) or len(raw_assets) > 50:
        raise ReleaseDataError("The release asset list is missing or exceeds its item limit.")
    found: dict[str, dict[str, object]] = {}
    seen_ids: set[int] = set()
    seen_names: set[str] = set()
    for raw in raw_assets:
        if not isinstance(raw, dict):
            raise ReleaseDataError("A release asset record is malformed.")
        name = raw.get("name")
        if not isinstance(name, str):
            raise ReleaseDataError("A release asset has an invalid filename.")
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,159}", name) is None:
            raise ReleaseDataError("A release asset has an unsafe filename.")
        asset_id = raw.get("id")
        if (type(asset_id) is int and asset_id in seen_ids) or name in seen_names:
            raise ReleaseDataError("A release has duplicate asset IDs or filenames.")
        if type(asset_id) is int:
            seen_ids.add(asset_id)
        seen_names.add(name)
        # OpenAI-Codex_SourceCode03: Validate every asset before comparing the Linux pin.
        metadata = _asset_metadata(raw, tag, name)
        if name not in kinds:
            if name.lower().endswith((".exe", ".msi")):
                raise ReleaseDataError("A release has an unexpected installer filename.")
            continue
        if name in found:
            raise ReleaseDataError("A release has duplicate allowlisted asset filenames.")
        found[name] = metadata

    output: dict[str, dict[str, object]] = {}
    for name in (setup, msi):
        if name in found:
            item = found[name]
            output[name] = {
                "name": item["name"],
                "url": item["url"],
                "sha256": item["sha256"],
                "size": item["size"],
                "kind": kinds[name],
            }

    checksum = found.get("SHA256SUMS.txt")
    checksum_valid = False
    if checksum is not None:
        url = checksum["url"]
        if not isinstance(url, str) or not _checksum_url_safe(url):
            raise ReleaseDataError("The checksum URL is outside the fixed repository release path.")
        data = checksum_get(url, CHECKSUM_MAX_BYTES)
        if not isinstance(data, bytes) or len(data) > CHECKSUM_MAX_BYTES:
            raise ReleaseDataError("The downloaded checksum list exceeds its size limit.")
        if len(data) != checksum["size"]:
            raise ReleaseDataError("The checksum asset size differs from its GitHub metadata.")
        file_digest = hashlib.sha256(data).hexdigest()
        if checksum["sha256"] is not None and checksum["sha256"] != file_digest:
            raise ReleaseDataError("The checksum asset GitHub digest does not match its bytes.")
        rows = _parse_sums(data, {setup, msi})
        for name in (setup, msi):
            item = output.get(name)
            if item is None:
                continue
            if item["sha256"] is not None and item["sha256"] != rows[name]:
                raise ReleaseDataError(f"The GitHub digest and SHA256SUMS.txt disagree for {name}.")
            item["sha256"] = rows[name]
        checksum_valid = (
            setup in output
            and msi in output
            and found[setup]["sha256"] is not None
            and found[msi]["sha256"] is not None
            and checksum["sha256"] is not None
        )
        output["SHA256SUMS.txt"] = {
            "name": checksum["name"],
            "url": checksum["url"],
            "sha256": file_digest,
            "size": checksum["size"],
            "kind": "checksums",
        }

    # A partial installer pair cannot be offered as a complete download.
    # The checksum asset remains validated for historical records.
    # OpenAI-Codex_GitHubREPOManager01
    if setup not in output or msi not in output:
        output.pop(setup, None)
        output.pop(msi, None)
    ordered = [output[name] for name in (setup, msi, "SHA256SUMS.txt") if name in output]
    verified = setup in output and msi in output and checksum_valid
    return ordered, verified


def _release_record(
    raw: object,
    checksum_get: Callable[[str, int], bytes],
) -> tuple[dict[str, object], int]:
    if not isinstance(raw, dict) or not _positive_int(raw.get("id")):
        raise ReleaseDataError("A release record is malformed.")
    tag = _tag(raw.get("tag_name"))
    if type(raw.get("draft")) is not bool or type(raw.get("prerelease")) is not bool:
        raise ReleaseDataError(f"Release {tag} has invalid publication flags.")
    if raw["draft"] or raw["prerelease"]:
        raise ReleaseDataError(f"Release {tag} is not a public stable release.")
    published, _ = _timestamp(raw.get("published_at"))
    identity = _identity(tag, raw.get("name"))
    release_page_url = f"{REPOSITORY_URL}/releases/tag/{quote(tag, safe='')}"
    if raw.get("html_url") != release_page_url:
        raise ReleaseDataError(f"Release {tag} has an unexpected GitHub page URL.")
    assets, verified = _build_assets(raw, identity, checksum_get)
    version = identity["version"]
    url = release_page_url if version is not None else RELEASES_URL
    return {
        "available": True,
        "tag": tag,
        "version": version,
        "channel": identity["channel"],
        "url": url,
        "publishedAt": published,
        "assets": assets,
        "verified": verified,
    }, raw["id"]


def _json_payload(status: int, body: bytes, label: str) -> object:
    if status != 200:
        raise ReleaseDataError(f"GitHub {label} request returned HTTP {status}.")
    if not isinstance(body, bytes) or not body or len(body) > API_MAX_BYTES:
        raise ReleaseDataError(f"GitHub {label} response is empty or exceeds its size limit.")
    try:
        return json.loads(body.decode("utf-8", errors="strict"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ReleaseDataError(f"GitHub {label} response is not valid UTF-8 JSON.") from None


def _release_signature(raw: dict[str, object]) -> str:
    assets = raw.get("assets")
    if not isinstance(assets, list):
        raise ReleaseDataError("A release asset list is missing.")
    asset_ids: set[int] = set()
    asset_names: set[str] = set()
    projected_assets: list[dict[str, object]] = []
    for asset in assets:
        if not isinstance(asset, dict):
            raise ReleaseDataError("A release asset record is malformed.")
        asset_id = asset.get("id")
        asset_name = asset.get("name")
        if type(asset_id) is int:
            if asset_id in asset_ids:
                raise ReleaseDataError("A release has duplicate asset IDs.")
            asset_ids.add(asset_id)
        if isinstance(asset_name, str):
            if asset_name in asset_names:
                raise ReleaseDataError("A release has duplicate asset filenames.")
            asset_names.add(asset_name)
        projected_assets.append({
            "id": asset_id,
            "name": asset_name,
            "size": asset.get("size"),
            "browser_download_url": asset.get("browser_download_url"),
            "digest": asset.get("digest"),
        })

    projected = {
        "id": raw.get("id"),
        "tag_name": raw.get("tag_name"),
        "name": raw.get("name"),
        "html_url": raw.get("html_url"),
        "published_at": raw.get("published_at"),
        "draft": raw.get("draft"),
        "prerelease": raw.get("prerelease"),
        "assets": projected_assets,
    }
    try:
        # Compare complete asset rows independently of API list order.
        # OpenAI-Codex_GitHubREPOManager02
        projected_assets.sort(
            key=lambda asset: json.dumps(asset, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        )
        return json.dumps(projected, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    except (TypeError, ValueError):
        raise ReleaseDataError("Release metadata cannot be compared safely.") from None


def _stable_releases(payload: object) -> list[dict[str, object]]:
    if not isinstance(payload, list) or len(payload) > 100:
        raise ReleaseDataError("The release list is not a bounded array.")
    stable: list[dict[str, object]] = []
    ids: set[int] = set()
    tags: set[str] = set()
    for item in payload:
        if not isinstance(item, dict):
            raise ReleaseDataError("The release list contains a malformed entry.")
        if type(item.get("draft")) is not bool or type(item.get("prerelease")) is not bool:
            raise ReleaseDataError("A release list entry has invalid publication flags.")
        if item["draft"] or item["prerelease"]:
            continue
        release_id = item.get("id")
        tag = _tag(item.get("tag_name"))
        if not _positive_int(release_id) or release_id in ids or tag in tags:
            raise ReleaseDataError("The release list contains duplicate or invalid identities.")
        ids.add(release_id)
        tags.add(tag)
        stable.append(item)
    stable.sort(key=lambda item: _timestamp(item.get("published_at"))[1], reverse=True)
    return stable[:10]


def _empty_latest() -> dict[str, object]:
    return {
        "available": False,
        "tag": None,
        "version": None,
        "channel": "unknown",
        "url": RELEASES_URL,
        "publishedAt": None,
        "assets": [],
        "verified": False,
    }


def _json_bytes(value: object) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, separators=(",", ": ")) + "\n").encode("utf-8")


def _atom_bytes(releases: list[dict[str, object]]) -> bytes:
    updated = releases[0]["publishedAt"] if releases else "1970-01-01T00:00:00Z"
    entries: list[str] = []
    for record in releases:
        channel = record["channel"]
        version = record["version"]
        tag = _tag(record["tag"])
        if channel == "snapshot" and isinstance(version, str):
            if tag == SNAPSHOT_111_TAG and version == "1.1.1":
                title = SNAPSHOT_111_DISPLAY_TITLE
            elif tag == SNAPSHOT_110_TAG and version == "1.1.0":
                title = SNAPSHOT_110_DISPLAY_TITLE
            else:
                title = f"Snapshot v{version}"
        elif channel == "release" and isinstance(version, str):
            title = f"ShadowPlayer {version}"
        elif channel == "legacy":
            title = "Legacy Windows release"
        else:
            title = "Unverified release entry"
        entry_url = f"{REPOSITORY_URL}/releases/tag/{quote(tag, safe='')}"
        url = escape(entry_url, {'"': "&quot;"})
        published = escape(str(record["publishedAt"]))
        entries.extend(
            [
                "  <entry>",
                f"    <id>{url}</id>",
                f"    <title>{escape(title)}</title>",
                f'    <link href="{url}" rel="alternate" />',
                f"    <updated>{published}</updated>",
                "    <summary>Release metadata only.</summary>",
                "  </entry>",
            ]
        )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        f"  <id>{WEBSITE_URL}</id>",
        "  <title>ShadowPlayer releases</title>",
        f"  <updated>{escape(str(updated))}</updated>",
        *entries,
        "</feed>",
        "",
    ]
    return "\n".join(lines).encode("utf-8")


def _snapshot_111_assets(
    latest_raw: dict[str, object], listed_raw: dict[str, object],
    checksum_get: Callable[[str, int], bytes],
) -> list[dict[str, object]]:
    """Require the complete published asset set in both GitHub responses."""
    pin = SNAPSHOT_111_RELEASE
    expected_assets = (*pin["windowsAssets"], *pin["linuxAssets"])
    for raw in (latest_raw, listed_raw):
        if (
            type(raw.get("id")) is not int or raw["id"] != pin["id"]
            or raw.get("tag_name") != pin["tag"] or raw.get("name") != SNAPSHOT_111_DISPLAY_TITLE
            or raw.get("draft") is not False or raw.get("prerelease") is not False
        ):
            raise ReleaseDataError("Snapshot 1.1.1 identity differs from the published release.")
        assets = raw.get("assets")
        if not isinstance(assets, list) or len(assets) != len(expected_assets):
            raise ReleaseDataError("Snapshot 1.1.1 requires the complete asset set.")
        for expected in expected_assets:
            matches = [a for a in assets if isinstance(a, dict) and a.get("name") == expected["name"]]
            if len(matches) != 1:
                raise ReleaseDataError("Snapshot 1.1.1 has missing or duplicate assets.")
            asset = matches[0]
            if (
                type(asset.get("id")) is not int or asset["id"] != pin["assetIds"][expected["name"]]
                or asset.get("state") != "uploaded" or type(asset.get("size")) is not int
                or asset["size"] != expected["size"] or asset.get("browser_download_url") != expected["url"]
                or asset.get("digest") != "sha256:" + expected["sha256"]
            ):
                raise ReleaseDataError("Snapshot 1.1.1 asset metadata differs from the published pin.")
    checksum = pin["linuxAssets"][2]
    data = checksum_get(checksum["url"], CHECKSUM_MAX_BYTES)
    if not isinstance(data, bytes) or len(data) != checksum["size"] or hashlib.sha256(data).hexdigest() != checksum["sha256"]:
        raise ReleaseDataError("Snapshot 1.1.1 Linux checksum bytes differ from the published pin.")
    expected_rows = {a["name"]: a["sha256"] for a in pin["linuxAssets"][:2]}
    if _parse_sums(data, set(expected_rows)) != expected_rows:
        raise ReleaseDataError("Snapshot 1.1.1 Linux checksum rows differ from the published pin.")
    return [dict(asset) for asset in pin["linuxAssets"]]


def _snapshot_linux_assets(
    latest_raw: dict[str, object], listed_raw: dict[str, object],
) -> list[dict[str, object]] | None:
    """Return the pinned group only when both original responses prove every upload."""
    pin = SNAPSHOT_110_LINUX_RELEASE
    for raw in (latest_raw, listed_raw):
        if type(raw.get("id")) is not int or raw["id"] != pin["id"] or raw.get("tag_name") != pin["tag"]:
            return None
        assets = raw.get("assets")
        if not isinstance(assets, list):
            return None
        for expected in pin["linuxAssets"]:
            matches = [asset for asset in assets if isinstance(asset, dict) and asset.get("name") == expected["name"]]
            if len(matches) != 1:
                return None
            asset = matches[0]
            if (
                not _positive_int(asset.get("id"))
                or asset.get("state") != "uploaded"
                or type(asset.get("size")) is not int
                or asset["size"] != expected["size"]
                or asset.get("browser_download_url") != expected["url"]
                or asset.get("digest") != "sha256:" + expected["sha256"]
            ):
                return None
    return [dict(asset) for asset in pin["linuxAssets"]]


def build_documents(
    api_get: Callable[[str], tuple[int, bytes]],
    checksum_get: Callable[[str, int], bytes],
) -> dict[str, bytes]:
    latest_status, latest_body = api_get(API_PATH_LATEST)
    list_status, list_body = api_get(API_PATH_LIST)
    releases_payload = _json_payload(list_status, list_body, "release list")
    stable = _stable_releases(releases_payload)

    if latest_status == 404:
        if stable:
            raise ReleaseDataError("GitHub latest returned 404 while the release list contains stable releases.")
        latest = _empty_latest()
        records: list[dict[str, object]] = []
    elif latest_status != 200:
        raise ReleaseDataError(f"GitHub latest request returned HTTP {latest_status}.")
    else:
        latest_raw = _json_payload(latest_status, latest_body, "latest release")
        if not isinstance(latest_raw, dict):
            raise ReleaseDataError("GitHub latest response is not a release object.")
        if type(latest_raw.get("draft")) is not bool or type(latest_raw.get("prerelease")) is not bool:
            raise ReleaseDataError("GitHub latest response has invalid publication flags.")
        if latest_raw["draft"] or latest_raw["prerelease"]:
            raise ReleaseDataError("GitHub latest did not identify a public stable release.")
        latest_id = latest_raw.get("id")
        latest_tag = _tag(latest_raw.get("tag_name"))
        matches = [item for item in stable if item.get("id") == latest_id and item.get("tag_name") == latest_tag]
        if len(matches) != 1:
            raise ReleaseDataError("GitHub latest is absent or duplicated in the public release list.")
        if _release_signature(matches[0]) != _release_signature(latest_raw):
            raise ReleaseDataError("GitHub latest metadata differs from the public release list.")
        by_id: dict[int, dict[str, object]] = {}
        for raw in stable:
            record, release_id = _release_record(raw, checksum_get)
            by_id[release_id] = record
        if not _positive_int(latest_id) or latest_id not in by_id:
            raise ReleaseDataError("The latest release was not normalized.")
        latest = by_id[latest_id]
        records = [by_id[item["id"]] for item in stable]

    latest_doc = {"schemaVersion": SCHEMA_VERSION, "modifiedBy": MODIFIED_BY, **latest}
    version_doc = dict(latest_doc)
    setup_asset = next((asset for asset in latest["assets"] if asset["kind"] == "setup"), None)
    # version.json is a public download list, not an update command.
    # Verified snapshots remain downloadable for learning preparation; legacy stays closed.
    if latest["verified"] and latest["channel"] in ("release", "snapshot") and setup_asset is not None:
        version_doc["downloadUrl"] = setup_asset["url"]
        version_doc["sha256"] = setup_asset["sha256"]
    else:
        version_doc["downloadUrl"] = None
        version_doc["sha256"] = None
    # OpenAI-Codex_SourceCode03: Keep Linux downloads out of historical and latest records.
    if latest["tag"] == SNAPSHOT_111_TAG:
        if not latest["verified"]:
            raise ReleaseDataError("Snapshot 1.1.1 Windows assets are not verified.")
        version_doc["linuxAssets"] = _snapshot_111_assets(latest_raw, matches[0], checksum_get)
    if latest["verified"] and latest["tag"] == SNAPSHOT_110_TAG and latest["version"] == "1.1.0" and latest["channel"] == "snapshot":
        linux_assets = _snapshot_linux_assets(latest_raw, matches[0])
        if linux_assets is not None:
            version_doc["linuxAssets"] = linux_assets
    releases_doc = {"schemaVersion": SCHEMA_VERSION, "modifiedBy": MODIFIED_BY, "releases": records}
    return {
        "data/latest-release.json": _json_bytes(latest_doc),
        "version.json": _json_bytes(version_doc),
        "data/releases.json": _json_bytes(releases_doc),
        "releases.atom": _atom_bytes(records),
    }

class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


class _ChecksumRedirect(HTTPRedirectHandler):
    allowed_hosts = {
        "github.com",
        "release-assets.githubusercontent.com",
        "objects.githubusercontent.com",
        "github-releases.githubusercontent.com",
    }

    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        if request.has_header("Authorization") or request.has_header("Cookie"):
            raise ReleaseDataError("Credentials are forbidden on checksum downloads.")
        try:
            parsed = urlsplit(new_url)
            port = parsed.port
        except ValueError:
            raise ReleaseDataError("The checksum redirect target is malformed.") from None
        if parsed.scheme != "https" or parsed.hostname not in self.allowed_hosts or port is not None:
            raise ReleaseDataError("The checksum redirect left the fixed GitHub host allowlist.")
        if parsed.username is not None or parsed.password is not None:
            raise ReleaseDataError("The checksum redirect target is malformed.")
        if parsed.hostname == "github.com" and not _checksum_url_safe(new_url):
            raise ReleaseDataError("The checksum redirect left the fixed repository release path.")
        return super().redirect_request(request, file_pointer, code, message, headers, new_url)


class GitHubClient:
    """Fetch fixed GitHub API paths and the fixed repository checksum asset."""

    def __init__(self) -> None:
        self.token = os.environ.get("GH_TOKEN")

    @staticmethod
    def _read_bounded(response, limit: int) -> bytes:
        length = response.headers.get("Content-Length")
        if length is not None:
            try:
                if int(length) > limit:
                    raise ReleaseDataError("A GitHub response exceeds its size limit.")
            except ValueError:
                raise ReleaseDataError("A GitHub response has invalid Content-Length.") from None
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ReleaseDataError("A GitHub response exceeds its size limit.")
        return data

    def api_get(self, path: str) -> tuple[int, bytes]:
        if path not in (API_PATH_LATEST, API_PATH_LIST):
            raise ReleaseDataError("The GitHub API path is not allowlisted.")
        url = API_ROOT + path
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ShadowPlayer-release-data/1",
            "Accept-Encoding": "identity",
        }
        if self.token:
            if any(ord(char) < 33 or ord(char) > 126 for char in self.token):
                raise ReleaseDataError("GH_TOKEN contains unsupported characters.")
            headers["Authorization"] = "Bearer " + self.token
        request = Request(url, headers=headers, method="GET")
        try:
            with build_opener(_NoRedirect()).open(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
                if response.geturl() != url or response.getcode() != 200:
                    raise ReleaseDataError("The GitHub API response did not match the fixed request.")
                return 200, self._read_bounded(response, API_MAX_BYTES)
        except HTTPError as error:
            if error.code == 404:
                return 404, b""
            raise ReleaseDataError(f"GitHub API returned HTTP {error.code}.") from None
        except (OSError, URLError, TimeoutError):
            raise ReleaseDataError("GitHub API request failed or timed out.") from None

    def checksum_get(self, url: str, limit: int) -> bytes:
        if not _checksum_url_safe(url) or limit != CHECKSUM_MAX_BYTES:
            raise ReleaseDataError("The checksum request is not allowlisted.")
        request = Request(
            url,
            headers={
                "Accept": "application/octet-stream",
                "User-Agent": "ShadowPlayer-release-data/1",
                "Accept-Encoding": "identity",
            },
            method="GET",
        )
        try:
            with build_opener(_ChecksumRedirect()).open(request, timeout=HTTP_TIMEOUT_SECONDS) as response:
                if response.getcode() != 200:
                    raise ReleaseDataError("The checksum download returned an unexpected status.")
                return self._read_bounded(response, CHECKSUM_MAX_BYTES)
        except HTTPError as error:
            raise ReleaseDataError(f"Checksum download returned HTTP {error.code}.") from None
        except (OSError, URLError, TimeoutError):
            raise ReleaseDataError("Checksum download failed or timed out.") from None


def _is_reparse(path: Path) -> bool:
    info = os.lstat(path)
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & flag)


def _safe_output_directory(path: Path) -> Path:
    absolute = Path(os.path.abspath(os.fspath(path)))
    for item in reversed((absolute, *absolute.parents)):
        try:
            if _is_reparse(item):
                raise ReleaseDataError("The output path contains a symlink or reparse point.")
        except FileNotFoundError:
            continue
    if not absolute.exists() or not absolute.is_dir():
        raise ReleaseDataError("The output directory must already exist.")
    return absolute


def _preflight_outputs(output_directory: Path) -> Path:
    root = _safe_output_directory(output_directory)
    data_directory = root / "data"
    if os.path.lexists(data_directory) and (_is_reparse(data_directory) or not data_directory.is_dir()):
        raise ReleaseDataError("The output data directory is not a regular directory.")
    for relative in ("data/latest-release.json", "version.json", "data/releases.json", "releases.atom"):
        target = root / relative
        if os.path.lexists(target):
            if _is_reparse(target):
                raise ReleaseDataError("An output target is a symlink or reparse point.")
            raise ReleaseDataError(f"Refusing to overwrite existing output: {relative}")
    return root


def write_outputs(output_directory: Path, outputs: dict[str, bytes]) -> None:
    required = {"data/latest-release.json", "version.json", "data/releases.json", "releases.atom"}
    if set(outputs) != required or any(not isinstance(value, bytes) for value in outputs.values()):
        raise ReleaseDataError("The generated output set is incomplete or malformed.")
    root = _preflight_outputs(output_directory)
    data_directory = root / "data"
    if not os.path.lexists(data_directory):
        try:
            data_directory.mkdir()
        except FileExistsError:
            pass
    root = _preflight_outputs(root)
    for relative, content in outputs.items():
        try:
            with (root / relative).open("xb") as stream:
                stream.write(content)
        except FileExistsError:
            raise ReleaseDataError(f"Refusing to overwrite existing output: {relative}") from None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Write verified ShadowPlayer release metadata.")
    parser.add_argument("--out", required=True, help="Existing empty or built output directory")
    arguments = parser.parse_args(argv)
    try:
        root = Path(arguments.out)
        _preflight_outputs(root)
        client = GitHubClient()
        outputs = build_documents(client.api_get, client.checksum_get)
        write_outputs(root, outputs)
    except ReleaseDataError as error:
        print(f"release-data: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"release-data: output write failed ({type(error).__name__}).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# OpenAI-Codex_release_data45
