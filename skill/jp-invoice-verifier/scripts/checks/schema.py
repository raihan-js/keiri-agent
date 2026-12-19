"""Schema check for an extracted invoice (see references/schema.md).

Same rules as Invoice-Check JP's `verify.py`, with two deliberate differences (documented in docs/PACKAGING_NOTES.md):

* The date window no longer ends on a fixed day. The repository's window (2023-10-01 to 2026-12-31) comes from its synthetic evaluation data;
  used as it was, every invoice dated 2027 or later would be sent to review. The skill accepts dates from 2023-10-01 (when qualified invoices
  started) up to DATE_AHEAD_DAYS days after today, which still catches a misread year. `date_max` pins the upper bound (the parity test pins
  it to the repository's old window, so the two implementations are still compared on the same rule).
* `invoice_type` may be "simplified" (適格簡易請求書: the receipt a shop, restaurant, taxi or car park issues). It has no addressee, so
  `recipient_name` is not required, and when the printed amounts include tax a per-rate `tax` may be left out (such a receipt may show only the
  applicable rate, e.g. `内税対象金額(10%)`); the tax check is then skipped for that rate, never guessed. "standard" (the default) requires both as before.
"""
from datetime import date, timedelta

from .normalize import parse_date

DATE_MIN = "2023-10-01"                              # qualified invoices exist from this day
DATE_AHEAD_DAYS = 31                                 # an invoice may be dated up to this many days after today
STANDARD, SIMPLIFIED = "standard", "simplified"
INVOICE_TYPES = (STANDARD, SIMPLIFIED)


def default_date_max(today=None):
    """The latest accepted issue date (ISO string) when the caller does not pin one."""
    return ((today or date.today()) + timedelta(days=DATE_AHEAD_DAYS)).isoformat()


def invoice_type_of(p):
    """The declared type ("standard" when absent); None when the value is not one of INVOICE_TYPES."""
    t = p.get("invoice_type", STANDARD) if isinstance(p, dict) else STANDARD
    return t if t in INVOICE_TYPES else None


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def check_schema(p, date_max=None):
    errs = []
    if not isinstance(p, dict) or not p:
        return ["schema:not_an_object"]
    kind = invoice_type_of(p)
    if kind is None:
        errs.append("schema:invoice_type_invalid")
    required = ("issuer_name", "registration_number", "issue_date") + (("recipient_name",) if kind == STANDARD else ())      # an unknown type is reported once, below
    for k in required:
        if not isinstance(p.get(k), str) or not p.get(k).strip():
            errs.append(f"schema:{k}_missing")
    if not isinstance(p.get("tax_included"), bool):
        errs.append("schema:tax_included_missing")
    if _int(p.get("grand_total")) is None:
        errs.append("schema:grand_total_missing")
    items, totals = p.get("items"), p.get("totals")
    if not isinstance(items, list) or not items:
        errs.append("schema:items_missing")
    elif not all(isinstance(i, dict) and all(_int(i.get(k)) is not None for k in ("quantity", "unit_price", "amount", "rate")) and isinstance(i.get("description"), str) for i in items):
        errs.append("schema:item_malformed")
    if not isinstance(totals, list) or not totals:
        errs.append("schema:totals_missing")
    else:
        tax_may_be_unprinted = kind == SIMPLIFIED and p.get("tax_included") is True     # the applicable rate may be printed instead of the amount
        if not all(isinstance(t, dict) and all(_int(t.get(k)) is not None for k in ("rate", "subtotal"))
                   and (_int(t.get("tax")) is not None or (tax_may_be_unprinted and t.get("tax") is None)) for t in totals):
            errs.append("schema:total_malformed")
    d = parse_date(str(p.get("issue_date", ""))) if p.get("issue_date") else None
    if p.get("issue_date") and (d is None or not (DATE_MIN <= d <= (date_max or default_date_max()))):
        errs.append("schema:date_invalid")
    return errs
