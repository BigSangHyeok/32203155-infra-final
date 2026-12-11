"""Run negative controls against a copy of an actual full-service plan."""
import copy
import json
import sys
from check_plan import evaluate, resources

plan = json.load(sys.stdin)
assert not evaluate(plan)
cases = [
    ("P1", "aws_db_instance", "publicly_accessible", True),
    ("P1", "aws_db_instance", "storage_encrypted", False),
    ("P2", "aws_db_instance", "multi_az", False),
    ("P2", "aws_db_instance", "backup_retention_period", 1),
    ("P3", "aws_lb", "internal", False),
    ("P3", "aws_ecs_service", "network_configuration", [{"assign_public_ip": True}]),
    ("P4", "aws_appautoscaling_target", "max_capacity", 20),
]
for rule, kind, key, value in cases:
    candidate = copy.deepcopy(plan)
    item = next(r for r in resources(candidate["planned_values"]["root_module"]) if r["type"] == kind)
    item["values"][key] = value
    assert any(msg.startswith(rule) for msg in evaluate(candidate)), (rule, key)
    print(f"PASS {rule}: rejected {kind}.{key}={value}")
