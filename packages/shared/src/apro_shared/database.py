from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime

from apro_contracts import (
    AlertRecord,
    AlertSeverity,
    Instrument,
    Portfolio,
    PortfolioContext,
    Position,
    RiskRunResult,
    RunType,
    TriggerType,
    WorkflowRun,
)
from sqlalchemy import (
    JSON,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    delete,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


class Base(DeclarativeBase):
    pass


class PortfolioModel(Base):
    __tablename__ = "portfolios"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    base_currency: Mapped[str] = mapped_column(String(8), default="USD")
    owner: Mapped[str] = mapped_column(String(255))
    mandate: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    positions: Mapped[list[PositionModel]] = relationship(back_populates="portfolio")


class InstrumentModel(Base):
    __tablename__ = "instruments"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    asset_class: Mapped[str] = mapped_column(String(64))
    sector: Mapped[str] = mapped_column(String(128))
    issuer: Mapped[str] = mapped_column(String(128))
    rating: Mapped[str] = mapped_column(String(16))
    tenor: Mapped[float | None] = mapped_column(Float, nullable=True)
    liquidity_bucket: Mapped[str] = mapped_column(String(64))
    metadata_json: Mapped[dict] = mapped_column(JSON, default=dict)

    positions: Mapped[list[PositionModel]] = relationship(back_populates="instrument")


class PositionModel(Base):
    __tablename__ = "positions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(ForeignKey("portfolios.id"))
    instrument_id: Mapped[str] = mapped_column(ForeignKey("instruments.id"))
    quantity: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)
    market_value: Mapped[float] = mapped_column(Float)
    as_of: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_version: Mapped[str] = mapped_column(String(64))

    portfolio: Mapped[PortfolioModel] = relationship(back_populates="positions")
    instrument: Mapped[InstrumentModel] = relationship(back_populates="positions")


class RiskRunModel(Base):
    __tablename__ = "risk_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(String(64), index=True)
    run_type: Mapped[str] = mapped_column(String(32))
    trigger_type: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    input_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)
    config_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence_json: Mapped[list] = mapped_column(JSON, default=list)
    route: Mapped[str] = mapped_column(String(32), default="graph")


class AgentRunModel(Base):
    __tablename__ = "agent_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), index=True)
    node_name: Mapped[str] = mapped_column(String(64))
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(32))
    latency_ms: Mapped[int] = mapped_column(Integer)
    tokens_in: Mapped[int] = mapped_column(Integer, default=0)
    tokens_out: Mapped[int] = mapped_column(Integer, default=0)
    model_used: Mapped[str | None] = mapped_column(String(128), nullable=True)
    cache_hit: Mapped[bool] = mapped_column(default=False)


class AlertModel(Base):
    __tablename__ = "alerts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    portfolio_id: Mapped[str] = mapped_column(String(64), index=True)
    severity: Mapped[str] = mapped_column(String(32))
    category: Mapped[str] = mapped_column(String(64))
    threshold_name: Mapped[str] = mapped_column(String(128))
    actual_value: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(32))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    summary: Mapped[str] = mapped_column(Text)


class RouteAuditModel(Base):
    __tablename__ = "route_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    router_name: Mapped[str] = mapped_column(String(64))
    selected_path: Mapped[str] = mapped_column(String(32))
    reason: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LLMAuditModel(Base):
    __tablename__ = "llm_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    request_id: Mapped[str] = mapped_column(String(64), index=True)
    model: Mapped[str] = mapped_column(String(128))
    provider: Mapped[str] = mapped_column(String(128))
    prompt_hash: Mapped[str] = mapped_column(String(128))
    response_hash: Mapped[str] = mapped_column(String(128))
    citations_json: Mapped[list] = mapped_column(JSON, default=list)
    hallucination_flags_json: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Database:
    def __init__(self, dsn: str):
        connect_args = {"check_same_thread": False} if dsn.startswith("sqlite") else {}
        self.engine = create_engine(dsn, future=True, connect_args=connect_args)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    def create_all(self) -> None:
        Base.metadata.create_all(self.engine)

    @contextmanager
    def session(self):
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def seed_demo_data(self) -> None:
        with self.session() as session:
            if session.get(PortfolioModel, "PORT-123"):
                return
            now = datetime.now(UTC)
            session.add(
                PortfolioModel(
                    id="PORT-123",
                    name="Global Multi-Asset Income",
                    base_currency="USD",
                    owner="Risk Desk",
                    mandate="Income with downside protection",
                    created_at=now,
                    updated_at=now,
                )
            )
            session.add_all(
                [
                    InstrumentModel(
                        id="AAPL_EQ",
                        asset_class="equity",
                        sector="Technology",
                        issuer="Apple",
                        rating="AA",
                        tenor=None,
                        liquidity_bucket="high",
                        metadata_json={"beta": 1.1, "volatility": 0.24, "adv": 95000000},
                    ),
                    InstrumentModel(
                        id="TSLA_EQ",
                        asset_class="equity",
                        sector="Consumer Discretionary",
                        issuer="Tesla",
                        rating="BB",
                        tenor=None,
                        liquidity_bucket="medium",
                        metadata_json={"beta": 1.8, "volatility": 0.48, "adv": 42000000},
                    ),
                    InstrumentModel(
                        id="UST_5Y",
                        asset_class="rates",
                        sector="Government",
                        issuer="UST",
                        rating="AAA",
                        tenor=5.0,
                        liquidity_bucket="high",
                        metadata_json={"volatility": 0.07, "adv": 120000000},
                    ),
                    InstrumentModel(
                        id="HY_BOND_X",
                        asset_class="credit",
                        sector="Energy",
                        issuer="Acme Energy",
                        rating="B",
                        tenor=4.5,
                        liquidity_bucket="low",
                        metadata_json={"spread_duration": 3.8, "volatility": 0.18, "adv": 2000000},
                    ),
                ]
            )
            session.add_all(
                [
                    PositionModel(
                        id="POS-1",
                        portfolio_id="PORT-123",
                        instrument_id="AAPL_EQ",
                        quantity=15000,
                        price=210.0,
                        market_value=3150000.0,
                        as_of=now,
                        source_version="seed-v1",
                    ),
                    PositionModel(
                        id="POS-2",
                        portfolio_id="PORT-123",
                        instrument_id="TSLA_EQ",
                        quantity=8000,
                        price=190.0,
                        market_value=1520000.0,
                        as_of=now,
                        source_version="seed-v1",
                    ),
                    PositionModel(
                        id="POS-3",
                        portfolio_id="PORT-123",
                        instrument_id="UST_5Y",
                        quantity=25000,
                        price=101.3,
                        market_value=2532500.0,
                        as_of=now,
                        source_version="seed-v1",
                    ),
                    PositionModel(
                        id="POS-4",
                        portfolio_id="PORT-123",
                        instrument_id="HY_BOND_X",
                        quantity=12000,
                        price=84.2,
                        market_value=1010400.0,
                        as_of=now,
                        source_version="seed-v1",
                    ),
                ]
            )

    def ingest_portfolio_snapshot(
        self,
        portfolio: dict,
        instruments: list[dict],
        positions: list[dict],
        as_of: datetime,
        source_version: str,
    ) -> dict[str, int | str]:
        portfolio_id = portfolio["id"]
        with self.session() as session:
            portfolio_row = session.get(PortfolioModel, portfolio_id)
            if portfolio_row is None:
                portfolio_row = PortfolioModel(
                    id=portfolio_id,
                    name=portfolio["name"],
                    base_currency=portfolio.get("base_currency", "USD"),
                    owner=portfolio["owner"],
                    mandate=portfolio["mandate"],
                    created_at=as_of,
                    updated_at=as_of,
                )
                session.add(portfolio_row)
            else:
                portfolio_row.name = portfolio["name"]
                portfolio_row.base_currency = portfolio.get("base_currency", "USD")
                portfolio_row.owner = portfolio["owner"]
                portfolio_row.mandate = portfolio["mandate"]
                portfolio_row.updated_at = as_of

            for instrument in instruments:
                instrument_row = session.get(InstrumentModel, instrument["id"])
                if instrument_row is None:
                    instrument_row = InstrumentModel(
                        id=instrument["id"],
                        asset_class=instrument["asset_class"],
                        sector=instrument["sector"],
                        issuer=instrument["issuer"],
                        rating=instrument["rating"],
                        tenor=instrument.get("tenor"),
                        liquidity_bucket=instrument["liquidity_bucket"],
                        metadata_json=instrument.get("metadata_json", {}),
                    )
                    session.add(instrument_row)
                else:
                    instrument_row.asset_class = instrument["asset_class"]
                    instrument_row.sector = instrument["sector"]
                    instrument_row.issuer = instrument["issuer"]
                    instrument_row.rating = instrument["rating"]
                    instrument_row.tenor = instrument.get("tenor")
                    instrument_row.liquidity_bucket = instrument["liquidity_bucket"]
                    instrument_row.metadata_json = instrument.get("metadata_json", {})

            session.execute(delete(PositionModel).where(PositionModel.portfolio_id == portfolio_id))
            session.add_all(
                [
                    PositionModel(
                        id=position["id"],
                        portfolio_id=portfolio_id,
                        instrument_id=position["instrument_id"],
                        quantity=position["quantity"],
                        price=position["price"],
                        market_value=position["market_value"],
                        as_of=as_of,
                        source_version=source_version,
                    )
                    for position in positions
                ]
            )

        return {
            "portfolio_id": portfolio_id,
            "instrument_count": len(instruments),
            "position_count": len(positions),
        }

    def get_portfolio_context(self, portfolio_id: str) -> PortfolioContext:
        with self.session() as session:
            portfolio_model = session.get(PortfolioModel, portfolio_id)
            if portfolio_model is None:
                raise KeyError(f"Portfolio {portfolio_id} not found")
            positions = session.scalars(
                select(PositionModel)
                .where(PositionModel.portfolio_id == portfolio_id)
                .order_by(PositionModel.id)
            ).all()
            contract_positions = [
                Position(
                    id=position.id,
                    portfolio_id=position.portfolio_id,
                    instrument_id=position.instrument_id,
                    quantity=position.quantity,
                    price=position.price,
                    market_value=position.market_value,
                    as_of=position.as_of,
                    source_version=position.source_version,
                    instrument=Instrument(
                        id=position.instrument.id,
                        asset_class=position.instrument.asset_class,
                        sector=position.instrument.sector,
                        issuer=position.instrument.issuer,
                        rating=position.instrument.rating,
                        tenor=position.instrument.tenor,
                        liquidity_bucket=position.instrument.liquidity_bucket,
                        metadata_json=position.instrument.metadata_json,
                    ),
                )
                for position in positions
            ]
            return PortfolioContext(
                portfolio=Portfolio(
                    id=portfolio_model.id,
                    name=portfolio_model.name,
                    base_currency=portfolio_model.base_currency,
                    owner=portfolio_model.owner,
                    mandate=portfolio_model.mandate,
                    created_at=portfolio_model.created_at,
                    updated_at=portfolio_model.updated_at,
                ),
                positions=contract_positions,
                as_of=max(position.as_of for position in contract_positions),
            )

    def save_risk_run(self, result: RiskRunResult, route: str = "graph") -> None:
        with self.session() as session:
            row = session.get(RiskRunModel, str(result.run_id))
            if row is None:
                row = RiskRunModel(
                    id=str(result.run_id),
                    portfolio_id=result.portfolio_id,
                    run_type=result.run_type.value,
                    trigger_type=result.trigger_type.value,
                    status=result.status,
                    started_at=result.started_at,
                    ended_at=result.ended_at,
                    input_hash=None,
                    config_version="v1",
                    summary=result.summary,
                    metrics_json=result.metrics,
                    evidence_json=[item.model_dump(mode="json") for item in result.evidence],
                    route=route,
                )
                session.add(row)
            else:
                row.portfolio_id = result.portfolio_id
                row.run_type = result.run_type.value
                row.trigger_type = result.trigger_type.value
                row.status = result.status
                row.started_at = result.started_at
                row.ended_at = result.ended_at
                row.summary = result.summary
                row.metrics_json = result.metrics
                row.evidence_json = [
                    item.model_dump(mode="json") for item in result.evidence
                ]
                row.route = route
            session.add_all(
                [
                    AgentRunModel(
                        run_id=str(result.run_id),
                        node_name=record.node_name,
                        attempt=record.attempt,
                        status=record.status,
                        latency_ms=record.latency_ms,
                        tokens_in=record.tokens_in,
                        tokens_out=record.tokens_out,
                        model_used=record.model_used,
                        cache_hit=record.cache_hit,
                    )
                    for record in result.agent_runs
                ]
            )

    def save_alerts(self, alerts: list[AlertRecord]) -> None:
        with self.session() as session:
            for alert in alerts:
                existing = session.scalars(
                    select(AlertModel).where(
                        AlertModel.portfolio_id == alert.portfolio_id,
                        AlertModel.threshold_name == alert.threshold_name,
                        AlertModel.status == "open",
                    )
                ).first()
                if existing is not None:
                    existing.actual_value = alert.actual_value
                    existing.summary = alert.summary
                    existing.severity = alert.severity.value
                    existing.category = alert.category
                    continue
                session.add(
                    AlertModel(
                        id=str(alert.id),
                        portfolio_id=alert.portfolio_id,
                        severity=alert.severity.value,
                        category=alert.category,
                        threshold_name=alert.threshold_name,
                        actual_value=alert.actual_value,
                        status=alert.status,
                        opened_at=alert.opened_at,
                        closed_at=alert.closed_at,
                        summary=alert.summary,
                    )
                )

    def list_alerts(self) -> list[AlertRecord]:
        with self.session() as session:
            rows = session.scalars(select(AlertModel).order_by(AlertModel.opened_at.desc())).all()
            return [
                AlertRecord(
                    id=row.id,
                    portfolio_id=row.portfolio_id,
                    severity=AlertSeverity(row.severity),
                    category=row.category,
                    threshold_name=row.threshold_name,
                    actual_value=row.actual_value,
                    status=row.status,
                    opened_at=row.opened_at,
                    closed_at=row.closed_at,
                    summary=row.summary,
                )
                for row in rows
            ]

    def acknowledge_alert(self, alert_id: str) -> AlertRecord | None:
        with self.session() as session:
            row = session.get(AlertModel, alert_id)
            if row is None:
                return None
            row.status = "acknowledged"
            row.closed_at = datetime.now(UTC)
            return AlertRecord(
                id=row.id,
                portfolio_id=row.portfolio_id,
                severity=AlertSeverity(row.severity),
                category=row.category,
                threshold_name=row.threshold_name,
                actual_value=row.actual_value,
                status=row.status,
                opened_at=row.opened_at,
                closed_at=row.closed_at,
                summary=row.summary,
            )

    def save_workflow(self, workflow: WorkflowRun) -> None:
        with self.session() as session:
            row = session.get(RiskRunModel, str(workflow.run_id))
            if row is None:
                session.add(
                    RiskRunModel(
                        id=str(workflow.run_id),
                        portfolio_id=workflow.portfolio_id,
                        run_type=RunType.QUERY.value,
                        trigger_type=TriggerType.ON_DEMAND.value,
                        status=workflow.status,
                        started_at=workflow.started_at,
                        ended_at=workflow.ended_at,
                        input_hash=None,
                        config_version="v1",
                        summary=workflow.summary,
                        metrics_json=workflow.state,
                        evidence_json=[],
                        route=workflow.route.value,
                    )
                )
            else:
                row.status = workflow.status
                row.ended_at = workflow.ended_at
                row.summary = workflow.summary
                row.metrics_json = workflow.state
                row.route = workflow.route.value

    def get_workflow(self, run_id: str) -> WorkflowRun | None:
        with self.session() as session:
            row = session.get(RiskRunModel, run_id)
            if row is None:
                return None
            return WorkflowRun(
                run_id=row.id,
                portfolio_id=row.portfolio_id,
                route=row.route,
                status=row.status,
                started_at=row.started_at,
                ended_at=row.ended_at,
                state=row.metrics_json or {},
                summary=row.summary,
            )

    def record_route_audit(
        self,
        request_id: str,
        selected_path: str,
        reason: str,
        confidence: float,
        router_name: str = "rules_first",
    ) -> None:
        with self.session() as session:
            session.add(
                RouteAuditModel(
                    request_id=request_id,
                    router_name=router_name,
                    selected_path=selected_path,
                    reason=reason,
                    confidence=confidence,
                    created_at=datetime.now(UTC),
                )
            )

    def record_llm_audit(
        self,
        request_id: str,
        model: str,
        provider: str,
        prompt_hash: str,
        response_hash: str,
        citations_json: list[dict],
        hallucination_flags_json: list[str],
    ) -> None:
        with self.session() as session:
            session.add(
                LLMAuditModel(
                    request_id=request_id,
                    model=model,
                    provider=provider,
                    prompt_hash=prompt_hash,
                    response_hash=response_hash,
                    citations_json=citations_json,
                    hallucination_flags_json=hallucination_flags_json,
                    created_at=datetime.now(UTC),
                )
            )

    def control_plane_snapshot(self, portfolio_id: str) -> dict[str, object]:
        with self.session() as session:
            open_alerts = session.scalars(
                select(AlertModel).where(
                    AlertModel.portfolio_id == portfolio_id,
                    AlertModel.status == "open",
                )
            ).all()
            recent_runs = session.scalars(
                select(RiskRunModel)
                .where(RiskRunModel.portfolio_id == portfolio_id)
                .order_by(RiskRunModel.started_at.desc())
            ).all()
            return {
                "portfolio_id": portfolio_id,
                "open_alert_count": len(open_alerts),
                "run_count": len(recent_runs),
                "latest_run_status": recent_runs[0].status if recent_runs else "none",
                "latest_route": recent_runs[0].route if recent_runs else "none",
            }


def create_database(dsn: str) -> Database:
    return Database(dsn)
