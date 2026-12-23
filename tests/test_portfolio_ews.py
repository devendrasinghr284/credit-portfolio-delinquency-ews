"""Automated unit, SQL-parity, and CLI smoke tests for the Portfolio EWS Engine."""

from __future__ import annotations

import builtins
import csv
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from src.portfolio_ews import (
    EWS_TIERS,
    PRODUCT_CONFIGS,
    PRODUCT_ORDER,
    STATES,
    classify_dpd,
    compute_roll_rate_matrices,
    generate_png_charts,
    generate_portfolio_and_vintages,
    run_pipeline,
    score_ews_and_policy,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_rbi_sma_npa_boundaries() -> None:
    assert classify_dpd(0) == ("0", "Current")
    assert classify_dpd(1) == ("1-30", "SMA-0")
    assert classify_dpd(30) == ("1-30", "SMA-0")
    assert classify_dpd(31) == ("31-60", "SMA-1")
    assert classify_dpd(60) == ("31-60", "SMA-1")
    assert classify_dpd(61) == ("61-90", "SMA-2")
    assert classify_dpd(90) == ("61-90", "SMA-2")
    assert classify_dpd(91) == ("91+", "NPA")
    with pytest.raises(ValueError):
        classify_dpd(-1)


def test_roll_rate_matrix_row_normalization_and_non_negativity() -> None:
    loan_tape, _ = generate_portfolio_and_vintages(seed=42, loans_per_product=1000)
    roll_rates = compute_roll_rate_matrices(loan_tape)

    expected_scopes = ("ALL_PORTFOLIO",) + PRODUCT_ORDER
    assert len(roll_rates) == len(expected_scopes) * len(STATES)

    for row in roll_rates:
        probs = [float(row[f"to_{state}"]) for state in STATES]
        assert all(0.0 <= p <= 1.0 for p in probs)
        assert sum(probs) == pytest.approx(1.0, abs=1e-6)
        assert float(row["row_sum"]) == pytest.approx(1.0, abs=1e-6)
        assert float(row["prior_exposure_inr"]) >= 0.0
        assert 0.0 <= float(row["cure_rate"]) <= 1.0
        assert 0.0 <= float(row["roll_forward_rate"]) <= 1.0
        if row["from_state"] == "Current":
            assert row["cure_rate"] == 0.0
        if row["from_state"] == "NPA":
            assert row["roll_forward_rate"] == 0.0

    # At 1,000 loans/product, portfolio scope should populate all 5 states organically.
    overall = [r for r in roll_rates if r["scope"] == "ALL_PORTFOLIO"]
    assert all(r["prior_count"] > 0 and r["is_fallback_prior"] == "False" for r in overall)


def test_non_negativity_and_par_monotonicity() -> None:
    loan_tape, vintage_curves = generate_portfolio_and_vintages(seed=42, loans_per_product=300)
    assert len(loan_tape) == 300 * len(PRODUCT_ORDER)
    assert {r["product_line"] for r in loan_tape} == set(PRODUCT_ORDER)

    for rec in loan_tape:
        assert float(rec["sanctioned_amount"]) > 0.0
        assert float(rec["outstanding_principal"]) > 0.0
        assert int(rec["current_dpd"]) >= 0
        assert int(rec["prior_dpd"]) >= 0
        assert float(rec["ltv_ratio"]) >= 0.0
        assert int(rec["bounce_count_3m"]) >= 0

    for vc in vintage_curves:
        assert float(vc["total_exposure_inr"]) > 0.0
        assert float(vc["par30_exposure_inr"]) >= float(vc["par90_exposure_inr"]) >= 0.0
        assert float(vc["par30_pct"]) >= float(vc["par90_pct"]) >= 0.0


def test_ews_tiers_guardrails_and_pricing_monotonicity() -> None:
    loan_tape, _ = generate_portfolio_and_vintages(seed=42, loans_per_product=250)
    scored, policy_summary = score_ews_and_policy(loan_tape)

    assert len(scored) == len(loan_tape)
    assert len(policy_summary) == len(PRODUCT_ORDER) * len(EWS_TIERS)

    for rec in scored:
        score = float(rec["ews_composite_score"])
        tier = rec["ews_tier"]
        dpd = int(rec["current_dpd"])
        assert 0.0 <= score <= 100.0
        assert tier in EWS_TIERS
        if dpd >= 31:
            assert tier == "RED"
        elif dpd >= 1:
            assert tier in ("AMBER", "RED")
        assert int(rec["pricing_addon_bps"]) >= 0

    for prod in PRODUCT_ORDER:
        bps = PRODUCT_CONFIGS[prod].pricing_addon_bps
        assert 0 <= bps["GREEN"] <= bps["AMBER"] <= bps["RED"]


def test_deterministic_reproducibility() -> None:
    res1 = generate_portfolio_and_vintages(seed=42, loans_per_product=120)
    res2 = generate_portfolio_and_vintages(seed=42, loans_per_product=120)
    assert res1 == res2


def test_sql_mart_parity_against_sqlite(tmp_path: Path) -> None:
    out_dir = tmp_path / "data"
    result = run_pipeline(
        seed=42,
        loans_per_product=240,
        output_dir=out_dir,
        charts_dir=tmp_path / "charts",
        generate_png=False,
    )

    conn = sqlite3.connect(":memory:")
    with (out_dir / "loan_tape.csv").open("r", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)

    conn.execute(
        """
        CREATE TABLE loan_tape (
            as_of_date TEXT,
            loan_id TEXT,
            product_line TEXT,
            origination_cohort TEXT,
            mob INTEGER,
            tenor_months INTEGER,
            sanctioned_amount REAL,
            outstanding_principal REAL,
            interest_rate_apr REAL,
            bureau_score INTEGER,
            bureau_score_change_6m INTEGER,
            serviceability_metric TEXT,
            foir_or_dscr REAL,
            ltv_ratio REAL,
            utilization_pct REAL,
            bounce_count_3m INTEGER,
            prior_dpd INTEGER,
            prior_dpd_bucket TEXT,
            prior_sma_npa_class TEXT,
            current_dpd INTEGER,
            current_dpd_bucket TEXT,
            sma_npa_class TEXT
        )
        """
    )
    cols = list(rows[0].keys())
    placeholders = ", ".join(["?"] * len(cols))
    conn.executemany(
        f"INSERT INTO loan_tape ({', '.join(cols)}) VALUES ({placeholders})",
        [[r[c] for c in cols] for r in rows],
    )

    sql_text = (REPO_ROOT / "sql" / "vintage_and_dpd_mart.sql").read_text(encoding="utf-8")
    statements = [stmt.strip() for stmt in sql_text.split(";") if stmt.strip()]
    # Filter out comment-only fragments if any
    queries = [s for s in statements if any(line.strip() and not line.strip().startswith("--") for line in s.splitlines())]
    assert len(queries) == 4

    # Query 1: Portfolio PAR30/PAR90 by product matches Python summary
    q1 = conn.execute(queries[0]).fetchall()
    assert len(q1) == 4
    py_by_prod = {r["product_line"]: r for r in result["summary"]["by_product"]}
    for prod, cnt, tot_exp, _cur, _s0, _s1, _s2, _npa, par30_pct, par90_pct in q1:
        assert cnt == py_by_prod[prod]["loan_count"]
        assert par30_pct == pytest.approx(py_by_prod[prod]["par30_pct"], abs=0.02)
        assert par90_pct == pytest.approx(py_by_prod[prod]["par90_pct"], abs=0.02)
        assert par30_pct >= par90_pct

    # Query 2: Cohort x Product summary (4 products x 6 cohorts = 24 rows)
    q2 = conn.execute(queries[1]).fetchall()
    assert len(q2) == 24

    # Query 3: Roll-rate rows normalized to ~1.0
    q3 = conn.execute(queries[2]).fetchall()
    assert len(q3) >= 4
    for row in q3:
        row_probs = [float(x) for x in row[3:8]]
        assert sum(row_probs) == pytest.approx(1.0, abs=1e-4)

    # Query 4: DPD bucket shares sum to 100%
    q4 = conn.execute(queries[3]).fetchall()
    total_share = sum(float(r[4]) for r in q4)
    assert total_share == pytest.approx(100.0, abs=0.05)
    conn.close()


def test_matplotlib_graceful_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    res = run_pipeline(
        seed=42,
        loans_per_product=60,
        output_dir=tmp_path / "data",
        charts_dir=tmp_path / "charts",
        generate_png=False,
    )
    real_import = builtins.__import__

    def blocked_matplotlib(name: str, *args: object, **kwargs: object) -> object:
        if name == "matplotlib" or name.startswith("matplotlib."):
            raise ImportError("simulated missing matplotlib")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", blocked_matplotlib)
    paths, notice = generate_png_charts(
        tmp_path / "charts",
        res["vintage_curves"],
        res["roll_rates"],
        res["summary"],
    )
    assert paths == []
    assert notice is not None and "matplotlib unavailable" in notice


def test_cli_execution_and_outputs(tmp_path: Path) -> None:
    out_dir = tmp_path / "cli_data"
    charts_dir = tmp_path / "cli_charts"
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "src" / "portfolio_ews.py"),
            "--seed",
            "42",
            "--loans-per-product",
            "120",
            "--output-dir",
            str(out_dir),
            "--charts-dir",
            str(charts_dir),
            "--no-png",
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "PRODUCT SEGMENT SURVEILLANCE" in proc.stdout
    assert "MULTI-COHORT VINTAGE PAR30+ CURVE" in proc.stdout
    assert "ROLL-RATE MATRIX" in proc.stdout
    assert "--no-png specified" in proc.stdout

    expected_files = (
        "loan_tape.csv",
        "vintage_curves.csv",
        "roll_rate_matrix.csv",
        "ews_scored_portfolio.csv",
        "underwriting_policy_summary.csv",
        "portfolio_ews_summary.json",
    )
    for fname in expected_files:
        fpath = out_dir / fname
        assert fpath.exists() and fpath.stat().st_size > 0

    summary = json.loads((out_dir / "portfolio_ews_summary.json").read_text(encoding="utf-8"))
    assert summary["total_loans"] == 480
    assert summary["seed"] == 42
