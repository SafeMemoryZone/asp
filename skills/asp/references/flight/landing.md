# Approach, touchdown and rollout

Measure deceleration with the intended gear and throttle settings. Establish a stable approach speed, descent rate, runway alignment and confirmed gear deployment while there is still room to go around.

Use [runway offsets](../sdk/README.md#navigation) in the landing direction. Before the threshold, distance to go is `-offset.along`. After crossing, remaining pavement is `usable_length - offset.along`. Estimate stopping distance with `v * delay + v**2 / (2 * deceleration)` using ground speed, measured delay and a conservative positive braking deceleration. Add room for float, touchdown and measurement error.

- Set an airborne go-around decision point in advance. If the aircraft floats past it, restore power, verify thrust and climb along the surveyed escape route. Check remaining stopping distance throughout the approach.
- Use runway elevation for the glide path and local clearance for obstacle checks. Terrain below the approach can change abruptly. Allow for the aircraft's height above the ground on its wheels.
- Account for engine spool-down when timing the power reduction. Ease the sink rate while retaining a small descent. If the aircraft levels off above the runway, monitor remaining pavement and act at the planned go-around point.
- Confirm sustained wheel contact before relying on brakes. Monitor speed, yaw rate and centreline separately. Apply small damped steering corrections and centre the wheels near rest.
- Verify zero throttle, sustained rest and parking brakes after unloading. See [SDK rollout](../sdk/README.md#landing-rollout).
