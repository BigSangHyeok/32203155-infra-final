"""S1 timeline tests use synthetic rows only. Never issue a cloud operation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from experiment_schedule import PROFILES, schedule
from s1_stats import analyse, first_recovery


def fixture():
    rows = [dict(offset_ms=r.offset_ms, start_ms=r.offset_ms, end_ms=r.offset_ms+150,
                 operation=r.operation, student=r.student, ok=True, duration_ms=150, error="",
                 status=201 if r.operation == "reserve" else 200,
                 instance="A" if r.offset_ms < 62000 else "B")
            for r in schedule(PROFILES["failover"])]
    polls = [dict(ms=i*1000+300, A="healthy" if i < 62 else "draining",
                  B="healthy", R="absent" if i < 115 else "healthy") for i in range(180)]
    injection = dict(requested_ms=60000, accepted_ms=60200, original={"A": "a", "B": "c"}, accepted=True)
    return rows, polls, injection


class Timeline(unittest.TestCase):
    def test_three_consecutive_and_two_clocks(self):
        result = analyse(*fixture(), [1]*180, 820)
        self.assertEqual(result["t0_ms"], 62300)
        self.assertEqual(result["t1_ms"], 62950)
        self.assertEqual(result["recovery_ms"], 650)
        self.assertEqual(result["request_to_success_ms"], 2950)
        self.assertEqual(result["request_to_replacement_ms"], 55300)
        self.assertEqual(result["audit"]["before_exit"], 62)
        self.assertTrue(result["passed"])

    def test_pending_and_replacement_cannot_prove_recovery(self):
        rows, _, _ = fixture()
        for r in rows:
            if r["operation"] == "reserve" and r["start_ms"] >= 63000:
                r["instance"] = "R"
        self.assertIsNone(first_recovery(rows, 62900, {"B"}))
        self.assertIsNone(first_recovery(rows, 61500, {"B"}))

    def test_second_survivor_and_interrupted_streak(self):
        rows, _, _ = fixture()
        for r in rows:
            if r["operation"] == "reserve":
                r["instance"] = "C"
                if r["offset_ms"] == 64800:
                    r.update(status=503, ok=False)
        self.assertEqual(first_recovery(rows, 62000, {"B", "C"}), 65950)

    def test_invalid_stop_and_lost_booking(self):
        rows, polls, injection = fixture()
        counts = [1]*180
        counts[5] = 0
        counts[6] = 2
        result = analyse(rows, polls, injection, counts, 820)
        self.assertFalse(result["passed"])
        self.assertEqual(result["audit"]["lost_pre"], 1)
        self.assertEqual(result["audit"]["duplicate"], 1)
        with self.assertRaises(ValueError):
            analyse(rows, polls[:62], injection, counts, 820)
        injection["accepted"] = False
        with self.assertRaises(ValueError):
            analyse(rows, polls, injection, counts, 820)

    def test_thirty_second_boundary(self):
        rows, polls, injection = fixture()
        polls[62]["ms"] = 62950
        for r in rows:
            if r["start_ms"] < 92000:
                r["instance"] = "A"
        self.assertTrue(analyse(rows, polls, injection, [1]*180, 820)["passed"])
        polls[62]["ms"] -= 1
        self.assertFalse(analyse(rows, polls, injection, [1]*180, 820)["passed"])


if __name__ == "__main__":
    unittest.main()
