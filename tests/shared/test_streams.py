import io
import json
import threading
import unittest
from contextlib import ExitStack
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from asp import Action, Observation
from asp.aircraft import Aircraft
from asp.backend import FlightEnded
from asp.session import Session

from .fake_backend import FakeFlight


class StreamTests(unittest.TestCase):
    def setUp(self):
        # Exercise the adapter's real callback registration with offline streams.
        plane = self.plane = Aircraft.__new__(Aircraft)
        plane.parts_lost = False
        plane.updated_at = None
        plane.connection = Mock()
        plane.read = Mock()
        plane.check_flight = Mock()
        plane.apply = Mock()
        plane.release = Mock()
        plane.streams = {"ut": Mock()}
        self.records = io.StringIO()
        session = self.session = Session(plane, Path("test"), Mock(), self.records)
        session.latest = Observation(ut=10)
        session.module = Mock(_step_ctx=False)
        session.module.step.return_value = Action()
        session.ctx = Mock(_streams=ExitStack())

    def test_burst_during_action_reads_latest_once(self):
        stop = threading.Event()
        self.addCleanup(stop.set)
        conn = self.plane.connection
        clock = self.plane.streams["ut"]
        self.plane.read.return_value = Observation(ut=10.25)

        def apply(action):
            if self.plane.apply.call_count == 1:
                notify = conn.add_stream_update_callback.call_args.args[0]
                for ut in (10.5, 11, 12):
                    self.plane.read.return_value = Observation(ut=ut)
                    notify()
            else:
                stop.set()

        self.plane.apply.side_effect = apply
        timer = threading.Timer(2, stop.set)
        timer.start()
        try:
            self.session.run(stop)
        finally:
            timer.cancel()
        rows = [json.loads(line) for line in self.records.getvalue().splitlines()]
        self.assertEqual([row["dt"] for row in rows], [0.25, 1.75])
        self.assertEqual(self.plane.read.call_count, 2)
        self.session.module.step.assert_called_with(Observation(ut=12), 1.75)
        conn.remove_stream_update_callback.assert_called_once_with(
            conn.add_stream_update_callback.call_args.args[0]
        )
        clock.remove_end_callback.assert_called_once()

    def test_pause_then_rewind(self):
        self.plane.read.side_effect = [Observation(ut=10), Observation(ut=9)]
        self.session.tick()
        self.session.module.step.assert_not_called()
        with self.assertRaises(FlightEnded):
            self.session.tick()
        self.session.close()
        self.assertIsNone(self.session.module)
        self.plane.apply.assert_not_called()
        self.assertEqual(self.records.getvalue(), "")

    def test_clock_end_wakes_reader_and_detaches_callbacks(self):
        stop = threading.Event()
        clock = self.plane.streams["ut"]

        def read():
            if self.plane.read.call_count == 1:
                clock.add_end_callback.call_args.args[0](ConnectionError())
                return Observation(ut=10)
            raise ConnectionError()

        self.plane.read.side_effect = read
        timer = threading.Timer(2, stop.set)
        timer.start()
        try:
            with self.assertRaises(ConnectionError):
                self.session.run(stop)
        finally:
            timer.cancel()
        clock.remove_end_callback.assert_called_once()
        self.plane.connection.remove_stream_update_callback.assert_called_once()

    def test_same_vessel_enters_mun_frame_without_redeploying(self):
        flight = FakeFlight()
        v = flight.vessel
        leg = SimpleNamespace(
            part=SimpleNamespace(title="LT-2"), deployed=True, is_grounded=False, load=0
        )
        engine = SimpleNamespace(
            part=SimpleNamespace(title="Poodle", stage=2, decouple_stage=1),
            active=True,
            has_fuel=True,
            thrust=0,
            available_thrust=250000,
            max_thrust=250000,
            propellant_names=[],
        )
        v.parts = SimpleNamespace(
            all=[leg.part, engine.part],
            engines=[engine],
            wheels=[],
            legs=[leg],
            launch_clamps=[],
        )
        v.auto_pilot = SimpleNamespace(engaged=False)
        v.resources = SimpleNamespace(names=[])
        v.control = SimpleNamespace()
        v.flight = lambda: SimpleNamespace()
        v.reference_frame = object()
        v.position = lambda frame: (frame, 0, 0)
        v.velocity = lambda frame: (0, frame, 0)
        v.angular_velocity = lambda frame: (0, 0, frame)
        v.orbit = SimpleNamespace(
            speed=1200,
            apoapsis_altitude=90000,
            periapsis_altitude=80000,
            time_to_apoapsis=100,
            time_to_periapsis=60,
            body=SimpleNamespace(
                name="Kerbin",
                reference_frame=10,
                gravitational_parameter=100,
                equatorial_radius=9,
                surface_height=lambda lat, lon: 42,
            ),
        )
        space = SimpleNamespace(
            active_vessel=v, ut=1, transform_direction=lambda axis, src, dst: axis
        )
        conn = SimpleNamespace(
            krpc=SimpleNamespace(game_scene=1, GameScene=SimpleNamespace(flight=1))
        )
        plane = Aircraft(space, flight.add, conn)
        for key in plane.streams.keys() - {
            "ut",
            "apoapsis_altitude",
            "periapsis_altitude",
            "time_to_apoapsis",
            "time_to_periapsis",
            "orbital_speed",
            "position",
            "velocity",
            "angular_velocity",
        }:
            plane.streams[key] = Mock(return_value=getattr(Observation(), key))
        session = Session(plane, Path("test"), Mock(), self.records)
        kerbin_orbit = v.orbit
        session.latest = plane.read()
        self.assertEqual(session.latest.frame_epoch, 0)
        self.assertFalse(session.latest.autopilot_engaged)
        self.assertIsNone(session.latest.autopilot_error)
        self.assertEqual(session.latest.orbital_speed, 1200)
        session.ctx = session.context(writable=True)
        session.module = controller = Mock(_step_ctx=True)
        controller.step.return_value = Action()
        plane.apply = Mock()
        session.first_action = Action(throttle=1)
        self.assertEqual(session.ctx.terrain.height(0, 0), 42)
        old = [
            *plane.axes,
            *(plane.streams[k] for k in ("position", "velocity", "angular_velocity")),
        ]
        v.orbit = SimpleNamespace(
            speed=1200,
            apoapsis_altitude=90000,
            periapsis_altitude=80000,
            time_to_apoapsis=100,
            time_to_periapsis=60,
            body=SimpleNamespace(
                name="Mun",
                reference_frame=5,
                gravitational_parameter=50,
                equatorial_radius=4,
                surface_height=lambda lat, lon: 7,
            ),
        )
        v.orbit.speed = 450
        v.auto_pilot.engaged = True
        v.auto_pilot.error = 1.3
        leg.is_grounded, leg.load = True, 12
        space.ut = 2
        session.tick()
        obs = session.latest
        self.assertEqual(
            (obs.body_name, obs.body_radius, obs.local_gravity), ("Mun", 4, 2)
        )
        connection = session.request("status")["connection"]
        self.assertEqual(connection["body"], "Mun")
        self.assertTrue(connection["autopilot_engaged"])
        self.assertTrue(obs.autopilot_engaged)
        self.assertEqual(obs.autopilot_error, 1.3)
        self.assertEqual(obs.orbital_speed, 450)
        self.assertEqual(obs.engines[0].decouple_stage, 1)
        self.assertTrue(obs.legs[0].is_grounded)
        self.assertEqual(obs.legs[0].load, 12)
        self.assertEqual(Observation.from_dict(asdict(obs)), obs)
        self.assertEqual(obs.frame_epoch, 1)
        self.assertEqual(obs.position, (5, 0, 0))
        self.assertEqual(obs.velocity, (0, 5, 0))
        self.assertEqual(obs.angular_velocity, (0, 0, 5))
        self.assertEqual(obs.acceleration, (0, 0, 0))
        self.assertTrue(all(stream not in flight.subscriptions for stream in old))
        self.assertIs(session.ctx.body, v.orbit.body)
        self.assertEqual(session.ctx.terrain.height(0, 0), 7)
        self.assertEqual(session.context().body.name, "Mun")
        controller.step.assert_called_once_with(obs, 1, session.ctx)
        plane.apply.assert_called_once_with(Action())

        space.ut = 3
        session.tick()
        self.assertEqual(session.latest.frame_epoch, 1)
        v.orbit = kerbin_orbit
        space.ut = 4
        session.tick()
        self.assertEqual(session.latest.frame_epoch, 2)
        self.assertEqual(session.latest.position, (10, 0, 0))
        self.assertEqual(session.latest.body_name, "Kerbin")
        self.assertEqual(session.ctx.terrain.height(0, 0), 42)
