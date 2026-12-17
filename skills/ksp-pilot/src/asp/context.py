"""Per-script access to the shared flight and snapshot-based geographic helpers."""

import math
import time
from contextlib import ExitStack
from dataclasses import dataclass
from enum import Enum
from functools import lru_cache


@dataclass(frozen=True, slots=True)
class Navigation:
    latitude: float
    longitude: float
    radius: float
    heading: float

    def _angles(self, lat, lon):
        return (
            math.radians(self.latitude),
            math.radians(lat),
            math.radians(lon - self.longitude),
        )

    def distance_to(self, lat, lon):
        a, b, d = self._angles(lat, lon)
        h = (
            math.sin((b - a) / 2) ** 2
            + math.cos(a) * math.cos(b) * math.sin(d / 2) ** 2
        )
        return 2 * self.radius * math.asin(math.sqrt(min(1, h)))

    def bearing_to(self, lat, lon):
        a, b, d = self._angles(lat, lon)
        return (
            math.degrees(
                math.atan2(
                    math.sin(d) * math.cos(b),
                    math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(d),
                )
            )
            % 360
        )

    def destination(self, heading, distance):
        if self.radius <= 0:
            raise ValueError("Body radius unavailable")
        lat, bearing = map(math.radians, (self.latitude, heading))
        arc = distance / self.radius
        s = math.sin(lat) * math.cos(arc) + math.cos(lat) * math.sin(arc) * math.cos(
            bearing
        )
        end = math.asin(max(-1, min(1, s)))
        delta = math.atan2(
            math.sin(bearing) * math.sin(arc) * math.cos(lat),
            math.cos(arc) - math.sin(lat) * math.sin(end),
        )
        return math.degrees(end), (
            self.longitude + math.degrees(delta) + 180
        ) % 360 - 180

    def heading_error(self, target):
        return (target - self.heading + 180) % 360 - 180


class Terrain:
    def __init__(self, navigation, height):
        self.navigation = navigation
        self.height = height

    def _point(self, heading, distance):
        lat, lon = self.navigation.destination(heading, distance)
        return {"latitude": lat, "longitude": lon, "elevation": self.height(lat, lon)}

    def profile(self, heading=None, distance=10000, samples=51):
        if not 2 <= samples <= 10000 or not math.isfinite(distance) or distance <= 0:
            raise ValueError("Use positive distance and 2 to 10000 samples")
        if heading is None:
            heading = self.navigation.heading
        return [
            dict(distance=d, **self._point(heading, d))
            for d in (distance * i / (samples - 1) for i in range(samples))
        ]

    def grid(self, radius=5000, resolution=500):
        if not 0 < resolution <= radius or not math.isfinite(radius):
            raise ValueError("Use 0 < resolution <= radius")
        n = math.ceil(radius / resolution)
        if (2 * n + 1) ** 2 > 10000:
            raise ValueError("Grid exceeds 10000 samples, increase resolution")
        offsets = [max(-radius, min(radius, i * resolution)) for i in range(-n, n + 1)]
        return [
            [
                dict(
                    north=y,
                    east=x,
                    **self._point(math.degrees(math.atan2(x, y)), math.hypot(x, y)),
                )
                for x in offsets
            ]
            for y in reversed(offsets)
        ]


# A guard against accidental writes by trusted scripts, not a Python sandbox.
_READ_METHODS = frozenset(
    [
        "surface_height",
        "bedrock_height",
        "terrain_height",
        "position",
        "velocity",
        "angular_velocity",
        "position_at",
        "speed_at",
        "orbital_speed_at",
        "burn_vector",
        "remaining_burn_vector",
        "direction",
        "rotation",
        "flight",
        "amount",
        "max",
        "has_resource",
        "with_resource",
        "get_action_group",
        "transform_position",
        "transform_direction",
        "transform_velocity",
        "get_status",
    ]
)


def readonly(value):
    if value is None or isinstance(value, (bool, int, float, str, bytes, Enum)):
        return value
    if isinstance(value, dict):
        return {readonly(k): readonly(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return tuple(readonly(x) for x in value)
    return _ReadOnly(value)


class _ReadOnly:
    __slots__ = ("_subscribe", "_value")

    def __init__(self, value, subscribe=None):
        object.__setattr__(self, "_value", value)
        object.__setattr__(self, "_subscribe", subscribe)

    def __setattr__(self, key, value):
        raise PermissionError("Read-only context. Mutating queries require --write")

    def __getattr__(self, key):
        if key.startswith("_"):
            raise AttributeError(key)
        if key == "add_stream" and self._subscribe is not None:
            return self._subscribe
        value = getattr(self._value, key)
        if not callable(value):
            return readonly(value)
        if key not in _READ_METHODS:
            raise PermissionError(f"{key} is unavailable in read-only mode")

        def call(*args, **kwargs):
            def unwrap(v):
                return v._value if isinstance(v, _ReadOnly) else v

            return readonly(
                value(*map(unwrap, args), **{k: unwrap(v) for k, v in kwargs.items()})
            )

        return call


@dataclass(frozen=True, slots=True)
class SessionInfo:
    id: str
    directory: str
    host: str
    port: int


class FlightContext:
    def __init__(
        self,
        plane,
        observation,
        session,
        log,
        *,
        writable=False,
        height=None,
        preparing=False,
    ):
        self._observation = observation
        self._cancelled = False
        self._deadline = None
        self.session = session
        self.log = log
        self._streams = ExitStack()
        self._access(plane, writable, preparing)
        self._height = height or lru_cache(8192)(plane.surface_height)

    def check_cancelled(self):
        if self._cancelled:
            raise RuntimeError("Query cancelled")
        if self._deadline is not None and time.monotonic() >= self._deadline:
            raise TimeoutError("Query timed out")

    @property
    def observation(self):
        self.check_cancelled()
        return self._observation

    @observation.setter
    def observation(self, value):
        self._observation = value

    def _access(self, plane, writable, preparing=False):
        self.writable = writable
        objects = plane.script_objects()
        for key, value in objects.items():
            setattr(self, key, value if writable else readonly(value))
        self.space_center = self.space
        if preparing:
            # Allow stream registration while keeping setup off the controls.
            def subscribe(getter, obj, key):
                if (
                    getter is not getattr
                    or not isinstance(obj, _ReadOnly)
                    or not isinstance(key, str)
                    or key.startswith("_")
                ):
                    raise ValueError(
                        "In setup use add_stream(getattr, ctx.vessel, 'property')"
                    )
                stream = plane.add(getattr, obj._value, key)
                self._streams.callback(stream.remove)
                return lambda: readonly(stream())

            self.krpc = _ReadOnly(objects["krpc"], subscribe)

    @property
    def navigation(self):
        o = self.observation
        return Navigation(o.latitude, o.longitude, o.body_radius, o.heading)

    @property
    def terrain(self):
        def height(lat, lon):
            self.check_cancelled()
            return self._height(lat, lon)

        return Terrain(self.navigation, height)
