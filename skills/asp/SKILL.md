---
name: asp
description: Pilot simulated airplanes in Kerbal Space Program with ASP (Agent Space Program). Use for KSP flight commands, autonomous Python maneuver scripts, kRPC queries, terrain surveys, flight monitoring and log analysis.
---

# Pilot an airplane with ASP

The skill ID is `asp`. The portable layout is `<skills-directory>/asp/SKILL.md` with `references/` beside it. In this repository the entry point is `skills/asp/SKILL.md`. Run commands from the ASP project root, even if the skill is installed elsewhere. Prefix commands with `uv run` unless the environment is active. The server owns the kRPC connection. Use ASP commands instead of opening another client. See [SDK reference](references/sdk/README.md) for queries, controllers and terrain surveys.

## Server lifetime and flight sessions

- **Server** — Run `asp status --json` first. Only if the server is stopped, start `uv run --locked asp start-server --host 127.0.0.1 --port 50000` in a persistent terminal using the actual KSP host. Leave it running across flights. It manages kRPC reconnection and waits for a vessel. Ctrl+C stops the server.
- **Flight session** — ASP automatically creates a session for the active vessel. Each has a unique ID, controller state, telemetry subscriptions and log directory. A change in `server.session` invalidates previous observations and deployment plans. Verify the vessel and flight state again before deploying.

## Flight references

Read the relevant guidance before each maneuver. Measure the current aircraft’s response before choosing speeds, gains or control limits.

- [Aircraft calibration](references/flight/fundamentals.md) covers pitch authority, feedback delay, integral limits and phase transitions.
- [Takeoff](references/flight/takeoff.md) covers wheel steering, alignment and rotation.
- [Navigation](references/flight/navigation.md) uses the [SDK navigation helpers](references/sdk/README.md#navigation) for ground track, heading error, distance, bearing and runway offsets.
- [Landing](references/flight/landing.md) covers approach stability, float, stopping distance and going around.
- [High-speed flight](references/flight/high-speed.md) covers deceleration, afterburners, flameout and dive recovery.

## Establish the flight state

1. Check `server.status` in `asp status --json`. During startup, reconnection or `waiting`, check again until it reads `running`. Verify the session ID, vessel, connection, active controller, measured update frequency and observation age.
2. Run `asp observe --raw` for a complete snapshot, even during a maneuver. Check speed, vertical speed, altitude, ground clearance, bank, SAS, trim, engines, gear, wheels and brakes. Use `asp observe` for the controller's custom progress report.
3. Use a query for missing details. Before low flight, survey the approach and escape route. Account for travel during the survey.

## Choose a command

Run the CLI on the ASP server's machine. Commands send JSON through a local Unix socket. The server maintains the kRPC connection to KSP over TCP, even when KSP runs on another machine. Multiple CLI invocations share that session.

| Need | Command | Result |
| --- | --- | --- |
| Check session health | `asp status` | Human-readable server, connection, controller and loop metrics |
| Parse health in a script | `asp status --json` | Same fields as JSON, including startup or stopped state |
| Check progress | `asp observe` | Active controller's `info()` string, or full JSON if no controller is loaded |
| Inspect the aircraft | `asp observe --raw` | Latest cached observation as JSON, bypassing `info()` and requiring no extra kRPC reads |
| Watch a maneuver | `asp observe --raw --seconds 10` | Ten snapshots at one-second intervals. Omit `--raw` for progress reports |
| Read something outside telemetry | `asp query -c 'ctx.vessel.name'` | JSON result of one Python expression evaluated on the server |
| Inspect terrain numerically | `asp terrain --ahead 20000 --samples 51` | JSON elevation profile along the current heading |

`--json` changes the formatting of status. `--raw` changes which observation content you receive. Sampling with `--seconds` is independent of controller timing. Check `ut` before treating successive snapshots as distinct flight measurements.

## Understand timing and health

kRPC updates a latest-value cache for each telemetry stream. Reading a stream leaves its value available. The first read can wait for data. A notification wakes the ASP loop, which reads the latest values and runs at most one controller step when simulated universal time advances. Updates received while busy share one pending wakeup. Intermediate values can be skipped. Steps run sequentially, so a slow step delays the next decision.

There is no fixed rate or `--hz` option. Use `dt` in simulated seconds for integration and rate limits. It includes skipped intervals. Guard divisions during validation, when `dt` can be zero. Pausing simulation time suspends live steps. A backwards time jump unloads the controller.

In `asp status --json`, inspect `loop.actual_hz`, `average_ms` and `maximum_ms` over the last 100 processed samples. These measure ASP throughput and processing cost. Check `observation_age_seconds` too, since the recent average can outlast a telemetry stall. ASP marks the connection stale after two seconds without a fresh telemetry timestamp. Compare `controller.iterations`, `runtime_errors` and the active deployment with the flight logs before diagnosing a failure.

## Query the session with ctx

ASP creates a `FlightContext` from the session's aircraft, observation, metadata, logger and terrain cache. The server binds it to `ctx` in each inline query's fresh Python namespace. For a file, define `query(ctx)` and ASP passes the object when calling it. No import or connection setup is needed to use `ctx`.

- Prefer `ctx.observation` for cached values from one snapshot. Accessing live objects such as `ctx.vessel`, `ctx.control`, `ctx.flight` or `ctx.body` can make additional RPCs and return newer values.
- Use `ctx.navigation` and `ctx.terrain` for calculations anchored to the snapshot. See the [FlightContext attribute table](references/sdk/README.md#flightcontext) for services, connection, session metadata, logging and write access.
- Controllers may declare `step(obs, dt)` or `step(obs, dt, ctx)` and `info(obs)` or `info(obs, ctx)`. ASP inspects their signatures. Optional lifecycle hooks receive `setup(ctx)` and `teardown(ctx)`.

For a single expression, run `asp query -c '[p.title for p in ctx.vessel.parts.all]'`. For several related reads, save a file such as `inspection.py` and run `asp query inspection.py`.

```python
def query(ctx):
    return {
        "ut": ctx.observation.ut,
        "name": ctx.vessel.name,
        "part_count": len(ctx.vessel.parts.all),
    }
```

Return JSON-compatible data. Select fields from remote objects. Queries run in the server process, so use trusted Python only. Default access guards against kRPC writes but cannot sandbox Python. For an explicitly authorized one-time change, `asp query --write -c 'setattr(ctx.control, "brakes", True)'` applies the brakes immediately. Verify with a later observation. A controller can override the change on its next step. Prefer `Action` for ongoing control. Never close the shared connection.

## Survey terrain

ASP fixes the survey origin at the aircraft's snapshot position, computes coordinates on the current body's sphere and calls `body.surface_height(latitude, longitude)` for each uncached point. Elevation is in metres above sea level. Subtract terrain elevation from planned sea-level altitude to estimate clearance.

- **Profile** — `asp terrain --ahead 20000 --heading 270 --samples 51` samples westward every 400 m, including both endpoints. Omit `--heading` to follow the current heading. With no arguments the profile covers 10 km in 51 samples.
- **Grid** — `asp terrain --radius 5000 --resolution 250` returns a north-first 41 × 41 square covering 10 km per side. Each point includes latitude, longitude, elevation and east/north offsets in metres. Radius is half the width. Resolution is sample spacing.

Start coarse. A grid needs `(2 × ceil(radius / resolution) + 1)²` points. Surveys are capped at 10,000 points and the session caches 8,192 coordinate pairs. Each cache miss costs a synchronous RPC. Surveys run on a separate request thread but share the connection and can slow control updates. Recheck position afterward. Narrow obstacles can fall between samples.

## Recover from damage or loss of telemetry

If a part stream disappears, ASP retries subscriptions on the original vessel. Unexpected part loss invalidates engine indices, so ASP unloads the controller and attempts to release controls. Check `asp status --json`, `asp observe --raw` and `asp logs --errors` before redeploying. Recount engines and inspect thrust, wheel condition and actual control inputs. Never assume a release succeeded after object loss.

A vessel with zero parts ends the flight even when kRPC still reports `flying` and simulation time advances. ASP checks the part list during deployment and waits for a vessel with parts before opening another session. An intact glider can have zero engines.

If the vessel disappears or required streams cannot recover, ASP ends the session. The server reconnects automatically. Leaving flight, changing the active vessel or observing a time rewind also closes the session. After a revert, check the session ID and vessel before deploying. ASP rejects deployments validated on a previous session. A new session starts with no controller. Teardown runs on unload and ASP removes controller streams. Keep teardown tolerant of missing objects and partially completed setup.

## Control signs and measurement checks

Read [SDK scaling and conversions](references/sdk/README.md#scaling-and-control-signs) before tuning a controller. Check wheel steering and rate damping against the current aircraft’s response.

- Import `body_rates` and `wheel_steering` from `asp.pilot`. Positive pilot rates mean nose up, right bank and right yaw in degrees/s. Subtract the rate term for damping. Raw projected rates have opposite signs. The original angular velocity vector is in rad/s.
- For right-positive steering use `Action(wheel_steering=wheel_steering(right))`. Raw positive wheel steering turns left. Reduce authority as speed rises and explicitly send zero to centre. Avoid correcting every delayed sample with another large input.
- Compare commands with several later observations. Wheel commands can take several steps to appear. SAS, trim and manual input can change measured inputs. Recheck signs with small isolated corrections for each aircraft.
- Use ground track and cross-track distance on approach. Heading measures nose direction. Ignore track, angle of attack and sideslip near zero speed. Use the reported Mach for game telemetry. Airspeed divided by sound speed is an approximate cross-check.
- Activate engines directly with `Action(engines=True)` when appropriate. Inspect staging before using `stage`. Confirm sustained wheel contact after touchdown. During [rollout](references/sdk/README.md#landing-rollout), monitor yaw rate and centreline offset separately, even while braking. Verify parking brakes after unloading.

## Fly and verify

- Determine the target, units, completion criteria and end state. Capture fixed targets once, including the reciprocal of the measured heading for a 180° turn. Preserve targets explicitly when redeploying a correction.
- Write a single trusted Python file using `from asp import Action, Observation, FlightContext`. Keep aircraft tuning in the script. See `examples/takeoff.py` for the transition from ground roll to climb and `examples/cruise.py` for holding altitude and heading at the current throttle. Adapt the heading, rotation speed and control gains to the runway and aircraft.
- Return controls through `Action`. Use `setup` to initialize state and optional streams. Use `step` for concise feedback control and `info` to return a string with targets, errors, phase, commanded inputs and warnings. Keep `info` read-only. Keep expensive surveys outside the control loop.
- Run `asp deploy maneuver.py`. A successful reload resets state. A rejected deployment leaves the old controller active. Replace scripts directly. **After actuation, `asp down` cuts throttle, releases brakes and centers flight inputs.** The server remains connected. Avoid releasing parking brakes through an unnecessary unload.
- Check `asp observe --seconds 10` for 1 Hz samples. Use short intervals during rapid changes. Check `asp status --json` if telemetry slows. Compare commanded inputs with subsequent measurements. SAS or trim can oppose control changes. Before removing an opposing input, ensure the controller is not already commanding a large deflection.
- Track saturation, overshoot, changing dynamic pressure and actual update intervals. Reduce abrupt input reversals, limit rates, and use measured vessel-axis rates for damping. Tune from the current airplane's response. Avoid accumulating integral error while simulated time is paused.
- For landing, track terrain clearance, vertical speed, runway alignment and remaining stopping distance. Verify wheel contact, speed, brakes and `situation` across multiple samples. A bounce can temporarily satisfy a height threshold. Confirm the result before reporting a landing.
- When a user requests a persistent hold, leave the controller running. For a finite maneuver, transition to the intended stable state. Report the measured result, any deviations and which controller is still active.

## Investigate a flight

Use `asp logs --last 50`, `asp logs --errors`, `asp logs --deployments` and `asp logs --telemetry --seconds 30`. Add `--follow` for ongoing events or telemetry, or `--session NAME` for a previous flight. The active log directory is in `asp status --json`. Server events also go to the terminal and `logs/server.log` across flights.

In `telemetry.jsonl`, compare each UTC timestamp, simulation-time `dt`, processing time, deployment, pre-action observation and commanded action with later samples. Null action indicates no applied controller command. Nonfinite readings become null. Match the deployment to the numbered source in `deployments/`. A failed step unloads the script. A failed info call leaves the controller active.
