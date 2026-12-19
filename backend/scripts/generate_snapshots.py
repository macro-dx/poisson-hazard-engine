"""Nightly snapshot generator for all 15 curated issuers + 7 rating cohorts."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_ROOT = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import ALLOWED_TICKERS, RATING_TIERS  # noqa: E402
from app.data.service import get_market_curves, run_hazard_analysis  # noqa: E402
from app.quant.hazard_engine import HazardParams  # noqa: E402


def main() -> None:
    out_dir = PROJECT_ROOT / "data" / "snapshots"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Refresh FRED OAS & Treasury curves once for the entire batch
    curves = get_market_curves(force_refresh=True)
    print(f"Loaded credit spreads from {curves['source']}: {curves['oas_bps']}")

    issuer_rows = []
    cohort_rows = []

    for ticker in ALLOWED_TICKERS:
        payload = run_hazard_analysis(ticker, params=HazardParams(horizon_years=5.0))
        (out_dir / f"{ticker}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        e = payload["entity"]
        s = payload["summary"]
        m = payload["migration"]
        issuer_rows.append(
            {
                "id": e["id"],
                "name": e["name"],
                "etf": e["etf"],
                "sector": e["sector"],
                "rating": e["rating"],
                "oas_bps": e["issuer_oas_bps"],
                "avg_hazard_bps": s["avg_hazard_bps"],
                "poisson_cum_pd_pct": s["poisson_cum_pd_pct"],
                "cir_cum_pd_pct": s["cir_cum_pd_pct"],
                "downgrade_pct": m["downgrade_pct"],
                "fallen_angel_pct": m["fallen_angel_pct"],
                "expected_loss_m": s["expected_loss_m"],
                "tail_loss_99_m": s["tail_loss_99_m"],
            }
        )
        print(
            f"  {ticker:4s} ({e['etf']} | {e['rating']:3s}) -> OAS={e['issuer_oas_bps']:5.1f} bps | "
            f"5Y PD={s['poisson_cum_pd_pct']:.2f}% | Fallen Angel={m['fallen_angel_pct']:.1f}%"
        )

    for tier in RATING_TIERS:
        payload = run_hazard_analysis(tier, params=HazardParams(horizon_years=5.0))
        (out_dir / f"{tier}.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        e = payload["entity"]
        s = payload["summary"]
        m = payload["migration"]
        cohort_rows.append(
            {
                "id": tier,
                "name": e["name"],
                "rating": tier,
                "oas_bps": e["issuer_oas_bps"],
                "avg_hazard_bps": s["avg_hazard_bps"],
                "poisson_cum_pd_pct": s["poisson_cum_pd_pct"],
                "cir_cum_pd_pct": s["cir_cum_pd_pct"],
                "downgrade_pct": m["downgrade_pct"],
                "fallen_angel_pct": m["fallen_angel_pct"],
                "expected_loss_m": s["expected_loss_m"],
                "tail_loss_99_m": s["tail_loss_99_m"],
            }
        )

    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": curves["source"],
        "issuers": issuer_rows,
        "cohorts": cohort_rows,
    }
    (out_dir / "universe_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Done! Saved {len(issuer_rows)} issuers + {len(cohort_rows)} cohorts to {out_dir}")


if __name__ == "__main__":
    main()
