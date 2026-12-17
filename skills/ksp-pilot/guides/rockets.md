# Flying rockets

These procedures draw on one [Kerbal X mission](vessels/kerbal-x.md). Verify the loaded craft and conditions. The mission reached the Mun and landed, but a later departure failed.

## Before throttle or staging

Inspect the stage counter and part sequence on the pad. A full scan can take over ten seconds. Do it before a time-critical maneuver.

```sh
uv run --locked asp query -c 'ctx.control.current_stage'
uv run --locked asp query -c '[(p.stage, p.decouple_stage, p.title) for p in ctx.vessel.parts.all if p.stage >= 0]'
```

- Map ignition, clamp release, separation and parachutes. Count events from the stage assignments. Visible supports alone cannot tell you whether ignition and release coincide. For separate release, verify actual thrust before releasing.
- Recheck the live stage against the plan immediately before each activation. Issue one activation, e.g. `Action(stage=True, expected_stage=8)` to activate stage 7 from counter 8. Use the planned counter rather than copying the current reading blindly. Return `Action(stage=False)` between rising edges. Wait for advancing UT and agreement between `obs.current_stage` and `ctx.control.current_stage` before proceeding.
- Inspect `obs.launch_clamps` and each engine’s `stage` and `decouple_stage`. Confirm attached engines and their thrust with `[(e.part.decouple_stage, e.active, e.thrust) for e in ctx.vessel.parts.engines]`. Detached engines can briefly appear as zero-thrust entries. Recount before using engine indices.
- For a tank group that detaches at stage 3, estimate stored mass in kg with `sum(p.mass - p.dry_mass for p in ctx.vessel.parts.all if p.decouple_stage == 3)`. This includes other resources. To measure a specific resource, sum `p.resources.amount("LiquidFuel")` over the matching parts in resource units. Check oxidizer separately.
- During ascent use ASP `vertical_speed` for climb. Heading can swing near vertical. Monitor predicted apoapsis after cutoff while drag still acts.

## Circularization and transfers

Use inertial speed for orbit planning. For a prograde circularization at the next apoapsis of a bound orbit, use this read-only query file. Apoapsis here is radius from the body centre in metres.

```python
from math import sqrt


def query(ctx):
    orbit = ctx.vessel.orbit
    ut = ctx.space.ut + orbit.time_to_apoapsis
    circular = sqrt(orbit.body.gravitational_parameter / orbit.apoapsis)
    return {"ut": ut, "delta_v_m_s": circular - orbit.speed_at(ut)}
```

For constant thrust F in newtons, wet mass m in kg and vacuum specific impulse Isp in seconds, estimate `ve = 9.80665 * Isp` and `seconds = m * ve / F * (1 - exp(-abs(delta_v) / ve))`. Check available propellant first. Split the estimate at staging, subtract discarded mass and recompute for the new engine. Centre a short burn around the target UT and taper near cutoff.

For transfers, compare `orbit.position_at(ut, frame)` for the vessel and target at a common UT in the departure body's nonrotating frame. Check the planned encounter in `node.orbit.next_orbit` before burning. A missing patch means there is no predicted transition. Confirm the destination body and `periapsis_altitude`.

## Warp, pointing and cutoff

Only warp when authorized. Coast clear of the atmosphere at zero throttle and thrust. Leave time to turn and settle before the burn. For example, in a writable query use `ctx.space.warp_to(stop_ut, max_rails_rate=50, max_physics_rate=1)` with a future stop time before the maneuver. This call can block other queries. Recheck UT, vessel, attitude and orbit on return. Burn at normal speed.

The kRPC 0.8 autopilot is independent of ASP's controller. Check `obs.autopilot_engaged` and `obs.autopilot_error` even if ASP reports no script. In an authorized write, set `a = ctx.vessel.auto_pilot` and choose the frame before the target. For surface pitch and heading use `a.reference_frame = v.surface_reference_frame` and `a.target_pitch_and_heading(pitch_deg, 90)` for vessel `v`. For a node use the following pattern inside a bounded maneuver.

```python
frame = v.orbit.body.non_rotating_reference_frame
try:
    a.reference_frame = frame
    a.target_direction = node.burn_vector(frame)
    a.engaged = True
    # Check pointing error, vessel, node UT and stage before any throttle.
    # Run only the planned burn segment, with a wall-clock deadline.
finally:
    try:
        v.control.throttle = 0
    finally:
        a.engaged = False
```

Use live readings during the burn. [Query snapshots stay fixed](../sdk-reference/README.md#one-off-queries-and-terrain). End the segment on timeout, loss of alignment or depletion. Confirm zero thrust before separation. Verify the new stage and reassess `node.remaining_burn_vector(frame)` before restarting. Check actual `v.orbit.next_orbit` and periapsis before correcting a small residual. Remove only your own completed node. Verify throttle and autopilot after cleanup, particularly after connection loss.

## Arrival and landing

1. After a sphere-of-influence crossing, compare `ctx.vessel.orbit.body.name` with `ctx.body.name` and `ctx.observation.body_name`. ASP refreshes the frame in place. If they disagree, suspend navigation and terrain work until a fresh observation agrees. Recheck radius, gravity, orbit and time to periapsis.
2. For ground-relative motion use `asp.pilot.surface_velocity(obs)`. For a live cross-check use `body = v.orbit.body` and `velocity = v.velocity(body.reference_frame)`. Project with `ctx.space.transform_direction(velocity, body.reference_frame, v.surface_reference_frame)` for up, north and east in m/s. Measuring directly in the moving vessel frame can give zero. Cross-check up against ASP climb.
3. Screen sites with `asp terrain --radius 500 --resolution 50`, then resample nearby candidates at finer spacing. Compare elevation change over horizontal distance across the footprint and allow room for drift. Check visually for rocks. A low grid point can still be steep or obstructed.
4. Use terrain clearance, gear offset and local gravity. For vertical braking estimate net deceleration from the upward thrust component divided by mass minus gravity. Require a positive margin and allow time to turn and throttle up. Reduce lateral drift and taper descent near the surface.
5. Check sustained contact, cut throttle and release native autopilot. Check `obs.legs`. Verify `[(leg.deployed, leg.is_grounded, leg.load) for leg in v.parts.legs]`, settled speed, attitude and stability. A gear command, a landed flag or zero radar altitude alone cannot establish a stable landing.
6. Before hops, preserve a recovery save when authorized. Require stable upright attitude, clear engine and clear departure path before ignition. After impact inspect crew, attached parts, propulsion, resources, attitude and ground contact. Stop if checks fail. A stage counter can survive loss of propulsion. Reidentify the active vessel after reconnecting, especially on EVA.
