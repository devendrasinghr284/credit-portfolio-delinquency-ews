# Executive Case Brief — Credit Portfolio, Underwriting Policy & EWS Engine

**Author:** Devendra Singh Rajawat (`devendrasinghr284`)  
**Practice:** Pinkraj Dev Consultancy Services Pvt. Ltd.  
**Domain Focus:** Credit Portfolio Analytics · Underwriting Policy · Model Risk Governance · RBI IRACP & IFRS 9 Bridge  

---

## 1. Problem Framing & Strategic Context

Lending portfolios rarely fail instantaneously at 90+ days past due (NPA / IFRS 9 Stage 3). Loss emergence is preceded by observable **early warning signals (EWS)**—payment instrument bounces, bureau score migration, working-capital utilization spikes, debt-service coverage (DSCR) compression, and collateral LTV drift—combined with cohort-specific **vintage deterioration** and **roll-rate acceleration**.

While a companion **IFRS 9 ECL & Vasicek Macroeconomic Engine** quantifies forward-looking capital and lifetime expected credit loss provisions at the balance-sheet level, lenders require an operational **pre-ECL portfolio surveillance and underwriting policy control layer** that answers three immediate committee questions:

1. **Origination Quality (Vintage & Underwriting):** Which origination cohorts and product segments are seasoning worse than expected at Month-on-Book (MOB) 6, 12, and 18, and how must bureau, FOIR/DSCR, and LTV cutoffs tighten?
2. **Delinquency Velocity (RBI SMA/NPA & Roll Rates):** At day-end (`as_of_date`), how much exposure sits in `SMA-0` (`1–30 DPD`), `SMA-1` (`31–60 DPD`), `SMA-2` (`61–90 DPD`), and `NPA` (`91+ DPD`), and what fraction of `SMA-0` / `SMA-1` accounts are rolling forward rather than curing?
3. **Actionable Policy Execution (EWS `GREEN` / `AMBER` / `RED`):** How should risk-based pricing add-ons (`bps`), exposure caps, and collections workflows be routed systematically across retail, SME, and wholesale NBFC exposures?

---

## 2. Portfolio Segmentation & Product Risk Mechanics

| Segment | Collateral & Ticket Profile | Primary Risk Drivers | Underwriting Focus |
| :--- | :--- | :--- | :--- |
| **`Retail_2W`** | Secured Two-Wheeler Loans (INR 45k–165k, 18–36m) | Early-MOB NACH bounces, thin-file bureau volatility, steep depreciation | Bureau floor, down-payment (`1 - LTV`), dealer-level vintage monitoring |
| **`Retail_PL`** | Unsecured Personal Loans (INR 1L–12L, 12–60m) | FOIR overload, revolving card utilization spikes, unsecured forward roll | Strict FOIR ceiling, bureau drift trigger, risk-based pricing spread |
| **`SME_Secured`** | Secured SME Term / LAP (INR 15L–2.5Cr, 36–120m) | Cash-flow DSCR stress, OD utilization creep, collateral LTV buffer | DSCR floor (`>= 1.25x`), conservative LTV haircut, semi-annual covenant checks |
| **`Wholesale_NBFC`** | Onward-Lending to NBFCs (INR 2.5Cr–25Cr, 12–48m) | Concentration risk, underlying pool PAR drift, leverage/ALM compression | Rating-equivalent floor, hypothecation cover (`LTV <= 0.80`), covenant triggers |

---

## 3. Underwriting Cutoffs & Pricing Add-On Schedule

Underwriting and renewal reviews combine bureau/rating thresholds, serviceability (`FOIR` for Retail, `DSCR` for SME/Wholesale), collateral `LTV`, and the composite `0–100` EWS score:

### A. Segment Origination & Renewal Guardrails

| Segment | `GREEN` (Auto-Approve / BAU) | `AMBER` (Manual Underwrite / Cap) | `RED` (Decline / Freeze Limit) |
| :--- | :--- | :--- | :--- |
| **`Retail_2W`** | Bureau `>= 720`, FOIR `<= 0.50`, LTV `<= 0.80`, EWS `< 35` | Bureau `680–719`, FOIR `0.51–0.58`, LTV `0.81–0.88`, EWS `35–64.9` | Bureau `< 680`, FOIR `> 0.58`, LTV `> 0.88`, EWS `>= 65` or `DPD >= 31` |
| **`Retail_PL`** | Bureau `>= 740`, FOIR `<= 0.48`, Util `<= 65%`, EWS `< 35` | Bureau `700–739`, FOIR `0.49–0.56`, Util `66–82%`, EWS `35–64.9` | Bureau `< 700`, FOIR `> 0.56`, Util `> 82%`, EWS `>= 65` or `DPD >= 31` |
| **`SME_Secured`** | Bureau `>= 730`, DSCR `>= 1.40`, LTV `<= 0.65`, EWS `< 35` | Bureau `690–729`, DSCR `1.20–1.39`, LTV `0.66–0.75`, EWS `35–64.9` | Bureau `< 690`, DSCR `< 1.20`, LTV `> 0.75`, EWS `>= 65` or `DPD >= 31` |
| **`Wholesale_NBFC`** | Rating Score `>= 760`, DSCR `>= 1.35`, Hypoth. LTV `<= 0.75`, EWS `< 35` | Rating Score `700–759`, DSCR `1.18–1.34`, Hypoth. LTV `0.76–0.85`, EWS `35–64.9` | Rating Score `< 700`, DSCR `< 1.18`, Hypoth. LTV `> 0.85`, EWS `>= 65` or `DPD >= 31` |

### B. Risk-Based Pricing Add-Ons & Exposure Controls

| Segment | `GREEN` Add-On | `AMBER` Add-On & Control | `RED` Add-On & Control |
| :--- | :--- | :--- | :--- |
| **`Retail_2W`** | `+0 bps` | `+125 bps`, max LTV capped at `0.80` | `+350 bps` (decline new; workout pricing only) |
| **`Retail_PL`** | `+0 bps` | `+175 bps`, 25% ticket haircut | `+450 bps` (decline new; freeze top-up) |
| **`SME_Secured`** | `+0 bps` | `+100 bps`, LTV cap `0.65` + quarterly financials | `+275 bps` (freeze OD enhancement; collateral top-up) |
| **`Wholesale_NBFC`** | `+0 bps` | `+75 bps`, covenant step-up & monthly pool audit | `+225 bps` (halt fresh tranches; accelerate amortization) |

---

## 4. Collections Routing & IFRS 9 SICR Bridge

Day-end RBI IRACP buckets (`Current`, `SMA-0`, `SMA-1`, `SMA-2`, `NPA`) and EWS tiers drive automated collections assignment and map directly into IFRS 9 staging:

| Trigger / Day-End State | EWS Tier | Collections & Credit Action | IFRS 9 Companion Staging |
| :--- | :--- | :--- | :--- |
| `Current` (`0 DPD`) & `EWS < 35` | `GREEN` | `DIGITAL_PRE_DUE_NUDGE` (SMS / WhatsApp / auto-debit reminder) | **Stage 1** (12m ECL) |
| `Current` (`0 DPD`) & `35 <= EWS < 65` | `AMBER` | `SOFT_CALL_PROACTIVE_RESTRUCTURE_CHECK` (limit hygiene / bounce prevention) | **Stage 1 / Early Watchlist** |
| `SMA-0` (`1–30 DPD`) & `EWS < 65` | `AMBER` | `SOFT_CALL_PROACTIVE_RESTRUCTURE_CHECK` (T+1 bounce follow-up & promise-to-pay) | **Stage 1** (or Stage 2 if PD jump / notch downgrade) |
| `Current` / `SMA-0` with `EWS >= 65` | `RED` | `INTENSIVE_EWS_RETENTION_CALL` (relationship manager call, freeze undrawn lines) | **Stage 2 Candidate** (Qualitative SICR / Watchlist) |
| `SMA-1` (`31–60 DPD`) | `RED` | `FIELD_COLLECTION_CURE_DESK` (field visit, cure plan, moratorium/restructure screening) | **Stage 2** (`30+ DPD` rebuttable presumption) |
| `SMA-2` (`61–90 DPD`) | `RED` | `LEGAL_DEMAND_COLLATERAL_REVIEW` (statutory notice, repossession/SARFAESI prep) | **Stage 2 High-Risk** (pre-default impairment buffer) |
| `NPA` (`91+ DPD`) | `RED` | `RECOVERY_WORKOUT_IFRS9_STAGE3` (NPA tagging, write-off evaluation, collateral enforcement) | **Stage 3** (`90+ DPD` / Default, LGD workout) |

---

## 5. Model Risk Management (MRM) & Governance Controls

1. **Deterministic Audit Trail:** All synthetic loan tapes, vintage curves, roll-rate matrices, and policy assignments regenerate identically under `--seed 42`.
2. **Boundary & Matrix Integrity:** Automated pytest validation checks row-normalization (`sum == 1.0 ± 1e-9`) across all transition states, non-negativity of exposures/DPD/scores, and exact SQL-to-Python parity via `sql/vintage_and_dpd_mart.sql`.
3. **Vintage Drift Backtesting:** `2025Q3` and `2025Q4` cohorts model a realistic looser-underwriting regime (elevated `PAR30` slope from MOB 6–15) followed by `2026Q1+` cutoff tightening, demonstrating early-warning detection before losses peak in `NPA`.
4. **Zero Leakage / No Hidden State:** All EWS weights and tier thresholds are explicitly versioned constants in `src/portfolio_ews.py`, enabling transparent committee challenge and champion/challenger backtesting.
