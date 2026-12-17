# Agent Space Program (ASP)

Give an AI agent the controls of an aircraft in Kerbal Space Program. With the
`ksp-pilot` skill, your agent can read live telemetry, write a Python flight
controller and adjust it mid-flight. It can also keep a notebook of what worked
for each vessel and use those findings on the next flight.

## What can I ask the agent to do?

These are mission ideas to try. The bundled controllers cover takeoff and
cruise. The backflip and landing challenges need custom controllers, and
rocket flight experience is limited.

**Take off, do a backflip and stick the landing**

> Take off from the KSC runway and climb over the ocean. Once you have enough
> altitude to recover, try a single backflip. Level out, fly back to KSC and
> land on the runway. Bring the plane to a stop and tell me how much altitude
> you lost during the flip.

**Land on the Mun**

> My lander is in low orbit around the Mun. Check whether we have enough fuel
> to land and get back into orbit. If we do, pick a flat spot on the sunlit
> side and land there. Leave the lander on the surface and report our touchdown
> speed and remaining fuel.

**Coach me through a better landing**

> I’ll fly. Watch my approach and landing without touching the controls.
> I keep bouncing on touchdown. Use the flight data to show me what happened
> during the flare, then give me two specific things to try on my next approach.

## Quick start

The agent and KSP can run on the same computer or on separate computers.

1. **Set up KSP.** Install the [kRPC 0.8.0 mod](https://krpc.github.io/krpc/getting-started.html),
   start its Protobuf TCP/IP server on port `50000` and load a vessel in flight mode.
2. **Set up the agent.** Install [uv](https://docs.astral.sh/uv/) on the agent
   computer. On first use, uv installs Python 3.11 and the locked dependencies
   as needed. Run this once with `npx` to install the skill.

   ```sh
   npx skills add SafeMemoryZone/asp --skill ksp-pilot
   ```

3. **Ask your agent to connect.** If you're using two computers, set kRPC to listen
   on the game computer's LAN address and include that address in your prompt.

   > Use ksp-pilot to start ASP if needed and report my vessel's name, altitude and airspeed. Leave the controls alone.

Compare the report with the vessel in KSP before asking the agent to fly.

## Supported capabilities

| Capability | What's included |
| --- | --- |
| Flight monitoring | Live telemetry, orbital speed and apsides, engine and landing leg checks, native autopilot status and flight logs |
| Terrain surveys | Elevation profiles along a heading and grids around the vessel |
| Aircraft control | [Takeoff](skills/ksp-pilot/examples/takeoff/takeoff.py) and [cruise](skills/ksp-pilot/examples/cruise/cruise.py) examples that need tuning for your aircraft |
| Mid-flight updates | Replace the active controller without restarting the server |
| Flight notebook | Vessel-specific Markdown notes stored separately from the installed skill |
| Rockets | [Rocket guide](skills/ksp-pilot/guides/rockets.md) based on a Kerbal X flight to the Mun. Return flight unverified. |

## How it works

The agent uses the ASP command-line interface to talk to a local ASP server.
The server connects to KSP through kRPC, streams telemetry and runs the active
Python controller as simulation time advances. The controller keeps flying
while the agent reviews the results and prepares an update.

Each replacement starts with fresh Python state. If ASP rejects an update
during validation, the previous controller keeps running.

When a vessel crosses into another body's sphere of influence, ASP updates the
reference frame and terrain data in the same session. Controllers keep running.
Review the [SDK guidance](skills/ksp-pilot/sdk-reference/README.md#changing-spheres-of-influence)
if your controller stores targets or custom streams.

**Staging change.** Controllers that stage must now supply the planned stage
counter, for example `Action(stage=True, expected_stage=8)`. See the
[rocket guide](skills/ksp-pilot/guides/rockets.md) before launching.

## Security

**Only run controllers and queries you trust.** ASP executes Python with the
server account's permissions, including during controller validation. Review
generated code before running it. By default, `asp query` restricts changes
through the kRPC context. That restriction does not sandbox Python. Use
`--write` only when you intend to change the game state.

- **Limit network access.** For local play, keep kRPC on `127.0.0.1`. For remote
  play, allow connections only from the agent computer on a trusted LAN.
- **Keep connection details private.** Run the CLI and server under the same
  user account. Linux and macOS use a Unix socket in `/tmp/asp-<uid>`. Windows
  uses an authenticated loopback connection and stores the port and temporary
  key in `%LOCALAPPDATA%\asp`. Keep these directories private.
- **Check logs before sharing.** ASP saves a copy of each deployed controller
  in the session's `deployments/` directory under `logs/`. Review the source
  and logs for sensitive information before attaching them to a bug report.

## Documentation

- [Pilot workflow and CLI commands](skills/ksp-pilot/SKILL.md) cover session checks, deployment and the flight notebook.
- [Flying planes](skills/ksp-pilot/guides/planes.md) explains how to calibrate controls and plan maneuvers.
- [Python SDK](skills/ksp-pilot/sdk-reference/README.md) describes the controller interface and how to access additional telemetry.
- [Units and control signs](skills/ksp-pilot/sdk-reference/units.md) lists observation fields and available actions.

## Troubleshooting

Run these commands from the installed `ksp-pilot` directory containing `pyproject.toml`.
Start with `uv run --locked asp doctor`. It checks ASP, kRPC, the active vessel
and telemetry freshness without changing controls. It exits with code 0 when
ready or 1 with a diagnostic if a check fails. For details, run
`uv run --locked asp status`.

| Symptom | What to check |
| --- | --- |
| ASP is stopped | Ask your agent to start the ASP server. For remote play, include the game computer's LAN address. |
| A query is stuck | Find its ID with `uv run --locked asp status`, then run `uv run --locked asp cancel ID`. [Cancellation and timeouts](skills/ksp-pilot/sdk-reference/README.md#timeouts-and-cancellation) require checkpoints and cannot interrupt a blocked kRPC call. |
| ASP is waiting | kRPC is connected. Load a vessel in flight mode. |
| Remote connection fails | Check the kRPC listening address. If the firewall blocks the connection, allow inbound TCP port `50000` from the agent computer only. |
| The controller reports unexpected values | Run `uv run --locked asp observe --raw` to inspect telemetry directly, then `uv run --locked asp logs --last 50` to review recent events. |

## Contributing

See the [repository guidelines](AGENTS.md) for the branch, commit and review workflow.

GitHub Actions runs `tests/shared` on Linux, macOS and Windows. Each runner also
runs its own suite in `tests/linux`, `tests/macOS` or `tests/windows`. The tests
use a fake flight backend and real local command connections. They work without
KSP or a running kRPC server.

Run the suite for your computer from the repository root. Tests for other
operating systems are skipped.

```sh
uv run --project skills/ksp-pilot --python 3.11 --locked python -m unittest discover -s tests -v
uv run --project skills/ksp-pilot --locked ruff format --check skills/ksp-pilot tests
```

## License

Released under the [MIT License](LICENSE).
