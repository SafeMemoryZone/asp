import io
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock

from asp import Action, Observation
from asp.aircraft import Aircraft
from asp.scripts import checked
from asp.session import Session

from .fake_backend import FakeFlight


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

    def test_external_separation_drops_readable_booster_streams(self):
        plane = self.plane
        flight = FakeFlight()
        plane.add = flight.add
        plane.vessel = flight.vessel
        plane.vessel.resources = Mock(names=[])
        core, booster = Mock(propellant_names=[]), Mock(propellant_names=[])
        core.part.title, booster.part.title = "Core", "Booster"
        parts = plane.vessel.parts = Mock(
            all=[core.part, booster.part],
            engines=[core, booster],
            wheels=[],
            legs=[],
            launch_clamps=[],
        )
        plane.all_parts = flight.add(getattr, parts, "all")
        plane.refresh_parts()
        self.assertEqual(len(plane._read_parts()[0]), 2)
        self.assertFalse(plane.parts_lost)
        parts.all, parts.engines = [core.part], [core]
        self.assertEqual(len(plane._read_parts()[0]), 1)
        self.assertEqual(plane.engines, [core])
        self.assertTrue(plane.parts_lost)

    def test_staging_requires_expected_live_stage_and_rising_edge(self):
        for invalid in (None, True, 0, -1, 2.0):
            with (
                self.subTest(stage=invalid),
                self.assertRaisesRegex(ValueError, "expected_stage"),
            ):
                checked(Action(stage=True, expected_stage=invalid))
        plane = self.plane
        plane.control = Mock(current_stage=3)
        plane.batch = None
        plane.refresh_parts = Mock()
        action = checked(Action(stage=True, expected_stage=4, throttle=1))
        with self.assertRaisesRegex(ValueError, "Stage changed"):
            plane.apply(action)
        plane.control.activate_next_stage.assert_not_called()
        self.assertFalse(plane.owned)
        plane.control.current_stage = 4
        plane.apply(action)
        plane.control.current_stage = 3
        plane.apply(action)
        plane.control.activate_next_stage.assert_called_once()
        plane.apply(Action())
        plane.apply(Action(stage=True, expected_stage=3))
        self.assertEqual(plane.control.activate_next_stage.call_count, 2)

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
        plane.launch_clamps = 0
        plane.autopilot_error = lambda: -1
        plane.body = object()
        plane.current_body = lambda: plane.body
        plane.body_name = "Kerbin"
        plane.frame_epoch = 0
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
        plane._read_parts = Mock(side_effect=[Destroyed, Destroyed, ((), (), (), 12)])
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
