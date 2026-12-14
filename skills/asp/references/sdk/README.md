# ASP Python SDK

[Control signs](#scaling-and-control-signs) · [Navigation](#navigation) · [Conversions](#conversions-and-cross-checks) · [Controller contract](#controller-contract) · [FlightContext](#flightcontext) · [Observation](#observation) · [Action](#action) · [Queries and terrain](#one-off-queries-and-terrain)

## Scaling and control signs

`Observation` and `Action` preserve kRPC conventions. For an airplane controller use the helpers in `asp.pilot` to make nose up, right bank and right turn positive. Apply the conversion once at each boundary.

| Quantity | SDK convention | Pilot convention |
| --- | --- | --- |
| Pitch, roll and yaw commands | Normalized −1 to +1 | Positive inputs conventionally request nose up, right bank and right yaw. Verify each response with a small isolated command. |
| Wheel steering | +1 left, −1 right | `wheel_steering(right)` returns the value for `Action`. Read right-positive applied steering as `-obs.wheel_steering`. |
| Angular velocity | Three components in rad/s in the rotating body frame | Use the projected rates below for feedback. |
| `pitch_rate`, `roll_rate`, `yaw_rate` | Signed projections in °/s onto vessel right, forward and down | `body_rates(obs)` negates each projection and returns `.pitch`, `.roll`, `.yaw` in °/s. |
| Throttle | Fraction from 0 to 1 | Divide percent by 100. For example, 35% is `0.35`. |
| Attitude and position angles | Degrees, heading clockwise from north | Convert to radians before Python trigonometry. Wrap heading errors across north. |

For a small heading correction on the ground, positive error requests a right turn. The gain below is in normalized steering per degree. Tune it for the aircraft and reduce steering authority as speed rises. Explicitly centre the wheels when the correction ends.

```python
from asp import Action
from asp.pilot import body_rates, wheel_steering


def runway_correction(obs, heading):
    error = (heading - obs.heading + 180) % 360 - 180
    right = 0.038 * error - 0.005 * body_rates(obs).yaw
    limit = 0.11 * max(0, min(1, (52 - obs.ground_speed) / 34))
    return Action(wheel_steering=wheel_steering(max(-limit, min(limit, right))))
```

This snippet illustrates steering only. Combine its wheel command with the other inputs for that step. A standalone `Action` also centres pitch, roll and yaw. A value of `None` on wheel steering preserves its previous setting.

### Rates and feedback

ASP computes each projected rate as `degrees(dot(angular_velocity, axis))`. The axis is a vessel unit vector transformed into the rotating body frame. A nose-up rotation near wings level gives a **negative** raw pitch rate. A right bank or right turn gives a negative raw roll or yaw rate respectively. With pilot signs, subtract a positive damping gain times the corresponding rate. For example, `pitch = base + kp * (target_deg - obs.pitch) - kd * body_rates(obs).pitch`. Clamp the result before returning it.

Body rates measure rotation about moving axes. Euler angle derivatives also depend on orientation and the moving horizon. In a banked turn, a heading change can project onto multiple axes. Near vertical flight, heading and roll become ambiguous. Use vectors or a quaternion for those maneuvers.

The telemetry record contains the observation **before** its action. Applied inputs can include trim, SAS and pilot input in additive mode. The kRPC getter updates after a physics tick. ASP batches the flight axes and optional throttle when compilation is available. Wheel steering and other setters use separate calls. Compare commands with later samples and allow for skipped updates. Avoid integrating the same correction repeatedly while feedback is still pending.

Measure each axis separately. Compare the simulation time of a command change with the first sustained response in the applied input. Brief commands can fall between samples. Recheck latency when the connection or control workload changes.

### Conversions and cross-checks

| Quantity | Calculation or interpretation |
| --- | --- |
| Speed | Multiply m/s by 3.6 for km/h. kRPC 0.8.0 reports vessel surface speed for true airspeed. Ground speed is the horizontal component. |
| Local climb | `dot(position, velocity) / length(position)` in m/s, positive outward. Both vectors use the rotating body frame. |
| Horizontal speed | `sqrt(max(0, dot(velocity, velocity) - vertical_speed**2))` in m/s. |
| Acceleration | Change in velocity divided by simulated seconds, in m/s². Differencing can amplify noise. Compare `g_force` separately. |
| Track | Project velocity onto local east and north. Use `degrees(atan2(east, north)) % 360`. Heading describes the nose. Track describes the path. Both track and aerodynamic angles are unreliable near standstill. |
| Pressure | Pa divided by 1000 gives kPa. Check dynamic pressure against `0.5 * atmospheric_density * airspeed**2`. |
| Mach | Dimensionless. Stock kRPC reads the root part's Mach number while airspeed and sound speed come from vessel properties. FAR can supply its own Mach value. Small differences from their ratio are possible. |
| Mass and forces | Multiply each propellant amount by density in kg per resource unit, then sum. Divide kg by 1000 for tonnes and N by 1000 for kN. |
| Gravity | `GM / length(position)**2` in m/s² at the vessel's current radius. |

At very low speed, normalizing a tiny velocity can produce large angle-of-attack and sideslip readings. Gate these signals by speed. On approach, check actual wheel states after extending gear. A brief bounce can produce a temporary landed state. Verify sustained contact and deceleration. After actuation, `asp down` releases brakes and cuts throttle. Verify parking brakes again after unloading.

### Landing rollout

Track heading, yaw rate, ground speed and lateral distance to the runway centreline separately. The nose can rotate before the ground track changes appreciably. Watch for yaw as braking begins and taper steering authority at higher speeds. Waiting for a fixed speed threshold can allow a large heading error to develop.

Implementation references for kRPC 0.8.0 include [control inputs](https://github.com/krpc/krpc/blob/v0.8.0/service/SpaceCenter/src/Services/Control.cs), [vessel frames](https://github.com/krpc/krpc/blob/v0.8.0/service/SpaceCenter/src/Services/Vessel.cs) and [flight telemetry](https://github.com/krpc/krpc/blob/v0.8.0/service/SpaceCenter/src/Services/Flight.cs).

## Navigation

Import these functions from `asp.pilot`. Coordinates and true headings are in degrees. Bearings increase clockwise from north. Distances use the current body's spherical radius in metres and ignore altitude.

| Function | Result |
| --- | --- |
| `ground_track(obs)` | Course over the surface from rotating-frame velocity projected onto local east and north. Returns `None` below 0.1 m/s horizontal speed. |
| `heading_error(target, current)` | Shortest turn in degrees in `[-180, 180)`. Positive means right. |
| `distance_to(obs, lat, lon)` | Great-circle surface distance in metres. Requires positive `body_radius`. |
| `bearing_to(obs, lat, lon)` | Initial great-circle bearing. Returns `None` at coincident or antipodal points. |
| `runway_offset(obs, lat, lon, heading)` | Named tuple with `.along` and `.right` in metres relative to the threshold and landing direction. Requires positive `body_radius`. |

```python
from asp.pilot import ground_track, heading_error, runway_offset

def approach(obs, threshold_lat, threshold_lon, landing_heading):
    offset = runway_offset(obs, threshold_lat, threshold_lon, landing_heading)
    track = ground_track(obs)
    turn = None if track is None else heading_error(landing_heading, track)
    return offset.along, offset.right, turn
```

On an eastbound approach, west of the threshold gives negative along distance and south of the centreline gives positive right offset. Reverse both signs when reversing the heading at the same origin. For the other end of the runway, also change the threshold coordinates. See [navigation](../flight/navigation.md) and [landing](../flight/landing.md).

## Controller contract

```python
from asp import Action, FlightContext, Observation

ticks = 0


def setup(ctx: FlightContext) -> None:
    ctx.log.info("Starting on %s", ctx.observation.vessel_name)


def step(obs: Observation, dt: float, ctx: FlightContext) -> Action:
    global ticks
    ticks += 1
    return Action(roll=max(-0.06, min(0.06, -0.003 * obs.roll)))


def info(obs: Observation, ctx: FlightContext) -> str:
    return f"{ticks} ticks | bank {obs.roll:.1f}° | {obs.airspeed:.1f} m/s"


def teardown(ctx: FlightContext) -> None:
    ctx.log.info("Finished after %d ticks", ticks)
```

This example commands wings level only. Leave out either hook as needed. The last `ctx` parameter is optional in both `step` and `info`. Use synchronous positional functions. If annotated, use the SDK types shown. Keep imports and module initialization free of effects. Both validators execute the file.

The CLI checks signatures and can trial ordinary scripts against a snapshot. The server independently checks signatures and results. Without setup it runs a disposable trial and installs fresh state. With setup it calls setup once, checks the first step and info in the prepared module, and queues that first action for the next tick. Validation uses the latest measured simulation interval, or zero before the first advance.

Live steps run sequentially when streamed universal time advances. `dt` is the difference in simulated seconds between processed observations, including skipped updates. ASP keeps only one pending wakeup while busy. Equal timestamps produce no control step. If time moves backwards, ASP closes the session, unloads the controller and acquires a fresh flight.

Validation and setup expose guarded kRPC objects. In setup use `read = ctx.krpc.add_stream(getattr, ctx.vessel, "mass")` for custom property streams, save the callable in module state and call `read()` for the latest value. ASP removes these subscriptions after teardown. Prefer existing fast observation fields when available. Prepared controllers receive teardown on replacement, unload, shutdown or failure, including a failed preparation. Handle partially initialized resources.

## FlightContext

| Attribute | Purpose |
| --- | --- |
| `ctx.observation` | Immutable snapshot for the current callback or query |
| `ctx.krpc` | Existing kRPC connection |
| `ctx.space`, `ctx.space_center` | SpaceCenter service |
| `ctx.vessel`, `ctx.control`, `ctx.flight`, `ctx.body` | Session vessel, controls, default flight object and celestial body |
| `ctx.session` | Immutable `id`, `directory`, `host`, `port` |
| `ctx.log` | Python logger attached to the session |
| `ctx.writable` | Whether live, unrestricted kRPC objects are exposed |
| `ctx.navigation`, `ctx.terrain` | Helpers anchored to the snapshot at access time |

Use trusted code only. Default queries, setup, trial steps and info use guarded property reads and common observation methods. Normal live steps and `asp query --write` receive raw access. Use `ctx.writable` before direct operations that cannot run during validation. Never close the shared connection. Prefer returning an Action so validation and logs capture the intent. Python runs in process and the guards do not isolate untrusted code.

## Observation

| Fields | Meaning |
| --- | --- |
| `altitude`, `surface_altitude`, `terrain_elevation` | Metres above sea level, clearance over terrain or ocean, and terrain elevation relative to sea level |
| `latitude`, `longitude`, `heading`, `pitch`, `roll`, `angle_of_attack`, `sideslip_angle` | Degrees |
| `airspeed`, `vertical_speed`, `ground_speed`, `horizontal_speed` | True airspeed, signed climb, and two names for horizontal surface-relative speed, all m/s |
| `pitch_rate`, `roll_rate`, `yaw_rate` | Degrees/s projected onto vessel right, forward and down axes, respectively. Use `body_rates(obs)` for pilot signs. |
| `velocity`, `acceleration`, `angular_velocity` | Tuples in the rotating body frame, m/s, m/s² and rad/s. Acceleration is a finite difference, zero without a positive interval. |
| `g_force`, `mach`, `speed_of_sound` | Load in g, Mach number and m/s |
| `dynamic_pressure`, `atmospheric_pressure`, `atmospheric_density` | Pa, Pa and kg/m³ |
| `vessel_name`, `situation`, `current_stage` | Name, kRPC situation name such as `flying` or `landed`, stage number |
| `body_name`, `body_radius`, `local_gravity` | Celestial body, equatorial radius in metres and GM/r² in m/s² |
| `mass`, `fuel_mass` | kg. Fuel estimates use stored propellants for the surveyed engines, excluding intake air. |
| `thrust`, `available_thrust`, `max_thrust` | Actual, available and maximum thrust in N |
| `moment_of_inertia`, `available_torque` | Vessel-axis triple in kg·m² and positive/negative triples in N·m |
| `engines` | Tuple of Engine records with `name`, `active`, `has_fuel`, `thrust`, `available_thrust`, `max_thrust` |
| `wheels` | Tuple of Wheel records with `name`, `state`, `grounded`, `broken` |
| `throttle`, `pitch_input`, `roll_input`, `yaw_input`, `wheel_steering` | Measured normalized control inputs |
| `pitch_trim`, `roll_trim`, `yaw_trim` | Persistent trim |
| `sas`, `gear`, `brakes`, `rcs`, `lights` | Booleans |
| `sas_mode`, `control_input_mode` | kRPC enum names |
| `ut` | Simulated universal time in seconds |

## Action

All optional fields default to `None` and preserve current settings. Use finite values within the documented ranges. Pitch, roll and yaw default to zero on every step.

| Field | Accepted values |
| --- | --- |
| `pitch`, `roll`, `yaw` | −1 to 1 |
| `throttle` | 0 to 1 |
| `pitch_trim`, `roll_trim`, `yaw_trim`, `wheel_steering` | −1 to 1 |
| `gear`, `brakes`, `lights`, `sas`, `rcs` | Boolean |
| `sas_mode` | Available kRPC mode name, e.g. `stability_assist`, `prograde`, `retrograde`, `normal`, `anti_normal`, `radial`, `anti_radial`, `target`, `anti_target`, `maneuver`. Enable SAS first or in the same Action. |
| `engines` | Boolean for all or zero-based mapping such as `{0: True, 1: False}`. Direct activation leaves the stage counter unchanged. |
| `action_groups` | Map stock group numbers 0–9 to booleans |
| `stage` | Defaults to False. True activates one stage on a rising edge. Return False before requesting another stage. Check the stage and engine list before and after staging. |

## One-off queries and terrain

```python
from asp import FlightContext


def query(ctx: FlightContext):
    o = ctx.observation
    return {
        "name": ctx.vessel.name,
        "distance": ctx.navigation.distance_to(-0.0486, -74.72),
        "profile": ctx.terrain.profile(heading=o.heading, distance=5000, samples=21),
    }
```

Run `asp query file.py` or `asp query -c 'ctx.control.sas'`. Return JSON-compatible values. Dataclasses, sequences and enums are converted automatically. Return selected fields from remote objects. Queries have a fresh namespace and share the server connection, with no control-loop lock. Writes are immediate and independent of Action logging. Use an authorized query file with `--write` for an exceptional one-time change. Long queries continue on the server if the CLI disconnects.

- `ctx.navigation.distance_to(lat, lon)` returns great-circle metres. `bearing_to(lat, lon)` returns initial degrees clockwise from north. `heading_error(target)` returns a signed difference in [−180, 180). `destination(heading, distance)` returns a latitude/longitude pair using the current body's radius.
- `ctx.terrain.height(lat, lon)` returns kRPC surface height in metres. The session caches repeated coordinates. `profile(heading=None, distance=10000, samples=51)` includes both endpoints and returns distance, latitude, longitude and elevation for each sample.
- `ctx.terrain.grid(radius=5000, resolution=500)` returns a square grid of latitude, longitude, elevation, north and east offsets in metres, north row first. Profiles and grids are limited to 10,000 samples. Each uncached sample requires a remote call.
