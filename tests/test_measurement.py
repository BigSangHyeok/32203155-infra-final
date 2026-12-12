"""Offline checks for arrival schedules and the grading boundaries."""
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from experiment_schedule import PROFILES, check
from measurement_stats import p95, summarize
from measure import Client, PRECONNECT, prepare_connections


class ConnectionTest(unittest.TestCase):
    def test_reconnect_before_reconciliation_after_five_seconds_idle(self):
        client = Client(8080)
        conn = Mock()
        conn.close.side_effect = lambda: setattr(conn, "sock", None)
        conn.connect.side_effect = lambda: setattr(conn, "sock", Mock())
        client.local.connection = conn
        client.local.last_use = 100
        with patch("measure.time.monotonic", return_value=105):
            client.connection(5)
            client.connection(5)  # The immediately following read can reuse the new socket.
        conn.close.assert_called_once_with()
        conn.connect.assert_called_once_with()

    def test_transport_control(self):
        # Only sockets are opened. No setup requests may reach the test event.
        client = Client(8080)
        threads = set()

        class Socket:
            def settimeout(self, timeout):
                pass

        class Connection:
            sock = None

            def connect(self):
                threads.add(threading.get_ident())
                self.sock = Socket()

        with patch("measure.http.client.HTTPConnection", side_effect=lambda *a, **k: Connection()):
            with ThreadPoolExecutor(max_workers=PRECONNECT) as workers:
                self.assertGreater(prepare_connections(client, workers), 0)
                self.assertEqual(len(threads), PRECONNECT)
            conn = client.connection(5)
            self.assertIs(client.connection(5), conn)
            self.assertEqual(client.local.connect_ms, 0)


def clean():
    return [dict(offset_ms=r.offset_ms, start_ms=r.offset_ms, end_ms=r.offset_ms + 125,
                 duration_ms=125, ok=True, operation=r.operation, error="", instance="task-1",
                 status=201 if r.operation == "reserve" else 200, cache="" if r.operation == "reserve" else "HIT")
            for r in check(PROFILES["peak"])]


class StatsTest(unittest.TestCase):
    def test_planned_counts(self):
        for name, students, reads in [("normal", 60, 240), ("spread", 600, 2400),
                                      ("peak", 600, 2400), ("failover", 180, 720)]:
            rows = check(PROFILES[name])
            self.assertEqual(len({s.student for s in rows}), students)
            self.assertEqual(sum(s.operation != "reserve" for s in rows), reads)
            self.assertEqual(len(rows), students + reads)

    def test_latency_and_tail(self):
        self.assertEqual(p95(range(1, 101)), 95)
        self.assertIsNone(p95([]))
        result = summarize(clean(), PROFILES["peak"])
        self.assertTrue(all(result["limits"].values()))
        self.assertEqual(result["read_ok"], 2400)
        self.assertEqual(result["new_reservations_tps"], 10)
        self.assertEqual(result["after_window"], 6)
        self.assertLess(result["completed_rps"], result["success_rps"])
        self.assertEqual(result["cache_hit_pct"], 100)

    def test_error_threshold_and_rate_limit(self):
        rows = clean()
        for i in range(29):
            rows[i].update(status=503, ok=False, error="http")
        self.assertTrue(summarize(rows, PROFILES["peak"])["limits"]["server_error"])
        rows[29].update(status=0, ok=False, error="timeout")
        rows[30].update(status=429, ok=False, error="http")
        stats = summarize(rows, PROFILES["peak"])
        self.assertEqual(stats["server_error_pct"], 1)
        self.assertFalse(stats["limits"]["server_error"])
        self.assertFalse(stats["limits"]["success"])
        self.assertEqual(stats["status"]["429"], 1)

    def test_incomplete_not_passed(self):
        self.assertIsNone(summarize(clean()[:-1], PROFILES["peak"])["limits"])
        rows = clean()
        rows[-1]["start_ms"] = 60005
        self.assertFalse(summarize(rows, PROFILES["peak"])["valid_schedule"])


if __name__ == "__main__":
    unittest.main()
