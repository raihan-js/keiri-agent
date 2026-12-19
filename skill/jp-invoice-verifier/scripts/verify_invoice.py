#!/usr/bin/env python3
"""Verify one extracted Japanese qualified invoice and route it: post, review or reject.

    verify_invoice.py INVOICE.json [--invoice-id ID] [--registry PATH ...] [--po PO.json] [--ledger LEDGER.json]
                      [--commit] [--human-approved NAME] [--format json|text]

Deterministic: no language model, no network. Reads only the files named on the command line. Writes only the ledger file, and only with --commit.
Exit code 0 whenever a decision was produced (the decision is in the output); 2 for a usage or input-file error.
"""
import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.dont_write_bytecode = True                       # never write __pycache__ next to the skill
sys.path.insert(0, str(Path(__file__).resolve().parent))

from checks.decide import AUTO_APPROVE, HUMAN_REVIEW, REJECT, TO_OUTPUT, config_for, decide  # noqa: E402
from checks.duplicate import Ledger  # noqa: E402
from checks.po_match import load_store, match_po  # noqa: E402
from checks.schema import SIMPLIFIED, invoice_type_of  # noqa: E402
from checks.tnumber import normalize_registration_number  # noqa: E402
from checks.verify import verify  # noqa: E402
from registry_offline import OfflineRegistry  # noqa: E402

SKILL, VERSION = "jp-invoice-verifier", "1.1"

REASON_TEXT = {
    "extraction:unparseable": "nothing usable was extracted",
    "check_digit:invalid": "the registration number fails the corporate-number check digit (or is not T + 13 digits)",
    "registry:unchecked": "no registry file was supplied, so the number and the issuer name could not be confirmed",
    "registry:not_found": "the number is not in the registry file",
    "registry:revoked": "the registration was revoked on or before the invoice date",
    "registry:expired": "the registration had expired by the invoice date",
    "registry:not_yet_registered": "the invoice is dated before the registration",
    "registry:no_number": "no readable registration number",
    "name:different": "the printed issuer name differs from the registry name for that number",
    "name:no_record": "no registry record to compare the issuer name with",
    "tax:tax_mismatch": "a printed per-rate tax matches none of floor, half-up or ceil",
    "tax:total_mismatch": "the grand total does not equal the sum of the subtotals (and taxes)",
    "tax:subtotal_mismatch": "a per-rate subtotal differs from the sum of its line amounts",
    "tax:line_amount_mismatch": "a line amount is not quantity x unit price",
    "tax:rate_missing": "a line uses a rate with no per-rate total",
    "tax:unknown_rate": "a line has a rate other than 10 or 8",
    "schema:invoice_type_invalid": "invoice_type must be \"standard\" or \"simplified\"",
    "schema:date_invalid": "the issue date does not parse, is before 2023-10-01 or is after the latest accepted date (a month after today, or --date-max)",
    "po:no_po": "no purchase order for this supplier",
    "po:buyer_mismatch": "the recipient differs from the PO buyer (a simplified invoice has no recipient to compare)",
    "po:total_mismatch": "the grand total differs from the PO total",
    "po:line_mismatch": "the invoice lines differ from the PO lines",
}


def _text_for(code):
    if code.startswith("duplicate_of:"):
        return f"already in the ledger as {code.split(':', 1)[1]} (same supplier and invoice number)"
    return REASON_TEXT.get(code) or ("the extracted fields are missing or malformed" if code.startswith("schema:") else code)


def _field_coverage(has_registry, has_po, has_ledger, simplified=False):
    cov = {
        "issuer_name": {"status": "checked" if has_registry else "unchecked", "how": "compared with the registry name" if has_registry else "needs a registry file"},
        "registration_number": {"status": "checked" if has_registry else "partial", "how": "check digit" + (" and registry lookup" if has_registry else " only")},
        "issue_date": {"status": "partial", "how": "must parse and lie between 2023-10-01 and a month after today" + (", and the registration must be valid on it" if has_registry else "") + "; whether it is the right date is not checked"},
        "tax_included": {"status": "checked", "how": "used in the tax arithmetic (a wrong flag changes the expected tax); internal consistency only"},
        "items_amounts": {"status": "checked", "how": "quantity x unit price = amount, per-rate sums; internal consistency only"},
        "totals_and_grand_total": {"status": "checked", "how": "per-rate tax under floor, half-up or ceil; grand total; internal consistency only"},
        "recipient_name": ({"status": "checked" if has_po else "unchecked", "how": "compared with the PO buyer" if has_po else "no check without a PO file"}
                           if not simplified else {"status": "not_required", "how": "a simplified invoice (適格簡易請求書) has no recipient; if one is printed it is only compared with a PO buyer"}),
        "item_descriptions": {"status": "checked" if has_po else "unchecked", "how": "compared with the PO lines" if has_po else "no check without a PO file"},
        "invoice_number": {"status": "partial" if has_ledger else "unchecked", "how": "only used as the duplicate key; a misread number is not detected" if has_ledger else "no check without a ledger file"},
    }
    return cov


def _notes(detail):
    """Things that are not failures but a reader should know."""
    rates = detail.get("tax_not_printed")
    return [f"the tax amount is not printed for the {', '.join(str(r) + '%' for r in rates)} rate, so the tax check could not run for it (the amounts, subtotals and grand total were still checked)"] if rates else []


def run(invoice, invoice_id, registry=None, store=None, ledger=None, date_max=None):
    """The whole pipeline on an in-memory invoice. Returns (result dict, details needed for --commit)."""
    cfg = config_for(ledger is not None, store is not None)
    audit = [{"node": "ingest", "event": "received", "invoice_id": invoice_id, "version": cfg.name}]
    verification = po_match = duplicate_of = None
    if invoice:
        v = verify(invoice, registry, date_max)
        verification = {"approved": v.approved, "reasons": list(v.reasons), "detail": dict(v.detail)}
        audit.append({"node": "verify", "event": "passed" if v.approved else "failed", "reasons": list(v.reasons)})
        layers = v.layers
        if ledger is not None:
            duplicate_of = ledger.find_duplicate(invoice.get("registration_number") if isinstance(invoice, dict) else None,
                                                 invoice.get("invoice_number") if isinstance(invoice, dict) else None, exclude_key=invoice_id)
            audit.append({"node": "check_duplicate", "event": "duplicate" if duplicate_of else "unique", "duplicate_of": duplicate_of})
        if store is not None:
            po_match = match_po(invoice, store).as_dict() if isinstance(invoice, dict) else None
            if po_match:
                audit.append({"node": "match_po", "event": po_match["status"], "po_id": po_match["po_id"], "reasons": po_match["reasons"]})
    else:
        layers = {}
        audit.append({"node": "verify", "event": "skipped", "why": "no extraction"})
    policy, reasons = decide(cfg, invoice, verification, po_match, duplicate_of)
    audit.append({"node": "decide", "event": policy, "reasons": reasons})
    checks = {name: {"status": (layers.get(name) or {}).get("status", "not_run"), "codes": list((layers.get(name) or {}).get("codes", []))}
              for name in ("schema", "check_digit", "registry", "name", "tax")}
    checks["duplicate"] = ({"status": "not_run", "duplicate_of": None} if ledger is None else
                           {"status": "fail" if duplicate_of else ("pass" if invoice else "not_run"), "duplicate_of": duplicate_of})
    checks["po_match"] = ({"status": "not_run", "po_id": None, "reasons": []} if store is None else
                          {"status": "not_run" if not po_match else ("pass" if po_match["status"] == "matched" else "fail"),
                           "po_id": (po_match or {}).get("po_id"), "reasons": list((po_match or {}).get("reasons", []))})
    simplified = isinstance(invoice, dict) and invoice_type_of(invoice) == SIMPLIFIED
    coverage = _field_coverage(registry is not None, store is not None, ledger is not None, simplified)
    decision = TO_OUTPUT[policy]
    result = {
        "skill": SKILL, "version": VERSION, "invoice_id": invoice_id, "invoice_type": "simplified" if simplified else "standard", "profile": cfg.name,
        "decision": decision, "policy_decision": policy, "reasons": reasons,
        "reasons_explained": {c: _text_for(c) for c in reasons},
        "checks": checks, "field_coverage": coverage,
        "unchecked_fields": sorted(k for k, v in coverage.items() if v["status"] == "unchecked"),
        "tax_convention": (verification or {}).get("detail", {}).get("tax_convention"),
        "notes": _notes((verification or {}).get("detail", {})),
        "audit": audit, "recorded": False,
    }
    return result, policy


def _summary(r):
    head = {"post": "POST", "review": "REVIEW (a person must look at it)", "reject": "REJECT"}[r["decision"]]
    lines = [f"{r['invoice_id']}: {head}"]
    lines += [f"  - {c}: {t}" for c, t in r["reasons_explained"].items()] or ["  - every enabled check passed"]
    ran = [k for k, v in r["checks"].items() if v["status"] in ("pass", "fail")]
    lines.append("  Checks run: " + (", ".join(ran) or "none") + f"  (profile {r['profile']})")
    lines += [f"  Note: {n}" for n in r["notes"]]
    if r["unchecked_fields"]:
        lines.append("  Not checked at all: " + ", ".join(r["unchecked_fields"]))
    lines.append("  Validated on synthetic invoices only; not tax or accounting advice.")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("invoice", help="JSON file with the extracted invoice (references/schema.md)")
    ap.add_argument("--invoice-id", help="id used as the ledger key (default: the file name without extension)")
    ap.add_argument("--registry", nargs="+", metavar="PATH", help="registry file(s) or folder: NTA all-records CSV (UTF-8), or .json / .jsonl records; without it nothing can be posted")
    ap.add_argument("--po", metavar="PO.json", help="purchase orders; turns PO matching on")
    ap.add_argument("--ledger", metavar="LEDGER.json", help="ledger of posted invoices; turns the duplicate check on; the only file this script writes, and only with --commit")
    ap.add_argument("--commit", action="store_true", help="record the invoice in the ledger if the decision is post (needs --ledger)")
    ap.add_argument("--human-approved", metavar="NAME", help="with --commit: a person named here approved an invoice routed to review; recorded as human:NAME")
    ap.add_argument("--date-max", metavar="YYYY-MM-DD", help="latest accepted issue date (default: 31 days after today); pin it to make a run reproducible")
    ap.add_argument("--recorded-at", help="timestamp to store with --commit (default: now, UTC)")
    ap.add_argument("--format", choices=("json", "text"), default="json")
    a = ap.parse_args(argv)
    try:
        if a.commit and not a.ledger:
            raise ValueError("--commit needs --ledger")
        if a.human_approved is not None and not a.commit:
            raise ValueError("--human-approved only makes sense with --commit")
        if a.human_approved is not None and not a.human_approved.strip():
            raise ValueError("--human-approved needs a name")
        if a.date_max is not None:
            try:
                datetime.strptime(a.date_max, "%Y-%m-%d")
            except ValueError:
                raise ValueError("--date-max must be a date written YYYY-MM-DD") from None
        path = Path(a.invoice)
        if not path.is_file():
            raise ValueError(f"invoice file not found: {path}")
        try:
            invoice = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            invoice = None                                  # not JSON: same as an extractor that returned nothing
        registry = OfflineRegistry(a.registry) if a.registry else None
        store = load_store(a.po) if a.po else None
        ledger = Ledger.load(a.ledger) if a.ledger else None
        invoice_id = a.invoice_id or path.stem
        result, policy = run(invoice, invoice_id, registry, store, ledger, a.date_max)
        if a.commit:
            malformed = (not isinstance(invoice, dict) or not invoice or any(c.startswith(("schema:", "extraction:")) for c in result["reasons"]))
            ok_to_record = not malformed and (policy == AUTO_APPROVE or (policy == HUMAN_REVIEW and a.human_approved))
            if not ok_to_record:
                result["commit"] = "not recorded: " + ("rejected invoices are never recorded" if policy == REJECT else
                                                       "the invoice is missing or malformed; correct the fields and run the check again" if malformed else
                                                       "routed to review; pass --human-approved NAME once a person approved it")
            else:
                already = invoice_id in {e["invoice_id"] for e in ledger.entries()}
                ledger.post(invoice_id, {
                    "supplier_reg_no": normalize_registration_number(invoice.get("registration_number")), "invoice_number": invoice.get("invoice_number"),
                    "issue_date": invoice.get("issue_date"), "grand_total": invoice.get("grand_total"),
                    "po_id": result["checks"]["po_match"].get("po_id"),
                    "approved_by": "auto" if policy == AUTO_APPROVE else f"human:{a.human_approved.strip()}",
                    "override_reasons": [] if policy == AUTO_APPROVE else list(result["reasons"]),
                    "recorded_at": a.recorded_at or datetime.now(timezone.utc).isoformat(timespec="seconds")})
                if not already:
                    ledger.save(a.ledger)
                result["recorded"] = not already
                result["commit"] = "already in the ledger, left unchanged" if already else f"recorded in {a.ledger}"
                result["audit"].append({"node": "post", "event": "already_posted" if already else "posted", "ledger_id": invoice_id,
                                        "approved_by": "auto" if policy == AUTO_APPROVE else f"human:{a.human_approved.strip()}"})
    except (ValueError, OSError) as e:
        print(json.dumps({"skill": SKILL, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        return 2
    result["summary"] = _summary(result)
    print(result["summary"] if a.format == "text" else json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
