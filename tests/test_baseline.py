"""Recompute the published Sydney baseline offline. No AWS access or credentials."""
import csv
import json
import sys
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evidence" / "measurements"
sys.path.insert(0, str(ROOT / "scripts"))
from experiment_schedule import PROFILES, schedule
from measurement_stats import p95, summarize


def samples(name):
    with (DATA / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            for field in ("offset_ms", "student", "status"):
                row[field] = int(row[field])
            for field in ("start_ms", "end_ms", "duration_ms"):
                row[field] = float(row[field])
            row["ok"] = row["ok"] == "True"
            yield row


class PublishedBaseline(unittest.TestCase):
    def test_replay(self):
        runs = json.loads((DATA / "aws-summary.json").read_text(encoding="utf-8"))
        logs = json.loads((DATA / "server-times.json").read_text(encoding="utf-8"))
        self.assertEqual(Counter(r["profile"].split("-")[1] for r in runs),
                         {"normal": 3, "spread": 1, "peak": 3})
        self.assertCountEqual(logs, [r["profile"] for r in runs])
        for run in runs:
            name = run["profile"]
            with self.subTest(run=name):
                profile = PROFILES[name.split("-")[1]]
                rows = list(samples(name))
                for row, slot in zip(rows, schedule(profile), strict=True):
                    self.assertEqual((row["offset_ms"], row["student"], row["operation"]), slot)
                    self.assertEqual(row["status"], 201 if slot.operation == "reserve" else 200)
                    self.assertTrue(row["ok"])
                    # All three times are rounded independently to 0.001 ms.
                    self.assertAlmostEqual(row["end_ms"] - row["start_ms"], row["duration_ms"],
                                           delta=0.0011)
                result = summarize(rows, profile)
                for key, value in result.items():
                    self.assertEqual(value, run[key], key)
                self.assertEqual(logs[name]["GET"]["requests"], result["read_ok"])
                self.assertEqual(logs[name]["POST"]["requests"], result["reserve_ok"])
                self.assertEqual(run["last_seat"], dict(attempts=[201, 409], retry=200,
                                                       confirmed=1, remaining=0))
                booked = result["reserve_ok"]
                self.assertEqual(run["audit"], dict(confirmed=booked, remaining=1000 - booked,
                                                   lost=0, duplicate=0, unacknowledged=0,
                                                   consistent=True))
                if name.endswith("-peak"):
                    reads = [r for r in rows if r["operation"] != "reserve"]
                    first = [r["duration_ms"] for r in reads if r["start_ms"] < 1000]
                    later = [r["duration_ms"] for r in reads if r["start_ms"] >= 1000]
                    print(f"{name} read p95 (ms) first second {p95(first)}, later {p95(later)}, "
                          f"over 500 ms {sum(v > 500 for v in first)}/{sum(v > 500 for v in first + later)} "
                          "(first / total)")


if __name__ == "__main__":
    unittest.main()
