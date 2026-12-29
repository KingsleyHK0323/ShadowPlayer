"""Synthetic checks for the narrow dpkg preinst context."""
# OpenAI-Codex_DebPreinstAW

import importlib.util
from pathlib import Path
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "shadowplayer_deb_preinst_guard", ROOT / "packaging" / "linux" / "upgrade_guard.py"
)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)

CONTEXT = {
    "DPKG_MAINTSCRIPT_PACKAGE": "shadowplayer",
    "DPKG_MAINTSCRIPT_ARCH": "amd64",
    "DPKG_MAINTSCRIPT_NAME": "preinst",
}
STATUS = b"1.1.0\ninstall reinstreq half-installed"
ARGS = ["upgrade", "1.1.0", "1.1.1"]


class DebPreinstContextTests(unittest.TestCase):
    def setUp(self):
        self.events = []
        self.entries = object()
        self.result = SimpleNamespace(returncode=0, stdout=STATUS)
        self.uid = self.start(patch.object(guard.os, "geteuid", return_value=0, create=True))
        self.start(patch.dict(guard.os.environ, CONTEXT, clear=True))
        self.query = self.start(patch("subprocess.run", side_effect=self.query_result))
        self.verify = self.start(patch.object(guard, "verify_deb", side_effect=self.verify_result))
        self.confirm = self.start(patch.object(guard, "confirm_upgrade", side_effect=self.confirm_result))

    def start(self, patcher):
        value = patcher.start()
        self.addCleanup(patcher.stop)
        return value

    def query_result(self, *args, **kwargs):
        self.events.append("query")
        return self.result

    def verify_result(self, entries):
        self.assertIs(entries, self.entries)
        self.events.append("verify")

    def confirm_result(self):
        self.events.append("confirm")
        return True

    def test_in_progress_requires_two_verifications_around_consent(self):
        guard.deb_preinst(ARGS, self.entries)
        self.assertEqual(self.events, ["query", "verify", "confirm", "verify"])
        command = self.query.call_args.args[0]
        self.assertEqual(command[:2], ["/usr/bin/dpkg-query", "-W"])
        self.assertEqual(command[2], "-f=" + "$" + "{Version}\n" + "$" + "{Status}")
        self.assertEqual(command[3:], ["shadowplayer"])
        self.assertEqual(self.verify.call_count, 2)
        self.confirm.assert_called_once_with()

    def test_existing_states_remain_available_without_dpkg_context(self):
        for status in (b"1.1.0\ninstall ok installed", b"1.1.0\ninstall ok half-configured"):
            with self.subTest(status=status), patch.dict(guard.os.environ, {}, clear=True):
                self.result.stdout = status
                self.events.clear()
                guard.deb_preinst(["upgrade", "1.1.0"], self.entries)
                self.assertEqual(self.events, ["query", "verify", "confirm", "verify"])

    def test_only_exact_status_is_accepted(self):
        for status in (
            b"1.1.0\ninstall ok half-installed",
            b"1.1.0\ninstall reinstreq half-configured",
            b"1.1.0\ninstall reinstreq half-installed\n",
            b"1.1.1\ninstall reinstreq half-installed",
            b"1.1.0\ninstall reinstreq half-installed\x00",
            b"1.1.0\nhold reinstreq half-installed",
        ):
            with self.subTest(status=status):
                self.result.stdout = status
                with self.assertRaisesRegex(guard.UpgradeError, "package_identity"):
                    guard.deb_preinst(ARGS, self.entries)
                self.verify.assert_not_called()
                self.confirm.assert_not_called()

    def test_exact_maintainer_context_and_versions_are_required(self):
        for key in CONTEXT:
            for value in (None, "wrong"):
                env = dict(CONTEXT)
                if value is None:
                    del env[key]
                else:
                    env[key] = value
                with self.subTest(key=key, value=value), patch.dict(guard.os.environ, env, clear=True):
                    with self.assertRaisesRegex(guard.UpgradeError, "package_identity"):
                        guard.deb_preinst(ARGS, self.entries)
        with self.assertRaisesRegex(guard.UpgradeError, "package_identity"):
            guard.deb_preinst(["upgrade", "1.1.0"], self.entries)
        for args in (["upgrade", "1.0.9", "1.1.1"], ["upgrade", "1.1.0", "1.1.2"],
                     ["configure", "1.1.0", "1.1.1"], ["install", "1.1.0", "1.1.1"]):
            with self.subTest(args=args), self.assertRaisesRegex(guard.UpgradeError, "package_version"):
                guard.deb_preinst(args, self.entries)
        self.verify.assert_not_called()
        self.confirm.assert_not_called()

    def test_nonroot_and_query_failures_do_not_verify(self):
        self.uid.return_value = 1000
        with self.assertRaisesRegex(guard.UpgradeError, "package_context"):
            guard.deb_preinst(ARGS, self.entries)
        self.query.assert_not_called()
        self.uid.return_value = 0
        self.result.returncode = 1
        with self.assertRaisesRegex(guard.UpgradeError, "package_identity"):
            guard.deb_preinst(ARGS, self.entries)
        self.query.side_effect = subprocess.TimeoutExpired("dpkg-query", 10)
        with self.assertRaises(subprocess.TimeoutExpired):
            guard.deb_preinst(ARGS, self.entries)
        self.verify.assert_not_called()
        self.confirm.assert_not_called()

    def test_cancel_and_both_verification_failures_stop(self):
        self.confirm.side_effect = None
        self.confirm.return_value = False
        with self.assertRaisesRegex(guard.UpgradeError, "cancelled"):
            guard.deb_preinst(ARGS, self.entries)
        self.assertEqual(self.verify.call_count, 1)
        self.verify.reset_mock()
        self.confirm.reset_mock()
        self.verify.side_effect = guard.UpgradeError("entry_hash")
        with self.assertRaisesRegex(guard.UpgradeError, "entry_hash"):
            guard.deb_preinst(ARGS, self.entries)
        self.confirm.assert_not_called()
        self.verify.reset_mock()
        self.confirm.return_value = True
        self.verify.side_effect = [None, guard.UpgradeError("entry_hash")]
        with self.assertRaisesRegex(guard.UpgradeError, "entry_hash"):
            guard.deb_preinst(ARGS, self.entries)
        self.assertEqual(self.verify.call_count, 2)
        self.confirm.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
