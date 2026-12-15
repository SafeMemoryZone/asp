"""Local command transport. Only the server holds the runtime lock."""

import os
from contextlib import contextmanager

if os.name == "nt":
    from . import windows as transport
else:
    from . import unix as transport


def directory():
    path = transport.directory()
    path.mkdir(mode=0o700, exist_ok=True)
    transport.check_directory(path)
    return path


@contextmanager
def listen(handler):
    path = directory()
    with (path / "server.lock").open("a+b") as guard:
        if not transport.lock(guard):
            raise RuntimeError("Server already running. Check asp status.")
        with transport.listen(path, handler) as server:
            yield server


def running():
    try:
        with (directory() / "server.lock").open("rb") as guard:
            return not transport.lock(guard, probe=True)
    except FileNotFoundError:
        return False


def connect():
    return transport.connect(directory())
