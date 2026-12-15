# Flying planes

## Preflight

Check speed, climb, altitude, ground clearance, bank, SAS, trim, gear, wheels, brakes and individual engines. Record runway heading independently of the nose. A parked aircraft can yaw even with brakes applied. Recheck alignment immediately before release. Survey departure, low flight and escape routes. Account for travel during the survey.

## Calibrate a KSP aircraft

Start with the [SDK conventions](../sdk-reference/units.md). Record mass, fuel, configuration, SAS, trim, engine modes, thrust and dynamic pressure. Repeat the checks after changing aircraft or loading a different configuration.

At a safe height, hold a steady speed and bank. Record the pitch command needed for level flight. Make small isolated changes, measure how long each takes to appear and check the sign and magnitude of the resulting body rate. Reduce speed in steps with room to recover. Watch for sustained sink, rising angle of attack and diminishing pitch authority. Leave margin above the slowest speed that held level flight, especially in turns.

Record the trim needed for level flight across the intended speed range. Use those measurements to set an initial command for each flight phase. Recalibrate when mass, configuration or control authority changes.

### Controller transitions

- Integrate with simulation `dt`. Skip integration on pauses and limit the effect of unusually long updates.
- Limit accumulated trim. When an output saturates, suspend integration in the direction of saturation and let the error unwind it when the sign reverses.
- Use measured body rates for damping. Compare the issued action with later samples to account for control lag.
- Keep routine transitions inside one controller. Carry forward valid trim and rate estimates, reset phase-specific timers and latch completed events such as touchdown. A replacement script starts with fresh module state.
- Recheck pitch authority as fuel burns, gear moves or dynamic pressure changes. Monitor actual thrust after throttle changes.

Use `body_rates(obs)` for damping and `wheel_steering(right)` for steering. Compare small commands with several later measurements. Check SAS, trim and manual input if the aircraft resists a command. Reduce large controller deflections before removing an opposing input.

## Runway departure

1. Survey the departure and escape paths. Confirm heading, runway direction, gear condition, brake state, trim, throttle and engine count.
2. With brakes held, check engine activation and actual thrust. Check individual engines for asymmetry before releasing the brakes.
3. At walking speed, test a small steering input and confirm the heading response after the measured delay. Centre explicitly. Check [wheel signs](../sdk-reference/units.md).
4. Track centreline error, heading and yaw rate throughout the ground roll. Taper wheel authority with speed and blend in rudder as it becomes effective. Continue correcting alignment through liftoff. Centre wheel steering when the nose wheel unloads.
5. Rotate gradually with pitch-rate damping. Maintain power until climb is established. Verify positive vertical speed and increasing clearance before retracting gear. Abort early if the remaining runway no longer supports a safe takeoff and stop.

If the aircraft drifts, compare the onset of yaw with wheel contact, applied steering, rudder input and individual engine thrust. Check whether wheel steering faded before the rudder could hold the centreline. Use these observations to adjust the transition between controls.

### Heavy aircraft

A 423-tonne test plane needed nearly the whole runway at full power. A few degrees of initial heading error carried it off the centreline. Use tiny steering corrections and monitor lateral displacement even when heading recovers. Verify thrust on each engine, especially with mixed propulsion.

In one failed departure, starting rotation at 195 m/s with limited pitch authority left the aircraft sinking beyond the runway. Starting at 145 m/s with up to 0.98 pitch input produced a climb on the next attempt, though the aircraft still drifted left. These are observations from one configuration. Measure the response on the current vessel. Reduce input as the nose rises and damp pitch rate before overshoot.

## Navigate to a runway

Survey the threshold coordinates, elevation, usable length and landing direction. Check both the approach and the go-around path with `asp terrain`. Recheck position after a long survey.

Use the [navigation helpers](../sdk-reference/README.md#navigation) for a spherical body. Point toward a waypoint on the extended centreline before turning onto final. Allow room for the turn. For a coordinated level turn, an approximate radius in metres is speed squared divided by local gravity times the tangent of bank magnitude, written as `v**2 / (g * tan(radians(abs(bank))))`. Allow extra distance to roll in and out.

On final, use a point ahead on the centreline. For positive lookahead in metres, aim at `heading - degrees(atan2(offset.right, lookahead))`. Compare that course to ground track with `heading_error`. Limit bank and correction rate near the runway. Near rest, use nose heading and wheel feedback until ground track becomes reliable.

Cross-check ground track on a straight taxi segment. Compute the bearing from the starting position to the ending position and compare it with the course derived from velocity over the same interval. Use enough displacement to distinguish motion from position noise.

Capture fixed targets once, including the reciprocal of the initial heading for a 180 deg turn. Preserve them explicitly across redeployments. Adapt the [takeoff](../examples/takeoff/takeoff.py) and [cruise](../examples/cruise/cruise.py) controllers to measured performance.

## High-speed and high-altitude KSP flight

Allow a long clear path for acceleration and recovery. Record speed, Mach, altitude, vertical speed, dynamic pressure, thrust and mass. Sample temperature and engine mode through [queries](../sdk-reference/README.md#one-off-queries-and-terrain) when needed. Check engine mode support before switching. Confirm actual thrust on each engine.

Measure the distance from throttle cut to target speed in several speed bands. Include engine spool-down and the effect of descent. Recalculate as drag changes through the transonic range. A single constant deceleration can give a large error. Reduce control authority at high dynamic pressure if small commands produce abrupt motion.

### Propulsion and recovery

Check the propulsion system before planning a climb. Air-breathing engines require intake air and may lose thrust while fuel remains. Compare commanded throttle, actual thrust and available thrust for each engine. If an engine supports multiple modes, measure acceleration and fuel use separately in each mode.

Reserve altitude for recovery before climbing. In thin air, monitor angle of attack, pitch rate and flight path separately. As dynamic pressure rises on descent, prioritise reducing sink before banking steeply. Verify renewed thrust and a stable flight path before resuming navigation.

## Approach, touchdown and rollout

Measure deceleration with the intended gear and throttle settings. Establish a stable approach speed, descent rate, runway alignment and confirmed gear deployment while there is still room to go around.

Use [runway offsets](../sdk-reference/README.md#navigation) in the landing direction. Before the threshold, distance to go is `-offset.along`. After crossing, remaining pavement is `usable_length - offset.along`. Estimate stopping distance with `v * delay + v**2 / (2 * deceleration)` using ground speed, measured delay and a conservative positive braking deceleration. Add room for float, touchdown and measurement error.

- Set an airborne go-around decision point in advance. If the aircraft floats past it, restore power, verify thrust and climb along the surveyed escape route. Check remaining stopping distance throughout the approach.
- Use runway elevation for the glide path and local clearance for obstacle checks. Terrain below the approach can change abruptly. Allow for the aircraft's height above the ground on its wheels.
- Account for engine spool-down when timing the power reduction. Ease the sink rate while retaining a small descent. If the aircraft levels off above the runway, monitor remaining pavement and act at the planned go-around point.
- Confirm sustained wheel contact before relying on brakes. Monitor speed, yaw rate and centreline separately. Apply small damped steering corrections and centre the wheels near rest.
- Verify zero throttle, sustained rest and parking brakes after unloading.

A bounce can briefly register as landed. Verify wheel contact, speed, brakes and `situation` across several samples. The nose can rotate before ground track changes. Correct yaw early during braking and taper wheel authority at high speed.
