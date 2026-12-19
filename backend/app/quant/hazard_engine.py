"""Institutional Reduced-Form Credit Engine:
1. Piecewise-constant Poisson hazard rate term structure (1Y-10Y)
2. Stochastic Cox-Ingersoll-Ross (CIR) affine intensity survival model
3. Jarrow-Lando-Turnbull (JLT) continuous-time Markov rating migration (Q -> expm(tQ))
4. Beta(alpha, beta) stochastic recovery distribution & portfolio loss analytics
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Dict, List, Literal, Sequence, Tuple

import numpy as np
from scipy.linalg import expm, logm
from scipy.stats import beta as beta_dist

RATINGS_8 = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC", "D"]
IG_INDICES = {0, 1, 2, 3}  # AAA, AA, A, BBB
HY_INDICES = {4, 5, 6}     # BB, B, CCC

# Historical S&P / Moody's multi-decade average 1-year corporate rating transition matrix (%)
# Rows sum strictly to 1.0; absorbing Default (D) state in final row.
ANNUAL_TRANSITION_MATRIX = np.array(
    [
        [0.9081, 0.0833, 0.0068, 0.0006, 0.0012, 0.0000, 0.0000, 0.0000],  # AAA
        [0.0070, 0.9065, 0.0779, 0.0064, 0.0006, 0.0014, 0.0002, 0.0000],  # AA
        [0.0009, 0.0227, 0.9105, 0.0552, 0.0074, 0.0026, 0.0001, 0.0006],  # A
        [0.0002, 0.0033, 0.0595, 0.8693, 0.0530, 0.0117, 0.0012, 0.0018],  # BBB
        [0.0003, 0.0014, 0.0067, 0.0773, 0.8053, 0.0884, 0.0100, 0.0106],  # BB
        [0.0000, 0.0011, 0.0024, 0.0043, 0.0648, 0.8346, 0.0407, 0.0521],  # B
        [0.0022, 0.0000, 0.0022, 0.0130, 0.0238, 0.1124, 0.6486, 0.1978],  # CCC
        [0.0000, 0.0000, 0.0000, 0.0000, 0.0000, 0.0000, 0.0000, 1.0000],  # D
    ],
    dtype=float,
)

# Moody's empirical recovery rate presets by debt seniority
RECOVERY_PRESETS: Dict[str, Tuple[float, float, str]] = {
    "senior_secured": (0.52, 0.22, "Senior Secured (52% mean, 22% vol)"),
    "senior_unsecured": (0.38, 0.22, "Senior Unsecured (38% mean, 22% vol)"),
    "subordinated": (0.24, 0.18, "Subordinated (24% mean, 18% vol)"),
    "stressed_macro": (0.25, 0.24, "Stressed Macro Regime (25% mean, 24% vol)"),
}

TENORS = [1.0, 2.0, 3.0, 5.0, 7.0, 10.0]

# Realistic upward-sloping credit curve multipliers by rating tier (relative to 5Y OAS)
CURVE_SLOPE_BY_RATING: Dict[str, List[float]] = {
    "AAA": [0.55, 0.70, 0.82, 1.00, 1.15, 1.28],
    "AA":  [0.58, 0.72, 0.84, 1.00, 1.14, 1.26],
    "A":   [0.62, 0.75, 0.86, 1.00, 1.12, 1.24],
    "BBB": [0.68, 0.80, 0.90, 1.00, 1.10, 1.20],
    "BB":  [0.78, 0.88, 0.95, 1.00, 1.06, 1.12],
    "B":   [0.88, 0.94, 0.98, 1.00, 1.03, 1.06],
    "CCC": [1.18, 1.12, 1.06, 1.00, 0.96, 0.92],  # Inverted distressed curve
}


@dataclass(frozen=True)
class HazardParams:
    horizon_years: float = 5.0
    seniority: Literal["senior_secured", "senior_unsecured", "subordinated", "stressed_macro"] = "senior_unsecured"
    recovery_mean: float = 0.38
    recovery_vol: float = 0.22
    spread_shock_bps: float = 0.0
    cir_kappa: float = 0.35      # Mean-reversion speed of hazard intensity
    cir_vol: float = 0.045       # Volatility of stochastic intensity (sigma_lambda)
    exposure_m: float = 100.0    # Reference notional exposure ($M)


def extract_markov_generator(P: np.ndarray = ANNUAL_TRANSITION_MATRIX) -> np.ndarray:
    """Compute a valid continuous-time Markov generator Q from 1Y transition matrix P.

    Applies Israel-Rosenthal-Wei (2001) diagonal adjustment to guarantee
    q_ij >= 0 for i != j and sum_j q_ij == 0.
    """
    raw_q = np.real(logm(P))
    q = raw_q.copy()
    n = q.shape[0]
    for i in range(n - 1):
        # Zero out tiny negative off-diagonals and absorb into diagonal
        for j in range(n):
            if i != j and q[i, j] < 0.0:
                q[i, j] = 0.0
        q[i, i] = -float(np.sum(q[i, :]) - q[i, i])
    # Absorbing default row
    q[n - 1, :] = 0.0
    return q


_GENERATOR_Q = extract_markov_generator(ANNUAL_TRANSITION_MATRIX)


def compute_migration_horizon(rating: str, horizon_years: float) -> Dict:
    """Compute exact multi-horizon rating migration distribution P(t) = expm(t * Q)."""
    r_clean = rating.upper().strip()
    if r_clean not in RATINGS_8[:-1]:
        raise ValueError(f"Unsupported rating tier: {rating}")
    idx = RATINGS_8.index(r_clean)

    Pt = expm(horizon_years * _GENERATOR_Q)
    row = np.clip(Pt[idx, :], 0.0, 1.0)
    row = row / np.sum(row)  # Normalize numerical rounding

    upgrade_prob = float(np.sum(row[:idx]))
    stable_prob = float(row[idx])
    default_prob = float(row[7])
    downgrade_ex_default = float(np.sum(row[idx + 1 : 7]))
    downgrade_total = downgrade_ex_default + default_prob

    # Fallen-angel probability: IG issuer migrating to HY or Default
    fallen_angel_prob = float(np.sum(row[4:])) if idx in IG_INDICES else 0.0
    # Rising-star probability: HY issuer upgrading to IG
    rising_star_prob = float(np.sum(row[:4])) if idx in HY_INDICES else 0.0

    distribution = [
        {"rating": RATINGS_8[j], "probability_pct": round(float(row[j]) * 100.0, 3)}
        for j in range(len(RATINGS_8))
    ]

    return {
        "initial_rating": r_clean,
        "horizon_years": horizon_years,
        "upgrade_pct": round(upgrade_prob * 100.0, 2),
        "stable_pct": round(stable_prob * 100.0, 2),
        "downgrade_pct": round(downgrade_total * 100.0, 2),
        "fallen_angel_pct": round(fallen_angel_prob * 100.0, 2),
        "rising_star_pct": round(rising_star_prob * 100.0, 2),
        "markov_default_pct": round(default_prob * 100.0, 3),
        "distribution": distribution,
    }


def cir_survival_probability(
    t: float,
    lambda_0: float,
    theta: float,
    kappa: float,
    sigma_l: float,
) -> float:
    """Closed-form affine survival probability S(0, t) under CIR stochastic intensity."""
    if t <= 0:
        return 1.0
    if lambda_0 <= 0 and theta <= 0:
        return 1.0
    if sigma_l < 1e-6:
        # Deterministic mean-reverting limit
        if kappa < 1e-6:
            return float(np.exp(-lambda_0 * t))
        integral = theta * t + (lambda_0 - theta) * (1.0 - np.exp(-kappa * t)) / kappa
        return float(np.exp(-max(integral, 0.0)))

    gamma = np.sqrt(kappa**2 + 2.0 * sigma_l**2)
    exp_gt = np.exp(gamma * t)
    denom = (gamma + kappa) * (exp_gt - 1.0) + 2.0 * gamma
    b_t = 2.0 * (exp_gt - 1.0) / denom
    a_base = (2.0 * gamma * np.exp(0.5 * (kappa + gamma) * t)) / denom
    a_t = a_base ** (2.0 * kappa * theta / (sigma_l**2))
    return float(np.clip(a_t * np.exp(-b_t * lambda_0), 0.0, 1.0))


def fit_beta_recovery(mean_r: float, vol_r: float) -> Tuple[float, float, List[Dict]]:
    """Calibrate Beta(alpha, beta) parameters from recovery mean & dispersion."""
    mu = float(np.clip(mean_r, 0.05, 0.90))
    max_std = np.sqrt(mu * (1.0 - mu) * 0.85)
    sd = float(np.clip(vol_r, 0.03, max_std))
    var = sd**2
    common = (mu * (1.0 - mu) / var) - 1.0
    alpha = max(mu * common, 0.5)
    beta_p = max((1.0 - mu) * common, 0.5)

    xs = np.linspace(0.02, 0.98, 41)
    pdfs = beta_dist.pdf(xs, alpha, beta_p)
    curve = [
        {"recovery_pct": round(float(x) * 100.0, 1), "density": round(float(y), 4)}
        for x, y in zip(xs, pdfs)
    ]
    return float(alpha), float(beta_p), curve


def bootstrap_hazard_term_structure(
    base_5y_oas_bps: float,
    rating: str,
    params: HazardParams,
) -> Dict:
    """Build 1Y-10Y piecewise-constant hazard curve, CIR survival curve, and loss analytics."""
    slopes = CURVE_SLOPE_BY_RATING.get(rating.upper(), CURVE_SLOPE_BY_RATING["BBB"])
    lgd = max(1.0 - params.recovery_mean, 0.10)

    # Shifted spread term structure in bps (floored at 10 bps)
    spreads_bps = [max(base_5y_oas_bps * mult + params.spread_shock_bps, 10.0) for mult in slopes]

    # Piecewise-constant forward hazard rates bootstrapped so average hazard matches s(T)/LGD
    # Cum hazard H(T_k) = (s(T_k)/10000 / LGD) * T_k; enforce monotonic H(T_k)
    cum_hazards: List[float] = []
    forward_hazards: List[float] = []
    prev_t = 0.0
    prev_h = 0.0

    for t_k, s_bps in zip(TENORS, spreads_bps):
        target_h = (s_bps / 10_000.0 / lgd) * t_k
        # Enforce non-negative forward hazard (floor at 5 bps/yr)
        min_h = prev_h + 0.0005 * (t_k - prev_t)
        h_k = max(target_h, min_h)
        lam_fwd = (h_k - prev_h) / (t_k - prev_t)
        cum_hazards.append(h_k)
        forward_hazards.append(lam_fwd)
        prev_t = t_k
        prev_h = h_k

    # CIR stochastic intensity parameters anchored to 1Y spot hazard & 10Y long-run mean
    lambda_0 = forward_hazards[0]
    theta = float(np.mean(forward_hazards[-2:]))

    term_structure: List[Dict] = []
    prev_surv = 1.0
    for idx, t_k in enumerate(TENORS):
        s_const = float(np.exp(-cum_hazards[idx]))
        pd_const = 1.0 - s_const
        s_cir = cir_survival_probability(t_k, lambda_0, theta, params.cir_kappa, params.cir_vol)
        pd_cir = 1.0 - s_cir
        marginal_pd = max(0.0, prev_surv - s_const)
        prev_surv = s_const

        term_structure.append(
            {
                "tenor_years": t_k,
                "oas_bps": round(spreads_bps[idx], 1),
                "forward_hazard_bps": round(forward_hazards[idx] * 10_000.0, 1),
                "poisson_survival_pct": round(s_const * 100.0, 3),
                "poisson_cum_pd_pct": round(pd_const * 100.0, 3),
                "cir_survival_pct": round(s_cir * 100.0, 3),
                "cir_cum_pd_pct": round(pd_cir * 100.0, 3),
                "marginal_pd_pct": round(marginal_pd * 100.0, 3),
            }
        )

    # Interpolate metrics at the selected horizon_years
    h_t = float(np.interp(params.horizon_years, TENORS, cum_hazards))
    surv_poisson_h = float(np.exp(-h_t))
    pd_poisson_h = 1.0 - surv_poisson_h
    surv_cir_h = cir_survival_probability(
        params.horizon_years, lambda_0, theta, params.cir_kappa, params.cir_vol
    )
    pd_cir_h = 1.0 - surv_cir_h
    avg_hazard_h = h_t / max(params.horizon_years, 0.25)
    par_spread_bps_h = avg_hazard_h * lgd * 10_000.0

    # Beta recovery distribution & portfolio loss analytics (per exposure_m $M)
    alpha_r, beta_r, recovery_curve = fit_beta_recovery(params.recovery_mean, params.recovery_vol)
    exp_m = params.exposure_m

    # Expected Loss (EL) = Exposure * PD * E[LGD]
    el_m = exp_m * pd_poisson_h * lgd
    # Unexpected Loss (UL) incorporating both Bernoulli default variance and Beta LGD variance
    var_lgd = params.recovery_vol**2
    ul_m = exp_m * np.sqrt(
        pd_poisson_h * (1.0 - pd_poisson_h) * (lgd**2) + pd_poisson_h * var_lgd
    )

    # 99% Credit Tail Loss (conditional on severe macro default + 95th percentile LGD quantile)
    r_05 = float(beta_dist.ppf(0.05, alpha_r, beta_r))
    lgd_95 = 1.0 - r_05
    # Stressed 99% portfolio loss proxy combining PD tail scaling (Vasicek single-factor rho=0.20)
    from scipy.stats import norm
    rho = 0.20
    pd_clamped = float(np.clip(pd_poisson_h, 1e-6, 0.9999))
    pd_99 = float(norm.cdf((norm.ppf(pd_clamped) + np.sqrt(rho) * norm.ppf(0.99)) / np.sqrt(1.0 - rho)))
    tail_loss_99_m = exp_m * pd_99 * lgd_95

    # Rating migration at selected horizon
    migration = compute_migration_horizon(rating, params.horizon_years)

    return {
        "summary": {
            "horizon_years": params.horizon_years,
            "spot_hazard_bps": round(lambda_0 * 10_000.0, 1),
            "avg_hazard_bps": round(avg_hazard_h * 10_000.0, 1),
            "fair_par_spread_bps": round(par_spread_bps_h, 1),
            "poisson_survival_pct": round(surv_poisson_h * 100.0, 3),
            "poisson_cum_pd_pct": round(pd_poisson_h * 100.0, 3),
            "cir_survival_pct": round(surv_cir_h * 100.0, 3),
            "cir_cum_pd_pct": round(pd_cir_h * 100.0, 3),
            "expected_recovery_pct": round(params.recovery_mean * 100.0, 1),
            "lgd_95_pct": round(lgd_95 * 100.0, 1),
            "expected_loss_m": round(el_m, 3),
            "unexpected_loss_m": round(ul_m, 3),
            "tail_loss_99_m": round(tail_loss_99_m, 2),
            "vasicek_pd_99_pct": round(pd_99 * 100.0, 2),
        },
        "term_structure": term_structure,
        "migration": migration,
        "recovery": {
            "seniority": params.seniority,
            "mean_pct": round(params.recovery_mean * 100.0, 1),
            "vol_pct": round(params.recovery_vol * 100.0, 1),
            "beta_alpha": round(alpha_r, 3),
            "beta_beta": round(beta_r, 3),
            "p05_recovery_pct": round(r_05 * 100.0, 1),
            "curve": recovery_curve,
        },
    }
