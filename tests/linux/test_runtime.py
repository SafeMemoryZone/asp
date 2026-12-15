import os
import sys
import tempfile
import unittest
from pathlib import Path

from asp import ipc


@unittest.skipUnless(sys.platform == "linux", "Linux runtime")
class LinuxRuntimeTests(unittest.TestCase):
    def test_uid_scoped_directory(self):
        self.assertEqual(ipc.transport.directory(), Path(f"/tmp/asp-{os.getuid()}"))

    def test_shared_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            path.chmod(0o755)
            with self.assertRaises(PermissionError):
                ipc.transport.check_directory(path)
