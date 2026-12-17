import argparse
import json
import math
import sys
import time
import traceback
from pathlib import Path

from . import Observation, ipc, scripts
from .monitor import history
from .server import start


def request(command, **data):
    try:
        client = ipc.connect()
    except (FileNotFoundError, ConnectionRefusedError):
        starting = ipc.running()
        if command == "status":
            if starting:
                return {"server": {"status": "starting"}}
            return {
                "server": {"status": "stopped"},
                "connection": {"status": "disconnected"},
            }
        if starting:
            raise RuntimeError(
                "ASP is running but not accepting commands. Check asp status "
                "and wait for startup before retrying."
            ) from None
        raise RuntimeError("No running server. Run asp start-server first.") from None

    with client:
        if command in ("query", "deploy"):
            client.settimeout(None)
        client.sendall(json.dumps({"command": command, **data}).encode() + b"\n")
        with client.makefile("rb") as stream:
            reply = json.loads(stream.readline())
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["result"]


def deploy(path):
    source = path.read_text(encoding="utf-8")
    session, fields, dt = request("snapshot")
    try:
        scripts.load(source, path.name, Observation.from_dict(fields), dt)
    except (Exception, SystemExit) as exc:
        request("invalid", error=traceback.format_exc())
        raise ValueError(f"Validation failed: {exc}") from exc
    print(request("deploy", session=session, source=source, name=path.name))


def doctor():
    state = request("status")
    status = state["server"]["status"]
    if status == "stopped":
        raise RuntimeError("ASP is stopped. Run asp start-server.")
    if status in ("starting", "initializing"):
        raise RuntimeError(f"ASP is {status}. Retry in a moment.")
    connection = state["connection"]
    if status in ("connecting", "reconnecting"):
        address = f"{connection['host']}:{connection['port']}"
        raise RuntimeError(f"ASP is {status}. Check the kRPC server at {address}.")
    if status == "waiting":
        raise RuntimeError("kRPC connected. Load a vessel in flight mode.")
    if status != "running":
        raise RuntimeError(f"Unexpected ASP state: {status}. Check asp status.")
    age = state["loop"]["observation_age_seconds"]
    if age is None:
        raise RuntimeError("Waiting for the first telemetry update. Retry shortly.")
    if connection["status"] != "connected":
        raise RuntimeError(
            f"Telemetry is {age:.1f}s old. Check KSP and the kRPC connection."
        )
    print(
        f"ASP ready. kRPC connected to {connection['vessel']}. Telemetry age {age:.2f}s."
    )


def show_status(state):
    for section, fields in state.items():
        print(section.title())
        for key, value in fields.items():
            if isinstance(value, float):
                value = round(value, 3)
            print(
                f"  {key.replace('_', ' '):24} {value if value is not None else 'N/A'}"
            )


def log_folder(session):
    if session:
        if Path(session).name != session or session == "..":
            raise ValueError("Supply the session directory name")
        return Path("logs") / session
    current = request("status")["server"].get("logs")
    if current:
        return Path(current)
    folders = sorted(p.parent for p in Path("logs").glob("*/server.log"))
    if not folders:
        raise ValueError("No flight logs found")
    return folders[-1]


def positive(value):
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return n


def main(argv=None):
    parser = argparse.ArgumentParser(prog="asp", description="Agent Space Program")
    commands = parser.add_subparsers(dest="command", required=True)
    server = commands.add_parser(
        "start-server",
        help="manage the kRPC connection and flight sessions until stopped",
    )
    server.add_argument("--host", default="127.0.0.1")
    server.add_argument("--port", type=int, default=50000)
    commands.add_parser("deploy", help="replace the controller").add_argument(
        "path", type=Path
    )
    observe = commands.add_parser(
        "observe", help="show controller info or full telemetry"
    )
    observe.add_argument("--seconds", type=positive, default=1)
    observe.add_argument("--raw", action="store_true")
    commands.add_parser("down", help="unload the controller and release controls")
    query = commands.add_parser("query", help="execute trusted Python on the session")
    src = query.add_mutually_exclusive_group(required=True)
    src.add_argument("path", type=Path, nargs="?")
    src.add_argument(
        "-c", dest="expression", help="Python expression with ctx in scope"
    )
    query.add_argument("--write", action="store_true", help="allow raw kRPC writes")
    query.add_argument(
        "--timeout", type=positive, help="cooperative timeout in seconds"
    )
    commands.add_parser(
        "cancel", help="request query cancellation by ID from asp status"
    ).add_argument("id")
    commands.add_parser(
        "status", help="show session and controller health"
    ).add_argument("--json", action="store_true")
    commands.add_parser("doctor", help="check flight readiness and suggest next steps")
    logs = commands.add_parser("logs", help="inspect the active or an archived session")
    logs.add_argument("--session", help="directory name inside logs/")
    category = logs.add_mutually_exclusive_group()
    for flag in ("telemetry", "errors", "deployments"):
        category.add_argument("--" + flag, action="store_true")
    length = logs.add_mutually_exclusive_group()
    length.add_argument("--last", type=positive, default=50)
    length.add_argument("--seconds", type=positive)
    logs.add_argument("--follow", action="store_true")
    terrain = commands.add_parser("terrain", help="sample elevations in metres")
    area = terrain.add_mutually_exclusive_group()
    area.add_argument("--ahead", type=positive)
    area.add_argument("--radius", type=positive)
    terrain.add_argument("--heading", type=float)
    terrain.add_argument("--samples", type=positive, default=51)
    terrain.add_argument("--resolution", type=positive, default=500)
    args = parser.parse_args(argv)
    try:
        if args.command == "start-server":
            start(args.host, args.port)
        elif args.command == "deploy":
            deploy(args.path)
        elif args.command == "observe":
            start_time = time.monotonic()
            for i in range(args.seconds):
                if i:
                    time.sleep(max(0, start_time + i - time.monotonic()))
                print(request("observe", raw=args.raw), flush=True)
        elif args.command == "doctor":
            doctor()
        elif args.command == "status":
            state = request("status")
            if args.json:
                print(json.dumps(state))
            else:
                show_status(state)
        elif args.command == "cancel":
            print(request("cancel", id=args.id))
        elif args.command == "query":
            inline = args.expression is not None
            result = request(
                "query",
                source=args.expression
                if inline
                else args.path.read_text(encoding="utf-8"),
                filename="<expression>" if inline else args.path.name,
                inline=inline,
                write=args.write,
                timeout=args.timeout,
            )
            print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        elif args.command == "logs":
            if args.seconds and not args.telemetry:
                parser.error("--seconds requires --telemetry")
            if args.follow and args.deployments:
                parser.error("--follow requires a log file")
            history(args, log_folder(args.session))
        elif args.command == "terrain":
            if args.radius:
                expr = f"ctx.terrain.grid({args.radius},{args.resolution})"
            else:
                if args.heading is not None and not math.isfinite(args.heading):
                    parser.error("--heading must be finite")
                expr = f"ctx.terrain.profile({args.heading},{args.ahead or 10000},{args.samples})"
            result = request("query", source=expr, filename="<terrain>", inline=True)
            print(json.dumps(result))
        else:
            print(request("down"))
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - command boundary
        print(f"asp: {exc}", file=sys.stderr)
        return 1
