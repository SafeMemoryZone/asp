"""kRPC adapter. All per-tick telemetry comes from subscriptions."""

import logging
import time
from contextlib import ExitStack, contextmanager
from math import degrees, hypot, sqrt

from . import Action, Engine, Leg, Observation, Wheel
from .backend import FlightEnded


def label(value):
    return getattr(value, "name", str(value))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def compile_controls(connection, control):
    # kRPC 0.8 compiles this closure once and runs the assignments in one tick.
    def axes(pitch: float, roll: float, yaw: float, throttle: float):
        control.pitch = pitch
        control.roll = roll
        control.yaw = yaw
        if throttle >= 0.0:
            control.throttle = throttle

    return connection.compile(axes)


@contextmanager
def connect(host, port):
    import krpc

    with krpc.connect(name="ASP", address=host, port=port, timeout=10) as connection:
        yield KRPCBackend(connection)


class KRPCBackend:
    def __init__(self, connection):
        self.connection = connection

    def ready(self):
        service = self.connection.krpc
        if service.game_scene != service.GameScene.flight:
            return False
        vessel = self.connection.space_center.active_vessel
        return vessel is not None and bool(vessel.parts.all)

    def aircraft(self, log):
        conn = self.connection
        return Aircraft(conn.space_center, conn.add_stream, conn, log)


class Aircraft:
    def __init__(self, space, add_stream, connection=None, log=None):
        self.space = space
        self.connection = connection
        self.destroyed_error = getattr(
            getattr(connection, "krpc", None), "ObjectDestroyedException", ()
        )
        self.vessel = v = space.active_vessel
        if v is None:
            raise FlightEnded("No active vessel")
        self.scene = add_stream(getattr, connection.krpc, "game_scene")
        self.active = add_stream(getattr, space, "active_vessel")
        # UT and active_vessel can keep updating after the last part is gone.
        # Keep this subscription independent of engine/wheel stream rebuilds.
        self.all_parts = add_stream(getattr, v.parts, "all")
        # Follow the vessel's current orbit, not the orbit object at startup.
        self.current_body = add_stream(lambda: v.orbit.body)
        self.flight = v.flight()
        self.control = v.control
        self.owned = False
        self.staging = False
        self.steering = False
        self.add = add_stream
        self.log = log or logging.getLogger(__name__)
        self.batch = None
        if hasattr(connection, "compile"):
            try:
                self.batch = compile_controls(connection, self.control)
            except Exception:
                self.log.warning("Using separate control RPCs", exc_info=True)
        self.streams = {}
        for obj, names in (
            (space, "ut"),
            (
                v,
                "name situation mass available_thrust thrust max_thrust moment_of_inertia available_torque",
            ),
            (
                self.flight,
                "mean_altitude surface_altitude true_air_speed heading pitch roll angle_of_attack latitude longitude sideslip_angle g_force mach dynamic_pressure atmosphere_density static_pressure speed_of_sound elevation",
            ),
            (
                self.control,
                "throttle sas pitch roll yaw brakes gear pitch_trim roll_trim yaw_trim sas_mode input_mode wheel_steering lights rcs current_stage",
            ),
        ):
            for prop in names.split():
                key = {
                    "name": "vessel_name",
                    "mean_altitude": "altitude",
                    "true_air_speed": "airspeed",
                    "atmosphere_density": "atmospheric_density",
                    "static_pressure": "atmospheric_pressure",
                    "input_mode": "control_input_mode",
                    "elevation": "terrain_elevation",
                }.get(prop, prop)
                if obj is self.control and prop in ("pitch", "roll", "yaw"):
                    key += "_input"
                self.streams[key] = add_stream(getattr, obj, prop)
        autopilot = v.auto_pilot
        # Reading error on a disengaged autopilot can throw in kRPC.
        self.autopilot_error = add_stream(
            lambda: autopilot.error if autopilot.engaged else -1.0
        )
        self.streams["apoapsis_altitude"] = add_stream(
            lambda: v.orbit.apoapsis_altitude
        )
        self.streams["periapsis_altitude"] = add_stream(
            lambda: v.orbit.periapsis_altitude
        )
        self.streams["time_to_apoapsis"] = add_stream(lambda: v.orbit.time_to_apoapsis)
        self.streams["time_to_periapsis"] = add_stream(
            lambda: v.orbit.time_to_periapsis
        )
        self.streams["orbital_speed"] = add_stream(lambda: v.orbit.speed)
        self.frame_epoch = 0
        self._set_body(self.current_body())
        self.part_streams = []
        self.parts_lost = False
        self.refresh_parts()
        self.updated_at = None
        clock = self.streams["ut"]
        if hasattr(clock, "add_callback"):
            clock.add_callback(self._mark_update)

    def _set_body(self, body):
        self.body = body
        self.frame = body.reference_frame
        self.mu = body.gravitational_parameter
        self.radius = body.equatorial_radius
        self.body_name = body.name
        self.previous = None
        for key in ("position", "velocity", "angular_velocity"):
            self.streams[key] = self.add(getattr(self.vessel, key), self.frame)
        vessel_frame = self.vessel.reference_frame
        self.axes = [
            self.add(self.space.transform_direction, axis, vessel_frame, self.frame)
            for axis in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        ]

    def script_objects(self):
        return {
            "krpc": self.connection,
            "space": self.space,
            "vessel": self.vessel,
            "control": self.control,
            "flight": self.flight,
            "body": self.body,
        }

    def surface_height(self, lat, lon):
        return self.body.surface_height(lat, lon)

    @contextmanager
    def updates(self, notify):
        clock = self.streams["ut"]

        def ended(_error):
            notify()

        with ExitStack() as callbacks:
            self.connection.add_stream_update_callback(notify)
            callbacks.callback(self.connection.remove_stream_update_callback, notify)
            clock.add_end_callback(ended)
            callbacks.callback(clock.remove_end_callback, ended)
            yield

    def _mark_update(self, _ut):
        self.updated_at = time.monotonic()

    def _clear_parts(self):
        self.parts_dirty = True
        self.engines = []
        self.engine_streams = []
        self.wheel_streams = []
        self.leg_streams = []
        self.fuels = []
        for stream in self.part_streams:
            try:
                stream.remove()
            except self.destroyed_error:
                pass
            except Exception:
                self.log.exception("Could not remove part stream")
        self.part_streams.clear()

    def refresh_parts(self):
        self._clear_parts()
        for attempt in range(3):
            try:
                self._subscribe_parts()
                self.parts_dirty = False
                return
            except self.destroyed_error:
                self._clear_parts()
                self.parts_lost = True
                if attempt == 2:
                    raise
            except Exception:
                self._clear_parts()
                raise

    def _subscribe_parts(self):

        def subscribe(*args):
            stream = self.add(*args)
            self.part_streams.append(stream)
            return stream

        def instruments(items, fields):
            return [
                (
                    item.part.title,
                    {key: subscribe(getattr, item, key) for key in fields.split()},
                )
                for item in items
            ]

        parts = self.vessel.parts
        attached = parts.all
        self.require_parts(attached)
        self.part_count = len(attached)
        self.engines = parts.engines
        self.engine_streams = instruments(
            self.engines, "active has_fuel thrust available_thrust max_thrust"
        )
        for engine, (_, streams) in zip(self.engines, self.engine_streams):
            for key in ("stage", "decouple_stage"):
                streams[key] = subscribe(getattr, engine.part, key)
        self.launch_clamps = len(parts.launch_clamps)
        self.leg_streams = instruments(parts.legs, "deployed is_grounded load")
        self.wheel_streams = instruments(parts.wheels, "state grounded broken")
        names = {name for engine in self.engines for name in engine.propellant_names}
        resources = self.vessel.resources
        self.fuels = [
            (subscribe(resources.amount, name), self.space.Resources.density(name))
            for name in sorted(names.intersection(resources.names))
            if name not in ("IntakeAir", "IntakeAtm")
        ]

    def _read_parts(self):
        # External staging can leave detached engine streams readable.
        if not self.parts_dirty and len(self.all_parts()) < self.part_count:
            self.parts_lost = True
            self.parts_dirty = True
        if self.parts_dirty:
            self.refresh_parts()
        engines = tuple(
            Engine(name, **{k: f() for k, f in streams.items()})
            for name, streams in self.engine_streams
        )
        legs = tuple(
            Leg(name, **{k: f() for k, f in streams.items()})
            for name, streams in self.leg_streams
        )
        wheels = tuple(
            Wheel(name, label(s["state"]()), s["grounded"](), s["broken"]())
            for name, s in self.wheel_streams
        )
        # Resource units times kRPC density (kg per resource unit).
        fuel_mass = sum(amount() * density for amount, density in self.fuels)
        return engines, wheels, legs, fuel_mass

    @staticmethod
    def require_parts(parts):
        if not parts:
            raise FlightEnded("Vessel destroyed (no parts remaining)")

    def check_flight(self, *, live=False):
        if self.scene() != self.connection.krpc.GameScene.flight:
            raise FlightEnded("Left the flight scene")
        if self.active() != self.vessel:
            raise FlightEnded("Active vessel changed")
        self.require_parts(self.vessel.parts.all if live else self.all_parts())

    def read(self):
        body = self.current_body()
        if body != self.body:
            for key in ("position", "velocity", "angular_velocity"):
                self.streams[key].remove()
            for axis in self.axes:
                axis.remove()
            self._set_body(body)
            self.frame_epoch += 1
        values = {key: stream() for key, stream in self.streams.items()}
        for key in ("situation", "sas_mode", "control_input_mode"):
            values[key] = label(values[key])
        values["available_torque"] = tuple(map(tuple, values["available_torque"]))
        ut, velocity = values["ut"], values["velocity"]
        position = values["position"]
        radius = hypot(*position)
        # Velocity is relative to the rotating body in m/s. Project onto
        # local up for climb. The tangential remainder gives ground speed.
        vertical = dot(position, velocity) / radius
        horizontal = sqrt(max(0, dot(velocity, velocity) - vertical**2))
        acceleration = (0.0, 0.0, 0.0)
        if self.previous and ut > self.previous.ut:
            acceleration = tuple(
                (x - y) / (ut - self.previous.ut)
                for x, y in zip(velocity, self.previous.velocity)
            )
        # Express angular motion relative to the rotating body along the vessel
        # axes. Asking for motion relative to the vessel itself would give zero.
        # Convert rad/s to deg/s once, preserving kRPC signs on right,
        # forward and down. asp.pilot.body_rates supplies pilot signs.
        rates = [degrees(dot(values["angular_velocity"], axis())) for axis in self.axes]
        for attempt in range(3):
            try:
                engines, wheels, legs, fuel_mass = self._read_parts()
                break
            except self.destroyed_error:
                self.parts_lost = True
                if attempt == 2:
                    self._clear_parts()
                    raise
                self.log.warning("Lost a part. Refreshing streams on original vessel")
                self.refresh_parts()
        error = self.autopilot_error()
        self.previous = Observation(
            autopilot_engaged=error >= 0,
            autopilot_error=error if error >= 0 else None,
            legs=legs,
            launch_clamps=self.launch_clamps,
            **values,
            vertical_speed=vertical,
            ground_speed=horizontal,
            horizontal_speed=horizontal,
            acceleration=acceleration,
            pitch_rate=rates[0],
            roll_rate=rates[1],
            yaw_rate=rates[2],
            engines=engines,
            wheels=wheels,
            fuel_mass=fuel_mass,
            body_name=self.body_name,
            frame_epoch=self.frame_epoch,
            body_radius=self.radius,
            local_gravity=self.mu / radius**2,
        )
        return self.previous

    def apply(self, action):
        c = self.control
        if (
            action.stage
            and not self.staging
            and c.current_stage != action.expected_stage
        ):
            raise ValueError("Stage changed before activation. Check current_stage.")
        engines = action.engines
        if type(engines) is bool:
            engines = dict.fromkeys(range(len(self.engines)), engines)
        if engines and any(i >= len(self.engines) for i in engines):
            raise ValueError("Unknown engine index")
        mode = getattr(self.space.SASMode, action.sas_mode) if action.sas_mode else None
        self.owned = True
        if action.sas is not None:
            c.sas = action.sas
        if mode is not None:
            c.sas_mode = mode
        for i, state in (engines or {}).items():
            try:
                self.engines[i].active = state
            except self.destroyed_error:
                # Never replay an indexed command against a renumbered engine.
                self.refresh_parts()
                raise
        # Only the flight axes and optional throttle share the compiled RPC.
        # Other setters may reach KSP on a later physics tick.
        if self.batch is not None:
            try:
                self.connection.run(
                    self.batch,
                    float(action.pitch),
                    float(action.roll),
                    float(action.yaw),
                    -1.0 if action.throttle is None else float(action.throttle),
                )
            except Exception:
                self.log.warning(
                    "Disabling compiled axes after RPC failure", exc_info=True
                )
                self.batch = None
        if self.batch is None:
            c.pitch, c.roll, c.yaw = action.pitch, action.roll, action.yaw
            if action.throttle is not None:
                c.throttle = action.throttle
        for key in (
            "gear",
            "brakes",
            "rcs",
            "lights",
            "pitch_trim",
            "roll_trim",
            "yaw_trim",
            "wheel_steering",
        ):
            value = getattr(action, key)
            if value is not None:
                setattr(c, key, value)
        self.steering |= action.wheel_steering is not None
        for group, state in (action.action_groups or {}).items():
            c.set_action_group(group, state)
        if action.stage and not self.staging:
            c.activate_next_stage()
            self.refresh_parts()
        self.staging = action.stage

    def release(self):
        try:
            if self.owned:
                self.apply(
                    Action(
                        throttle=0.0,
                        brakes=False,
                        wheel_steering=0.0 if self.steering else None,
                    )
                )
        finally:
            self.owned = self.steering = self.staging = False
