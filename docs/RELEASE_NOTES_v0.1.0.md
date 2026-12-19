# Keiri-Agent v0.1.0

First tagged release. A LangGraph back-office agent for Japanese qualified invoices (適格請求書): ingest, extract, verify, check duplicates, match a purchase order, then post, send to a human reviewer, or reject, with an audit trail and a state that survives a restart. Everything here runs on **synthetic** invoices, a **synthetic** registry and **synthetic** purchase orders. It is not an accounting product and gives no tax advice.

## What is in it

- **Graph** with three versions built from the same nodes (`v1_extract_only`, `v2_verify`, `v3_verify_po`). Plain-function core (`po.py`, `decide.py`, `review.py`, `ledger.py`); no language model in the decision path.
- **Human review** as a LangGraph `interrupt()`; PostgreSQL checkpoints and ledger; a review page and FastAPI service; replay of a checkpoint into a new thread.
- **Pre-registered evaluation** on 300 synthetic test invoices (`docs/PREREGISTRATION.md`, `results/REPORT.md`) and LangSmith experiments for the three versions.
- **CI gate** (`keiri-gate`): exact per-invoice comparison with a committed baseline; GitHub Action.
- **New in this release: `skill/jp-invoice-verifier/`**, the deterministic decision logic as a standalone, standard-library-only skill (no network, writes only the ledger file you name), held to the graph by a parity test. Also `LICENSES.md`, `CITATION.cff`, `CONTRIBUTING.md`, issue templates and the packaging notes (`docs/PACKAGING_NOTES.md`).

## Headline results (synthetic data; one extractor, one PO seed, one sample of 300)

Unsafe auto-approval (approved with a wrong field): v1 17.0% [12.9, 21.7], v2 4.0% [2.1, 6.9], v3 2.0% [0.7, 4.3]; automation 100%, 77.3%, 50.3%. v3's gain over v2 is mostly routing: 5 of the 6 invoices it stopped approving were routed away by the synthetic PO scenario, not detected (post-hoc analysis in the report). Durability: `durability="sync"` kept the previous step in 10 of 10 kills; the LangGraph default kept it in 0 of 10 (one setup).

## Tests

Repository: 72 passed, 1 skipped (the validation-split oracle needs `scripts/fetch_data.py`), with a PostgreSQL service. Skill: 70 passed, including parity (1,200 graph decisions and 6,000 corrupted invoices, no differences).

## Known limitations

No real invoice, registry snapshot or purchase order has been used for validation. Recipient, invoice number and issue date are not verified by any check (item text and recipient only through a PO). The 1 yen ambiguity of accepting any of three rounding conventions is documented in `skill/jp-invoice-verifier/references/rounding.md`. Sole proprietors always go to review. The extractor adapter is non-commercial (Qwen Research License) and is not part of this repository or the skill. There is no live extractor; the evaluation replays stored extractions.
