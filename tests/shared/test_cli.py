import io
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

from asp.cli import main


class CliTests(unittest.TestCase):
    @patch("asp.cli.start")
    def test_default_server_address(self, start):
        main(["start-server"])
        start.assert_called_once_with("127.0.0.1", 50000)

    @patch("asp.cli.start")
    def test_rejects_obsolete_hz_flag(self, start):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["start-server", "--hz", "5"])
        start.assert_not_called()
