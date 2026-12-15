import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from asp import ipc
from asp.cli import request
from asp.server import Handler


@unittest.skipUnless(sys.platform == "win32", "Windows runtime")
class WindowsRuntimeTests(unittest.TestCase):
    def setUp(self):
        profile = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=profile))
        self.address = Path(profile) / "asp" / "server.addr"

    def test_restart_replaces_stale_credentials(self):
        self.address.parent.mkdir()
        self.address.write_bytes(b"stale")
        with ipc.listen(Handler) as server:
            self.assertEqual(server.server_address[0], "127.0.0.1")
            key = server.key
        self.assertFalse(self.address.exists())
        with ipc.listen(Handler) as server:
            self.assertNotEqual(server.key, key)

    def test_wrong_key_never_reaches_dispatch(self):
        with ipc.listen(Handler) as server:
            server.manager = Mock()
            server.timeout = 5
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            try:
                # Preserve the port but present a different client credential.
                self.address.write_bytes(self.address.read_bytes()[:2] + bytes(32))
                with self.assertRaisesRegex(PermissionError, "authentication"):
                    request("query", source="1")
            finally:
                thread.join(5)
            self.assertFalse(thread.is_alive())
        server.manager.request.assert_not_called()
