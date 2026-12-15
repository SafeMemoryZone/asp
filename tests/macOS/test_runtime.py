import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from asp import ipc
from asp.server import Handler


@unittest.skipUnless(sys.platform == "darwin", "macOS runtime")
class MacRuntimeTests(unittest.TestCase):
    def test_socket_fits_darwin_path_limit(self):
        # macOS temp directories can exceed sockaddr_un.sun_path (104 bytes).
        address = ipc.transport.directory() / "server.sock"
        self.assertLess(len(bytes(address)), 104)

    def test_stale_socket_is_replaced_under_tmp(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as root:
            path = Path(root)
            address = path / "server.sock"
            address.touch()
            with patch.object(ipc.transport, "directory", return_value=path):
                with ipc.listen(Handler):
                    self.assertTrue(address.is_socket())
                self.assertFalse(address.exists())
