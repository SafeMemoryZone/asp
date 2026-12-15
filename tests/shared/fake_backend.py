"""Deterministic flights driven by the test, without a game or network."""

from contextlib import contextmanager
from types import SimpleNamespace

from asp import Observation


class FakeFlight:
    def __init__(self, *samples):
        self.samples = iter(samples or [Observation()])
        self.actions = []
        self.parts_lost = self.owned = False
        self.updated_at = None
        self.releases = 0
        self.control = SimpleNamespace(throttle=0.0)
        self.vessel = SimpleNamespace(name="Test plane", dry_mass=100)
        self.on_start = None
        self.subscriptions = []

    def script_objects(self):
        return {
            "krpc": self,
            "space": self,
            "vessel": self.vessel,
            "control": self.control,
            "flight": self,
            "body": self,
        }

    def surface_height(self, lat, lon):
        return 42.0

    def add(self, getter, obj, key):
        def read():
            return getter(obj, key)

        self.subscriptions.append(read)
        read.remove = lambda: self.subscriptions.remove(read)
        return read

    def check_flight(self, *, live=False):
        pass

    def read(self):
        sample = next(self.samples)
        if isinstance(sample, Exception):
            raise sample
        return sample

    def apply(self, action):
        self.actions.append(action)
        self.owned = True

    def release(self):
        self.releases += 1
        self.owned = False

    @contextmanager
    def updates(self, notify):
        if self.on_start:
            self.on_start()
        yield


class FakeBackend:
    def __init__(self, *flights):
        self.flights = iter(flights)
        self.closed = 0

    @contextmanager
    def connect(self, host, port):
        self.current = next(self.flights)
        if isinstance(self.current, Exception):
            raise self.current
        try:
            yield self
        finally:
            self.closed += 1

    def ready(self):
        return self.current is not None

    def aircraft(self, log):
        return self.current
