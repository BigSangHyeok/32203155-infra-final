"""No cloud calls. Synthetic UTC timestamps exercise recovery measurements."""
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from recovery_report import calculate, CHECKS


def sample(count=4, rto=120):
    base = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def stamp(seconds):
        return (base + timedelta(seconds=seconds)).isoformat()

    rows = [dict(seq=i+1, sent_utc=stamp(i*10), confirmed_utc=stamp(i*10+1), status=201)
            for i in range(count)]
    d = count*10+1
    incident = dict(confirmed=count, declared_utc=stamp(d), restore_utc=stamp(15),
                    clock_samples=[dict(observed_utc=stamp(d), latest_utc=stamp(15))])
    src = dict(checked_utc=stamp(d+2), histories=count, remaining=1000-count)
    probe = dict(restored=[1, 2], before_remaining=998, after_remaining=997,
                 started_utc=stamp(d+10), read_utc=stamp(d+12), recovered_utc=stamp(d+rto),
                 checks=[dict(check=label, status=code, utc=stamp(d+11+i)) for i, (label, code) in enumerate(CHECKS)])
    return rows, incident, src, probe


class Recovery(unittest.TestCase):
    def test_measured_not_estimated(self):
        r = calculate(*sample())
        self.assertEqual((r["rpo_seconds"], r["backup_lag_seconds"], r["missing"]), (30, 26, 2))
        self.assertEqual(r["rto_seconds"], 120)

    def test_inclusive_limits(self):
        exact = calculate(*sample(count=61, rto=3600))
        self.assertTrue(exact["rpo_met"] and exact["rto_met"])
        late = calculate(*sample(count=62, rto=3601))
        self.assertFalse(late["rpo_met"] or late["rto_met"])

    def test_incomplete_or_duplicate_records(self):
        for seq in [[], [1, 3], [1, 1], [2, 3], [1, 2, 3, 4, 5]]:
            args = sample()
            args[3]["restored"] = seq
            with self.assertRaises(RuntimeError):
                calculate(*args)

    def test_wrong_retry_and_double_decrement(self):
        args = sample()
        args[3]["checks"][6]["status"] = 201
        with self.assertRaises(RuntimeError):
            calculate(*args)
        args = sample()
        args[3]["after_remaining"] -= 1
        with self.assertRaises(RuntimeError):
            calculate(*args)

    def test_newer_point_and_missing_source(self):
        args = sample()
        args[1]["restore_utc"] = args[1]["declared_utc"]
        with self.assertRaises(RuntimeError):
            calculate(*args)
        args = sample()
        args[0].pop()
        with self.assertRaises(RuntimeError):
            calculate(*args)


if __name__ == "__main__":
    unittest.main()
