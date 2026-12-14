## How it works

KSP Pilot lets an agent fly Kerbal Space Program vessels. A local ASP server streams telemetry through kRPC and runs Python controllers as simulation time advances.

## Installation

The agent and the game can run on the same computer or on separate computers.

**Agent computer** — Install [uv](https://docs.astral.sh/uv/). It’s the only runtime prerequisite. On first use, uv installs Python 3.11 and the skill’s dependencies as needed.

To install the skill with npx, run this once on the agent computer.

```sh
npx skills add SafeMemoryZone/asp --skill ksp-pilot
```

**Game computer** — Install the [kRPC 0.8.0 mod](https://krpc.github.io/krpc/getting-started.html) in KSP and start its Protobuf TCP/IP server on port 50000.

**Remote play only** — Set kRPC to listen on the game computer’s LAN address. If its firewall blocks the connection, allow inbound TCP port 50000 from the agent computer. You can leave the firewall enabled.

## License

Released under the [MIT License](LICENSE).
