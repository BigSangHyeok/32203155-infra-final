"""Recompute point-in-time recovery results offline using UTC and a contiguous prefix."""
import json
from datetime import datetime
from pathlib import Path

from recovery_probe import require

ROOT = Path(__file__).resolve().parents[1] / "evidence" / "recovery"
CHECKS = [
    ("ready", 200), ("login_001", 200), ("old_history", 200), ("login_new", 200),
    ("empty_history", 200), ("new_reservation", 201), ("retry", 200), ("one_only", 200), ("seats", 200),
]


def when(value):
    t = datetime.fromisoformat(value)
    require(t.utcoffset() is not None and t.utcoffset().total_seconds() == 0, "UTC required")
    return t


def calculate(rows, incident, source, probe):
    d = when(incident["declared_utc"])
    point = when(incident["restore_utc"])
    require(incident["clock_samples"][-1] == {"observed_utc": incident["declared_utc"],
                                             "latest_utc": incident["restore_utc"]}, "frozen point")
    require(1 <= len(rows) == incident["confirmed"] == source["histories"] <= 120, "source count")
    require(source["remaining"] == 1000-len(rows), "source balance")
    previous = None
    for i, row in enumerate(rows, 1):
        sent, ack = when(row["sent_utc"]), when(row["confirmed_utc"])
        require(row["seq"] == i and row["status"] == 201 and sent <= ack <= d, "ledger")
        if previous:
            require(previous < sent and 9 <= (sent - last_sent).total_seconds() <= 11, "cadence")
        previous, last_sent = ack, sent
    require(when(rows[0]["confirmed_utc"]) <= point <= d <= when(source["checked_utc"]), "point window")
    restored = probe["restored"]
    n = len(restored)
    require(0 < n <= len(rows) and restored == list(range(1, n+1)), "missing base or gap")
    require(probe["before_remaining"] == 1000-n and probe["after_remaining"] == 999-n, "copy balance")
    checks = probe["checks"]
    require([(v["check"], v["status"]) for v in checks] == CHECKS, "functional recovery")
    r = when(probe["recovered_utc"])
    times = [d, when(source["checked_utc"]), when(probe["started_utc"]), when(checks[0]["utc"]),
             when(probe["read_utc"]), *(when(v["utc"]) for v in checks[1:]), r]
    require(times == sorted(times), "recovery timeline")
    c = when(rows[n-1]["confirmed_utc"])
    rpo, rto = (d-c).total_seconds(), (r-d).total_seconds()
    return dict(declared_utc=incident["declared_utc"], restore_utc=incident["restore_utc"],
                last_contiguous_utc=rows[n-1]["confirmed_utc"], recovered_utc=probe["recovered_utc"],
                source=len(rows), restored=n, missing=len(rows)-n, gaps=0,
                backup_lag_seconds=round((d-point).total_seconds(), 3),
                rpo_seconds=round(rpo, 3), rto_seconds=round(rto, 3),
                rpo_met=rpo <= 600, rto_met=rto <= 3600)


def replay(folder):
    def read(name):
        return json.loads((folder/name).read_text(encoding="utf-8"))

    rows = [json.loads(line) for line in (folder/"ledger.jsonl").read_text(encoding="utf-8").splitlines()]
    return calculate(rows, read("incident.json"), read("source.json"), read("probe.json"))


if __name__ == "__main__":
    result = replay(ROOT)
    require(result == json.loads((ROOT/"summary.json").read_text(encoding="utf-8")), "summary mismatch")
    print(json.dumps(result, indent=2))
