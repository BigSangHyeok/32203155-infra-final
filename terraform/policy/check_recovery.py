"""Validate the dedicated point-in-time recovery plan before applying it."""
import json
import sys

from check_plan import evaluate

ALLOWED = {
    "aws_db_instance.recovery[0]", "aws_ecs_task_definition.recovery[0]",
    'aws_security_group.recovery["copy"]', 'aws_security_group.recovery["probe"]',
    "aws_vpc_security_group_egress_rule.recovery_layers[0]",
    *(f'aws_vpc_security_group_{direction}_rule.recovery["{tier}"]'
      for direction in ("ingress", "egress") for tier in ("copy", "endpoint")),
}


def check(plan):
    violations = evaluate(plan)
    if violations:
        raise ValueError(violations)
    inputs = plan["variables"]
    recovery = inputs["recovery"]["value"]
    changes = {item["address"]: item["change"] for item in plan["resource_changes"]}
    actual = {k: v["actions"] for k, v in changes.items() if v["actions"] != ["no-op"]}
    offline = inputs["offline_plan"]["value"] in (True, "true")
    if not offline and set(actual) != ALLOWED:
        raise ValueError("Recovery may only add the nine isolated drill resources")
    if not ALLOWED <= set(actual) or any(x != ["create"] for x in actual.values()):
        raise ValueError("No updates, replacements or deletions allowed")
    src = changes["aws_db_instance.events"]
    target = changes["aws_db_instance.recovery[0]"]["after"]
    point, = target["restore_to_point_in_time"]
    source_id = src["after"]["identifier"]
    if not offline and src["actions"] != ["no-op"]:
        raise ValueError("Source database must remain unchanged")
    if (point.get("source_db_instance_identifier") != source_id or target["identifier"] != source_id+"-recovery"
            or point.get("use_latest_restorable_time") or point.get("restore_time") != recovery["restore_time"]
            or not point.get("restore_time") or target.get("snapshot_identifier")):
        raise ValueError("Wrong recovery source, destination or frozen timestamp")
    print("PASS fixed recovery point, distinct target, isolated additions and no replacement")


if __name__ == "__main__":
    check(json.load(sys.stdin))
