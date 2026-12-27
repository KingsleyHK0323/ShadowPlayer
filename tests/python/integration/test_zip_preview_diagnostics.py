"""Offline checks for the hosted ZIP preview failure codes.

OpenAI-Codex_SourceCode01
OpenAI-Codex_SourceCode05
"""

from pathlib import Path
import re
import sys
import time
import unittest
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_teach_ui as driver


class ZipPreviewDiagnosticsTests(unittest.TestCase):
    def make_probe(self, read_project=None, build_preview=None, *, read_archive=None):
        path = Path("synthetic-learning.zip")
        review = object()

        def project_from_archive(selected_path):
            probe.read_archive(selected_path)
            return review if read_project is None else read_project(selected_path)

        probe = driver._ZipReloadProbe(
            path, time.monotonic() + 60.0, project_from_archive,
            read_archive or (lambda _path: b"synthetic archive"),
            build_preview or (lambda _review: ("summary", "details")),
        )
        return path, review, probe

    def test_file_chooser_and_missing_reader_are_distinct(self):
        _path, _review, probe = self.make_probe()
        for chooser_calls, cause in ((0, "CHOOSER_NOT_USED"), (2, "CHOOSER_COUNT"), (1, "READ_NOT_ENTERED")):
            with self.subTest(chooser_calls=chooser_calls):
                self.assertEqual(
                    probe.diagnostic_code(
                        "cancel", timed_out=True, chooser_calls=chooser_calls, dialog_phase="DIALOG_NOT_SEEN",
                    ),
                    f"RELOAD_CANCEL_WAIT_{cause}",
                )

    def test_reader_heartbeat_preview_build_and_dialog_progress(self):
        ui_thread = driver.get_ident()
        path = Path("synthetic-learning.zip")
        archive = b"synthetic archive"
        review = object()
        steps = []

        def code():
            return probe.diagnostic_code(
                "confirm", timed_out=True, chooser_calls=1, dialog_phase="DIALOG_NOT_SEEN",
            )

        def release_reader(_timeout):
            steps.append(code())
            with patch.object(driver, "get_ident", return_value=ui_thread):
                probe.heartbeat(False)
            steps.append(code())
            return True

        def read_archive(selected_path):
            self.assertEqual(selected_path, path)
            steps.append(code())
            return archive

        def read_project(selected_path):
            steps.append(code())
            self.assertIs(probe.read_archive(selected_path), archive)
            steps.append(code())
            return review

        def build_preview(_review):
            steps.append(code())
            return ("summary", "details")

        probe = driver._ZipReloadProbe(
            path, time.monotonic() + 60.0, read_project, read_archive, build_preview,
        )
        with patch.object(driver, "get_ident", return_value=ui_thread + 1):
            with patch.object(probe._release, "wait", side_effect=release_reader):
                self.assertIs(probe.read(path), review)
        steps.append(code())
        self.assertEqual(probe.preview(review), ("summary", "details"))
        probe.require_review()

        self.assertEqual(steps, [
            "RELOAD_CONFIRM_WAIT_HEARTBEAT_MISSING",
            "RELOAD_CONFIRM_WAIT_WORKER_NOT_RESUMED",
            "RELOAD_CONFIRM_WAIT_ARCHIVE_READ_NOT_ENTERED",
            "RELOAD_CONFIRM_WAIT_ARCHIVE_READ_PENDING",
            "RELOAD_CONFIRM_WAIT_VALIDATION_PENDING",
            "RELOAD_CONFIRM_WAIT_PREVIEW_NOT_STARTED",
            "RELOAD_CONFIRM_WAIT_PREVIEW_NOT_BUILT",
        ])
        for phase in (
            "DIALOG_NOT_SEEN", "DIALOG_NOT_MAPPED", "DIALOG_GRAB_MISSING",
            "PREVIEW_CANCEL_NOT_MAPPED", "CANCEL_FOCUS_MISSING",
        ):
            with self.subTest(phase=phase):
                for decision, action in (("cancel", "CANCEL"), ("confirm", "CONFIRM")):
                    for timed_out, outcome in ((True, "WAIT"), (False, "RETURN")):
                        diagnostic = probe.diagnostic_code(
                            decision, timed_out=timed_out, chooser_calls=1, dialog_phase=phase,
                        )
                        self.assertEqual(diagnostic, f"RELOAD_{action}_{outcome}_{phase}")
                        self.assertIsNotNone(re.fullmatch(r"[A-Z_]{1,64}", diagnostic))

    def test_return_keeps_the_first_reader_rejection_instead_of_a_missing_modal(self):
        path, _review, probe = self.make_probe()
        with self.assertRaisesRegex(ValueError, "ZIP_READER_ON_UI_THREAD"):
            probe.read(path)
        with self.assertRaisesRegex(ValueError, "ZIP_READER_CALLED_MORE_THAN_ONCE"):
            probe.read(path)
        for timed_out, outcome in ((True, "WAIT"), (False, "RETURN")):
            with self.subTest(timed_out=timed_out):
                diagnostic = probe.diagnostic_code(
                    "confirm", timed_out=timed_out, chooser_calls=0, dialog_phase="DIALOG_NOT_SEEN",
                )
                self.assertEqual(diagnostic, f"RELOAD_CONFIRM_{outcome}_ZIP_READER_ON_UI_THREAD")

    def test_reader_requires_exactly_one_real_archive_callback_for_a_result(self):
        path = Path("synthetic-learning.zip")
        review = object()
        ui_thread = driver.get_ident()
        for archive_reads, failure in (
            (0, "ZIP_ARCHIVE_READ_NOT_OBSERVED"),
            (2, "ZIP_ARCHIVE_READ_MORE_THAN_ONCE"),
        ):
            with self.subTest(archive_reads=archive_reads):
                file_reads = []

                def read_archive(selected_path):
                    file_reads.append(selected_path)
                    return b"synthetic archive"

                def read_project(selected_path):
                    for _ in range(archive_reads):
                        probe.read_archive(selected_path)
                    return review

                probe = driver._ZipReloadProbe(
                    path, time.monotonic() + 60.0, read_project, read_archive,
                    lambda _review: ("summary", "details"),
                )

                def release_reader(_timeout):
                    with patch.object(driver, "get_ident", return_value=ui_thread):
                        probe.heartbeat(False)
                    return True

                with patch.object(driver, "get_ident", return_value=ui_thread + 1):
                    with patch.object(probe._release, "wait", side_effect=release_reader):
                        with self.assertRaisesRegex(ValueError, failure):
                            probe.read(path)

                self.assertEqual(file_reads, [path] if archive_reads else [])
                diagnostic = probe.diagnostic_code(
                    "confirm", timed_out=False, chooser_calls=1, dialog_phase="DIALOG_NOT_SEEN",
                )
                self.assertEqual(diagnostic, f"RELOAD_CONFIRM_RETURN_{failure}")
                self.assertIsNotNone(re.fullmatch(r"[A-Z_]{1,64}", diagnostic))

    def test_reader_and_preview_errors_use_fixed_codes_without_exception_text(self):
        def fail(_value):
            raise OSError("fixture-specific text")

        ui_thread = driver.get_ident()
        for failure in (
            "ZIP_ARCHIVE_READ_FAILED", "ZIP_READ_PROJECT_FAILED", "ZIP_PREVIEW_BUILD_FAILED",
        ):
            with self.subTest(failure=failure):
                path, review, probe = self.make_probe(
                    read_project=fail if failure == "ZIP_READ_PROJECT_FAILED" else None,
                    read_archive=fail if failure == "ZIP_ARCHIVE_READ_FAILED" else None,
                    build_preview=fail if failure == "ZIP_PREVIEW_BUILD_FAILED" else None,
                )

                def release_reader(_timeout):
                    with patch.object(driver, "get_ident", return_value=ui_thread):
                        probe.heartbeat(False)
                    return True

                with patch.object(driver, "get_ident", return_value=ui_thread + 1):
                    with patch.object(probe._release, "wait", side_effect=release_reader):
                        if failure != "ZIP_PREVIEW_BUILD_FAILED":
                            with self.assertRaises(OSError):
                                probe.read(path)
                        else:
                            self.assertIs(probe.read(path), review)
                if failure == "ZIP_PREVIEW_BUILD_FAILED":
                    with self.assertRaises(OSError):
                        probe.preview(review)

                self.assertEqual(
                    probe.diagnostic_code(
                        "cancel", timed_out=False, chooser_calls=1, dialog_phase="DIALOG_NOT_SEEN",
                    ),
                    f"RELOAD_CANCEL_RETURN_{failure}",
                )
