# Input and output

## Invoice (input, one JSON object)

| Field | Type | Notes |
|---|---|---|
| `invoice_type` | `"standard"` (default) or `"simplified"` | `simplified` = 適格簡易請求書, a receipt with no addressee (shop, restaurant, taxi, car park). Any other value is `schema:invoice_type_invalid` |
| `issuer_name` | string, non-empty | as printed; `(株)`, full-width and spacing variants are normalised before comparing |
| `registration_number` | string | `T` + 13 digits; spaces, dashes and full-width digits are tolerated |
| `issue_date` | string, non-empty | `YYYY-MM-DD`, or Western or era forms (`令和7年4月1日`, `R7.4.1`); must lie between 2023-10-01 and 31 days after today (`--date-max YYYY-MM-DD` pins the upper bound) |
| `recipient_name` | string, non-empty | required for `standard`; optional for `simplified` |
| `invoice_number` | string | only used as the duplicate key |
| `tax_included` | boolean | true when printed line amounts include tax |
| `items` | non-empty list | each `{"description": str, "quantity": int, "unit_price": int, "amount": int, "rate": int}`; `rate` is 10, or 8 for ※ lines |
| `totals` | non-empty list | each `{"rate": int, "subtotal": int, "tax": int}`, one per rate printed. For a `simplified` invoice whose amounts include tax, `tax` may be left out (or `null`) when the receipt prints only the applicable rate; the tax check is then skipped for that rate |
| `grand_total` | integer | yen |

A discount is a line with a negative `amount`, or a line entered at its net price; `quantity` x `unit_price` must equal `amount`.

Integers must be real JSON integers (not strings, not booleans). A missing or wrong-typed field produces a `schema:*` reason, and when a required field is missing no further check runs.

## Purchase orders (`--po`, optional)

A JSON list (or `{"purchase_orders": [...]}`) of:

```json
{"po_id": "PO-1", "supplier_reg_no": "T1234567890123", "buyer_name": "株式会社...", "total": 1100,
 "lines": [{"description": "...", "quantity": 1, "unit_price": 1000}]}
```

## Ledger (`--ledger`, optional)

`{"version": 1, "entries": [{"invoice_id": "...", "supplier_reg_no": "T...", "invoice_number": "...", ...}]}` (a bare list of entries also works). A missing file is an empty ledger; a malformed file is an error, never an empty ledger. The script writes this file only with `--commit`, through `<file>.tmp` and a rename.

## Registry (`--registry`, optional but needed to approve)

`.csv`: the NTA all-records download, UTF-8, 24 columns, no header (columns used: 1 number, 2 process, 4 kind, 6 latest, 7 registered, 9 revoked, 10 expired, 18 name). `.json`: an array of `{"reg_no", "name", "address", "process", "registered", "revoked", "expired"}` (`examples/registry_example.json`); `.jsonl` takes the same records, one per line. A folder reads every `.csv`, `.json` and `.jsonl` in it.

## Output (stdout, one JSON object; exit code 0 whenever a decision was made, 2 for an input error)

| Key | Meaning |
|---|---|
| `decision` | `post`, `review` or `reject` |
| `policy_decision` | the same in the repository's words: `auto_approve`, `human_review`, `reject` |
| `invoice_type` | `standard` or `simplified`, as read from the input |
| `profile` | `v2_verify` (no PO, no ledger), `v3_verify_po` (both), or `verify+po` / `verify+duplicates` |
| `reasons`, `reasons_explained` | codes (see `rules.md`) and a plain sentence for each |
| `checks` | `schema`, `check_digit`, `registry`, `name`, `tax`, `duplicate`, `po_match`: each `pass`, `fail`, `unchecked` or `not_run`, with codes |
| `field_coverage`, `unchecked_fields` | per field: `checked`, `partial` or `unchecked`, with how; the list of fields with no check at all |
| `notes` | things that are not failures but worth knowing, e.g. a rate whose tax amount was not printed so the tax check could not run for it |
| `tax_convention` | which of `floor`, `half_up`, `ceil` explain every rate at once (may be empty) |
| `audit` | ordered entries (ingest, verify, check_duplicate, match_po, decide, post); deterministic, no clock |
| `recorded`, `commit` | with `--commit`: whether the ledger was written, and why not if not |
| `summary` | short text for the human |
