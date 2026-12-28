# OpenAI-Codex_SourceCode01
"""Recover pinned Windows MSI sources on the official hosted workflow only."""

import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

REPOSITORY = "KingsleyHK0323/ShadowPlayer"
REPOSITORY_ID = 1441648545
WORKFLOW_ID = 456677777
WORKFLOW_PATH = ".github/workflows/windows-beta.yml"
BUILD_JOB = "Build and test Windows beta candidate"
ARCHIVE_NAME = "shadowplayer-windows-upgrade-msi-v1"
ARCHIVE_UPLOAD_STEP = "Retain the verified MSI seed once"
SEED_UPLOAD_STEP = "Upload only the validated candidate files"
SEED_RUN = 52272268201
SEED_ARTIFACT = 18040258231
SEED_SHA = "79002f7fd2b8294e78717eebd32e460b4e05c79d"
SEED_NAME = "shadowplayer-windows-candidate-52272268201-1"
SEED_SIZE = 112463347
SEED_DIGEST = "sha256:e78a8087d460edec67f77f05e549a69515aef119d3516b86d46ddf842e495cf0"

# These pins match the immutable published MSI inputs in windows-beta.yml.
LEGACY = {
    "ShadowPlayer_1.0.0_x64_en-US.msi": (
        27602944, "bef6dfde795932b2c0be699cfa3cd49c07d99117c0499ecd227a491635f40b35"
    ),
    "ShadowPlayer_1.0.1_x64_en-US.msi": (
        27680768, "9c03aa6ac100a850a6c3666206223f2fe2fa7f18bbc8eedf5a6d1206e66d3ab8"
    ),
}
SEED_FILES = {
    "ShadowPlayer_1.0.2_x64-setup.exe": (
        84062264, "4c9d839a4ecb578ab9f0039401bdea0ba6a398cfc068cf782b2ac19c19139909"
    ),
    "ShadowPlayer_1.0.2_x64_en-US.msi": (
        28753920, "ac19eddc92e78b44e3d453d0f9a27a403ce6a7d47d9ae63ff91aef7295ce66c0"
    ),
}
SETUP_NAME = "ShadowPlayer_1.0.2_x64-setup.exe"
MSI_NAME = "ShadowPlayer_1.0.2_x64_en-US.msi"
OLE_MAGIC = bytes.fromhex("d0cf11e0a1b11ae1")
API_ROOT = "https://api.github.com"
REPO_API = "/repos/" + REPOSITORY
MAX_JSON = 4 * 1024 * 1024
MAX_PAGES = 20
REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class RecoveryError(ValueError):
    """A safe, non-sensitive recovery failure."""


def require(condition, message):
    if not condition:
        raise RecoveryError(message)


def positive_id(value):
    require(type(value) is int and value > 0, "invalid numeric identity")
    return value


def env_id(value):
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]*", value),
            "invalid environment identity")
    return positive_id(int(value))


def digest_hex(value):
    require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value),
            "invalid SHA-256")
    return value


def utc_time(value):
    require(isinstance(value, str), "invalid timestamp")
    try:
        result = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise RecoveryError("invalid timestamp") from None
    require(result.tzinfo is not None, "timestamp has no timezone")
    return result.astimezone(dt.timezone.utc)


def check_host(env):
    require(env.get("GITHUB_ACTIONS") == "true" and
            env.get("RUNNER_OS") == "Windows" and env.get("RUNNER_ARCH") == "X64" and
            env.get("RUNNER_ENVIRONMENT") == "github-hosted" and
            env.get("GITHUB_REPOSITORY") == REPOSITORY and
            env.get("GITHUB_REPOSITORY_ID") == str(REPOSITORY_ID) and
            env.get("GITHUB_EVENT_NAME") in ("push", "workflow_dispatch") and
            env.get("GITHUB_REF") == "refs/heads/Source_Code" and
            env.get("GITHUB_WORKFLOW_REF") ==
            REPOSITORY + "/" + WORKFLOW_PATH + "@refs/heads/Source_Code" and
            env.get("GITHUB_API_URL") == API_ROOT and
            env.get("GITHUB_SERVER_URL") == "https://github.com",
            "official hosted Windows workflow required")
    require(isinstance(env.get("GITHUB_SHA"), str) and
            re.fullmatch(r"[0-9a-f]{40}", env["GITHUB_SHA"]), "invalid current commit")
    env_id(env.get("GITHUB_RUN_ATTEMPT"))
    return env_id(env.get("GITHUB_RUN_ID"))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class GitHubAPI:
    def __init__(self, token):
        require(isinstance(token, str) and token and "\r" not in token and "\n" not in token,
                "GH_TOKEN is required for selection")
        self._token = token
        self._opener = urllib.request.build_opener(NoRedirect())
        self._deadline = time.monotonic() + 120

    def get(self, path):
        require(path.startswith(REPO_API + "/actions/") and "://" not in path and
                "\r" not in path and "\n" not in path and "#" not in path,
                "invalid API endpoint")
        require(time.monotonic() < self._deadline, "API time limit reached")
        request = urllib.request.Request(API_ROOT + path, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + self._token,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ShadowPlayer-Upgrade-Recovery",
        })
        try:
            with self._opener.open(request, timeout=20) as response:
                require(response.status == 200, "unexpected API response")
                length = response.headers.get("Content-Length")
                if length is not None:
                    require(length.isdecimal() and int(length) <= MAX_JSON,
                            "API response exceeds limit")
                data = bytearray()
                while True:
                    require(time.monotonic() < self._deadline, "API time limit reached")
                    chunk = response.read(min(65536, MAX_JSON + 1 - len(data)))
                    if not chunk:
                        break
                    data.extend(chunk)
                    require(len(data) <= MAX_JSON, "API response exceeds limit")
        except urllib.error.HTTPError as error:
            raise RecoveryError("API request failed (HTTP %d)" % error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError):
            raise RecoveryError("API request failed") from None
        try:
            result = json.loads(data)
        except (ValueError, UnicodeError):
            raise RecoveryError("invalid API response") from None
        require(isinstance(result, dict), "invalid API response")
        return result


def pages(get, path, key, query=""):
    result = []
    total = None
    for page in range(1, MAX_PAGES + 1):
        separator = "&" if query else ""
        payload = get(path + "?" + query + separator + "per_page=100&page=" + str(page))
        count = payload.get("total_count")
        require(type(count) is int and 0 <= count <= MAX_PAGES * 100, "invalid API count")
        if total is None:
            total = count
        require(count == total, "API listing changed")
        entries = payload.get(key)
        require(isinstance(entries, list) and len(entries) <= 100 and
                all(isinstance(item, dict) for item in entries), "invalid API listing")
        result.extend(entries)
        require(len(result) <= total, "invalid API listing count")
        if len(result) == total:
            ids = [positive_id(item.get("id")) for item in result]
            require(len(set(ids)) == len(ids), "duplicate API identity")
            return result
        require(len(entries) == 100, "incomplete API listing")
    raise RecoveryError("API listing exceeds limit")


def validate_artifact(artifact, expected_name, now):
    require(artifact.get("name") == expected_name, "artifact name mismatch")
    artifact_id = positive_id(artifact.get("id"))
    require(type(artifact.get("expired")) is bool and not artifact["expired"],
            "artifact expired")
    created = utc_time(artifact.get("created_at"))
    expires = utc_time(artifact.get("expires_at"))
    require(created <= now < expires, "artifact is not currently available")
    size = positive_id(artifact.get("size_in_bytes"))
    require(size <= 128 * 1024 * 1024, "artifact exceeds size limit")
    digest = artifact.get("digest")
    require(isinstance(digest, str) and digest.startswith("sha256:"),
            "artifact digest missing")
    digest_hex(digest[7:])
    run = artifact.get("workflow_run")
    require(isinstance(run, dict), "artifact run identity missing")
    run_id = positive_id(run.get("id"))
    require(run.get("repository_id") == REPOSITORY_ID and
            run.get("head_repository_id") == REPOSITORY_ID and
            run.get("head_branch") == "Source_Code" and
            isinstance(run.get("head_sha"), str) and re.fullmatch(r"[0-9a-f]{40}", run["head_sha"]),
            "artifact repository identity mismatch")
    return artifact_id, run_id, run["head_sha"], created


def validate_producer(get, artifact, expected_name, now, seed=False):
    artifact_id, run_id, sha, created = validate_artifact(artifact, expected_name, now)
    if seed:
        require(artifact_id == SEED_ARTIFACT and run_id == SEED_RUN and sha == SEED_SHA and
                artifact["size_in_bytes"] == SEED_SIZE and artifact["digest"] == SEED_DIGEST,
                "seed artifact pin mismatch")
    run_path = REPO_API + "/actions/runs/" + str(run_id)

    def checked_run(record, expected_attempt=None):
        attempt = positive_id(record.get("run_attempt"))
        require(record.get("id") == run_id and record.get("workflow_id") == WORKFLOW_ID and
                record.get("path") == WORKFLOW_PATH and
                record.get("event") in (("push",) if seed else ("push", "workflow_dispatch")) and
                record.get("head_branch") == "Source_Code" and record.get("head_sha") == sha and
                record.get("status") == "completed" and record.get("conclusion") in ("success", "failure"),
                "workflow run identity or completion mismatch")
        for key in ("repository", "head_repository"):
            repo = record.get(key)
            require(isinstance(repo, dict) and repo.get("id") == REPOSITORY_ID and
                    repo.get("full_name") == REPOSITORY, "workflow repository mismatch")
        require(expected_attempt is None or attempt == expected_attempt, "workflow attempt mismatch")
        return attempt

    run = get(run_path + "/attempts/1" if seed else run_path)
    latest = checked_run(run, 1 if seed else None)
    require(latest <= 20, "workflow attempt limit exceeded")
    if seed:
        require(run.get("conclusion") == "success", "seed run mismatch")
    for attempt in range(latest, 0, -1):
        if attempt != latest:
            checked_run(get(run_path + "/attempts/" + str(attempt)), attempt)
        jobs = pages(get, run_path + "/attempts/" + str(attempt) + "/jobs", "jobs")
        builds = [job for job in jobs if job.get("name") == BUILD_JOB]
        require(len(builds) <= 1, "producer job ambiguous")
        if not builds:
            continue
        job = builds[0]
        if job.get("status") != "completed" or not job.get("started_at") or not job.get("completed_at"):
            continue
        if not utc_time(job["started_at"]) <= created <= utc_time(job["completed_at"]):
            continue
        labels = job.get("labels")
        runner_name = job.get("runner_name")
        require(job.get("run_id") == run_id and job.get("run_attempt") == attempt and
                job.get("head_sha") == sha and job.get("conclusion") == "success" and
                isinstance(labels, list) and "windows-2025" in labels and "self-hosted" not in labels and
                job.get("runner_group_name") == "GitHub Actions" and
                type(job.get("runner_id")) is int and job["runner_id"] > 0 and
                isinstance(runner_name, str) and
                (runner_name.startswith("GitHub Actions ") or runner_name == "Hosted Agent"),
                "producer is not the successful hosted Windows build")
        steps = job.get("steps")
        require(isinstance(steps, list) and all(isinstance(step, dict) for step in steps),
                "producer steps missing")
        name = SEED_UPLOAD_STEP if seed else ARCHIVE_UPLOAD_STEP
        uploads = [step for step in steps if step.get("name") == name]
        require(len(uploads) == 1, "producer upload step missing or ambiguous")
        upload = uploads[0]
        require(upload.get("status") == "completed" and upload.get("conclusion") == "success" and
                utc_time(upload.get("started_at")) <= created <= utc_time(upload.get("completed_at")),
                "producer upload did not complete for this artifact")
        return run_id, artifact_id
    raise RecoveryError("artifact does not belong to a completed producer attempt")

def select_source(get, current_run, now):
    query = urllib.parse.urlencode({"name": ARCHIVE_NAME})
    artifacts = pages(get, REPO_API + "/actions/artifacts", "artifacts", query)
    for artifact in artifacts:
        require(artifact.get("name") == ARCHIVE_NAME, "archive name mismatch")
        run = artifact.get("workflow_run")
        require(isinstance(run, dict), "archive run identity missing")
        run_id = positive_id(run.get("id"))
        require(type(artifact.get("expired")) is bool, "archive expiry missing")
        require(run_id != current_run or artifact["expired"],
                "current run already has an unexpired archive")
    for artifact in sorted(artifacts, key=lambda item: item["id"], reverse=True):
        if artifact["expired"]:
            continue
        run_id, artifact_id = validate_producer(get, artifact, ARCHIVE_NAME, now)
        return "archive", run_id, artifact_id
    seed = get(REPO_API + "/actions/artifacts/" + str(SEED_ARTIFACT))
    run_id, artifact_id = validate_producer(get, seed, SEED_NAME, now, seed=True)
    require(run_id != current_run, "seed cannot be the current run")
    return "seed", run_id, artifact_id


def plain_stat(path, directory=False):
    try:
        info = path.lstat()
    except OSError:
        raise RecoveryError("required path is unavailable") from None
    require(not stat.S_ISLNK(info.st_mode) and
            not (getattr(info, "st_file_attributes", 0) & REPARSE), "linked path rejected")
    require(stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode),
            "unexpected path type")
    if not directory:
        require(info.st_nlink == 1, "linked file rejected")
    return info


def checked_directory(path):
    path = Path(path)
    require(path.is_absolute() and ".." not in path.parts, "absolute directory required")
    for parent in reversed(path.parents):
        plain_stat(parent, directory=True)
    plain_stat(path, directory=True)
    return path


def direct_child(root, raw, existing):
    require(isinstance(raw, (str, Path)) and "\r" not in str(raw) and "\n" not in str(raw),
            "invalid directory path")
    path = Path(raw)
    require(path.is_absolute() and ".." not in path.parts and path.parent == root and path != root,
            "directory must be directly under RUNNER_TEMP")
    if existing:
        checked_directory(path)
    else:
        try:
            path.lstat()
        except FileNotFoundError:
            pass
        except OSError:
            raise RecoveryError("output path cannot be checked") from None
        else:
            raise RecoveryError("output directory already exists")
    return path


def read_pinned(path, pin, collect=False):
    size, expected = pin
    digest_hex(expected)
    require(type(size) is int and size > 0, "invalid file size pin")
    before = plain_stat(path)
    require(before.st_size == size, "file length mismatch")
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    digest = hashlib.sha256()
    data = bytearray() if collect else None
    count = 0
    with os.fdopen(descriptor, "rb") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino, opened.st_size) ==
                (before.st_dev, before.st_ino, size), "file identity changed")
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            count += len(chunk)
            require(count <= size, "file exceeds pinned length")
            digest.update(chunk)
            if collect:
                data.extend(chunk)
    require(count == size and digest.hexdigest() == expected, "file digest mismatch")
    after = plain_stat(path)
    require((after.st_dev, after.st_ino, after.st_size) ==
            (before.st_dev, before.st_ino, size), "file identity changed")
    return bytes(data) if collect else None


def exact_members(directory, names):
    with os.scandir(directory) as entries:
        actual = [entry.name for entry in entries]
    require(len(actual) == len(names) and set(actual) == set(names), "input members mismatch")
    for name in names:
        plain_stat(directory / name)


def sums_bytes(seed_files):
    return ("".join(seed_files[name][1] + "  " + name + "\n"
                    for name in (MSI_NAME, SETUP_NAME))).encode("ascii")


def extract_legacy(setup, pins):
    ranges = []
    result = {}
    for name, (size, expected) in pins.items():
        digest_hex(expected)
        require(type(size) is int and size > 0, "invalid embedded size")
        prefix = size.to_bytes(4, "little") + OLE_MAGIC
        offsets = []
        position = setup.find(prefix)
        while position != -1:
            offsets.append(position + 4)
            require(len(offsets) <= 1, "ambiguous embedded MSI")
            position = setup.find(prefix, position + len(prefix))
        require(len(offsets) == 1, "embedded MSI missing")
        start = offsets[0]
        end = start + size
        require(end <= len(setup), "truncated embedded MSI")
        require(all(end <= other_start or start >= other_end
                    for other_start, other_end in ranges), "overlapping embedded MSI")
        payload = setup[start:end]
        require(hashlib.sha256(payload).hexdigest() == expected, "embedded MSI digest mismatch")
        ranges.append((start, end))
        result[name] = payload
    return result


def prepare_source(kind, input_dir, output_dir, root, legacy=LEGACY, seed_files=SEED_FILES):
    root = checked_directory(root)
    source = direct_child(root, input_dir, True)
    destination = direct_child(root, output_dir, False)
    require(source != destination, "input and output must differ")
    require(kind in ("seed", "archive"), "invalid recovery source kind")
    if kind == "archive":
        exact_members(source, legacy)
        payloads = {name: read_pinned(source / name, pin, True) for name, pin in legacy.items()}
    else:
        exact_members(source, set(seed_files) | {"SHA256SUMS.txt"})
        sums = sums_bytes(seed_files)
        read_pinned(source / "SHA256SUMS.txt", (len(sums), hashlib.sha256(sums).hexdigest()))
        read_pinned(source / MSI_NAME, seed_files[MSI_NAME])
        setup = read_pinned(source / SETUP_NAME, seed_files[SETUP_NAME], True)
        payloads = extract_legacy(setup, legacy)
    require(set(payloads) == set(legacy), "recovered member mismatch")
    checked_directory(root)
    destination.mkdir()
    checked_directory(destination)
    for name, pin in legacy.items():
        data = payloads[name]
        require(len(data) == pin[0] and hashlib.sha256(data).hexdigest() == pin[1],
                "recovered MSI mismatch")
        with (destination / name).open("xb") as stream:
            stream.write(data)
        read_pinned(destination / name, pin)
    return destination / list(legacy)[0], destination / list(legacy)[1]


def write_outputs(env, values):
    root = checked_directory(env.get("RUNNER_TEMP", ""))
    raw = env.get("GITHUB_OUTPUT", "")
    require(raw and "\r" not in raw and "\n" not in raw, "invalid output command file")
    path = Path(raw)
    require(path.is_absolute() and ".." not in path.parts and path.is_relative_to(root) and path != root,
            "output command file outside runner temp")
    checked_directory(path.parent)
    before = plain_stat(path)
    lines = []
    for key, value in values.items():
        value = os.fspath(value)
        require(key in ("source_kind", "source_run_id", "source_artifact_id",
                        "previous_msi_path", "previous_snapshot_msi_path") and
                "\r" not in value and "\n" not in value, "invalid output")
        lines.append(key + "=" + value + "\n")
    flags = os.O_WRONLY | os.O_APPEND | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    with os.fdopen(descriptor, "ab") as stream:
        opened = os.fstat(stream.fileno())
        require((opened.st_dev, opened.st_ino) == (before.st_dev, before.st_ino),
                "output command file changed")
        stream.write("".join(lines).encode("utf-8"))


def main(argv, env):
    require(len(argv) == 1 and argv[0] in ("select", "prepare"), "expected select or prepare")
    current_run = check_host(env)
    if argv[0] == "select":
        api = GitHubAPI(env.get("GH_TOKEN"))
        kind, run_id, artifact_id = select_source(api.get, current_run, dt.datetime.now(dt.timezone.utc))
        write_outputs(env, {"source_kind": kind, "source_run_id": str(run_id),
                            "source_artifact_id": str(artifact_id)})
    else:
        kind = env.get("RECOVERY_SOURCE_KIND")
        first, second = prepare_source(kind, env.get("RECOVERY_INPUT_DIR", ""),
                                       env.get("RECOVERY_OUTPUT_DIR", ""), env.get("RUNNER_TEMP", ""))
        write_outputs(env, {"previous_msi_path": first, "previous_snapshot_msi_path": second})


if __name__ == "__main__":
    try:
        main(sys.argv[1:], os.environ)
    except RecoveryError as error:
        print("MSI recovery failed: " + str(error), file=sys.stderr)
        sys.exit(1)
    except Exception:
        print("MSI recovery failed: invalid data or filesystem operation", file=sys.stderr)
        sys.exit(1)
