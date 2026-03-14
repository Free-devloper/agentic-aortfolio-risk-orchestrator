from __future__ import annotations

from datetime import UTC, datetime

from apro_contracts import AlertRecord, AlertSeverity


class AlertService:
    def evaluate(self, portfolio_id: str, metrics: dict[str, float]) -> list[AlertRecord]:
        alerts: list[AlertRecord] = []
        now = datetime.now(UTC)
        if metrics.get("liquidity_weighted_days_to_liquidate", 0.0) > 3.0:
            alerts.append(
                AlertRecord(
                    portfolio_id=portfolio_id,
                    severity=AlertSeverity.CRITICAL,
                    category="liquidity",
                    threshold_name="weighted_days_to_liquidate_gt_3",
                    actual_value=metrics["liquidity_weighted_days_to_liquidate"],
                    opened_at=now,
                    summary="Liquidity threshold breached under stressed liquidation assumptions.",
                )
            )
        if metrics.get("credit_weighted_rating_factor", 0.0) > 0.25:
            alerts.append(
                AlertRecord(
                    portfolio_id=portfolio_id,
                    severity=AlertSeverity.WARNING,
                    category="credit",
                    threshold_name="credit_weighted_rating_factor_gt_0_25",
                    actual_value=metrics["credit_weighted_rating_factor"],
                    opened_at=now,
                    summary="Credit quality mix is elevated relative to the configured threshold.",
                )
            )
        if metrics.get("equity_sector_concentration", 0.0) > 0.35:
            alerts.append(
                AlertRecord(
                    portfolio_id=portfolio_id,
                    severity=AlertSeverity.WARNING,
                    category="equity",
                    threshold_name="equity_sector_concentration_gt_35pct",
                    actual_value=metrics["equity_sector_concentration"],
                    opened_at=now,
                    summary="Sector concentration is above the operating guideline.",
                )
            )
        return alerts
