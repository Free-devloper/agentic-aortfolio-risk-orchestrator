from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC

import numpy as np
from apro_contracts import EvidenceItem, PortfolioContext, SimulationRequest, SimulationResponse

RATING_FACTOR = {
    "AAA": 0.5,
    "AA": 0.8,
    "A": 1.0,
    "BBB": 1.25,
    "BB": 1.6,
    "B": 2.1,
    "CCC": 3.0,
}

BUCKET_MULTIPLIER = {
    "high": 1.0,
    "medium": 1.5,
    "low": 3.0,
}

ASSET_CLASS_VOLATILITY = {
    "equity": 0.22,
    "credit": 0.12,
    "rates": 0.05,
    "fx": 0.08,
}


@dataclass
class SpecialistResult:
    metrics: dict[str, float]
    summary: str
    evidence: list[EvidenceItem]


def _total_market_value(context: PortfolioContext) -> float:
    return sum(position.market_value for position in context.positions)


def _weight(position_market_value: float, total_market_value: float) -> float:
    if total_market_value == 0:
        return 0.0
    return position_market_value / total_market_value


def compute_equity_risk(context: PortfolioContext) -> SpecialistResult:
    total_mv = _total_market_value(context)
    equity_positions = [
        position
        for position in context.positions
        if position.instrument.asset_class == "equity"
    ]
    sector_weights: dict[str, float] = defaultdict(float)
    weighted_beta = 0.0
    weighted_volatility = 0.0
    for position in equity_positions:
        weight = _weight(position.market_value, total_mv)
        sector_weights[position.instrument.sector] += weight
        weighted_beta += weight * float(position.instrument.metadata_json.get("beta", 1.0))
        weighted_volatility += weight * float(
            position.instrument.metadata_json.get(
                "volatility", ASSET_CLASS_VOLATILITY[position.instrument.asset_class]
            )
        )
    sector_concentration = max(sector_weights.values(), default=0.0)
    evidence = [
        EvidenceItem(
            type="sql_metric",
            source="positions",
            timestamp=context.as_of.astimezone(UTC),
            excerpt="Equity positions and sector weights derived from canonical holdings.",
        )
    ]
    summary = (
        f"Equity risk is driven by a {sector_concentration:.1%} peak sector concentration "
        f"and a weighted beta of {weighted_beta:.2f}."
    )
    return SpecialistResult(
        metrics={
            "equity_sector_concentration": round(sector_concentration, 4),
            "equity_weighted_beta": round(weighted_beta, 4),
            "equity_weighted_volatility": round(weighted_volatility, 4),
        },
        summary=summary,
        evidence=evidence,
    )


def compute_credit_risk(context: PortfolioContext) -> SpecialistResult:
    total_mv = _total_market_value(context)
    credit_positions = [
        position
        for position in context.positions
        if position.instrument.asset_class == "credit"
    ]
    issuer_weights: dict[str, float] = defaultdict(float)
    weighted_rating_factor = 0.0
    spread_duration_risk = 0.0
    for position in credit_positions:
        weight = _weight(position.market_value, total_mv)
        issuer_weights[position.instrument.issuer] += weight
        weighted_rating_factor += weight * RATING_FACTOR.get(position.instrument.rating, 1.5)
        spread_duration_risk += weight * float(
            position.instrument.metadata_json.get("spread_duration", 2.0)
        )
    issuer_concentration = max(issuer_weights.values(), default=0.0)
    evidence = [
        EvidenceItem(
            type="sql_metric",
            source="risk.credit_snapshot",
            timestamp=context.as_of.astimezone(UTC),
            excerpt="Credit issuer concentration and weighted rating factors from position data.",
        )
    ]
    summary = (
        f"Credit risk is concentrated in {issuer_concentration:.1%} of NAV with "
        f"a weighted rating factor of {weighted_rating_factor:.2f}."
    )
    return SpecialistResult(
        metrics={
            "credit_issuer_concentration": round(issuer_concentration, 4),
            "credit_weighted_rating_factor": round(weighted_rating_factor, 4),
            "credit_spread_duration": round(spread_duration_risk, 4),
        },
        summary=summary,
        evidence=evidence,
    )


def compute_liquidity_risk(context: PortfolioContext) -> SpecialistResult:
    total_mv = _total_market_value(context)
    ttl_values = []
    stressed_ttl = 0.0
    for position in context.positions:
        adv = float(position.instrument.metadata_json.get("adv", max(position.market_value, 1.0)))
        base_days = position.market_value / max(adv * 0.2, 1.0)
        days = base_days * BUCKET_MULTIPLIER.get(position.instrument.liquidity_bucket, 2.0)
        ttl_values.append(days)
        stressed_ttl += _weight(position.market_value, total_mv) * days
    max_ttl = max(ttl_values, default=0.0)
    evidence = [
        EvidenceItem(
            type="sql_metric",
            source="risk.liquidity_snapshot",
            timestamp=context.as_of.astimezone(UTC),
            excerpt=(
                "Liquidity metrics calculated from market value, ADV, and "
                "liquidity bucket assumptions."
            ),
        )
    ]
    summary = (
        f"Liquidity risk implies {stressed_ttl:.2f} weighted days to liquidate, "
        f"with the slowest line item taking {max_ttl:.2f} days."
    )
    return SpecialistResult(
        metrics={
            "liquidity_weighted_days_to_liquidate": round(stressed_ttl, 4),
            "liquidity_max_days_to_liquidate": round(max_ttl, 4),
        },
        summary=summary,
        evidence=evidence,
    )


def run_monte_carlo_simulation(
    context: PortfolioContext,
    request: SimulationRequest,
) -> SimulationResponse:
    rng = np.random.default_rng(seed=42)
    exposures = np.array([position.market_value for position in context.positions], dtype=float)
    volatilities = np.array(
        [
            float(
                position.instrument.metadata_json.get(
                    "volatility", ASSET_CLASS_VOLATILITY.get(position.instrument.asset_class, 0.1)
                )
            )
            for position in context.positions
        ],
        dtype=float,
    )
    horizon_scale = np.sqrt(request.horizon_days / 252)
    asset_returns = rng.normal(
        loc=0.0,
        scale=volatilities * horizon_scale,
        size=(request.paths, len(context.positions)),
    )
    pnl_distribution = asset_returns @ exposures
    var_by_confidence: dict[str, float] = {}
    cvar_by_confidence: dict[str, float] = {}
    for confidence in request.confidence_levels:
        tail = np.quantile(pnl_distribution, 1 - confidence)
        var = abs(float(tail))
        cvar = abs(float(pnl_distribution[pnl_distribution <= tail].mean()))
        label = f"{int(confidence * 100)}"
        var_by_confidence[label] = round(var, 2)
        cvar_by_confidence[label] = round(cvar, 2)
    stress_shock = request.stress_shock if request.stress_shock is not None else -0.08
    stress_loss = round(abs(float(exposures.sum() * stress_shock)), 2)
    return SimulationResponse(
        portfolio_id=request.portfolio_id,
        as_of=request.as_of,
        var_by_confidence=var_by_confidence,
        cvar_by_confidence=cvar_by_confidence,
        stress_loss=stress_loss,
        artifact_uri=f"s3://risk-orchestrator-artifacts/{request.portfolio_id}/{request.as_of.date()}/simulation.json",
    )
