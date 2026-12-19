---
name: jp-invoice-verifier
description: Verify an already-extracted Japanese qualified invoice (適格請求書) with deterministic checks and route it to post, review or reject. Checks the T-number check digit, looks the number and issuer name up in an offline registry file, recomputes per-rate consumption tax, detects duplicates against a local ledger, matches a purchase order, and returns reasons plus an audit trail. Use when the user asks to check, approve, route or audit a Japanese invoice or 請求書 (T-number, インボイス, 消費税, 発注書 matching). No language model in the decision, no network. Validated on synthetic invoices only.
---

# Japanese qualified invoice verifier

You (the agent) read the invoice and fill a fixed JSON schema. A script then decides, with fixed rules, whether the invoice can be **posted**, needs a **person to review it**, or must be **rejected** as a duplicate. The script uses no model and no network. Python 3.10+ and nothing else.

## When to use

- The user gives you a Japanese invoice (PDF, image, text, or JSON) and wants it checked, approved, routed, or logged.
- You are building or running an accounts-payable flow and need a decision with reasons for each invoice.

## When not to use

- The invoice is not a Japanese qualified invoice (no T-number): the checks do not apply.
- The issuer is a **sole proprietor** (個人事業主): their numbers are not corporate numbers and fail the check digit by design, so every such invoice goes to review. Do not "fix" that.
- The user wants tax or accounting advice, or a filing: this is a consistency check, not advice.
- You are asked to guess a field you cannot read. Leave it out; the script will say the schema is incomplete.

## Input you must produce (full schema: `references/schema.md`)

```json
{"issuer_name": "株式会社...", "registration_number": "T1234567890123", "issue_date": "2025-04-01",
 "recipient_name": "...", "invoice_number": "...", "tax_included": false,
 "items":  [{"description": "...", "quantity": 1, "unit_price": 1000, "amount": 1000, "rate": 10}],
 "totals": [{"rate": 10, "subtotal": 1000, "tax": 100}], "grand_total": 1100}
```

Copy numbers exactly as printed (integers in yen, no commas). `rate` is 10, or 8 for lines marked ※ (reduced rate). `tax_included` is true when the printed line amounts already include tax. Era dates (令和7年4月1日) are accepted. If a field is unreadable, omit it; do not invent it.

## Files the script can use

| Option | What | Effect if missing |
|---|---|---|
| `--registry PATH...` | the NTA registry as an offline file: the all-records CSV (UTF-8), or a small `.json` or `.jsonl` file of records; a file or a folder | The number and issuer name cannot be confirmed. Result is always `review` with `registry:unchecked`. Ask the user to download the NTA file; do not skip this. |
| `--po FILE` | purchase orders (`references/schema.md`) | PO matching is off |
| `--ledger FILE` | posted invoices (JSON). Turns the duplicate check on | Duplicate check is off |

With no PO and no ledger the rule is the "verify" profile (`v2_verify`); with both it is the stricter "verify + PO + duplicates" profile (`v3_verify_po`). The output names the profile. Prefer giving both when the user has them.

## Procedure

1. **Extract.** Read the document and write the JSON to a file, e.g. `invoice.json`. Do not run the script on a guess.
2. **Run** (from the skill folder; `--invoice-id` defaults to the file name and is the ledger key):
   ```
   python3 scripts/verify_invoice.py invoice.json --registry nta_registry/ --po purchase_orders.json --ledger ledger.json
   ```
   Add `--format text` for a short summary instead of JSON.
3. **Read the result.** `decision` is `post`, `review` or `reject`; `reasons` are codes, `reasons_explained` says what each means; `checks` shows each check as `pass`, `fail`, `unchecked` or `not_run`; `unchecked_fields` lists fields nothing looked at; `audit` is the trail.
4. **Act on it.**
   - `post`: tell the user it passed every enabled check and name the profile. To record it, run again with `--commit` (needs `--ledger`); this is the only way anything is written.
   - `reject`: it duplicates a recorded invoice (`duplicate_of:<id>`). Do not record it. Show which one.
   - `review`: **stop and ask the person.** Show the reasons in plain words. They may (a) correct a misread field: fix the JSON and run again, never edit around the check; (b) approve anyway: run again with `--commit --human-approved "<their name>"`, which records the override and the reasons; (c) reject.
5. **Never** present a `review` as approved, never re-run with edited numbers to "make it pass", and never record a rejected or malformed invoice (the script refuses).

## How to present the result

Say the decision first, then the reasons in one line each, then what was not checked. Example:

> **Review needed** (profile verify + PO + duplicates). The registration number is not in the registry file (`registry:not_found`). Arithmetic, check digit and duplicate check passed. Not checked at all: recipient, invoice number and item descriptions (no PO file was supplied). Validated on synthetic invoices only; not tax advice.

Always include the "not checked" line. `post` means "no enabled check found a problem", not "the invoice is correct".

## Limits (say them when asked what this does)

- Validated on **synthetic** invoices only. No real-document validation has been run.
- Invoice number, issue date (beyond a valid range and the registration window), recipient and item descriptions are **not verified** unless a PO is supplied (then recipient and items are compared to it). A misread invoice number can also hide a duplicate.
- Tax is checked for **internal consistency** under floor, half-up or ceil, per rate; a 1 yen difference toward another convention passes (`references/rounding.md`). A consistently wrong set of numbers passes.
- Sole proprietors and individuals are not covered. Only corporations are read from the NTA file.
- Not tax, legal or accounting advice and not an accounting product. A person owns every `post`.

More: `references/rules.md` (what each check does), `references/limitations.md`.

## Examples

`examples/` has invoices and the exact outputs the script produces (`expected_*.json`): `invoice_ok.json` (post), `invoice_bad_tnumber.json` and `invoice_bad_tax.json` (review), `invoice_duplicate.json` (reject), `po_match.json` (a PO and a post under the stricter profile). The people and companies are fictitious.
