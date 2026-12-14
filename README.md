# ASP - Agent Space Program

ASP lets an AI agent fly an airplane in Kerbal Space Program. It connects your agent to KSP through kRPC so the agent can read flight data, write a Python autopilot and adjust it mid-flight.

## How it works

The ASP server connects to the active airplane. When kRPC delivers telemetry and simulation time advances, ASP reads the latest values, runs one autopilot step and sends controls back to KSP. Updates that arrive during a step are combined into one wakeup. Pausing simulation time pauses control steps. It logs each flight so the agent can review how the airplane responded.

The agent can hot-reload the autopilot with `asp deploy`. A successful deployment resets the autopilot’s state. If validation fails, the previous autopilot keeps flying.

If a part stream disappears, ASP rebuilds engine, wheel and fuel subscriptions on the original vessel. It unloads the controller and attempts to neutralize its controls because engine indices may have changed. Check `asp observe --raw` before redeploying. If the vessel disappears or recovery fails repeatedly, ASP closes that flight and waits for another.

## User guide

1. Follow the [kRPC installation instructions](https://krpc.github.io/krpc/getting-started.html) to install the kRPC 0.8.0 mod in KSP.
2. Load your airplane. In the kRPC window, select **Protobuf over TCP/IP**, set the port to `50000` and start the kRPC server.
3. If KSP runs on another computer, configure kRPC to listen on that computer’s LAN address and use it for `--host` below. You may need to allow the connection through that computer’s firewall.

On a device with Python 3.11+ and uv installed, start ASP from the project directory.

```bash
uv run --locked asp start-server --host 127.0.0.1 --port 50000
```

Leave the terminal open. Wait for **Flight ready** before deploying. Open the project in your agent harness and ask it to use the [ASP skill](skills/asp/SKILL.md). For example,

> Use the ASP skill to check my airplane’s current heading and altitude, then hold both for 30 seconds and report how far we drifted.

**One server can manage many flights.** Start it once and leave it running. The server manages the kRPC connection to KSP, reconnects automatically and waits when no vessel is active.

**Each flight has its own session.** ASP creates one when it detects an active vessel. Leaving flight, switching vessels or rewinding simulation time ends that session. The next session gets fresh telemetry, separate logs and no autopilot. Check `asp status` and deploy again when ready.

Server events appear in the terminal and `logs/server.log`. Each flight also has its own directory with events, telemetry and deployed scripts. Press Ctrl+C to stop the server.

**Before writing a controller, read the [SDK guide to scaling, units and control signs](skills/asp/references/sdk/README.md#scaling-and-control-signs).** ASP preserves some unintuitive kRPC conventions. Positive wheel steering turns left, and raw angular velocity is in radians per second while projected rates are in degrees per second. The `asp.pilot` helpers give you positive nose-up, right-bank and right-turn signs.

## Flight examples

Use the [example controllers](examples/) as starting points. Check the aircraft and runway assumptions in each script before deployment. Tune rotation speed, throttle and control gains for the current aircraft, and keep preflight checks in place.

- [Takeoff](examples/takeoff.py) shows how to transition from the runway roll to a climb.
- [Cruise](examples/cruise.py) captures altitude and heading on the first update and leaves throttle unchanged.

Deploy your adapted script from a second terminal with `uv run asp deploy path/to/controller.py`.

## Command reference

The CLI talks to the local ASP server, which owns the kRPC connection. See the [ASP skill](skills/asp/SKILL.md) for the flight workflow and the [SDK reference](skills/asp/references/sdk/README.md) for units, control signs, conversions and Python examples. The [navigation helpers](skills/asp/references/sdk/README.md#navigation) and [flight guides](skills/asp/SKILL.md#flight-references) cover runway alignment, approaches and high-speed flight.

Run commands from another terminal in the project directory. Prefix each with `uv run` unless the virtual environment is active. Only run trusted scripts and queries. They execute under your account.

| Command | Purpose |
| --- | --- |
| `asp start-server` | Start the persistent server with the defaults shown above. |
| `asp status` | Check connection, airplane, autopilot and measured update rate. Add `--json` for machine-readable output. |
| `asp observe` | Show autopilot progress. Add `--raw` for the full cached telemetry snapshot as JSON. |
| `asp observe --seconds 10` | Sample autopilot progress once a second for 10 seconds. |
| `asp query -c 'ctx.vessel.name'` | The server supplies `ctx` (flight context) to a Python expression or `asp query file.py`. Use `--write` for intentional changes. |
| `asp terrain --ahead 20000` | Sample terrain along the next 20 km of the current heading. |
| `asp terrain --radius 5000 --resolution 250` | Sample a 10 km square at 250 m intervals. |
| `asp deploy maneuver.py` | Load or replace the autopilot. |
| `asp logs --last 50` | Review recent events. Use `--errors`, `--deployments` or `--telemetry` for details. |
| `asp down` | Unload the autopilot and keep the server connected. |

**After the autopilot has applied inputs, `asp down` cuts throttle, centers flight controls and releases brakes.** Deploy a replacement directly when switching maneuvers.
