from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class RouteClass(str, Enum):
    CACHE = "cache"
    SQL = "sql"
    VECTOR = "vector"
    SIMULATION = "simulation"
    GRAPH = "graph"
    CONTROL = "control"


class RunType(str, Enum):
    SUMMARY = "summary"
    QUERY = "query"
    SIMULATION = "simulation"
    ALERT_INVESTIGATION = "alert_investigation"


class TriggerType(str, Enum):
    SCHEDULED = "scheduled"
    ON_DEMAND = "on_demand"
    EVENT = "event"


class ResponseMode(str, Enum):
    GROUNDED_SUMMARY = "grounded_summary"
    METRICS_ONLY = "metrics_only"
    OPERATOR_DEEP_DIVE = "operator_deep_dive"


class AlertSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class HealthStatus(str, Enum):
    OK = "ok"
    DEGRADED = "degraded"
    FAILING = "failing"


class UserRole(str, Enum):
    RISK_ANALYST = "risk_analyst"
    PORTFOLIO_MANAGER = "portfolio_manager"
    QUANT_DEVELOPER = "quant_developer"
    PLATFORM_ENGINEER = "platform_engineer"
    COMPLIANCE_AUDIT = "compliance_audit"


class Portfolio(BaseModel):
    id: str
    name: str
    base_currency: str = "USD"
    owner: str
    mandate: str
    created_at: datetime | None = None
    updated_at: datetime | None = None


class Instrument(BaseModel):
    id: str
    asset_class: str
    sector: str
    issuer: str
    rating: str
    tenor: float | None = None
    liquidity_bucket: str
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class Position(BaseModel):
    id: str
    portfolio_id: str
    instrument_id: str
    quantity: float
    price: float
    market_value: float
    as_of: datetime
    source_version: str
    instrument: Instrument


class PortfolioContext(BaseModel):
    portfolio: Portfolio
    positions: list[Position]
    as_of: datetime


class RiskMetric(BaseModel):
    metric_name: str
    metric_value: float
    confidence: float = 1.0
    unit: str = "USD"
    horizon: str = "1d"
    scenario_name: str = "base"


class EvidenceItem(BaseModel):
    type: str
    source: str
    timestamp: datetime
    document_id: str | None = None
    section: str | None = None
    excerpt: str | None = None


class RiskSummary(BaseModel):
    request_id: UUID = Field(default_factory=uuid4)
    portfolio_id: str
    as_of: datetime
    summary: str
    metrics: dict[str, float]
    evidence: list[EvidenceItem]
    confidence: float
    workflow_run_id: UUID


class RiskQueryRequest(BaseModel):
    portfolio_id: str
    as_of: datetime
    question: str
    response_mode: ResponseMode = ResponseMode.GROUNDED_SUMMARY
    max_latency_ms: int = 4000


class RouteDecision(BaseModel):
    route: RouteClass
    reason: str
    confidence: float


class RiskQueryResponse(BaseModel):
    request_id: UUID
    route: RouteClass
    portfolio_id: str
    as_of: datetime
    summary: str
    metrics: dict[str, float]
    evidence: list[EvidenceItem]
    confidence: float
    workflow_run_id: UUID | None = None


class SimulationRequest(BaseModel):
    portfolio_id: str
    as_of: datetime
    horizon_days: int = 10
    confidence_levels: list[float] = Field(default_factory=lambda: [0.95, 0.99])
    paths: int = 10000
    stress_shock: float | None = None


class SimulationResponse(BaseModel):
    run_id: UUID = Field(default_factory=uuid4)
    portfolio_id: str
    as_of: datetime
    var_by_confidence: dict[str, float]
    cvar_by_confidence: dict[str, float]
    stress_loss: float
    artifact_uri: str


class AgentExecutionRecord(BaseModel):
    node_name: str
    attempt: int = 1
    status: str
    latency_ms: int
    tokens_in: int = 0
    tokens_out: int = 0
    model_used: str | None = None
    cache_hit: bool = False


class RiskRunResult(BaseModel):
    run_id: UUID = Field(default_factory=uuid4)
    portfolio_id: str
    run_type: RunType
    trigger_type: TriggerType
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    summary: str | None = None
    metrics: dict[str, float] = Field(default_factory=dict)
    evidence: list[EvidenceItem] = Field(default_factory=list)
    agent_runs: list[AgentExecutionRecord] = Field(default_factory=list)


class AlertRecord(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    portfolio_id: str
    severity: AlertSeverity
    category: str
    threshold_name: str
    actual_value: float
    status: str = "open"
    opened_at: datetime
    closed_at: datetime | None = None
    summary: str


class AlertActionRequest(BaseModel):
    actor: str
    note: str | None = None


class AuthenticatedUser(BaseModel):
    user_id: str
    role: UserRole
    portfolios: list[str] = Field(default_factory=list)


class RiskRunRequest(BaseModel):
    portfolio_id: str
    as_of: datetime
    question: str = "Provide the latest unified portfolio risk view with citations."
    response_mode: ResponseMode = ResponseMode.GROUNDED_SUMMARY


class ScheduleCreateRequest(BaseModel):
    portfolio_id: str
    question: str = "Provide the latest unified portfolio risk view with citations."
    response_mode: ResponseMode = ResponseMode.GROUNDED_SUMMARY
    interval_seconds: int = Field(default=300, ge=30)
    enabled: bool = True


class ScheduleRecord(BaseModel):
    schedule_id: UUID = Field(default_factory=uuid4)
    portfolio_id: str
    question: str
    response_mode: ResponseMode
    interval_seconds: int
    enabled: bool = True
    created_at: datetime
    last_run_at: datetime | None = None


class WorkflowRun(BaseModel):
    run_id: UUID
    portfolio_id: str
    route: RouteClass
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    state: dict[str, Any] = Field(default_factory=dict)
    summary: str | None = None
