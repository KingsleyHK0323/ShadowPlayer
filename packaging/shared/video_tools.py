"""Stage and verify the fixed FFmpeg bundle without executing it.

OpenAI-Codex_VideoPackLinux
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import stat
import tarfile

VERSION = "8.0.4"
SOURCE_SHA256 = "4ac09a40b68b0d5328c195b264ed92021d821bfc26dfba80c3be25c47aec2e3a"
SIGNING_FINGERPRINT = "FCF986EA15E6E293A5644F10B4322F04D67658D8"
SOURCE_URL = "https://ffmpeg.org/releases/ffmpeg-8.0.4.tar.xz"
ARCHIVE = "ffmpeg-8.0.4.tar.xz"
EVIDENCE = (ARCHIVE, ARCHIVE + ".asc", "release-key.asc", "COPYING.LGPLv2.1", "LICENSE.md", "CREDITS")
LICENSE_FILES = EVIDENCE[3:]
CONFIG = (
    "--disable-autodetect", "--disable-network", "--disable-gpl", "--disable-nonfree",
    "--disable-version3", "--disable-shared", "--enable-static", "--disable-doc",
    "--disable-debug", "--disable-ffplay", "--disable-x86asm", "--disable-indevs",
    "--disable-outdevs", "--disable-everything", "--enable-ffmpeg", "--enable-ffprobe",
    "--enable-avcodec", "--enable-avformat", "--enable-avfilter", "--enable-avdevice",
    "--enable-swscale", "--enable-swresample", "--enable-indev=lavfi",
    "--enable-protocol=file,pipe,fd", "--enable-demuxer=mov,matroska,avi,rawvideo,ivf,m4v",
    "--enable-muxer=mov,mp4,matroska,webm,avi,rawvideo,ivf,m4v",
    "--enable-decoder=h264,hevc,vp8,vp9,av1,mpeg4,mjpeg,rawvideo,ffv1,wrapped_avframe",
    "--enable-parser=h264,hevc,vp8,vp9,av1,mpeg4video,mjpeg",
    "--enable-encoder=rawvideo,ffv1,mpeg4,mjpeg",
    "--enable-filter=testsrc,testsrc2,format,scale,null,trim,setpts,showinfo,crop,drawbox,transpose",
)
WINDOWS_CONFIG = ("--target-os=mingw32", "--arch=x86_64", "--cc=/ucrt64/bin/gcc", "--extra-ldflags=-static")
MAX_BINARY = 128 * 1024 * 1024
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_EXTRACTED = 512 * 1024 * 1024
MAX_LICENSE = 4 * 1024 * 1024
MAX_INFO = 64 * 1024
LIMITS = {ARCHIVE: MAX_ARCHIVE, ARCHIVE + ".asc": 65536, "release-key.asc": 131072,
          **{name: MAX_LICENSE for name in LICENSE_FILES}}


class VideoToolsError(ValueError):
    """The fixed video bundle is missing, unsafe or inconsistent."""


def _require(condition):
    if not condition:
        raise VideoToolsError("invalid_video_tools")


def _absolute(path):
    _require(isinstance(path, Path) and path.is_absolute() and ".." not in path.parts
             and "\0" not in str(path) and not str(path).startswith(("//", "\\\\")))
    return path


def _reparse(info):
    return bool(getattr(info, "st_file_attributes", 0) & 0x400) or stat.S_ISLNK(info.st_mode)


def _directory(path):
    path = _absolute(path)
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        _require(stat.S_ISDIR(info.st_mode) and not _reparse(info))
    return path


def _stamp(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink


@contextmanager
def _open(path, limit):
    _directory(path.parent)
    before = path.lstat()
    _require(stat.S_ISREG(before.st_mode) and not _reparse(before) and before.st_nlink == 1
             and before.st_ino != 0 and 0 < before.st_size <= limit)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        _require(_stamp(os.fstat(stream.fileno())) == _stamp(before))
        yield stream
        _require(_stamp(os.fstat(stream.fileno())) == _stamp(before))
    _directory(path.parent)
    _require(_stamp(path.lstat()) == _stamp(before))


def _read(path, limit):
    with _open(path, limit) as stream:
        data = stream.read(limit + 1)
    _require(0 < len(data) <= limit)
    return data


def _hash_stream(stream, limit):
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(1024 * 1024):
        size += len(chunk)
        _require(size <= limit)
        digest.update(chunk)
    _require(size > 0)
    return digest.hexdigest()


def _digest(path, limit):
    with _open(path, limit) as stream:
        return _hash_stream(stream, limit)


def _sha(value):
    return type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value)


def _names(directory, expected):
    _directory(directory)
    found = set()
    for path in directory.iterdir():
        _require(path.name in expected and path.name not in found)
        found.add(path.name)
    _require(found == set(expected))


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result)
        result[key] = value
    return result


def _json(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=_pairs,
                      parse_constant=lambda _: _require(False))


def _armor(data, label):
    lines = data.decode("ascii").splitlines()
    _require(len(lines) >= 4 and lines[0] == f"-----BEGIN PGP {label}-----"
             and lines[-1] == f"-----END PGP {label}-----")
    index = 1
    while index < len(lines) and lines[index]:
        _require(":" in lines[index])
        index += 1
    _require(index < len(lines) - 2)
    payload = lines[index + 1:-1]
    checksum = None
    if payload and payload[-1].startswith("="):
        checksum = base64.b64decode(payload.pop()[1:], validate=True)
        _require(len(checksum) == 3)
    raw = base64.b64decode("".join(payload), validate=True)
    _require(bool(raw))
    if checksum is not None:
        crc = 0xB704CE
        for byte in raw:
            crc ^= byte << 16
            for _ in range(8):
                crc <<= 1
                if crc & 0x1000000:
                    crc ^= 0x1864CFB
        _require((crc & 0xFFFFFF).to_bytes(3, "big") == checksum)
    return raw


def _packets(data):
    offset = 0
    count = 0
    while offset < len(data):
        count += 1
        _require(count <= 1024)
        header = data[offset]
        offset += 1
        _require(header & 0x80 and offset < len(data))
        if header & 0x40:
            tag = header & 0x3F
            first = data[offset]
            offset += 1
            if first < 192:
                size = first
            elif first < 224:
                _require(offset < len(data))
                size = ((first - 192) << 8) + data[offset] + 192
                offset += 1
            else:
                _require(first == 255 and offset + 4 <= len(data))
                size = int.from_bytes(data[offset:offset + 4], "big")
                offset += 4
        else:
            tag = (header >> 2) & 0x0F
            length_type = header & 3
            _require(length_type != 3)
            width = (1, 2, 4)[length_type]
            _require(offset + width <= len(data))
            size = int.from_bytes(data[offset:offset + width], "big")
            offset += width
        _require(0 < size <= len(data) - offset)
        yield tag, data[offset:offset + size]
        offset += size


def _evidence_keys(source):
    signature = _armor(_read(source / (ARCHIVE + ".asc"), LIMITS[ARCHIVE + ".asc"]), "SIGNATURE")
    packets = list(_packets(signature))
    _require(len(packets) == 1 and packets[0][0] == 2)
    key = _armor(_read(source / "release-key.asc", LIMITS["release-key.asc"]), "PUBLIC KEY BLOCK")
    primary = [body for tag, body in _packets(key) if tag == 6]
    _require(len(primary) == 1 and primary[0][0] == 4 and len(primary[0]) <= 65535)
    # OpenPGP v4 fingerprints use SHA-1 by definition.
    fingerprint = hashlib.sha1(b"\x99" + len(primary[0]).to_bytes(2, "big") + primary[0]).hexdigest().upper()
    _require(fingerprint == SIGNING_FINGERPRINT)


def _archive_licenses(source):
    archive = source / ARCHIVE
    licenses = {name: _read(source / name, MAX_LICENSE) for name in LICENSE_FILES}
    wanted = {f"ffmpeg-{VERSION}/{name}": value for name, value in licenses.items()}
    seen, found, total = set(), set(), 0
    with _open(archive, MAX_ARCHIVE) as stream:
        _require(_hash_stream(stream, MAX_ARCHIVE) == SOURCE_SHA256)
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r|xz") as tar:
            for member in tar:
                name = member.name.rstrip("/")
                parts = name.split("/")
                _require(parts[0] == f"ffmpeg-{VERSION}" and all(
                    part and part not in (".", "..") and "\\" not in part and ":" not in part for part in parts))
                _require(name not in seen and len(seen) < 40000 and (member.isdir() or member.isfile()))
                seen.add(name)
                _require(0 <= member.size <= MAX_EXTRACTED)
                total += member.size
                _require(total <= MAX_EXTRACTED)
                if name in wanted:
                    _require(member.isfile() and member.size == len(wanted[name]))
                    incoming = tar.extractfile(member)
                    _require(incoming is not None)
                    with incoming:
                        _require(incoming.read(MAX_LICENSE + 1) == wanted[name])
                    found.add(name)
    _require(found == set(wanted))


def _binary(path, platform):
    with _open(path, MAX_BINARY) as stream:
        header = stream.read(64)
        if platform == "linux":
            _require(len(header) == 64 and header[:6] == b"\x7fELF\x02\x01"
                     and int.from_bytes(header[16:18], "little") in (2, 3)
                     and int.from_bytes(header[18:20], "little") == 62
                     and bool(os.fstat(stream.fileno()).st_mode & 0o111))
        else:
            _require(len(header) == 64 and header[:2] == b"MZ")
            offset = int.from_bytes(header[60:64], "little")
            _require(64 <= offset <= 65536)
            stream.seek(offset)
            pe = stream.read(26)
            _require(len(pe) == 26 and pe[:4] == b"PE\0\0" and pe[4:6] == b"\x64\x86"
                     and pe[24:26] == b"\x0b\x02"
                     and int.from_bytes(pe[22:24], "little") & 0x0002
                     and not int.from_bytes(pe[22:24], "little") & 0x2000)
        stream.seek(0)
        return _hash_stream(stream, MAX_BINARY)


def _verify(tools, platform, expected):
    _require(platform in ("win32", "linux"))
    if expected is not None:
        _require(type(expected) is dict and all(_sha(expected.get(name)) for name in ("ffmpeg", "ffprobe")))
    suffix = ".exe" if platform == "win32" else ""
    _names(tools, ("ffmpeg" + suffix, "ffprobe" + suffix, "build-info.json", "source"))
    source = tools / "source"
    _names(source, EVIDENCE)
    for name in EVIDENCE:
        with _open(source / name, LIMITS[name]):
            pass
    info = _json(_read(tools / "build-info.json", MAX_INFO))
    _require(type(info) is dict and set(info) == {
        "schema", "version", "source_url", "source_sha256", "signing_fingerprint", "source_modified",
        "build", "binary_sha256", "license", "authored_by"})
    _require(type(info["schema"]) is int and info["schema"] == 1 and info["version"] == VERSION
             and info["source_url"] == SOURCE_URL and info["source_sha256"] == SOURCE_SHA256
             and info["signing_fingerprint"] == SIGNING_FINGERPRINT and info["source_modified"] is False
             and info["license"] == "LGPL-2.1-or-later" and info["authored_by"] == "OpenAI-Codex_Ffmpeg52")
    build = info["build"]
    _require(type(build) is dict and set(build) == {"compiler", "configure", "platform"}
             and build["platform"] == platform and type(build["compiler"]) is str
             and 0 < len(build["compiler"]) <= 200
             and all(32 <= ord(c) < 127 for c in build["compiler"])
             and build["configure"] == list((WINDOWS_CONFIG if platform == "win32" else ()) + CONFIG))
    hashes = info["binary_sha256"]
    _require(type(hashes) is dict and set(hashes) == {"ffmpeg", "ffprobe"}
             and all(_sha(value) for value in hashes.values()))
    for name in ("ffmpeg", "ffprobe"):
        actual = _binary(tools / (name + suffix), platform)
        _require(actual == hashes[name] and (expected is None or actual == expected[name]))
    _evidence_keys(source)
    _archive_licenses(source)
    return dict(hashes)


def verify_video_tools(app_root: Path, *, platform: str, expected: dict[str, str] | None = None) -> dict[str, str]:
    """Verify the installed files without executing any bundled program."""
    try:
        return _verify(_directory(app_root) / "VideoTools", platform, expected)
    except (OSError, ValueError, TypeError, UnicodeError, tarfile.TarError, EOFError):
        raise VideoToolsError("invalid_video_tools") from None


def _copy(source, target, limit, executable):
    _directory(target.parent)
    with _open(source, limit) as incoming, target.open("xb") as outgoing:
        size = 0
        while chunk := incoming.read(1024 * 1024):
            size += len(chunk)
            _require(size <= limit)
            _require(outgoing.write(chunk) == len(chunk))
        _require(size > 0)
        outgoing.flush()
        if os.name == "posix":
            os.fchmod(outgoing.fileno(), 0o755 if executable else 0o644)
        os.fsync(outgoing.fileno())


def stage_video_tools(app_root: Path, runner_temp: Path, *, platform: str) -> None:
    """Exclusively stage the verified hosted output into the build payload."""
    try:
        _require(platform in ("win32", "linux"))
        runner_temp = _directory(runner_temp)
        _require(os.environ.get("RUNNER_TEMP") == str(runner_temp))
        app_root = _directory(app_root)
        _require(app_root != runner_temp and app_root.is_relative_to(runner_temp))
        source = runner_temp / "shadowplayer-video-tools"
        _require(os.environ.get("SHADOWPLAYER_VIDEO_TOOLS") == str(source)
                 and os.environ.get("SHADOWPLAYER_VIDEO_SOURCE_SHA256") == SOURCE_SHA256)
        expected = {"ffmpeg": os.environ.get("SHADOWPLAYER_FFMPEG_SHA256"),
                    "ffprobe": os.environ.get("SHADOWPLAYER_FFPROBE_SHA256")}
        _verify(source, platform, expected)
        suffix = ".exe" if platform == "win32" else ""
        target = app_root / "VideoTools"
        target.mkdir(mode=0o755)
        _directory(target)
        for name in ("ffmpeg", "ffprobe"):
            _copy(source / (name + suffix), target / (name + suffix), MAX_BINARY, True)
        _copy(source / "build-info.json", target / "build-info.json", MAX_INFO, False)
        (target / "source").mkdir(mode=0o755)
        for name in EVIDENCE:
            _copy(source / "source" / name, target / "source" / name, LIMITS[name], False)
        verify_video_tools(app_root, platform=platform, expected=expected)
    except (OSError, ValueError, TypeError, UnicodeError, tarfile.TarError, EOFError):
        raise VideoToolsError("invalid_video_tools") from None
