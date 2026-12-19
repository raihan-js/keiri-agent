"""Per-rate tax arithmetic for qualified invoices.

For each applicable rate (10% standard, 8% reduced) the invoice shows the amount subject to that rate and the tax on it. Tax is rounded once
per invoice per rate and the issuer chooses the convention: 切り捨て (floor), 四捨五入 (round half up) or 切り上げ (ceil). The checker accepts
ANY of the three, per rate, and records which conventions explain every rate at once. A mismatch under all three is a real discrepancy.

    tax-excluded amounts:  tax = round(subtotal * rate / 100)
    tax-included amounts:  tax = round(subtotal * rate / (100 + rate))

Consequence (see references/rounding.md): when the exact value has a fraction, floor and ceil differ by 1 yen, so a printed tax that is off by
exactly 1 yen towards another convention is accepted. Exact rational arithmetic (fractions) avoids float errors on half-yen cases.
"""
import math
from dataclasses import dataclass, field
from fractions import Fraction

RATES = (10, 8)
ROUNDINGS = {
    "floor": lambda x: math.floor(x),
    "half_up": lambda x: math.floor(x + Fraction(1, 2)),
    "ceil": lambda x: math.ceil(x),
}


@dataclass
class LineItem:
    description: str
    quantity: int
    unit_price: int
    amount: int          # line amount as printed
    rate: int            # 10 or 8 (8 = the item carries the reduced-rate marker ※)


@dataclass
class RateTotal:
    rate: int
    subtotal: int        # amount subject to this rate, as printed
    tax: int             # tax for this rate, as printed; None = not printed (a simplified invoice may show only the applicable rate)


@dataclass
class TaxResult:
    ok: bool
    errors: list = field(default_factory=list)       # codes, see below
    matched: dict = field(default_factory=dict)      # rate -> list of conventions whose tax equals the printed tax
    convention: list = field(default_factory=list)   # conventions that explain every rate at once (may be empty)
    not_printed: list = field(default_factory=list)  # rates whose tax amount was not printed, so the tax check could not run for them


def expected_tax(subtotal, rate, tax_included, rounding):
    """Tax for `subtotal` at `rate` percent under one rounding convention (an int)."""
    base = Fraction(subtotal * rate, 100 + rate) if tax_included else Fraction(subtotal * rate, 100)
    return ROUNDINGS[rounding](base)


def check_invoice_tax(items, totals, grand_total, tax_included):
    """Check line amounts, per-rate subtotals, per-rate tax and the grand total.

    Error codes: line_amount_mismatch, unknown_rate, subtotal_mismatch, rate_missing, tax_mismatch, total_mismatch.
    """
    errors = []
    sums = {}
    for it in items:
        if it.rate not in RATES:
            errors.append("unknown_rate")
            continue
        if it.quantity * it.unit_price != it.amount:
            errors.append("line_amount_mismatch")
        sums[it.rate] = sums.get(it.rate, 0) + it.amount
    stated = {t.rate: t for t in totals}
    for rate, s in sums.items():
        if rate not in stated:
            errors.append("rate_missing")
        elif stated[rate].subtotal != s:
            errors.append("subtotal_mismatch")
    matched, not_printed = {}, []
    for rate, t in stated.items():
        if t.tax is None:
            not_printed.append(rate)
            continue
        matched[rate] = [name for name in ROUNDINGS if expected_tax(t.subtotal, rate, tax_included, name) == t.tax]
        if not matched[rate]:
            errors.append("tax_mismatch")
    convention = [n for n in ROUNDINGS if matched and all(n in matched[r] for r in matched)]
    subtotal_sum = sum(t.subtotal for t in totals)
    tax_sum = sum(t.tax for t in totals if t.tax is not None)      # None only occurs with tax-included amounts, where the sum is not used
    expected_total = subtotal_sum if tax_included else subtotal_sum + tax_sum
    if grand_total != expected_total:
        errors.append("total_mismatch")
    return TaxResult(ok=not errors, errors=sorted(set(errors)), matched=matched, convention=convention, not_printed=sorted(not_printed))
