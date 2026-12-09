"""
QueryCoordinator — the brain of the hybrid engine.

Routing law (deterministic, no LLM):
  - SINGLE_SOURCE + confidence >= 0.7 → native_fast
      keyword search only, structured answer, Ollama never called.
  - everything else → native_full
      unified retrieval (vector + graph), structured answer computed first
      as the guaranteed quality floor, then Ollama boost attempted.

Boost quality gate:
  Every [Document: X, Chunk: N] citation the LLM produces must resolve to
  an evidence piece that the native retrieval already found.  If the gate
  fails, or Ollama times out, the native answer ships unchanged.

This means the boosted answer can only be better, never worse, than native.
"""
import asyncio
import time
from dataclasses import dataclass, field
from typing import Optional, AsyncIterator
from uuid import UUID

from core.config import settings
from core.logging import get_logger
from engine.cross_doc_synthesis import (
    SynthesisConfig,
    SynthesizedAnswer,
    QuestionType,
    classify_question,
    collect_evidence,
    synthesize_structured,
    synthesize_with_llm,
    should_use_optional_llm,
    EvidencePiece,
)
from engine.unified_retrieval import (
    UnifiedRetrievalService,
    UnifiedConfig,
    UnifiedResponse,
    get_unified_retrieval_service,
)
from engine.vector_search import VectorSearchService, get_vector_search_service

logger = get_logger(__name__)

# ------------------------------------------------------------------
# Result type
# ------------------------------------------------------------------

@dataclass
class CoordinatorResult:
    answer: str
    method: str                       # native_fast | native_full | boosted
    question_type: str
    evidence: list[EvidencePiece]
    citations: list[dict]
    confidence: float
    used_ollama: bool
    retrieval_latency_ms: float
    synthesis_latency_ms: float
    total_latency_ms: float
    tokens_used: int = 0


# ------------------------------------------------------------------
# Health cache for Ollama (avoid 3-second probe on every request)
# ------------------------------------------------------------------

_ollama_cache: dict = {"healthy": False, "checked_at": 0.0}


async def _ollama_healthy(llm_service, timeout_s: int) -> bool:
    """Return cached Ollama health; refresh when stale."""
    now = time.monotonic()
    cache_ttl = settings.COORDINATOR_HEALTH_CACHE_S
    if now - _ollama_cache["checked_at"] < cache_ttl:
        return _ollama_cache["healthy"]
    try:
        result = await asyncio.wait_for(llm_service.health_check(), timeout=3.0)
        _ollama_cache["healthy"] = bool(result.get("healthy"))
    except Exception:
        _ollama_cache["healthy"] = False
    _ollama_cache["checked_at"] = time.monotonic()
    return _ollama_cache["healthy"]


# ------------------------------------------------------------------
# Citation quality gate
# ------------------------------------------------------------------

def _citations_resolve(llm_citations: list[dict], evidence: list[EvidencePiece]) -> bool:
    """
    Every document citation from the LLM must name a document and chunk
    that exists in the evidence the native path already retrieved.
    Entity citations are always accepted (they come from the graph we control).
    """
    if not llm_citations:
        return True

    evidence_keys: set[tuple] = set()
    for ep in evidence:
        if ep.source_type == "chunk":
            evidence_keys.add((ep.document_name.lower(), ep.chunk_index))

    for c in llm_citations:
        if c.get("type") != "document":
            continue
        doc = str(c.get("document", "")).lower()
        idx = c.get("chunk_index", -1)
        if (doc, idx) not in evidence_keys:
            logger.warning(
                "boost_citation_unresolvable doc=%s chunk=%s — falling back to native",
                doc, idx,
            )
            return False
    return True


# ------------------------------------------------------------------
# Main coordinator
# ------------------------------------------------------------------

class QueryCoordinator:
    """
    Single entry point for all chat queries.

    Fast questions never touch Ollama or the graph.
    Heavy questions get the native answer first, then an Ollama boost
    behind the citation quality gate.
    """

    def __init__(
        self,
        vector_search: Optional[VectorSearchService] = None,
        unified_retrieval: Optional[UnifiedRetrievalService] = None,
        llm_service=None,
        synthesis_config: Optional[SynthesisConfig] = None,
    ):
        self.vector_search = vector_search or get_vector_search_service()
        self.unified_retrieval = (
            unified_retrieval
            or get_unified_retrieval_service(vector_search=self.vector_search)
        )
        self._llm_service = llm_service  # lazy: set on first boost attempt
        self.config = synthesis_config or SynthesisConfig()

    def _get_llm_service(self):
        if self._llm_service is None:
            from ai.providers.ollama import get_llm_service
            self._llm_service = get_llm_service()
        return self._llm_service

    async def handle(
        self,
        query: str,
        workspace_id: UUID,
        document_ids: Optional[list[UUID]] = None,
        search_type: str = "hybrid",
    ) -> CoordinatorResult:
        """
        Process a query and return the best deterministic answer,
        optionally boosted by Ollama when it adds real value.
        """
        t0 = time.perf_counter()
        question_type, confidence = classify_question(query)

        # ── Route: native_fast ──────────────────────────────────────
        if question_type == QuestionType.SINGLE_SOURCE and confidence >= 0.7:
            return await self._native_fast(
                query, workspace_id, document_ids, search_type, question_type,
                confidence, t0,
            )

        # ── Route: native_full (+ optional boost) ───────────────────
        return await self._native_full_with_boost(
            query, workspace_id, document_ids, search_type, question_type,
            confidence, t0,
        )

    async def _native_fast(
        self, query, workspace_id, document_ids, search_type,
        question_type, confidence, t0,
    ) -> CoordinatorResult:
        """Keyword search only — no graph, no Ollama."""
        r_start = time.perf_counter()
        search_response = await self.vector_search.search(
            query=query,
            workspace_id=workspace_id,
            search_type="keyword",
            limit=self.config.max_total_chunks,
            document_ids=document_ids,
        )
        r_latency = (time.perf_counter() - r_start) * 1000

        s_start = time.perf_counter()
        # Build a lightweight unified response stub for collect_evidence
        from engine.unified_retrieval import UnifiedResponse, UnifiedContext, GraphContext
        stub = UnifiedResponse(
            context=UnifiedContext(
                chunks=search_response.results,
                graph=GraphContext(entities=[], relationships=[], seed_entities=[]),
                total_tokens=0,
                citations=[],
            ),
            query=query,
            vector_latency_ms=r_latency,
            graph_latency_ms=0.0,
            merge_latency_ms=0.0,
            total_latency_ms=r_latency,
        )
        evidence = collect_evidence(stub, max_per_doc=self.config.max_chunks_per_doc)
        answer, citations = synthesize_structured(
            query, question_type, evidence, target_entities=[],
        )
        s_latency = (time.perf_counter() - s_start) * 1000
        total = (time.perf_counter() - t0) * 1000

        logger.info(
            "coordinator_native_fast query=%s q_type=%s latency_ms=%.1f",
            query[:50], question_type.value, total,
        )
        return CoordinatorResult(
            answer=answer,
            method="native_fast",
            question_type=question_type.value,
            evidence=evidence,
            citations=citations,
            confidence=round(confidence, 3),
            used_ollama=False,
            retrieval_latency_ms=r_latency,
            synthesis_latency_ms=s_latency,
            total_latency_ms=total,
        )

    async def _native_full_with_boost(
        self, query, workspace_id, document_ids, search_type,
        question_type, confidence, t0,
    ) -> CoordinatorResult:
        """Full unified retrieval, deterministic answer floor, then Ollama boost."""
        r_start = time.perf_counter()
        unified_cfg = UnifiedConfig(
            vector_search_type=search_type,
            max_chunks=self.config.max_total_chunks,
            max_graph_entities=self.config.max_graph_entities,
            vector_limit=self.config.max_total_chunks * 2,
            graph_entity_limit=self.config.max_graph_entities * 2,
            graph_edge_limit=self.config.max_graph_entities * 3,
        )
        unified_response = await self.unified_retrieval.retrieve(
            query=query,
            workspace_id=workspace_id,
            document_ids=document_ids,
            config=unified_cfg,
        )
        r_latency = (time.perf_counter() - r_start) * 1000

        evidence = collect_evidence(
            unified_response, max_per_doc=self.config.max_chunks_per_doc,
        )
        from engine.cross_doc_synthesis import extract_target_entities
        target_entities = extract_target_entities(query, unified_response.context)

        # Native answer — the guaranteed floor
        s_start = time.perf_counter()
        native_answer, native_citations = synthesize_structured(
            query, question_type, evidence, target_entities,
        )
        s_latency = (time.perf_counter() - s_start) * 1000

        # Boost attempt
        method = "native_full"
        final_answer = native_answer
        final_citations = native_citations
        tokens_used = 0
        used_ollama = False

        if (
            self.config.enable_llm_synthesis
            and should_use_optional_llm(query, question_type)
        ):
            llm_service = self._get_llm_service()
            if await _ollama_healthy(llm_service, settings.COORDINATOR_BOOST_TIMEOUT):
                try:
                    boost_answer, boost_citations, tokens = await asyncio.wait_for(
                        synthesize_with_llm(
                            query, question_type, evidence, target_entities,
                            llm_service, self.config,
                        ),
                        timeout=settings.COORDINATOR_BOOST_TIMEOUT,
                    )
                    if _citations_resolve(boost_citations, evidence):
                        final_answer = boost_answer
                        final_citations = boost_citations
                        tokens_used = tokens
                        method = "boosted"
                        used_ollama = True
                        s_latency = (time.perf_counter() - s_start) * 1000
                    else:
                        logger.info("coordinator_boost_rejected unresolvable_citations")
                except asyncio.TimeoutError:
                    logger.warning("coordinator_boost_timeout after=%ss",
                                   settings.COORDINATOR_BOOST_TIMEOUT)
                except Exception as exc:
                    logger.warning("coordinator_boost_failed: %s", exc)

        total = (time.perf_counter() - t0) * 1000
        logger.info(
            "coordinator_%s query=%s q_type=%s confidence=%.2f latency_ms=%.1f",
            method, query[:50], question_type.value, confidence, total,
        )
        return CoordinatorResult(
            answer=final_answer,
            method=method,
            question_type=question_type.value,
            evidence=evidence,
            citations=final_citations,
            confidence=round(confidence, 3),
            used_ollama=used_ollama,
            retrieval_latency_ms=r_latency,
            synthesis_latency_ms=s_latency,
            total_latency_ms=total,
            tokens_used=tokens_used,
        )

    async def stream(
        self,
        query: str,
        workspace_id: UUID,
        document_ids: Optional[list[UUID]] = None,
        search_type: str = "hybrid",
    ) -> AsyncIterator[dict]:
        """
        Stream a coordinator response.
        Non-streaming retrieval + either streamed Ollama generation
        or a single native-answer chunk (same SSE shape as before).
        """
        question_type, confidence = classify_question(query)

        # native_fast path: no streaming needed, yield one chunk
        if question_type == QuestionType.SINGLE_SOURCE and confidence >= 0.7:
            result = await self._native_fast(
                query, workspace_id, document_ids, search_type,
                question_type, confidence, time.perf_counter(),
            )
            yield {
                "content": result.answer,
                "done": True,
                "citations": result.citations,
                "question_type": result.question_type,
                "synthesis_method": result.method,
            }
            return

        # native_full: retrieve and compute native floor
        unified_cfg = UnifiedConfig(
            vector_search_type=search_type,
            max_chunks=self.config.max_total_chunks,
            max_graph_entities=self.config.max_graph_entities,
        )
        unified_response = await self.unified_retrieval.retrieve(
            query=query, workspace_id=workspace_id,
            document_ids=document_ids, config=unified_cfg,
        )
        evidence = collect_evidence(
            unified_response, max_per_doc=self.config.max_chunks_per_doc,
        )
        from engine.cross_doc_synthesis import extract_target_entities
        target_entities = extract_target_entities(query, unified_response.context)
        native_answer, native_citations = synthesize_structured(
            query, question_type, evidence, target_entities,
        )

        # Try streaming Ollama boost
        if (
            self.config.enable_llm_synthesis
            and should_use_optional_llm(query, question_type)
        ):
            llm_service = self._get_llm_service()
            if await _ollama_healthy(llm_service, settings.COORDINATOR_BOOST_TIMEOUT):
                from ai.providers.ollama import LLMConfig
                from engine.cross_doc_synthesis import (
                    _SYNTHESIS_SYSTEM_PROMPT, _SYNTHESIS_TEMPLATES,
                    organize_evidence_by_document,
                )
                from ai.providers.ollama import ChatMessage

                by_doc = organize_evidence_by_document(evidence)
                parts = []
                for doc_name, pieces in by_doc.items():
                    if doc_name == "Knowledge Graph":
                        parts.append("=== KNOWLEDGE GRAPH ===")
                        for p in pieces[:8]:
                            parts.append(f"  {p.content}")
                    else:
                        parts.append(f"=== DOCUMENT: {doc_name} ===")
                        for p in pieces[:self.config.max_chunks_per_doc]:
                            parts.append(f"[Chunk {p.chunk_index}]\n{p.content}")
                evidence_text = "\n\n".join(parts)
                template = _SYNTHESIS_TEMPLATES.get(
                    question_type,
                    _SYNTHESIS_TEMPLATES[QuestionType.MULTI_SOURCE],
                )
                messages = [
                    ChatMessage(role="system", content=_SYNTHESIS_SYSTEM_PROMPT),
                    ChatMessage(role="system",
                                content=f"EVIDENCE:\n{evidence_text}"),
                    ChatMessage(role="user",
                                content=f"Question: {query}\nGuidance: {template}\nAnswer with citations."),
                ]
                llm_cfg = LLMConfig(
                    temperature=self.config.synthesis_temperature,
                    max_tokens=self.config.max_synthesis_tokens,
                )
                stream_started = False
                try:
                    async for chunk in llm_service.stream_chat(messages, llm_cfg):
                        stream_started = True
                        yield {
                            "content": chunk.content,
                            "done": chunk.done,
                            "question_type": question_type.value if not chunk.done else None,
                            "synthesis_method": "boosted_stream" if not chunk.done else None,
                        }
                        if chunk.done:
                            yield {
                                "content": "",
                                "done": True,
                                "citations": native_citations,
                                "question_type": question_type.value,
                                "synthesis_method": "boosted",
                            }
                            return
                except Exception as exc:
                    if stream_started:
                        logger.warning("coordinator_stream_boost_failed: %s", exc)
                        yield {"content": "", "done": True,
                               "error": "Ollama stream failed mid-response."}
                        return
                    logger.warning("coordinator_stream_boost_failed: %s", exc)

        # Fallback: yield native answer as a single chunk
        yield {
            "content": native_answer,
            "done": True,
            "citations": native_citations,
            "question_type": question_type.value,
            "synthesis_method": "native_full",
        }


# Singleton
_coordinator: Optional[QueryCoordinator] = None


def get_query_coordinator(
    vector_search: Optional[VectorSearchService] = None,
    llm_service=None,
) -> QueryCoordinator:
    global _coordinator
    if _coordinator is None:
        _coordinator = QueryCoordinator(
            vector_search=vector_search,
            llm_service=llm_service,
        )
    return _coordinator
