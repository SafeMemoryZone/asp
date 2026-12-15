"""Per-user Unix socket shared by Linux and macOS."""

import fcntl
import os
import socket
import socketserver
import stat
from contextlib import contextmanager
from pathlib import Path


def directory():
    return Path(f"/tmp/asp-{os.getuid()}")


def check_directory(path):
    info = path.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise PermissionError(f"Unsafe permissions on {path}")


def lock(guard, *, probe=False):
    mode = fcntl.LOCK_SH if probe else fcntl.LOCK_EX
    try:
        fcntl.flock(guard, mode | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


@contextmanager
def listen(path, handler):
    address = path / "server.sock"
    address.unlink(missing_ok=True)
    with socketserver.ThreadingUnixStreamServer(str(address), handler) as server:
        try:
            yield server
        finally:
            address.unlink(missing_ok=True)


def connect(path):
    client = socket.socket(socket.AF_UNIX)
    try:
        client.settimeout(15)
        client.connect(str(path / "server.sock"))
        return client
    except BaseException:
        client.close()
        raise
