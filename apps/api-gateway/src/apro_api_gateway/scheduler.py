from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from uuid import UUID

from apro_contracts import RiskQueryRequest, ScheduleCreateRequest, ScheduleRecord
from apro_orchestrator import OrchestratorService
from apro_shared import MetricsRegistry, get_logger


class SchedulerService:
    def __init__(
        self,
        orchestrator: OrchestratorService,
        metrics: MetricsRegistry,
        enabled: bool = True,
    ):
        self.orchestrator = orchestrator
        self.metrics = metrics
        self.enabled = enabled
        self.logger = get_logger(__name__)
        self.schedules: dict[UUID, ScheduleRecord] = {}
        self.tasks: dict[UUID, asyncio.Task] = {}

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        for task in self.tasks.values():
            task.cancel()
        if self.tasks:
            await asyncio.gather(*self.tasks.values(), return_exceptions=True)
        self.tasks.clear()

    async def run_once(self, request: RiskQueryRequest) -> dict[str, str]:
        self.logger.info(
            "risk_run_background_started",
            portfolio_id=request.portfolio_id,
            as_of=request.as_of.isoformat(),
        )
        self.metrics.increment("background_runs_total")
        response = await asyncio.to_thread(self.orchestrator.query, request)
        self.logger.info(
            "risk_run_background_completed",
            portfolio_id=request.portfolio_id,
            workflow_run_id=str(response.workflow_run_id),
            route=response.route.value,
        )
        return {
            "status": "completed",
            "workflow_run_id": str(response.workflow_run_id),
        }

    async def _schedule_loop(self, schedule_id: UUID) -> None:
        while True:
            schedule = self.schedules.get(schedule_id)
            if schedule is None or not schedule.enabled:
                return
            await asyncio.to_thread(
                self.orchestrator.query,
                RiskQueryRequest(
                    portfolio_id=schedule.portfolio_id,
                    as_of=datetime.now(UTC),
                    question=schedule.question,
                    response_mode=schedule.response_mode,
                ),
            )
            schedule.last_run_at = datetime.now(UTC)
            self.metrics.increment("scheduled_runs_total")
            await asyncio.sleep(schedule.interval_seconds)

    def create_schedule(self, request: ScheduleCreateRequest) -> ScheduleRecord:
        schedule = ScheduleRecord(
            portfolio_id=request.portfolio_id,
            question=request.question,
            response_mode=request.response_mode,
            interval_seconds=request.interval_seconds,
            enabled=request.enabled,
            created_at=datetime.now(UTC),
        )
        self.schedules[schedule.schedule_id] = schedule
        if self.enabled and request.enabled:
            self.tasks[schedule.schedule_id] = asyncio.get_running_loop().create_task(
                self._schedule_loop(schedule.schedule_id)
            )
        return schedule

    def list_schedules(self) -> list[ScheduleRecord]:
        return list(self.schedules.values())

    def disable_schedule(self, schedule_id: UUID) -> ScheduleRecord | None:
        schedule = self.schedules.get(schedule_id)
        if schedule is None:
            return None
        schedule.enabled = False
        task = self.tasks.pop(schedule_id, None)
        if task is not None:
            task.cancel()
        return schedule
