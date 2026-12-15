import io
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

from asp import Action, Observation
from asp.aircraft import Aircraft
from asp.cli import main
from asp.server import Session


class Destroyed(Exception):
    pass


class DamageTests(unittest.TestCase):
    def setUp(self):
        plane = self.plane = Aircraft.__new__(Aircraft)
        plane.log = Mock()
        plane.destroyed_error = Destroyed
        plane.part_streams = []
        plane.parts_lost = False
        plane.owned = plane.steering = plane.staging = False
        self.session = Session(plane, Path("test"), plane.log, io.StringIO())

    @patch("asp.cli.start")
    def test_command(self, start):
        main(["start-server"])
        start.assert_called_once_with("127.0.0.1", 50000)

    def test_partial_subscriptions_removed_on_repeated_loss(self):
        streams = [Mock() for _ in range(3)]
        pending = iter(streams)

        def subscribe():
            self.plane.part_streams.append(next(pending))
            raise Destroyed()

        self.plane._subscribe_parts = subscribe
        with self.assertRaises(Destroyed):
            self.plane.refresh_parts()
        for stream in streams:
            stream.remove.assert_called_once()
        self.assertEqual(self.plane.part_streams, [])
        self.assertTrue(self.plane.parts_dirty)

    def test_loss_invalidates_pending_action(self):
        plane = self.plane
        plane.check_flight = Mock()
        plane.read = Mock(return_value=Observation())
        plane.updated_at = None
        plane.parts_lost = True
        plane.apply = Mock()
        session = self.session
        session.module = Mock()
        session.ctx = Mock(_streams=ExitStack())
        session.first_action = Action(engines={0: True})
        session.latest = Observation(ut=-1)
        session.tick()
        plane.apply.assert_not_called()
        self.assertIsNone(session.module)
        self.assertIsNone(session.first_action)
        self.assertEqual(session.latest.engines, ())

    def test_vessel_destroyed_during_shutdown(self):
        plane = self.plane
        plane.owned = plane.steering = plane.staging = True
        plane.apply = Mock(side_effect=Destroyed)
        session = self.session
        session.module = Mock()
        session.module.teardown.side_effect = Destroyed
        session.ctx = Mock(_streams=ExitStack())
        remove = Mock()
        session.ctx._streams.callback(remove)
        session.close()
        session.close()
        remove.assert_called_once()
        plane.apply.assert_called_once()
        self.assertFalse(plane.owned or plane.steering or plane.staging)
        self.assertIsNone(session.ctx)
        self.assertTrue(session.closed)

    def test_engine_destroyed_during_write_is_never_retargeted(self):
        class LostEngine:
            @property
            def active(self):
                return True

            @active.setter
            def active(self, value):
                raise Destroyed()

        plane = self.plane
        plane.control = Mock()
        plane.engines = [LostEngine()]
        survivor = Mock(active=False)
        plane._subscribe_parts = lambda: setattr(plane, "engines", [survivor])
        with self.assertRaises(Destroyed):
            plane.apply(Action(engines={0: True}))
        self.assertEqual(plane.engines, [survivor])
        self.assertFalse(survivor.active)

    def test_repeated_loss_recovers_telemetry(self):
        plane = self.plane
        plane.previous = None
        plane.axes = [Mock(return_value=(1, 0, 0))] * 3
        plane.mu = plane.radius = 1
        plane.body_name = "Kerbin"
        obs = Observation()
        plane.streams = {
            key: Mock(return_value=getattr(obs, key))
            for key in (
                "ut",
                "velocity",
                "angular_velocity",
                "available_torque",
                "situation",
                "sas_mode",
                "control_input_mode",
            )
        }
        plane.streams["position"] = Mock(return_value=(1, 0, 0))
        plane._read_parts = Mock(side_effect=[Destroyed, Destroyed, ((), (), 12)])
        plane._subscribe_parts = Mock()
        self.assertEqual(plane.read().fuel_mass, 12)
        self.assertEqual(plane._subscribe_parts.call_count, 2)
        self.assertTrue(plane.parts_lost)

    def test_zero_parts_end_flight_even_with_advancing_clock(self):
        from asp.aircraft import FlightEnded

        plane = self.plane
        plane.connection = Mock()
        plane.scene = Mock(return_value=plane.connection.krpc.GameScene.flight)
        plane.vessel = Mock()
        plane.active = Mock(return_value=plane.vessel)
        plane.all_parts = Mock(return_value=[])
        plane.read = Mock(return_value=Observation(ut=101, situation="flying"))
        self.session.latest = Observation(ut=100)
        with self.assertRaisesRegex(FlightEnded, "no parts"):
            self.session.tick()
        plane.read.assert_not_called()
        self.assertEqual(self.session.latest.ut, 100)

        # A deployment may arrive before the next stream update.
        plane.all_parts.return_value = [object()]
        plane.vessel.parts.all = []
        with self.assertRaisesRegex(FlightEnded, "no parts"):
            self.session.deploy("invalid.py", "raise AssertionError()")
        with self.assertRaisesRegex(FlightEnded, "no parts"):
            plane.refresh_parts()
