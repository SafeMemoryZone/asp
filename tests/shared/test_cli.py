import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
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

    @patch("asp.cli.request")
    def test_doctor_checks_only_status(self, request):
        request.return_value = {
            "server": {"status": "running"},
            "connection": {"status": "connected", "vessel": "Test plane"},
            "loop": {"observation_age_seconds": 0.1},
        }
        with redirect_stdout(io.StringIO()) as output:
            self.assertIsNone(main(["doctor"]))
        self.assertIn("Test plane", output.getvalue())
        request.assert_called_once_with("status")

    @patch("asp.cli.request")
    def test_doctor_reports_blocker(self, request):
        for status, hint in [
            ("stopped", "asp start-server"),
            ("starting", "Retry"),
            ("initializing", "Retry"),
            ("connecting", "localhost:50000"),
            ("reconnecting", "localhost:50000"),
            ("waiting", "Load a vessel"),
            ("running", "Telemetry is 3.0s old"),
        ]:
            state = {"server": {"status": status}}
            if status in ("connecting", "reconnecting"):
                state["connection"] = {"host": "localhost", "port": 50000}
            elif status == "waiting":
                state["connection"] = {"status": "connected"}
            elif status == "running":
                state["connection"] = {"status": "stale"}
                state["loop"] = {"observation_age_seconds": 3}
            request.return_value = state
            with self.subTest(status=status), redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(["doctor"]), 1)
                self.assertIn(hint, error.getvalue())

    @patch("asp.cli.request")
    def test_query_timeout_and_cancel(self, request):
        request.return_value = 10
        with redirect_stdout(io.StringIO()):
            main(["query", "--timeout", "3", "-c", "ctx.space.ut"])
            self.assertEqual(request.call_args.kwargs["timeout"], 3)
            main(["cancel", "abc"])
            request.assert_called_with("cancel", id="abc")
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            main(["query", "--timeout", "0", "-c", "ctx.space.ut"])
