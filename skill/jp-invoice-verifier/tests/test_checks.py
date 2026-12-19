"""Unit tests per check. Most cases are copied from the Invoice-Check JP and keiri-agent test suites; the originals test the same functions."""
import copy
import csv
import json
import random

import pytest

from checks.duplicate import Ledger
from checks.issuer import name_match
from checks.normalize import normalize_name, parse_date, strip_company_form
from checks.po_match import BUYER_MISMATCH, LINE_MISMATCH, MATCHED, NO_PO, TOTAL_MISMATCH, POLine, PoStore, PurchaseOrder, load_store, match_po
from checks.schema import check_schema
from checks.tax import LineItem, RateTotal, check_invoice_tax, expected_tax
from checks.tnumber import (check_digit, is_valid_corporate_number, is_valid_registration_number, make_corporate_number,
                            normalize_registration_number)
from checks.verify import verify
from registry_offline import OfflineRegistry, Record


# ---------------------------------------------------------------- T-number
def test_nta_own_corporate_number_is_valid():
    assert is_valid_corporate_number("7000012050002")


def test_known_registry_numbers_valid():
    assert is_valid_registration_number("T1000020012131")
    assert is_valid_registration_number("T1010001002431")


def test_changed_digit_is_invalid():
    assert not is_valid_registration_number("T1010001002432")
    assert not is_valid_registration_number("T2010001002431")


def test_normalisation_of_messy_input():
    assert normalize_registration_number("Ｔ－１０１０００１００２４３１") == "T1010001002431"
    assert normalize_registration_number("t 1010001 002431") == "T1010001002431"
    assert normalize_registration_number("T101000100243") is None
    assert normalize_registration_number("1010001002431") is None
    assert normalize_registration_number(None) is None


def test_wrong_lengths_rejected():
    assert not is_valid_corporate_number("700001205000")
    assert not is_valid_corporate_number("70000120500022")
    with pytest.raises(ValueError):
        check_digit("12345")


def test_make_corporate_number_round_trip():
    rng = random.Random(0)
    for _ in range(500):
        n = make_corporate_number("".join(rng.choice("0123456789") for _ in range(12)))
        assert len(n) == 13 and n[0] != "0" and is_valid_corporate_number(n)


def test_zero_nine_substitution_is_the_known_blind_spot():
    n = make_corporate_number("000012050002")
    assert is_valid_corporate_number(n) and n[1] == "0"
    assert is_valid_corporate_number(n[:1] + "9" + n[2:])


def test_other_single_digit_errors_are_detected():
    n = make_corporate_number("123456789012")
    for pos in range(13):
        for d in "0123456789":
            if d == n[pos] or {d, n[pos]} == {"0", "9"}:
                continue
            assert not is_valid_corporate_number(n[:pos] + d + n[pos + 1:])


# ---------------------------------------------------------------- tax
def test_rounding_conventions_differ_on_half_yen():
    assert expected_tax(1005, 10, False, "floor") == 100
    assert expected_tax(1005, 10, False, "half_up") == 101
    assert expected_tax(1005, 10, False, "ceil") == 101


def test_reduced_rate_and_tax_included():
    assert expected_tax(1234, 8, False, "floor") == 98
    assert expected_tax(1234, 8, False, "half_up") == 99
    assert expected_tax(1100, 10, True, "floor") == 100
    assert expected_tax(1105, 10, True, "ceil") == 101


def _items():
    return [LineItem("コピー用紙", 2, 500, 1000, 10), LineItem("※弁当", 3, 400, 1200, 8), LineItem("ペン", 1, 5, 5, 10)]


def _good_totals():
    return [RateTotal(10, 1005, 100), RateTotal(8, 1200, 96)]


def test_valid_invoice_passes_and_reports_convention():
    r = check_invoice_tax(_items(), _good_totals(), 1005 + 100 + 1200 + 96, tax_included=False)
    assert r.ok and r.errors == [] and r.convention == ["floor"]


def test_half_up_issuer_is_accepted():
    r = check_invoice_tax(_items(), [RateTotal(10, 1005, 101), RateTotal(8, 1200, 96)], 1005 + 101 + 1200 + 96, tax_included=False)
    assert r.ok and "half_up" in r.convention and "floor" not in r.convention


def test_mixed_conventions_across_rates_are_accepted_with_no_single_convention():
    items = [LineItem("a", 1, 1005, 1005, 10), LineItem("b", 1, 1234, 1234, 8)]
    r = check_invoice_tax(items, [RateTotal(10, 1005, 100), RateTotal(8, 1234, 99)], 1005 + 100 + 1234 + 99, tax_included=False)
    assert r.ok is True and r.convention == []


def test_one_yen_ambiguity_is_documented_behaviour():
    # 1005 * 10% = 100.5: floor 100, half-up and ceil 101. Printing 101 or 100 both pass; 99 and 102 do not.
    items = [LineItem("a", 1, 1005, 1005, 10)]
    for printed, ok in ((99, False), (100, True), (101, True), (102, False)):
        assert check_invoice_tax(items, [RateTotal(10, 1005, printed)], 1005 + printed, False).ok is ok


def test_each_error_code():
    t = check_invoice_tax(_items(), [RateTotal(10, 1005, 105), RateTotal(8, 1200, 96)], 2406, False)
    assert "tax_mismatch" in t.errors
    t = check_invoice_tax(_items(), [RateTotal(10, 1000, 100), RateTotal(8, 1200, 96)], 2396, False)
    assert "subtotal_mismatch" in t.errors
    t = check_invoice_tax(_items(), [RateTotal(10, 1005, 100)], 1105, False)
    assert "rate_missing" in t.errors
    t = check_invoice_tax(_items(), _good_totals(), 9999, False)
    assert t.errors == ["total_mismatch"]
    bad = [LineItem("x", 2, 500, 900, 10)]
    assert "line_amount_mismatch" in check_invoice_tax(bad, [RateTotal(10, 900, 90)], 990, False).errors
    assert "unknown_rate" in check_invoice_tax([LineItem("x", 1, 100, 100, 5)], [], 100, False).errors


def test_tax_included_total_is_the_sum_of_subtotals():
    items = [LineItem("a", 1, 1100, 1100, 10), LineItem("b", 1, 1080, 1080, 8)]
    totals = [RateTotal(10, 1100, 100), RateTotal(8, 1080, 80)]
    assert check_invoice_tax(items, totals, 2180, tax_included=True).ok
    assert "total_mismatch" in check_invoice_tax(items, totals, 2360, tax_included=True).errors


# ---------------------------------------------------------------- normalisation, names, schema
def test_dates_western_and_era():
    assert parse_date("令和5年10月1日") == "2023-10-01"
    assert parse_date("R5.10.1") == "2023-10-01"
    assert parse_date("令和元年5月1日") == "2019-05-01"
    assert parse_date("平成31年4月30日") == "2019-04-30"
    assert parse_date("２０２３年１０月１日") == "2023-10-01"
    assert parse_date("2023/10/1") == "2023-10-01"


def test_impossible_dates_rejected():
    assert parse_date("令和1年4月30日") is None
    assert parse_date("平成31年5月1日") is None
    assert parse_date("令和5年2月30日") is None
    assert parse_date("来月") is None


def test_company_names():
    assert normalize_name("(株)サンプル　商事") == "株式会社サンプル商事"
    assert normalize_name("㈱サンプル商事") == "株式会社サンプル商事"
    assert strip_company_form("株式会社 サンプル商事") == "サンプル商事"


def test_name_match_levels():
    assert name_match("株式会社恵友", "株式会社恵友") == "exact"
    assert name_match("(株)恵友", "株式会社恵友") == "exact"
    assert name_match("恵友", "株式会社恵友") == "same_core"
    assert name_match("株式会社恵友商事", "株式会社恵友") == "different"


def test_schema_failures_never_crash_and_are_never_approved():
    for p in (None, {}, "x", {"items": "a"}, {"issuer_name": "a", "registration_number": 5}):
        assert not verify(p).approved
    assert "schema:not_an_object" in check_schema(None)


# ---------------------------------------------------------------- registry (offline)
A = Record("T1010001002431", "株式会社恵友", "千葉県浦安市", "01", "2023-10-01", "", "")
B = Record("T1000030200015", "松本市入山辺里山辺財産区", "長野県松本市", "03", "2023-10-01", "", "2024-04-01")
C = Record("T1010001026769", "バンフ・リゾート株式会社", "長野県北佐久郡", "04", "2023-10-01", "2025-12-01", "")


def _jsonl(path, recs):
    path.write_text("\n".join(json.dumps(r.__dict__, ensure_ascii=False) for r in recs) + "\n", encoding="utf-8")
    return path


def test_status_by_invoice_date(tmp_path):
    r = OfflineRegistry([_jsonl(tmp_path / "r.jsonl", [A, B, C])])
    assert r.status("T1010001002431", "2024-05-01") == "valid"
    assert r.status("T1010001002431", "2023-09-30") == "not_yet_registered"
    assert r.status("T1000030200015", "2024-03-31") == "valid"
    assert r.status("T1000030200015", "2024-04-01") == "expired"
    assert r.status("T1010001026769", "2025-11-30") == "valid"
    assert r.status("T1010001026769", "2025-12-01") == "revoked"
    assert r.status("T9999999999999", "2024-05-01") == "not_found"


def _row(seq, reg_no, process, kind, latest, name, registered="2023-10-01"):
    r = [""] * 24
    r[0], r[1], r[2], r[3], r[4], r[5], r[6] = str(seq), reg_no, process, "0", kind, "1" if kind else "", latest
    r[7], r[11], r[18] = registered, "東京都", name
    return r


def test_nta_csv_keeps_only_current_corporate_rows_and_the_last_wins(tmp_path):
    p = tmp_path / "h_all_test_001.csv"
    rows = [_row(1, "T1010001002431", "01", "2", "1", "株式会社恵友"),
            _row(2, "T1000030200015", "01", "", "0", ""),                       # history row, dropped
            _row(3, "T1000030200015", "03", "2", "1", "財産区"),
            _row(4, "T5000000000000", "01", "1", "1", "個人"),                   # individual, dropped
            _row(5, "T1010001002431", "01", "2", "1", "株式会社恵友（改）")]    # later current row replaces the earlier
    with open(p, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, quoting=csv.QUOTE_ALL).writerows(rows)
    r = OfflineRegistry([p])
    assert r.lookup("T1000030200015").process == "03"
    assert r.lookup("T5000000000000") is None
    assert r.lookup("T1010001002431").name == "株式会社恵友（改）"
    assert OfflineRegistry([tmp_path]).lookup("T1000030200015").name == "財産区"          # a folder works too


def test_registry_errors_are_clear(tmp_path):
    with pytest.raises(ValueError, match="not found"):
        OfflineRegistry([tmp_path / "missing.csv"])
    (tmp_path / "x.txt").write_text("x")
    with pytest.raises(ValueError, match="unsupported"):
        OfflineRegistry([tmp_path / "x.txt"])
    bad = tmp_path / "sjis.csv"
    bad.write_bytes("1,T1010001002431,01,0,2,1,1,2023-10-01".encode("cp932") + "株式会社".encode("cp932") + b"\n")
    with pytest.raises(ValueError, match="UTF-8"):
        OfflineRegistry([bad]).lookup("T1010001002431")


def test_json_array_registry_answers_like_jsonl(tmp_path):
    recs = [A, B, C]
    as_jsonl = OfflineRegistry([_jsonl(tmp_path / "r.jsonl", recs)])
    (tmp_path / "r.json").write_text(json.dumps([r.__dict__ for r in recs], ensure_ascii=False), encoding="utf-8")
    (tmp_path / "wrapped.json").write_text(json.dumps({"records": [r.__dict__ for r in recs]}, ensure_ascii=False), encoding="utf-8")
    for path in (tmp_path / "r.json", tmp_path / "wrapped.json"):
        r = OfflineRegistry([path])
        for reg, day in (("T1010001002431", "2024-05-01"), ("T1010001002431", "2023-09-30"), ("T1000030200015", "2024-04-01"),
                         ("T1010001026769", "2025-12-01"), ("T9999999999999", "2024-05-01")):
            assert r.status(reg, day) == as_jsonl.status(reg, day)
        assert r.lookup("T1010001002431") == as_jsonl.lookup("T1010001002431")


def test_a_folder_reads_json_files_too(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps([A.__dict__], ensure_ascii=False), encoding="utf-8")
    _jsonl(tmp_path / "b.jsonl", [C])
    (tmp_path / "ignored.txt").write_text("x")
    r = OfflineRegistry([tmp_path])
    assert r.status("T1010001002431", "2024-05-01") == "valid" and r.status("T1010001026769", "2025-12-01") == "revoked"


def test_malformed_json_registries_are_value_errors_not_tracebacks(tmp_path):
    (tmp_path / "notjson.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError):
        OfflineRegistry([tmp_path / "notjson.json"]).lookup("T1010001002431")
    (tmp_path / "scalar.json").write_text("42", encoding="utf-8")
    with pytest.raises(ValueError, match="array of records"):
        OfflineRegistry([tmp_path / "scalar.json"]).lookup("T1010001002431")
    (tmp_path / "norecord.json").write_text(json.dumps([{"name": "x"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="malformed"):
        OfflineRegistry([tmp_path / "norecord.json"]).lookup("T1010001002431")


# ---------------------------------------------------------------- the verification layers
def _good(registry_path):
    return {"issuer_name": "株式会社恵友", "registration_number": "T1010001002431", "issue_date": "2024-05-01", "recipient_name": "合同会社受取",
            "invoice_number": "A-1", "tax_included": False, "grand_total": 1100,
            "items": [{"description": "品", "quantity": 1, "unit_price": 1000, "amount": 1000, "rate": 10}],
            "totals": [{"rate": 10, "subtotal": 1000, "tax": 100}]}


@pytest.fixture
def registry(tmp_path):
    return OfflineRegistry([_jsonl(tmp_path / "r.jsonl", [A, B, C])])


def test_clean_invoice_is_approved_at_every_layer(registry):
    v = verify(_good(None), registry)
    assert v.approved and v.reasons == []
    assert {k: x["status"] for k, x in v.layers.items()} == {"schema": "pass", "check_digit": "pass", "registry": "pass", "name": "pass", "tax": "pass"}


def test_each_failure_is_routed_by_the_right_check(registry):
    def with_(**kw):
        t = _good(None)
        t.update(kw)
        return t
    assert verify(with_(registration_number="T1010001002432"), registry).reasons[0] == "check_digit:invalid"
    unlisted = "T" + make_corporate_number("123456789012")                      # valid check digit, not in the registry
    assert verify(with_(registration_number=unlisted), registry).reasons == ["registry:not_found", "name:no_record"]
    assert verify(with_(registration_number="T1010001026769", issuer_name="バンフ・リゾート株式会社", issue_date="2026-01-01"), registry).reasons == ["registry:revoked"]
    assert verify(with_(issuer_name="株式会社別会社"), registry).reasons == ["name:different"]
    bad = _good(None)
    bad["totals"][0]["tax"] = 105
    bad["grand_total"] = 1105
    assert verify(bad, registry).reasons == ["tax:tax_mismatch"]


def test_errors_in_fields_no_check_can_see_are_approved_by_design(registry):
    t = _good(None)
    t["recipient_name"], t["invoice_number"] = "合同会社別の宛先", "INV-0"
    assert verify(t, registry).approved


def test_without_a_registry_the_registry_and_name_layers_are_unchecked_and_nothing_is_approved():
    v = verify(_good(None), None)
    assert not v.approved and v.reasons == ["registry:unchecked"]
    assert v.layers["registry"]["status"] == "unchecked" and v.layers["name"]["status"] == "unchecked"
    assert v.layers["check_digit"]["status"] == "pass" and v.layers["tax"]["status"] == "pass"


def test_schema_missing_stops_the_other_layers(registry):
    t = _good(None)
    del t["issuer_name"]
    v = verify(t, registry)
    assert v.reasons == ["schema:issuer_name_missing"]
    assert [x["status"] for k, x in v.layers.items() if k != "schema"] == ["not_run"] * 4


def test_malformed_items_do_not_stop_the_other_layers_but_skip_tax(registry):
    t = _good(None)
    t["items"] = [{"description": "x"}]
    v = verify(t, registry)
    assert v.reasons == ["schema:item_malformed"] and v.layers["registry"]["status"] == "pass" and v.layers["tax"]["status"] == "not_run"


# ---------------------------------------------------------------- duplicates
def test_duplicate_key_ignores_width_whitespace_and_own_id():
    led = Ledger([{"invoice_id": "prev-1", "supplier_reg_no": "T1010001002431", "invoice_number": "A-1"}])
    assert led.find_duplicate("T1010001002431", "A-1") == "prev-1"
    assert led.find_duplicate("Ｔ１０１０００１００２４３１", " Ａ－1 ") == "prev-1"          # NFKC and whitespace
    assert led.find_duplicate("T1010001002431", "A-1", exclude_key="prev-1") is None
    assert led.find_duplicate("T1010001002431", "A-2") is None
    assert led.find_duplicate("T1010001002431", "") is None and led.find_duplicate(None, "A-1") is None


def test_first_entry_in_insertion_order_is_reported():
    led = Ledger([{"invoice_id": "b", "supplier_reg_no": "T1010001002431", "invoice_number": "1"}, {"invoice_id": "a", "supplier_reg_no": "T1010001002431", "invoice_number": "1"}])
    assert led.find_duplicate("T1010001002431", "1") == "b"


def test_post_is_idempotent_and_the_file_round_trips(tmp_path):
    p = tmp_path / "l.json"
    assert len(Ledger.load(p)) == 0                       # missing file = empty ledger
    led = Ledger()
    led.post("x", {"supplier_reg_no": "T1010001002431", "invoice_number": "1"})
    led.post("x", {"supplier_reg_no": "T0", "invoice_number": "changed"})
    led.save(p)
    back = Ledger.load(p)
    assert len(back) == 1 and back.find_duplicate("T1010001002431", "1") == "x"
    assert sorted(q.name for q in tmp_path.iterdir()) == ["l.json"]          # the temporary file is gone


def test_malformed_ledger_is_an_error_not_an_empty_ledger(tmp_path):
    p = tmp_path / "l.json"
    p.write_text("{not json")
    with pytest.raises(ValueError):
        Ledger.load(p)
    p.write_text('{"entries": [{"no_id": 1}]}')
    with pytest.raises(ValueError):
        Ledger.load(p)


# ---------------------------------------------------------------- PO matching
def _inv():
    return {"registration_number": "T1010001002431", "recipient_name": "合同会社受取", "grand_total": 1100,
            "items": [{"description": "品", "quantity": 1, "unit_price": 1000, "amount": 1000, "rate": 10}]}


def _po(**over):
    a = dict(po_id="PO-1", supplier_reg_no="T1010001002431", buyer_name="合同会社受取", lines=(POLine("品", 1, 1000),), total=1100)
    a.update(over)
    return PurchaseOrder(**a)


def test_po_matches_when_everything_agrees():
    r = match_po(_inv(), PoStore([_po()]))
    assert (r.status, r.po_id, r.reasons) == (MATCHED, "PO-1", [])


def test_no_po_for_unknown_supplier_or_missing_number():
    assert match_po(_inv(), PoStore([])).status == NO_PO
    assert match_po({**_inv(), "registration_number": None}, PoStore([_po()])).status == NO_PO
    assert match_po(_inv(), PoStore([_po(supplier_reg_no="T0000000000000")])).status == NO_PO


def test_buyer_mismatch_and_same_core_name_is_accepted():
    r = match_po(_inv(), PoStore([_po(buyer_name="全く別の会社")]))
    assert r.status == BUYER_MISMATCH and r.reasons == ["po:buyer_mismatch"]
    assert match_po({**_inv(), "recipient_name": "受取"}, PoStore([_po()])).status == MATCHED


def test_total_and_line_mismatch_are_reported_together_in_fixed_order():
    r = match_po(_inv(), PoStore([_po(lines=(POLine("品", 2, 1000),), total=1000)]))
    assert r.status == TOTAL_MISMATCH and r.reasons == ["po:total_mismatch", "po:line_mismatch"]


def test_line_mismatch_alone_when_total_agrees():
    assert match_po(_inv(), PoStore([_po(lines=(POLine("別の品", 1, 1000),))])).status == LINE_MISMATCH


def test_tolerance_is_zero_by_default_and_configurable():
    store = PoStore([_po(total=1101)])
    assert match_po(_inv(), store).status == TOTAL_MISMATCH
    assert match_po(_inv(), store, tolerance_yen=1).status == MATCHED


def test_picks_the_closest_po_of_the_supplier_in_either_order():
    far, near = _po(po_id="PO-far", total=6100), _po()
    assert match_po(_inv(), PoStore([far, near])).po_id == "PO-1" == match_po(_inv(), PoStore([near, far])).po_id


def test_non_integer_total_never_matches():
    assert match_po({**_inv(), "grand_total": "1100"}, PoStore([_po()])).status == TOTAL_MISMATCH


def test_po_file_loader(tmp_path):
    p = tmp_path / "po.json"
    p.write_text(json.dumps([{"po_id": "P", "supplier_reg_no": "Ｔ１０１０００１００２４３１", "buyer_name": "合同会社受取", "total": 1100,
                              "lines": [{"description": "品", "quantity": 1, "unit_price": 1000}]}], ensure_ascii=False))
    assert match_po(_inv(), load_store(p)).status == MATCHED
    for bad in ("{", "[{}]", '[{"po_id": "P", "supplier_reg_no": "nope", "buyer_name": "b", "total": 1, "lines": []}]'):
        p.write_text(bad)
        with pytest.raises(ValueError):
            load_store(p)
