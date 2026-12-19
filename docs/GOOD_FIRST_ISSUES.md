# Two good first issues (opened on 2026-12-19 as #2 and #3; the text is kept here)

## 1. Sole-proprietor invoices: review them for the right reason

**Problem.** A sole proprietor's registration number is not a corporate number, so it fails the check digit (`check_digit:invalid`) and every such invoice goes to review for a reason that says "wrong number". The registry data for individuals is deliberately not loaded (personal data), so the agent cannot confirm them either way.

**What to do.** Add an explicit path: when the number is well formed (T + 13 digits) but fails the corporate check digit, report a distinct reason (for example `check_digit:not_corporate`) instead of `check_digit:invalid`, still route to review, and say in the review payload that a registry lookup of an individual's number has to be done by a person. Do not load individuals' registry data.

**Done when.** Tests cover a well-formed non-corporate number and a malformed one (different reasons); the decision stays `human_review` for both; `keiri-gate` passes with no new unsafe approvals; the same change is made in `skill/jp-invoice-verifier/scripts/checks/` and the parity test passes (the reason code is part of the comparison, so update both sides together). Note that Invoice-Check JP owns `verify.py`; this may need a change there first.

## 2. A flag for one rounding convention

**Problem.** The tax check accepts the printed tax if it equals any of floor, half-up or ceil, per rate. When the exact value has a fraction, floor and ceil differ by 1 yen, so a 1 yen error toward another convention is accepted (`skill/jp-invoice-verifier/references/rounding.md`). Some organisations require one convention for all issuers.

**What to do.** Add an optional setting (default: today's behaviour) that restricts the accepted conventions, for example `--rounding floor` or a list, and report `tax:rounding_not_allowed` when the printed tax matches only a disallowed convention. Keep `tax_convention` in the output.

**Done when.** Default behaviour is unchanged (the existing tests and the gate pass unchanged); new tests cover a tax that matches only a disallowed convention, one that matches several, and an exact-integer case where all three agree; `rounding.md` and the skill's `SKILL.md` document the flag; parity still holds with the flag off.
