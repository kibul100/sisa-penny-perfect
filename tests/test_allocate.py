"""Allocation tests: exactness invariants, ties, hostile weights."""

import random
import unittest
from decimal import Decimal
from fractions import Fraction

from sisa import AllocationError, Money, allocate, allocate_money
from sisa.allocate import allocate_signed


class KnownSplits(unittest.TestCase):
    def test_equal_split_leftover_to_first(self):
        self.assertEqual(allocate(100, [1, 1, 1]), [34, 33, 33])
        self.assertEqual(allocate(101, [1, 1, 1]), [34, 34, 33])
        self.assertEqual(allocate(2, [1, 1, 1]), [1, 1, 0])

    def test_weighted_split(self):
        self.assertEqual(allocate(1000, [1, 2, 7]), [100, 200, 700])
        self.assertEqual(allocate(100, [2, 1]), [67, 33])
        self.assertEqual(allocate(100, ["0.1", "0.2", "0.7"]), [10, 20, 70])
        self.assertEqual(allocate(100, [Decimal("1.5"), Fraction(1, 2)]), [75, 25])

    def test_tie_breaks_by_weight_then_index(self):
        # Quotas 2.5 / 7.5: equal remainders, larger weight wins.
        self.assertEqual(allocate(10, [1, 3]), [2, 8])
        # Equal remainders and weights: lower index wins.
        self.assertEqual(allocate(3, [1, 1]), [2, 1])

    def test_zero_weight_gets_zero(self):
        self.assertEqual(allocate(100, [0, 1, 0]), [0, 100, 0])
        self.assertEqual(allocate(1, [0, 1, 1]), [0, 1, 0])

    def test_negative_total_is_symmetric(self):
        self.assertEqual(allocate(-100, [1, 1, 1]), [-34, -33, -33])
        self.assertEqual(allocate(0, [1, 2]), [0, 0])

    def test_huge_total_exact(self):
        total = 10**40
        shares = allocate(total, [1, 1, 1])
        self.assertEqual(sum(shares), total)
        self.assertEqual(shares[0] - shares[1], 1)

    def test_allocate_money_keeps_currency(self):
        shares = allocate_money(Money(100, "EUR"), [1, 1, 1])
        self.assertEqual([s.minor for s in shares], [34, 33, 33])
        self.assertTrue(all(s.currency == "EUR" for s in shares))


class Refusals(unittest.TestCase):
    def test_bad_weights(self):
        for weights in ([], [0, 0], [-1, 2], [1.5, 1], [True, 1],
                        [None, 1], ["1e2", 1], ["-1", 2], [Decimal("NaN"), 1],
                        [Decimal("Infinity"), 1], "111", None):
            with self.assertRaises(AllocationError, msg=repr(weights)):
                allocate(100, weights)  # type: ignore[arg-type]

    def test_bad_total(self):
        for total in (100.0, True, "100", None):
            with self.assertRaises(AllocationError):
                allocate(total, [1, 1])  # type: ignore[arg-type]


class Invariants(unittest.TestCase):
    def test_seeded_property_sweep(self):
        rng = random.Random(20261221)
        for _ in range(2000):
            n = rng.randint(1, 12)
            weights = [rng.randint(0, 50) for _ in range(n)]
            if not any(weights):
                weights[0] = 1
            total = rng.randint(-100000, 100000)
            shares = allocate(total, weights)
            self.assertEqual(sum(shares), total)
            weight_sum = sum(weights)
            for share, weight in zip(shares, weights):
                if weight == 0:
                    self.assertEqual(share, 0)
                quota = Fraction(abs(total) * weight, weight_sum)
                self.assertLess(abs(abs(share) - quota), 1)
            self.assertEqual(allocate(-total, weights), [-s for s in shares])


class SignedAllocation(unittest.TestCase):
    def test_negative_weight_layer(self):
        shares = allocate_signed(100, [300, -100, 0])
        self.assertEqual(shares, [150, -50, 0])

    def test_zero_sum_weights_split_equally(self):
        self.assertEqual(allocate_signed(100, [50, -50]), [50, 50])
        self.assertEqual(allocate_signed(101, [0, 0]), [51, 50])

    def test_signed_invariants(self):
        rng = random.Random(7)
        for _ in range(1000):
            weights = [rng.randint(-500, 500) for _ in range(rng.randint(1, 8))]
            total = rng.randint(-10000, 10000)
            shares = allocate_signed(total, weights)
            self.assertEqual(sum(shares), total)
            if sum(weights):
                for share, weight in zip(shares, weights):
                    quota = Fraction(total * weight, sum(weights))
                    self.assertLess(abs(share - quota), 1)


if __name__ == "__main__":
    unittest.main()


class HardeningRegressions(unittest.TestCase):
    """Magnitude/DoS cases found by adversarial fuzzing."""

    def test_absurd_weights_refused_not_computed(self):
        for weights in (["9" * 100_000, "1"], [Decimal("1e1000000"), 1],
                        [10**100, 1], [Fraction(1, 10**100), 1],
                        ["١٢", "1"]):  # non-ASCII digits in a weight
            with self.assertRaises(AllocationError, msg=repr(weights)[:40]):
                allocate(100, weights)

    def test_containers_that_are_not_sequences_refused(self):
        for weights in ({"1": 999, "2": 1}, {1, 2}, b"\x01\x02"):
            with self.assertRaises(AllocationError, msg=repr(weights)):
                allocate(100, weights)  # type: ignore[arg-type]

    def test_endless_generator_refused_not_drained(self):
        import itertools
        with self.assertRaises(AllocationError):
            allocate(100, itertools.repeat(1))

    def test_signed_validation(self):
        for total, weights in ((100.0, [1, 1]), (True, [1, 1]),
                               (100, None), (100, [1, True])):
            with self.assertRaises(AllocationError, msg=repr((total, weights))):
                allocate_signed(total, weights)  # type: ignore[arg-type]
