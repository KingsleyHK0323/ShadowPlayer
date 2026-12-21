"""Localize fixed practice choices without changing their logical values. OpenAI-Codex."""

from __future__ import annotations

from shadowplayer_worker.app import display_language


_SUPPORTED_CODES = frozenset(("en-GB", "en-US", "zh-HK", "zh-TW", "zh-CN"))
_STRINGVAR_GROUPS = (
    ("Current root", "All open roots"),
    ("All files", "JSON", "JSONL", "Learning ZIP", "SQLite database", "Folders"),
    ("Name", "Type", "Size", "Modified"),
    ("All Steps", "Draft", "Saved"),
    ("Training set A", "Training set B", "Training set C"),
    ("PlayStyle", "Keyboard decision tree (experimental)"),
    ("PlayStyle", "Keyboard decision tree (experimental)",
     "Temporal (currently selected; unsupported here)"),
    ("Left to right", "Right to left", "Top to bottom", "Bottom to top"),
    ("No action", "Keyboard", "Mouse", "Controller"),
)
_INDEX_GROUPS = (
    ("PlayStyle", "Temporal", "Fixed dx rule"),
    ("All rows", "Direction changes", "Direct reversals", "Zero starts", "Zero rows"),
    ("All sources", "Keyboard", "Pointer", "Game controller", "Mixed sources"),
)
_FIXED_CHOICES = frozenset(value for group in _STRINGVAR_GROUPS + _INDEX_GROUPS for value in group)
_STATE_ATTRIBUTE = "_shadowplayer_choice_binding"
_REFRESH_ATTRIBUTE = "_shadowplayer_refresh_choice_labels"


def _combo_values(combo, source_var):
    try:
        values = combo.cget("values")
    except Exception:
        return None
    if type(values) not in (tuple, list):
        return None
    values = tuple(values)
    groups = _STRINGVAR_GROUPS if source_var is not None else _INDEX_GROUPS
    if values not in groups:
        return None
    if any(type(value) is not str or value not in _FIXED_CHOICES for value in values):
        return None
    return values


def _current_index(combo, count):
    try:
        index = combo.current()
    except Exception:
        return -1
    if type(index) is int and 0 <= index < count:
        return index
    return -1


def _source_index(source_var, source_values):
    if source_var is None:
        return -1
    try:
        value = source_var.get()
    except Exception:
        return -1
    if type(value) is not str:
        return -1
    matches = [index for index, source in enumerate(source_values) if source == value]
    return matches[0] if len(matches) == 1 else -1


def _render_labels(source_values, code):
    if type(code) is not str or code not in _SUPPORTED_CODES:
        return None
    labels = []
    try:
        for source in source_values:
            label = display_language.text(source, code)
            if type(label) is not str or not label:
                return None
            labels.append(label)
    except Exception:
        return None
    return tuple(labels)


def _apply_selection(combo, index):
    if index >= 0:
        combo.current(index)
    else:
        combo.set("")

def bind_display_choices(combo, source_var=None):
    """Bind a fixed-label combobox while keeping its English logic values."""
    try:
        existing = getattr(combo, _STATE_ATTRIBUTE, None)
    except Exception:
        return False
    if type(existing) is dict and existing.get("active") is True:
        if existing.get("source_var") is not source_var:
            return False
        try:
            code = display_language.current()
        except Exception:
            return False
        return existing["refresh"](code) is True
    try:
        if getattr(combo, _REFRESH_ATTRIBUTE, None) is not None:
            return False
    except Exception:
        return False

    source_values = _combo_values(combo, source_var)
    if source_values is None:
        return False
    if source_var is not None:
        if len(set(source_values)) != len(source_values):
            return False
        if not all(callable(getattr(source_var, name, None)) for name in (
                "get", "set", "trace_add", "trace_remove")):
            return False
    if not all(callable(getattr(combo, name, None)) for name in (
            "cget", "configure", "current", "set", "bind", "unbind")):
        return False

    try:
        code = display_language.current()
    except Exception:
        return False
    initial_labels = _render_labels(source_values, code)
    if initial_labels is None:
        return False

    selected_index = (
        _source_index(source_var, source_values) if source_var is not None
        else _current_index(combo, len(source_values))
    )
    state = {
        "active": True,
        "source_values": source_values,
        "display_values": initial_labels,
        "source_var": source_var,
        "code": code,
        "trace_id": None,
        "refresh": None,
    }
    try:
        original_textvariable = combo.cget("textvariable")
    except Exception:
        return False

    def refresh_choice_labels(language_code):
        if state["active"] is not True:
            return False
        display_values = _render_labels(state["source_values"], language_code)
        if display_values is None:
            return False
        if state["source_var"] is not None:
            index = _source_index(state["source_var"], state["source_values"])
        else:
            index = _current_index(combo, len(state["source_values"]))
        old_display_values = state["display_values"]
        try:
            combo.configure(values=display_values)
            _apply_selection(combo, index)
        except Exception:
            try:
                combo.configure(values=old_display_values)
                _apply_selection(combo, index)
            except Exception:
                pass
            return False
        state["display_values"] = display_values
        state["code"] = language_code
        return True

    state["refresh"] = refresh_choice_labels

    def selected(_event=None):
        if state["active"] is not True or state["source_var"] is None:
            return
        index = _current_index(combo, len(state["source_values"]))
        if index < 0:
            return
        source_value = state["source_values"][index]
        try:
            current_value = state["source_var"].get()
            if current_value != source_value:
                state["source_var"].set(source_value)
            else:
                refresh_choice_labels(state["code"])
        except Exception:
            try:
                refresh_choice_labels(state["code"])
            except Exception:
                pass

    def source_changed(*_args):
        if state["active"] is True:
            refresh_choice_labels(state["code"])

    def destroyed(event=None):
        if getattr(event, "widget", combo) is not combo:
            return
        if state["active"] is not True:
            return
        state["active"] = False
        if state["source_var"] is not None and state["trace_id"] is not None:
            try:
                state["source_var"].trace_remove("write", state["trace_id"])
            except Exception:
                pass
        for attribute in (_REFRESH_ATTRIBUTE, _STATE_ATTRIBUTE):
            try:
                delattr(combo, attribute)
            except Exception:
                pass

    selection_binding = None
    destroy_binding = None
    try:
        if source_var is not None:
            combo.configure(textvariable="")
        combo.configure(values=initial_labels)
        _apply_selection(combo, selected_index)
        if source_var is not None:
            selection_binding = combo.bind("<<ComboboxSelected>>", selected, add="+")
        destroy_binding = combo.bind("<Destroy>", destroyed, add="+")
        if source_var is not None:
            state["trace_id"] = source_var.trace_add("write", source_changed)
        setattr(combo, _STATE_ATTRIBUTE, state)
        setattr(combo, _REFRESH_ATTRIBUTE, refresh_choice_labels)
        return True
    except Exception:
        if source_var is not None and state["trace_id"] is not None:
            try:
                source_var.trace_remove("write", state["trace_id"])
            except Exception:
                pass
        for sequence, binding in (
                ("<<ComboboxSelected>>", selection_binding), ("<Destroy>", destroy_binding)):
            if binding is not None:
                try:
                    combo.unbind(sequence, binding)
                except Exception:
                    pass
        try:
            combo.configure(values=source_values, textvariable=original_textvariable)
            if source_var is None:
                _apply_selection(combo, selected_index)
        except Exception:
            pass
        state["active"] = False
        for attribute in (_REFRESH_ATTRIBUTE, _STATE_ATTRIBUTE):
            try:
                delattr(combo, attribute)
            except Exception:
                pass
        return False
