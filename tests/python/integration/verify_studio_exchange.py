"""Verify synthetic Studio interchange between hosted Windows and Linux jobs.

OpenAI-Codex_exchange_compact_qa
OpenAI-Codex_StudioExchangeAC
"""

# OpenAI-Codex_ReviewExchangeAJ
from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile


SOURCE_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SOURCE_ROOT / "src" / "python"))

from shadowplayer_worker.app import native_knowledge as app_knowledge
from shadowplayer_worker.app import native_video
from shadowplayer_worker.learning.video_learning import FeatureEvidence, Frame, VideoModel
from shadowplayer_worker.workspace import game_bindings as bindings
from shadowplayer_worker.workspace import game_knowledge as knowledge
from shadowplayer_worker.workspace import learning_store_v2 as store
from shadowplayer_worker.workspace import learning_workspace_store as legacy
from shadowplayer_worker.workspace import video_evidence as evidence


REPOSITORY = "KingsleyHK0323/ShadowPlayer"
WORKFLOW = "studio-exchange.yml"
PYTHON_VERSION = "3.14.11"
SCHEMA = "shadowplayer-studio-exchange/3"
MAX_FILE = 32 * 1024 * 1024
MAX_JSON = 8 * 1024 * 1024
MAX_RECEIPT = 64 * 1024
DATA_NAMES = ("bindings.json", "evidence.json", "manual.json", "model.spvideo", "review.spvideo",
              "studio-v2.sqlite3", "studio-v3.sqlite3")
DATABASE_VERSIONS = {"studio-v2.sqlite3": 2, "studio-v3.sqlite3": 3}
RECEIPT = "receipt.json"
LINUX_EXPORT = "studio_export_linux"
WINDOWS_EXCHANGE = "studio_exchange_windows"
LINUX_VERIFY = "studio_verify_linux"
SOURCE_PATHS = (
    "src/python/shadowplayer_worker/app/native_knowledge.py",
    "src/python/shadowplayer_worker/learning/video_learning.py",
    "src/python/shadowplayer_worker/privacy/linux_storage.py",
    "src/python/shadowplayer_worker/privacy/verified_storage.py",
    "src/python/shadowplayer_worker/workspace/exclusive_move.py",
    "src/python/shadowplayer_worker/workspace/game_bindings.py",
    "src/python/shadowplayer_worker/workspace/game_knowledge.py",
    "src/python/shadowplayer_worker/workspace/learning_store_v2.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace_drop.py",
    "src/python/shadowplayer_worker/workspace/learning_workspace_store.py",
    "src/python/shadowplayer_worker/workspace/studio_repository.py",
    "src/python/shadowplayer_worker/workspace/video_evidence.py",
    "tests/python/integration/verify_studio_exchange.py",
    "tests/python/integration/test_verify_studio_exchange.py",
)
HASH_ALGORITHM = "sha256-utf8-lf-normalized-v1"
GAME = "11111111111111111111111111111111"
OTHER_GAME = "22222222222222222222222222222222"
BINDING = "00000000000000000000000000000001"
SEQUENCE_BINDING = "00000000000000000000000000000003"
CROSS_TARGET = "cross-target"


class ExchangeError(ValueError):
    """The exchange does not meet the fixed hosted contract."""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ExchangeError(message)


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def canonical(value) -> bytes:
    return (json.dumps(value, ensure_ascii=True, allow_nan=False, sort_keys=True,
                       separators=(",", ":")) + "\n").encode("ascii")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def _constant(_value):
    raise ExchangeError("non-finite JSON number")


def parse_json(data: bytes, limit: int = MAX_JSON):
    require(type(data) is bytes and 0 < len(data) <= limit, "JSON size outside bounds")
    try:
        return json.loads(data.decode("utf-8", "strict"), object_pairs_hook=_pairs,
                          parse_constant=_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ExchangeError("invalid UTF-8 JSON") from error


def _local_path(path: Path) -> Path:
    path = Path(path).absolute()
    require(".." not in path.parts and not str(path).startswith(("//", "\\\\")),
            "a local path without parent traversal is required")
    return path


def _plain_directory(path: Path) -> None:
    for part in (path, *path.parents):
        info = part.lstat()
        require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "directory contains a link or reparse point")


def read_file(path: Path, limit: int, *, allow_empty: bool = False) -> bytes:
    path = _local_path(path)
    _plain_directory(path.parent)
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and not getattr(before, "st_file_attributes", 0) & 0x400
            and before.st_nlink == 1 and (0 if allow_empty else 1) <= before.st_size <= limit,
            "expected a bounded ordinary file")
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        data = stream.read(limit + 1)
    after = path.lstat()
    stamp = lambda info: (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_nlink)
    require(stamp(before) == stamp(opened) == stamp(after) and len(data) == before.st_size,
            "file changed while reading")
    return data


def write_new(path: Path, data: bytes) -> None:
    path = _local_path(path)
    _plain_directory(path.parent)
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    require(read_file(path, MAX_FILE) == data, "exclusive write verification failed")


def source_hashes() -> list[dict]:
    result = []
    for relative in SOURCE_PATHS:
        data = read_file(SOURCE_ROOT.joinpath(*relative.split("/")), MAX_JSON)
        try:
            text = data.decode("utf-8", "strict").replace("\r\n", "\n").replace("\r", "\n")
        except UnicodeError as error:
            raise ExchangeError("source is not UTF-8") from error
        result.append({"path": relative, "sha256": digest(text.encode("utf-8"))})
    return result


def _tracked_source_digest() -> str:
    """Match the workflow's sorted tracked-path and LF-normalized byte framing."""
    verifier = b"tests/python/integration/verify_studio_exchange.py"
    try:
        listed = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "src/python/shadowplayer_worker",
             verifier.decode("ascii")],
            cwd=SOURCE_ROOT, timeout=15, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        ).split(b"\0")
    except (OSError, subprocess.SubprocessError) as error:
        raise ExchangeError("cannot enumerate tracked source") from error
    paths = sorted(path for path in listed if path.endswith(b".py"))
    require(verifier in paths and len(paths) >= 2 and len(paths) == len(set(paths)),
            "invalid tracked source list")
    tree = sha256()
    for raw in paths:
        require(raw == verifier or raw.startswith(b"src/python/shadowplayer_worker/"),
                "unexpected tracked source path")
        try:
            relative = raw.decode("utf-8", "strict")
        except UnicodeError as error:
            raise ExchangeError("invalid tracked source path") from error
        require("\\" not in relative and all(part not in ("", ".", "..") for part in relative.split("/")),
                "unsafe tracked source path")
        data = read_file(SOURCE_ROOT.joinpath(*relative.split("/")), MAX_JSON, allow_empty=True)
        data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        require(b"\0" not in data, "invalid tracked source content")
        tree.update(raw + b"\0" + data + b"\0")
    return tree.hexdigest()


def verified_source_digest() -> str:
    expected = os.environ.get("STUDIO_EXCHANGE_SOURCE_SHA256", "")
    require(re.fullmatch(r"[0-9a-f]{64}", expected) is not None,
            "the workflow source digest is missing or malformed")
    require(_tracked_source_digest() == expected, "the workflow source digest differs")
    return expected


def host_identity() -> dict:
    require(os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
            "GitHub-hosted Actions is required")
    system = platform.system()
    image = os.environ.get("ImageOS", "")
    require(system in ("Linux", "Windows") and os.environ.get("RUNNER_OS") == system
            and os.environ.get("RUNNER_ARCH", "").casefold() == "x64"
            and platform.machine().casefold() in ("amd64", "x86_64", "x64")
            and image in ({"ubuntu24"} if system == "Linux" else {"win25", "win25-vs2026"}),
            "the hosted runner image or architecture is incorrect")
    version = ".".join(str(value) for value in sys.version_info[:3])
    require(platform.python_implementation() == "CPython" and version == PYTHON_VERSION,
            "the hosted Python version is incorrect")
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    run = os.environ.get("GITHUB_RUN_ID", "")
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
    job = os.environ.get("GITHUB_JOB", "")
    commit = os.environ.get("GITHUB_SHA", "")
    ref = os.environ.get("GITHUB_WORKFLOW_REF", "")
    require(repository == REPOSITORY and re.fullmatch(r"[1-9][0-9]*", run) is not None
            and re.fullmatch(r"[1-9][0-9]*", attempt) is not None
            and re.fullmatch(r"[0-9a-f]{40}", commit) is not None
            and ref == f"{REPOSITORY}/.github/workflows/{WORKFLOW}@refs/heads/Source_Code"
            and os.environ.get("GITHUB_REF") == "refs/heads/Source_Code"
            and os.environ.get("GITHUB_EVENT_NAME") == "push"
            and bool(os.environ.get("GITHUB_WORKFLOW")),
            "the GitHub workflow identity is incomplete")
    require(job in ({LINUX_EXPORT, LINUX_VERIFY} if system == "Linux" else {WINDOWS_EXCHANGE}),
            "unexpected workflow job")
    try:
        result = subprocess.run(
            ["git", "-C", str(SOURCE_ROOT), "rev-parse", "HEAD"], check=True,
            capture_output=True, text=True, encoding="ascii", timeout=15,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ExchangeError("cannot establish checkout identity") from error
    require(result.stdout.strip() == commit, "checkout HEAD differs from GITHUB_SHA")
    verified_source_digest()
    return {"system": system, "image": image, "architecture": "x86_64",
            "runner_environment": "github-hosted", "implementation": "CPython",
            "python": version, "repository": repository, "run_id": run,
            "run_attempt": attempt, "job": job, "commit": commit}


def _video_fixture():
    scope = evidence.AuthorizedScope("scope-alpha", "clip-alpha", "authorization-alpha",
                                     0, 1000, (0, 0, 64, 64))
    book = evidence.EvidenceBook()
    book.add_scope(scope)
    features = []
    clip_hash = digest(b"synthetic clip identity, no video file")
    for index, at_ms in enumerate((100, 200), 1):
        ident = f"evidence-{index}"
        link = evidence.InputLink(BINDING, None, at_ms)
        book.add_evidence(evidence.Evidence(ident, scope.id, at_ms, at_ms + 20, (link,)))
        proposal = evidence.Proposal(f"proposal-{index}", ident, "synthetic-model", link)
        book.add_proposal(proposal)
        book.review(proposal.id, "synthetic-reviewer", "confirm", 500 + index)
        frame = Frame(at_ms, (80,) * 64, 100, 2, 0)
        features.append(FeatureEvidence(ident, scope.clip_id, clip_hash, scope.id, (), frame))
    return book, scope, tuple(features)


# OpenAI-Codex_StudioExchangeAC: Keep the original witness separate from cross-source geometry.
def _cross_source_fixture():
    book, _scope, original = _video_fixture()
    features = list(original)
    for name, at_ms, offset in (("target", 400, None), ("a", 500, 12), ("b", 600, 16)):
        scope = evidence.AuthorizedScope(f"cross-scope-{name}", f"cross-clip-{name}",
                                         f"cross-auth-{name}", 0, 1000, (0, 0, 128, 96))
        book.add_scope(scope)
        link = evidence.InputLink(SEQUENCE_BINDING if offset is not None else BINDING,
                                  None, at_ms + (offset or 0))
        ident = f"cross-{name}"
        book.add_evidence(evidence.Evidence(ident, scope.id, at_ms, at_ms + 30,
                                            (link,) if offset is not None else ()))
        proposal = evidence.Proposal(f"cross-proposal-{name}", ident, "synthetic-model", link)
        book.add_proposal(proposal)
        if offset is not None:
            book.review(proposal.id, "synthetic-reviewer", "confirm", 700 + at_ms)
        frame = Frame(at_ms, (120,) * 64, 100, 2, 0)
        clip_hash = digest(f"synthetic independent clip {name}".encode("ascii"))
        features.append(FeatureEvidence(ident, scope.clip_id, clip_hash, scope.id, (), frame))
        if name == "a":
            # A second review of the same source frame must not count as another source.
            alias = "cross-a-alias"
            book.add_evidence(evidence.Evidence(alias, scope.id, at_ms, at_ms + 30, (link,)))
            alias_proposal = evidence.Proposal("cross-proposal-a-alias", alias, "synthetic-model", link)
            book.add_proposal(alias_proposal)
            book.review(alias_proposal.id, "synthetic-reviewer", "confirm", 1200)
            features.append(FeatureEvidence(alias, scope.clip_id, clip_hash, scope.id, (), frame))
    return book, tuple(features)


# OpenAI-Codex_StudioExchangeAC: Preserve the original profile and a distinct ordered sequence.
def _binding_fixture() -> bindings.BindingLibrary:
    control = bindings.Control("keyboard", "A")
    stroke = bindings.Stroke((control,), 100)
    binding = bindings.Binding(BINDING, "Synthetic action", (stroke,))
    profile_id = "00000000000000000000000000000002"
    profile = bindings.Profile(profile_id, "Synthetic profile", (binding,))
    sequence = bindings.Binding(SEQUENCE_BINDING, "Synthetic sequence", (
        bindings.Stroke((bindings.Control("keyboard", "Shift"), bindings.Control("keyboard", "K")), 45),
        bindings.Stroke((bindings.Control("mouse", "left"),), 240),
        bindings.Stroke((bindings.Control("controller", "a", 2),), 75),
    ))
    second = bindings.Profile("00000000000000000000000000000004", "Synthetic sequence profile", (sequence,))
    game = bindings.GameBindings(GAME, (profile, second), profile_id)
    return bindings.BindingLibrary((game, bindings.GameBindings(OTHER_GAME)))


def _check_cross_source_model(data: bytes, *, revised: bool = False) -> None:
    model = VideoModel.from_bytes(data, trusted_reviews=True)
    body = parse_json(data)["body"]
    book = evidence.EvidenceBook.from_json(canonical(body["book"]).decode("ascii"))
    fixture_book, features = _cross_source_fixture()
    if revised:
        features = tuple(replace(f, frame=replace(f.frame, change_milli=110)) for f in features)
    require(book.to_json() == fixture_book.to_json()
            and canonical(parse_json(VideoModel(fixture_book, features).to_bytes())) == canonical(parse_json(data))
            and canonical(parse_json(model.to_bytes())) == canonical(parse_json(data)),
            "cross-source model did not round trip")
    require({t.proposal_id for t in book.confirmed_truths()} ==
            {"proposal-1", "proposal-2", "cross-proposal-a", "cross-proposal-a-alias", "cross-proposal-b"}
            and all(t.evidence_id != CROSS_TARGET for t in book.confirmed_truths()),
            "unreviewed target entered training")
    by_id = {f.evidence_id: f for f in features}
    require(len({by_id[key].clip_sha256 for key in (CROSS_TARGET, "cross-a", "cross-b")}) == 3,
            "cross-source identities overlap")
    result = model.predict_other_sources(CROSS_TARGET)
    require((result.status, result.label, result.sources, result.offset_ms) ==
            ("predicted", (SEQUENCE_BINDING, None, None), 2, 12),
            "independent-source prediction differs")
    # Both reviews of source A remain, but source B is absent from this model.
    reduced = VideoModel(book, tuple(f for f in features if f.clip_id != "cross-clip-b"))
    insufficient = VideoModel.from_bytes(reduced.to_bytes(), trusted_reviews=True).predict_other_sources(CROSS_TARGET)
    require((insufficient.status, insufficient.label, insufficient.sources, insufficient.offset_ms) ==
            ("insufficient", None, 1, None), "same-source reviews counted as independent")


def document_fixtures() -> dict[str, bytes]:
    manual = knowledge.GameKnowledge(GAME)
    require(manual.set_fields((knowledge.FieldSpec("tier", "integer"),), confirmed=True),
            "manual field fixture failed")
    require(manual.create_record("card-alpha", {"name": "Synthetic card", "tier": 2},
                                 confirmed=True), "manual record fixture failed")
    library = _binding_fixture()
    book, _scope, _features = _video_fixture()
    model_book, model_features = _cross_source_fixture()
    return {
        "manual.json": manual.to_json().encode("utf-8"),
        "bindings.json": library.to_json().encode("utf-8"),
        "evidence.json": book.to_json().encode("utf-8"),
        "model.spvideo": VideoModel(model_book, model_features).to_bytes(),
    }


def studio_documents() -> dict[str, tuple[dict, dict]]:
    """Build two real, deterministic revisions for each manual document domain."""
    documents = document_fixtures()
    first = parse_json(documents["manual.json"])
    manual = knowledge.GameKnowledge.from_dict(first)
    require(manual.edit_record("card-alpha", {"name": "Synthetic card", "tier": 3},
                               expected_version=1, confirmed=True), "manual revision failed")
    book, features = _cross_source_fixture()
    revised = tuple(replace(feature, frame=replace(feature.frame, change_milli=110))
                    for feature in features)
    return {
        "knowledge": (first, manual.to_dict()),
        "video": (parse_json(documents["model.spvideo"]),
                  parse_json(VideoModel(book, revised).to_bytes())),
    }


# OpenAI-Codex_DomainExchangeAE: Restore a rich initial domain, then edit one record.
@lru_cache(maxsize=1)
def compact_documents() -> dict[str, tuple[dict, ...]]:
    """Build 34 application-domain revisions across the compact checkpoint."""
    domain = app_knowledge._empty(GAME)
    require(domain.manual.set_fields((knowledge.FieldSpec("tier", "integer", True, "Tier"),),
                                     confirmed=True), "manual field failed")
    require(domain.manual.create_record("card-alpha", {"name": "Synthetic card", "tier": 1},
                                        confirmed=True), "manual record failed")
    for field in (knowledge.FieldSpec("enabled", "boolean", False, "Enabled"),
                  knowledge.FieldSpec("weight", "number", False, "Weight")):
        require(domain.catalogue.set_fields((*domain.catalogue.fields, field), confirmed=True),
                "catalogue field failed")
    # Deliberately insert z before a; archives retain canonical ID ordering.
    for ident in ("catalogue-z", "catalogue-a"):
        require(domain.catalogue.create_record(
            ident, {"name": "Synthetic catalogue", "enabled": ident == "catalogue-z", "weight": 1.25},
            confirmed=True), "catalogue record failed")
    # The standalone fixture contains another game; only this game's bindings are restored.
    app_knowledge._set_bindings(domain, _binding_fixture().games[0])
    revisions = []
    for revision in range(1, 35):
        if revision == 1:
            domain.add_step("restore", 0, "")
        else:
            current = domain.manual.get("card-alpha")
            require(domain.manual.edit_record(
                "card-alpha", {"name": "Synthetic card", "tier": revision},
                expected_version=current.version, confirmed=True), "manual revision failed")
            domain.add_step("save", 0, "card-alpha")
        value = domain.data()
        require(app_knowledge._domain(GAME, value).data() == value, "domain fixture failed to reload")
        revisions.append(value)
    return {"knowledge": tuple(revisions), "video": studio_documents()["video"]}


def _check_knowledge(value, revision):
    """Validate the application domain and its independent nested audit trails."""
    domain = app_knowledge._domain(GAME, value)
    require(type(revision) is int and 1 <= revision <= 34 and len(domain.steps) == revision,
            "knowledge step count differs")
    expected_steps = [{"number": number, "action": "restore" if number == 1 else "save",
                       "section": 0, "subject": "" if number == 1 else "card-alpha"}
                      for number in range(1, revision + 1)]
    require(canonical(domain.steps) == canonical(expected_steps), "knowledge steps differ")
    require(domain.game_id == domain.manual.game_id == domain.catalogue.game_id == GAME
            and len(domain.bindings.games) == 1 and domain.bindings.games[0].game_id == GAME,
            "knowledge game identity differs")
    require(domain.manual.fields == (knowledge.FieldSpec("tier", "integer", True, "Tier"),),
            "manual fields differ")
    require([row["id"] for row in domain.manual.to_dict()["records"]] == ["card-alpha"],
            "manual IDs differ")
    card = domain.manual.get("card-alpha")
    require(card is not None and card.id == "card-alpha" and card.version == revision
            and canonical(card.values) == canonical({"name": "Synthetic card", "tier": revision})
            and not card.deleted and len(domain.manual.record_history("card-alpha")) == revision,
            "manual record or history differs")
    manual_steps = [("create_game", GAME), ("set_fields", GAME), ("create_record", "card-alpha")]
    manual_steps.extend(("edit_record", "card-alpha") for _ in range(revision - 1))
    require([(step.number, step.action, step.subject) for step in domain.manual.steps]
            == [(number, action, subject) for number, (action, subject) in enumerate(manual_steps, 1)],
            "manual audit steps differ")
    catalogue_fields = (knowledge.FieldSpec("enabled", "boolean", False, "Enabled"),
                        knowledge.FieldSpec("weight", "number", False, "Weight"))
    require(domain.catalogue.fields == catalogue_fields, "catalogue fields differ")
    records = domain.catalogue.to_dict()["records"]
    require([row["id"] for row in records] == ["catalogue-a", "catalogue-z"],
            "catalogue IDs or ordering differ")
    for row in records:
        require(row["version"] == 1 and row["deleted"] is False
                and canonical(row["values"]) == canonical({
                    "name": "Synthetic catalogue", "enabled": row["id"] == "catalogue-z", "weight": 1.25,
                }), "catalogue record differs")
    catalogue_steps = [("create_game", GAME), ("set_fields", GAME), ("set_fields", GAME),
                       ("create_record", "catalogue-z"), ("create_record", "catalogue-a")]
    require([(step.number, step.action, step.subject) for step in domain.catalogue.steps]
            == [(number, action, subject) for number, (action, subject) in enumerate(catalogue_steps, 1)],
            "catalogue audit steps differ")
    require(domain.bindings.games[0] == _binding_fixture().games[0], "knowledge bindings differ")
    return domain

# OpenAI-Codex_ReviewExchangeAJ: The host boundary is memory-only and grants no media access.
class _PortableStorage:
    def bind_result(self, repository, game, path):
        require(game == GAME and path in repository.exports, "unexpected portable binding")
        return {"status": "error", "error": "source_not_bound"}

    def revoke(self):
        pass


class _ReviewRepository:
    """Minimal isolated host storage for the real NativeVideo controller."""

    def __init__(self, video=None, exports=None):
        self.video = video
        self.revision = 0 if video is None else 1
        self.exports = {} if exports is None else dict(exports)

    def games(self):
        return [{"id": GAME}]

    def read(self, game, domain):
        require(game == GAME, "unexpected review game")
        if domain == "knowledge":
            return 34, parse_json(canonical(compact_documents()["knowledge"][-1]))
        require(domain == "video", "unexpected review domain")
        return self.revision, parse_json(canonical(self.video)) if self.video is not None else None

    def write(self, game, domain, revision, value, summary, *, expected_value):
        require(game == GAME and domain == "video" and revision == self.revision
                and canonical(expected_value) == canonical(self.video), "review revision changed")
        if canonical(value) != canonical(self.video):
            self.video = parse_json(canonical(value))
            self.revision += 1
        return self.revision

    def write_export(self, path, data):
        require(path in (REVIEW_PATH, REVIEW_REEXPORT) and path not in self.exports
                and type(data) is bytes and 0 < len(data) <= MAX_JSON, "invalid portable export")
        self.exports[path] = data

    def read_import(self, path):
        require(path in self.exports, "unknown portable input")
        return self.exports[path]


REVIEW_PATH = "synthetic-review.spvideo"
REVIEW_REEXPORT = "synthetic-reexport.spvideo"


def _review_call(controller, repository, action, *, value="", edits=None, payload=None):
    return controller.handle("workspace_video", {
        "action": action, "value": value, "edits": {} if edits is None else edits,
        "language": "en-US", "game_id": GAME, "payload": {} if payload is None else payload,
    }, repository=repository)


# OpenAI-Codex_TripletPipeAQ: Keep three resolved namespaces in an independent witness.
TRIPLET_TARGET = "triplet-target"
TRIPLET_LABEL = (SEQUENCE_BINDING, "card-alpha", "catalogue-z")


def _triplet_fixture():
    book, original = _cross_source_fixture()
    features = list(original)
    for name, at_ms in (("a", 700), ("b", 800), ("target", 900)):
        scope = evidence.AuthorizedScope(f"triplet-scope-{name}", f"triplet-clip-{name}",
                                         f"triplet-auth-{name}", 0, 1000, (0, 0, 96, 72))
        book.add_scope(scope)
        original_link = evidence.InputLink(BINDING, "card-alpha", at_ms + 5, "catalogue-a")
        corrected = evidence.InputLink(SEQUENCE_BINDING, "card-alpha", at_ms + 12, "catalogue-z")
        ident = f"triplet-{name}"
        book.add_evidence(evidence.Evidence(ident, scope.id, at_ms, at_ms + 30,
                                            (original_link,) if name != "target" else ()))
        proposal = evidence.Proposal(f"triplet-proposal-{name}", ident, "synthetic-model", original_link)
        book.add_proposal(proposal)
        if name != "target":
            book.review(proposal.id, "synthetic-reviewer", "confirm", 2000 + at_ms)
            book.review(proposal.id, "synthetic-reviewer", "correct", 2100 + at_ms, corrected)
        frame = Frame(at_ms, (180 + (at_ms - 700) // 100,) * 64, 230, 1, -1)
        clip_hash = digest(f"synthetic triplet clip {name}".encode("ascii"))
        features.append(FeatureEvidence(ident, scope.clip_id, clip_hash, scope.id, (), frame))
    return book, tuple(features)


def _check_triplet_model(data: bytes):
    model = VideoModel.from_bytes(data, trusted_reviews=True)
    body = parse_json(data)["body"]
    book = evidence.EvidenceBook.from_json(canonical(body["book"]).decode("ascii"))
    knowledge_ids = native_video.NativeVideo._knowledge(_ReviewRepository(), GAME)
    require(knowledge_ids["binding_id"][BINDING] == "Synthetic action"
            and knowledge_ids["binding_id"][SEQUENCE_BINDING] == "Synthetic sequence"
            and knowledge_ids["object_id"]["card-alpha"] == "Synthetic card"
            and knowledge_ids["card_id"]["catalogue-z"] == "Synthetic catalogue"
            and knowledge_ids["card_id"]["catalogue-a"] == "Synthetic catalogue",
            "triplet knowledge differs")
    features = {row["evidence_id"]: native_video._feature({k: v for k, v in row.items() if k != "sha256"})
                for row in body["features"]}
    for name, at_ms in (("a", 700), ("b", 800), ("target", 900)):
        ident = f"triplet-{name}"
        feature = features[ident]
        scope = book.get_scope(feature.scope_id)
        item = book.get_evidence(ident)
        proposal = book.get_proposal(f"triplet-proposal-{name}")
        original = evidence.InputLink(BINDING, "card-alpha", at_ms + 5, "catalogue-a")
        corrected = evidence.InputLink(SEQUENCE_BINDING, "card-alpha", at_ms + 12, "catalogue-z")
        require(scope is not None and scope.clip_id == feature.clip_id == f"triplet-clip-{name}"
                and scope.rect == (0, 0, 96, 72) and item.scope_id == scope.id
                and (item.start_ms, item.end_ms, feature.frame.at_ms) == (at_ms, at_ms + 30, at_ms)
                and feature.clip_sha256 == digest(f"synthetic triplet clip {name}".encode("ascii"))
                and proposal.link == original and proposal.evidence_id == ident,
                "triplet source differs")
        for link in (original, corrected):
            require(native_video.NativeVideo._link(
                {"binding_id": link.binding_id, "object_id": link.object_id, "card_id": link.card_id},
                link.input_ms, knowledge_ids) == link, "triplet link does not resolve")
        history = book.review_history(proposal.id)
        if name == "target":
            require(not history and not item.observations, "triplet target was reviewed")
        else:
            require(item.observations == (original,) and len(history) == 2
                    and [(r.reviewer_id, r.reviewed_at_ms, r.decision, r.replacement) for r in history] ==
                    [("synthetic-reviewer", 2000 + at_ms, "confirm", None),
                     ("synthetic-reviewer", 2100 + at_ms, "correct", corrected)],
                    "triplet review differs")
            truths = {t.proposal_id: t for t in book.confirmed_truths()}
            truth = truths[proposal.id]
            require(truth.link == corrected and truth.review_sequence == history[-1].sequence,
                    "triplet truth differs")
    target = features[TRIPLET_TARGET]
    scope = book.get_scope(target.scope_id)
    prediction = model.predict(target.frame, scope, target.masks)
    independent = model.predict_other_sources(TRIPLET_TARGET)
    require((prediction.status, prediction.label, prediction.support) == ("predicted", TRIPLET_LABEL, 2)
            and (independent.status, independent.label, independent.sources, independent.offset_ms)
            == ("predicted", TRIPLET_LABEL, 2, 12),
            "triplet prediction differs")


def _review_seed():
    book, features = _triplet_fixture()
    # Normalize review ordering with the same merge operation used by the app.
    model = native_video._model(native_video._empty())[2].merge(VideoModel(book, features))
    _check_triplet_model(model.to_bytes())
    packed = parse_json(model.to_bytes())["body"]
    clips = {}
    for feature in features:
        clips[feature.clip_id] = {
            "id": feature.clip_id, "sha256": feature.clip_sha256, "path": "",
            "start": 0, "end": 1000, "masks": [], "area": None,
        }
    state = native_video._empty()
    state.update(clips=[clips[key] for key in sorted(clips)], book=packed["book"],
                 features=[{k: v for k, v in f.items() if k != "sha256"}
                           for f in packed["features"]],
                 sync=[{"id": "sync-alpha", "source": "clip-alpha", "target": "cross-clip-a",
                        "source_ms": 100, "target_ms": 512},
                       {"id": "sync-triplet", "source": "clip-alpha", "target": "triplet-clip-a",
                        "source_ms": 100, "target_ms": 700}])
    return native_video._state(state)


def _export_review(repository, controller, path):
    view = _review_call(controller, repository, "export", edits={"transfer_path": path})
    require(view["status_code"] == "saved"
            and view["status"] == native_video._MESSAGES["export_portable"][0]
            and view["region_authorized"] is False and view["can_delete_original"] is False,
            "portable export did not retain the unbound boundary")
    return repository.read_import(path)


def _make_review():
    repository = _ReviewRepository(_review_seed())
    controller = native_video.NativeVideo(storage=_PortableStorage())
    try:
        return _export_review(repository, controller, REVIEW_PATH)
    finally:
        controller.close()


def _roundtrip_review(data: bytes) -> bytes:
    """Confirm and import the supplied outer file, then export the loaded state."""
    require(type(data) is bytes and 0 < len(data) <= MAX_JSON, "invalid review size")
    repository = _ReviewRepository(exports={REVIEW_PATH: data})
    controller = native_video.NativeVideo(storage=_PortableStorage())
    try:
        edits = {"transfer_path": REVIEW_PATH}
        preview = _review_call(controller, repository, "reload", edits=edits)
        confirmation = preview.get("confirmation")
        require(preview["status_code"] == "confirm" and type(confirmation) is dict
                and confirmation["kind"] == "reload"
                and confirmation["requires_trust_reviews"] is True
                and confirmation["trusted_sha256"] == digest(data)
                and repository.read(GAME, "video") == (0, None),
                "review import did not require explicit confirmation")
        loaded = _review_call(controller, repository, "confirm-review", value=confirmation["token"],
                              edits=edits, payload={"trusted_sha256": digest(data)})
        require(loaded["status_code"] == "saved" and loaded["region_authorized"] is False
                and loaded["can_delete_original"] is False, "review import granted source access")
        revision, state = repository.read(GAME, "video")
        require(revision == 1 and state is not None
                and all(c["path"] == "" and c["area"] is None for c in state["clips"])
                and state["sync"] == [{"id": "sync-alpha", "source": "clip-alpha",
                                       "target": "cross-clip-a", "source_ms": 100, "target_ms": 512},
                                      {"id": "sync-triplet", "source": "clip-alpha",
                                       "target": "triplet-clip-a", "source_ms": 100, "target_ms": 700}],
                "review import changed sync or retained source authority")
        book, _, model = native_video._model(state)
        require({t.proposal_id for t in book.confirmed_truths()} ==
                {"proposal-1", "proposal-2", "cross-proposal-a", "cross-proposal-a-alias", "cross-proposal-b",
                 "triplet-proposal-a", "triplet-proposal-b"}
                and all(t.evidence_id not in (CROSS_TARGET, TRIPLET_TARGET) for t in book.confirmed_truths()),
                "review import changed human truth")
        _check_triplet_model(model.to_bytes())
        prediction = model.predict_other_sources(CROSS_TARGET)
        require((prediction.status, prediction.label, prediction.sources, prediction.offset_ms)
                == ("predicted", (SEQUENCE_BINDING, None, None), 2, 12),
                "portable independent prediction changed")
        index = next(i for i, c in enumerate(state["clips"]) if c["id"] == "clip-alpha")
        selected = _review_call(controller, repository, "select-clip", value=str(index))
        require(selected["region_authorized"] is False and selected["can_analyze"] is False
                and selected["can_delete_original"] is False, "selection restored source authority")
        predicted = _review_call(controller, repository, "predict", payload={"evidence_id": "evidence-1"})
        require(predicted.get("prediction") == {"status": "predicted", "label": [BINDING, None, None], "support": 2},
                "portable application prediction changed")
        output = _export_review(repository, controller, REVIEW_REEXPORT)
        require(output == data and repository.read_import(REVIEW_PATH) == data,
                "portable application reexport changed input or bytes")
        return output
    finally:
        controller.close()

def _scratch() -> Path:
    # Keep synthetic scratch data for inspection on the hosted runner.
    return _local_path(Path(tempfile.mkdtemp(prefix="shadowplayer-studio-qa-", dir=_runner_temp())))


def build_store() -> store.LearningStore:
    scratch = _scratch()
    source = scratch / "legacy.sqlite3"
    backup = scratch / "legacy-backup.sqlite3"
    destination = scratch / "migrated.sqlite3"
    document = legacy.create_database(scratch, source)
    document = legacy.insert_record(document, label="Synthetic legacy", kind="annotation",
                                    payload={"action": 0.0, "session": "legacy-session"})
    original = read_file(source, legacy.MAX_DATABASE_BYTES)
    migrated_sha = store.migrate_file(source, backup, destination, GAME)
    require(read_file(source, legacy.MAX_DATABASE_BYTES) == original
            and read_file(backup, legacy.MAX_DATABASE_BYTES) == original,
            "migration changed the original or failed to preserve its backup")
    migrated = read_file(destination, MAX_FILE)
    require(digest(migrated) == migrated_sha, "migration output digest differs")
    result = store.LearningStore.from_bytes(migrated, GAME)
    try:
        session = result.add("session", {"name": "synthetic-session"})
        observation = result.add("observation", {"frame": 1}, session_id=session)
        action = result.add("action", {"value": 0.0}, session_id=session,
                            parent_id=observation, ordinal=0)
        result.add("annotation", {"label": "neutral", "reviewed": True},
                   session_id=session, parent_id=action)
        for domain, versions in compact_documents().items():
            for revision, value in enumerate(versions, 1):
                require(result.write_document(domain, revision - 1, value, "Synthetic revision") == revision,
                        "manual document revision failed")
            history = result.document_history(domain)
            require(result.write_document(domain, revision, value, "No change") == revision
                    and result.document_history(domain) == history,
                    "unchanged document created a revision")
        _check_store(result)
        return result
    except BaseException:
        result.close()
        raise


def _check_store(database: store.LearningStore) -> None:
    require(database.game_id == GAME, "wrong game identity")
    rows = database.list_items()
    require(canonical(rows) == canonical((
        {"id": 1, "kind": "session", "session_id": None, "parent_id": None,
         "ordinal": None, "payload": {"name": "synthetic-session"}, "revision": 1, "origin": "manual"},
        {"id": 2, "kind": "observation", "session_id": 1, "parent_id": None,
         "ordinal": None, "payload": {"frame": 1}, "revision": 1, "origin": "manual"},
        {"id": 3, "kind": "action", "session_id": 1, "parent_id": 2,
         "ordinal": 0, "payload": {"value": 0.0}, "revision": 1, "origin": "manual"},
        {"id": 4, "kind": "annotation", "session_id": 1, "parent_id": 3,
         "ordinal": None, "payload": {"label": "neutral", "reviewed": True}, "revision": 1,
         "origin": "manual"},
    )), "session, action or annotation changed")
    require(len(database.list_items(session_id=1)) == 3 and not database.samples(),
            "manual records were promoted to training or session isolation failed")
    records = parse_json(database.export_records(format="json"))
    require(canonical(records) == canonical([{
        "$schema": legacy.DATABASE_RECORD_ENVELOPE, "label": "Synthetic legacy",
        "kind": "annotation", "payload": {"action": 0.0, "session": "legacy-session"},
    }]), "legacy records changed during migration")
    for domain, versions in compact_documents().items():
        revision, value = database.read_document(domain)
        history = database.document_history(domain)
        require(revision == len(versions) and canonical(value) == canonical(versions[-1])
                and len(history) == len(versions)
                and all(row["revision"] == index and canonical(row["value"]) == canonical(versions[index - 1])
                        for index, row in enumerate(history, 1)),
                "manual document or history changed")
    for row in database.document_history("knowledge"):
        _check_knowledge(row["value"], row["revision"])
    require(canonical(database.read_document("knowledge")[1]) == canonical(compact_documents()["knowledge"][-1]),
            "stored knowledge could not be reloaded")
    stored_video = VideoModel.from_bytes(canonical(database.read_document("video")[1]), trusted_reviews=True)
    _book, scope, _features = _video_fixture()
    require(stored_video.predict(Frame(300, (80,) * 64, 110, 2, 0), scope, ()).status == "predicted",
            "stored video model could not be reloaded")
    video_history = database.document_history("video")
    require(tuple(row["revision"] for row in video_history) == (1, 2), "video history changed")
    for row in video_history:
        _check_cross_source_model(canonical(row["value"]), revised=row["revision"] == 2)


def _check_documents(files: dict[str, bytes]) -> None:
    expected = document_fixtures()
    for name, data in expected.items():
        require(files[name] == data, f"unexpected synthetic document: {name}")
    manual = knowledge.GameKnowledge.from_json(files["manual.json"].decode("utf-8"))
    require(manual.game_id == GAME and manual.get("card-alpha").values ==
            {"name": "Synthetic card", "tier": 2}, "manual knowledge reload differs")
    other = knowledge.GameKnowledge(OTHER_GAME)
    require(other.get("card-alpha") is None and not other.search(), "manual games are not isolated")
    library = bindings.BindingLibrary.from_json(files["bindings.json"].decode("utf-8"))
    require(len(library.games) == 2 and library.games[0].game_id == GAME
            and library.games[0].profiles[0].bindings[0].id == BINDING
            and library.games[1].game_id == OTHER_GAME and not library.games[1].profiles,
            "binding profile reload differs or games overlap")
    game = library.games[0]
    require(game.active_profile_id == game.profiles[0].id
            and game.profiles[0].name == "Synthetic profile"
            and game.profiles[0].bindings[0].action == "Synthetic action"
            and len(game.profiles) == 2 and game.profiles[1].name == "Synthetic sequence profile",
            "binding profile names or selection changed")
    sequence = game.profiles[1].bindings[0]
    require(sequence.id == SEQUENCE_BINDING and sequence.action == "Synthetic sequence"
            and tuple(s.duration_ms for s in sequence.strokes) == (45, 240, 75)
            and tuple(tuple((c.source, c.code, c.slot) for c in s.controls) for s in sequence.strokes) ==
            ((("keyboard", "Shift", None), ("keyboard", "K", None)),
             (("mouse", "left", None),), (("controller", "a", 2),))
            and library == _binding_fixture(), "ordered binding controls changed")
    book = evidence.EvidenceBook.from_json(files["evidence.json"].decode("utf-8"))
    require(len(book.confirmed_truths()) == 2, "reviewed evidence was not restored")
    model = VideoModel.from_bytes(files["model.spvideo"], trusted_reviews=True)
    _fixture_book, scope, _features = _video_fixture()
    frame = Frame(300, (80,) * 64, 100, 2, 0)
    prediction = model.predict(frame, scope, ())
    require(prediction.status == "predicted" and prediction.label == (BINDING, None, None)
            and prediction.support == 2, "reviewed local model prediction changed")
    _check_cross_source_model(files["model.spvideo"])
    require(model.predict(Frame(300, (255,) * 64, 100, 2, 0), scope, ()).status == "unfamiliar",
            "unfamiliar synthetic frame did not abstain")
    try:
        VideoModel.from_bytes(files["model.spvideo"], trusted_reviews=False)
    except ValueError:
        pass
    else:
        raise ExchangeError("untrusted reviews were accepted")


# Exact SQL from the public Q v2 store. Keep this fixture independent of the
# current store's schema builder so a schema change cannot silently redefine v2.
_Q_SCHEMA = (
    "CREATE TABLE metadata (key TEXT PRIMARY KEY CHECK (key = 'next_id'), "
    "value INTEGER NOT NULL CHECK (value > 0)) WITHOUT ROWID",
    "CREATE TABLE records (id INTEGER PRIMARY KEY CHECK (id > 0), "
    "label TEXT NOT NULL CHECK (length(label) BETWEEN 1 AND 200), "
    "kind TEXT NOT NULL CHECK (length(kind) BETWEEN 1 AND 80), payload TEXT NOT NULL)",
    "CREATE TABLE store_info (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), "
    "game_id TEXT NOT NULL)",
    "CREATE TABLE items (id INTEGER PRIMARY KEY, kind TEXT NOT NULL, "
    "session_id INTEGER REFERENCES items(id), parent_id INTEGER REFERENCES items(id), "
    "ordinal INTEGER, payload TEXT NOT NULL, revision INTEGER NOT NULL CHECK (revision > 0), "
    "origin TEXT NOT NULL)",
    "CREATE UNIQUE INDEX action_order ON items(parent_id, ordinal) WHERE kind = 'action'",
    "CREATE TABLE samples (id INTEGER PRIMARY KEY, source_id INTEGER NOT NULL REFERENCES items(id), "
    "source_revision INTEGER NOT NULL, payload TEXT NOT NULL, source_sha256 TEXT NOT NULL, "
    "reviewer TEXT NOT NULL, UNIQUE(source_id, source_revision))",
    "CREATE TABLE user_documents (domain TEXT PRIMARY KEY, revision INTEGER NOT NULL, "
    "summary TEXT NOT NULL, value TEXT NOT NULL) WITHOUT ROWID",
    "CREATE TABLE changes (seq INTEGER PRIMARY KEY, entity TEXT NOT NULL, "
    "entity_id INTEGER NOT NULL, revision INTEGER NOT NULL, before_value TEXT, "
    "after_value TEXT NOT NULL, UNIQUE(entity, entity_id, revision))",
)


def _store_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _schema_rows(db):
    return tuple(db.execute("SELECT type,name,sql FROM sqlite_master "
                            "WHERE sql IS NOT NULL ORDER BY type,name"))


def legacy_v2_bytes(database: store.LearningStore) -> bytes:
    """Build the exact Q v2 schema and expand document audit rows in memory."""
    source = sqlite3.connect(":memory:")
    target = sqlite3.connect(":memory:")
    try:
        source.deserialize(database.to_bytes())
        target.execute("PRAGMA application_id=0x53505753")
        target.execute("PRAGMA user_version=2")
        for sql in _Q_SCHEMA:
            target.execute(sql)
        require(_schema_rows(source) == _schema_rows(target), "Q schema differs from current schema")
        histories = {}
        for domain, ident in (("knowledge", 1), ("video", 2)):
            previous = None
            for row in database.document_history(domain):
                full = _store_json({"domain": domain, "revision": row["revision"],
                                    "summary": row["summary"], "value": row["value"]})
                histories[ident, row["revision"]] = previous, full
                previous = full
        for table in ("metadata", "records", "store_info", "items", "samples", "user_documents", "changes"):
            for row in source.execute(f"SELECT * FROM {table}"):
                if table == "changes" and row[1] == "document":
                    seq, entity, ident, revision, _before, _after = row
                    before, after = histories[ident, revision]
                    row = (seq, entity, ident, revision, before, after)
                placeholders = ",".join("?" for _ in row)
                target.execute(f"INSERT INTO {table} VALUES ({placeholders})", row)
        target.commit()
        return target.serialize()
    finally:
        source.close()
        target.close()


def _check_sqlite_profile(data: bytes, version: int) -> None:
    """Check the declared format, Q schema, and actual v3 checkpoint/splice evidence."""
    require(data.startswith(b"SQLite format 3\0"), "invalid SQLite signature")
    db = sqlite3.connect(":memory:")
    reference = sqlite3.connect(":memory:")
    try:
        db.deserialize(data)
        require(db.execute("PRAGMA application_id").fetchone()[0] == 0x53505753
                and db.execute("PRAGMA user_version").fetchone()[0] == version,
                "database filename and version differ")
        for sql in _Q_SCHEMA:
            reference.execute(sql)
        require(_schema_rows(db) == _schema_rows(reference)
                and db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
                and not db.execute("PRAGMA foreign_key_check").fetchall(),
                "invalid SQLite schema or integrity")
        rows = db.execute("SELECT entity_id,revision,before_value,after_value FROM changes "
                          "WHERE entity='document' ORDER BY seq").fetchall()
        require(bool(rows), "document history is missing")
        if version == 2:
            previous = {}
            for ident, revision, before, after in rows:
                value = json.loads(after)
                require(type(value) is dict and set(value) == {"domain", "revision", "summary", "value"}
                        and value["revision"] == revision and before == previous.get(ident),
                        "invalid Q document history")
                previous[ident] = after
        else:
            checkpoints = set()
            splices = 0
            for ident, revision, before, after in rows:
                value = json.loads(after)
                require(before is None and type(value) is dict
                        and value.get("format") == "shadowplayer-document-splice/1",
                        "invalid compact document history")
                if "checkpoint" in value:
                    checkpoints.add((ident, revision))
                if "splice" in value:
                    splices += 1
            require((1, 1) in checkpoints and (1, 33) in checkpoints and splices >= 2,
                    "compact checkpoint or splice evidence is missing")
    except (sqlite3.Error, json.JSONDecodeError, UnicodeError, TypeError, RecursionError) as error:
        raise ExchangeError("invalid SQLite data") from error
    finally:
        db.close()
        reference.close()


def _check_database(data: bytes, version: int) -> None:
    _check_sqlite_profile(data, version)
    database = store.LearningStore.from_bytes(data, GAME)
    try:
        require(database.to_bytes() == data, "reading changed the database")
        _check_store(database)
        for domain, revisions in compact_documents().items():
            for number in (1, 2, len(revisions)):
                if version == 3:
                    require(canonical(database.read_document_revision(domain, number))
                            == canonical(revisions[number - 1]), "historical reload differs")
    finally:
        database.close()
    try:
        wrong = store.LearningStore.from_bytes(data, OTHER_GAME)
    except ValueError:
        pass
    else:
        wrong.close()
        raise ExchangeError("another game accepted the database")
    other = store.LearningStore.create(OTHER_GAME)
    try:
        require(other.read_document("knowledge") == (0, None)
                and other.read_document("video") == (0, None)
                and not other.samples(), "another game inherited manual data")
    finally:
        other.close()


def _receipt(host: dict, files: dict[str, bytes], *, input_receipt_sha256=None) -> dict:
    require(host["job"] in (LINUX_EXPORT, WINDOWS_EXCHANGE), "this job cannot produce a receipt")
    require((host["job"] == LINUX_EXPORT and input_receipt_sha256 is None)
            or (host["job"] == WINDOWS_EXCHANGE and type(input_receipt_sha256) is str
                and re.fullmatch(r"[0-9a-f]{64}", input_receipt_sha256) is not None),
            "invalid input receipt identity")
    return {
        "schema": SCHEMA,
        "database_versions": dict(DATABASE_VERSIONS),
        "producer": host,
        "input_receipt_sha256": input_receipt_sha256,
        "source": {"hash_algorithm": HASH_ALGORITHM, "files": source_hashes(),
                   "tree_sha256": verified_source_digest()},
        "artifacts": [{"name": name, "size_bytes": len(files[name]), "sha256": digest(files[name])}
                      for name in DATA_NAMES],
    }


def _validate_receipt(receipt, host: dict, *, original: bool = False) -> None:
    require(type(receipt) is dict and set(receipt) == {
        "schema", "database_versions", "producer", "source", "artifacts", "input_receipt_sha256"}
        and receipt["schema"] == SCHEMA, "invalid receipt schema")
    versions = receipt["database_versions"]
    require(type(versions) is dict and set(versions) == set(DATABASE_VERSIONS)
            and all(type(versions[name]) is int and versions[name] == version
                    for name, version in DATABASE_VERSIONS.items()), "invalid database versions")
    producer = receipt["producer"]
    require(type(producer) is dict and set(producer) == set(host), "invalid producer fields")
    require(host["job"] in (WINDOWS_EXCHANGE, LINUX_VERIFY)
            and (not original or host["job"] == LINUX_VERIFY), "invalid receipt consumer")
    expected_job = LINUX_EXPORT if original or host["job"] == WINDOWS_EXCHANGE else WINDOWS_EXCHANGE
    expected_system = "Linux" if expected_job == LINUX_EXPORT else "Windows"
    images = {"ubuntu24"} if expected_system == "Linux" else {"win25", "win25-vs2026"}
    require(producer["job"] == expected_job and producer["system"] == expected_system
            and type(producer["image"]) is str and producer["image"] in images, "unexpected peer job or image")
    parent = receipt["input_receipt_sha256"]
    require((expected_job == LINUX_EXPORT and parent is None)
            or (expected_job == WINDOWS_EXCHANGE and type(parent) is str
                and re.fullmatch(r"[0-9a-f]{64}", parent) is not None),
            "invalid input receipt identity")
    for key in ("architecture", "runner_environment", "implementation", "python",
                "repository", "run_id", "run_attempt", "commit"):
        require(type(producer[key]) is type(host[key]) and producer[key] == host[key],
                f"peer identity differs: {key}")
    require(receipt["source"] == {"hash_algorithm": HASH_ALGORITHM, "files": source_hashes(),
                                  "tree_sha256": verified_source_digest()},
            "source hashes differ")
    entries = receipt["artifacts"]
    require(type(entries) is list and len(entries) == len(DATA_NAMES), "invalid artifact count")
    for name, entry in zip(DATA_NAMES, entries):
        require(type(entry) is dict and set(entry) == {"name", "size_bytes", "sha256"}
                and entry["name"] == name and type(entry["size_bytes"]) is int
                and 0 < entry["size_bytes"] <= (MAX_FILE if name.endswith(".sqlite3") else MAX_JSON)
                and type(entry["sha256"]) is str
                and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]) is not None,
                "invalid artifact metadata")


def _runner_temp() -> Path:
    value = os.environ.get("RUNNER_TEMP", "")
    require(bool(value) and Path(value).is_absolute(), "an absolute runner temp is required")
    root = _local_path(Path(value))
    _plain_directory(root)
    return root


def _exchange_directory(directory: Path) -> Path:
    require(Path(directory).is_absolute(), "an absolute exchange directory is required")
    directory = _local_path(directory)
    require(directory.parent == _runner_temp(), "exchange must be a direct runner temp child")
    return directory


def _check_bundle(files: dict[str, bytes]) -> None:
    require(set(files) == set(DATA_NAMES), "invalid artifact names")
    for name, version in DATABASE_VERSIONS.items():
        _check_database(files[name], version)
    _check_documents(files)
    _roundtrip_review(files["review.spvideo"])


def _load(directory: Path, host: dict, *, original: bool = False) -> tuple[dict[str, bytes], bytes]:
    directory = _exchange_directory(directory)
    _plain_directory(directory)
    names = set(DATA_NAMES) | {RECEIPT}
    require({p.name for p in directory.iterdir()} == names,
            "artifact directory has missing or extra files")
    receipt_data = read_file(directory / RECEIPT, MAX_RECEIPT)
    receipt = parse_json(receipt_data, MAX_RECEIPT)
    _validate_receipt(receipt, host, original=original)
    files = {}
    for entry in receipt["artifacts"]:
        name = entry["name"]
        data = read_file(directory / name, MAX_FILE if name.endswith(".sqlite3") else MAX_JSON)
        require(len(data) == entry["size_bytes"] and digest(data) == entry["sha256"],
                f"artifact size or SHA-256 mismatch: {name}")
        files[name] = data
    _check_bundle(files)
    require({p.name for p in directory.iterdir()} == names, "artifact directory changed")
    for name, data in files.items():
        require(read_file(directory / name, MAX_FILE if name.endswith(".sqlite3") else MAX_JSON) == data,
                "verification changed an artifact")
    require(read_file(directory / RECEIPT, MAX_RECEIPT) == receipt_data,
            "verification changed the receipt")
    return files, receipt_data


def _write_bundle(directory: Path, host: dict, files: dict[str, bytes], *, input_receipt_sha256=None) -> None:
    directory = _exchange_directory(directory)
    require(not os.path.lexists(directory), "export requires a new directory")
    _check_bundle(files)
    receipt = canonical(_receipt(host, files, input_receipt_sha256=input_receipt_sha256))
    directory.mkdir(exist_ok=False)
    for name in DATA_NAMES:
        write_new(directory / name, files[name])
    write_new(directory / RECEIPT, receipt)


def _serialize_loaded(files: dict[str, bytes]) -> dict[str, bytes]:
    """Serialize the loaded domain objects, keeping both SQLite versions and histories."""
    result = {
        "manual.json": knowledge.GameKnowledge.from_json(files["manual.json"].decode("utf-8")).to_json().encode("utf-8"),
        "bindings.json": bindings.BindingLibrary.from_json(files["bindings.json"].decode("utf-8")).to_json().encode("utf-8"),
        "evidence.json": evidence.EvidenceBook.from_json(files["evidence.json"].decode("utf-8")).to_json().encode("utf-8"),
        "model.spvideo": VideoModel.from_bytes(files["model.spvideo"], trusted_reviews=True).to_bytes(),
    }
    result["review.spvideo"] = _roundtrip_review(files["review.spvideo"])
    for name, version in DATABASE_VERSIONS.items():
        data = files[name]
        _check_sqlite_profile(data, version)
        database = store.LearningStore.from_bytes(data, GAME)
        try:
            history = {domain: database.document_history(domain) for domain in ("knowledge", "video")}
            current = {domain: database.read_document(domain) for domain in history}
            serialized = database.to_bytes()
            require(serialized == data, "SQLite serialization changed the original version or bytes")
        finally:
            database.close()
        restored = store.LearningStore.from_bytes(serialized, GAME)
        try:
            require(restored.to_bytes() == data
                    and all(restored.document_history(domain) == history[domain]
                            and restored.read_document(domain) == current[domain] for domain in history),
                    "SQLite serialization changed document history")
        finally:
            restored.close()
        result[name] = serialized
    require(result == files, "domain serialization changed the input artifacts")
    return result


def export(directory: Path) -> None:
    host = host_identity()
    require(host["job"] == LINUX_EXPORT, "only Linux export may create the original")
    directory = _exchange_directory(directory)
    require(not os.path.lexists(directory), "export requires a new directory")
    database = build_store()
    try:
        files = document_fixtures()
        files["review.spvideo"] = _make_review()
        files["studio-v2.sqlite3"] = legacy_v2_bytes(database)
        files["studio-v3.sqlite3"] = database.to_bytes()
    finally:
        database.close()
    _write_bundle(directory, host, files)


def verify(directory: Path) -> None:
    host = host_identity()
    require(host["job"] == WINDOWS_EXCHANGE, "verify is the Windows input preflight")
    _load(directory, host)


def reexport(source: Path, directory: Path) -> None:
    host = host_identity()
    require(host["job"] == WINDOWS_EXCHANGE, "only Windows may reexport")
    source, directory = _exchange_directory(source), _exchange_directory(directory)
    require(source != directory and not os.path.lexists(directory), "reexport requires a new directory")
    files, receipt_data = _load(source, host)
    serialized = _serialize_loaded(files)
    require(_load(source, host) == (files, receipt_data), "input changed during reexport")
    _write_bundle(directory, host, serialized, input_receipt_sha256=digest(receipt_data))
    require(_load(source, host) == (files, receipt_data), "input changed during reexport")


def roundtrip(original: Path, returned: Path) -> None:
    host = host_identity()
    require(host["job"] == LINUX_VERIFY, "only Linux verification may check the roundtrip")
    original, returned = _exchange_directory(original), _exchange_directory(returned)
    require(original != returned, "roundtrip requires distinct directories")
    original_files, original_receipt = _load(original, host, original=True)
    returned_files, returned_receipt = _load(returned, host)
    require(parse_json(returned_receipt, MAX_RECEIPT)["input_receipt_sha256"] == digest(original_receipt),
            "Windows receipt does not bind the original Linux receipt")
    require(returned_files == original_files, "roundtrip artifacts differ from the Linux original")
    require(_load(original, host, original=True) == (original_files, original_receipt)
            and _load(returned, host) == (returned_files, returned_receipt),
            "roundtrip inputs changed during verification")


def main(argv: list[str] | None = None) -> int:
    arguments = list(sys.argv[1:] if argv is None else argv)
    operations = {"export": (export, 2), "verify": (verify, 2),
                  "reexport": (reexport, 3), "roundtrip": (roundtrip, 3)}
    if not arguments or arguments[0] not in operations or len(arguments) != operations[arguments[0]][1]:
        print("usage: verify_studio_exchange.py export <new-dir> | verify <linux-input> | "
              "reexport <linux-input> <new-windows-output> | roundtrip <original-linux-input> <windows-input>",
              file=sys.stderr)
        return 2
    try:
        operations[arguments[0]][0](*(Path(value) for value in arguments[1:]))
    except Exception as error:
        print(f"Studio exchange {arguments[0]} failed: {type(error).__name__}", file=sys.stderr)
        return 1
    print(f"Studio exchange {arguments[0]} complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
