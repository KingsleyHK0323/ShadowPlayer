"""Offline contracts for embedded training layout. OpenAI-Codex_Training49; OpenAI-Codex_SourceCode04."""

from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import training_ui


class Widget:
    def __init__(self, children=(), *, width=800, requested=100, tk_class="Frame"):
        self.width = width
        self.requested = requested
        self.tk_class = tk_class
        self.idle = []
        self.grid_options = {}
        self.children = list(children)
        self.bindings = {}
        self.options = {}
        self.scrolls = []
        self.packed = False

    def pack(self, **_options):
        self.packed = True

    def configure(self, **options):
        self.options.update(options)

    def bind(self, sequence, callback, *, add):
        self.bindings.setdefault(sequence, []).append((callback, add))

    def winfo_class(self):
        return self.tk_class

    def winfo_children(self):
        return self.children

    def grid(self, **options):
        self.grid_options = options

    def winfo_width(self):
        return self.width

    def winfo_reqwidth(self):
        return self.requested

    def winfo_exists(self):
        return True

    def winfo_toplevel(self):
        return self

    def after_idle(self, callback):
        self.idle.append(callback)

    def flush_idle(self):
        pending, self.idle = self.idle, []
        for callback in pending:
            callback()

    def cget(self, key):
        return self.options.get(key, 0)

    def yview_scroll(self, units, kind):
        self.scrolls.append((units, kind))


# OpenAI-Codex_SourceCode03: model Canvas unit scrolling, rounding, and confinement in pixels.
class ScrollCanvas(Widget):
    def __init__(self):
        super().__init__(tk_class="Canvas")
        self.content_height = 503
        self.height = 120
        self.top = 0

    def _move_to(self, top):
        self.top = max(0, min(top, self.content_height - self.height))

    def yview(self):
        return (
            self.top / self.content_height,
            min(1.0, (self.top + self.height) / self.content_height),
        )

    def yview_scroll(self, units, kind):
        super().yview_scroll(units, kind)
        self._move_to(self.top + units * self.options["yscrollincrement"])

    def yview_moveto(self, fraction):
        increment = self.options["yscrollincrement"]
        requested_top = round(fraction * self.content_height)
        self._move_to(((requested_top + increment // 2) // increment) * increment)


class FakeStringVar:
    def __init__(self, *, master=None, value=""):
        self.value = value
        self.traces = {}

    def get(self):
        return self.value

    def set(self, value):
        self.value = value
        for callback in tuple(self.traces.values()):
            callback()

    def trace_add(self, _mode, callback):
        name = str(len(self.traces))
        self.traces[name] = callback
        return name

    def trace_remove(self, _mode, name):
        del self.traces[name]


class TrainingLayoutTests(unittest.TestCase):
    def test_focus_ring_preserves_existing_focus_loss_handler(self):
        frame = Widget()
        tk = SimpleNamespace(Frame=lambda _parent, **_options: frame)
        self.assertIs(training_ui.training_canvas_frame(object(), tk), frame)
        self.assertTrue(frame.packed)
        canvas = Widget()
        stopped = []
        canvas.bind("<FocusOut>", lambda _event: stopped.append(True), add="+")
        training_ui.bind_training_canvas_focus(canvas, frame)
        canvas.bindings["<FocusIn>"][0][0](None)
        focused_color = frame.options["bg"]
        self.assertTrue(all(add == "+" for _, add in canvas.bindings["<FocusOut>"]))
        for callback, _add in canvas.bindings["<FocusOut>"]:
            callback(None)
        self.assertEqual(stopped, [True])
        self.assertNotEqual(frame.options["bg"], focused_color)

    def test_narrow_settings_and_local_wheel_do_not_edit_values(self):
        entry = Widget()
        content = Widget((entry,))
        canvas = ScrollCanvas()
        training_ui.bind_training_scroll(canvas, content)
        self.assertEqual(canvas.options["yscrollincrement"], 1)
        canvas.yview_moveto(144 / canvas.content_height)
        for event, sequence, pixels in (
            (SimpleNamespace(delta=120), "<MouseWheel>", -24),
            (SimpleNamespace(delta=-240), "<MouseWheel>", 48),
            (SimpleNamespace(num=4), "<Button-4>", -24),
            (SimpleNamespace(num=5), "<Button-5>", 24),
            (SimpleNamespace(delta=9999), "<MouseWheel>", -72),
            (SimpleNamespace(delta=-9999), "<MouseWheel>", 72),
        ):
            callback, add = entry.bindings[sequence][0]
            self.assertEqual(add, "+")
            previous_top = canvas.top
            event.widget = entry
            self.assertEqual(callback(event), "break")
            self.assertEqual(canvas.top, previous_top + pixels)
            self.assertEqual(canvas.scrolls[-1], (pixels, "units"))
        self.assertEqual(entry.options, {})
        self.assertEqual(training_ui.training_scroll_units(SimpleNamespace(delta=9999)), -3)

    def test_focus_scroll_aligns_both_edges_after_viewport_resize(self):
        canvas = ScrollCanvas()
        training_ui.bind_training_scroll(canvas, Widget())
        lower_control_bottom = 364
        canvas.yview_moveto((lower_control_bottom - canvas.height) / canvas.content_height)
        self.assertEqual(canvas.top + canvas.height, lower_control_bottom)

        canvas.height = 180
        canvas.yview_moveto(319 / canvas.content_height)
        upper_control_top = 254
        self.assertGreater(canvas.top, upper_control_top)
        canvas.yview_moveto(upper_control_top / canvas.content_height)
        self.assertEqual(canvas.top, upper_control_top)

    def test_wheel_only_consumes_events_that_move_the_viewport(self):
        canvas = ScrollCanvas()
        entry = Widget(tk_class="TEntry")
        training_ui.bind_training_scroll(canvas, Widget((entry,)))
        wheel, _add = entry.bindings["<MouseWheel>"][0]
        self.assertIsNone(wheel(SimpleNamespace(widget=entry, delta=0)))
        self.assertEqual(canvas.scrolls, [])
        self.assertIsNone(wheel(SimpleNamespace(widget=entry, delta=120)))
        self.assertEqual(canvas.top, 0)

        canvas.height = 180
        canvas.yview_moveto(320 / canvas.content_height)
        self.assertEqual(wheel(SimpleNamespace(widget=entry, delta=-120)), "break")
        self.assertEqual(canvas.top, 323)
        self.assertIsNone(wheel(SimpleNamespace(widget=entry, delta=-120)))
        self.assertEqual(canvas.top, 323)
        self.assertEqual(wheel(SimpleNamespace(widget=entry, delta=120)), "break")
        self.assertEqual(canvas.top, 299)

        canvas.yview_moveto(5 / canvas.content_height)
        self.assertEqual(wheel(SimpleNamespace(widget=entry, delta=120)), "break")
        self.assertEqual(canvas.top, 0)
        canvas.height = canvas.content_height
        self.assertIsNone(wheel(SimpleNamespace(widget=entry, delta=-120)))
        self.assertEqual(canvas.top, 0)

    # OpenAI-Codex_SourceCode03: model the class edit that would follow widget bindings.
    def test_value_controls_block_wheel_edits_at_all_scroll_boundaries(self):
        for tk_class, initial, alternate in (
            ("TCombobox", "Y", "X"),
            ("TSpinbox", "3", "4"),
            ("Spinbox", "3", "4"),
        ):
            control = Widget(tk_class=tk_class)
            canvas = ScrollCanvas()
            training_ui.bind_training_scroll(canvas, Widget((control,)))

            for height, top, delta, button in (
                (180, 0, 120, 4),
                (180, 323, -120, 5),
                (503, 0, 120, 4),
                (503, 0, -120, 5),
            ):
                canvas.height = height
                canvas.yview_moveto(top / canvas.content_height)
                for sequence, fields in (
                    ("<MouseWheel>", {"delta": delta}),
                    (f"<Button-{button}>", {"num": button}),
                ):
                    with self.subTest(tk_class=tk_class, height=height, top=top, sequence=sequence):
                        value = FakeStringVar(value=initial)
                        callback, _add = control.bindings[sequence][0]
                        result = callback(SimpleNamespace(widget=control, **fields))
                        if result != "break":
                            value.set(alternate)
                        self.assertEqual(value.get(), initial)
                        self.assertEqual(result, "break")
                        self.assertEqual(canvas.top, top)

            wheel, _add = control.bindings["<MouseWheel>"][0]
            scrolls_before = tuple(canvas.scrolls)
            self.assertIsNone(wheel(SimpleNamespace(widget=control, delta=0)))
            self.assertEqual(tuple(canvas.scrolls), scrolls_before)

    def test_requested_widths_reflow_at_each_scale(self):
        self.assertEqual(training_ui.training_input_columns(620, (300, 280)), 2)
        self.assertEqual(training_ui.training_input_columns(1240, (300, 280)), 4)
        self.assertEqual(training_ui.training_input_columns(1049, (300,)), 3)
        self.assertEqual(training_ui.training_input_columns(1050, (300,)), 3)
        self.assertEqual(training_ui.training_input_columns(620, (450, 400)), 1)
        self.assertEqual(training_ui.training_input_columns(620, (0, 400)), 1)
        self.assertEqual(training_ui.training_input_columns(0, (100,)), 1)

        viewport = Widget(width=700)
        controls = (Widget(requested=300), Widget(requested=280), Widget(requested=290))
        layouts = []
        training_ui.bind_training_columns(viewport, controls, inset=40, on_layout=layouts.append)
        viewport.flush_idle()
        self.assertEqual(layouts, [2])
        self.assertEqual(controls[2].grid_options["row"], 1)
        viewport.width = 360
        viewport.bindings["<Configure>"][0][0](None)
        viewport.flush_idle()
        self.assertEqual(layouts, [2, 1])
        self.assertEqual(controls[2].grid_options["row"], 2)
        self.assertTrue(all(control.bindings["<Configure>"][0][1] == "+" for control in controls))

    def test_long_labels_wrap_to_actual_viewport(self):
        viewport = Widget(width=240)
        label = Widget()
        training_ui.bind_training_wrap(label, viewport, inset=40)
        label.bindings["<Map>"][0][0](None)
        self.assertEqual(label.options["wraplength"], 200)
        viewport.width = 120
        viewport.bindings["<Configure>"][0][0](None)
        self.assertEqual(label.options["wraplength"], 80)
        viewport.width = 900
        viewport.bindings["<Configure>"][0][0](None)
        self.assertEqual(label.options["wraplength"], 860)

    # OpenAI-Codex_SourceCode01
    def test_training_labels_in_all_five_languages(self):
        expected = {
            "en-US": ("Start Teach", "Start Imitate", "Input device settings…"),
            "en-GB": ("Start Teach", "Start Imitate", "Input device settings…"),
            "zh-HK": ("開始示範教學", "開始模仿", "輸入裝置設定…"),
            "zh-TW": ("開始示範教學", "開始模仿", "輸入裝置設定…"),
            "zh-CN": ("开始示范教学", "开始模仿", "输入设备设置…"),
        }
        sources = ("Start Teach", "Start Imitate", "Input device settings…")
        for code, labels in expected.items():
            with self.subTest(code=code):
                self.assertEqual(tuple(training_ui.training_text(s, code) for s in sources), labels)
                long_source = "Round scores show catches. Local model readiness is shown above."
                expected_long = {
                    "en-US": long_source, "en-GB": long_source,
                    "zh-HK": "回合分數顯示接住的數量。本機模型就緒狀態見上方。",
                    "zh-TW": "回合分數顯示接住的數量。本機模型就緒狀態見上方。",
                    "zh-CN": "回合分数显示接住的数量。本地模型就绪状态见上方。",
                }[code]
                self.assertEqual(training_ui.training_text(long_source + "\n" + sources[0], code),
                                 expected_long + "\n" + labels[0])
                unknown = "My own caption"
                self.assertEqual(
                    training_ui.training_text(
                        long_source + "\r\n" + sources[0] + "\r" + unknown + "\n", code,
                    ),
                    expected_long + "\r\n" + labels[0] + "\r" + unknown + "\n",
                )

    # OpenAI-Codex_SourceCode05
    def test_joystick_axis_guidance_translates_and_wraps_for_all_five_languages(self):
        from shadowplayer_worker.app.locale_practice import JOYSTICK_AXIS_GUIDANCE

        english = (
            "Each joystick can map up to six axes (X/Y/Z/R/U/V). On Linux, the throttle lever, "
            "rudder, steering wheel, accelerator, and brake fill free slots in that order. For a "
            "Linux pedal that reports only a dedicated pedal axis, choose X and enable Unipolar."
        )
        traditional = (
            "每個搖桿最多可對應六個軸（X/Y/Z/R/U/V）。在 Linux，"
            "油門桿、方向舵、方向盤、加速踏板和煞車踏板依序填入空位。"
            "若 Linux 踏板只回報一個專用踏板軸，請選擇 X 並啟用單極。"
        )
        simplified = (
            "每个摇杆最多可映射六个轴（X/Y/Z/R/U/V）。在 Linux，"
            "油门杆、方向舵、方向盘、加速踏板和制动踏板按此顺序填入空位。"
            "如果 Linux 踏板只报告一个专用踏板轴，请选择 X 并启用单极。"
        )
        label, viewport = Widget(), Widget(width=240)
        training_ui.bind_training_text(label, JOYSTICK_AXIS_GUIDANCE)
        training_ui.bind_training_wrap(label, viewport, inset=48)
        label.bindings["<Map>"][0][0](None)
        self.assertEqual(label.options["wraplength"], 192)

        expected = {
            "en-US": english, "en-GB": english, "zh-HK": traditional,
            "zh-TW": traditional, "zh-CN": simplified,
        }
        for code, text in expected.items():
            with self.subTest(code=code):
                label._shadowplayer_refresh_choice_labels(code)
                self.assertEqual(label.options["text"], text)
        viewport.width = 144
        viewport.bindings["<Configure>"][0][0](None)
        self.assertEqual(label.options["wraplength"], 96)
        label._shadowplayer_refresh_choice_labels("en-US")
        self.assertEqual(label.options["text"], english)

    # OpenAI-Codex_SourceCode05
    def test_teach_stop_keeps_the_unavailable_axis_diagnostic_in_all_five_languages(self):
        from shadowplayer_worker.practice.visual_play import (
            _teach_input_status_source, _teach_input_status_text,
        )

        statuses = {
            "Accelerator pedal": "unavailable (no controls mapped; six-axis limit; "
            "extra axes unavailable) · Linux joystick slot 2",
        }
        english = "Input status · Accelerator pedal: " + statuses["Accelerator pedal"]
        source = FakeStringVar(value=_teach_input_status_source(statuses))
        # InputDeviceSession.stop() replaces live status with "stopped".
        statuses["Accelerator pedal"] = "stopped"
        traditional = (
            "輸入狀態 · 加速踏板: 不可用（沒有可用的已對應控制；最多支援六軸，額外軸不可用）"
            " · Linux 搖桿插槽 2"
        )
        simplified = (
            "输入状态 · 加速踏板: 不可用（没有可用的已映射控制；最多支持六轴，额外轴不可用）"
            " · Linux 摇杆插槽 2"
        )
        expected = {
            "en-US": english, "en-GB": english, "zh-HK": traditional,
            "zh-TW": traditional, "zh-CN": simplified,
        }
        label = Widget()
        with patch.object(training_ui, "training_font", return_value=("Test", 11)):
            training_ui.bind_training_variable(label, source, renderer=_teach_input_status_text)
            for code, value in expected.items():
                with self.subTest(code=code):
                    label._shadowplayer_refresh_choice_labels(code)
                    self.assertEqual(label.options["textvariable"].get(), value)
                    self.assertEqual(source.get(), english)

    def test_teach_live_status_shows_the_unavailable_axis_and_other_controls_in_five_languages(self):
        from shadowplayer_worker.practice.visual_play import (
            _teach_input_status_source, _teach_input_status_text,
        )

        ordinary_warning = "pointer: unavailable (OSError)"
        source = _teach_input_status_source({
            "Brake pedal": "connected (selected axis unavailable; six-axis limit; "
            "extra axes unavailable) · Linux joystick slot 2",
            "Game controller": "connected (six-axis limit; extra axes unavailable) · Linux joystick slot 2",
            "pointer": "unavailable (OSError)",
        })
        english = (
            "Input status · Brake pedal: connected (selected axis unavailable; six-axis limit; "
            "extra axes unavailable) · Linux joystick slot 2 · Game controller: connected "
            "(six-axis limit; extra axes unavailable) · Linux joystick slot 2"
        )
        traditional = (
            "輸入狀態 · 煞車踏板: 已連線（所選軸不可用；最多支援六軸，額外軸不可用）"
            " · Linux 搖桿插槽 2 · 遊戲控制器: 已連線（最多支援六軸；額外軸不可用）"
            " · Linux 搖桿插槽 2"
        )
        simplified = (
            "输入状态 · 制动踏板: 已连接（所选轴不可用；最多支持六轴，额外轴不可用）"
            " · Linux 摇杆插槽 2 · 游戏控制器: 已连接（最多支持六轴；额外轴不可用）"
            " · Linux 摇杆插槽 2"
        )
        for code, value in {
            "en-US": english, "en-GB": english, "zh-HK": traditional,
            "zh-TW": traditional, "zh-CN": simplified,
        }.items():
            with self.subTest(code=code):
                self.assertEqual(_teach_input_status_text(source, code),
                                 value + " · " + ordinary_warning)
        self.assertIsNone(_teach_input_status_source({}))
        idle = "Inputs released. Selected sources are idle until a focused Teach round starts."
        self.assertEqual(_teach_input_status_text(idle, "en-US"), idle)

    # OpenAI-Codex_SourceCode04
    def test_teach_partial_controller_status_without_backend_detail_in_five_languages(self):
        from shadowplayer_worker.practice.visual_play import (
            _teach_input_status_source, _teach_input_status_text,
        )

        english = ("Input status", "Brake pedal", "connected (selected axis unavailable)",
                   "WinMM slot", "Linux joystick slot")
        traditional = ("輸入狀態", "煞車踏板", "已連線（所選軸不可用）", "WinMM 插槽", "Linux 搖桿插槽")
        simplified = ("输入状态", "制动踏板", "已连接（所选轴不可用）", "WinMM 插槽", "Linux 摇杆插槽")
        for code, (prefix, name, reason, winmm, linux) in {
            "en-US": english, "en-GB": english, "zh-HK": traditional,
            "zh-TW": traditional, "zh-CN": simplified,
        }.items():
            for slot, expected_slot in (("WinMM slot", winmm), ("Linux joystick slot", linux)):
                with self.subTest(code=code, slot=slot):
                    source = _teach_input_status_source({
                        "Brake pedal": f"connected (selected axis unavailable) · {slot} 2",
                    })
                    self.assertEqual(_teach_input_status_text(source, code),
                                     f"{prefix} · {name}: {reason} · {expected_slot} 2")

    def test_teach_pointer_recovery_messages_refresh_in_five_languages(self):
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.devices.input_devices import PEN_RECONNECT_STATUS, TOUCHSCREEN_RECONNECT_STATUS
        from shadowplayer_worker.practice.visual_play import _teach_input_status_source, _teach_input_status_text

        english = ("Input status", PEN_RECONNECT_STATUS, TOUCHSCREEN_RECONNECT_STATUS)
        traditional = (
            "輸入狀態",
            "觸控筆已中斷連線。請重新連接，再開始新的示範教學回合。",
            "觸控螢幕已中斷連線。請重新連接，再開始新的示範教學回合。",
        )
        simplified = (
            "输入状态",
            "触控笔已断开连接。请重新连接，再开始新的示范教学回合。",
            "触摸屏已断开连接。请重新连接，再开始新的示范教学回合。",
        )
        other = "pointer: unavailable (OSError)"
        unknown = f"unrelated: {TOUCHSCREEN_RECONNECT_STATUS}"
        normal = "stylus: Stylus input is limited to the focused canvas."

        def source_for(stylus):
            return _teach_input_status_source({
                "pointer": "unavailable (OSError)", "stylus": stylus,
                "touchscreen": TOUCHSCREEN_RECONNECT_STATUS, "unrelated": TOUCHSCREEN_RECONNECT_STATUS,
            })

        disconnected = source_for(PEN_RECONNECT_STATUS)
        recovered = source_for("Stylus input is limited to the focused canvas.")
        for code, (prefix, pen, touch) in {
            "en-US": english, "en-GB": english, "zh-HK": traditional,
            "zh-TW": traditional, "zh-CN": simplified,
        }.items():
            with (
                self.subTest(code=code),
                patch.object(display_language, "current", return_value=code),
                patch.object(training_ui, "training_font", return_value=("Test", 11)),
            ):
                label, source = Widget(), FakeStringVar(value=disconnected)
                training_ui.bind_training_variable(label, source, renderer=_teach_input_status_text)
                displayed = label.options["textvariable"]
                self.assertEqual(displayed.get(), " · ".join((prefix, other, pen, touch, unknown)))
                self.assertEqual(source.get(), disconnected)
                source.set(recovered)
                self.assertEqual(displayed.get(), " · ".join((prefix, other, normal, touch, unknown)))

    # OpenAI-Codex_SourceCode01
    def test_teach_guidance_uses_the_actual_start_and_export_controls(self):
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.practice.visual_play import embedded_learning_guide

        ready_source = "Ready to choose a Teach round on the in-app canvas."
        guide_source = embedded_learning_guide("Teach")
        english_ready = "Choose Start Teach to begin a round on the in-app canvas."
        english_export = (
            "In Learning data, select Learning data or Model (included in learning ZIP), "
            "then choose Export selected… before closing the app to keep a local copy."
        )
        traditional_ready = "請選擇「開始示範教學」，在 App 內畫布開始一個回合。"
        traditional_export = (
            "關閉 App 前，請在學習資料頁面勾選「學習資料」或「模型（包含於學習 ZIP）」，"
            "然後選擇「匯出已選取項目…」以保留本機副本。"
        )
        expected = {
            "en-US": (english_ready, english_export),
            "en-GB": (english_ready, english_export),
            "zh-HK": (traditional_ready, traditional_export),
            "zh-TW": (traditional_ready, traditional_export),
            "zh-CN": (
                "请选择“开始示范教学”，在 App 内画布开始一轮。",
                "关闭 App 前，请在学习数据页面勾选“学习数据”或“模型（包含于学习 ZIP）”，"
                "然后选择“导出已选择项…”以保留本地副本。",
            ),
        }
        for code, (ready_text, export_text) in expected.items():
            with self.subTest(code=code):
                ready = training_ui.training_text(ready_source, code)
                self.assertEqual(ready, ready_text)
                self.assertIn(training_ui.training_text("Start Teach", code), ready)
                guide = training_ui.training_text(guide_source, code)
                self.assertTrue(guide.endswith(export_text))
                for source in ("Learning data", "Model (included in learning ZIP)", "Export selected…"):
                    self.assertIn(display_language.text(source, code), export_text)

    def test_home_zip_guide_explains_why_playstyle_export_cannot_start_in_five_languages(self):
        # OpenAI-Codex_SourceCode01
        reasons = (
            ("Train a PlayStyle model in Teach, or load a compatible learning ZIP.", "PlayStyle"),
            ("Select Learning data or Model to include PlayStyle in the ZIP.", "PlayStyle"),
            ("Load a compatible Temporal ZIP, or manually select PlayStyle in Imitate before exporting.", "Temporal"),
            ("The current PlayStyle samples could not be verified for export.", "PlayStyle"),
        )
        for source, retained_term in reasons:
            for code in ("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN"):
                with self.subTest(source=source, code=code):
                    message = training_ui.training_text(source, code)
                    self.assertIn(retained_term, message)
                    if code.startswith("zh-"):
                        self.assertNotEqual(message, source)
                        self.assertTrue(any("\u3400" <= character <= "\u9fff" for character in message))
                    else:
                        self.assertEqual(message, source)

    def test_score_labels_translate_without_changing_measured_values(self):
        source = "Human    12/3  •  42 px\nTeach    No completed round\nImitation    1/0  •  7 px"
        expected = {
            "en-US": "Manual    12/3  •  42 px\nTeach    No completed round\nImitate    1/0  •  7 px",
            "en-GB": "Manual    12/3  •  42 px\nTeach    No completed round\nImitate    1/0  •  7 px",
            "zh-HK": "手動    12/3  •  42 px\n示範教學    沒有已完成回合\n模仿    1/0  •  7 px",
            "zh-TW": "手動    12/3  •  42 px\n示範教學    沒有已完成回合\n模仿    1/0  •  7 px",
            "zh-CN": "手动    12/3  •  42 px\n示范教学    没有已完成回合\n模仿    1/0  •  7 px",
        }
        for code, text in expected.items():
            with self.subTest(code=code):
                self.assertEqual(training_ui.training_score_text(source, code), text)

    def test_replacement_prompt_preserves_sample_count_in_five_languages(self):
        source = ("Starting a new Teach round clears the current {0} in-memory samples and model. "
                  "Export the learning ZIP first if you want to keep them.")
        expected = {
            "en-US": "Starting a new Teach round clears the current 12 in-memory samples and model. Export the learning ZIP first if you want to keep them.",
            "en-GB": "Starting a new Teach round clears the current 12 in-memory samples and model. Export the learning ZIP first if you want to keep them.",
            "zh-HK": "開始新的示範教學回合會清除目前記憶體中的 12 個樣本及模型。如要保留，請先匯出學習 ZIP。",
            "zh-TW": "開始新的示範教學回合會清除目前記憶體中的 12 個樣本和模型。如要保留，請先匯出學習 ZIP。",
            "zh-CN": "开始新的示范教学回合会清除当前内存中的 12 个样本和模型。如需保留，请先导出学习 ZIP。",
        }
        for code, text in expected.items():
            with self.subTest(code=code):
                template = training_ui.training_text(source, code)
                self.assertEqual(template.format(12), text)
                self.assertEqual(template.format(0), text.replace(" 12 ", " 0 "))

    def test_teach_first_sample_warning_and_empty_round_use_complete_copy_in_five_languages(self):
        # OpenAI-Codex_SourceCode01
        from shadowplayer_worker.app import display_language as language

        warning = (
            "When this Teach round records its first sample, it will replace the current {0} "
            "in-memory samples and model. Export the learning ZIP first if you want to keep them."
        )
        completion = (
            "Round complete. The score shows catches for this round. "
            "No validated demonstration was recorded. The current model was kept."
        )
        expected = {
            "en-US": (warning, completion),
            "en-GB": (warning, completion),
            "zh-HK": (
                "本次示範教學回合記錄首個樣本時，會取代目前記憶體中的 {0} 個樣本及模型。如要保留，請先匯出學習 ZIP。",
                "回合完成。本回合分數顯示接住的數量。沒有記錄到經核實的示範。已保留目前模型。",
            ),
            "zh-TW": (
                "本次示範教學回合記錄第一個樣本時，會取代目前記憶體中的 {0} 個樣本和模型。若要保留，請先匯出學習 ZIP。",
                "回合完成。本回合分數顯示接住的數量。未記錄任何通過驗證的示範。已保留目前模型。",
            ),
            "zh-CN": (
                "本次示范教学回合记录第一个样本时，将替换当前内存中的 {0} 个样本和模型。如需保留，请先导出学习 ZIP。",
                "回合完成。本回合分数显示接住的数量。未记录任何通过验证的示范。已保留当前模型。",
            ),
        }
        self.assertIn(warning, language.MESSAGES)
        self.assertIn(completion, language.MESSAGES)
        for code, (warning_copy, completion_copy) in expected.items():
            with self.subTest(language=code):
                translated_warning = training_ui.training_text(warning, code)
                self.assertEqual(translated_warning, warning_copy)
                self.assertEqual(language.text(warning, code), warning_copy)
                self.assertEqual(translated_warning.count("{0}"), 1)
                for count in (0, 12):
                    self.assertEqual(
                        translated_warning.format(count), warning_copy.replace("{0}", str(count))
                    )
                self.assertEqual(training_ui.training_text(completion, code), completion_copy)
                self.assertEqual(language.text(completion, code), completion_copy)

    def test_embedded_untrained_teach_status_uses_localized_reason_and_next_action(self):
        # OpenAI-Codex_SourceCode03: render the production summary in the real status binding.
        from shadowplayer_worker.app import display_language
        from shadowplayer_worker.learning.play_style import PlayStyle
        from shadowplayer_worker.practice.visual_play import embedded_untrained_teach_summary

        english = {
            "completion": "Round complete. The score shows catches for this round. PlayStyle is not ready.",
            "count_reason": "PlayStyle is untrained. {0} of at least {1} examples are recorded.",
            "action_reason": "PlayStyle needs at least two different actions.",
            "fallback_reason": "PlayStyle has no trained model yet.",
            "keep_samples": "Keep your samples. Choose Start supplementary Teach… to add varied actions, then review the round.",
            "capacity": "The sample limit is reached. Review your samples in Learning data before recording again.",
        }
        hong_kong = {
            "completion": "回合完成。本回合分數顯示接住的數量。PlayStyle 尚未就緒。",
            "count_reason": "PlayStyle 尚未訓練。已記錄 {0} 筆示例，至少需要 {1} 筆。",
            "action_reason": "PlayStyle 至少需要兩種不同的動作。",
            "fallback_reason": "PlayStyle 仍未有已訓練的模型。",
            "keep_samples": "保留現有樣本。選擇「開始補充示範教學…」記錄不同動作，再覆核該回合。",
            "capacity": "樣本數量已達上限。再次記錄前，請先在「學習資料」覆核樣本。",
        }
        taiwan = {
            "completion": "回合完成。本回合分數顯示接住的數量。PlayStyle 尚未就緒。",
            "count_reason": "PlayStyle 尚未訓練。已記錄 {0} 筆範例，至少需要 {1} 筆。",
            "action_reason": "PlayStyle 至少需要兩種不同的動作。",
            "fallback_reason": "PlayStyle 目前還沒有已訓練的模型。",
            "keep_samples": "保留現有樣本。選擇「開始補充示範教學…」記錄不同動作，再覆核該回合。",
            "capacity": "樣本數已達上限。再次記錄前，請先到「學習資料」檢閱樣本。",
        }
        simplified = {
            "completion": "回合完成。本回合分数显示接住的数量。PlayStyle 尚未就绪。",
            "count_reason": "PlayStyle 尚未训练。已记录 {0} 条示例，至少需要 {1} 条。",
            "action_reason": "PlayStyle 至少需要两种不同的动作。",
            "fallback_reason": "PlayStyle 仍没有已训练的模型。",
            "keep_samples": "保留现有样本。选择“开始补充示范教学…”记录不同动作，再复核该回合。",
            "capacity": "样本数量已达上限。再次记录前，请先在“学习数据”复核样本。",
        }
        minimum = 12
        self.assertEqual(PlayStyle.MIN_SAMPLES, minimum)
        cases = (
            (1, False, "count_reason", "keep_samples"),
            (11, False, "count_reason", "keep_samples"),
            (minimum, False, "action_reason", "keep_samples"),
            (PlayStyle.CAPACITY, False, "action_reason", "capacity"),
            (minimum, True, "fallback_reason", "keep_samples"),
        )
        summaries = []
        for count, varied, reason, next_step in cases:
            policy = PlayStyle()
            for index in range(count):
                action = 1 if not varied or index % 2 else -1
                policy.record(index, 1, 1, action)
            if not varied:
                self.assertFalse(policy.train())
            self.assertFalse(policy.ready)
            before = policy.recorded_samples()
            raw = embedded_untrained_teach_summary(policy)
            self.assertEqual(raw.splitlines(), [
                english["completion"], english[reason].format(count, minimum), english[next_step],
            ])
            self.assertEqual(policy.recorded_samples(), before)
            self.assertFalse(policy.ready)
            summaries.append((count, reason, next_step, raw))

        for code, localized in (
            ("en-US", english), ("en-GB", english), ("zh-HK", hong_kong),
            ("zh-TW", taiwan), ("zh-CN", simplified),
        ):
            with (
                self.subTest(language=code),
                patch.object(display_language, "current", return_value=code),
                patch.object(training_ui, "training_font", return_value=("Test", 11)),
            ):
                widget, source = Widget(), FakeStringVar()
                training_ui.bind_training_variable(widget, source)
                display = widget.options["textvariable"]
                self.assertIn(training_ui.training_text("Start supplementary Teach…", code), localized["keep_samples"])
                self.assertIn(training_ui.training_text("Learning data", code), localized["capacity"])
                for count, reason, next_step, raw in summaries:
                    with self.subTest(count=count, reason=reason):
                        source.set(raw)
                        expected = "\n".join((
                            localized["completion"], localized[reason].format(count, minimum), localized[next_step],
                        ))
                        self.assertEqual(display.get(), expected)
                        self.assertEqual(source.get(), raw)
                        self.assertNotIn("Return to Teach", display.get())

    def test_untrained_replacement_warning_translates_before_inserting_sample_count(self):
        warning = (
            "When this Teach round records its first sample, it will replace all {0} in-memory samples. "
            "You cannot export this untrained model as a learning ZIP. Cancel to keep your samples."
        )
        for code, expected in (
            ("en-US", warning),
            ("en-GB", warning),
            ("zh-HK", "本次示範教學回合記錄首個樣本時，會取代記憶體中全部 {0} 筆樣本。此未經訓練的模型無法匯出為學習 ZIP。選擇取消可保留樣本。"),
            ("zh-TW", "本次示範教學回合記錄第一個樣本時，會取代記憶體中的全部 {0} 筆樣本。此未訓練模型無法匯出為學習 ZIP。選擇取消即可保留樣本。"),
            ("zh-CN", "本次示范教学回合记录第一个样本时，将替换内存中的全部 {0} 条样本。此未训练模型无法导出为学习 ZIP。选择取消以保留样本。"),
        ):
            with self.subTest(language=code):
                translated = training_ui.training_text(warning, code)
                self.assertEqual(translated, expected)
                self.assertEqual(translated.count("{0}"), 1)
                self.assertIn(training_ui.training_text("Cancel", code), translated)
                for count in (1, 11, 12, 2048):
                    self.assertEqual(translated.format(count), expected.replace("{0}", str(count)))

    def test_unsaved_learning_close_copy_in_all_five_languages(self):
        # OpenAI-Codex_SourceCode02
        from string import Formatter

        from shadowplayer_worker.app import display_language as language

        sources = (
            "Unsaved learning data",
            "Closing ShadowPlayer will discard the following data.",
            "Samples in the unsaved demonstration — {0}",
            "This demonstration is not trained yet. Return to Teach to review it.",
            "The saved ZIP does not include the current Temporal model.",
            "The saved ZIP does not include the current round status or AI annotation modes.",
            "A Teach round is waiting for review.",
            "A Teach round is still in progress.",
            "ShadowPlayer could not verify whether the current learning data was saved.",
            "Choose Cancel to keep working or OK to discard and close.",
        )
        expected = {
            "en-GB": sources,
            "en-US": sources,
            "zh-HK": (
                "未儲存的學習資料",
                "關閉 ShadowPlayer 將捨棄以下資料。",
                "未儲存示範的樣本數 — {0}",
                "此示範尚未用於訓練。請返回「示範教學」覆核。",
                "已儲存的 ZIP 不包含目前的 Temporal 模型。",
                "已儲存的 ZIP 不包含目前的回合狀態或 AI 標註模式。",
                "有一個示範教學回合等待覆核。",
                "有一個示範教學回合仍在進行中。",
                "ShadowPlayer 未能核實目前的學習資料是否已儲存。",
                "選擇「取消」以繼續操作，或選擇「確定」以捨棄資料並關閉。",
            ),
            "zh-TW": (
                "未儲存的學習資料",
                "關閉 ShadowPlayer 將捨棄以下資料。",
                "未儲存示範的樣本數 — {0}",
                "此示範尚未用於訓練。請返回「示範教學」審閱。",
                "已儲存的 ZIP 不包含目前的 Temporal 模型。",
                "已儲存的 ZIP 不包含目前的回合狀態或 AI 標註模式。",
                "有一個示範教學回合等待審閱。",
                "有一個示範教學回合仍在進行中。",
                "ShadowPlayer 無法確認目前的學習資料是否已儲存。",
                "選擇「取消」以繼續操作，或選擇「確定」以捨棄資料並關閉。",
            ),
            "zh-CN": (
                "未保存的学习数据",
                "关闭 ShadowPlayer 将丢弃以下数据。",
                "未保存示范的样本数 — {0}",
                "此示范尚未用于训练。请返回“示范教学”复核。",
                "已保存的 ZIP 不包含当前的 Temporal 模型。",
                "已保存的 ZIP 不包含当前的回合状态或 AI 标注模式。",
                "有一个示范教学回合等待复核。",
                "有一个示范教学回合仍在进行中。",
                "ShadowPlayer 无法验证当前的学习数据是否已保存。",
                "选择“取消”以继续操作，或选择“确定”以丢弃数据并关闭。",
            ),
        }
        buttons = {
            "en-GB": ("Cancel", "OK"),
            "en-US": ("Cancel", "OK"),
            "zh-HK": ("取消", "確定"),
            "zh-TW": ("取消", "確定"),
            "zh-CN": ("取消", "确定"),
        }
        self.assertTrue(all(source in language.MESSAGES for source in sources))
        formatter = Formatter()
        for code, expected_lines in expected.items():
            with self.subTest(language=code):
                translated = tuple(language.text(source, code) for source in sources)
                self.assertEqual(translated, expected_lines)
                for index, template in enumerate(translated):
                    placeholders = [
                        (name, spec, conversion)
                        for _text, name, spec, conversion in formatter.parse(template)
                        if name is not None
                    ]
                    self.assertEqual(placeholders, [("0", "", None)] if index == 2 else [])
                for count in (1, 12):
                    body = "\n".join(line.format(count) for line in translated[1:])
                    self.assertEqual(body, "\n".join(expected_lines[1:]).replace("{0}", str(count)))
                cancel, ok = buttons[code]
                self.assertEqual(language.text("Cancel", code), cancel)
                self.assertIn(cancel, translated[-1])
                self.assertIn(ok, translated[-1])

    def test_visual_project_close_warnings_keep_counts_and_uncertainty_separate(self):
        # OpenAI-Codex_SourceCode05
        from string import Formatter

        from shadowplayer_worker.app import display_language as language, locale_practice

        sources = (
            "Visual teaching projects with unsaved changes — {0}",
            "Examples in those projects — {0}",
            "ShadowPlayer could not verify whether the visual teaching projects were saved.",
        )
        expected = {
            "en-GB": sources,
            "en-US": sources,
            "zh-HK": (
                "有未儲存變更的視覺教學專案數 — {0}",
                "這些專案的範例總數 — {0}",
                "ShadowPlayer 未能核實視覺教學專案是否已儲存。",
            ),
            "zh-TW": (
                "有未儲存變更的視覺教學專案數 — {0}",
                "這些專案的範例總數 — {0}",
                "ShadowPlayer 無法確認視覺教學專案是否已儲存。",
            ),
            "zh-CN": (
                "有未保存更改的视觉教学项目数 — {0}",
                "这些项目的示例总数 — {0}",
                "ShadowPlayer 无法验证视觉教学项目是否已保存。",
            ),
        }
        keys = tuple(locale_practice.MESSAGES)
        footer = keys.index("Choose Cancel to keep working or OK to discard and close.")
        self.assertEqual(keys[footer - len(sources):footer], sources)
        self.assertTrue(all(source in language.MESSAGES for source in sources))
        formatter = Formatter()
        for code, expected_lines in expected.items():
            with self.subTest(language=code):
                translated = tuple(language.text(source, code) for source in sources)
                self.assertEqual(translated, expected_lines)
                fields = tuple(
                    [(name, spec, conversion) for _, name, spec, conversion in formatter.parse(line)
                     if name is not None]
                    for line in translated
                )
                self.assertEqual(fields, ([("0", "", None)], [("0", "", None)], []))
                for projects, examples in ((0, 0), (1, 12), (2, 2048)):
                    self.assertEqual(
                        (translated[0].format(projects), translated[1].format(examples)),
                        (expected_lines[0].replace("{0}", str(projects)),
                         expected_lines[1].replace("{0}", str(examples))),
                    )
                self.assertEqual(translated[2].format(), expected_lines[2])


    def test_variable_refresh_keeps_english_source_and_disposes_trace(self):
        from shadowplayer_worker.app import display_language as language

        source = FakeStringVar(value="Start Teach")
        widget = Widget()
        original = language.current()
        try:
            language.select("en-US")
            with patch.object(training_ui, "training_font", return_value=("Test", 11)):
                training_ui.bind_training_variable(widget, source)
                display = widget.options["textvariable"]
                language.select("zh-HK")
                widget._shadowplayer_refresh_choice_labels("zh-HK")
                self.assertEqual(display.get(), "開始示範教學")
                self.assertEqual(source.get(), "Start Teach")
                source.set("Start Teach\nKeyboard only. Additional device inputs are off.")
                self.assertEqual(display.get(), "開始示範教學\n只使用鍵盤。其他裝置輸入已關閉。")
                source.set("Start Imitate")
                self.assertEqual(display.get(), "開始模仿")
                language.select("en-US")
                widget._shadowplayer_refresh_choice_labels("en-US")
                self.assertEqual(display.get(), "Start Imitate")
                widget.bindings["<Destroy>"][0][0](SimpleNamespace(widget=widget))
                self.assertEqual(source.traces, {})
        finally:
            language.select(original)

if __name__ == "__main__":
    unittest.main()
