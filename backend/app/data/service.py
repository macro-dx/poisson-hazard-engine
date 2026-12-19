"""Orchestration service for curated 15-issuer universe and 7 rating cohorts."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone
from typing import Any, Dict

from app.config import CURATED_UNIVERSE, RATING_TIERS, get_settings
from app.data.clients import fetch_credit_market_snapshot
from app.data.store import load_market_curve_cache, log_hazard_run, save_market_curve_cache
from app.quant.hazard_engine import HazardParams, bootstrap_hazard_term_structure


class TargetNotAllowedError(ValueError):
    """Raised when a requested ticker or rating tier is outside the curated allowlist."""


def get_market_curves(force_refresh: bool = False) -> Dict[str, Any]:
    if not force_refresh:
        cached = load_market_curve_cache(max_age_hours=24)
        if cached is not None:
            return cached
    settings = get_settings()
    snap = fetch_credit_market_snapshot(settings.fred_api_key)
    save_market_curve_cache(snap)
    return snap


def run_hazard_analysis(
    target: str,
    params: HazardParams = HazardParams(),
    force_refresh: bool = False,
) -> Dict[str, Any]:
    """Run full intensity-based hazard, JLT migration, and Beta recovery analysis.

    `target` may be either one of the 15 curated XLP/XLI/XLB tickers or one of the
    7 corporate rating cohorts (AAA, AA, A, BBB, BB, B, CCC).
    """
    key = target.strip().upper()
    curves = get_market_curves(force_refresh=force_refresh)

    if key in CURATED_UNIVERSE:
        profile = CURATED_UNIVERSE[key]
        rating = profile.rating
        tier_oas = float(curves["oas_bps"][rating])
        issuer_oas = max(tier_oas + profile.spread_basis_bps, 15.0)
        entity = {
            "id": profile.ticker,
            "kind": "issuer",
            "name": profile.name,
            "etf": profile.etf,
            "sector": profile.sector,
            "rating": rating,
            "tier_oas_bps": tier_oas,
            "issuer_oas_bps": round(issuer_oas, 1),
            "spread_basis_bps": profile.spread_basis_bps,
        }
    elif key in RATING_TIERS:
        rating = key
        tier_oas = float(curves["oas_bps"][rating])
        issuer_oas = tier_oas
        entity = {
            "id": rating,
            "kind": "cohort",
            "name": f"US Corporate {rating} Cohort",
            "etf": "COHORT",
            "sector": "Investment Grade" if rating in ("AAA", "AA", "A", "BBB") else "High Yield",
            "rating": rating,
            "tier_oas_bps": tier_oas,
            "issuer_oas_bps": round(issuer_oas, 1),
            "spread_basis_bps": 0.0,
        }
    else:
        raise TargetNotAllowedError(
            f"Target '{key}' is not in the curated XLP/XLI/XLB universe or rating cohorts."
        )

    engine_out = bootstrap_hazard_term_structure(
        base_5y_oas_bps=issuer_oas,
        rating=rating,
        params=params,
    )
    run_id = log_hazard_run(key, asdict(params), engine_out["summary"])

    return {
        "run_id": run_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "entity": entity,
        "summary": engine_out["summary"],
        "term_structure": engine_out["term_structure"],
        "migration": engine_out["migration"],
        "recovery": engine_out["recovery"],
        "market_context": {
            "source": curves["source"],
            "as_of_date": curves["oas_dates"].get(rating, ""),
            "treasury_pct": curves["treasury_pct"],
            "all_tier_oas_bps": curves["oas_bps"],
        },
        "params": asdict(params),
    }
