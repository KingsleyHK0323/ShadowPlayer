# Authored by: OpenAI-Codex_Ffmpeg52
# Modified by: OpenAI-Codex_FfmpegWinP
"""Build pinned FFmpeg command-line tools on GitHub-hosted x64 runners."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time
import urllib.parse
import urllib.request

VERSION = "8.0.4"
ARCHIVE = f"ffmpeg-{VERSION}.tar.xz"
SOURCE_URL = f"https://ffmpeg.org/releases/{ARCHIVE}"
# OpenAI-Codex_FfmpegPreflight52: pin only after the signed hosted preflight.
SOURCE_SHA256 = None
SIGNING_KEY_URL = "https://ffmpeg.org/ffmpeg-devel.asc"
SIGNING_FINGERPRINT = "FCF986EA15E6E293A5644F10B4322F04D67658D8"
REPOSITORY = "KingsleyHK0323/ShadowPlayer"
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
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_EXTRACTED = 512 * 1024 * 1024
WINDOWS_SYSTEM_DLL = frozenset({
    "advapi32.dll", "bcrypt.dll", "crypt32.dll", "gdi32.dll", "kernel32.dll",
    "msvcrt.dll", "ntdll.dll", "ole32.dll", "oleaut32.dll", "shell32.dll",
    "user32.dll", "ucrtbase.dll", "version.dll", "winmm.dll",
})


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def official_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(url)
    return (parsed.scheme == "https" and parsed.netloc in ("ffmpeg.org", "www.ffmpeg.org")
            and not parsed.query and not parsed.fragment
            and parsed.path in (f"/releases/{ARCHIVE}", f"/releases/{ARCHIVE}.asc", "/ffmpeg-devel.asc"))


class OfficialRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(official_url(newurl) and urllib.parse.urlsplit(newurl).path ==
                urllib.parse.urlsplit(req.full_url).path, "Untrusted source redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, destination: Path, limit: int) -> None:
    require(official_url(url), "Untrusted source URL")
    opener = urllib.request.build_opener(OfficialRedirect())
    with opener.open(url, timeout=90) as response, destination.open("xb") as output:
        require(official_url(response.geturl()), "Untrusted source response")
        total = 0
        deadline = time.monotonic() + 180
        while chunk := response.read(65536):
            require(time.monotonic() <= deadline, "Source download deadline exceeded")
            total += len(chunk)
            require(total <= limit, "Source download exceeds limit")
            output.write(chunk)
        require(total > 0, "Empty source download")


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args: list[str], *, cwd: Path | None = None, env: dict | None = None,
        timeout: int | None = None, stdin=subprocess.DEVNULL) -> str:
    result = subprocess.run(args, cwd=cwd, env=env, timeout=timeout, check=True, stdin=stdin,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace")
    return result.stdout


def primary_key_valid(listing: bytes, now: int) -> bool:
    """Require exactly one live, enabled primary key with the pinned fingerprint."""
    try:
        primaries = []
        waiting = False
        for line in listing.splitlines():
            fields = line.split(b":")
            if fields[0] == b"pub":
                if len(fields) < 12 or fields[1] in (b"r", b"e", b"d", b"i") or b"D" in fields[11]:
                    return False
                if fields[6] and (not fields[6].isdigit() or (int(fields[6]) != 0 and int(fields[6]) <= now)):
                    return False
                if waiting:
                    return False
                waiting = True
            elif fields[0] == b"sub":
                if waiting:
                    return False
            elif fields[0] == b"fpr" and waiting:
                if len(fields) < 10:
                    return False
                primaries.append(fields[9].decode("ascii"))
                waiting = False
        return not waiting and primaries == [SIGNING_FINGERPRINT]
    except (ValueError, UnicodeError):
        return False


def signature_state(status: bytes, now: int) -> str:
    """Return only a fixed diagnostic state from GnuPG machine status."""
    try:
        records = []
        for line in status.splitlines():
            if not line.startswith(b"[GNUPG:] "):
                return "invalid"
            fields = line[len(b"[GNUPG:] "):].split()
            if not fields:
                return "invalid"
            records.append(fields)
        tags = {fields[0] for fields in records}
        if tags & {b"REVKEYSIG", b"KEYREVOKED"}:
            return "revoked"
        if tags & {b"EXPSIG", b"EXPKEYSIG", b"KEYEXPIRED", b"SIGEXPIRED"}:
            return "expired"
        if tags & {b"BADSIG", b"ERRSIG", b"NO_PUBKEY", b"NODATA", b"FAILURE", b"ERROR", b"BADARMOR"}:
            return "bad-signature"
        valid = [fields for fields in records if fields[0] == b"VALIDSIG"]
        good = [fields for fields in records if fields[0] == b"GOODSIG"]
        if len(valid) != 1 or len(good) != 1 or len(valid[0]) not in (10, 11):
            return "invalid"
        fields = valid[0]
        signer = fields[1].decode("ascii")
        primary = fields[10].decode("ascii") if len(fields) == 11 else signer
        if not re.fullmatch(r"[0-9A-F]{40}", signer) or primary != SIGNING_FINGERPRINT:
            return "invalid"
        if (not fields[3].isdigit() or int(fields[3]) > now or not fields[4].isdigit()
                or (int(fields[4]) != 0 and int(fields[4]) <= now)
                or fields[8] not in (b"8", b"9", b"10", b"11") or fields[9] != b"00"):
            return "invalid"
        return "valid"
    except (ValueError, UnicodeError, IndexError):
        return "invalid"


def gpg_call(gpg: str, args: list[str], cwd: Path, label: str, status: bool = False) -> bytes:
    """Keep GnuPG output as bytes and discard stderr; never expose untrusted text."""
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in {"GNUPGHOME", "GPG_AGENT_INFO", "GPG_TTY", "GPGCONF", "GPG_AGENT_SOCK"}}
    try:
        result = subprocess.run([gpg, *args], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60, check=False)
    except subprocess.TimeoutExpired:
        raise StageFailure(label + "-timeout") from None
    except OSError:
        raise StageFailure(label + "-start") from None
    if len(result.stdout) > 262144:
        raise StageFailure(label + "-output")
    if result.returncode != 0:
        if status:
            state = signature_state(result.stdout, int(time.time()))
            if state in ("revoked", "expired", "bad-signature"):
                raise StageFailure("signature-status-" + state)
        category = {1: "exit-1", 2: "exit-2"}.get(result.returncode, "exit-other")
        raise StageFailure(label + "-" + category)
    return result.stdout


def verify_signature(archive: Path, signature: Path, key: Path, home: Path, gpg: str) -> None:
    require(archive.name == ARCHIVE and signature.name == ARCHIVE + ".asc" and key.name == "release-key.asc"
            and signature.parent == archive.parent and key.parent == archive.parent
            and home == archive.parent / "gnupg", "Unexpected signature inputs")
    home.mkdir(mode=0o700)
    # Relative names avoid MSYS path conversion and keep the keyring independent.
    base = ["--no-options", "--batch", "--no-tty", "--no-autostart", "--no-auto-key-retrieve",
            "--no-auto-check-trustdb", "--homedir", "gnupg"]
    gpg_call(gpg, [*base, "--import", key.name], archive.parent, "signature-import")
    listing = gpg_call(gpg, [*base, "--with-colons", "--fixed-list-mode", "--fingerprint", "--list-keys"],
                       archive.parent, "signature-key-list")
    if not primary_key_valid(listing, int(time.time())):
        raise StageFailure("signature-primary-invalid")
    status = gpg_call(gpg, [*base, "--status-fd", "1", "--verify", signature.name, archive.name],
                      archive.parent, "signature-check", status=True)
    state = signature_state(status, int(time.time()))
    if state != "valid":
        raise StageFailure("signature-status-" + state)


def extract_source(archive: Path, destination: Path) -> Path:
    """Extract only regular files and directories below the fixed release root."""
    root = f"ffmpeg-{VERSION}"
    seen = set()
    total = 0
    with tarfile.open(archive, "r:xz") as source:
        for member in source:
            name = member.name.rstrip("/")
            parts = name.split("/")
            require(parts[0] == root and all(p and p not in (".", "..") and
                    "\\" not in p and ":" not in p for p in parts), "Unsafe source path")
            require(name not in seen and len(seen) < 40000, "Duplicate or excessive source entries")
            seen.add(name)
            require(member.isdir() or member.isfile(), "Source links and special files are forbidden")
            target = destination.joinpath(*PurePosixPath(name).parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            total += member.size
            require(0 <= member.size <= MAX_EXTRACTED and total <= MAX_EXTRACTED,
                    "Source extraction exceeds limit")
            target.parent.mkdir(parents=True, exist_ok=True)
            incoming = source.extractfile(member)
            require(incoming is not None, "Missing source entry")
            with incoming, target.open("xb") as output:
                shutil.copyfileobj(incoming, output)
            target.chmod(member.mode & 0o755)
    require((destination / root / "configure").is_file(), "Missing FFmpeg configure")
    return destination / root


def hosted_context() -> tuple[Path, str]:
    require(os.environ.get("GITHUB_ACTIONS") == "true" and
            os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            os.environ.get("RUNNER_ARCH") == "X64" and
            os.environ.get("GITHUB_REPOSITORY") == REPOSITORY and
            os.environ.get("GITHUB_REF") == "refs/heads/Source_Code",
            "GitHub-hosted Source_Code x64 required")
    platform = sys.platform
    image = os.environ.get("ImageOS", "")
    require((platform == "win32" and image in ("win25", "win25-vs2026")) or
            (platform == "linux" and image == "ubuntu24"), "Unsupported hosted image")
    sha = os.environ.get("GITHUB_SHA", "")
    require(re.fullmatch(r"[0-9a-f]{40}", sha) is not None and
            run(["git", "rev-parse", "HEAD"], timeout=30).strip() == sha, "Checkout SHA mismatch")
    temp = Path(os.environ.get("RUNNER_TEMP", ""))
    require(temp.is_absolute() and temp.is_dir(), "Invalid runner temporary directory")
    for part in (temp, *temp.parents):
        info = part.lstat()
        require(not part.is_symlink() and not (getattr(info, "st_file_attributes", 0) & 0x400),
                "Linked runner temporary directory")
    return temp, platform


def compile_tools(source: Path, platform: str) -> dict:
    if platform == "linux":
        gcc, make = "/usr/bin/gcc", "/usr/bin/make"
        require(run([gcc, "-dumpmachine"]).strip() == "x86_64-linux-gnu", "Unexpected Linux compiler")
        run(["/bin/sh", "./configure", f"--cc={gcc}", *CONFIG], cwd=source)
        run([make, "-j4", "ffmpeg", "ffprobe"], cwd=source)
        compiler = run([gcc, "--version"]).splitlines()[0]
    else:
        # Fixed hosted MSYS2 tools are build-only and never part of the application PATH.
        bash = Path(r"C:\msys64\usr\bin\bash.exe")
        gcc = Path(r"C:\msys64\mingw64\bin\gcc.exe")
        require(bash.is_file() and gcc.is_file(), "Hosted MSYS2 mingw64 toolchain unavailable")
        require(run([str(gcc), "-dumpmachine"]).strip() == "x86_64-w64-mingw32",
                "Unexpected Windows compiler")
        shell = ('set -eu; export PATH=/mingw64/bin:/usr/bin; '
                 'cd "$(cygpath -u "$1")"; shift; '
                 '/usr/bin/bash ./configure --target-os=mingw32 --arch=x86_64 '
                 '--cc=/mingw64/bin/gcc --extra-ldflags=-static "$@"; /usr/bin/make -j4 ffmpeg.exe ffprobe.exe')
        run([str(bash), "--noprofile", "--norc", "-c", shell, "video-build", str(source), *CONFIG],
            env={**os.environ, "MSYSTEM": "MINGW64", "CHERE_INVOKING": "1"})
        compiler = run([str(gcc), "--version"]).splitlines()[0]
    require(len(compiler) <= 200 and "\n" not in compiler, "Invalid compiler identity")
    return {"compiler": compiler, "configure": list(CONFIG), "platform": platform}


def capability_names(report: str) -> set[str]:
    """Read FFmpeg's flagged component lists, including comma-separated formats."""
    names = set()
    for line in report.splitlines():
        fields = line.split()
        if len(fields) >= 2 and re.fullmatch(r"[A-Z.]{1,8}", fields[0]):
            names.update(fields[1].split(","))
    return names


def verify_binary(path: Path, platform: str) -> None:
    if platform == "linux":
        program = run(["/usr/bin/readelf", "-l", "-d", str(path)])
        needed = set(re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", program))
        require(needed <= {"libc.so.6", "libm.so.6", "libpthread.so.0", "libdl.so.2", "librt.so.1"},
                "Unexpected Linux runtime dependency")
    else:
        objdump = r"C:\msys64\mingw64\bin\objdump.exe"
        report = run([objdump, "-p", str(path)])
        dlls = re.findall(r"(?im)^\s*DLL Name:\s*(\S+)", report)
        require(bool(dlls) and all(name.lower() in WINDOWS_SYSTEM_DLL or
                name.lower().startswith(("api-ms-win-", "ext-ms-win-")) for name in dlls),
                "Unexpected Windows runtime dependency")
    version = run([str(path), "-version"])
    require(re.search(rf"(?m)^{re.escape(path.stem)} version {re.escape(VERSION)}(?:\s|$)", version)
            is not None, "Unexpected FFmpeg version")
    configuration = run([str(path), "-buildconf"])
    require(all(flag in configuration for flag in ("--disable-network", "--disable-autodetect",
                "--disable-gpl", "--disable-nonfree", "--disable-shared")) and
            not any(flag in configuration for flag in ("--enable-gpl", "--enable-nonfree",
                "--enable-network", "--enable-autodetect")), "Unsafe FFmpeg build configuration")
    license_text = run([str(path), "-L"])
    require("GNU Lesser General Public License" in license_text and
            "not legally redistributable" not in license_text.lower(), "Unexpected FFmpeg license")
    protocols = run([str(path), "-protocols"])
    entries = {line.strip() for line in protocols.splitlines()
               if line.startswith("  ") and line.strip()}
    require(entries == {"file", "pipe", "fd"}, "Unexpected FFmpeg protocols")

    decoders = capability_names(run([str(path), "-decoders"]))
    demuxers = capability_names(run([str(path), "-demuxers"]))
    require({"h264", "hevc", "vp8", "vp9", "av1", "mpeg4", "mjpeg", "rawvideo", "ffv1"} <= decoders,
            "Required FFmpeg decoders are missing")
    require({"mov", "mp4", "matroska", "webm", "avi", "rawvideo"} <= demuxers,
            "Required FFmpeg demuxers are missing")
    if path.stem == "ffmpeg":
        require({"rawvideo", "ffv1"} <= capability_names(run([str(path), "-encoders"])),
                "Required FFmpeg encoders are missing")
        require({"mov", "mp4", "matroska", "webm", "avi", "rawvideo"} <=
                capability_names(run([str(path), "-muxers"])), "Required FFmpeg muxers are missing")
        require({"testsrc", "testsrc2", "scale", "format"} <=
                capability_names(run([str(path), "-filters"])), "Required FFmpeg filters are missing")


# OpenAI-Codex_FfmpegPreflight52
def tail_moov(data: bytes) -> bool:
    """Check top-level atoms in a bounded synthetic MP4."""
    offset = 0
    atoms = []
    while offset + 8 <= len(data):
        size = int.from_bytes(data[offset:offset + 4], "big")
        if size < 8 or offset + size > len(data):
            return False
        atoms.append(data[offset + 4:offset + 8])
        offset += size
    return offset == len(data) and b"mdat" in atoms and b"moov" in atoms and atoms.index(b"mdat") < atoms.index(b"moov")


def smoke(ffmpeg: Path, ffprobe: Path, work: Path) -> None:
    fixture = work / "synthetic.mkv"
    run([str(ffmpeg), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=64x48:rate=2", "-frames:v", "2", "-c:v", "ffv1", str(fixture)])
    probe = json.loads(run([str(ffprobe), "-v", "error", "-select_streams", "v:0",
                           "-show_entries", "stream=codec_name,width,height", "-of", "json", str(fixture)]))
    require(probe.get("streams") == [{"codec_name": "ffv1", "width": 64, "height": 48}],
            "Synthetic video probe mismatch")
    rgb = work / "synthetic.rgb"
    run([str(ffmpeg), "-nostdin", "-v", "error", "-i", str(fixture), "-frames:v", "1",
         "-pix_fmt", "rgb24", "-f", "rawvideo", str(rgb)])
    require(rgb.stat().st_size == 64 * 48 * 3, "Synthetic RGB output size mismatch")
    mp4 = work / "synthetic-tail.mp4"
    run([str(ffmpeg), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
         "testsrc2=size=64x48:rate=2", "-frames:v", "2", "-c:v", "mpeg4", str(mp4)])
    require(mp4.stat().st_size <= 1048576 and tail_moov(mp4.read_bytes()), "Synthetic MP4 layout mismatch")
    # The inherited regular stdin is seekable; no path protocol is allowed for input.
    with mp4.open("rb") as incoming:
        report = json.loads(run([str(ffprobe), "-v", "error", "-protocol_whitelist", "fd",
                                 "-f", "mov", "-show_entries", "stream=codec_name,width,height",
                                 "-of", "json", "-i", "fd:"], stdin=incoming))
    require(report.get("streams") == [{"codec_name": "mpeg4", "width": 64, "height": 48}],
            "Synthetic seekable MP4 probe mismatch")
    decoded = work / "synthetic-tail.rgb"
    with mp4.open("rb") as incoming:
        run([str(ffmpeg), "-nostdin", "-v", "error", "-protocol_whitelist", "fd",
             "-f", "mov", "-i", "fd:", "-frames:v", "1", "-pix_fmt", "rgb24",
             "-f", "rawvideo", str(decoded)], stdin=incoming)
    require(decoded.stat().st_size == 64 * 48 * 3, "Synthetic seekable MP4 decode mismatch")


def copy_exclusive(source: Path, target: Path) -> None:
    require(source.is_file() and not source.is_symlink(), "Invalid build output")
    with source.open("rb") as incoming, target.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)


# OpenAI-Codex_FfmpegPreflight52
class StageFailure(Exception):
    """A fixed diagnostic code safe for hosted logs."""


def stage(code: str, operation, *args):
    try:
        return operation(*args)
    except StageFailure:
        raise
    except Exception:
        raise StageFailure(code) from None


def trusted_gpg(platform: str) -> str:
    paths = (("C:/Program Files/Git/usr/bin/gpg.exe",
              "C:/Program Files/GnuPG/bin/gpg.exe",
              "C:/Program Files (x86)/GnuPG/bin/gpg.exe",
              "C:/msys64/usr/bin/gpg.exe") if platform == "win32" else ("/usr/bin/gpg",))
    for name in paths:
        if Path(name).is_file():
            return name
    raise ValueError("Hosted GnuPG unavailable")


def check_toolchain(platform: str, gpg: str) -> None:
    """Check hosted build tools without printing environment values."""
    gpg_call(gpg, ["--no-options", "--version"], Path(gpg).parent, "gpg-version")
    if platform == "linux":
        require(run(["/usr/bin/gcc", "-dumpmachine"], timeout=60).strip() == "x86_64-linux-gnu",
                "Unexpected Linux compiler")
        run(["/usr/bin/make", "--version"], timeout=60)
    else:
        for tool in (r"C:\msys64\usr\bin\bash.exe", r"C:\msys64\usr\bin\make.exe",
                     r"C:\msys64\mingw64\bin\gcc.exe", r"C:\msys64\mingw64\bin\objdump.exe"):
            require(Path(tool).is_file(), "Hosted MSYS2 tool unavailable")
        require(run([r"C:\msys64\mingw64\bin\gcc.exe", "-dumpmachine"], timeout=60).strip() ==
                "x86_64-w64-mingw32", "Unexpected Windows compiler")
        run([r"C:\msys64\usr\bin\make.exe", "--version"], timeout=60)
        run([r"C:\msys64\mingw64\bin\objdump.exe", "--version"], timeout=60)


def toolchain_availability(platform: str) -> None:
    """Report availability only; signature verification remains the mandatory gate."""
    paths = ({"gcc": "C:/msys64/mingw64/bin/gcc.exe", "make": "C:/msys64/usr/bin/make.exe",
              "objdump": "C:/msys64/mingw64/bin/objdump.exe"} if platform == "win32" else
             {"gcc": "/usr/bin/gcc", "make": "/usr/bin/make", "objdump": "/usr/bin/objdump"})
    try:
        trusted_gpg(platform)
        gpg = 1
    except (OSError, ValueError):
        gpg = 0
    flags = " ".join(f"{name}={int(Path(path).is_file())}" for name, path in paths.items())
    print(f"VIDEO_TOOLCHAIN_AVAILABLE {flags} gpg={gpg}", file=sys.stderr, flush=True)


def preflight() -> None:
    temp, platform = stage("identity", hosted_context)
    stage("toolchain-availability", toolchain_availability, platform)
    work = temp / "shadowplayer-video-preflight"
    stage("temporary-directory", lambda: work.mkdir(mode=0o700))
    archive, signature, key = work / ARCHIVE, work / (ARCHIVE + ".asc"), work / "release-key.asc"
    stage("source-fetch", fetch, SOURCE_URL, archive, MAX_ARCHIVE)
    stage("signature-fetch", fetch, SOURCE_URL + ".asc", signature, 65536)
    stage("key-fetch", fetch, SIGNING_KEY_URL, key, 131072)
    gpg = stage("gpg-discovery", trusted_gpg, platform)
    stage("signature-verify", verify_signature, archive, signature, key, work / "gnupg", gpg)
    # Preflight never extracts, compiles or executes the source.
    print(stage("source-digest", digest, archive), flush=True)
    stage("toolchain", check_toolchain, platform, gpg)


def main() -> None:
    require(isinstance(SOURCE_SHA256, str) and re.fullmatch(r"[0-9a-f]{64}", SOURCE_SHA256) is not None,
            "FFmpeg source SHA-256 has not been pinned")
    temp, platform = hosted_context()
    gpg = trusted_gpg(platform)
    check_toolchain(platform, gpg)
    work = temp / "shadowplayer-video-build"
    output = temp / "shadowplayer-video-tools"
    work.mkdir(mode=0o700)
    output.mkdir(mode=0o700)
    archive, signature, key = work / ARCHIVE, work / (ARCHIVE + ".asc"), work / "release-key.asc"
    for url, path, limit in ((SOURCE_URL, archive, MAX_ARCHIVE),
                             (SOURCE_URL + ".asc", signature, 65536), (SIGNING_KEY_URL, key, 131072)):
        fetch(url, path, limit)
    require(digest(archive) == SOURCE_SHA256, "FFmpeg source SHA-256 mismatch")
    verify_signature(archive, signature, key, work / "gnupg", gpg)
    source = extract_source(archive, work)
    build_info = compile_tools(source, platform)
    suffix = ".exe" if platform == "win32" else ""
    hashes = {}
    for name in ("ffmpeg", "ffprobe"):
        binary = output / (name + suffix)
        copy_exclusive(source / (name + suffix), binary)
        if platform == "linux":
            binary.chmod(0o755)
        verify_binary(binary, platform)
        hashes[name] = digest(binary)
    smoke(output / ("ffmpeg" + suffix), output / ("ffprobe" + suffix), work)
    evidence = output / "source"
    evidence.mkdir()
    for item in (archive, signature, key):
        copy_exclusive(item, evidence / item.name)
    for name in ("COPYING.LGPLv2.1", "LICENSE.md", "CREDITS"):
        copy_exclusive(source / name, evidence / name)
    manifest = {"schema": 1, "version": VERSION, "source_url": SOURCE_URL,
                "source_sha256": SOURCE_SHA256, "signing_fingerprint": SIGNING_FINGERPRINT,
                "source_modified": False, "build": build_info, "binary_sha256": hashes,
                "license": "LGPL-2.1-or-later", "authored_by": "OpenAI-Codex_Ffmpeg52"}
    with (output / "build-info.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, indent=2, sort_keys=True)
        stream.write("\n")
    env_path = Path(os.environ["GITHUB_ENV"])
    require(env_path.is_absolute() and env_path.resolve().is_relative_to(temp.resolve())
            and "\n" not in str(output) and "\r" not in str(output), "Invalid hosted handoff")
    # Open only the runner-provided command file. No application runtime PATH changes.
    with env_path.open("a", encoding="utf-8", newline="\n") as stream:
        stream.write(f"SHADOWPLAYER_VIDEO_TOOLS={output}\n")
        stream.write(f"SHADOWPLAYER_FFMPEG_SHA256={hashes['ffmpeg']}\n")
        stream.write(f"SHADOWPLAYER_FFPROBE_SHA256={hashes['ffprobe']}\n")
        stream.write(f"SHADOWPLAYER_VIDEO_SOURCE_SHA256={SOURCE_SHA256}\n")
    print(f"VIDEO_TOOLS_OK version={VERSION} ffmpeg_sha256={hashes['ffmpeg']} ffprobe_sha256={hashes['ffprobe']}")


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--preflight"]:
            preflight()
        else:
            require(not sys.argv[1:], "Unexpected arguments")
            main()
    except StageFailure as error:
        print(f"VIDEO_TOOLS_FAILED stage={error.args[0]}", file=sys.stderr)
        sys.exit(1)
    except Exception:
        print("VIDEO_TOOLS_FAILED stage=build", file=sys.stderr)
        sys.exit(1)
