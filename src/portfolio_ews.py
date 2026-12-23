"""Credit Portfolio & Delinquency Analytics (EWS & Underwriting Engine).

Deterministic synthetic portfolio analytics pipeline covering:
  1. Multi-segment loan tape generation (Retail_2W, Retail_PL, SME_Secured, Wholesale_NBFC)
  2. RBI IRACP day-end DPD & SMA-0/1/2/NPA classification and PAR30/PAR90 surveillance
  3. Multi-cohort vintage curve computation across Months-on-Book (MOB)
  4. Row-normalized 5x5 roll-rate transition matrices (overall & per product)
  5. Early Warning System (EWS) composite scoring and GREEN/AMBER/RED policy routing
  6. Deterministic CSV/JSON exports to data/ plus ASCII & optional matplotlib PNG charts

Author: Devendra Singh Rajawat (GitHub: devendrasinghr284)
Practice: Pinkraj Dev Consultancy Services Pvt. Ltd.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import random
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

AS_OF_DATE = "2026-12-31"
DEFAULT_SEED = 42
DEFAULT_LOANS_PER_PRODUCT = 1000
REPO_ROOT = Path(__file__).resolve().parents[1]

STATES: tuple[str, ...] = ("Current", "SMA-0", "SMA-1", "SMA-2", "NPA")
DPD_BUCKETS: tuple[str, ...] = ("0", "1-30", "31-60", "61-90", "91+")
EWS_TIERS: tuple[str, ...] = ("GREEN", "AMBER", "RED")

COHORT_SPECS: tuple[dict[str, Any], ...] = (
    {"cohort": "2025Q1", "max_mob": 24, "quality_mult": 1.00},
    {"cohort": "2025Q2", "max_mob": 21, "quality_mult": 1.06},
    {"cohort": "2025Q3", "max_mob": 18, "quality_mult": 1.40},
    {"cohort": "2025Q4", "max_mob": 15, "quality_mult": 1.28},
    {"cohort": "2026Q1", "max_mob": 12, "quality_mult": 0.84},
    {"cohort": "2026Q2", "max_mob": 9, "quality_mult": 0.76},
)

VINTAGE_MOBS: tuple[int, ...] = (3, 6, 9, 12, 15, 18, 21, 24)


@dataclass(frozen=True)
class ProductConfig:
    """Configuration defining underwriting & delinquency dynamics for a lending segment."""

    name: str
    code: str
    secured: bool
    serviceability_metric: str
    ticket_min: float
    ticket_max: float
    tenor_choices: tuple[int, ...]
    apr_min: float
    apr_max: float
    bureau_mean: float
    bureau_std: float
    serviceability_mean: float
    serviceability_std: float
    ltv_mean: float
    ltv_std: float
    base_transition: tuple[tuple[float, ...], ...]
    pricing_addon_bps: dict[str, int]


PRODUCT_CONFIGS: dict[str, ProductConfig] = {
    "Retail_2W": ProductConfig(
        name="Retail_2W",
        code="R2W",
        secured=True,
        serviceability_metric="FOIR",
        ticket_min=45_000.0,
        ticket_max=165_000.0,
        tenor_choices=(18, 24, 30, 36),
        apr_min=13.5,
        apr_max=21.5,
        bureau_mean=726.0,
        bureau_std=42.0,
        serviceability_mean=0.41,
        serviceability_std=0.10,
        ltv_mean=0.75,
        ltv_std=0.09,
        base_transition=(
            (0.977, 0.020, 0.002, 0.001, 0.000),  # Current
            (0.510, 0.350, 0.120, 0.018, 0.002),  # SMA-0
            (0.180, 0.210, 0.350, 0.220, 0.040),  # SMA-1
            (0.080, 0.090, 0.150, 0.360, 0.320),  # SMA-2
            (0.040, 0.030, 0.030, 0.050, 0.850),  # NPA
        ),
        pricing_addon_bps={"GREEN": 0, "AMBER": 125, "RED": 350},
    ),
    "Retail_PL": ProductConfig(
        name="Retail_PL",
        code="RPL",
        secured=False,
        serviceability_metric="FOIR",
        ticket_min=100_000.0,
        ticket_max=1_200_000.0,
        tenor_choices=(12, 24, 36, 48, 60),
        apr_min=11.5,
        apr_max=19.5,
        bureau_mean=742.0,
        bureau_std=38.0,
        serviceability_mean=0.43,
        serviceability_std=0.11,
        ltv_mean=0.0,
        ltv_std=0.0,
        base_transition=(
            (0.980, 0.017, 0.002, 0.001, 0.000),  # Current
            (0.490, 0.360, 0.125, 0.022, 0.003),  # SMA-0
            (0.150, 0.190, 0.360, 0.250, 0.050),  # SMA-1
            (0.060, 0.080, 0.140, 0.360, 0.360),  # SMA-2
            (0.035, 0.025, 0.030, 0.050, 0.860),  # NPA
        ),
        pricing_addon_bps={"GREEN": 0, "AMBER": 175, "RED": 450},
    ),
    "SME_Secured": ProductConfig(
        name="SME_Secured",
        code="SME",
        secured=True,
        serviceability_metric="DSCR",
        ticket_min=1_500_000.0,
        ticket_max=25_000_000.0,
        tenor_choices=(36, 48, 60, 84, 120),
        apr_min=9.5,
        apr_max=14.5,
        bureau_mean=738.0,
        bureau_std=36.0,
        serviceability_mean=1.54,
        serviceability_std=0.28,
        ltv_mean=0.58,
        ltv_std=0.10,
        base_transition=(
            (0.985, 0.013, 0.001, 0.001, 0.000),  # Current
            (0.540, 0.340, 0.100, 0.017, 0.003),  # SMA-0
            (0.210, 0.230, 0.340, 0.190, 0.030),  # SMA-1
            (0.090, 0.100, 0.160, 0.370, 0.280),  # SMA-2
            (0.045, 0.030, 0.035, 0.060, 0.830),  # NPA
        ),
        pricing_addon_bps={"GREEN": 0, "AMBER": 100, "RED": 275},
    ),
    "Wholesale_NBFC": ProductConfig(
        name="Wholesale_NBFC",
        code="WNB",
        secured=True,
        serviceability_metric="DSCR",
        ticket_min=10_000_000.0,
        ticket_max=65_000_000.0,
        tenor_choices=(12, 18, 24, 36, 48),
        apr_min=8.8,
        apr_max=13.0,
        bureau_mean=768.0,
        bureau_std=34.0,
        serviceability_mean=1.48,
        serviceability_std=0.24,
        ltv_mean=0.68,
        ltv_std=0.09,
        base_transition=(
            (0.989, 0.009, 0.001, 0.001, 0.000),  # Current
            (0.580, 0.320, 0.085, 0.013, 0.002),  # SMA-0
            (0.240, 0.240, 0.330, 0.165, 0.025),  # SMA-1
            (0.110, 0.110, 0.170, 0.360, 0.250),  # SMA-2
            (0.050, 0.030, 0.040, 0.060, 0.820),  # NPA
        ),
        pricing_addon_bps={"GREEN": 0, "AMBER": 75, "RED": 225},
    ),
}

PRODUCT_ORDER: tuple[str, ...] = ("Retail_2W", "Retail_PL", "SME_Secured", "Wholesale_NBFC")


def clamp(value: float, low: float, high: float) -> float:
    """Clamp numeric value inclusively to [low, high]."""
    return max(low, min(high, value))


def classify_dpd(dpd: int) -> tuple[str, str]:
    """Map day-end DPD to (dpd_bucket, RBI SMA/NPA classification).

    RBI IRACP day-end boundaries:
      0       -> Current
      1..30   -> SMA-0
      31..60  -> SMA-1
      61..90  -> SMA-2
      91+     -> NPA
    """
    if dpd < 0:
        raise ValueError(f"DPD cannot be negative, received {dpd}")
    if dpd == 0:
        return "0", "Current"
    if dpd <= 30:
        return "1-30", "SMA-0"
    if dpd <= 60:
        return "31-60", "SMA-1"
    if dpd <= 90:
        return "61-90", "SMA-2"
    return "91+", "NPA"


def _normalize_probs(weights: list[float]) -> list[float]:
    """Normalize a non-negative probability vector to sum strictly to 1.0."""
    cleaned = [max(0.0, float(w)) for w in weights]
    total = sum(cleaned)
    if total <= 0.0:
        n = len(cleaned)
        return [1.0 / n] * n
    normalized = [w / total for w in cleaned]
    # Absorb floating-point residual into the largest probability mass.
    max_idx = max(range(len(normalized)), key=lambda i: normalized[i])
    residual = 1.0 - sum(normalized)
    normalized[max_idx] = max(0.0, normalized[max_idx] + residual)
    return normalized


def _modulated_transition_row(
    base_row: tuple[float, ...],
    state_idx: int,
    risk_multiplier: float,
) -> list[float]:
    """Shift a Markov transition row toward forward roll when risk_multiplier > 1."""
    adjusted: list[float] = []
    for j, prob in enumerate(base_row):
        if j > state_idx:
            factor = risk_multiplier ** (0.8 + 0.25 * (j - state_idx))
            adjusted.append(prob * factor)
        elif j < state_idx:
            factor = (1.0 / max(risk_multiplier, 0.35)) ** 0.7
            adjusted.append(prob * factor)
        else:
            adjusted.append(prob)
    return _normalize_probs(adjusted)


def _sample_state(rng: random.Random, probs: list[float]) -> int:
    """Sample a discrete state index using an explicit RNG and probability vector."""
    u = rng.random()
    cumulative = 0.0
    for idx, p in enumerate(probs):
        cumulative += p
        if u <= cumulative:
            return idx
    return len(probs) - 1


def _sample_dpd_for_state(rng: random.Random, state_idx: int, prior_dpd: int | None = None) -> int:
    """Sample realistic integer day-end DPD consistent with RBI SMA/NPA buckets."""
    if state_idx == 0:
        return 0
    if state_idx == 1:
        return rng.randint(1, 30)
    if state_idx == 2:
        return rng.randint(31, 60)
    if state_idx == 3:
        return rng.randint(61, 90)
    if prior_dpd is not None and prior_dpd >= 91:
        return min(365, prior_dpd + rng.randint(15, 31))
    return rng.randint(91, 180)


def generate_portfolio_and_vintages(
    seed: int = DEFAULT_SEED,
    loans_per_product: int = DEFAULT_LOANS_PER_PRODUCT,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Generate deterministic synthetic loan tape and multi-cohort vintage curves."""
    if loans_per_product < 12:
        raise ValueError("loans_per_product must be at least 12 to populate all cohorts.")

    rng = random.Random(seed)
    loan_tape: list[dict[str, Any]] = []
    # Aggregate exposure tracking: (product_line, cohort, mob) -> [total_ead, par30_ead, par90_ead, count]
    vintage_accum: dict[tuple[str, str, int], list[float]] = {}

    for product_name in PRODUCT_ORDER:
        cfg = PRODUCT_CONFIGS[product_name]
        # Distribute loans deterministically across the 6 origination cohorts.
        base_per_cohort, remainder = divmod(loans_per_product, len(COHORT_SPECS))
        cohort_counts = [
            base_per_cohort + (1 if idx < remainder else 0) for idx in range(len(COHORT_SPECS))
        ]

        loan_counter = 1
        for cohort_spec, cohort_n in zip(COHORT_SPECS, cohort_counts):
            cohort_name = str(cohort_spec["cohort"])
            max_mob = int(cohort_spec["max_mob"])
            quality_mult = float(cohort_spec["quality_mult"])

            for _ in range(cohort_n):
                loan_id = f"LN-{cfg.code}-{loan_counter:05d}"
                loan_counter += 1

                sanctioned = round(rng.uniform(cfg.ticket_min, cfg.ticket_max), 2)
                tenor = rng.choice(cfg.tenor_choices)
                # Ensure reporting MOB stays feasible relative to tenor for term amortization.
                effective_tenor = max(tenor, max_mob + 3)
                remaining_ratio = max(0.12, 1.0 - (max_mob / (effective_tenor * 1.15)))
                outstanding = round(sanctioned * clamp(remaining_ratio + rng.uniform(-0.04, 0.04), 0.10, 0.98), 2)

                # Origination borrower profile with cohort quality tilt.
                cohort_bureau_shift = -18.0 * (quality_mult - 1.0)
                bureau_orig = int(clamp(rng.gauss(cfg.bureau_mean + cohort_bureau_shift, cfg.bureau_std), 540, 890))
                if cfg.serviceability_metric == "FOIR":
                    serviceability = round(
                        clamp(rng.gauss(cfg.serviceability_mean + 0.04 * (quality_mult - 1.0), cfg.serviceability_std), 0.15, 0.82),
                        4,
                    )
                    service_stress = max(0.0, (serviceability - 0.45) / 0.30)
                else:
                    serviceability = round(
                        clamp(rng.gauss(cfg.serviceability_mean - 0.12 * (quality_mult - 1.0), cfg.serviceability_std), 0.80, 2.80),
                        4,
                    )
                    service_stress = max(0.0, (1.40 - serviceability) / 0.55)

                if cfg.secured:
                    ltv_ratio = round(
                        clamp(rng.gauss(cfg.ltv_mean + 0.04 * (quality_mult - 1.0), cfg.ltv_std), 0.30, 0.95),
                        4,
                    )
                    ltv_stress = max(0.0, (ltv_ratio - 0.70) / 0.25)
                else:
                    ltv_ratio = 0.0
                    ltv_stress = 0.15

                bureau_stress = max(0.0, (740.0 - bureau_orig) / 140.0)
                # Composite latent propensity drives cohort/loan Markov transition speed.
                risk_multiplier = clamp(
                    quality_mult * (0.72 + 0.75 * bureau_stress + 0.55 * service_stress + 0.30 * ltv_stress),
                    0.50,
                    2.90,
                )

                state_idx = 0
                prior_state_idx = 0
                prior_dpd = 0
                current_dpd = 0

                for m in range(1, max_mob + 1):
                    # Early-MOB seasoning bump captures first-12-month infant delinquency hump.
                    seasoning = 1.15 if m <= 9 else (1.02 if m <= 15 else 0.92)
                    row_probs = _modulated_transition_row(
                        cfg.base_transition[state_idx],
                        state_idx,
                        risk_multiplier * seasoning,
                    )
                    next_state_idx = _sample_state(rng, row_probs)

                    if m == max_mob - 1:
                        prior_state_idx = next_state_idx
                        prior_dpd = _sample_dpd_for_state(rng, prior_state_idx)
                    elif m == max_mob:
                        current_dpd = _sample_dpd_for_state(rng, next_state_idx, prior_dpd=prior_dpd)

                    state_idx = next_state_idx

                    if m in VINTAGE_MOBS:
                        # Exposure at MOB m approximates linear + annuity amortization curve.
                        mob_ead = sanctioned * clamp(1.0 - (m / (effective_tenor * 1.15)), 0.10, 0.98)
                        key = (product_name, cohort_name, m)
                        if key not in vintage_accum:
                            vintage_accum[key] = [0.0, 0.0, 0.0, 0.0]
                        vintage_accum[key][0] += mob_ead
                        if state_idx >= 2:  # SMA-1, SMA-2, NPA => 31+ DPD (PAR30)
                            vintage_accum[key][1] += mob_ead
                        if state_idx >= 4:  # NPA => 91+ DPD (PAR90)
                            vintage_accum[key][2] += mob_ead
                        vintage_accum[key][3] += 1.0

                # Correlated EWS behavioral signals observed at reporting date.
                delinquency_severity = max(state_idx, prior_state_idx)
                bureau_change_6m = int(
                    clamp(
                        rng.gauss(6.0 - 16.0 * delinquency_severity - 8.0 * (quality_mult - 1.0), 12.0),
                        -95,
                        45,
                    )
                )
                bureau_current = int(clamp(bureau_orig + bureau_change_6m, 350, 900))
                utilization_pct = round(
                    clamp(
                        rng.gauss(46.0 + 11.0 * delinquency_severity + 12.0 * service_stress, 14.0),
                        8.0,
                        100.0,
                    ),
                    2,
                )
                bounce_lambda = 0.08 + 0.55 * delinquency_severity + 0.20 * max(0.0, risk_multiplier - 1.0)
                bounces = min(6, sum(1 for _ in range(6) if rng.random() < clamp(bounce_lambda / 3.0, 0.01, 0.75)))
                if current_dpd >= 31 and bounces == 0:
                    bounces = 1

                apr = round(
                    clamp(rng.uniform(cfg.apr_min, cfg.apr_max) + 0.8 * bureau_stress, cfg.apr_min, cfg.apr_max + 2.5),
                    2,
                )
                prior_bucket, prior_sma = classify_dpd(prior_dpd)
                curr_bucket, curr_sma = classify_dpd(current_dpd)

                loan_tape.append(
                    {
                        "as_of_date": AS_OF_DATE,
                        "loan_id": loan_id,
                        "product_line": product_name,
                        "origination_cohort": cohort_name,
                        "mob": max_mob,
                        "tenor_months": effective_tenor,
                        "sanctioned_amount": sanctioned,
                        "outstanding_principal": outstanding,
                        "interest_rate_apr": apr,
                        "bureau_score": bureau_current,
                        "bureau_score_change_6m": bureau_change_6m,
                        "serviceability_metric": cfg.serviceability_metric,
                        "foir_or_dscr": serviceability,
                        "ltv_ratio": ltv_ratio,
                        "utilization_pct": utilization_pct,
                        "bounce_count_3m": bounces,
                        "prior_dpd": prior_dpd,
                        "prior_dpd_bucket": prior_bucket,
                        "prior_sma_npa_class": prior_sma,
                        "current_dpd": current_dpd,
                        "current_dpd_bucket": curr_bucket,
                        "sma_npa_class": curr_sma,
                    }
                )

    vintage_curves: list[dict[str, Any]] = []
    for (product_name, cohort_name, mob) in sorted(vintage_accum.keys()):
        total_ead, par30_ead, par90_ead, loan_cnt = vintage_accum[(product_name, cohort_name, mob)]
        vintage_curves.append(
            {
                "product_line": product_name,
                "origination_cohort": cohort_name,
                "mob": mob,
                "loan_count": int(loan_cnt),
                "total_exposure_inr": round(total_ead, 2),
                "par30_exposure_inr": round(par30_ead, 2),
                "par90_exposure_inr": round(par90_ead, 2),
                "par30_pct": round(100.0 * par30_ead / total_ead, 4) if total_ead > 0 else 0.0,
                "par90_pct": round(100.0 * par90_ead / total_ead, 4) if total_ead > 0 else 0.0,
            }
        )

    return loan_tape, vintage_curves


def compute_roll_rate_matrices(loan_tape: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compute row-normalized 5x5 roll-rate transition matrices for ALL_PORTFOLIO and each product."""
    scopes = ("ALL_PORTFOLIO",) + PRODUCT_ORDER
    rows: list[dict[str, Any]] = []

    for scope in scopes:
        subset = loan_tape if scope == "ALL_PORTFOLIO" else [r for r in loan_tape if r["product_line"] == scope]
        counts: dict[str, dict[str, int]] = {s: {t: 0 for t in STATES} for s in STATES}
        prior_exp: dict[str, float] = {s: 0.0 for s in STATES}

        for rec in subset:
            src = str(rec["prior_sma_npa_class"])
            dst = str(rec["sma_npa_class"])
            counts[src][dst] += 1
            prior_exp[src] += float(rec["outstanding_principal"])

        fallback_cfg = PRODUCT_CONFIGS.get(scope, PRODUCT_CONFIGS["Retail_PL"])
        for idx, from_state in enumerate(STATES):
            row_counts = [counts[from_state][to_state] for to_state in STATES]
            support = sum(row_counts)
            is_fallback = support == 0

            if not is_fallback:
                probs = _normalize_probs([float(c) for c in row_counts])
            else:
                probs = _normalize_probs(list(fallback_cfg.base_transition[idx]))

            cure_rate = sum(probs[:idx]) if idx > 0 else 0.0
            roll_forward = sum(probs[idx + 1 :]) if idx < len(STATES) - 1 else 0.0

            rows.append(
                {
                    "scope": scope,
                    "from_state": from_state,
                    "prior_count": support,
                    "prior_exposure_inr": round(prior_exp[from_state], 2),
                    "to_Current": round(probs[0], 8),
                    "to_SMA-0": round(probs[1], 8),
                    "to_SMA-1": round(probs[2], 8),
                    "to_SMA-2": round(probs[3], 8),
                    "to_NPA": round(probs[4], 8),
                    "row_sum": round(sum(probs), 8),
                    "cure_rate": round(cure_rate, 6),
                    "roll_forward_rate": round(roll_forward, 6),
                    "is_fallback_prior": str(is_fallback),
                }
            )

    return rows


def score_ews_and_policy(loan_tape: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compute composite EWS risk score (0-100), GREEN/AMBER/RED tier, pricing add-on, and routing."""
    scored_rows: list[dict[str, Any]] = []

    for rec in loan_tape:
        product_name = str(rec["product_line"])
        cfg = PRODUCT_CONFIGS[product_name]
        dpd = int(rec["current_dpd"])
        prior_dpd = int(rec["prior_dpd"])
        bounces = int(rec["bounce_count_3m"])
        bureau = int(rec["bureau_score"])
        bureau_chg = int(rec["bureau_score_change_6m"])
        service_val = float(rec["foir_or_dscr"])
        ltv = float(rec["ltv_ratio"])
        util = float(rec["utilization_pct"])
        sma_class = str(rec["sma_npa_class"])

        # 1. Delinquency & bounce momentum component [0, 100]
        dpd_worsen = max(0, dpd - prior_dpd)
        delinq_score = clamp(
            min(65.0, dpd * 0.72) + min(25.0, bounces * 9.0) + min(10.0, dpd_worsen * 0.35),
            0.0,
            100.0,
        )

        # 2. Bureau level & 6-month negative drift component [0, 100]
        bureau_level_risk = clamp((760.0 - bureau) / 2.2, 0.0, 70.0)
        bureau_drift_risk = clamp((-bureau_chg) * 0.65, 0.0, 30.0)
        bureau_score_comp = clamp(bureau_level_risk + bureau_drift_risk, 0.0, 100.0)

        # 3. Serviceability stress (FOIR high or DSCR low) [0, 100]
        if cfg.serviceability_metric == "FOIR":
            service_score = clamp((service_val - 0.32) / 0.42 * 100.0, 0.0, 100.0)
        else:
            service_score = clamp((1.65 - service_val) / 0.75 * 100.0, 0.0, 100.0)

        # 4. Utilization spike component [0, 100]
        util_score = clamp((util - 35.0) / 60.0 * 100.0, 0.0, 100.0)

        # 5. Collateral / LTV erosion component [0, 100]
        if cfg.secured:
            ltv_score = clamp((ltv - 0.50) / 0.40 * 100.0, 0.0, 100.0)
            weights = (0.32, 0.22, 0.20, 0.11, 0.15)
        else:
            ltv_score = 0.0
            weights = (0.38, 0.28, 0.22, 0.12, 0.00)

        composite = (
            weights[0] * delinq_score
            + weights[1] * bureau_score_comp
            + weights[2] * service_score
            + weights[3] * util_score
            + weights[4] * ltv_score
        )
        ews_score = round(clamp(composite, 0.0, 100.0), 2)

        # Policy tier assignment with RBI day-end hard guardrails.
        if dpd >= 31 or ews_score >= 65.0:
            tier = "RED"
        elif dpd >= 1 or ews_score >= 35.0:
            tier = "AMBER"
        else:
            tier = "GREEN"

        pricing_bps = cfg.pricing_addon_bps[tier]

        if tier == "GREEN":
            uw_decision = "AUTO_APPROVE_BAU"
            collections_queue = "DIGITAL_PRE_DUE_NUDGE"
            ifrs9_stage = "Stage 1"
        elif tier == "AMBER":
            uw_decision = "MANUAL_UNDERWRITE_CAP_LTV" if cfg.secured else "MANUAL_UNDERWRITE_TICKET_CAP"
            collections_queue = "SOFT_CALL_PROACTIVE_RESTRUCTURE_CHECK"
            ifrs9_stage = "Stage 1 Watchlist"
        else:
            uw_decision = "DECLINE_NEW_FREEZE_LIMIT"
            if sma_class == "NPA":
                collections_queue = "RECOVERY_WORKOUT_IFRS9_STAGE3"
                ifrs9_stage = "Stage 3"
            elif sma_class == "SMA-2":
                collections_queue = "LEGAL_DEMAND_COLLATERAL_REVIEW"
                ifrs9_stage = "Stage 2 High-Risk"
            elif sma_class == "SMA-1":
                collections_queue = "FIELD_COLLECTION_CURE_DESK"
                ifrs9_stage = "Stage 2"
            else:
                collections_queue = "INTENSIVE_EWS_RETENTION_CALL"
                ifrs9_stage = "Stage 2 Candidate"

        enriched = dict(rec)
        enriched.update(
            {
                "delinquency_component": round(delinq_score, 2),
                "bureau_component": round(bureau_score_comp, 2),
                "serviceability_component": round(service_score, 2),
                "utilization_component": round(util_score, 2),
                "ltv_component": round(ltv_score, 2),
                "ews_composite_score": ews_score,
                "ews_tier": tier,
                "underwriting_decision": uw_decision,
                "pricing_addon_bps": pricing_bps,
                "collections_queue": collections_queue,
                "ifrs9_stage_mapping": ifrs9_stage,
            }
        )
        scored_rows.append(enriched)

    # Build aggregated Underwriting Policy Summary by (product_line, ews_tier).
    policy_summary: list[dict[str, Any]] = []
    for product_name in PRODUCT_ORDER:
        prod_rows = [r for r in scored_rows if r["product_line"] == product_name]
        prod_count = len(prod_rows)
        prod_exp = sum(float(r["outstanding_principal"]) for r in prod_rows)
        cfg = PRODUCT_CONFIGS[product_name]

        for tier in EWS_TIERS:
            tier_rows = [r for r in prod_rows if r["ews_tier"] == tier]
            cnt = len(tier_rows)
            exp = sum(float(r["outstanding_principal"]) for r in tier_rows)
            par30_exp = sum(float(r["outstanding_principal"]) for r in tier_rows if int(r["current_dpd"]) >= 31)
            par90_exp = sum(float(r["outstanding_principal"]) for r in tier_rows if int(r["current_dpd"]) >= 91)
            avg_ews = sum(float(r["ews_composite_score"]) for r in tier_rows) / cnt if cnt > 0 else 0.0

            if tier == "GREEN":
                uw_action = "AUTO_APPROVE_BAU"
            elif tier == "AMBER":
                uw_action = "MANUAL_UNDERWRITE_CAP_LTV" if cfg.secured else "MANUAL_UNDERWRITE_TICKET_CAP"
            else:
                uw_action = "DECLINE_NEW_FREEZE_LIMIT"

            policy_summary.append(
                {
                    "product_line": product_name,
                    "ews_tier": tier,
                    "loan_count": cnt,
                    "loan_share_pct": round(100.0 * cnt / prod_count, 2) if prod_count > 0 else 0.0,
                    "outstanding_principal_inr": round(exp, 2),
                    "exposure_share_pct": round(100.0 * exp / prod_exp, 2) if prod_exp > 0 else 0.0,
                    "avg_ews_score": round(avg_ews, 2),
                    "par30_pct": round(100.0 * par30_exp / exp, 4) if exp > 0 else 0.0,
                    "par90_pct": round(100.0 * par90_exp / exp, 4) if exp > 0 else 0.0,
                    "pricing_addon_bps": cfg.pricing_addon_bps[tier],
                    "underwriting_decision": uw_action,
                }
            )

    return scored_rows, policy_summary


def build_executive_summary(
    scored_rows: list[dict[str, Any]],
    roll_rates: list[dict[str, Any]],
    vintage_curves: list[dict[str, Any]],
    seed: int,
) -> dict[str, Any]:
    """Assemble structured executive portfolio metrics for JSON export and CLI reporting."""
    total_loans = len(scored_rows)
    total_exp = sum(float(r["outstanding_principal"]) for r in scored_rows)
    par30_exp = sum(float(r["outstanding_principal"]) for r in scored_rows if int(r["current_dpd"]) >= 31)
    par90_exp = sum(float(r["outstanding_principal"]) for r in scored_rows if int(r["current_dpd"]) >= 91)
    sma0_exp = sum(float(r["outstanding_principal"]) for r in scored_rows if 1 <= int(r["current_dpd"]) <= 30)

    by_product: list[dict[str, Any]] = []
    for product_name in PRODUCT_ORDER:
        rows = [r for r in scored_rows if r["product_line"] == product_name]
        exp = sum(float(r["outstanding_principal"]) for r in rows)
        p30 = sum(float(r["outstanding_principal"]) for r in rows if int(r["current_dpd"]) >= 31)
        p90 = sum(float(r["outstanding_principal"]) for r in rows if int(r["current_dpd"]) >= 91)
        s0 = sum(float(r["outstanding_principal"]) for r in rows if 1 <= int(r["current_dpd"]) <= 30)
        avg_ews = sum(float(r["ews_composite_score"]) for r in rows) / len(rows) if rows else 0.0
        tier_counts = {t: sum(1 for r in rows if r["ews_tier"] == t) for t in EWS_TIERS}

        by_product.append(
            {
                "product_line": product_name,
                "loan_count": len(rows),
                "outstanding_principal_inr": round(exp, 2),
                "exposure_cr": round(exp / 1e7, 2),
                "sma0_pct": round(100.0 * s0 / exp, 2) if exp > 0 else 0.0,
                "par30_pct": round(100.0 * p30 / exp, 2) if exp > 0 else 0.0,
                "par90_pct": round(100.0 * p90 / exp, 2) if exp > 0 else 0.0,
                "avg_ews_score": round(avg_ews, 2),
                "green_pct": round(100.0 * tier_counts["GREEN"] / len(rows), 1) if rows else 0.0,
                "amber_pct": round(100.0 * tier_counts["AMBER"] / len(rows), 1) if rows else 0.0,
                "red_pct": round(100.0 * tier_counts["RED"] / len(rows), 1) if rows else 0.0,
            }
        )

    overall_roll = [r for r in roll_rates if r["scope"] == "ALL_PORTFOLIO"]
    tier_summary = {
        t: {
            "loan_count": sum(1 for r in scored_rows if r["ews_tier"] == t),
            "exposure_inr": round(sum(float(r["outstanding_principal"]) for r in scored_rows if r["ews_tier"] == t), 2),
        }
        for t in EWS_TIERS
    }

    return {
        "as_of_date": AS_OF_DATE,
        "seed": seed,
        "total_loans": total_loans,
        "total_outstanding_inr": round(total_exp, 2),
        "total_exposure_cr": round(total_exp / 1e7, 2),
        "portfolio_sma0_pct": round(100.0 * sma0_exp / total_exp, 2) if total_exp > 0 else 0.0,
        "portfolio_par30_pct": round(100.0 * par30_exp / total_exp, 2) if total_exp > 0 else 0.0,
        "portfolio_par90_pct": round(100.0 * par90_exp / total_exp, 2) if total_exp > 0 else 0.0,
        "by_product": by_product,
        "ews_tier_totals": tier_summary,
        "overall_roll_rate_matrix": overall_roll,
        "vintage_points_count": len(vintage_curves),
    }


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    """Write list of dicts deterministically to UTF-8 CSV."""
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def render_ascii_dashboard(
    summary: dict[str, Any],
    vintage_curves: list[dict[str, Any]],
    roll_rates: list[dict[str, Any]],
) -> str:
    """Build pure-ASCII summary tables and charts safe on Windows cp1252 and Linux UTF-8."""
    lines: list[str] = []
    sep = "=" * 92
    lines.append(sep)
    lines.append(
        f"CREDIT PORTFOLIO & DELINQUENCY ANALYTICS (EWS & UNDERWRITING) | As-Of: {summary['as_of_date']} | Seed: {summary['seed']}"
    )
    lines.append(sep)
    lines.append(
        f"Portfolio: {summary['total_loans']:,} loans | Exposure: INR {summary['total_exposure_cr']:,.2f} Cr | "
        f"SMA-0: {summary['portfolio_sma0_pct']:.2f}% | PAR30: {summary['portfolio_par30_pct']:.2f}% | "
        f"PAR90: {summary['portfolio_par90_pct']:.2f}%"
    )
    lines.append("")

    # 1. Product KPI Table
    lines.append("1. PRODUCT SEGMENT SURVEILLANCE & EWS POLICY MIX")
    lines.append("-" * 92)
    lines.append(
        f"{'Product':<16} {'Loans':>6} {'Exp(Cr)':>10} {'SMA0%':>7} {'PAR30%':>8} {'PAR90%':>8} {'AvgEWS':>7} {'GRN%':>6} {'AMB%':>6} {'RED%':>6}"
    )
    lines.append("-" * 92)
    for row in summary["by_product"]:
        lines.append(
            f"{row['product_line']:<16} {row['loan_count']:>6d} {row['exposure_cr']:>10.2f} "
            f"{row['sma0_pct']:>6.2f}% {row['par30_pct']:>7.2f}% {row['par90_pct']:>7.2f}% "
            f"{row['avg_ews_score']:>7.2f} {row['green_pct']:>5.1f}% {row['amber_pct']:>5.1f}% {row['red_pct']:>5.1f}%"
        )
    lines.append("")

    # 2. ASCII EWS Tier Distribution Bars
    lines.append("2. EWS POLICY TIER DISTRIBUTION (G=GREEN | A=AMBER | R=RED, bar width = 40)")
    lines.append("-" * 92)
    bar_width = 40
    for row in summary["by_product"]:
        g_len = round(bar_width * row["green_pct"] / 100.0)
        a_len = round(bar_width * row["amber_pct"] / 100.0)
        r_len = max(0, bar_width - g_len - a_len)
        bar = ("G" * g_len) + ("A" * a_len) + ("R" * r_len)
        bar = bar[:bar_width].ljust(bar_width, ".")
        lines.append(
            f"{row['product_line']:<16} [{bar}]  G:{row['green_pct']:5.1f}%  A:{row['amber_pct']:5.1f}%  R:{row['red_pct']:5.1f}%"
        )
    lines.append("")

    # 3. ASCII Vintage Curve Trajectory (PAR30+ % across MOB by Cohort, Portfolio Weighted)
    lines.append("3. MULTI-COHORT VINTAGE PAR30+ CURVE (Portfolio Exposure-Weighted by MOB)")
    lines.append("-" * 92)
    cohort_mob_agg: dict[tuple[str, int], list[float]] = {}
    for vc in vintage_curves:
        key = (str(vc["origination_cohort"]), int(vc["mob"]))
        if key not in cohort_mob_agg:
            cohort_mob_agg[key] = [0.0, 0.0]
        cohort_mob_agg[key][0] += float(vc["total_exposure_inr"])
        cohort_mob_agg[key][1] += float(vc["par30_exposure_inr"])

    cohort_names = [str(c["cohort"]) for c in COHORT_SPECS]
    max_par30 = 0.0
    cohort_rates: dict[tuple[str, int], float] = {}
    for key, (tot_e, p30_e) in cohort_mob_agg.items():
        rate = 100.0 * p30_e / tot_e if tot_e > 0 else 0.0
        cohort_rates[key] = rate
        max_par30 = max(max_par30, rate)
    scale_max = max(max_par30, 5.0)

    for cohort in cohort_names:
        pts = [(m, cohort_rates[(cohort, m)]) for m in VINTAGE_MOBS if (cohort, m) in cohort_rates]
        if not pts:
            continue
        latest_mob, latest_rate = pts[-1]
        bar_len = max(1, round(30 * latest_rate / scale_max))
        spark = " ".join(f"M{m:02d}:{r:4.2f}%" for m, r in pts if m in (3, 6, 9, 12, 18, 24))
        lines.append(f"{cohort:<7} (M{latest_mob:02d} {latest_rate:5.2f}%) | {'#' * bar_len:<30} | {spark}")
    lines.append("")

    # 4. Overall Roll-Rate Transition Matrix
    lines.append("4. OVERALL 1-MONTH ROW-NORMALIZED ROLL-RATE MATRIX (T-1 -> T)")
    lines.append("-" * 92)
    lines.append(
        f"{'From \\ To':<11} {'Support':>8} {'Current':>9} {'SMA-0':>9} {'SMA-1':>9} {'SMA-2':>9} {'NPA':>9} {'RollFwd':>9}"
    )
    lines.append("-" * 92)
    for rr in [r for r in roll_rates if r["scope"] == "ALL_PORTFOLIO"]:
        lines.append(
            f"{rr['from_state']:<11} {rr['prior_count']:>8d} "
            f"{100.0 * rr['to_Current']:>8.2f}% {100.0 * rr['to_SMA-0']:>8.2f}% "
            f"{100.0 * rr['to_SMA-1']:>8.2f}% {100.0 * rr['to_SMA-2']:>8.2f}% "
            f"{100.0 * rr['to_NPA']:>8.2f}% {100.0 * rr['roll_forward_rate']:>8.2f}%"
        )
    lines.append(sep)
    return "\n".join(lines)


def generate_png_charts(
    charts_dir: Path,
    vintage_curves: list[dict[str, Any]],
    roll_rates: list[dict[str, Any]],
    summary: dict[str, Any],
) -> tuple[list[Path], str | None]:
    """Generate PNG vintage and EWS/roll-rate charts via matplotlib, with graceful fallback."""
    mpl_config = REPO_ROOT / ".mplconfig"
    if "MPLCONFIGDIR" not in os.environ:
        mpl_config.mkdir(parents=True, exist_ok=True)
        os.environ["MPLCONFIGDIR"] = str(mpl_config)
    os.environ.setdefault("MPLBACKEND", "Agg")

    try:
        import matplotlib

        matplotlib.use("Agg", force=True)
        import matplotlib.pyplot as plt
    except Exception as exc:  # pragma: no cover - exercised in no-matplotlib environments
        return [], f"matplotlib unavailable ({exc}); falling back to ASCII summary only."

    charts_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []

    # Chart 1: 2x2 Multi-Cohort Vintage PAR30+ Curves by Product
    fig, axes = plt.subplots(2, 2, figsize=(12, 8), dpi=150, sharex=True)
    cohort_colors = {
        "2025Q1": "#1f4e78",
        "2025Q2": "#2b7bba",
        "2025Q3": "#d95f02",
        "2025Q4": "#e6ab02",
        "2026Q1": "#1b9e77",
        "2026Q2": "#66a61e",
    }
    for ax, product_name in zip(axes.flat, PRODUCT_ORDER):
        prod_vc = [v for v in vintage_curves if v["product_line"] == product_name]
        for cohort_spec in COHORT_SPECS:
            cohort = str(cohort_spec["cohort"])
            pts = sorted((v for v in prod_vc if v["origination_cohort"] == cohort), key=lambda x: int(x["mob"]))
            if not pts:
                continue
            mobs = [int(p["mob"]) for p in pts]
            par30 = [float(p["par30_pct"]) for p in pts]
            lw = 2.2 if cohort in ("2025Q3", "2026Q1") else 1.5
            ax.plot(mobs, par30, marker="o", markersize=4, linewidth=lw, label=cohort, color=cohort_colors.get(cohort))
        ax.set_title(f"{product_name} — Vintage PAR30+ (%)", fontsize=10, fontweight="bold")
        ax.set_ylabel("PAR30+ Exposure (%)")
        ax.grid(True, linestyle="--", alpha=0.35)
        ax.legend(fontsize=7, ncol=2, frameon=False)
    axes[1, 0].set_xlabel("Months on Book (MOB)")
    axes[1, 1].set_xlabel("Months on Book (MOB)")
    fig.suptitle(
        f"Multi-Cohort Delinquency Vintage Curves (PAR30+) | As-Of {summary['as_of_date']}",
        fontsize=12,
        fontweight="bold",
    )
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    vintage_png = charts_dir / "vintage_par30_curves.png"
    fig.savefig(vintage_png)
    plt.close(fig)
    generated.append(vintage_png)

    # Chart 2: EWS Tier Distribution + Overall Roll-Rate Heatmap
    fig2, (ax_bar, ax_hm) = plt.subplots(1, 2, figsize=(13, 5.2), dpi=150)

    products = [r["product_line"] for r in summary["by_product"]]
    green_vals = [r["green_pct"] for r in summary["by_product"]]
    amber_vals = [r["amber_pct"] for r in summary["by_product"]]
    red_vals = [r["red_pct"] for r in summary["by_product"]]

    x_pos = list(range(len(products)))
    ax_bar.bar(x_pos, green_vals, color="#2e8b57", label="GREEN")
    ax_bar.bar(x_pos, amber_vals, bottom=green_vals, color="#e69f00", label="AMBER")
    bottom_red = [g + a for g, a in zip(green_vals, amber_vals)]
    ax_bar.bar(x_pos, red_vals, bottom=bottom_red, color="#c0392b", label="RED")
    ax_bar.set_xticks(x_pos)
    ax_bar.set_xticklabels(products, rotation=15, ha="right", fontsize=9)
    ax_bar.set_ylim(0, 115)
    ax_bar.set_ylabel("Share of Accounts (%)")
    ax_bar.set_title("EWS Policy Tier Mix by Product", fontsize=10, fontweight="bold")
    ax_bar.legend(loc="upper center", ncol=3, fontsize=8, frameon=False)
    ax_bar.grid(axis="y", linestyle="--", alpha=0.3)

    overall_rows = [r for r in roll_rates if r["scope"] == "ALL_PORTFOLIO"]
    mat = [
        [100.0 * float(r[f"to_{st}"]) for st in STATES]
        for r in overall_rows
    ]
    im = ax_hm.imshow(mat, cmap="YlOrRd", vmin=0.0, vmax=100.0)
    ax_hm.set_xticks(range(len(STATES)))
    ax_hm.set_xticklabels(STATES, fontsize=8, rotation=15, ha="right")
    ax_hm.set_yticks(range(len(STATES)))
    ax_hm.set_yticklabels(STATES, fontsize=8)
    ax_hm.set_xlabel("Current State (T)")
    ax_hm.set_ylabel("Prior State (T-1)")
    ax_hm.set_title("Portfolio 1M Roll-Rate Matrix (%)", fontsize=10, fontweight="bold")
    for i in range(len(STATES)):
        for j in range(len(STATES)):
            val = mat[i][j]
            txt_color = "white" if val >= 52.0 else "black"
            ax_hm.text(j, i, f"{val:.1f}%", ha="center", va="center", color=txt_color, fontsize=8)
    fig2.colorbar(im, ax=ax_hm, fraction=0.046, pad=0.04, label="Transition (%)")

    fig2.suptitle(
        f"EWS Underwriting Tiers & Roll-Rate Transition Matrix | Seed {summary['seed']}",
        fontsize=12,
        fontweight="bold",
    )
    fig2.tight_layout(rect=(0, 0, 1, 0.94))
    ews_png = charts_dir / "ews_tier_and_roll_rate.png"
    fig2.savefig(ews_png)
    plt.close(fig2)
    generated.append(ews_png)

    return generated, None


def run_pipeline(
    seed: int = DEFAULT_SEED,
    loans_per_product: int = DEFAULT_LOANS_PER_PRODUCT,
    output_dir: Path = REPO_ROOT / "data",
    charts_dir: Path = REPO_ROOT / "docs" / "assets",
    generate_png: bool = True,
) -> dict[str, Any]:
    """Execute end-to-end synthetic portfolio analytics, exports, and visualizations."""
    loan_tape, vintage_curves = generate_portfolio_and_vintages(seed=seed, loans_per_product=loans_per_product)
    roll_rates = compute_roll_rate_matrices(loan_tape)
    scored_rows, policy_summary = score_ews_and_policy(loan_tape)
    summary = build_executive_summary(scored_rows, roll_rates, vintage_curves, seed=seed)

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "loan_tape.csv", loan_tape)
    _write_csv(output_dir / "vintage_curves.csv", vintage_curves)
    _write_csv(output_dir / "roll_rate_matrix.csv", roll_rates)
    _write_csv(output_dir / "ews_scored_portfolio.csv", scored_rows)
    _write_csv(output_dir / "underwriting_policy_summary.csv", policy_summary)

    chart_paths: list[Path] = []
    chart_notice: str | None = None
    if generate_png:
        chart_paths, chart_notice = generate_png_charts(charts_dir, vintage_curves, roll_rates, summary)
    else:
        chart_notice = "--no-png specified; skipped PNG generation (ASCII summary generated)."

    summary["generated_charts"] = [str(p.relative_to(REPO_ROOT)).replace("\\", "/") if p.is_relative_to(REPO_ROOT) else str(p) for p in chart_paths]
    summary["chart_notice"] = chart_notice

    summary_path = output_dir / "portfolio_ews_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    ascii_report = render_ascii_dashboard(summary, vintage_curves, roll_rates)
    return {
        "summary": summary,
        "loan_tape": loan_tape,
        "vintage_curves": vintage_curves,
        "roll_rates": roll_rates,
        "scored_rows": scored_rows,
        "policy_summary": policy_summary,
        "ascii_report": ascii_report,
        "chart_paths": chart_paths,
        "chart_notice": chart_notice,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the portfolio EWS engine."""
    parser = argparse.ArgumentParser(
        description="Credit Portfolio & Delinquency Analytics (EWS & Underwriting Engine)"
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="Deterministic PRNG seed (default: 42)")
    parser.add_argument(
        "--loans-per-product",
        type=int,
        default=DEFAULT_LOANS_PER_PRODUCT,
        help="Number of synthetic loans generated per segment (default: 1000)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "data",
        help="Destination directory for CSV/JSON artifacts (default: data/)",
    )
    parser.add_argument(
        "--charts-dir",
        type=Path,
        default=REPO_ROOT / "docs" / "assets",
        help="Destination directory for PNG charts when matplotlib is available (default: docs/assets/)",
    )
    parser.add_argument(
        "--no-png",
        action="store_true",
        help="Skip PNG generation and emit ASCII summary only",
    )
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress terminal ASCII dashboard output",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    result = run_pipeline(
        seed=args.seed,
        loans_per_product=args.loans_per_product,
        output_dir=args.output_dir,
        charts_dir=args.charts_dir,
        generate_png=not args.no_png,
    )
    if not args.quiet:
        print(result["ascii_report"])
        if result["chart_paths"]:
            print(f"[INFO] Exported PNG charts: {', '.join(str(p) for p in result['chart_paths'])}")
        elif result["chart_notice"]:
            print(f"[INFO] {result['chart_notice']}")
        print(f"[INFO] Exported portfolio datasets and policy summary to: {args.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
