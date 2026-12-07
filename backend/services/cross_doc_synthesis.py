"""
Cross-Document Synthesis Service: Task 3.

Adds multi-document reasoning and synthesis capability.
Builds on unified retrieval to combine evidence across sources.
"""
import asyncio
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
from uuid import UUID

from core.logging import get_logger
from models.chunk import Chunk
from models.document import Document
from services.unified_retrieval import (
    get_unified_retrieval_service,
    UnifiedRetrievalService,
    UnifiedConfig,
    UnifiedContext,
    UnifiedResponse,
)
from ai.providers.ollama import get_llm_service, LLMService, LLMConfig, ChatMessage

logger = get_logger(__name__)


class QuestionType(str, Enum):
    """Classification of question types for synthesis strategy."""
    SINGLE_SOURCE = "single_source"       # One document likely sufficient
    MULTI_SOURCE = "multi_source"         # Multiple documents needed
    COMPARISON = "comparison"             # Compare X vs Y across docs
    AGGREGATION = "aggregation"           # Summarize all info about X
    RELATIONAL = "relational"             # How are A and B related
    TIMELINE = "timeline"                 # Chronological synthesis


@dataclass
class EvidencePiece:
    """A single piece of evidence from a document."""
    document_id: UUID
    document_name: str
    chunk_index: int
    content: str
    score: float
    source_type: str  # "chunk" or "entity"
    entity_name: Optional[str] = None
    entity_type: Optional[str] = None


@dataclass
class SynthesisPlan:
    """Plan for how to answer a multi-document question."""
    question_type: QuestionType
    target_entities: list[str]  # Key entities to track across docs
    requires_comparison: bool
    requires_aggregation: bool
    requires_temporal: bool
    suggested_sources: int  # How many documents to pull from


@dataclass
class SynthesizedAnswer:
    """Final synthesized answer with full provenance."""
    answer: str
    question_type: QuestionType
    evidence: list[EvidencePiece]
    citations: list[dict]  # Formatted for UI
    synthesis_method: str  # "llm" or "native"
    tokens_used: int
    retrieval_latency_ms: float
    synthesis_latency_ms: float
    total_latency_ms: float


@dataclass
class SynthesisConfig:
    """Configuration for cross-document synthesis."""
    # Retrieval
    vector_search_type: str = "hybrid"
    max_documents: int = 5
    max_chunks_per_doc: int = 3
    max_total_chunks: int = 10
    max_graph_entities: int = 15

    # Synthesis
    enable_llm_synthesis: bool = True
    synthesis_temperature: float = 0.3  # Lower for factual synthesis
    max_synthesis_tokens: int = 1500

    # Question classification
    multi_doc_threshold: float = 0.6  # Min score to trigger multi-doc mode
    min_sources_for_multi: int = 2


# ── Question Classification ────────────────────────────────────────────────

_MULTI_DOC_KEYWORDS = {
    "comparison": ["compare", "versus", "vs", "difference", "similar", "contrast", "better", "worse"],
    "aggregation": ["all", "everything", "summarize", "overview", "summary", "list", "what are", "which", "across", "entire", "whole", "stack", "technologies", "tech stack", "architecture", "system"],
    "relational": ["relate", "connect", "relationship", "between", "linked", "depends", "impact", "affect", "flow", "data flow", "how does", "works", "end to end", "end-to-end", "endtoend"],
    "timeline": ["when", "timeline", "history", "chronological", "sequence", "evolution", "progress", "over time", "evolved", "pipeline", "deployment"],
}

_SINGLE_DOC_INDICATORS = [
    "in this document", "in the file", "this pdf", "that document",
    "page", "section", "chapter", "specific"
]


def classify_question(query: str) -> tuple[QuestionType, float]:
    """
    Classify question type and confidence.

    Returns (question_type, confidence_score)
    """
    query_lower = query.lower()

    # Check for single-doc indicators first
    for indicator in _SINGLE_DOC_INDICATORS:
        if indicator in query_lower:
            return QuestionType.SINGLE_SOURCE, 0.8

    # Check multi-doc patterns
    scores = {}
    for qtype, keywords in _MULTI_DOC_KEYWORDS.items():
        matches = sum(1 for kw in keywords if kw in query_lower)
        if matches > 0:
            scores[qtype] = matches / len(keywords)

    if not scores:
        # Default to single source if no strong signals
        return QuestionType.SINGLE_SOURCE, 0.5

    # Get highest scoring type
    best_type = max(scores, key=scores.get)
    confidence = scores[best_type]

    type_map = {
        "comparison": QuestionType.COMPARISON,
        "aggregation": QuestionType.AGGREGATION,
        "relational": QuestionType.RELATIONAL,
        "timeline": QuestionType.TIMELINE,
    }

    return type_map.get(best_type, QuestionType.MULTI_SOURCE), confidence


def extract_target_entities(query: str, unified_context: UnifiedContext) -> list[str]:
    """Extract key entities from query that should be tracked across documents."""
    query_lower = query.lower()
    entities = []

    # Check graph entities first (higher confidence)
    for entity in unified_context.graph.entities:
        if entity["name"].lower() in query_lower:
            entities.append(entity["name"])

    # Check document chunks for proper nouns that appear in query
    for chunk in unified_context.chunks:
        # Simple extraction: capitalized words in query that appear in chunk
        words = query.split()
        for word in words:
            if word[0].isupper() and len(word) > 2 and word.lower() in chunk.chunk.content.lower():
                if word not in entities:
                    entities.append(word)

    return entities[:5]  # Limit


# ── Evidence Collection ────────────────────────────────────────────────

def collect_evidence(unified_response: UnifiedResponse, max_per_doc: int = 3) -> list[EvidencePiece]:
    """
    Collect and organize evidence from unified response by document.

    Groups chunks by document to enable cross-document synthesis.
    """
    evidence = []

    # Group chunks by document
    chunks_by_doc: dict[UUID, list] = {}
    for chunk_result in unified_response.context.chunks:
        doc_id = chunk_result.document.id
        if doc_id not in chunks_by_doc:
            chunks_by_doc[doc_id] = []
        chunks_by_doc[doc_id].append(chunk_result)

    # Take top chunks per document
    for doc_id, chunks in chunks_by_doc.items():
        chunks.sort(key=lambda c: c.score, reverse=True)
        for chunk in chunks[:max_per_doc]:
            evidence.append(EvidencePiece(
                document_id=doc_id,
                document_name=chunk.document.original_filename,
                chunk_index=chunk.chunk.chunk_index,
                content=chunk.chunk.content,
                score=chunk.score,
                source_type="chunk",
            ))

    # Add graph entities as evidence
    for entity in unified_response.context.graph.entities:
        evidence.append(EvidencePiece(
            document_id=UUID(int=0),  # Graph entities span docs
            document_name="Knowledge Graph",
            chunk_index=-1,
            content=f"{entity['name']} ({entity['type']})",
            score=entity.get("confidence", 0.5),
            source_type="entity",
            entity_name=entity["name"],
            entity_type=entity["type"],
        ))

    # Add relationships as evidence
    for rel in unified_response.context.graph.relationships:
        src = next((e for e in unified_response.context.graph.entities if e["id"] == rel["source"]), None)
        tgt = next((e for e in unified_response.context.graph.entities if e["id"] == rel["target"]), None)
        if src and tgt:
            evidence.append(EvidencePiece(
                document_id=UUID(int=0),
                document_name="Knowledge Graph",
                chunk_index=-1,
                content=f"{src['name']} --{rel['type']}--> {tgt['name']}",
                score=rel.get("confidence", 0.5),
                source_type="entity",
                entity_name=f"{src['name']}->{tgt['name']}",
                entity_type="relationship",
            ))

    return evidence


def organize_evidence_by_document(evidence: list[EvidencePiece]) -> dict[str, list[EvidencePiece]]:
    """Group evidence by document for synthesis."""
    by_doc: dict[str, list[EvidencePiece]] = {}
    for piece in evidence:
        key = piece.document_name
        if key not in by_doc:
            by_doc[key] = []
        by_doc[key].append(piece)
    return by_doc


# ── Structured Synthesis (No LLM) ────────────────────────────────────────

def synthesize_structured(
    query: str,
    question_type: QuestionType,
    evidence: list[EvidencePiece],
    target_entities: list[str],
) -> tuple[str, list[dict]]:
    """
    Produce a structured multi-source answer without LLM.

    Uses templates based on question type.
    """
    by_doc = organize_evidence_by_document(evidence)
    citations = []
    document_groups = {
        name: pieces
        for name, pieces in by_doc.items()
        if name != "Knowledge Graph" and pieces
    }

    if not document_groups and not by_doc.get("Knowledge Graph"):
        return (
            "I couldn't find supporting information for this question in the current workspace. "
            "Add or process relevant documents, then try again.",
            [],
        )

    def format_chunk(piece: EvidencePiece, limit: int) -> str:
        content = piece.content.strip()
        excerpt = content[:limit].rstrip()
        if len(content) > limit:
            excerpt += "..."
        return f"  - {excerpt} [Chunk {piece.chunk_index}]"

    def cite_chunk(piece: EvidencePiece) -> None:
        citations.append({
            "type": "document",
            "document": piece.document_name,
            "chunk_index": piece.chunk_index,
            "score": round(piece.score, 3),
        })

    parts = [f"**Question:** {query}\n"]

    if question_type == QuestionType.COMPARISON:
        parts.append("**Comparison across documents:**\n")
        for doc_name, pieces in document_groups.items():
            parts.append(f"\n**{doc_name}:**")
            for p in pieces[:2]:  # Top 2 pieces per doc
                parts.append(format_chunk(p, 300))
                cite_chunk(p)

    elif question_type == QuestionType.AGGREGATION:
        parts.append("**Aggregated information from multiple sources:**\n")
        for doc_name, pieces in document_groups.items():
            parts.append(f"\n**{doc_name}:**")
            for p in pieces[:3]:
                parts.append(format_chunk(p, 250))
                cite_chunk(p)

    elif question_type == QuestionType.RELATIONAL:
        parts.append("**Relationships and connections found:**\n")
        # Prioritize graph relationships
        kg_pieces = by_doc.get("Knowledge Graph", [])
        if kg_pieces:
            parts.append("\n**Knowledge Graph:**")
            for p in kg_pieces[:5]:
                parts.append(f"  - {p.content}")
                citations.append({
                    "type": "entity",
                    "name": p.entity_name,
                    "entity_type": p.entity_type,
                    "score": round(p.score, 3),
                })
        for doc_name, pieces in document_groups.items():
            parts.append(f"\n**{doc_name}:**")
            for p in pieces[:2]:
                parts.append(format_chunk(p, 250))
                cite_chunk(p)

    elif question_type == QuestionType.TIMELINE:
        parts.append("**Timeline / chronological information:**\n")
        for doc_name, pieces in document_groups.items():
            parts.append(f"\n**{doc_name}:**")
            for p in pieces[:3]:
                parts.append(format_chunk(p, 250))
                cite_chunk(p)

    elif question_type == QuestionType.SINGLE_SOURCE:
        parts.append("**Relevant findings:**\n")
        for doc_name, pieces in document_groups.items():
            parts.append(f"\n**{doc_name}:**")
            for p in pieces[:3]:
                parts.append(format_chunk(p, 300))
                cite_chunk(p)

    else:  # MULTI_SOURCE or fallback
        parts.append("**Information from multiple sources:**\n")
        for doc_name, pieces in document_groups.items():
            parts.append(f"\n**{doc_name}:**")
            for p in pieces[:2]:
                parts.append(format_chunk(p, 250))
                cite_chunk(p)

    if question_type != QuestionType.RELATIONAL:
        graph_pieces = by_doc.get("Knowledge Graph", [])
        if graph_pieces:
            parts.append("\n**Knowledge graph facts:**")
            for piece in graph_pieces[:5]:
                parts.append(f"  - {piece.content} [Entity: {piece.entity_name}]")
                citations.append({
                    "type": "entity",
                    "name": piece.entity_name,
                    "entity_type": piece.entity_type,
                    "score": round(piece.score, 3),
                })

    # Add source summary
    doc_count = len(document_groups)
    parts.append(f"\n\n*Sources: {doc_count} documents consulted*")

    return "\n".join(parts), citations


# ── LLM Synthesis ────────────────────────────────────────────────────────

_SYNTHESIS_SYSTEM_PROMPT = """You are NexusAI, a personal intelligence assistant specialized in cross-document synthesis.

Your task: Combine information from MULTIPLE DOCUMENTS to answer the user's question.

Rules:
1. USE ONLY the provided evidence from the user's documents and knowledge graph.
2. SYNTHESIZE - do not just list. Compare, contrast, connect, and aggregate.
3. CITE every claim with [Document: name, Chunk: N] or [Entity: name].
4. If sources contradict, note the discrepancy.
5. If information is missing, say so clearly.
6. Structure your answer with clear sections when appropriate.
7. Be concise but complete.

Output format:
- Answer with inline citations
- Brief source summary at the end"""

_SYNTHESIS_TEMPLATES = {
    QuestionType.COMPARISON: """Compare and contrast the information across sources. Structure as:
- What Source A says
- What Source B says  
- Key similarities/differences
- Conclusion""",

    QuestionType.AGGREGATION: """Aggregate all relevant information. Structure as:
- Consolidated summary
- Details grouped by theme/topic
- Source attribution for each point""",

    QuestionType.RELATIONAL: """Explain the relationships/connections. Structure as:
- Direct relationships from knowledge graph
- Supporting evidence from documents
- How the pieces connect""",

    QuestionType.TIMELINE: """Present chronological synthesis. Structure as:
- Timeline of events/developments
- Sources for each timepoint
- Evolution or progression""",

    QuestionType.MULTI_SOURCE: """Synthesize across sources. Structure as:
- Key findings from each source
- Common themes
- Unique information per source""",
}

_RELATIONAL_LLM_MARKERS = (
    "between", "relationship", "relate", "connect", "linked", "depends",
    "impact", "affect", "data flow", "end-to-end", "end to end", "across",
)


def should_use_optional_llm(query: str, question_type: QuestionType) -> bool:
    """Reserve Ollama generation for explicitly multi-source or relational work."""
    if question_type == QuestionType.SINGLE_SOURCE:
        return False
    if question_type == QuestionType.RELATIONAL:
        query_lower = query.lower()
        return any(marker in query_lower for marker in _RELATIONAL_LLM_MARKERS)
    return True


async def synthesize_with_llm(
    query: str,
    question_type: QuestionType,
    evidence: list[EvidencePiece],
    target_entities: list[str],
    llm_service: LLMService,
    config: SynthesisConfig,
) -> tuple[str, list[dict], int]:
    """
    Use LLM to synthesize a high-quality cross-document answer.

    Returns: (answer, citations, tokens_used)
    """
    # Build evidence text grouped by document
    by_doc = organize_evidence_by_document(evidence)

    evidence_parts = []
    citations = []

    for doc_name, pieces in by_doc.items():
        if doc_name == "Knowledge Graph":
            evidence_parts.append("=== KNOWLEDGE GRAPH ===")
            for p in pieces[:8]:
                evidence_parts.append(f"  {p.content}")
                citations.append({
                    "type": "entity",
                    "name": p.entity_name,
                    "entity_type": p.entity_type,
                    "score": round(p.score, 3),
                })
        else:
            evidence_parts.append(f"=== DOCUMENT: {doc_name} ===")
            for p in pieces[:config.max_chunks_per_doc]:
                evidence_parts.append(
                    f"[Chunk {p.chunk_index}, Score: {p.score:.2f}]\n{p.content}"
                )
                citations.append({
                    "type": "document",
                    "document": doc_name,
                    "chunk_index": p.chunk_index,
                    "score": round(p.score, 3),
                })

    evidence_text = "\n\n".join(evidence_parts)

    # Build messages
    template = _SYNTHESIS_TEMPLATES.get(question_type, _SYNTHESIS_TEMPLATES[QuestionType.MULTI_SOURCE])

    messages = [
        ChatMessage(role="system", content=_SYNTHESIS_SYSTEM_PROMPT),
        ChatMessage(role="system", content=f"EVIDENCE FROM {len(by_doc)} SOURCES:\n{evidence_text}"),
        ChatMessage(
            role="user",
            content=f"""Question: {query}

Question type: {question_type.value}
Key entities to track: {', '.join(target_entities) if target_entities else 'None specified'}

Synthesis guidance: {template}

Provide a synthesized answer with inline citations like [Document: name, Chunk: N] or [Entity: name]."""
        ),
    ]

    llm_config = LLMConfig(
        temperature=config.synthesis_temperature,
        max_tokens=config.max_synthesis_tokens,
    )

    response = await llm_service.chat(messages, llm_config)

    return response.content, citations, response.tokens_prompt + response.tokens_completion


# ── Main Synthesis Service ──────────────────────────────────────────────

class CrossDocumentSynthesisService:
    """
    Cross-document synthesis service.

    Pipeline:
    1. Classify question type
    2. Retrieve unified context (vector + graph)
    3. Collect and organize evidence
    4. Synthesize answer (LLM or structured fallback)
    5. Return answer with full provenance
    """

    def __init__(
        self,
        unified_retrieval: Optional[UnifiedRetrievalService] = None,
        llm_service: Optional[LLMService] = None,
        config: Optional[SynthesisConfig] = None,
    ):
        self.unified_retrieval = unified_retrieval or get_unified_retrieval_service()
        self.llm_service = llm_service or get_llm_service()
        self.config = config or SynthesisConfig()

    async def synthesize(
        self,
        query: str,
        workspace_id: UUID,
        document_ids: Optional[list[UUID]] = None,
        config: Optional[SynthesisConfig] = None,
    ) -> SynthesizedAnswer:
        """
        Synthesize a cross-document answer.

        Args:
            query: User's question
            workspace_id: Workspace to search in
            document_ids: Optional document filter
            config: Optional config override

        Returns:
            SynthesizedAnswer with answer, evidence, and citations
        """
        cfg = config or self.config
        total_start = time.perf_counter()

        # Step 1: Classify question
        question_type, confidence = classify_question(query)

        # If low confidence and single-source indicators, use simpler retrieval
        if question_type == QuestionType.SINGLE_SOURCE and confidence > 0.7:
            # Could delegate to simpler path, but continue for consistency
            pass

        # Step 2: Unified retrieval (vector + graph)
        retrieval_start = time.perf_counter()
        unified_cfg = UnifiedConfig(
            vector_search_type=cfg.vector_search_type,
            max_chunks=cfg.max_total_chunks,
            max_graph_entities=cfg.max_graph_entities,
            vector_limit=cfg.max_total_chunks * 2,
            graph_entity_limit=cfg.max_graph_entities * 2,
            graph_edge_limit=cfg.max_graph_entities * 3,
        )
        unified_response = await self.unified_retrieval.retrieve(
            query=query,
            workspace_id=workspace_id,
            document_ids=document_ids,
            config=unified_cfg,
        )
        retrieval_latency = (time.perf_counter() - retrieval_start) * 1000

        # Step 3: Collect evidence
        evidence = collect_evidence(unified_response, max_per_doc=cfg.max_chunks_per_doc)

        # Check if we have enough sources for multi-doc synthesis
        doc_names = set(e.document_name for e in evidence if e.source_type == "chunk")
        if len(doc_names) < cfg.min_sources_for_multi and question_type != QuestionType.SINGLE_SOURCE:
            # Not enough diverse sources, but continue anyway
            pass

        # Step 4: Extract target entities
        target_entities = extract_target_entities(query, unified_response.context)

        # Step 5: Synthesize
        synthesis_start = time.perf_counter()

        llm_available = False
        if cfg.enable_llm_synthesis and should_use_optional_llm(query, question_type):
            try:
                health = await asyncio.wait_for(self.llm_service.health_check(), timeout=3.0)
                llm_available = health.get("healthy", False)
            except Exception as exc:
                logger.info("optional_llm_unavailable: %s", exc)

        if llm_available:
            try:
                answer, citations, tokens = await synthesize_with_llm(
                    query=query,
                    question_type=question_type,
                    evidence=evidence,
                    target_entities=target_entities,
                    llm_service=self.llm_service,
                    config=cfg,
                )
                synthesis_method = "llm"
            except Exception as exc:
                logger.warning("optional_llm_synthesis_failed_using_native: %s", exc)
                answer, citations = synthesize_structured(
                    query=query,
                    question_type=question_type,
                    evidence=evidence,
                    target_entities=target_entities,
                )
                tokens = 0
                synthesis_method = "native"
        else:
            answer, citations = synthesize_structured(
                query=query,
                question_type=question_type,
                evidence=evidence,
                target_entities=target_entities,
            )
            tokens = 0
            synthesis_method = "native"

        synthesis_latency = (time.perf_counter() - synthesis_start) * 1000
        total_latency = (time.perf_counter() - total_start) * 1000

        logger.info(
            "cross_doc_synthesis_completed",
            workspace_id=str(workspace_id),
            query=query[:50],
            question_type=question_type.value,
            confidence=round(confidence, 2),
            sources=len(doc_names),
            evidence_pieces=len(evidence),
            synthesis_method=synthesis_method,
            total_latency_ms=round(total_latency, 2),
        )

        return SynthesizedAnswer(
            answer=answer,
            question_type=question_type,
            evidence=evidence,
            citations=citations,
            synthesis_method=synthesis_method,
            tokens_used=tokens,
            retrieval_latency_ms=retrieval_latency,
            synthesis_latency_ms=synthesis_latency,
            total_latency_ms=total_latency,
        )

    async def stream_synthesize(
        self,
        query: str,
        workspace_id: UUID,
        document_ids: Optional[list[UUID]] = None,
        config: Optional[SynthesisConfig] = None,
    ):
        """
        Stream synthesis response (for LLM path).

        Note: Retrieval is non-streaming; only generation streams.
        """
        cfg = config or self.config

        # Run retrieval and synthesis planning (non-streaming)
        question_type, confidence = classify_question(query)
        unified_cfg = UnifiedConfig(
            vector_search_type=cfg.vector_search_type,
            max_chunks=cfg.max_total_chunks,
            max_graph_entities=cfg.max_graph_entities,
        )
        unified_response = await self.unified_retrieval.retrieve(
            query=query,
            workspace_id=workspace_id,
            document_ids=document_ids,
            config=unified_cfg,
        )
        evidence = collect_evidence(unified_response, max_per_doc=cfg.max_chunks_per_doc)
        target_entities = extract_target_entities(query, unified_response.context)

        # Ollama is reserved for complex questions; native synthesis handles the rest.
        llm_available = False
        if cfg.enable_llm_synthesis and should_use_optional_llm(query, question_type):
            try:
                health = await asyncio.wait_for(self.llm_service.health_check(), timeout=3.0)
                llm_available = health.get("healthy", False)
            except Exception as exc:
                logger.info("optional_llm_unavailable_for_stream: %s", exc)

        if not (cfg.enable_llm_synthesis and llm_available):
            # Fallback to structured - yield all at once
            answer, citations = synthesize_structured(
                query=query,
                question_type=question_type,
                evidence=evidence,
                target_entities=target_entities,
            )
            yield {
                "content": answer,
                "done": True,
                "citations": citations,
                "question_type": question_type.value,
                "synthesis_method": "native",
            }
            return

        # Build streaming messages
        by_doc = organize_evidence_by_document(evidence)
        evidence_parts = []
        for doc_name, pieces in by_doc.items():
            if doc_name == "Knowledge Graph":
                evidence_parts.append("=== KNOWLEDGE GRAPH ===")
                for p in pieces[:8]:
                    evidence_parts.append(f"  {p.content}")
            else:
                evidence_parts.append(f"=== DOCUMENT: {doc_name} ===")
                for p in pieces[:cfg.max_chunks_per_doc]:
                    evidence_parts.append(
                        f"[Chunk {p.chunk_index}, Score: {p.score:.2f}]\n{p.content}"
                    )

        evidence_text = "\n\n".join(evidence_parts)
        template = _SYNTHESIS_TEMPLATES.get(question_type, _SYNTHESIS_TEMPLATES[QuestionType.MULTI_SOURCE])

        messages = [
            ChatMessage(role="system", content=_SYNTHESIS_SYSTEM_PROMPT),
            ChatMessage(role="system", content=f"EVIDENCE FROM {len(by_doc)} SOURCES:\n{evidence_text}"),
            ChatMessage(
                role="user",
                content=f"""Question: {query}
Question type: {question_type.value}
Key entities: {', '.join(target_entities) if target_entities else 'None'}
Synthesis guidance: {template}

Answer with inline citations."""
            ),
        ]

        llm_config = LLMConfig(
            temperature=cfg.synthesis_temperature,
            max_tokens=cfg.max_synthesis_tokens,
        )

        stream_started = False
        try:
            async for chunk in self.llm_service.stream_chat(messages, llm_config):
                stream_started = stream_started or bool(chunk.content)
                yield {
                    "content": chunk.content,
                    "done": chunk.done,
                    "question_type": question_type.value if not chunk.done else None,
                    "synthesis_method": "llm_stream" if not chunk.done else None,
                }
                if chunk.done:
                    yield {
                        "content": "",
                        "done": True,
                        "citations": [
                            {"type": "entity", "name": p.entity_name, "entity_type": p.entity_type}
                            for p in evidence if p.source_type == "entity" and p.entity_name
                        ] + [
                            {"type": "document", "document": p.document_name, "chunk_index": p.chunk_index}
                            for p in evidence if p.source_type == "chunk"
                        ],
                    }
                    return
        except Exception as exc:
            if stream_started:
                logger.warning("optional_llm_stream_failed_after_output: %s", exc)
                yield {
                    "content": "",
                    "done": True,
                    "error": "Optional Ollama generation failed after streaming began.",
                }
                return
            logger.warning("optional_llm_stream_failed_using_native: %s", exc)

        answer, citations = synthesize_structured(
            query=query,
            question_type=question_type,
            evidence=evidence,
            target_entities=target_entities,
        )
        yield {
            "content": answer,
            "done": True,
            "citations": citations,
            "question_type": question_type.value,
            "synthesis_method": "native",
        }


# Singleton instance
_cross_doc_synthesis_service: Optional[CrossDocumentSynthesisService] = None


def get_cross_doc_synthesis_service(
    unified_retrieval: Optional[UnifiedRetrievalService] = None,
    llm_service: Optional[LLMService] = None,
    config: Optional[SynthesisConfig] = None,
) -> CrossDocumentSynthesisService:
    """Get or create the global cross-document synthesis service instance."""
    global _cross_doc_synthesis_service
    if _cross_doc_synthesis_service is None:
        _cross_doc_synthesis_service = CrossDocumentSynthesisService(
            unified_retrieval, llm_service, config
        )
    return _cross_doc_synthesis_service