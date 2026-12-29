"""Synthetic checks for the fixed video tools bundle. OpenAI-Codex_VideoPackLinux."""

import base64
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

SHARED = Path(__file__).resolve().parents[3] / "packaging" / "shared" / "video_tools.py"
spec = importlib.util.spec_from_file_location("shadowplayer_test_video_tools", SHARED)
if spec is None or spec.loader is None:
    raise ImportError("The shared video tools verifier is unavailable.")
tools = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tools)


def armor(label, packet):
    return (f"-----BEGIN PGP {label}-----\n\n".encode("ascii") + base64.b64encode(packet)
            + f"\n-----END PGP {label}-----\n".encode("ascii"))


def packet(tag, body):
    return bytes((0xC0 | tag, len(body))) + body


def binary(platform):
    if platform == "linux":
        data = bytearray(64)
        data[:6] = b"\x7fELF\x02\x01"
        data[16:20] = b"\x02\x00\x3e\x00"
    else:
        data = bytearray(90)
        data[:2] = b"MZ"
        data[60:64] = (64).to_bytes(4, "little")
        data[64:68] = b"PE\0\0"
        data[68:70] = b"\x64\x86"
        data[86:88] = b"\x02\x00"
        data[88:90] = b"\x0b\x02"
    return bytes(data)


class VideoToolsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.runner = Path(temp.name).resolve()
        self.app = self.runner / "payload"
        self.app.mkdir()
        self.source = self.runner / "shadowplayer-video-tools"
        (self.source / "source").mkdir(parents=True)
        self.platform = "win32" if os.name == "nt" else "linux"
        evidence = self.source / "source"
        licenses = {name: ("Synthetic license " + name).encode() for name in tools.LICENSE_FILES}
        archive = evidence / tools.ARCHIVE
        with tarfile.open(archive, "w:xz") as tar:
            for name, data in licenses.items():
                item = tarfile.TarInfo("ffmpeg-" + tools.VERSION + "/" + name)
                item.size = len(data)
                tar.addfile(item, io.BytesIO(data))
        for name, data in licenses.items():
            (evidence / name).write_bytes(data)
        primary = b"\x04synthetic-public-key"
        (evidence / "release-key.asc").write_bytes(armor("PUBLIC KEY BLOCK", packet(6, primary)))
        (evidence / (tools.ARCHIVE + ".asc")).write_bytes(armor("SIGNATURE", packet(2, b"synthetic")))
        self.source_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.fingerprint = hashlib.sha1(b"\x99" + len(primary).to_bytes(2, "big") + primary).hexdigest().upper()
        for key, value in (("SOURCE_SHA256", self.source_sha), ("SIGNING_FINGERPRINT", self.fingerprint)):
            mock = patch.object(tools, key, value)
            mock.start()
            self.addCleanup(mock.stop)
        suffix = ".exe" if self.platform == "win32" else ""
        self.hashes = {}
        for name in ("ffmpeg", "ffprobe"):
            data = binary(self.platform) + name.encode()
            path = self.source / (name + suffix)
            path.write_bytes(data)
            path.chmod(0o755)
            self.hashes[name] = hashlib.sha256(data).hexdigest()
        info = {"schema": 1, "version": tools.VERSION, "source_url": tools.SOURCE_URL,
                "source_sha256": self.source_sha, "signing_fingerprint": self.fingerprint,
                "source_modified": False, "license": "LGPL-2.1-or-later",
                "authored_by": "OpenAI-Codex_Ffmpeg52", "binary_sha256": self.hashes,
                "build": {"platform": self.platform, "compiler": "synthetic compiler",
                          "configure": list((tools.WINDOWS_CONFIG if self.platform == "win32" else ())
                                            + tools.CONFIG)}}
        (self.source / "build-info.json").write_text(json.dumps(info), encoding="utf-8")
        env = {"RUNNER_TEMP": str(self.runner), "SHADOWPLAYER_VIDEO_TOOLS": str(self.source),
               "SHADOWPLAYER_FFMPEG_SHA256": self.hashes["ffmpeg"],
               "SHADOWPLAYER_FFPROBE_SHA256": self.hashes["ffprobe"],
               "SHADOWPLAYER_VIDEO_SOURCE_SHA256": self.source_sha}
        mock = patch.dict(os.environ, env)
        mock.start()
        self.addCleanup(mock.stop)

    def test_stage_and_verify_without_running_tools(self):
        tools.stage_video_tools(self.app, self.runner, platform=self.platform)
        self.assertEqual(tools.verify_video_tools(self.app, platform=self.platform, expected=self.hashes), self.hashes)
        with self.assertRaises(tools.VideoToolsError):
            tools.stage_video_tools(self.app, self.runner, platform=self.platform)
        with self.assertRaises(tools.VideoToolsError):
            tools.verify_video_tools(self.app, platform=self.platform, expected={"ffmpeg": "0" * 64,
                                                                                 "ffprobe": self.hashes["ffprobe"]})
        other = "linux" if self.platform == "win32" else "win32"
        with self.assertRaises(tools.VideoToolsError):
            tools.verify_video_tools(self.app, platform=other)

    def test_stage_requires_exact_handoff_and_new_destination(self):
        for key, value in (("SHADOWPLAYER_VIDEO_TOOLS", str(self.runner)),
                           ("SHADOWPLAYER_VIDEO_SOURCE_SHA256", "0" * 64),
                           ("SHADOWPLAYER_FFMPEG_SHA256", "A" * 64),
                           ("RUNNER_TEMP", str(self.app))):
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaises(tools.VideoToolsError):
                    tools.stage_video_tools(self.app, self.runner, platform=self.platform)
                self.assertFalse((self.app / "VideoTools").exists())
        (self.app / "VideoTools").mkdir()
        with self.assertRaises(tools.VideoToolsError):
            tools.stage_video_tools(self.app, self.runner, platform=self.platform)
        self.assertEqual(list((self.app / "VideoTools").iterdir()), [])

    def test_rejects_changed_binary_license_and_extra_entries(self):
        tools.stage_video_tools(self.app, self.runner, platform=self.platform)
        bundle = self.app / "VideoTools"
        suffix = ".exe" if self.platform == "win32" else ""
        path = bundle / ("ffmpeg" + suffix)
        original = path.read_bytes()
        path.write_bytes(original + b"changed")
        with self.assertRaises(tools.VideoToolsError):
            tools.verify_video_tools(self.app, platform=self.platform)
        path.write_bytes(original)
        license_path = bundle / "source" / tools.LICENSE_FILES[0]
        license_path.write_bytes(b"changed")
        with self.assertRaises(tools.VideoToolsError):
            tools.verify_video_tools(self.app, platform=self.platform)
        license_path.write_bytes((self.source / "source" / tools.LICENSE_FILES[0]).read_bytes())
        (bundle / "unexpected").write_bytes(b"extra")
        with self.assertRaises(tools.VideoToolsError):
            tools.verify_video_tools(self.app, platform=self.platform)

    def test_rejects_manifest_and_key_tampering(self):
        info_path = self.source / "build-info.json"
        original = info_path.read_bytes()
        info = json.loads(original)
        info["build"]["configure"].append("--enable-network")
        info_path.write_text(json.dumps(info), encoding="utf-8")
        with self.assertRaises(tools.VideoToolsError):
            tools.stage_video_tools(self.app, self.runner, platform=self.platform)
        info_path.write_bytes(original)
        key = self.source / "source" / "release-key.asc"
        key.write_bytes(armor("PUBLIC KEY BLOCK", packet(6, b"\x04different")))
        with self.assertRaises(tools.VideoToolsError):
            tools.stage_video_tools(self.app, self.runner, platform=self.platform)
        self.assertFalse((self.app / "VideoTools").exists())

    def test_rejects_hardlinks_and_wrong_architecture(self):
        suffix = ".exe" if self.platform == "win32" else ""
        path = self.source / ("ffmpeg" + suffix)
        link = self.runner / "linked"
        try:
            os.link(path, link)
        except OSError:
            self.skipTest("Hard links are unavailable.")
        with self.assertRaises(tools.VideoToolsError):
            tools.stage_video_tools(self.app, self.runner, platform=self.platform)
        link.unlink()
        path.write_bytes(binary("linux" if self.platform == "win32" else "win32"))
        with self.assertRaises(tools.VideoToolsError):
            tools.stage_video_tools(self.app, self.runner, platform=self.platform)

    @unittest.skipIf(os.name != "posix", "POSIX executable modes are required.")
    def test_linux_requires_executable_mode(self):
        (self.source / "ffprobe").chmod(0o644)
        with self.assertRaises(tools.VideoToolsError):
            tools.stage_video_tools(self.app, self.runner, platform="linux")

    def test_rejects_linked_directory(self):
        linked = self.runner / "linked-dir"
        try:
            linked.symlink_to(self.source, target_is_directory=True)
        except OSError:
            self.skipTest("Directory links are unavailable.")
        with self.assertRaises(tools.VideoToolsError):
            tools.verify_video_tools(linked.parent, platform=self.platform, expected=self.hashes)
        with self.assertRaises(tools.VideoToolsError):
            tools._directory(linked)


if __name__ == "__main__":
    unittest.main()
