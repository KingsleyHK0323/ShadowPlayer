"""Collect verified Windows beta Python test metrics from GitHub Actions.

Run from a trusted GitHub checkout with:
    python3 -B .github/sync/metrics.py --out OUT

Only fixed GitHub GET requests are issued. Logs and API responses stay in
memory and are never written. OpenAI-Codex_SourceCode04
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable, Mapping, NamedTuple, Protocol


REPOSITORY = "KingsleyHK0323/ShadowPlayer"
WORKFLOW_FILENAME = "windows-beta.yml"
WORKFLOW_PATH = ".github/workflows/windows-beta.yml"
BRANCH = "Source_Code"
ALLOWED_EVENTS = ("push", "workflow_dispatch")
TARGET_JOB = "Build and test Windows beta candidate"
TARGET_STEP = "Run the complete Python suite and .NET host integration"
COUNTS_STEP_LABEL = "ShadowPlayer Python counts v1"
COUNTS_STEP_PREFIX = COUNTS_STEP_LABEL + " | "
MAX_COUNTS_STEP_DELAY = timedelta(minutes=2)
MODIFIED_BY = "OpenAI-Codex_SourceCode04"

MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_LOG_BYTES = 24 * 1024 * 1024
GH_TIMEOUT_SECONDS = 20

_ROUTE_RUNS_RE = re.compile(
    r"^/repos/KingsleyHK0323/ShadowPlayer/actions/workflows/windows-beta\.yml"
    r"/runs\?branch=Source_Code&status=completed"
    r"&event=(?:push|workflow_dispatch)&per_page=100$"
)
_ROUTE_ATTEMPT_JOBS_RE = re.compile(
    r"^/repos/KingsleyHK0323/ShadowPlayer/actions/runs/[1-9][0-9]*/"
    r"attempts/[1-9][0-9]*/jobs\?per_page=100$"
)
_ROUTE_JOB_LOG_RE = re.compile(
    r"^/repos/KingsleyHK0323/ShadowPlayer/actions/jobs/[1-9][0-9]*/logs$"
)
_VERIFIED_COUNTS_RE = re.compile(
    r"total=([1-9][0-9]{0,7}) passed=(0|[1-9][0-9]{0,7}) "
    r"skipped=(0|[1-9][0-9]{0,7}) failed=(0|[1-9][0-9]{0,7})"
)
_TEST_HEADER_RE = re.compile(
    r"^(?P<name>test_[A-Za-z0-9_]+)\s+"
    r"\((?P<identifier>tests\.python\.[A-Za-z0-9_.]+)\)"
    r"(?P<tail>.*)$"
)
_TEST_STATUS_RE = re.compile(
    r"^(?:\.\.\.\s*)?(?P<status>ok|FAIL|ERROR|skipped(?:\s+.+)?)$"
)
_DOCSTRING_STATUS_RE = re.compile(
    r"^(?P<description>\S(?:.*\S)?)\s+\.\.\.\s*"
    r"(?P<status>ok|FAIL|ERROR|skipped(?:\s+.+)?)$"
)
_PYTHON_WARNING_RE = re.compile(
    r"[A-Za-z]:[\\/](?:[^<>:\"|?*\\/\x00-\x1f\x7f]+[\\/])*"
    r"[^<>:\"|?*\\/\x00-\x1f\x7f]+\.py:[1-9][0-9]{0,8}: "
    r"(?:DeprecationWarning|PendingDeprecationWarning|ResourceWarning|RuntimeWarning|"
    r"FutureWarning|UserWarning|SyntaxWarning|ImportWarning|BytesWarning|"
    r"EncodingWarning|UnicodeWarning): [^\x00-\x1f\x7f]+"
)
_WARNING_SOURCE_RE = re.compile(
    r" {2}(?!test_[A-Za-z0-9_]+\s+\(|(?:Ran [0-9]|OK\b|FAILED\b))"
    r"\S[^\x00-\x1f\x7f]*"
)
_RUN_SUMMARY_RE = re.compile(r"^Ran ([0-9]+) tests? in ([0-9]+(?:\.[0-9]+)?)s$")
_OK_SUMMARY_RE = re.compile(r"^OK(?:\s+\((?P<details>.*)\))?$")
_FAILED_SUMMARY_RE = re.compile(r"^FAILED\s+\((?P<details>.*)\)$")
_SUMMARY_PAIR_RE = re.compile(r"([a-z][a-z ]*)=([0-9]+)")
_GH_TIMESTAMP_RE = re.compile(
    r"^(?P<stamp>[0-9]{4}-[0-9]{2}-[0-9]{2}T"
    r"[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z)\s(?P<body>.*)$"
)
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_ALLOWED_CONCLUSIONS = {
    "success", "failure", "cancelled", "timed_out",
    "action_required", "neutral", "skipped", "stale",
}


# OpenAI-Codex_SourceCode04: Keep collection diagnostics separate from public data.
class _Diagnostic(NamedTuple):
    code: str
    headers: int | None = None
    parsed: int | None = None
    declared: int | None = None
    summary: str | None = None
    summaries: int | None = None
    fallback: str | None = None


def _emit_diagnostic(diagnostic: _Diagnostic) -> None:
    fields = [f"code={diagnostic.code}"]
    if diagnostic.headers is not None:
        fields.extend((
            f"headers={diagnostic.headers}",
            f"parsed={diagnostic.parsed}",
            f"declared={diagnostic.declared if diagnostic.declared is not None else 'none'}",
            f"summary={diagnostic.summary}",
            f"summaries={diagnostic.summaries}",
        ))
    if diagnostic.fallback is not None:
        fields.append(f"fallback={diagnostic.fallback}")
    print("METRICS45 " + " ".join(fields), file=sys.stderr)


class _Client(Protocol):
    def get_json(self, route: str) -> object | None: ...
    def get_bytes(self, route: str, *, max_bytes: int) -> bytes | None: ...


class _GitHubClient:
    """GitHub CLI client restricted to fixed repository GET routes."""

    def _request(self, route: str, *, max_bytes: int) -> bytes | None:
        allowed = (
            _ROUTE_RUNS_RE.fullmatch(route)
            or _ROUTE_ATTEMPT_JOBS_RE.fullmatch(route)
            or _ROUTE_JOB_LOG_RE.fullmatch(route)
        )
        if not allowed:
            return None
        token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        gh_path = shutil.which("gh")
        if not token or not gh_path:
            return None

        child_env: dict[str, str] = {}
        for key in (
            "PATH", "HOME", "SYSTEMROOT", "WINDIR", "TMP", "TEMP",
            "APPDATA", "LOCALAPPDATA", "LANG", "LC_ALL", "TZ",
        ):
            value = os.environ.get(key)
            if value:
                child_env[key] = value
        child_env["GH_TOKEN"] = token
        child_env["GH_HOST"] = "github.com"
        child_env["GH_PROMPT_DISABLED"] = "1"

        command = [gh_path, "api", "--method", "GET", route]
        try:
            completed = subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                shell=False,
                check=False,
                timeout=GH_TIMEOUT_SECONDS,
                env=child_env,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if completed.returncode != 0 or len(completed.stdout) > max_bytes:
            return None
        return completed.stdout

    def get_json(self, route: str) -> object | None:
        raw = self._request(route, max_bytes=MAX_JSON_BYTES)
        if raw is None:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def get_bytes(self, route: str, *, max_bytes: int) -> bytes | None:
        return self._request(route, max_bytes=max_bytes)


def _empty_record() -> dict[str, object]:
    return {
        "schemaVersion": 1,
        "modifiedBy": MODIFIED_BY,
        "available": False,
        "runUrl": None,
        "commit": None,
        "conclusion": None,
        "completedAt": None,
        "passed": None,
        "skipped": None,
        "failed": None,
        "durationSeconds": None,
    }


def _positive_int(value: object) -> int | None:
    return value if type(value) is int and value > 0 else None


def _parse_utc(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _format_utc(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="auto").replace(
        "+00:00", "Z"
    )


def _run_candidates(payload: object, expected_event: str) -> list[dict[str, object]] | None:
    if not isinstance(payload, dict):
        return None
    runs = payload.get("workflow_runs")
    total_count = payload.get("total_count")
    if not isinstance(runs, list) or type(total_count) is not int or total_count < len(runs):
        return None

    candidates: list[dict[str, object]] = []
    for item in runs:
        if not isinstance(item, dict):
            return None
        if (
            item.get("status") != "completed"
            or item.get("event") != expected_event
            or item.get("head_branch") != BRANCH
            or item.get("path") != WORKFLOW_PATH
        ):
            continue
        repository = item.get("repository")
        if not isinstance(repository, dict) or repository.get("full_name") != REPOSITORY:
            continue
        run_id = _positive_int(item.get("id"))
        attempt = _positive_int(item.get("run_attempt"))
        created_at = _parse_utc(item.get("created_at"))
        raw_completed_at = item.get("completed_at")
        completed_at = _parse_utc(raw_completed_at)
        conclusion = item.get("conclusion")
        head_sha = item.get("head_sha")
        if (
            run_id is None
            or attempt is None
            or created_at is None
            or (raw_completed_at is not None and completed_at is None)
            or not isinstance(conclusion, str)
            or conclusion not in _ALLOWED_CONCLUSIONS
            or not isinstance(head_sha, str)
            or not _SHA_RE.fullmatch(head_sha)
        ):
            continue
        candidates.append(item)
    return candidates


def _select_latest_run(client: _Client) -> dict[str, object] | None:
    candidates: list[dict[str, object]] = []
    for event in ALLOWED_EVENTS:
        route = (
            f"/repos/{REPOSITORY}/actions/workflows/{WORKFLOW_FILENAME}/runs"
            f"?branch={BRANCH}&status=completed&event={event}&per_page=100"
        )
        event_candidates = _run_candidates(client.get_json(route), event)
        if event_candidates is None:
            return None
        candidates.extend(event_candidates)
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda item: (
            _parse_utc(item["created_at"]),
            int(item["id"]),
            int(item["run_attempt"]),
        ),
    )


def _hosted_windows_job(job: Mapping[str, object]) -> bool:
    labels = job.get("labels")
    return (
        job.get("runner_group_name") == "GitHub Actions"
        and isinstance(labels, list)
        and "windows-2025" in labels
    )


def _find_target_step(client: _Client, run: Mapping[str, object]) -> dict[str, object] | None:
    run_id = _positive_int(run.get("id"))
    attempt = _positive_int(run.get("run_attempt"))
    if run_id is None or attempt is None:
        return None
    route = (
        f"/repos/{REPOSITORY}/actions/runs/{run_id}/attempts/{attempt}/jobs"
        "?per_page=100"
    )
    payload = client.get_json(route)
    if not isinstance(payload, dict):
        return None
    jobs = payload.get("jobs")
    total_count = payload.get("total_count")
    if not isinstance(jobs, list) or type(total_count) is not int or total_count != len(jobs):
        return None

    matching_jobs = [
        job for job in jobs
        if isinstance(job, dict) and job.get("name") == TARGET_JOB
    ]
    if len(matching_jobs) != 1:
        return None
    job = matching_jobs[0]
    job_id = _positive_int(job.get("id"))
    if (
        job_id is None
        or job.get("status") != "completed"
        or not _hosted_windows_job(job)
        or job.get("run_id") != run_id
        or ("run_attempt" in job and job.get("run_attempt") != attempt)
        or ("head_branch" in job and job.get("head_branch") != BRANCH)
        or ("head_sha" in job and job.get("head_sha") != run.get("head_sha"))
    ):
        return None
    expected_run_url = f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{run_id}"
    if "run_url" in job and job.get("run_url") != expected_run_url:
        return None
    steps = job.get("steps")
    if not isinstance(steps, list):
        return None
    matching_steps = [
        step for step in steps
        if isinstance(step, dict) and step.get("name") == TARGET_STEP
    ]
    if len(matching_steps) != 1:
        return None
    step = matching_steps[0]
    if (
        step.get("status") != "completed"
        or step.get("conclusion") not in {"success", "failure"}
    ):
        return None

    job_completions: list[datetime] = []
    jobs_proven = True
    expected_run_url = f"https://api.github.com/repos/{REPOSITORY}/actions/runs/{run_id}"
    for candidate in jobs:
        if not isinstance(candidate, dict):
            jobs_proven = False
            continue
        candidate_completed_at = _parse_utc(candidate.get("completed_at"))
        if (
            _positive_int(candidate.get("run_id")) != run_id
            or ("run_attempt" in candidate and candidate.get("run_attempt") != attempt)
            or candidate.get("status") != "completed"
            or candidate_completed_at is None
            or ("head_branch" in candidate and candidate.get("head_branch") != BRANCH)
            or ("head_sha" in candidate and candidate.get("head_sha") != run.get("head_sha"))
            or ("run_url" in candidate and candidate.get("run_url") != expected_run_url)
        ):
            jobs_proven = False
            continue
        job_completions.append(candidate_completed_at)
    run_completed_at = max(job_completions) if jobs_proven and job_completions else None
    return {"job_id": job_id, "job": job, "step": step, "run_completed_at": run_completed_at}


# OpenAI-Codex_SourceCode04: Accept only the adjacent step from the same hosted attempt.
def _counts_metadata(
    run: Mapping[str, object], job: Mapping[str, object], unit: Mapping[str, object],
) -> tuple[tuple[int, int, int] | None, str]:
    steps = job["steps"]
    markers = [
        (index, item) for index, item in enumerate(steps)
        if isinstance(item, dict) and isinstance(item.get("name"), str)
        and (item["name"] == COUNTS_STEP_LABEL
             or item["name"].startswith((COUNTS_STEP_LABEL + " ", COUNTS_STEP_LABEL + "|")))
    ]
    if not markers:
        return None, "step_missing"
    if len(markers) != 1:
        return None, "step_ambiguous"
    if job.get("head_sha") != run.get("head_sha"):
        return None, "step_identity"
    index, marker = markers[0]
    unit_number = _positive_int(unit.get("number"))
    marker_number = _positive_int(marker.get("number"))
    if (index == 0 or steps[index - 1] is not unit or unit_number is None
            or marker_number != unit_number + 1
            or sum(isinstance(item, dict) and _positive_int(item.get("number"))
                   in (unit_number, marker_number) for item in steps) != 2):
        return None, "step_sequence"
    if (marker.get("status") != "completed" or marker.get("conclusion") != "success"
            or job.get("conclusion") not in {"success", "failure"}
            or (unit.get("conclusion") == "failure" and job.get("conclusion") != "failure")):
        return None, "step_conclusion"

    job_start = _parse_utc(job.get("started_at"))
    unit_start = _parse_utc(unit.get("started_at"))
    unit_end = _parse_utc(unit.get("completed_at"))
    marker_start = _parse_utc(marker.get("started_at"))
    marker_end = _parse_utc(marker.get("completed_at"))
    job_end = _parse_utc(job.get("completed_at"))
    run_end = _parse_utc(run.get("completed_at"))
    if (None in (job_start, unit_start, unit_end, marker_start, marker_end, job_end)
            or not job_start <= unit_start <= unit_end <= marker_start <= marker_end <= job_end
            or (run_end is not None and marker_end > run_end)
            or marker_end - unit_end > MAX_COUNTS_STEP_DELAY):
        return None, "step_time_window"

    name = marker["name"]
    if name == COUNTS_STEP_PREFIX + "unavailable":
        return None, "counts_unavailable"
    if not name.startswith(COUNTS_STEP_PREFIX):
        return None, "counts_format"
    match = _VERIFIED_COUNTS_RE.fullmatch(name[len(COUNTS_STEP_PREFIX):])
    if match is None:
        return None, "counts_format"
    total, passed, skipped, failed = map(int, match.groups())
    if total > MAX_LOG_BYTES or total != passed + skipped + failed:
        return None, "counts_arithmetic"
    if (failed == 0) != (unit["conclusion"] == "success"):
        return None, "counts_conclusion"
    return (passed, skipped, failed), "verified"


def _timestamped_step_lines(text: str, step: Mapping[str, object]) -> list[str] | None:
    started_at = _parse_utc(step.get("started_at"))
    completed_at = _parse_utc(step.get("completed_at"))
    if started_at is None or completed_at is None or completed_at < started_at:
        return None
    end_exclusive = (
        completed_at + timedelta(seconds=1)
        if completed_at.microsecond == 0
        else completed_at + timedelta(microseconds=1)
    )
    selected: list[tuple[datetime, int, str]] = []
    for index, line in enumerate(text.splitlines()):
        match = _GH_TIMESTAMP_RE.fullmatch(line)
        if match is None:
            continue
        stamp = _parse_utc(match.group("stamp"))
        if stamp is None:
            return None
        if started_at <= stamp < end_exclusive:
            selected.append((stamp, index, match.group("body")))
    if not selected:
        return None
    selected.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in selected]


def _decode_job_log(data: bytes) -> str | None:
    if not isinstance(data, bytes) or not data or len(data) > MAX_LOG_BYTES:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _parse_status(value: str) -> str | None:
    match = _TEST_STATUS_RE.fullmatch(value.strip())
    if match is None:
        return None
    status = match.group("status")
    return "skipped" if status.startswith("skipped") else status


def _bounded_log_count(value: str) -> int | None:
    # No log can contain more tests than its permitted byte length.
    if len(value) > len(str(MAX_LOG_BYTES)):
        return None
    count = int(value)
    return count if count <= MAX_LOG_BYTES else None


def _summary_details(value: str) -> dict[str, int] | None:
    if not value:
        return {}
    details: dict[str, int] = {}
    for piece in value.split(","):
        match = _SUMMARY_PAIR_RE.fullmatch(piece.strip())
        if match is None or match.group(1) not in {"failures", "errors", "skipped"}:
            return None
        key = match.group(1)
        count = _bounded_log_count(match.group(2))
        if key in details or count is None:
            return None
        details[key] = count
    return details


def parse_unittest_output(lines: Iterable[str]) -> tuple[int, int, int] | None:
    """Return passed, skipped and failed counts only when IDs and summaries agree."""
    counts, _diagnostic = _parse_unittest_output(lines)
    return counts


def _parse_unittest_output(
    lines: Iterable[str],
) -> tuple[tuple[int, int, int] | None, _Diagnostic]:
    results: dict[str, str] = {}
    headers: set[str] = set()
    active_id: str | None = None
    active_requires_docstring = False
    warning_source_allowed: bool | None = None
    invalid = False
    subtest_seen = False
    ran: list[int | None] = []
    ok_summaries: list[dict[str, int] | None] = []
    failed_summaries: list[dict[str, int] | None] = []

    def finish(status: str | None) -> None:
        nonlocal active_id, active_requires_docstring, warning_source_allowed, invalid
        if active_id is None or status not in {"ok", "skipped", "FAIL", "ERROR"}:
            invalid = True
        elif active_id in results:
            invalid = True
        else:
            results[active_id] = status
        active_id = None
        active_requires_docstring = False
        warning_source_allowed = None

    for line in lines:
        text = line.rstrip("\r\n")
        header = _TEST_HEADER_RE.fullmatch(text)
        if active_id is not None and active_requires_docstring:
            # Another test header cannot be the preceding test's description.
            docstring_match = _DOCSTRING_STATUS_RE.fullmatch(text.strip()) if header is None else None
            if docstring_match is not None:
                finish(_parse_status(docstring_match.group("status")))
                continue
            invalid = True
            active_id = None
            active_requires_docstring = False

        if header is not None:
            name = header.group("name")
            identifier = header.group("identifier")
            tail = header.group("tail")
            if identifier.rsplit(".", 1)[-1] != name:
                invalid = True
                continue
            if tail.startswith(" ("):
                subtest_seen = True
                continue
            headers.add(identifier)
            if (
                active_id is not None or identifier in results
                or ran or ok_summaries or failed_summaries
            ):
                invalid = True
                active_id = None
                active_requires_docstring = False
            active_id = identifier
            warning_source_allowed = None
            normalized_tail = tail.strip()
            if normalized_tail:
                if normalized_tail.startswith("("):
                    subtest_seen = True
                    active_id = None
                    continue
                status = _parse_status(normalized_tail)
                if status is not None:
                    finish(status)
                elif (
                    normalized_tail.startswith("... ")
                    and _PYTHON_WARNING_RE.fullmatch(normalized_tail[4:])
                ):
                    # Python can write a warning on unittest's pending status line.
                    warning_source_allowed = True
                elif normalized_tail != "...":
                    invalid = True
                    active_id = None
            else:
                active_requires_docstring = True
            continue

        if active_id is not None and warning_source_allowed is not None:
            status = _parse_status(text)
            if status is not None and text == text.strip() and not text.startswith("..."):
                finish(status)
            elif _PYTHON_WARNING_RE.fullmatch(text):
                warning_source_allowed = True
            elif (
                warning_source_allowed and status is None
                and _WARNING_SOURCE_RE.fullmatch(text)
                and _DOCSTRING_STATUS_RE.fullmatch(text.strip()) is None
            ):
                warning_source_allowed = False
            else:
                invalid = True
            continue

        if active_id is not None:
            status = _parse_status(text.strip())
            if status is not None:
                finish(status)
                continue
            if text.strip().startswith(("expected failure", "unexpected success")):
                invalid = True
                continue
        elif (
            _parse_status(text.strip()) is not None
            or _DOCSTRING_STATUS_RE.fullmatch(text.strip()) is not None
        ):
            invalid = True
            continue

        run_match = _RUN_SUMMARY_RE.fullmatch(text.strip())
        if run_match is not None:
            if active_id is not None:
                invalid = True
            ran.append(_bounded_log_count(run_match.group(1)))
            continue
        ok_match = _OK_SUMMARY_RE.fullmatch(text.strip())
        if ok_match is not None:
            if active_id is not None:
                invalid = True
            ok_summaries.append(_summary_details(ok_match.group("details") or ""))
            continue
        failed_match = _FAILED_SUMMARY_RE.fullmatch(text.strip())
        if failed_match is not None:
            if active_id is not None:
                invalid = True
            failed_summaries.append(_summary_details(failed_match.group("details") or ""))

    summary_total = len(ok_summaries) + len(failed_summaries)
    declared = ran[0] if len(ran) == 1 else None
    if summary_total > 1:
        summary = "ambiguous"
    elif ok_summaries:
        summary = "ok" if ok_summaries[0] is not None else "invalid"
    elif failed_summaries:
        summary = "failed" if failed_summaries[0] is not None else "invalid"
    else:
        summary = "missing"

    def outcome(code: str, counts: tuple[int, int, int] | None = None):
        return counts, _Diagnostic(code, len(headers), len(results), declared, summary, summary_total)

    if active_id is not None or invalid or subtest_seen:
        return outcome("parser_ambiguous")
    if len(ran) > 1 or summary_total > 1:
        return outcome("summary_ambiguous")
    if not ran or not summary_total:
        return outcome("summary_missing")
    if declared is None or summary == "invalid":
        return outcome("summary_invalid")
    if len(results) != declared or len(headers) != len(results):
        return outcome("count_mismatch")

    passed = sum(status == "ok" for status in results.values())
    skipped = sum(status == "skipped" for status in results.values())
    failures = sum(status == "FAIL" for status in results.values())
    errors = sum(status == "ERROR" for status in results.values())
    failed = failures + errors
    total = len(results)

    if ok_summaries:
        details = ok_summaries[0]
        if (
            details is None
            or failed != 0
            or details.get("failures", 0) != 0
            or details.get("errors", 0) != 0
            or details.get("skipped", 0) != skipped
            or passed + skipped != total
        ):
            return outcome("summary_mismatch")
        return outcome("success", (passed, skipped, 0))

    details = failed_summaries[0]
    if details is None or (
        failed == 0
        or details.get("failures", 0) != failures
        or details.get("errors", 0) != errors
        or details.get("skipped", 0) != skipped
        or passed + skipped + failed != total
    ):
        return outcome("summary_mismatch")
    return outcome("success", (passed, skipped, failed))


def _step_counts(
    client: _Client, step_info: Mapping[str, object]
) -> tuple[tuple[int, int, int] | None, _Diagnostic]:
    job_id = _positive_int(step_info.get("job_id"))
    step = step_info.get("step")
    if job_id is None or not isinstance(step, dict):
        return None, _Diagnostic("job_step_unavailable")
    started_at = _parse_utc(step.get("started_at"))
    completed_at = _parse_utc(step.get("completed_at"))
    if started_at is None or completed_at is None or completed_at < started_at:
        return None, _Diagnostic("step_timestamps_invalid")
    archive = client.get_bytes(
        f"/repos/{REPOSITORY}/actions/jobs/{job_id}/logs",
        max_bytes=MAX_LOG_BYTES,
    )
    if archive is None:
        return None, _Diagnostic("log_read_failed")
    if not isinstance(archive, bytes) or not archive or len(archive) > MAX_LOG_BYTES:
        return None, _Diagnostic("log_payload_invalid")
    text = _decode_job_log(archive)
    if text is None:
        return None, _Diagnostic("log_utf8_invalid")
    lines = _timestamped_step_lines(text, step)
    if lines is None:
        return None, _Diagnostic("step_log_window_unavailable")
    return _parse_unittest_output(lines)


def _duration_seconds(
    run: Mapping[str, object], completed_at: datetime | None = None
) -> float | None:
    started = _parse_utc(run.get("run_started_at"))
    completed = completed_at or _parse_utc(run.get("completed_at"))
    if started is None or completed is None or completed < started:
        return None
    return round((completed - started).total_seconds(), 3)


def collect_metrics(client: _Client) -> dict[str, object]:
    """Select the newest completed eligible event and its exact hosted suite step."""
    record, _diagnostic = _collect_metrics(client)
    return record


def _collect_metrics(client: _Client) -> tuple[dict[str, object], _Diagnostic]:
    run = _select_latest_run(client)
    if run is None:
        return _empty_record(), _Diagnostic("run_unavailable")
    step_info = _find_target_step(client, run)
    if step_info is None:
        return _empty_record(), _Diagnostic("job_step_unavailable")
    step = step_info.get("step")
    if not isinstance(step, dict):
        return _empty_record(), _Diagnostic("job_step_unavailable")
    if step.get("started_at") is None or step.get("completed_at") is None:
        return _empty_record(), _Diagnostic("step_timestamps_missing")
    if _parse_utc(step["started_at"]) is None or _parse_utc(step["completed_at"]) is None:
        return _empty_record(), _Diagnostic("step_timestamps_invalid")
    completed_at = _parse_utc(run.get("completed_at"))
    if completed_at is None:
        candidate_completion = step_info.get("run_completed_at")
        if isinstance(candidate_completion, datetime):
            completed_at = candidate_completion
    run_id = _positive_int(run.get("id"))
    head_sha = run.get("head_sha")
    conclusion = run.get("conclusion")
    if (
        completed_at is None
        or run_id is None
        or not isinstance(head_sha, str)
        or not isinstance(conclusion, str)
        or conclusion not in _ALLOWED_CONCLUSIONS
    ):
        return _empty_record(), _Diagnostic("run_metadata_invalid")

    record: dict[str, object] = {
        "schemaVersion": 1,
        "modifiedBy": MODIFIED_BY,
        "available": True,
        "runUrl": f"https://github.com/{REPOSITORY}/actions/runs/{run_id}",
        "commit": head_sha,
        "conclusion": conclusion,
        "completedAt": _format_utc(completed_at),
        "passed": None,
        "skipped": None,
        "failed": None,
        "durationSeconds": _duration_seconds(run, completed_at),
    }
    counts, diagnostic = _step_counts(client, step_info)
    if diagnostic.code == "log_read_failed" or counts is not None:
        metadata, status = _counts_metadata(run, step_info["job"], step)
        if diagnostic.code == "log_read_failed":
            diagnostic = diagnostic._replace(fallback=status)
            if metadata is not None:
                counts = metadata
                diagnostic = diagnostic._replace(code="success")
        elif status != "step_missing" and metadata != counts:
            counts = None
            diagnostic = diagnostic._replace(
                code="count_metadata_conflict",
                fallback="counts_mismatch" if metadata is not None else status,
            )
    if counts is not None:
        record["passed"], record["skipped"], record["failed"] = counts
    return record, diagnostic


def _write_exclusive(out_dir: Path, record: Mapping[str, object]) -> bool:
    target = out_dir / "data" / "tests.json"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        data = (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        with target.open("xb") as output:
            output.write(data)
    except (OSError, TypeError, ValueError):
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, metavar="OUT")
    args = parser.parse_args(argv)
    target = Path(args.out) / "data" / "tests.json"
    if target.exists():
        return 2
    try:
        record, diagnostic = _collect_metrics(_GitHubClient())
    except Exception:
        record, diagnostic = _empty_record(), _Diagnostic("internal_error")
    _emit_diagnostic(diagnostic)
    return 0 if _write_exclusive(Path(args.out), record) else 2


if __name__ == "__main__":
    raise SystemExit(main())

# OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_Metrics45r_SC04
