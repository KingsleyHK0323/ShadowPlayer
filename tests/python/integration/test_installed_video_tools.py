"""Synthetic checks for the installed Linux video-tool preflight.

OpenAI-Codex_VideoInstallLinux
"""

import importlib.util
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

_spec = importlib.util.spec_from_file_location(
    "installed_video_tools_verifier", Path(__file__).with_name("verify_linux_install.py"),
)
verifier = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(verifier)


class InstalledVideoToolsTests(unittest.TestCase):
    def setUp(self):
        self.executable = Path("/opt/shadowplayer/ShadowPlayer")
        self.expected = {"ffmpeg": "a" * 64, "ffprobe": "b" * 64}
        self.environment = {
            "SHADOWPLAYER_FFMPEG_SHA256": self.expected["ffmpeg"],
            "SHADOWPLAYER_FFPROBE_SHA256": self.expected["ffprobe"],
        }
        self.verify = Mock(return_value=dict(self.expected))
        self.helper = SimpleNamespace(verify_video_tools=self.verify)

    def test_forwards_exact_hosted_hashes_to_linux_verifier(self):
        with patch.object(verifier, "_video_tools_module", return_value=self.helper) as load:
            verifier._verify_installed_video_tools(self.executable, self.environment)
        load.assert_called_once_with(self.environment)
        self.verify.assert_called_once_with(
            self.executable.parent, platform="linux", expected=self.expected,
        )

    def test_rejects_missing_uppercase_or_malformed_hashes_before_loading(self):
        for name in self.environment:
            for bad in (None, "A" * 64, "a" * 63, "a" * 64 + "\n", "g" * 64):
                with self.subTest(name=name, bad=bad):
                    env = dict(self.environment)
                    if bad is None:
                        del env[name]
                    else:
                        env[name] = bad
                    with patch.object(verifier, "_video_tools_module") as load:
                        with self.assertRaises(verifier.AcceptanceFailure) as caught:
                            verifier._verify_installed_video_tools(self.executable, env)
                    self.assertEqual(caught.exception.code, "video_expected_hash")
                    load.assert_not_called()

    def test_rejects_invalid_bundle_or_mismatched_verifier_result(self):
        for result in (ValueError("synthetic"), {"ffmpeg": "c" * 64, "ffprobe": "b" * 64}, None):
            with self.subTest(result=result):
                self.verify.reset_mock()
                self.verify.side_effect = result if isinstance(result, Exception) else None
                self.verify.return_value = result
                with patch.object(verifier, "_video_tools_module", return_value=self.helper):
                    with self.assertRaises(verifier.AcceptanceFailure) as caught:
                        verifier._verify_installed_video_tools(self.executable, self.environment)
                self.assertEqual(caught.exception.code, "installed_video_tools")
                self.verify.assert_called_once_with(
                    self.executable.parent, platform="linux", expected=self.expected,
                )

    def test_rejects_workspace_override_without_loading_external_code(self):
        with self.assertRaises(verifier.AcceptanceFailure) as caught:
            verifier._video_tools_module({"GITHUB_WORKSPACE": "/not-the-checkout"})
        self.assertEqual(caught.exception.code, "video_helper_path")

    def test_fixture_only_does_not_require_video_tools(self):
        with patch.object(verifier, "_fixture_document"), \
             patch.object(verifier, "_verify_installed_video_tools") as verify, \
             patch("builtins.print"):
            self.assertEqual(verifier.main(["--fixture-only"]), 0)
        verify.assert_not_called()


# OpenAI-Codex_VideoInstallLinux
