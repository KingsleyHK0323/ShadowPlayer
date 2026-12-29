# Authored by: OpenAI-Codex_Ffmpeg52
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
        self.assertTrue(video.valid_signer("[GNUPG:] VALIDSIG " + video.SIGNING_FINGERPRINT + " rest"))
        self.assertFalse(video.valid_signer("[GNUPG:] GOODSIG " + video.SIGNING_FINGERPRINT))
        self.assertFalse(video.valid_signer("[GNUPG:] VALIDSIG " + "A" * 40 + " rest"))
        self.assertTrue(video.valid_signer("[GNUPG:] VALIDSIG " + "A" * 40 + " " + video.SIGNING_FINGERPRINT))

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
