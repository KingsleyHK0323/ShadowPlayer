"""Synthetic checks for Linux upgrade identity and refusal boundaries."""

from __future__ import annotations

import io
import os
import importlib.util
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

PACKAGING = Path(__file__).resolve().parents[3] / "packaging" / "linux"
SPEC = importlib.util.spec_from_file_location("shadowplayer_upgrade_guard_test", PACKAGING / "upgrade_guard.py")
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)


def sample_archive(extra=()):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, kind, data in (
            ("ShadowPlayer", "dir", b""),
            ("ShadowPlayer/ShadowPlayer", "file", b"gui"),
            ("ShadowPlayer/ShadowPlayerPractice", "file", b"practice"),
            *extra,
        ):
            info = tarfile.TarInfo(name)
            info.mode = 0o755 if kind == "dir" else 0o644
            if kind == "dir":
                info.type = tarfile.DIRTYPE
                archive.addfile(info)
            elif kind == "link":
                info.type = tarfile.SYMTYPE
                info.linkname = data.decode()
                archive.addfile(info)
            else:
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
    buffer.seek(0)
    return buffer


class LinuxUpgradeGuardTests(unittest.TestCase):
    def manifest(self, extra=()):
        with tarfile.open(fileobj=sample_archive(extra), mode="r:") as archive:
            return guard.subtree(guard.archive_manifest(archive, "tar"), "ShadowPlayer")

    def test_archive_refuses_traversal_links_duplicates_and_extra_roots(self):
        for entry in (
            ("ShadowPlayer/../other", "file", b"x"),
            ("ShadowPlayer/link", "link", b"../../other"),
            ("ShadowPlayer/ShadowPlayer", "file", b"duplicate"),
            ("Other/file", "file", b"x"),
        ):
            with self.subTest(entry=entry), self.assertRaises(guard.UpgradeError):
                self.manifest((entry,))

    @unittest.skipUnless(os.name == "posix", "POSIX symlink semantics")
    def test_tree_requires_exact_contents_and_does_not_follow_links(self):
        expected = self.manifest((("ShadowPlayer/link", "link", b"ShadowPlayer"),))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "ShadowPlayer"
            root.mkdir(mode=0o755)
            root.chmod(0o755)
            for name, data in (("ShadowPlayer", b"gui"), ("ShadowPlayerPractice", b"practice")):
                (root / name).write_bytes(data)
                (root / name).chmod(0o644)
            (root / "link").symlink_to("ShadowPlayer")
            guard.verify_tree(root, expected, root.stat().st_uid)
            (root / "unexpected").write_bytes(b"keep")
            with self.assertRaisesRegex(guard.UpgradeError, "tree_extra"):
                guard.verify_tree(root, expected, root.stat().st_uid)
            (root / "unexpected").unlink()
            (root / "ShadowPlayer").write_bytes(b"bad")
            with self.assertRaises(guard.UpgradeError):
                guard.verify_tree(root, expected, root.stat().st_uid)

    def test_noninteractive_consent_is_scoped_to_hosted_repository(self):
        hosted = {"GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted",
                  "GITHUB_REPOSITORY": "KingsleyHK0323/ShadowPlayer", "SHADOWPLAYER_UPGRADE_CONSENT": "yes"}
        with patch.dict(guard.os.environ, hosted, clear=True):
            self.assertTrue(guard.confirm_upgrade())
        for key, value in (("GITHUB_ACTIONS", "false"), ("RUNNER_ENVIRONMENT", "self-hosted"),
                           ("GITHUB_REPOSITORY", "other/repository"),
                           ("SHADOWPLAYER_UPGRADE_CONSENT", "maybe")):
            with self.subTest(key=key), patch.dict(guard.os.environ, {**hosted, key: value}, clear=True), \
                    patch("builtins.open", side_effect=OSError):
                self.assertFalse(guard.confirm_upgrade())

    def test_pins_and_unsupported_deb_actions_are_fixed(self):
        self.assertEqual(guard.PINS["deb"][2],
                         "1becf4544aba940db3121bd5b06af3cb2db58a14a868d13f4d12795ceb215faf")
        self.assertEqual(guard.PINS["tar"][2],
                         "a726e60e5f805889676c5f4bc35c21fa38cf853cf1f4a1b3fb45e0e74adf429f")
        with patch.object(guard.os, "geteuid", return_value=0, create=True):
            for arguments in (["upgrade", "1.0.1", "1.1.1"], ["abort-upgrade"], ["install", "1.1.0"]):
                with self.subTest(arguments=arguments), self.assertRaises(guard.UpgradeError):
                    guard.deb_preinst(arguments, {})


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_SourceCode04
