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

    # Try live LLM + RAG (lazy imports to avoid DB engine init at module load)
    try:
        from ai.providers.ollama import OllamaLLMProvider, LLMConfig, ChatMessage

        llm_config = LLMConfig()
        provider = OllamaLLMProvider(llm_config)

        # Build history
        history = [
            ChatMessage(role=m["role"], content=m["content"])
            for m in messages[cid][:-1]  # exclude the user msg we just added
            if m["role"] in ("user", "assistant")
        ]

        # Context retrieval using unified retrieval (vector + graph)
        context = ""
        if request.use_context:
            try:
                from uuid import UUID as _UUID
                from services.unified_retrieval import get_unified_retrieval_service, UnifiedConfig

                ws_uuid = _UUID(request.workspace_id)

                if not is_mock_mode():
                    from api.dependencies import get_vector_search_service
                    vs = get_vector_search_service()
                else:
                    from services.vector_search import get_vector_search_service
                    vs = get_vector_search_service()

                unified = get_unified_retrieval_service(vector_search=vs)
                cfg = UnifiedConfig(
                    max_chunks=5,
                    max_graph_entities=10,
                    graph_hops=2,
                    chunk_weight=0.6,
                    graph_weight=0.4,
                )
                unified_resp = await unified.retrieve(
                    query=request.message,
                    workspace_id=ws_uuid,
                )
                context, context_citations = unified.build_context_string(
                    unified_resp.context,
                    max_tokens=4000,
                )
                context_chunks = context_citations
            except (ValueError, ImportError):
                # workspace_id not a UUID (mock id like "ws-1") or service not available
                pass
            except Exception as exc:
                logger.debug("unified_retrieval_skipped", reason=str(exc))

        from ai.providers.ollama import ChatMessage as _CM
        default_system = "You are NexusAI, a personal intelligence assistant. Answer helpfully."
        llm_messages = [_CM(role="system", content=default_system)]
        if context:
            llm_messages.append(_CM(role="system", content=f"CONTEXT:\n{context}"))
        llm_messages.extend(history)
        llm_messages.append(_CM(role="user", content=request.message))

        llm_resp = await provider.chat(llm_messages, llm_config)
        reply = llm_resp.content
        tokens_used = llm_resp.tokens_prompt + llm_resp.tokens_completion
    except (ImportError, ConnectionError, TimeoutError) as exc:
        logger.info("llm_unavailable", reason=str(exc))
    except Exception as exc:
        logger.warning("llm_failed", error=str(exc))

    assistant_msg = {
        "id": f"msg-{uuid4().hex[:8]}",
        "role": "assistant",
        "content": reply,
        "created_at": _now(),
        "token_count": tokens_used or len(reply.split()),
        "metadata": {},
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

    async def _ollama_stream() -> AsyncGenerator[str, None]:
        try:
            from ai.providers.ollama import OllamaLLMProvider, LLMConfig, ChatMessage
            from services.unified_retrieval import get_unified_retrieval_service, UnifiedConfig

            llm_config = LLMConfig()
            provider = OllamaLLMProvider(llm_config)

            history = [
                ChatMessage(role=m["role"], content=m["content"])
                for m in messages[cid][:-1]
                if m["role"] in ("user", "assistant")
            ]

            # Get unified context if available
            context = ""
            if request.use_context:
                try:
                    from uuid import UUID as _UUID

                    ws_uuid = _UUID(request.workspace_id)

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
                except Exception:
                    pass  # Gracefully skip context on error

            default_system = "You are NexusAI, a personal intelligence assistant. Answer using ONLY the provided context from the user's documents and knowledge graph. If the context doesn't contain the answer, say so clearly. Cite sources by referencing document names, chunk numbers, or entity names. Be concise, accurate, and helpful."
            llm_messages = [ChatMessage(role="system", content=default_system)]
            if context:
                llm_messages.append(ChatMessage(role="system", content=f"CONTEXT FROM USER'S DOCUMENTS AND KNOWLEDGE GRAPH:\n{context}\n\n---\nUse only this context to answer."))
            llm_messages.extend(history)
            llm_messages.append(ChatMessage(role="user", content=request.message))

            full_reply = ""
            async for chunk in provider.stream_chat(llm_messages, llm_config):
                full_reply += chunk.content
                payload = json.dumps({"content": chunk.content, "done": chunk.done})
                yield f"data: {payload}\n\n"
                if chunk.done:
                    break

            # Persist final assistant message
            assistant_msg = {
                "id": f"msg-{uuid4().hex[:8]}",
                "role": "assistant",
                "content": full_reply,
                "created_at": _now(),
                "token_count": len(full_reply.split()),
                "metadata": {},
            }
            messages[cid].append(assistant_msg)
            conversations[cid]["message_count"] = len(messages[cid])
            conversations[cid]["updated_at"] = _now()

        except Exception:
            # Stream fallback character-by-character
            full_reply = _FALLBACK_MSG
            for char in full_reply:
                payload = json.dumps({"content": char, "done": False})
                yield f"data: {payload}\n\n"
                await asyncio.sleep(0)
            payload = json.dumps({"content": "", "done": True})
            yield f"data: {payload}\n\n"

            assistant_msg = {
                "id": f"msg-{uuid4().hex[:8]}",
                "role": "assistant",
                "content": full_reply,
                "created_at": _now(),
                "token_count": len(full_reply.split()),
                "metadata": {},
            }
            messages[cid].append(assistant_msg)
            conversations[cid]["message_count"] = len(messages[cid])
            conversations[cid]["updated_at"] = _now()

    return StreamingResponse(_ollama_stream(), media_type="text/event-stream")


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
