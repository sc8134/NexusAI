"""
Chat routes: full Phase 3 implementation.

Tries Ollama LLM + RAG when available; falls back to a helpful mock
response so the app works with no DB, no Redis, and no Ollama.
"""
import asyncio
import json
from datetime import datetime, timezone
from typing import AsyncGenerator, Optional
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from mock.store import conversations, messages
from core.logging import get_logger
from core.mode import is_mock_mode

router = APIRouter(prefix="/chat", tags=["Chat"])
logger = get_logger(__name__)

_FALLBACK_MSG = (
    "LLM not connected. Start Ollama and run 'ollama pull qwen3:8b' to enable AI responses. "
    "Your message was saved to the conversation."
)


# ── Pydantic models ──────────────────────────────────────────────────────────

class ConversationCreate(BaseModel):
    title: str
    workspace_id: str


class ConversationUpdate(BaseModel):
    title: Optional[str] = None


class ChatRequest(BaseModel):
    message: str
    workspace_id: str
    conversation_id: Optional[str] = None
    use_context: bool = True


# ── Helpers ───────────────────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_or_create_conversation(cid: Optional[str], workspace_id: str) -> str:
    """Return existing conversation id or create a new one."""
    if cid and cid in conversations:
        return cid
    new_id = f"conv-{uuid4().hex[:8]}"
    now = _now()
    conversations[new_id] = {
        "id": new_id,
        "workspace_id": workspace_id,
        "user_id": "dev-user",
        "title": "New conversation",
        "metadata": {},
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
    }
    messages[new_id] = []
    return new_id


# ── Conversation CRUD ─────────────────────────────────────────────────────────

@router.post("/conversations")
async def create_conversation(data: ConversationCreate):
    now = _now()
    cid = f"conv-{uuid4().hex[:8]}"

    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.conversation import Conversation
            import uuid as _uuid

            async with get_db_context() as db:
                conv_obj = Conversation(
                    workspace_id=_uuid.UUID(data.workspace_id),
                    user_id=_uuid.UUID("00000000-0000-0000-0000-000000000001"),  # dev user
                    title=data.title,
                )
                db.add(conv_obj)
                await db.commit()
                await db.refresh(conv_obj)
            cid = str(conv_obj.id)
            conv = {
                "id": cid,
                "workspace_id": str(conv_obj.workspace_id),
                "user_id": str(conv_obj.user_id),
                "title": conv_obj.title,
                "metadata": {},
                "created_at": conv_obj.created_at.isoformat(),
                "updated_at": conv_obj.updated_at.isoformat(),
                "message_count": 0,
            }
            conversations[cid] = conv
            messages[cid] = []
            return conv
        except Exception as exc:
            logger.warning("create_conversation real-mode error, using mock: %s", exc)

    conv = {
        "id": cid,
        "workspace_id": data.workspace_id,
        "user_id": "dev-user",
        "title": data.title,
        "metadata": {},
        "created_at": now,
        "updated_at": now,
        "message_count": 0,
    }
    conversations[cid] = conv
    messages[cid] = []
    return conv


@router.get("/conversations")
async def list_conversations(workspace_id: str = ""):
    items = [c for c in conversations.values() if c["workspace_id"] == workspace_id]
    return {"conversations": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str):
    conv = conversations.get(conversation_id)
    if not conv:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Conversation not found"},
        )
    return {"conversation": conv, "messages": messages.get(conversation_id, [])}


@router.patch("/conversations/{conversation_id}")
async def update_conversation(conversation_id: str, data: ConversationUpdate):
    conv = conversations.get(conversation_id)
    if not conv:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Conversation not found"},
        )
    if data.title:
        conv["title"] = data.title
    conv["updated_at"] = _now()
    return conv


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str):
    conversations.pop(conversation_id, None)
    messages.pop(conversation_id, None)


# ── Chat endpoints ────────────────────────────────────────────────────────────

@router.post("")
async def chat(request: ChatRequest):
    now = _now()
    cid = _get_or_create_conversation(request.conversation_id, request.workspace_id)

    # Persist user message first
    if request.message[:60] and conversations[cid]["title"] == "New conversation":
        conversations[cid]["title"] = request.message[:60]

    user_msg = {
        "id": f"msg-{uuid4().hex[:8]}",
        "role": "user",
        "content": request.message,
        "created_at": now,
    }
    messages[cid].append(user_msg)

    reply = _FALLBACK_MSG
    context_chunks: list = []
    tokens_used = 0
    question_type: str = "unknown"
    synthesis_method: str = "fallback"

    # Try cross-document synthesis (uses unified retrieval + optional LLM synthesis)
    synthesis_succeeded = False
    try:
        from services.cross_doc_synthesis import get_cross_doc_synthesis_service, SynthesisConfig
        from services.unified_retrieval import get_unified_retrieval_service, UnifiedConfig

        ws_uuid = None
        try:
            from uuid import UUID as _UUID
            ws_uuid = _UUID(request.workspace_id)
        except (ValueError, ImportError):
            ws_uuid = None

        if ws_uuid:
            # Get vector search service
            if not is_mock_mode():
                from api.dependencies import get_vector_search_service
                vs = get_vector_search_service()
            else:
                from services.vector_search import get_vector_search_service
                vs = get_vector_search_service()

            unified = get_unified_retrieval_service(vector_search=vs)
            synthesis = get_cross_doc_synthesis_service(unified_retrieval=unified)

            synth_cfg = SynthesisConfig(
                max_documents=5,
                max_chunks_per_doc=3,
                max_total_chunks=10,
                max_graph_entities=15,
                enable_llm_synthesis=True,
                synthesis_temperature=0.3,
                max_synthesis_tokens=1500,
            )

            result = await synthesis.synthesize(
                query=request.message,
                workspace_id=ws_uuid,
                config=synth_cfg,
            )

            reply = result.answer
            question_type = result.question_type.value
            synthesis_method = result.synthesis_method
            context_chunks = result.citations
            tokens_used = result.tokens_used
            synthesis_succeeded = True

    except (ImportError, ConnectionError, TimeoutError) as exc:
        logger.info("llm_unavailable", reason=str(exc))
    except Exception as exc:
        logger.warning("synthesis_failed", error=str(exc))

    # Fallback to simple unified retrieval + LLM if synthesis didn't succeed
    if not synthesis_succeeded:
        try:
            from ai.providers.ollama import OllamaLLMProvider, LLMConfig, ChatMessage
            from services.unified_retrieval import get_unified_retrieval_service, UnifiedConfig

            ws_uuid = None
            try:
                from uuid import UUID as _UUID
                ws_uuid = _UUID(request.workspace_id)
            except (ValueError, ImportError):
                pass

            if ws_uuid:
                if not is_mock_mode():
                    from api.dependencies import get_vector_search_service
                    vs = get_vector_search_service()
                else:
                    from services.vector_search import get_vector_search_service
                    vs = get_vector_search_service()

                unified = get_unified_retrieval_service(vector_search=vs)
                cfg = UnifiedConfig(max_chunks=5, max_graph_entities=10, graph_hops=2)
                unified_resp = await unified.retrieve(query=request.message, workspace_id=ws_uuid)
                context, context_citations = unified.build_context_string(unified_resp.context, max_tokens=4000)
                context_chunks = context_citations

                # Simple LLM call with context
                llm_config = LLMConfig()
                provider = OllamaLLMProvider(llm_config)

                history = [
                    ChatMessage(role=m["role"], content=m["content"])
                    for m in messages[cid][:-1]
                    if m["role"] in ("user", "assistant")
                ]

                default_system = "You are NexusAI, a personal intelligence assistant. Answer using ONLY the provided context from the user's documents and knowledge graph. If the context doesn't contain the answer, say so clearly. Cite sources by referencing document names, chunk numbers, or entity names. Be concise, accurate, and helpful."
                llm_messages = [ChatMessage(role="system", content=default_system)]
                if context:
                    llm_messages.append(ChatMessage(role="system", content=f"CONTEXT:\n{context}"))
                llm_messages.extend(history)
                llm_messages.append(ChatMessage(role="user", content=request.message))

                llm_resp = await provider.chat(llm_messages, llm_config)
                reply = llm_resp.content
                tokens_used = llm_resp.tokens_prompt + llm_resp.tokens_completion
                synthesis_method = "simple_llm"
        except (ImportError, ConnectionError, TimeoutError) as exc:
            logger.info("llm_unavailable", reason=str(exc))
        except Exception as exc:
            logger.warning("simple_llm_failed", error=str(exc))

    assistant_msg = {
        "id": f"msg-{uuid4().hex[:8]}",
        "role": "assistant",
        "content": reply,
        "created_at": _now(),
        "token_count": tokens_used or len(reply.split()),
        "metadata": {
            "question_type": question_type,
            "synthesis_method": synthesis_method,
        },
    }
    messages[cid].append(assistant_msg)
    conversations[cid]["message_count"] = len(messages[cid])
    conversations[cid]["updated_at"] = _now()

    return {
        "message": assistant_msg,
        "conversation_id": cid,
        "context_chunks": context_chunks,
        "tokens_used": tokens_used or len(reply.split()),
    }


@router.post("/stream")
async def chat_stream(request: ChatRequest):
    """SSE streaming endpoint. Each event: `data: <json>\\n\\n`."""

    cid = _get_or_create_conversation(request.conversation_id, request.workspace_id)
    now = _now()

    if request.message[:60] and conversations[cid]["title"] == "New conversation":
        conversations[cid]["title"] = request.message[:60]

    user_msg = {
        "id": f"msg-{uuid4().hex[:8]}",
        "role": "user",
        "content": request.message,
        "created_at": now,
    }
    messages[cid].append(user_msg)

    async def _synthesis_stream() -> AsyncGenerator[str, None]:
        full_reply = ""
        citations = []
        question_type = "unknown"
        synthesis_method = "fallback"

        try:
            from services.cross_doc_synthesis import get_cross_doc_synthesis_service, SynthesisConfig
            from services.unified_retrieval import get_unified_retrieval_service, UnifiedConfig

            ws_uuid = None
            try:
                from uuid import UUID as _UUID
                ws_uuid = _UUID(request.workspace_id)
            except (ValueError, ImportError):
                pass

            if ws_uuid:
                if not is_mock_mode():
                    from api.dependencies import get_vector_search_service
                    vs = get_vector_search_service()
                else:
                    from services.vector_search import get_vector_search_service
                    vs = get_vector_search_service()

                unified = get_unified_retrieval_service(vector_search=vs)
                synthesis = get_cross_doc_synthesis_service(unified_retrieval=unified)

                synth_cfg = SynthesisConfig(
                    max_documents=5,
                    max_chunks_per_doc=3,
                    max_total_chunks=10,
                    max_graph_entities=15,
                    enable_llm_synthesis=True,
                    synthesis_temperature=0.3,
                    max_synthesis_tokens=1500,
                )

                async for chunk in synthesis.stream_synthesize(
                    query=request.message,
                    workspace_id=ws_uuid,
                    config=synth_cfg,
                ):
                    if chunk.get("content"):
                        full_reply += chunk["content"]
                        payload = json.dumps({
                            "content": chunk["content"],
                            "done": chunk.get("done", False),
                            "question_type": chunk.get("question_type"),
                            "synthesis_method": chunk.get("synthesis_method"),
                        })
                        yield f"data: {payload}\n\n"
                    if chunk.get("done"):
                        citations = chunk.get("citations", [])
                        question_type = chunk.get("question_type", "multi_source")
                        synthesis_method = chunk.get("synthesis_method", "llm_stream")
                        break

        except (ValueError, ImportError):
            # Fallback to simple streaming
            try:
                from ai.providers.ollama import OllamaLLMProvider, LLMConfig, ChatMessage
                from services.unified_retrieval import get_unified_retrieval_service, UnifiedConfig

                ws_uuid = None
                try:
                    from uuid import UUID as _UUID
                    ws_uuid = _UUID(request.workspace_id)
                except (ValueError, ImportError):
                    pass

                if ws_uuid:
                    if not is_mock_mode():
                        from api.dependencies import get_vector_search_service
                        vs = get_vector_search_service()
                    else:
                        from services.vector_search import get_vector_search_service
                        vs = get_vector_search_service()

                    unified = get_unified_retrieval_service(vector_search=vs)
                    cfg = UnifiedConfig(max_chunks=3, max_graph_entities=8, graph_hops=1)
                    unified_resp = await unified.retrieve(query=request.message, workspace_id=ws_uuid)
                    context, _ = unified.build_context_string(unified_resp.context, max_tokens=3000)

                    llm_config = LLMConfig()
                    provider = OllamaLLMProvider(llm_config)

                    history = [
                        ChatMessage(role=m["role"], content=m["content"])
                        for m in messages[cid][:-1]
                        if m["role"] in ("user", "assistant")
                    ]

                    default_system = "You are NexusAI, a personal intelligence assistant. Answer using ONLY the provided context from the user's documents and knowledge graph. If the context doesn't contain the answer, say so clearly. Cite sources by referencing document names, chunk numbers, or entity names. Be concise, accurate, and helpful."
                    llm_messages = [ChatMessage(role="system", content=default_system)]
                    if context:
                        llm_messages.append(ChatMessage(role="system", content=f"CONTEXT FROM USER'S DOCUMENTS AND KNOWLEDGE GRAPH:\n{context}\n\n---\nUse only this context to answer."))
                    llm_messages.extend(history)
                    llm_messages.append(ChatMessage(role="user", content=request.message))

                    async for chunk in provider.stream_chat(llm_messages, llm_config):
                        full_reply += chunk.content
                        payload = json.dumps({"content": chunk.content, "done": chunk.done})
                        yield f"data: {payload}\n\n"
                        if chunk.done:
                            break

                    synthesis_method = "simple_llm_stream"
            except Exception:
                pass
        except Exception:
            # Stream fallback character-by-character
            full_reply = _FALLBACK_MSG
            for char in full_reply:
                payload = json.dumps({"content": char, "done": False})
                yield f"data: {payload}\n\n"
                await asyncio.sleep(0)
            payload = json.dumps({"content": "", "done": True})
            yield f"data: {payload}\n\n"

            synthesis_method = "fallback"

        # Persist final assistant message
        assistant_msg = {
            "id": f"msg-{uuid4().hex[:8]}",
            "role": "assistant",
            "content": full_reply,
            "created_at": _now(),
            "token_count": len(full_reply.split()),
            "metadata": {
                "question_type": question_type,
                "synthesis_method": synthesis_method,
                "citations": citations,
            },
        }
        messages[cid].append(assistant_msg)
        conversations[cid]["message_count"] = len(messages[cid])
        conversations[cid]["updated_at"] = _now()

    return StreamingResponse(_synthesis_stream(), media_type="text/event-stream")


# ── Utility endpoints ─────────────────────────────────────────────────────────

@router.get("/models")
async def list_models():
    mock_models = ["qwen3:8b", "llama3:8b", "deepseek-r1:8b", "phi3:medium"]
    try:
        import ollama as _ollama
        result = _ollama.list()
        model_names = [m["name"] for m in (result.get("models") or [])]
        if model_names:
            return {"models": model_names, "provider": "ollama", "healthy": True}
    except Exception:
        pass
    return {
        "models": mock_models,
        "provider": "mock",
        "healthy": False,
        "note": "Ollama not connected: mock model list",
    }


@router.get("/health")
async def chat_health():
    try:
        from ai.providers.ollama import OllamaLLMProvider, LLMConfig

        provider = OllamaLLMProvider(LLMConfig())
        result = await provider.health_check()
        return {
            "status": "healthy" if result.get("healthy") else "unhealthy",
            "llm": result,
            "embeddings": {"healthy": result.get("healthy", False)},
            "overall_healthy": result.get("healthy", False),
        }
    except Exception as exc:
        return {
            "status": "unhealthy",
            "llm": {"healthy": False, "error": str(exc)},
            "embeddings": {"healthy": False},
            "overall_healthy": False,
        }
