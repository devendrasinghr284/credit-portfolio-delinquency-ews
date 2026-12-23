-- =============================================================================
-- Credit Portfolio & Delinquency Analytics — ANSI SQL DPD, SMA/NPA & Vintage Mart
-- Author: Devendra Singh Rajawat (github.com/devendrasinghr284)
-- Practice: Pinkraj Dev Consultancy Services Pvt. Ltd.
--
-- Expected Source Table: loan_tape
-- Required Columns:
--   as_of_date, loan_id, product_line, origination_cohort, mob,
--   sanctioned_amount, outstanding_principal, prior_dpd, current_dpd
-- Optional EWS Columns (for Query 4):
--   ews_tier, ews_composite_score, pricing_addon_bps
--
-- Notes:
--   - Pure ANSI SQL CTE queries (compatible with SQLite, PostgreSQL, DuckDB, Snowflake).
--   - Day-end RBI IRACP classification:
--       Current : DPD = 0
--       SMA-0   : 1  <= DPD <= 30
--       SMA-1   : 31 <= DPD <= 60
--       SMA-2   : 61 <= DPD <= 90
--       NPA     : DPD > 90 (91+)
--   - PAR30 = Exposure with DPD >= 31 / Total Exposure
--   - PAR90 = Exposure with DPD >= 91 / Total Exposure
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Query 1: Portfolio-Level RBI SMA/NPA Distribution, PAR30, and PAR90 by Product
-- -----------------------------------------------------------------------------
WITH classified_loans AS (
    SELECT
        as_of_date,
        loan_id,
        product_line,
        origination_cohort,
        mob,
        sanctioned_amount,
        outstanding_principal,
        prior_dpd,
        current_dpd,
        CASE
            WHEN current_dpd = 0 THEN '0'
            WHEN current_dpd BETWEEN 1 AND 30 THEN '1-30'
            WHEN current_dpd BETWEEN 31 AND 60 THEN '31-60'
            WHEN current_dpd BETWEEN 61 AND 90 THEN '61-90'
            ELSE '91+'
        END AS dpd_bucket,
        CASE
            WHEN current_dpd = 0 THEN 'Current'
            WHEN current_dpd BETWEEN 1 AND 30 THEN 'SMA-0'
            WHEN current_dpd BETWEEN 31 AND 60 THEN 'SMA-1'
            WHEN current_dpd BETWEEN 61 AND 90 THEN 'SMA-2'
            ELSE 'NPA'
        END AS sma_npa_class,
        CASE
            WHEN prior_dpd = 0 THEN 'Current'
            WHEN prior_dpd BETWEEN 1 AND 30 THEN 'SMA-0'
            WHEN prior_dpd BETWEEN 31 AND 60 THEN 'SMA-1'
            WHEN prior_dpd BETWEEN 61 AND 90 THEN 'SMA-2'
            ELSE 'NPA'
        END AS prior_sma_npa_class,
        CASE WHEN current_dpd >= 31 THEN outstanding_principal ELSE 0.0 END AS par30_exposure,
        CASE WHEN current_dpd >= 91 THEN outstanding_principal ELSE 0.0 END AS par90_exposure
    FROM loan_tape
)
SELECT
    product_line,
    COUNT(*) AS loan_count,
    ROUND(SUM(outstanding_principal), 2) AS total_outstanding_inr,
    ROUND(SUM(CASE WHEN sma_npa_class = 'Current' THEN outstanding_principal ELSE 0.0 END), 2) AS current_exposure_inr,
    ROUND(SUM(CASE WHEN sma_npa_class = 'SMA-0' THEN outstanding_principal ELSE 0.0 END), 2) AS sma0_exposure_inr,
    ROUND(SUM(CASE WHEN sma_npa_class = 'SMA-1' THEN outstanding_principal ELSE 0.0 END), 2) AS sma1_exposure_inr,
    ROUND(SUM(CASE WHEN sma_npa_class = 'SMA-2' THEN outstanding_principal ELSE 0.0 END), 2) AS sma2_exposure_inr,
    ROUND(SUM(CASE WHEN sma_npa_class = 'NPA' THEN outstanding_principal ELSE 0.0 END), 2) AS npa_exposure_inr,
    ROUND(100.0 * SUM(par30_exposure) / NULLIF(SUM(outstanding_principal), 0.0), 4) AS par30_pct,
    ROUND(100.0 * SUM(par90_exposure) / NULLIF(SUM(outstanding_principal), 0.0), 4) AS par90_pct
FROM classified_loans
GROUP BY product_line
ORDER BY product_line;

-- -----------------------------------------------------------------------------
-- Query 2: Multi-Cohort Vintage Delinquency Snapshot (Cohort x MOB PAR30 / PAR90)
-- -----------------------------------------------------------------------------
WITH cohort_base AS (
    SELECT
        product_line,
        origination_cohort,
        mob,
        outstanding_principal,
        CASE WHEN current_dpd >= 31 THEN outstanding_principal ELSE 0.0 END AS par30_exposure,
        CASE WHEN current_dpd >= 91 THEN outstanding_principal ELSE 0.0 END AS par90_exposure,
        CASE WHEN current_dpd BETWEEN 1 AND 30 THEN outstanding_principal ELSE 0.0 END AS sma0_exposure
    FROM loan_tape
)
SELECT
    product_line,
    origination_cohort,
    MAX(mob) AS reporting_mob,
    COUNT(*) AS cohort_loan_count,
    ROUND(SUM(outstanding_principal), 2) AS cohort_outstanding_inr,
    ROUND(100.0 * SUM(sma0_exposure) / NULLIF(SUM(outstanding_principal), 0.0), 4) AS sma0_pct,
    ROUND(100.0 * SUM(par30_exposure) / NULLIF(SUM(outstanding_principal), 0.0), 4) AS par30_pct,
    ROUND(100.0 * SUM(par90_exposure) / NULLIF(SUM(outstanding_principal), 0.0), 4) AS par90_pct
FROM cohort_base
GROUP BY product_line, origination_cohort
ORDER BY product_line, origination_cohort;

-- -----------------------------------------------------------------------------
-- Query 3: Empirical 1-Month Roll-Rate Transition Matrix (Row-Normalized Counts)
-- -----------------------------------------------------------------------------
WITH state_pairs AS (
    SELECT
        product_line,
        CASE
            WHEN prior_dpd = 0 THEN 'Current'
            WHEN prior_dpd BETWEEN 1 AND 30 THEN 'SMA-0'
            WHEN prior_dpd BETWEEN 31 AND 60 THEN 'SMA-1'
            WHEN prior_dpd BETWEEN 61 AND 90 THEN 'SMA-2'
            ELSE 'NPA'
        END AS from_state,
        CASE
            WHEN current_dpd = 0 THEN 'Current'
            WHEN current_dpd BETWEEN 1 AND 30 THEN 'SMA-0'
            WHEN current_dpd BETWEEN 31 AND 60 THEN 'SMA-1'
            WHEN current_dpd BETWEEN 61 AND 90 THEN 'SMA-2'
            ELSE 'NPA'
        END AS to_state,
        outstanding_principal
    FROM loan_tape
),
row_totals AS (
    SELECT
        from_state,
        COUNT(*) AS prior_count,
        SUM(outstanding_principal) AS prior_exposure_inr
    FROM state_pairs
    GROUP BY from_state
)
SELECT
    p.from_state,
    rt.prior_count,
    ROUND(rt.prior_exposure_inr, 2) AS prior_exposure_inr,
    ROUND(1.0 * SUM(CASE WHEN p.to_state = 'Current' THEN 1 ELSE 0 END) / NULLIF(rt.prior_count, 0), 6) AS to_current_prob,
    ROUND(1.0 * SUM(CASE WHEN p.to_state = 'SMA-0' THEN 1 ELSE 0 END) / NULLIF(rt.prior_count, 0), 6) AS to_sma0_prob,
    ROUND(1.0 * SUM(CASE WHEN p.to_state = 'SMA-1' THEN 1 ELSE 0 END) / NULLIF(rt.prior_count, 0), 6) AS to_sma1_prob,
    ROUND(1.0 * SUM(CASE WHEN p.to_state = 'SMA-2' THEN 1 ELSE 0 END) / NULLIF(rt.prior_count, 0), 6) AS to_sma2_prob,
    ROUND(1.0 * SUM(CASE WHEN p.to_state = 'NPA' THEN 1 ELSE 0 END) / NULLIF(rt.prior_count, 0), 6) AS to_npa_prob
FROM state_pairs p
INNER JOIN row_totals rt
    ON p.from_state = rt.from_state
GROUP BY p.from_state, rt.prior_count, rt.prior_exposure_inr
ORDER BY
    CASE p.from_state
        WHEN 'Current' THEN 1
        WHEN 'SMA-0' THEN 2
        WHEN 'SMA-1' THEN 3
        WHEN 'SMA-2' THEN 4
        ELSE 5
    END;

-- -----------------------------------------------------------------------------
-- Query 4: DPD Bucket Granular Exposure Breakdown (All Products Combined)
-- -----------------------------------------------------------------------------
WITH bucketed AS (
    SELECT
        CASE
            WHEN current_dpd = 0 THEN '0'
            WHEN current_dpd BETWEEN 1 AND 30 THEN '1-30'
            WHEN current_dpd BETWEEN 31 AND 60 THEN '31-60'
            WHEN current_dpd BETWEEN 61 AND 90 THEN '61-90'
            ELSE '91+'
        END AS dpd_bucket,
        CASE
            WHEN current_dpd = 0 THEN 'Current'
            WHEN current_dpd BETWEEN 1 AND 30 THEN 'SMA-0'
            WHEN current_dpd BETWEEN 31 AND 60 THEN 'SMA-1'
            WHEN current_dpd BETWEEN 61 AND 90 THEN 'SMA-2'
            ELSE 'NPA'
        END AS sma_npa_class,
        outstanding_principal
    FROM loan_tape
),
grand_total AS (
    SELECT SUM(outstanding_principal) AS portfolio_total_inr FROM bucketed
)
SELECT
    b.dpd_bucket,
    b.sma_npa_class,
    COUNT(*) AS loan_count,
    ROUND(SUM(b.outstanding_principal), 2) AS exposure_inr,
    ROUND(100.0 * SUM(b.outstanding_principal) / NULLIF(gt.portfolio_total_inr, 0.0), 4) AS exposure_share_pct
FROM bucketed b
CROSS JOIN grand_total gt
GROUP BY b.dpd_bucket, b.sma_npa_class, gt.portfolio_total_inr
ORDER BY
    CASE b.dpd_bucket
        WHEN '0' THEN 1
        WHEN '1-30' THEN 2
        WHEN '31-60' THEN 3
        WHEN '61-90' THEN 4
        ELSE 5
    END;
