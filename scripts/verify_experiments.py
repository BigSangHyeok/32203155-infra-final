"""Reconcile published trial records and generate the offline SLI table. No live traffic."""
import argparse
import csv
import io
import json
from collections import Counter
from pathlib import Path
from statistics import median

import recovery_report
import s1_report
import s2_report
from experiment_schedule import PROFILES, schedule
from measurement_stats import summarize

ROOT = Path(__file__).resolve().parents[1] / "evidence"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def require(condition, label):
    if not condition:
        raise ValueError(label)


def metrics(path, profile, rows):
    """Use the original arrival window for throughput, and a per-request 5 s deadline."""
    actual = Counter((r["offset_ms"], r["student"], r["operation"]) for r in rows)
    require(actual == Counter(schedule(profile)), f"{path}: unexpected request schedule")
    for row in rows:
        # All three timestamp fields are independently rounded to 0.001 ms.
        elapsed = row["end_ms"] - row["start_ms"]
        require(0 <= row["start_ms"] <= row["end_ms"] and abs(elapsed - row["duration_ms"]) <= 0.0015,
                f"{path}: inconsistent duration at {row['offset_ms']} ms")
        code = 201 if row["operation"] == "reserve" else 200
        valid = row["status"] == code and not row["error"] and row["duration_ms"] <= 5000
        require(valid == row["ok"], f"{path.name}: invalid success flag")
    result = summarize(rows, profile)
    require(result["valid_schedule"], f"{path.name}: incomplete window")
    end = profile.seconds * 1000
    fields = ("seconds", "sent", "completed_in_window", "after_window", "max_sent_per_second",
              "max_success_per_second", "completed_rps", "success_rps", "new_reservations_tps",
              "read_ok", "reserve_ok", "read_p95_ms", "reserve_p95_ms", "server_errors_and_timeouts",
              "server_error_pct", "success_pct")
    record = {"source": path.relative_to(ROOT).as_posix(), **{k: result[k] for k in fields}}
    record.update(ok_within_5s=result["read_ok"] + result["reserve_ok"],
                  last_late_ms=round(max(0, max(r["end_ms"] for r in rows) - end), 3),
                  reserve_in_window=sum(r["operation"] == "reserve" and r["ok"] and r["end_ms"] <= end
                                        for r in rows))
    return record, result


def performance():
    base = ROOT / "measurements"
    app = read(base / "server-times.json")
    runs = read(base / "aws-summary.json")
    require(Counter(r["profile"].split("-")[1] for r in runs) == {"normal": 3, "spread": 1, "peak": 3},
            "Expected seven baseline trials")
    for run in runs:
        name = run["profile"]
        path = base / f"{name}.csv"
        with path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            for field in ("offset_ms", "student", "status"):
                row[field] = int(row[field])
            for field in ("start_ms", "end_ms", "duration_ms"):
                row[field] = float(row[field])
            row["ok"] = row["ok"] == "True"
        profile = name.split("-")[1]
        record, stats = metrics(path, PROFILES[profile], rows)
        require(all(run[k] == value for k, value in stats.items()), name)
        require((app[name]["GET"]["requests"], app[name]["POST"]["requests"]) ==
                (stats["read_ok"], stats["reserve_ok"]), f"{name}: application counts")
        require(run["audit"]["consistent"] and run["audit"]["confirmed"] == stats["reserve_ok"], name)
        yield record, stats, profile == "peak"
    # S2 replay also reconciles server logs, the post-run audit, CPU and the cost comparison.
    s2 = ROOT / "s2"
    comparison = s2_report.calculate()
    with (s2 / "comparison.csv").open(encoding="utf-8", newline="") as stream:
        for row, saved in zip(comparison, csv.DictReader(stream), strict=True):
            require({k: "" if v is None else str(v) for k, v in row.items()} == saved, row["run"])
            name = row["run"]
            peak = not name.startswith("N")
            record, stats = metrics(s2 / f"{name}.csv", PROFILES["peak" if peak else "normal"],
                                    list(s2_report.read_samples(name)))
            yield record, stats, peak
    for group in "ABC":
        trials = [r for r in comparison if r["run"].startswith(group)]
        print("S2", group, "median first-second read / full read / reserve p95 (ms)",
              *(median(r[key] for r in trials) for key in ("first_get_ms", "get_ms", "post_ms")))


def replay():
    output = []
    for record, stats, peak in performance():
        limits = stats["limits"]
        if peak:
            require(all(limits.values()) and stats["new_reservations_tps"] == 10, record["source"])
        output.append(dict(record, assessment="peak_pass" if peak else "reference",
                           t1_from_exit_ms="", t1_from_stop_ms="", pre_exit_confirmed="", lost_pre=""))
    peaks = [r for r in output if r["assessment"] == "peak_pass"]
    require(len(output) == 17 and len(peaks) == 12, "peak count")
    print("Peak trials", len(peaks), "finished in window", sum(r["completed_in_window"] for r in peaks),
          "later", sum(r["after_window"] for r in peaks), "max overrun (ms)", max(r["last_late_ms"] for r in peaks))
    print("Worst trial p95 read / reserve (ms)", max(r["read_p95_ms"] for r in peaks),
          max(r["reserve_p95_ms"] for r in peaks))
    for group in ("measurements", "s2"):
        subset = [r for r in output if r["source"].startswith(group + "/")]
        print(group, "runs", len(subset), "sent", sum(r["sent"] for r in subset),
              "confirmed", sum(r["reserve_ok"] for r in subset))

    for size in (2, 3):
        for n in (1, 2):
            folder = ROOT / "s1" / f"web{size}-{n}"
            rows, control, data = s1_report.replay(folder, size)
            s1_report.compare_logs(folder, rows, control, data)
            record, _ = metrics(folder / "samples.csv", PROFILES["failover"], rows)
            require(data["passed"] and data["audit"]["confirmed"] == record["reserve_ok"], folder.name)
            output.append(dict(record, assessment="failover_pass", t1_from_exit_ms=data["recovery_ms"],
                               t1_from_stop_ms=data["request_to_success_ms"],
                               pre_exit_confirmed=data["audit"]["before_exit"], lost_pre=data["audit"]["lost_pre"]))
    failures = [r for r in output if r["sent"] != r["ok_within_5s"]]
    require(len(failures) == 1 and failures[0]["source"] == "s1/web3-2/samples.csv"
            and failures[0]["server_errors_and_timeouts"] == 1, "S1 exception changed")
    recovery = recovery_report.verify_evidence(ROOT / "recovery")
    with (ROOT / "recovery/reconciliation.csv").open(encoding="utf-8", newline="") as stream:
        require(all(r["found_on_copy"] == r["at_or_before_point"] for r in csv.DictReader(stream)),
                "Restored sequence differs from the frozen point in this drill")
    require(recovery["rpo_met"] and recovery["rto_met"], "recovery goals")
    fault = output[-4:]
    print("S1 pre-exit bookings", sum(r["pre_exit_confirmed"] for r in fault),
          "lost", sum(r["lost_pre"] for r in fault))
    for start in ("exit", "stop"):
        count = sum(r[f"t1_from_{start}_ms"] <= 30000 for r in fault)
        print(f"T1 within 30 s from {start}: {count}/{len(fault)}")
    print("Recovery (separate ledger)", recovery["restored"], "of", recovery["source"],
          "RPO (s)", recovery["rpo_seconds"], "RTO (s)", recovery["rto_seconds"])
    print("Timed runs", len(output), "successful / sent", sum(r["ok_within_5s"] for r in output), "/",
          sum(r["sent"] for r in output), "confirmed", sum(r["reserve_ok"] for r in output))
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="refresh the per-run CSV after review")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run without -O to keep replay assertions enabled.")
    records = replay()
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=records[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    path = ROOT / "sli.csv"
    if args.write:
        path.write_text(buffer.getvalue(), encoding="utf-8", newline="")
    require(path.read_text(encoding="utf-8") == buffer.getvalue(), "evidence/sli.csv differs from the raw records")
    print("PASS all trial rows match evidence/sli.csv")
