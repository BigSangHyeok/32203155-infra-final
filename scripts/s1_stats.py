"""S1 metrics from anonymised responses, target health polls and reservation counts."""
from collections import Counter, defaultdict
from statistics import median

from measurement_stats import p95


def first_recovery(rows, t0, surviving):
    """Use the original 1 s dispatch bins. New tasks cannot prove survival."""
    groups = defaultdict(list)
    for r in rows:
        if r["start_ms"] >= t0 and r["instance"] in surviving:
            groups[r["offset_ms"] // 1000].append(r)
    valid = {}
    for second, calls in groups.items():
        read = [r["end_ms"] for r in calls if r["operation"] != "reserve" and r["status"] == 200]
        write = [r["end_ms"] for r in calls if r["operation"] == "reserve" and r["status"] == 201]
        if read and write and all(r["ok"] for r in calls):
            valid[second] = max(min(read), min(write))
    return next((valid[s] for s in sorted(valid) if s+1 in valid and s+2 in valid), None)


def segment(rows):
    reads = [r for r in rows if r["ok"] and r["operation"] != "reserve"]
    writes = [r for r in rows if r["ok"] and r["operation"] == "reserve"]
    return dict(sent=len(rows), success=len(reads) + len(writes), confirmed=len(writes),
                get_p95_ms=p95(r["duration_ms"] for r in reads),
                post_p95_ms=p95(r["duration_ms"] for r in writes),
                errors_5xx_timeout=sum(r["status"] >= 500 or r["error"] == "timeout" for r in rows),
                instances=dict(Counter(r["instance"] for r in rows)))


def analyse(rows, polls, injection, counts, remaining):
    """Times are in ms from the first dispatch. T0 is a poll receipt, not an AWS event."""
    sent = injection["requested_ms"]
    original = set(injection["original"])
    survivors = original - {"A"}
    before = [p for p in polls if p["ms"] <= sent and p.get("A") == "healthy"]
    left = next((p for p in polls if p["ms"] >= sent and p.get("A") != "healthy"), None)
    if not left or not before or not survivors or not injection["accepted"]:
        raise ValueError("No verified transition from healthy to out of service")
    t0 = left["ms"]
    last_good = max(p["ms"] for p in polls if p["ms"] < t0 and p.get("A") == "healthy")
    t1 = first_recovery(rows, t0, survivors)
    replacement = next((p["ms"] for p in polls if p["ms"] > sent and p.get("R") == "healthy"
                        and all(p.get(s) == "healthy" for s in survivors)), None)
    if replacement is None:
        raise ValueError("Replacement never observed as healthy")
    booked = [r for r in rows if r["ok"] and r["operation"] == "reserve"]
    confirmed = {r["student"] for r in booked}
    recorded = {i for i, n in enumerate(counts, 1) if n}
    prior = {r["student"] for r in booked if r["end_ms"] < t0}
    issued = {r["student"] for r in booked if r["end_ms"] < sent}
    audit = dict(before_request=len(issued), before_exit=len(prior), lost_pre=len(prior - recorded),
                 lost=len(confirmed-recorded), unacknowledged=len(recorded-confirmed),
                 duplicate=sum(max(0, n-1) for n in counts), confirmed=len(recorded),
                 remaining=remaining, consistent=confirmed == recorded and
                 len(recorded) == sum(counts) == 1000 - remaining)
    active = [p for p in polls if sent <= p["ms"] <= replacement]
    latency = round(t1-t0, 3) if t1 is not None else None
    if len(counts) != 180 or len(rows) != 900 or not prior or not active:
        raise ValueError("Incomplete test window or missing reservation ledger")
    return dict(request_ms=sent, accepted_ms=injection["accepted_ms"], t0_ms=t0, t1_ms=t1,
                last_healthy_ms=last_good, observation_gap_ms=round(t0-last_good, 3),
                poll_interval_ms=round(median(b["ms"]-a["ms"] for a, b in zip(polls, polls[1:])), 3),
                recovery_ms=latency, request_to_success_ms=round(t1-sent, 3) if t1 is not None else None,
                replacement_ms=replacement, request_to_replacement_ms=round(replacement-sent, 3),
                min_healthy=min(sum(p.get(k) == "healthy" for k in original | {"R"}) for p in active),
                before=segment([r for r in rows if r["start_ms"] < t0]),
                after=segment([r for r in rows if r["start_ms"] >= t0]),
                during=segment([r for r in rows if t0 <= r["start_ms"] < replacement]),
                all=segment(rows), audit=audit,
                passed=latency is not None and latency <= 30000 and audit["consistent"] and not audit["lost_pre"])
