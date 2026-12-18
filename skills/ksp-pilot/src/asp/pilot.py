"""Pilot conventions for controllers. Raw Observation and Action keep kRPC signs."""

from math import atan2, cos, degrees, hypot, isfinite, radians, sin
from typing import NamedTuple

from .sdk import Observation, Vector


class BodyRates(NamedTuple):
    """Body-axis rotation in degrees/s, positive nose up, right bank and right yaw."""

    pitch: float
    roll: float
    yaw: float


def body_rates(obs: Observation) -> BodyRates:
    """Reverse kRPC's projected signs once. These are not Euler angle derivatives."""
    return BodyRates(-obs.pitch_rate, -obs.roll_rate, -obs.yaw_rate)


def wheel_steering(right: float) -> float:
    """Convert normalized right-positive steering to kRPC's left-positive input."""
    if type(right) not in (int, float) or not -1 <= right <= 1:
        raise ValueError("Steering must be a number in [-1, 1]")
    return -right


def heading_error(target: float, current: float) -> float:
    """Shortest turn in degrees, right positive, in [-180, 180)."""
    return (target - current + 180) % 360 - 180


def remaining_delta_v(remaining: Vector, burn: Vector) -> float:
    """Signed m/s along the original burn vector in the same inertial frame."""
    length = hypot(*burn)
    if len(burn) != 3 or len(remaining) != 3 or not 0 < length < float("inf"):
        raise ValueError("Expected two 3D vectors and a finite nonzero burn")
    result = sum(r * (b / length) for r, b in zip(remaining, burn))
    if not isfinite(result):
        raise ValueError("Remaining delta-v must be finite")
    return result


def surface_velocity(obs: Observation) -> tuple[float, float, float]:
    """Surface-relative up, north and east components in m/s."""
    lat, lon = radians(obs.latitude), radians(obs.longitude)
    x, y, z = obs.velocity
    east = z * cos(lon) - x * sin(lon)
    north = y * cos(lat) - (x * cos(lon) + z * sin(lon)) * sin(lat)
    return obs.vertical_speed, north, east


def ground_track(obs: Observation) -> float | None:
    """Direction of horizontal travel clockwise from north, or None below 0.1 m/s."""
    _, north, east = surface_velocity(obs)
    if hypot(east, north) < 0.1:
        return None
    return degrees(atan2(east, north)) % 360


def _inverse(lat1, lon1, lat2, lon2):
    """Great-circle angular distance and initial bearing in radians."""
    a, b, delta = radians(lat1), radians(lat2), radians(lon2 - lon1)
    east = cos(b) * sin(delta)
    north = cos(a) * sin(b) - sin(a) * cos(b) * cos(delta)
    dot = sin(a) * sin(b) + cos(a) * cos(b) * cos(delta)
    return atan2(hypot(east, north), dot), atan2(east, north)


def _radius(obs):
    if obs.body_radius <= 0:
        raise ValueError("Navigation requires a positive body radius")
    return obs.body_radius


def distance_to(obs: Observation, lat: float, lon: float) -> float:
    """Surface distance in metres to a latitude and longitude in degrees."""
    angle, _ = _inverse(obs.latitude, obs.longitude, lat, lon)
    return angle * _radius(obs)


def bearing_to(obs: Observation, lat: float, lon: float) -> float | None:
    """Initial bearing in degrees, undefined at coincident or antipodal points."""
    angle, bearing = _inverse(obs.latitude, obs.longitude, lat, lon)
    return None if abs(sin(angle)) < 1e-12 else degrees(bearing) % 360


class RunwayOffset(NamedTuple):
    """Metres from the threshold along the landing direction and to its right."""

    along: float
    right: float


def runway_offset(
    obs: Observation, lat: float, lon: float, heading: float
) -> RunwayOffset:
    """Project onto a runway defined by threshold lat/lon and true heading in degrees."""
    angle, bearing = _inverse(lat, lon, obs.latitude, obs.longitude)
    relative = bearing - radians(heading)
    forward = sin(angle) * cos(relative)
    right = sin(angle) * sin(relative)
    up = cos(angle)
    radius = _radius(obs)
    return RunwayOffset(
        radius * atan2(forward, up),
        radius * atan2(right, hypot(up, forward)),
    )
