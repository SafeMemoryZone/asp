import math
import unittest
from types import SimpleNamespace

from asp import Observation
from asp.context import readonly
from asp.pilot import (
    bearing_to,
    distance_to,
    ground_track,
    heading_error,
    remaining_delta_v,
    runway_offset,
    surface_velocity,
)


class NavigationTests(unittest.TestCase):
    def test_read_only_orbit_and_node_queries(self):
        frame = object()
        orbit = readonly(
            SimpleNamespace(
                position_at=lambda ut, ref: (ut, 0, 0),
                speed_at=lambda ut: 100 + ut,
                orbital_speed_at=lambda ut: 100 + ut,
            )
        )
        node = readonly(
            SimpleNamespace(
                burn_vector=lambda ref: (1, 2, 3) if ref is frame else None,
                remaining_burn_vector=lambda ref: (0, 0, 1),
                remove=lambda: None,
            )
        )
        self.assertEqual(orbit.position_at(10, readonly(frame)), (10, 0, 0))
        self.assertEqual(orbit.speed_at(10), 110)
        self.assertEqual(orbit.orbital_speed_at(10), 110)
        self.assertEqual(node.burn_vector(readonly(frame)), (1, 2, 3))
        self.assertEqual(node.remaining_burn_vector(readonly(frame)), (0, 0, 1))
        with self.assertRaises(PermissionError):
            node.remove()

    def test_remaining_delta_v_ignores_transverse_error(self):
        burn = (3, 4, 0)
        self.assertAlmostEqual(remaining_delta_v((3, 4, 6.6), burn), 5)
        self.assertEqual(remaining_delta_v((0, 0, 6.6), burn), 0)
        self.assertAlmostEqual(remaining_delta_v((-3, -4, 6.6), burn), -5)
        for invalid in ((0, 0, 0), (1, 2), (math.inf, 0, 0)):
            with self.assertRaises(ValueError):
                remaining_delta_v(burn, invalid)
        with self.assertRaises(ValueError):
            remaining_delta_v((0, 0, math.nan), burn)

    def test_shortest_turn(self):
        self.assertEqual(heading_error(1, 359), 2)
        self.assertEqual(heading_error(359, 1), -2)
        self.assertEqual(heading_error(180, 0), -180)

    def test_surface_velocity_up_north_east(self):
        obs = Observation(
            latitude=0, longitude=90, velocity=(-3, 2, -1), vertical_speed=-1
        )
        up, north, east = surface_velocity(obs)
        self.assertEqual((up, north), (-1, 2))
        self.assertAlmostEqual(east, 3)

    def test_track_ignores_vertical_velocity(self):
        self.assertIsNone(ground_track(Observation(velocity=(120, 0, 0.001))))
        self.assertAlmostEqual(ground_track(Observation(velocity=(120, 1, 1))), 45)
        east = Observation(latitude=30, longitude=90, velocity=(-20, 0, 0))
        self.assertAlmostEqual(ground_track(east), 90)

    def test_dateline_and_undefined_bearing(self):
        o = Observation(body_radius=600000, longitude=179)
        self.assertAlmostEqual(distance_to(o, 0, -179), 600000 * math.radians(2))
        self.assertAlmostEqual(bearing_to(o, 0, -179), 90)
        self.assertIsNone(bearing_to(o, 0, 179))
        self.assertIsNone(bearing_to(o, 0, -1))
        with self.assertRaises(ValueError):
            distance_to(Observation(), 0, 1)

    def test_threshold_and_reciprocal_runways(self):
        o = Observation(body_radius=600000, latitude=0.001, longitude=-0.01)
        east = runway_offset(o, 0, 0, 90)
        self.assertAlmostEqual(east.along, -600000 * math.radians(0.01))
        self.assertAlmostEqual(east.right, -600000 * math.radians(0.001))
        west = runway_offset(o, 0, 0, 270)
        self.assertAlmostEqual(west.along, -east.along)
        self.assertAlmostEqual(west.right, -east.right)
        self.assertEqual(runway_offset(o, o.latitude, o.longitude, 90), (0, 0))
