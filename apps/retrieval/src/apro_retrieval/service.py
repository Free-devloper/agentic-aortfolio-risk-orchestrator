from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from apro_contracts import EvidenceItem
from apro_shared.config import Settings, get_settings
from apro_shared.logging import get_logger
from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)


@dataclass
class KnowledgeDocument:
    document_id: str
    title: str
    section: str
    content: str
    approval_status: str = "approved"
    owner: str = "risk-policy"
    version: str = "v1"
    document_date: datetime = field(default_factory=lambda: datetime.now(UTC))


class RetrievalService:
    def __init__(
        self,
        documents: list[KnowledgeDocument] | None = None,
        settings: Settings | None = None,
    ):
        self.settings = settings or get_settings()
        self.logger = get_logger(__name__)
        self.collection_name = self.settings.qdrant_collection_name
        self.vector_size = 128
        self.client = self._build_client()
        self.documents = documents or [
            KnowledgeDocument(
                document_id="POL-17",
                title="Liquidity Escalation Policy",
                section="4.2",
                content=(
                    "Escalate when weighted days to liquidate exceed 3.0 days "
                    "or any single line item exceeds 5.0 days under stressed "
                    "assumptions."
                ),
            ),
            KnowledgeDocument(
                document_id="METH-09",
                title="Monte Carlo Methodology",
                section="2.1",
                content=(
                    "Daily VaR and CVaR must be based on deterministic portfolio "
                    "exposures and audited simulation seeds. Narrative output "
                    "must cite the resulting metrics."
                ),
            ),
            KnowledgeDocument(
                document_id="PLAY-03",
                title="Credit Deterioration Playbook",
                section="3.4",
                content=(
                    "Review issuer concentration, weighted rating drift, and "
                    "spread duration when credit metrics worsen materially "
                    "intraday."
                ),
            ),
        ]
        self._ensure_collection()
        self.upsert_documents(self.documents)

    def _build_client(self) -> QdrantClient:
        if self.settings.qdrant_url:
            try:
                client = QdrantClient(
                    url=self.settings.qdrant_url,
                    api_key=self.settings.qdrant_api_key,
                    timeout=2.0,
                    check_compatibility=False,
                )
                client.get_collections()
                self.logger.info("qdrant_remote_connected", url=self.settings.qdrant_url)
                return client
            except Exception as exc:
                self.logger.warning(
                    "qdrant_remote_unavailable",
                    url=self.settings.qdrant_url,
                    error=str(exc),
                )

        local_path = Path(self.settings.qdrant_local_path)
        local_path.mkdir(parents=True, exist_ok=True)
        self.logger.info("qdrant_local_enabled", path=str(local_path))
        return QdrantClient(path=str(local_path))

    def _ensure_collection(self) -> None:
        collections = self.client.get_collections().collections
        collection_names = {collection.name for collection in collections}
        if self.collection_name in collection_names:
            return
        self.client.create_collection(
            collection_name=self.collection_name,
            vectors_config=VectorParams(size=self.vector_size, distance=Distance.COSINE),
        )

    def _embed_text(self, text: str) -> list[float]:
        tokens = [token for token in text.lower().split() if token]
        counts = Counter(tokens)
        vector = [0.0] * self.vector_size
        for token, count in counts.items():
            vector[hash(token) % self.vector_size] += float(count)
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

    def upsert_documents(self, documents: list[KnowledgeDocument]) -> None:
        points = [
            PointStruct(
                id=str(uuid5(NAMESPACE_URL, document.document_id)),
                vector=self._embed_text(f"{document.title} {document.content}"),
                payload={
                    "document_id": document.document_id,
                    "title": document.title,
                    "section": document.section,
                    "content": document.content,
                    "approval_status": document.approval_status,
                    "owner": document.owner,
                    "version": document.version,
                    "document_date": document.document_date.isoformat(),
                },
            )
            for document in documents
        ]
        self.client.upsert(collection_name=self.collection_name, points=points)

    def _fallback_retrieve(self, query: str, top_k: int) -> list[KnowledgeDocument]:
        terms = {token.lower() for token in query.split() if len(token) > 3}
        scored = []
        for document in self.documents:
            if document.approval_status != "approved":
                continue
            score = sum(
                1
                for term in terms
                if term in document.content.lower() or term in document.title.lower()
            )
            if score:
                scored.append((score, document))
        scored.sort(key=lambda item: item[0], reverse=True)
        return [document for _, document in scored[:top_k]]

    def retrieve(self, query: str, top_k: int = 3) -> list[KnowledgeDocument]:
        try:
            results = self.client.search(
                collection_name=self.collection_name,
                query_vector=self._embed_text(query),
                query_filter=Filter(
                    must=[
                        FieldCondition(
                            key="approval_status",
                            match=MatchValue(value="approved"),
                        )
                    ]
                ),
                limit=top_k,
            )
            return [
                KnowledgeDocument(
                    document_id=result.payload["document_id"],
                    title=result.payload["title"],
                    section=result.payload["section"],
                    content=result.payload["content"],
                    approval_status=result.payload["approval_status"],
                    owner=result.payload["owner"],
                    version=result.payload["version"],
                    document_date=datetime.fromisoformat(result.payload["document_date"]),
                )
                for result in results
            ]
        except Exception as exc:
            self.logger.warning("qdrant_search_failed", error=str(exc))
            return self._fallback_retrieve(query, top_k)

    def build_evidence(self, query: str) -> list[EvidenceItem]:
        return [
            EvidenceItem(
                type="policy_doc",
                source=document.title,
                timestamp=document.document_date,
                document_id=document.document_id,
                section=document.section,
                excerpt=document.content,
            )
            for document in self.retrieve(query)
        ]
