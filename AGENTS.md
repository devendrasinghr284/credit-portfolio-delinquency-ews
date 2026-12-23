# AGENTS.md — Project Invariants & Engineering Guardrails

This file defines non-negotiable rules for contributors and automated agents working on **Credit Portfolio & Delinquency Analytics (EWS & Underwriting Engine)**.

## 1. Data Privacy & Synthetic-Only Mandate
- **Synthetic Data Only:** All loan tapes, borrower scores, bounces, and exposure numbers in `src/` and `data/` MUST be 100% synthetically generated. Never commit real customer PII, account numbers, PAN/Aadhaar identifiers, or proprietary lender extracts.
- **Zero Network Calls & Zero Secrets:** Scripts and tests must run completely offline with zero external HTTP requests and zero hardcoded API keys, tokens, or credentials.

## 2. Determinism & Reproducibility
- **Explicit Seeds:** All stochastic generation must use an explicit isolated `random.Random(seed)` instance (default `seed = 42`, configurable via `--seed`), never unseeded global random state.
- **Stable Ordering:** Exported CSV and JSON artifacts in `data/` must follow deterministic row and key ordering so repeated runs with identical parameters produce byte-identical outputs (excluding any explicitly disabled run timestamp, or keep `as_of_date` deterministic at `2026-12-31`).

## 3. RBI IRACP Day-End Classification Terminology
All SQL marts (`sql/vintage_and_dpd_mart.sql`), Python analytics (`src/portfolio_ews.py`), and tests (`tests/test_portfolio_ews.py`) MUST enforce identical day-end (`as_of_date`) delinquency boundaries aligned with **RBI IRACP (Income Recognition, Asset Classification and Provisioning)** norms:

| Classification | Day-End Overdue Rule | DPD Bucket | IFRS 9 Companion Mapping |
| :--- | :--- | :--- | :--- |
| `Current` | `DPD = 0` | `0` | Stage 1 (Performing) |
| `SMA-0` | `1 <= DPD <= 30` | `1-30` | Stage 1 Watchlist / Early Delinquency |
| `SMA-1` | `31 <= DPD <= 60` | `31-60` | Stage 2 (30+ DPD SICR Backstop) |
| `SMA-2` | `61 <= DPD <= 90` | `61-90` | Stage 2 (High-Risk SICR) |
| `NPA` | `DPD > 90` (`91+`) | `91+` | Stage 3 (Credit-Impaired / Default) |

- **PAR30 (`30+`):** Exposure-weighted share of `outstanding_principal` with `current_dpd >= 31` (`SMA-1` + `SMA-2` + `NPA`).
- **PAR90 (`90+`):** Exposure-weighted share of `outstanding_principal` with `current_dpd >= 91` (`NPA`).
- **Monotonicity Invariant:** `PAR30 >= PAR90 >= 0.0` must hold for every product, cohort, and portfolio aggregate.

## 4. Roll-Rate Transition Matrix Invariants
- Canonical ordered state space: `("Current", "SMA-0", "SMA-1", "SMA-2", "NPA")`.
- All transition probabilities must be non-negative (`0.0 <= p <= 1.0`).
- Every row in an exported roll-rate matrix (overall and per-product) must be **row-normalized** such that row entries sum to `1.0` within `1e-9` tolerance. If a sparse slice has zero prior observations in a state, apply and flag the deterministic structural prior fallback rather than emitting `NaN` or an all-zero row.

## 5. EWS Score & Policy Guardrails
- Composite EWS score must lie strictly within `[0.0, 100.0]`.
- Policy tiers must be strictly from `{"GREEN", "AMBER", "RED"}`.
- Day-end hard overrides:
  - `current_dpd >= 31` (`SMA-1` or worse) MUST classify as `RED`.
  - `1 <= current_dpd <= 30` (`SMA-0`) MUST NOT classify as `GREEN`.
- Pricing add-ons (`bps`) must be non-negative and monotonically non-decreasing across `GREEN <= AMBER <= RED`.

## 6. Visualization & Cross-Platform Safety
- Terminal ASCII output must remain pure ASCII so Windows (`cp1252`) and Linux CI (`UTF-8`) render cleanly without encoding errors.
- PNG chart generation (`matplotlib`) must fail gracefully when `matplotlib` is absent or `--no-png` is passed, never breaking core data exports or CLI exit code `0`.

## 7. Required Verification After Edits
Before committing or pushing any change, run and verify:
```bash
python src/portfolio_ews.py
pytest -q
```
