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
    ("P2", "aws_db_instance", "backup_retention_period", 0),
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

# A saved plan can retain a string for an explicit -var or TF_VAR_ input.
for lab, days, allowed in [(True, 1, True), ("true", 1, True), (False, 1, False),
                           ("false", 1, False), (False, 7, True), ("false", 7, True)]:
    candidate = copy.deepcopy(plan)
    candidate["variables"]["free_plan_lab"] = {"value": lab}
    db = next(r for r in resources(candidate["planned_values"]["root_module"]) if r["type"] == "aws_db_instance")
    db["values"]["backup_retention_period"] = days
    errors = evaluate(candidate)
    if allowed:
        assert not errors, (lab, days, errors)
    else:
        assert any(msg.startswith("P2 ") for msg in errors), (lab, days, errors)
print("PASS P2: boolean and string inputs enforce 1 day in the free lab and 7 days otherwise")

# Reconstruct a missing values object without publishing a live Terraform plan.
candidate = copy.deepcopy(plan)
root = candidate["planned_values"]["root_module"]
root["resources"].append({"type": "terraform_data", "address": "terraform_data.pending"})
assert not evaluate(candidate)
db = next(r for r in resources(root) if r["type"] == "aws_db_instance")
del db["values"]
assert {msg.split()[0] for msg in evaluate(candidate)} == {"P1", "P2"}
print("PASS missing values: unrelated object accepted, missing DB controls rejected by P1 and P2")
