"""Offline tests for immutable numeric window and display geometry. OpenAI-Codex_beta_geometry."""

from collections.abc import Sequence
from dataclasses import FrozenInstanceError
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src" / "python"))
from shadowplayer_worker.devices.window_geometry import (
    INT32_MAX,
    INT32_MIN,
    DisplayGeometry,
    MonitorGeometry,
    WindowGeometry,
    make_display_geometry,
    make_window_geometry,
    same_display_geometry,
    same_window_geometry,
)


class WindowGeometryTests(unittest.TestCase):
    def topology(self):
        return [
            MonitorGeometry(30, (120, 0, 220, 100), False),
            MonitorGeometry(10, (0, 0, 100, 100), True),
            MonitorGeometry(20, (-100, -20, 0, 80), False),
        ]

    def window(self, *, origin=(-10, 10), end=(10, 30), handle=10, bounds=(0, 0, 100, 100)):
        return make_window_geometry(
            client_size=(end[0] - origin[0], end[1] - origin[1]),
            client_origin=origin,
            client_end=end,
            dpi=120,
            monitor_handle=handle,
            monitor_bounds=bounds,
            topology=self.topology(),
        )

    def test_monitor_geometry_copies_bounds_and_is_immutable(self):
        raw_bounds = [0, 0, 100, 80]
        monitor = MonitorGeometry(10, raw_bounds, True)
        raw_bounds[2] = 1

        self.assertEqual(monitor.bounds, (0, 0, 100, 80))
        with self.assertRaises(FrozenInstanceError):
            monitor.handle = 11
        with self.assertRaises(TypeError):
            monitor.bounds[0] = 3

    def test_topology_is_copied_sorted_and_retains_signed_coordinates_and_gaps(self):
        raw_topology = self.topology()
        display = make_display_geometry((100, 100), 96, raw_topology)
        raw_topology.clear()

        self.assertEqual(tuple(monitor.handle for monitor in display.topology), (10, 20, 30))
        self.assertEqual(display.topology[1].bounds, (-100, -20, 0, 80))
        self.assertEqual(display.topology[2].bounds, (120, 0, 220, 100))
        with self.assertRaises(FrozenInstanceError):
            display.dpi = 144
        with self.assertRaises(TypeError):
            display.topology[0] = MonitorGeometry(1, (0, 0, 1, 1), True)

    def test_window_preserves_negative_partial_and_cross_monitor_geometry(self):
        crossing = self.window()
        partial = make_window_geometry(
            (20, 10), (-110, 20), (-90, 30), 96, 20,
            (-100, -20, 0, 80), self.topology(),
        )

        self.assertEqual(crossing.client_origin, (-10, 10))
        self.assertEqual(crossing.client_end, (10, 30))
        self.assertEqual(crossing.monitor_handle, 10)
        self.assertEqual(partial.client_origin, (-110, 20))
        self.assertEqual(partial.client_end, (-90, 30))
        self.assertEqual(partial.monitor_bounds, (-100, -20, 0, 80))

    def test_client_end_must_match_positive_size(self):
        with self.assertRaises(ValueError):
            make_window_geometry(
                (21, 20), (-10, 10), (10, 30), 96, 10,
                (0, 0, 100, 100), self.topology(),
            )
        with self.assertRaises(ValueError):
            make_window_geometry(
                (0, 20), (-10, 10), (-10, 30), 96, 10,
                (0, 0, 100, 100), self.topology(),
            )
        with self.assertRaises(ValueError):
            make_window_geometry(
                (20, 20), (10, 10), (-10, 30), 96, 10,
                (0, 0, 100, 100), self.topology(),
            )

    def test_client_endpoints_use_signed_32_bit_coordinates(self):
        left_screen = make_window_geometry(
            (2**31, 20),
            (INT32_MIN, 10),
            (0, 30),
            96,
            20,
            (-100, -20, 0, 80),
            self.topology(),
        )
        right_edge = make_window_geometry(
            (INT32_MAX - 99, 20),
            (99, 10),
            (INT32_MAX, 30),
            96,
            10,
            (0, 0, 100, 100),
            self.topology(),
        )
        self.assertEqual(left_screen.client_origin[0], INT32_MIN)
        self.assertEqual(right_edge.client_end[0], INT32_MAX)

        with self.assertRaises(ValueError):
            make_window_geometry(
                2**31 + 1,
                (INT32_MIN - 1, 10),
                (0, 30),
                96,
                20,
                (-100, -20, 0, 80),
                self.topology(),
            )
        with self.assertRaises(ValueError):
            make_window_geometry(
                (INT32_MAX - 98, 20),
                (99, 10),
                (INT32_MAX + 1, 30),
                96,
                10,
                (0, 0, 100, 100),
                self.topology(),
            )

    def test_selected_monitor_must_exist_match_and_intersect(self):
        with self.assertRaisesRegex(ValueError, "present"):
            make_window_geometry(
                (10, 10), (0, 0), (10, 10), 96, 99,
                (0, 0, 100, 100), self.topology(),
            )
        with self.assertRaisesRegex(ValueError, "match"):
            make_window_geometry(
                (10, 10), (0, 0), (10, 10), 96, 10,
                (0, 0, 99, 100), self.topology(),
            )
        with self.assertRaisesRegex(ValueError, "intersect"):
            make_window_geometry(
                (20, 20), (100, 0), (120, 20), 96, 10,
                (0, 0, 100, 100), self.topology(),
            )

    def test_half_open_edges_do_not_count_as_area_intersection(self):
        with self.assertRaisesRegex(ValueError, "intersect"):
            make_window_geometry(
                (20, 20), (100, 20), (120, 40), 96, 10,
                (0, 0, 100, 100), self.topology(),
            )

    def test_monitor_rectangle_validation_and_signed_32_bit_boundaries(self):
        accepted = (
            MonitorGeometry(1, (INT32_MIN, INT32_MIN, 0, 0), False),
            MonitorGeometry(2, (0, 0, 1, 1), True),
            MonitorGeometry(3, (INT32_MAX - 1, INT32_MAX - 1, INT32_MAX, INT32_MAX), False),
        )
        self.assertEqual(accepted[0].bounds[0], INT32_MIN)
        self.assertEqual(accepted[2].bounds[2], INT32_MAX)

        invalid_rectangles = (
            (0, 0, 0, 1),
            (0, 1, 1, 1),
            (INT32_MIN - 1, 0, 0, 1),
            (0, 0, INT32_MAX + 1, 1),
        )
        for bounds in invalid_rectangles:
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                MonitorGeometry(1, bounds, False)

    def test_topology_limits_unique_handles_and_primary_constraints(self):
        with self.assertRaisesRegex(ValueError, "1 through"):
            make_display_geometry((1, 1), 96, ())
        too_many = [MonitorGeometry(index + 1, (0, 0, 1, 1), index == 0)
                    for index in range(65)]
        with self.assertRaisesRegex(ValueError, "1 through"):
            make_display_geometry((1, 1), 96, too_many)
        with self.assertRaisesRegex(ValueError, "unique"):
            make_display_geometry(
                (100, 100), 96,
                (MonitorGeometry(1, (0, 0, 100, 100), True),
                 MonitorGeometry(1, (100, 0, 200, 100), False)),
            )
        with self.assertRaisesRegex(ValueError, "exactly one"):
            make_display_geometry(
                (100, 100), 96,
                (MonitorGeometry(1, (0, 0, 100, 100), False),),
            )
        with self.assertRaisesRegex(ValueError, "exactly one"):
            make_display_geometry(
                (100, 100), 96,
                (MonitorGeometry(1, (0, 0, 100, 100), True),
                 MonitorGeometry(2, (100, 0, 200, 100), True)),
            )
        with self.assertRaisesRegex(ValueError, "start at"):
            make_display_geometry(
                (100, 100), 96,
                (MonitorGeometry(1, (-1, 0, 99, 100), True),),
            )
        with self.assertRaises(ValueError):
            MonitorGeometry(0, (0, 0, 1, 1), True)

    def test_display_size_and_dpi_are_validated(self):
        with self.assertRaisesRegex(ValueError, "primary_size"):
            make_display_geometry((99, 100), 96, self.topology())
        with self.assertRaises(ValueError):
            make_display_geometry((0, 100), 96, self.topology())
        with self.assertRaises(ValueError):
            make_display_geometry((100, 100), 0, self.topology())
        with self.assertRaises(ValueError):
            make_window_geometry(
                (20, 20), (-10, 10), (10, 30), -1, 10,
                (0, 0, 100, 100), self.topology(),
            )

    def test_boolean_values_are_not_accepted_as_integers(self):
        valid_topology = self.topology()
        invalid_factories = (
            lambda: MonitorGeometry(True, (0, 0, 1, 1), True),
            lambda: MonitorGeometry(1, (False, 0, 1, 1), True),
            lambda: make_window_geometry(
                (True, 20), (-10, 10), (10, 30), 96, 10,
                (0, 0, 100, 100), valid_topology,
            ),
            lambda: make_window_geometry(
                (20, 20), (False, 10), (10, 30), 96, 10,
                (0, 0, 100, 100), valid_topology,
            ),
            lambda: make_window_geometry(
                (20, 20), (-10, 10), (10, 30), True, 10,
                (0, 0, 100, 100), valid_topology,
            ),
            lambda: make_window_geometry(
                (20, 20), (-10, 10), (10, 30), 96, True,
                (0, 0, 100, 100), valid_topology,
            ),
            lambda: make_display_geometry((True, 100), 96, valid_topology),
        )
        for factory in invalid_factories:
            with self.subTest(factory=factory), self.assertRaises(ValueError):
                factory()

    def test_sequence_materialization_is_bounded_and_length_is_rechecked(self):
        class LyingSequence(Sequence):
            def __init__(self, declared_length):
                self.declared_length = declared_length
                self.reads = 0

            def __len__(self):
                return self.declared_length

            def __getitem__(self, index):
                self.reads += 1
                return MonitorGeometry(index + 1, (0, 0, 1, 1), index == 0)

        pair = LyingSequence(2)
        with self.assertRaisesRegex(ValueError, "exactly 2"):
            make_display_geometry(pair, 96, self.topology())
        self.assertEqual(pair.reads, 3)

        topology = LyingSequence(1)
        with self.assertRaisesRegex(ValueError, "1 through 64"):
            make_display_geometry((100, 100), 96, topology)
        self.assertEqual(topology.reads, 65)

    def test_same_window_geometry_accepts_topology_reordering_only(self):
        expected = self.window()
        reordered = make_window_geometry(
            expected.client_size,
            expected.client_origin,
            expected.client_end,
            expected.dpi,
            expected.monitor_handle,
            expected.monitor_bounds,
            tuple(reversed(self.topology())),
        )
        changed_dpi = make_window_geometry(
            expected.client_size,
            expected.client_origin,
            expected.client_end,
            expected.dpi + 1,
            expected.monitor_handle,
            expected.monitor_bounds,
            self.topology(),
        )

        self.assertTrue(same_window_geometry(expected, reordered))
        self.assertFalse(same_window_geometry(expected, changed_dpi))
        self.assertFalse(same_window_geometry(None, None))
        self.assertFalse(same_window_geometry(expected, None))

    def test_same_display_geometry_checks_validity_and_all_fields(self):
        topology = self.topology()
        expected = make_display_geometry((100, 100), 96, topology)
        reordered = make_display_geometry((100, 100), 96, tuple(reversed(topology)))
        changed_dpi = make_display_geometry((100, 100), 120, topology)

        self.assertTrue(same_display_geometry(expected, reordered))
        self.assertFalse(same_display_geometry(expected, changed_dpi))
        self.assertFalse(same_display_geometry(None, None))
        self.assertFalse(same_display_geometry(expected, None))

        object.__setattr__(expected, "dpi", True)
        self.assertFalse(same_display_geometry(expected, expected))

    def test_comparison_rejects_corrupted_window_snapshot(self):
        snapshot = self.window()
        object.__setattr__(snapshot, "monitor_handle", 999)
        self.assertFalse(same_window_geometry(snapshot, snapshot))


if __name__ == "__main__":
    unittest.main()
# Layout: OpenAI-Codex_layout_architect
