from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from shutil import rmtree
from uuid import uuid4

from apro_contracts import (
    InstrumentIngestRecord,
    PortfolioIngestedEvent,
    PortfolioIngestRecord,
    PositionIngestRecord,
)
from apro_ingestion import IngestionService
from apro_retrieval import RetrievalService
from apro_shared import Settings, create_database


def test_retrieval_service_uses_local_qdrant() -> None:
    temp_dir = Path("data/test-artifacts") / f"qdrant-{uuid4()}"
    temp_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        qdrant_url="",
        qdrant_local_path=str(temp_dir),
        qdrant_collection_name="test_policy_documents",
    )
    try:
        service = RetrievalService(settings=settings)

        documents = service.retrieve("liquidity escalation policy thresholds", top_k=2)

        assert documents
        assert documents[0].document_id == "POL-17"
    finally:
        rmtree(temp_dir, ignore_errors=True)


def test_ingestion_service_persists_inline_snapshot() -> None:
    temp_dir = Path("data/test-artifacts")
    temp_dir.mkdir(parents=True, exist_ok=True)
    db_path = temp_dir / f"ingestion-{uuid4()}.db"
    database = create_database(f"sqlite+pysqlite:///{db_path}")
    database.create_all()
    service = IngestionService(database=database, settings=Settings(qdrant_url=""))
    now = datetime.now(UTC)
    event = PortfolioIngestedEvent(
        portfolio_id="PORT-INGEST",
        as_of=now,
        source_system="oms",
        source_version="test-v1",
        portfolio=PortfolioIngestRecord(
            id="PORT-INGEST",
            name="Ingested Portfolio",
            owner="Ops",
            mandate="Test mandate",
        ),
        instruments=[
            InstrumentIngestRecord(
                id="EQ-INGEST",
                asset_class="equity",
                sector="Technology",
                issuer="Issuer A",
                rating="AA",
                liquidity_bucket="high",
                metadata_json={"beta": 1.0, "volatility": 0.2, "adv": 1_000_000},
            )
        ],
        positions=[
            PositionIngestRecord(
                id="POS-INGEST-1",
                portfolio_id="PORT-INGEST",
                instrument_id="EQ-INGEST",
                quantity=10,
                price=100.0,
                market_value=1000.0,
            )
        ],
    )

    try:
        result = service.handle_portfolio_event(event)
        context = database.get_portfolio_context("PORT-INGEST")

        assert result["status"] == "ingested"
        assert context.portfolio.name == "Ingested Portfolio"
        assert len(context.positions) == 1
    finally:
        database.engine.dispose()
        db_path.unlink(missing_ok=True)
