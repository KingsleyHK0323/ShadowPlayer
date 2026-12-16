from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.app.preview_polling import SingleCallbackLoop


class FakeScheduler:
    def __init__(self):
        self.next_id = 1
        self.callbacks = {}
        self.history = {}

    def after(self, delay_ms, callback):
        token = self.next_id
        self.next_id += 1
        self.callbacks[token] = (delay_ms, callback)
        self.history[token] = callback
        return token

    def after_cancel(self, token):
        self.callbacks.pop(token, None)

    def fire_one(self):
        token = min(self.callbacks)
        _delay, callback = self.callbacks.pop(token)
        callback()
        return token


class PreviewPollingTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = FakeScheduler()
        self.loop = SingleCallbackLoop(
            self.scheduler.after, self.scheduler.after_cancel, delay_ms=50,
        )

    def test_reschedule_keeps_exactly_one_pending_callback(self):
        ticks = []

        def tick():
            ticks.append(len(ticks) + 1)
            self.loop.schedule(tick)

        self.assertTrue(self.loop.schedule(tick))
        self.assertFalse(self.loop.schedule(tick))
        for _ in range(30):
            self.assertEqual(len(self.scheduler.callbacks), 1)
            self.scheduler.fire_one()
            self.assertEqual(len(self.scheduler.callbacks), 1)
        self.loop.cancel()
        self.assertEqual(len(self.scheduler.callbacks), 0)
        self.assertFalse(self.loop.pending)

    def test_cancel_and_restart_ignore_an_old_callback(self):
        calls = []
        self.loop.schedule(lambda: calls.append("old"))
        old_token = next(iter(self.scheduler.callbacks))
        old_callback = self.scheduler.history[old_token]
        self.assertTrue(self.loop.cancel())
        self.loop.schedule(lambda: calls.append("new"))
        new_token = next(iter(self.scheduler.callbacks))

        old_callback()
        self.assertEqual(calls, [])
        self.assertIn(new_token, self.scheduler.callbacks)
        self.assertTrue(self.loop.pending)
        self.scheduler.fire_one()
        self.assertEqual(calls, ["new"])

    def test_cancel_is_idempotent_and_unarmed_callbacks_are_rejected(self):
        with self.assertRaises(ValueError):
            self.loop.schedule(None)
        self.assertFalse(self.loop.cancel())
        self.loop.schedule(lambda: None)
        self.assertTrue(self.loop.cancel())
        self.assertFalse(self.loop.cancel())


if __name__ == "__main__":
    unittest.main()


# Signature: OpenAI-Codex
# Layout: OpenAI-Codex_layout_architect
