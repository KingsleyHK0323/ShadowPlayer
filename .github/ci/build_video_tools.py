# Authored by: OpenAI-Codex_Ffmpeg52
# Modified by: OpenAI-Codex_FfmpegWinP
# Modified by: OpenAI-Codex_FfmpegBuildQ
# Modified by: OpenAI-Codex_FfmpegBuildQ (fixed hosted diagnostics)
# Modified by: OpenAI-Codex_FfmpegRepair
# Modified by: OpenAI-Codex_FfmpegTiming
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
import struct
import subprocess
import sys
import tarfile
import time
import urllib.parse
import urllib.request

VERSION = "8.0.4"
PILLOW_VERSION = "13.0.0"  # Matches the Windows build requirements pin.
ARCHIVE = f"ffmpeg-{VERSION}.tar.xz"
SOURCE_URL = f"https://ffmpeg.org/releases/{ARCHIVE}"
# OpenAI-Codex_FfmpegBuildQ: matched signed Windows and Linux preflights.
SOURCE_SHA256 = "4ac09a40b68b0d5328c195b264ed92021d821bfc26dfba80c3be25c47aec2e3a"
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
# OpenAI-Codex_FfmpegBuildQ: format, demuxer, muxer and decoded codec.
SYNTHETIC_CASES = (("mp4", "mov", "mp4", "mpeg4"), ("mov", "mov", "mov", "mpeg4"),
                   ("mkv", "matroska", "matroska", "ffv1"), ("avi", "avi", "avi", "mpeg4"),
                   ("webm", "matroska", "webm", "vp8"))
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


def windows_toolchain() -> dict[str, Path]:
    """Resolve only the MSYS2 installation created in this runner's temporary directory."""
    root = Path(os.environ.get("SHADOWPLAYER_MSYS2", ""))
    expected = Path(os.environ["RUNNER_TEMP"]) / "msys64"
    require(root.is_absolute() and root == expected, "Unexpected MSYS2 location")
    tools = {"bash": root / "usr/bin/bash.exe", "make": root / "usr/bin/make.exe",
             "gcc": root / "ucrt64/bin/gcc.exe", "objdump": root / "ucrt64/bin/objdump.exe",
             "pkgconf": root / "usr/bin/pkgconf.exe"}
    for path in tools.values():
        for part in (path, *path.parents):
            info = part.lstat()
            require(not part.is_symlink() and not (getattr(info, "st_file_attributes", 0) & 0x400),
                    "Linked MSYS2 tool")
        require(stat.S_ISREG(path.lstat().st_mode), "Missing MSYS2 tool")
    return tools


def compile_tools(source: Path, platform: str) -> dict:
    platform_flags = []
    if platform == "linux":
        gcc, make = "/usr/bin/gcc", "/usr/bin/make"
        check("linux-gcc-target", stage("linux-gcc-target", run, [gcc, "-dumpmachine"]).strip()
              == "x86_64-linux-gnu")
        stage("linux-configure", lambda: run(["/bin/sh", "./configure", f"--cc={gcc}", *CONFIG],
                                            cwd=source, timeout=5400))
        stage("linux-make", lambda: run([make, "-j4", "ffmpeg", "ffprobe"], cwd=source, timeout=5400))
        compiler = stage("linux-compiler-version", run, [gcc, "--version"]).splitlines()
    else:
        tools = stage("windows-toolchain-path", windows_toolchain)
        gcc = str(tools["gcc"])
        check("windows-gcc-target", stage("windows-gcc-target", run, [gcc, "-dumpmachine"]).strip()
              == "x86_64-w64-mingw32")
        platform_flags = ["--target-os=mingw32", "--arch=x86_64",
                          "--cc=/ucrt64/bin/gcc", "--extra-ldflags=-static"]
        prefix = ('set -eu; export PATH=/ucrt64/bin:/usr/bin; '
                  'cd "$(/usr/bin/cygpath -u "$1")"; shift; ')
        child_env = {**os.environ, "MSYSTEM": "UCRT64", "CHERE_INVOKING": "1",
                     "PATH": os.pathsep.join((str(tools["gcc"].parent), str(tools["bash"].parent)))}
        bash = [str(tools["bash"]), "--noprofile", "--norc", "-c"]
        stage("windows-configure", lambda: run([*bash, prefix + '/usr/bin/bash ./configure "$@"',
              "video-configure", str(source), *platform_flags, *CONFIG], env=child_env, timeout=5400))
        stage("windows-make", lambda: run([*bash, prefix + "/usr/bin/make -j4 ffmpeg.exe ffprobe.exe",
              "video-make", str(source)], env=child_env, timeout=5400))
        compiler = stage("windows-compiler-version", lambda: run([gcc, "--version"], env=child_env)).splitlines()
    check("compiler-identity", bool(compiler) and len(compiler[0]) <= 200)
    return {"compiler": compiler[0], "configure": [*platform_flags, *CONFIG], "platform": platform}


def capability_names(report: str) -> set[str]:
    """Read FFmpeg's flagged component lists, including comma-separated formats."""
    names = set()
    for line in report.splitlines():
        fields = line.split()
        if len(fields) >= 2 and re.fullmatch(r"[A-Z.]{1,8}", fields[0]):
            names.update(fields[1].split(","))
    return names


def protocol_schema(report: str) -> bool:
    """Require exactly the local protocols in both FFmpeg protocol sections."""
    if not isinstance(report, str) or len(report) > 16384:
        return False
    sections = {}
    current = None
    for line in report.splitlines():
        value = line.strip()
        if not value or value == "Supported file protocols:":
            continue
        if value in ("Input:", "Output:"):
            if value in sections:
                return False
            current = value
            sections[current] = set()
        elif current is None or not line.startswith("  ") or not re.fullmatch(r"[a-z0-9_]+", value):
            return False
        elif value in sections[current]:
            return False
        else:
            sections[current].add(value)
    allowed = {"file", "pipe", "fd"}
    return sections == {"Input:": allowed, "Output:": allowed}


def lgpl21_or_later(text: str) -> bool:
    """Require the complete FFmpeg LGPL 2.1-or-later grant, without conflicting terms."""
    normalized = " ".join(text.split()).casefold()
    grant = ("under the terms of the gnu lesser general public license as published by the free software "
             "foundation; either version 2.1 of the license, or (at your option) any later version")
    forbidden = (r"\bgnu (?:affero )?general public license\b|\b(?:a?gpl)(?:[-\s]*v?\d+(?:\.\d+)?)?\b|"
                 r"\b(?:version\s*3(?:\.0)?|(?:a?gpl|lgpl)[-\s]*v?3(?:\.0)?)\b|"
                 r"\bnon[-\s]*free\b|\bnot (?:under|licensed|legally redistributable)\b|\bunredistributable\b")
    return grant in normalized and re.search(forbidden, normalized) is None


def verify_binary(path: Path, platform: str) -> None:
    check("binary-name", path.stem in ("ffmpeg", "ffprobe"))
    prefix = path.stem + "-"
    if platform == "linux":
        program = stage(prefix + "dependencies", run, ["/usr/bin/readelf", "-l", "-d", str(path)])
        needed = set(re.findall(r"\(NEEDED\).*?\[([^\]]+)\]", program))
        check(prefix + "dependencies", needed <= {"libc.so.6", "libm.so.6", "libpthread.so.0",
                                                  "libdl.so.2", "librt.so.1"})
    else:
        objdump = str(stage("windows-toolchain-path", windows_toolchain)["objdump"])
        report = stage(prefix + "dependencies", run, [objdump, "-p", str(path)])
        dlls = re.findall(r"(?im)^\s*DLL Name:\s*(\S+)", report)
        check(prefix + "dependencies", bool(dlls) and all(name.lower() in WINDOWS_SYSTEM_DLL or
              name.lower().startswith(("api-ms-win-", "ext-ms-win-")) for name in dlls))
    version = stage(prefix + "version", run, [str(path), "-version"])
    check(prefix + "version", re.search(rf"(?m)^{re.escape(path.stem)} version {re.escape(VERSION)}(?:\s|$)",
                                       version) is not None)
    configuration = stage(prefix + "buildconf", run, [str(path), "-buildconf"])
    check(prefix + "buildconf", all(flag in configuration for flag in ("--disable-network", "--disable-autodetect",
          "--disable-gpl", "--disable-nonfree", "--disable-shared")) and
          not any(flag in configuration for flag in ("--enable-gpl", "--enable-nonfree",
                  "--enable-network", "--enable-autodetect")))
    license_text = stage(prefix + "license", run, [str(path), "-L"])
    check(prefix + "license", lgpl21_or_later(license_text))
    protocols = stage(prefix + "protocols", run, [str(path), "-protocols"])
    check(prefix + "protocols", protocol_schema(protocols))
    for category, required in (("decoders", {"h264", "hevc", "vp8", "vp9", "av1", "mpeg4", "mjpeg", "rawvideo", "ffv1", "wrapped_avframe"}),
                               ("demuxers", {"mov", "mp4", "matroska", "webm", "avi", "rawvideo", "ivf", "m4v"})):
        code = prefix + category
        names = capability_names(stage(code, run, [str(path), "-" + category]))
        check(code, required <= names)
    if path.stem == "ffmpeg":
        for category, required in (("encoders", {"rawvideo", "ffv1", "mpeg4", "mjpeg"}),
                                   ("muxers", {"mov", "mp4", "matroska", "webm", "avi", "rawvideo", "ivf", "m4v"}),
                                   ("filters", {"testsrc", "testsrc2", "scale", "format", "null", "trim", "setpts", "showinfo", "crop", "drawbox", "transpose"})):
            code = prefix + category
            names = capability_names(stage(code, run, [str(path), "-" + category]))
            check(code, required <= names)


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


# OpenAI-Codex_FfmpegBuildQ: Pillow is used only to construct a synthetic VP8 fixture.
def webp_vp8(data: bytes) -> bytes:
    require(12 <= len(data) <= 1048576 and data[:4] == b"RIFF" and data[8:12] == b"WEBP" and
            int.from_bytes(data[4:8], "little") + 8 == len(data), "Invalid synthetic WebP")
    offset, frames = 12, []
    while offset + 8 <= len(data):
        kind = data[offset:offset + 4]
        size = int.from_bytes(data[offset + 4:offset + 8], "little")
        start, end = offset + 8, offset + 8 + size
        require(end + (size & 1) <= len(data), "Invalid synthetic WebP chunk")
        require(kind == b"VP8 ", "Unexpected synthetic WebP chunk")
        frames.append(data[start:end])
        offset = end + (size & 1)
    require(offset == len(data) and len(frames) == 1, "Invalid synthetic VP8 frame")
    frame = frames[0]
    require(len(frame) >= 10 and not (frame[0] & 1) and frame[3:6] == b"\x9d\x01\x2a" and
            (int.from_bytes(frame[6:8], "little") & 0x3fff) == 64 and
            (int.from_bytes(frame[8:10], "little") & 0x3fff) == 48, "Invalid synthetic VP8 dimensions")
    return frame


def check_fixture_encoder(platform: str) -> None:
    # Windows uses the product's pinned Pillow; Ubuntu uses its signed distribution package.
    interpreter = "/usr/bin/python3" if platform == "linux" else sys.executable
    program = ("import sys; from pathlib import Path; import PIL; from PIL import features; "
               "p=Path(PIL.__file__).resolve(); "
               "location=(p.as_posix().startswith('/usr/lib/python3/dist-packages/PIL/') if sys.platform=='linux' "
               "else p.is_relative_to(Path(sys.prefix).resolve())); "
               "print('location' if not location else 'version' if sys.platform=='win32' and "
               "PIL.__version__!='" + PILLOW_VERSION + "' else 'webp' if not features.check('webp') else 'ok')")
    result = stage("fixture-pillow-import", lambda: run([interpreter, "-I", "-B", "-c", program], timeout=60)).strip()
    if result == "location":
        raise StageFailure("fixture-pillow-location")
    if result == "version":
        raise StageFailure("fixture-pillow-version")
    if result == "webp":
        raise StageFailure("fixture-pillow-webp")
    check("fixture-pillow-import", result == "ok")


def synthetic_ivf(work: Path) -> Path:
    # Ubuntu uses the distribution's Pillow; Windows uses the hash-locked fixture venv.
    interpreter = "/usr/bin/python3" if sys.platform == "linux" else sys.executable
    webp = work / "synthetic.webp"
    program = ("from PIL import Image; import sys; "
               "Image.new('RGB',(64,48),(24,96,160)).save(sys.argv[1],format='WEBP',lossless=False,quality=75)")
    run([interpreter, "-I", "-B", "-c", program, str(webp)], timeout=60)
    require(webp.stat().st_size <= 1048576, "Synthetic WebP too large")
    frame = webp_vp8(webp.read_bytes())
    ivf = work / "synthetic.ivf"
    with ivf.open("xb") as stream:
        stream.write(struct.pack("<4sHH4sHHIIII", b"DKIF", 0, 32, b"VP80", 64, 48, 2, 1, 2, 0))
        for timestamp in range(2):
            stream.write(struct.pack("<IQ", len(frame), timestamp))
            stream.write(frame)
    return ivf


# OpenAI-Codex_HeaderSmokeAG: Match ffprobe's forced demuxer names exactly.
PROBE_FORMATS = {"mov": "mov,mp4,m4a,3gp,3g2,mj2", "matroska": "matroska,webm", "avi": "avi"}


def probe_issue(report: str, codec: str, demuxer: str) -> str | None:
    """Return a fixed reason for an invalid decoded-stream report."""
    if (demuxer, codec) not in {(case[1], case[3]) for case in SYNTHETIC_CASES}:
        return "codec"
    if not isinstance(report, str) or len(report) > 16384:
        return "fields"

    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return obj

    def invalid_constant(_value):
        raise ValueError("Invalid JSON constant")

    try:
        doc = json.loads(report, object_pairs_hook=unique, parse_constant=invalid_constant)
        if type(doc) is not dict or not {"streams", "frames", "format"} <= doc.keys() <= {
                "streams", "frames", "format", "programs", "stream_groups"}:
            return "fields"
        if any(type(doc[key]) is not list or doc[key] for key in ("programs", "stream_groups") if key in doc):
            return "fields"
        streams, frames = doc["streams"], doc["frames"]
        if type(streams) is not list or len(streams) != 1 or type(streams[0]) is not dict:
            return "fields"
        stream = streams[0]
        if set(stream) != {"codec_name", "codec_tag_string", "width", "height", "nb_read_frames"}:
            return "fields"
        if stream["codec_name"] != codec:
            return "codec"
        if (type(stream["codec_tag_string"]) is not str or not stream["codec_tag_string"]
                or (demuxer == "mov" and stream["codec_tag_string"] != "mp4v")):
            return "tag"
        if doc["format"] != {"format_name": PROBE_FORMATS[demuxer]}:
            return "format"
        if (type(stream["width"]) is not int or type(stream["height"]) is not int
                or stream["width"] != 64 or stream["height"] != 48 or stream["nb_read_frames"] != "2"):
            return "fields"
        if (type(frames) is not list or len(frames) != 2
                or any(type(frame) is not dict or set(frame) != {"pts_time"} for frame in frames)):
            return "fields"
        # OpenAI-Codex_FfmpegTiming: Check decoded timestamps, not container rate hints.
        if [frame["pts_time"] for frame in frames] != ["0.000000", "0.500000"]:
            return "timing"
        return None
    except (ValueError, TypeError):
        return "fields"


def probe_schema(report: str, codec: str, demuxer: str) -> bool:
    return probe_issue(report, codec, demuxer) is None


def encode_fixture(ffmpeg: Path, fixture: Path, ivf: Path, extension: str, muxer: str, codec: str) -> None:
    if extension == "webm":
        run([str(ffmpeg), "-nostdin", "-v", "error", "-f", "ivf", "-i", str(ivf),
             "-c:v", "copy", "-f", muxer, str(fixture)], timeout=60)
    else:
        run([str(ffmpeg), "-nostdin", "-v", "error", "-f", "lavfi", "-i",
             "testsrc2=size=64x48:rate=2", "-frames:v", "2", "-c:v", codec,
             "-threads", "1", "-f", muxer, str(fixture)], timeout=60)
    require(0 < fixture.stat().st_size <= 1048576, "Synthetic container size mismatch")
    if extension in ("mp4", "mov"):
        require(tail_moov(fixture.read_bytes()), "Synthetic trailing moov missing")


def probe_fixture(ffprobe: Path, fixture: Path, demuxer: str, codec: str) -> None:
    if not any((fixture.name, demuxer, codec) == ("synthetic." + ext, fmt, enc)
               for ext, fmt, _mux, enc in SYNTHETIC_CASES):
        raise StageFailure("synthetic-probe-path")
    # OpenAI-Codex_FfmpegTiming: Keep command, input and process failures distinct.
    try:
        command_info = ffprobe.lstat()
        if (not stat.S_ISREG(command_info.st_mode) or ffprobe.is_symlink()
                or getattr(command_info, "st_file_attributes", 0) & 0x400):
            raise StageFailure("synthetic-probe-command")
    except OSError:
        raise StageFailure("synthetic-probe-command") from None
    try:
        info = fixture.lstat()
        if (not stat.S_ISREG(info.st_mode) or fixture.is_symlink() or not 0 < info.st_size <= 1048576
                or getattr(info, "st_file_attributes", 0) & 0x400):
            raise StageFailure("synthetic-probe-path")
        incoming = fixture.open("rb")
    except OSError:
        raise StageFailure("synthetic-probe-path") from None
    with incoming:
        try:
            report = run([str(ffprobe), "-v", "error", "-protocol_whitelist", "fd",
                          "-f", demuxer, "-select_streams", "v:0", "-count_frames", "-show_entries",
                          "stream=codec_name,codec_tag_string,width,height,nb_read_frames:frame=pts_time:format=format_name",
                          "-of", "json", "-i", "fd:"], stdin=incoming, timeout=60)
        except (OSError, ValueError, subprocess.SubprocessError):
            raise StageFailure("synthetic-probe-process") from None
    reason = probe_issue(report, codec, demuxer)
    if reason is not None:
        raise StageFailure("synthetic-probe-" + reason)


# OpenAI-Codex_HeaderSmokeAG: Inspect only the generated file's bounded box structure.
def mov_stsd_issue(data: bytes) -> str | None:
    if not isinstance(data, bytes) or not 0 < len(data) <= 1048576:
        return "size"
    remaining = 4096

    def boxes(start, end):
        nonlocal remaining
        result = []
        while start < end:
            remaining -= 1
            if remaining < 0 or end - start < 8:
                raise ValueError("container")
            size = int.from_bytes(data[start:start + 4], "big")
            kind = data[start + 4:start + 8]
            header = 8
            if size == 1:
                if end - start < 16:
                    raise ValueError("container")
                size = int.from_bytes(data[start + 8:start + 16], "big")
                header = 16
            if size < header or size > end - start:
                raise ValueError("container")
            result.append((kind, start + header, start + size))
            start += size
        return result

    def only(entries, kind, failure):
        matches = [entry for entry in entries if entry[0] == kind]
        if len(matches) != 1:
            raise ValueError(failure)
        return matches[0][1:]

    def children(bounds):
        return boxes(*bounds)

    def fullbox_count(bounds, failure):
        start, end = bounds
        if end - start < 8 or data[start:start + 4] != bytes(4):
            raise ValueError(failure)
        count = int.from_bytes(data[start + 4:start + 8], "big")
        entries = boxes(start + 8, end)
        if count != 1 or len(entries) != 1:
            raise ValueError(failure)
        return entries

    try:
        moov = only(boxes(0, len(data)), b"moov", "container")
        trak = only(children(moov), b"trak", "container")
        mdia = children(only(children(trak), b"mdia", "container"))
        hstart, hend = only(mdia, b"hdlr", "container")
        if hend - hstart < 12 or data[hstart:hstart + 4] != bytes(4) or data[hstart + 8:hstart + 12] != b"vide":
            return "container"
        minf = children(only(mdia, b"minf", "container"))
        stbl = children(only(minf, b"stbl", "stsd"))
        entries = fullbox_count(only(stbl, b"stsd", "stsd"), "stsd")
        kind, start, end = entries[0]
        if kind != b"mp4v" or end - start < 78:
            return "stsd"
        if int.from_bytes(data[start + 6:start + 8], "big") != 1:
            return "dref"
        width = int.from_bytes(data[start + 24:start + 26], "big")
        height = int.from_bytes(data[start + 26:start + 28], "big")
        if (width, height) != (64, 48):
            return "size"
        dinf = children(only(minf, b"dinf", "dref"))
        refs = fullbox_count(only(dinf, b"dref", "dref"), "dref")
        kind, start, end = refs[0]
        if kind != b"url " or data[start:end] != b"\x00\x00\x00\x01":
            return "dref"
        return None
    except ValueError as error:
        reason = str(error)
        return reason if reason in {"container", "stsd", "dref"} else "container"


# OpenAI-Codex_HeaderSmokeAG: Zero header dimensions require a verified local mp4v entry.
def header_probe_issue(report: str, extension: str, demuxer: str) -> str | None:
    """Classify only fixed failures in the synthetic single-video header."""
    case = next((case for case in SYNTHETIC_CASES if case[:2] == (extension, demuxer)), None)
    if case is None:
        return "format"
    if not isinstance(report, str):
        return "shape"

    def unique(pairs):
        value = dict(pairs)
        if len(value) != len(pairs):
            raise ValueError("Duplicate field")
        return value

    def invalid_constant(_value):
        raise ValueError("Invalid constant")

    try:
        if len(report.encode("utf-8")) > 65536:
            return "size"
        doc = json.loads(report, object_pairs_hook=unique, parse_constant=invalid_constant)
        if type(doc) is not dict or not {"streams", "format"} <= doc.keys() <= {
                "streams", "chapters", "programs", "stream_groups", "format"}:
            return "shape"
        if any(type(doc[key]) is not list or doc[key]
               for key in ("chapters", "programs", "stream_groups") if key in doc):
            return "references"
        streams = doc["streams"]
        if type(streams) is not list or len(streams) != 1 or type(streams[0]) is not dict:
            return "shape"
        stream = streams[0]
        if (set(stream) != {"index", "codec_type", "codec_name", "codec_tag_string", "width", "height", "disposition"}
                or stream["codec_type"] != "video"):
            return "shape"
        if type(stream["index"]) is not int or stream["index"] != 0:
            return "index"
        disposition = stream["disposition"]
        if (type(disposition) is not dict or set(disposition) != {"attached_pic"}
                or type(disposition["attached_pic"]) is not int or disposition["attached_pic"] != 0):
            return "disposition"
        if stream["codec_name"] != case[3]:
            return "codec"
        tag = stream["codec_tag_string"]
        # Only the MOV muxers have a pinned sample-entry tag. Other tags are opaque.
        if type(tag) is not str or not tag or (demuxer == "mov" and tag != "mp4v"):
            return "tag"
        if doc["format"] != {"format_name": PROBE_FORMATS[demuxer]}:
            return "format"
        width, height = stream["width"], stream["height"]
        if type(width) is not int or type(height) is not int:
            return "size"
        if (width, height) == (64, 48):
            return None
        if extension in ("mp4", "mov") and demuxer == "mov" and (width, height) == (0, 0):
            return "mov-stsd"
        return "size"
    except (ValueError, TypeError, UnicodeError):
        return "shape"


def probe_header_fixture(ffprobe: Path, fixture: Path, extension: str, demuxer: str) -> str:
    """Reopen a generated fixture as fd: with the decoder's restricted options."""
    if (extension, demuxer) not in {(case[0], case[1]) for case in SYNTHETIC_CASES}:
        raise StageFailure("synthetic-header-format")
    prefix = "synthetic-" + extension + "-header-"
    try:
        command_info = ffprobe.lstat()
        if (not stat.S_ISREG(command_info.st_mode) or ffprobe.is_symlink()
                or getattr(command_info, "st_file_attributes", 0) & 0x400):
            raise StageFailure(prefix + "command")
    except OSError:
        raise StageFailure(prefix + "command") from None
    try:
        info = fixture.lstat()
        if (fixture.name != "synthetic." + extension or not stat.S_ISREG(info.st_mode)
                or fixture.is_symlink() or not 0 < info.st_size <= 1048576
                or getattr(info, "st_file_attributes", 0) & 0x400):
            raise StageFailure(prefix + "path")
        incoming = fixture.open("rb")
    except OSError:
        raise StageFailure(prefix + "path") from None
    aliases = {"mov": "mov,mp4,m4a,3gp,3g2,mj2", "matroska": "matroska,webm", "avi": "avi"}
    args = [str(ffprobe), "-max_alloc", "268435456", "-protocol_whitelist", "fd",
            "-format_whitelist", aliases[demuxer], "-probesize", "8388608",
            "-analyzeduration", "5000000", "-f", demuxer]
    if demuxer == "mov":
        args.extend(["-enable_drefs", "0", "-use_absolute_path", "0"])
    args.extend(["-v", "error", "-nofind_stream_info", "-show_entries",
                 "stream=index,codec_type,codec_name,codec_tag_string,width,height:stream_disposition=attached_pic:format=format_name:chapter=id:program=program_id",
                 "-of", "json", "-i", "fd:"])
    with incoming:
        try:
            opened = os.fstat(incoming.fileno())
            if not os.path.samestat(info, opened) or opened.st_size != info.st_size:
                raise StageFailure(prefix + "path")
            report = run(args, cwd=ffprobe.parent, env={}, stdin=incoming, timeout=60)
        except (OSError, ValueError, subprocess.SubprocessError):
            raise StageFailure(prefix + "process") from None
        reason = header_probe_issue(report, extension, demuxer)
        if reason == "mov-stsd":
            try:
                incoming.seek(0)
                data = incoming.read(1048577)
                after = os.fstat(incoming.fileno())
                if len(data) != opened.st_size or after.st_size != opened.st_size or after.st_mtime_ns != opened.st_mtime_ns:
                    raise StageFailure(prefix + "path")
            except OSError:
                raise StageFailure(prefix + "path") from None
            reason = mov_stsd_issue(data)
            if reason is None:
                return "stsd"
        if reason is not None:
            raise StageFailure(prefix + reason)
    return "header"



def decode_fixture(ffmpeg: Path, fixture: Path, rgb: Path, demuxer: str) -> None:
    with fixture.open("rb") as incoming:
        run([str(ffmpeg), "-nostdin", "-v", "error", "-protocol_whitelist", "fd",
             "-f", demuxer, "-i", "fd:", "-frames:v", "1", "-pix_fmt", "rgb24",
             "-threads", "1", "-f", "rawvideo", str(rgb)], stdin=incoming, timeout=60)
    require(rgb.stat().st_size == 64 * 48 * 3, "Synthetic seekable RGB mismatch")


def smoke(ffmpeg: Path, ffprobe: Path, work: Path) -> None:
    # Only fixed extensions and phase names reach the diagnostic whitelist.
    ivf = stage("fixture-ivf", synthetic_ivf, work)
    for extension, demuxer, muxer, codec in SYNTHETIC_CASES:
        fixture = work / ("synthetic." + extension)
        rgb = work / ("synthetic-" + extension + ".rgb")
        stage("synthetic-" + extension + "-encode", encode_fixture, ffmpeg, fixture, ivf, extension, muxer, codec)
        stage("synthetic-" + extension + "-probe", probe_fixture, ffprobe, fixture, demuxer, codec)
        header = stage("synthetic-" + extension + "-header-probe", probe_header_fixture, ffprobe, fixture, extension, demuxer)
        if header == "stsd":
            print("VIDEO_SYNTHETIC_MOV_STSD_OK container=" + extension, flush=True)
        stage("synthetic-" + extension + "-decode", decode_fixture, ffmpeg, fixture, rgb, demuxer)
    print("VIDEO_SYNTHETIC_OK containers=mp4,mov,mkv,avi,webm protocol=fd", flush=True)


def copy_exclusive(source: Path, target: Path) -> None:
    require(source.is_file() and not source.is_symlink(), "Invalid build output")
    with source.open("rb") as incoming, target.open("xb") as outgoing:
        shutil.copyfileobj(incoming, outgoing)


# OpenAI-Codex_FfmpegPreflight52
# OpenAI-Codex_FfmpegBuildQ: Only these fixed codes may reach hosted logs.
FAILURE_CODES = frozenset({
    "internal", "build", "identity", "toolchain-availability", "temporary-directory",
    "source-fetch", "signature-fetch", "key-fetch", "source-digest", "source-digest-mismatch",
    "gpg-discovery", "signature-verify", "signature-primary-invalid", "signature-status-revoked",
    "signature-status-expired", "signature-status-bad-signature", "signature-status-invalid",
    "toolchain", "source-extract", "compile", "binary-name", "binary-verify", "binary-digest",
    "synthetic-smoke", "synthetic-probe-command", "synthetic-probe-path", "synthetic-probe-process",
    "synthetic-probe-codec", "synthetic-probe-timing", "synthetic-probe-fields", "synthetic-probe-tag", "synthetic-probe-format", "windows-toolchain-path", "windows-gcc-target", "linux-gcc-target",
    "windows-configure", "windows-make", "linux-configure", "linux-make", "linux-readelf",
    "windows-objdump", "windows-pkgconf", "windows-compiler-version", "linux-compiler-version",
    "compiler-identity", "fixture-pillow-import", "fixture-pillow-location", "fixture-pillow-version",
    "fixture-pillow-webp", "fixture-ivf",
} | {name + "-" + phase for name in ("ffmpeg", "ffprobe")
     for phase in ("dependencies", "version", "buildconf", "license", "protocols", "decoders",
                   "demuxers", "encoders", "muxers", "filters")}
  | {"synthetic-" + ext + "-" + phase for ext in ("mp4", "mov", "mkv", "avi", "webm")
     for phase in ("encode", "probe", "decode")}
  | {"synthetic-" + ext + "-header-" + reason for ext in ("mp4", "mov", "mkv", "avi", "webm")
     for reason in ("probe", "command", "path", "process", "shape", "size", "index", "disposition", "references", "container", "stsd", "dref", "codec", "tag", "format")}
  | {"synthetic-header-format"}
  | {label + "-" + result for label in ("gpg-version", "signature-import", "signature-key-list", "signature-check")
     for result in ("timeout", "start", "output", "exit-1", "exit-2", "exit-other")})


class StageFailure(Exception):
    """A fixed diagnostic code safe for hosted logs."""
    def __init__(self, code: str):
        super().__init__(code if code in FAILURE_CODES else "internal")


def check(code: str, condition: bool) -> None:
    if not condition:
        raise StageFailure(code)


def stage(code: str, operation, *args):
    try:
        return operation(*args)
    except StageFailure:
        raise
    except Exception:
        raise StageFailure(code) from None


def trusted_gpg(platform: str) -> str:
    # Windows uses the Git-provided GnuPG verified by the signed preflight.
    path = "C:/Program Files/Git/usr/bin/gpg.exe" if platform == "win32" else "/usr/bin/gpg"
    require(Path(path).is_file(), "Hosted GnuPG unavailable")
    return path


def check_toolchain(platform: str, gpg: str) -> None:
    """Check hosted build tools without printing environment values."""
    gpg_call(gpg, ["--no-options", "--version"], Path(gpg).parent, "gpg-version")
    if platform == "linux":
        target = stage("linux-gcc-target", run, ["/usr/bin/gcc", "-dumpmachine"])
        check("linux-gcc-target", target.strip() == "x86_64-linux-gnu")
        for name, tool in (("linux-make", "/usr/bin/make"), ("linux-readelf", "/usr/bin/readelf")):
            stage(name, run, [tool, "--version"])
    else:
        tools = stage("windows-toolchain-path", windows_toolchain)
        target = stage("windows-gcc-target", run, [str(tools["gcc"]), "-dumpmachine"])
        check("windows-gcc-target", target.strip() == "x86_64-w64-mingw32")
        for tool in ("make", "objdump", "pkgconf"):
            stage("windows-" + tool, run, [str(tools[tool]), "--version"])


def toolchain_availability(platform: str) -> None:
    """Report availability only; signature verification remains the mandatory gate."""
    root = Path(os.environ.get("RUNNER_TEMP", "")) / "msys64"
    paths = ({"gcc": root / "ucrt64/bin/gcc.exe", "make": root / "usr/bin/make.exe",
              "objdump": root / "ucrt64/bin/objdump.exe"} if platform == "win32" else
             {"gcc": Path("/usr/bin/gcc"), "make": Path("/usr/bin/make"),
              "objdump": Path("/usr/bin/objdump")})
    try:
        trusted_gpg(platform)
        gpg = 1
    except (OSError, ValueError):
        gpg = 0
    flags = " ".join(f"{name}={int(path.is_file())}" for name, path in paths.items())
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
    gpg = stage("gpg-discovery", trusted_gpg, platform)
    work = temp / "shadowplayer-video-build"
    output = temp / "shadowplayer-video-tools"
    work.mkdir(mode=0o700)
    output.mkdir(mode=0o700)
    archive, signature, key = work / ARCHIVE, work / (ARCHIVE + ".asc"), work / "release-key.asc"
    for code, url, path, limit in (("source-fetch", SOURCE_URL, archive, MAX_ARCHIVE),
            ("signature-fetch", SOURCE_URL + ".asc", signature, 65536), ("key-fetch", SIGNING_KEY_URL, key, 131072)):
        stage(code, fetch, url, path, limit)
    if stage("source-digest", digest, archive) != SOURCE_SHA256:
        raise StageFailure("source-digest-mismatch")
    stage("signature-verify", verify_signature, archive, signature, key, work / "gnupg", gpg)
    stage("toolchain", check_toolchain, platform, gpg)
    stage("fixture-pillow-import", check_fixture_encoder, platform)
    source = stage("source-extract", extract_source, archive, work)
    build_info = stage("compile", compile_tools, source, platform)
    suffix = ".exe" if platform == "win32" else ""
    hashes = {}
    for name in ("ffmpeg", "ffprobe"):
        binary = output / (name + suffix)
        copy_exclusive(source / (name + suffix), binary)
        if platform == "linux":
            binary.chmod(0o755)
        stage("binary-verify", verify_binary, binary, platform)
        hashes[name] = stage("binary-digest", digest, binary)
    stage("synthetic-smoke", smoke, output / ("ffmpeg" + suffix), output / ("ffprobe" + suffix), work)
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
