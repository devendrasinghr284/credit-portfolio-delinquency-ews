# Credit Portfolio & Delinquency Analytics (EWS & Underwriting Engine)

An end-to-end, deterministic credit portfolio analytics, **Early Warning System (EWS)**, and **underwriting policy engine** built for **Credit Portfolio Management**, **Underwriting Policy**, and **Model Risk Management (MRM)** workflows—aligned with **RBI IRACP (`SMA-0` / `SMA-1` / `SMA-2` / `NPA`)** day-end asset classification and designed as the operational pre-ECL companion to an **IFRS 9 ECL & Vasicek Macroeconomic Engine**.

**Author:** Devendra Singh Rajawat ([GitHub: `devendrasinghr284`](https://github.com/devendrasinghr284))  
**Practice:** Pinkraj Dev Consultancy Services Pvt. Ltd.  
**License:** [MIT](LICENSE)

---

## Architecture

```mermaid
flowchart LR
    A["Synthetic Loan Tape Generator<br/>(4 Segments x 6 Vintages, Seed=42)"] --> B["ANSI SQL DPD & SMA/NPA Mart<br/>(sql/vintage_and_dpd_mart.sql)"]
    A --> C["Vintage Curve & Roll-Rate Engine<br/>(5x5 Row-Normalized Matrices)"]
    A --> D["Composite EWS Risk Scorer<br/>(0-100 Score + Day-End Overrides)"]
    C --> E["Underwriting Policy & Pricing<br/>(GREEN / AMBER / RED + bps Add-Ons)"]
    D --> E
    E --> F["CSV / JSON Exports (data/)<br/>& ASCII / PNG Charts (docs/assets/)"]
    E --> G["IFRS 9 ECL & Vasicek Bridge<br/>(Stage 1 / Stage 2 SICR / Stage 3)"]
```

### Key Capabilities
1. **Multi-Product Loan Tape Generator (`src/portfolio_ews.py`):** Simulates 4,000 synthetic loans (1,000/segment) across `Retail_2W`, `Retail_PL`, `SME_Secured`, and `Wholesale_NBFC` over 6 quarterly origination cohorts (`2025Q1`–`2026Q2`, MOB `9–24`).
2. **ANSI SQL Delinquency Mart (`sql/vintage_and_dpd_mart.sql`):** Vendor-neutral SQL CTE queries computing day-end DPD buckets (`0`, `1-30`, `31-60`, `61-90`, `91+`), RBI IRACP `SMA-0` / `SMA-1` / `SMA-2` / `NPA` classification, exposure-weighted `PAR30` & `PAR90`, vintage cohort rollups, and empirical 1-month roll-rate matrices.
3. **Row-Normalized Roll-Rate Matrices:** Exact `5x5` transition counts and row-stochastic probabilities (`sum = 1.0 ± 1e-6`), cure rates, and forward-roll rates overall and per product line.
4. **EWS Composite Scoring & Policy Routing (`GREEN` / `AMBER` / `RED`):** Blends delinquency/bounce velocity, bureau level & 6M drift, `FOIR`/`DSCR` serviceability, utilization, and collateral `LTV` into underwriting approvals, pricing add-ons (`bps`), and collections routing queues.
5. **Dual Visualization Layer:** Always renders pure-ASCII summary tables, vintage trajectory bars, and EWS tier bars to stdout; exports high-resolution PNG charts (`docs/assets/`) when `matplotlib` is installed, with graceful fallback in bare Python environments.

---

## Repository Structure

```text
credit-portfolio-delinquency-ews/
├── .github/workflows/ci.yml      # Python 3.11 smoke test (no-PNG & full) + pytest
├── AGENTS.md                     # Non-negotiable model, data, and RBI classification invariants
├── LICENSE                       # MIT License
├── README.md                     # Architecture, setup, sample output, documentation links
├── pyproject.toml                # Package metadata & pytest configuration
├── requirements.txt              # Optional visualization & test dependencies
├── docs/
│   ├── case-brief.md             # Underwriting cutoffs, pricing add-ons, collections & MRM brief
│   └── assets/                   # Generated PNG charts (when matplotlib is installed)
│       ├── vintage_par30_curves.png
│       └── ews_tier_and_roll_rate.png
├── sql/
│   └── vintage_and_dpd_mart.sql  # Portable ANSI SQL DPD / SMA-NPA / PAR / vintage mart
├── src/
│   ├── __init__.py
│   └── portfolio_ews.py          # Core analytics engine, policy router & CLI visualizer
├── data/                         # Deterministic CSV & JSON exports
│   ├── loan_tape.csv
│   ├── vintage_curves.csv
│   ├── roll_rate_matrix.csv
│   ├── ews_scored_portfolio.csv
│   ├── underwriting_policy_summary.csv
│   └── portfolio_ews_summary.json
└── tests/
    └── test_portfolio_ews.py     # Unit, SQL parity, fallback & CLI integration tests
```

---

## Quick Start & Setup

The core engine (`src/portfolio_ews.py`) uses **Python 3.11+ standard library only**, requiring zero network calls or external runtime dependencies.

### 1. Run with Zero External Dependencies (ASCII Output + `data/` Exports)
```bash
python src/portfolio_ews.py --no-png
```
*(Even without `--no-png`, if `matplotlib` is not installed, the script falls back gracefully to ASCII output without failing.)*

### 2. Full Setup with PNG Charts & Automated Tests
```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
python src/portfolio_ews.py
pytest -q
```

### 3. CLI Options
```bash
python src/portfolio_ews.py --seed 42 --loans-per-product 1000 --output-dir data --charts-dir docs/assets
```
- `--seed`: Deterministic PRNG seed (default: `42`)
- `--loans-per-product`: Synthetic loans generated per segment (default: `1000`)
- `--no-png`: Skip `matplotlib` PNG rendering and output ASCII dashboard only

---

## Sample Output (`Seed: 42`, `As-Of: 2026-12-31`)

Portfolio Totals: **4,000 loans** | **INR 2,758.56 Cr** | **SMA-0: 1.70%** | **PAR30: 1.50%** | **PAR90: 0.89%**

### Segment Surveillance & EWS Policy Mix

| Product | Loans | Exposure (INR Cr) | SMA-0 % | PAR30 % | PAR90 % | Avg EWS | GREEN % | AMBER % | RED % |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Retail_2W` | 1,000 | 4.77 | 3.64% | 4.48% | 2.37% | 24.05 | 87.9% | 7.1% | 5.0% |
| `Retail_PL` | 1,000 | 35.01 | 2.24% | 6.41% | 4.39% | 17.12 | 90.1% | 3.7% | 6.2% |
| `SME_Secured` | 1,000 | 1,000.92 | 2.87% | 2.11% | 1.22% | 15.42 | 94.6% | 3.4% | 2.0% |
| `Wholesale_NBFC` | 1,000 | 1,717.86 | 1.00% | 1.03% | 0.62% | 17.11 | 97.4% | 1.7% | 0.9% |

### Portfolio 1-Month Row-Normalized Roll-Rate Matrix (`T-1 -> T`)

| Prior State | Support | To `Current` | To `SMA-0` | To `SMA-1` | To `SMA-2` | To `NPA` | Roll Forward |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `Current` | 3,753 | 98.56% | 1.23% | 0.08% | 0.13% | 0.00% | 1.44% |
| `SMA-0` | 102 | 45.10% | 42.16% | 11.76% | 0.98% | 0.00% | 12.75% |
| `SMA-1` | 43 | 20.93% | 23.26% | 16.28% | 23.26% | 16.28% | 39.53% |
| `SMA-2` | 24 | 8.33% | 0.00% | 12.50% | 37.50% | 41.67% | 41.67% |
| `NPA` | 78 | 2.56% | 3.85% | 5.13% | 3.85% | 84.62% | 0.00% |

### Visual Outputs

![Multi-Cohort Vintage Curves](docs/assets/vintage_par30_curves.png)
![EWS Policy Tiers & Roll-Rate Matrix](docs/assets/ews_tier_and_roll_rate.png)

---

## Documentation & Governance Links

- **Executive Case Brief & Policy Matrix:** [docs/case-brief.md](docs/case-brief.md) — Underwriting cutoffs, pricing add-ons (`bps`), collections routing, and IFRS 9 SICR bridge.
- **Project Invariants & MRM Rules:** [AGENTS.md](AGENTS.md) — Synthetic-only guarantee, seed determinism, RBI IRACP day-end terminology, and matrix normalization checks.
- **ANSI SQL Data Mart:** [sql/vintage_and_dpd_mart.sql](sql/vintage_and_dpd_mart.sql) — Portable SQL queries verified against `sqlite3` in automated tests.
- **Verification Suite:** [tests/test_portfolio_ews.py](tests/test_portfolio_ews.py) & [.github/workflows/ci.yml](.github/workflows/ci.yml).
