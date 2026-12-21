"""Layered bill splitting where every layer sums exactly.

A bill is built in layers -- items, then discount, then tax, then
tip.  Each layer's total is rounded exactly once (with a named
rounding mode, from an exact rational), then distributed across
people with largest-remainder allocation.  The result therefore
satisfies, for every bill, in integer minor units:

    sum(per-person totals) == grand total
    grand total == subtotal - discount + tax + tip

and every person's share of every layer is within one minor unit of
their exact proportional quota.  No layer ever invents or loses a
cent to make the columns add up, because the columns add up by
construction.

Input is a plain dict (the CLI reads it as JSON).  Validation is
strict: unknown keys, wrong types, duplicate participants, unknown
assignees and float prices are all errors with the offending field
named.  Prices are strings parsed by :func:`sisa.parse_money`, so
``"1.234,56"`` works and ``12.5`` (a float) is refused.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

from .allocate import allocate, allocate_signed
from .errors import BillError, SisaError
from .money import Money, format_money, minor_units, parse_money

ROUNDING_MODES = ("half_even", "half_up", "down", "up", "floor", "ceiling")
MAX_PARTICIPANTS = 10_000
MAX_ITEMS = 10_000
MAX_QTY = 1_000_000

_RATE_RE = re.compile(r"^([0-9]+(?:\.[0-9]+)?)%$")
MAX_RATE_PERCENT = 1000  # 1000% tax/tip/discount is already absurd
MAX_RATE_CHARS = 32


def round_fraction(value: Fraction, mode: str = "half_even") -> int:
    """Round an exact rational to an integer with a named mode.

    ``half_up`` breaks ties away from zero; ``down`` truncates toward
    zero; ``up`` rounds away from zero.  The mode is part of the bill
    document, so two runs of the same bill always agree.
    """
    if mode not in ROUNDING_MODES:
        raise BillError(f"rounding must be one of {ROUNDING_MODES}, got {mode!r}")
    if isinstance(value, bool) or not isinstance(value, (Fraction, int)):
        raise BillError(
            f"value must be an exact Fraction or int, got {type(value).__name__}"
        )
    value = Fraction(value)
    floor = value.numerator // value.denominator
    frac = value - floor
    if frac == 0 or mode == "floor":
        return floor
    if mode == "ceiling":
        return floor + 1
    if mode == "down":  # toward zero
        return floor if value >= 0 else floor + 1
    if mode == "up":  # away from zero
        return floor + 1 if value >= 0 else floor
    if frac > Fraction(1, 2):
        return floor + 1
    if frac < Fraction(1, 2):
        return floor
    # Exact tie.
    if mode == "half_up":
        return floor + 1 if value >= 0 else floor
    return floor if floor % 2 == 0 else floor + 1  # half_even


def _require_keys(obj: Any, allowed: set[str], where: str) -> dict:
    if not isinstance(obj, dict):
        raise BillError(f"{where} must be an object, got {type(obj).__name__}")
    unknown = set(obj) - allowed
    if unknown:
        raise BillError(f"{where} has unknown field(s): {sorted(unknown)}")
    return obj


def _parse_rate(value: Any, where: str) -> Fraction:
    """``"8.875%"`` -> Fraction(8875, 100000).  Strings only, exact."""
    if not isinstance(value, str) or len(value.strip()) > MAX_RATE_CHARS \
            or not _RATE_RE.match(value.strip()):
        raise BillError(f"{where} must be a percentage string like \"8.875%\"")
    digits = value.strip()[:-1]
    whole, _, frac = digits.partition(".")
    numerator = int(whole + frac)
    rate = Fraction(numerator, 100 * 10 ** len(frac))
    if rate * 100 > MAX_RATE_PERCENT:
        raise BillError(f"{where} exceeds {MAX_RATE_PERCENT}%: {value!r}")
    return rate


def _layer_total(spec: Any, base: int, currency: str, rounding: str,
                 where: str, allow_basis: bool = False) -> int:
    """Resolve a discount/tip spec ({amount} or {rate}) to minor units."""
    allowed = {"amount", "rate", "basis"} if allow_basis else {"amount", "rate"}
    spec = _require_keys(spec, allowed, where)
    if ("amount" in spec) == ("rate" in spec):
        raise BillError(f"{where} needs exactly one of 'amount' or 'rate'")
    if "amount" in spec:
        return _price(spec["amount"], currency, f"{where}.amount")
    return round_fraction(Fraction(base) * _parse_rate(spec["rate"], f"{where}.rate"), rounding)


def _price(value: Any, currency: str, where: str) -> int:
    if isinstance(value, bool) or isinstance(value, float):
        raise BillError(
            f"{where} must be a string amount like \"12.50\"; "
            "JSON numbers are floats and are refused"
        )
    if isinstance(value, int):
        return value  # already minor units, documented in the README
    if isinstance(value, str):
        try:
            return parse_money(value, currency).minor
        except SisaError as exc:
            raise BillError(f"{where}: {exc}") from None
    raise BillError(f"{where} must be a string amount, got {type(value).__name__}")


def split_bill(bill: dict) -> dict:
    """Split *bill* and return a JSON-serialisable breakdown.

    See ``examples/bill.json`` for the document shape and the README
    for the layer rules.  All money in the result is integer minor
    units, with a formatted twin for display.
    """
    _require_keys(
        bill,
        {"currency", "participants", "items", "discount", "tax_rate", "tip", "rounding"},
        "bill",
    )
    currency = bill.get("currency", "USD")
    if not isinstance(currency, str):
        raise BillError("bill.currency must be a string code")
    try:
        minor_units(currency)
    except SisaError as exc:
        raise BillError(str(exc)) from None
    rounding = bill.get("rounding", "half_even")
    if rounding not in ROUNDING_MODES:
        raise BillError(f"bill.rounding must be one of {ROUNDING_MODES}")

    participants = bill.get("participants")
    if not isinstance(participants, list) or not participants:
        raise BillError("bill.participants must be a non-empty list of names")
    if len(participants) > MAX_PARTICIPANTS:
        raise BillError(f"at most {MAX_PARTICIPANTS} participants are supported")
    for name in participants:
        if not isinstance(name, str) or not name.strip() or name != name.strip():
            raise BillError(
                "every participant must be a name without surrounding whitespace"
            )
    if len(set(participants)) != len(participants):
        raise BillError("participant names must be unique")
    index = {name: i for i, name in enumerate(participants)}
    n = len(participants)

    items = bill.get("items")
    if not isinstance(items, list) or not items:
        raise BillError("bill.items must be a non-empty list")
    if len(items) > MAX_ITEMS:
        raise BillError(f"at most {MAX_ITEMS} items are supported")
    if n * len(items) > 1_000_000:
        raise BillError("bill is too large: participants x items exceeds 1,000,000")

    subtotal = [0] * n
    item_rows = []
    for pos, raw in enumerate(items):
        where = f"bill.items[{pos}]"
        item = _require_keys(raw, {"name", "price", "qty", "assignees", "weights"}, where)
        name = item.get("name")
        if not isinstance(name, str) or not name.strip():
            raise BillError(f"{where}.name must be a non-empty string")
        if "price" not in item:
            raise BillError(f"{where}.price is required")
        price = _price(item["price"], currency, f"{where}.price")
        qty = item.get("qty", 1)
        if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= MAX_QTY:
            raise BillError(f"{where}.qty must be an integer between 1 and {MAX_QTY}")
        if "assignees" in item and "weights" in item:
            raise BillError(f"{where} takes either 'assignees' or 'weights', not both")

        # Sparse: allocate only across the people this item touches,
        # so a 1,000-person bill with 1,000 solo items stays fast
        # instead of sorting a full-length vector per item.
        touched: list[tuple[int, Any]] = []
        if "weights" in item:
            spec = item["weights"]
            if not isinstance(spec, dict) or not spec:
                raise BillError(f"{where}.weights must be a non-empty object")
            for person, weight in spec.items():
                if person not in index:
                    raise BillError(f"{where}.weights names unknown participant {person!r}")
                touched.append((index[person], weight))
        else:
            assignees = item.get("assignees", participants)
            if not isinstance(assignees, list) or not assignees:
                raise BillError(f"{where}.assignees must be a non-empty list")
            if any(not isinstance(person, str) for person in assignees):
                raise BillError(f"{where}.assignees must be participant names")
            if len(set(assignees)) != len(assignees):
                raise BillError(f"{where}.assignees contains duplicates")
            for person in assignees:
                if person not in index:
                    raise BillError(f"{where}.assignees names unknown participant {person!r}")
                touched.append((index[person], 1))

        line_total = price * qty
        try:
            sparse_shares = allocate(line_total, [w for _, w in touched])
        except SisaError as exc:
            raise BillError(f"{where}: {exc}") from None
        shares = [0] * n
        for (i, _), share in zip(touched, sparse_shares):
            shares[i] = share
            subtotal[i] += share
        item_rows.append(
            {"name": name, "qty": qty, "line_total": line_total, "shares": shares}
        )

    subtotal_total = sum(subtotal)

    discount_total = 0
    if "discount" in bill:
        discount_total = _layer_total(
            bill["discount"], subtotal_total, currency, rounding, "bill.discount"
        )
        if discount_total < 0:
            raise BillError("bill.discount must not be negative")
        if subtotal_total <= 0 and discount_total:
            raise BillError("bill.discount needs a positive subtotal to discount")
        if discount_total > subtotal_total:
            raise BillError("bill.discount exceeds the subtotal")
    discount = (
        allocate_signed(discount_total, subtotal) if discount_total else [0] * n
    )
    taxable = [subtotal[i] - discount[i] for i in range(n)]
    taxable_total = subtotal_total - discount_total

    tax_total = 0
    if "tax_rate" in bill:
        rate = _parse_rate(bill["tax_rate"], "bill.tax_rate")
        tax_total = round_fraction(Fraction(taxable_total) * rate, rounding)
    tax = allocate_signed(tax_total, taxable) if tax_total else [0] * n

    tip_total = 0
    if "tip" in bill:
        spec = bill["tip"]
        if not isinstance(spec, dict):
            raise BillError("bill.tip must be an object")
        basis = spec.get("basis", "pre_tax")
        if basis not in ("pre_tax", "post_tax"):
            raise BillError("bill.tip.basis must be 'pre_tax' or 'post_tax'")
        base = taxable_total if basis == "pre_tax" else taxable_total + tax_total
        tip_total = _layer_total(spec, base, currency, rounding, "bill.tip",
                                 allow_basis=True)
        if tip_total < 0 and "amount" in spec:
            raise BillError("bill.tip amount must not be negative")
        # A rate tip on a negative base (net refund) is negative in
        # proportion: the tip is refunded with the meal.
    # Tip follows what each person actually consumed (post-discount),
    # not the tax they happened to attract.  When the taxable layer
    # nets to exactly zero (100% discount, or a refund cancelling a
    # meal) a fixed tip still follows consumption -- the subtotal --
    # instead of being split equally over people who ate nothing.
    # Only a bill where nobody consumed anything splits equally.
    positive = [max(amount, 0) for amount in subtotal]
    if tip_total and taxable_total == 0 and sum(positive) > 0:
        tip = allocate(tip_total, positive)
    elif tip_total:
        tip = allocate_signed(tip_total, taxable)
    else:
        tip = [0] * n

    people = []
    for i, name in enumerate(participants):
        total = taxable[i] + tax[i] + tip[i]
        people.append(
            {
                "name": name,
                "subtotal": subtotal[i],
                "discount": discount[i],
                "tax": tax[i],
                "tip": tip[i],
                "total": total,
                "total_formatted": format_money(Money(total, currency)),
            }
        )

    grand_total = taxable_total + tax_total + tip_total
    assert sum(p["total"] for p in people) == grand_total  # by construction

    def money_row(minor: int) -> dict:
        return {"minor": minor, "formatted": format_money(Money(minor, currency))}

    return {
        "currency": currency,
        "rounding": rounding,
        "items": item_rows,
        "people": people,
        "subtotal": money_row(subtotal_total),
        "discount": money_row(discount_total),
        "tax": money_row(tax_total),
        "tip": money_row(tip_total),
        "grand_total": money_row(grand_total),
    }
