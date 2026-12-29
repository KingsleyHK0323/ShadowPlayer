"""Hosted-only cold verification of a synthetic portable video model.

OpenAI-Codex_ColdBundleAN
"""

from __future__ import annotations

import copy
import hashlib
import os
from pathlib import Path
import platform
import re
import sys
import time


def _video(engine, game, action, value="", *, edits=None, payload=None):
    return engine.call("workspace_video", {
        "action": action, "value": value, "edits": edits or {},
        "payload": payload or {}, "language": "en-US", "game_id": game,
    })


def _no_grant(view, require):
    require(type(view) is dict and view.get("region_authorized") is False
            and view.get("can_delete_original") is False
            and view.get("can_analyze") is False, "cold_video_grant")


def _phase(engine, root, game, archive, digest, evidence_ids, expected, require, export=None):
    """Exercise the public engine protocol in one newly seeded root."""
    opened = engine.workspace("root_open", str(root))
    require(opened.get("root_index") == 0 and opened.get("workspace_path") == str(root),
            "cold_video_root")
    selected = engine.call("workspace_studio", {"action": "select", "value": game, "confirmed": False})
    require(selected.get("status") == "ready" and selected.get("game_id") == game, "cold_video_game")
    edits = {"transfer_path": str(archive)}
    preview = _video(engine, game, "reload", edits=edits)
    review = preview.get("confirmation")
    require(type(review) is dict and review.get("requires_trust_reviews") is True
            and review.get("trusted_sha256") == digest and type(review.get("token")) is str
            and re.fullmatch(r"[0-9a-f]{32}", review["token"]) is not None, "cold_video_review")
    loaded = _video(engine, game, "confirm-review", review["token"], edits=edits,
                    payload={"trusted_sha256": digest})
    require(loaded.get("status_code") == "saved" and "confirmation" not in loaded, "cold_video_reload")
    _no_grant(loaded, require)
    selected = _video(engine, game, "select-clip", "0")
    _no_grant(selected, require)
    clips = selected.get("clips")
    require(type(clips) is list and len(clips) == 1 and clips[0].get("path") == "", "cold_video_clip")
    for evidence_id in evidence_ids:
        result = _video(engine, game, "predict", payload={"evidence_id": evidence_id})
        require(result.get("prediction") == expected, "cold_video_prediction")
        _no_grant(result, require)
    if export is not None:
        result = _video(engine, game, "export", edits={"transfer_path": str(export)})
        require(result.get("status_code") == "saved" and result.get("status") == (
            "Portable export saved and read back. No verifiable source binding is available. "
            "Reload this file to review it. This export grants no deletion permission."), "cold_video_export")
        _no_grant(result, require)


def _seed_root(home, system, knowledge, game, name, data, journey):
    """Create a separate fixture with the same game identity and no video sources."""
    journey.owned_directory(home / "studio", system)
    repository = journey.media._repository(home, journey)
    initial = copy.deepcopy(knowledge)
    # The repository's restore API requires one outer restore step.
    initial["steps"] = [{"number": 1, "action": "restore", "section": 0, "subject": ""}]
    require = journey.qa.require
    require(repository.create_game_from_knowledge(name, game, initial) == game, "cold_video_seed")
    require(repository.read(game, "video") == (0, None), "cold_video_seed")
    archive = home / "studio" / "input.spvideo"
    require(0 < len(data) <= journey.media.MEDIA_LIMIT, "cold_video_archive")
    with archive.open("xb") as stream:
        stream.write(data)
    require(repository.read_import(str(archive)) == data, "cold_video_archive")
    return archive


def _verify_cold_video(bundle, home, environment, system, deadline, journey, evidence, engine_hash):
    qa, media = journey.qa, journey.media
    require = qa.require
    _, sha = journey.approved_target(evidence.executable, environment, system, platform.machine())
    temp = qa.regular_path(Path(environment["RUNNER_TEMP"]), directory=True)
    qa.regular_path(home, directory=True)
    qa.regular_path(bundle, directory=True)
    require(evidence.home == home and evidence.bundle == bundle and evidence.system == system
            and home.name == "home" and bundle == home.parent / "bundle"
            and home.parent.parent == temp and home.parent.name.startswith("shadowplayer-journey-"),
            "cold_video_scope")
    installed = qa.installation_files(evidence.executable, sha, system)
    engine = bundle / ("ShadowPlayerEngine.exe" if system == "win32" else "ShadowPlayerEngine")
    require(type(engine_hash) is tuple and len(engine_hash) == 2
            and journey.file_copy_or_hash(installed, deadline) == engine_hash
            and journey.file_copy_or_hash(engine, deadline) == engine_hash, "cold_video_engine")
    original = media._repository(home, journey)
    source = str(Path(__file__).absolute().parents[3] / "src" / "python")
    qa.regular_path(Path(source), directory=True)
    sys.path.insert(0, source)
    try:
        from shadowplayer_worker.app import native_video as video
        from shadowplayer_worker.workspace.game_knowledge import GameKnowledge
        media._verify_knowledge(original, evidence, journey, GameKnowledge)
        _, knowledge = original.read(evidence.game_id, "knowledge")
        _, state = original.read(evidence.game_id, "video")
        data = original.read_import(str(home / "studio" / "journey.spvideo"))
        media._check_export(data, state, evidence, journey, video)
        outer = video._fields(video._json(data), "body sha256")
        body = video._fields(outer["body"], "format game_id state model_sha256")
    finally:
        sys.path.pop(0)
    ids = tuple(feature["evidence_id"] for feature in state["features"])
    require(len(ids) == len(set(ids)) == 2 and all(type(i) is str and re.fullmatch(r"[0-9a-f]{32}", i)
                                                   for i in ids), "cold_video_evidence")
    expected = {"status": "predicted", "label": [None, evidence.object_id, None], "support": 2}
    first_home = home.parent / "cold-home"
    second_home = home.parent / "cold-reload-home"
    for path in (first_home, second_home):
        require(not os.path.lexists(path), "cold_video_scope")
    for current_home, export_phase in ((first_home, True), (second_home, False)):
        journey.within_budget(deadline)
        child_env = journey.child_environment(environment, current_home, system)
        child_env = journey.studio_environment(child_env, system)
        incoming = data if export_phase else exported
        archive = _seed_root(current_home, system, knowledge, evidence.game_id, media.GAME_NAME, incoming, journey)
        incoming_hash = hashlib.sha256(incoming).hexdigest()
        destination = current_home / "studio" / "reexport.spvideo" if export_phase else None
        if destination is not None:
            require(not os.path.lexists(destination), "cold_video_archive")
        with qa.Engine(engine, child_env, system) as session:
            session.child.deadline = min(deadline, time.monotonic() + qa.TIMEOUT)
            _phase(session, current_home / "studio", evidence.game_id, archive, incoming_hash,
                   ids, expected, require, destination)
            session.close()
        if export_phase:
            repository = media._repository(current_home, journey)
            exported = repository.read_import(str(destination))
            require(0 < len(exported) <= media.MEDIA_LIMIT, "cold_video_archive")
            sys.path.insert(0, source)
            try:
                new = video._fields(video._json(exported), "body sha256")
                new_body = video._fields(new["body"], "format game_id state model_sha256")
                require(new["sha256"] == video._digest(new_body)
                        and new_body["format"] == "shadowplayer-video-v1"
                        and new_body["game_id"] == evidence.game_id
                        and new_body["model_sha256"] == body["model_sha256"], "cold_video_archive")
                portable = video._state(new_body["state"])
                require(all(c["path"] == "" and c["area"] is None for c in portable["clips"]),
                        "cold_video_archive")
            finally:
                sys.path.pop(0)
    require(journey.file_copy_or_hash(engine, deadline) == engine_hash
            and journey.file_copy_or_hash(installed, deadline) == engine_hash, "cold_video_engine")
    journey.within_budget(deadline)


def verify_cold_video(*, bundle, home, environment, system, deadline, journey, evidence, engine_hash):
    """Verify two packaged engine sessions under the existing hosted journey deadline.

    Call only after the video probe has exited and verify_media has succeeded.
    engine_hash is the (size, SHA256) receipt from the existing bundle copy.
    No process is started on preflight failure. No original media is copied.
    """
    try:
        _verify_cold_video(bundle, home, environment, system, deadline, journey, evidence, engine_hash)
    except journey.qa.Failure:
        raise
    except Exception:
        raise journey.qa.Failure("cold_video_failure") from None
