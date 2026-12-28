"""Check the pinned update proof using synthetic HTTPS bodies. OpenAI-Codex_SourceCode03."""
# Signature: OpenAI-Codex_SourceCode02

from contextlib import redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

import verify_update_baseline as verifier
from shadowplayer_worker.app import update_service as updates


class FakeTransport:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def open(self, url):
        self.calls.append(url)
        return io.BytesIO(self.responses[url])


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def fixture():
    setup = b"Synthetic Setup payload only"
    msi = b"Synthetic MSI payload only"
    setup_url = verifier._DOWNLOAD_PREFIX + verifier._SETUP_NAME
    msi_url = verifier._DOWNLOAD_PREFIX + verifier._MSI_NAME
    sums_url = verifier._DOWNLOAD_PREFIX + verifier._SUMS_NAME
    sums = (
        f"{sha256(msi)}  {verifier._MSI_NAME}\n"
        f"{sha256(setup)}  {verifier._SETUP_NAME}\n"
    ).encode("ascii")
    configured = {}
    assets = []
    for kind, asset_id, name, url, data in (
        ("SETUP", 919512813, verifier._SETUP_NAME, setup_url, setup),
        ("MSI", 919512809, verifier._MSI_NAME, msi_url, msi),
        ("SUMS", 123456789, verifier._SUMS_NAME, sums_url, sums),
    ):
        assets.append({
            "id": asset_id, "name": name, "browser_download_url": url,
            "size": len(data), "digest": "sha256:" + sha256(data),
        })
        if kind != "SUMS":
            prefix = f"LEGACY_101_{kind}_"
            configured.update({
                prefix + "ID": str(asset_id), prefix + "URL": url,
                prefix + "BYTES": str(len(data)), prefix + "SHA256": sha256(data),
            })
    release = {
        "id": verifier._RELEASE_ID, "tag_name": verifier._TAG, "name": "Snapshot v1.0.1",
        "draft": False, "prerelease": False, "assets": assets,
    }
    newer = deepcopy(release)
    newer.update(id=99, tag_name="Snapshot-v1.1.0", name="Snapshot Version 1.1.0")
    for asset in newer["assets"]:
        asset["name"] = asset["name"].replace("1.0.1", "1.1.0")
        asset["browser_download_url"] = asset["browser_download_url"].replace("1.0.1", "1.1.0")
    responses = {
        verifier._RELEASES_API: json.dumps([newer, release]).encode("utf-8"),
        sums_url: sums, setup_url: setup,
    }
    return release, responses, configured


def pins(environment):
    return tuple(verifier._read_pin(environment, kind, name, updates.INSTALLER_LIMIT)
                 for kind, name in (("SETUP", verifier._SETUP_NAME), ("MSI", verifier._MSI_NAME)))


class PinnedUpdateBaselineTests(unittest.TestCase):
    def test_real_updater_uses_only_pinned_inputs_and_hands_off_to_spy_once(self):
        _, responses, environment = fixture()
        transport = FakeTransport(responses)
        consents = []
        service_class = updates.UpdateService

        class ObservedService(service_class):
            def download(self, offer, directory, *, consent, cancel):
                consents.append(("download", consent))
                return super().download(offer, directory, consent=consent, cancel=cancel)

            def install(self, verified, *, consent, cancel):
                consents.append(("install", consent))
                return super().install(verified, consent=consent, cancel=cancel)

        with TemporaryDirectory() as folder:
            runner_temp = Path(folder).resolve(strict=True)
            with patch.object(updates, "UpdateService", ObservedService), \
                    patch.object(updates, "HttpTransport", side_effect=AssertionError("No HTTPS")) as https, \
                    patch.object(updates.subprocess, "Popen", side_effect=AssertionError("No process")) as launch:
                verifier._run_proof(updates, transport, runner_temp, *pins(environment))
            https.assert_not_called()
            launch.assert_not_called()
            self.assertEqual(list(runner_temp.iterdir()), [])

        self.assertEqual(transport.calls, [
            verifier._RELEASES_API, verifier._DOWNLOAD_PREFIX + verifier._SUMS_NAME,
            verifier._DOWNLOAD_PREFIX + verifier._SETUP_NAME,
        ])
        self.assertEqual(consents, [
            ("download", False), ("download", True),
            ("install", False), ("install", True), ("install", True),
        ])

    def test_rejects_wrong_pin_duplicate_asset_wrong_flags_and_wrong_release(self):
        for mutation in ("asset_id", "duplicate_asset", "draft", "prerelease", "release_id"):
            with self.subTest(mutation=mutation):
                release, responses, environment = fixture()
                if mutation == "asset_id":
                    release["assets"][0]["id"] += 1
                elif mutation == "duplicate_asset":
                    release["assets"].append(release["assets"][0].copy())
                elif mutation == "release_id":
                    release["id"] += 1
                else:
                    release[mutation] = True
                responses[verifier._RELEASES_API] = json.dumps([release]).encode("utf-8")
                transport = FakeTransport(responses)
                with TemporaryDirectory() as folder:
                    runner_temp = Path(folder).resolve(strict=True)
                    with self.assertRaises(verifier._ProofFailure) as error:
                        verifier._run_proof(updates, transport, runner_temp, *pins(environment))
                    self.assertEqual(error.exception.stage, "METADATA")
                    self.assertEqual(list(runner_temp.iterdir()), [])
                self.assertEqual(transport.calls, [verifier._RELEASES_API])

    def test_corrupt_checksum_and_setup_are_rejected_before_any_handoff(self):
        for stage, name, count in (
            ("CHECKSUMS", verifier._SUMS_NAME, 2),
            ("DOWNLOAD", verifier._SETUP_NAME, 3),
        ):
            with self.subTest(stage=stage):
                _, responses, environment = fixture()
                url = verifier._DOWNLOAD_PREFIX + name
                responses[url] = b"!" + responses[url][1:]
                transport = FakeTransport(responses)
                with TemporaryDirectory() as folder:
                    runner_temp = Path(folder).resolve(strict=True)
                    with patch.object(updates.UpdateService, "install") as install, \
                            self.assertRaises(verifier._ProofFailure) as error:
                        verifier._run_proof(updates, transport, runner_temp, *pins(environment))
                    install.assert_not_called()
                    self.assertEqual(error.exception.stage, stage)
                    self.assertEqual(list(runner_temp.iterdir()), [])
                self.assertEqual(len(transport.calls), count)

    def test_foreign_or_repeated_root_request_is_rejected_before_dispatch(self):
        _, responses, environment = fixture()
        native = FakeTransport(responses)
        transport = verifier._PinnedTransport(updates, native, pins(environment), updates.UpdateCancellation())
        foreign = "https://example.test/ShadowPlayer_1.0.1_x64-setup.exe"
        with self.assertRaises(verifier._ProofFailure):
            transport.open(foreign)
        self.assertEqual(native.calls, [])
        with transport.open(verifier._RELEASES_API) as selected:
            self.assertEqual([row["id"] for row in json.load(selected)], [verifier._RELEASE_ID])
        with self.assertRaises(verifier._ProofFailure):
            transport.open(verifier._RELEASES_API)
        self.assertEqual(native.calls, [verifier._RELEASES_API])

    def test_foreign_pin_url_is_rejected_before_a_service_can_start(self):
        _, _, environment = fixture()
        environment["LEGACY_101_SETUP_URL"] = "https://example.test/setup.exe"
        with self.assertRaises(verifier._ProofFailure) as error:
            pins(environment)
        self.assertEqual((error.exception.stage, error.exception.code), ("PINS", "ASSET_PIN_INVALID"))

    def test_non_hosted_invocation_is_denied_before_import_or_transport(self):
        output = io.StringIO()
        errors = io.StringIO()
        runtime = SimpleNamespace(platform="win32", argv=["verify_update_baseline.py"],
                                  flags=SimpleNamespace(isolated=1, dont_write_bytecode=1), stderr=errors)
        with redirect_stdout(output), patch.object(verifier, "sys", runtime), \
                patch.object(verifier, "os", SimpleNamespace(environ={})), \
                patch.object(updates, "HttpTransport") as native:
            self.assertEqual(verifier.main(), 1)
        native.assert_not_called()
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(errors.getvalue(), "UPDATE_BASELINE_FAILED stage=HOST code=RUNNER_IDENTITY_MISMATCH\n")

    def test_entry_point_only_emits_the_fixed_success_or_failure_record(self):
        _, responses, environment = fixture()
        output = io.StringIO()
        errors = io.StringIO()
        runtime = SimpleNamespace(path=list(sys.path), argv=["verify_update_baseline.py"], stderr=errors)

        class PrivateErrorTransport:
            def open(self, _url):
                raise OSError("synthetic private detail C:\\example")

        with TemporaryDirectory() as folder:
            runner_temp = Path(folder).resolve(strict=True)
            with redirect_stdout(output), patch.object(verifier, "sys", runtime), \
                    patch.object(verifier, "os", SimpleNamespace(environ=environment)), \
                    patch.object(verifier, "_host_directory", return_value=runner_temp), \
                    patch.object(updates, "HttpTransport",
                                 side_effect=(FakeTransport(responses), PrivateErrorTransport())):
                self.assertEqual(verifier.main(), 0)
                self.assertEqual(verifier.main(), 1)
        self.assertEqual(output.getvalue(),
                         "UPDATE_BASELINE_OK tag=Snapshot-v1.0.1 metadata=1 checksums=1 setup=1 handoff=spy\n")
        self.assertEqual(errors.getvalue(), "UPDATE_BASELINE_FAILED stage=METADATA code=RELEASE_READ_FAILED\n")


# OpenAI-Codex_SourceCode02: exercise the metadata-only path without network access.
class UnavailableUpdateBaselineTests(unittest.TestCase):
    def release(self):
        return {
            "id": verifier._RELEASE_ID, "tag_name": verifier._TAG, "name": "Snapshot v1.0.1",
            "draft": False, "prerelease": False, "assets": [{
                "id": 919512833, "name": verifier._SUMS_NAME, "size": 198,
                "digest": "sha256:84adbe5066e851f26b3d7573492223c8329348cb6f8287d32b0cbcdf4f7dfef1",
                "browser_download_url": verifier._DOWNLOAD_PREFIX + verifier._SUMS_NAME,
            }],
        }

    def test_real_service_reports_missing_packages_without_download_or_launch(self):
        native = FakeTransport({verifier._RELEASES_API: json.dumps([self.release()]).encode("utf-8")})
        with patch.object(updates, "HttpTransport", side_effect=AssertionError("No network")), \
                patch.object(updates.subprocess, "Popen", side_effect=AssertionError("No process")):
            verifier._run_unavailable_proof(updates, native)
        self.assertEqual(native.calls, [verifier._RELEASES_API])

    def test_newer_available_release_does_not_change_historical_proof(self):
        _, responses, _ = fixture()
        newer = json.loads(responses[verifier._RELEASES_API])[0]
        sums_url = verifier._DOWNLOAD_ROOT + "/Snapshot-v1.1.0/" + verifier._SUMS_NAME
        sums = responses[verifier._DOWNLOAD_PREFIX + verifier._SUMS_NAME]
        sums = sums.replace(b"1.0.1", b"1.1.0")
        for asset in newer["assets"]:
            if asset["name"] == verifier._SUMS_NAME:
                asset.update(size=len(sums), digest="sha256:" + sha256(sums))
        releases = json.dumps([newer, self.release()]).encode("utf-8")
        current = FakeTransport({verifier._RELEASES_API: releases, sums_url: sums})
        offer = updates.UpdateService(transport=current).check(
            "1.0.0", platform="windows", channel="snapshot", kind="setup", consent=True,
        )
        self.assertEqual(offer.version, "1.1.0")
        native = FakeTransport({verifier._RELEASES_API: releases})
        verifier._run_unavailable_proof(updates, native)
        self.assertEqual(native.calls, [verifier._RELEASES_API])

    def test_identity_and_checksum_must_match_exactly(self):
        for mutation in ("release", "draft", "extra", "id", "size", "digest", "url"):
            with self.subTest(mutation=mutation):
                release = self.release()
                if mutation == "release":
                    release["id"] += 1
                elif mutation == "draft":
                    release["draft"] = True
                elif mutation == "extra":
                    release["assets"].append(release["assets"][0].copy())
                else:
                    key = {"id": "id", "size": "size", "digest": "digest",
                           "url": "browser_download_url"}[mutation]
                    release["assets"][0][key] = "invalid"
                with self.assertRaises(verifier._ProofFailure):
                    verifier._require_unavailable_release([release])

    def test_replay_rejects_asset_requests_and_repeated_metadata(self):
        replay = verifier._MetadataReplay(b"[]")
        with self.assertRaises(verifier._ProofFailure):
            replay.open(verifier._DOWNLOAD_PREFIX + verifier._SUMS_NAME)
        with replay.open(verifier._RELEASES_API) as response:
            self.assertEqual(response.read(), b"[]")
        with self.assertRaises(verifier._ProofFailure):
            replay.open(verifier._RELEASES_API)
        self.assertEqual(replay.requests, 1)


if __name__ == "__main__":
    unittest.main()
