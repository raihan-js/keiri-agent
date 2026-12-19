# v0.1.2: skill 1.1 (a date fix, and shop receipts)

Changes the standalone skill `skill/jp-invoice-verifier/` (listed on Agensi, also downloadable from this release as `jp-invoice-verifier.zip`). The LangGraph agent, the frozen evaluation and `results/` are untouched.

## Fixed: the skill stopped accepting invoices after 2026-12-31
Version 1.0 copied the repository's issue-date window (2023-10-01 to 2026-12-31), which is simply where the synthetic evaluation data ends. From 2027-01-01 every invoice would have been sent to review with `schema:date_invalid` before any other check ran. The window is now 2023-10-01 to 31 days after today, which still catches a misread year. `--date-max YYYY-MM-DD` pins the upper bound for a reproducible run.

## Added: shop and restaurant receipts (適格簡易請求書)
A receipt has no addressee, but 1.0 required a `recipient_name` and treated its absence as a malformed invoice that no approval could override. `invoice_type: "simplified"` (the default is `"standard"`, unchanged) removes that requirement. A receipt that prints only the applicable rate and no tax amount (for example `内税対象金額(10%)`) can leave `tax` out when its amounts include tax: the tax check is skipped for that rate, never guessed, and the result says so in a new `notes` field. The instructions now also say how to enter a discount, a two-digit year, and what not to invent.

How these were found: the skill was run on seven real receipt photos from a public dataset (convenience store, supermarket, drugstore, restaurant, toy shop, ropeway). All seven registration numbers passed the check digit and the six that print a tax amount agreed with floor rounding; the seventh is the rate-only case. That is a smoke test of seven documents, not a validation, and it gives no accuracy figure. The dataset is CC BY-NC, so none of its data is copied into the repository: the tests use synthetic receipts of the same shapes.

## What did not change
Standard invoices behave exactly as before. The parity test still agrees with the graph on all 1,200 decisions and on 6,000 corrupted invoices; it now pins the skill to the graph's old date window, which is the one deliberate difference besides the receipt type (`docs/PACKAGING_NOTES.md`, section 7). Still validated on synthetic business invoices only; without a registry file the skill only routes to review; receipts usually print a store name rather than the legal name, so with a registry they mostly go to review (`name:different`) and a person decides.

## Tests
The skill suite has 92 tests plus parity (CI). New: the date window (default, pinned, command line), simplified invoices (type, recipient, unprinted tax, PO, recording with a named approval), and discount shapes. New example: `examples/receipt_simplified.json`.

## For Agensi buyers and ZIP users
Skill version 1.1. Same install as before; replace the old copy.
