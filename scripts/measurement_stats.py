"""Aggregate anonymous samples. Time units are milliseconds unless explicitly named."""

from collections import Counter
from math import ceil


def p95(samples):
    values = sorted(samples)
    return values[ceil(len(values) * 0.95) - 1] if values else None


def summarize(rows, profile):
    seconds = profile.seconds
    planned = profile.students_per_second * 5 * seconds
    good = [r for r in rows if r["ok"]]
    read = [r for r in good if r["operation"] != "reserve"]
    booked = [r for r in good if r["operation"] == "reserve"]
    read95 = p95(r["duration_ms"] for r in read)
    post95 = p95(r["duration_ms"] for r in booked)
    sent_in_window = sum(r["start_ms"] < seconds * 1000 for r in rows)
    finished = sum(r["end_ms"] <= seconds * 1000 for r in rows)
    hits = Counter(r["cache"] for r in read)
    known = hits["HIT"] + hits["MISS"]
    errors = sum(r["status"] >= 500 or r["error"] == "timeout" for r in rows)
    complete = len(rows) == planned == sent_in_window
    counts = Counter(int(r["start_ms"] // 1000) for r in rows)
    completions = Counter(int(r["end_ms"] // 1000) for r in good)
    return {
        "seconds": seconds, "planned": planned, "sent": len(rows),
        "sent_in_window": sent_in_window, "completed_in_window": finished,
        "after_window": len(rows) - finished, "valid_schedule": complete,
        "sent_rps": round(sent_in_window / seconds, 3),
        "completed_rps": round(finished / seconds, 3),
        "success_rps": round(len(good) / seconds, 3),
        "max_sent_per_second": max(counts.values(), default=0),
        "max_success_per_second": max(completions.values(), default=0),
        "dispatch_lag_p95_ms": p95(round(r["start_ms"] - r["offset_ms"], 3) for r in rows),
        "read_ok": len(read), "reserve_ok": len(booked),
        "new_reservations_tps": round(len(booked) / seconds, 3),
        "read_p95_ms": read95, "reserve_p95_ms": post95,
        "server_errors_and_timeouts": errors,
        "server_error_pct": round(100 * errors / len(rows), 4) if rows else None,
        "success_pct": round(100 * len(good) / len(rows), 4) if rows else None,
        "status": dict(Counter(str(r["status"] or r["error"]) for r in rows)),
        "cache_hit": hits["HIT"], "cache_miss": hits["MISS"],
        "cache_hit_pct": round(100 * hits["HIT"] / known, 3) if known else None,
        "requests_by_instance": dict(Counter(r["instance"] for r in rows)),
        "limits": {
            "target_rate": complete and len(good) == planned,
            "read_p95": read95 is not None and read95 <= 500,
            "reserve_p95": post95 is not None and post95 <= 1000,
            "server_error": bool(rows) and 100 * errors < len(rows),
            "success": bool(rows) and 100 * len(good) >= 99 * len(rows),
        } if complete else None,
    }
