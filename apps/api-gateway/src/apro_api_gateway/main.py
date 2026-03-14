from __future__ import annotations

import time
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import structlog
import uvicorn
from apro_alerts import AlertService
from apro_contracts import (
    AlertActionRequest,
    AuthenticatedUser,
    HealthStatus,
    PortfolioIngestedEvent,
    RiskQueryRequest,
    RiskRunRequest,
    RiskRunRequestedEvent,
    ScheduleCreateRequest,
    SimulationRequest,
    UserRole,
)
from apro_ingestion import IngestionService
from apro_orchestrator import OrchestratorService
from apro_retrieval import RetrievalService
from apro_shared import (
    AuthService,
    MetricsRegistry,
    build_cache_backend,
    create_database,
    get_auth_service,
    get_logger,
    get_settings,
    require_roles,
)
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request

from apro_api_gateway.scheduler import SchedulerService

settings = get_settings()
database = create_database(settings.postgres_dsn)
cache = build_cache_backend(settings.redis_url)
metrics = MetricsRegistry()
retrieval_service = RetrievalService(settings=settings)
alert_service = AlertService()
ingestion_service = IngestionService(database=database, settings=settings)
orchestrator = OrchestratorService(
    settings=settings,
    database=database,
    cache=cache,
    retrieval_service=retrieval_service,
    alert_service=alert_service,
)
scheduler_service = SchedulerService(
    orchestrator=orchestrator,
    metrics=metrics,
    enabled=settings.enable_scheduler,
)
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.postgres_dsn.startswith("sqlite"):
        Path("data").mkdir(exist_ok=True)
    database.create_all()
    if settings.seed_demo_data:
        database.seed_demo_data()
    await scheduler_service.start()
    yield
    await scheduler_service.stop()


app = FastAPI(
    title="Agentic Portfolio Risk Orchestrator",
    version="0.1.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def telemetry_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id", str(uuid4()))
    started_at = time.perf_counter()
    user_id = "anonymous"
    route_class = (
        "simulation"
        if "/simulate/" in request.url.path or request.url.path.endswith("/risk/simulate")
        else "workflow"
        if "/workflows/" in request.url.path
        else "alerts"
        if "/alerts" in request.url.path
        else "graph"
        if "/risk/" in request.url.path
        else "control"
    )
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    try:
        response = await call_next(request)
        return response
    except Exception:
        metrics.increment("request_errors_total")
        raise
    finally:
        latency_ms = (time.perf_counter() - started_at) * 1000
        metrics.increment("requests_total")
        metrics.observe_latency(latency_ms)
        if hasattr(request.state, "user_id"):
            user_id = request.state.user_id
        logger.info(
            "http_request",
            request_id=request_id,
            service="api-gateway",
            env=settings.app_env,
            method=request.method,
            path=request.url.path,
            user_id=user_id,
            route_class=route_class,
            latency_ms=round(latency_ms, 2),
        )


def get_orchestrator() -> OrchestratorService:
    return orchestrator


@app.get("/api/v1/health")
def health() -> dict[str, str]:
    return {"status": HealthStatus.OK.value, "environment": settings.app_env}


@app.get("/api/v1/metrics")
def get_metrics(
    _: AuthenticatedUser = Depends(
        require_roles(UserRole.PLATFORM_ENGINEER, UserRole.COMPLIANCE_AUDIT)
    ),
):
    return metrics.snapshot()


@app.get("/api/v1/risk/summary/{portfolio_id}")
def risk_summary(
    portfolio_id: str,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.PORTFOLIO_MANAGER,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
            UserRole.COMPLIANCE_AUDIT,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
    service: OrchestratorService = Depends(get_orchestrator),
):
    auth_service.authorize_portfolio(user, portfolio_id)
    return service.get_risk_summary(portfolio_id)


@app.post("/api/v1/risk/query")
def risk_query(
    request: RiskQueryRequest,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.PORTFOLIO_MANAGER,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
            UserRole.COMPLIANCE_AUDIT,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
    service: OrchestratorService = Depends(get_orchestrator),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    return service.query(request)


@app.post("/api/v1/risk/run")
async def run_risk_in_background(
    request: RiskRunRequest,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    background_tasks.add_task(
        orchestrator.query,
        RiskQueryRequest(
            portfolio_id=request.portfolio_id,
            as_of=request.as_of,
            question=request.question,
            response_mode=request.response_mode,
        )
    )
    return {"status": "queued", "portfolio_id": request.portfolio_id}


@app.get("/api/v1/schedules")
def list_schedules(
    _: AuthenticatedUser = Depends(
        require_roles(UserRole.QUANT_DEVELOPER, UserRole.PLATFORM_ENGINEER)
    ),
):
    return scheduler_service.list_schedules()


@app.post("/api/v1/schedules")
async def create_schedule(
    request: ScheduleCreateRequest,
    user: AuthenticatedUser = Depends(
        require_roles(UserRole.QUANT_DEVELOPER, UserRole.PLATFORM_ENGINEER)
    ),
    auth_service: AuthService = Depends(get_auth_service),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    metrics.increment("schedules_created_total")
    return scheduler_service.create_schedule(request)


@app.delete("/api/v1/schedules/{schedule_id}")
def disable_schedule(
    schedule_id: str,
    _: AuthenticatedUser = Depends(
        require_roles(UserRole.QUANT_DEVELOPER, UserRole.PLATFORM_ENGINEER)
    ),
):
    schedule = scheduler_service.disable_schedule(UUID(schedule_id))
    if schedule is None:
        raise HTTPException(status_code=404, detail="Schedule not found")
    return schedule


@app.post("/api/v1/risk/simulate")
def simulate(
    request: SimulationRequest,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
    service: OrchestratorService = Depends(get_orchestrator),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    return service.simulate(request)


@app.post("/api/v1/simulate/var")
def simulate_var(
    request: SimulationRequest,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
    service: OrchestratorService = Depends(get_orchestrator),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    return service.simulate_var(request)


@app.post("/api/v1/simulate/cvar")
def simulate_cvar(
    request: SimulationRequest,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
    service: OrchestratorService = Depends(get_orchestrator),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    return service.simulate_cvar(request)


@app.post("/api/v1/simulate/stress")
def simulate_stress(
    request: SimulationRequest,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
    service: OrchestratorService = Depends(get_orchestrator),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    return service.simulate_stress(request)


@app.post("/api/v1/simulate/liquidity-runoff")
def simulate_liquidity_runoff(
    request: SimulationRequest,
    user: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
        )
    ),
    auth_service: AuthService = Depends(get_auth_service),
    service: OrchestratorService = Depends(get_orchestrator),
):
    auth_service.authorize_portfolio(user, request.portfolio_id)
    return service.simulate_liquidity_runoff(request)


@app.get("/api/v1/alerts")
def list_alerts(
    _: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.PORTFOLIO_MANAGER,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
            UserRole.COMPLIANCE_AUDIT,
        )
    ),
    service: OrchestratorService = Depends(get_orchestrator),
):
    return service.list_alerts()


@app.post("/api/v1/alerts/{alert_id}/ack")
def acknowledge_alert(
    alert_id: str,
    request: AlertActionRequest,
    _: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.PORTFOLIO_MANAGER,
            UserRole.PLATFORM_ENGINEER,
        )
    ),
    service: OrchestratorService = Depends(get_orchestrator),
):
    alert = service.acknowledge_alert(alert_id)
    if alert is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    metrics.increment("alerts_acknowledged_total")
    logger.info("alert_acknowledged", alert_id=alert_id, actor=request.actor)
    return alert


@app.get("/api/v1/workflows/{run_id}")
def workflow(
    run_id: str,
    _: AuthenticatedUser = Depends(
        require_roles(
            UserRole.RISK_ANALYST,
            UserRole.PORTFOLIO_MANAGER,
            UserRole.QUANT_DEVELOPER,
            UserRole.PLATFORM_ENGINEER,
            UserRole.COMPLIANCE_AUDIT,
        )
    ),
    service: OrchestratorService = Depends(get_orchestrator),
):
    result = service.get_workflow(run_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    return result


@app.post("/api/v1/ingestion/portfolio")
def ingest_portfolio(
    event: PortfolioIngestedEvent,
    _: AuthenticatedUser = Depends(
        require_roles(UserRole.QUANT_DEVELOPER, UserRole.PLATFORM_ENGINEER)
    ),
):
    return ingestion_service.handle_portfolio_event(event)


@app.post("/api/v1/ingestion/risk-run")
def ingest_risk_run(
    event: RiskRunRequestedEvent,
    _: AuthenticatedUser = Depends(
        require_roles(UserRole.QUANT_DEVELOPER, UserRole.PLATFORM_ENGINEER)
    ),
):
    return ingestion_service.handle_risk_run_request(event)


def run() -> None:
    uvicorn.run("apro_api_gateway.main:app", host="0.0.0.0", port=8000, reload=False)


if __name__ == "__main__":
    run()
