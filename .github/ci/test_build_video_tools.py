# Authored by: OpenAI-Codex_Ffmpeg52
# Modified by: OpenAI-Codex_FfmpegWinP
"""Offline contracts for the hosted FFmpeg builder. No network or compilation."""

import hashlib
import io
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import build_video_tools as video


class VideoContractTests(unittest.TestCase):
    def test_component_list_parsing(self):
        report = " D  mov,mp4,m4a QuickTime\n V....D h264 decoder\n ... testsrc source\n"
        self.assertEqual(video.capability_names(report), {"mov", "mp4", "m4a", "h264", "testsrc"})

    def test_pins_and_build_flags(self):
        self.assertEqual(video.VERSION, "8.0.4")
        self.assertIsNone(video.SOURCE_SHA256)
        self.assertRegex(video.SIGNING_FINGERPRINT, r"^[0-9A-F]{40}$")
        for flag in ("--disable-network", "--disable-gpl", "--disable-nonfree",
                     "--disable-autodetect", "--disable-shared", "--enable-static",
                     "--enable-protocol=file,pipe,fd", "--enable-indev=lavfi"):
            self.assertIn(flag, video.CONFIG)
        self.assertFalse(any("enable-gpl" in flag or "enable-nonfree" in flag for flag in video.CONFIG))
        self.assertTrue(video.official_url(video.SOURCE_URL))
        for url in ("http://ffmpeg.org/releases/" + video.ARCHIVE,
                    "https://example.org/releases/" + video.ARCHIVE,
                    video.SOURCE_URL + "?other=1"):
            self.assertFalse(video.official_url(url))

    def test_unpinned_build_is_blocked_before_io(self):
        with patch.object(video, "hosted_context") as context, self.assertRaises(ValueError):
            video.main()
        context.assert_not_called()

    def test_tail_moov_requires_valid_trailing_atom(self):
        mdat = b"\x00\x00\x00\x09mdatX"
        moov = b"\x00\x00\x00\x08moov"
        self.assertTrue(video.tail_moov(mdat + moov))
        self.assertFalse(video.tail_moov(moov + mdat))
        self.assertFalse(video.tail_moov(mdat + moov[:-1]))
        self.assertFalse(video.tail_moov(b"\x00\x00\x00\x00mdat" + moov))

    def test_stage_diagnostics_are_fixed(self):
        def fail():
            raise OSError("untrusted path or stderr")

        with self.assertRaises(video.StageFailure) as failure:
            video.stage("source-fetch", fail)
        self.assertEqual(failure.exception.args, ("source-fetch",))

    def test_preflight_verifies_before_reporting_and_checks_tools_last(self):
        events = []
        with patch.object(video, "hosted_context", return_value=(Path("unused"), "linux")), \
             patch.object(Path, "mkdir"), patch.object(video, "fetch"), \
             patch.object(video, "trusted_gpg", return_value="gpg"), \
             patch.object(video, "toolchain_availability"), \
             patch.object(video, "verify_signature", side_effect=lambda *args: events.append("signature")), \
             patch.object(video, "digest", side_effect=lambda *args: events.append("digest") or "a" * 64), \
             patch("builtins.print"), \
             patch.object(video, "check_toolchain", side_effect=lambda *args: events.append("toolchain")), \
             patch.object(video, "extract_source") as extract, patch.object(video, "compile_tools") as compile_tools:
            video.preflight()
        self.assertEqual(events, ["signature", "digest", "toolchain"])
        extract.assert_not_called()
        compile_tools.assert_not_called()

    def test_signature_requires_pinned_validsig(self):
        fingerprint = video.SIGNING_FINGERPRINT.encode("ascii")
        valid = (b"[GNUPG:] GOODSIG 1234 synthetic\n[GNUPG:] VALIDSIG " + fingerprint +
                 b" 2026-01-01 10 0 4 0 1 8 00 " + fingerprint + b"\n")
        self.assertEqual(video.signature_state(valid, 100), "valid")
        self.assertEqual(video.signature_state(valid + valid, 100), "invalid")
        self.assertEqual(video.signature_state(valid.replace(fingerprint, b"A" * 40), 100), "invalid")
        for tag, state in ((b"REVKEYSIG", "revoked"), (b"EXPKEYSIG", "expired"),
                           (b"BADSIG", "bad-signature")):
            self.assertEqual(video.signature_state(valid + b"[GNUPG:] " + tag + b" 1234\n", 100), state)
        self.assertEqual(video.signature_state(valid.replace(b"10 0 4", b"10 50 4"), 100), "invalid")

    def test_primary_key_requires_one_live_pinned_key(self):
        fingerprint = video.SIGNING_FINGERPRINT.encode("ascii")
        listing = b"pub:-:4096:1:ABC:1:0::::::\nfpr:::::::::" + fingerprint + b":\n"
        self.assertTrue(video.primary_key_valid(listing, 100))
        self.assertFalse(video.primary_key_valid(listing + listing, 100))
        self.assertFalse(video.primary_key_valid(listing.replace(b"pub:-", b"pub:r"), 100))
        self.assertFalse(video.primary_key_valid(listing.replace(b":1:0:", b":1:50:"), 100))

    def test_gpg_diagnostics_do_not_expose_output(self):
        result = video.subprocess.CompletedProcess([], 2, b"untrusted output")
        with patch.object(video.subprocess, "run", return_value=result) as invoke:
            with self.assertRaises(video.StageFailure) as failure:
                video.gpg_call("gpg", [], Path("."), "signature-import")
        self.assertEqual(failure.exception.args, ("signature-import-exit-2",))
        self.assertEqual(invoke.call_args.kwargs["stderr"], video.subprocess.DEVNULL)
        self.assertNotIn("untrusted", str(failure.exception))

    def test_extract_regular_and_reject_traversal_and_links(self):
        def archive_at(path, name, kind):
            with tarfile.open(path, "w:xz") as archive:
                item = tarfile.TarInfo(name)
                item.type = kind
                if kind == tarfile.REGTYPE:
                    data = b"configure"
                    item.size = len(data)
                    archive.addfile(item, io.BytesIO(data))
                else:
                    item.linkname = "../../outside"
                    archive.addfile(item)

        root = "ffmpeg-" + video.VERSION
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            good = temp / "good.tar.xz"
            archive_at(good, root + "/configure", tarfile.REGTYPE)
            extracted = video.extract_source(good, temp / "good")
            self.assertEqual((extracted / "configure").read_bytes(), b"configure")
            for index, (name, kind) in enumerate(((root + "/../outside", tarfile.REGTYPE),
                                                   (root + "/link", tarfile.SYMTYPE),
                                                   (root + "/link", tarfile.LNKTYPE),
                                                   ("other/configure", tarfile.REGTYPE))):
                bad = temp / f"bad-{index}.tar.xz"
                archive_at(bad, name, kind)
                with self.subTest(name=name, kind=kind), self.assertRaises(ValueError):
                    video.extract_source(bad, temp / f"bad-{index}")

    def test_digest_and_exclusive_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            temp = Path(directory)
            source, output = temp / "source", temp / "output"
            source.write_bytes(b"synthetic")
            video.copy_exclusive(source, output)
            self.assertEqual(video.digest(output), hashlib.sha256(b"synthetic").hexdigest())
            with self.assertRaises(FileExistsError):
                video.copy_exclusive(source, output)

    def test_nonhosted_context_is_rejected(self):
        with patch.dict(video.os.environ, {"GITHUB_ACTIONS": "false"}, clear=True):
            with self.assertRaises(ValueError):
                video.hosted_context()

    def test_protocol_and_configuration_rejections(self):
        def output(args, **kwargs):
            flag = args[-1]
            if flag == "-version":
                return "ffmpeg version " + video.VERSION + "\n"
            if flag == "-buildconf":
                return " ".join(("--disable-network", "--disable-autodetect", "--disable-gpl",
                                 "--disable-nonfree", "--disable-shared"))
            if flag == "-L":
                return "GNU Lesser General Public License"
            return "  file\n  pipe\n  fd\n  https\n"

        def windows_output(args, **kwargs):
            if "-p" in args:
                return "    DLL Name: kernel32.dll\n"
            return output(args, **kwargs)

        with patch.object(video, "run", side_effect=windows_output):
            with self.assertRaises(ValueError):
                video.verify_binary(Path("ffmpeg.exe"), "win32")


if __name__ == "__main__":
    unittest.main()
