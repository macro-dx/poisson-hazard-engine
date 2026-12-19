"""Numerical validation, Markov generator, and compliance tests for the Hazard Engine."""

import uuid

import numpy as np
import pytest
from scipy.linalg import expm

from app.data.service import TargetNotAllowedError, run_hazard_analysis
from app.data.store import check_brief_quota, record_brief_usage
from app.quant.hazard_engine import (
    ANNUAL_TRANSITION_MATRIX,
    HazardParams,
    bootstrap_hazard_term_structure,
    cir_survival_probability,
    compute_migration_horizon,
    extract_markov_generator,
    fit_beta_recovery,
)


def test_markov_generator_properties():
    Q = extract_markov_generator(ANNUAL_TRANSITION_MATRIX)
    # Row sums must be zero and off-diagonals non-negative
    assert np.allclose(Q.sum(axis=1), 0.0, atol=1e-10)
    off_diag = Q - np.diag(np.diag(Q))
    assert np.all(off_diag >= -1e-12)
    assert np.allclose(Q[-1, :], 0.0)

    # expm(Q) should remain a valid stochastic matrix close to empirical P
    P1 = expm(Q)
    assert np.allclose(P1.sum(axis=1), 1.0, atol=1e-10)
    assert np.all(P1 >= -1e-10)
    assert np.max(np.abs(P1 - ANNUAL_TRANSITION_MATRIX)) < 0.015


def test_migration_horizon_monotonicity():
    m1 = compute_migration_horizon("BBB", 1.0)
    m5 = compute_migration_horizon("BBB", 5.0)
    assert m5["downgrade_pct"] > m1["downgrade_pct"]
    assert m5["fallen_angel_pct"] > m1["fallen_angel_pct"]
    assert m5["markov_default_pct"] > m1["markov_default_pct"]
    assert np.isclose(sum(d["probability_pct"] for d in m5["distribution"]), 100.0, atol=0.1)


def test_cir_deterministic_limit():
    lam = 0.015
    t = 5.0
    s_cir = cir_survival_probability(t, lambda_0=lam, theta=lam, kappa=0.35, sigma_l=0.0)
    s_exp = float(np.exp(-lam * t))
    assert np.isclose(s_cir, s_exp, rtol=1e-6)


def test_beta_recovery_moments():
    alpha, beta_p, curve = fit_beta_recovery(0.38, 0.22)
    implied_mean = alpha / (alpha + beta_p)
    implied_std = np.sqrt((alpha * beta_p) / (((alpha + beta_p) ** 2) * (alpha + beta_p + 1.0)))
    assert np.isclose(implied_mean, 0.38, atol=1e-3)
    assert np.isclose(implied_std, 0.22, atol=1e-3)
    assert len(curve) == 41


def test_hazard_term_structure_and_shock_monotonicity():
    base = bootstrap_hazard_term_structure(115.0, "BBB", HazardParams(horizon_years=5.0))
    shocked = bootstrap_hazard_term_structure(
        115.0, "BBB", HazardParams(horizon_years=5.0, spread_shock_bps=150.0)
    )
    survs = [pt["poisson_survival_pct"] for pt in base["term_structure"]]
    assert all(survs[i] > survs[i + 1] for i in range(len(survs) - 1))
    assert shocked["summary"]["poisson_cum_pd_pct"] > base["summary"]["poisson_cum_pd_pct"]
    assert shocked["summary"]["expected_loss_m"] > base["summary"]["expected_loss_m"]
    assert shocked["summary"]["tail_loss_99_m"] > base["summary"]["tail_loss_99_m"]


def test_allowlist_rejects_energy_and_financials():
    for forbidden in ("XOM", "VST", "GEV", "JPM", "GS", "PUMP"):
        with pytest.raises(TargetNotAllowedError):
            run_hazard_analysis(forbidden)


def test_brief_quota_enforces_two_per_user():
    h = f"pytest-hazard-{uuid.uuid4().hex}"
    assert check_brief_quota(h, max_per_user=2, daily_global_cap=500)["remaining"] == 2
    record_brief_usage(h, "CAT")
    assert check_brief_quota(h, max_per_user=2, daily_global_cap=500)["remaining"] == 1
    record_brief_usage(h, "BBB")
    q = check_brief_quota(h, max_per_user=2, daily_global_cap=500)
    assert q["allowed"] is False
    assert q["remaining"] == 0
