"""FRED API client for live ICE BofA Corporate OAS spreads and US Treasury yields."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, Tuple

import httpx

FRED_OAS_SERIES: Dict[str, str] = {
    "AAA": "BAMLC0A1CAAA",
    "AA": "BAMLC0A2CAA",
    "A": "BAMLC0A3CA",
    "BBB": "BAMLC0A4CBBB",
    "BB": "BAMLH0A1HYBB",
    "B": "BAMLH0A2HYB",
    "CCC": "BAMLH0A3HYC",
}

FALLBACK_OAS_BPS: Dict[str, float] = {
    "AAA": 38.0,
    "AA": 52.0,
    "A": 76.0,
    "BBB": 114.0,
    "BB": 195.0,
    "B": 310.0,
    "CCC": 740.0,
}

FRED_TREASURY_SERIES: Dict[str, str] = {
    "1Y": "DGS1",
    "2Y": "DGS2",
    "5Y": "DGS5",
    "10Y": "DGS10",
}

FALLBACK_TREASURY_PCT: Dict[str, float] = {
    "1Y": 4.20,
    "2Y": 4.25,
    "5Y": 4.40,
    "10Y": 4.55,
}


def _fetch_fred_latest(client: httpx.Client, series_id: str, api_key: str) -> Tuple[float | None, str]:
    url = "https://api.stlouisfed.org/fred/series/observations"
    params = {
        "series_id": series_id,
        "api_key": api_key,
        "file_type": "json",
        "sort_order": "desc",
        "limit": 10,
    }
    try:
        resp = client.get(url, params=params)
        resp.raise_for_status()
        for obs in resp.json().get("observations", []):
            val = obs.get("value")
            if val and val != ".":
                return float(val), str(obs.get("date", ""))
    except Exception:
        pass
    return None, ""


def fetch_credit_market_snapshot(fred_api_key: str) -> Dict:
    """Fetch live ICE BofA OAS spreads (in bps) and Treasury yields (%) from FRED."""
    oas_bps: Dict[str, float] = {}
    oas_dates: Dict[str, str] = {}
    treasury_pct: Dict[str, float] = {}
    source = "FRED_ICE_BOFA_OAS"

    if fred_api_key:
        live_hits = 0
        with httpx.Client(timeout=15.0) as client:
            for rating, series_id in FRED_OAS_SERIES.items():
                val_pct, dt = _fetch_fred_latest(client, series_id, fred_api_key)
                if val_pct is not None:
                    oas_bps[rating] = round(val_pct * 100.0, 1)  # FRED reports OAS in %
                    oas_dates[rating] = dt
                    live_hits += 1
                else:
                    oas_bps[rating] = FALLBACK_OAS_BPS[rating]
                    oas_dates[rating] = "fallback"

            for tenor, series_id in FRED_TREASURY_SERIES.items():
                val_pct, _ = _fetch_fred_latest(client, series_id, fred_api_key)
                treasury_pct[tenor] = round(val_pct, 2) if val_pct is not None else FALLBACK_TREASURY_PCT[tenor]

        if live_hits == 0:
            source = "FALLBACK_CURVE"
    else:
        oas_bps = dict(FALLBACK_OAS_BPS)
        oas_dates = {r: "fallback" for r in FRED_OAS_SERIES}
        treasury_pct = dict(FALLBACK_TREASURY_PCT)
        source = "FALLBACK_CURVE"

    return {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "oas_bps": oas_bps,
        "oas_dates": oas_dates,
        "treasury_pct": treasury_pct,
    }
