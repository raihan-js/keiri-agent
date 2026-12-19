"""Parity: the skill must reach the same decision, with the same reasons, as the keiri-agent graph on the same inputs.

Needs the repository around the skill (keiriagent and invoicecheck installed, data/eval present); skipped when it is not there, e.g. in the
packaged skill. If this test fails, fix the skill, not the repository.

What is compared, for each of the 600 synthetic test invoices of the repository's frozen evaluation data (data/eval), each with two extractions
(the perfect one built from the gold labels, and the fine-tuned model's cached output, which has real extraction errors): the full v3 graph
(verify, duplicate check, PO match, decide; ledger seeded with the synthetic duplicates and updated by every posting, PO world built by the
repository's own generator) against the skill's pipeline fed the same registry, PO file and ledger. 1,200 decisions, reasons and all. The
verification layers are also compared on thousands of randomly corrupted invoices, which reach reasons the data does not.
"""
import copy
import json
import random
import sys
from collections import Counter
from pathlib import Path

import pytest

pytest.importorskip("keiriagent")
pytest.importorskip("invoicecheck")
pytest.importorskip("langgraph")

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "data" / "eval"
if not (DATA / "gold_test.jsonl").exists():
    pytest.skip("data/eval is not present", allow_module_level=True)

from invoicecheck.extraction import gold_to_target                      # noqa: E402
from invoicecheck.verify import verify as repo_verify                   # noqa: E402
from keiriagent.data import fresh_ledger, load_synthetic_registry, read_jsonl, stores_from_cases      # noqa: E402
from keiriagent.extractors import CachedExtractor, StaticExtractor      # noqa: E402
from keiriagent.graph import Deps, build_graph                           # noqa: E402
from keiriagent.po_synth import build_cases                              # noqa: E402
from langgraph.checkpoint.memory import InMemorySaver                    # noqa: E402

from checks.duplicate import Ledger                                      # noqa: E402
from checks.po_match import load_store                                   # noqa: E402
from checks.verify import verify as skill_verify                         # noqa: E402
from registry_offline import OfflineRegistry                             # noqa: E402
from verify_invoice import run                                           # noqa: E402

# The skill's issue-date window rolls forward (see checks/schema.py); the repository's ends on 2026-12-31 because that is where its synthetic
# data ends. Parity is checked on the repository's rule, so the skill is pinned to it here. This is the one deliberate difference.
GRAPH_DATE_MAX = "2026-12-31"

GOLD = read_jsonl(DATA / "gold_test.jsonl")
CASES = build_cases(GOLD, seed=0)
STORE, SEED = stores_from_cases(CASES)


def _po_file(tmp_path):
    """The repository's synthetic POs, written in the skill's PO file format (so the loader is part of the comparison)."""
    orders = [po for c in CASES for po in c["orders"]]
    rows = [{"po_id": o.po_id, "supplier_reg_no": o.supplier_reg_no, "buyer_name": o.buyer_name, "total": o.total,
             "lines": [{"description": l.description, "quantity": l.quantity, "unit_price": l.unit_price} for l in o.lines]} for o in orders]
    p = tmp_path / "po.json"
    p.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return p


def _graph_decisions(extractor):
    deps = Deps(extractor, load_synthetic_registry(DATA / "registry_synthetic.jsonl"), STORE, fresh_ledger(SEED))
    graph = build_graph(deps, "v3_verify_po", InMemorySaver())
    out = {}
    for g in sorted(GOLD, key=lambda x: x["invoice_id"]):
        r = graph.invoke({"invoice_id": g["invoice_id"]}, {"configurable": {"thread_id": f"parity:{g['invoice_id']}"}})
        out[g["invoice_id"]] = (r["decision"], list(r.get("decision_reasons") or []))
    return out


def _skill_decisions(extractions, tmp_path):
    registry = OfflineRegistry([DATA / "registry_synthetic.jsonl"])
    store = load_store(_po_file(tmp_path))
    ledger = Ledger(SEED)
    out = {}
    for g in sorted(GOLD, key=lambda x: x["invoice_id"]):
        i = g["invoice_id"]
        result, policy = run(copy.deepcopy(extractions(i)), i, registry, store, ledger, date_max=GRAPH_DATE_MAX)
        if policy == "auto_approve":                                    # the graph posts auto-approved invoices into the shared ledger
            ledger.post(i, {"supplier_reg_no": extractions(i).get("registration_number"), "invoice_number": extractions(i).get("invoice_number")})
        out[i] = (policy, list(result["reasons"]))
    return out


def _compare(theirs, ours, label):
    diff = [(i, theirs[i], ours[i]) for i in theirs if theirs[i] != ours[i]]
    assert not diff, f"{label}: {len(diff)} of {len(theirs)} differ; first: {diff[:3]}"
    assert set(theirs) == set(ours)


def test_perfect_extraction_decisions_are_identical(tmp_path):
    gold = {g["invoice_id"]: gold_to_target(g) for g in GOLD}
    theirs = _graph_decisions(StaticExtractor(gold))
    ours = _skill_decisions(lambda i: gold[i], tmp_path)
    _compare(theirs, ours, "perfect extraction")
    assert set(d for d, _ in ours.values()) == {"auto_approve", "human_review", "reject"}          # the set exercises every outcome


def test_fine_tuned_extractions_decisions_are_identical(tmp_path):
    cached = CachedExtractor(DATA / "qlora_test.jsonl")
    theirs = _graph_decisions(cached)
    ours = _skill_decisions(lambda i: cached.extract(i), tmp_path)
    _compare(theirs, ours, "fine-tuned extractions")
    counts = Counter(r for _, rs in ours.values() for r in rs)
    assert len(counts) >= 8, counts                                  # many different reasons were compared, not just a few


def _rows(t, key):
    """The dict rows of t[key] if it is still a list of dicts (an earlier mutation may have changed its type)."""
    v = t.get(key)
    return [r for r in v if isinstance(r, dict)] if isinstance(v, list) else []


def _bump(row, key, delta):
    if isinstance(row.get(key), int) and not isinstance(row.get(key), bool):
        row[key] += delta


def _mutations(rng, t):
    t = copy.deepcopy(t)
    for _ in range(rng.randint(1, 3)):
        kind = rng.choice(["amount", "tax", "subtotal", "total", "rate", "digit", "name", "date", "drop", "type", "flag", "swap09", "blank", "none"])
        if kind == "amount" and _rows(t, "items"):
            _bump(rng.choice(_rows(t, "items")), "amount", rng.choice([-1, 1, 10]))
        elif kind == "tax" and _rows(t, "totals"):
            _bump(rng.choice(_rows(t, "totals")), "tax", rng.choice([-1, 1, 2, 100]))
        elif kind == "subtotal" and _rows(t, "totals"):
            _bump(rng.choice(_rows(t, "totals")), "subtotal", rng.choice([-1, 1]))
        elif kind == "total":
            _bump(t, "grand_total", rng.choice([-1, 1, 1000]))
        elif kind == "rate" and _rows(t, "items"):
            rng.choice(_rows(t, "items"))["rate"] = rng.choice([8, 10, 5, 0])
        elif kind == "digit" and isinstance(t.get("registration_number"), str) and len(t["registration_number"]) > 1:
            s = t["registration_number"]
            k = rng.randrange(1, len(s))
            t["registration_number"] = s[:k] + rng.choice("0123456789") + s[k + 1:]
        elif kind == "swap09" and isinstance(t.get("registration_number"), str):
            t["registration_number"] = t["registration_number"].replace("0", "9", 1)
        elif kind == "name":
            t["issuer_name"] = rng.choice(["株式会社別会社", "(株)" + str(t.get("issuer_name", "")).replace("株式会社", ""), "", str(t.get("issuer_name", "")) + " "])
        elif kind == "date":
            t["issue_date"] = rng.choice(["2023-09-30", "2027-01-01", "令和6年3月1日", "R7.4.1", "2025/13/40", "", "2024-06-15", "2025-12-31", "2026-02-28"])
        elif kind == "drop":
            t.pop(rng.choice(["issuer_name", "registration_number", "issue_date", "recipient_name", "tax_included", "grand_total", "items", "totals"]), None)
        elif kind == "type":
            t[rng.choice(["grand_total", "tax_included", "items", "totals", "registration_number"])] = rng.choice(["x", 5, True, [], {}, None, "1000"])
        elif kind == "flag":
            t["tax_included"] = not t.get("tax_included", False)
        elif kind == "blank":
            t["recipient_name"] = "  "
        elif kind == "none":
            return rng.choice([None, {}, [], "x", 0])
    return t


def test_verification_layers_agree_on_randomly_corrupted_invoices():
    rng = random.Random(20261219)
    repo_reg = load_synthetic_registry(DATA / "registry_synthetic.jsonl")
    skill_reg = OfflineRegistry([DATA / "registry_synthetic.jsonl"])
    base = [gold_to_target(g) for g in GOLD]
    reasons, n = Counter(), 6000
    for k in range(n):
        t = _mutations(rng, rng.choice(base))
        a = repo_verify(t, repo_reg)
        b = skill_verify(t, skill_reg, date_max=GRAPH_DATE_MAX)
        assert (a.approved, list(a.reasons), dict(a.detail)) == (b.approved, list(b.reasons), dict(b.detail)), (k, t)
        reasons.update(a.reasons)
    assert len(reasons) >= 15, reasons                              # the corruptions reached a wide range of reason codes
