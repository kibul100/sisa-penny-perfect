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

## Run it (30 seconds, clean checkout)

```bash
python3 -m sisa split examples/bill.json
python3 -m sisa parse "€1.234,56"
python3 -m sisa allocate '$100.00' 1 1 1
python3 -m unittest discover -s tests -v   # the Precision test suite
```

No installation, no dependencies, nothing to configure. The worked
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

A static demo page with this output lives in `docs/index.html`
(serve the repo with GitHub Pages, or just open the file).

## Library use

```python
from sisa import Money, allocate, parse_money, split_bill

parse_money("1,23,456.78 INR")        # Money(12345678, 'INR') Indian grouping
parse_money("1 234,56 EUR")           # Money(123456, 'EUR')
parse_money("(12.34)")                # Money(-1234, 'USD') accounting negative
parse_money("1.200")                  # raises AmbiguousAmountError
parse_money("1.200", decimal_separator=".")   # Money(120, 'USD')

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

## How it works

Three small modules, one idea each:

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

## Edge cases, named and covered

The suite is 55 tests (`python3 -m unittest discover -s tests -v`),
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

## AI tools disclosure

AI tools were used, as the rules allow: an AI coding assistant
(Muse) drafted the implementation and tests during the competition
window under the entrant's direction, and the design decisions above
— exact rational quotas, ambiguity refusal, float refusal, layered
exact distribution — were specified and reviewed by the entrant.
Every claim in this README is backed by a test in `tests/`.

## Licence

MIT. You keep all rights to your code; so do we.
