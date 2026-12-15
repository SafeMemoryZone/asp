import io
import logging
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock

from asp import Observation
from asp.aircraft import Aircraft, KRPCBackend
from asp.backend import FlightEnded
from asp.server import FlightManager, log_to

from .fake_backend import FakeBackend, FakeFlight


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.log = logging.getLogger(__name__)
        self.log.setLevel(logging.INFO)
        self.manager = FlightManager("localhost", 50000, self.log)

    def test_waiting_allows_status_only(self):
        backend = FakeBackend(None)
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        with backend.connect("localhost", 50000):
            self.assertFalse(self.manager.wait_for_vessel(backend, stop))
        state = self.manager.request("status")
        self.assertEqual(state["server"]["status"], "waiting")
        self.assertIsNone(state["server"]["session"])
        for command in ("snapshot", "deploy", "query", "observe", "down"):
            with self.assertRaisesRegex(RuntimeError, "No active flight"):
                self.manager.request(command)

    def test_vessel_and_scene_boundaries(self):
        aircraft = Aircraft.__new__(Aircraft)
        aircraft.connection = Mock()
        flight = aircraft.connection.krpc.GameScene.flight
        aircraft.vessel = object()
        aircraft.all_parts = Mock(return_value=[object()])
        aircraft.scene = Mock(return_value=flight)
        aircraft.active = Mock(return_value=aircraft.vessel)
        aircraft.check_flight()
        aircraft.active.return_value = object()
        with self.assertRaisesRegex(FlightEnded, "vessel"):
            aircraft.check_flight()
        aircraft.scene.return_value = "editor"
        with self.assertRaisesRegex(FlightEnded, "scene"):
            aircraft.check_flight()

    def test_reconnect_revert_loss_and_redeploy(self):
        first = Observation(ut=20, vessel_name="Plane")
        flights = [
            FakeFlight(first, Observation(ut=1)),
            FakeFlight(first, RuntimeError("vessel destroyed")),
            FakeFlight(first),
        ]
        backend = FakeBackend(ConnectionError("offline"), *flights)
        self.manager = FlightManager("localhost", 50000, self.log, backend.connect)
        # Bound retries so a failed assertion in the server loop cannot hang CI.
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False] * 5
        ids = []
        source = """from asp import Action
def step(obs, dt): return Action()
def info(obs): return 'ready'
"""

        def deploy():
            manager = self.manager
            session_id, *_ = manager.request("snapshot")
            self.assertIsNone(manager.request("status")["controller"]["script"])
            if ids:
                with self.assertRaisesRegex(RuntimeError, "Flight changed"):
                    manager.request(
                        "deploy", session=ids[-1], name="old.py", source=source
                    )
            ids.append(session_id)
            manager.request("deploy", session=session_id, name="test.py", source=source)

        def finish():
            deploy()
            stop.is_set.return_value = True

        flights[0].on_start = flights[1].on_start = deploy
        flights[2].on_start = finish

        console = io.StringIO()
        with tempfile.TemporaryDirectory() as root, chdir(root):
            Path("logs").mkdir()
            with (
                log_to(self.log, logging.StreamHandler(console)),
                log_to(self.log, logging.FileHandler("logs/server.log")),
            ):
                self.manager.run(stop)
            self.assertEqual(len(set(ids)), 3)
            self.assertEqual(console.getvalue(), Path("logs/server.log").read_text())
            self.assertIn("offline", console.getvalue())
            for session_id, reason in zip(ids, ("backwards", "destroyed", "closed")):
                folder = Path("logs") / session_id
                self.assertIn(reason, (folder / "server.log").read_text())
                self.assertTrue((folder / "deployments/001_test.py").exists())
            self.assertEqual(backend.closed, 3)
            for flight in flights:
                self.assertEqual(flight.releases, 1)
            self.assertIsNone(self.manager.session)

    def test_empty_vessel_cannot_reopen_session(self):
        conn = Mock()
        conn.krpc.game_scene = conn.krpc.GameScene.flight
        vessel = conn.space_center.active_vessel
        vessel.parts.all = []
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        stop.wait.side_effect = lambda _: setattr(vessel.parts, "all", [object()])
        self.assertTrue(self.manager.wait_for_vessel(KRPCBackend(conn), stop))
        stop.wait.assert_called_once()

    def test_waiting_query_returns_error_without_traceback(self):
        from asp.server import Handler

        handler = Handler.__new__(Handler)
        handler.server = Mock(manager=self.manager)
        handler.rfile = io.BytesIO(b'{"command":"query"}\n')
        handler.wfile = io.BytesIO()
        with self.assertLogs(self.log, level="INFO") as logs:
            handler.handle()
        self.assertIn(b"No active flight", handler.wfile.getvalue())
        self.assertEqual(logs.records[0].levelno, logging.INFO)
        self.assertIsNone(logs.records[0].exc_info)
