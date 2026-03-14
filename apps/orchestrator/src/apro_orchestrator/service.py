from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import Any, TypedDict
from uuid import UUID, uuid4

from apro_alerts import AlertService
from apro_contracts import (
    AgentExecutionRecord,
    EvidenceItem,
    ResponseMode,
    RiskQueryRequest,
    RiskQueryResponse,
    RiskRunResult,
    RiskSummary,
    RouteClass,
    RunType,
    SimulationRequest,
    SimulationResponse,
    TriggerType,
    WorkflowRun,
)
from apro_retrieval import RetrievalService
from apro_risk_engines import (
    compute_credit_risk,
    compute_equity_risk,
    compute_liquidity_risk,
    run_monte_carlo_simulation,
)
from apro_shared import CacheBackend, Database, OpenRouterClient, Settings, get_logger
from langgraph.graph import END, START, StateGraph

from apro_orchestrator.router import RequestRouter


class GraphState(TypedDict, total=False):
    request_id: str
    workflow_run_id: str
    portfolio_id: str
    question: str
    as_of: str
    response_mode: str
    route: str
    metrics: dict[str, float]
    evidence: list[dict[str, Any]]
    specialist_summaries: dict[str, str]
    summary: str
    confidence: float
    agent_runs: list[dict[str, Any]]


class OrchestratorService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        cache: CacheBackend,
        retrieval_service: RetrievalService,
        alert_service: AlertService,
    ):
        self.settings = settings
        self.database = database
        self.cache = cache
        self.retrieval_service = retrieval_service
        self.alert_service = alert_service
        self.router = RequestRouter()
        self.logger = get_logger(__name__)
        self.llm_client = OpenRouterClient(settings)
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(GraphState)
        graph.add_node("supervisor", self._supervisor_node)
        graph.add_node("specialists", self._specialists_node)
        graph.add_node("synthesis", self._synthesis_node)
        graph.add_node("validator", self._validator_node)
        graph.add_edge(START, "supervisor")
        graph.add_edge("supervisor", "specialists")
        graph.add_edge("specialists", "synthesis")
        graph.add_edge("synthesis", "validator")
        graph.add_edge("validator", END)
        return graph.compile()

    def _cache_key(self, request: RiskQueryRequest, route: RouteClass) -> str:
        normalized_question = " ".join(request.question.lower().split())
        normalized_hash = hash(
            (
                request.portfolio_id,
                request.as_of.isoformat(),
                route.value,
                request.response_mode.value,
                normalized_question,
            )
        )
        return (
            f"route:{request.portfolio_id}:{request.as_of.date()}:"
            f"{route.value}:{request.response_mode.value}:{normalized_hash}"
        )

    def _record_agent(
        self,
        node_name: str,
        started_at: float,
        status: str,
        model_used: str | None = None,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cache_hit: bool = False,
    ) -> dict[str, Any]:
        latency_ms = int((time.perf_counter() - started_at) * 1000)
        return {
            "node_name": node_name,
            "attempt": 1,
            "status": status,
            "latency_ms": latency_ms,
            "tokens_in": tokens_in,
            "tokens_out": tokens_out,
            "model_used": model_used,
            "cache_hit": cache_hit,
        }

    def _checkpoint(
        self,
        workflow_run_id: str,
        portfolio_id: str,
        route: str,
        started_at: str,
        status: str,
        state: dict[str, Any],
        summary: str | None = None,
        ended: bool = False,
    ) -> None:
        self.database.save_workflow(
            WorkflowRun(
                run_id=UUID(workflow_run_id),
                portfolio_id=portfolio_id,
                route=RouteClass(route),
                status=status,
                started_at=datetime.fromisoformat(started_at),
                ended_at=datetime.now(UTC) if ended else None,
                state=state,
                summary=summary,
            )
        )

    def _supervisor_node(self, state: GraphState) -> GraphState:
        started_at = time.perf_counter()
        updated_state = {
            "route": state["route"],
            "agent_runs": [self._record_agent("supervisor", started_at, "completed")],
        }
        self._checkpoint(
            workflow_run_id=state["workflow_run_id"],
            portfolio_id=state["portfolio_id"],
            route=state["route"],
            started_at=state["as_of"],
            status="supervised",
            state=updated_state,
        )
        return updated_state

    def _collect_portfolio_analysis(
        self,
        portfolio_id: str,
        question: str,
        as_of: datetime,
        paths: int | None = None,
    ) -> dict[str, Any]:
        context = self.database.get_portfolio_context(portfolio_id)
        equity = compute_equity_risk(context)
        credit = compute_credit_risk(context)
        liquidity = compute_liquidity_risk(context)
        simulation = run_monte_carlo_simulation(
            context,
            SimulationRequest(
                portfolio_id=portfolio_id,
                as_of=as_of,
                paths=paths or self.settings.simulation_default_paths,
            ),
        )
        metrics = {
            **equity.metrics,
            **credit.metrics,
            **liquidity.metrics,
            "var_95": simulation.var_by_confidence.get("95", 0.0),
            "cvar_95": simulation.cvar_by_confidence.get("95", 0.0),
            "var_99": simulation.var_by_confidence.get("99", 0.0),
            "cvar_99": simulation.cvar_by_confidence.get("99", 0.0),
            "stress_loss": simulation.stress_loss,
        }
        evidence = [
            *equity.evidence,
            *credit.evidence,
            *liquidity.evidence,
            *self.retrieval_service.build_evidence(question),
        ]
        specialist_summaries = {
            "equity": equity.summary,
            "credit": credit.summary,
            "liquidity": liquidity.summary,
        }
        return {
            "context": context,
            "metrics": metrics,
            "evidence": evidence,
            "specialist_summaries": specialist_summaries,
            "simulation": simulation,
        }

    def _specialists_node(self, state: GraphState) -> GraphState:
        started_at = time.perf_counter()
        analysis = self._collect_portfolio_analysis(
            portfolio_id=state["portfolio_id"],
            question=state["question"],
            as_of=datetime.fromisoformat(state["as_of"]),
        )
        updated_state = {
            "metrics": analysis["metrics"],
            "evidence": [
                item.model_dump(mode="json") for item in analysis["evidence"]
            ],
            "specialist_summaries": analysis["specialist_summaries"],
            "agent_runs": [
                *state.get("agent_runs", []),
                self._record_agent("specialists", started_at, "completed"),
            ],
        }
        self._checkpoint(
            workflow_run_id=state["workflow_run_id"],
            portfolio_id=state["portfolio_id"],
            route=state["route"],
            started_at=state["as_of"],
            status="specialists_completed",
            state=updated_state,
        )
        return updated_state

    def _build_fallback_summary(self, state: GraphState) -> str:
        metrics = state.get("metrics", {})
        specialist_summaries = state.get("specialist_summaries", {})
        return (
            f"{specialist_summaries.get('liquidity', '')} "
            f"{specialist_summaries.get('credit', '')} "
            f"{specialist_summaries.get('equity', '')} "
            f"Portfolio VaR 95 is {metrics.get('var_95', 0.0):,.2f} "
            f"and CVaR 95 is {metrics.get('cvar_95', 0.0):,.2f}."
        ).strip()

    def _build_llm_summary(self, state: GraphState) -> tuple[str, dict[str, Any]]:
        metrics = state.get("metrics", {})
        specialist_summaries = state.get("specialist_summaries", {})
        if not self.llm_client.enabled:
            return self._build_fallback_summary(state), {}

        system_prompt = (
            "You are a grounded portfolio risk synthesis assistant. "
            "Use only the provided metrics and evidence. Return compact JSON."
        )
        user_prompt = (
            f"Question: {state['question']}\n"
            f"Metrics: {metrics}\n"
            f"Specialists: {specialist_summaries}\n"
            f"Evidence: {state.get('evidence', [])}\n"
        )
        prompt_hash = self.llm_client.stable_hash(system_prompt + user_prompt)
        try:
            result = self.llm_client.complete_json(
                model=self.settings.synthesis_model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                response_schema={
                    "type": "object",
                    "properties": {"summary": {"type": "string"}},
                },
                max_tokens=self.settings.max_allowed_output_tokens,
            )
            response_hash = self.llm_client.stable_hash(result.raw_content)
            citations = [
                item
                for item in state.get("evidence", [])
                if item.get("document_id") or item.get("type") == "sql_metric"
            ]
            self.database.record_llm_audit(
                request_id=state["request_id"],
                model=result.model,
                provider=result.provider,
                prompt_hash=prompt_hash,
                response_hash=response_hash,
                citations_json=citations,
                hallucination_flags_json=[],
            )
            summary = str(result.payload.get("summary") or "").strip()
            if summary:
                return summary, {
                    "model_used": result.model,
                    "tokens_in": result.prompt_tokens,
                    "tokens_out": result.completion_tokens,
                }
        except Exception as exc:
            self.logger.warning("llm_synthesis_failed", error=str(exc))
            self.database.record_llm_audit(
                request_id=state["request_id"],
                model=self.settings.synthesis_model,
                provider="openrouter",
                prompt_hash=prompt_hash,
                response_hash=self.llm_client.stable_hash(str(exc)),
                citations_json=[],
                hallucination_flags_json=["fallback_to_template"],
            )
        return self._build_fallback_summary(state), {}

    def _synthesis_node(self, state: GraphState) -> GraphState:
        started_at = time.perf_counter()
        summary, llm_metadata = self._build_llm_summary(state)
        updated_state = {
            "summary": summary,
            "confidence": 0.93 if state.get("evidence") else 0.45,
            "agent_runs": [
                *state.get("agent_runs", []),
                self._record_agent(
                    "synthesis",
                    started_at,
                    "completed",
                    model_used=llm_metadata.get("model_used"),
                    tokens_in=llm_metadata.get("tokens_in", 0),
                    tokens_out=llm_metadata.get("tokens_out", 0),
                ),
            ],
        }
        self._checkpoint(
            workflow_run_id=state["workflow_run_id"],
            portfolio_id=state["portfolio_id"],
            route=state["route"],
            started_at=state["as_of"],
            status="synthesized",
            state={**state, **updated_state},
            summary=summary,
        )
        return updated_state

    def _validator_node(self, state: GraphState) -> GraphState:
        started_at = time.perf_counter()
        evidence = state.get("evidence", [])
        if self.settings.enable_grounded_only and not evidence:
            raise ValueError("Grounded-only mode requires evidence")
        summary = state.get("summary", "")
        if "cite" in state["question"].lower() and not any(
            item.get("document_id") for item in evidence
        ):
            summary = (
                f"{summary} Policy evidence was unavailable, so the answer is "
                "restricted to deterministic metrics."
            )
        updated_state = {
            "summary": summary,
            "agent_runs": [
                *state.get("agent_runs", []),
                self._record_agent("validator", started_at, "completed"),
            ],
        }
        self._checkpoint(
            workflow_run_id=state["workflow_run_id"],
            portfolio_id=state["portfolio_id"],
            route=state["route"],
            started_at=state["as_of"],
            status="validated",
            state={**state, **updated_state},
            summary=summary,
        )
        return updated_state

    def _persist_completed_execution(
        self,
        request: RiskQueryRequest,
        request_id: str,
        workflow_run_id: UUID,
        route: RouteClass,
        summary: str,
        metrics: dict[str, float],
        evidence: list[EvidenceItem],
        confidence: float,
        agent_runs: list[dict[str, Any]],
    ) -> RiskQueryResponse:
        response = RiskQueryResponse(
            request_id=UUID(request_id),
            route=route,
            portfolio_id=request.portfolio_id,
            as_of=request.as_of,
            summary=summary,
            metrics=metrics,
            evidence=evidence,
            confidence=confidence,
            workflow_run_id=workflow_run_id,
        )
        risk_run = RiskRunResult(
            run_id=workflow_run_id,
            portfolio_id=request.portfolio_id,
            run_type=RunType.QUERY,
            trigger_type=TriggerType.ON_DEMAND,
            status="completed",
            started_at=request.as_of,
            ended_at=datetime.now(UTC),
            summary=summary,
            metrics=metrics,
            evidence=evidence,
            agent_runs=[
                AgentExecutionRecord.model_validate(agent_record)
                for agent_record in agent_runs
            ],
        )
        self.database.save_risk_run(risk_run, route=route.value)
        self._checkpoint(
            workflow_run_id=str(workflow_run_id),
            portfolio_id=request.portfolio_id,
            route=route.value,
            started_at=request.as_of.isoformat(),
            status="completed",
            state={
                "metrics": metrics,
                "summary": summary,
                "confidence": confidence,
                "route": route.value,
            },
            summary=summary,
            ended=True,
        )
        alerts = self.alert_service.evaluate(request.portfolio_id, metrics)
        if alerts:
            self.database.save_alerts(alerts)
        return response

    def _run_sql_route(
        self,
        request: RiskQueryRequest,
        request_id: str,
        workflow_run_id: UUID,
        route: RouteClass,
    ) -> RiskQueryResponse:
        started_at = time.perf_counter()
        analysis = self._collect_portfolio_analysis(
            portfolio_id=request.portfolio_id,
            question=request.question,
            as_of=request.as_of,
        )
        summary = (
            f"Deterministic metrics response for {request.portfolio_id}. "
            f"VaR 95 is {analysis['metrics']['var_95']:,.2f}, "
            f"CVaR 95 is {analysis['metrics']['cvar_95']:,.2f}, "
            f"and weighted liquidity days are "
            f"{analysis['metrics']['liquidity_weighted_days_to_liquidate']:.2f}."
        )
        return self._persist_completed_execution(
            request=request,
            request_id=request_id,
            workflow_run_id=workflow_run_id,
            route=route,
            summary=summary,
            metrics=analysis["metrics"],
            evidence=analysis["evidence"][:3],
            confidence=0.98,
            agent_runs=[self._record_agent("sql_route", started_at, "completed")],
        )

    def _run_vector_route(
        self,
        request: RiskQueryRequest,
        request_id: str,
        workflow_run_id: UUID,
        route: RouteClass,
    ) -> RiskQueryResponse:
        started_at = time.perf_counter()
        evidence = self.retrieval_service.build_evidence(request.question)
        summary = " ".join(
            item.excerpt or ""
            for item in evidence[:3]
        ).strip() or "No approved policy evidence matched the request."
        return self._persist_completed_execution(
            request=request,
            request_id=request_id,
            workflow_run_id=workflow_run_id,
            route=route,
            summary=summary,
            metrics={},
            evidence=evidence,
            confidence=0.9 if evidence else 0.2,
            agent_runs=[self._record_agent("vector_route", started_at, "completed")],
        )

    def _run_simulation_route(
        self,
        request: RiskQueryRequest,
        request_id: str,
        workflow_run_id: UUID,
        route: RouteClass,
    ) -> RiskQueryResponse:
        started_at = time.perf_counter()
        simulation = self.simulate(
            SimulationRequest(
                portfolio_id=request.portfolio_id,
                as_of=request.as_of,
                paths=self.settings.simulation_default_paths,
            )
        )
        evidence = self.retrieval_service.build_evidence("Monte Carlo methodology policy")
        summary = (
            f"Simulation completed for {request.portfolio_id}. "
            f"VaR 95 is {simulation.var_by_confidence.get('95', 0.0):,.2f}, "
            f"CVaR 95 is {simulation.cvar_by_confidence.get('95', 0.0):,.2f}, "
            f"and stress loss is {simulation.stress_loss:,.2f}."
        )
        return self._persist_completed_execution(
            request=request,
            request_id=request_id,
            workflow_run_id=workflow_run_id,
            route=route,
            summary=summary,
            metrics={
                "var_95": simulation.var_by_confidence.get("95", 0.0),
                "cvar_95": simulation.cvar_by_confidence.get("95", 0.0),
                "var_99": simulation.var_by_confidence.get("99", 0.0),
                "cvar_99": simulation.cvar_by_confidence.get("99", 0.0),
                "stress_loss": simulation.stress_loss,
            },
            evidence=evidence,
            confidence=0.97,
            agent_runs=[self._record_agent("simulation_route", started_at, "completed")],
        )

    def _run_control_route(
        self,
        request: RiskQueryRequest,
        request_id: str,
        workflow_run_id: UUID,
        route: RouteClass,
    ) -> RiskQueryResponse:
        started_at = time.perf_counter()
        snapshot = self.database.control_plane_snapshot(request.portfolio_id)
        summary = (
            f"Control-plane snapshot for {request.portfolio_id}: "
            f"{snapshot['open_alert_count']} open alerts, "
            f"{snapshot['run_count']} recorded runs, "
            f"latest run status {snapshot['latest_run_status']} via "
            f"{snapshot['latest_route']}."
        )
        return self._persist_completed_execution(
            request=request,
            request_id=request_id,
            workflow_run_id=workflow_run_id,
            route=route,
            summary=summary,
            metrics={},
            evidence=[],
            confidence=0.99,
            agent_runs=[self._record_agent("control_route", started_at, "completed")],
        )

    def _run_graph_route(
        self,
        request: RiskQueryRequest,
        request_id: str,
        workflow_run_id: UUID,
        route: RouteClass,
    ) -> RiskQueryResponse:
        result_state = self.graph.invoke(
            GraphState(
                request_id=request_id,
                workflow_run_id=str(workflow_run_id),
                portfolio_id=request.portfolio_id,
                question=request.question,
                as_of=request.as_of.isoformat(),
                response_mode=request.response_mode.value,
                route=route.value,
            )
        )
        evidence = [
            EvidenceItem.model_validate(item)
            for item in result_state.get("evidence", [])
        ]
        return self._persist_completed_execution(
            request=request,
            request_id=request_id,
            workflow_run_id=workflow_run_id,
            route=route,
            summary=result_state["summary"],
            metrics=result_state.get("metrics", {}),
            evidence=evidence,
            confidence=float(result_state.get("confidence", 0.0)),
            agent_runs=result_state.get("agent_runs", []),
        )

    def get_risk_summary(self, portfolio_id: str) -> RiskSummary:
        now = datetime.now(UTC)
        request = RiskQueryRequest(
            portfolio_id=portfolio_id,
            as_of=now,
            question="Provide the latest unified portfolio risk view with citations.",
            response_mode=ResponseMode.GROUNDED_SUMMARY,
        )
        response = self.query(request)
        return RiskSummary(
            request_id=response.request_id,
            portfolio_id=response.portfolio_id,
            as_of=response.as_of,
            summary=response.summary,
            metrics=response.metrics,
            evidence=response.evidence,
            confidence=response.confidence,
            workflow_run_id=response.workflow_run_id or uuid4(),
        )

    def query(self, request: RiskQueryRequest) -> RiskQueryResponse:
        request_id = str(uuid4())
        route_decision = self.router.classify(request)
        self.database.record_route_audit(
            request_id=request_id,
            selected_path=route_decision.route.value,
            reason=route_decision.reason,
            confidence=route_decision.confidence,
        )

        cache_key = self._cache_key(request, route_decision.route)
        cached_response = self.cache.get(cache_key)
        if cached_response is not None:
            response = RiskQueryResponse.model_validate(cached_response)
            return response.model_copy(update={"route": RouteClass.CACHE})

        workflow_run_id = uuid4()
        if route_decision.route == RouteClass.SQL:
            response = self._run_sql_route(
                request,
                request_id=request_id,
                workflow_run_id=workflow_run_id,
                route=route_decision.route,
            )
        elif route_decision.route == RouteClass.VECTOR:
            response = self._run_vector_route(
                request,
                request_id=request_id,
                workflow_run_id=workflow_run_id,
                route=route_decision.route,
            )
        elif route_decision.route == RouteClass.SIMULATION:
            response = self._run_simulation_route(
                request,
                request_id=request_id,
                workflow_run_id=workflow_run_id,
                route=route_decision.route,
            )
        elif route_decision.route == RouteClass.CONTROL:
            response = self._run_control_route(
                request,
                request_id=request_id,
                workflow_run_id=workflow_run_id,
                route=route_decision.route,
            )
        else:
            response = self._run_graph_route(
                request,
                request_id=request_id,
                workflow_run_id=workflow_run_id,
                route=route_decision.route,
            )

        self.cache.set(
            cache_key,
            response.model_dump(mode="json"),
            self.settings.result_cache_ttl_seconds,
        )
        return response

    def simulate(self, request: SimulationRequest) -> SimulationResponse:
        context = self.database.get_portfolio_context(request.portfolio_id)
        return run_monte_carlo_simulation(context, request)

    def simulate_var(self, request: SimulationRequest) -> dict[str, float | str]:
        simulation = self.simulate(request)
        return {
            "portfolio_id": simulation.portfolio_id,
            "var_95": simulation.var_by_confidence.get("95", 0.0),
            "var_99": simulation.var_by_confidence.get("99", 0.0),
        }

    def simulate_cvar(self, request: SimulationRequest) -> dict[str, float | str]:
        simulation = self.simulate(request)
        return {
            "portfolio_id": simulation.portfolio_id,
            "cvar_95": simulation.cvar_by_confidence.get("95", 0.0),
            "cvar_99": simulation.cvar_by_confidence.get("99", 0.0),
        }

    def simulate_stress(self, request: SimulationRequest) -> dict[str, float | str]:
        simulation = self.simulate(request)
        return {
            "portfolio_id": simulation.portfolio_id,
            "stress_loss": simulation.stress_loss,
            "artifact_uri": simulation.artifact_uri,
        }

    def simulate_liquidity_runoff(
        self,
        request: SimulationRequest,
    ) -> dict[str, float | str]:
        analysis = self._collect_portfolio_analysis(
            portfolio_id=request.portfolio_id,
            question="liquidity runoff simulation",
            as_of=request.as_of,
            paths=request.paths,
        )
        return {
            "portfolio_id": request.portfolio_id,
            "weighted_days_to_liquidate": analysis["metrics"][
                "liquidity_weighted_days_to_liquidate"
            ],
            "max_days_to_liquidate": analysis["metrics"][
                "liquidity_max_days_to_liquidate"
            ],
        }

    def list_alerts(self):
        return self.database.list_alerts()

    def acknowledge_alert(self, alert_id: str):
        return self.database.acknowledge_alert(alert_id)

    def get_workflow(self, run_id: str):
        return self.database.get_workflow(run_id)
