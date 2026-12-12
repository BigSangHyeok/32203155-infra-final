"""Check the baseline service plan in CI. No resource identifiers are logged."""
import copy
import json
import sys

from check_plan import resources


def check(plan):
    account = plan["variables"]["account_id"]["value"]
    items = list(resources(plan["planned_values"]["root_module"]))
    roles = {r["address"]: r["values"] for r in items if r["type"] == "aws_iam_role"}
    if set(roles) != {'aws_iam_role.execution["web"]', 'aws_iam_role.execution["migration"]',
                      "aws_iam_role.runtime"}:
        raise ValueError("Unexpected role set")
    for role in roles.values():
        statements = json.loads(role["assume_role_policy"])["Statement"]
        if statements != [{
            "Effect": "Allow", "Action": "sts:AssumeRole",
            "Principal": {"Service": "ecs-tasks.amazonaws.com"},
            "Condition": {"StringEquals": {"aws:SourceAccount": account},
                          "ArnLike": {"aws:SourceArn": f"arn:aws:ecs:ap-southeast-2:{account}:*"}},
        }]:
            raise ValueError("Unexpected ECS trust")

    ports = {"link_lb": 80, "lb_app": 8080, "app_db": 5432, "app_cloud": 443}
    incoming = {r["address"]: r["values"] for r in items
                if r["type"] == "aws_vpc_security_group_ingress_rule"}
    expected = {f'aws_vpc_security_group_ingress_rule.flow["{k}"]': n for k, n in ports.items()}
    if set(incoming) != set(expected):
        raise ValueError("Unexpected ingress rules")
    for addr, rule in incoming.items():
        if (rule["ip_protocol"] != "tcp" or rule["from_port"] != expected[addr]
                or rule["to_port"] != expected[addr] or rule.get("cidr_ipv4") or rule.get("cidr_ipv6")
                or rule.get("prefix_list_id")):
            raise ValueError("Unexpected ingress scope")
    for item in items:
        kind, values = item["type"], item.get("values", {})
        if (kind in {"aws_security_group_rule", "aws_internet_gateway", "aws_nat_gateway"}
                or (kind == "aws_security_group" and values.get("ingress"))
                or (kind == "aws_subnet" and values.get("map_public_ip_on_launch") is not False)):
            raise ValueError("Unexpected network path")


if __name__ == "__main__":
    plan = json.load(sys.stdin)
    check(plan)
    print("PASS baseline: three ECS trust policies, four TCP ingress rules, private subnets")
    for kind, reason in [("aws_iam_role", "Unexpected ECS trust"),
                         ("aws_vpc_security_group_ingress_rule", "Unexpected ingress scope")]:
        candidate = copy.deepcopy(plan)
        items = resources(candidate["planned_values"]["root_module"])
        values = next(x["values"] for x in items if x["type"] == kind)
        if kind == "aws_iam_role":
            trust = json.loads(values["assume_role_policy"])
            del trust["Statement"][0]["Condition"]
            values["assume_role_policy"] = json.dumps(trust)
        else:
            values["cidr_ipv4"] = "0.0.0.0/0"
        try:
            check(candidate)
        except ValueError as error:
            if str(error) != reason:
                raise
            print("PASS rejected:", reason)
        else:
            raise AssertionError("Invalid change accepted")
