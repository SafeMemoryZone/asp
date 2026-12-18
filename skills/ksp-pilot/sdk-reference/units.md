# Telemetry and control units

## Scaling and control signs

`Observation` and `Action` preserve kRPC conventions. For an airplane controller use the helpers in `asp.pilot` to make nose up, right bank and right turn positive. Apply the conversion once at each boundary.

| Quantity | SDK convention | Pilot convention |
| --- | --- | --- |
| Pitch, roll and yaw commands | Normalized -1 to +1 | Positive inputs conventionally request nose up, right bank and right yaw. Verify each response with a small isolated command. |
| Wheel steering | +1 left, -1 right | `wheel_steering(right)` returns the value for `Action`. Read right-positive applied steering as `-obs.wheel_steering`. |
| Angular velocity | Three components in rad/s in the rotating body frame | Use the projected rates below for feedback. |
| `pitch_rate`, `roll_rate`, `yaw_rate` | Signed projections in deg/s onto vessel right, forward and down | `body_rates(obs)` negates each projection and returns `.pitch`, `.roll`, `.yaw` in deg/s. |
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
| Surface velocity | `asp.pilot.surface_velocity(obs)` returns up, north and east in m/s. |
| Local climb | `dot(position, velocity) / length(position)` in m/s, positive outward. Both vectors use the rotating body frame. |
| Horizontal speed | `sqrt(max(0, dot(velocity, velocity) - vertical_speed**2))` in m/s. |
| Acceleration | Change in velocity divided by simulated seconds, in m/s^2. Differencing can amplify noise. Compare `g_force` separately. |
| Track | Project velocity onto local east and north. Use `degrees(atan2(east, north)) % 360`. Heading describes the nose. Track describes the path. Both track and aerodynamic angles are unreliable near standstill. |
| Pressure | Pa divided by 1000 gives kPa. Check dynamic pressure against `0.5 * atmospheric_density * airspeed**2`. |
| Mach | Dimensionless. Stock kRPC reads the root part's Mach number while airspeed and sound speed come from vessel properties. FAR can supply its own Mach value. Small differences from their ratio are possible. |
| Mass and forces | Multiply each propellant amount by density in kg per resource unit, then sum. Divide kg by 1000 for tonnes and N by 1000 for kN. |
| Gravity | `GM / length(position)**2` in m/s^2 at the vessel's current radius. |

At very low speed, normalizing a tiny velocity can produce large angle-of-attack and sideslip readings. Gate these signals by speed. On approach, check actual wheel states after extending gear. A brief bounce can produce a temporary landed state. Verify sustained contact and deceleration. After actuation, `asp down` releases brakes and cuts throttle. Verify parking brakes again after unloading.

Implementation references for kRPC 0.8.0 include [control inputs](https://github.com/krpc/krpc/blob/v0.8.0/service/SpaceCenter/src/Services/Control.cs), [vessel frames](https://github.com/krpc/krpc/blob/v0.8.0/service/SpaceCenter/src/Services/Vessel.cs) and [flight telemetry](https://github.com/krpc/krpc/blob/v0.8.0/service/SpaceCenter/src/Services/Flight.cs).

## Observation

| Fields | Meaning |
| --- | --- |
| `altitude`, `surface_altitude`, `terrain_elevation` | Metres above sea level, clearance over terrain or ocean, and terrain elevation relative to sea level |
| `latitude`, `longitude`, `heading`, `pitch`, `roll`, `angle_of_attack`, `sideslip_angle` | Degrees |
| `airspeed`, `vertical_speed`, `ground_speed`, `horizontal_speed` | True airspeed, signed climb, and two names for horizontal surface-relative speed, all m/s |
| `pitch_rate`, `roll_rate`, `yaw_rate` | Degrees/s projected onto vessel right, forward and down axes, respectively. Use `body_rates(obs)` for pilot signs. |
| `frame_epoch` | Starts at zero per flight session and increments on each detected body change. Pair with the session ID. Independent streams can still differ in sample time. |
| `position` | Metres from the body centre in the rotating body frame. Older snapshots default to the zero vector, which cannot establish a valid radius. |
| `velocity`, `acceleration`, `angular_velocity` | Tuples in the rotating body frame, m/s, m/s^2 and rad/s. Acceleration is a finite difference, zero without a positive interval. |
| `g_force`, `mach`, `speed_of_sound` | Load in g, Mach number and m/s |
| `dynamic_pressure`, `atmospheric_pressure`, `atmospheric_density` | Pa, Pa and kg/m^3 |
| `vessel_name`, `situation`, `current_stage` | Name, kRPC situation name such as `flying` or `landed`, stage number |
| `apoapsis_altitude`, `periapsis_altitude` | Metres above sea level. Check orbit type before planning a burn. |
| `time_to_apoapsis`, `time_to_periapsis`, `orbital_speed` | Seconds to each apsis and inertial speed in m/s. Ignore unavailable or nonfinite readings, especially on escape trajectories. |
| `autopilot_engaged`, `autopilot_error` | Native kRPC autopilot state and angular error in degrees, None when disengaged |
| `launch_clamps`, `legs` | Attached clamp count and Leg records with `name`, `deployed`, `is_grounded` and `load` in kN |
| `body_name`, `body_radius`, `local_gravity` | Celestial body, equatorial radius in metres and GM/r^2 in m/s^2 |
| `mass`, `fuel_mass` | kg. Fuel estimates use stored propellants for the surveyed engines, excluding intake air. |
| `thrust`, `available_thrust`, `max_thrust` | Actual, available and maximum thrust in N |
| `moment_of_inertia`, `available_torque` | Vessel-axis triple in kg m^2 and positive/negative triples in N m |
| `engines` | Tuple of Engine records with `name`, `active`, `has_fuel`, `thrust`, `available_thrust`, `max_thrust`, `stage` and `decouple_stage` |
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
| `pitch`, `roll`, `yaw` | -1 to 1 |
| `throttle` | 0 to 1 |
| `pitch_trim`, `roll_trim`, `yaw_trim`, `wheel_steering` | -1 to 1 |
| `gear`, `brakes`, `lights`, `sas`, `rcs` | Boolean |
| `sas_mode` | Available kRPC mode name, e.g. `stability_assist`, `prograde`, `retrograde`, `normal`, `anti_normal`, `radial`, `anti_radial`, `target`, `anti_target`, `maneuver`. Enable SAS first or in the same Action. |
| `engines` | Boolean for all or zero-based mapping such as `{0: True, 1: False}`. Direct activation leaves the stage counter unchanged. |
| `action_groups` | Map stock group numbers 0 to 9 to booleans |
| `stage`, `expected_stage` | A rising edge requires a positive integer pre-activation counter. Migrate `Action(stage=True)` to e.g. `Action(stage=True, expected_stage=8)` for a plan starting at 8. ASP rejects a mismatch with the live counter. Return False before requesting another stage. |

See the [SDK reference](README.md) for controller timing, navigation and queries.
