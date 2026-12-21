"""Largest-remainder allocation: split an integer total exactly.

``allocate(100, [1, 1, 1])`` is ``[34, 33, 33]`` -- never
``[33, 33, 33]`` with a cent quietly vanishing, and never a float
anywhere near the result.  Quotas are exact ``Fraction`` values, each
share is the floor of its quota plus at most one leftover unit, and
leftover units go to the largest fractional remainders.  Ties break
toward the larger weight, then the lower index, so the result is
deterministic and reproducible across runs and machines.

Invariants (all covered by tests, including seeded property tests):

* ``sum(allocate(t, w)) == t`` for every valid input, negative too.
* Each share differs from its exact quota by less than one unit.
* A zero weight receives exactly zero.
* ``allocate(-t, w) == [-x for x in allocate(t, w)]`` (symmetry).
"""

from __future__ import annotations

import itertools
import re
from decimal import Decimal
from fractions import Fraction
from typing import Iterable, Sequence, Union

from .errors import AllocationError
from .money import Money

Weight = Union[int, str, Decimal, Fraction]

MAX_WEIGHTS = 100_000
# Magnitude caps: exact arithmetic on a million-digit weight is a
# denial of service, not precision.  10**30 of headroom is beyond
# any real bill; beyond it we refuse loudly like everything else.
MAX_WEIGHT_DIGITS = 40
_WEIGHT_STR_RE = re.compile(r"^\+?[0-9]+(?:\.[0-9]+)?$")


def _to_fraction(weight: object, index: int) -> Fraction:
    if isinstance(weight, bool):
        raise AllocationError(f"weight {index} is a bool, not a number")
    if isinstance(weight, int):
        if weight.bit_length() > 128:
            raise AllocationError(f"weight {index} is absurdly large")
        value = Fraction(weight)
    elif isinstance(weight, Fraction):
        if (weight.numerator.bit_length() > 128
                or weight.denominator.bit_length() > 128):
            raise AllocationError(f"weight {index} is absurdly large")
        value = weight
    elif isinstance(weight, Decimal):
        if not weight.is_finite():
            raise AllocationError(f"weight {index} is not finite: {weight}")
        digits = weight.as_tuple()
        if len(digits.digits) > MAX_WEIGHT_DIGITS or abs(digits.exponent) > 30:
            raise AllocationError(f"weight {index} is absurdly large: {weight}")
        value = Fraction(weight)
    elif isinstance(weight, str):
        text = weight.strip()
        if len(text) > MAX_WEIGHT_DIGITS or not _WEIGHT_STR_RE.match(text):
            raise AllocationError(
                f"weight {index} is not a plain non-negative decimal: {weight!r}"
            )
        value = Fraction(Decimal(text))
    elif isinstance(weight, float):
        raise AllocationError(
            f"weight {index} is a float; floats are not exact, "
            "pass an int, a decimal string, Decimal or Fraction"
        )
    else:
        raise AllocationError(
            f"weight {index} has unsupported type {type(weight).__name__}"
        )
    if value < 0:
        raise AllocationError(f"weight {index} is negative: {weight!r}")
    return value


def allocate(total: int, weights: Sequence[Weight]) -> list[int]:
    """Split *total* minor units across *weights*, exactly.

    Weights may be ints, decimal strings, ``Decimal`` or ``Fraction``
    values.  Floats and bools are refused: accepting them would import
    exactly the rounding error this library exists to eliminate.
    """
    if isinstance(total, bool) or not isinstance(total, int):
        raise AllocationError(
            f"total must be an int count of minor units, got {type(total).__name__}"
        )
    if isinstance(weights, (str, bytes, bytearray, dict, set, frozenset)) \
            or not isinstance(weights, Iterable):
        raise AllocationError("weights must be a sequence of numbers")
    # Consume at most MAX_WEIGHTS + 1 items: an endless generator is
    # refused, not drained forever.
    weight_list = list(itertools.islice(weights, MAX_WEIGHTS + 1))
    if not weight_list:
        raise AllocationError("at least one weight is required")
    if len(weight_list) > MAX_WEIGHTS:
        raise AllocationError(f"at most {MAX_WEIGHTS} weights are supported")

    exact = [_to_fraction(w, i) for i, w in enumerate(weight_list)]
    weight_sum = sum(exact, Fraction(0))
    if weight_sum == 0:
        raise AllocationError("at least one weight must be positive")

    if total < 0:
        return [-share for share in allocate(-total, weight_list)]

    quotas = [Fraction(total) * w / weight_sum for w in exact]
    shares = [q.numerator // q.denominator for q in quotas]
    leftover = total - sum(shares)
    # leftover < len(weights): each fractional part is < 1, so their
    # sum (the leftover) is < the number of non-zero remainders.
    order = sorted(
        range(len(exact)),
        key=lambda i: (quotas[i] - shares[i], exact[i], -i),
        reverse=True,
    )
    for i in order[:leftover]:
        shares[i] += 1
    return shares


def allocate_money(total: Money, weights: Sequence[Weight]) -> list[Money]:
    """Split a :class:`Money` amount, preserving its currency."""
    if not isinstance(total, Money):
        raise AllocationError(f"total must be Money, got {type(total).__name__}")
    return [Money(share, total.currency) for share in allocate(total.minor, weights)]


def allocate_signed(total: int, signed_weights: Sequence[int]) -> list[int]:
    """Proportional split where weights may be negative.

    Used for tax/tip layers of a bill in which one person's subtotal
    can be negative (a refund line) while the bill total is positive.
    Same largest-remainder rule, generalised with floor division so
    every share stays within one unit of its exact quota and the
    shares still sum to *total*.  If the weights sum to zero there is
    no proportion to follow, so the total is split equally.
    """
    if isinstance(total, bool) or not isinstance(total, int):
        raise AllocationError(
            f"total must be an int count of minor units, got {type(total).__name__}"
        )
    if isinstance(signed_weights, (str, bytes, dict, set)) \
            or not isinstance(signed_weights, Iterable):
        raise AllocationError("signed weights must be a sequence of ints")
    weights = list(itertools.islice(signed_weights, MAX_WEIGHTS + 1))
    if not weights:
        raise AllocationError("at least one weight is required")
    if len(weights) > MAX_WEIGHTS:
        raise AllocationError(f"at most {MAX_WEIGHTS} weights are supported")
    if any(isinstance(w, bool) or not isinstance(w, int) for w in weights):
        raise AllocationError("signed weights must be ints")
    weight_sum = sum(weights)
    if weight_sum == 0:
        return allocate(total, [1] * len(weights))
    quotas = [Fraction(total * w, weight_sum) for w in weights]
    shares = [q.numerator // q.denominator for q in quotas]  # floor
    leftover = total - sum(shares)
    order = sorted(
        range(len(weights)),
        key=lambda i: (quotas[i] - shares[i], abs(weights[i]), -i),
        reverse=True,
    )
    for i in order[:leftover]:
        shares[i] += 1
    return shares
