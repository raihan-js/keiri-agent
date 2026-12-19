# AGENTS.md — keiri-agent

Wave-two project 2 (ideas-v2.json id `keiri-agent`), builds on Invoice-Check JP. Portfolio for Raihan Sikder (Tokyo ML-platform / LLMOps roles; see `../PROJECTS.md`, `../AGENTS.md`).

## What it is
A LangGraph back-office agent for Japanese qualified invoices: ingest, extract (cached or live QLoRA extractor), verify (Invoice-Check JP checks), duplicate check, PO matching, decide (auto-approve / human review / reject), post. Review pauses with `interrupt()` and resumes from the checkpoint. Evaluated offline and in LangSmith on 300 synthetic test invoices over three graph versions; a GitHub Action will fail a PR if unsafe auto-approvals rise.

## Rules
- Core logic lives in plain modules (`po.py`, `decide.py`, `review.py`, `ledger.py`, `po_synth.py`); `graph.py` is a thin LangGraph layer. Pin LangGraph / LangSmith versions (pyproject).
- `docs/PREREGISTRATION.md` is frozen before the test sample is scored: never tune rules, tolerances or the PO scenario mix on the test sample; list any deviation there, keep the original numbers.
- No LLM anywhere in the decision path; no LLM-as-judge. All data is synthetic (fictitious companies, synthetic registry and POs); never present it as an accounting product or tax advice.
- Claims follow `../../noeon-prep/content/interview/09-never-say.md`: scope every number, report nulls as nulls.
- LangSmith key: `~/.config/langsmith/key` (chmod 600). Never print it, commit it, or put it in a URL or log. `LANGSMITH_API_KEY=$(cat ~/.config/langsmith/key)` at run time.
- Workflow: one project at a time; ask before `gh repo create` / pushing / publishing; clear heavy content after shipping (`../pipeline/clear_finished_projects.py`, archive first).

## Commands
```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev,api]"
.venv/bin/python scripts/fetch_data.py          # gold + synthetic registry from the public HF dataset
.venv/bin/python -m pytest tests -q             # unit, node, graph, oracle, Postgres, restart and service tests
docker start keiri-pg                           # (or docker compose up -d) PostgreSQL for the Postgres tests; DSN in .env
.venv/bin/python scripts/render_graphs.py       # docs/graphs/*.mmd from the compiled graphs
```

## Status
- M1 graph design: DONE 2026-10-06 (state, nodes, three versions, 48 tests incl. an oracle test, diagrams, pre-registration).
- M2 durability and human approval: DONE 2026-10-06 (PostgreSQL container `keiri-pg` on 127.0.0.1:55432, `pg.py`, `ops.py`, `service.py`, review page, 3 SIGKILL tests, durability A/B: sync 10/10 vs async 0/10, replay in a separate thread; 60 tests). Always pass durability="sync".
- M3 LangSmith evaluation: DONE 2026-10-06 (pre-registered run: test300 + holdout200, `results/REPORT.md` with a labelled post-hoc analysis; dataset `keiri-eval-300-v1`; experiments `keiri-v1_extract_only-4bca9831`, `keiri-v2_verify-377590c1`, `keiri-v3_verify_po-d32192ad` match the offline run 300/300; 66 tests). Registry wrapped in a lock (sqlite race gave silent wrong answers under threads).
- M4 CI gate and release: DONE and shipped 2026-10-06 (`keiri-gate`, baseline, `.github/workflows/gate.yml`, verified in a fresh clone; repo public, CI green; article `devto_article.md` queued last; resume + portfolio card live). Not done: live vLLM extractor, LangSmith screenshots (Chrome extension was not connected). LangSmith note: every invoke and every resume is its own root trace; `list_runs` is deprecated (use `client.runs.query`); check the free-tier trace limit before experiments.
- M5 packaging: DONE 2026-12-19. `skill/jp-invoice-verifier/` is the deterministic decision step as a standalone skill (standard library only, no network, writes only the ledger file you name, with `--commit`); 70 skill tests, including a parity test against the graph (1,200 decisions with reasons on the 600 synthetic test invoices x 2 extractions, and 6,000 corrupted invoices, zero differences; breaking the tax rule or the PO buyer check makes it fail); CI runs them. Differences from the graph (documented in `docs/PACKAGING_NOTES.md`): without a registry file the skill only routes to `review` (`registry:unchecked`), and it picks the profile from the files given. Tag and release `v0.1.0` (2026-12-19), `LICENSES.md`, `CITATION.cff`, `CONTRIBUTING.md`, issue templates, good first issues #2 and #3. Listed on Agensi (live, $9 one-time, set by the owner; slug `japanese-qualified-invoice-verifier-and-router`); logo and screenshots are in `docs/agensi/` and `make_media.py` rebuilds them from real skill output. The example registry is `.json` because Agensi's MCP upload rejects `.jsonl`. Zenodo: connected 2026-12-19; v0.1.1 is the first archived release (v0.1.0 predates the connection), concept DOI 10.5281/zenodo.25424230, version DOI 10.5281/zenodo.25424231; the DOI is in `CITATION.cff` and the README badge. A free claude.ai install ZIP (`jp-invoice-verifier.zip`, no tests) is attached to the v0.1.0 and v0.1.1 releases. Skill 1.1 / release v0.1.2 (2026-12-20): fixed a date cutoff (the skill rejected invoices dated after 2026-12-31, copied from the synthetic data's window; now 2023-10-01 to 31 days after today, `--date-max` pins it) and added `invoice_type: simplified` (適格簡易請求書: no recipient, tax amount may be omitted when only the rate is printed), found by running the skill on seven real receipt photos from a public dataset (smoke test, not a validation; the dataset is CC BY-NC so none of its data is copied into the repo). Parity test pins the graph's old window (`GRAPH_DATE_MAX`); that and the receipt type are the only differences from the graph. Not done: validation on real invoices (none available; the README section says so), the NTA Web-API lookup (needs an application ID from the NTA). Owner preference: work directly in the checkout; `.claude/settings.json` (local, git-ignored) turns the background worktree guard off from the next session.
