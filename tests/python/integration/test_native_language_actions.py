"""Static language wiring checks. OpenAI-Codex_LanguageEntry, OpenAI-Codex_LanguageCheckAH, OpenAI-Codex_HeaderLanguageAM, OpenAI-Codex_LangFixBB."""

from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src/rust/desktop/ui"
SHELL = ROOT / "src/rust/desktop/src/shell.rs"
TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]', re.S)


def strip_comments(text):
    return TOKENS.sub(
        lambda match: " " if match.group().startswith(("//", "/*")) else match.group(),
        text,
    )


def blocks(text, pattern):
    """Return balanced bodies, ignoring braces in strings and comments."""
    result = []
    for match in re.finditer(pattern, text):
        depth = 1
        for token in TOKENS.finditer(text, match.end()):
            value = token.group()
            if value == "{":
                depth += 1
            elif value == "}":
                depth -= 1
                if not depth:
                    result.append(text[match.end():token.start()])
                    break
        else:
            raise AssertionError("Unclosed structural block")
    return result


def one_block(text, pattern):
    found = blocks(text, pattern)
    if len(found) != 1:
        raise AssertionError(f"Expected one structural block, found {len(found)}")
    return found[0]


def read_ui(name):
    return strip_comments((UI / name).read_text(encoding="utf-8-sig"))


class NativeLanguageActionsTests(unittest.TestCase):
    def test_slint_never_assigns_language(self):
        files = sorted(UI.rglob("*.slint"))
        self.assertTrue(files)
        assignment = re.compile(r"\b(?:Desk|[\w-]+)\s*\.\s*lang\s*(?:=(?!=)|[+*/-]=)")
        for path in files:
            with self.subTest(file=path.relative_to(UI)):
                text = strip_comments(path.read_text(encoding="utf-8-sig"))
                code = re.sub(r'"(?:\\.|[^"\\])*"', '""', text)
                self.assertIsNone(assignment.search(code))

    def test_shared_choices_route_once_and_keep_selected_state(self):
        settings = read_ui("settings.slint")
        choices = one_block(settings, r"\bcomponent\s+LanguageChoices\b[^{]*\{")
        choose = one_block(choices, r"\bfunction\s+choose\s*\([^)]*\)\s*\{")
        self.assertEqual(len(re.findall(r'\bDesk\s*\.\s*action\s*\(\s*"language"\s*,', choose)), 1)
        self.assertRegex(choose, r"\blanguage\s*!=\s*Desk\s*\.\s*lang\b")
        self.assertNotRegex(choose, r"\bDesk\s*\.\s*lang\s*=(?!=)")
        self.assertNotRegex(choose, r'\bDesk\s*\.\s*action\s*\(\s*"(?:preferences|updates|accept)"')
        # OpenAI-Codex_LangFixBB: The five choices inherit the keyboard action through LanguageChoice.
        choice_control = one_block(settings, r"\bcomponent\s+LanguageChoice\s+inherits\s+SettingsAction\s*\{")
        self.assertRegex(choice_control, r"\bvisible\s*:\s*root\.selected\s*;")
        self.assertNotRegex(choice_control, r"\b(?:clicked|key-pressed|key-released)\s*=>")
        actions = blocks(choices, r"\bLanguageChoice\s*\{")
        self.assertEqual(len(actions), 5)
        self.assertFalse(blocks(choices, r"\bSettingsAction\s*\{"))
        captions = ("English (US)", "English (UK)", "繁體中文（香港）", "繁體中文（台灣）", "简体中文")
        seen = set()
        for action in actions:
            selected = re.search(r"\bselected\s*:\s*Desk\s*\.\s*lang\s*==\s*(\d+)", action)
            activated = one_block(action, r"\bactivated\s*=>\s*\{")
            call = re.search(r"\broot\s*\.\s*choose\s*\(\s*(\d+)\s*\)", activated)
            self.assertIsNotNone(selected)
            self.assertIsNotNone(call)
            self.assertEqual(selected.group(1), call.group(1))
            index = int(call.group(1))
            self.assertIn(index, range(5))
            self.assertRegex(action, r'\bcaption\s*:\s*"' + re.escape(captions[index]) + r'"\s*;')
            self.assertRegex(action, r"\bavailable\s*:\s*!Desk\.busy\s*&&\s*!Desk\.confirming\s*;")
            self.assertEqual(len(re.findall(r"\broot\s*\.\s*choose\s*\(", activated)), 1)
            seen.add(index)
        self.assertEqual(seen, set(range(5)))
        for name in ("settings.slint", "consent.slint"):
            with self.subTest(entry=name):
                text = read_ui(name)
                self.assertRegex(text, r"\bLanguageChoices\s*\{")
        control = one_block(settings, r"\bcomponent\s+SettingsAction\b[^{]*\{")
        clicked = one_block(control, r"\bclicked\s*=>\s*\{")
        released = one_block(control, r"\bkey-released\s*\([^)]*\)\s*=>\s*\{")
        pressed = one_block(control, r"\bkey-pressed\s*\([^)]*\)\s*=>\s*\{")
        self.assertRegex(settings, r"\bcomponent\s+SettingsAction\s+inherits\s+FocusScope\s*\{")
        self.assertRegex(clicked, r"\broot\.focus\s*\(\s*\)")
        self.assertRegex(control, r"\bborder-width\s*:\s*root\.has-focus\s*\|\|\s*root\.selected\s*\?")
        self.assertRegex(control, r"\bborder-color\s*:\s*root\.has-focus\s*\?")
        self.assertRegex(control, r"\bchanged\s+has-focus\s*=>\s*\{\s*if\s*\(\s*!root\.has-focus\s*\)")
        for body in (clicked, released):
            self.assertEqual(len(re.findall(r"\broot\s*\.\s*activated\s*\(", body)), 1)
        self.assertNotRegex(pressed, r"\broot\s*\.\s*activated\s*\(")
        self.assertRegex(released, r"\bdown-key\b")

    def test_settings_persists_only_an_applied_language(self):
        settings = read_ui("settings.slint")
        choices = one_block(settings, r"\bcomponent\s+LanguageChoices\b[^{]*\{")
        choose = one_block(choices, r"\bfunction\s+choose\s*\([^)]*\)\s*\{")
        self.assertEqual(len(re.findall(r"\bcallback\s+applied\s*\(\s*\)\s*;", choices)), 1)
        changed = one_block(choose, r"\bif\s*\(\s*language\s*!=\s*Desk\s*\.\s*lang\s*\)\s*\{")
        applied = one_block(changed, r"\bif\s*\(\s*Desk\s*\.\s*lang\s*==\s*language\s*\)\s*\{")
        language_action = r'\bDesk\s*\.\s*action\s*\(\s*"language"\s*,'
        applied_call = r"\broot\s*\.\s*applied\s*\(\s*\)"
        self.assertEqual(len(re.findall(language_action, choose)), 1)
        self.assertEqual(len(re.findall(r"\bDesk\s*\.\s*action\s*\(", choose)), 1)
        self.assertEqual(len(re.findall(applied_call, choose)), 1)
        self.assertRegex(applied, applied_call)
        self.assertLess(re.search(language_action, changed).start(),
                        re.search(applied_call, changed).start())
        self.assertNotRegex(choose, r'\bDesk\s*\.\s*action\s*\(\s*"(?:preferences|updates|accept)"')
        self.assertNotRegex(choose, r"\bDesk\s*\.\s*lang\s*=(?!=)")
        self.assertRegex(choose, r"\broot\s*\.\s*chosen\s*\(")

        instances = blocks(settings, r"\bLanguageChoices\s*\{")
        self.assertEqual(len(instances), 1)
        handler = one_block(instances[0], r"\bapplied\s*=>\s*\{")
        guard = (r"\bif\s*\(\s*Desk\.consented\s*&&\s*Desk\.remember-preferences\s*&&\s*"
                 r"Desk\.profile-ready\s*&&\s*!Desk\.reset-required\s*&&\s*!Desk\.busy\s*&&\s*"
                 r"!Desk\.confirming\s*\)\s*\{")
        save = one_block(handler, guard)
        preference = r'\bDesk\s*\.\s*action\s*\(\s*"preferences"\s*,\s*Desk\s*\.\s*preference-payload\s*\(\s*true\s*\)\s*\)'
        self.assertEqual(len(re.findall(preference, save)), 1)
        self.assertEqual(len(re.findall(r"\bDesk\s*\.\s*action\s*\(", handler)), 1)
        self.assertNotRegex(handler, r"\bDesk\s*\.\s*lang\s*=(?!=)")

        consent_instances = blocks(read_ui("consent.slint"), r"\bLanguageChoices\s*\{")
        self.assertEqual(len(consent_instances), 1)
        self.assertNotRegex(consent_instances[0], r"\bapplied\s*=>")
        self.assertNotRegex(consent_instances[0], r'\bDesk\s*\.\s*action\s*\(\s*"preferences"')
        self.assertRegex(consent_instances[0], r"\bchosen\s*=>")

        # The header retains its separate language and preference routing.
        header = one_block(read_ui("main.slint"), r"\bfunction\s+choose_language\s*\([^)]*\)\s*\{")
        self.assertEqual(len(re.findall(language_action, header)), 1)
        self.assertEqual(len(re.findall(preference, header)), 1)
        self.assertRegex(header, r"Desk\.consented\s*&&\s*Desk\.remember-preferences\s*&&\s*"
                         r"Desk\.profile-ready\s*&&\s*!Desk\.reset-required\s*&&\s*!Desk\.busy")
        self.assertNotRegex(header, r"\bDesk\s*\.\s*lang\s*=(?!=)")

    def test_header_and_controller_validate_language(self):
        main = read_ui("main.slint")
        # The full and short shells expose mutually exclusive language controls.
        self.assertRegex(main, r"\bproperty\s*<bool>\s+short-shell\s*:\s*root\.height\s*<\s*480px\s*;")
        standard = one_block(
            main, r"\bif\s+root\.language_open\s*&&\s*!root\.short-shell\s*&&\s*!Desk\.confirming\s*:\s*Rectangle\s*\{"
        )
        compact = one_block(main, r"\blanguage_focus\s*:=\s*FocusScope\s*\{")
        for property_name in ("visible", "enabled"):
            self.assertRegex(
                compact,
                rf"\b{property_name}\s*:\s*root\.short-shell\s*&&\s*root\.language_open\s*&&\s*!Desk\.confirming\s*;",
            )

        labels = ("English (US)", "English (UK)", "繁體中文（香港）", "繁體中文（台灣）", "简体中文")
        choose_call = r"\broot\s*\.\s*choose_language\s*\("
        for name, region in (("standard", standard), ("compact", compact)):
            with self.subTest(region=name):
                choices = blocks(region, r"\bDeskButton\s*\{")
                self.assertEqual(len(choices), 5)
                self.assertEqual(len(re.findall(choose_call, region)), 5)
                for index, body in enumerate(choices):
                    caption = re.search(r'\bcaption\s*:\s*"([^"]*)"\s*;', body)
                    selected = re.search(r"\bselected\s*:\s*Desk\s*\.\s*lang\s*==\s*(\d+)\s*;", body)
                    self.assertIsNotNone(caption)
                    self.assertIsNotNone(selected)
                    self.assertEqual(caption.group(1), labels[index])
                    self.assertEqual(int(selected.group(1)), index)
                    self.assertRegex(body, r"\benabled\s*:\s*!root\.language-save-wait\s*;")
                    activated = one_block(body, r"\bactivated\s*=>\s*\{")
                    self.assertRegex(activated, rf"^\s*root\s*\.\s*choose_language\s*\(\s*{index}\s*\)\s*;\s*$")
                    self.assertEqual(len(re.findall(choose_call, body)), 1)

        # No language choices may sit outside the two guarded regions.
        self.assertEqual(main.count(standard), 1)
        self.assertEqual(main.count(compact), 1)
        outside = main.replace(standard, "", 1).replace(compact, "", 1)
        self.assertNotRegex(outside, choose_call)
        header = one_block(main, r"\bfunction\s+choose_language\s*\([^)]*\)\s*\{")
        self.assertEqual(len(re.findall(r'\bDesk\s*\.\s*action\s*\(\s*"language"\s*,', header)), 1)
        guarded = one_block(header, r"\bif\s*\(\s*!root\.language-save-wait\s*\)\s*\{")
        self.assertIn(r'Desk.action("language", "\{language}")', guarded)
        shell = strip_comments(SHELL.read_text(encoding="utf-8-sig"))
        branch = one_block(shell, r'\bif\s+op\s*==\s*"language"\s*\{')
        self.assertRegex(branch, r"\.parse\s*::\s*<\s*i32\s*>\s*\(")
        self.assertRegex(branch, r"\(\s*0\s*\.\.\s*5\s*\)\s*\.contains\s*\(\s*&\s*lang\s*\)")
        self.assertRegex(branch, r"\blang\s*!=\s*desk\s*\.\s*get_lang\s*\(")
        self.assertRegex(branch, r"\bdesk\s*\.\s*set_lang\s*\(\s*lang\s*\)")
        self.assertRegex(branch, r'\bself\s*\.\s*profile\s*\.\s*handle\s*\(\s*ui\s*,\s*"language"')

    def test_consent_language_clears_all_decisions_without_submitting(self):
        # OpenAI-Codex_ConsentLanguageAR: Check wiring only; this is not a UI interaction test.
        consent = one_block(read_ui("consent.slint"), r"\bcomponent\s+ConsentPage\b[^{]*\{")
        changed = one_block(consent, r"\bchanged\s+display-language\s*=>\s*\{")
        for name in ("terms-checked", "remember-checked", "reset-checked"):
            self.assertEqual(len(re.findall(rf"\broot\s*\.\s*{name}\s*=\s*false\s*;", changed)), 1)
            self.assertNotRegex(changed, rf"\broot\s*\.\s*{name}\s*=\s*true\s*;")
        self.assertNotRegex(changed, r"\bDesk\s*\.\s*action\s*\(")

        reset_action = r'\bDesk\s*\.\s*action\s*\(\s*"reset"\s*,'
        self.assertEqual(len(re.findall(reset_action, consent)), 1)
        actions = blocks(consent, r"\bSettingsAction\s*\{")
        reset = [action for action in actions if re.search(reset_action, action)]
        self.assertEqual(len(reset), 1)
        gate = r"root\.reset-checked\s*&&\s*Desk\.profile-ready\s*&&\s*Desk\.reset-required\s*&&\s*!Desk\.busy\s*&&\s*!Desk\.confirming"
        self.assertRegex(reset[0], rf"\bavailable\s*:\s*{gate}\s*;")
        activated = one_block(reset[0], r"\bactivated\s*=>\s*\{")
        guarded = one_block(activated, rf"\bif\s*\(\s*{gate}\s*\)\s*\{{")
        self.assertRegex(guarded, reset_action)
        self.assertEqual(len(re.findall(reset_action, activated)), 1)
        self.assertRegex(consent, r"\bchecked\s*<=>\s*root\.reset-checked\s*;")

    def test_consent_caption_feedback_keeps_native_checkbox(self):
        consent = read_ui("consent.slint")
        check = one_block(consent, r"\bcomponent\s+ContrastCheck\b[^{]*\{")
        self.assertRegex(check, r"\bCheckBox\s*\{")
        self.assertRegex(check, r"\bchecked\s*<=>\s*root\.checked\s*;")
        self.assertRegex(check, r"\benabled\s*:\s*root\.available\s*;")
        self.assertRegex(check, r"!root\.available\s*\?")
        self.assertRegex(check, r"\bcaption-hit\.pressed\b")
        self.assertRegex(check, r"\bcaption-hit\.has-hover\b")
        hit = one_block(check, r"\bcaption-hit\s*:=\s*TouchArea\s*\{")
        self.assertRegex(hit, r"\benabled\s*:\s*root\.available\s*;")
        self.assertRegex(hit, r"\broot\.checked\s*=\s*!\s*root\.checked\s*;")

    def test_binding_conflict_notice_follows_display_language(self):
        # OpenAI-Codex_ConflictLocaleAS: Translate only the fixed service notice.
        knowledge = read_ui("game_knowledge.slint")
        notice = one_block(
            knowledge, r'\bif\s+row\.conflict-text\s*!=\s*""\s*:\s*BodyText\s*\{'
        )
        self.assertIn(
            'value: Desk.tx("Conflicting binding", "Conflicting binding", "配置衝突", "配置衝突", "配置冲突");',
            notice,
        )
        self.assertRegex(notice, r"\bwarning\s*:\s*true\s*;")
        self.assertNotRegex(knowledge, r"\b(?:value|caption|text)\s*:[^;]*\brow\.conflict-text\b")
        self.assertIn('caption: row.title + " · " + row.id;', knowledge)
        self.assertIn('root.binding-conflicts[root.conflict-position].title', knowledge)
        self.assertIn('root.binding-conflicts[root.conflict-position].id', knowledge)
        self.assertIn('root.navigate("locate", root.binding-conflicts[root.conflict-position].id)', knowledge)
        state = read_ui("state.slint")
        translate = one_block(state, r"\bfunction\s+tx\s*\([^)]*\)\s*->\s*string\s*\{")
        for index, name in enumerate(("gb", "hk", "tw", "cn"), start=1):
            self.assertRegex(translate, rf"\bif\s*\(\s*lang\s*==\s*{index}\s*\)\s*\{{\s*return\s+{name}\s*;")
        self.assertRegex(translate, r"\breturn\s+us\s*;")



    def test_selected_binding_summary_preserves_values_without_duplicates(self):
        # OpenAI-Codex_ConflictLocaleAS: Inspect presentation wiring without changing data.
        knowledge = read_ui("game_knowledge.slint")
        join = one_block(knowledge, r"\bfunction\s+join-summary\s*\([^)]*\)\s*->\s*string\s*\{")
        self.assertRegex(join, r'if\s*\(left\s*==\s*""\)\s*\{\s*return\s+right\s*;')
        self.assertRegex(join, r'if\s*\(right\s*==\s*""\)\s*\{\s*return\s+left\s*;')
        self.assertIn('return left + " · " + right;', join)
        self.assertIn("row.detail-texts[root.display-language]", knowledge)
        self.assertIn(": row.detail", knowledge)
        self.assertIn("root.join-summary(row.profile, row.combination != row.detail ? row.combination : \"\")", knowledge)
        self.assertIn("root.join-summary(row.duration, row.device)", knowledge)
        self.assertRegex(knowledge, r'root\.game-id\s*!=\s*""\s*&&\s*!root\.reviewing\s*&&\s*\(row\.profile')
        self.assertNotIn('row.profile + " · " + row.combination', knowledge)



if __name__ == "__main__":
    unittest.main()
