"""Error types for Sisa.

Every failure a caller can trigger with bad input is a ``SisaError``.
The CLI turns these into ``error: ...`` on stderr with exit code 2, so a
hostile input never produces a traceback or a silently wrong amount.
"""


class SisaError(ValueError):
    """Base class for all expected, input-driven failures."""


class ParseError(SisaError):
    """A money string does not match the documented grammar."""


class AmbiguousAmountError(ParseError):
    """A money string has two valid readings and we refuse to guess.

    Example: ``1.200`` in USD is either 1.20 (decimal point) or 1200
    (grouping separator).  Guessing wrong moves money by 1000x, so the
    parser fails loudly and tells the caller how to disambiguate.
    """


class AllocationError(SisaError):
    """An allocation request cannot be satisfied exactly."""


class BillError(SisaError):
    """A bill document is structurally invalid."""
