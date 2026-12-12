"""Unit and sensitivity checks for the offline cost report."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from monthly_cost import CASES, estimate, inputs


class MonthlyCost(unittest.TestCase):
    def test_baseline(self):
        case = estimate(3000)
        self.assertEqual(inputs()[2:], (886, 155.478))
        self.assertEqual(case["requests"], (22 + 3 * 9 + 4 * 8) * 3000)
        self.assertEqual(case["quantities"]["endpoint_az_hour"], 4 * 2 * 730)
        self.assertAlmostEqual(case["costs"]["endpoint_az_hour"], 75.92)
        self.assertAlmostEqual(case["costs"]["db_hour"] + case["costs"]["db_gp3_gb_month"], 42.75)
        self.assertAlmostEqual(case["total"], 183.04496858)

    def test_users_are_not_bookings(self):
        for users, tasks in CASES:
            case = estimate(users, tasks)
            self.assertAlmostEqual(case["per_mau"] * users, case["total"])
            self.assertAlmostEqual(case["fixed"] + case["variable"], case["total"])
        self.assertEqual(estimate(1000)["fixed"], estimate(10000)["fixed"])
        self.assertGreater(estimate(1000)["per_mau"], estimate(10000)["per_mau"])

    def test_third_task_and_egress(self):
        two, three = estimate(3000), estimate(3000, 3)
        self.assertAlmostEqual(three["fixed"] - two["fixed"], 730 * (0.5 * 0.04856 + 0.00532))
        self.assertGreater(three["costs"]["log_gb"], two["costs"]["log_gb"])
        self.assertEqual(three["requests"], two["requests"])
        self.assertAlmostEqual(two["total"] - estimate(3000, 2, 100)["total"], two["costs"]["internet_gb"])
        self.assertAlmostEqual(two["total"] - estimate(3000, 2, 1)["total"], 0.114)

    def test_invalid_or_outside_price_tier(self):
        for args in [(0,), (-1,), (100, 1), (100, 5), (100, 2, -1), (100, 2, 101), (4_000_000,)]:
            with self.assertRaises(ValueError):
                estimate(*args)


if __name__ == "__main__":
    unittest.main()
