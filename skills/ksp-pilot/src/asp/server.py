"""Persistent local command server and KSP flight lifecycle."""

import fcntl
import json
import logging
import os
import signal
import socketserver
import threading
import time
import uuid
from contextlib import ExitStack, contextmanager
from pathlib import Path

import krpc

from .aircraft import Aircraft, FlightEnded
from .session import Session, now


def endpoint():
    directory = Path(f"/tmp/asp-{os.getuid()}")
    directory.mkdir(mode=0o700, exist_ok=True)
    stat = directory.lstat()
    if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
        raise PermissionError(f"Unsafe permissions on {directory}")
    return directory / "server.sock"


class NoActiveFlight(RuntimeError):
    """The client requested a flight command while the server was waiting."""


class Handler(socketserver.StreamRequestHandler):
    timeout = 15

    def handle(self):
        manager = self.server.manager
        command = "request"
        try:
            request = json.loads(self.rfile.readline())
            command = request.pop("command")
            reply = {"result": manager.request(command, **request)}
        except (NoActiveFlight, FlightEnded) as exc:
            manager.log.info("%s declined. %s", command, exc)
            reply = {"error": str(exc)}
        except (Exception, SystemExit) as exc:
            manager.log.exception("%s failed", command)
            reply = {"error": f"{type(exc).__name__}: {exc}"}
        try:
            self.wfile.write(json.dumps(reply).encode() + b"\n")
        except (BrokenPipeError, ConnectionResetError):
            manager.log.info("Client disconnected during %s", command)


@contextmanager
def log_to(log, handler):
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    try:
        yield
    finally:
        log.removeHandler(handler)
        handler.close()


class FlightManager:
    def __init__(self, host, port, log):
        self.host = host
        self.port = port
        self.log = log
        self.session = None
        self.state = "connecting"

    def request(self, command, **data):
        # Pin the request to one flight, including long-running queries.
        session = self.session
        if session is not None:
            return session.request(command, **data)
        if command == "status":
            return {
                "server": {"status": self.state, "session": None},
                "connection": {
                    "host": self.host,
                    "port": self.port,
                    "status": "connected" if self.state == "waiting" else self.state,
                },
                "controller": {"script": None},
            }
        raise NoActiveFlight("No active flight. Load a vessel and check asp status.")

    def run(self, stop):
        last_error = None
        while not stop.is_set():
            self.state = "connecting"
            try:
                # A fresh connection scopes all remote handles and subscriptions
                # to one flight, even if KSP reuses vessel IDs after a revert.
                with krpc.connect(
                    name="ASP", address=self.host, port=self.port, timeout=10
                ) as connection:
                    if self.wait_for_vessel(connection, stop):
                        self.fly(connection, stop)
                last_error = None
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
                if error != last_error:
                    self.log.warning("Flight unavailable. Retrying. %s", error)
                    last_error = error
            self.state = "reconnecting"
            stop.wait(1)

    def wait_for_vessel(self, connection, stop):
        self.state = "waiting"
        service = connection.krpc
        announced = False
        while not stop.is_set():
            if service.game_scene == service.GameScene.flight:
                vessel = connection.space_center.active_vessel
                if vessel is not None and vessel.parts.all:
                    return True
            if not announced:
                self.log.info("Connected to kRPC. Waiting for an active vessel.")
                announced = True
            stop.wait(1)
        return False

    def fly(self, connection, stop):
        self.state = "initializing"
        plane = Aircraft(
            connection.space_center, connection.add_stream, connection, self.log
        )
        first = plane.read()
        plane.check_flight()
        plane.parts_lost = False
        folder = Path("logs") / (
            now().strftime("%Y-%m-%d_%H-%M-%S_") + uuid.uuid4().hex
        )
        (folder / "deployments").mkdir(parents=True)
        with (
            log_to(self.log, logging.FileHandler(folder / "server.log")),
            (folder / "telemetry.jsonl").open("w") as records,
        ):
            session = Session(plane, folder, self.log, records, self.host, self.port)
            session.latest = first
            session.observed_at = time.monotonic()
            self.log.info(
                "Flight ready. Vessel %s, logs in %s", first.vessel_name, folder
            )
            self.session = session
            try:
                session.run(stop)
            except FlightEnded as exc:
                self.log.info("Flight ended. %s", exc)
            except Exception as exc:
                self.log.warning("Flight interrupted. %s: %s", type(exc).__name__, exc)
            finally:
                self.state = "reconnecting"
                self.session = None
                session.close()
                self.log.info("Session %s closed", folder.name)


def start(host, port):
    with ExitStack() as stack:
        address = endpoint()
        guard = stack.enter_context(address.with_suffix(".lock").open("a+"))
        try:
            fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Server already running. Check asp status.") from None
        address.unlink(missing_ok=True)
        stack.callback(address.unlink, missing_ok=True)

        Path("logs").mkdir(exist_ok=True)
        log = logging.Logger("asp", logging.INFO)
        stack.enter_context(log_to(log, logging.StreamHandler()))
        stack.enter_context(log_to(log, logging.FileHandler("logs/server.log")))
        stack.callback(log.info, "Server shutdown")
        server = stack.enter_context(
            socketserver.ThreadingUnixStreamServer(str(address), Handler)
        )
        server.manager = FlightManager(host, port, log)
        stop = threading.Event()
        for sig in (signal.SIGINT, signal.SIGTERM):
            old = signal.signal(sig, lambda *_: stop.set())
            stack.callback(signal.signal, sig, old)
        thread = threading.Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        stack.callback(server.shutdown)
        log.info("ASP listening. kRPC target %s:%s. Press Ctrl+C to stop.", host, port)
        server.manager.run(stop)
