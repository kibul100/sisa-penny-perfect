"""Parser tests: every accepted format and every refusal is named."""

import random
import string
import unittest

from sisa import (AmbiguousAmountError, Money, ParseError, SisaError,
                  format_money, parse_money)
from sisa.money import CURRENCIES


class AcceptedFormats(unittest.TestCase):
    def check(self, text, minor, currency="USD", **kw):
        money = parse_money(text, **kw)
        self.assertEqual((money.minor, money.currency), (minor, currency), text)

    def test_plain_and_symbol_forms(self):
        self.check("12", 1200)
        self.check("12.3", 1230)
        self.check("12.34", 1234)
        self.check("$12.34", 1234)
        self.check("12.34$", 1234)
        self.check("USD 12.34", 1234)
        self.check("12.34 USD", 1234)
        self.check("usd 12.34", 1234)
        self.check("0.01", 1)
        self.check("0", 0)
        self.check("007.50", 750)

    def test_grouping_styles(self):
        self.check("$1,234.56", 123456)
        self.check("1,234,567.89", 123456789)
        self.check("€1.234,56", 123456, "EUR")          # European
        self.check("1.234.567,89 EUR", 123456789, "EUR")
        self.check("1 234,56 EUR", 123456, "EUR")        # space grouping
        self.check("1\u00a0234,56 EUR", 123456, "EUR")   # NBSP grouping
        self.check("1\u202f234,56 EUR", 123456, "EUR")   # narrow NBSP
        self.check("1'234.56 CHF", 123456, "CHF")        # Swiss apostrophe
        self.check("1,23,456.78 INR", 12345678, "INR")   # Indian grouping
        self.check("12,34,567 INR", 123456700, "INR")
        self.check("Rp1.234,56", 123456, "IDR")

    def test_signs(self):
        self.check("-12.34", -1234)
        self.check("−12.34", -1234)        # unicode minus
        self.check("+12.34", 1234)
        self.check("$-12.34", -1234)
        self.check("-$12.34", -1234)
        self.check("(12.34)", -1234)       # accounting negative
        self.check("($1,234.56)", -123456)
        self.check("-0.00", 0)             # no negative zero

    def test_minor_unit_exponents(self):
        self.check("¥1,234", 1234, "JPY")          # zero-decimal currency
        self.check("₩50000", 50000, "KRW")
        self.check("BHD 1.234", 1234, "BHD", decimal_separator=".")
        self.check("0.001 BHD", 1, "BHD", decimal_separator=".")
        self.check("1.2300", 123)                  # exact trailing zeros
        self.check("¥100.0", 100, "JPY")

    def test_single_separator_grouping_when_decimal_impossible(self):
        # 1.234 USD cannot be a decimal (3 places > 2 minor digits and
        # the excess is non-zero), so grouping is the only reading.
        self.check("1.234", 123400)
        self.check("12,345", 1234500)

    def test_explicit_decimal_separator_resolves_ambiguity(self):
        self.check("1.200", 120, decimal_separator=".")
        self.check("1.200", 120000, decimal_separator=",")
        self.check("1,200", 120, decimal_separator=",")


class Refusals(unittest.TestCase):
    def refuse(self, text, **kw):
        with self.assertRaises(ParseError, msg=repr(text)):
            parse_money(text, **kw)

    def test_ambiguous_amounts_refused(self):
        # Leading zeros do not disambiguate: "0.200" is 0.20 or a
        # grouped 200, and grouping with a leading zero is accepted
        # elsewhere ("0,200.00"), so it is refused like "1.200".
        for text in ("1.200", "1,200", "12.340", "1.234 BHD",
                     "0.200", "01.200", "0.001 BHD", "¥01,000"):
            with self.assertRaises(AmbiguousAmountError, msg=text):
                parse_money(text)
        with self.assertRaises(AmbiguousAmountError):
            parse_money("¥1,000")  # 1000 yen, or 1.000 yen = 1 yen

    def test_malformed(self):
        for text in (
            "", "   ", "$", "USD", ".", ",", ".5", "5.", "-",
            "1.2.3.4.5x", "abc", "12a34", "1e5", "1_000", "0x10",
            "NaN", "inf", "-inf", "1..2", "1,,2", "--5", "+-5",
            "(12.34", "12.34)", "((12.34))", "1 2 3.45",
            "12,34.56",        # broken Western grouping
            "1,2345.67",       # group of four
            "1234,567.89",     # first group too long
            "1.234,567.89",    # decimal separator twice
            "١٢.٣٤",           # non-ASCII digits
            "12.34.56 EUR extra",
        ):
            self.refuse(text)

    def test_excess_precision_refused_not_rounded(self):
        self.refuse("1.2345")            # would need rounding to cents
        self.refuse("¥100.5")            # half a yen does not exist
        self.refuse("0.0001", currency="USD")  # 4 places: no grouping reading

    def test_currency_mismatch_and_unknown(self):
        self.refuse("€12.34", currency="USD")
        self.refuse("12.34 XXX")
        self.refuse("12.34", currency="XXX")
        self.refuse("12.34", currency="US")    # not a three-letter code

    def test_hostile_types_and_sizes(self):
        for bad in (None, 12.34, 1234, True, ["1.00"], b"1.00"):
            with self.assertRaises(ParseError):
                parse_money(bad)  # type: ignore[arg-type]
        self.refuse("9" * 501)
        self.refuse("9" * 101)  # integer digit cap
        self.refuse("1.00", decimal_separator=";")

    def test_mixed_grouping_separators_refused(self):
        self.refuse("1 234,567.89")   # space and comma both grouping
        self.refuse("1'234 567.89")


class MoneyType(unittest.TestCase):
    def test_arithmetic_same_currency(self):
        self.assertEqual(Money(150) + Money(50), Money(200))
        self.assertEqual(Money(150) - Money(200), Money(-50))
        self.assertEqual(-Money(150), Money(-150))
        self.assertTrue(Money(1) < Money(2))

    def test_cross_currency_refused(self):
        with self.assertRaises(ParseError):
            Money(100, "USD") + Money(100, "EUR")
        with self.assertRaises(ParseError):
            Money(100, "USD") < Money(100, "EUR")

    def test_float_and_bool_minor_refused(self):
        for bad in (1.5, True, "100", None):
            with self.assertRaises(ParseError):
                Money(bad)  # type: ignore[arg-type]

    def test_format_round_trips_for_every_currency(self):
        amounts = [0, 1, 9, 10, 50, 99, 100, 999, 1000, 1234, 100000,
                   123456789, -1, -999, -1000, -123456]
        for currency in CURRENCIES:
            for minor in amounts:
                money = Money(minor, currency)
                self.assertEqual(parse_money(format_money(money)), money,
                                 format_money(money))

    def test_format_examples(self):
        self.assertEqual(format_money(Money(123456)), "$1,234.56")
        self.assertEqual(format_money(Money(-50)), "-$0.50")
        self.assertEqual(format_money(Money(1234, "JPY")), "¥1,234")
        self.assertEqual(format_money(Money(1234, "AUD")), "AUD 12.34")


class HostileFuzz(unittest.TestCase):
    def test_random_strings_never_crash_the_parser(self):
        rng = random.Random(99)
        alphabet = string.printable + "€£¥₩₹\u2212\u00a0\u202f'(),."
        for _ in range(5000):
            text = "".join(rng.choice(alphabet)
                           for _ in range(rng.randint(0, 30)))
            try:
                parse_money(text)
            except SisaError:
                pass  # the only acceptable failure mode


if __name__ == "__main__":
    unittest.main()


class HardeningRegressions(unittest.TestCase):
    """Cases found by adversarial fuzzing after the first submission."""

    def test_attached_and_lowercase_currency_tokens(self):
        self.assertEqual(parse_money("USD12.34"), Money(1234, "USD"))
        self.assertEqual(parse_money("12.34eur"), Money(1234, "EUR"))
        self.assertEqual(parse_money("rp1.234,56"), Money(123456, "IDR"))
        self.assertEqual(parse_money("12.34", currency="usd"), Money(1234, "USD"))
        self.assertEqual(Money(100, "eur").currency, "EUR")
        with self.assertRaises(ParseError):
            parse_money("XYZ12.34")  # unknown attached code is not eaten

    def test_sign_consistency(self):
        self.assertEqual(parse_money("$+12.34"), Money(1234, "USD"))
        self.assertEqual(parse_money("USD +12.34"), Money(1234, "USD"))
        for text in ("(-12.34)", "(-$12.34)", "(+12.34)"):
            with self.assertRaises(ParseError, msg=text):
                parse_money(text)

    def test_whitespace_is_one_grammar_everywhere(self):
        for text in ("\u200312.34", "-\u200312.34", "$\u200312.34",
                     "USD\u200312.34", "-\x1c12.34", "$\x8512.34"):
            with self.assertRaises(ParseError, msg=repr(text)):
                parse_money(text)

    def test_bhd_format_never_misreads(self):
        # Was "BHD 0,001.234" -- exact to re-parse, wrong to a human.
        self.assertEqual(format_money(Money(1234, "BHD")), "BHD 0001.234")
        self.assertEqual(format_money(Money(123456, "BHD")), "BHD 0123.456")
        self.assertEqual(format_money(Money(-1234, "KWD")), "-KWD 0001.234")

    def test_huge_money_formats_instead_of_crashing(self):
        rendered = format_money(Money(10**102))
        self.assertTrue(rendered.startswith("$10,000,"))
        rendered = format_money(Money(10**5000))  # past int->str limit
        self.assertEqual(rendered.count("0"), 5000)
        with self.assertRaises(ParseError):
            format_money("12.34")  # type: ignore[arg-type]
