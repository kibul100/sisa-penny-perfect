# Sisa — penny-perfect money parsing and bill splitting

**Code Olympics Winter Championship 2026 · Discipline: Precision**
(solo entry · Python 3.10+, standard library only · no dependencies)

*Sisa* is Indonesian for "the remainder" — the few minor units that
naive rounding loses or invents when a bill is split. Sisa's whole job
is to account for them exactly:

- **Every allocation sums to the total, to the minor unit.** Splitting
  $100.00 three ways gives $33.34 + $33.33 + $33.33, never $99.99.
- **Every layer of a bill sums exactly** — items, discount, tax, tip —
  and each person's share of each layer is within one minor unit of
  their exact proportional quota.
- **Ambiguous amounts are refused, not guessed.** `1.200` in USD could
  be 1.20 or 1200; guessing wrong moves money by 1000×, so the parser
  raises `AmbiguousAmountError` and tells you how to disambiguate.
- **Floats are refused everywhere** — as prices, weights, rates and
  totals — because accepting one imports exactly the rounding error
  this library exists to eliminate.

## Why the naive version loses money

Three ordinary approaches, three ordinary failures:

- **Round each share independently** and the shares stop summing to
  the bill: $100.00 / 3 rounds to $33.33 three times — $99.99, one
  cent invented or owed by nobody. Sisa distributes the leftover
  units by largest exact remainder, so the sum is exact by
  construction, at every layer of the bill.
- **Parse with a locale guess** and `1.200` becomes whichever reading
  the guesser picked — 1.20 or 1200, a 1000× error that no later
  arithmetic can detect. Sisa's grammar refuses any string with two
  valid readings and names the parameter that resolves it.
- **Accept floats "just at the edges"** and `0.1 + 0.2` error enters
  before your exact core ever runs. Sisa refuses floats as prices,
  weights, rates and totals, so there is no edge to leak through.

Largest-remainder allocation itself is a known technique; the entry's
claim is the combination, held to one standard everywhere: exact
rational quotas, signed layers for refunds, an ambiguity-refusing
multi-locale grammar, and float refusal at every door — each backed
by named tests below.

## Run it (30 seconds, clean checkout)

```bash
python3 -m sisa split examples/bill.json
python3 -m sisa parse "€1.234,56"
python3 -m sisa allocate '$100.00' 1 1 1
python3 -m unittest discover -s tests -v   # the Precision test suite
```

No installation, no dependencies, nothing to configure. Run the
commands from the repository root. A live overview page is at
https://kibul100.github.io/sisa-penny-perfect/ and the source is at
https://github.com/kibul100/sisa-penny-perfect . The worked
example (three people, a shared platter, a loyalty credit, 10%
discount, 8.875% tax, 15% pre-tax tip) prints:

```
Person  Subtotal  Discount    Tax    Tip   Total
Ana       $26.83    -$2.68  $2.14  $3.62  $29.91
Ben       $24.58    -$2.46  $1.96  $3.32  $27.40
Citra     $22.09    -$2.21  $1.77  $2.98  $24.63
TOTAL     $73.50    -$7.35  $5.87  $9.92  $81.94
```

Every column adds up. That is the product.

A demo page with this output and two small interactive explorers
lives in `docs/index.html` (GitHub Pages, or just open the file).
A second worked example, `examples/bill-jpy.json`, shows a
zero-decimal currency with a fixed-amount tip.

## Library use

```python
from sisa import Money, allocate, parse_money, split_bill

parse_money("1,23,456.78 INR")        # Money(minor=12345678, currency='INR')
parse_money("1 234,56 EUR")           # Money(minor=123456, currency='EUR')
parse_money("(12.34)")                # Money(minor=-1234, currency='USD')
parse_money("1.200")                  # raises AmbiguousAmountError
parse_money("1.200", decimal_separator=".")   # Money(minor=120, currency='USD')

allocate(100, [1, 1, 1])              # [34, 33, 33]
allocate(-100, [1, 1, 1])             # [-34, -33, -33]  (symmetric)

result = split_bill({
    "participants": ["Ana", "Ben"],
    "items": [{"name": "Pizza", "price": "18.00"},
              {"name": "Wine", "price": "30.00", "weights": {"Ana": 2, "Ben": 1}}],
    "tax_rate": "8.875%",
    "tip": {"rate": "15%", "basis": "pre_tax"},
})
result["grand_total"]                 # {'minor': ..., 'formatted': ...}
```

## API

| Function | Signature | Notes |
| --- | --- | --- |
| `parse_money` | `(text, currency=None, *, decimal_separator=None) -> Money` | Strict grammar below; raises `AmbiguousAmountError` instead of guessing |
| `format_money` | `(money) -> str` | Canonical form; always re-parses to the same value within the parser's size caps |
| `Money` | `Money(minor: int, currency="USD")` | `+`, `-`, unary `-`, ordering; mixing currencies raises; codes are case-insensitive on input |
| `allocate` | `(total: int, weights) -> list[int]` | Weights: int, decimal string, `Decimal`, `Fraction`; floats/bools refused |
| `allocate_money` | `(total: Money, weights) -> list[Money]` | Currency-preserving `allocate` |
| `split_bill` | `(bill: dict) -> dict` | Schema below; JSON-serialisable result |
| `CURRENCIES` | `dict[str, tuple[int, str]]` | Code → (minor-unit exponent, symbol) |

All input-driven failures raise `SisaError` subclasses
(`ParseError`, `AmbiguousAmountError`, `AllocationError`,
`BillError`) with the offending field named. The CLI turns them into
`error: ...` on stderr with exit code 2 and no traceback. Installed
as a package it also provides a `sisa` console command; from a clean
checkout `python3 -m sisa` is equivalent.

### Bill schema

| Field | Type | Meaning |
| --- | --- | --- |
| `currency` | string, default `"USD"` | One of the 14 known ISO codes |
| `participants` | list of unique names | Required, non-empty |
| `items[]` | objects | `name`, `price` (string amount, or int minor units), optional `qty`, and either `assignees` (names, equal shares) or `weights` (name → weight); default assignees = everyone |
| `discount` | `{"amount": ...}` or `{"rate": "10%"}` | At most the subtotal |
| `tax_rate` | percentage string | Applied to the post-discount total |
| `tip` | `{"amount": ...}` or `{"rate": "15%", "basis": "pre_tax" \| "post_tax"}` | Distributed by consumption |
| `rounding` | mode name, default `"half_even"` | Table below |

Unknown fields anywhere are errors. The result carries per-item
`shares`, per-person `subtotal/discount/tax/tip/total` in integer
minor units plus a formatted total, and layer totals as
`{"minor": ..., "formatted": ...}`.

### Rounding modes

| Mode | Rule | `52.5` | `-2.5` |
| --- | --- | --- | --- |
| `half_even` (default) | ties to even | 52 | -2 |
| `half_up` | ties away from zero | 53 | -3 |
| `down` | toward zero | 52 | -2 |
| `up` | away from zero | 53 | -3 |
| `floor` | toward −∞ | 52 | -3 |
| `ceiling` | toward +∞ | 53 | -2 |

## How it works

Four small modules, one idea each:

| Module | Responsibility |
| --- | --- |
| `sisa/money.py` | `Money` (integer minor units + ISO currency) and the strict parser/formatter |
| `sisa/allocate.py` | Largest-remainder allocation over exact `Fraction` quotas |
| `sisa/bill.py` | Layered bill splitting: items → discount → tax → tip |
| `sisa/cli.py` | `parse` / `allocate` / `split` commands, exit 2 + `error:` on bad input |

**Allocation.** Each share starts as the floor of its exact rational
quota; the leftover units (always fewer than the number of people) go
one each to the largest fractional remainders, ties broken by larger
weight then lower index. Deterministic across runs and machines —
important when two people's phones must agree on who owes the cent.

**Layers.** A layer total (discount, tax, tip) is rounded exactly
once, from an exact rational, with a rounding mode named in the bill
(`half_even` default; also `half_up`, `down`, `up`, `floor`,
`ceiling`). It is then distributed proportionally to what each person
actually consumed, using a signed variant of the allocator so a
person with a refund line gets a proportional tax credit instead of
breaking the arithmetic. Because each layer is distributed by an
exact allocator, the columns sum by construction — there is no
"adjustment" row and no plug figure.

**Parsing.** The grammar accepts what people write and refuses the
rest, loudly:

- Symbols and ISO codes, either side: `$12.34`, `12.34 USD`, `Rp1.234,56`
- Western, European, space/NBSP, Swiss-apostrophe and Indian grouping:
  `1,234.56` · `1.234,56` · `1 234,56` · `1'234.56` · `1,23,456.78`
- Signs: `-12.34`, `−12.34` (unicode minus), `$-12.34`, `(12.34)`
- Minor-unit exponents per ISO 4217: JPY/KRW have none, BHD/KWD have
  three. Excess precision (`1.2345` USD, `¥100.5`) is refused rather
  than rounded; exact trailing zeros (`1.2300`) are accepted.
- A lone separator with three trailing digits is grouping when a
  decimal reading is impossible for the currency (`1.234` USD = 1234),
  and **ambiguous — refused** — when both readings are valid
  (`1.200` USD, `1.234` BHD, `¥1,000`). `decimal_separator=` resolves it.
- Refused: exponents, underscores, hex, `NaN`/`inf`, non-ASCII digits,
  broken grouping (`12,34.56`), mixed grouping separators, unknown
  currency codes, currency mismatches, oversized input (>500 chars,
  >100 integer digits). A 5,000-string seeded fuzz test proves random
  hostile input only ever raises `SisaError`, never crashes.

`format_money` output always re-parses to the same value — including
awkward cases like BHD 1.234 and ¥1,000, where grouping is dropped or
forced so the canonical form is never ambiguous. The test suite checks
the round-trip for every currency.

### Currencies and canonical form

Input grouping is liberal (Western, European, space/NBSP, Swiss and
Indian forms are accepted for any currency); output is one canonical
form per currency, chosen so it always re-parses to the same value.
Canonical output is therefore *not* locale formatting: `Rp1.234,56`
parses, and formats back as `Rp1,234.56`. Shared symbols are named
by code on output (`AUD 1,234.56`, never an ambiguous `$`).

| Code | Minor digits | Symbol in | Canonical example | Ambiguity trigger |
| --- | --- | --- | --- | --- |
| USD, EUR, GBP, CHF, AUD, CAD, SGD, CNY, INR, IDR | 2 | `$ € £ CHF $ $ $ ¥ ₹ Rp` | `$1,234,567.89` | `1.200` (1.20 or 1200) |
| JPY, KRW | 0 | `¥ ₩` | `¥1,234,567` | `¥1,000` (1 or 1000) |
| BHD, KWD | 3 | `BHD KWD` | `BHD 123,456.789` | `1.234 BHD` (1.234 or 1234) |

Leading zeros do not disambiguate: `0.200` and `0.001 BHD` are
refused for the same reason `1.200` is. Small BHD/KWD amounts format
zero-padded (`BHD 0001.234`) so the canonical form is never the
ambiguous one and never misreads as a grouped integer.

### Exactness guarantees

| Guarantee | Where it is proven |
| --- | --- |
| `sum(allocate(t, w)) == t`, negative totals included | property sweep, 2,000 seeded cases |
| Every share within one minor unit of its exact rational quota | same sweep, quota recomputed with `Fraction` |
| Zero weight receives exactly zero, tax/tip layers included | named tests + sweeps |
| `allocate(-t, w) == [-x for x in allocate(t, w)]` | named test + sweep |
| Every bill layer sums exactly; per-person totals sum to the grand total | 500 seeded random bills |
| `parse_money(format_money(m)) == m` for every currency | round-trip sweep incl. BHD/JPY awkward cases |
| Hostile strings raise `SisaError`, never crash | 5,000-string seeded parser fuzz |
| Deterministic tie-breaks (larger weight, then lower index) | named tie tests |

For a signed layer (a refund line inside a positive bill) the quota
is the same formula with signed weights, so a refund attracts a
proportional tax credit. When the taxable layer nets to exactly
zero, a fixed tip follows positive consumption instead of splitting
equally over people who ate nothing.

## Edge cases, named and covered

The suite is 71 tests (`python3 -m unittest discover -s tests -v`),
including seeded property sweeps: 2,000 random allocations, 1,000
signed allocations and 500 random bills, each asserting the sum and
within-one-unit invariants. Highlights:

- Ambiguous amounts refused; explicit separator resolves them
- Zero-weight participants receive exactly zero — also for tax/tip
- Negative totals, refund lines, net-negative bills (a rate tip on a
  negative base is refunded in proportion; a negative *fixed* tip or
  discount is refused, as is a discount larger than the subtotal)
- Rounding-mode ties, positive and negative (`52.5` → 52 half-even,
  53 half-up; `-2.5` → -2 / -3)
- Float/bool prices, weights and rates refused; unknown JSON fields,
  duplicate participants, unknown assignees, broken quantities refused
  with the offending field named
- Huge totals (`10**40` minor units) split exactly
- CLI: exit code 2, `error:` on stderr, no traceback, for every
  refusal; `--json` output for every command

## Limitations (stated, not hidden)

- 14 currencies are known (USD, EUR, GBP, CHF, AUD, CAD, SGD, CNY,
  INR, IDR, JPY, KRW, BHD, KWD). An unknown code is an error, never a
  guessed exponent. There is **no currency conversion** — mixing
  currencies raises.
- `$` alone means USD and `¥` alone means JPY (the common readings);
  use ISO codes for AUD/CAD/SGD/CNY. Canonical formatting does this
  automatically.
- Rates are percentage strings (`"8.875%"`) only — no basis-point or
  float form, by design. Item prices are strings, or integers meaning
  minor units.
- One tax rate and one tip per bill; per-item tax classes are out of
  scope for this entry.
- Hostile magnitudes are refused, not computed: rates above 1000%,
  weights beyond ~40 digits, and bills over 1,000,000
  participant×item cells raise instead of burning CPU. Exact
  arithmetic on absurd inputs is a denial of service, not precision.
- A near-zero taxable total with a large fixed tip produces large
  offsetting per-person shares (the exact proportional quota); the
  columns still sum, but read such a bill before paying it.

## AI tools disclosure

AI tools were used, as the rules allow: an AI coding assistant
(Muse) drafted the implementation and tests during the competition
window under the entrant's direction, and the design decisions above
— exact rational quotas, ambiguity refusal, float refusal, layered
exact distribution — were specified and reviewed by the entrant.
The behavioural claims in this README are backed by tests in
`tests/`; the worked-example table is a golden test, so the README,
demo page and CLI output cannot drift apart silently.

## Licence

MIT.
