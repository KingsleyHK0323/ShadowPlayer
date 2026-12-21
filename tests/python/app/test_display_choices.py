"""Fake-widget tests for fixed choice localization. OpenAI-Codex."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import display_choices, display_language
from shadowplayer_worker.app.practice_ui import (
    _PRACTICE_AUTHORIZATION_TEMPLATE, _display_action_text,
)


class FakeVariable:
    def __init__(self, value=""):
        self.value = value
        self._traces = {}
        self._trace_index = 0
        self.set_values = []
        self.removed_traces = []

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        self.set_values.append(value)
        for callback in tuple(self._traces.values()):
            callback("fake-variable", "", "write")

    def trace_add(self, mode, callback):
        if mode != "write":
            raise ValueError("Unsupported trace mode")
        self._trace_index += 1
        token = f"trace-{self._trace_index}"
        self._traces[token] = callback
        return token

    def trace_remove(self, mode, token):
        if mode != "write":
            raise ValueError("Unsupported trace mode")
        self.removed_traces.append(token)
        self._traces.pop(token, None)


class FakeCombobox:
    def __init__(self, values, *, current=-1, textvariable="", state="readonly"):
        self.options = {
            "values": tuple(values),
            "textvariable": textvariable,
            "state": state,
        }
        self.index = current
        self.value = self.options["values"][current] if 0 <= current < len(values) else ""
        self.bindings = {}
        self._binding_index = 0

    def cget(self, name):
        return self.options[name]

    def configure(self, **options):
        self.options.update(options)

    config = configure

    def current(self, index=None):
        if index is None:
            return self.index
        if type(index) is not int or index < 0 or index >= len(self.options["values"]):
            raise AssertionError("A negative or invalid index must not be sent to current()")
        self.index = index
        self.value = self.options["values"][index]
        return self.index

    def set(self, value):
        self.value = value
        if value == "":
            self.index = -1
            return
        matches = [i for i, candidate in enumerate(self.options["values"]) if candidate == value]
        self.index = matches[0] if len(matches) == 1 else -1

    def get(self):
        return self.value

    def bind(self, sequence, callback, add=None):
        self._binding_index += 1
        token = f"binding-{self._binding_index}"
        if add == "+":
            self.bindings.setdefault(sequence, []).append((token, callback))
        else:
            self.bindings[sequence] = [(token, callback)]
        return token

    def unbind(self, sequence, token=None):
        if token is None:
            self.bindings.pop(sequence, None)
            return
        self.bindings[sequence] = [row for row in self.bindings.get(sequence, ()) if row[0] != token]

    def event(self, sequence):
        event = SimpleNamespace(widget=self)
        for _token, callback in tuple(self.bindings.get(sequence, ())):
            callback(event)

    def destroy(self):
        self.event("<Destroy>")

class DisplayChoiceTests(unittest.TestCase):
    SOURCE_GROUPS = (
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
    INDEX_GROUPS = (
        ("PlayStyle", "Temporal", "Fixed dx rule"),
        ("All rows", "Direction changes", "Direct reversals", "Zero starts", "Zero rows"),
        ("All sources", "Keyboard", "Pointer", "Game controller", "Mixed sources"),
    )

    def setUp(self):
        self.translations = {
            "zh-HK": {
                "Current root": "目前根目錄", "All open roots": "所有已開啟根目錄",
                "Training set A": "訓練組甲", "Training set B": "訓練組乙",
                "Training set C": "訓練組丙",
                "Keyboard decision tree (experimental)": "鍵盤決策樹（實驗性）",
                "Temporal (currently selected; unsupported here)": "Temporal（目前已選取，此處不支援）",
            },
            "zh-TW": {
                "Current root": "目前根目錄（台灣）", "All open roots": "所有開啟根目錄（台灣）",
                "Training set A": "訓練組甲（台灣）", "Training set B": "訓練組乙（台灣）",
                "Training set C": "訓練組丙（台灣）",
                "Keyboard decision tree (experimental)": "鍵盤決策樹（實驗性）",
                "Temporal (currently selected; unsupported here)": "Temporal（目前已選取，此處不支援）",
            },
        }
        self.current_patch = patch.object(
            display_choices.display_language, "current", return_value="zh-HK",
        )
        self.text_patch = patch.object(
            display_choices.display_language, "text", side_effect=self._text,
        )
        self.current_patch.start()
        self.text_patch.start()
        self.addCleanup(self.current_patch.stop)
        self.addCleanup(self.text_patch.stop)

    def _text(self, key, code):
        if code in self.translations:
            return self.translations[code].get(key, key)
        if code in ("en-GB", "en-US"):
            return key
        raise ValueError("Unsupported display language")

    def test_binding_localizes_without_changing_internal_value_or_state(self):
        source = FakeVariable("Training set B")
        combo = FakeCombobox(self.SOURCE_GROUPS[4], current=1,
                             textvariable="fake-source", state="readonly")

        self.assertTrue(display_choices.bind_display_choices(combo, source))
        self.assertEqual(combo.cget("values"), ("訓練組甲", "訓練組乙", "訓練組丙"))
        self.assertEqual(combo.current(), 1)
        self.assertEqual(combo.get(), "訓練組乙")
        self.assertEqual(combo.cget("textvariable"), "")
        self.assertEqual(combo.cget("state"), "readonly")
        self.assertEqual(source.get(), "Training set B")
        self.assertEqual(source.set_values, [])

    def test_current_root_selection_refresh_and_event_order(self):
        source = FakeVariable("Current root")
        combo = FakeCombobox(self.SOURCE_GROUPS[0], current=0, textvariable="root-var")
        self.assertTrue(display_choices.bind_display_choices(combo, source))
        seen = []
        combo.bind("<<ComboboxSelected>>", lambda _event: seen.append(source.get()), add="+")

        self.assertEqual(combo.get(), "目前根目錄")
        combo.current(1)
        combo.event("<<ComboboxSelected>>")
        self.assertEqual(source.get(), "All open roots")
        self.assertEqual(seen, ["All open roots"])
        self.assertEqual(source.set_values, ["All open roots"])
        self.assertTrue(combo._shadowplayer_refresh_choice_labels("zh-TW"))
        self.assertEqual(combo.cget("values"), ("目前根目錄（台灣）", "所有開啟根目錄（台灣）"))
        self.assertEqual(combo.current(), 1)
        self.assertEqual(source.get(), "All open roots")
        self.assertEqual(source.set_values, ["All open roots"])

    def test_refresh_keeps_internal_policy_and_variable_trace_updates_display(self):
        source = FakeVariable("PlayStyle")
        combo = FakeCombobox(self.SOURCE_GROUPS[5], current=0, textvariable="policy-var")
        self.assertTrue(display_choices.bind_display_choices(combo, source))
        business_calls = []
        source.trace_add("write", lambda *_args: business_calls.append(source.get()))

        self.assertTrue(combo._shadowplayer_refresh_choice_labels("zh-TW"))
        self.assertEqual(source.get(), "PlayStyle")
        self.assertEqual(source.set_values, [])
        self.assertEqual(business_calls, [])
        source.set("Keyboard decision tree (experimental)")
        self.assertEqual(combo.current(), 1)
        self.assertEqual(combo.get(), "鍵盤決策樹（實驗性）")
        self.assertEqual(business_calls, ["Keyboard decision tree (experimental)"])
    def test_all_twelve_fixed_groups_require_the_declared_binding_kind(self):
        for group in self.SOURCE_GROUPS:
            with self.subTest(group=group):
                source = FakeVariable(group[0])
                combo = FakeCombobox(group, current=0, textvariable="source")
                self.assertTrue(display_choices.bind_display_choices(combo, source))
        for group in self.INDEX_GROUPS:
            with self.subTest(group=group):
                combo = FakeCombobox(group, current=0)
                self.assertTrue(display_choices.bind_display_choices(combo))

    def test_wrong_group_binding_mode_and_mixed_values_are_rejected(self):
        source_group = FakeCombobox(self.SOURCE_GROUPS[0], current=0)
        self.assertFalse(display_choices.bind_display_choices(source_group))
        index_group = FakeCombobox(self.INDEX_GROUPS[0], current=0, textvariable="source")
        self.assertFalse(display_choices.bind_display_choices(index_group, FakeVariable("PlayStyle")))
        mixed = FakeCombobox(("Training set A", "Temporal"), current=0)
        self.assertFalse(display_choices.bind_display_choices(mixed))
        for combo in (source_group, index_group, mixed):
            self.assertFalse(hasattr(combo, "_shadowplayer_refresh_choice_labels"))
            self.assertNotIn("<<ComboboxSelected>>", combo.bindings)

    def test_duplicate_translated_labels_map_by_selected_index(self):
        source = FakeVariable("Training set A")
        combo = FakeCombobox(self.SOURCE_GROUPS[4], current=0, textvariable="source")
        self.assertTrue(display_choices.bind_display_choices(combo, source))
        with patch.object(
                display_choices.display_language, "text",
                side_effect=lambda key, code: "相同" if key in (
                    "Training set A", "Training set B") else "丙"):
            self.assertTrue(combo._shadowplayer_refresh_choice_labels("zh-HK"))
            combo.current(1)
            combo.event("<<ComboboxSelected>>")
        self.assertEqual(source.get(), "Training set B")
        self.assertEqual(combo.current(), 1)
        self.assertEqual(source.set_values, ["Training set B"])

    def test_unknown_source_value_is_not_replaced_or_preselected(self):
        source = FakeVariable("unrecognized internal value")
        combo = FakeCombobox(self.SOURCE_GROUPS[5], current=0, textvariable="source")
        self.assertTrue(display_choices.bind_display_choices(combo, source))
        self.assertEqual(source.get(), "unrecognized internal value")
        self.assertEqual(combo.current(), -1)
        self.assertEqual(combo.get(), "")
        self.assertTrue(combo._shadowplayer_refresh_choice_labels("zh-TW"))
        self.assertEqual(source.get(), "unrecognized internal value")
        self.assertEqual(combo.current(), -1)
        self.assertEqual(combo.get(), "")

    def test_index_only_menu_keeps_empty_and_selected_indices_without_negative_set(self):
        combo = FakeCombobox(self.INDEX_GROUPS[0], current=-1)
        self.assertTrue(display_choices.bind_display_choices(combo))
        self.assertEqual(combo.current(), -1)
        self.assertEqual(combo.get(), "")
        combo.current(1)
        self.assertTrue(combo._shadowplayer_refresh_choice_labels("zh-TW"))
        self.assertEqual(combo.current(), 1)
        self.assertEqual(combo.get(), "Temporal")
    def test_language_switches_preserve_index_and_do_not_write_source(self):
        source = FakeVariable("Training set C")
        combo = FakeCombobox(self.SOURCE_GROUPS[4], current=2, textvariable="source")
        self.assertTrue(display_choices.bind_display_choices(combo, source))
        refresh = combo._shadowplayer_refresh_choice_labels
        for code in ("zh-TW", "zh-HK", "en-US", "en-GB"):
            with self.subTest(code=code):
                self.assertTrue(refresh(code))
                self.assertEqual(combo.current(), 2)
                self.assertEqual(source.get(), "Training set C")
        self.assertEqual(source.set_values, [])

    def test_invalid_language_refresh_keeps_last_valid_display(self):
        combo = FakeCombobox(self.SOURCE_GROUPS[4], current=1, textvariable="source")
        source = FakeVariable("Training set B")
        self.assertTrue(display_choices.bind_display_choices(combo, source))
        values = combo.cget("values")
        self.assertFalse(combo._shadowplayer_refresh_choice_labels("zh-HK-extra"))
        self.assertEqual(combo.cget("values"), values)
        self.assertEqual(combo.current(), 1)
        self.assertEqual(source.get(), "Training set B")

    def test_translation_failure_leaves_control_unchanged(self):
        source = FakeVariable("Training set A")
        combo = FakeCombobox(self.SOURCE_GROUPS[4], current=0, textvariable="source")
        with patch.object(display_choices.display_language, "text", side_effect=RuntimeError):
            self.assertFalse(display_choices.bind_display_choices(combo, source))
        self.assertEqual(combo.cget("values"), self.SOURCE_GROUPS[4])
        self.assertEqual(combo.cget("textvariable"), "source")
        self.assertEqual(source.get(), "Training set A")
        self.assertEqual(source.set_values, [])

    def test_dynamic_model_values_and_duplicate_source_labels_are_rejected(self):
        for values in (("model:latest",), ("Training set A", "Training set A")):
            with self.subTest(values=values):
                source = FakeVariable(values[0])
                combo = FakeCombobox(values, current=0, textvariable="source")
                self.assertFalse(display_choices.bind_display_choices(combo, source))
                self.assertEqual(combo.cget("values"), values)
                self.assertEqual(combo.cget("textvariable"), "source")
                self.assertEqual(source.set_values, [])
                self.assertEqual(combo.bindings, {})

    def test_destroy_removes_trace_and_refresh_attribute(self):
        source = FakeVariable("Training set A")
        combo = FakeCombobox(self.SOURCE_GROUPS[4], current=0, textvariable="source")
        self.assertTrue(display_choices.bind_display_choices(combo, source))
        trace_id = combo._shadowplayer_choice_binding["trace_id"]
        self.assertIn(trace_id, source._traces)

        combo.destroy()
        source.set("Training set B")

        self.assertIn(trace_id, source.removed_traces)
        self.assertNotIn(trace_id, source._traces)
        self.assertFalse(hasattr(combo, "_shadowplayer_refresh_choice_labels"))
        self.assertFalse(hasattr(combo, "_shadowplayer_choice_binding"))

    def test_unmarked_combo_is_not_changed(self):
        unmarked = FakeCombobox(("Training set A",), current=0, textvariable="unmarked")
        self.assertEqual(unmarked.cget("values"), ("Training set A",))
        self.assertEqual(unmarked.cget("textvariable"), "unmarked")
        self.assertEqual(unmarked.bindings, {})
        self.assertFalse(hasattr(unmarked, "_shadowplayer_refresh_choice_labels"))


class PracticeConfirmationTextTests(unittest.TestCase):
    def test_confirmation_keeps_safety_limits_hints_and_dynamic_values(self):
        codes = ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")
        modes = (
            ("teach", "training", "Teach rows remain pending for separate review and confirmation."),
            ("preview", "dry", "Preview is read-only and sends no action."),
            ("imitate", "dry", None),
        )
        for code in codes:
            with self.subTest(code=code):
                policy_label = display_language.text("Keyboard decision tree (experimental)", code)
                policy_details = display_language.text(
                    "Selected strategy: {0} · {1} frozen row(s)\nPolicy SHA-256: {2}", code,
                ).format(policy_label, 12, "digest-marker")
                for mode, group, note_key in modes:
                    mode_label = display_language.text({
                        "teach": "Teach", "preview": "Preview", "imitate": "Imitate",
                    }[mode], code)
                    group_label = display_language.text({
                        "training": "Training", "dry": "Dry",
                    }[group], code)
                    mode_note = "" if note_key is None else "\n" + display_language.text(note_key, code)
                    prompt = display_language.text(
                        _PRACTICE_AUTHORIZATION_TEMPLATE, code,
                    ).format(
                        mode_label, group_label, 3, display_language.text("Game controller", code),
                        "pid-marker", "client-marker", policy_details, mode_note,
                    )
                    for value in ("pid-marker", "client-marker", "digest-marker", policy_label):
                        self.assertIn(value, prompt)
                    self.assertIn("12", prompt)
                    if note_key is not None:
                        self.assertIn(display_language.text(note_key, code), prompt)
                    if code.startswith("en-"):
                        for safety_text in (
                                "Maximum session: 30 seconds", "step timeout: 500 ms",
                                "at most 4 images per second", "at least 250 ms",
                                "focus loss", "revokes the round", "No screenshot is saved."):
                            self.assertIn(safety_text, prompt)
                    elif code == "zh-CN":
                        for safety_text in (
                                "会话上限为 30 秒", "每步超时为 500 毫秒",
                                "每秒最多采集 4 张画面", "至少 250 毫秒",
                                "失去焦点", "都会撤销本回合", "系统不会保存截图"):
                            self.assertIn(safety_text, prompt)
                    else:
                        for safety_text in (
                                "工作階段上限為 30 秒", "每步逾時為 500 毫秒",
                                "每秒最多擷取 4 張畫面", "至少 250 毫秒",
                                "失去焦點", "都會撤銷本回合", "系統不會儲存截圖"):
                            self.assertIn(safety_text, prompt)
        for code in codes:
            with self.subTest(status_code=code):
                image_status = display_language.text(
                    "Authorized image {0} · visible observation dx={1}, dy={2}. The model receives only this current observation.",
                    code,
                ).format("frame-marker", "-3.25", "0.0")
                controller_status = display_language.text(
                    "Controller sample {0} is ready for this image. Click Use sampled controller value once to record it.",
                    code,
                ).format("0.375")
                zero_action = _display_action_text(0.0, code)
                left_action = _display_action_text(-1, code)
                self.assertIn("frame-marker", image_status)
                self.assertIn("-3.25", image_status)
                self.assertIn("0.0", image_status)
                self.assertIn("0.375", controller_status)
                self.assertIn("+0.000", zero_action)
                self.assertIn(display_language.text("continuous", code), zero_action)
                self.assertIn("(-1)", left_action)
                self.assertIn(display_language.text("left", code), left_action)


if __name__ == "__main__":
    unittest.main()
