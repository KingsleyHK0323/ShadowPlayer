"""Verify the native Windows update lease without starting an installer. OpenAI-Codex_SourceCode03."""

from dataclasses import replace
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

if __package__:
    from .test_update_service import Transport, fixture, updates
else:
    from test_update_service import Transport, fixture, updates


def _write_open_error(path):
    """Request write access to an existing file without writing or truncating it."""
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x00000800)
    create_file = kernel.CreateFileW
    create_file.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    )
    create_file.restype = wintypes.HANDLE
    close_handle = kernel.CloseHandle
    close_handle.argtypes = (wintypes.HANDLE,)
    close_handle.restype = wintypes.BOOL

    # GENERIC_WRITE, share read/write/delete, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL.
    handle = create_file(str(path), 0x40000000, 0x0007, None, 3, 0x0080, None)
    if handle == ctypes.c_void_p(-1).value:
        return ctypes.get_last_error()
    if not handle or not close_handle(handle):
        raise ctypes.WinError(ctypes.get_last_error())
    return None


@unittest.skipUnless(sys.platform == "win32" and os.name == "nt", "Native Windows file sharing is required.")
class WindowsNativeUpdateTests(unittest.TestCase):
    def guard_process_boundary(self):
        launch = Mock(side_effect=AssertionError("No process may be started in this test."))
        restricted = SimpleNamespace(Popen=launch)
        self.enterContext(patch.object(updates, "subprocess", restricted))
        self.assertIs(updates.subprocess, restricted)
        self.assertIs(updates.subprocess.Popen, launch)
        return launch

    def download_fixture(self):
        release, files = fixture(version="1.1.1", snapshot=True)
        service = updates.UpdateService(transport=Transport([release], files))
        self.assertIs(service.launcher, updates.launch_installer)
        offer = service.check("1.0.1", platform="windows", channel="snapshot", kind="setup", consent=True)
        self.assertIsInstance(offer, updates.Offer)
        self.assertEqual((offer.platform, offer.kind), ("windows", "setup"))
        payload = files[offer.url]
        self.assertEqual(payload, f"synthetic {offer.name}".encode("ascii"))
        self.assertNotIn(b"MZ", payload)
        self.assertNotIn(b"PE\x00\x00", payload)

        folder = self.enterContext(TemporaryDirectory(prefix="shadowplayer-native-update-"))
        destination = Path(folder).resolve(strict=True)
        verified = service.download(offer, destination, consent=True)
        self.assertIsInstance(verified, updates.Verified)
        self.assertIs(verified.offer, offer)
        self.assertEqual(verified.path.name, offer.name)
        self.assertEqual(verified.path.parent.parent, destination)
        self.assertTrue(verified.path.parent.name.startswith(".shadowplayer-update-"))
        self.assertEqual(list(destination.iterdir()), [verified.path.parent])
        self.assertEqual(list(verified.path.parent.iterdir()), [verified.path])
        self.assertEqual(verified.path.read_bytes(), payload)
        return service, verified, payload

    def test_native_setup_holds_deny_write_lease_through_single_handoff(self):
        launch = self.guard_process_boundary()
        service, verified, payload = self.download_fixture()
        with self.assertRaises(updates.UpdateError):
            service.install(verified, consent=False)
        with self.assertRaises(updates.UpdateError):
            service.install(replace(verified), consent=True)
        launch.assert_not_called()
        # Prove that the fixture ordinarily grants the requested write access.
        self.assertIsNone(_write_open_error(verified.path))
        result_token = object()

        def observe(argv, *, shell, close_fds):
            self.assertEqual(argv, [str(verified.path)])
            self.assertIs(shell, False)
            self.assertIs(close_fds, True)
            self.assertEqual(_write_open_error(verified.path), 32)  # ERROR_SHARING_VIOLATION
            self.assertEqual(verified.path.read_bytes(), payload)
            return result_token

        launch.side_effect = observe
        self.assertIs(service.install(verified, consent=True), result_token)
        launch.assert_called_once_with([str(verified.path)], shell=False, close_fds=True)
        self.assertIsNone(_write_open_error(verified.path))
        self.assertEqual(verified.path.read_bytes(), payload)

        with self.assertRaises(updates.UpdateError):
            service.install(verified, consent=True)
        launch.assert_called_once_with([str(verified.path)], shell=False, close_fds=True)

    def test_native_install_rechecks_the_contents_of_the_verified_path(self):
        launch = self.guard_process_boundary()
        service, verified, payload = self.download_fixture()
        # Corrupt only the unique synthetic test download before acquiring the lease.
        changed = b"!" + payload[1:]
        self.assertNotEqual(changed, payload)
        self.assertEqual(len(changed), len(payload))
        with verified.path.open("r+b") as synthetic_file:
            self.assertEqual(synthetic_file.write(changed[:1]), 1)
        self.assertEqual(verified.path.read_bytes(), changed)
        with self.assertRaisesRegex(updates.UpdateError, r"^Update could not be verified\.$"):
            service.install(verified, consent=True)
        launch.assert_not_called()
        self.assertEqual(verified.path.read_bytes(), changed)


    def test_published_fresh_only_snapshot_cannot_be_downloaded(self):
        # OpenAI-Codex_UpdateFix: retain the native handoff tests for an eligible release.
        launch = self.guard_process_boundary()
        release, files = fixture(version="1.1.0", snapshot=True)
        transport = Transport([release], files)
        service = updates.UpdateService(transport=transport)
        for kind in ("setup", "msi"):
            with self.subTest(kind=kind):
                transport.calls.clear()
                result = service.check_result(
                    "1.0.1", platform="windows", channel="snapshot", kind=kind, consent=True,
                )
                self.assertIsNone(result.offer)
                self.assertIs(result.newer_packages_unavailable, True)
                with self.assertRaises(updates.UpdateError):
                    service.download(result.offer, Path("unused"), consent=True)
                self.assertEqual(transport.calls, [updates.RELEASES_API])
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
