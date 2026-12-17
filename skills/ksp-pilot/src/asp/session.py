import json
import math
import threading
import time
import uuid
from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
from enum import Enum
from functools import lru_cache
from pathlib import Path

from . import scripts
from .backend import Flight, FlightEnded
from .context import FlightContext, SessionInfo
from .monitor import Metrics


def now():
    return datetime.now(UTC)


def clean(value):
    """JSON has no NaN or infinity. Mark unavailable readings with null."""
    if is_dataclass(value) and not isinstance(value, type):
        return clean(asdict(value))
    if isinstance(value, Enum):
        return value.name
    if isinstance(value, dict):
        return {key: clean(v) for key, v in value.items()}
    if isinstance(value, (tuple, list)):
        return [clean(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


class Session:
    def __init__(
        self, plane: Flight, folder, log, records, host="localhost", port=50000
    ):
        self.plane = plane
        self.folder = folder
        self.last_dt = 0.0
        self.log = log
        self.records = records
        self.lock = threading.Lock()
        self.queries = {}
        self.query_lock = threading.Lock()
        self.latest = None
        self.module = self.version = self.ctx = None
        self.first_action = None
        self.count = 0
        self.closed = False
        self.generation = 0
        self.details = SessionInfo(folder.name, str(folder.resolve()), host, port)
        self.metrics = Metrics()
        self.observed_at = None
        self.height = lru_cache(8192)(self._height)

    def _height(self, lat, lon):
        if self.closed:
            raise RuntimeError("Session ended during terrain survey")
        return self.plane.surface_height(lat, lon)

    def context(self, writable=False, preparing=False):
        return FlightContext(
            self.plane,
            self.latest,
            self.details,
            self.log,
            writable=writable,
            height=self.height,
            preparing=preparing,
        )

    def teardown(self, module, ctx):
        if ctx is None:
            return
        try:
            with ctx._streams:
                if hasattr(module, "teardown"):
                    module.teardown(ctx)
        except (Exception, SystemExit):
            self.metrics.errors += 1
            self.log.exception("teardown failed")

    def unload(self):
        self.generation += 1
        self.teardown(self.module, self.ctx)
        self.module = self.version = self.ctx = self.first_action = None
        self.metrics.deployed = None
        self.metrics.iterations = 0
        try:
            self.plane.release()
        except Exception:
            self.metrics.errors += 1
            self.log.exception("Controller unloaded but control release failed")
            if not self.closed:
                raise
            return
        self.log.info("Controller unloaded and controls released")

    def deploy(self, name, source):
        name = Path(name).name
        with self.lock:
            generation, snapshot, dt = self.generation, self.latest, self.last_dt
        self.plane.check_flight(live=True)
        candidate = scripts.load(source, name, snapshot, dt, self.context())
        ctx = self.context(preparing=True)
        first = None
        try:
            if hasattr(candidate, "setup"):
                if candidate.setup(ctx) is not None:
                    raise TypeError("setup must return None")
                # Retain exactly one invocation of setup and one first step.
                # Only a successfully validated controller can apply its Action.
                with self.lock:
                    ctx.observation, dt = self.latest, self.last_dt
                first = scripts.step(candidate, ctx.observation, dt, ctx)
                scripts.describe(candidate, ctx.observation, ctx)
            self.plane.check_flight(live=True)
            with self.lock:
                if self.closed or generation != self.generation:
                    raise RuntimeError("Controller changed during validation")
                path = self.folder / "deployments" / f"{self.count + 1:03}_{name}"
                path.write_text(source, encoding="utf-8")
                self.teardown(self.module, self.ctx)
                self.count += 1
                self.generation += 1
                ctx._access(self.plane, True)
                self.module, self.version, self.ctx = candidate, path.name, ctx
                self.first_action = first
                self.metrics.deployed = time.monotonic()
                self.metrics.iterations = 0
                self.log.info("Deployed %r", path.name)
                return f"Deployed {path.name}"
        except (Exception, SystemExit):
            self.teardown(candidate, ctx)
            raise

    def query(self, source, filename, inline, write=False, timeout=None):
        if timeout is not None and (type(timeout) is not int or timeout <= 0):
            raise ValueError("Query timeout must be a positive number of seconds")
        key = uuid.uuid4().hex
        with self.lock:
            if self.closed:
                raise RuntimeError("Session ended")
            ctx = self.context(write is True)
            if timeout is not None:
                ctx._deadline = time.monotonic() + timeout
            with self.query_lock:
                self.queries[key] = (filename, ctx)
        try:
            self.log.info("Query %s %r write=%s", key, filename, write)
            result = clean(scripts.query(ctx, source, filename, inline))
            ctx.check_cancelled()
            json.dumps(result, allow_nan=False)
            return result
        finally:
            with self.query_lock:
                del self.queries[key]

    def cancel_queries(self):
        with self.query_lock:
            for _, ctx in self.queries.values():
                ctx._cancelled = True

    def request(self, command, **data):
        if self.closed:
            raise RuntimeError("Session ended")
        if command == "status":
            state = self.metrics.snapshot(self)
            with self.query_lock:
                if self.queries:
                    state["queries"] = {
                        key: name for key, (name, _) in self.queries.items()
                    }
            return state
        if command == "cancel":
            key = data["id"]
            with self.query_lock:
                if key not in self.queries:
                    raise ValueError("Unknown query ID. Check asp status.")
                self.queries[key][1]._cancelled = True
            return f"Cancellation requested for {key}"
        if command == "deploy":
            if data.pop("session", None) != self.details.id:
                raise RuntimeError(
                    "Flight changed during validation. Inspect asp status."
                )
            return self.deploy(**data)
        if command == "query":
            return self.query(**data)
        if command == "observe" and data.get("raw"):
            return json.dumps(clean(self.latest), allow_nan=False)
        if command == "snapshot":
            return self.details.id, asdict(self.latest), self.last_dt
        if command == "invalid":
            self.log.warning("Client validation failed: %s", data["error"])
            return ""
        with self.lock:
            if self.closed:
                raise RuntimeError("Session ended")
            if command == "down":
                self.unload()
                return "Controller unloaded"
            if command == "observe":
                if self.module:
                    try:
                        return scripts.describe(
                            self.module, self.latest, self.context()
                        )
                    except (Exception, SystemExit):
                        self.metrics.errors += 1
                        raise
                return json.dumps(clean(self.latest), allow_nan=False)
            raise ValueError("Unknown command")

    def tick(self):
        start = time.monotonic()
        stamp = now().isoformat()
        action = None
        with self.lock:
            self.plane.check_flight()
            obs = self.plane.read()
            dt = obs.ut - self.latest.ut
            if obs.body_name != self.latest.body_name:
                self.log.info(
                    "Body changed from %s to %s", self.latest.body_name, obs.body_name
                )
                self.generation += 1
                self.cancel_queries()
                # Isolate late results from surveys still using the old cache.
                self.height = lru_cache(8192)(self._height)
                self.first_action = None
                if self.ctx is not None:
                    self.ctx._access(self.plane, True)
                    self.ctx._height = self.height
                    self.ctx.observation = obs
            self.latest = obs
            self.observed_at = self.plane.updated_at or time.monotonic()
            if self.plane.parts_lost:
                self.plane.parts_lost = False
                self.log.warning("Part loss invalidated controller and engine indices")
                self.unload()
            if dt < 0:
                raise FlightEnded("Simulation time moved backwards")
            if dt == 0:
                return
            self.last_dt = dt
            version = self.version
            if self.module:
                self.ctx.observation = obs
                try:
                    action = self.first_action or scripts.step(
                        self.module, obs, dt, self.ctx
                    )
                    self.first_action = None
                    self.plane.check_flight()
                    self.plane.apply(action)
                    self.metrics.iterations += 1
                except FlightEnded:
                    raise
                except (Exception, SystemExit):
                    action = None
                    self.metrics.errors += 1
                    self.log.exception("step failed for %s", version)
                    self.unload()
        record = {
            "timestamp": stamp,
            "dt": dt,
            "deployment": version,
            "observation": clean(obs),
            "action": asdict(action) if action else None,
            "elapsed": time.monotonic() - start,
        }
        print(json.dumps(record, allow_nan=False), file=self.records, flush=True)
        self.metrics.samples.append((start, time.monotonic() - start))

    def run(self, stop):
        # One pending wakeup regardless of how many updates arrive during a
        # step. Never block the kRPC dispatcher with controller code or RPCs.
        pending = threading.Event()
        with self.plane.updates(pending.set):
            # Catch updates between the initial observation and registration.
            pending.set()
            while not stop.is_set():
                if not pending.wait(0.2):  # Check for shutdown even without telemetry.
                    continue
                pending.clear()
                if not stop.is_set():
                    self.tick()

    def close(self):
        with self.lock:
            if self.closed:
                return
            self.closed = True
            self.cancel_queries()
            self.height.cache_clear()
            if self.module is not None or self.plane.owned:
                self.unload()
