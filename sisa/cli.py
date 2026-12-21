"""Command-line interface: ``python3 -m sisa <command>``.

Commands: ``parse``, ``allocate``, ``split``.  Bad input exits 2 with
``error: ...`` on stderr and no traceback; ``--json`` switches every
command to machine-readable output.
"""

from __future__ import annotations

import argparse
import json
import sys

from .allocate import allocate
from .bill import split_bill
from .errors import SisaError
from .money import format_money, parse_money


def _cmd_parse(args: argparse.Namespace) -> int:
    money = parse_money(
        args.amount, args.currency, decimal_separator=args.decimal_separator
    )
    if args.json:
        print(json.dumps({
            "minor": money.minor,
            "currency": money.currency,
            "formatted": format_money(money),
        }))
    else:
        print(f"{format_money(money)}  ({money.minor} minor units, {money.currency})")
    return 0


def _cmd_allocate(args: argparse.Namespace) -> int:
    money = parse_money(args.total, args.currency)
    shares = allocate(money.minor, args.weights)
    if args.json:
        print(json.dumps({
            "currency": money.currency,
            "total_minor": money.minor,
            "shares_minor": shares,
            "shares_formatted": [
                format_money(type(money)(s, money.currency)) for s in shares
            ],
        }))
    else:
        for share in shares:
            print(format_money(type(money)(share, money.currency)))
    return 0


def _read_bill(path: str) -> dict:
    try:
        raw = sys.stdin.read() if path == "-" else open(path, encoding="utf-8").read()
    except OSError as exc:
        raise SisaError(f"cannot read {path}: {exc.strerror or exc}") from None
    if len(raw) > 5_000_000:
        raise SisaError("bill document is larger than 5 MB")
    try:
        bill = json.loads(raw)
    except ValueError as exc:
        # JSONDecodeError, plus Python's int digit limit on hostile
        # documents like {"price": 111...1} with 5,000 digits.
        raise SisaError(f"bill is not valid JSON: {exc}") from None
    if not isinstance(bill, dict):
        raise SisaError("bill document must be a JSON object")
    return bill


def _cmd_split(args: argparse.Namespace) -> int:
    result = split_bill(_read_bill(args.path))
    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 0
    rows = [
        (p["name"], p["subtotal"], p["discount"], p["tax"], p["tip"], p["total"])
        for p in result["people"]
    ]
    currency = result["currency"]
    from .money import Money

    def fmt(minor: int) -> str:
        return format_money(Money(minor, currency))

    header = ("Person", "Subtotal", "Discount", "Tax", "Tip", "Total")
    table = [header] + [
        (name, fmt(sub), fmt(-disc), fmt(tax), fmt(tip), fmt(total))
        for name, sub, disc, tax, tip, total in rows
    ]
    table.append((
        "TOTAL",
        result["subtotal"]["formatted"],
        fmt(-result["discount"]["minor"]),
        result["tax"]["formatted"],
        result["tip"]["formatted"],
        result["grand_total"]["formatted"],
    ))
    widths = [max(len(row[i]) for row in table) for i in range(len(header))]
    for row in table:
        cells = [row[0].ljust(widths[0])] + [
            row[i].rjust(widths[i]) for i in range(1, len(header))
        ]
        print("  ".join(cells))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sisa",
        description="Penny-perfect money parsing and bill splitting.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("parse", help="parse a money string exactly")
    p.add_argument("amount", help='e.g. "$1,234.56" or "1.234,56 EUR"')
    p.add_argument("--currency", help="require this ISO currency code")
    p.add_argument(
        "--decimal-separator", choices=[".", ","],
        help="resolve an otherwise ambiguous amount",
    )
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_parse)

    p = sub.add_parser("allocate", help="split a total across weights exactly")
    p.add_argument("total", help='e.g. "$100.00"')
    p.add_argument("weights", nargs="+", help="ints or decimal strings")
    p.add_argument("--currency", help="require this ISO currency code")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_allocate)

    p = sub.add_parser("split", help="split a bill JSON document ('-' for stdin)")
    p.add_argument("path")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_split)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except SisaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
