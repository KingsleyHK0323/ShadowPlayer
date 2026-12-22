"""Synthetic tests for the hosted installed-file inventory assembler."""

from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

import assemble_inventory as inventory


RUN_ID = "12345"
COMMIT = "a" * 40
CASE_SPECS = (
    ("v100-setup", "v1.0.0", "setup"),
    ("v100-msi", "v1.0.0", "msi"),
    ("snapshot-setup", "Snapshot-v1.0.1", "setup"),
    ("snapshot-msi", "Snapshot-v1.0.1", "msi"),
)
HASHES = {
    "v100-setup": "1" * 64,
    "v100-msi": "2" * 64,
    "snapshot-setup": "3" * 64,
    "snapshot-msi": "4" * 64,
}
APP_ROOT = r"%LOCALAPPDATA%\Programs\ShadowPlayer"
SHORTCUTS = {
    "v1.0.0": (
        r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\ShadowPlayer 1.0.0 Public Beta\ShadowPlayer 1.0.0 Public Beta.lnk",
        r"%PROGRAMS%\ShadowPlayer 1.0.0 Public Beta\ShadowPlayer 1.0.0 Public Beta.lnk",
    ),
    "Snapshot-v1.0.1": (
        r"%APPDATA%\Microsoft\Windows\Start Menu\Programs\ShadowPlayer\ShadowPlayer.lnk",
        r"%PROGRAMS%\ShadowPlayer\ShadowPlayer.lnk",
    ),
}


def _entry(path, kind, *, after_removal="removed", stage="installed",
           hidden=False, system=False):
    return {
        "path": path,
        "kind": kind,
        "hidden": hidden,
        "system": system,
        "stage": stage,
        "afterRemoval": after_removal,
    }


def _entries(tag, after_removal="removed"):
    shortcut = SHORTCUTS[tag][0]
    return [
        _entry(APP_ROOT, "directory", after_removal=after_removal),
        _entry(APP_ROOT + r"\ShadowPlayer.exe", "file", after_removal=after_removal),
        _entry(APP_ROOT + r"\_internal", "directory", after_removal=after_removal),
        _entry(APP_ROOT + r"\_internal\python314.dll", "file",
               after_removal=after_removal, hidden=True),
        _entry(shortcut.rsplit("\\", 1)[0], "directory", after_removal=after_removal),
        _entry(shortcut, "shortcut", after_removal=after_removal),
    ]


class AssembleInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.input_root = self.root / "cases"
        self.input_root.mkdir()
        self.output_root = self.root / "checked"
        self.output_root.mkdir()
        self.output = self.output_root / "installed-files.json"
        for folder, tag, kind in CASE_SPECS:
            self._write_case(folder, tag, kind, _entries(tag))

    def _case_path(self, folder, input_root=None):
        root = input_root or self.input_root
        return root / folder / "case.json"

    def _write_case(self, folder, tag, kind, entries, *, modified_by="OpenAI-Codex_SourceCode02"):
        case_dir = self.input_root / folder
        case_dir.mkdir(exist_ok=True)
        value = {
            "schemaVersion": 1,
            "modifiedBy": modified_by,
            "builds": [{
                "tag": tag,
                "kind": kind,
                "sha256": HASHES[folder],
                "runId": int(RUN_ID),
                "commit": COMMIT,
                "entries": entries,
            }],
        }
        self._case_path(folder).write_text(
            json.dumps(value, ensure_ascii=False), encoding="utf-8", newline="\n"
        )

    def _copy_input_root(self, name, *, linked_folder=None, linked_target=None):
        copied_root = self.root / name
        copied_root.mkdir()
        for folder, _, _ in CASE_SPECS:
            case_dir = copied_root / folder
            case_dir.mkdir()
            destination = case_dir / "case.json"
            if folder == linked_folder:
                os.symlink(linked_target, destination)
            else:
                destination.write_bytes(self._case_path(folder).read_bytes())
        return copied_root

    def _read_case(self, folder):
        return json.loads(self._case_path(folder).read_text(encoding="utf-8"))

    def _save_case(self, folder, value):
        self._case_path(folder).write_text(
            json.dumps(value, ensure_ascii=False), encoding="utf-8", newline="\n"
        )

    def _arguments(self, output=None, hashes=None, *, input_root=None,
                   run_id=RUN_ID, commit=COMMIT):
        args = [
            "--input", str(input_root or self.input_root),
            "--output", str(output or self.output),
            "--run-id", run_id,
            "--commit", commit,
        ]
        values = hashes or HASHES
        for option, folder in (
            ("--v100-setup", "v100-setup"),
            ("--v100-msi", "v100-msi"),
            ("--snapshot-setup", "snapshot-setup"),
            ("--snapshot-msi", "snapshot-msi"),
        ):
            args.extend((option, values[folder]))
        return args

    def _run(self, **kwargs):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = inventory.main(self._arguments(**kwargs))
        return code, stdout.getvalue(), stderr.getvalue()

    def test_builds_four_exact_identities_and_stable_redacted_output(self):
        code, stdout, stderr = self._run()
        self.assertEqual(code, 0)
        self.assertEqual(stdout, "INSTALLED_INVENTORY_OK builds=4\n")
        self.assertEqual(stderr, "")
        payload = self.output.read_bytes()
        self.assertFalse(payload.startswith(b"\xef\xbb\xbf"))
        self.assertTrue(payload.endswith(b"\n"))
        self.assertFalse(payload.endswith(b"\n\n"))
        self.assertNotIn(b"\r", payload)
        document = json.loads(payload.decode("utf-8"))
        self.assertEqual(set(document), {"schemaVersion", "modifiedBy", "builds"})
        self.assertEqual(document["schemaVersion"], 1)
        self.assertEqual(document["modifiedBy"], inventory.AUTHOR)
        self.assertEqual(
            [(build["tag"], build["kind"]) for build in document["builds"]],
            [(tag, kind) for _, tag, kind in CASE_SPECS],
        )
        for build, (folder, tag, kind) in zip(document["builds"], CASE_SPECS):
            self.assertEqual(
                set(build), {"tag", "kind", "sha256", "runId", "commit", "entries"}
            )
            self.assertEqual(build["sha256"], HASHES[folder])
            self.assertEqual(build["runId"], int(RUN_ID))
            self.assertEqual(build["commit"], COMMIT)
            self.assertEqual(build["entries"], sorted(
                _entries(tag), key=lambda item: item["path"].casefold()
            ))
        second = self.output_root / "second.json"
        second_code, _, _ = self._run(output=second)
        self.assertEqual(second_code, 0)
        self.assertEqual(second.read_bytes(), payload)

    def test_different_removal_results_are_kept_without_merging_payloads(self):
        initial_code, _, _ = self._run()
        self.assertEqual(initial_code, 0)
        second_output = self.output_root / "different-removal.json"
        folder, tag, kind = CASE_SPECS[1]
        self._write_case(folder, tag, kind, _entries(tag, after_removal="retained"))
        code, _, _ = self._run(output=second_output)
        self.assertEqual(code, 0)
        initial = json.loads(self.output.read_text(encoding="utf-8"))
        document = json.loads(second_output.read_text(encoding="utf-8"))
        self.assertEqual(initial["builds"][1]["entries"][0]["afterRemoval"], "removed")
        self.assertIn(
            "retained",
            {entry["afterRemoval"] for entry in document["builds"][1]["entries"]},
        )

    def test_first_run_observations_are_preserved_but_not_compared_as_install_payload(self):
        fixture_path = APP_ROOT + r"\first-run-fixture-only.dat"
        setup_entries = _entries("v1.0.0")
        setup_entries.append(_entry(
            fixture_path, "file", after_removal="unknown", stage="firstRun"
        ))
        msi_entries = _entries("v1.0.0")
        msi_entries.append(_entry(
            fixture_path, "file", after_removal="retained", stage="firstRun", hidden=True
        ))
        self._write_case("v100-setup", "v1.0.0", "setup", setup_entries)
        self._write_case("v100-msi", "v1.0.0", "msi", msi_entries)
        code, _, stderr = self._run()
        self.assertEqual((code, stderr), (0, ""))
        document = json.loads(self.output.read_text(encoding="utf-8"))
        first_run = [
            [entry for entry in build["entries"] if entry["stage"] == "firstRun"]
            for build in document["builds"][:2]
        ]
        self.assertEqual(first_run[0][0]["afterRemoval"], "unknown")
        self.assertEqual(first_run[1][0]["afterRemoval"], "retained")
        self.assertFalse(first_run[0][0]["hidden"])
        self.assertTrue(first_run[1][0]["hidden"])

    def test_install_payload_comparison_uses_windows_case_insensitive_paths(self):
        for folder, tag, kind in CASE_SPECS[:2]:
            entries = _entries(tag)
            for entry in entries:
                if entry["path"].casefold().startswith(APP_ROOT.casefold()):
                    entry["path"] = entry["path"].upper()
            self._write_case(folder, tag, kind, entries)
        code, _, stderr = self._run()
        self.assertEqual((code, stderr), (0, ""))

    def test_programs_known_folder_shortcut_is_accepted(self):
        for folder, tag, kind in CASE_SPECS[:2]:
            entries = _entries(tag)
            old_shortcut, new_shortcut = SHORTCUTS[tag]
            old_parent = old_shortcut.rsplit("\\", 1)[0]
            new_parent = new_shortcut.rsplit("\\", 1)[0]
            for entry in entries:
                folded = entry["path"].casefold()
                if folded == old_shortcut.casefold():
                    entry["path"] = new_shortcut
                elif folded == old_parent.casefold():
                    entry["path"] = new_parent
            self._write_case(folder, tag, kind, entries)
        code, _, stderr = self._run()
        self.assertEqual((code, stderr), (0, ""))
        document = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertTrue(any(
            entry["path"].startswith("%PROGRAMS%\\")
            for entry in document["builds"][0]["entries"]
        ))

    def test_same_version_installed_payload_mismatch_fails_without_output(self):
        folder, _, _ = CASE_SPECS[1]
        case = self._read_case(folder)
        case["builds"][0]["entries"][1]["hidden"] = True
        self._save_case(folder, case)
        code, stdout, stderr = self._run()
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=case_payload_mismatch\n")
        self.assertFalse(self.output.exists())

    def test_case_identity_run_commit_and_hash_must_match_cli(self):
        mutations = (
            ("tag", "other"),
            ("kind", "other"),
            ("sha256", "f" * 64),
            ("runId", int(RUN_ID) + 1),
            ("commit", "b" * 40),
        )
        for field, value in mutations:
            with self.subTest(field=field):
                folder, tag, kind = CASE_SPECS[0]
                case = self._read_case(folder)
                case["builds"][0][field] = value
                self._save_case(folder, case)
                code, stdout, stderr = self._run()
                self.assertEqual(code, 2)
                self.assertEqual(stdout, "")
                self.assertTrue(stderr.startswith("INSTALLED_INVENTORY_REJECTED code="))
                self.assertFalse(self.output.exists())
                self._write_case(folder, tag, kind, _entries(tag))

    def test_duplicate_json_keys_are_rejected_at_top_level_and_inside_build(self):
        path = self._case_path(CASE_SPECS[0][0])
        original = path.read_text(encoding="utf-8")
        malformed_cases = (
            original.replace('"schemaVersion": 1', '"schemaVersion": 1, "schemaVersion": 1', 1),
            original.replace('"tag": "v1.0.0"', '"tag": "v1.0.0", "tag": "v1.0.0"', 1),
        )
        for malformed in malformed_cases:
            path.write_text(malformed, encoding="utf-8", newline="\n")
            code, _, stderr = self._run()
            self.assertEqual(code, 2)
            self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=duplicate_json_key\n")
            self.assertFalse(self.output.exists())
        path.write_text(original, encoding="utf-8", newline="\n")

    def test_input_folders_must_contain_only_four_case_files(self):
        extra_folder_root = self._copy_input_root("extra-folder-cases")
        (extra_folder_root / "unexpected").mkdir()
        code, _, stderr = self._run(input_root=extra_folder_root)
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=input_layout\n")
        self.assertFalse(self.output.exists())

        extra_file_root = self._copy_input_root("extra-file-cases")
        note = self._case_path(CASE_SPECS[0][0], extra_file_root).parent / "extra.txt"
        note.write_text("synthetic", encoding="utf-8")
        code, _, stderr = self._run(input_root=extra_file_root)
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=case_layout\n")
        self.assertFalse(self.output.exists())

    def test_symlink_input_root_and_case_file_are_rejected(self):
        root_alias = self.root / "cases-alias"
        os.symlink(self.input_root, root_alias, target_is_directory=True)
        code, _, stderr = self._run(input_root=root_alias)
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=reparse_path\n")

        outside = self.root / "outside-case.json"
        outside.write_bytes(self._case_path(CASE_SPECS[0][0]).read_bytes())
        linked_root = self._copy_input_root(
            "linked-case-cases", linked_folder=CASE_SPECS[0][0], linked_target=outside
        )
        code, stdout, stderr = self._run(input_root=linked_root)
        self.assertEqual(code, 2)
        self.assertEqual(stdout, "")
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=case_file\n")
        self.assertFalse(self.output.exists())

    def test_external_hard_link_case_file_is_rejected(self):
        outside = self.root / "external-case.json"
        outside.write_bytes(self._case_path(CASE_SPECS[0][0]).read_bytes())
        linked_root = self.root / "hard-link-cases"
        linked_root.mkdir()
        for folder, _, _ in CASE_SPECS:
            case_dir = linked_root / folder
            case_dir.mkdir()
            destination = case_dir / "case.json"
            if folder == CASE_SPECS[0][0]:
                os.link(outside, destination)
            else:
                destination.write_bytes(self._case_path(folder).read_bytes())
        code, _, stderr = self._run(input_root=linked_root)
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=case_file\n")
        self.assertFalse(self.output.exists())

    def test_paths_reject_traversal_ads_drives_runner_names_and_sensitive_files(self):
        invalid_paths = (
            APP_ROOT + r"\..\outside.txt",
            APP_ROOT + r"\file:stream",
            r"C:\Users\runner\ShadowPlayer.exe",
            APP_ROOT + r"\runneradmin\payload.bin",
            APP_ROOT + r"\api-key.txt",
            APP_ROOT + r"\.env",
            r"%TEMP%\ShadowPlayer\setup.log",
        )
        folder, tag, kind = CASE_SPECS[0]
        for path_value in invalid_paths:
            with self.subTest(path=path_value):
                case = self._read_case(folder)
                case["builds"][0]["entries"][1]["path"] = path_value
                self._save_case(folder, case)
                code, _, stderr = self._run()
                self.assertEqual(code, 2)
                self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=entry_path\n")
                self.assertNotIn(path_value, stderr)
                self.assertFalse(self.output.exists())
                self._write_case(folder, tag, kind, _entries(tag))

    def test_executor_and_sensitive_modified_by_values_are_rejected(self):
        folder, tag, kind = CASE_SPECS[0]
        for value in ("runneradmin", "api-key", "service-password"):
            with self.subTest(value=value):
                self._write_case(folder, tag, kind, _entries(tag), modified_by=value)
                code, _, stderr = self._run()
                self.assertEqual(code, 2)
                self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=case_schema\n")
                self.assertNotIn(value, stderr)
                self.assertFalse(self.output.exists())

    def test_case_insensitive_duplicate_paths_are_rejected(self):
        folder, tag, kind = CASE_SPECS[0]
        entries = _entries(tag)
        duplicate = dict(entries[0])
        duplicate["path"] = APP_ROOT.upper()
        entries.append(duplicate)
        self._write_case(folder, tag, kind, entries)
        code, _, stderr = self._run()
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=duplicate_path\n")
        self.assertFalse(self.output.exists())

    def test_entry_flags_schema_and_required_install_items_are_strict(self):
        folder, tag, kind = CASE_SPECS[0]
        case = self._read_case(folder)
        case["builds"][0]["entries"][1]["hidden"] = 1
        self._save_case(folder, case)
        code, _, stderr = self._run()
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=entry_flags\n")
        self.assertFalse(self.output.exists())
        entries = [entry for entry in _entries(tag) if entry["path"] != APP_ROOT]
        self._write_case(folder, tag, kind, entries)
        code, _, stderr = self._run()
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=required_entry\n")
        self.assertFalse(self.output.exists())

    def test_invalid_run_id_commit_and_cli_hash_are_rejected_without_echoing_values(self):
        hashes = dict(HASHES)
        hashes["v100-setup"] = "Z" * 64
        cases = (
            {"hashes": hashes},
            {"run_id": "0"},
            {"run_id": "01"},
            {"commit": "A" * 40},
        )
        for options in cases:
            with self.subTest(options=tuple(sorted(options))):
                code, stdout, stderr = self._run(**options)
                self.assertEqual(code, 2)
                self.assertEqual(stdout, "")
                self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=arguments\n")
                self.assertNotIn("Z" * 64, stderr)
                self.assertFalse(self.output.exists())

    def test_output_must_be_fresh_outside_input_and_not_under_symlink_parent(self):
        self.output.write_text("sentinel", encoding="utf-8")
        code, _, stderr = self._run()
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=output_path\n")
        self.assertEqual(self.output.read_text(encoding="utf-8"), "sentinel")
        inside = self.input_root / "output.json"
        code, _, stderr = self._run(output=inside)
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=output_path\n")
        self.assertFalse(inside.exists())
        linked_parent = self.root / "linked-output-parent"
        fresh_root = self.root / "fresh-output-parent"
        fresh_root.mkdir()
        os.symlink(fresh_root, linked_parent, target_is_directory=True)
        linked_output = linked_parent / "installed-files.json"
        code, _, stderr = self._run(output=linked_output)
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=reparse_path\n")
        self.assertFalse(linked_output.exists())
        self.assertEqual(list(fresh_root.iterdir()), [])
        self.assertEqual(self.output.read_text(encoding="utf-8"), "sentinel")

    def test_case_size_and_entry_count_are_bounded_without_truncation(self):
        path = self._case_path(CASE_SPECS[0][0])
        path.write_bytes(b" " * (inventory.MAX_CASE_BYTES + 1))
        code, _, stderr = self._run()
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=case_size\n")
        self.assertFalse(self.output.exists())
        folder, tag, kind = CASE_SPECS[0]
        entries = _entries(tag)
        for index in range(inventory.MAX_ENTRIES_PER_CASE + 1 - len(entries)):
            entries.append(_entry(APP_ROOT + f"\\extra-{index:04d}.bin", "file"))
        self._write_case(folder, tag, kind, entries)
        code, _, stderr = self._run()
        self.assertEqual(code, 2)
        self.assertEqual(stderr, "INSTALLED_INVENTORY_REJECTED code=entries\n")
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()


# OpenAI-Codex_SourceCode02
