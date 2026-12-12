"""Inspect Terraform's proposed state (terraform show -json PLAN), including modules."""
import argparse
import json
import sys


def resources(module):
    yield from module.get("resources", [])
    for child in module.get("child_modules", []):
        yield from resources(child)


def evaluate(plan):
    if not plan.get("format_version", "").startswith("1.") or "resource_changes" not in plan:
        raise ValueError("Expected terraform show -json output from a saved plan")
    root = plan["planned_values"]["root_module"]
    stage = plan["variables"]["stage"]["value"]
    # Terraform 1.11 preserves -var input as a string in the saved plan JSON.
    lab = plan["variables"].get("free_plan_lab", {}).get("value")
    backup_days = 1 if lab is True or lab == "true" else 7
    seen = set()
    errors = []
    for item in resources(root):
        kind, values, address = item["type"], item.get("values", {}), item["address"]
        seen.add(kind)
        if kind == "aws_db_instance":
            if values.get("publicly_accessible") is not False or values.get("storage_encrypted") is not True:
                errors.append(f"P1 {address}: database must be private and encrypted")
            if values.get("multi_az") is not True or (values.get("backup_retention_period") or 0) < backup_days:
                errors.append(f"P2 {address}: Multi-AZ and at least {backup_days} day(s) of backups required")
        if kind == "aws_lb" and values.get("internal") is not True:
            errors.append(f"P3 {address}: load balancer must be internal")
        if kind == "aws_ecs_service":
            networks = values.get("network_configuration") or []
            if len(networks) != 1 or networks[0].get("assign_public_ip") is not False:
                errors.append(f"P3 {address}: public task addresses prohibited")
        if kind == "aws_appautoscaling_target":
            minimum, maximum = values.get("min_capacity"), values.get("max_capacity")
            if minimum is None or maximum is None or not 2 <= minimum <= maximum <= 4:
                errors.append(f"P4 {address}: keep the scaling range within 2..4")
    required = {"aws_db_instance", "aws_lb"}
    if stage == "service":
        required.update({"aws_ecs_service", "aws_appautoscaling_target"})
    for kind in sorted(required - seen):
        errors.append(f"Required resource missing: {kind}")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("plan", nargs="?", type=argparse.FileType(encoding="utf-8"), default=sys.stdin)
    violations = evaluate(json.load(parser.parse_args().plan))
    print("\n".join(violations) if violations else "PASS P1 private encrypted DB / P2 Multi-AZ backup / P3 private ingress and tasks / P4 scaling limits")
    sys.exit(bool(violations))
