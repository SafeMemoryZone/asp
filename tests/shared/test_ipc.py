"""Exercise the actual local command channel with a simulated flight."""

import io
import json
import logging
import tempfile
import threading
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from asp import Observation, ipc
from asp.cli import request
from asp.server import FlightManager, Handler
from asp.session import Session

from .fake_backend import FakeFlight


class CommandTests(unittest.TestCase):
    def setUp(self):
        # Keep Unix socket paths short even on macOS and isolate installed servers.
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(chdir(root))
        self.enterContext(
            patch.object(ipc.transport, "directory", return_value=Path("runtime"))
        )

    def test_stopped_and_starting(self):
        self.assertEqual(request("status")["server"]["status"], "stopped")
        with self.assertRaisesRegex(RuntimeError, "No running server"):
            request("observe")
        with (ipc.directory() / "server.lock").open("a+b") as guard:
            self.assertTrue(ipc.transport.lock(guard))
            self.assertEqual(request("status")["server"]["status"], "starting")
            with self.assertRaisesRegex(RuntimeError, "not accepting commands"):
                request("observe")

    def test_only_one_server_and_restart(self):
        with (
            ipc.listen(Handler),
            self.assertRaisesRegex(RuntimeError, "already running"),
            ipc.listen(Handler),
        ):
            self.fail("Duplicate listener started")
        with ipc.listen(Handler):
            self.assertTrue(ipc.running())
        self.assertFalse(ipc.running())

    def test_controller_round_trip(self):
        flight = FakeFlight(Observation(ut=2))
        log = logging.getLogger(__name__)
        manager = FlightManager("localhost", 50000, log)
        Path("test/deployments").mkdir(parents=True)
        session = manager.session = Session(flight, Path("test"), log, io.StringIO())
        session.latest = Observation(ut=1)
        source = """
from asp import Action

def setup(ctx):
    global mass
    mass = ctx.krpc.add_stream(getattr, ctx.vessel, "dry_mass")

def step(obs, dt):
    return Action(throttle=mass() / 200)

def info(obs):
    return "ready"
"""
        with ipc.listen(Handler) as server:
            server.manager = manager
            thread = threading.Thread(target=server.serve_forever, args=(0.01,))
            thread.start()
            try:
                session_id, fields, _ = request("snapshot")
                self.assertEqual(fields["ut"], 1)
                request("deploy", session=session_id, name="飛行.py", source=source)
                self.assertEqual(request("observe"), "ready")
                self.assertEqual(json.loads(request("observe", raw=True))["ut"], 1)
                with (
                    self.assertLogs(log, level="ERROR"),
                    self.assertRaisesRegex(RuntimeError, "Read-only"),
                ):
                    request(
                        "query",
                        source="setattr(ctx.control, 'throttle', 1)",
                        filename="test",
                        inline=True,
                    )

                session.tick()
            finally:
                server.shutdown()
                thread.join()
                session.close()
        self.assertEqual([a.throttle for a in flight.actions], [0.5])
        self.assertEqual(flight.subscriptions, [])
        self.assertEqual(flight.releases, 1)
        self.assertEqual(request("status")["server"]["status"], "stopped")
