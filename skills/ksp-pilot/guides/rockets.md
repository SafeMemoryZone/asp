# Flying rockets

Flight experience is limited to the [Kerbal X record](vessels/kerbal-x.md) and field trials including a Mun return. Recheck the loaded craft. All trial numbers below describe individual flights.

## Before throttle or staging

Inspect the stage counter and part sequence on the pad. A full scan can take over ten seconds. Do it before a time-critical maneuver.

```sh
uv run --locked asp query -c 'ctx.control.current_stage'
uv run --locked asp query -c '[(p.stage, p.decouple_stage, p.title) for p in ctx.vessel.parts.all if p.stage >= 0 or p.decouple_stage >= 0]'
```

Group parts by activation stage. Identify engines, clamps, decouplers, payload and parachutes. The next group is one below the counter. Direct engine activation leaves the counter unchanged.

- Recheck the live stage against the plan immediately before each activation. Issue one activation, e.g. `Action(stage=True, expected_stage=8)` to activate stage 7 from counter 8. Use the planned counter rather than copying the current reading blindly. Return `Action(stage=False)` between rising edges. Wait for advancing UT and agreement between `obs.current_stage` and `ctx.control.current_stage` before proceeding.
- Inspect `obs.launch_clamps` and each engine’s `stage` and `decouple_stage`. Confirm attached engines and their thrust with `[(e.part.decouple_stage, e.active, e.thrust) for e in ctx.vessel.parts.engines]`. Detached engines can briefly appear as zero-thrust entries. Recount before using engine indices.
- For a tank group that detaches at stage 3, estimate stored mass in kg with `sum(p.mass - p.dry_mass for p in ctx.vessel.parts.all if p.decouple_stage == 3)`. This includes other resources. To measure a specific resource, sum `p.resources.amount("LiquidFuel")` over the matching parts in resource units. Check oxidizer separately.

### Choose the launch sequence

- **Combined ignition and release** — Pulse once. In one launch the rocket was already climbing at 49 m/s at 213 m above sea level. Another pulse would have dropped working boosters.
- **Split launch** — Pulse ignition once with clamps attached. Keep staging false while checking symmetric thrust from the intended engines and `obs.thrust > obs.mass * obs.local_gravity` (N, kg, m/s²) for an upright launch. If ignition fails or thrust is inadequate, cut throttle while held and keep clamps attached. Only pulse again if the next group is the planned separate release.
- **After release** — Verify no attached clamps, increasing `surface_altitude` and positive `vertical_speed` across several distinct UTs. If uncertain, inspect the craft before any further staging.

### Ascent

For low inclination near Kerbin's equator, clear the pad then tilt toward true east (90°). Heading is unstable near vertical. Adjust the turn from ground track, climb, dynamic pressure, thrust-to-weight and predicted apoapsis. One flight saw 24.8 kPa at 12.3 km and 529 m/s. Establish limits for the actual vehicle.

Before dropping a booster pair, match both engines to the next decouplers and confirm `has_fuel == False` and lost thrust. A throttle cut can also give zero thrust. After each separation, wait for fresh samples and recount attached engines before another pulse. Stop automatic propulsion staging before payload separation or parachutes.

Cut at the target predicted apoapsis and recompute above the atmosphere. Drag lowered one prediction from 79.0 to 78.4 km. Avoid forcing a negative pitch during coast.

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

Cross-check with vis-viva, `v = sqrt(mu * (2/r - 1/a))`. Use radius from centre `r` and semi-major axis `a` in metres and the same body's `mu` in m³/s². At apoapsis compare with `sqrt(mu/r)`.

For constant thrust F in newtons, wet mass m in kg and vacuum specific impulse Isp in seconds, estimate `ve = 9.80665 * Isp` and `seconds = m * ve / F * (1 - exp(-abs(delta_v) / ve))`. Check available propellant first. Split the estimate at staging, subtract discarded mass and recompute for the new engine. Centre a short burn around the target UT and taper near cutoff.

For example, 660 m/s over 19 s suggests starting about 9.5 s before apoapsis. Verify **both** apsides after cutoff. A high apoapsis can coexist with an impact trajectory.

### Mun encounter

For coplanar circular orbits, seed a search with parking radius `r1`, target orbital radius `r2`, `a = (r1+r2)/2` and flight time `t = pi*sqrt(a**3/mu)`. With angular rates `n = sqrt(mu/r**3)`, desired target lead is `pi - n2*t` radians. For an inner, faster departure orbit, wait `((current_lead - desired_lead) % (2*pi)) / (n1-n2)` seconds. Measure lead forward in the direction of motion.

Compare `orbit.position_at(ut, frame)` for the vessel and target at a common UT in the departure body's nonrotating frame. Check the planned encounter in `node.orbit.next_orbit` before burning. Vary departure UT and signed prograde impulse. Reject missing or wrong-body patches. Check signed `periapsis_altitude` and inclination (radians) after every edit. At one UT, 855, 854 and 853.3 m/s predicted Mun periapses of −105, −33 and +30 km respectively.

## Warp, pointing and cutoff

For direct kRPC writes outside Action, record UT, body, intended change, observed result and stop reason with `ctx.log`. Give one system attitude control at a time. Avoid competing SAS or manual commands.

Only warp when authorized. Cancel warp on stale telemetry, an unexpected body change or atmospheric entry. Never warp through an unverified periapsis. Coast clear of the atmosphere at zero throttle and thrust. Leave time to turn and settle before the burn. For example, in a writable query use `ctx.space.warp_to(stop_ut, max_rails_rate=50, max_physics_rate=1)` with a future stop time before the maneuver. This call can block other queries. Recheck UT, vessel, attitude and orbit on return. Burn at normal speed.

In the installed kRPC 0.8 binding use the writable Boolean `a.engaged = True`. The older `a.engage()` passed validation behind `ctx.writable` and raised `AttributeError` on the first writable step. Check live output, controller status and `asp logs --errors` before ignition. Keep validation actions inert. In controller teardown tolerate partial setup and disengage any autopilot you engaged, even after failure.

The kRPC 0.8 autopilot is independent of ASP's controller. Check `obs.autopilot_engaged` and `obs.autopilot_error` even if ASP reports no script. In an authorized write, set `a = ctx.vessel.auto_pilot` and choose the frame before the target. For surface pitch and heading use `a.reference_frame = v.surface_reference_frame` and `a.target_pitch_and_heading(pitch_deg, 90)` for vessel `v`. For a node use the following pattern inside a bounded maneuver.

```python
frame = v.orbit.body.non_rotating_reference_frame
try:
    a.reference_frame = frame
    burn = node.burn_vector(frame)
    a.target_direction = burn
    a.engaged = True
    # Check pointing error, vessel, node UT and stage before any throttle.
    # Run only the planned burn segment, with a wall-clock deadline.
finally:
    try:
        v.control.throttle = 0
    finally:
        a.engaged = False
```

Save `burn` once before ignition. During the burn use `asp.pilot.remaining_delta_v(node.remaining_burn_vector(frame), burn)`. Cut thrust at or before zero. A transverse residual can keep vector magnitude positive after overshoot. In one trial the stage ran dry with 6.6 m/s displayed and a −58.6 km encounter. The cause of the residual is uncertain.

Taper early enough to cover thrust acceleration times measured command delay plus the next control interval. Set an independent duration or reserve limit. With constant Isp and no discarded mass, cross-check delivered delta-v with `9.80665 * Isp * log(initial_mass / current_mass)` (natural log). Reset the mass baseline after staging.

Use live readings during the burn. [Query snapshots stay fixed](../sdk-reference/README.md#one-off-queries-and-terrain). End the segment on timeout, loss of alignment or depletion. Confirm zero thrust before separation. Verify the new stage and reassess `node.remaining_burn_vector(frame)` before restarting. Check actual `v.orbit.next_orbit` and periapsis before correcting a small residual. Remove only your own completed node. Verify throttle and autopilot after cleanup, particularly after connection loss.

Recheck after **every** burn and separation. One Mun approach changed from +40.65 to +29.95 km after separation, saving a trim burn. For a missed approach, search small correction nodes against the new orbit. On one flight −5 and −3 m/s prograde gave +101 and +27.4 km respectively.

## Body changes and capture

At **both** crossings, compare `ctx.vessel.orbit.body.name`, `ctx.body.name` and `ctx.observation.body_name`. A fresh UT and unchanged session can hide a stale frame. ASP rebinds built-in streams in place. On a new `frame_epoch`, discard controller targets, queued commands, cached orbit, terrain and navigation handles. Rebuild custom frame streams or redeploy. Verify radius, altitude, local gravity (`mu / sum(x*x for x in obs.position)`), orbit and time to periapsis before resuming. If readings disagree, suspend body-relative control and surveys. If disagreement persists during a safe coast, restart ASP and verify the new session and frame.

A negative semi-major axis indicates unbound arrival. At periapsis radius `rp`, subtract the desired bound speed from incoming speed using vis-viva for both. Centre a retrograde burn on periapsis. Check capture and both apsides immediately. For example, a 272.05 m/s burn yielded 12.27 × 30.02 km. Even a bound orbit can intersect terrain.

Sample future orbital positions, rotating the ground beneath them to each sample UT. Subtract terrain elevation from orbital altitude at each point. A 12.3 km pass over 4.1 km high ground left 8.2 km vertical clearance. Coarse spacing can miss peaks and local slopes.

## Powered descent

1. Confirm deployment on each `obs.legs` entry. The gear command can be true with no wheels. Check control authority and fuel reserves before deorbit.
2. For ground-relative motion use `asp.pilot.surface_velocity(obs)`. For a live cross-check use `body = v.orbit.body` and `velocity = v.velocity(body.reference_frame)`. Project with `ctx.space.transform_direction(velocity, body.reference_frame, v.surface_reference_frame)` for up, north and east in m/s. Measuring directly in the moving vessel frame can give zero. Cross-check up against ASP climb.
3. Screen sites with `asp terrain --radius 500 --resolution 50`, then resample nearby candidates at finer spacing. Compare elevation change over horizontal distance across the footprint and allow room for drift. Check visually for rocks. A low grid point can still be steep or obstructed.
4. Brake opposite horizontal motion relative to rotating terrain. Orbital retrograde includes surface rotation. Damp the north and east components directly, with zero lateral demand inside a small speed deadband. Watch horizontal speed independently as heading swings. One trial braked from 555 to under 2 m/s horizontal by 7.57 km clearance, turned upright and coasted.
5. Before coasting, estimate `net = available_thrust * cos(tilt) / mass - local_gravity` for tilt from vertical in radians. Require positive net acceleration and clearance exceeding `max(0, -vertical_speed)**2 / (2*net)` plus distance lost during slew and throttle response, leg offset and terrain uncertainty. Recompute continuously.

### Vertical burn and contact

One trial began braking near 1.6 km clearance at 136 m/s downward. With terrain clearance `h` in metres the signed target in m/s was `-sqrt(1.1**2 + 2*max(h-11, 0) + 8*max(h-55, 0))`. Feed forward 5 m/s² above 55 m, 1 between 55 and 11 m, then zero. Add gravity and proportional feedback on `target - obs.vertical_speed`. Divide by available upward thrust acceleration and clamp throttle to [0, 1]. Recalculate the profile for mass, thrust, leg height and latency.

Cut throttle on contact and disengage autopilot. The settled clearance was 2.9 m on one flight. Waiting for zero would have kept thrust on. Verify sustained landed state across distinct UTs, per-leg grounding and load, near-zero speed, stable attitude and zero thrust after unloading. Cross-check `[(leg.deployed, leg.is_grounded, leg.load) for leg in v.parts.legs]`. A coarse survey missed an 8° lean.

Before hops, preserve a recovery save when authorized. Require stable upright attitude, clear engine and clear departure path before ignition. After impact inspect crew, attached parts, propulsion, resources, attitude and ground contact. Stop if checks fail. A stage counter can survive loss of propulsion. Reidentify the active vessel after reconnecting, especially on EVA.

## Return from an airless moon

Check usable propellant by resource and crossfeed, vacuum Isp, control power, heat shield and parachute. Mass minus dry mass can include ablator. Exclude it from the fuel budget. Clear the ground before tipping into the desired orbital plane. Build enough climb to clear terrain, then accelerate horizontally. Verify the low point before warp, even for a short parking orbit like the trial's 11.65 × 13.45 km.

To lower parent periapsis, exit with excess velocity opposing the moon's motion around the parent. A locally prograde burn at the right point can do this. Search departure UT as well as impulse. At 275 m/s, shifting departure by 68 s moved predicted Kerbin periapsis from 21 to 153 km. Check the parent patch against atmosphere and ground. A shielded stock trial targeted 30.13 km with 272.18 m/s and reached 29.51 km, then 29.69 km after separation. Choose an entry corridor for the actual craft.

## Atmospheric recovery

1. Verify one planned separation and a single counter decrement. Switch to **surface** retrograde before entry and check shield orientation. Monitor each part's skin and internal temperature against its own limits, remaining ablator and electric charge.
2. Return to normal time before staging or deploying chutes. Check full-opening altitude above terrain and allow time for inflation. Require an explicit safe state for each chute. Hold if safety is unknown, risky or unsafe. The trial also required speed below 280 m/s and clearance below 5.5 km. At 1,088 m and 194 m/s the chute was still semi-deployed. It opened below its configured 1,000 m threshold and slowed descent to about 9 m/s. Confirm actual inflation and deceleration. Never repeat staging to check deployment.
3. After any bounce, confirm sustained splashed or landed state, crew count and remaining parts. Restore normal time, disengage native control, unload ASP control and recheck speed and throttle. Vessel recovery in the tracking interface is a separate operation.
