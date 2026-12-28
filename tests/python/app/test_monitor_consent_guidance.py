"""Headless checks for the retained Vision consent guide. OpenAI-Codex_SourceCode02."""

import ast
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import scope_preview


def _callbacks(*names, nonlocals_as_globals=()):
    source = Path(scope_preview.__file__)
    module = ast.parse(source.read_text(encoding="utf-8"))
    main = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == "main")
    functions = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
    selected = [functions[name] for name in names]
    for function in selected:
        if function.name in nonlocals_as_globals:
            function.body = [
                ast.copy_location(ast.Global(names=node.names), node) if isinstance(node, ast.Nonlocal) else node
                for node in function.body
            ]
    return compile(ast.Module(body=selected, type_ignores=[]), str(source), "exec")


class _Window:
    def __init__(self):
        self.focus = None
        self.grab = None
        self.stack = (".",)
        self.jobs = {}
        self.serial = 0
        self.tk = SimpleNamespace(splitlist=lambda result: result, call=lambda *_args: self.stack)

    def __str__(self):
        return "."

    def winfo_viewable(self):
        return True

    def grab_current(self):
        return self.grab

    def focus_displayof(self):
        return self.focus

    def after_idle(self, callback):
        self.serial += 1
        self.jobs[self.serial] = callback
        return self.serial

    def after_cancel(self, token):
        del self.jobs[token]

    def idle(self):
        pending, self.jobs = tuple(self.jobs.values()), {}
        for callback in pending:
            callback()


def _return_fixture():
    root = _Window()
    opener = Mock(winfo_toplevel=Mock(return_value=root), winfo_viewable=Mock(return_value=True))
    navigation = Mock(winfo_toplevel=Mock(return_value=root), winfo_viewable=Mock(return_value=True))
    toggle = Mock(winfo_toplevel=Mock(return_value=root), winfo_viewable=Mock(return_value=True))
    root.focus = opener
    config = SimpleNamespace(provider="openrouter", modality="vision")
    frame, photo = SimpleNamespace(width=480, height=300, size=(480, 300)), object()
    consent = Mock(get=Mock(return_value=False))
    checkbutton = Mock(instate=Mock(return_value=True))
    viewport = Mock(canvasx=Mock(return_value=0), canvasy=Mock(return_value=960))
    mask_cancel = Mock(winfo_viewable=Mock(return_value=True), instate=Mock(return_value=True))
    picker = Mock(current=Mock(return_value=-1), get=Mock(return_value=""),
                  winfo_viewable=Mock(return_value=True), instate=Mock(return_value=True))
    env = vars(scope_preview).copy()

    def show_page(page):
        env["active_page"] = page
        env["frame_search_page_revision"] += 1
        root.focus = navigation

    env.update(
        root=root, tk=SimpleNamespace(TclError=type("TclError", (Exception,), {})),
        active_page="ai_assist", frame_search_shutdown=False, close_confirmation_active=[False],
        frame_search_page_revision=9, monitor_vision_return_job=[None],
        desktop_shell=SimpleNamespace(nav_buttons={"monitor": navigation}, _nav_toggle=toggle),
        show_page=Mock(side_effect=show_page), monitor_scroll_canvas=viewport,
        vision_scope_review_check=checkbutton, vision_scope_reviewed=consent,
        monitor_vision_consent_is_visible=Mock(return_value=True), update_monitor_vision_consent_hint=Mock(),
        reveal_monitor_keyboard_focus=Mock(), status=Mock(), picker=picker,
        ai_config=config, ai_local_model_proof=None,
        ai_worker_busy=False, ai_review_busy=False, historical_review_busy=False,
        frame=frame, photo=photo, target=object(), source_label="synthetic",
        source_rect=(0, 0, 480, 300), source_size=(480, 300), vision_masks=[(0, 0, 8, 8)],
        preview_running=False, crop_mode=False, mask_mode=False, mask_selection_generation=0, start=None,
        visual_scope_generation=3, visual_frame_id=4, visual_frame_captured_at_ms=100,
        visual_scope_mode="selected_window", visual_scope_display_geometry=None, frame_timestamp="synthetic",
        vision_review_rendered_frame=(id(frame), 4), _current_visual_source_is_current=Mock(return_value=True),
        monitor_tools=SimpleNamespace(open=False, toggle=Mock()), mask_cancel_button=mask_cancel,
    )
    env["monitor_tools"].toggle.invoke.side_effect = lambda: setattr(env["monitor_tools"], "open", True)
    exec(_callbacks(
        "open_monitor_from_ai_scope", "monitor_vision_return_ready", "schedule_monitor_vision_return",
        "cancel_monitor_vision_return", "vision_review_image_problem", "retained_scope_snapshot",
        "retained_scope_snapshot_is_current", "retained_scope_source_is_current",
    ), env)
    return root, env, navigation


def _bounds_widget(bounds, offset):
    left, top, width, height = bounds
    return SimpleNamespace(
        winfo_ismapped=lambda: True, winfo_exists=lambda: True,
        winfo_rootx=lambda: left - offset[0], winfo_rooty=lambda: top - offset[1],
        winfo_width=lambda: width, winfo_height=lambda: height,
        canvasx=lambda x: x, canvasy=lambda y: y,
    )


class MonitorConsentGuidanceTests(unittest.TestCase):
    # OpenAI-Codex_SourceCode05: keep capture consent separate from unavailable AI.
    def test_unavailable_ai_copy_preserves_capture_warnings(self):
        from shadowplayer_worker.app import monitor_ui

        messages = ("AI assist is unavailable. No local or cloud model requests are sent.", "AI assist is unavailable. No local or cloud model requests are sent.", "AI 輔助尚未開放，不會傳送本機或雲端模型要求。", "AI 輔助尚未開放，不會傳送本機或雲端模型請求。", "AI 辅助暂未开放，不会发送本地或云端模型请求。")
        hints = ("Review the retained frame locally. Masks are optional. AI assist is unavailable. No local or cloud model requests are sent.", "Review the retained frame locally. Masks are optional. AI assist is unavailable. No local or cloud model requests are sent.", "請在本機檢視保留的畫格。遮罩為選用。AI 輔助尚未開放，不會傳送本機或雲端模型要求。", "請在本機檢視保留的影格。遮罩為選用。AI 輔助尚未開放，不會傳送本機或雲端模型請求。", "请在本地检查保留的画面。遮罩为可选。AI 辅助暂未开放，不会发送本地或云端模型请求。")
        for index, code in enumerate(("en-US", "en-GB", "zh-HK", "zh-TW", "zh-CN")):
            with self.subTest(code=code):
                self.assertEqual(monitor_ui.text("ai", code), messages[index])
                self.assertEqual(monitor_ui.text("vision_consent_hint", code), hints[index])
                window = monitor_ui.text("window_prompt", code, "Sample window", 42)
                self.assertIn("Sample window", window)
                self.assertIn("42", window)
                self.assertTrue(window.endswith(messages[index]))
                self.assertTrue(monitor_ui.text("region_prompt", code).endswith(messages[index]))
    def test_explicit_return_reveals_once_without_moving_focus_or_approving(self):
        root, env, navigation = _return_fixture()
        expected = env["retained_scope_snapshot"]()
        env["open_monitor_from_ai_scope"]()
        env["show_page"].assert_called_once_with("monitor")
        self.assertIs(root.focus, navigation)
        env["reveal_monitor_keyboard_focus"].assert_not_called()
        self.assertEqual(len(root.jobs), 1)
        (queued,) = root.jobs.values()
        root.idle()
        queued()  # An already delivered callback must remain inert.
        env["reveal_monitor_keyboard_focus"].assert_called_once_with(vision_consent=True, vision_guidance=True)
        env["update_monitor_vision_consent_hint"].assert_called_once_with(True)
        self.assertTrue(env["retained_scope_snapshot_is_current"](expected))
        self.assertEqual(env["monitor_vision_return_job"], [None])
        self.assertFalse(env["preview_running"])
        self.assertIs(root.focus, navigation)
        self.assertFalse(env["vision_scope_reviewed"].get())
        for control in (navigation, env["vision_scope_review_check"], env["picker"]):
            control.focus_set.assert_not_called()
            control.invoke.assert_not_called()
        env["vision_scope_reviewed"].set.assert_not_called()
        env["monitor_tools"].toggle.invoke.assert_not_called()

    def test_stale_window_scope_or_explicit_cancel_prevents_the_queued_reveal(self):
        for case in ("page", "frame", "mask", "revoked source", "configuration", "focus",
                     "focus returned", "dialog", "scroll", "already consented", "Escape or Stop", "unmapped"):
            with self.subTest(case=case):
                root, env, navigation = _return_fixture()
                env["open_monitor_from_ai_scope"]()
                self.assertEqual(len(root.jobs), 1)
                (queued,) = root.jobs.values()
                if case == "page":
                    env["frame_search_page_revision"] += 1
                elif case == "frame":
                    env["visual_frame_id"] += 1
                elif case == "mask":
                    env["vision_masks"].append((8, 8, 16, 16))
                elif case == "revoked source":
                    env["_current_visual_source_is_current"].return_value = False
                elif case == "configuration":
                    env["ai_config"] = SimpleNamespace(provider="openrouter", modality="vision")
                elif case == "focus":
                    root.focus = None
                elif case == "focus returned":
                    env["cancel_monitor_vision_return"](SimpleNamespace(widget=navigation))
                    self.assertFalse(root.jobs)
                    self.assertIs(root.focus, navigation)
                elif case == "dialog":
                    root.grab = object()
                elif case == "scroll":
                    env["monitor_scroll_canvas"].canvasy.return_value += 24
                elif case == "already consented":
                    env["vision_scope_reviewed"].get.return_value = True
                elif case == "Escape or Stop":
                    env["frame"] = env["photo"] = None
                    env["visual_scope_generation"] += 1
                else:
                    env["cancel_monitor_vision_return"](SimpleNamespace(widget=env["monitor_scroll_canvas"]))
                    self.assertFalse(root.jobs)
                root.idle()
                queued()
                env["reveal_monitor_keyboard_focus"].assert_not_called()
                env["update_monitor_vision_consent_hint"].assert_not_called()
                env["vision_scope_reviewed"].set.assert_not_called()
                self.assertEqual(env["monitor_vision_return_job"], [None])

    def test_invalid_render_and_unavailable_pixels_keep_navigation_only(self):
        for override in ({"vision_review_rendered_frame": None}, {"vision_masks": [(0, 0, 480, 300)]},
                         {"preview_running": True}, {"crop_mode": True}):
            with self.subTest(override=override):
                root, env, navigation = _return_fixture()
                env.update(override)
                env["open_monitor_from_ai_scope"]()
                env["show_page"].assert_called_once_with("monitor")
                self.assertIs(root.focus, navigation)
                self.assertFalse(root.jobs)
                env["reveal_monitor_keyboard_focus"].assert_not_called()
                env["vision_scope_reviewed"].set.assert_not_called()

    def test_clipped_image_does_not_publish_the_hint_as_if_it_were_visible(self):
        root, env, _navigation = _return_fixture()
        env["monitor_vision_consent_is_visible"].return_value = False
        env["open_monitor_from_ai_scope"]()
        root.idle()
        env["reveal_monitor_keyboard_focus"].assert_called_once()
        env["update_monitor_vision_consent_hint"].assert_not_called()
        env["vision_scope_reviewed"].set.assert_not_called()

    def test_empty_picker_and_active_mask_keep_their_existing_handoffs(self):
        root, env, _navigation = _return_fixture()
        env.update(
            frame=None, photo=None, target=None, source_label=None, source_rect=None,
            source_size=None, visual_scope_mode=None, vision_masks=[],
        )
        env["open_monitor_from_ai_scope"]()
        env["picker"].focus_set.assert_called_once()
        self.assertFalse(root.jobs)
        env["vision_scope_reviewed"].set.assert_not_called()

        root, env, _navigation = _return_fixture()
        env["mask_mode"] = True
        env["open_monitor_from_ai_scope"]()
        root.idle()
        env["monitor_tools"].toggle.invoke.assert_called_once()
        env["mask_cancel_button"].focus_set.assert_called_once()
        env["reveal_monitor_keyboard_focus"].assert_not_called()
        env["vision_scope_reviewed"].set.assert_not_called()

    def test_narrow_viewport_prioritizes_the_prompt_and_visible_preview(self):
        origin = [0, 0]
        width, height = 480, 210
        region_width, region_height = 1250, 1900
        options = {"xscrollincrement": "24", "yscrollincrement": "24"}
        viewport = SimpleNamespace(
            winfo_exists=lambda: True, winfo_ismapped=lambda: True,
            winfo_width=lambda: width, winfo_height=lambda: height,
            winfo_rootx=lambda: 0, winfo_rooty=lambda: 0,
            bbox=lambda _tag: (0, 0, region_width, region_height),
            canvasx=lambda x: x + origin[0], canvasy=lambda y: y + origin[1],
            cget=options.__getitem__, configure=options.update,
            winfo_pixels=lambda value: int(value),
            xview_moveto=lambda fraction: origin.__setitem__(0, round(fraction * region_width)),
            yview_moveto=lambda fraction: origin.__setitem__(1, round(fraction * region_height)),
        )
        image = _bounds_widget((252, 790, 720, 420), origin)
        checkbox = _bounds_widget((252, 380, 540, 28), origin)
        slot = _bounds_widget((252, 678, 660, 108), origin)
        env = dict(
            active_page="monitor", monitor_focus_scroll_active=False, canvas=image, monitor_scroll_canvas=viewport,
            photo=SimpleNamespace(width=lambda: 480, height=lambda: 300),
            vision_scope_review_check=checkbox, monitor_vision_consent_slot=slot,
            monitor_vision_consent_label=SimpleNamespace(cget=lambda _key: "360"),
            visual_label_entry=None, visual_keyboard_focus_button=None,
            visual_mouse_strength_scale=None, visual_mouse_strength_button=None, visual_mouse_click_button=None,
            source_toggle=None, source_checkbuttons=(), tk=SimpleNamespace(TclError=type("TclError", (Exception,), {})),
        )
        exec(_callbacks("reveal_monitor_keyboard_focus", nonlocals_as_globals=("reveal_monitor_keyboard_focus",)), env)
        env["reveal_monitor_keyboard_focus"](vision_consent=True, vision_guidance=True)
        self.assertLessEqual(origin[0], 252)
        self.assertGreaterEqual(origin[0] + width, 612)
        self.assertLessEqual(origin[1], 678)
        self.assertGreaterEqual(origin[1] + height, 790 + height // 4)
        self.assertGreater(origin[1], 380)
        self.assertFalse(env["monitor_focus_scroll_active"])


if __name__ == "__main__":
    unittest.main()
