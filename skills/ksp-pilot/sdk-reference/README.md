# ASP Python SDK

ASP owns one kRPC connection. Run commands from the installed skill directory on a Unix host with Python 3.11+ and uv. Start the kRPC 0.8.0 Protobuf TCP/IP server in KSP. ASP uses a local Unix socket for CLI requests and TCP to reach KSP. Keep a single ASP server running across flights.

## CLI

Prefix each command in the [command table](../SKILL.md#commands) with `uv run --locked`. Use `start-server` once, then `status` and `observe` to check the flight. Use `query` for additional data and `terrain` to survey a route. Use `deploy` to replace control, `logs` to review results and `down` only to release control. After actuation, unloading cuts throttle and releases brakes.

```sh
uv run --locked asp status --json
uv run --locked asp observe --raw
```

Use `asp --help` or `asp COMMAND --help` for options. Use `asp observe --seconds 10` for ten progress reports at one-second intervals. Check `ut` for distinct measurements. Sampling does not change control timing.

## Writing a controller

Read [units and control signs](units.md), including the complete [Observation](units.md#observation) and [Action](units.md#action) tables. Copy an [example](../examples/cruise/cruise.py) into a working file. Return an Action from each step. Keep `info` read-only and report targets, errors, phase, commands and warnings. Deploy the file with `uv run --locked asp deploy maneuver.py`.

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
    return f"{ticks} ticks | bank {obs.roll:.1f} deg | {obs.airspeed:.1f} m/s"


def teardown(ctx: FlightContext) -> None:
    ctx.log.info("Finished after %d ticks", ticks)
```

This example commands wings level only. Leave out either hook as needed. The last `ctx` parameter is optional in both `step` and `info`. Use synchronous positional functions. If annotated, use the SDK types shown. Keep imports and module initialization free of effects. Both validators execute the file.

The CLI checks signatures and can trial ordinary scripts against a snapshot. The server independently checks signatures and results. Without setup it runs a disposable trial and installs fresh state. With setup it calls setup once, checks the first step and info in the prepared module, and queues that first action for the next tick. Validation uses the latest measured simulation interval, or zero before the first advance.

Live steps run sequentially when streamed universal time advances. `dt` is the difference in simulated seconds between processed observations, including skipped updates. ASP keeps only one pending wakeup while busy. Equal timestamps produce no control step. If time moves backwards, ASP closes the session, unloads the controller and acquires a fresh flight.

Validation and setup expose guarded kRPC objects. Prepared controllers receive teardown on replacement, unload, shutdown or failure, including a failed preparation. Handle partially initialized resources.

## FlightContext

| Attribute | Purpose |
| --- | --- |
| `ctx.observation` | Immutable snapshot for the current callback or query |
| `ctx.krpc` | Existing kRPC connection |
| `ctx.space`, `ctx.space_center` | SpaceCenter service |
| `ctx.vessel`, `ctx.control`, `ctx.flight`, `ctx.body` | Session vessel, controls, default flight object and celestial body |
| `ctx.session` | Immutable `id`, `directory`, `host`, `port` |
| `ctx.check_cancelled()` | Raise on cancellation or timeout. Call before writes and in query loops. |
| `ctx.log` | Python logger attached to the session |
| `ctx.writable` | Whether live, unrestricted kRPC objects are exposed |
| `ctx.navigation`, `ctx.terrain` | Helpers anchored to the snapshot at access time |

Use trusted code only. Default queries, setup, trial steps and info use guarded property reads and common observation methods. Normal live steps and `asp query --write` receive raw access. Use `ctx.writable` before direct operations that cannot run during validation. Never close the shared connection. Prefer returning an Action so validation and logs capture the intent. Python runs in process and the guards do not isolate untrusted code.

## Changing spheres of influence

When the same vessel changes bodies, ASP keeps the session, logs and controller. It refreshes `ctx.body`, frame-dependent streams, gravity and terrain data. The first acceleration sample in the new frame is zero. ASP discards a pending first action and runs the controller on the next advancing tick. It rejects deployments still being validated and requests cancellation of queries using the old body.

Controller globals and custom streams created in `setup` survive. Reacquire frame-dependent targets and handles when `obs.frame_epoch` changes, even on return to a previous body. Avoid retaining terrain helpers or body-specific streams across crossings. Verify the new body before acting.

## Accessing additional telemetry

Start with the current snapshot. If a value is missing, use the existing kRPC connection through `ctx`. You can add telemetry to a controller without changing ASP or restarting the server.

| Need | Approach | Example |
| --- | --- | --- |
| Standard measurement | Read `obs` in a controller or `ctx.observation` in a query | `obs.mass` |
| Value derived from the same snapshot | Calculate locally or use [navigation helpers](#navigation) | `ground_track(obs)` |
| One-time inspection | Run an inline query | `uv run --locked asp query -c 'ctx.vessel.dry_mass'` |
| Several related measurements | Write a [query file](#one-off-queries-and-terrain) with `query(ctx)` | `uv run --locked asp query inspection.py` |
| Occasional read inside a controller | Accept `step(obs, dt, ctx)` and read a live property only when needed | `ctx.vessel.dry_mass` |
| Property needed every step | Register a stream once in `setup(ctx)` and call its reader in `step` | See below |

Live reads can delay the control loop and return values newer than the snapshot. Custom streams cache the latest value independently of `obs`. Check the native kRPC units and reference frame for each additional property before combining it with [ASP measurements](units.md).

### Custom stream example

This controller reports dry mass alongside total mass in kilograms. It commands wings level, centres pitch and yaw, and leaves throttle unchanged. Deploying it replaces the current controller. For inspection during a maneuver, use a query or integrate the stream into the existing controller.

```python
from asp import Action, FlightContext, Observation


def setup(ctx: FlightContext) -> None:
    global read_dry_mass
    read_dry_mass = ctx.krpc.add_stream(getattr, ctx.vessel, "dry_mass")


def step(obs: Observation, dt: float) -> Action:
    global dry_mass
    dry_mass = read_dry_mass()
    return Action(roll=max(-0.06, min(0.06, -0.003 * obs.roll)))


def info(obs: Observation) -> str:
    return f"Dry mass {dry_mass:.0f} kg | Total mass {obs.mass:.0f} kg"
```

ASP calls `setup` before the first step and removes registered streams after teardown. The first read may wait for data. Custom values stay local to the controller. Include them in `info()` for `asp observe` or use `ctx.log` to record them. They do not appear automatically in `asp observe --raw`.

## Understand timing and health

kRPC updates a latest-value cache for each telemetry stream. Reading a stream leaves its value available. The first read can wait for data. A notification wakes the ASP loop, which reads the latest values and runs at most one controller step when simulated universal time advances. Updates received while busy share one pending wakeup. Intermediate values can be skipped. Steps run sequentially, so a slow step delays the next decision.

There is no fixed rate or `--hz` option. Use `dt` in simulated seconds for integration and rate limits. It includes skipped intervals. Guard divisions during validation, when `dt` can be zero. Pausing simulation time suspends live steps. A backwards time jump unloads the controller.

In `asp status --json`, inspect `loop.actual_hz`, `average_ms` and `maximum_ms` over the last 100 processed samples. These measure ASP throughput and processing cost. Check `observation_age_seconds` too, since the recent average can outlast a telemetry stall. ASP marks the connection stale after two seconds without a fresh telemetry timestamp. Compare `controller.iterations`, `runtime_errors` and the active deployment with the flight logs before diagnosing a failure.

## Navigation

Import these functions from `asp.pilot`. Coordinates and true headings are in degrees. Bearings increase clockwise from north. Distances use the current body's spherical radius in metres and ignore altitude.

| Function | Result |
| --- | --- |
| `remaining_delta_v(remaining, burn)` | Signed m/s along the original nonzero burn vector. Supply two finite triples in the same inertial frame. Cut thrust at or before zero even with transverse error. |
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

On an eastbound approach, west of the threshold gives negative along distance and south of the centreline gives positive right offset. Reverse both signs when reversing the heading at the same origin. For the other end of the runway, also change the threshold coordinates. See the [plane guide](../guides/planes.md).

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

Run `asp query file.py` or `asp query -c 'ctx.control.sas'`. Return JSON-compatible values. Dataclasses, sequences and enums are converted automatically. Return selected fields from remote objects. Queries have a fresh namespace and share the server connection, and run outside the control-loop lock. Writes are immediate and independent of Action logging. Use an authorized query file with `--write` for an exceptional one-time change. Long queries continue on the server if the CLI disconnects.

**Never poll `ctx.observation` inside a query.** It stays fixed for that invocation, as do the inputs to `ctx.navigation`. Prefer separate short queries or `asp observe --raw --seconds 5`. For a necessary wait, read live properties such as `ctx.space.ut` or `ctx.vessel.orbit.body.name`, sleep between reads and enforce a `time.monotonic()` deadline even when simulation time stops. A deadline checked between calls cannot interrupt a blocking RPC. Remove manually created streams in `finally`.

### Timeouts and cancellation

Run `asp query inspection.py --timeout 30` for a 30-second wall-clock budget. Omit the option for no deadline. In another terminal, `asp status --json` lists active query IDs and filenames under `queries`. Use `asp cancel ID` to request cancellation of one query. Check status again to confirm it finished.

```python
import time


def query(ctx):
    start = ctx.space.ut
    while ctx.space.ut < start + 2:
        ctx.check_cancelled()
        time.sleep(0.1)
    return ctx.space.ut
```

Deadlines and cancellation are cooperative. ASP also checks when reading `ctx.observation`, sampling terrain and returning a result. A blocked RPC or loop without checkpoints can continue past a deadline. Use `try/finally` for cleanup. Neither cancellation nor timeout rolls back writes. Verify controls afterward.

### Orbital reads

Read-only queries support `orbit.position_at(ut, frame)`, `orbit.speed_at(ut)` (also `orbital_speed_at`), `node.burn_vector(frame)` and `node.remaining_burn_vector(frame)`. See [rocket operations](../guides/rockets.md) for frame selection, staging and native autopilot cleanup.

- `ctx.navigation.distance_to(lat, lon)` returns great-circle metres. `bearing_to(lat, lon)` returns initial degrees clockwise from north. `heading_error(target)` returns a signed difference in [-180, 180). `destination(heading, distance)` returns a latitude/longitude pair using the current body's radius.
- `ctx.terrain.height(lat, lon)` returns kRPC surface height in metres. The session caches repeated coordinates. `profile(heading=None, distance=10000, samples=51)` includes both endpoints and returns distance, latitude, longitude and elevation for each sample.
- `ctx.terrain.grid(radius=5000, resolution=500)` returns a square grid of latitude, longitude, elevation, north and east offsets in metres, north row first. Profiles and grids are limited to 10,000 samples. Each uncached sample requires a remote call.

Prefer `ctx.observation` for a consistent snapshot. Live properties may require RPCs and return newer values. Verify any write in later telemetry. A controller can override it on the next tick. Keep surveys outside the control loop.

## Survey terrain

ASP fixes the survey origin at the aircraft's snapshot position, computes coordinates on the current body's sphere and calls `body.surface_height(latitude, longitude)` for each uncached point. Elevation is in metres above sea level. Subtract terrain elevation from planned sea-level altitude to estimate clearance.

- **Profile.** `asp terrain --ahead 20000 --heading 270 --samples 51` samples westward every 400 m, including both endpoints. Omit `--heading` to follow the current heading. With no arguments the profile covers 10 km in 51 samples.
- **Grid.** `asp terrain --radius 5000 --resolution 250` returns a north-first 41 by 41 square covering 10 km per side. Each point includes latitude, longitude, elevation and east/north offsets in metres. Radius is half the width. Resolution is sample spacing.

Start coarse. A grid needs `(2 * ceil(radius / resolution) + 1)**2` points. Surveys are capped at 10,000 points and the session caches 8,192 coordinate pairs. Each cache miss costs a synchronous RPC. Surveys run on a separate request thread but share the connection and can slow control updates. Recheck position afterward. Narrow obstacles can fall between samples.

## Recover from damage or loss of telemetry

If the attached part count drops outside ASP staging, ASP rebuilds part subscriptions even when detached engines still report values. If a part stream disappears, ASP retries subscriptions on the original vessel. Unexpected part loss invalidates engine indices, so ASP unloads the controller and attempts to release controls. Check `asp status --json`, `asp observe --raw` and `asp logs --errors` before redeploying. Recount engines and inspect thrust, wheel condition and actual control inputs. Never assume a release succeeded after object loss.

A vessel with zero parts ends the flight even when kRPC still reports `flying` and simulation time advances. ASP checks the part list during deployment and waits for a vessel with parts before opening another session. An intact glider can have zero engines.

If the vessel disappears or required streams cannot recover, ASP ends the session. The server reconnects automatically. Leaving flight, changing the active vessel or observing a time rewind also closes the session. After a revert, check the session ID and vessel before deploying. ASP rejects deployments validated on a previous session. A new session starts with no controller. Teardown runs on unload and ASP removes controller streams. Keep teardown tolerant of missing objects and partially completed setup.

## Investigate a flight

Use `asp logs --last 50`, `asp logs --errors`, `asp logs --deployments` and `asp logs --telemetry --seconds 30`. Add `--follow` for ongoing events or telemetry, or `--session NAME` for a previous flight. The active log directory is in `asp status --json`. Server events also go to the terminal and `logs/server.log` across flights.

In `telemetry.jsonl`, compare each UTC timestamp, simulation-time `dt`, processing time, deployment, pre-action observation and commanded action with later samples. Null action indicates no applied controller command. Nonfinite readings become null. Match the deployment to the numbered source in `deployments/`. A failed step unloads the script. A failed info call leaves the controller active.
