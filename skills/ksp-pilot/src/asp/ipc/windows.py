"""Authenticated loopback transport for Windows."""

import ctypes
import hmac
import msvcrt
import os
import secrets
import socket
import socketserver
import stat
from contextlib import contextmanager
from pathlib import Path


def directory():
    return Path(os.environ["LOCALAPPDATA"]) / "asp"


def check_directory(path):
    # Inherit the user's profile ACL. Never follow a redirected runtime directory.
    if path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise PermissionError(f"Unsafe runtime directory {path}")


_lock_file = ctypes.WinDLL("kernel32", use_last_error=True).LockFile
ERROR_LOCK_VIOLATION = 33


def lock(guard, *, probe=False):
    # LockFile reports contention separately from permission and I/O failures.
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(guard.fileno()))
    if _lock_file(handle, 0, 0, 1, 0):
        return True
    error = ctypes.get_last_error()
    if error == ERROR_LOCK_VIOLATION:
        return False
    raise ctypes.WinError(error)


def receive(sock):
    # A TCP read can return a partial nonce or digest.
    with sock.makefile("rb", buffering=32) as stream:
        return stream.read(32)


def authenticate(sock, key, *, server):
    # Both peers prove possession before any script is sent or executed.
    local = secrets.token_bytes(32)
    sock.sendall(local)
    remote = receive(sock)
    if len(remote) != 32:
        raise ConnectionError("Incomplete ASP handshake")
    role = b"server" if server else b"client"
    peer = b"client" if server else b"server"
    sock.sendall(hmac.digest(key, role + remote, "sha256"))
    expected = hmac.digest(key, peer + local, "sha256")
    if not hmac.compare_digest(receive(sock), expected):
        raise PermissionError("ASP authentication failed")


class CommandServer(socketserver.ThreadingTCPServer):
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    def finish_request(self, request, client_address):
        request.settimeout(15)
        try:
            authenticate(request, self.key, server=True)
        except (ConnectionError, PermissionError, TimeoutError) as exc:
            self.manager.log.warning("Rejected ASP connection. %s", exc)
            return
        super().finish_request(request, client_address)


@contextmanager
def listen(path, handler):
    address = path / "server.addr"
    with CommandServer(("127.0.0.1", 0), handler) as server:
        server.key = secrets.token_bytes(32)
        port = server.server_address[1]
        temp = path / "server.tmp"
        temp.write_bytes(port.to_bytes(2) + server.key)
        temp.replace(address)
        try:
            yield server
        finally:
            address.unlink(missing_ok=True)


def connect(path):
    data = (path / "server.addr").read_bytes()
    if len(data) != 34:
        raise RuntimeError("Invalid ASP server address")
    client = socket.create_connection(
        ("127.0.0.1", int.from_bytes(data[:2])), timeout=15
    )
    try:
        authenticate(client, data[2:], server=False)
        return client
    except BaseException:
        client.close()
        raise
