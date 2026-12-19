"""Version 1.1: the issue-date window rolls forward, and simplified invoices (適格簡易請求書, the receipt of a shop, restaurant, taxi or car park) are accepted
without a recipient. The receipts here are synthetic, built to have the shapes real receipts have: a discount line, mixed rates, a receipt that prints only
the applicable rate, a discount printed inside a line. (Seven real receipt photos from a public dataset were read and checked while building this; their data
is not copied here.)"""
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

import verify_invoice
from checks.po_match import POLine, PoStore, PurchaseOrder
from checks.schema import DATE_AHEAD_DAYS, check_schema, default_date_max, invoice_type_of
from checks.tax import RateTotal, check_invoice_tax
from checks.verify import verify
from registry_offline import OfflineRegistry

EX = Path(__file__).resolve().parent.parent / "examples"


def _load(name):
    return json.loads((EX / name).read_text(encoding="utf-8"))


@pytest.fixture
def registry():
    return OfflineRegistry([EX / "registry_example.json"])


def _standard(**kw):
    inv = _load("invoice_ok.json")
    inv.update(kw)
    return inv


def _receipt(**kw):
    inv = _load("receipt_simplified.json")
    inv.update(kw)
    return inv


def _run(inv, registry=None, store=None, ledger=None, date_max=None):
    result, _ = verify_invoice.run(inv, "t", registry, store, ledger, date_max)
    return result


# ---------------------------------------------------------------- the date window
def test_the_default_upper_bound_is_a_month_after_today():
    assert default_date_max(date(2030, 1, 1)) == "2030-02-01" and DATE_AHEAD_DAYS == 31


def test_dates_after_2026_are_accepted_by_default_and_a_misread_year_is_not():
    today = date.today()
    assert check_schema(_standard(issue_date=(today + timedelta(days=DATE_AHEAD_DAYS)).isoformat())) == []
    assert check_schema(_standard(issue_date=(today + timedelta(days=DATE_AHEAD_DAYS + 1)).isoformat())) == ["schema:date_invalid"]
    assert check_schema(_standard(issue_date="2099-01-15")) == ["schema:date_invalid"]
    assert check_schema(_standard(issue_date="2023-10-01")) == []
    assert check_schema(_standard(issue_date="2023-09-30")) == ["schema:date_invalid"]
    assert check_schema(_standard(issue_date="令和9年1月15日")) == []                       # 2027-01-15, which the first release rejected


def test_date_max_pins_the_upper_bound():
    inv = _standard(issue_date="2027-01-15")
    assert check_schema(inv, date_max="2026-12-31") == ["schema:date_invalid"]             # the repository's window
    assert check_schema(inv, date_max="2027-01-15") == []
    assert check_schema(inv, date_max="2027-01-14") == ["schema:date_invalid"]


def test_an_invoice_dated_2027_is_posted_not_sent_to_review(registry):
    inv = _standard(issue_date="2027-01-15")
    v = verify(inv, registry)
    assert v.approved and v.reasons == []
    assert _run(inv, registry)["decision"] == "post"


def test_date_max_on_the_command_line(tmp_path, capsys):
    f = tmp_path / "inv.json"
    f.write_text(json.dumps(_standard(issue_date="2027-01-15")), encoding="utf-8")
    reg = str(EX / "registry_example.json")
    assert verify_invoice.main([str(f), "--registry", reg]) == 0
    assert json.loads(capsys.readouterr().out)["decision"] == "post"
    assert verify_invoice.main([str(f), "--registry", reg, "--date-max", "2026-12-31"]) == 0
    assert json.loads(capsys.readouterr().out)["reasons"] == ["schema:date_invalid"]
    assert verify_invoice.main([str(f), "--date-max", "tomorrow"]) == 2
    assert "YYYY-MM-DD" in capsys.readouterr().err


# ---------------------------------------------------------------- simplified invoices
def test_a_standard_invoice_still_needs_a_recipient():
    inv = _receipt()
    del inv["invoice_type"]
    assert check_schema(inv) == ["schema:recipient_name_missing"]
    assert invoice_type_of(inv) == "standard"


def test_a_simplified_invoice_needs_no_recipient_and_is_posted_when_everything_checks_out(registry):
    r = _run(_receipt(), registry)
    assert r["decision"] == "post" and r["reasons"] == [] and r["invoice_type"] == "simplified"
    assert r["checks"]["schema"]["status"] == "pass" and r["checks"]["tax"]["status"] == "pass"
    assert r["field_coverage"]["recipient_name"]["status"] == "not_required"
    assert "recipient_name" not in r["unchecked_fields"]


def test_a_printed_recipient_on_a_simplified_invoice_is_fine():
    assert check_schema(_receipt(recipient_name="上様")) == []


def test_other_required_fields_are_still_required_on_a_simplified_invoice():
    for k in ("issuer_name", "registration_number", "issue_date"):
        inv = _receipt()
        del inv[k]
        assert check_schema(inv) == [f"schema:{k}_missing"]


@pytest.mark.parametrize("bad", ["Simplified", "receipt", "", None, 1, True])
def test_an_unknown_invoice_type_is_a_schema_error(bad):
    assert check_schema(_receipt(invoice_type=bad)) == ["schema:invoice_type_invalid"]


def test_the_result_names_the_type_and_a_standard_invoice_keeps_its_recipient_coverage(registry):
    r = _run(_standard(), registry)
    assert r["invoice_type"] == "standard" and r["field_coverage"]["recipient_name"]["status"] == "unchecked" and "recipient_name" in r["unchecked_fields"]


def test_a_simplified_invoice_cannot_be_matched_to_a_po_buyer(registry):
    po = PurchaseOrder("PO-1", "T4305454360012", "合同会社山吹運輸", (POLine("コピー用紙 A4", 1, 550), POLine("※ミネラルウォーター", 2, 108)), 766)
    r = _run(_receipt(), registry, store=PoStore([po]))
    assert r["decision"] == "review" and "po:buyer_mismatch" in r["reasons"]


def test_a_receipt_sent_to_review_can_now_be_recorded_with_a_named_approval(tmp_path, capsys):
    """Before 1.1 a receipt failed the schema (no recipient), and a malformed invoice can never be recorded."""
    f, ledger = tmp_path / "receipt.json", tmp_path / "ledger.json"
    f.write_text(json.dumps(_receipt()), encoding="utf-8")                                  # no registry: routed to review (registry:unchecked)
    assert verify_invoice.main([str(f), "--ledger", str(ledger), "--commit", "--human-approved", "Test Person"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["decision"] == "review" and out["recorded"] is True
    assert json.loads(ledger.read_text(encoding="utf-8"))["entries"][0]["approved_by"] == "human:Test Person"


# ---------------------------------------------------------------- a receipt that prints only the applicable rate
def _rate_only(**kw):
    inv = _receipt(items=[{"description": "乗車券 往復", "quantity": 2, "unit_price": 1900, "amount": 3800, "rate": 10}],
                   totals=[{"rate": 10, "subtotal": 3800}], grand_total=3800)
    inv.update(kw)
    return inv


def test_a_missing_tax_amount_is_allowed_only_for_simplified_tax_included_receipts():
    assert check_schema(_rate_only()) == []
    assert check_schema(_rate_only(totals=[{"rate": 10, "subtotal": 3800, "tax": None}])) == []
    standard = _rate_only()
    del standard["invoice_type"]
    standard["recipient_name"] = "合同会社山吹運輸"
    assert check_schema(standard) == ["schema:total_malformed"]
    assert check_schema(_rate_only(tax_included=False, grand_total=4180)) == ["schema:total_malformed"]       # tax-excluded amounts need the tax to total
    assert check_schema(_rate_only(totals=[{"rate": 10, "subtotal": 3800, "tax": "380"}])) == ["schema:total_malformed"]   # a wrong type is not "not printed"


def test_the_tax_check_skips_an_unprinted_amount_but_still_checks_everything_else(registry):
    v = verify(_rate_only(), registry)
    assert v.approved and v.detail["tax_not_printed"] == [10] and v.detail["tax_convention"] == []
    assert verify(_rate_only(grand_total=3801), registry).reasons == ["tax:total_mismatch"]                                   # the grand total is still checked
    wrong_sum = _rate_only(totals=[{"rate": 10, "subtotal": 3700}])
    assert verify(wrong_sum, registry).reasons == ["tax:subtotal_mismatch", "tax:total_mismatch"]                             # so are the subtotals
    mixed = _receipt(items=[{"description": "a", "quantity": 1, "unit_price": 1100, "amount": 1100, "rate": 10}, {"description": "b", "quantity": 1, "unit_price": 216, "amount": 216, "rate": 8}],
                     totals=[{"rate": 10, "subtotal": 1100}, {"rate": 8, "subtotal": 216, "tax": 17}], grand_total=1316)
    assert verify(mixed, registry).reasons == ["tax:tax_mismatch"]                                                           # a printed tax is still checked


def test_the_result_says_the_tax_was_not_checked(registry):
    r = _run(_rate_only(), registry)
    assert r["decision"] == "post" and len(r["notes"]) == 1 and "10%" in r["notes"][0]
    assert "  Note: the tax amount is not printed for the 10% rate" in verify_invoice._summary(r)
    quiet = _run(_receipt(), registry)
    assert quiet["notes"] == [] and "Note:" not in verify_invoice._summary(quiet)


def test_tax_module_reports_the_rates_it_could_not_check():
    res = check_invoice_tax([], [RateTotal(10, 6560, None)], 6560, True)
    assert res.ok and res.not_printed == [10] and res.convention == [] and res.errors == []


# ---------------------------------------------------------------- shapes real receipts have
def _discounted(inline):
    third = ({"description": "牛乳ロール 30%引", "quantity": 1, "unit_price": 159, "amount": 111, "rate": 8} if inline else
             {"description": "牛乳ロール", "quantity": 1, "unit_price": 111, "amount": 111, "rate": 8})
    return _receipt(items=[{"description": "プリン", "quantity": 1, "unit_price": 116, "amount": 116, "rate": 8}, third,
                           {"description": "リンス替", "quantity": 1, "unit_price": 778, "amount": 778, "rate": 10}],
                    totals=[{"rate": 8, "subtotal": 227, "tax": 16}, {"rate": 10, "subtotal": 778, "tax": 70}], grand_total=1005)


def test_a_discount_as_its_own_negative_line_passes():
    inv = _discounted(inline=False)
    inv["items"][1:2] = [{"description": "牛乳ロール", "quantity": 1, "unit_price": 159, "amount": 159, "rate": 8},
                         {"description": "割引(30%)", "quantity": 1, "unit_price": -48, "amount": -48, "rate": 8}]
    assert verify(inv).reasons == ["registry:unchecked"]                                                                       # only the missing registry


def test_a_discount_entered_as_the_net_price_passes_and_one_left_inside_the_line_is_flagged():
    assert verify(_discounted(inline=False)).reasons == ["registry:unchecked"]
    assert "tax:line_amount_mismatch" in verify(_discounted(inline=True)).reasons           # 1 x 159 is not 111: enter the net price (SKILL.md says so)
