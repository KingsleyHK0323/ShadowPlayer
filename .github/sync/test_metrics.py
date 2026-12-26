"""Synthetic-only tests for GitHub Windows suite metric parsing.

Run in hosted CI with:
    python3 -B .github/sync/test_metrics.py

Fixtures contain no real job logs, credentials, or user data.
OpenAI-Codex_SourceCode04
"""

from __future__ import annotations

from contextlib import redirect_stderr
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import metrics


def _run(run_id: int, *, event: str, created: str, conclusion: str) -> dict[str, object]:
    return {
        "id": run_id,
        "run_attempt": 2,
        "path": metrics.WORKFLOW_PATH,
        "event": event,
        "head_branch": "Source_Code",
        "status": "completed",
        "conclusion": conclusion,
        "head_sha": "a" * 40,
        "created_at": created,
        "run_started_at": "2026-12-22T00:00:00Z",
        "completed_at": "2026-12-22T00:03:30.500Z",
        "repository": {"full_name": "KingsleyHK0323/ShadowPlayer"},
    }


def _job_payload(job_id: int, *, runner_group: str = "GitHub Actions") -> dict[str, object]:
    return {
        "total_count": 1,
        "jobs": [{
            "id": job_id,
            "run_id": 11,
            "run_attempt": 2,
            "run_url": "https://api.github.com/repos/KingsleyHK0323/ShadowPlayer/actions/runs/11",
            "head_branch": "Source_Code",
            "head_sha": "a" * 40,
            "name": metrics.TARGET_JOB,
            "status": "completed",
            "conclusion": "failure",
            "completed_at": "2026-12-22T00:02:00Z",
            "runner_name": "synthetic-runner-label",
            "runner_group_name": runner_group,
            "labels": ["windows-2025"],
            "steps": [{
                "name": metrics.TARGET_STEP,
                "status": "completed",
                "conclusion": "success",
                "started_at": "2026-12-22T00:01:00Z",
                "completed_at": "2026-12-22T00:02:00Z",
            }],
        }],
    }


def _log(lines: list[str], *, bom: bool = False) -> bytes:
    return ("\n".join(lines) + "\n").encode("utf-8-sig" if bom else "utf-8")


def _ts(second: int, body: str) -> str:
    return f"2026-12-22T00:01:{second:02d}Z {body}"


class _FakeClient:
    def __init__(
        self, runs: dict[str, object], jobs: dict[str, object], logs: bytes | None
    ) -> None:
        self.runs = runs
        self.jobs = jobs
        self.logs = logs
        self.json_routes: list[str] = []
        self.byte_routes: list[str] = []

    def get_json(self, route: str) -> object | None:
        self.json_routes.append(route)
        return self.runs.get(route) if "/workflows/" in route else self.jobs.get(route)

    def get_bytes(self, route: str, *, max_bytes: int) -> bytes | None:
        self.byte_routes.append(route)
        return self.logs if self.logs is not None and len(self.logs) <= max_bytes else None


def _fixture_client() -> _FakeClient:
    push = _run(
        10, event="push", created="2026-12-21T23:59:00Z", conclusion="success"
    )
    dispatch = _run(
        11, event="workflow_dispatch", created="2026-12-22T00:00:00Z", conclusion="failure"
    )
    run_payloads: dict[str, object] = {}
    for event, item in (("push", push), ("workflow_dispatch", dispatch)):
        route = (
            f"/repos/{metrics.REPOSITORY}/actions/workflows/{metrics.WORKFLOW_FILENAME}/runs"
            f"?branch={metrics.BRANCH}&status=completed&event={event}&per_page=100"
        )
        run_payloads[route] = {"total_count": 1, "workflow_runs": [item]}
    jobs = {
        f"/repos/{metrics.REPOSITORY}/actions/runs/11/attempts/2/jobs?per_page=100":
            _job_payload(111)
    }
    lines = [
        _ts(1, "test_direct (tests.python.sample.test_metrics.Suite.test_direct) ... ok"),
        _ts(2, "test_doc (tests.python.sample.test_metrics.Suite.test_doc)"),
        _ts(3, "synthetic docstring description ... ok"),
        _ts(4, "test_warning (tests.python.sample.test_metrics.Suite.test_warning) ..."),
        _ts(5, "..."),
        _ts(6, "RuntimeWarning: synthetic warning text"),
        _ts(7, "ok"),
        _ts(8, "Ran 3 tests in 0.204s"),
        _ts(9, "OK"),
    ]
    return _FakeClient(run_payloads, jobs, _log(lines, bom=True))


def _counts_fixture(totals="total=3 passed=3 skipped=0 failed=0"):
    client = _fixture_client()
    job = next(iter(client.jobs.values()))["jobs"][0]
    job["started_at"] = "2026-12-22T00:00:59Z"
    job["completed_at"] = "2026-12-22T00:03:20Z"
    unit = job["steps"][0]
    unit["number"] = 9
    marker = {
        "name": metrics.COUNTS_STEP_PREFIX + totals,
        "number": 10,
        "started_at": "2026-12-22T00:02:00Z",
        "completed_at": "2026-12-22T00:02:01Z",
        "status": "completed",
        "conclusion": "success",
    }
    job["steps"].append(marker)
    return client, job, unit, marker


_INLINE_WARNING = (
    r"D:\a\Synthetic\Synthetic\src\python\example.py:278: "
    "DeprecationWarning: synthetic compatibility warning"
)
_TEST_ROW = "test_warning (tests.python.synthetic.Suite.test_warning)"


class ParseOutputTests(unittest.TestCase):
    def test_inline_python_warning_keeps_the_test_open_until_status(self) -> None:
        lines = [
            f"{_TEST_ROW} ... {_INLINE_WARNING}",
            "  example.call()",
            r"C:\hostedtoolcache\windows\Python\3.14.11\x64\Lib\sample.py:538: "
            "ResourceWarning: synthetic cleanup warning",
            "  resource.close()",
            "ok",
            "Ran 1 test in 0.001s",
            "OK",
        ]
        self.assertEqual(metrics.parse_unittest_output(lines), (1, 0, 0))

    def test_inline_warning_rejects_ambiguous_or_incomplete_rows(self) -> None:
        header = f"{_TEST_ROW} ... {_INLINE_WARNING}"
        summary = ["Ran 1 test in 0.001s", "OK"]
        cases = (
            [f"{_TEST_ROW} ... DeprecationWarning: unlocated", "ok"],
            [f"{_TEST_ROW} ... example.py:278: DeprecationWarning: relative path", "ok"],
            [f"{_TEST_ROW} ... " + _INLINE_WARNING.replace(":278:", ":0:"), "ok"],
            [f"{_TEST_ROW} ... " + _INLINE_WARNING.replace(".py:", ".txt:"), "ok"],
            [f"{_TEST_ROW} ... " + _INLINE_WARNING.replace("DeprecationWarning", "FakeWarning"), "ok"],
            [header, "  ok"],
            [header, "  sample() ... ok", "ok"],
            [header, f"  {_TEST_ROW} (value=1) ... FAIL", "ok"],
            [header, "unexpected output", "ok"],
            [header, "  first_call()", "  unexpected second line", "ok"],
            [header, "  example.call()"],
            [header, "ok", "ok"],
        )
        for index, lines in enumerate(cases):
            with self.subTest(case=index):
                self.assertIsNone(metrics.parse_unittest_output(lines + summary))

        late = [header, "ok", "Ran 2 tests in 0.001s", "OK",
                "test_extra (tests.python.synthetic.Suite.test_extra) ... ok"]
        self.assertIsNone(metrics.parse_unittest_output(late))

    def test_direct_docstring_and_delayed_status_rows(self) -> None:
        lines = [
            "test_direct (tests.python.sample.test_metrics.Suite.test_direct) ... ok",
            "test_docstring (tests.python.sample.test_metrics.Suite.test_docstring)",
            "synthetic description ... ok",
            "test_warning (tests.python.sample.test_metrics.Suite.test_warning) ...",
            "...",
            "RuntimeWarning: synthetic warning",
            "ok",
            "Ran 3 tests in 0.204s",
            "OK",
        ]
        self.assertEqual(metrics.parse_unittest_output(lines), (3, 0, 0))

    def test_docstring_status_must_be_the_immediate_unambiguous_line(self) -> None:
        delayed = [
            "test_docstring (tests.python.sample.test_metrics.Suite.test_docstring)",
            "synthetic description",
            "... ok",
            "Ran 1 test in 0.010s",
            "OK",
        ]
        noisy_suffix = [
            "test_docstring (tests.python.sample.test_metrics.Suite.test_docstring)",
            "synthetic description ... ok extra text",
            "Ran 1 test in 0.010s",
            "OK",
        ]
        contradictory = [
            "test_docstring (tests.python.sample.test_metrics.Suite.test_docstring)",
            "synthetic description ... ok",
            "FAIL",
            "Ran 1 test in 0.010s",
            "FAILED (failures=1)",
        ]
        self.assertIsNone(metrics.parse_unittest_output(delayed))
        self.assertIsNone(metrics.parse_unittest_output(noisy_suffix))
        self.assertIsNone(metrics.parse_unittest_output(contradictory))

    def test_another_header_cannot_finish_an_unterminated_docstring_row(self) -> None:
        lines = [
            "test_first (tests.python.synthetic.Suite.test_first)",
            "test_second (tests.python.synthetic.Suite.test_second) ... ok",
            "Ran 1 test in 0.010s",
            "OK",
        ]
        self.assertIsNone(metrics.parse_unittest_output(lines))

    def test_verdict_must_agree_with_failure_counts(self) -> None:
        for summary in ("OK (failures=1)", "OK (errors=1)", "FAILED (skipped=0)"):
            with self.subTest(summary=summary):
                self.assertIsNone(metrics.parse_unittest_output([
                    "test_ok (tests.python.synthetic.Suite.test_ok) ... ok",
                    "Ran 1 test in 0.010s",
                    summary,
                ]))

    def test_1692_unique_ids_reconcile_to_suite_summary(self) -> None:
        lines = [
            f"test_case_{number} (tests.python.synthetic.test_metrics.Suite.test_case_{number}) ... ok"
            for number in range(1692)
        ]
        lines.extend(["Ran 1692 tests in 1.692s", "OK"])
        self.assertEqual(metrics.parse_unittest_output(lines), (1692, 0, 0))

    def test_1694_unique_ids_reconcile_to_latest_suite_shape(self) -> None:
        lines = [
            f"test_case_{number} (tests.python.synthetic.test_metrics.Suite.test_case_{number}) ... ok"
            for number in range(1694)
        ]
        lines.extend(["Ran 1694 tests in 1.694s", "OK"])
        self.assertEqual(metrics.parse_unittest_output(lines), (1694, 0, 0))

    def test_failure_error_and_skip_counts_reconcile_with_summary(self) -> None:
        lines = [
            "test_ok (tests.python.sample.test_metrics.Suite.test_ok) ... ok",
            "test_skip (tests.python.sample.test_metrics.Suite.test_skip) ... skipped 'synthetic'",
            "test_fail (tests.python.sample.test_metrics.Suite.test_fail) ... FAIL",
            "test_error (tests.python.sample.test_metrics.Suite.test_error) ... ERROR",
            "Ran 4 tests in 0.010s",
            "FAILED (failures=1, errors=1, skipped=1)",
        ]
        self.assertEqual(metrics.parse_unittest_output(lines), (1, 1, 2))

    def test_subtest_output_is_not_counted_as_an_extra_test(self) -> None:
        lines = [
            "test_parent (tests.python.sample.test_metrics.Suite.test_parent) (case='x') ... FAIL",
            "Ran 1 test in 0.010s",
            "FAILED (failures=1)",
        ]
        self.assertIsNone(metrics.parse_unittest_output(lines))

    def test_expected_failure_summary_is_unknown(self) -> None:
        lines = [
            "test_expected (tests.python.sample.test_metrics.Suite.test_expected) ... expected failure",
            "Ran 1 test in 0.010s",
            "OK (expected failures=1)",
        ]
        self.assertIsNone(metrics.parse_unittest_output(lines))

    def test_duplicate_ids_or_total_mismatch_are_unknown(self) -> None:
        duplicate = [
            "test_one (tests.python.sample.test_metrics.Suite.test_one) ... ok",
            "test_one (tests.python.sample.test_metrics.Suite.test_one) ... ok",
            "Ran 2 tests in 0.010s",
            "OK",
        ]
        mismatch = [
            "test_one (tests.python.sample.test_metrics.Suite.test_one) ... ok",
            "Ran 2 tests in 0.010s",
            "OK",
        ]
        self.assertIsNone(metrics.parse_unittest_output(duplicate))
        self.assertIsNone(metrics.parse_unittest_output(mismatch))


class CollectionTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode04: Model the hosted suite shape without copying log text.
    def test_2091_hosted_rows_with_44_docstrings_and_no_warnings(self) -> None:
        lines = []
        for number in range(2091):
            name = f"test_case_{number}"
            header = f"{name} (tests.python.synthetic.Suite.{name})"
            if 34 <= number < 78:
                lines.extend((_ts(1, header), _ts(1, "A synthetic description. ... ok")))
            else:
                status = "skipped 'synthetic'" if number < 34 else "ok"
                lines.append(_ts(1, f"{header} ... {status}"))
        lines.extend((
            "2026-12-22T00:02:00.2500000Z Ran 2091 tests in 2.091s",
            "2026-12-22T00:02:00.5000000Z OK (skipped=34)",
            "2026-12-22T00:02:01.0000000Z Ran 8 tests in 1.0s",
        ))
        client = _fixture_client()
        client.logs = _log(lines, bom=True)
        record, diagnostic = metrics._collect_metrics(client)
        self.assertEqual((record["passed"], record["skipped"], record["failed"]), (2057, 34, 0))
        self.assertEqual(record["conclusion"], "failure")
        self.assertEqual(diagnostic, metrics._Diagnostic("success", 2091, 2091, 2091, "ok", 1))
        self.assertEqual(client.byte_routes, [
            f"/repos/{metrics.REPOSITORY}/actions/jobs/111/logs",
        ])
        self.assertEqual(len(client.json_routes), 3)

    def test_metrics_diagnostic_codes_fail_closed(self) -> None:
        row = "test_one (tests.python.synthetic.Suite.test_one) ... ok"
        ran = "Ran 1 test in 0.100s"
        summary = "OK"
        cases = (
            (None, "log_read_failed", None, None, None, None, None),
            (b"", "log_payload_invalid", None, None, None, None, None),
            (b"\xff", "log_utf8_invalid", None, None, None, None, None),
            (_log(["2026-12-22T00:00:00Z outside"]), "step_log_window_unavailable",
             None, None, None, None, None),
            (_log([_ts(1, line) for line in (row, ran)]),
             "summary_missing", 1, 1, 1, "missing", 0),
            (_log([_ts(1, line) for line in (row, row, ran, summary)]),
             "parser_ambiguous", 1, 1, 1, "ok", 1),
            (_log([_ts(1, line) for line in (row, ran, summary, summary)]),
             "summary_ambiguous", 1, 1, 1, "ambiguous", 2),
            (_log([_ts(1, line) for line in (row, "Ran 2 tests in 0.100s", summary)]),
             "count_mismatch", 1, 1, 2, "ok", 1),
            (_log([_ts(1, line) for line in (row, ran, "OK (skipped=1)")]),
             "summary_mismatch", 1, 1, 1, "ok", 1),
            (_log([_ts(1, line) for line in (row, ran, "OK (skipped=999999999999)")]),
             "summary_invalid", 1, 1, 1, "invalid", 1),
        )
        for logs, *expected in cases:
            with self.subTest(code=expected[0]):
                client = _fixture_client()
                client.logs = logs
                record, diagnostic = metrics._collect_metrics(client)
                self.assertTrue(record["available"])
                self.assertEqual((record["passed"], record["skipped"], record["failed"]),
                                 (None, None, None))
                fallback = "step_missing" if expected[0] == "log_read_failed" else None
                self.assertEqual(diagnostic, metrics._Diagnostic(*expected, fallback=fallback))
                self.assertEqual(len(client.byte_routes), 1)

    def test_verified_metadata_recovers_success_and_test_failure_after_log_read_error(self):
        cases = (
            ("success", "total=2091 passed=2057 skipped=34 failed=0", (2057, 34, 0)),
            ("failure", "total=3 passed=1 skipped=1 failed=1", (1, 1, 1)),
        )
        for conclusion, totals, expected in cases:
            with self.subTest(conclusion=conclusion):
                client, _job, unit, _marker = _counts_fixture(totals)
                unit["conclusion"] = conclusion
                client.logs = None
                record, diagnostic = metrics._collect_metrics(client)
                self.assertEqual((record["passed"], record["skipped"], record["failed"]), expected)
                self.assertEqual(record["conclusion"], "failure")
                self.assertEqual(diagnostic, metrics._Diagnostic("success", fallback="verified"))
                self.assertEqual(len(client.json_routes), 3)
                self.assertEqual(client.byte_routes, [
                    f"/repos/{metrics.REPOSITORY}/actions/jobs/111/logs",
                ])

    def test_metadata_requires_a_single_adjacent_completed_step_in_the_same_attempt(self):
        for issue, expected in (
            ("duplicate", "step_ambiguous"),
            ("number", "step_sequence"),
            ("order", "step_sequence"),
            ("interposed", "step_sequence"),
            ("number_duplicate", "step_sequence"),
            ("head", "step_identity"),
            ("missing_job_start", "step_time_window"),
            ("early", "step_time_window"),
            ("late", "step_time_window"),
            ("after_run", "step_time_window"),
            ("failed_marker", "step_conclusion"),
            ("cancelled_job", "step_conclusion"),
            ("unavailable", "counts_unavailable"),
            ("junk", "counts_format"),
            ("sum", "counts_arithmetic"),
            ("verdict", "counts_conclusion"),
        ):
            with self.subTest(issue=issue):
                client, job, _unit, marker = _counts_fixture()
                client.logs = None
                if issue == "duplicate":
                    job["steps"].append(dict(marker, number=11))
                elif issue == "number":
                    marker["number"] = 11
                elif issue == "order":
                    job["steps"].reverse()
                elif issue == "interposed":
                    job["steps"].insert(1, {"name": "Other", "number": 11})
                elif issue == "number_duplicate":
                    job["steps"].append({"name": "Other", "number": 10})
                elif issue == "head":
                    del job["head_sha"]
                elif issue == "missing_job_start":
                    del job["started_at"]
                elif issue == "early":
                    marker["started_at"] = "2026-12-22T00:01:59Z"
                elif issue == "late":
                    marker.update(started_at="2026-12-22T00:04:01Z",
                                  completed_at="2026-12-22T00:04:02Z")
                    job["completed_at"] = "2026-12-22T00:04:10Z"
                    for value in client.runs.values():
                        for run in value["workflow_runs"]:
                            run["completed_at"] = "2026-12-22T00:04:20Z"
                elif issue == "after_run":
                    marker.update(started_at="2026-12-22T00:03:31Z",
                                  completed_at="2026-12-22T00:03:32Z")
                    job["completed_at"] = "2026-12-22T00:03:35Z"
                elif issue == "failed_marker":
                    marker["conclusion"] = "failure"
                elif issue == "cancelled_job":
                    job["conclusion"] = "cancelled"
                elif issue == "unavailable":
                    marker["name"] = metrics.COUNTS_STEP_PREFIX + "unavailable"
                elif issue == "junk":
                    marker["name"] += " extra"
                elif issue == "sum":
                    marker["name"] = metrics.COUNTS_STEP_PREFIX + "total=4 passed=3 skipped=0 failed=0"
                else:
                    marker["name"] = metrics.COUNTS_STEP_PREFIX + "total=3 passed=2 skipped=0 failed=1"

                record, diagnostic = metrics._collect_metrics(client)
                self.assertTrue(record["available"])
                self.assertEqual((record["passed"], record["skipped"], record["failed"]),
                                 (None, None, None))
                self.assertEqual(diagnostic, metrics._Diagnostic("log_read_failed", fallback=expected))
                self.assertEqual(len(client.byte_routes), 1)

    def test_readable_log_must_agree_with_new_metadata(self):
        for shown, code, expected in (
            ("total=3 passed=3 skipped=0 failed=0", "success", (3, 0, 0)),
            ("total=4 passed=4 skipped=0 failed=0", "count_metadata_conflict", (None, None, None)),
            ("unavailable", "count_metadata_conflict", (None, None, None)),
        ):
            with self.subTest(shown=shown):
                client, _job, _unit, _marker = _counts_fixture(shown)
                record, diagnostic = metrics._collect_metrics(client)
                self.assertEqual((record["passed"], record["skipped"], record["failed"]), expected)
                self.assertEqual(diagnostic.code, code)

    def test_metadata_is_not_a_fallback_for_readable_but_invalid_suite(self):
        client, _job, _unit, _marker = _counts_fixture()
        client.logs = _log([_ts(1, "Ran 3 tests in 0.1s"), _ts(2, "OK")])
        record, diagnostic = metrics._collect_metrics(client)
        self.assertEqual((record["passed"], record["skipped"], record["failed"]), (None, None, None))
        self.assertEqual(diagnostic.code, "count_mismatch")
        self.assertIsNone(diagnostic.fallback)

    def test_step_timestamp_errors_are_classified_without_a_log_request(self) -> None:
        for missing in (True, False):
            with self.subTest(missing=missing):
                client = _fixture_client()
                step = next(iter(client.jobs.values()))["jobs"][0]["steps"][0]
                if missing:
                    del step["started_at"]
                else:
                    step["started_at"] = "not-a-timestamp"
                record, diagnostic = metrics._collect_metrics(client)
                self.assertEqual(record, metrics._empty_record())
                self.assertEqual(diagnostic.code,
                                 "step_timestamps_missing" if missing else "step_timestamps_invalid")
                self.assertEqual(client.byte_routes, [])

    def test_hosted_warning_suite_populates_counts_without_publishing_log_text(self) -> None:
        lines = [
            f"test_case_{number} (tests.python.synthetic.Suite.test_case_{number}) ... "
            + ("skipped 'synthetic'" if number < 31 else "ok")
            for number in range(1922)
        ]
        lines.extend([
            f"{_TEST_ROW} ... {_INLINE_WARNING}",
            "  example.call()",
            _INLINE_WARNING,
            "  example.call_again()",
            "ok",
            "test_compat (tests.python.synthetic.Suite.test_compat) ... " + _INLINE_WARNING,
            "  example.compat()",
            "ok",
            "test_cleanup (tests.python.synthetic.Suite.test_cleanup) ... "
            r"C:\hostedtoolcache\windows\Python\3.14.11\x64\Lib\sample.py:538: "
            "ResourceWarning: synthetic cleanup warning",
            "  resource.close()",
            "ok",
            "Ran 1925 tests in 1.925s",
            "OK (skipped=31)",
        ])
        for invalid in (False, True):
            with self.subTest(invalid=invalid), tempfile.TemporaryDirectory() as directory:
                client = _fixture_client()
                hosted_lines = [
                    line.replace(":278:", ":0:") if invalid else line for line in lines
                ]
                client.logs = _log([_ts(1, line) for line in hosted_lines])
                expected = (None, None, None) if invalid else (1894, 31, 0)
                target = Path(directory)
                with mock.patch.object(metrics, "_GitHubClient", return_value=client):
                    self.assertEqual(metrics.main(["--out", str(target)]), 0)
                payload = (target / "data" / "tests.json").read_text(encoding="utf-8")
                exported = json.loads(payload)
                self.assertTrue(exported["available"])
                self.assertEqual(
                    (exported["passed"], exported["skipped"], exported["failed"]), expected,
                )
                self.assertEqual(exported["conclusion"], "failure")
                self.assertEqual(
                    client.byte_routes, [f"/repos/{metrics.REPOSITORY}/actions/jobs/111/logs"],
                )
                self.assertNotIn("synthetic compatibility warning", payload)
                self.assertNotIn("hostedtoolcache", payload)
                self.assertNotIn("tests.python.synthetic", payload)

    def test_newest_allowed_event_and_whole_run_conclusion(self) -> None:
        client = _fixture_client()
        record = metrics.collect_metrics(client)
        self.assertTrue(record["available"])
        self.assertEqual(
            record["runUrl"],
            "https://github.com/KingsleyHK0323/ShadowPlayer/actions/runs/11",
        )
        self.assertEqual(record["commit"], "a" * 40)
        self.assertEqual(record["conclusion"], "failure")
        self.assertEqual(
            (record["passed"], record["skipped"], record["failed"]), (3, 0, 0)
        )
        self.assertEqual(record["durationSeconds"], 210.5)
        self.assertEqual(
            client.byte_routes,
            [f"/repos/{metrics.REPOSITORY}/actions/jobs/111/logs"],
        )

    def test_missing_run_completion_uses_latest_completed_job_not_updated_at(self) -> None:
        client = _fixture_client()
        dispatch = next(
            item
            for payload in client.runs.values()
            for item in payload["workflow_runs"]
            if item["id"] == 11
        )
        dispatch.pop("completed_at")
        dispatch["updated_at"] = "2026-12-22T00:08:00Z"
        jobs = client.jobs[
            f"/repos/{metrics.REPOSITORY}/actions/runs/11/attempts/2/jobs?per_page=100"
        ]["jobs"]
        later_job = dict(jobs[0])
        later_job["id"] = 112
        later_job["name"] = "Synthetic completed job"
        later_job["completed_at"] = "2026-12-22T00:03:30.500Z"
        later_job["steps"] = []
        jobs.append(later_job)
        client.jobs[
            f"/repos/{metrics.REPOSITORY}/actions/runs/11/attempts/2/jobs?per_page=100"
        ]["total_count"] = 2

        record = metrics.collect_metrics(client)
        self.assertTrue(record["available"])
        self.assertEqual(record["completedAt"], "2026-12-22T00:03:30.500000Z")
        self.assertEqual(record["durationSeconds"], 210.5)

    def test_run_completion_remains_authoritative_over_later_job_time(self) -> None:
        client = _fixture_client()
        jobs = client.jobs[
            f"/repos/{metrics.REPOSITORY}/actions/runs/11/attempts/2/jobs?per_page=100"
        ]["jobs"]
        later_job = dict(jobs[0])
        later_job["id"] = 112
        later_job["name"] = "Synthetic completed job"
        later_job["completed_at"] = "2026-12-22T00:04:00Z"
        later_job["steps"] = []
        jobs.append(later_job)
        client.jobs[
            f"/repos/{metrics.REPOSITORY}/actions/runs/11/attempts/2/jobs?per_page=100"
        ]["total_count"] = 2

        record = metrics.collect_metrics(client)
        self.assertEqual(record["completedAt"], "2026-12-22T00:03:30.500000Z")
        self.assertEqual(record["durationSeconds"], 210.5)

    def test_missing_run_completion_needs_complete_same_run_jobs(self) -> None:
        client = _fixture_client()
        dispatch = next(
            item
            for payload in client.runs.values()
            for item in payload["workflow_runs"]
            if item["id"] == 11
        )
        dispatch.pop("completed_at")
        jobs = client.jobs[
            f"/repos/{metrics.REPOSITORY}/actions/runs/11/attempts/2/jobs?per_page=100"
        ]["jobs"]
        unrelated_job = dict(jobs[0])
        unrelated_job["id"] = 112
        unrelated_job["name"] = "Synthetic unrelated job"
        unrelated_job["run_id"] = 12
        unrelated_job["steps"] = []
        jobs.append(unrelated_job)
        client.jobs[
            f"/repos/{metrics.REPOSITORY}/actions/runs/11/attempts/2/jobs?per_page=100"
        ]["total_count"] = 2
        self.assertFalse(metrics.collect_metrics(client)["available"])

    def test_unreadable_log_keeps_counts_null(self) -> None:
        client = _fixture_client()
        client.logs = b"\xff"
        record = metrics.collect_metrics(client)
        self.assertTrue(record["available"])
        self.assertEqual(
            (record["passed"], record["skipped"], record["failed"]),
            (None, None, None),
        )

    def test_non_hosted_job_is_rejected(self) -> None:
        client = _fixture_client()
        client.jobs[next(iter(client.jobs))] = _job_payload(111, runner_group="Self-hosted")
        self.assertFalse(metrics.collect_metrics(client)["available"])

    def test_job_must_match_selected_run(self) -> None:
        client = _fixture_client()
        client.jobs[next(iter(client.jobs))]["jobs"][0]["run_id"] = 12
        self.assertFalse(metrics.collect_metrics(client)["available"])

    def test_no_matching_run_is_an_explicit_no_data_record(self) -> None:
        client = _FakeClient({}, {}, None)
        self.assertEqual(metrics.collect_metrics(client), metrics._empty_record())

    def test_log_lines_are_limited_to_exact_step_timestamps(self) -> None:
        step = {
            "started_at": "2026-12-22T00:01:00Z",
            "completed_at": "2026-12-22T00:02:00Z",
        }
        text = "\n".join([
            "2026-12-22T00:00:59Z test_early (tests.python.sample.test_early) ... ok",
            _ts(1, "test_inside (tests.python.sample.test_inside.Suite.test_inside) ... ok"),
            "2026-12-22T00:02:01Z test_late (tests.python.sample.test_late) ... ok",
        ])
        self.assertEqual(
            metrics._timestamped_step_lines(text, step),
            ["test_inside (tests.python.sample.test_inside.Suite.test_inside) ... ok"],
        )

    def test_fractional_summary_in_metadata_completion_second_is_included(self) -> None:
        step = {
            "started_at": "2026-12-22T00:01:00Z",
            "completed_at": "2026-12-22T00:02:00Z",
        }
        text = "\n".join([
            "2026-12-22T00:01:59.900Z test_last (tests.python.synthetic.Suite.test_last) ... ok",
            "2026-12-22T00:02:00.250Z Ran 1 test in 0.001s",
            "2026-12-22T00:02:00.500Z OK",
            "2026-12-22T00:02:01.000Z next-step text",
        ])
        lines = metrics._timestamped_step_lines(text, step)
        self.assertEqual(metrics.parse_unittest_output(lines or []), (1, 0, 0))
        self.assertNotIn("next-step text", lines or [])


class ClientAndOutputTests(unittest.TestCase):
    def test_cli_diagnostics_are_console_only_and_use_fixed_fields(self) -> None:
        marker = "SYNTHETIC_PRIVATE_LOG_TOKEN"
        client = _fixture_client()
        row = "test_one (tests.python.synthetic.Suite.test_one) ... ok"
        client.logs = _log([_ts(1, line) for line in (
            row, marker, "Ran 2 tests in 0.100s", "OK",
        )])
        with tempfile.TemporaryDirectory() as directory, redirect_stderr(io.StringIO()) as console:
            with mock.patch.object(metrics, "_GitHubClient", return_value=client):
                self.assertEqual(metrics.main(["--out", directory]), 0)
            self.assertEqual(console.getvalue(),
                             "METRICS45 code=count_mismatch headers=1 parsed=1 "
                             "declared=2 summary=ok summaries=1\n")
            output = (Path(directory) / "data" / "tests.json").read_text(encoding="utf-8")
            self.assertNotIn(marker, output)
            self.assertNotIn(marker, console.getvalue())
            record = json.loads(output)
            self.assertEqual(tuple(record), tuple(metrics._empty_record()))
            self.assertEqual((record["passed"], record["skipped"], record["failed"]),
                             (None, None, None))
        self.assertEqual(len(client.byte_routes), 1)

    def test_gh_command_is_get_and_secret_stays_out_of_arguments(self) -> None:
        token = "synthetic-token"
        route = (
            f"/repos/{metrics.REPOSITORY}/actions/workflows/{metrics.WORKFLOW_FILENAME}/runs"
            f"?branch={metrics.BRANCH}&status=completed&event=push&per_page=100"
        )
        completed = SimpleNamespace(returncode=0, stdout=b"{}")
        with mock.patch.dict(
            "os.environ", {"GH_TOKEN": token, "PATH": "synthetic"}, clear=True
        ), mock.patch.object(
            metrics.shutil, "which", return_value="gh"
        ), mock.patch.object(
            metrics.subprocess, "run", return_value=completed
        ) as runner:
            self.assertEqual(metrics._GitHubClient().get_json(route), {})
        args, kwargs = runner.call_args
        self.assertEqual(args[0][1:4], ["api", "--method", "GET"])
        self.assertEqual(args[0][4], route)
        self.assertNotIn(token, args[0])
        self.assertEqual(kwargs["env"]["GH_TOKEN"], token)
        self.assertEqual(kwargs["env"]["GH_HOST"], "github.com")
        self.assertFalse(kwargs["shell"])
        self.assertEqual(kwargs["timeout"], metrics.GH_TIMEOUT_SECONDS)

    def test_output_is_utf8_exact_schema_and_never_overwritten(self) -> None:
        record = metrics._empty_record()
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)
            self.assertTrue(metrics._write_exclusive(out, record))
            target = out / "data" / "tests.json"
            raw = target.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"))
            loaded = json.loads(raw.decode("utf-8"))
            self.assertEqual(list(loaded), list(record))
            self.assertEqual(loaded, record)
            self.assertFalse(metrics._write_exclusive(out, record))

    def test_unapproved_route_never_invokes_gh(self) -> None:
        with mock.patch.dict(
            "os.environ", {"GH_TOKEN": "synthetic"}, clear=True
        ), mock.patch.object(
            metrics.shutil, "which", return_value="gh"
        ), mock.patch.object(
            metrics.subprocess, "run"
        ) as runner:
            self.assertIsNone(
                metrics._GitHubClient().get_json("/repos/other/repository")
            )
        runner.assert_not_called()


if __name__ == "__main__":
    unittest.main()

# OpenAI-Codex_SourceCode04
# Signature: OpenAI-Codex_Metrics45r_SC04
