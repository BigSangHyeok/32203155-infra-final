"""Collect acknowledged bookings outside RDS, then freeze the last observed recovery point."""
import argparse
import json
import os
import secrets
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie

from measure import Client, ROOT, utc, wait_until
from recovery_probe import learner, require
from s1_run import Lab, REGION, CLUSTER, tf_output


def stamp(t):
    return t.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def record(folder, name, data):
    (folder / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def reserve(client, organizer, run, folder, sample_clock):
    event = client.create_event(organizer, 1000)
    tokens = []
    rows = []
    observations = []

    def register(suffix):
        data = {**learner(run, suffix), "department": "실습학과"}
        _, headers = client.setup("/api/register", data=data, expected=201)
        return SimpleCookie(headers["Set-Cookie"])["session"].value

    register("new")
    with (folder / "ledger.jsonl").open("x", encoding="utf-8") as ledger:
        for i in range(1, 121):
            tokens.append(register(f"{i:03}"))
            if i == 1:
                start = time.perf_counter()
            due = start + 10 * (i - 1)
            wait_until(due)
            lag = time.perf_counter() - due
            require(lag < 1, "schedule drift")
            sent = utc()
            data, _ = client.setup(f"/api/events/{event}/reserve", tokens[-1], {}, 201)
            received = utc()
            require(data == {"event_id": event, "status": "confirmed"}, "booking confirmation")
            row = dict(seq=i, sent_utc=stamp(sent), confirmed_utc=stamp(received),
                       status=201, lag_ms=round(lag * 1000, 3))
            ledger.write(json.dumps(row) + "\n")
            ledger.flush()
            os.fsync(ledger.fileno())
            rows.append(row)
            if i == 1 or i % 6 == 0:
                print("Confirmed", i, row["confirmed_utc"], flush=True)
            if i >= 48 and i % 3 == 0:
                latest = sample_clock()
                declared = utc()
                observations.append(dict(observed_utc=stamp(declared), latest_utc=stamp(latest)))
                if latest >= datetime.fromisoformat(rows[0]["confirmed_utc"]):
                    require(latest <= declared, "recovery point in future")
                    break
        else:
            raise RuntimeError("No restorable reservation within 120 samples")
    # Do not refresh L after declaration, including during review, apply or retries.
    freeze = dict(declared_utc=stamp(declared), restore_utc=stamp(latest), confirmed=len(rows),
                  clock_samples=observations)
    record(folder, "incident.json", freeze)
    record(folder, "restore.tfvars.json", {"recovery": {
        "restore_time": stamp(latest), "run": run, "event": event, "confirmed": len(rows)}})
    print("Frozen D", stamp(declared), "L", stamp(latest), "total", len(rows), flush=True)
    for token in tokens:
        history, _ = client.setup("/api/me/reservations", token)
        require([r["id"] for r in history] == [event], "source history")
    state, _ = client.setup(f"/api/events/{event}/availability")
    require(state == {"remaining": 1000 - len(rows)}, "source seats")
    record(folder, "source.json", dict(checked_utc=stamp(utc()), histories=len(tokens), **state))
    print("Source histories checked", len(tokens), flush=True)


def main():
    import boto3
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-synthetic", action="store_true", required=True)
    parser.parse_args()
    client = Client(None)
    lab = Lab(2, client)
    lab.steady()
    require(client.setup("/ready")[0] == {"status": "ready"}, "source ready")
    sdk = boto3.Session(region_name=REGION)
    rds = sdk.client("rds")
    db_id = tf_output("database_resource_id")

    def sample_clock():
        d = rds.describe_db_instances(DBInstanceIdentifier=CLUSTER)["DBInstances"][0]
        require(d["DbiResourceId"] == db_id and d["MultiAZ"] and d["StorageEncrypted"]
                and not d["PubliclyAccessible"] and d["BackupRetentionPeriod"] >= 1
                and d["DBInstanceStatus"] == "available", "wrong or unavailable source")
        return d["LatestRestorableTime"]

    require(sample_clock() <= utc(), "clock alignment")
    container = lab.ecs.describe_task_definition(taskDefinition=lab.definition)["taskDefinition"]["containerDefinitions"][0]
    secret = next(s["valueFrom"] for s in container["secrets"] if s["name"] == "ORGANIZER_PASSWORD")
    run = secrets.token_hex(6)
    folder = ROOT / ".evidence-work" / ("pitr-" + run)
    folder.mkdir(parents=True, exist_ok=False)
    print("Ledger folder", folder.name, flush=True)
    os.environ["ORGANIZER_PASSWORD"] = sdk.client("secretsmanager").get_secret_value(SecretId=secret)["SecretString"]
    try:
        reserve(client, lab.organizer, run, folder, sample_clock)
    finally:
        os.environ.pop("ORGANIZER_PASSWORD", None)


if __name__ == "__main__":
    main()
