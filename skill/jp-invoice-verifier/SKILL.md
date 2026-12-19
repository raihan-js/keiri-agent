---
name: jp-invoice-verifier
description: Verify an already-extracted Japanese qualified invoice (適格請求書) with deterministic checks and route it to post, review or reject. Checks the T-number check digit, looks the number and issuer name up in an offline registry file, recomputes per-rate consumption tax, detects duplicates against a local ledger, matches a purchase order, and returns reasons plus an audit trail. Also reads shop and restaurant receipts that carry a T-number (適格簡易請求書). Use when the user asks to check, approve, route or audit a Japanese invoice or 請求書 (T-number, インボイス, 消費税, 発注書 matching). No language model in the decision, no network. Validated on synthetic invoices only.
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

**Dates.** Write the full date. A year printed with two digits (`26年9月19日`) is 2026 only when the document makes the century plain; if it does not, ask. The accepted range runs from 2023-10-01 to a month after today.

**Discounts.** Enter a discount as its own line with a negative amount (`quantity` 1, `unit_price` and `amount` both `-48`, the rate of the discounted item), or enter the discounted line at its net price (a line printed `138 50%引 ¥69` becomes `unit_price` 69, `amount` 69). Never leave `quantity` x `unit_price` different from `amount`: the script reads that as an error in the invoice.

### Receipts and other simplified invoices (適格簡易請求書)

A receipt from a shop, restaurant, taxi or car park that shows a registration number is a simplified qualified invoice: it has no addressee. Add `"invoice_type": "simplified"` and leave `recipient_name` out (include it only if one is printed). Do **not** invent a recipient such as 上様 or the user's company to get past the schema.

If a receipt prints only the applicable rate and no tax amount (for example `内税対象金額(10%) ¥6,560`) and its amounts include tax, give the rate and the subtotal and leave `tax` out of that entry. The tax check then skips that rate, never guesses it, and the result says so in `notes`.

Receipts usually print a brand or store name, not the registered legal name, so with a registry file expect `name:different` and a review; that is the check working, and a person decides. The skill does not check that the issuer is a business allowed to issue simplified invoices. A receipt printed with a named addressee is a normal invoice: leave `invoice_type` out.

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

- Validated on **synthetic** invoices only. The only real documents it has seen are seven receipt photos from a public dataset, read and run through it as a smoke test while version 1.1 was built; that is not a validation and gives no accuracy figure.
- Invoice number, issue date (beyond a valid range and the registration window), recipient and item descriptions are **not verified** unless a PO is supplied (then recipient and items are compared to it). A misread invoice number can also hide a duplicate.
- Tax is checked for **internal consistency** under floor, half-up or ceil, per rate; a 1 yen difference toward another convention passes (`references/rounding.md`). A consistently wrong set of numbers passes.
- Sole proprietors and individuals are not covered. Only corporations are read from the NTA file.
- Receipts: the issuer's eligibility to issue a simplified invoice is not checked; a store name on a receipt usually differs from the legal name, so such receipts mostly go to review. Credit notes, multi-page invoices and lines outside the 10% / 8% rates (non-taxable, exempt) are not handled.
- Not tax, legal or accounting advice and not an accounting product. A person owns every `post`.

More: `references/rules.md` (what each check does), `references/limitations.md`.

## Examples

`examples/` has invoices and the exact outputs the script produces (`expected_*.json`): `invoice_ok.json` (post), `invoice_bad_tnumber.json` and `invoice_bad_tax.json` (review), `invoice_duplicate.json` (reject), `po_match.json` (a PO and a post under the stricter profile). The people and companies are fictitious.
