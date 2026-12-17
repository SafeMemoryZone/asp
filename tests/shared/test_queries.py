import io
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from asp import Observation
from asp.session import Session

from .fake_backend import FakeFlight


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.flight = FakeFlight()
        self.session = Session(self.flight, Path("test"), Mock(), io.StringIO())
        self.session.latest = Observation(ut=1)

    def query(self, source, **options):
        return self.session.request(
            "query", source=source, filename="test.py", inline=False, **options
        )

    def test_cancel_one_query_and_run_cleanup(self):
        self.flight.ready = threading.Event()
        self.flight.resume = threading.Event()
        source = """
def query(ctx):
    ctx.space.ready.set()
    try:
        ctx.space.resume.wait(2)
        return ctx.observation.ut
    finally:
        ctx.control.throttle = 0
"""
        self.flight.control.throttle = 1
        with ThreadPoolExecutor(1) as pool:
            result = pool.submit(self.query, source, write=True)
            try:
                self.assertTrue(self.flight.ready.wait(1))
                queries = self.session.request("status")["queries"]
                (key,) = queries
                self.assertEqual(queries[key], "test.py")
                self.session.request("cancel", id=key)
                self.assertEqual(
                    self.query("def query(ctx): return ctx.observation.ut"), 1
                )
            finally:
                self.flight.resume.set()
            with self.assertRaisesRegex(RuntimeError, "cancelled"):
                result.result(timeout=2)
        self.assertEqual(self.flight.control.throttle, 0)
        self.assertNotIn("queries", self.session.request("status"))
        with self.assertRaisesRegex(ValueError, "Unknown query"):
            self.session.request("cancel", id=key)

    def test_timeout_checks_elapsed_time_even_when_simulation_paused(self):
        with (
            patch("asp.context.time.monotonic", side_effect=[10, 12]),
            self.assertRaises(TimeoutError),
        ):
            self.query(
                "def query(ctx): ctx.check_cancelled(); raise AssertionError()",
                timeout=2,
            )
        self.assertNotIn("queries", self.session.request("status"))
        for timeout in (0, -1, True, "2"):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                self.query("def query(ctx): pass", timeout=timeout)

    def test_close_cancels_pending_survey(self):
        def survey(ctx, *args):
            terrain = ctx.terrain
            terrain.height(0, 0)
            self.session.close()
            return terrain.height(0, 0)

        with (
            patch("asp.session.scripts.query", survey),
            self.assertRaisesRegex(RuntimeError, "cancelled"),
        ):
            self.query("")
