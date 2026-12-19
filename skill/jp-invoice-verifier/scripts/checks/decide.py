"""The decision rule. A plain function of its inputs: no framework, no model. Copied from keiri-agent `decide.py` with identical behaviour.

Order: nothing extracted -> review; known duplicate -> reject; any failed enabled check -> review; otherwise approve. It fails closed: if a stage
the configuration enables produced no result, the invoice goes to review. The vocabulary here is the repository's (auto_approve, human_review,
reject); the command line maps it to post, review, reject.
"""
from dataclasses import dataclass

from .po_match import MATCHED

AUTO_APPROVE, HUMAN_REVIEW, REJECT = "auto_approve", "human_review", "reject"
TO_OUTPUT = {AUTO_APPROVE: "post", HUMAN_REVIEW: "review", REJECT: "reject"}


@dataclass(frozen=True)
class GraphConfig:
    name: str
    verify: bool
    check_duplicates: bool
    match_po: bool


# The versions the repository evaluates. v3 = a ledger and a PO file were supplied; v2 = neither.
V2_VERIFY = GraphConfig("v2_verify", verify=True, check_duplicates=False, match_po=False)
V3_VERIFY_PO = GraphConfig("v3_verify_po", verify=True, check_duplicates=True, match_po=True)


def config_for(has_ledger, has_po):
    """Profile from what the caller supplied. Both -> v3, neither -> v2; one of the two is a mix the repository does not evaluate."""
    if has_ledger and has_po:
        return V3_VERIFY_PO
    if not has_ledger and not has_po:
        return V2_VERIFY
    return GraphConfig("verify+duplicates" if has_ledger else "verify+po", verify=True, check_duplicates=has_ledger, match_po=has_po)


def decide(cfg, extraction, verification, po_match, duplicate_of):
    """Return (decision, reasons)."""
    if not extraction:
        return HUMAN_REVIEW, ["extraction:unparseable"]
    if cfg.check_duplicates and duplicate_of:
        return REJECT, [f"duplicate_of:{duplicate_of}"]
    reasons = []
    if cfg.verify:
        if verification is None:
            reasons.append("verification:missing")
        elif not verification.get("approved"):
            reasons += list(verification.get("reasons") or ["verification:failed"])
    if cfg.match_po:
        if po_match is None:
            reasons.append("po:missing")
        elif po_match.get("status") != MATCHED:
            reasons += list(po_match.get("reasons") or [f"po:{po_match.get('status')}"])
    return (HUMAN_REVIEW if reasons else AUTO_APPROVE), reasons
