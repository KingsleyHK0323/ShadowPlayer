"""Deferred native AI contract tests. OpenAI-Codex_native111_ai_status."""

import builtins
import io
import json
import os
from pathlib import Path
import re
import socket
import unittest
from unittest.mock import patch

from shadowplayer_worker.app import native_engine as engine
from shadowplayer_worker.learning.play_style import PlayStyle  # Preload the local policy.


ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / "src" / "rust" / "desktop" / "ui"
AI_TITLE = ("AI assist", "AI assist", "AI 輔助", "AI 輔助", "AI 辅助")
AI_STATUS = ("Coming soon", "Coming soon", "即將推出", "即將推出", "即将推出")
_QUOTED = r'"(?:\\.|[^"\\])*"'
_TX = re.compile(r"\btext\s*:\s*Desk\.tx\s*\(\s*(" + _QUOTED
                 + r"(?:\s*,\s*" + _QUOTED + r")*)\s*\)", re.S)


def _request(identifier, op, **params):
    return (json.dumps({"id": identifier, "op": op, "params": params},
                       allow_nan=False).encode("utf-8") + b"\n")


def _exchange(data):
    output = io.BytesIO()
    status = engine.run_engine(io.BytesIO(data), output)
    return status, [json.loads(line) for line in output.getvalue().splitlines()]


def _rows():
    return [[30.0 + i, float(i), 10.0, (-1, 0.25, 1)[i % 3]] for i in range(12)]


def _block_at(source, match):
    """Extract a Slint block while ignoring braces in quoted strings."""
    start = source.index("{", match.start())
    depth = 0
    quoted = escaped = False
    for index in range(start, len(source)):
        char = source[index]
        if quoted:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start:index + 1]
    raise AssertionError("Unterminated Slint block")


def _texts(source):
    return [tuple(json.loads(value) for value in re.findall(_QUOTED, match.group(1)))
            for match in _TX.finditer(source)]


class _NoEnvironment:
    def __init__(self, attempts):
        self.attempts = attempts

    def _deny(self, *args):
        self.attempts.append("environment")
        raise AssertionError("Environment access is forbidden in this test")

    __getitem__ = __contains__ = __iter__ = get = _deny


class NativeAIDeferredTests(unittest.TestCase):
    def test_hypothetical_ai_and_model_operations_are_rejected(self):
        ops = ("ai_assist", "ai_connect", "ai_predict", "ai_train", "ai_set_model",
               "local_ai", "cloud_ai", "model_replace", "model_download")
        data = b"".join(_request(i, op, provider="synthetic", model="synthetic")
                        for i, op in enumerate(ops, 1))
        data += _request(len(ops) + 1, "ping") + _request(len(ops) + 2, "stop")
        with patch.object(engine.importlib, "import_module",
                          side_effect=AssertionError("Unexpected delegate")) as delegated:
            status, replies = _exchange(data)
        delegated.assert_not_called()
        self.assertEqual(status, 0)
        self.assertEqual(replies[:len(ops)], [
            {"id": i, "ok": False, "error": "unsupported_op"}
            for i in range(1, len(ops) + 1)
        ])
        self.assertTrue(replies[-2]["ok"])
        self.assertEqual(replies[-1], {"id": len(ops) + 2, "ok": True, "result": {}})

    def test_training_rejects_ai_configuration_and_replacement_parameters(self):
        extra = ({"provider": "synthetic"}, {"model": "synthetic"},
                 {"endpoint": "synthetic"}, {"api_key": "synthetic"},
                 {"replace_model": True})
        for fields in extra:
            with self.subTest(fields=tuple(fields)):
                status, replies = _exchange(_request(1, "train", rows=_rows(), **fields))
                self.assertEqual(status, 0)
                self.assertEqual(replies, [{"id": 1, "ok": False, "error": "bad_params"}])

    def test_local_numeric_training_needs_no_ai_network_or_credentials(self):
        attempts = []
        original_import = builtins.__import__
        forbidden = ("shadowplayer_worker.providers", "openai", "anthropic", "ollama",
                     "keyring", "dotenv", "requests", "httpx")

        def guarded_import(name, *args, **kwargs):
            if any(name == prefix or name.startswith(prefix + ".") for prefix in forbidden):
                attempts.append("module")
                raise AssertionError("AI or credential module access is forbidden")
            return original_import(name, *args, **kwargs)

        def deny(*args, **kwargs):
            attempts.append("external")
            raise AssertionError("External access is forbidden")

        data = _request(1, "train", rows=_rows()) + _request(2, "stop")
        with patch.object(builtins, "__import__", guarded_import), \
             patch.object(builtins, "open", deny), patch.object(Path, "open", deny), \
             patch.object(socket, "socket", deny), patch.object(socket, "create_connection", deny), \
             patch.object(os, "getenv", deny), patch.object(os, "environ", _NoEnvironment(attempts)), \
             patch.object(engine.importlib, "import_module", deny):
            status, replies = _exchange(data)
        self.assertEqual(attempts, [])
        self.assertEqual(status, 0)
        self.assertTrue(replies[0]["ok"])
        expected = [[float(i), float(i), 10.0, (-1, 0.25, 1)[i % 3]] for i in range(12)]
        self.assertEqual(replies[0]["result"]["rows"], expected)
        self.assertEqual([type(row[3]) for row in replies[0]["result"]["rows"]],
                         [type(row[3]) for row in expected])
        self.assertTrue(replies[1]["ok"])
        self.assertTrue(PlayStyle.MIN_SAMPLES <= len(expected))

    def test_ai_page_is_localized_read_only_coming_soon(self):
        source = (UI / "main.slint").read_text(encoding="utf-8")
        match = re.search(r"\bif\s+Desk\.page\s*==\s*4\s*:\s*VerticalLayout\s*\{", source)
        self.assertIsNotNone(match)
        page = _block_at(source, match)
        self.assertIn(AI_TITLE, _texts(page))
        self.assertIn(AI_STATUS, _texts(page))
        self.assertNotRegex(page, r"\b(?:Desk\.action|activated|clicked|TouchArea|"
                                  r"LineEdit|ComboBox|DeskButton)\b")

    def test_ai_settings_are_localized_read_only_coming_soon(self):
        source = (UI / "settings.slint").read_text(encoding="utf-8")
        headings = list(re.finditer(r"\bSettingsHeading\s*\{", source))
        matching = [index for index, match in enumerate(headings)
                    if AI_TITLE in _texts(_block_at(source, match))]
        self.assertEqual(len(matching), 1)
        index = matching[0]
        start = headings[index].start()
        end = headings[index + 1].start() if index + 1 < len(headings) else len(source)
        section = source[start:end]
        self.assertIn(AI_STATUS, _texts(section))
        self.assertNotRegex(section, r"\b(?:Desk\.action|activated|clicked|TouchArea|"
                                     r"LineEdit|ComboBox|SettingsAction|SettingsToggle)\b")

    def test_language_dispatch_has_five_display_slots(self):
        source = (UI / "state.slint").read_text(encoding="utf-8")
        match = re.search(r"\bfunction\s+tx\s*\([^)]*\)\s*->\s*string\s*\{", source)
        self.assertIsNotNone(match)
        body = _block_at(source, match)
        for index, name in enumerate(("gb", "hk", "tw", "cn"), 1):
            self.assertRegex(body, rf"if\s*\(\s*lang\s*==\s*{index}\s*\)\s*"
                                   rf"\{{\s*return\s+{name}\s*;")
        self.assertRegex(body, r"\breturn\s+us\s*;")
        self.assertEqual(len(AI_TITLE), 5)
        self.assertEqual(len(AI_STATUS), 5)


# OpenAI-Codex_native111_ai_status
