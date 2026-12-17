"""Runtime measurements and local flight history."""

import json
import time
from collections import deque
from datetime import datetime
from pathlib import Path


class Metrics:
    def __init__(self):
        self.started = time.monotonic()
        self.samples = deque(maxlen=100)
        self.errors = self.iterations = 0
        self.deployed = None

    def snapshot(self, session):
        now = time.monotonic()
        samples = list(self.samples)
        elapsed = [s[1] for s in samples]
        span = samples[-1][0] - samples[0][0] if samples else 0
        o = session.latest
        age = now - session.observed_at if session.observed_at is not None else None
        stale = age is not None and age > 2
        version = session.version
        deployed = self.deployed
        return {
            "server": {
                "status": "running",
                "session": session.folder.name,
                "uptime_seconds": now - self.started,
                "logs": str(session.folder.resolve()),
            },
            "connection": {
                "status": "stale" if stale else "connected",
                "host": session.details.host,
                "port": session.details.port,
                "vessel": o.vessel_name,
                "situation": o.situation,
                "body": o.body_name,
                "autopilot_engaged": o.autopilot_engaged,
            },
            "controller": {
                "script": version.split("_", 1)[1] if version else None,
                "deployment": version,
                "iterations": self.iterations,
                "running_seconds": now - deployed if deployed is not None else None,
                "runtime_errors": self.errors,
            },
            "loop": {
                "actual_hz": (len(samples) - 1) / span if span else None,
                "average_ms": 1000 * sum(elapsed) / len(samples) if samples else None,
                "maximum_ms": 1000 * max(elapsed) if samples else None,
                "observation_age_seconds": age,
            },
        }


def history(args, folder):
    directory = Path(folder)
    if args.deployments:
        for path in sorted((directory / "deployments").glob("*.py"))[-args.last :]:
            print(path)
        return
    path = directory / ("telemetry.jsonl" if args.telemetry else "server.log")
    with path.open(encoding="utf-8") as file:

        def entries():
            error = False
            for line in file:
                if args.errors:
                    if line[:4].isdigit() and line[4:5] == "-":
                        error = (
                            any(
                                level in line[:38]
                                for level in (" ERROR ", " CRITICAL ")
                            )
                            or "validation failed" in line
                        )
                    if not error:
                        continue
                yield line

        if args.seconds:
            # Relative to the last flight sample, including for archived sessions.
            recent = deque()
            for line in entries():
                stamp = datetime.fromisoformat(
                    json.loads(line)["timestamp"]
                ).timestamp()
                recent.append((stamp, line))
                while recent and recent[0][0] < stamp - args.seconds:
                    recent.popleft()
            lines = [line for _, line in recent]
        else:
            lines = deque(entries(), maxlen=args.last)
        for line in lines:
            print(line, end="")
        while args.follow:
            for line in entries():
                print(line, end="", flush=True)
            time.sleep(0.25)
