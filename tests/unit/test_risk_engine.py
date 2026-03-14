from __future__ import annotations

from datetime import UTC, datetime

from apro_contracts import Instrument, Portfolio, PortfolioContext, Position, SimulationRequest
from apro_risk_engines import (
    compute_credit_risk,
    compute_equity_risk,
    compute_liquidity_risk,
    run_monte_carlo_simulation,
)


def build_context() -> PortfolioContext:
    now = datetime.now(UTC)
    portfolio = Portfolio(
        id="PORT-TEST",
        name="Test Portfolio",
        owner="QA",
        mandate="Deterministic testing",
    )
    positions = [
        Position(
            id="1",
            portfolio_id="PORT-TEST",
            instrument_id="EQ-1",
            quantity=100,
            price=200.0,
            market_value=20000.0,
            as_of=now,
            source_version="test",
            instrument=Instrument(
                id="EQ-1",
                asset_class="equity",
                sector="Technology",
                issuer="Issuer A",
                rating="AA",
                liquidity_bucket="high",
                metadata_json={"beta": 1.2, "volatility": 0.25, "adv": 2_000_000},
            ),
        ),
        Position(
            id="2",
            portfolio_id="PORT-TEST",
            instrument_id="CR-1",
            quantity=100,
            price=90.0,
            market_value=9000.0,
            as_of=now,
            source_version="test",
            instrument=Instrument(
                id="CR-1",
                asset_class="credit",
                sector="Energy",
                issuer="Issuer B",
                rating="B",
                tenor=4.2,
                liquidity_bucket="low",
                metadata_json={"spread_duration": 4.0, "volatility": 0.18, "adv": 500_000},
            ),
        ),
    ]
    return PortfolioContext(portfolio=portfolio, positions=positions, as_of=now)


def test_deterministic_risk_metrics_are_computed() -> None:
    context = build_context()

    equity = compute_equity_risk(context)
    credit = compute_credit_risk(context)
    liquidity = compute_liquidity_risk(context)

    assert equity.metrics["equity_sector_concentration"] > 0
    assert credit.metrics["credit_weighted_rating_factor"] > 0
    assert liquidity.metrics["liquidity_weighted_days_to_liquidate"] > 0


def test_simulation_outputs_var_and_cvar() -> None:
    context = build_context()
    response = run_monte_carlo_simulation(
        context,
        SimulationRequest(portfolio_id=context.portfolio.id, as_of=context.as_of, paths=3000),
    )

    assert response.var_by_confidence["95"] > 0
    assert response.cvar_by_confidence["95"] >= response.var_by_confidence["95"]
    assert response.stress_loss > 0
