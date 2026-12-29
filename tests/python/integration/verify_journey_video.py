"""Verify the hosted journey's fixed synthetic video and persisted evidence.

OpenAI-Codex_journey_fixture_u
OpenAI-Codex_EvidenceJourneyW
OpenAI-Codex_MomentJourneyX
OpenAI-Codex_JourneyVideoAG
OpenAI-Codex_JourneyExportAL
"""

from __future__ import annotations

from dataclasses import dataclass
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time

MEDIA_LIMIT = 1024 * 1024
PROBE_LIMIT = 16384
RECT = [0, 0, 64, 48]
MASKS = [[0, 0, 8, 8]]
GAME_NAME = "Journey synthetic game"
ALTERNATE_NAME = "Journey corrected entry"


@dataclass(frozen=True)
class MediaEvidence:
    home: Path
    bundle: Path
    executable: Path
    system: str
    game_id: str
    knowledge_revision: int
    knowledge_digest: str
    source: tuple
    installed_tools: tuple
    copied_tools: tuple
    object_id: str


def _digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=True, allow_nan=False).encode("ascii")
    return hashlib.sha256(data).hexdigest()


def _snapshot(path, deadline, journey):
    """Bind both the ordinary file identity and its bounded content hash."""
    journey.qa.regular_path(path)
    before = path.lstat()

    def stamp(info):
        return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
                info.st_nlink, stat.S_IFMT(info.st_mode),
                getattr(info, "st_file_attributes", 0) & 0x400)

    size, digest = journey.file_copy_or_hash(path, deadline)
    journey.qa.regular_path(path)
    journey.qa.require(stamp(before) == stamp(path.lstat()), "media_changed")
    return stamp(before), size, digest


def _video_tools_module(env, journey):
    root = Path(__file__).absolute().parents[3]
    journey.qa.require(Path(env.get("GITHUB_WORKSPACE", "")) == root, "media_helper_path")
    journey.qa.regular_path(root, directory=True)
    path = journey.qa.regular_path(root / "packaging" / "shared" / "video_tools.py")
    journey.qa.require(0 < path.lstat().st_size <= 1024 * 1024, "media_helper_path")
    spec = importlib.util.spec_from_file_location("shadowplayer_journey_video_tools", path)
    journey.qa.require(spec is not None and spec.loader is not None, "media_helper_path")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _expected_tools(env, journey):
    expected = {"ffmpeg": env.get("SHADOWPLAYER_FFMPEG_SHA256"),
                "ffprobe": env.get("SHADOWPLAYER_FFPROBE_SHA256")}
    journey.qa.require(all(type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value)
                           for value in expected.values()), "media_expected_hash")
    return expected


def _synthetic_frames():
    """Return exactly two built-in 64x48 YUV420P frames, with no external input."""
    frames = []
    for band in (96, 108):
        y = bytes(200 if x < 8 and row < 8 else band if 16 <= row < 32 else 16
                  for row in range(48) for x in range(64))
        frames.append(y + bytes([128]) * (32 * 24 * 2))
    return b"".join(frames)


def _run(argv, child_env, deadline, journey, *, incoming=None, synthetic=False):
    """Run a fixed argument vector with the remaining journey budget."""
    remaining = min(60.0, deadline - time.monotonic())
    journey.qa.require(remaining > 0, "journey_timeout")
    try:
        journey.qa.require(type(synthetic) is bool and not (synthetic and incoming is not None),
                           "media_process")
        input_options = ({"input": _synthetic_frames()} if synthetic else
                         {"stdin": incoming if incoming is not None else subprocess.DEVNULL})
        result = subprocess.run(argv, **input_options, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=child_env, shell=False, timeout=remaining, check=False)
    except (OSError, subprocess.SubprocessError):
        raise journey.qa.Failure("media_process") from None
    journey.qa.require(result.returncode == 0 and not result.stderr
                       and len(result.stdout) <= PROBE_LIMIT, "media_process")
    return result.stdout


def _probe_report(data, journey):
    journey.qa.require(type(data) is bytes and 0 < len(data) <= PROBE_LIMIT, "media_probe")
    report = journey.qa.decode(data)
    journey.qa.require(type(report) is dict and {"streams", "frames"} <= report.keys()
                       <= {"streams", "frames", "programs", "stream_groups"}, "media_probe")
    journey.qa.require(all(report[k] == [] for k in ("programs", "stream_groups") if k in report),
                       "media_probe")
    streams, frames = report["streams"], report["frames"]
    journey.qa.require(type(streams) is list and len(streams) == 1 and type(streams[0]) is dict,
                       "media_probe")
    stream = streams[0]
    journey.qa.require(set(stream) == {"codec_name", "width", "height", "nb_read_frames"}
                       and stream["codec_name"] == "mpeg4"
                       and type(stream["width"]) is int and stream["width"] == 64
                       and type(stream["height"]) is int and stream["height"] == 48
                       and stream["nb_read_frames"] == "2", "media_probe")
    journey.qa.require(type(frames) is list and len(frames) == 2
                       and all(type(frame) is dict and set(frame) == {"pts_time"} for frame in frames)
                       and [frame["pts_time"] for frame in frames] == ["0.000000", "0.500000"],
                       "media_probe")


def _repository(home, journey):
    """Open only the synthetic Studio root already verified by the journey."""
    root = journey.qa.regular_path(home / "studio", directory=True)
    source = Path(__file__).absolute().parents[3] / "src" / "python"
    journey.qa.regular_path(source, directory=True)
    sys.path.insert(0, str(source))
    try:
        from shadowplayer_worker.workspace.studio_repository import StudioRepository
        return StudioRepository(root, registered_roots=(root,))
    finally:
        sys.path.pop(0)


def _baseline(home, journey):
    repository = _repository(home, journey)
    games = repository.games()
    journey.qa.require(type(games) is list and len(games) == 1
                       and set(games[0]) == {"id", "name"} and games[0]["name"] == GAME_NAME
                       and type(games[0]["id"]) is str
                       and re.fullmatch(r"[0-9a-f]{32}", games[0]["id"]), "media_game")
    game = games[0]["id"]
    revision, knowledge = repository.read(game, "knowledge")
    journey.qa.require(type(revision) is int and revision == 2 and type(knowledge) is dict
                       and repository.read(game, "video") == (0, None), "media_baseline")
    source = Path(__file__).absolute().parents[3] / "src" / "python"
    sys.path.insert(0, str(source))
    try:
        from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
        object_id = _knowledge_object_id(knowledge, game, journey, GameKnowledge)
    finally:
        sys.path.pop(0)
    return game, revision, _digest(knowledge), object_id


def _knowledge_object_id(knowledge, game, journey, knowledge_type):
    """Bind the manual label to the exact persisted Studio record."""
    require = journey.qa.require
    require(type(knowledge) is dict
            and set(knowledge) == {"schema", "game_id", "manual", "catalogue", "bindings", "steps"}
            and knowledge["schema"] == "shadowplayer-knowledge-domain/1"
            and knowledge["game_id"] == game, "media_baseline")
    manual = knowledge_type.from_dict(knowledge["manual"])
    rows = manual.search(include_deleted=True)
    require(manual.game_id == game and len(rows) == 1
            and rows[0].values == {"name": "Journey manual entry"}
            and type(rows[0].version) is int and rows[0].version == 1 and rows[0].deleted is False
            and type(rows[0].id) is str and re.fullmatch(r"[0-9a-f]{32}", rows[0].id), "media_baseline")
    return rows[0].id


def prepare_media(executable, bundle, home, child_env, env, system, deadline, journey):
    """Prepare the fixed two-frame fixture for the subsequent hosted UI hook."""
    qa = journey.qa
    qa.require(system in ("win32", "linux") and env.get("GITHUB_ACTIONS") == "true"
               and env.get("RUNNER_ENVIRONMENT") == "github-hosted"
               and env.get("RUNNER_OS") == ("Windows" if system == "win32" else "Linux")
               and env.get("GITHUB_REPOSITORY") == qa.REPOSITORY, "untrusted_runner")
    temp = qa.regular_path(Path(env.get("RUNNER_TEMP", "")), directory=True)
    qa.regular_path(executable)
    qa.regular_path(bundle, directory=True)
    qa.regular_path(home, directory=True)
    qa.require(home.parent == bundle.parent and home.name == "home" and bundle.name == "bundle"
               and home.is_relative_to(temp) and executable.is_absolute(), "media_path")
    game, revision, knowledge_digest, object_id = _baseline(home, journey)
    expected = _expected_tools(env, journey)
    try:
        actual = _video_tools_module(env, journey).verify_video_tools(
            executable.parent, platform=system, expected=expected)
    except (OSError, ValueError, TypeError, AttributeError, ImportError):
        raise qa.Failure("installed_video_tools") from None
    qa.require(actual == expected, "installed_video_tools")
    suffix = ".exe" if system == "win32" else ""
    names = ("ffmpeg" + suffix, "ffprobe" + suffix)
    installed = tuple(_snapshot(executable.parent / "VideoTools" / n, deadline, journey) for n in names)
    qa.require(tuple(item[2] for item in installed) == (expected["ffmpeg"], expected["ffprobe"]),
               "installed_video_tools")
    target = bundle / "VideoTools"
    qa.require(not os.path.lexists(target), "media_path")
    target.mkdir()
    qa.regular_path(target, directory=True)
    for name, original in zip(names, installed):
        size, digest = journey.file_copy_or_hash(executable.parent / "VideoTools" / name, deadline, target / name)
        qa.require((size, digest) == original[1:], "media_copy")
    copied = tuple(_snapshot(target / n, deadline, journey) for n in names)
    qa.require(tuple(v[1:] for v in copied) == tuple(v[1:] for v in installed), "media_copy")
    qa.require(tuple(_snapshot(executable.parent / "VideoTools" / n, deadline, journey) for n in names)
               == installed, "media_changed")
    fixture = home / "synthetic.mp4"
    qa.require(not os.path.lexists(fixture), "media_exists")
    # A horizontal band makes horizontal shifts ambiguous while retaining a real change.
    _run([str(target / names[0]), "-nostdin", "-n", "-v", "error", "-f", "rawvideo",
          "-pixel_format", "yuv420p", "-video_size", "64x48", "-framerate", "2", "-i", "pipe:0",
          "-frames:v", "2", "-c:v", "mpeg4", "-g", "1", "-bf", "0", "-pix_fmt", "yuv420p",
          "-threads", "1", "-f", "mp4", str(fixture)], child_env, deadline, journey, synthetic=True)
    source = _snapshot(fixture, deadline, journey)
    qa.require(0 < source[1] <= MEDIA_LIMIT, "media_size")
    before = fixture.lstat()
    with fixture.open("rb") as incoming:
        opened = os.fstat(incoming.fileno())
        qa.require((opened.st_dev, opened.st_ino, opened.st_size) ==
                   (before.st_dev, before.st_ino, before.st_size), "media_changed")
        report = _run([str(target / names[1]), "-v", "error", "-protocol_whitelist", "fd",
                       "-f", "mov", "-select_streams", "v:0", "-count_frames", "-show_entries",
                       "stream=codec_name,width,height,nb_read_frames:frame=pts_time",
                       "-of", "json", "-i", "fd:"], child_env, deadline, journey, incoming=incoming)
    _probe_report(report, journey)
    qa.require(_snapshot(fixture, deadline, journey) == source, "media_changed")
    evidence = MediaEvidence(home, bundle, executable, system, game, revision, knowledge_digest,
                             source, installed, copied, object_id)
    _unchanged_files(evidence, deadline, journey)
    return evidence


def _unchanged_files(evidence, deadline, journey):
    suffix = ".exe" if evidence.system == "win32" else ""
    names = ("ffmpeg" + suffix, "ffprobe" + suffix)
    journey.qa.require(_snapshot(evidence.home / "synthetic.mp4", deadline, journey) == evidence.source
                       and tuple(_snapshot(evidence.executable.parent / "VideoTools" / n, deadline, journey)
                                 for n in names) == evidence.installed_tools
                       and tuple(_snapshot(evidence.bundle / "VideoTools" / n, deadline, journey)
                                 for n in names) == evidence.copied_tools, "media_changed")


def _check_video(state, evidence, journey, alternate_id):
    """Check the exact source, authorization, masks and two analyzed frames."""
    require = journey.qa.require
    require(type(state) is dict and set(state) == {
        "version", "clips", "book", "features", "configurations", "sync"}
        and type(state["version"]) is int and state["version"] == 1
        and type(state["clips"]) is list and len(state["clips"]) == 1, "media_video")
    clip = state["clips"][0]
    require(type(clip) is dict and set(clip) == {"id", "sha256", "path", "start", "end", "masks", "area"}
            and clip["sha256"] == evidence.source[2]
            and clip["path"] == str(evidence.home / "synthetic.mp4")
            and type(clip["start"]) is int and clip["start"] == 0
            and type(clip["end"]) is int and clip["end"] == 1000
            and journey.studio_same_json(clip["masks"], MASKS), "media_video")
    require(type(clip["area"]) is dict and set(clip["area"]) == {"scope_id", "authorization_id", "rect"}
            and journey.studio_same_json(clip["area"]["rect"], RECT), "media_scope")
    area = clip["area"]
    book = state["book"]
    require(type(book) is dict and type(book.get("scopes")) is list and len(book["scopes"]) == 1,
            "media_scope")
    scope = book["scopes"][0]
    require(type(scope) is dict and scope.get("id") == area["scope_id"]
            and scope.get("authorization_id") == area["authorization_id"]
            and scope.get("clip_id") == clip["id"]
            and type(scope.get("start_ms")) is int and scope["start_ms"] == 0
            and type(scope.get("end_ms")) is int and scope["end_ms"] == 1000
            and journey.studio_same_json(scope.get("rect"), RECT), "media_scope")
    features = state["features"]
    require(type(features) is list and len(features) == 2, "media_frames")
    # Bind each evidence ID to its exact frame, independently of list order.
    by_evidence, by_time = {}, {}
    for feature in features:
        require(type(feature) is dict and set(feature) == {"evidence_id", "clip_id", "clip_sha256",
                                                          "scope_id", "masks", "frame"}
                and feature["clip_id"] == clip["id"] and feature["clip_sha256"] == evidence.source[2]
                and feature["scope_id"] == area["scope_id"]
                and journey.studio_same_json(feature["masks"], MASKS)
                and type(feature["evidence_id"]) is str
                and re.fullmatch(r"[0-9a-f]{32}", feature["evidence_id"])
                and feature["evidence_id"] not in by_evidence
                and type(feature["frame"]) is dict
                and type(feature["frame"].get("at_ms")) is int
                and feature["frame"]["at_ms"] in (0, 500)
                and feature["frame"]["at_ms"] not in by_time, "media_frames")
        by_evidence[feature["evidence_id"]] = feature["frame"]["at_ms"]
        by_time[feature["frame"]["at_ms"]] = feature["frame"]
    require(set(by_time) == {0, 500} and type(book.get("evidence")) is list
            and len(book["evidence"]) == 2, "media_frames")
    seen = set()
    for row in book["evidence"]:
        require(type(row) is dict and set(row) == {"id", "scope_id", "start_ms", "end_ms", "observations"}
                and type(row["id"]) is str and row["id"] in by_evidence and row["id"] not in seen
                and row["scope_id"] == area["scope_id"] and type(row["start_ms"]) is int
                and row["start_ms"] == max(0, by_evidence[row["id"]] - 1000) and type(row["end_ms"]) is int
                and row["end_ms"] == min(1000, by_evidence[row["id"]] + 1001)
                and journey.studio_same_json(row["observations"], []), "media_frames")
        seen.add(row["id"])
    require(seen == set(by_evidence), "media_frames")
    # The first 8x6 grid cell lies wholly inside the 8x8 source mask.
    # Recompute the feature change from the recorded masked luminance grids.
    first, second = by_time[0], by_time[500]
    for frame in (first, second):
        luma = frame.get("luma")
        require(type(luma) is list and len(luma) == 64
                and all(type(value) is int and 0 <= value <= 255 for value in luma)
                and luma[0] == 0 and any(luma[1:]), "media_luma")
    require(type(first.get("change_milli")) is int and first["change_milli"] == 0
            and first.get("dx") is None and first.get("dy") is None, "media_change")
    difference = sum(abs(a - b) for a, b in zip(first["luma"], second["luma"]))
    require(difference > 0 and type(second.get("change_milli")) is int
            and second["change_milli"] == difference * 1000 // (64 * 255)
            and second.get("dx") is None and second.get("dy") is None
            and "dx" in second and "dy" in second, "media_change")
    # Verify the original annotations and every subsequent explicit review.
    proposals, reviews = book.get("proposals"), book.get("reviews")
    require(type(proposals) is list and type(reviews) is list
            and len(proposals) == 2 and len(reviews) == 8
            and type(alternate_id) is str and re.fullmatch(r"[0-9a-f]{32}", alternate_id)
            and alternate_id != evidence.object_id
            and journey.studio_same_json(state["configurations"], [])
            and journey.studio_same_json(state["sync"], []), "media_reviews")
    by_time_proposal, seen_evidence = {}, set()
    for proposal in proposals:
        require(type(proposal) is dict and set(proposal) == {"id", "evidence_id", "model_id", "link"}
                and type(proposal["id"]) is str and re.fullmatch(r"[0-9a-f]{32}", proposal["id"])
                and proposal["id"] not in by_time_proposal.values() and proposal["model_id"] == "manual"
                and type(proposal["evidence_id"]) is str and proposal["evidence_id"] in by_evidence
                and proposal["evidence_id"] not in seen_evidence, "media_reviews")
        at = by_evidence[proposal["evidence_id"]]
        require(journey.studio_same_json(proposal["link"], {
            "binding_id": None, "object_id": evidence.object_id, "input_ms": at, "card_id": None
        }), "media_reviews")
        by_time_proposal[at] = proposal["id"]
        seen_evidence.add(proposal["evidence_id"])
    require(seen_evidence == set(by_evidence) and set(by_time_proposal) == {0, 500}, "media_reviews")
    corrected = {"binding_id": None, "object_id": alternate_id, "input_ms": 80, "card_id": None}
    # A later confirmation must retain the explicit correction. Rejection must
    # not restore the original suggestion or turn it into a training truth.
    expected = [(0, "confirm", None), (500, "confirm", None),
                (0, "correct", corrected), (0, "correct", corrected),
                (0, "reject", None), (500, "confirm", None),
                (0, "correct", {"binding_id": None, "object_id": evidence.object_id, "input_ms": 0, "card_id": None}),
                (0, "confirm", None)]
    by_sequence = {}
    for review in reviews:
        require(type(review) is dict and type(review.get("sequence")) is int
                and 1 <= review["sequence"] <= len(expected)
                and review["sequence"] not in by_sequence, "media_reviews")
        by_sequence[review["sequence"]] = review
    for sequence, (at, decision, replacement) in enumerate(expected, 1):
        require(journey.studio_same_json(by_sequence[sequence], {
            "sequence": sequence, "proposal_id": by_time_proposal[at], "reviewer_id": "local_user",
            "reviewed_at_ms": 80 if sequence in (3, 4, 5) else at,
            "decision": decision, "replacement": replacement,
        }), "media_reviews")


def _verify_knowledge(repository, evidence, journey, knowledge_type):
    """Allow exactly the one explicitly created correction label."""
    require = journey.qa.require
    revision, current = repository.read(evidence.game_id, "knowledge")
    history = repository.history(evidence.game_id, "knowledge")
    require(type(revision) is int and revision == evidence.knowledge_revision + 1
            and type(history) is list and len(history) == revision
            and all(type(row) is dict and type(row.get("revision")) is int
                    and row["revision"] == i for i, row in enumerate(history, 1))
            and journey.studio_same_json(history[-1]["value"], current), "media_knowledge")
    original = history[evidence.knowledge_revision - 1]["value"]
    require(_digest(original) == evidence.knowledge_digest
            and _knowledge_object_id(original, evidence.game_id, journey, knowledge_type) == evidence.object_id,
            "media_knowledge")
    require(type(current) is dict and type(current.get("manual")) is dict, "media_knowledge")
    rows = knowledge_type.from_dict(current["manual"]).search(include_deleted=True)
    require(len(rows) == 2, "media_knowledge")
    candidates = [row for row in rows if row.id != evidence.object_id]
    require(len(candidates) == 1 and type(candidates[0].id) is str
            and re.fullmatch(r"[0-9a-f]{32}", candidates[0].id)
            and candidates[0].values == {"name": ALTERNATE_NAME}
            and type(candidates[0].version) is int and candidates[0].version == 1
            and candidates[0].deleted is False, "media_knowledge")
    alternate_id = candidates[0].id
    expected = copy.deepcopy(original)
    manual = knowledge_type.from_dict(expected["manual"])
    require(manual.create_record(alternate_id, {"name": ALTERNATE_NAME}, confirmed=True), "media_knowledge")
    expected["manual"] = manual.to_dict()
    expected["steps"].append({"number": len(expected["steps"]) + 1, "action": "save",
                              "section": 0, "subject": alternate_id})
    require(journey.studio_same_json(current, expected), "media_knowledge")
    return alternate_id


def _check_export(data, state, evidence, journey, video):
    require = journey.qa.require
    # Independently reload the exact portable export and rebuild its numeric model.
    require(type(data) is bytes and 0 < len(data) <= MEDIA_LIMIT, "media_export")
    outer = video._fields(video._json(data), "body sha256")
    body = video._fields(outer["body"], "format game_id state model_sha256")
    require(outer["sha256"] == video._digest(body)
            and body["format"] == "shadowplayer-video-v1" and body["game_id"] == evidence.game_id
            and journey.studio_same_json(body["state"], video._portable(state)), "media_export")
    portable = video._state(body["state"])
    require(all(c["path"] == "" and c["area"] is None for c in portable["clips"]), "media_export")
    book, features, model = video._model(portable)
    encoded = model.to_bytes()
    require(body["model_sha256"] == hashlib.sha256(encoded).hexdigest(), "media_export")
    # Rebuild independently and require both restored, explicitly reviewed supports.
    reloaded = type(model).from_bytes(encoded, trusted_reviews=True)
    require(reloaded.to_bytes() == encoded, "media_export")
    truths = book.confirmed_truths()
    by_id = {feature.evidence_id: feature for feature in features}
    require(len(truths) == len(by_id) == 2
            and {truth.evidence_id for truth in truths} == set(by_id)
            and {truth.link.input_ms for truth in truths} == {0, 500}
            and all((truth.link.binding_id, truth.link.object_id, truth.link.card_id)
                    == (None, evidence.object_id, None) for truth in truths), "media_export")
    for feature in features:
        scope = book.get_scope(feature.scope_id)
        require(scope is not None, "media_export")
        prediction = reloaded.predict(feature.frame, scope, feature.masks)
        require(prediction.status == "predicted" and prediction.label == (None, evidence.object_id, None)
                and prediction.support == 2, "media_export")


def verify_media(home, evidence, deadline, journey):
    """Reopen the same synthetic game after the hosted video hook."""
    qa = journey.qa
    qa.require(home == evidence.home, "media_path")
    _unchanged_files(evidence, deadline, journey)
    repository = _repository(home, journey)
    qa.require(repository.games() == [{"id": evidence.game_id, "name": GAME_NAME}], "media_game")
    video_revision, state = repository.read(evidence.game_id, "video")
    qa.require(type(video_revision) is int and video_revision > 0, "media_video")
    # Reuse the application's strict decoder for feature and reference validation.
    source = Path(__file__).absolute().parents[3] / "src" / "python"
    sys.path.insert(0, str(source))
    try:
        from shadowplayer_worker.app import native_video as video
        from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
        alternate_id = _verify_knowledge(repository, evidence, journey, GameKnowledge)
        video._state(state)
    finally:
        sys.path.pop(0)
    _check_video(state, evidence, journey, alternate_id)
    # Read only the explicitly created exchange file in the isolated workspace.
    _check_export(repository.read_import(str(home / "studio" / "journey.spvideo")),
                  state, evidence, journey, video)
    history = repository.history(evidence.game_id, "video")
    qa.require(type(history) is list and len(history) == video_revision
               and history[-1]["revision"] == video_revision
               and journey.studio_same_json(history[-1]["value"], state), "media_history")
    _unchanged_files(evidence, deadline, journey)
    journey.within_budget(deadline)
    return video_revision
