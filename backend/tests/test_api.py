from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_health():
    assert client.get("/health").json()["status"] == "ok"

def test_analysis_has_km_risk_table():
    records = [
        {"time": 5, "event": 1, "group": "A", "weight": 40},
        {"time": 8, "event": 0, "group": "A", "weight": 42},
        {"time": 4, "event": 1, "group": "B", "weight": 50},
        {"time": 9, "event": 0, "group": "B", "weight": 51},
    ]
    r = client.post("/api/analyze", json={
        "records": records,
        "time_col": "time",
        "event_col": "event",
        "group_col": "group",
        "covariates": [],
        "seed": 12345,
    })
    assert r.status_code == 200
    body = r.json()
    assert body["n"] == 4
    assert len(body["km"]) == 2
    assert all(len(g["risk_table"]) == 6 for g in body["km"])
    assert sum(len(g["censored_times"]) for g in body["km"]) == 2

def test_cox_ph_and_weibull_aft():
    records = []
    for i in range(1, 31):
        records.append({
            "time": i + (i % 4),
            "event": 0 if i % 6 == 0 else 1,
            "age": 30 + i,
        })

    r = client.post("/api/analyze", json={
        "records": records,
        "time_col": "time",
        "event_col": "event",
        "covariates": ["age"],
        "seed": 12345,
    })
    assert r.status_code == 200
    body = r.json()
    assert len(body["cox"]) == 1
    assert body["cox"][0]["variable"] == "age"
    assert len(body["ph_assumption"]) >= 1
    assert len(body["weibull_aft"]) >= 1
    assert 0 <= body["model_metrics"]["concordance_index"] <= 1
    assert body["model_metrics"]["brier_ipcw"] >= 0
    assert body["model_metrics"]["evaluation_horizon"] > 0
    assert len(body["calibration"]) >= 1


def test_competing_risks_and_guidance():
    records = [
        {"time": 2, "event": 1},
        {"time": 3, "event": 2},
        {"time": 4, "event": 0},
        {"time": 5, "event": 1},
        {"time": 6, "event": 2},
        {"time": 7, "event": 0},
    ]
    r = client.post("/api/analyze", json={
        "records": records,
        "time_col": "time",
        "event_col": "event",
        "covariates": [],
    })
    assert r.status_code == 200
    body = r.json()
    assert len(body["competing_risks"]) == 2
    assert {x["cause"] for x in body["competing_risks"]} == {1, 2}
    assert any("competing-risks" in x for x in body["recommendations"])


def test_pairwise_holm_reliability_and_model_comparison():
    records = []
    for group, offset in [("A", 0), ("B", 4), ("C", 8)]:
        for i in range(1, 16):
            records.append({
                "time": i + offset,
                "event": 0 if i % 5 == 0 else 1,
                "group": group,
            })
    r = client.post("/api/analyze", json={
        "records": records,
        "time_col": "time",
        "event_col": "event",
        "group_col": "group",
        "covariates": [],
    })
    assert r.status_code == 200
    body = r.json()

    assert len(body["pairwise_logrank"]) == 3
    assert all(0 <= x["p_holm"] <= 1 for x in body["pairwise_logrank"])

    reliability = body["reliability"]
    assert reliability["distribution"] == "Weibull"
    assert reliability["lambda"] > 0
    assert reliability["rho"] > 0
    assert reliability["mtbf"] > 0

    comparison = body["model_comparison"]
    assert len(comparison) == 4
    valid = [x for x in comparison if x["aic"] is not None]
    assert valid
    assert sum(1 for x in valid if x.get("best")) == 1
    assert min(x["delta_aic"] for x in valid) == 0


def test_time_varying_cox_interval_data():
    records = []
    for subject_id in range(1, 31):
        x1 = subject_id / 30
        x2 = x1 + 0.2
        records.append({
            "id": subject_id,
            "start": 0,
            "stop": 5 + (subject_id % 3),
            "event": 0,
            "load": x1,
            "time": 5 + (subject_id % 3),
        })
        records.append({
            "id": subject_id,
            "start": 5 + (subject_id % 3),
            "stop": 10 + (subject_id % 5),
            "event": 1 if subject_id % 4 == 0 else 0,
            "load": x2,
            "time": 10 + (subject_id % 5),
        })

    r = client.post("/api/analyze", json={
        "records": records,
        "time_col": "time",
        "event_col": "event",
        "covariates": ["load"],
        "id_col": "id",
        "start_col": "start",
        "stop_col": "stop",
    })
    assert r.status_code == 200
    body = r.json()
    assert len(body["time_varying_cox"]) >= 1
    assert body["time_varying_cox"][0]["variable"] == "load"
    assert body["time_varying_cox"][0]["hazard_ratio"] > 0
