# Packaging notes: what the skill must replicate

Read on 2026-12-19 from `keiri-agent` (`src/keiriagent/`, commit `f5e9b6f`) and `invoice-check-jp` (`src/invoicecheck/`, commit `a1fc918`). The skill in `skill/jp-invoice-verifier/` copies these pure functions with identical behaviour; the parity test (`skill/jp-invoice-verifier/tests/test_parity.py`) enforces it against the real graph.

## 1. Invoice JSON schema (the extractor's output, `invoicecheck.extraction`)

```
{
  "issuer_name": str,
  "registration_number": "T" + 13 digits,
  "issue_date": "YYYY-MM-DD",
  "recipient_name": str,
  "invoice_number": str,
  "tax_included": bool,                        # printed amounts include tax
  "items":  [{"description": str, "quantity": int, "unit_price": int, "amount": int, "rate": 10 | 8}],
  "totals": [{"rate": 10 | 8, "subtotal": int, "tax": int}],
  "grand_total": int
}
```

`check_schema` (verify.py) requires: the four strings non-empty, `tax_included` a real bool, `grand_total` an int (bools do not count), `items` a non-empty list of dicts with int `quantity`, `unit_price`, `amount`, `rate` and a string `description`, `totals` a non-empty list of dicts with int `rate`, `subtotal`, `tax`, and an `issue_date` that parses (`parse_date`: Western or era forms) inside 2023-10-01 to 2026-12-31 (the repo's `DATE_MIN`/`DATE_MAX`). Error codes: `schema:not_an_object`, `schema:<field>_missing`, `schema:item_malformed`, `schema:total_malformed`, `schema:date_invalid`.

Behaviour to keep: if any error ends in `_missing` or `not_an_object`, verification stops there (no later layer runs). Otherwise the other layers run, except `tax`, which runs only when there are no schema errors at all.

## 2. Checks (invoice-check-jp `verify.py`, in this order of reasons)

1. **schema**, as above.
2. **check_digit**: `normalize_registration_number` (NFKC, upper-case, strip spaces and dashes; must be `T` + 13 digits) and the corporate-number check digit: `check = 9 - (sum(P_n * Q_n) mod 9)` over the 12 digits after the first, counted from the right, weights 1, 2, 1, 2, ... Failure: `check_digit:invalid`. Known blind spot: a 0 <-> 9 substitution is not detected (mod 9). A sole proprietor's number is not a corporate number, so it fails here and goes to review.
3. **registry**: `registry.status(reg, issue_date)`: `not_found`, `not_yet_registered`, `valid`, `revoked`, `expired` (date compared with the registration, revocation and expiry dates). Failure: `registry:<status>`. If the date does not parse the status is `not_found`; if the number does not parse: `registry:no_number`.
4. **name**: printed issuer name vs the registry name: `exact` (NFKC, no spaces, `(株)` spelled out), `same_core` (same without the legal form), else `different` or `no_record`. Failure: `name:<result>`.
5. **tax**: per-line `quantity * unit_price == amount`; per-rate sum of amounts equals the printed subtotal; printed tax per rate equals the expected tax under **any** of three conventions; grand total equals the sum of subtotals (tax-included) or subtotals plus taxes (tax-excluded). Failure codes (each prefixed `tax:`): `line_amount_mismatch`, `unknown_rate`, `subtotal_mismatch`, `rate_missing`, `tax_mismatch`, `total_mismatch`. Only rates 10 and 8 exist.

## 3. Tax rounding and the 1 yen ambiguity

Expected tax uses exact fractions: tax-excluded `subtotal * rate / 100`, tax-included `subtotal * rate / (100 + rate)`. Three conventions are accepted: `floor`, `half_up`, `ceil`. The printed tax passes when it equals any of them, **per rate**; the result also lists the conventions that explain every rate at once (may be empty: an issuer that rounds the 10% line down and the 8% line up still passes).

Consequence: whenever the exact value has a fraction, floor and ceil differ by 1 yen, so a printed tax that is off by exactly 1 yen in the direction of another convention is accepted. This is deliberate (the law lets the issuer choose, and one rounding per invoice per rate), and it means a 1 yen error in a tax line can slip through. The skill must say so (`references/rounding.md`).

## 4. Decision policy (`decide.py`, a plain function)

Inputs: extraction, verification result, PO match, duplicate id. Configuration flags: `verify`, `check_duplicates`, `match_po`. The three published versions are v1 (all off), v2 (`verify`), v3 (`verify` + duplicates + PO). Order of evaluation:

1. no extraction (None or empty) -> **review**, reason `extraction:unparseable`.
2. duplicates enabled and a duplicate found -> **reject**, reason `duplicate_of:<ledger id>`.
3. otherwise collect reasons: verification missing -> `verification:missing`; verification not approved -> its reasons (or `verification:failed`); PO enabled and result missing -> `po:missing`; PO status not `matched` -> its reasons (or `po:<status>`).
4. any reason -> **review**, else **auto_approve**.

It fails closed: a stage the version enables that produced no result sends the invoice to review. A review in the graph pauses with `interrupt()`; the human answers `approve`, `correct` (with corrections to listed fields) or `reject`; approve and correct then post, reject rejects. The skill's three outputs are `post` (auto_approve), `review` (human_review) and `reject`.

The skill's profile follows what the buyer supplies: registry always required to be able to approve (see 7); `--ledger` turns duplicate checking on; `--po` turns PO matching on. Both on = v3; neither = v2. One or the other is a mix the repo does not publish numbers for (the decide function supports it; the evaluation does not cover it).

## 5. Duplicate key

`find_duplicate(supplier_reg_no, invoice_number, exclude_key)`: the supplier registration number normalised as above, and the invoice number with NFKC and all whitespace removed. Both must be non-empty. The first ledger entry (in insertion order) with the same pair and a different ledger key is the duplicate. The ledger key is the invoice id; `post` is idempotent on it. Nothing else (amount, date) enters the key.

## 6. PO match rules (`po.py`, tolerance 0 yen)

A PO: `po_id`, `supplier_reg_no`, `buyer_name`, `lines` (`description`, `quantity`, `unit_price`), `total`. Candidates are the POs of the invoice's (normalised) registration number; none -> status `no_po`. The best candidate is the one with the smallest `|total - grand_total|`, ties by `po_id`. Conditions: recipient equals the PO buyer (equal after `normalize_name`, or equal after stripping the legal form); `grand_total` is an int and equals the PO total; the invoice lines equal the PO lines as multisets of (normalised description, quantity, unit price). Reasons `po:buyer_mismatch`, `po:total_mismatch`, `po:line_mismatch` (all that apply, in that order); status is the first of `no_po`, `buyer_mismatch`, `total_mismatch`, `line_mismatch`. `matched` has no reasons.

## 7. What differs between the graph and the skill (by design)

- The graph needs a registry (the evaluation used a synthetic one). The skill takes it as an optional offline file. **Without one the registry and name layers cannot run; the skill reports them `unchecked` and routes to review (`registry:unchecked`)**, because the evaluated rule never approves without them. This is the one place the skill's rule is stricter than the graph's, and it does not change any decision when a registry is supplied (parity covers that case).
- The graph's ledger is Postgres or in memory; the skill's is a JSON file at an explicit path, written only with `--commit`.
- The graph's `review` pause is replaced by returning `review` with reasons; the buyer's agent asks the human and, if approved, records with `--commit --human-approved NAME`.
- The graph audit entries carry no clock (deterministic); the skill's `audit` list does the same. Only ledger entries written by `--commit` carry a time.
- Real NTA registry: only corporations are loaded (`kind == 2`), same as the repo. Sole proprietors are not covered.
- **Issue-date window (changed in skill 1.1).** The repository accepts 2023-10-01 to 2026-12-31, the span of its synthetic data. Used as it was, the skill would send every invoice dated 2027 or later to review. The skill accepts 2023-10-01 to 31 days after today (`--date-max` pins it). The parity test pins the skill to the repository's window (`GRAPH_DATE_MAX`), so the two are still compared on one rule; this is the only parity difference. The graph and the frozen evaluation are untouched.
- **Simplified invoices (added in skill 1.1).** `invoice_type: "simplified"` (適格簡易請求書, a receipt) needs no `recipient_name`, and a per-rate `tax` may be omitted when the amounts include tax and the receipt prints only the applicable rate. The graph has no such type. Standard invoices (the default) behave exactly as before, which the parity test confirms on the same 1,200 decisions and 6,000 corrupted invoices.

## 8. Evaluation facts the listing may cite (scoped; do not extend)

From `results/REPORT.md`, synthetic data only: 300 synthetic test invoices, extractor exact match 83.0%; unsafe auto-approval (approved with a wrong field) v1 17.0%, v2 4.0%, v3 2.0%; the v3 gain is mostly routing (post-hoc, 5 of 6). The skill does not include the extractor, so none of these numbers is a claim about the skill with a different extractor; it is a claim about the decision rules on that extractor's output.
