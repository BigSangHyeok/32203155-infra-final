"""Run inside the exact web image. No DDL, migration, seed or task-level AWS permissions."""
import hashlib
import hmac
import http.client
import json
import os
import re
import threading
from datetime import datetime, timezone
from http.cookies import SimpleCookie


def now():
    return datetime.now(timezone.utc).isoformat()


def learner(run, suffix):
    # Run-specific test credentials. Only the non-secret run label goes in the plan.
    name = f"pitr-{run}-{suffix}"
    password = hmac.new(os.environ["ORGANIZER_PASSWORD"].encode(),
                        ("course-drill/" + name).encode(), hashlib.sha256).hexdigest()
    return {"username": name, "password": password}


def require(value, check):
    if not value:
        raise RuntimeError("Recovery verification failed at " + check)


def verify(run, event, total):
    from server import app, pool
    from werkzeug.serving import make_server

    require(re.fullmatch("[a-f0-9]{12}", run) and event > 0 and 1 <= total <= 120, "scope")
    log = []
    result = {"started_utc": now(), "checks": log}
    service = make_server("127.0.0.1", 0, app)
    threading.Thread(target=service.serve_forever, daemon=True).start()
    client = http.client.HTTPConnection("127.0.0.1", service.server_port, timeout=10)
    cookie = None

    def call(label, path, expected=200, data=None):
        nonlocal cookie
        headers = {"Content-Type": "application/json"}
        if cookie:
            headers["Cookie"] = "session=" + cookie
        client.request("GET" if data is None else "POST", path,
                       None if data is None else json.dumps(data), headers)
        response = client.getresponse()
        raw = response.read()
        require(response.status == expected, label)
        if path == "/api/login":
            cookie = SimpleCookie(response.getheader("Set-Cookie"))["session"].value
        log.append({"check": label, "status": response.status, "utc": now()})
        return json.loads(raw)

    def login(suffix):
        cred = learner(run, suffix)
        data = call("login_" + suffix, "/api/login", data=cred)
        require(data["username"] == cred["username"] and data["organizer"] is False, "identity")

    def history(label, count):
        rows = call(label, "/api/me/reservations")
        require(len(rows) == count and all(r["id"] == event for r in rows), label)

    try:
        require(call("ready", "/ready")["status"] == "ready", "ready")
        with pool.connection() as db:
            state = db.execute("SELECT capacity,reserved FROM events WHERE id=%s", (event,)).fetchone()
            records = db.execute("SELECT m.username FROM reservations r JOIN members m ON m.id=r.student_id "
                                 "WHERE r.event_id=%s ORDER BY m.username", (event,)).fetchall()
            require(state and state["capacity"] == 1000 and state["reserved"] == len(records), "seat count")
        expected = {f"pitr-{run}-{i:03}": i for i in range(1, total+1)}
        require(all(r["username"] in expected for r in records), "other booking")
        seq = [expected[r["username"]] for r in records]
        result.update(restored=seq, before_remaining=1000-len(records), read_utc=now())
        print(json.dumps({"pitr_read": result}), flush=True)
        require(seq and seq == list(range(1, len(seq)+1)), "non-contiguous ledger")
        login("001")
        history("old_history", 1)
        login("new")
        history("empty_history", 0)
        path = f"/api/events/{event}"
        for label, code in (("new_reservation", 201), ("retry", 200)):
            data = call(label, path + "/reserve", code, {})
            require(data["event_id"] == event and data["status"] == "confirmed", label)
        history("one_only", 1)
        after = call("seats", path + "/availability")["remaining"]
        require(after == 999 - len(records), "remaining")
        result.update(after_remaining=after, recovered_utc=now())
        print(json.dumps({"pitr_verified": result}), flush=True)
        return result
    finally:
        client.close()
        service.shutdown()
        service.server_close()
        pool.close()


if __name__ == "__main__":
    require(re.fullmatch(r"dku-events-recovery\.[a-z0-9-]+\.ap-southeast-2\.rds\.amazonaws\.com",
                         os.environ["PGHOST"]) and os.environ["PGSSLMODE"] == "verify-full"
            and os.environ["PGUSER"] == "booking", "restored host")
    verify(os.environ["DRILL_RUN"], int(os.environ["DRILL_EVENT"]), int(os.environ["DRILL_TOTAL"]))
