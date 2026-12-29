"""Synthetic, offline checks for portable game binding data.

OpenAI-Codex_SourceCode02
"""
from dataclasses import replace
import json
import unittest

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))

from shadowplayer_worker.workspace.game_bindings import (
    Binding, BindingLibrary, Control, GameBindings, Stroke,
)


class GameBindingsTests(unittest.TestCase):
    def setUp(self):
        self.left = Control("keyboard", "Left")
        self.shift = Control("keyboard", "Shift")
        self.mouse = Control("mouse", "left")
        self.pad = Control("controller", "left_x_negative", 0)
        self.short = Stroke((self.left,), 75)
        self.long = Stroke((self.shift, self.left), 1200)

    def test_profiles_are_independent_and_selection_is_explicit(self):
        empty = GameBindings("game-a")
        game, first = empty.create_profile("Default")
        binding = Binding.create("Move left", (self.short, self.long))
        edited = game.edit_profile(first, bindings=(binding,))
        copied, second = edited.copy_profile(first, "Alternate")
        selected = copied.select_profile(second)
        self.assertEqual(empty.profiles, ())
        self.assertEqual(edited.active_profile_id, first)
        self.assertEqual(selected.active_profile_id, second)
        self.assertNotEqual(selected.profile(second).bindings[0].id, binding.id)
        self.assertEqual(selected.profile(second).bindings[0].strokes, binding.strokes)
        renamed = selected.edit_profile(second, name="Renamed")
        self.assertEqual(selected.profile(second).name, "Alternate")
        self.assertEqual(renamed.profile(second).name, "Renamed")
        with self.assertRaises(ValueError):
            renamed.select_profile("0" * 32)

    def test_portable_round_trip_preserves_order_duration_and_sources(self):
        game, profile = GameBindings("game-a").create_profile("Main")
        binding = Binding.create("Sequence", (
            self.short, self.long, Stroke((self.mouse,), 30), Stroke((self.pad,), 900),
        ))
        game = game.edit_profile(profile, bindings=(binding,))
        library = BindingLibrary().with_game(game).with_game(GameBindings("game-b"))
        encoded = library.to_json()
        self.assertEqual(BindingLibrary.from_json(encoded), library)
        self.assertEqual(BindingLibrary.from_json(encoded).to_json(), encoded)
        self.assertEqual(game.profile(profile).bindings[0].strokes[1].duration_ms, 1200)

    def test_conflicts_locate_both_bindings_and_ignore_duration(self):
        game, profile = GameBindings("game-a").create_profile("Main")
        a = Binding.create("A", (self.short,))
        b = Binding.create("B", (Stroke((self.left,), 500), self.long))
        c = Binding.create("C", (self.long,))
        d = Binding.create("D", (Stroke((Control("controller", "left_x_negative", 1),), 75),))
        e = Binding.create("E", (Stroke((self.left, self.shift), 100),))
        game = game.edit_profile(profile, bindings=(a, b, c, d, e))
        conflicts = {(x.first_id, x.second_id, x.step) for x in game.profile(profile).conflicts()}
        self.assertIn((a.id, b.id, 0), conflicts)
        self.assertIn((a.id, c.id, 0), conflicts)
        self.assertIn((c.id, e.id, 0), conflicts)
        self.assertFalse(any(d.id in pair[:2] for pair in conflicts))
        self.assertEqual(game.edit_profile(profile, bindings=()).profile(profile).conflicts(), ())
        self.assertEqual(len(game.profile(profile).bindings), 5)

    def test_control_and_duration_validation(self):
        for args in (("keyboard", "not-a-key"), ("mouse", "left", 0),
                     ("controller", "a"), ("controller", "a", True),
                     ("controller", "a", 16), ("controller", "unknown", 0),
                     ("other", "left")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                Control(*args)
        for duration in (0, -1, True, 1.5, 60001):
            with self.subTest(duration=duration), self.assertRaises(ValueError):
                Stroke((self.left,), duration)
        with self.assertRaises(ValueError):
            Stroke((self.left, self.left), 1)
        with self.assertRaises(ValueError):
            Stroke((), 1)
        with self.assertRaises(ValueError):
            replace(Binding.create("A", (self.short,)), strokes=())

    def test_import_rejects_ambiguous_or_inconsistent_data(self):
        game, profile = GameBindings("game-a").create_profile("Main")
        binding = Binding.create("A", (self.short,))
        library = BindingLibrary().with_game(game.edit_profile(profile, bindings=(binding,)))
        encoded = library.to_json()
        for invalid in ('{"version":1,"version":1,"games":[]}',
                        '{"version":true,"games":[]}', '{"version":2,"games":[]}',
                        '{"version":NaN,"games":[]}', '{"version":1,"games":[],"extra":0}'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                BindingLibrary.from_json(invalid)
        for mutate in ("active", "duration", "source", "duplicate", "slot"):
            raw = json.loads(encoded)
            g = raw["games"][0]
            p = g["profiles"][0]
            stroke = p["bindings"][0]["strokes"][0]
            if mutate == "active":
                g["active_profile_id"] = "0" * 32
            elif mutate == "duration":
                stroke["duration_ms"] = True
            elif mutate == "source":
                stroke["controls"][0]["source"] = "controller"
            elif mutate == "duplicate":
                p["bindings"].append(p["bindings"][0])
            else:
                stroke["controls"][0]["slot"] = 0
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                BindingLibrary.from_json(json.dumps(raw))
        self.assertEqual(library.to_json(), encoded)


if __name__ == "__main__":
    unittest.main()
