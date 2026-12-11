"""
Document Agent — answers questions from indexed workspace documents.

This is the primary agent. It uses the unified retrieval service
(vector search + knowledge graph) and cross-document synthesis.
Falls back gracefully when Ollama is offline.
"""
import logging

from engine.agents.base_agent import AgentBase, AgentContext, AgentResponse

logger = logging.getLogger("nexusai.agents.document")


class DocumentAgent(AgentBase):
    name = "document_agent"
    description = "Answers questions from your uploaded documents and knowledge graph"
    priority = 10  # Highest — checked first

    def can_handle(self, ctx: AgentContext) -> bool:
        # Handles all queries when a workspace is provided
        return bool(ctx.workspace_id)

    async def run(self, ctx: AgentContext) -> AgentResponse:
        try:
            import uuid as _uuid
            from engine.unified_retrieval import get_unified_retrieval_service
            from engine.cross_doc_synthesis import get_cross_doc_synthesis_service, SynthesisConfig

            ws_uuid = _uuid.UUID(ctx.workspace_id)

            # Try vector search service (may be unavailable without embeddings)
            try:
                from engine.vector_search import get_vector_search_service
                vs = get_vector_search_service()
            except Exception:
                vs = None

            unified = get_unified_retrieval_service(vector_search=vs)
            synthesis = get_cross_doc_synthesis_service(unified_retrieval=unified)

            result = await synthesis.synthesize(
                query=ctx.query,
                workspace_id=ws_uuid,
                config=SynthesisConfig(
                    max_documents=5,
                    max_chunks_per_doc=3,
                    max_total_chunks=10,
                    max_graph_entities=15,
                    enable_llm_synthesis=True,
                ),
            )

            return AgentResponse(
                answer=result.answer,
                agent_name=self.name,
                confidence=0.9,
                citations=result.citations if hasattr(result, "citations") else [],
                metadata={
                    "question_type": result.question_type.value if hasattr(result.question_type, "value") else str(result.question_type),
                    "synthesis_method": result.synthesis_method,
                    "tokens_used": result.tokens_used,
                },
                used_ollama="llm" in (result.synthesis_method or ""),
            )

        except Exception as exc:
            logger.warning("DocumentAgent failed: %s", exc)
            return AgentResponse(
                answer="I couldn't retrieve information from your documents right now. Please try again.",
                agent_name=self.name,
                confidence=0.1,
            )
