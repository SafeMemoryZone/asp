import io
import logging
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from asp import Observation
from asp.aircraft import Aircraft, FlightEnded
from asp.server import FlightManager, log_to


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.log = logging.Logger("test")
        self.manager = FlightManager("localhost", 50000, self.log)

    def test_waiting_allows_status_only(self):
        conn = Mock()
        conn.krpc.game_scene = "editor"
        stop = Mock()
        stop.is_set.side_effect = [False, True]
        self.assertFalse(self.manager.wait_for_vessel(conn, stop))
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

    @patch("asp.server.krpc.connect")
    @patch("asp.server.Aircraft")
    def test_reconnect_revert_loss_and_redeploy(self, aircraft, connect):
        stop = Mock()
        stop.is_set.return_value = False
        stop.wait.side_effect = [False] * 5
        connections = [MagicMock() for _ in range(3)]
        for conn in connections:
            conn.__enter__.return_value = conn
            conn.krpc.game_scene = conn.krpc.GameScene.flight
        connect.side_effect = [ConnectionError("offline"), *connections]
        planes = [Mock(parts_lost=False, updated_at=None) for _ in connections]
        aircraft.side_effect = planes
        ids = []
        source = """from asp import Action
def step(obs, dt): return Action()
def info(obs): return 'ready'
"""

        def deploy(_callback):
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

        first = Observation(ut=20, vessel_name="Plane")
        for plane in planes:
            plane.streams = {"ut": Mock()}
            plane.connection.add_stream_update_callback.side_effect = deploy
        planes[0].read.side_effect = [first, Observation(ut=1)]
        planes[1].read.side_effect = [first, RuntimeError("vessel destroyed")]
        planes[2].read.return_value = first

        def finish(_callback):
            deploy(_callback)
            stop.is_set.return_value = True

        planes[2].connection.add_stream_update_callback.side_effect = finish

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
            for conn, plane in zip(connections, planes):
                conn.__exit__.assert_called_once()
                plane.release.assert_called_once()
            self.assertIsNone(self.manager.session)

    def test_empty_vessel_cannot_reopen_session(self):
        conn = Mock()
        conn.krpc.game_scene = conn.krpc.GameScene.flight
        vessel = conn.space_center.active_vessel
        vessel.parts.all = []
        stop = Mock()
        stop.is_set.side_effect = [False, False, True]
        stop.wait.side_effect = lambda _: setattr(vessel.parts, "all", [object()])
        self.assertTrue(self.manager.wait_for_vessel(conn, stop))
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
