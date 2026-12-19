# Contributing

This is a personal research project; small, careful changes are welcome. Everything runs on **synthetic** data, and that must stay true: never put a real invoice, a real company's data or a personal name in an issue, a test, or a pull request.

## Run the tests

```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev,api]"
.venv/bin/python scripts/fetch_data.py                       # optional: the validation split for the oracle test
docker compose up -d                                         # optional: PostgreSQL for the durability tests (see .env.example); they skip without it
.venv/bin/python -m pytest -q                                # the repository: 72 passed, 1 skipped in CI
.venv/bin/python -m pytest -q skill/jp-invoice-verifier/tests   # the skill, including parity with the graph
```

Parity compares the skill's decisions with the real graph's on the frozen synthetic test set. If it fails, fix the skill, not the graph.

## Add a check

1. Put the logic in a plain module (no LangGraph, no model): a function from fields to a reason code, like `po.py` or Invoice-Check JP's `verify.py`. `graph.py` stays a thin wrapper.
2. Give failures a reason code (`area:what`), make the decision rule route them (`decide.py`), and make it fail closed if the check could not run.
3. Test it: valid and invalid cases, the edge, and a test that the invoice is routed where you expect.
4. If it changes a decision, run `keiri-gate`. The gate compares invoice by invoice with `results/gate_baseline.json` and fails if a change newly lets an unsafe invoice through. Changing the baseline is deliberate: `keiri-gate --update-baseline` in its own commit, with the reason.
5. Mirror it in `skill/jp-invoice-verifier/scripts/checks/` and run the skill's parity test.
6. No language model anywhere in the decision path, and no LLM-as-judge in the evaluation.

**Do not edit** `docs/PREREGISTRATION.md` or anything under `results/` to change a reported number. The evaluation protocol was fixed before the test sample was scored; a deviation is listed, with the original numbers kept.

## Report a wrong decision

Use the "Wrong decision" issue template. Include the invoice JSON (synthetic, or a made-up reproduction; the schema is in `skill/jp-invoice-verifier/references/schema.md`), the registry entry, PO and ledger entry involved, the decision and reasons you got, and the decision you expected and why. A reduced example that still shows the problem is the most useful thing you can send.

Please report security problems privately (a GitHub security advisory) rather than in a public issue.
