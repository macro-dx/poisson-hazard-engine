"""FastAPI entrypoint for the Intensity-Based Poisson Hazard Rate Engine."""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from typing import Any, Dict

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.schemas import BriefRequest, HazardOverrideRequest
from app.config import CURATED_UNIVERSE, PROJECT_ROOT, RATING_TIERS, get_settings
from app.data.service import TargetNotAllowedError, run_hazard_analysis
from app.data.store import check_brief_quota, record_brief_usage
from app.quant.hazard_engine import RECOVERY_PRESETS, HazardParams

settings = get_settings()

app = FastAPI(
    title="Intensity-Based Poisson Hazard Rate Engine API",
    version="0.1.0",
    description=(
        "Institutional reduced-form credit engine covering piecewise-constant Poisson hazard "
        "bootstrapping, stochastic CIR intensity, JLT Markov rating migrations, and Beta recovery."
    ),
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> Dict[str, str]:
    return {
        "status": "ok",
        "issuers": str(len(CURATED_UNIVERSE)),
        "cohorts": str(len(RATING_TIERS)),
    }


@app.get("/api/v1/universe")
def get_universe() -> Dict[str, Any]:
    return {
        "issuers": [
            {
                "ticker": p.ticker,
                "name": p.name,
                "etf": p.etf,
                "sector": p.sector,
                "rating": p.rating,
            }
            for p in CURATED_UNIVERSE.values()
        ],
        "cohorts": RATING_TIERS,
    }


@app.get("/api/v1/hazard/{target}")
def analyze_target(
    target: str,
    horizon_years: float = Query(5.0, ge=0.5, le=10.0),
    force_refresh: bool = Query(False),
) -> Dict[str, Any]:
    try:
        return run_hazard_analysis(
            target=target,
            params=HazardParams(horizon_years=horizon_years),
            force_refresh=force_refresh,
        )
    except TargetNotAllowedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Model execution failed: {exc}") from exc


@app.post("/api/v1/hazard/override")
def run_override(req: HazardOverrideRequest) -> Dict[str, Any]:
    preset_mean, preset_vol, _ = RECOVERY_PRESETS[req.seniority]
    params = HazardParams(
        horizon_years=req.horizon_years,
        seniority=req.seniority,
        recovery_mean=req.recovery_mean if req.recovery_mean is not None else preset_mean,
        recovery_vol=req.recovery_vol if req.recovery_vol is not None else preset_vol,
        spread_shock_bps=req.spread_shock_bps,
        cir_kappa=req.cir_kappa,
        cir_vol=req.cir_vol,
        exposure_m=req.exposure_m,
    )
    try:
        return run_hazard_analysis(target=req.target, params=params, force_refresh=False)
    except TargetNotAllowedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Override run failed: {exc}") from exc


def _compute_user_hash(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    client_ip = forwarded or (request.client.host if request.client else "unknown")
    user_agent = request.headers.get("user-agent", "")[:160]
    return hashlib.sha256(f"{client_ip}|{user_agent}".encode("utf-8")).hexdigest()


@app.post("/api/v1/hazard/{target}/brief")
def generate_credit_brief(
    target: str,
    body: BriefRequest,
    request: Request,
) -> Dict[str, Any]:
    """Generate an executive credit brief gated by access code and per-user quota."""
    if not settings.openai_api_key:
        raise HTTPException(status_code=503, detail="Credit brief service is not configured.")

    expected_code = settings.brief_access_code.strip()
    if not expected_code or not hmac.compare_digest(body.access_code.strip(), expected_code):
        raise HTTPException(
            status_code=401,
            detail="Invalid access code. Use the code provided with the application.",
        )

    user_hash = _compute_user_hash(request)
    quota = check_brief_quota(
        user_hash=user_hash,
        max_per_user=settings.brief_max_per_user,
        daily_global_cap=settings.brief_daily_global_cap,
    )
    if not quota["allowed"]:
        raise HTTPException(status_code=429, detail=quota["reason"])

    try:
        result = run_hazard_analysis(target=target, params=HazardParams())
    except TargetNotAllowedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    e = result["entity"]
    s = result["summary"]
    mig = result["migration"]
    ground_truth = {
        "entity": e["name"],
        "rating": e["rating"],
        "oas_bps": e["issuer_oas_bps"],
        "horizon_years": s["horizon_years"],
        "avg_hazard_bps": s["avg_hazard_bps"],
        "poisson_cum_pd_pct": s["poisson_cum_pd_pct"],
        "cir_cum_pd_pct": s["cir_cum_pd_pct"],
        "downgrade_pct": mig["downgrade_pct"],
        "fallen_angel_pct": mig["fallen_angel_pct"],
        "expected_loss_m": s["expected_loss_m"],
        "tail_loss_99_m": s["tail_loss_99_m"],
    }

    prompt = (
        "You are a senior institutional credit risk officer. Using ONLY the verified JSON metrics below, "
        "return a strict JSON object with keys: `headline` (1 sentence), `bullets` (array of 3 concise "
        "institutional takeaways covering default intensity, rating migration risk, and loss severity), "
        "and `key_risk` (1 sentence). Do not invent any numbers outside the provided JSON.\n\n"
        f"Metrics:\n{json.dumps(ground_truth, indent=2)}"
    )

    try:
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {settings.openai_api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "gpt-4o-mini",
                    "response_format": {"type": "json_object"},
                    "temperature": 0.1,
                    "messages": [{"role": "user", "content": prompt}],
                },
            )
            resp.raise_for_status()
            brief = json.loads(resp.json()["choices"][0]["message"]["content"])
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Brief generation failed: {exc}") from exc

    record_brief_usage(user_hash=user_hash, target=e["id"])
    used_now = quota["used"] + 1
    remaining_now = max(0, quota["limit"] - used_now)

    text_blob = json.dumps(brief)
    cited_numbers = re.findall(r"\d+\.\d+", text_blob)
    allowed_vals = {
        round(float(v), 2) for v in ground_truth.values() if isinstance(v, (int, float))
    } | {round(float(v), 3) for v in ground_truth.values() if isinstance(v, (int, float))}
    unverified = [
        n
        for n in cited_numbers
        if round(float(n), 2) not in allowed_vals and round(float(n), 3) not in allowed_vals
    ]

    return {
        "target": e["id"],
        "run_id": result["run_id"],
        "brief": brief,
        "verification": {
            "unverified_floats": unverified,
            "passed": len(unverified) == 0,
        },
        "usage": {
            "used": used_now,
            "limit": quota["limit"],
            "remaining": remaining_now,
        },
        "ground_truth": ground_truth,
    }


_snapshots_dir = PROJECT_ROOT / "data" / "snapshots"
_frontend_dir = PROJECT_ROOT / "frontend"
if _snapshots_dir.exists():
    app.mount("/snapshots", StaticFiles(directory=str(_snapshots_dir)), name="snapshots")
if _frontend_dir.exists():
    app.mount("/", StaticFiles(directory=str(_frontend_dir), html=True), name="frontend")
