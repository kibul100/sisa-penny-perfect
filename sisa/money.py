"""Exact money values and a strict, locale-aware money parser.

Design rules (see README for the full grammar):

* Amounts are stored as an integer count of minor units (cents, sen,
  fils, ...).  No float ever touches a money value.
* The parser accepts the formats people actually write -- ``$1,234.56``,
  ``1.234,56 EUR``, ``1 234,56``, ``1'234.56``, Indian grouping
  ``1,23,456.78``, accounting negatives ``(12.34)`` -- and rejects
  everything else loudly instead of guessing.
* A string with two valid readings (``1.200`` in USD) raises
  :class:`AmbiguousAmountError`.  The caller can resolve it explicitly
  with ``decimal_separator=``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import total_ordering

from .errors import AmbiguousAmountError, ParseError

MAX_INPUT_CHARS = 500
MAX_INTEGER_DIGITS = 100

# ISO 4217 minor-unit exponents for the currencies Sisa knows.
# An unknown code is an error, never a guess at the exponent.
CURRENCIES: dict[str, tuple[int, str]] = {
    "USD": (2, "$"),
    "EUR": (2, "€"),
    "GBP": (2, "£"),
    "CHF": (2, "CHF "),
    "AUD": (2, "$"),
    "CAD": (2, "$"),
    "SGD": (2, "$"),
    "CNY": (2, "¥"),
    "INR": (2, "₹"),
    "IDR": (2, "Rp"),
    "JPY": (0, "¥"),
    "KRW": (0, "₩"),
    "BHD": (3, "BHD "),
    "KWD": (3, "KWD "),
}

# Symbols that unambiguously name one currency when they appear alone.
# "$" and "¥" are shared by several currencies; alone they mean the
# most common one, and the README says so.
_SYMBOL_TO_CODE = {
    "$": "USD",
    "€": "EUR",
    "£": "GBP",
    "¥": "JPY",
    "₩": "KRW",
    "₹": "INR",
    "Rp": "IDR",
}

_GROUPING_SPACES = {" ", "\u00a0", "\u202f", "'"}
# The only whitespace the grammar recognises, everywhere.  Python's
# default str.strip() also eats control characters (\x1c, \x85, ...),
# which would make acceptance depend on where a character sits.
_WS = " \t\n\r\u00a0\u202f"


def minor_units(currency: str) -> int:
    """Return the minor-unit exponent for *currency* or raise.

    Codes are case-insensitive on input (``"usd"`` is USD); the
    canonical stored form is always upper-case.
    """
    if isinstance(currency, str):
        currency = currency.upper()
    try:
        return CURRENCIES[currency][0]
    except (KeyError, TypeError):
        raise ParseError(f"unknown currency code: {currency!r}") from None


@total_ordering
@dataclass(frozen=True)
class Money:
    """An exact amount: integer minor units in one currency."""

    minor: int
    currency: str = "USD"

    def __post_init__(self) -> None:
        if isinstance(self.minor, bool) or not isinstance(self.minor, int):
            raise ParseError(
                f"minor units must be an int, got {type(self.minor).__name__}; "
                "floats are not exact and are refused"
            )
        minor_units(self.currency)  # validates the code
        object.__setattr__(self, "currency", self.currency.upper())

    def _check_peer(self, other: object) -> "Money":
        if not isinstance(other, Money):
            return NotImplemented  # type: ignore[return-value]
        if other.currency != self.currency:
            raise ParseError(
                f"currency mismatch: {self.currency} vs {other.currency}; "
                "Sisa does not convert currencies"
            )
        return other

    def __add__(self, other: object) -> "Money":
        peer = self._check_peer(other)
        if peer is NotImplemented:
            return NotImplemented  # type: ignore[return-value]
        return Money(self.minor + peer.minor, self.currency)

    def __sub__(self, other: object) -> "Money":
        peer = self._check_peer(other)
        if peer is NotImplemented:
            return NotImplemented  # type: ignore[return-value]
        return Money(self.minor - peer.minor, self.currency)

    def __neg__(self) -> "Money":
        return Money(-self.minor, self.currency)

    def __lt__(self, other: object) -> bool:
        peer = self._check_peer(other)
        if peer is NotImplemented:
            return NotImplemented  # type: ignore[return-value]
        return self.minor < peer.minor

    def __str__(self) -> str:
        return format_money(self)


def format_money(money: Money) -> str:
    """Canonical rendering, e.g. ``-$1,234.56`` / ``¥1,234`` / ``BD 1.234``.

    The output always re-parses to the same value with
    :func:`parse_money` (a property the test suite checks).
    """
    if not isinstance(money, Money):
        raise ParseError(f"format_money needs Money, got {type(money).__name__}")
    exponent, symbol = CURRENCIES[money.currency]
    if _SYMBOL_TO_CODE.get(symbol) != money.currency and not symbol.endswith(" "):
        symbol = f"{money.currency} "  # shared symbol ($, ¥): name the code
    sign = "-" if money.minor < 0 else ""
    whole, frac = divmod(abs(money.minor), 10**exponent)
    plain = _digits(whole)
    if len(plain) > MAX_INTEGER_DIGITS:
        # Beyond the parser's input cap by design; still render the
        # exact canonical form instead of crashing (or hitting
        # Python's int-to-string digit limit on absurd values).
        grouped = _grouped(plain)
        if exponent:
            return f"{sign}{symbol}{grouped}.{frac:0{exponent}d}"
        return f"{sign}{symbol}{grouped}"
    # Candidates in order of prettiness; the first that re-parses to
    # exactly this value wins (see AmbiguousAmountError).  The
    # zero-padded candidate ("BHD 0001.234") exists because the plain
    # form can be ambiguous and a grouped zero-pad ("BHD 0,001.234")
    # reads as a different number to a human.
    candidates = (_grouped(plain), plain.zfill(4), plain)
    rendered = ""
    for grouped in dict.fromkeys(candidates):
        if exponent:
            rendered = f"{sign}{symbol}{grouped}.{frac:0{exponent}d}"
        else:
            rendered = f"{sign}{symbol}{grouped}"
        try:
            if parse_money(rendered, money.currency) == money:
                return rendered
        except AmbiguousAmountError:
            continue  # e.g. BHD 1.234 / ¥1,000: stay exact, never guess
    return rendered  # pragma: no cover - ungrouped form always parses


def _digits(value: int) -> str:
    """Decimal digits of a non-negative int, any size.

    Chunked conversion avoids Python's int-to-string digit limit, so
    formatting a huge Money renders instead of raising ValueError.
    """
    if value < 10**18:
        return str(value)
    chunks = []
    while value:
        value, chunk = divmod(value, 10**18)
        chunks.append(chunk)
    head = str(chunks.pop())
    return head + "".join(f"{chunk:018d}" for chunk in reversed(chunks))


def _grouped(plain: str) -> str:
    """Western thousands grouping of a digit string."""
    groups = []
    while len(plain) > 3:
        groups.append(plain[-3:])
        plain = plain[:-3]
    groups.append(plain)
    return ",".join(reversed(groups))


def _valid_grouping(groups: list[str]) -> bool:
    """True if digit groups follow Western or Indian grouping."""
    if len(groups) == 1:
        return groups[0].isdigit() and bool(groups[0])
    if not all(g.isdigit() and g for g in groups):
        return False
    western = 1 <= len(groups[0]) <= 3 and all(len(g) == 3 for g in groups[1:])
    indian = (
        1 <= len(groups[0]) <= 2
        and len(groups[-1]) == 3
        and all(len(g) == 2 for g in groups[1:-1])
    )
    return western or indian


def _split_currency(text: str) -> tuple[str, str | None]:
    """Strip one currency code or symbol; return (rest, code-or-None)."""
    stripped = text.strip(_WS)
    # Three-letter code at either end, separated from the digits...
    prefix = re.match(r"^([A-Za-z]{3})[ \t\u00a0\u202f]+(.+)$", stripped, re.DOTALL)
    if prefix:
        return prefix.group(2).strip(_WS), prefix.group(1).upper()
    suffix = re.match(r"^(.+)[ \t\u00a0\u202f]+([A-Za-z]{3})$", stripped, re.DOTALL)
    if suffix:
        return suffix.group(1).strip(_WS), suffix.group(2).upper()
    # ...or attached, but only when it is a code we actually know
    # ("USD12.34", "12.34EUR"); an unknown attached code stays an
    # error rather than being silently eaten.
    attached = re.match(r"^([A-Za-z]{3})(?=[0-9+\-\u2212])", stripped)
    if attached and attached.group(1).upper() in CURRENCIES:
        return stripped[3:].strip(_WS), attached.group(1).upper()
    attached = re.search(r"(?<=[0-9])([A-Za-z]{3})$", stripped)
    if attached and attached.group(1).upper() in CURRENCIES:
        return stripped[:-3].strip(_WS), attached.group(1).upper()
    for symbol in sorted(_SYMBOL_TO_CODE, key=len, reverse=True):
        if stripped.startswith(symbol):
            return stripped[len(symbol):].strip(_WS), _SYMBOL_TO_CODE[symbol]
        if stripped.endswith(symbol):
            return stripped[: -len(symbol)].strip(_WS), _SYMBOL_TO_CODE[symbol]
    # "Rp" is written in every case in the wild; accept them all.
    if stripped[:2].lower() == "rp" and len(stripped) > 2:
        return stripped[2:].strip(_WS), "IDR"
    if stripped[-2:].lower() == "rp" and len(stripped) > 2:
        return stripped[:-2].strip(_WS), "IDR"
    return stripped, None


def parse_money(
    text: str,
    currency: str | None = None,
    *,
    decimal_separator: str | None = None,
) -> Money:
    """Parse *text* into :class:`Money`, refusing anything ambiguous.

    ``currency`` pins the expected currency; a conflicting code or
    symbol in the text is an error.  ``decimal_separator`` (``"."`` or
    ``","``) resolves strings that would otherwise be ambiguous.
    """
    if not isinstance(text, str):
        raise ParseError(f"amount must be a string, got {type(text).__name__}")
    if len(text) > MAX_INPUT_CHARS:
        raise ParseError(f"amount is longer than {MAX_INPUT_CHARS} characters")
    if decimal_separator not in (None, ".", ","):
        raise ParseError("decimal_separator must be '.' or ','")
    if currency is not None:
        minor_units(currency)
        currency = currency.upper()

    body = text.strip(_WS)
    if not body:
        raise ParseError("amount is empty")

    negative = False
    if body.startswith("(") or body.endswith(")"):
        if not (body.startswith("(") and body.endswith(")") and len(body) > 2):
            raise ParseError(f"unbalanced parentheses in amount: {text!r}")
        negative = True
        body = body[1:-1].strip(_WS)

    # One optional sign, before the currency token.  Parentheses are
    # already a sign, so a second one inside them is refused rather
    # than silently agreeing with itself.
    if body and body[0] in "+-−":
        if negative:
            raise ParseError(f"conflicting signs in amount: {text!r}")
        negative = body[0] in "-−"
        body = body[1:].strip(_WS)
        if body and body[0] in "+-−":
            raise ParseError(f"multiple signs in amount: {text!r}")

    body, found_code = _split_currency(body)
    if found_code is not None:
        minor_units(found_code)
        if currency is not None and found_code != currency:
            raise ParseError(
                f"amount is in {found_code} but {currency} was required"
            )
        currency = found_code
    if currency is None:
        currency = "USD"
    exponent = minor_units(currency)

    # ...or after it ("$-5.00", "$+5.00"), but not both.
    if body and body[0] in "+-−":
        if negative:
            raise ParseError(f"multiple signs in amount: {text!r}")
        negative = body[0] in "-−"
        body = body[1:].strip(_WS)

    if not body:
        raise ParseError(f"amount has no digits: {text!r}")
    bad = [ch for ch in body if not (ch.isascii() and (ch.isdigit() or ch in ".,")) and ch not in _GROUPING_SPACES]
    if bad:
        raise ParseError(
            f"unexpected character {bad[0]!r} in amount {text!r}; "
            "exponents, underscores and non-ASCII digits are not accepted"
        )
    if not any(ch.isdigit() for ch in body):
        raise ParseError(f"amount has no digits: {text!r}")

    decimal_sep, grouping_sep = _separators(body, exponent, decimal_separator, text)

    if decimal_sep is not None:
        int_part, _, frac_part = body.partition(decimal_sep)
        if not frac_part.isdigit() or not frac_part:
            raise ParseError(f"digits must follow the decimal separator: {text!r}")
    else:
        int_part, frac_part = body, ""
    if not int_part:
        raise ParseError(f"digits must precede the decimal separator: {text!r}")

    if grouping_sep is not None:
        groups = int_part.split(grouping_sep)
        if not _valid_grouping(groups):
            raise ParseError(f"invalid digit grouping in amount: {text!r}")
        int_digits = "".join(groups)
    else:
        if not int_part.isdigit():
            raise ParseError(f"invalid integer part in amount: {text!r}")
        int_digits = int_part
    if len(int_digits) > MAX_INTEGER_DIGITS:
        raise ParseError(f"amount exceeds {MAX_INTEGER_DIGITS} integer digits")

    if len(frac_part) > exponent:
        excess = frac_part[exponent:]
        if excess.strip("0"):
            raise ParseError(
                f"{currency} has {exponent} minor digits; "
                f"{text!r} carries precision that would be lost"
            )
        frac_part = frac_part[:exponent]
    frac_value = int(frac_part.ljust(exponent, "0")) if exponent else 0
    minor = int(int_digits) * 10**exponent + frac_value
    return Money(-minor if negative else minor, currency)


def _separators(
    body: str, exponent: int, override: str | None, original: str
) -> tuple[str | None, str | None]:
    """Decide which character is the decimal separator, if any."""
    space_seps = {ch for ch in body if ch in _GROUPING_SPACES}
    if len(space_seps) > 1:
        raise ParseError(f"mixed grouping separators in amount: {original!r}")
    space_sep = space_seps.pop() if space_seps else None

    dots, commas = body.count("."), body.count(",")
    decimal_sep: str | None = None
    punct_grouping: str | None = None

    if override is not None:
        other = "," if override == "." else "."
        if body.count(override) > 1:
            raise ParseError(f"multiple decimal separators in amount: {original!r}")
        decimal_sep = override if override in body else None
        punct_grouping = other if other in body else None
    elif dots and commas:
        decimal_sep = "." if body.rfind(".") > body.rfind(",") else ","
        punct_grouping = "," if decimal_sep == "." else "."
        if body.count(decimal_sep) > 1:
            raise ParseError(f"multiple decimal separators in amount: {original!r}")
    elif dots + commas > 1:
        punct_grouping = "." if dots else ","
    elif dots + commas == 1:
        sep = "." if dots else ","
        head, _, tail = body.partition(sep)
        head_digits = "".join(ch for ch in head if ch.isdigit())
        if not tail.isdigit() or not tail:
            raise ParseError(f"digits must follow the separator: {original!r}")
        if len(tail) == 3 and 1 <= len(head_digits) <= 3 and space_sep is None:
            # "1.234": grouping (1234) or decimal (1.234)?  Only refuse
            # when both readings are valid for this currency.
            decimal_valid = exponent >= 3 or not tail[exponent:].strip("0")
            same_value = int(head_digits + tail) * 10**exponent == (
                int(head_digits) * 10**exponent
                + int(tail[:exponent].ljust(exponent, "0") or 0)
            )
            if decimal_valid and not same_value:
                raise AmbiguousAmountError(
                    f"{original!r} could be a grouped integer or a decimal; "
                    "pass decimal_separator= to say which"
                )
            punct_grouping = sep
        else:
            decimal_sep = sep

    if space_sep is not None and punct_grouping is not None:
        raise ParseError(f"mixed grouping separators in amount: {original!r}")
    return decimal_sep, punct_grouping or space_sep
