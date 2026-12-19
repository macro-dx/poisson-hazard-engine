"""Pydantic schemas for the Intensity-Based Poisson Hazard Rate API."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class HazardOverrideRequest(BaseModel):
    target: str = Field(..., description="Curated XLP/XLI/XLB ticker or rating cohort (AAA-CCC).")
    horizon_years: float = Field(5.0, ge=0.5, le=10.0)
    seniority: Literal["senior_secured", "senior_unsecured", "subordinated", "stressed_macro"] = "senior_unsecured"
    recovery_mean: Optional[float] = Field(None, ge=0.05, le=0.85)
    recovery_vol: Optional[float] = Field(None, ge=0.03, le=0.35)
    spread_shock_bps: float = Field(0.0, ge=-100.0, le=1000.0)
    cir_kappa: float = Field(0.35, ge=0.05, le=2.0)
    cir_vol: float = Field(0.045, ge=0.0, le=0.30)
    exposure_m: float = Field(100.0, ge=1.0, le=10000.0)


class BriefRequest(BaseModel):
    access_code: str = Field(..., min_length=1, max_length=128)
