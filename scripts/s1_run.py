"""S1 only: one reviewed ECS task stop during each 180 s course workload."""
import argparse
import csv
import json
import os
import secrets
import subprocess
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

from experiment_schedule import PROFILES, check
from measure import CAPACITY, ROOT, Client, last_seat, utc, wait_until
from s1_stats import analyse


CLUSTER = "dku-events"
SERVICE = "dku-events-web"
REGION = "ap-southeast-2"
DIGEST = "sha256:a1316ef0ff98e8d48b4ec4029a9c2f1966655d4542b151f0ef5e542ec3b81c00"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def csv_save(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def tf_output(key):
    return subprocess.check_output([os.environ.get("TERRAFORM", "terraform"), "output", "-raw", key],
                                   cwd=ROOT / "terraform", text=True, stderr=subprocess.DEVNULL).strip()


def task_ip(task):
    return task["containers"][0]["networkInterfaces"][0]["privateIpv4Address"]


def host_label(ip):
    return "ip-" + ip.replace(".", "-")


class Lab:
    def __init__(self, size, web):
        import boto3
        from botocore.config import Config
        self.size = size
        session = boto3.Session(region_name=REGION)
        account = session.client("sts").get_caller_identity()["Account"]
        require(tf_output("repository_url") == f"{account}.dkr.ecr.{REGION}.amazonaws.com/{CLUSTER}",
                "Wrong lab profile or repository")
        api = session.client("apigatewayv2").get_api(ApiId=web.host.split(".")[0])
        require(api["Name"] == CLUSTER and api["ApiEndpoint"] == "https://" + web.host, "Wrong HTTP API")
        settings = Config(connect_timeout=3, read_timeout=5, retries={"total_max_attempts": 2})
        self.ecs = session.client("ecs", config=settings)
        self.elb = session.client("elbv2", config=settings)
        self.stop_client = session.client("ecs", config=Config(
            connect_timeout=3, read_timeout=10, retries={"total_max_attempts": 1}))
        service = self.service()
        self.group = service["loadBalancers"][0]["targetGroupArn"]
        self.definition = service["taskDefinition"]
        target = session.client("application-autoscaling").describe_scalable_targets(
            ServiceNamespace="ecs", ResourceIds=[f"service/{CLUSTER}/{SERVICE}"],
            ScalableDimension="ecs:service:DesiredCount")["ScalableTargets"]
        require(len(target) == 1 and target[0]["MinCapacity"] == size and target[0]["MaxCapacity"] == 4,
                "Unreviewed scaling limits")
        definition = self.ecs.describe_task_definition(taskDefinition=self.definition)["taskDefinition"]
        container = definition["containerDefinitions"][0]
        require(definition["family"] == SERVICE and container["image"] == tf_output("repository_url")+"@"+DIGEST,
                "Unexpected task definition")
        secret = next(s["valueFrom"] for s in container["secrets"] if s["name"] == "ORGANIZER_PASSWORD")
        require(secret.startswith(f"arn:aws:secretsmanager:{REGION}:{account}:secret:{CLUSTER}-organizer-"),
                "Unexpected organizer secret")
        secret_value = session.client("secretsmanager").get_secret_value(SecretId=secret)["SecretString"]
        os.environ["ORGANIZER_PASSWORD"] = secret_value
        try:
            self.organizer = web.sign_in()
        finally:
            os.environ.pop("ORGANIZER_PASSWORD", None)

    def service(self):
        response = self.ecs.describe_services(cluster=CLUSTER, services=[SERVICE])
        require(not response.get("failures") and len(response["services"]) == 1, "Missing course service")
        return response["services"][0]

    def health(self):
        targets = self.elb.describe_target_health(TargetGroupArn=self.group)["TargetHealthDescriptions"]
        return {t["Target"]["Id"]: t["TargetHealth"]["State"] for t in targets}

    def tasks(self, extra=()):
        active = self.ecs.list_tasks(cluster=CLUSTER, serviceName=SERVICE)["taskArns"]
        ids = sorted(set(active) | set(extra))
        return self.ecs.describe_tasks(cluster=CLUSTER, tasks=ids)["tasks"] if ids else []

    def steady(self):
        svc = self.service()
        require(svc["status"] == "ACTIVE" and svc["taskDefinition"] == self.definition
                and svc["runningCount"] == svc["desiredCount"] == self.size and svc["pendingCount"] == 0
                and len(svc["deployments"]) == 1, "Wait for a stable service")
        tasks = self.tasks()
        require(len(tasks) == self.size and len({t["availabilityZone"] for t in tasks}) == 2,
                "Expected healthy tasks in two AZs")
        for task in tasks:
            require(task["group"] == "service:"+SERVICE and task["taskDefinitionArn"] == self.definition
                    and task["launchType"] == "FARGATE" and task["lastStatus"] == "RUNNING"
                    and task["desiredStatus"] == "RUNNING" and task["containers"][0]["imageDigest"] == DIGEST,
                    "Unexpected task or image")
        require(self.health() == {task_ip(t): "healthy" for t in tasks}, "ALB and ECS disagree")
        return sorted(tasks, key=lambda t: (t["availabilityZone"], t["taskArn"]))


def shared_reservation(client, event, token, aliases):
    seen = set()
    for _ in range(24):
        history, headers = client.setup("/api/me/reservations", token)
        require(sum(row["id"] == event for row in history) == 1, "Shared session reservation mismatch")
        host = headers.get("X-App-Instance", "")
        require(host.split(".")[0] in aliases, "Unexpected task hostname")
        label = aliases[host.split(".")[0]]
        client.instances[host] = label
        seen.add(label)
        if seen == set(aliases.values()):
            return sorted(seen)
    raise RuntimeError("Not all tasks served the shared session")


def audit(web, tokens, event):
    def count(token):
        history, _ = web.setup("/api/me/reservations", token)
        return sum(item["id"] == event for item in history)
    with ThreadPoolExecutor(max_workers=6) as workers:
        pending = []
        for token in tokens:
            pending.append(workers.submit(count, token))
            time.sleep(0.05)
        counts = [future.result() for future in pending]
    seats, _ = web.setup(f"/api/events/{event}/availability")
    return counts, seats["remaining"]


def run_round(lab, web, tokens, number, folder, example):
    folder.mkdir()
    tasks = lab.steady()
    # For three tasks take one from the more populated AZ, keeping both AZs represented.
    zones = Counter(t["availabilityZone"] for t in tasks)
    candidates = [t for t in tasks if zones[t["availabilityZone"]] == max(zones.values())]
    victim = candidates[(number-1) % len(candidates)]
    initial = [victim] + [t for t in tasks if t != victim]
    original = dict(zip("ABC", initial))
    aliases = {host_label(task_ip(t)): k for k, t in original.items()}
    ips = {task_ip(t): k for k, t in original.items()}
    arns = {t["taskArn"]: k for k, t in original.items()}
    web.instances = {}
    # This separate canary is outside all timed request counts.
    canary = web.create_event(lab.organizer, 1)
    web.setup(f"/api/events/{canary}/reserve", tokens[0], {}, expected=201)
    shared = shared_reservation(web, canary, tokens[0], aliases)
    print("Shared session verified on", shared, "warming for 30 s", flush=True)
    warm = time.perf_counter()
    for i in range(60):
        wait_until(warm + 0.5*i)
        web.setup(f"/api/events/{example}")
    wait_until(warm+30)
    event = web.create_event(lab.organizer, CAPACITY)
    require({t["taskArn"] for t in lab.steady()} == set(arns), "Placement changed before start")
    slots = check(PROFILES["failover"])
    polls, states, jobs = [], [], []
    halt, done = threading.Event(), threading.Event()
    injection = dict(original={k: t["availabilityZone"] for k, t in original.items()},
                     shared_before=shared, accepted=False)
    epoch = utc()
    start = time.perf_counter()
    print("Starting", folder.name, epoch.isoformat(), flush=True)

    def elapsed():
        return round((time.perf_counter()-start)*1000, 3)

    def watch_targets():
        next_poll = start
        while not done.is_set():
            health = lab.health()
            stamp = elapsed()
            poll = {"ms": stamp, **{k: health.get(ip, "absent") for ip, k in ips.items()}}
            replacements = [v for ip, v in health.items() if ip not in ips]
            require(len(replacements) <= 1, "Unexpected second replacement")
            poll["R"] = replacements[0] if replacements else "absent"
            polls.append(poll)
            if len(polls) == 1 or list(polls[-2].values())[1:] != list(poll.values())[1:]:
                print("ALB", poll, flush=True)
            if "healthy" not in health.values():
                halt.set()
            next_poll = max(next_poll+1, time.perf_counter()+0.05)
            done.wait(max(0, next_poll-time.perf_counter()))

    def watch_ecs():
        last = {}
        while not done.is_set():
            tasks_now = lab.tasks(arns)
            for t in tasks_now:
                alias = arns.get(t["taskArn"], "R")
                state = (t["desiredStatus"], t["lastStatus"])
                if last.get(alias) != state:
                    states.append(dict(ms=elapsed(), task=alias, desired=state[0], state=state[1],
                                       zone=t.get("availabilityZone")))
                    last[alias] = state
            done.wait(3)

    def stop_once():
        wait_until(start+54)
        if halt.is_set():
            return
        require({t["taskArn"] for t in lab.steady()} == set(arns), "Placement changed before injection")
        wait_until(start+60)
        if halt.is_set():
            return
        require(polls and elapsed()-polls[-1]["ms"] < 3000
                and all(polls[-1][k] == "healthy" for k in original), "No fresh healthy targets")
        require(any(j.done() and j.result()["ok"] and j.result()["instance"] == "A"
                    and j.result()["operation"] == "reserve" for j in jobs), "Victim never confirmed a booking")
        require(elapsed() < 62000, "Missed the injection window")
        injection["requested_ms"] = elapsed()
        response = lab.stop_client.stop_task(cluster=CLUSTER, task=victim["taskArn"],
                                               reason="S1 course exercise - one web task")
        injection["accepted_ms"] = elapsed()
        injection["accepted"] = (response["task"]["taskArn"] == victim["taskArn"] and
                                 response["task"]["desiredStatus"] == "STOPPED")
        require(injection["accepted"], "Unconfirmed stop request")
        print("StopTask accepted", injection["accepted_ms"], flush=True)

    with ThreadPoolExecutor(max_workers=3) as monitor, ThreadPoolExecutor(max_workers=24) as send:
        observers = [monitor.submit(fn) for fn in (watch_targets, watch_ecs, stop_once)]
        try:
            for slot in slots:
                wait_until(start + slot.offset_ms/1000)
                if any(f.done() and f.exception() for f in observers):
                    halt.set()
                if slot.offset_ms >= 10000:
                    recent = jobs[-50:]
                    if sum(j.done() and not j.result()["ok"] for j in recent) >= 5:
                        halt.set()
                if halt.is_set():
                    break
                jobs.append(send.submit(web.sample, slot, event, tokens, start))
            rows = [j.result() for j in jobs]
            if len(rows) == len(slots) and injection["accepted"]:
                while elapsed() < 360000 and not halt.is_set():
                    if polls and polls[-1]["R"] == "healthy" and any(
                            s["task"] == "A" and s["state"] == "STOPPED" for s in states):
                        break
                    if any(f.done() and f.exception() for f in observers):
                        break
                    time.sleep(1)
        finally:
            done.set()
            if not injection["accepted"]:
                halt.set()
    # Raw identifiers never enter the public export.
    save(folder/"control.json", dict(start_utc=epoch.isoformat(), injection=injection, ecs=states))
    if polls:
        csv_save(folder/"targets.csv", polls)
    if rows:
        csv_save(folder/"raw.csv", rows)
    for observer in observers:
        observer.result()
    require(not halt.is_set() and len(rows) == 900 and injection["accepted"], "Safety stop or incomplete workload")
    require(max(r["start_ms"] for r in rows) < 180000, "Incomplete dispatch window")
    after = lab.steady()
    fresh = [t for t in after if t["taskArn"] not in arns]
    require(len(fresh) == 1 and victim["taskArn"] not in [t["taskArn"] for t in after],
            "Could not verify exactly one replacement")
    replacement = fresh[0]
    require(any(s["task"] == "A" and s["state"] == "STOPPED" for s in states), "Missing ECS stop")
    current = {host_label(task_ip(t)): arns.get(t["taskArn"], "R") for t in after}
    mapped = {**aliases, **current}
    names = {label: mapped.get(host.split(".")[0]) for host, label in web.instances.items()}
    for row in rows:
        row.pop("request_id")
        if row["instance"] != "unknown":
            row["instance"] = names[row["instance"]]
        require(row["instance"] in [*original, "R", "unknown"], "Unmapped response")
        require(not row["ok"] or row["instance"] != "unknown", "Unidentified successful response")
    injection["shared_after"] = shared_reservation(web, canary, tokens[0], current)
    counts, remaining = audit(web, tokens, event)
    save(folder/"private-tasks.json", {k: arn.split("/")[-1] for arn, k in
                                       {**arns, replacement["taskArn"]: "R"}.items()})
    csv_save(folder/"samples.csv", rows)
    save(folder/"control.json", dict(start_utc=epoch.isoformat(), injection=injection,
                                     ecs=states, counts=counts, remaining=remaining))
    summary = analyse(rows, polls, injection, counts, remaining)
    save(folder/"summary.json", summary)
    print(folder.name, "recovery ms", summary["recovery_ms"], "replacement ms",
          summary["request_to_replacement_ms"], "audit", summary["audit"], flush=True)
    require(summary["audit"]["consistent"], "Stop: inconsistent history or capacity")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", type=int, choices=[2, 3], required=True)
    parser.add_argument("--rounds", type=int, choices=[1, 2], default=1)
    parser.add_argument("--confirm-stop-one-per-round", action="store_true", required=True)
    args = parser.parse_args()
    web = Client(None)
    lab = Lab(args.tasks, web)
    lab.steady()
    require(web.setup("/ready")[0]["status"] == "ready", "Not ready")
    examples, _ = web.setup("/api/events")
    example = next(e["id"] for e in examples if e["title"] == "캠퍼스 영화 상영회")
    root = ROOT / ".evidence-work" / ("s1-" + utc().strftime("%Y%m%dT%H%M%SZ-") + secrets.token_hex(3))
    root.mkdir(parents=True)
    print("Ready", root.name, "preparing 180 test accounts", flush=True)
    with ThreadPoolExecutor(max_workers=2) as signup:
        tokens = list(signup.map(web.sign_in, range(180)))
    save(root/"last-seat.json", last_seat(web, lab.organizer, tokens))
    for n in range(1, args.rounds+1):
        run_round(lab, web, tokens, n, root/f"web{args.tasks}-{n}", example)


if __name__ == "__main__":
    main()
