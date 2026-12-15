import numpy as np
import pandas as pd
from lifelines import KaplanMeierFitter, CoxPHFitter, WeibullAFTFitter, AalenJohansenFitter
from lifelines.statistics import logrank_test, proportional_hazard_test
from app.models import AnalysisRequest


def _risk_table(group_df: pd.DataFrame, time_col: str, event_col: str, points: int = 6):
    max_time = float(group_df[time_col].max()) if len(group_df) else 0.0
    times = np.linspace(0.0, max_time, points)
    rows = []
    for t in times:
        at_risk = int((group_df[time_col] >= t).sum())
        events = int(((group_df[time_col] <= t) & (group_df[event_col] == 1)).sum())
        censored = int(((group_df[time_col] <= t) & (group_df[event_col] == 0)).sum())
        rows.append({
            "time": float(t),
            "at_risk": at_risk,
            "events_cumulative": events,
            "censored_cumulative": censored,
        })
    return rows


def analyze(req: AnalysisRequest):
    if req.seed is not None:
        np.random.seed(req.seed)

    df = pd.DataFrame(req.records).copy()
    for c in [req.time_col, req.event_col]:
        if c not in df.columns:
            raise ValueError(f"Missing required column: {c}")

    df[req.time_col] = pd.to_numeric(df[req.time_col], errors="coerce")
    df[req.event_col] = pd.to_numeric(df[req.event_col], errors="coerce")
    df = df.dropna(subset=[req.time_col, req.event_col])
    df = df[df[req.time_col] >= 0]
    raw_event_codes = df[req.event_col].astype(int).copy()
    event_causes = sorted(int(x) for x in raw_event_codes.unique() if int(x) > 0)
    df[req.event_col] = (raw_event_codes != 0).astype(int)

    groups = []
    if req.group_col and req.group_col in df.columns:
        iterator = df.groupby(req.group_col, dropna=False)
    else:
        iterator = [("All", df)]

    for name, g in iterator:
        km = KaplanMeierFitter().fit(g[req.time_col], event_observed=g[req.event_col])
        sf = km.survival_function_
        ci = km.confidence_interval_

        timeline = []
        for t in sf.index:
            timeline.append({
                "time": float(t),
                "survival": float(sf.loc[t].iloc[0]),
                "lower_95": float(ci.loc[t].iloc[0]),
                "upper_95": float(ci.loc[t].iloc[1]),
            })

        med = km.median_survival_time_
        groups.append({
            "group": str(name),
            "n": int(len(g)),
            "events": int(g[req.event_col].sum()),
            "median": None if not np.isfinite(med) else float(med),
            "timeline": timeline,
            "risk_table": _risk_table(g, req.time_col, req.event_col),
            "censored_times": [
                float(x) for x in g.loc[g[req.event_col] == 0, req.time_col].tolist()
            ],
        })

    logrank_p = None
    if req.group_col and req.group_col in df.columns:
        vals = list(df[req.group_col].dropna().unique())
        if len(vals) == 2:
            a = df[df[req.group_col] == vals[0]]
            b = df[df[req.group_col] == vals[1]]
            logrank_p = float(
                logrank_test(
                    a[req.time_col],
                    b[req.time_col],
                    event_observed_A=a[req.event_col],
                    event_observed_B=b[req.event_col],
                ).p_value
            )

    cox = []
    ph_assumption = []
    weibull_aft = []
    cov = [c for c in req.covariates if c in df.columns]

    if cov:
        cdf = df[[req.time_col, req.event_col] + cov].copy()
        for c in cov:
            cdf[c] = pd.to_numeric(cdf[c], errors="coerce")
        cdf = cdf.dropna()

        if len(cdf) >= max(10, len(cov) * 5):
            cox_model = CoxPHFitter().fit(
                cdf,
                duration_col=req.time_col,
                event_col=req.event_col,
            )

            for c in cov:
                row = cox_model.summary.loc[c]
                cox.append({
                    "variable": c,
                    "hazard_ratio": float(row["exp(coef)"]),
                    "ci_lower_95": float(row["exp(coef) lower 95%"]),
                    "ci_upper_95": float(row["exp(coef) upper 95%"]),
                    "p_value": float(row["p"]),
                })

            try:
                ph = proportional_hazard_test(cox_model, cdf, time_transform="rank")
                for c in cov:
                    p = float(ph.summary.loc[c, "p"])
                    ph_assumption.append({
                        "variable": c,
                        "p_value": p,
                        "passes_0_05": bool(p >= 0.05),
                    })
            except Exception as exc:
                ph_assumption.append({
                    "variable": "__diagnostic__",
                    "p_value": None,
                    "passes_0_05": None,
                    "error": str(exc),
                })

            try:
                aft_model = WeibullAFTFitter().fit(
                    cdf,
                    duration_col=req.time_col,
                    event_col=req.event_col,
                )
                for c in cov:
                    key = ("lambda_", c)
                    if key in aft_model.summary.index:
                        row = aft_model.summary.loc[key]
                        weibull_aft.append({
                            "variable": c,
                            "time_ratio": float(np.exp(row["coef"])),
                            "ci_lower_95": float(np.exp(row["coef lower 95%"])),
                            "ci_upper_95": float(np.exp(row["coef upper 95%"])),
                            "p_value": float(row["p"]),
                        })
            except Exception as exc:
                weibull_aft.append({
                    "variable": "__model__",
                    "time_ratio": None,
                    "ci_lower_95": None,
                    "ci_upper_95": None,
                    "p_value": None,
                    "error": str(exc),
                })

    competing_risks = []
    if len(event_causes) > 1:
        for cause in event_causes:
            try:
                aj = AalenJohansenFitter().fit(
                    durations=df[req.time_col],
                    event_observed=raw_event_codes.loc[df.index],
                    event_of_interest=cause,
                )
                cif = aj.cumulative_density_
                timeline = [
                    {
                        "time": float(t),
                        "cumulative_incidence": float(cif.loc[t].iloc[0]),
                    }
                    for t in cif.index
                ]
                competing_risks.append({
                    "cause": cause,
                    "timeline": timeline,
                })
            except Exception as exc:
                competing_risks.append({
                    "cause": cause,
                    "timeline": [],
                    "error": str(exc),
                })

    recommendations = []
    if len(event_causes) > 1:
        recommendations.append(
            "Multiple event causes detected: prefer competing-risks cumulative incidence over interpreting Kaplan-Meier as a cause-specific probability."
        )
    if ph_assumption and any(x.get("passes_0_05") is False for x in ph_assumption):
        recommendations.append(
            "Possible proportional-hazards violation detected: review time-varying effects or an AFT model before relying on the Cox HR alone."
        )
    if weibull_aft:
        recommendations.append(
            "Weibull AFT is available as an alternative time-scale interpretation; compare its fit and scientific assumptions with Cox PH."
        )
    if req.group_col and logrank_p is not None:
        recommendations.append(
            "For two-group comparison, report the survival curves and effect estimates together with the log-rank p-value."
        )
    if not recommendations:
        recommendations.append(
            "Start with Kaplan-Meier and censoring review; add covariates only when the sample size and domain question justify a multivariable model."
        )

    events = int(df[req.event_col].sum())
    return {
        "n": len(df),
        "events": events,
        "censored": len(df) - events,
        "km": groups,
        "logrank_p": logrank_p,
        "cox": cox,
        "ph_assumption": ph_assumption,
        "weibull_aft": weibull_aft,
        "competing_risks": competing_risks,
        "recommendations": recommendations,
        "metadata": {
            "engine": "lifelines",
            "seed": req.seed,
            "time_col": req.time_col,
            "event_col": req.event_col,
            "group_col": req.group_col,
            "covariates": cov,
            "event_causes": event_causes,
        },
    }
