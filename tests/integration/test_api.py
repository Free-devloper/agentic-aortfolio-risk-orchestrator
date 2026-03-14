from __future__ import annotations

from datetime import UTC, datetime

from apro_api_gateway.main import app
from fastapi.testclient import TestClient

ANALYST_HEADERS = {"Authorization": "Bearer dev-risk-analyst-token"}
PLATFORM_HEADERS = {"Authorization": "Bearer dev-platform-token"}


def test_health_endpoint() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_query_and_workflow_endpoints() -> None:
    payload = {
        "portfolio_id": "PORT-123",
        "as_of": datetime.now(UTC).isoformat(),
        "question": "Why did liquidity risk worsen today? Cite thresholds and top contributors.",
        "response_mode": "grounded_summary",
        "max_latency_ms": 4000,
    }

    with TestClient(app) as client:
        response = client.post("/api/v1/risk/query", json=payload, headers=ANALYST_HEADERS)
        assert response.status_code == 200
        body = response.json()
        workflow_response = client.get(
            f"/api/v1/workflows/{body['workflow_run_id']}",
            headers=ANALYST_HEADERS,
        )

    assert body["route"] in {"graph", "cache"}
    assert "liquidity" in body["summary"].lower()
    assert workflow_response.status_code == 200
    assert workflow_response.json()["status"] == "completed"


def test_route_specific_queries_and_simulation_endpoints() -> None:
    as_of = datetime.now(UTC).isoformat()
    sql_payload = {
        "portfolio_id": "PORT-123",
        "as_of": as_of,
        "question": "Show the latest metrics",
        "response_mode": "metrics_only",
        "max_latency_ms": 4000,
    }
    vector_payload = {
        "portfolio_id": "PORT-123",
        "as_of": as_of,
        "question": "What policy explains liquidity escalation thresholds?",
        "response_mode": "grounded_summary",
        "max_latency_ms": 4000,
    }
    control_payload = {
        "portfolio_id": "PORT-123",
        "as_of": as_of,
        "question": "Show workflow control status for this portfolio",
        "response_mode": "grounded_summary",
        "max_latency_ms": 4000,
    }
    simulation_payload = {
        "portfolio_id": "PORT-123",
        "as_of": as_of,
        "horizon_days": 10,
        "confidence_levels": [0.95, 0.99],
        "paths": 2000,
    }

    with TestClient(app) as client:
        sql_response = client.post(
            "/api/v1/risk/query",
            json=sql_payload,
            headers=ANALYST_HEADERS,
        )
        vector_response = client.post(
            "/api/v1/risk/query",
            json=vector_payload,
            headers=ANALYST_HEADERS,
        )
        control_response = client.post(
            "/api/v1/risk/query",
            json=control_payload,
            headers=PLATFORM_HEADERS,
        )
        var_response = client.post(
            "/api/v1/simulate/var",
            json=simulation_payload,
            headers=ANALYST_HEADERS,
        )
        runoff_response = client.post(
            "/api/v1/simulate/liquidity-runoff",
            json=simulation_payload,
            headers=ANALYST_HEADERS,
        )

    assert sql_response.status_code == 200
    assert sql_response.json()["route"] == "sql"
    assert sql_response.json()["metrics"]["var_95"] > 0

    assert vector_response.status_code == 200
    assert vector_response.json()["route"] == "vector"
    assert vector_response.json()["evidence"]

    assert control_response.status_code == 200
    assert control_response.json()["route"] == "control"
    assert "open alerts" in control_response.json()["summary"].lower()

    assert var_response.status_code == 200
    assert var_response.json()["var_95"] > 0

    assert runoff_response.status_code == 200
    assert runoff_response.json()["weighted_days_to_liquidate"] > 0


def test_auth_metrics_and_schedule_endpoints() -> None:
    as_of = datetime.now(UTC).isoformat()
    schedule_payload = {
        "portfolio_id": "PORT-123",
        "question": "Provide scheduled daily summary",
        "response_mode": "grounded_summary",
        "interval_seconds": 30,
        "enabled": True,
    }
    run_payload = {
        "portfolio_id": "PORT-123",
        "as_of": as_of,
        "question": "Run background summary",
        "response_mode": "grounded_summary",
    }

    with TestClient(app) as client:
        unauthorized = client.get("/api/v1/metrics")
        schedule_response = client.post(
            "/api/v1/schedules",
            json=schedule_payload,
            headers=PLATFORM_HEADERS,
        )
        metrics_response = client.get("/api/v1/metrics", headers=PLATFORM_HEADERS)
        background_run_response = client.post(
            "/api/v1/risk/run",
            json=run_payload,
            headers=ANALYST_HEADERS,
        )

    assert unauthorized.status_code == 401
    assert schedule_response.status_code == 200
    assert schedule_response.json()["portfolio_id"] == "PORT-123"
    assert metrics_response.status_code == 200
    assert "requests_total" in metrics_response.json()
    assert background_run_response.status_code == 200
    assert background_run_response.json()["status"] == "queued"
