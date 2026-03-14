from __future__ import annotations

from datetime import UTC, datetime

from apro_contracts import ResponseMode, RiskQueryRequest, RouteClass
from apro_orchestrator import RequestRouter


def test_router_prefers_simulation_for_var_queries() -> None:
    router = RequestRouter()
    request = RiskQueryRequest(
        portfolio_id="PORT-123",
        as_of=datetime.now(UTC),
        question="Run a Monte Carlo VaR simulation for this portfolio",
        response_mode=ResponseMode.GROUNDED_SUMMARY,
    )

    route = router.classify(request)
    assert route.route == RouteClass.SIMULATION


def test_router_prefers_sql_for_metrics_only() -> None:
    router = RequestRouter()
    request = RiskQueryRequest(
        portfolio_id="PORT-123",
        as_of=datetime.now(UTC),
        question="Show the latest metrics",
        response_mode=ResponseMode.METRICS_ONLY,
    )

    route = router.classify(request)
    assert route.route == RouteClass.SQL
