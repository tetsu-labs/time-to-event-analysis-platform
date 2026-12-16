from typing import Any
from pydantic import BaseModel, Field

class AnalysisRequest(BaseModel):
    records: list[dict[str, Any]] = Field(min_length=2)
    time_col: str
    event_col: str
    group_col: str | None = None
    covariates: list[str] = []
    seed: int | None = None

class AnalysisResponse(BaseModel):
    n: int
    events: int
    censored: int
    km: list[dict[str, Any]]
    logrank_p: float | None = None
    pairwise_logrank: list[dict[str, Any]] = []
    cox: list[dict[str, Any]] = []
    ph_assumption: list[dict[str, Any]] = []
    weibull_aft: list[dict[str, Any]] = []
    reliability: dict[str, Any] = {}
    model_comparison: list[dict[str, Any]] = []
    competing_risks: list[dict[str, Any]] = []
    recommendations: list[str] = []
    metadata: dict[str, Any] = {}
