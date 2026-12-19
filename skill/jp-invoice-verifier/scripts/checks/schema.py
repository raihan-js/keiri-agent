"""Schema check for an extracted invoice (see references/schema.md). Copied from Invoice-Check JP verify.py with identical behaviour."""
from .normalize import parse_date

DATE_MIN, DATE_MAX = "2023-10-01", "2026-12-31"      # qualified invoices exist from 2023-10-01


def _int(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def check_schema(p):
    errs = []
    if not isinstance(p, dict) or not p:
        return ["schema:not_an_object"]
    for k in ("issuer_name", "registration_number", "issue_date", "recipient_name"):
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
    elif not all(isinstance(t, dict) and all(_int(t.get(k)) is not None for k in ("rate", "subtotal", "tax")) for t in totals):
        errs.append("schema:total_malformed")
    d = parse_date(str(p.get("issue_date", ""))) if p.get("issue_date") else None
    if p.get("issue_date") and (d is None or not (DATE_MIN <= d <= DATE_MAX)):
        errs.append("schema:date_invalid")
    return errs
