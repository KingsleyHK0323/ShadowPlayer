"""Synthetic Linux local-path and XDG storage checks. OpenAI-Codex_LinuxData."""

from __future__ import annotations

import os
from pathlib import Path
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.privacy import linux_storage
from shadowplayer_worker.privacy import privacy_notice
from shadowplayer_worker.privacy import verified_storage
from shadowplayer_worker.workspace import learning_workspace
from shadowplayer_worker.workspace import learning_workspace_drop


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux path checks require Linux")
class LinuxStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def _mountinfo(self, path, filesystem="ext4", source="/dev/synthetic"):
        device = path.stat().st_dev
        return (f"31 1 {os.major(device)}:{os.minor(device)} / / rw,relatime "
                f"- {filesystem} {source} rw",)

    def test_verified_absolute_local_paths_and_private_directory(self):
        local_file = self.root / "example.json"
        local_file.write_text("{}", encoding="utf-8")
        with patch.object(linux_storage, "_read_mountinfo", return_value=self._mountinfo(local_file)):
            self.assertIsNone(linux_storage.require_local_path(self.root))
            self.assertIsNone(linux_storage.require_local_path(local_file))
            state = self.root / "xdg" / "ShadowPlayer"
            linux_storage.ensure_private_directory(state)
            details = os.lstat(state)
            self.assertTrue(stat.S_ISDIR(details.st_mode))
            self.assertEqual(details.st_uid, os.geteuid())
            self.assertEqual(stat.S_IMODE(details.st_mode), 0o700)

    def test_relative_uri_traversal_symlink_and_hardlink_are_rejected(self):
        local_file = self.root / "example.json"
        local_file.write_text("{}", encoding="utf-8")
        with patch.object(linux_storage, "_read_mountinfo", return_value=self._mountinfo(local_file)):
            for invalid in (
                "relative.json", "file:///tmp/example.json", str(self.root / ".." / "escape.json"),
                str(self.root / "bad\x00name"),
            ):
                with self.subTest(path=invalid), self.assertRaises(ValueError):
                    linux_storage.require_local_path(invalid)
            symlink = self.root / "link.json"
            symlink.symlink_to(local_file)
            with self.assertRaisesRegex(ValueError, "Symbolic links"):
                linux_storage.require_local_path(symlink)
            hardlink = self.root / "second-name.json"
            os.link(local_file, hardlink)
            with self.assertRaisesRegex(ValueError, "Hard-linked"):
                linux_storage.require_local_path(hardlink)

    def test_untrusted_filesystem_and_device_identity_are_rejected(self):
        local_file = self.root / "example.json"
        local_file.write_text("{}", encoding="utf-8")
        with patch.object(
            linux_storage, "_read_mountinfo", return_value=self._mountinfo(local_file, "nfs", "server:/share"),
        ):
            with self.assertRaisesRegex(ValueError, "unsupported or non-local"):
                linux_storage.require_local_path(local_file)
        with patch.object(
            linux_storage, "_read_mountinfo", return_value=(
                "31 1 999:999 / / rw,relatime - ext4 /dev/synthetic rw",
            ),
        ):
            with self.assertRaisesRegex(ValueError, "mount identity changed"):
                linux_storage.require_local_path(local_file)

    def test_xdg_config_base_is_explicit_local_and_does_not_create_directories(self):
        config = self.root / "config"
        config.mkdir()
        with patch.object(linux_storage, "_read_mountinfo", return_value=self._mountinfo(config)):
            self.assertEqual(
                linux_storage.linux_config_base(environ={"XDG_CONFIG_HOME": str(config)}), config,
            )
            self.assertEqual(
                linux_storage.linux_config_base(environ={"XDG_CONFIG_HOME": ""}, home=self.root),
                self.root / ".config",
            )
            self.assertEqual(
                linux_storage.linux_config_base(environ={}, home=self.root), self.root / ".config",
            )
            self.assertFalse((self.root / ".config").exists())
            for invalid in ("relative/config", "https://example.invalid", "//server/share"):
                with self.subTest(value=invalid), self.assertRaises(ValueError):
                    linux_storage.linux_config_base(environ={"XDG_CONFIG_HOME": invalid})

    def test_notice_uses_xdg_config_and_creates_only_private_state_after_acceptance(self):
        config = self.root / "config"
        config.mkdir()
        expected = config / "ShadowPlayer" / "notice-acceptance.json"
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}, clear=True), \
                patch.object(linux_storage, "_read_mountinfo", return_value=self._mountinfo(config)):
            self.assertEqual(privacy_notice.notice_acceptance_path(), expected)
            self.assertFalse(expected.parent.exists())
            disclosure = privacy_notice.build_disclosure_text(2026)
            self.assertIn(
                "$XDG_CONFIG_HOME/ShadowPlayer/notice-acceptance.json "
                "(or ~/.config/ShadowPlayer/notice-acceptance.json when unset)",
                disclosure,
            )
            self.assertIn(
                "$XDG_CONFIG_HOME/ShadowPlayer/app-preferences.json "
                "(or ~/.config/ShadowPlayer/app-preferences.json when unset)",
                disclosure,
            )
            self.assertNotIn("%LOCALAPPDATA%/ShadowPlayer/app-preferences.json", disclosure)
            self.assertNotIn("%LOCALAPPDATA%/ShadowPlayer/notice-acceptance.json", disclosure)
            self.assertTrue(privacy_notice._atomic_write_notice_payload(expected, b'{"version":"2026-12-16-r1"}'))
            self.assertTrue(privacy_notice.notice_is_current(expected))
            self.assertEqual(stat.S_IMODE(os.lstat(expected.parent).st_mode), 0o700)

    def test_learning_workspace_rejects_untrusted_linux_mount_before_resolving(self):
        with patch.object(
            linux_storage, "_read_mountinfo", return_value=self._mountinfo(self.root, "nfs", "server:/share"),
        ):
            with self.assertRaisesRegex(learning_workspace.WorkspaceError, "local workspace"):
                learning_workspace.normalize_root(self.root)
        link = self.root.parent / (self.root.name + "-link")
        link.symlink_to(self.root, target_is_directory=True)
        self.addCleanup(lambda: link.unlink(missing_ok=True))
        with patch.object(linux_storage, "_read_mountinfo", return_value=self._mountinfo(self.root)):
            with self.assertRaisesRegex(learning_workspace.WorkspaceError, "local workspace"):
                learning_workspace.normalize_root(link)

    def test_local_drop_path_is_checked_against_the_linux_mount_table(self):
        local_file = self.root / "drop.zip"
        local_file.write_bytes(b"synthetic")
        with patch.object(linux_storage, "_read_mountinfo", return_value=self._mountinfo(local_file)):
            self.assertEqual(
                learning_workspace_drop.ensure_local_drop_path(local_file, platform="linux"),
                str(local_file),
            )
        with patch.object(
            linux_storage, "_read_mountinfo", return_value=self._mountinfo(local_file, "nfs", "server:/share"),
        ):
            with self.assertRaisesRegex(ValueError, "unsupported or non-local"):
                learning_workspace_drop.ensure_local_drop_path(local_file, platform="linux")

    def test_linux_drop_deduplication_preserves_case_distinct_paths(self):
        upper = self.root / "Archive.zip"
        lower = self.root / "archive.zip"
        upper.write_bytes(b"first synthetic archive")
        lower.write_bytes(b"second synthetic archive")
        with patch.object(linux_storage, "_read_mountinfo", return_value=self._mountinfo(self.root)):
            self.assertEqual(
                learning_workspace_drop.normalize_drop_paths((upper, lower), platform="linux"),
                (upper, lower),
            )
            self.assertEqual(
                learning_workspace_drop.normalize_drop_paths((upper, upper), platform="linux"),
                (upper,),
            )

    def test_verified_storage_refuses_untrusted_linux_mount_before_staging(self):
        destination = self.root / "new-record.json"
        streamed = self.root / "new-streamed-record.json"
        with patch.object(
            linux_storage, "_read_mountinfo", return_value=self._mountinfo(self.root, "nfs", "server:/share"),
        ):
            with self.assertRaisesRegex(ValueError, "unsupported or non-local"):
                verified_storage.write_verified_exclusive(destination, b"synthetic data")
            with self.assertRaisesRegex(ValueError, "unsupported or non-local"):
                verified_storage.write_verified_stream_exclusive(
                    streamed, lambda stream: stream.write(b"synthetic data"), lambda _path: True,
                )
        self.assertFalse(destination.exists())
        self.assertFalse(streamed.exists())
        self.assertEqual(tuple(self.root.iterdir()), ())


# Signature: OpenAI-Codex_LinuxData
# Signature: OpenAI-Codex_LinuxCore
