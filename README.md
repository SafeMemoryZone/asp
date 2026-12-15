# Agent Space Program (ASP)

ASP wraps kRPC with a lightweight Python framework, hot reloading, and documentation that help AI agents quickly deploy and update scripts mid-flight in Kerbal Space Program.

## How it works

A local ASP server streams telemetry and runs the active controller as simulation time advances. The agent can replace the controller without restarting the server or interrupting the flight.

## Installation

The agent and the game can run on the same computer or on separate computers.

**Agent computer.** Install [uv](https://docs.astral.sh/uv/). It's the only runtime prerequisite. On first use, uv installs Python 3.11 and the skill's dependencies as needed.

To install the skill with npx, run this once on the agent computer.

```sh
npx skills add SafeMemoryZone/asp --skill ksp-pilot
```

**Game computer.** Install the [kRPC 0.8.0 mod](https://krpc.github.io/krpc/getting-started.html) in KSP and start its Protobuf TCP/IP server on port 50000.

**Remote play only.** Set kRPC to listen on the game computer's LAN address. If its firewall blocks the connection, allow inbound TCP port 50000 from the agent computer. You can leave the firewall enabled.

## Formatting

Run `uv run ruff format` from `skills/ksp-pilot` to format Python code and examples. Use `uv run ruff format --check` to check formatting without changing files.

## License

Released under the [MIT License](LICENSE).
