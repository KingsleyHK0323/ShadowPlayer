"""Headless proof of update consent across one isolated profile. OpenAI-Codex_SourceCode02."""

import ast
from functools import partial
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app import desktop_shell, display_language, scope_preview, update_service, update_ui
from shadowplayer_worker.privacy import linux_storage


class DialogClosedError(Exception):
    pass


class Scheduler:
    def __init__(self):
        self.pending = {}
        self.next_id = 0
        self.exists = True

    def winfo_exists(self):
        return self.exists

    def after(self, _delay, callback):
        self.next_id += 1
        self.pending[self.next_id] = callback
        return self.next_id

    def after_idle(self, callback):
        return self.after(0, callback)

    def after_cancel(self, token):
        del self.pending[token]

    def step(self):
        token = next(iter(self.pending))
        self.pending.pop(token)()


@unittest.skipUnless(sys.platform in ("win32", "linux"), "Requires supported desktop storage.")
class UpdatePermissionRoundTripTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = Path(scope_preview.__file__)
        module = ast.parse(path.read_text(encoding="utf-8"))
        main = next(node for node in module.body
                    if isinstance(node, ast.FunctionDef) and node.name == "main")
        functions = {node.name: node for node in main.body if isinstance(node, ast.FunctionDef)}
        settings = functions["open_settings"]
        settings_functions = {
            node.name: node for node in settings.body if isinstance(node, ast.FunctionDef)
        }
        close_button = next(node.value for node in settings.body
                            if isinstance(node, ast.Assign) and any(
                                isinstance(target, ast.Name) and target.id == "close_button"
                                for target in node.targets))
        close_command = next(keyword.value for keyword in close_button.keywords if keyword.arg == "command")
        factory = ast.parse(
            "def bind_callbacks():\n"
            "    persisted_language = None\n"
            "    return save_update_permission, save_settings, mark_update_choice\n"
        ).body[0]
        factory.body[1:1] = [
            functions["ensure_profile_write"], functions["persist_configured_preferences"],
            functions["persist_update_permission"],
            functions["save_update_permission"], functions["sync_ai_detail"],
            functions["refresh_ai_entry_guidance"], settings_functions["save_settings"],
            settings_functions["mark_update_choice"],
        ]
        factory.body[-1].value.elts.append(close_command)
        tree = ast.fix_missing_locations(ast.Module(body=[factory], type_ignores=[]))
        cls.callbacks = compile(tree, str(path), "exec")

    def setUp(self):
        self.prompt = Mock()
        self.dialogs = SimpleNamespace(askyesno=self.prompt, showwarning=Mock())
        self.service = Mock()
        self.service.check.return_value = None
        self.work = []
        self.enterContext(patch.dict(sys.modules, {"tkinter": SimpleNamespace(messagebox=self.dialogs)}))
        self.enterContext(patch.object(update_ui, "UpdateService", return_value=self.service))
        self.enterContext(patch.object(update_ui, "Thread", side_effect=self.queue_worker))
        self.present = self.enterContext(patch.object(update_ui, "open_update_dialog"))
        self.network = self.enterContext(patch.object(
            update_service.HttpTransport, "open", side_effect=AssertionError("Unexpected update transport"),
        ))
        self.launcher = self.enterContext(patch.object(
            update_service, "launch_installer", side_effect=AssertionError("Unexpected installer launch"),
        ))

    def tearDown(self):
        self.network.assert_not_called()
        self.launcher.assert_not_called()
        self.service.download.assert_not_called()
        self.service.install.assert_not_called()
        self.dialogs.showwarning.assert_not_called()
        self.present.assert_not_called()

    def queue_worker(self, *, target, daemon):
        self.assertIs(daemon, True)
        return SimpleNamespace(start=lambda: self.work.append(target))

    def profile_path(self):
        temporary = self.enterContext(TemporaryDirectory(prefix="shadowplayer-update-profile-"))
        profile = Path(temporary).resolve(strict=True)
        if sys.platform == "linux":
            config = {"XDG_CONFIG_HOME": str(profile / ".config")}
            _, path = scope_preview._platform_local_storage_paths(
                sys.platform, notice_path_factory=None,
                preferences_path_factory=scope_preview.app_preferences_path,
                linux_config_base_factory=partial(linux_storage.linux_config_base, environ=config),
                linux_state_directory_factory=partial(linux_storage.linux_state_directory, environ=config),
            )
            linux_storage.require_local_path(path)
        else:
            _, path = scope_preview._platform_local_storage_paths(
                sys.platform, notice_path_factory=None,
                preferences_path_factory=partial(scope_preview.app_preferences_path, str(profile)),
            )
        self.assertIsInstance(path, Path)
        self.assertTrue(path.is_relative_to(profile))
        return path

    def read_permission(self, path):
        return desktop_shell.load_update_permission(path, scope_preview.APP_PREFERENCE_SCHEMA)

    def bind(self, path, root, state, *, language_code="en-US", ai_available=True,
             profile_read_only=False, frozen_desktop=False, receipt_available=True):
        # OpenAI-Codex_SourceCode04: keep legacy AI rendering explicitly isolated.
        choice = Mock(get=Mock(return_value=state.permission is True))
        dialog = Mock()
        writer = Mock(wraps=scope_preview.save_app_preferences)
        mode = Mock(get=Mock(return_value="quick_links"))
        storage = Mock(get=Mock(return_value=False))
        languages = {"en-US": "English (US)"}
        ai_detail_text, ai_result_text = Mock(), Mock()
        ai_guidance = Mock(wraps=scope_preview.ai_entry_guidance)
        receipt = Mock(return_value=receipt_available)
        env = dict(
            profile_read_only=profile_read_only, frozen_desktop=frozen_desktop,
            ensure_upgrade_receipt=receipt,  # OpenAI-Codex_UpdateFix: model the profile gate.
            AI_ASSIST_AVAILABLE=ai_available,  # OpenAI-Codex_SourceCode04.
            sys=sys, Path=Path, preferences_file=None if profile_read_only else path,
            save_app_preferences=writer,
            linux_require_local_path=linux_storage.require_local_path,
            linux_ensure_private_directory=linux_storage.ensure_private_directory,
            _ensure_platform_state_directory=scope_preview._ensure_platform_state_directory,
            update_state=state, root=root, messagebox=self.dialogs,
            tk=SimpleNamespace(TclError=DialogClosedError),
            update_text=desktop_shell.update_text, update_failure_text=desktop_shell.update_failure_text,
            home_panel_mode=mode, home_storage_consent=storage, recent_learning_projects=[],
            language=SimpleNamespace(
                LANGUAGE_NAMES=languages, current=lambda: language_code, select=Mock(),
                text=partial(display_language.text, code=language_code),
            ),
            language_names=languages, display_language_choice=Mock(get=Mock(return_value=languages["en-US"])),
            _display_language_code_for_name=scope_preview._display_language_code_for_name,
            _apply_display_language_choice=scope_preview._apply_display_language_choice,
            language_controller=Mock(), update_choice=choice, update_changed=[False],
            HOME_PANEL_MODES=scope_preview.HOME_PANEL_MODES, mode=mode, consent=storage,
            linux_storage_disabled=False, home_feedback=Mock(), desktop_theme=Mock(),
            desktop_shell=Mock(), imitate_layout=Mock(), reflow_imitate_layout=Mock(),
            refresh_monitor_presentation=Mock(), show_home_panel=Mock(), dialog=dialog,
            # OpenAI-Codex_SourceCode04: supply the unconfigured AI views refreshed by Settings Save.
            ai_config=None, ai_local_model_proof=None, ai_model_selection_needed=[False],
            ai_entry_guidance=ai_guidance,
            ai_text=Mock(get=Mock(return_value="")), numeric_history_text=Mock(get=Mock(return_value="")),
            scene_category_history_text=Mock(get=Mock(return_value="")),
            ai_text_mode_copy=Mock(), ai_text_mode_label=Mock(winfo_manager=Mock(return_value="")),
            ai_detail_text=ai_detail_text, ai_result_text=ai_result_text,
            replace_text_contents=scope_preview.replace_text_contents,
        )
        exec(self.callbacks, env)
        permission, save, mark, close = env["bind_callbacks"]()
        return SimpleNamespace(
            permission=permission, save=save, mark=mark, close=close,
            choice=choice, dialog=dialog, writer=writer, receipt=receipt,
            ai_result_views=(ai_detail_text, ai_result_text), ai_guidance=ai_guidance,
        )

    def start(self, path, *, language_code="en-US", profile_read_only=False,
              frozen_desktop=False, receipt_available=True):
        root = Scheduler()
        state = desktop_shell.UpdatePermissionState(self.read_permission(path))
        callbacks = self.bind(
            path, root, state, language_code=language_code, profile_read_only=profile_read_only,
            frozen_desktop=frozen_desktop, receipt_available=receipt_available,
        )
        state.attach(desktop_shell.start_update_check(
            root, platform=sys.platform, permission=state.permission,
            on_permission=callbacks.permission, permission_current=state.allowed,
            language=language_code, can_present=lambda: True,
        ))
        self.addCleanup(state.stop)
        return root, state, callbacks

    def assert_prompts(self, path, *, remember):
        before_prompts = []
        answers = iter((True, remember))

        def answer(*_args, **_kwargs):
            before_prompts.append(self.read_permission(path))
            return next(answers)

        self.prompt.side_effect = answer
        root, state, callbacks = self.start(path)
        self.assertIsNone(state.permission)
        root.step()
        self.assertEqual(before_prompts, [None, None])
        self.assertEqual([call.args[0] for call in self.prompt.call_args_list],
                         ["Software updates", "Remember automatic update checks"])
        self.assertTrue(all(call.kwargs["default"] == "no" for call in self.prompt.call_args_list))
        callbacks.writer.assert_called_once()
        self.assertIs(self.read_permission(path), remember)
        self.assertIs(json.loads(path.read_bytes())["storage_consent"], False)
        return root, state

    # OpenAI-Codex_SourceCode04: saving preferences must work without refreshing AI content.
    def test_saving_update_preferences_with_ai_unavailable(self):
        self.assertIs(scope_preview.AI_ASSIST_AVAILABLE, False)
        path = self.profile_path()
        root, state = self.assert_prompts(path, remember=True)
        self.assertTrue(state.allowed())
        settings = self.bind(path, root, state, ai_available=False)
        settings.choice.get.return_value = False
        settings.mark()
        settings.save()

        settings.writer.assert_called_once()
        settings.dialog.destroy.assert_called_once_with()
        self.assertIs(self.read_permission(path), False)
        self.assertFalse(state.allowed())
        settings.ai_guidance.assert_not_called()
        for view in settings.ai_result_views:
            self.assertEqual(view.mock_calls, [])
        self.service.check.assert_not_called()
        self.network.assert_not_called()

    def test_accept_reopen_cancel_settings_and_revoke_before_late_offer(self):
        path = self.profile_path()
        first_root, first = self.assert_prompts(path, remember=True)
        self.assertTrue(first.allowed())
        self.assertEqual(len(self.work), 1)
        self.work.pop()()
        self.service.check.assert_called_once()
        self.assertIs(self.service.check.call_args.kwargs["consent"], True)
        first_root.step()
        self.assertFalse(first_root.pending)
        first.stop()

        self.prompt.reset_mock()
        self.service.reset_mock()
        self.prompt.side_effect = AssertionError("Saved update consent must not prompt again")
        root, state, _callbacks = self.start(path)
        self.assertIs(state.permission, True)
        root.step()
        self.assertEqual(len(self.work), 1)
        self.assertEqual(len(root.pending), 1)
        queued_poll = next(iter(root.pending.values()))
        saved = path.read_bytes()
        draft = self.bind(path, root, state)
        draft.choice.get.return_value = False
        draft.mark()
        draft.close()
        draft.dialog.destroy.assert_called_once_with()
        draft.writer.assert_not_called()
        for view in draft.ai_result_views:
            view.insert.assert_not_called()
        self.assertEqual(path.read_bytes(), saved)
        self.assertTrue(state.allowed())

        settings = self.bind(path, root, state)
        settings.choice.get.return_value = False
        calls_at_write = []
        late_offer = object()

        def verify_then_return_late_offer(*_args, consent, cancel, **_kwargs):
            self.assertIs(consent, True)
            self.assertFalse(cancel.is_set())

            def observe_write(*args, **kwargs):
                calls_at_write.append((cancel.is_set(), state.allowed(), self.read_permission(path)))
                return scope_preview.save_app_preferences(*args, **kwargs)

            settings.writer.side_effect = observe_write
            # Run the UI-side Save while the synthetic check is outstanding.
            settings.mark()
            settings.save()
            self.assertTrue(cancel.is_set())
            return late_offer

        self.service.check.side_effect = verify_then_return_late_offer
        self.work.pop()()
        self.service.check.assert_called_once()
        settings.writer.assert_called_once()
        settings.dialog.destroy.assert_called_once_with()
        for view in settings.ai_result_views:
            view.insert.assert_called_once_with(
                "1.0", "No AI result. Configure a provider and explicitly confirm each request.",
            )
            view.configure.assert_called_with(state="disabled")
        self.assertEqual(calls_at_write, [(True, False, True)])
        self.assertIs(self.read_permission(path), False)
        queued_poll()
        self.assertFalse(root.pending)
        self.present.assert_not_called()
        self.prompt.assert_not_called()

        self.service.reset_mock()
        reopened, denied, _callbacks = self.start(path)
        self.assertIs(denied.permission, False)
        self.assertFalse(reopened.pending)
        self.assertFalse(self.work)
        self.service.check.assert_not_called()
        self.prompt.assert_not_called()

    def assert_abandoned_remember_prompt(self, change, reply):
        # OpenAI-Codex_SourceCode01: drive the real startup flow through both prompts.
        self.prompt.reset_mock()
        path = self.profile_path()
        root, state, callbacks = self.start(path)
        changed_state = []

        def answer(*_args, **_kwargs):
            if self.prompt.call_count == 1:
                return True
            self.assertIsNone(state.permission)
            change(root, state)
            changed_state.append((state.active, state.permission))
            if isinstance(reply, DialogClosedError):
                raise reply
            return reply

        self.prompt.side_effect = answer
        root.step()
        self.assertEqual(
            [call.args[0] for call in self.prompt.call_args_list],
            ["Software updates", "Remember automatic update checks"],
        )
        self.assertEqual(len(changed_state), 1)
        self.assertIs(state.active, changed_state[0][0])
        self.assertIs(state.permission, changed_state[0][1])
        callbacks.writer.assert_not_called()
        self.assertFalse(path.exists())
        self.dialogs.showwarning.assert_not_called()
        self.assertFalse(root.pending)
        self.assertFalse(self.work)
        self.service.check.assert_not_called()

    def test_revoking_during_remember_prompt_ignores_either_reply(self):
        for reply in (True, False):
            with self.subTest(reply=reply):
                self.assert_abandoned_remember_prompt(lambda _root, state: state.revoke(), reply)

    def test_stopping_during_remember_prompt_ignores_either_reply(self):
        for reply in (True, False):
            with self.subTest(reply=reply):
                self.assert_abandoned_remember_prompt(lambda _root, state: state.stop(), reply)

    def test_permission_change_during_remember_prompt_does_not_write(self):
        def change_permission(_root, state):
            state.permission = False

        for reply in (True, False):
            with self.subTest(reply=reply):
                self.assert_abandoned_remember_prompt(change_permission, reply)

    def test_closed_remember_dialog_does_not_write_or_warn(self):
        def close_root(root, _state):
            root.exists = False

        self.assert_abandoned_remember_prompt(close_root, True)
        self.assert_abandoned_remember_prompt(close_root, False)
        self.assert_abandoned_remember_prompt(close_root, DialogClosedError())

    def test_remember_prompt_explains_both_choices_in_each_language(self):
        # OpenAI-Codex_SourceCode02: exercise real prompt callbacks without transport.
        key = "Check GitHub for updates now and each time ShadowPlayer starts? Choose No to keep automatic checks off and skip this check. To check once, select “Check for updates…” on Home."
        messages = {
            "en-US": key,
            "en-GB": key,
            "zh-HK": "要現在及每次啟動 ShadowPlayer 時，透過 GitHub 檢查更新嗎？選擇「否」會略過本次檢查並關閉自動檢查。如只想檢查一次，請在首頁選擇「檢查更新…」。",
            "zh-TW": "要現在及每次啟動 ShadowPlayer 時，透過 GitHub 檢查更新嗎？選擇「否」會略過本次檢查並關閉自動檢查。若只想檢查一次，請在首頁選擇「檢查更新…」。",
            "zh-CN": "要现在及每次启动 ShadowPlayer 时通过 GitHub 检查更新吗？选择“否”会跳过本次检查并关闭自动检查。如果只想检查一次，请在首页选择“检查更新…”。",
        }
        for code, message in messages.items():
            for remember in (False, True):
                with self.subTest(language=code, remember=remember):
                    path = self.profile_path()
                    self.prompt.reset_mock()
                    self.service.reset_mock()
                    self.prompt.side_effect = [True, remember]
                    root, state, _callbacks = self.start(path, language_code=code)
                    root.step()
                    self.assertEqual(desktop_shell.update_text(key, code), message)
                    first_message = (
                        update_ui.translate("Allow automatic GitHub release checks at startup? Change this in Settings.", code)
                        + "\n" + update_ui.translate("GitHub will receive a request. No account token is sent.", code)
                    )
                    self.assertEqual([call.args[1] for call in self.prompt.call_args_list],
                                     [first_message, message])
                    self.assertTrue(all(call.kwargs["default"] == "no"
                                        for call in self.prompt.call_args_list))
                    self.assertIs(self.read_permission(path), remember)
                    self.assertIs(state.allowed(), remember)
                    self.assertEqual(len(self.work), int(remember))
                    self.service.check.assert_not_called()
                    if remember:
                        self.work.pop()()
                        self.service.check.assert_called_once()
                        self.assertIs(self.service.check.call_args.kwargs["consent"], True)
                        root.step()
                    self.assertFalse(root.pending)
                    self.assertFalse(self.work)
                    state.stop()

    def test_read_only_profile_never_remembers_or_checks(self):
        # OpenAI-Codex_UpdateFix: a read-only profile cannot grant persistent consent.
        path = self.profile_path()
        self.prompt.return_value = True
        root, state, callbacks = self.start(path, profile_read_only=True)
        root.step()
        self.prompt.assert_called_once()
        self.assertEqual(self.prompt.call_args.args[0], "Software updates")
        self.assertIsNone(state.permission)
        self.assertFalse(state.allowed())
        callbacks.writer.assert_not_called()
        callbacks.receipt.assert_not_called()
        self.assertFalse(path.exists())
        self.assertFalse(root.pending)
        self.assertFalse(self.work)
        self.service.check.assert_not_called()

    def test_unverified_frozen_profile_cannot_save_or_check(self):
        # OpenAI-Codex_UpdateFix: a failed receipt must not authorize network work.
        path = self.profile_path()
        self.prompt.side_effect = [True, True]
        root, state, callbacks = self.start(
            path, frozen_desktop=True, receipt_available=False,
        )
        root.step()
        self.assertEqual([call.args[0] for call in self.prompt.call_args_list],
                         ["Software updates", "Remember automatic update checks"])
        callbacks.receipt.assert_called_once_with()
        callbacks.writer.assert_not_called()
        self.dialogs.showwarning.assert_called_once_with(
            desktop_shell.update_text("Update preference was not saved", "en-US"),
            desktop_shell.update_failure_text(True, "en-US"), parent=root,
        )
        self.dialogs.showwarning.reset_mock()
        self.assertIsNone(state.permission)
        self.assertFalse(state.allowed())
        self.assertFalse(path.exists())
        self.assertFalse(root.pending)
        self.assertFalse(self.work)
        self.service.check.assert_not_called()

    def test_declining_initial_prompt_never_checks(self):
        # OpenAI-Codex_SourceCode02
        path = self.profile_path()
        self.prompt.return_value = False
        root, state, _callbacks = self.start(path)
        root.step()
        self.prompt.assert_called_once()
        self.assertEqual(self.prompt.call_args.kwargs["default"], "no")
        self.assertIs(self.read_permission(path), False)
        self.assertFalse(state.allowed())
        self.assertFalse(root.pending)
        self.assertFalse(self.work)
        self.service.check.assert_not_called()

    def test_refusing_to_remember_never_starts_or_restores_permission(self):
        path = self.profile_path()
        root, state = self.assert_prompts(path, remember=False)
        self.assertFalse(state.allowed())
        self.assertFalse(root.pending)
        self.assertFalse(self.work)
        self.prompt.reset_mock()
        reopened, denied, _callbacks = self.start(path)
        self.assertIs(denied.permission, False)
        self.assertFalse(reopened.pending)
        self.assertFalse(self.work)
        self.service.check.assert_not_called()
        self.prompt.assert_not_called()


if __name__ == "__main__":
    unittest.main()
