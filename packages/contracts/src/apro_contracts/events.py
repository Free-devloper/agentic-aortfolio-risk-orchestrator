from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


class PortfolioIngestRecord(BaseModel):
    id: str
    name: str
    base_currency: str = "USD"
    owner: str
    mandate: str


class InstrumentIngestRecord(BaseModel):
    id: str
    asset_class: str
    sector: str
    issuer: str
    rating: str
    tenor: float | None = None
    liquidity_bucket: str
    metadata_json: dict = Field(default_factory=dict)


class PositionIngestRecord(BaseModel):
    id: str
    portfolio_id: str
    instrument_id: str
    quantity: float
    price: float
    market_value: float


class PortfolioIngestedEvent(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    portfolio_id: str
    as_of: datetime
    source_system: str
    source_version: str
    payload_uri: str | None = None
    portfolio: PortfolioIngestRecord | None = None
    instruments: list[InstrumentIngestRecord] = Field(default_factory=list)
    positions: list[PositionIngestRecord] = Field(default_factory=list)


class RiskRunRequestedEvent(BaseModel):
    event_id: UUID = Field(default_factory=uuid4)
    portfolio_id: str
    as_of: datetime
    trigger_type: str
    requested_by: str
