"""Verify the four S1 trials offline using only anonymised evidence."""
import csv
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median

from experiment_schedule import PROFILES, schedule
from s1_stats import analyse

ROOT = Path(__file__).resolve().parents[1] / "evidence" / "s1"


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def records(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def replay(folder, size):
    rows = records(folder / "samples.csv")
    polls = records(folder / "targets.csv")
    control = read(folder / "control.json")
    event = control["injection"]
    tasks = set("ABC"[:size])
    surviving = tasks - {"A"}
    assert set(event["original"]) == tasks and len(set(event["original"].values())) == 2
    assert set(event["shared_before"]) == tasks
    assert set(event["shared_after"]) == surviving | {"R"}
    assert event["accepted"] and 60000 <= event["requested_ms"] < 62000
    assert event["requested_ms"] <= event["accepted_ms"]
    assert len(control["counts"]) == 180
    for r, slot in zip(rows, schedule(PROFILES["failover"]), strict=True):
        for key in ("offset_ms", "student", "status", "response_bytes"):
            r[key] = int(r[key])
        for key in ("start_ms", "end_ms", "duration_ms", "connect_ms"):
            r[key] = float(r[key])
        assert "request_id" not in r and r["ok"] in ("True", "False")
        r["ok"] = r["ok"] == "True"
        assert (r["offset_ms"], r["student"], r["operation"]) == slot
        assert r["instance"] in tasks | {"R", "unknown"}
        assert 0 <= r["start_ms"] < 180000 and r["duration_ms"] >= 0
        assert abs(r["end_ms"] - r["start_ms"] - r["duration_ms"]) < 0.0011
        expected = 201 if r["operation"] == "reserve" else 200
        assert r["ok"] == (r["status"] == expected and not r["error"])
        if r["ok"]:
            assert r["instance"] != "unknown"
    assert any(r["instance"] == "A" and r["operation"] == "reserve" and r["ok"]
               and r["end_ms"] < event["requested_ms"] for r in rows)
    for poll in polls:
        poll["ms"] = float(poll["ms"])
        assert set(poll) == tasks | {"ms", "R"}
    assert all(x["ms"] < y["ms"] for x, y in zip(polls, polls[1:]))
    ecs = control["ecs"]
    assert {s["task"] for s in ecs if s["state"] == "STOPPED"} == {"A"}
    assert {s["task"] for s in ecs if s["state"] == "RUNNING"} == tasks | {"R"}
    summary = analyse(rows, polls, event, control["counts"], control["remaining"])
    assert summary == read(folder / "summary.json"), folder.name
    assert summary["min_healthy"] >= size - 1
    assert summary["audit"]["consistent"]
    return rows, control, summary


def compare_logs(folder, rows, control, summary):
    log = read(folder / "application.json")
    assert log["status"] == "Complete"
    app = Counter()
    for item in log["rows"]:
        app[item["method"], int(item["status"])] += int(item["requests"])
    client = Counter(("POST" if r["operation"] == "reserve" else "GET", r["status"]) for r in rows)
    # A 502 without an application header must have independent load-balancer evidence.
    upstream = [r for r in rows if r["instance"] == "unknown"]
    if upstream:
        assert all(r["status"] == 502 and not r["ok"] and r["operation"] == "detail" for r in upstream)
        errors = read(folder / "gateway.json")
        epoch = datetime.fromisoformat(control["start_utc"])
        minutes = Counter((epoch + timedelta(milliseconds=r["end_ms"])).replace(second=0, microsecond=0)
                          for r in upstream)
        for field in ("lb_502", "alb_5xx", "gateway_5xx"):
            assert errors[field]["status"] == "Complete"
            observed = {datetime.fromisoformat(t): n for t, n in errors[field]["points"] if n}
            assert minutes == observed, (field, minutes, observed)
        assert client["GET", 502] == len(upstream)
        del client["GET", 502]
    assert app == client, (folder.name, app, client)
    cpu = read(folder / "cpu.json")
    assert cpu["status"] == "Complete"
    start = datetime.fromisoformat(control["start_utc"]).timestamp() * 1000
    samples, reduced = [], []
    for item in cpu["events"]:
        offset = float(item["event_ms"]) - start
        if item["alias"] in ("B", "C") and 0 <= offset < 180000:
            value = 100 * float(item["CpuUtilized"]) / float(item["CpuReserved"])
            samples.append(value)
            if summary["t0_ms"] <= offset < summary["replacement_ms"]:
                reduced.append(value)
    assert samples, folder.name
    return samples, reduced


def continuity(rows, summary):
    """Check the traffic between the stop request and the observed ALB exit."""
    request = summary["request_ms"]
    remaining = [r for r in rows if r["start_ms"] >= request and r["ok"] and r["instance"] in ("B", "C")]
    first_pair = max(min(r["end_ms"] for r in remaining if (r["operation"] == "reserve") == write)
                     for write in (False, True))
    bookings = sorted(r["end_ms"] for r in rows if r["operation"] == "reserve" and r["ok"])
    return {
        "request_to_first_pair_ms": round(first_pair - request, 3),
        "max_booking_gap_ms": round(max(b - a for a, b in zip(bookings, bookings[1:])), 3),
        "request_to_exit_ms": round(summary["t0_ms"] - request, 3),
        "reduced_capacity_ms": round(summary["replacement_ms"] - summary["t0_ms"], 3)
    }


def main():
    for size in (2, 3):
        assert read(ROOT / f"web{size}-last-seat.json") == {
            "attempts": [201, 409], "retry": 200, "confirmed": 1, "remaining": 0}
        times, replacements, samples = [], [], []
        for n in (1, 2):
            folder = ROOT / f"web{size}-{n}"
            rows, control, summary = replay(folder, size)
            values, reduced = compare_logs(folder, rows, control, summary)
            if "--detail" in sys.argv:
                print(folder.name, continuity(rows, summary), "reduced interval CPU values", reduced)
            samples.extend(values)
            times.append(summary["recovery_ms"])
            replacements.append(summary["request_to_replacement_ms"])
            print(folder.name, "success", summary["all"]["success"], "lost", summary["audit"]["lost_pre"],
                  "recovery_ms", times[-1], "new_healthy_ms", replacements[-1],
                  "CPU samples before replacement", len(reduced), "SLO", summary["passed"])
        print(size, "tasks | median recovery and replacement (ms)", round(median(times), 3), round(median(replacements), 3),
              "| surviving task mean CPU (%)", round(mean(samples), 3), "n", len(samples))


if __name__ == "__main__":
    main()
