"""Terms of Polish retail treasury bonds (obligacje skarbowe) the formula knows."""

from decimal import Decimal

from django.db import models

# Every retail treasury bond has a face value of 100 PLN.
NOMINAL_PLN = Decimal(100)
# Bond values and fees are in PLN, rounded to grosze.
BOND_DECIMALS = 2
# EDO years 2+ use the CPI y/y of the month this many months before the period's first month.
CPI_LAG_MONTHS = 2


class BondType(models.TextChoices):
    EDO = "EDO", "EDO (10-year, inflation-indexed)"
    TOS = "TOS", "TOS (3-year, fixed rate)"


# Years from purchase to maturity.
BOND_TERM_YEARS: dict[str, int] = {BondType.EDO: 10, BondType.TOS: 3}
# Types whose rate from year 2 on is CPI y/y (floored at 0) plus the series margin.
INFLATION_INDEXED_TYPES = frozenset({BondType.EDO})
# Early-redemption fee per bond in the series sold in December 2026. Older series had lower
# fees (EDO 2.00, TOS 0.70 PLN); the letter of issue (list emisyjny) of each series has it.
DEFAULT_EARLY_REDEMPTION_FEES: dict[str, Decimal] = {
    BondType.EDO: Decimal("3.00"),
    BondType.TOS: Decimal("1.00"),
}
