"""Bill tests: layer arithmetic verified by hand, schema hostility."""

import copy
import random
import unittest
from fractions import Fraction

from sisa import BillError, split_bill
from sisa.bill import round_fraction

EXAMPLE = {
    "currency": "USD",
    "participants": ["Ana", "Ben", "Citra"],
    "items": [
        {"name": "Shared platter", "price": "24.00",
         "assignees": ["Ana", "Ben", "Citra"]},
        {"name": "Ana's ramen", "price": "16.50", "assignees": ["Ana"]},
        {"name": "Ben's burger", "price": "14.25", "assignees": ["Ben"]},
        {"name": "Citra's salad", "price": "11.75", "assignees": ["Citra"]},
        {"name": "Iced teas", "price": "4.00", "qty": 3,
         "assignees": ["Ana", "Ben", "Citra"]},
        {"name": "Loyalty credit", "price": "-5.00",
         "assignees": ["Ana", "Ben", "Citra"]},
    ],
    "discount": {"rate": "10%"},
    "tax_rate": "8.875%",
    "tip": {"rate": "15%", "basis": "pre_tax"},
    "rounding": "half_even",
}


class WorkedExample(unittest.TestCase):
    """Hand-checked: subtotal 7350, discount 735, taxable 6615,
    tax round(6615*8.875%)=round(587.08)=587,
    tip round(6615*15%)=round(992.25)=992, grand 8194."""

    def test_totals(self):
        result = split_bill(copy.deepcopy(EXAMPLE))
        self.assertEqual(result["subtotal"]["minor"], 7350)
        self.assertEqual(result["discount"]["minor"], 735)
        self.assertEqual(result["tax"]["minor"], 587)
        self.assertEqual(result["tip"]["minor"], 992)
        self.assertEqual(result["grand_total"]["minor"], 8194)
        self.assertEqual(result["grand_total"]["formatted"], "$81.94")

    def test_people_sum_to_grand_total(self):
        result = split_bill(copy.deepcopy(EXAMPLE))
        totals = [p["total"] for p in result["people"]]
        self.assertEqual(totals, [2991, 2740, 2463])
        self.assertEqual(sum(totals), result["grand_total"]["minor"])
        for layer in ("subtotal", "discount", "tax", "tip"):
            self.assertEqual(
                sum(p[layer] for p in result["people"]),
                result[layer]["minor"], layer,
            )


class LayerRules(unittest.TestCase):
    def bill(self, **overrides):
        base = {
            "participants": ["A", "B"],
            "items": [{"name": "x", "price": "10.00"}],
        }
        base.update(overrides)
        return base

    def test_defaults_split_everything_equally(self):
        result = split_bill(self.bill())
        self.assertEqual([p["total"] for p in result["people"]], [500, 500])

    def test_weights_and_qty(self):
        result = split_bill(self.bill(items=[
            {"name": "wine", "price": "30.00", "qty": 2,
             "weights": {"A": 2, "B": 1}},
        ]))
        self.assertEqual([p["total"] for p in result["people"]], [4000, 2000])

    def test_fixed_discount_and_tip(self):
        result = split_bill(self.bill(
            discount={"amount": "1.00"}, tip={"amount": "2.00"}))
        self.assertEqual(result["grand_total"]["minor"], 1100)
        self.assertEqual([p["total"] for p in result["people"]], [550, 550])

    def test_tip_basis_post_tax(self):
        pre = split_bill(self.bill(tax_rate="10%",
                                   tip={"rate": "10%", "basis": "pre_tax"}))
        post = split_bill(self.bill(tax_rate="10%",
                                    tip={"rate": "10%", "basis": "post_tax"}))
        self.assertEqual(pre["tip"]["minor"], 100)
        self.assertEqual(post["tip"]["minor"], 110)

    def test_int_price_is_minor_units(self):
        result = split_bill(self.bill(items=[{"name": "x", "price": 999}]))
        self.assertEqual(result["grand_total"]["minor"], 999)
        self.assertEqual([p["total"] for p in result["people"]], [500, 499])

    def test_refund_line_and_negative_subtotal_person(self):
        result = split_bill({
            "participants": ["A", "B"],
            "items": [
                {"name": "meal", "price": "20.00", "assignees": ["A"]},
                {"name": "refund", "price": "-30.00", "assignees": ["B"]},
            ],
            "tax_rate": "10%",
        })
        # Taxable -1000, tax -100, split in proportion 2000 : -3000.
        self.assertEqual(result["tax"]["minor"], -100)
        self.assertEqual([p["tax"] for p in result["people"]], [200, -300])
        self.assertEqual(sum(p["total"] for p in result["people"]), -1100)

    def test_zero_subtotal_person_pays_no_tax_or_tip(self):
        result = split_bill({
            "participants": ["A", "B"],
            "items": [{"name": "meal", "price": "10.01", "assignees": ["A"]}],
            "tax_rate": "10%", "tip": {"rate": "20%"},
        })
        self.assertEqual(result["people"][1]["total"], 0)

    def test_rounding_modes_change_the_layer_total(self):
        # 5% of 1050 = 52.5 exactly: the tie is the whole point.
        for mode, expected in (("half_even", 52), ("half_up", 53),
                               ("down", 52), ("up", 53),
                               ("floor", 52), ("ceiling", 53)):
            result = split_bill(self.bill(
                items=[{"name": "x", "price": "10.50"}],
                tax_rate="5%", rounding=mode))
            self.assertEqual(result["tax"]["minor"], expected, mode)


class Rounding(unittest.TestCase):
    def test_negative_ties(self):
        self.assertEqual(round_fraction(Fraction(-5, 2), "half_even"), -2)
        self.assertEqual(round_fraction(Fraction(-5, 2), "half_up"), -3)
        self.assertEqual(round_fraction(Fraction(-5, 2), "down"), -2)
        self.assertEqual(round_fraction(Fraction(-5, 2), "up"), -3)
        self.assertEqual(round_fraction(Fraction(-5, 2), "floor"), -3)
        self.assertEqual(round_fraction(Fraction(-5, 2), "ceiling"), -2)

    def test_unknown_mode(self):
        with self.assertRaises(BillError):
            round_fraction(Fraction(1, 2), "bankers-ish")


class SchemaHostility(unittest.TestCase):
    def refuse(self, bill):
        with self.assertRaises(BillError, msg=repr(bill)[:120]):
            split_bill(bill)

    def test_structural_refusals(self):
        good = {"participants": ["A"],
                "items": [{"name": "x", "price": "1.00"}]}
        self.refuse({**good, "surprise": 1})
        self.refuse({**good, "participants": []})
        self.refuse({**good, "participants": ["A", "A"]})
        self.refuse({**good, "participants": [""]})
        self.refuse({**good, "participants": [42]})
        self.refuse({**good, "items": []})
        self.refuse({**good, "currency": "XXX"})
        self.refuse({**good, "rounding": "whatever"})

    def test_item_refusals(self):
        base = {"participants": ["A", "B"]}
        for item in (
            {"name": "x"},                                  # no price
            {"name": "x", "price": 1.5},                    # float price
            {"name": "x", "price": True},
            {"name": "x", "price": "1.2345"},               # excess precision
            {"name": "x", "price": "1.00", "qty": 0},
            {"name": "x", "price": "1.00", "qty": 1.5},
            {"name": "x", "price": "1.00", "assignees": ["Zoe"]},
            {"name": "x", "price": "1.00", "assignees": ["A", "A"]},
            {"name": "x", "price": "1.00", "assignees": []},
            {"name": "x", "price": "1.00", "weights": {"A": 0, "B": 0}},
            {"name": "x", "price": "1.00", "weights": {"A": -1}},
            {"name": "x", "price": "1.00", "assignees": ["A"],
             "weights": {"A": 1}},
            {"name": "", "price": "1.00"},
            {"name": "x", "price": "1.00", "note": "hi"},
        ):
            self.refuse({**base, "items": [item]})

    def test_layer_refusals(self):
        base = {"participants": ["A"],
                "items": [{"name": "x", "price": "10.00"}]}
        self.refuse({**base, "discount": {"amount": "10.01"}})   # > subtotal
        self.refuse({**base, "discount": {"rate": "101%"}})
        self.refuse({**base, "discount": {"amount": "-1.00"}})
        self.refuse({**base, "discount": {}})
        self.refuse({**base, "discount": {"amount": "1.00", "rate": "5%"}})
        self.refuse({**base, "tax_rate": "8.875"})               # missing %
        self.refuse({**base, "tax_rate": 8.875})                 # float rate
        self.refuse({**base, "tip": {"rate": "15%", "basis": "whenever"}})
        self.refuse({**base, "tip": {"amount": "-2.00"}})


class RandomBills(unittest.TestCase):
    def test_layer_invariants_hold(self):
        rng = random.Random(20261221)
        for _ in range(500):
            people = [f"P{i}" for i in range(rng.randint(1, 6))]
            items = []
            for j in range(rng.randint(1, 8)):
                assignees = rng.sample(people, rng.randint(1, len(people)))
                cents = rng.randint(-2000, 20000)
                items.append({
                    "name": f"item{j}",
                    "price": f"{cents // 100}.{abs(cents) % 100:02d}"
                             if cents >= 0 else
                             f"-{abs(cents) // 100}.{abs(cents) % 100:02d}",
                    "qty": rng.randint(1, 3),
                    "assignees": assignees,
                })
            bill = {"participants": people, "items": items,
                    "tax_rate": f"{rng.randint(0, 25)}%",
                    "tip": {"rate": f"{rng.randint(0, 30)}%"}}
            result = split_bill(bill)
            self.assertEqual(
                sum(p["total"] for p in result["people"]),
                result["grand_total"]["minor"])
            for layer in ("subtotal", "tax", "tip"):
                self.assertEqual(
                    sum(p[layer] for p in result["people"]),
                    result[layer]["minor"], layer)
            for p in result["people"]:
                self.assertEqual(
                    p["total"],
                    p["subtotal"] - p["discount"] + p["tax"] + p["tip"])


if __name__ == "__main__":
    unittest.main()


class HardeningRegressions(unittest.TestCase):
    """Schema/DoS cases found by adversarial fuzzing."""

    def bill(self, **over):
        base = {"participants": ["Ana", "Ben"],
                "items": [{"name": "Pizza", "price": "10.00"}]}
        base.update(over)
        return base

    def test_unhashable_assignees_are_bill_error_not_type_error(self):
        bad = self.bill(items=[{"name": "X", "price": "1.00",
                                "assignees": [["Ana"]]}])
        with self.assertRaises(BillError):
            split_bill(bad)

    def test_absurd_rates_refused(self):
        for rate in ("9" * 5000 + "%", "100000%", "1001%"):
            with self.assertRaises(BillError, msg=rate[:20]):
                split_bill(self.bill(tax_rate=rate))

    def test_discount_basis_is_not_silently_ignored(self):
        with self.assertRaises(BillError):
            split_bill(self.bill(discount={"rate": "10%", "basis": "whenever"}))

    def test_fixed_tip_follows_consumption_when_taxable_nets_zero(self):
        # 100% discount: Ben ate nothing, so Ben tips nothing.
        result = split_bill({
            "participants": ["Ana", "Ben"],
            "items": [{"name": "Meal", "price": "10.00", "assignees": ["Ana"]}],
            "discount": {"rate": "100%"},
            "tip": {"amount": "3.00"},
        })
        self.assertEqual([p["tip"] for p in result["people"]], [300, 0])
        # Refund cancelling a meal: tip follows the subtotal signs,
        # and the person who consumed nothing stays out of it.
        result = split_bill({
            "participants": ["Ana", "Ben", "Citra"],
            "items": [{"name": "Meal", "price": "10.00", "assignees": ["Ana"]},
                      {"name": "Refund", "price": "-10.00", "assignees": ["Ben"]}],
            "tip": {"amount": "3.00"},
        })
        tips = [p["tip"] for p in result["people"]]
        self.assertEqual(sum(tips), 300)
        self.assertEqual(tips[2], 0)

    def test_round_fraction_rejects_float(self):
        with self.assertRaises(BillError):
            round_fraction(1.5)  # type: ignore[arg-type]
