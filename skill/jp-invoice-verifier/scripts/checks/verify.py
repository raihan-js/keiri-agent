"""The verification layers, run in the same order and with the same reasons as Invoice-Check JP's `verify` (full rule).

  schema -> check_digit -> registry -> name -> tax

Two differences from the repository (see schema.py): the issue-date window rolls forward (`date_max` pins it) and a simplified invoice needs no recipient.
One addition: `registry` may be None (no registry file supplied). The registry and name layers then cannot run; they are reported as
"unchecked" and the verdict carries `registry:unchecked`, so the decision is review. With a registry the result is identical to the original.
"""
from dataclasses import dataclass, field

from .issuer import name_match
from .normalize import parse_date
from .schema import check_schema
from .tax import LineItem, RateTotal, check_invoice_tax
from .tnumber import is_valid_registration_number, normalize_registration_number

LAYERS = ("schema", "check_digit", "registry", "name", "tax")
PASS, FAIL, UNCHECKED, NOT_RUN = "pass", "fail", "unchecked", "not_run"


@dataclass
class Verdict:
    approved: bool
    reasons: list = field(default_factory=list)       # failed check codes, in layer order
    detail: dict = field(default_factory=dict)
    layers: dict = field(default_factory=dict)        # layer -> {"status": pass|fail|unchecked|not_run, "codes": [...]}


def _layer(status, codes=()):
    return {"status": status, "codes": list(codes)}


def verify(pred, registry=None, date_max=None):
    reasons, detail = [], {}
    layers = {name: _layer(NOT_RUN) for name in LAYERS}
    schema_errs = check_schema(pred, date_max)
    reasons += schema_errs
    layers["schema"] = _layer(FAIL if schema_errs else PASS, schema_errs)
    if schema_errs and any(e.endswith("_missing") or e.endswith("not_an_object") for e in schema_errs):
        return Verdict(False, reasons, detail, layers)
    reg = normalize_registration_number(pred.get("registration_number"))
    iso = parse_date(str(pred.get("issue_date", "")))
    if reg and is_valid_registration_number(reg):
        layers["check_digit"] = _layer(PASS)
    else:
        reasons.append("check_digit:invalid")
        layers["check_digit"] = _layer(FAIL, ["check_digit:invalid"])
    if reg and registry is not None:
        status = registry.status(reg, iso) if iso else "not_found"
        detail["registry_status"] = status
        if status != "valid":
            reasons.append(f"registry:{status}")
        layers["registry"] = _layer(PASS if status == "valid" else FAIL, [] if status == "valid" else [f"registry:{status}"])
        rec = registry.lookup(reg)
        m = name_match(pred.get("issuer_name", ""), rec.name) if rec else "no_record"
        detail["name_match"] = m
        if m not in ("exact", "same_core"):
            reasons.append(f"name:{m}")
        layers["name"] = _layer(PASS if m in ("exact", "same_core") else FAIL, [] if m in ("exact", "same_core") else [f"name:{m}"])
    elif reg:                                          # no registry supplied: cannot confirm the number or the name
        reasons.append("registry:unchecked")
        detail["registry_status"] = "unchecked"
        layers["registry"] = _layer(UNCHECKED, ["registry:unchecked"])
        layers["name"] = _layer(UNCHECKED)
    else:
        reasons.append("registry:no_number")
        layers["registry"] = _layer(FAIL, ["registry:no_number"])
    if not schema_errs:
        res = check_invoice_tax([LineItem(i["description"], i["quantity"], i["unit_price"], i["amount"], i["rate"]) for i in pred["items"]],
                                [RateTotal(t["rate"], t["subtotal"], t.get("tax")) for t in pred["totals"]], pred["grand_total"], pred["tax_included"])
        detail["tax_convention"] = res.convention
        if res.not_printed:
            detail["tax_not_printed"] = res.not_printed          # absent for every invoice that prints its tax, so standard runs are unchanged
        codes = [f"tax:{e}" for e in res.errors]
        reasons += codes
        layers["tax"] = _layer(FAIL if codes else PASS, codes)
    return Verdict(not reasons, reasons, detail, layers)
