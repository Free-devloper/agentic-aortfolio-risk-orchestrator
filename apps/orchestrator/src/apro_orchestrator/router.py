from __future__ import annotations

from apro_contracts import ResponseMode, RiskQueryRequest, RouteClass, RouteDecision


class RequestRouter:
    def classify(self, request: RiskQueryRequest) -> RouteDecision:
        question = request.question.lower()
        if request.response_mode == ResponseMode.METRICS_ONLY:
            return RouteDecision(
                route=RouteClass.SQL,
                reason="Metrics-only request",
                confidence=0.95,
            )
        if any(
            keyword in question
            for keyword in ["simulate", "stress", "var", "cvar", "monte carlo"]
        ):
            return RouteDecision(
                route=RouteClass.SIMULATION,
                reason="Simulation keywords detected",
                confidence=0.95,
            )
        if any(keyword in question for keyword in ["workflow", "health", "admin", "replay"]):
            return RouteDecision(
                route=RouteClass.CONTROL,
                reason="Control plane keyword detected",
                confidence=0.9,
            )
        if any(keyword in question for keyword in ["policy", "playbook", "methodology"]):
            return RouteDecision(
                route=RouteClass.VECTOR,
                reason="Knowledge retrieval requested",
                confidence=0.9,
            )
        if any(
            keyword in question
            for keyword in ["why", "cite", "threshold", "explain", "worsen"]
        ):
            return RouteDecision(
                route=RouteClass.GRAPH,
                reason="Grounded explanation requested",
                confidence=0.92,
            )
        return RouteDecision(
            route=RouteClass.GRAPH,
            reason="Default orchestrated route",
            confidence=0.75,
        )
