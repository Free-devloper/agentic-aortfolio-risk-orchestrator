from __future__ import annotations

import json
from collections.abc import Awaitable, Callable

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from apro_contracts import PortfolioIngestedEvent, RiskRunRequestedEvent
from apro_shared import Database, Settings, get_logger, get_settings


class IngestionService:
    def __init__(self, database: Database, settings: Settings | None = None):
        self.database = database
        self.settings = settings or get_settings()
        self.logger = get_logger(__name__)

    def handle_portfolio_event(self, event: PortfolioIngestedEvent) -> dict[str, int | str]:
        self.logger.info(
            "portfolio_ingested",
            portfolio_id=event.portfolio_id,
            source_system=event.source_system,
            source_version=event.source_version,
            payload_uri=event.payload_uri,
        )
        if event.portfolio is None or not event.instruments or not event.positions:
            return {
                "status": "accepted",
                "portfolio_id": event.portfolio_id,
                "message": "No inline snapshot supplied; external payload fetch not implemented.",
            }
        result = self.database.ingest_portfolio_snapshot(
            portfolio=event.portfolio.model_dump(mode="json"),
            instruments=[item.model_dump(mode="json") for item in event.instruments],
            positions=[item.model_dump(mode="json") for item in event.positions],
            as_of=event.as_of,
            source_version=event.source_version,
        )
        return {"status": "ingested", **result}

    def handle_risk_run_request(self, event: RiskRunRequestedEvent) -> dict[str, str]:
        self.logger.info(
            "risk_run_requested",
            portfolio_id=event.portfolio_id,
            trigger_type=event.trigger_type,
            requested_by=event.requested_by,
        )
        return {"status": "queued", "portfolio_id": event.portfolio_id}

    async def publish_portfolio_event(self, event: PortfolioIngestedEvent) -> None:
        producer = AIOKafkaProducer(
            bootstrap_servers=self.settings.kafka_bootstrap_servers,
            value_serializer=lambda payload: json.dumps(payload).encode("utf-8"),
        )
        await producer.start()
        try:
            await producer.send_and_wait(
                self.settings.kafka_portfolio_topic,
                event.model_dump(mode="json"),
            )
        finally:
            await producer.stop()

    async def publish_risk_run_request(self, event: RiskRunRequestedEvent) -> None:
        producer = AIOKafkaProducer(
            bootstrap_servers=self.settings.kafka_bootstrap_servers,
            value_serializer=lambda payload: json.dumps(payload).encode("utf-8"),
        )
        await producer.start()
        try:
            await producer.send_and_wait(
                self.settings.kafka_risk_run_topic,
                event.model_dump(mode="json"),
            )
        finally:
            await producer.stop()

    async def consume(
        self,
        topic: str,
        handler: Callable[[dict], Awaitable[None]] | Callable[[dict], None],
    ) -> None:
        consumer = AIOKafkaConsumer(
            topic,
            bootstrap_servers=self.settings.kafka_bootstrap_servers,
            group_id=self.settings.kafka_group_id,
            value_deserializer=lambda payload: json.loads(payload.decode("utf-8")),
        )
        await consumer.start()
        try:
            async for message in consumer:
                result = handler(message.value)
                if isinstance(result, Awaitable):
                    await result
        finally:
            await consumer.stop()
