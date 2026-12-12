"""Check architecture diagrams and recorded deployments, optionally with the seven offline plans."""
import argparse
import hashlib
import json
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def require(ok, label):
    if not ok:
        raise ValueError(label)


def diagrams():
    pages = ET.parse(ROOT / "docs/architecture.xml").getroot()
    paths = {
        "service": ["browser gateway link alb app-a db-dns primary standby", "alb app-b db-dns"],
        "reservation": ["dist react api", "public cache hit read-ok", "cache miss read-ok",
                        "avail count", "mine session own", "reserve lock duplicate again",
                        "duplicate check commit", "check reject"],
        "release": ["source checks base publish migration service first destroy repeat second",
                    "source build artifact publish"],
    }
    require([p.get("id") for p in pages] == list(paths), "Unexpected architecture diagrams")
    for page in pages:
        cells = list(page.iter("mxCell"))
        ids = {c.get("id") for c in cells}
        name = page.get("id")
        require(len(ids) == len(cells) and None not in ids, name + ": duplicate ID")
        edges = {(c.get("source"), c.get("target")) for c in cells if c.get("edge") == "1"}
        for c in cells:
            for attr in ("parent", "source", "target"):
                require(attr not in c.attrib or c.get(attr) in ids, name + ": broken " + attr)
        for path in paths[name]:
            nodes = path.split()
            require(set(zip(nodes, nodes[1:])) <= edges, name + ": " + path)
        require((ROOT / "docs/diagrams" / (name + ".png")).is_file(), name + ": missing diagram")
    print("PASS architecture XML: three diagrams, node references and expected request/release paths")


def recorded_deployments():
    stages = {
        "measurements": {"baseline": 2, "after_baseline": 2},
        "s2": {"before_a": 2, "after_a": 2, "before_b": 3, "after_b": 3},
        "s1": {"before2": 2, "after2": 2, "before3": 3, "after3": 3},
        "recovery": {"before": 2, "source_after": 2},
    }
    images = set()
    for name, checks in stages.items():
        data = json.loads((ROOT / "evidence" / name / "deployment.json").read_text(encoding="utf-8"))
        require(data["region"] == "ap-southeast-2", name + ": region")
        if name != "measurements":
            container, = data["migration"]["containers"]
            require(container["exit"] == 0, name + ": migration failed")
            images.add(container["image"])
        for sample, size in checks.items():
            state = data.get("checks", data)[sample]
            label = name + "/" + sample
            tasks, db = state["web_tasks"], state["db"]
            require(len(tasks) == state["web"]["runningCount"] == size
                    and state["targets"] == ["healthy"] * size, label + ": healthy count")
            require(len({t["az"] for t in tasks}) == 2 and all(t["status"] == "RUNNING" for t in tasks),
                    label + ": placement")
            if name != "measurements":
                require(state["capacity"] == [{"minimum": size, "maximum": 4}], label + ": scaling")
            require(db["MultiAZ"] and db["StorageEncrypted"] and db["BackupRetentionPeriod"] == 1
                    and db["AvailabilityZone"] != db["SecondaryAvailabilityZone"], label + ": DB")
            images.update(t["image"] for t in tasks)
        cleanup = data["cleanup"]
        state_key = {"s1": "terraform_service_state_count", "recovery": "service_state_resources"}
        inventory_key = {"s1": "final_inventory", "recovery": "inventory"}
        inventory = cleanup[inventory_key.get(name, "aws_counts")]
        require(cleanup[state_key.get(name, "service_state_count")] == 0 and inventory["state_bucket"] == 1
                and all(inventory[k] == 0 for k in ("vpc", "rds", "alb", "ecs", "api", "ecr", "lab_budget")),
                name + ": cleanup")
    require(len(images) == 1 and re.fullmatch(r"sha256:[0-9a-f]{64}", next(iter(images))), "Inconsistent image")
    print("PASS archived AWS checks: 12 observations, two AZs, one image digest, four cleanups")


def offline_plans(folder):
    expected = {"foundation": 54, "migration": 55, "service": 60, "service-s2": 60,
                "service-s1-2": 61, "service-s1-3": 61, "service-recovery": 69}
    plans = {}
    for name, count in expected.items():
        file = folder / (name + ".tfplan")
        plan = json.loads(subprocess.check_output(["terraform", "show", "-json", str(file.resolve())],
                                                  cwd=ROOT / "terraform"))
        require(plan["variables"]["offline_plan"]["value"] in (True, "true"), "Use offline fixtures only")
        changes = plan["resource_changes"]
        require(len(changes) == count and all(r["change"]["actions"] == ["create"] for r in changes),
                name + ": expected a fresh plan")
        values = {r["address"]: r["change"]["after"] for r in changes}
        plans[name] = set(values)
        if name in ("foundation", "migration"):
            continue
        minimum = 3 if name in ("service-s2", "service-s1-3") else 2
        web = values["aws_ecs_service.web[0]"]
        target = values["aws_appautoscaling_target.web[0]"]
        scaling, = values["aws_appautoscaling_policy.cpu[0]"]["target_tracking_scaling_policy_configuration"]
        require(web["desired_count"] == target["min_capacity"] == minimum and target["max_capacity"] == 4
                and scaling["target_value"] == 60
                and scaling["predefined_metric_specification"][0]["predefined_metric_type"]
                == "ECSServiceAverageCPUUtilization", name + ": capacity")
        task = values['aws_ecs_task_definition.task["web"]']
        require((task["cpu"], task["memory"], web["launch_type"]) == ("512", "1024", "FARGATE"),
                name + ": task")
        insights = name.startswith("service-s1-")
        setting, = values["aws_ecs_cluster.lab"]["setting"]
        require(setting == {"name": "containerInsights", "value": "enabled" if insights else "disabled"},
                name + ": monitoring")
        if insights:
            require(values["aws_cloudwatch_log_group.performance[0]"]["retention_in_days"] == 1, name)
        require(values["aws_cloudwatch_log_group.app"]["retention_in_days"] == 7, name)
        require(request_path_matches(values), name + ": request path or health checks")
        print(f"PASS {name}: {count} creates, min={minimum}, max=4, CPU=60%, insights={insights}")
    service = plans["service"]
    addresses = "".join(address + "\n" for address in sorted(service))
    print("Service resource addresses SHA-256:", hashlib.sha256(addresses.encode()).hexdigest())
    require(plans["foundation"] < plans["migration"] < service < plans["service-recovery"], "Stage order")
    require(plans["migration"] - plans["foundation"] == {'aws_ecs_task_definition.task["migration"]'},
            "Migration must add only its task definition")
    require(service == plans["service-s2"] and plans["service-s1-2"] == plans["service-s1-3"]
            == service | {"aws_cloudwatch_log_group.performance[0]"}, "Unexpected scenario resources")


def request_path_matches(values):
    for i, tier in enumerate(("edge", "app", "db")):
        for j in range(2):
            subnet = values[f'aws_subnet.lab["{tier}-{j}"]']
            if (subnet["availability_zone_id"] != f"apse2-az{j+1}"
                    or subnet["cidr_block"] != f"10.42.{i*2+j}.0/24" or subnet["map_public_ip_on_launch"]):
                return False
    group = values["aws_lb_target_group.web"]
    check, = group["health_check"]
    alarm = values["aws_cloudwatch_metric_alarm.healthy[0]"]
    db = values["aws_db_instance.events"]
    endpoints = {v["service_name"].removeprefix("com.amazonaws.ap-southeast-2.")
                 for key, v in values.items() if key.startswith("aws_vpc_endpoint.") and v["vpc_endpoint_type"] == "Interface"}
    return (endpoints == {"ecr.api", "ecr.dkr", "logs", "secretsmanager"}
            and values["aws_vpc_endpoint.s3"]["vpc_endpoint_type"] == "Gateway"
            and values["aws_apigatewayv2_route.web"]["route_key"] == "$default"
            and values["aws_apigatewayv2_integration.web"]["connection_type"] == "VPC_LINK"
            and values["aws_lb.internal"]["internal"] and values["aws_lb_listener.web"]["port"] == 80
            and group["port"] == 8080 and check["path"] == "/ready" and check["interval"] == 5
            and check["unhealthy_threshold"] == 2 and alarm["metric_name"] == "HealthyHostCount"
            and alarm["period"] == 60 and alarm["threshold"] == 2 and alarm["statistic"] == "Minimum"
            and alarm["comparison_operator"] == "LessThanThreshold"
            and db["engine"] == "postgres" and db["allocated_storage"] == 20 and db["storage_type"] == "gp3"
            and db["multi_az"] and db["backup_retention_period"] == 1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plans", type=Path, help="Only the temporary output of scripts/check-infra.sh")
    args = parser.parse_args()
    diagrams()
    recorded_deployments()
    if args.plans:
        offline_plans(args.plans)
