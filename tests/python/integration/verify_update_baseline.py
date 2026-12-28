"""Verify one public Windows update on GitHub-hosted CI. OpenAI-Codex_SourceCode03."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import TemporaryDirectory


_REPOSITORY = "KingsleyHK0323/ShadowPlayer"
_TAG = "Snapshot-v1.0.1"
_RELEASE_ID = 492247994
_RELEASES_API = f"https://api.github.com/repos/{_REPOSITORY}/releases?per_page=100"
_DOWNLOAD_ROOT = f"https://github.com/{_REPOSITORY}/releases/download"
_DOWNLOAD_PREFIX = f"{_DOWNLOAD_ROOT}/{_TAG}/"
_SETUP_NAME = "ShadowPlayer_1.0.1_x64-setup.exe"
_MSI_NAME = "ShadowPlayer_1.0.1_x64_en-US.msi"
_SUMS_NAME = "SHA256SUMS.txt"
_SUCCESS = "UPDATE_BASELINE_OK tag=Snapshot-v1.0.1 metadata=1 checksums=1 setup=1 handoff=spy"


class _ProofFailure(RuntimeError):
    def __init__(self, stage, code):
        super().__init__(code)
        self.stage = stage
        self.code = code


def _require(condition, stage, code):
    if condition is not True:
        raise _ProofFailure(stage, code)


@contextmanager
def _report_as(stage, code):
    try:
        yield
    except _ProofFailure:
        raise
    except Exception:
        raise _ProofFailure(stage, code) from None


def _host_directory(environment):
    valid_args = len(sys.argv) == 1 or (len(sys.argv) == 2 and sys.argv[1] == "--expect-unavailable")
    _require(sys.platform == "win32" and valid_args, "HOST", "WINDOWS_CI_ONLY")
    _require(sys.flags.isolated == 1 and sys.flags.dont_write_bytecode == 1,
             "HOST", "ISOLATED_PYTHON_REQUIRED")
    expected = {
        "GITHUB_ACTIONS": "true",
        "GITHUB_REPOSITORY": _REPOSITORY,
        "GITHUB_REF": "refs/heads/Source_Code",
        "RUNNER_ENVIRONMENT": "github-hosted",
        "RUNNER_OS": "Windows",
    }
    _require(all(environment.get(key) == value for key, value in expected.items()),
             "HOST", "RUNNER_IDENTITY_MISMATCH")
    with _report_as("HOST", "UNSAFE_RUNNER_TEMP"):
        root = Path(environment["RUNNER_TEMP"])
        _require(root.is_absolute() and not root.drive.startswith("\\\\") and ".." not in root.parts,
                 "HOST", "UNSAFE_RUNNER_TEMP")
        for component in reversed((root, *root.parents)):
            info = component.lstat()
            _require(stat.S_ISDIR(info.st_mode)
                     and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                     "HOST", "UNSAFE_RUNNER_TEMP")
        return root.resolve(strict=True)


@dataclass(frozen=True)
class _AssetPin:
    id: int
    name: str
    url: str
    size: int
    sha256: str


def _read_pin(environment, kind, name, max_size):
    prefix = f"LEGACY_101_{kind}_"
    asset_id = environment.get(prefix + "ID", "")
    size = environment.get(prefix + "BYTES", "")
    digest = environment.get(prefix + "SHA256", "")
    url = environment.get(prefix + "URL")
    _require(re.fullmatch(r"[1-9][0-9]{0,18}", asset_id) is not None
             and re.fullmatch(r"[1-9][0-9]{0,9}", size) is not None
             and int(size) <= max_size
             and re.fullmatch(r"[0-9a-f]{64}", digest) is not None
             and url == _DOWNLOAD_PREFIX + name, "PINS", "ASSET_PIN_INVALID")
    return _AssetPin(int(asset_id), name, url, int(size), digest)


def _select_release_identity(releases):
    _require(type(releases) is list and len(releases) <= 100
             and all(type(release) is dict for release in releases),
             "METADATA", "RELEASE_LIST_INVALID")
    matches = [release for release in releases
               if release.get("id") == _RELEASE_ID or release.get("tag_name") == _TAG]
    _require(len(matches) == 1, "METADATA", "RELEASE_MISSING_OR_AMBIGUOUS")
    release = matches[0]
    _require(type(release.get("id")) is int and release["id"] == _RELEASE_ID
             and release.get("tag_name") == _TAG and release.get("name") == "Snapshot v1.0.1"
             and release.get("draft") is False and release.get("prerelease") is False,
             "METADATA", "RELEASE_IDENTITY_MISMATCH")
    return release


def _select_release(releases, pins):
    release = _select_release_identity(releases)
    assets = release.get("assets")
    _require(type(assets) is list and len(assets) <= 50
             and all(type(asset) is dict for asset in assets),
             "METADATA", "ASSET_LIST_INVALID")
    for pin in pins:
        matching = [asset for asset in assets
                    if asset.get("name") == pin.name or asset.get("id") == pin.id
                    or asset.get("browser_download_url") == pin.url]
        _require(len(matching) == 1, "METADATA", "ASSET_MISSING_OR_AMBIGUOUS")
        item = matching[0]
        _require(type(item.get("id")) is int and item["id"] == pin.id
                 and item.get("name") == pin.name
                 and type(item.get("size")) is int and item["size"] == pin.size
                 and item.get("digest") == "sha256:" + pin.sha256
                 and item.get("browser_download_url") == pin.url,
                 "METADATA", "ASSET_PIN_MISMATCH")
    return release


# OpenAI-Codex_SourceCode02: pin the public checksum-only release without fetching assets.
def _require_unavailable_release(releases):
    release = _select_release_identity(releases)
    assets = release.get("assets")
    _require(type(assets) is list and len(assets) == 1 and type(assets[0]) is dict,
             "METADATA", "CHECKSUM_ONLY_ASSET_LIST_REQUIRED")
    asset = assets[0]
    _require(type(asset.get("id")) is int and asset["id"] == 919512833
             and asset.get("name") == _SUMS_NAME
             and type(asset.get("size")) is int and asset["size"] == 198
             and asset.get("digest") == "sha256:84adbe5066e851f26b3d7573492223c8329348cb6f8287d32b0cbcdf4f7dfef1"
             and asset.get("browser_download_url") == _DOWNLOAD_PREFIX + _SUMS_NAME,
             "METADATA", "CHECKSUM_ONLY_ASSET_MISMATCH")
    return release


class _MetadataReplay:
    """Replay the verified public release once, rejecting every asset request."""

    def __init__(self, raw):
        self.raw = raw
        self.requests = 0

    def open(self, url):
        _require(self.requests == 0 and url == _RELEASES_API,
                 "TRANSPORT", "UNEXPECTED_REQUEST")
        self.requests += 1
        return io.BytesIO(self.raw)


def _run_unavailable_proof(updates, native):
    _require(updates.RELEASES_API == _RELEASES_API and updates.DOWNLOAD_ROOT == _DOWNLOAD_ROOT,
             "PINS", "SOURCE_CONTRACT_CHANGED")
    cancellation = updates.UpdateCancellation()
    with _report_as("METADATA", "RELEASE_READ_FAILED"):
        raw = updates._read(native, _RELEASES_API, updates.METADATA_LIMIT, cancellation)
        release = _require_unavailable_release(updates._json(raw))
    # OpenAI-Codex_SourceCode02: isolate the verified historical release from newer releases.
    replay = _MetadataReplay(json.dumps([release], ensure_ascii=False).encode("utf-8"))

    def forbidden_launch(*_args):
        raise _ProofFailure("HANDOFF", "UNEXPECTED_LAUNCH")

    class MetadataOnlyService(updates.UpdateService):
        def download(self, *_args, **_kwargs):
            raise _ProofFailure("DOWNLOAD", "UNEXPECTED_DOWNLOAD")

        def install(self, *_args, **_kwargs):
            raise _ProofFailure("HANDOFF", "UNEXPECTED_LAUNCH")

    service = MetadataOnlyService(transport=replay, launcher=forbidden_launch)
    with _report_as("CHECK", "UPDATE_CHECK_REJECTED"):
        result = service.check_result("1.0.0", platform="windows", channel="snapshot",
                                      kind="setup", consent=True, cancel=cancellation)
        _require(result.offer is None and result.newer_packages_unavailable is True
                 and replay.requests == 1, "CHECK", "UNAVAILABLE_RESULT_MISMATCH")


class _PinnedTransport:
    """Use the real release transport and expose only the pinned public release."""

    def __init__(self, updates, native, pins, cancellation):
        self.updates = updates
        self.native = native
        self.pins = pins
        self.cancellation = cancellation
        self.requests = 0
        self.stage = "METADATA"
        self.routes = (
            (_RELEASES_API, "METADATA"),
            (_DOWNLOAD_PREFIX + _SUMS_NAME, "CHECKSUMS"),
            (_DOWNLOAD_PREFIX + _SETUP_NAME, "DOWNLOAD"),
        )

    def open(self, url):
        _require(self.requests < len(self.routes) and url == self.routes[self.requests][0],
                 "TRANSPORT", "UNEXPECTED_REQUEST")
        _, self.stage = self.routes[self.requests]
        self.requests += 1
        if self.stage != "METADATA":
            return self.native.open(url)

        with _report_as("METADATA", "RELEASE_READ_FAILED"):
            # Retain the updater's bounded reader, strict parser, and HTTPS restrictions.
            raw = self.updates._read(self.native, url, self.updates.METADATA_LIMIT, self.cancellation)
            original = self.updates._json(raw)
            release = _select_release(original, self.pins)
            return io.BytesIO(json.dumps([release], ensure_ascii=False).encode("utf-8"))


def _rejected(updates, operation, stage, code):
    try:
        operation()
    except updates.UpdateError:
        return
    raise _ProofFailure(stage, code)


def _verify_bytes(path, pin):
    with _report_as("DOWNLOAD", "FILE_VERIFICATION_FAILED"):
        info = path.lstat()
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                 and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
                 and info.st_size == pin.size, "DOWNLOAD", "FILE_IDENTITY_MISMATCH")
        with path.open("rb") as stream:
            _require(hashlib.file_digest(stream, "sha256").hexdigest() == pin.sha256,
                     "DOWNLOAD", "FILE_DIGEST_MISMATCH")


def _run_proof(updates, native, runner_temp, setup, msi):
    _require(updates.RELEASES_API == _RELEASES_API and updates.DOWNLOAD_ROOT == _DOWNLOAD_ROOT
             and setup.id != msi.id, "PINS", "SOURCE_CONTRACT_CHANGED")
    cancellation = updates.UpdateCancellation()
    transport = _PinnedTransport(updates, native, (setup, msi), cancellation)
    calls = []
    handoff_complete = object()

    def spy(path, offer):
        _require(not calls, "HANDOFF", "LAUNCHER_REUSED")
        calls.append((path, offer))
        return handoff_complete

    service = updates.UpdateService(transport=transport, launcher=spy)
    try:
        offer = service.check("1.0.0", platform="windows", channel="snapshot",
                              kind="setup", consent=True, cancel=cancellation)
    except updates.UpdateError:
        raise _ProofFailure(transport.stage, "UPDATE_CHECK_REJECTED") from None
    _require(type(offer) is updates.Offer and transport.requests == 2
             and (offer.tag, offer.version, offer.channel, offer.platform, offer.kind)
             == (_TAG, "1.0.1", "snapshot", "windows", "setup")
             and (offer.name, offer.url, offer.size, offer.sha256)
             == (setup.name, setup.url, setup.size, setup.sha256),
             "CHECK", "OFFER_PIN_MISMATCH")

    with _report_as("TEMP", "ISOLATED_DIRECTORY_FAILED"):
        with TemporaryDirectory(prefix="shadowplayer-update-baseline-", dir=runner_temp) as temporary:
            destination = Path(temporary)
            expected = destination / setup.name
            _require(destination.parent == runner_temp and not any(destination.iterdir()),
                     "TEMP", "ISOLATED_DIRECTORY_INVALID")
            with _report_as("DOWNLOAD", "DOWNLOAD_REJECTED"):
                _rejected(updates, lambda: service.download(
                    offer, destination, consent=False, cancel=cancellation,
                ), "DOWNLOAD", "CONSENT_NOT_ENFORCED")
                _require(transport.requests == 2 and not calls and not any(destination.iterdir()),
                         "DOWNLOAD", "REFUSAL_SIDE_EFFECT")
                verified = service.download(offer, destination, consent=True, cancel=cancellation)
                _require(type(verified) is updates.Verified and verified.offer is offer
                         and verified.path == expected and list(destination.iterdir()) == [expected]
                         and transport.requests == 3, "DOWNLOAD", "VERIFIED_FILE_MISMATCH")
                _verify_bytes(expected, setup)

            with _report_as("HANDOFF", "INSTALL_REJECTED"):
                _rejected(updates, lambda: service.install(
                    verified, consent=False, cancel=cancellation,
                ), "HANDOFF", "CONSENT_NOT_ENFORCED")
                _require(not calls and transport.requests == 3
                         and list(destination.iterdir()) == [expected],
                         "HANDOFF", "REFUSAL_SIDE_EFFECT")
                _verify_bytes(expected, setup)
                result = service.install(verified, consent=True, cancel=cancellation)
                _require(result is handoff_complete and len(calls) == 1
                         and calls[0][0] == expected and calls[0][1] is offer
                         and transport.requests == 3, "HANDOFF", "LAUNCHER_CONTRACT_MISMATCH")
                _rejected(updates, lambda: service.install(
                    verified, consent=True, cancel=cancellation,
                ), "HANDOFF", "VERIFIED_FILE_REUSED")
                _require(len(calls) == 1 and transport.requests == 3
                         and list(destination.iterdir()) == [expected],
                         "HANDOFF", "REUSE_SIDE_EFFECT")


def main():
    try:
        runner_temp = _host_directory(os.environ)
        with _report_as("IMPORT", "UPDATE_SERVICE_UNAVAILABLE"):
            source_python = Path(__file__).resolve().parents[3] / "src" / "python"
            sys.path.insert(0, str(source_python))
            from shadowplayer_worker.app import update_service as updates
        if len(sys.argv) == 2:
            _run_unavailable_proof(updates, updates.HttpTransport())
        else:
            with _report_as("PINS", "ASSET_PIN_INVALID"):
                setup = _read_pin(os.environ, "SETUP", _SETUP_NAME, updates.INSTALLER_LIMIT)
                msi = _read_pin(os.environ, "MSI", _MSI_NAME, updates.INSTALLER_LIMIT)
            _run_proof(updates, updates.HttpTransport(), runner_temp, setup, msi)
    except _ProofFailure as failure:
        print(f"UPDATE_BASELINE_FAILED stage={failure.stage} code={failure.code}", file=sys.stderr)
        return 1
    except Exception:
        print("UPDATE_BASELINE_FAILED stage=HARNESS code=UNEXPECTED_FAILURE", file=sys.stderr)
        return 1
    if len(sys.argv) == 2:
        print("UPDATE_BASELINE_UNAVAILABLE_OK tag=Snapshot-v1.0.1 metadata=1 offer=0 downloads=0 launches=0")
    else:
        print(_SUCCESS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
