"""Replay S2 evidence offline with Python 3.12. No credentials or third-party packages."""
import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import median

from experiment_schedule import PROFILES, schedule
from measurement_stats import p95, summarize


ROOT = Path(__file__).resolve().parents[1] / "evidence" / "s2"


def read_json(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def read_samples(name):
    with (ROOT / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            for key in ("offset_ms", "student", "status", "response_bytes"):
                row[key] = int(row[key])
            for key in ("start_ms", "end_ms", "duration_ms", "connect_ms"):
                row[key] = float(row[key])
            row["ok"] = row["ok"] == "True"
            yield row


def cost(rates, tasks, requests, log_bytes):
    """Illustrative 60-second allocation in USD, excluding discounts and credits."""
    task_hour = rates["fargate_vcpu"] * 0.5 + rates["fargate_gb"]
    common_hour = (rates["db_hour"] + rates["db_gp3_gb_month"] * 20 / 730
                   + rates["alb_hour"] + 8 * rates["endpoint_az_hour"]
                   + 3 * rates["secret_month"] / 730)
    compute = tasks * task_hour / 60
    traffic = requests * rates["http_request"] + log_bytes / (1024 ** 3) * rates["log_gb"]
    return compute, traffic, common_hour / 60


def replay(name, record, app, cloud, rates):
    rows = list(read_samples(name))
    profile = PROFILES["normal" if name.startswith("N") else "peak"]
    expected = 3 if name.startswith("B") else 2
    for row, slot in zip(rows, schedule(profile), strict=True):
        assert (row["offset_ms"], row["student"], row["operation"]) == slot, name
        assert abs(row["end_ms"] - row["start_ms"] - row["duration_ms"]) < 0.0011
        assert 0 <= row["connect_ms"] <= row["duration_ms"] + 0.001
        assert row["ok"] == (row["status"] == (201 if slot.operation == "reserve" else 200))
    stats = summarize(rows, profile)
    for key, value in stats.items():
        assert value == record[key], (name, key, value, record[key])
    assert record["valid_schedule"] and not record["stopped"] and record["target"] == "sydney"
    assert record["preconnected"] == (12 if name.startswith("C") else 0)
    assert record["last_seat"] == dict(attempts=[201, 409], retry=200, confirmed=1, remaining=0)
    assert record["audit"] == dict(confirmed=stats["reserve_ok"], lost=0, duplicate=0,
                                   unacknowledged=0, remaining=1000 - stats["reserve_ok"], consistent=True)
    assert len(stats["requests_by_instance"]) == expected
    assert "unknown" not in stats["requests_by_instance"]
    assert app["GET"]["requests"] == sum(r["operation"] != "reserve" for r in rows)
    assert app["POST"]["requests"] == sum(r["operation"] == "reserve" for r in rows)
    start = datetime.fromisoformat(record["start_utc"]).timestamp()
    # Minute buckets touching the measured window can include setup and audit traffic.
    points = [r for r in cloud if abs(datetime.fromisoformat(r["minute_utc"]).timestamp() - start) < 60]
    assert points and all(p["healthy_min"] for p in points)
    reads = [r for r in rows if r["operation"] != "reserve" and r["ok"]]
    early = [r for r in reads if r["start_ms"] < 1000]
    later = [r for r in reads if r["start_ms"] >= 1000]
    slow = [r for r in reads if r["duration_ms"] > 500]
    connected = [r["connect_ms"] for r in rows if r["connect_ms"]]
    log_bytes = sum(v["log_chars"] for v in app.values())  # ASCII application log messages
    task, traffic, fixed = cost(rates, expected, stats["sent"], log_bytes)
    return {
        "run": name, "tasks": expected, "sent": stats["sent"], "completed": stats["completed_in_window"],
        "success_rps": stats["success_rps"], "tps": stats["new_reservations_tps"],
        "get_ms": stats["read_p95_ms"], "post_ms": stats["reserve_p95_ms"],
        "first_get_ms": p95(r["duration_ms"] for r in early),
        "later_get_ms": p95(r["duration_ms"] for r in later),
        "first_count": len(early), "slow_reads": len(slow),
        "slow_first": sum(r["start_ms"] < 1000 for r in slow),
        "slow_new_connection": sum(r["connect_ms"] > 0 for r in slow),
        "new_connections": len(connected), "connect_p95_ms": p95(connected),
        "prepare_ms": record["preparation_ms"], "hit_pct": stats["cache_hit_pct"],
        "healthy_min": min(float(p["healthy_min"]) for p in points),
        "ecs_cpu_pct": round(max(float(p["ecs_cpu"]) for p in points), 3),
        "db_cpu_pct": round(max(float(p["db_cpu"]) for p in points), 3),
        "response_bytes": sum(r["response_bytes"] for r in rows),
        "app_log_bytes": log_bytes, "task_seconds": expected * 60,
        "compute_usd": round(task, 9), "traffic_usd": round(traffic, 9),
        "common_usd": round(fixed, 9), "total_usd": round(task + traffic + fixed, 9),
        "usd_per_1000_bookings": round((task + traffic + fixed) * 1000 / stats["reserve_ok"], 7),
    }


def calculate():
    runs = read_json("runs.json")
    assert sorted(runs) == ["A1", "A2", "A3", "B1", "B2", "B3", "C1", "C2", "C3", "N1"]
    app = read_json("server.json")
    rates = {k: v["usd"] for k, v in read_json("rates.json").items()}
    with (ROOT / "cloudwatch.csv").open(encoding="utf-8", newline="") as stream:
        metrics = list(csv.DictReader(stream))
    return [replay(k, v, app[k], metrics, rates) for k, v in runs.items()]


if __name__ == "__main__":
    groups = defaultdict(list)
    with (ROOT / "comparison.csv").open(encoding="utf-8", newline="") as stream:
        for row, saved in zip(calculate(), csv.DictReader(stream), strict=True):
            assert {k: "" if v is None else str(v) for k, v in row.items()} == saved, row["run"]
            groups[row["run"][0]].append(row)
    for key in "NABC":
        print(key, "medians", {k: median(r[k] for r in groups[key]) for k in
                              ("get_ms", "post_ms", "first_get_ms", "later_get_ms", "usd_per_1000_bookings")})
