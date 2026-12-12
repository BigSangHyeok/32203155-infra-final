"""Reprice the Sydney course deployment offline, using the published S2 evidence."""
import argparse
import csv
import io
import json
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[1] / "evidence"
COST = ROOT / "cost"
S2 = ROOT / "s2"
GB = 1024 ** 3
HOURS = 730
CASES = [(1000, 2), (3000, 2), (10000, 2), (3000, 3)]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inputs():
    prices = {**read(S2 / "rates.json"), **read(COST / "extra-rates.json")}
    for key, entry in prices.items():
        expected = (f"https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/"
                    f"{entry['service']}/{entry['version']}/ap-southeast-2/index.json")
        if entry["url"] != expected or not entry["usage"].startswith("APS2-") or entry["usd"] <= 0:
            raise ValueError(f"Invalid Sydney rate: {key}")
    with (S2 / "comparison.csv").open(encoding="utf-8", newline="") as stream:
        trials = [row for row in csv.DictReader(stream) if row["run"] in {"A1", "A2", "A3"}]
    bundle = read(COST / "bundle.json")
    if ([r["run"] for r in trials] != ["A1", "A2", "A3"]
            or any(int(r["tasks"]) != 2 or int(r["sent"]) != 3000 for r in trials)
            or bundle["image_commit"] != read(S2 / "deployment.json")["image_commit"]):
        raise ValueError("Expected the two-task S2 baseline and its image")
    def size(key):
        return median(int(r[key]) / int(r["sent"]) for r in trials)

    return {k: v["usd"] for k, v in prices.items()}, bundle, size("response_bytes"), size("app_log_bytes")


def estimate(mau, tasks=2, free_egress_gb=0):
    """Gross USD by default. Optional remaining egress allowance affects only outbound traffic."""
    if mau <= 0 or tasks not in (2, 3, 4) or not 0 <= free_egress_gb <= 100:
        raise ValueError("Use positive MAU, 2–4 tasks and 0–100 GB remaining egress allowance")
    rates, bundle, response_bytes, log_bytes = inputs()
    browser = read(COST / "browser.json")
    if browser["image_commit"] != bundle["image_commit"]:
        raise ValueError("Browser and image measurements differ")
    # The eight API calls already include the two that load the home page.
    visits = 4

    def static(field):
        return sum(count * entry[field] for state, count in (("cold", 1), ("warm", visits - 1))
                   for kind, entry in browser[state].items() if kind != "api")

    api = mau * visits * 8
    requests = api + mau * static("network")
    # Warm HTML sent each time. Photos revalidate with no body. Include 512 B of response headers.
    transfer = (mau * static("body_bytes") + api * response_bytes + requests * 512) / GB
    if requests > 300_000_000 or transfer > 10240:
        raise ValueError("Volume outside the first price tiers")

    # /ready bypasses API Gateway but the app logs every ALB probe.
    probes = 2 * tasks * HOURS * 3600 / 5
    log_gb = (requests * (log_bytes + 26) + probes * 200) / GB
    # Uniform traffic approximation. One connection/request, 10 s lifetime, one default rule.
    processed_gb = transfer + requests * 1024 / GB
    lcu_hours = max(processed_gb, requests / (25 * 3600), requests * 10 / (3000 * 3600))
    # Half of DB exchanges cross AZs, at 4 KiB round trip.
    regional_gb = (api + probes) * 0.5 * 4096 / GB
    quantities = {
        "endpoint_az_hour": HOURS * 4 * 2,
        "fargate_vcpu": HOURS * tasks * 0.5,
        "fargate_gb": HOURS * tasks,
        "db_hour": HOURS,
        "db_gp3_gb_month": 20,
        "alb_hour": HOURS,
        "secret_month": 3,
        "alarm_month": 3,
        "ecr_gb_month": bundle["layer_bytes"] / GB,
        "s3_gb_month": 0.1,
    }
    fixed = sum(value * rates[key] for key, value in quantities.items())
    quantities.update({
        "http_request": requests,
        "internet_gb": max(0, transfer - free_egress_gb),
        "alb_lcu_hour": lcu_hours,
        "log_gb": log_gb,
        "log_store_gb_month": log_gb * (7 * 24 / HOURS),
        "endpoint_gb": log_gb + 0.01,
        "regional_gb": regional_gb,
        "secret_call": 100,
        "s3_put": 100,
        "s3_get": 1000,
    })
    if quantities.keys() != rates.keys():
        raise ValueError("Every rate must be accounted for exactly once")
    costs = {k: v * rates[k] for k, v in quantities.items()}
    total = sum(costs.values())
    return {"mau": mau, "tasks": tasks, "requests": requests, "egress_gb": transfer,
            "fixed": fixed, "variable": total - fixed, "total": total, "per_mau": total / mau,
            "quantities": quantities, "costs": costs}


def table(cases):
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["metric", "unit", *(f"{c['mau']}_mau_{c['tasks']}_tasks" for c in cases)])
    for key, unit in [("requests", "calls"), ("egress_gb", "GB"), ("fixed", "USD"),
                      ("variable", "USD"), ("total", "USD"), ("per_mau", "USD/MAU")]:
        writer.writerow([key, unit, *(f"{c[key]:.8f}" for c in cases)])
    for key in cases[0]["costs"]:
        writer.writerow([key, "USD", *(f"{c['costs'][key]:.8f}" for c in cases)])
    return output.getvalue()


def chart(case):
    cost = case["costs"]
    fargate = cost["fargate_vcpu"] + cost["fargate_gb"]
    database = cost["db_hour"] + cost["db_gp3_gb_month"]
    other = case["fixed"] - cost["endpoint_az_hour"] - fargate - database - cost["alb_hour"]
    parts = [("VPC 인터페이스 엔드포인트", cost["endpoint_az_hour"]), ("웹 태스크 · Fargate", fargate),
             ("Multi-AZ DB · gp3", database), ("내부 ALB 기본료", cost["alb_hour"]),
             ("기타 고정비", other), ("사용량 비용", case["variable"])]
    total = case["total"]
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1100" height="462" viewBox="0 0 1100 462" '
           'role="img" aria-label="시드니 월간 인프라 비용 항목별 추정액과 비중">',
           '<rect width="1100" height="462" fill="white"/>',
           '<g font-family="Malgun Gothic, Noto Sans KR, Arial, sans-serif">']

    def label(x, y, value, size=20, color="#142f50", weight=400, anchor="start"):
        svg.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
                   f'text-anchor="{anchor}">{value}</text>')

    label(34, 43, "시드니 월간 인프라 비용", 28, weight=700)
    label(34, 79, f'월간 활성 사용자 {case["mau"]:,}명  ·  웹 {case["tasks"]}개  ·  월 {HOURS}시간', 18, "#47627d")
    label(1064, 44, f"월 {total:.2f} USD", 29, "#164cd6", 700, "end")
    label(1064, 79, f'1명당 {case["per_mau"]:.4f} USD', 18, "#47627d", anchor="end")
    svg.append('<path d="M34 101H1066 M34 395H1066" stroke="#cdd9e5"/>')
    for i, (title, value) in enumerate(parts):
        y = 139 + i * 46
        fill = "#2157da" if i == 0 else "#08796d" if i == 5 else "#6189c9"
        label(34, y, title, 19)
        svg.append(f'<rect x="316" y="{y-16}" width="510" height="17" rx="3" fill="#edf2f9"/>')
        svg.append(f'<rect x="316" y="{y-16}" width="{510*value/parts[0][1]:.2f}" height="17" rx="3" fill="{fill}"/>')
        label(945, y, f"{value:.2f}", 20, weight=700, anchor="end")
        label(1064, y, f"{value/total:.1%}", 19, "#47627d", anchor="end")
    label(34, 435, f'고정비 비중 {case["fixed"]/total:.1%}', 20, weight=700)
    label(1064, 435, "무료 한도·크레딧·세금 적용 전  /  합계는 반올림 전 금액 기준", 17, "#47627d", anchor="end")
    return "\n".join(svg + ["</g></svg>", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare all published scenarios")
    mode.add_argument("--write", action="store_true", help="refresh the offline CSV and chart")
    mode.add_argument("--mau", type=int, help="monthly unique active users")
    parser.add_argument("--tasks", type=int, choices=(2, 3, 4), default=2)
    parser.add_argument("--free-egress-gb", type=float, default=0)
    args = parser.parse_args()
    if args.mau is None and (args.tasks != 2 or args.free_egress_gb != 0):
        parser.error("--tasks and --free-egress-gb require --mau")
    if args.mau is not None:
        try:
            case = estimate(args.mau, args.tasks, args.free_egress_gb)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps(case, indent=2))
        return
    cases = [estimate(mau, tasks) for mau, tasks in CASES]
    for case in cases:
        print("{mau:5} MAU | {tasks} tasks | {requests:7} calls | "
              "${total:.2f}/month | ${per_mau:.4f}/user".format(**case))
    for path, expected in [(COST / "monthly.csv", table(cases)), (COST / "monthly.svg", chart(cases[1]))]:
        if args.write:
            path.write_text(expected, encoding="utf-8", newline="")
        if args.check and path.read_text(encoding="utf-8") != expected:
            raise SystemExit(f"Monthly estimate differs from {path.name}")
    if args.check:
        print("PASS Sydney monthly costs: 20 prices, 4 scenarios")


if __name__ == "__main__":
    main()
