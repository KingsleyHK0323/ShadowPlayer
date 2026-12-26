"""Verify synthetic learning-data interchange on GitHub-hosted x86_64 runners. OpenAI-Codex_linux_exchange."""

from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import tempfile
from zipfile import BadZipFile, ZipFile


SOURCE_CODE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_CODE_ROOT / "src" / "python"))

from shadowplayer_worker.learning import learning_package as package
from shadowplayer_worker.learning.learning_review import examples_from_rows
from shadowplayer_worker.teaching import visual_teaching
from shadowplayer_worker.workspace import learning_workspace
from shadowplayer_worker.workspace import learning_workspace_store


REPOSITORY = "KingsleyHK0323/ShadowPlayer"
PYTHON_VERSION = "3.14.11"
RECEIPT_SCHEMA = "shadowplayer-linux-exchange-receipt/2"
EXCHANGE_SCHEMA = "shadowplayer-linux-exchange-data/1"
DATABASE_LOGICAL_SCHEMA = "shadowplayer-database-logical-export/1"
SOURCE_HASH_ALGORITHM = "sha256-utf8-lf-normalized-v1"
RECEIPT_NAME = "receipt.json"
SOURCE_PATHS = (
    "src/python/shadowplayer_worker/devices/human_input.py",
    "src/python/shadowplayer_worker/learning/learning_package.py",
    "src/python/shadowplayer_worker/learning/learning_review.py",
    "src/python/shadowplayer_worker/learning/play_style.py",
    "src/python/shadowplayer_worker/learning/temporal_imitation.py",
    "src/python/shadowplayer_worker/privacy/verified_storage.py",
    "src/python/shadowplayer_worker/teaching/visual_teaching.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace_drop.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace_store.py",
    "tests/python/integration/verify_linux_exchange.py",
)

ROWS = tuple(
    (index / 10, -70.0, 5.0, -1)
    for index in range(4)
) + tuple(
    (index / 10, 70.0, 5.0, 1)
    for index in range(4, 8)
) + tuple(
    (index / 10, 0.0, 5.0, 0.0)
    for index in range(8, 13)
)
SAMPLE_SOURCES = ("manual_keyboard",) * 12 + ("reviewed_ai_annotation",)
CONSENT_SCOPE = "this_local_export_only"
PREDICTIONS = (
    (-70.0, 5.0, -1.0),
    (70.0, 5.0, 1.0),
    (0.0, 5.0, 0.0),
    (0.0, 500.0, None),
)

ARTIFACT_SCHEMAS = {
    "database-logical.json": DATABASE_LOGICAL_SCHEMA,
    "learning-v6.zip": package.LEARNING_BUNDLE_SCHEMA_V6,
    "learning-v7.zip": package.LEARNING_BUNDLE_SCHEMA_V7,
    "learning-v8.zip": package.REVIEW_PROJECT_SCHEMA,
    "workspace.json": EXCHANGE_SCHEMA,
    "workspace.jsonl": learning_workspace_store.DATABASE_RECORD_ENVELOPE,
}
DATA_NAMES = tuple(sorted(ARTIFACT_SCHEMAS))
MAX_RECEIPT_BYTES = 64 * 1024
MAX_EXCHANGE_FILE_BYTES = package.LEARNING_BUNDLE_LIMIT


class ExchangeError(RuntimeError):
    """Raised when the platform exchange contract is not met."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ExchangeError(message)


def _same_typed(actual, expected) -> bool:
    """Compare JSON-compatible values without equating bool/int or int/float."""
    if type(actual) is not type(expected):
        return False
    if type(actual) is dict:
        return (actual.keys() == expected.keys()
                and all(_same_typed(actual[key], expected[key]) for key in actual))
    if type(actual) in (list, tuple):
        return (len(actual) == len(expected)
                and all(_same_typed(left, right) for left, right in zip(actual, expected)))
    return actual == expected


def _json_bytes(value) -> bytes:
    return (json.dumps(
        value, ensure_ascii=False, allow_nan=False, sort_keys=True,
        separators=(",", ":"),
    ) + "\n").encode("utf-8")


def _reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def _reject_json_constant(value: str):
    raise ValueError(f"Unsupported JSON constant: {value}")


def _json_load(data: bytes, *, name: str):
    try:
        text = data.decode("utf-8")
        return json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError) as error:
        raise ExchangeError(f"{name} is not strict UTF-8 JSON") from error


def _digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _read_bounded(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    _require(len(data) <= limit, f"File exceeds its read bound: {path.name}")
    return data


def _source_hashes() -> list[dict[str, str]]:
    """Hash UTF-8 source after normalizing CRLF and CR line endings to LF."""
    output = []
    for relative in SOURCE_PATHS:
        path = SOURCE_CODE_ROOT.joinpath(*relative.split("/"))
        if not path.is_file() or path.is_symlink():
            raise ExchangeError(f"Required source module is unavailable: {relative}")
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as error:
            raise ExchangeError(f"Source module is not UTF-8: {relative}") from error
        normalized = text.replace("\r\n", "\n").replace("\r", "\n").encode("utf-8")
        output.append({"path": relative, "sha256": _digest(normalized)})
    return output


def _host_identity() -> dict:
    """Require the exact hosted runner and workflow context for this exchange."""
    _require(os.environ.get("GITHUB_ACTIONS") == "true",
             "This exchange is restricted to GitHub-hosted Actions")
    runner_environment = os.environ.get("RUNNER_ENVIRONMENT", "")
    _require(runner_environment == "github-hosted",
             "The exchange requires a GitHub-hosted runner")
    implementation = platform.python_implementation()
    _require(implementation == "CPython", "The exchange requires CPython")
    system = platform.system()
    runner_os = os.environ.get("RUNNER_OS")
    _require(system in ("Windows", "Linux") and runner_os == system,
             "The runner OS does not match the Python host")
    machine = platform.machine().casefold()
    _require(machine in ("amd64", "x86_64", "x64"),
             "The exchange requires an x86_64 runner")
    _require(os.environ.get("RUNNER_ARCH", "").casefold() == "x64",
             "The GitHub runner architecture is not X64")
    version = ".".join(str(value) for value in sys.version_info[:3])
    _require(version == PYTHON_VERSION, f"Expected CPython {PYTHON_VERSION}, got {version}")

    repository = os.environ.get("GITHUB_REPOSITORY", "")
    run_id = os.environ.get("GITHUB_RUN_ID", "")
    run_attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    workflow = os.environ.get("GITHUB_WORKFLOW", "")
    job = os.environ.get("GITHUB_JOB", "")
    commit = os.environ.get("GITHUB_SHA", "").lower()
    _require(repository == REPOSITORY, "The Actions repository is not ShadowPlayer")
    _require(run_id.isdecimal() and run_attempt.isdecimal(),
             "The GitHub workflow run identity is incomplete")
    _require(bool(workflow) and bool(job), "The GitHub workflow/job identity is incomplete")
    _require(re.fullmatch(r"[0-9a-f]{40}", commit) is not None,
             "GITHUB_SHA is not a full commit SHA")
    try:
        completed = subprocess.run(
            ["git", "-C", str(SOURCE_CODE_ROOT), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True, encoding="ascii", timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ExchangeError("The checked-out source commit could not be read") from error
    checkout_commit = completed.stdout.strip().lower()
    _require(checkout_commit == commit,
             "The checkout HEAD does not match the GitHub workflow commit")
    return {
        "system": system,
        "architecture": "x86_64",
        "runner_environment": runner_environment,
        "implementation": implementation,
        "python": version,
        "repository": repository,
        "run_id": run_id,
        "run_attempt": run_attempt,
        "workflow": workflow,
        "job": job,
        "commit": commit,
    }


def _visual_group(first_id: int, label_id: int, label: str, base_value: int):
    feature = visual_teaching.VisualFeature(
        luma_grid=(base_value,) * visual_teaching.LUMA_VALUE_COUNT,
        chroma_grid=(85, 85) * (visual_teaching.CHROMA_VALUE_COUNT // 2),
        aspect_ratio_milli=1000,
        mean_luminance_q255=base_value,
        contrast_q255=32,
        pillow_version=None,
    )
    region = (0.125, 0.125, 0.625, 0.625)
    return (
        visual_teaching.VisualExample(
            example_id=first_id,
            feature=feature,
            label_id=label_id,
            confirmed_label=label,
            relative_time_ms=0,
            segment_id=1,
            action=0.0,
            normalized_region=region,
            input_source="keyboard",
        ),
        visual_teaching.VisualExample(
            example_id=first_id + 1,
            feature=feature,
            label_id=label_id,
            confirmed_label=label,
            relative_time_ms=50,
            segment_id=1,
            action=None,
            normalized_region=region,
            input_source="no_action",
        ),
    )


def _build_policy():
    policy = package.PlayStyle()
    for row in ROWS:
        policy.record(*row)
    _require(policy.train(), "The fixed synthetic PlayStyle dataset did not train")
    _require(_same_typed(policy.trained_samples(), ROWS),
             "The fixed synthetic PlayStyle rows changed during training")
    return policy


def _build_previews():
    policy = _build_policy()
    options = {
        "source_category": "mixed",
        "consent_scope": CONSENT_SCOPE,
        "sample_sources": SAMPLE_SOURCES,
    }
    first_group = _visual_group(1, 1, "target", 80)
    second_group = _visual_group(3, 2, "gate", 180)
    v6 = package.prepare_learning_bundle_preview(
        policy, **options, visual_examples=first_group,
    )
    v7 = package.prepare_multi_visual_bundle_preview(
        policy, **options, visual_projects=(first_group, second_group),
    )
    reviewed = list(examples_from_rows(ROWS, SAMPLE_SOURCES))
    reviewed[0] = replace(reviewed[0], round_completed=True)
    reviewed[-1] = replace(reviewed[-1], ai_mode="local")
    v8 = package.prepare_review_provenance_preview(v7, tuple(reviewed))
    previews = {
        "learning-v6.zip": v6,
        "learning-v7.zip": v7,
        "learning-v8.zip": v8,
    }
    return previews, (first_group, second_group)


def _label_for(action) -> str:
    if type(action) is float and action == 0.0:
        return "neutral"
    if type(action) is int and action == -1:
        return "left"
    if type(action) is int and action == 1:
        return "right"
    raise ExchangeError("The fixed fixture contains an unsupported action label")


def _exchange_document() -> dict:
    samples = []
    for index, (row, source) in enumerate(zip(ROWS, SAMPLE_SOURCES), start=1):
        samples.append({
            "sample_id": f"synthetic-{index:02d}",
            "row": list(row),
            "label": _label_for(row[3]),
            "source_category": source,
            "included": True,
        })
    return {
        "schema": EXCHANGE_SCHEMA,
        "samples": samples,
        "discarded": [{
            "sample_id": "synthetic-discarded-no-label",
            "row": [1.3, 0.0, 5.0, None],
            "label": None,
            "source_category": "unknown",
            "included": False,
            "reason": "no_confirmed_action",
        }],
    }


def _database_seed_records() -> list[dict]:
    envelope = learning_workspace_store.DATABASE_RECORD_ENVELOPE
    return [
        {
            "$schema": envelope,
            "label": "neutral-action",
            "kind": "synthetic-sample",
            "payload": {
                "action": 0.0,
                "label": "neutral",
                "source_category": "reviewed_ai_annotation",
                "sample_id": "synthetic-neutral",
            },
        },
        {
            "$schema": envelope,
            "label": "discarded-action",
            "kind": "discarded-sample",
            "payload": {
                "action": None,
                "discarded": True,
                "label": None,
                "source_category": "unknown",
                "sample_id": "synthetic-discarded-no-label",
            },
        },
    ]


def _database_logical_document(database) -> dict:
    return {
        "schema": DATABASE_LOGICAL_SCHEMA,
        "rows": [
            {
                "id": row.id,
                "label": row.label,
                "kind": row.kind,
                "payload": json.loads(row.payload),
            }
            for row in database.rows
        ],
    }


def _write_exclusive(path: Path, data: bytes) -> None:
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _expect_existing_rejected(operation, path: Path) -> None:
    before = _read_bounded(path, MAX_EXCHANGE_FILE_BYTES)
    try:
        operation()
    except FileExistsError:
        pass
    else:
        raise ExchangeError(f"An existing artifact was not protected: {path.name}")
    _require(_read_bounded(path, MAX_EXCHANGE_FILE_BYTES) == before,
             f"A rejected overwrite changed the original: {path.name}")


def _artifact_receipt(name: str, path: Path) -> dict:
    data = _read_bounded(path, MAX_EXCHANGE_FILE_BYTES)
    _require(0 < len(data) <= MAX_EXCHANGE_FILE_BYTES,
             f"Artifact size is outside the accepted bound: {name}")
    return {
        "filename": name,
        "schema": ARTIFACT_SCHEMAS[name],
        "size_bytes": len(data),
        "sha256": _digest(data),
    }


def export(artifact_dir: Path) -> None:
    host = _host_identity()
    artifact_dir = artifact_dir.absolute()
    _require(artifact_dir.parent.is_dir(), "The artifact parent directory must exist")
    _require(not artifact_dir.exists() and not artifact_dir.is_symlink(),
             "Export requires a new, non-existing artifact directory")

    previews, visual_groups = _build_previews()
    artifact_dir.mkdir(exist_ok=False)
    for name in sorted(previews):
        preview = previews[name]
        package.save_package_preview(preview, artifact_dir / name)
        _require(_read_bounded(artifact_dir / name, MAX_EXCHANGE_FILE_BYTES) == preview.data,
                 f"The saved ZIP differs from its validated preview: {name}")
        _expect_existing_rejected(
            lambda plan=preview, target=artifact_dir / name:
                package.save_package_preview(plan, target),
            artifact_dir / name,
        )

    with tempfile.TemporaryDirectory(prefix="shadowplayer-exchange-export-") as temporary:
        root = Path(temporary) / "workspace"
        root.mkdir()
        workspace_text = _json_bytes(_exchange_document()).decode("utf-8")
        workspace_source = learning_workspace.create_file(
            root, ".", "workspace.json", workspace_text,
        )
        workspace_path = learning_workspace.export_file(
            root, workspace_source, artifact_dir / "workspace.json",
        )
        _expect_existing_rejected(
            lambda: learning_workspace.export_file(
                root, workspace_source, artifact_dir / "workspace.json",
            ),
            workspace_path,
        )

        seed_path = learning_workspace.create_file(
            root, ".", "database-seed.json",
            _json_bytes(_database_seed_records()).decode("utf-8"),
        )
        database = learning_workspace_store.create_database(
            root, root / "learning.sqlite3",
        )
        database = learning_workspace_store.import_json_records(database, seed_path)
        jsonl_path = learning_workspace_store.export_database_jsonl(
            database, artifact_dir / "workspace.jsonl",
        )
        _expect_existing_rejected(
            lambda: learning_workspace_store.export_database_jsonl(
                database, jsonl_path,
            ),
            jsonl_path,
        )
        logical_text = _json_bytes(_database_logical_document(database)).decode("utf-8")
        logical_source = learning_workspace.create_file(
            root, ".", "database-logical.json", logical_text,
        )
        logical_path = learning_workspace.export_file(
            root, logical_source, artifact_dir / "database-logical.json",
        )
        _expect_existing_rejected(
            lambda: learning_workspace.export_file(
                root, logical_source, logical_path,
            ),
            logical_path,
        )

    _require(len(visual_groups) == 2, "The fixed visual fixtures are incomplete")
    entries = [_artifact_receipt(name, artifact_dir / name) for name in DATA_NAMES]
    receipt = {
        "schema": RECEIPT_SCHEMA,
        "producer": {
            "system": host["system"],
            "architecture": host["architecture"],
            "runner_environment": host["runner_environment"],
            "implementation": host["implementation"],
            "python": host["python"],
        },
        "github": {
            "repository": host["repository"],
            "run_id": host["run_id"],
            "run_attempt": host["run_attempt"],
            "workflow": host["workflow"],
            "job": host["job"],
            "sha": host["commit"],
        },
        "source": {
            "checkout": "Source_Code",
            "repository": REPOSITORY,
            "hash_algorithm": SOURCE_HASH_ALGORITHM,
            "source_commits": [host["commit"]],
            "files": _source_hashes(),
        },
        "artifacts": entries,
    }
    _write_exclusive(artifact_dir / RECEIPT_NAME, _json_bytes(receipt))
    _require(
        set(path.name for path in artifact_dir.iterdir()) == set(DATA_NAMES) | {RECEIPT_NAME},
        "The export directory contains unexpected files",
    )


def _expected_visual_dicts():
    first, second = _visual_group(1, 1, "target", 80), _visual_group(3, 2, "gate", 180)
    return (
        visual_teaching.visual_examples_to_dict(first),
        visual_teaching.visual_examples_to_dict(second),
    )


def _expected_review_rows() -> list[list[object]]:
    rows = [[None, None] for _ in ROWS]
    rows[0] = [True, None]
    rows[-1] = [None, "local"]
    return rows


def _check_predictions(policy, label: str) -> None:
    for dx, dy, expected in PREDICTIONS:
        actual = policy.predict(dx, dy)
        _require(_same_typed(actual, expected),
                 f"{label} prediction changed at ({dx}, {dy}): {actual!r}")


def _check_no_permissions(project, label: str) -> None:
    forbidden = (
        "scope_authorized", "capture_authorized", "ai_authorized",
        "input_authorized", "keyboard_action_authorized", "window_id",
        "capture_handle", "session_token",
    )
    for attribute in forbidden:
        _require(not hasattr(project, attribute),
                 f"Reload restored a runtime capability field: {label}.{attribute}")


def _check_zip(name: str, data: bytes, expected_visuals, expected_preview) -> object:
    try:
        with ZipFile(BytesIO(data), "r") as archive:
            _require(archive.namelist() == ["manifest.json", "samples.json"],
                     f"The ZIP member set is not canonical: {name}")
            members = archive.infolist()
            _require(all(0 <= member.file_size <= package.LEARNING_BUNDLE_LIMIT
                         for member in members)
                     and sum(member.file_size for member in members)
                     <= package.LEARNING_BUNDLE_LIMIT * 2,
                     f"The ZIP member expansion exceeds its bound: {name}")
            _require(archive.testzip() is None, f"The ZIP CRC is invalid: {name}")
            manifest_bytes = archive.read("manifest.json")
            samples_bytes = archive.read("samples.json")
    except (BadZipFile, KeyError, OSError) as error:
        raise ExchangeError(f"The learning ZIP is unreadable: {name}") from error

    try:
        with ZipFile(BytesIO(expected_preview.data), "r") as expected_archive:
            expected_names = expected_archive.namelist()
            expected_members = {
                member_name: expected_archive.read(member_name)
                for member_name in expected_names
            }
    except (BadZipFile, KeyError, OSError) as error:
        raise ExchangeError(f"The local production preview is unreadable: {name}") from error
    _require(expected_names == ["manifest.json", "samples.json"]
             and manifest_bytes == expected_members["manifest.json"]
             and samples_bytes == expected_members["samples.json"],
             f"The {name} internal members differ from the local production preview")

    manifest = _json_load(manifest_bytes, name=f"{name} manifest")
    samples = _json_load(samples_bytes, name=f"{name} samples")
    version = {"learning-v6.zip": 6, "learning-v7.zip": 7, "learning-v8.zip": 8}[name]
    _require(type(manifest) is dict and type(manifest.get("version")) is int
             and manifest["version"] == version,
             f"The learning ZIP version is incorrect: {name}")

    if version == 8:
        _require(manifest.get("package_schema") == package.REVIEW_PROJECT_SCHEMA,
                 "The v8 review schema is incorrect")
        base = manifest.get("base_manifest")
        _require(type(base) is dict and base.get("version") == 7
                 and base.get("package_schema") == package.LEARNING_BUNDLE_SCHEMA_V7,
                 "The v8 ZIP does not wrap the fixed v7 project")
        _require(_same_typed(manifest.get("review_rows"), _expected_review_rows()),
                 "The v8 reviewed status or AI source changed")
        expected_schema = package.LEARNING_BUNDLE_SCHEMA_V7
        expected_document = {
            "schema": expected_schema,
            "play_style": [list(row) for row in ROWS],
            "sample_sources": list(SAMPLE_SOURCES),
            "temporal": None,
            "temporal_indices": [],
            "visual_projects": [expected_visuals[0], expected_visuals[1]],
        }
    elif version == 7:
        _require(manifest.get("package_schema") == package.LEARNING_BUNDLE_SCHEMA_V7,
                 "The v7 multi-visual schema is incorrect")
        expected_document = {
            "schema": package.LEARNING_BUNDLE_SCHEMA_V7,
            "play_style": [list(row) for row in ROWS],
            "sample_sources": list(SAMPLE_SOURCES),
            "temporal": None,
            "temporal_indices": [],
            "visual_projects": [expected_visuals[0], expected_visuals[1]],
        }
    else:
        _require(manifest.get("package_schema") == package.LEARNING_BUNDLE_SCHEMA_V6,
                 "The v6 bundle schema is incorrect")
        expected_document = {
            "schema": package.LEARNING_BUNDLE_SCHEMA_V6,
            "play_style": [list(row) for row in ROWS],
            "sample_sources": list(SAMPLE_SOURCES),
            "temporal": None,
            "temporal_indices": [],
            "visual_examples": expected_visuals[0],
        }

    _require(_same_typed(samples, expected_document),
             f"The {name} sample/label/source fields changed")
    integrity_manifest = manifest["base_manifest"] if version == 8 else manifest
    _require(integrity_manifest.get("file_sha256", {}).get("samples.json")
             == _digest(samples_bytes),
             f"The {name} internal payload digest does not match")
    _require(_same_typed(integrity_manifest.get("provenance"), {
        "source_category": "mixed",
        "consent_scope": CONSENT_SCOPE,
    }), f"The {name} source or consent scope changed")

    loaded = package.load_learning_project_bytes(data)
    if version == 6:
        _require(type(loaded) is package.LearningBundle,
                 "The production loader did not return a v6 LearningBundle")
        policy = loaded.play_style
        actual_visuals = visual_teaching.visual_examples_to_dict(loaded.visual_examples)
        _require(_same_typed(actual_visuals, expected_visuals[0]),
                 "The production loader changed v6 visual examples")
        _require(loaded.provenance.package_version == 6,
                 "The v6 provenance version changed")
    elif version == 7:
        _require(type(loaded) is package.MultiVisualBundle,
                 "The production loader did not return a v7 MultiVisualBundle")
        policy = loaded.play_style
        actual_visuals = [
            visual_teaching.visual_examples_to_dict(group)
            for group in loaded.visual_projects
        ]
        _require(_same_typed(actual_visuals, [expected_visuals[0], expected_visuals[1]]),
                 "The production loader changed v7 visual projects")
        _require(loaded.provenance.package_version == 7,
                 "The v7 provenance version changed")
    else:
        _require(type(loaded) is package.MultiVisualBundle,
                 "The production loader did not return the v8 wrapped MultiVisualBundle")
        policy = loaded.play_style
        actual_visuals = [
            visual_teaching.visual_examples_to_dict(group)
            for group in loaded.visual_projects
        ]
        _require(_same_typed(actual_visuals, [expected_visuals[0], expected_visuals[1]]),
                 "The production loader changed v8 visual projects")
        _require(loaded.provenance.package_version == 8 and loaded.review_base_version == 7,
                 "The v8 review provenance base version changed")
        review_rows = tuple(tuple(row) for row in loaded.review_provenance)
        expected_review_rows = tuple(tuple(row) for row in _expected_review_rows())
        _require(_same_typed(review_rows, expected_review_rows),
                 "The production loader changed reviewed status or AI mode")

    _require(policy is not None and policy.ready, f"{name} lost its PlayStyle")
    _require(loaded.provenance.source_category == "mixed"
             and loaded.provenance.consent_scope == CONSENT_SCOPE,
             f"{name} production reload changed its source or consent scope")
    _require(_same_typed(policy.trained_samples(), ROWS),
             f"{name} trained samples changed, including 0.0/int types")
    _require(_same_typed(loaded.sample_sources, SAMPLE_SOURCES),
             f"{name} per-sample sources changed")
    _check_predictions(policy, name)
    _check_no_permissions(loaded, name)
    _check_no_permissions(policy, f"{name}.play_style")
    return loaded


def _check_jsonl_newlines(data: bytes) -> None:
    if b"\r\n" in data:
        normalized = data.replace(b"\r\n", b"")
        _require(b"\r" not in normalized and b"\n" not in normalized,
                 "JSONL cannot mix CRLF with another line ending")
    else:
        _require(b"\r" not in data and b"\n" in data,
                 "JSONL must use LF or CRLF line endings without bare CR")


def _check_database_rows(database, label: str) -> None:
    expected = _database_seed_records()
    _require(len(database.rows) == len(expected),
             f"{label} database row count changed")
    for index, (actual, source) in enumerate(zip(database.rows, expected), start=1):
        _require(actual.id == index and actual.label == source["label"]
                 and actual.kind == source["kind"],
                 f"{label} database identity fields changed at row {index}")
        _require(_same_typed(json.loads(actual.payload), source["payload"]),
                 f"{label} database payload changed at row {index}")


def _check_workspace_payloads(artifact_dir: Path, files: dict[str, bytes]) -> None:
    with tempfile.TemporaryDirectory(prefix="shadowplayer-exchange-verify-") as temporary:
        base = Path(temporary)
        json_root = base / "json-root"
        json_root.mkdir()
        imported_json = learning_workspace.import_file(
            json_root, artifact_dir / "workspace.json", ".",
        )
        json_document = learning_workspace.open_document(json_root, imported_json)
        _require(not learning_workspace.validate_document_text(json_document.text, ".json"),
                 "The imported JSON failed the production workspace validator")
        _require(_same_typed(json.loads(json_document.text), _exchange_document()),
                 "The imported workspace JSON changed labels, actions, or discarded rows")
        _require(json_document.path.read_bytes() == files["workspace.json"],
                 "The imported workspace JSON bytes changed")

        jsonl_root = base / "jsonl-root"
        jsonl_root.mkdir()
        imported_jsonl = learning_workspace.import_file(
            jsonl_root, artifact_dir / "workspace.jsonl", ".",
        )
        jsonl_document = learning_workspace.open_document(jsonl_root, imported_jsonl)
        _require(not learning_workspace.validate_document_text(jsonl_document.text, ".jsonl"),
                 "The imported JSONL failed the production workspace validator")
        database = learning_workspace_store.create_database(
            jsonl_root, jsonl_root / "learning.sqlite3",
        )
        database = learning_workspace_store.import_json_records(database, imported_jsonl)
        _check_database_rows(database, "LF/CRLF peer JSONL")
        logical = _json_load(files["database-logical.json"], name="database logical export")
        _require(_same_typed(logical, _database_logical_document(database)),
                 "The database logical export differs from production reload rows")

        crlf_root = base / "crlf-root"
        crlf_root.mkdir()
        lf_data = files["workspace.jsonl"].replace(b"\r\n", b"\n")
        _require(b"\r" not in lf_data, "JSONL contains a bare CR before CRLF round-trip")
        crlf_data = lf_data.replace(b"\n", b"\r\n")
        crlf_path = crlf_root / "workspace-crlf.jsonl"
        crlf_path.write_bytes(crlf_data)
        crlf_database = learning_workspace_store.create_database(
            crlf_root, crlf_root / "learning.sqlite3",
        )
        crlf_database = learning_workspace_store.import_json_records(crlf_database, crlf_path)
        _check_database_rows(crlf_database, "CRLF peer JSONL")
        _require(_same_typed(
            _database_logical_document(crlf_database),
            _database_logical_document(database),
        ), "CRLF and LF imports produced different logical database rows")

        _expect_existing_rejected(
            lambda: learning_workspace.export_file(
                json_root, imported_json, artifact_dir / "workspace.json",
            ),
            artifact_dir / "workspace.json",
        )
        _expect_existing_rejected(
            lambda: learning_workspace_store.export_database_jsonl(
                database, artifact_dir / "workspace.jsonl",
            ),
            artifact_dir / "workspace.jsonl",
        )
        logical_source = learning_workspace.create_file(
            json_root, ".", "logical-copy.json",
            _json_bytes(logical).decode("utf-8"),
        )
        _expect_existing_rejected(
            lambda: learning_workspace.export_file(
                json_root, logical_source, artifact_dir / "database-logical.json",
            ),
            artifact_dir / "database-logical.json",
        )


def _validate_receipt(receipt: dict, host: dict) -> None:
    _require(type(receipt) is dict and set(receipt) == {
        "schema", "producer", "github", "source", "artifacts",
    }, "The peer receipt has unexpected or missing fields")
    _require(receipt["schema"] == RECEIPT_SCHEMA, "The peer receipt schema is unsupported")
    producer = receipt["producer"]
    _require(type(producer) is dict and set(producer) == {
        "system", "architecture", "runner_environment", "implementation", "python",
    },
             "The peer producer identity is malformed")
    expected_peer = "Linux" if host["system"] == "Windows" else "Windows"
    _require(producer == {
        "system": expected_peer,
        "architecture": "x86_64",
        "runner_environment": "github-hosted",
        "implementation": "CPython",
        "python": PYTHON_VERSION,
    }, "The downloaded artifact was not produced on the opposite x86_64 platform")

    github = receipt["github"]
    _require(type(github) is dict and set(github) == {
        "repository", "run_id", "run_attempt", "workflow", "job", "sha",
    }, "The peer GitHub identity is malformed")
    _require(github["repository"] == host["repository"]
             and github["run_id"] == host["run_id"]
             and github["run_attempt"] == host["run_attempt"]
             and github["workflow"] == host["workflow"]
             and type(github["job"]) is str and bool(github["job"])
             and github["sha"] == host["commit"],
             "The peer artifact belongs to a different workflow run, attempt, or commit")

    source = receipt["source"]
    _require(type(source) is dict and set(source) == {
        "checkout", "repository", "hash_algorithm", "source_commits", "files",
    }, "The peer source identity is malformed")
    _require(source["checkout"] == "Source_Code"
             and source["repository"] == REPOSITORY
             and source["hash_algorithm"] == SOURCE_HASH_ALGORITHM
             and source["source_commits"] == [host["commit"]]
             and _same_typed(source["files"], _source_hashes()),
             "The peer receipt does not identify the same production source files")

    entries = receipt["artifacts"]
    _require(type(entries) is list and len(entries) == len(DATA_NAMES),
             "The peer artifact list is incomplete")
    _require([entry.get("filename") if type(entry) is dict else None for entry in entries]
             == list(DATA_NAMES), "Peer artifact filenames are not the strict expected list")
    for entry, name in zip(entries, DATA_NAMES):
        _require(type(entry) is dict and set(entry) == {
            "filename", "schema", "size_bytes", "sha256",
        }, f"The peer artifact receipt entry is malformed: {name}")
        _require(entry["schema"] == ARTIFACT_SCHEMAS[name]
                 and type(entry["size_bytes"]) is int and entry["size_bytes"] > 0
                 and type(entry["sha256"]) is str
                 and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) is not None,
                 f"The peer artifact receipt metadata is malformed: {name}")


def verify(artifact_dir: Path) -> None:
    host = _host_identity()
    _require(artifact_dir.is_dir() and not artifact_dir.is_symlink(),
             "Verification requires one regular downloaded artifact directory")
    children = tuple(artifact_dir.iterdir())
    expected_names = set(DATA_NAMES) | {RECEIPT_NAME}
    _require({path.name for path in children} == expected_names,
             "The peer artifact directory has missing or unexpected entries")
    for path in children:
        _require(path.is_file() and not path.is_symlink(),
                 f"The peer artifact entry is not a regular file: {path.name}")
    receipt_path = artifact_dir / RECEIPT_NAME
    receipt_bytes = _read_bounded(receipt_path, MAX_RECEIPT_BYTES)
    _require(0 < len(receipt_bytes) <= MAX_RECEIPT_BYTES, "The peer receipt exceeds its size bound")
    receipt = _json_load(receipt_bytes, name=RECEIPT_NAME)
    _validate_receipt(receipt, host)

    files = {}
    for entry in receipt["artifacts"]:
        name = entry["filename"]
        data = _read_bounded(artifact_dir / name, MAX_EXCHANGE_FILE_BYTES)
        _require(len(data) == entry["size_bytes"] and _digest(data) == entry["sha256"],
                 f"Peer artifact size or SHA-256 mismatch: {name}")
        _require(0 < len(data) <= MAX_EXCHANGE_FILE_BYTES,
                 f"Peer artifact exceeds the accepted size bound: {name}")
        files[name] = data

    previews, _visual_groups = _build_previews()
    expected_visuals = _expected_visual_dicts()
    loaded = {}
    for name in ("learning-v6.zip", "learning-v7.zip", "learning-v8.zip"):
        loaded[name] = _check_zip(name, files[name], expected_visuals, previews[name])
        _expect_existing_rejected(
            lambda preview=previews[name], target=artifact_dir / name:
                package.save_package_preview(preview, target),
            artifact_dir / name,
        )

    workspace_document = _json_load(files["workspace.json"], name="workspace.json")
    _require(_same_typed(workspace_document, _exchange_document()),
             "The workspace JSON fixture changed source, label, action, or discarded values")
    logical_document = _json_load(files["database-logical.json"], name="database-logical.json")
    _require(logical_document.get("schema") == DATABASE_LOGICAL_SCHEMA,
             "The database logical export schema is unsupported")
    _check_jsonl_newlines(files["workspace.jsonl"])
    jsonl_text = files["workspace.jsonl"].decode("utf-8")
    _require(not learning_workspace.validate_document_text(jsonl_text, ".jsonl"),
             "The peer JSONL failed the production workspace validator")

    _check_workspace_payloads(artifact_dir, files)
    for name, before in files.items():
        _require(_read_bounded(artifact_dir / name, MAX_EXCHANGE_FILE_BYTES) == before,
                 f"Verification changed the peer original: {name}")
    _require(_read_bounded(receipt_path, MAX_RECEIPT_BYTES) == receipt_bytes,
             "Verification changed the peer receipt")

    summary = {
        "verified_peer": "Linux x86_64" if host["system"] == "Windows" else "Windows x86_64",
        "workflow_run": host["run_id"],
        "commit": host["commit"],
        "artifacts": list(DATA_NAMES),
        "versions": [6, 7, 8],
        "reloads": len(loaded),
        "status": "verified",
    }
    print(json.dumps(summary, ensure_ascii=True, sort_keys=True))


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    if len(arguments) != 2 or arguments[0] not in {"export", "verify"}:
        print(
            "usage: python -B tests/python/integration/verify_linux_exchange.py "
            "export|verify <artifact_dir>",
            file=sys.stderr,
        )
        return 2
    action, path_text = arguments
    try:
        path = Path(path_text)
        if action == "export":
            export(path)
            print("Exported synthetic Linux/Windows interchange artifacts")
        else:
            verify(path)
        return 0
    except Exception as error:
        print(f"Linux exchange {action} failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
