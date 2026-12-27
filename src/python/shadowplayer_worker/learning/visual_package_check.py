"""In-memory visual bundle probe for explicit package checks. OpenAI-Codex_SourceCode03."""

from contextlib import closing
from hashlib import sha256
from io import BytesIO
import json
from zipfile import ZipFile

from shadowplayer_worker.learning.learning_package import (
    LearningBundle, load_learning_project_bytes, prepare_learning_bundle_preview,
)
from shadowplayer_worker.teaching.visual_teaching import (
    MODEL_ALGORITHM, VisualExample, VisualTeachingModel, extract_masked_region_feature,
)


_FRAME_SIZE = (48, 32)
_ANCHOR = (0.25, 0.25, 0.75, 0.75)
_ACTION_SOURCES = ("keyboard", "mouse", "controller")
_FIXTURES = (
    (1, "Cross", ((6, 14, 41, 17), (22, 4, 25, 27)), (-1.0, 0.25, 0.0)),
    (2, "Twin bars", ((8, 4, 13, 27), (34, 4, 39, 27)), (1.0, -0.75, 0.5)),
)
_ROW_COUNT = 12
_ENTRY_NAMES = ("manifest.json", "samples.json")
_MAX_PROBE_BYTES = 64 * 1024


def _fixture_feature(rectangles):
    from PIL import Image, ImageDraw

    with closing(Image.new("RGB", _FRAME_SIZE, (16, 16, 16))) as image:
        draw = ImageDraw.Draw(image)
        for rectangle in rectangles:
            draw.rectangle(rectangle, fill=(240, 240, 240))
        return extract_masked_region_feature(
            image, mask_applied=True, max_dimension=max(_FRAME_SIZE),
            max_pixels=_FRAME_SIZE[0] * _FRAME_SIZE[1],
        )


def _confirmed_examples():
    rows = []
    for label_id, name, rectangles, actions in _FIXTURES:
        feature = _fixture_feature(rectangles)
        for source, action in zip(_ACTION_SOURCES, actions, strict=True):
            segment_id = len(rows) // 2 + 1
            for time_ms in (0, 50):
                rows.append(VisualExample(
                    example_id=len(rows) + 1, feature=feature, label_id=label_id,
                    confirmed_label=name, relative_time_ms=time_ms, segment_id=segment_id,
                    action=action, normalized_region=_ANCHOR, input_source=source,
                ))
    return tuple(rows)


def _preview_matches_archive(preview):
    data = preview.data
    if (type(data) is not bytes or not 0 < len(data) <= _MAX_PROBE_BYTES
            or preview.size_bytes != len(data) or preview.sha256 != sha256(data).hexdigest()
            or tuple(entry.name for entry in preview.entries) != _ENTRY_NAMES):
        return False

    with BytesIO(data) as stream, ZipFile(stream) as archive:
        entries = archive.infolist()
        if tuple(info.filename for info in entries) != _ENTRY_NAMES:
            return False
        for info, entry in zip(entries, preview.entries, strict=True):
            if not 0 < info.file_size == entry.size_bytes <= _MAX_PROBE_BYTES:
                return False
            content = archive.read(info)
            if (len(content) != entry.size_bytes or sha256(content).hexdigest() != entry.sha256
                    or content.decode("ascii") != entry.content_preview):
                return False

    manifest = preview.manifest
    return (
        manifest == json.loads(preview.entries[0].content_preview)
        and type(manifest.get("version")) is int and manifest["version"] == 6
        and manifest.get("counts") == {"play_style": 0, "temporal": 0, "visual": _ROW_COUNT}
        and manifest.get("file_sha256") == {"samples.json": preview.entries[1].sha256}
    )


def _is_visual_only_v6(bundle):
    return (
        type(bundle) is LearningBundle
        and type(bundle.provenance.package_version) is int and bundle.provenance.package_version == 6
        and bundle.provenance.source_category == "unknown"
        and bundle.provenance.consent_scope == "this_local_export_only"
        and bundle.provenance.algorithms == (MODEL_ALGORITHM,)
        and bundle.review_provenance is None and bundle.review_base_version is None
        and bundle.play_style is None and bundle.temporal_policy is None
        and bundle.sample_sources == () and bundle.temporal_indices == ()
    )


def visual_bundle_ready() -> bool:
    """Check v6 serialization, restoration, and all six source-specific predictions."""
    try:
        expected = _confirmed_examples()
        preview = prepare_learning_bundle_preview(
            None, source_category="unknown", consent_scope="this_local_export_only",
            sample_sources=(), visual_examples=expected,
        )
        if not _preview_matches_archive(preview):
            return False
        bundle = load_learning_project_bytes(preview.data)
        if not _is_visual_only_v6(bundle):
            return False
        restored = bundle.visual_examples
        if len(restored) != _ROW_COUNT or restored != expected:
            return False
        if any(row is original or type(row.action) is not float
               for row, original in zip(restored, expected, strict=True)):
            return False

        model = VisualTeachingModel.fit(restored)
        for label_id, name, rectangles, actions in _FIXTURES:
            # Extract a new observation independently of the serialized feature rows.
            feature = _fixture_feature(rectangles)
            for source, action in zip(_ACTION_SOURCES, actions, strict=True):
                model.reset()
                result = model.observe(0, feature, action_source=source)
                if (result.status != "supported" or result.label_id != label_id
                        or result.confirmed_label != name or result.normalized_region_anchor != _ANCHOR
                        or result.support_count != 6 or result.action_support_count != 2
                        or result.action_source != source or result.action_reason != "supported"
                        or type(result.action) is not float or result.action != action
                        or result.combined_action is not None):
                    return False
        return True
    except Exception:
        return False
