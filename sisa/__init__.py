"""Sisa: penny-perfect money parsing and bill splitting.

"Sisa" is Indonesian for "the remainder" -- the few minor units that
naive rounding loses or invents.  Sisa's whole job is to account for
them exactly: every allocation sums to the total, to the minor unit,
and every ambiguous amount is refused instead of guessed.
"""

from .errors import (
    AllocationError,
    AmbiguousAmountError,
    BillError,
    ParseError,
    SisaError,
)
from .allocate import allocate, allocate_money
from .bill import split_bill
from .money import CURRENCIES, Money, format_money, parse_money

__version__ = "1.0.0"

__all__ = [
    "CURRENCIES",
    "AllocationError",
    "AmbiguousAmountError",
    "BillError",
    "Money",
    "ParseError",
    "SisaError",
    "allocate",
    "allocate_money",
    "format_money",
    "parse_money",
    "split_bill",
]
