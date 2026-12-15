---
name: ksp-pilot
description: >
    Pilot Kerbal Space Program vessels with ASP and kRPC. Use for flight maneuvers, Python controllers, telemetry, terrain surveys and flight log analysis.
license: MIT
compatibility: Requires Python 3.11 and uv.
metadata:
  author: Viliam Teo Holly
  version: "0.1.0"
---

# KSP Pilot

Work in the installed directory containing this file and `pyproject.toml`. Use `uv run --locked asp` for every `asp` command below. The first run installs the locked dependencies. Run the CLI on the ASP host. Only ASP connects to KSP. If the installation is read-only, copy the entire skill to a writable working directory first.

## Session workflow

1. **Check the server.** Run `uv run --locked asp status --json` at the start of each session. If stopped and permitted, start it yourself in a persistent terminal with `uv run --locked asp start-server --host 127.0.0.1 --port 50000`. Substitute the KSP machine's address and configured port. Leave the server running across flights. During startup or reconnection, check again until `server.status` is `running`. If waiting, check that kRPC is running and a vessel is loaded.
2. **Identify the vessel.** Check the session ID, connection freshness, vessel and active controller. Run `asp observe --raw`. Use the requested mission, vessel configuration and, if needed, `asp query -c '[p.title for p in ctx.vessel.parts.all]'` to distinguish a plane from a rocket. Rocket engines alone do not identify a rocket. Clarify ambiguous cases with the user.
3. **Read the relevant guide.** For planes read [Planes](guides/planes.md). For rockets read [Rockets](guides/rockets.md) and warn the user that rocket operations are untested.
4. **Read the SDK.** Review the [SDK reference](sdk-reference/README.md) and [units, scaling and signs](sdk-reference/units.md). Read each document only once per session while it remains in context. Reopen missing material as needed.
5. **Perform the requested operation.** Establish targets, units, completion criteria and end state. Check fresh telemetry before acting. A new `server.session` invalidates previous observations and deployment plans. Recheck after a revert or vessel change. For ongoing control, write one trusted Python file, deploy when authorized and monitor subsequent observations. Use short checks during rapid changes. Leave requested holds active and finish finite maneuvers in a stable state. Report measured results, deviations and active controller.

For values missing from `Observation`, see [Accessing additional telemetry](sdk-reference/README.md#accessing-additional-telemetry). Use queries for inspections and register streams in `setup()` for repeated reads.

## Commands

| Need | Command | Result |
| --- | --- | --- |
| Check session health | `asp status` | Human-readable server, connection, controller and loop metrics |
| Parse health in a script | `asp status --json` | Same fields as JSON, including startup or stopped state |
| Check progress | `asp observe` | Active controller's `info()` string, or full JSON if no controller is loaded |
| Inspect the vessel | `asp observe --raw` | Latest cached observation as JSON, bypassing `info()` and requiring no extra kRPC reads |
| Watch a maneuver | `asp observe --raw --seconds 10` | Ten snapshots at one-second intervals. Omit `--raw` for progress reports |
| Read something outside telemetry | `asp query -c 'ctx.vessel.name'` | JSON result of one Python expression evaluated on the server |
| Inspect terrain numerically | `asp terrain --ahead 20000 --samples 51` | JSON elevation profile along the current heading |
| Start a stopped server | `asp start-server --host 127.0.0.1 --port 50000` | Keep this terminal open. Ctrl+C stops the server. |
| Run a longer inspection | `asp query inspection.py` | Calls `query(ctx)`. Use `--write` only for an authorized one-time change. |
| Survey an area | `asp terrain --radius 5000 --resolution 250` | Sample a 10 km square at 250 m spacing |
| Start or replace control | `asp deploy maneuver.py` | Validate a trusted file and install fresh state. Rejection leaves the previous controller running. |
| Investigate | `asp logs --last 50` | Review events or select `--errors`, `--deployments` or `--telemetry` |
| Release controls | `asp down` | Unload the controller while keeping the server connected |

**Replace a controller directly with `asp deploy`.** After actuation, `asp down` cuts throttle, centres flight inputs and releases brakes. Verify the resulting state, especially when parked.
