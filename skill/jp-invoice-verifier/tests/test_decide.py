"""The decision rule. The first block is copied from keiri-agent's tests/test_decide.py (same function, same expectations)."""
from checks.decide import AUTO_APPROVE, HUMAN_REVIEW, REJECT, TO_OUTPUT, V2_VERIFY, V3_VERIFY_PO, GraphConfig, config_for, decide

OK_V = {"approved": True, "reasons": []}
BAD_V = {"approved": False, "reasons": ["check_digit:invalid"]}
OK_PO = {"status": "matched", "po_id": "PO-1", "reasons": []}
BAD_PO = {"status": "no_po", "po_id": None, "reasons": ["po:no_po"]}
EXT = {"issuer_name": "x"}
V1 = GraphConfig("v1_extract_only", verify=False, check_duplicates=False, match_po=False)
V2, V3 = V2_VERIFY, V3_VERIFY_PO


def test_nothing_extracted_goes_to_review_in_every_version():
    for cfg in (V1, V2, V3):
        assert decide(cfg, None, None, None, None) == (HUMAN_REVIEW, ["extraction:unparseable"])
        assert decide(cfg, {}, None, None, None)[0] == HUMAN_REVIEW


def test_v1_trusts_the_extraction():
    assert decide(V1, EXT, BAD_V, BAD_PO, "prev-1") == (AUTO_APPROVE, [])


def test_v2_follows_verification_only():
    assert decide(V2, EXT, OK_V, BAD_PO, "prev-1") == (AUTO_APPROVE, [])
    assert decide(V2, EXT, BAD_V, OK_PO, None) == (HUMAN_REVIEW, ["check_digit:invalid"])


def test_v3_needs_verification_and_po_and_rejects_duplicates():
    assert decide(V3, EXT, OK_V, OK_PO, None) == (AUTO_APPROVE, [])
    assert decide(V3, EXT, OK_V, BAD_PO, None) == (HUMAN_REVIEW, ["po:no_po"])
    assert decide(V3, EXT, BAD_V, BAD_PO, None) == (HUMAN_REVIEW, ["check_digit:invalid", "po:no_po"])
    assert decide(V3, EXT, OK_V, OK_PO, "prev-9") == (REJECT, ["duplicate_of:prev-9"])


def test_fails_closed_when_an_enabled_stage_produced_nothing():
    assert decide(V2, EXT, None, None, None) == (HUMAN_REVIEW, ["verification:missing"])
    assert decide(V3, EXT, OK_V, None, None) == (HUMAN_REVIEW, ["po:missing"])
    assert decide(V2, EXT, {"approved": False}, None, None) == (HUMAN_REVIEW, ["verification:failed"])


# ---- what the skill adds
def test_profile_follows_what_was_supplied():
    assert config_for(True, True) == V3 and config_for(False, False) == V2
    only_ledger, only_po = config_for(True, False), config_for(False, True)
    assert (only_ledger.check_duplicates, only_ledger.match_po) == (True, False)
    assert (only_po.check_duplicates, only_po.match_po) == (False, True)
    assert decide(only_ledger, EXT, OK_V, None, "prev-1") == (REJECT, ["duplicate_of:prev-1"])
    assert decide(only_po, EXT, OK_V, BAD_PO, "prev-1") == (HUMAN_REVIEW, ["po:no_po"])         # no ledger: a duplicate id is not consulted


def test_output_vocabulary():
    assert TO_OUTPUT == {AUTO_APPROVE: "post", HUMAN_REVIEW: "review", REJECT: "reject"}
