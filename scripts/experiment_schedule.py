"""Generate the offline request schedule for docs/EXPERIMENTS.md. No HTTP or secrets."""

import argparse
import csv
import sys
from collections import Counter
from typing import NamedTuple


class Profile(NamedTuple):
    seconds: int
    students_per_second: int


PROFILES = {
    "normal": Profile(60, 1),
    "spread": Profile(600, 1),
    "peak": Profile(60, 10),
    "failover": Profile(180, 1),
}
STEPS = ("list", "detail", "detail", "detail", "reserve")


class Request(NamedTuple):
    offset_ms: int
    student: int
    operation: str


def schedule(profile):
    rate = profile.students_per_second * len(STEPS)
    for i in range(profile.seconds * rate):
        student, step = divmod(i, len(STEPS))
        yield Request(i * 1000 // rate, student + 1, STEPS[step])


def check(profile):
    rows = list(schedule(profile))
    per_second = Counter((row.offset_ms // 1000, row.operation) for row in rows)
    expected = Counter(STEPS)
    for second in range(profile.seconds):
        for operation, calls in expected.items():
            if per_second[second, operation] != calls * profile.students_per_second:
                raise ValueError(f"Invalid mix at second {second}: {operation}")
    bookings = [row.student for row in rows if row.operation == "reserve"]
    if bookings != list(range(1, profile.seconds * profile.students_per_second + 1)):
        raise ValueError("Every student must have exactly one reservation attempt")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", choices=PROFILES, help="Output one schedule to stdout")
    args = parser.parse_args()
    if args.csv:
        rows = check(PROFILES[args.csv])
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(Request._fields)
        writer.writerows(rows)
        return

    print("Planned traffic only. No requests sent.")
    print("profile   seconds students   GET  POST  total  RPS")
    for name, profile in PROFILES.items():
        rows = check(profile)
        writes = sum(r.operation == "reserve" for r in rows)
        students = len({r.student for r in rows})
        print(f"{name:9} {profile.seconds:7} {students:8} {len(rows)-writes:5} "
              f"{writes:5} {len(rows):6} {len(rows)/profile.seconds:4.0f}")


if __name__ == "__main__":
    main()
