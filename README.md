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

## Development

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

The CLI and server must run under the same user account. Linux and macOS use a
Unix socket in `/tmp/asp-<uid>`. Windows uses an authenticated loopback connection
and stores the port and temporary key in `%LOCALAPPDATA%\asp`. Keep that directory
private. ASP can execute Python commands with your account's permissions.

## License

Released under the [MIT License](LICENSE).
