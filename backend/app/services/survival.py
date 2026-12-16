import numpy as np
import pandas as pd
from math import gamma
from itertools import combinations
from lifelines import KaplanMeierFitter, CoxPHFitter, CoxTimeVaryingFitter, WeibullAFTFitter, AalenJohansenFitter, WeibullFitter, ExponentialFitter, LogNormalFitter, LogLogisticFitter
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


def _holm_adjust(p_values):
    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    adjusted = [1.0] * len(p_values)
    running = 0.0
    m = len(p_values)
    for rank, (idx, p) in enumerate(indexed):
        value = min(1.0, (m - rank) * p)
        running = max(running, value)
        adjusted[idx] = min(1.0, running)
    return adjusted


def _pairwise_logrank(df, time_col, event_col, group_col):
    values = list(df[group_col].dropna().unique())
    rows = []
    raw = []
    for a_name, b_name in combinations(values, 2):
        a = df[df[group_col] == a_name]
        b = df[df[group_col] == b_name]
        result = logrank_test(
            a[time_col],
            b[time_col],
            event_observed_A=a[event_col],
            event_observed_B=b[event_col],
        )
        raw.append(float(result.p_value))
        rows.append({
            "group_a": str(a_name),
            "group_b": str(b_name),
            "p_value": float(result.p_value),
        })
    adjusted = _holm_adjust(raw) if raw else []
    for row, p_adj in zip(rows, adjusted):
        row["p_holm"] = float(p_adj)
        row["significant_0_05"] = bool(p_adj < 0.05)
    return rows


def _baseline_model_comparison(df, time_col, event_col):
    models = [
        ("Weibull", WeibullFitter()),
        ("Exponential", ExponentialFitter()),
        ("Log-normal", LogNormalFitter()),
        ("Log-logistic", LogLogisticFitter()),
    ]
    rows = []
    for name, model in models:
        try:
            model.fit(df[time_col], event_observed=df[event_col])
            rows.append({
                "model": name,
                "aic": float(model.AIC_),
                "log_likelihood": float(model.log_likelihood_),
            })
        except Exception as exc:
            rows.append({
                "model": name,
                "aic": None,
                "log_likelihood": None,
                "error": str(exc),
            })
    valid = [x for x in rows if x.get("aic") is not None]
    valid.sort(key=lambda x: x["aic"])
    if valid:
        best = valid[0]["aic"]
        for row in valid:
            row["delta_aic"] = float(row["aic"] - best)
            row["best"] = bool(row["delta_aic"] < 1e-12)
    return rows


def _km_value_at(km, t):
    sf = km.survival_function_
    eligible = sf.index[sf.index <= t]
    if len(eligible) == 0:
        return 1.0
    return float(sf.loc[eligible[-1]].iloc[0])


def _ipcw_brier_score(cdf, time_col, event_col, predicted_survival, horizon):
    censor_km = KaplanMeierFitter().fit(
        cdf[time_col],
        event_observed=1 - cdf[event_col],
    )
    g_horizon = max(_km_value_at(censor_km, horizon), 1e-8)
    total = 0.0
    n = len(cdf)

    for pos, (_, row) in enumerate(cdf.iterrows()):
        t = float(row[time_col])
        event = int(row[event_col])
        pred = float(predicted_survival[pos])

        if t <= horizon and event == 1:
            g_t = max(_km_value_at(censor_km, max(0.0, t - 1e-9)), 1e-8)
            weight = 1.0 / g_t
            observed_survival = 0.0
        elif t > horizon:
            weight = 1.0 / g_horizon
            observed_survival = 1.0
        else:
            weight = 0.0
            observed_survival = 0.0

        total += weight * (observed_survival - pred) ** 2

    return float(total / max(n, 1))


def _calibration_bins(cdf, time_col, event_col, predicted_survival, horizon, bins=4):
    work = cdf[[time_col, event_col]].copy()
    work["predicted_risk"] = 1.0 - np.asarray(predicted_survival, dtype=float)
    unique = work["predicted_risk"].nunique()
    q = max(1, min(bins, unique))
    if q == 1:
        work["bin"] = "all"
    else:
        work["bin"] = pd.qcut(work["predicted_risk"], q=q, duplicates="drop")

    rows = []
    for label, g in work.groupby("bin", observed=False):
        km = KaplanMeierFitter().fit(
            g[time_col],
            event_observed=g[event_col],
        )
        observed_risk = 1.0 - _km_value_at(km, horizon)
        rows.append({
            "bin": str(label),
            "n": int(len(g)),
            "predicted_risk": float(g["predicted_risk"].mean()),
            "observed_risk": float(observed_risk),
        })
    return rows


def _fit_time_varying(req, source_df):
    required = [req.id_col, req.start_col, req.stop_col]
    if not all(required):
        return []
    if not all(col in source_df.columns for col in required):
        return []

    cov = [x for x in req.covariates if x in source_df.columns]
    if not cov:
        return []

    cols = [req.id_col, req.start_col, req.stop_col, req.event_col] + cov
    tv = source_df[cols].copy()
    for col in [req.start_col, req.stop_col, req.event_col] + cov:
        tv[col] = pd.to_numeric(tv[col], errors="coerce")
    tv = tv.dropna()
    tv[req.event_col] = (tv[req.event_col] != 0).astype(int)
    tv = tv[tv[req.stop_col] > tv[req.start_col]]
    if len(tv) < max(10, len(cov) * 5):
        return []

    model = CoxTimeVaryingFitter().fit(
        tv,
        id_col=req.id_col,
        start_col=req.start_col,
        stop_col=req.stop_col,
        event_col=req.event_col,
    )
    rows = []
    for variable in cov:
        row = model.summary.loc[variable]
        rows.append({
            "variable": variable,
            "hazard_ratio": float(np.exp(row["coef"])),
            "ci_lower_95": float(np.exp(row["coef lower 95%"])),
            "ci_upper_95": float(np.exp(row["coef upper 95%"])),
            "p_value": float(row["p"]),
        })
    return rows


def analyze(req: AnalysisRequest):
    if req.seed is not None:
        np.random.seed(req.seed)

    df = pd.DataFrame(req.records).copy()
    source_df = df.copy()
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
    pairwise_logrank = []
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
        if len(vals) >= 2:
            pairwise_logrank = _pairwise_logrank(
                df, req.time_col, req.event_col, req.group_col
            )

    cox = []
    ph_assumption = []
    weibull_aft = []
    model_metrics = {}
    calibration = []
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
                event_times = cdf.loc[cdf[req.event_col] == 1, req.time_col]
                horizon = float(event_times.median()) if len(event_times) else float(cdf[req.time_col].median())
                horizon = max(horizon, 1e-9)
                survival = cox_model.predict_survival_function(cdf[cov], times=[horizon])
                predicted_survival = survival.iloc[0].to_numpy(dtype=float)
                brier = _ipcw_brier_score(
                    cdf, req.time_col, req.event_col, predicted_survival, horizon
                )
                calibration = _calibration_bins(
                    cdf, req.time_col, req.event_col, predicted_survival, horizon
                )
                model_metrics = {
                    "concordance_index": float(cox_model.concordance_index_),
                    "brier_ipcw": brier,
                    "evaluation_horizon": horizon,
                }
            except Exception as exc:
                model_metrics = {"error": str(exc)}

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

    time_varying_cox = []
    try:
        time_varying_cox = _fit_time_varying(req, source_df)
    except Exception as exc:
        time_varying_cox = [{"variable": "__model__", "error": str(exc)}]

    reliability = {}
    try:
        wf = WeibullFitter().fit(
            df[req.time_col],
            event_observed=df[req.event_col],
        )
        weibull_mean = float(wf.lambda_ * gamma(1.0 + 1.0 / wf.rho_))
        reliability = {
            "distribution": "Weibull",
            "lambda": float(wf.lambda_),
            "rho": float(wf.rho_),
            "mtbf": weibull_mean,
            "characteristic_life": float(wf.lambda_),
            "shape_interpretation": (
                "decreasing hazard" if wf.rho_ < 1
                else "approximately constant hazard" if abs(wf.rho_ - 1) < 0.05
                else "increasing hazard"
            ),
        }
    except Exception as exc:
        reliability = {"distribution": "Weibull", "error": str(exc)}

    model_comparison = _baseline_model_comparison(
        df, req.time_col, req.event_col
    )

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
    if model_metrics.get("concordance_index") is not None and model_metrics["concordance_index"] < 0.6:
        recommendations.append(
            "Cox discrimination is weak (C-index < 0.60); avoid treating the model as a strong individual prediction model."
        )
    if time_varying_cox:
        recommendations.append(
            "Start/stop interval data were detected and a time-varying Cox model was fitted; use it when covariates change during follow-up."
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
        "pairwise_logrank": pairwise_logrank,
        "cox": cox,
        "model_metrics": model_metrics,
        "calibration": calibration,
        "time_varying_cox": time_varying_cox,
        "ph_assumption": ph_assumption,
        "weibull_aft": weibull_aft,
        "reliability": reliability,
        "model_comparison": model_comparison,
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
