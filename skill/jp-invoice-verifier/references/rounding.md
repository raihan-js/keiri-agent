# Tax rounding and the 1 yen ambiguity

Japanese qualified invoices round consumption tax **once per invoice per rate**, and the issuer may choose to round down (切り捨て), half up (四捨五入) or up (切り上げ). The check therefore accepts any of the three, **per rate**:

- tax-excluded amounts: `subtotal x rate / 100`
- tax-included amounts: `subtotal x rate / (100 + rate)`

computed with exact fractions, then rounded by each convention. The printed tax passes when it equals any of them. `tax_convention` in the output lists the conventions that explain every rate at once; it can be empty when an issuer rounds the 10% line one way and the 8% line another (that still passes).

## What this does not catch

When the exact value has a fraction, floor and ceil differ by exactly 1 yen. A printed tax that is wrong by 1 yen *in the direction of another convention* is therefore accepted. Example: 1,005 yen at 10% is 100.5; printing 100 or 101 passes, 99 or 102 fails. A 1 yen error in a tax line can slip through; this is a deliberate trade-off (rejecting a legal convention would flood the review queue), and the skill does not hide it. If the buyer's policy is one convention for all issuers, they should check `tax_convention` themselves or tighten `checks/tax.py`.

Also: the check proves the numbers agree with each other. If the extraction misread an amount and the totals were misread consistently, it passes.

## Not covered

Per-line tax rounding, tax on discounts or other special lines, non-10/8 rates (reported as `unknown_rate`), and invoices that print only a total.
