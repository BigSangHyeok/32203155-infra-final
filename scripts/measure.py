"""Fixed arrival tests for the course deployment or a local loopback test server."""

import argparse
import csv
import getpass
import http.client
import json
import os
import re
import secrets
import ssl
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from pathlib import Path

from experiment_schedule import PROFILES, Profile, check
from measurement_stats import summarize


ROOT = Path(__file__).resolve().parents[1]
CAPACITY = 1000
SMOKE = Profile(5, 1)
# A separate transport control. 50 requests/s x 0.224 s = 11.2 in flight.
PRECONNECT = 12


def utc():
    return datetime.now(timezone.utc)


def deployed_host():
    # No arbitrary remote URLs. Restrict tests to this deployment's Terraform output.
    tf = os.environ.get("TERRAFORM", "terraform")
    url = subprocess.check_output([tf, "output", "-raw", "service_url"], cwd=ROOT / "terraform",
                                  text=True, stderr=subprocess.DEVNULL).strip()
    match = re.fullmatch(r"https://([a-z0-9]+\.execute-api\.ap-southeast-2\.amazonaws\.com)/?", url)
    if not match:
        raise RuntimeError("Unexpected Terraform endpoint")
    return match[1]


class Client:
    """One pooled connection per worker. Cookies are explicitly supplied per request."""

    def __init__(self, local_port):
        self.port = local_port
        self.host = "127.0.0.1" if local_port else deployed_host()
        self.local = threading.local()
        self.tls = ssl.create_default_context()
        self.instances = {}

    def connection(self, timeout):
        conn = getattr(self.local, "connection", None)
        # The setup thread can be idle for an entire round. Do not reuse a
        # long-idle socket or silently retry an ambiguous reservation.
        if conn and time.monotonic() - self.local.last_use > 1:
            conn.close()
        if not conn:
            if self.port:
                conn = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
            else:
                conn = http.client.HTTPSConnection(self.host, timeout=timeout, context=self.tls)
            self.local.connection = conn
        self.local.last_use = time.monotonic()
        conn.timeout = timeout
        if conn.sock:
            conn.sock.settimeout(timeout)
        self.local.connect_ms = 0.0
        if conn.sock is None:
            started = time.perf_counter()
            try:
                conn.connect()
            except (OSError, http.client.HTTPException):
                conn.close()
                raise
            self.local.connect_ms = round((time.perf_counter() - started) * 1000, 3)
            self.local.last_use = time.monotonic()
        return conn

    def send(self, path, token=None, data=None, timeout=5):
        conn = self.connection(timeout)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Cookie"] = "session=" + token
        try:
            conn.request("GET" if data is None else "POST", path,
                         None if data is None else json.dumps(data), headers)
            response = conn.getresponse()
            raw = response.read()
            self.local.last_use = time.monotonic()
            return response.status, response.headers, raw
        except (OSError, http.client.HTTPException):
            conn.close()
            raise

    def setup(self, path, token=None, data=None, expected=200):
        code, headers, raw = self.send(path, token, data, timeout=20)
        if code != expected:
            raise RuntimeError(f"Setup/verification failed for {path}: HTTP {code}")
        return json.loads(raw), headers

    def sign_in(self, index=None):
        if index is None:
            data = {"username": "organizer",
                    "password": os.environ.get("ORGANIZER_PASSWORD") or getpass.getpass("Organizer: ")}
            _, headers = self.setup("/api/login", data=data)
        else:
            data = {"username": "lab-" + secrets.token_hex(10), "password": secrets.token_urlsafe(20),
                    "department": "실습학과"}
            _, headers = self.setup("/api/register", data=data, expected=201)
        return SimpleCookie(headers["Set-Cookie"])["session"].value

    def create_event(self, organizer, capacity):
        now = utc()
        data = {"title": "실습-" + secrets.token_hex(6), "unit": "학교", "audience": "",
                "venue": "실습 강의실", "capacity": capacity,
                "event_date": (now + timedelta(days=1)).date().isoformat(),
                "opens_at": (now - timedelta(hours=1)).isoformat(),
                "closes_at": (now + timedelta(days=1)).isoformat()}
        event, _ = self.setup("/api/events", organizer, data, expected=201)
        return event["id"]

    def sample(self, slot, event, tokens, start):
        reserve = slot.operation == "reserve"
        path = "/api/events" if slot.operation == "list" else f"/api/events/{event}"
        if reserve:
            path += "/reserve"
        code, headers, raw, error, ok = 0, {}, b"", "", False
        self.local.connect_ms = 0.0
        before = time.perf_counter()
        try:
            code, headers, raw = self.send(path, tokens[slot.student - 1], {} if reserve else None)
            end = time.perf_counter()
            if code == (201 if reserve else 200):
                value = json.loads(raw)
                if reserve:
                    ok = value.get("event_id") == event and value.get("status") == "confirmed"
                elif slot.operation == "list":
                    ok = isinstance(value, list) and any(v["id"] == event for v in value)
                else:
                    ok = value.get("id") == event
                if not ok:
                    error = "body"
            else:
                error = "http"
        except (ValueError, AttributeError, KeyError, TypeError):
            end, error = time.perf_counter(), "body"
        except (OSError, http.client.HTTPException) as exc:
            end, error = time.perf_counter(), "timeout" if isinstance(exc, TimeoutError) else "connection"
        if end - before > 5:
            ok, error = False, "timeout"
        host = headers.get("X-App-Instance")
        instance = self.instances.setdefault(host, f"task-{len(self.instances)+1}") if host else "unknown"
        rid = headers.get("X-Request-Id", "")
        cache = headers.get("X-Cache", "")
        return {"offset_ms": slot.offset_ms, "student": slot.student, "operation": slot.operation,
                "start_ms": round((before - start) * 1000, 3), "end_ms": round((end - start) * 1000, 3),
                "duration_ms": round((end - before) * 1000, 3), "connect_ms": self.local.connect_ms,
                "response_bytes": len(raw),
                "status": code, "ok": ok,
                "error": error, "cache": cache if cache in ("HIT", "MISS") else "",
                "instance": instance, "request_id": rid if re.fullmatch(r"[0-9a-f]{32}", rid) else ""}


def wait_until(deadline):
    delay = deadline - time.perf_counter()
    if delay > 0:
        time.sleep(delay)


def last_seat(client, organizer, tokens):
    event = client.create_event(organizer, 1)
    barrier = threading.Barrier(2, timeout=10)
    path = f"/api/events/{event}"

    def submit(token):
        barrier.wait()
        return client.send(path + "/reserve", token, {})[0]

    with ThreadPoolExecutor(max_workers=2) as workers:
        codes = list(workers.map(submit, tokens[:2]))
    if sorted(codes) != [201, 409]:
        raise RuntimeError("Unexpected last-seat result")
    winner = codes.index(201)
    client.setup(path + "/reserve", tokens[winner], {})
    for i, token in enumerate(tokens[:2]):
        mine, _ = client.setup("/api/me/reservations", token)
        if sum(row["id"] == event for row in mine) != int(i == winner):
            raise RuntimeError("Duplicate or missing reservation")
    available, _ = client.setup(path + "/availability")
    if available["remaining"] != 0:
        raise RuntimeError("Incorrect remaining capacity")
    return {"attempts": sorted(codes), "retry": 200, "confirmed": 1, "remaining": 0}


def reconcile(client, event, tokens, rows):
    """Independent of the timed workload. Do not retry writes with ambiguous results."""
    confirmed = {r["student"] for r in rows if r["operation"] == "reserve" and r["ok"]}

    def present(token):
        history, _ = client.setup("/api/me/reservations", token)
        return sum(row["id"] == event for row in history)

    with ThreadPoolExecutor(max_workers=6) as workers:
        pending = []
        for token in tokens:
            pending.append(workers.submit(present, token))
            time.sleep(0.05)  # at most 20 verification requests per second
        counts = [job.result() for job in pending]
    actual = {index for index, count in enumerate(counts, 1) if count}
    seats, _ = client.setup(f"/api/events/{event}/availability")
    return {"confirmed": len(actual), "lost": len(confirmed - actual),
            "unacknowledged": len(actual - confirmed), "duplicate": sum(n > 1 for n in counts),
            "remaining": seats["remaining"], "consistent": actual == confirmed and
            sum(counts) == len(actual) == CAPACITY - seats["remaining"]}


def prepare_connections(client, workers):
    """Open sockets on distinct workers without sending HTTP requests."""
    ready = threading.Barrier(PRECONNECT, timeout=10)

    def connect_one():
        try:
            client.connection(5)
            ready.wait()
        except Exception:
            ready.abort()
            raise

    started = time.perf_counter()
    pending = []
    for i in range(PRECONNECT):
        wait_until(started + i * 0.02)
        pending.append(workers.submit(connect_one))
    for job in pending:
        job.result()
    return round((time.perf_counter() - started) * 1000, 3)


def execute(client, name, profile, organizer, tokens, seats, folder, preconnect=False):
    slots = check(profile)
    event = client.create_event(organizer, CAPACITY)
    path = folder / name
    path.mkdir()
    requests = []
    aborted = False
    with ThreadPoolExecutor(max_workers=48) as workers:
        preparation_ms = prepare_connections(client, workers) if preconnect else 0
        print(f"Starting {name} ({len(slots)} scheduled requests) {utc().isoformat()}", flush=True)
        epoch = utc()
        start = time.perf_counter()
        for slot in slots:
            wait_until(start + slot.offset_ms / 1000)
            if slot.offset_ms >= 10000 and slot.offset_ms % 1000 == 0:
                window = requests[-profile.students_per_second * 50:]
                failures = sum(job.done() and not job.result()["ok"] for job in window)
                if failures * 10 >= len(window):
                    aborted = True
                    break
            requests.append(workers.submit(client.sample, slot, event, tokens, start))
        rows = [job.result() for job in requests]
    with (path / "samples.csv").open("w", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    stats = summarize(rows, profile)
    stats.update(start_utc=epoch.isoformat(), profile=name, stopped=aborted, last_seat=seats,
                 preconnected=PRECONNECT if preconnect else 0, preparation_ms=preparation_ms,
                 target="local" if client.port else "sydney")
    out = path / "summary.json"
    out.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print("Checking reservation history and capacity", flush=True)
    stats["audit"] = reconcile(client, event, tokens, rows)
    out.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(stats), flush=True)
    if not stats["valid_schedule"] or not stats["audit"]["consistent"]:
        raise RuntimeError("Run stopped, incomplete schedule or bookings need review")
    if profile == SMOKE and stats["success_pct"] != 100:
        raise RuntimeError("Smoke test requires every request to succeed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--local", type=int, metavar="PORT")
    target.add_argument("--aws", action="store_true", help="Use this project's Terraform service_url")
    profiles = dict(PROFILES, smoke=SMOKE, preconnect=PROFILES["peak"])
    parser.add_argument("profiles", nargs="+", choices=profiles)
    args = parser.parse_args()
    if args.local is not None and not 1 <= args.local <= 65535:
        parser.error("Invalid local port")
    runs = [(name, profiles[name]) for name in args.profiles]
    client = Client(args.local)
    if client.setup("/ready")[0].get("status") != "ready":
        raise RuntimeError("Service not ready")
    examples, _ = client.setup("/api/events")
    example = next(e["id"] for e in examples if e["title"] == "캠퍼스 영화 상영회")
    organizer = client.sign_in()
    size = max(p.seconds * p.students_per_second for _, p in runs)
    print(f"Registering {size} test students outside measurement", flush=True)
    with ThreadPoolExecutor(max_workers=2) as workers:
        tokens = list(workers.map(client.sign_in, range(size)))
    seats = last_seat(client, organizer, tokens)
    folder = ROOT / ".evidence-work" / (utc().strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(3))
    folder.mkdir(parents=True)
    print(f"Results: {folder.name}", flush=True)
    for i, (name, profile) in enumerate(runs, 1):
        if name != "smoke":
            print("Warming up for 30 seconds", flush=True)
            start = time.perf_counter()
            for n in range(60):
                wait_until(start + n / 2)
                client.setup(f"/api/events/{example}")
            wait_until(start + 30)
        execute(client, f"{i:02d}-{name}", profile, organizer,
                tokens[:profile.seconds * profile.students_per_second], seats, folder,
                preconnect=name == "preconnect")


if __name__ == "__main__":
    main()
