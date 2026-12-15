import math
import unittest

from asp import Observation
from asp.pilot import (
    bearing_to,
    distance_to,
    ground_track,
    heading_error,
    runway_offset,
)


class NavigationTests(unittest.TestCase):
    def test_shortest_turn(self):
        self.assertEqual(heading_error(1, 359), 2)
        self.assertEqual(heading_error(359, 1), -2)
        self.assertEqual(heading_error(180, 0), -180)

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
