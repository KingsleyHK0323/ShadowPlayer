"""Local, data-only visual teaching operations. OpenAI-Codex_VisualNumbers, OpenAI-Codex_VisualKeyData."""

import json

from shadowplayer_worker.teaching.visual_teaching import (
    VisualExample,
    VisualFeature,
    VisualTeachingModel,
    visual_examples_to_dict,
    visual_regions_match,
)
from shadowplayer_worker.teaching.visual_teaching_session import validate_confirmed_label

MAX_ROWS = 128
MAX_JSON_BYTES = 768 * 1024


class VisualError(ValueError):
    """A bounded error code without paths, labels, or feature values."""

    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _require(condition, code="bad_params"):
    if not condition:
        raise VisualError(code)


def _keys(params, *keys):
    _require(type(params) is dict and set(params) == set(keys))
    _require(params["confirmed"] is True)


def _rows(values):
    _require(type(values) is list and len(values) <= MAX_ROWS)
    # Check both JSON encodings used by the existing visual dataset serializer.
    for ascii_only in (False, True):
        encoded = json.dumps(values, ensure_ascii=ascii_only, allow_nan=False,
                             separators=(",", ":"), sort_keys=True).encode("utf-8")
        _require(len(encoded) <= MAX_JSON_BYTES, "limit")
    # OpenAI-Codex_VisualKeyData: accept only the two explicitly supported pairs.
    for value in values:
        _require(type(value) is dict)
        source, action = value.get("input_source"), value.get("action")
        _require((source == "no_action" and action is None)
                 or (source == "keyboard" and type(action) in (int, float) and action in (-1, 1)))
    rows = tuple(VisualExample.from_dict(value) for value in values)
    # This also checks label identity, segment order, times and the region anchor.
    visual_examples_to_dict(rows)
    return rows


def _region(value):
    _require(type(value) is list and visual_regions_match(value, value))
    return tuple(float(part) for part in value)


def _fit(rows):
    try:
        return VisualTeachingModel.fit(rows)
    except ValueError:
        return None


def _summary(rows):
    values = [row.to_dict() for row in rows]
    _rows(values)
    return {
        "examples": values,
        "count": len(rows),
        "labels": len({row.label_id for row in rows}),
        "ready": _fit(rows) is not None,
    }


class NativeVisual:
    """The caller owns rows and confirms each newly displayed frame.

    This object neither retains frames nor grants capture permission. The caller
    must enforce fresh frame identity and focus before submitting an add.
    """

    def close(self):
        """No session resources are retained."""

    def handle(self, op, params):
        try:
            return self._handle(op, params)
        except VisualError:
            raise
        except OSError:
            raise VisualError("io_error") from None
        except Exception:
            # Never expose a path, label, or raw decoder error to the caller.
            raise VisualError("invalid_data") from None

    def _handle(self, op, params):
        _require(type(op) is str)
        if op == "visual_open":
            _keys(params, "path", "confirmed")
            from shadowplayer_worker.app.native_engine import _read_zip
            from shadowplayer_worker.learning.learning_package import (
                LearningBundle, load_learning_project_bytes,
            )

            _, data = _read_zip(params["path"])
            project = load_learning_project_bytes(data)
            _require(type(project) is LearningBundle
                     and project.play_style is None
                     and project.temporal_policy is None
                     and not project.sample_sources and not project.temporal_indices
                     and bool(project.visual_examples), "invalid_zip")
            rows = _rows([row.to_dict() for row in project.visual_examples])
            return _summary(rows)

        if op == "visual_add":
            _require(type(params) is dict)
            keyed = "input_source" in params or "action" in params
            if keyed:
                _keys(params, "examples", "feature", "region", "label", "confirmed",
                      "input_source", "action")
                _require(type(params["input_source"]) is str and params["input_source"] == "keyboard"
                         and type(params["action"]) is int and params["action"] in (-1, 1))
            else:
                _keys(params, "examples", "feature", "region", "label", "confirmed")
            rows = _rows(params["examples"])
            _require(len(rows) < MAX_ROWS, "limit")
            feature = VisualFeature.from_dict(params["feature"])
            region = _region(params["region"])
            if rows:
                _require(visual_regions_match(rows[0].normalized_region, region))
            label = params["label"]
            existing = {row.confirmed_label: row.label_id for row in rows}
            label_id = existing.get(label) if type(label) is str else None
            if label_id is None:
                label_id = max((row.label_id for row in rows), default=0) + 1
            label_id, label = validate_confirmed_label(label_id, label)
            example = VisualExample(
                example_id=max((row.example_id for row in rows), default=0) + 1,
                feature=feature, label_id=label_id, confirmed_label=label,
                relative_time_ms=0,
                segment_id=max((row.segment_id for row in rows), default=0) + 1,
                action=float(params["action"]) if keyed else None, normalized_region=region,
                input_source="keyboard" if keyed else "no_action",
            )
            return _summary((*rows, example))

        if op == "visual_remove":
            _keys(params, "examples", "example_id", "confirmed")
            rows = _rows(params["examples"])
            identifier = params["example_id"]
            _require(type(identifier) is int and identifier > 0)
            _require(any(row.example_id == identifier for row in rows))
            remaining = tuple(row for row in rows if row.example_id != identifier)
            # Rebase only the time origin of a segment whose first row was removed.
            if any(row.relative_time_ms != 0 for row in remaining[:1]):
                from dataclasses import replace
                first = remaining[0]
                remaining = tuple(
                    replace(row, relative_time_ms=row.relative_time_ms - first.relative_time_ms)
                    if row.segment_id == first.segment_id else row for row in remaining
                )
            else:
                removed = next(row for row in rows if row.example_id == identifier)
                segment = [row for row in remaining if row.segment_id == removed.segment_id]
                if segment and segment[0].relative_time_ms != 0:
                    from dataclasses import replace
                    base = segment[0].relative_time_ms
                    remaining = tuple(
                        replace(row, relative_time_ms=row.relative_time_ms - base)
                        if row.segment_id == removed.segment_id else row for row in remaining
                    )
            return _summary(remaining)

        if op == "visual_recognize":
            _require(type(params) is dict)
            keyed = "action_source" in params
            if keyed:
                _keys(params, "examples", "feature", "region", "confirmed", "action_source")
                _require(type(params["action_source"]) is str and params["action_source"] == "keyboard")
            else:
                _keys(params, "examples", "feature", "region", "confirmed")
            rows = _rows(params["examples"])
            feature = VisualFeature.from_dict(params["feature"])
            region = _region(params["region"])
            if rows:
                _require(visual_regions_match(rows[0].normalized_region, region))
            model = _fit(rows)
            result = {"status": "insufficient", "label": "", "support": 0}
            direction, direction_support = None, 0
            if model is not None:
                prediction = model.observe(0, feature, action_source="keyboard" if keyed else None)
                result["status"] = prediction.status
                if prediction.status == "supported":
                    result.update(label=prediction.confirmed_label, support=prediction.support_count)
                    if (keyed and prediction.action_source == "keyboard"
                            and prediction.action_reason == "supported"
                            and prediction.action_support_count >= 2
                            and prediction.action in (-1.0, 1.0)):
                        direction = int(prediction.action)
                        direction_support = prediction.action_support_count
            if keyed:
                result.update(direction=direction, direction_support=direction_support)
            return result

        if op == "visual_export":
            _keys(params, "path", "examples", "confirmed")
            rows = _rows(params["examples"])
            _require(bool(rows))
            from shadowplayer_worker.app.native_engine import _local_zip
            from shadowplayer_worker.learning.learning_package import (
                prepare_learning_bundle_preview, save_package_preview,
            )

            path = _local_zip(params["path"], existing=False)
            preview = prepare_learning_bundle_preview(
                None, source_category="unknown", consent_scope="this_local_export_only",
                sample_sources=(), visual_examples=rows,
            )
            save_package_preview(preview, path)
            return {"bytes": preview.size_bytes, "sha256": preview.sha256}

        raise VisualError("unknown_op")


# Signature: OpenAI-Codex_VisualNumbers
