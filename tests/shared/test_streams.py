import io
import json
import threading
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock

from asp import Action, Observation
from asp.aircraft import Aircraft
from asp.backend import FlightEnded
from asp.session import Session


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
