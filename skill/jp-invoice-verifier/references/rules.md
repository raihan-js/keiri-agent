# What each check does

The rules are the ones in the keiri-agent and invoice-check-jp repositories, copied with identical behaviour and tested against them (decisions and reasons agree on 1,200 graph runs and 6,000 corrupted invoices; see the repository's `docs/PACKAGING_NOTES.md`).

## Checks, in order (reason codes in brackets)

1. **Schema** (`schema:*`). Required fields present and typed (a `simplified` invoice needs no `recipient_name`, and may omit a per-rate `tax` when its amounts include tax); date parses and lies between 2023-10-01 and 31 days after today (`--date-max` pins the upper bound). If a required field is missing nothing else runs.
2. **Check digit** (`check_digit:invalid`). `T` + 13 digits whose first digit is the corporate-number check digit: `9 - (sum of digit x weight) mod 9` over the other 12 digits from the right, weights 1, 2, 1, 2, ... Catches nearly every single-digit typo. Blind spot: swapping 0 and 9 keeps the check digit. A sole proprietor's number fails it (not a corporate number).
3. **Registry** (`registry:not_found | not_yet_registered | revoked | expired | unchecked | no_number`). The number must be in the registry file and active on the invoice date. Without a registry file: `registry:unchecked`, so the decision is review.
4. **Issuer name** (`name:different | no_record`). The printed name must equal the registry name after normalisation, or equal it without the legal form (株式会社 etc.). Catches a valid but wrong number.
5. **Tax** (`tax:line_amount_mismatch | subtotal_mismatch | rate_missing | unknown_rate | tax_mismatch | total_mismatch`). Quantity x unit price = amount; per-rate sums equal the printed subtotals; printed tax equals the expected tax under floor, half-up or ceil (per rate; `rounding.md`); the grand total equals the sum of subtotals (tax-included) or subtotals plus tax (tax-excluded).
6. **Duplicate** (`duplicate_of:<id>`), only with `--ledger`. Same supplier number and invoice number (width and spacing normalised) as an entry with a different id. Result: **reject**.
7. **PO match** (`po:no_po | buyer_mismatch | total_mismatch | line_mismatch`), only with `--po`. The supplier has a PO; the recipient equals the PO buyer (with or without the legal form); the grand total equals the PO total exactly; the lines equal the PO lines (description, quantity, unit price). The closest-total PO of the supplier is used.

## Decision

No extraction -> review (`extraction:unparseable`). A duplicate -> reject. Any failed enabled check -> review, with every failing code. Otherwise post. A stage the profile enables that gave no result also means review (fails closed). The first failing code is not the only one; all are listed.

## Why a registry file is required to approve

The evaluated rule never approves without the registry and name checks. The skill keeps that: without a registry file the result is review. Download the NTA all-records file (UTF-8 version) from the NTA's qualified-invoice-issuer publication site and pass its path. Using the data carries the NTA's terms (Public Data License 1.0: attribute the source, say it was processed, do not present the result as made by the government); the script redistributes nothing and only corporations are read.

## The online option, and why it is not here

The NTA also offers a Web-API for the same registry. It needs an application ID that the NTA issues after a notification on its site, so it cannot work out of the box, and version 1.0 stays offline so that it makes no network calls at all. Nothing in the decision logic would change: only the registry lookup would.
