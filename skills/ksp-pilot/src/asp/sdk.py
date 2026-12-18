"""Agent Space Program flight SDK."""

from dataclasses import dataclass

Vector = tuple[float, float, float]
_ZERO = (0.0, 0.0, 0.0)


@dataclass(frozen=True, slots=True)
class Engine:
    """Thrust fields use newtons. Activation is independent of staging."""

    name: str
    active: bool
    has_fuel: bool
    thrust: float
    available_thrust: float
    max_thrust: float
    stage: int = -1
    decouple_stage: int = -1


@dataclass(frozen=True, slots=True)
class Leg:
    name: str
    deployed: bool
    is_grounded: bool
    load: float


@dataclass(frozen=True, slots=True)
class Wheel:
    """Confirm sustained ground contact across samples to rule out a bounce."""

    name: str
    state: str
    grounded: bool
    broken: bool


@dataclass(frozen=True, slots=True)
class Observation:
    """Snapshot in SI units except angles in degrees and load in g.

    angular_velocity is in rad/s in the rotating body frame. The three
    projected rates are in deg/s with kRPC signs. Use asp.pilot.body_rates
    for positive nose-up, right-bank and right-yaw feedback. Input fields
    reflect applied controls and can lag the last Action.
    """

    altitude: float = 0.0
    surface_altitude: float = 0.0
    airspeed: float = 0.0
    vertical_speed: float = 0.0
    heading: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    angular_velocity: Vector = _ZERO
    throttle: float = 0.0
    pitch_input: float = 0.0
    roll_input: float = 0.0
    yaw_input: float = 0.0
    gear: bool = False
    brakes: bool = False
    # Airflow angles become unreliable as velocity approaches zero.
    angle_of_attack: float = 0.0
    mass: float = 0.0
    available_thrust: float = 0.0
    latitude: float = 0.0
    longitude: float = 0.0
    velocity: Vector = _ZERO
    acceleration: Vector = _ZERO
    ut: float = 0.0
    sas: bool = False
    ground_speed: float = 0.0
    horizontal_speed: float = 0.0
    pitch_rate: float = 0.0
    roll_rate: float = 0.0
    yaw_rate: float = 0.0
    sideslip_angle: float = 0.0
    g_force: float = 0.0
    # Preserve kRPC Mach. Stock KSP uses the root part for this reading,
    # so it can differ slightly from airspeed / speed_of_sound.
    mach: float = 0.0
    dynamic_pressure: float = 0.0
    atmospheric_density: float = 0.0
    atmospheric_pressure: float = 0.0
    speed_of_sound: float = 0.0
    vessel_name: str = ""
    situation: str = ""
    thrust: float = 0.0
    max_thrust: float = 0.0
    fuel_mass: float = 0.0
    engines: tuple[Engine, ...] = ()
    wheels: tuple[Wheel, ...] = ()
    pitch_trim: float = 0.0
    roll_trim: float = 0.0
    yaw_trim: float = 0.0
    sas_mode: str = ""
    control_input_mode: str = ""
    rcs: bool = False
    lights: bool = False
    wheel_steering: float = 0.0
    current_stage: int = 0
    moment_of_inertia: Vector = _ZERO
    available_torque: tuple[Vector, Vector] = (_ZERO, _ZERO)
    body_name: str = ""
    body_radius: float = 0.0
    local_gravity: float = 0.0
    terrain_elevation: float = 0.0
    legs: tuple[Leg, ...] = ()
    launch_clamps: int = 0
    autopilot_engaged: bool = False
    autopilot_error: float | None = None
    apoapsis_altitude: float = 0.0
    periapsis_altitude: float = 0.0
    time_to_apoapsis: float = 0.0
    time_to_periapsis: float = 0.0
    orbital_speed: float = 0.0
    position: Vector = _ZERO
    frame_epoch: int = 0

    @classmethod
    def from_dict(cls, data):
        values = dict(data)
        for key in (
            "position",
            "velocity",
            "acceleration",
            "angular_velocity",
            "moment_of_inertia",
        ):
            if key in values:
                values[key] = tuple(values[key])
        if "available_torque" in values:
            values["available_torque"] = tuple(map(tuple, values["available_torque"]))
        values["engines"] = tuple(Engine(**e) for e in values.get("engines", ()))
        values["legs"] = tuple(Leg(**leg) for leg in values.get("legs", ()))
        values["wheels"] = tuple(Wheel(**w) for w in values.get("wheels", ()))
        return cls(**values)


@dataclass(slots=True)
class Action:
    """Normalized commands. Throttle is 0..1, axes and trim are -1..1.

    Positive wheel_steering turns left. Use asp.pilot.wheel_steering for
    right-positive commands. None preserves an optional input, including
    wheel steering. Explicit zero centres it. Stage fires on a rising edge.
    """

    throttle: float | None = None
    pitch: float = 0.0
    roll: float = 0.0
    yaw: float = 0.0
    gear: bool | None = None
    brakes: bool | None = None
    sas: bool | None = None
    sas_mode: str | None = None
    rcs: bool | None = None
    lights: bool | None = None
    engines: bool | dict[int, bool] | None = None
    pitch_trim: float | None = None
    roll_trim: float | None = None
    yaw_trim: float | None = None
    wheel_steering: float | None = None
    action_groups: dict[int, bool] | None = None
    stage: bool = False
    expected_stage: int | None = None
