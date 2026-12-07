"""
Chat routes — real mode only. Conversations stored in SQLite.
"""
import json
from datetime import datetime, timezone
from typing import AsyncGenerator, Literal, Optional
from uuid import uuid4
import uuid as _uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from core.database import get_db_context
from core.logging import get_logger
from models.conversation import Conversation, Message

router = APIRouter(prefix="/chat", tags=["Chat"])
logger = get_logger(__name__)

DEV_USER_ID = _uuid.UUID("00000000-0000-0000-0000-000000000001")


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
    search_type: Literal["hybrid", "keyword", "semantic"] = "hybrid"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _conv_to_dict(conv: Conversation) -> dict:
    return {
        "id": str(conv.id),
        "workspace_id": str(conv.workspace_id),
        "user_id": str(conv.user_id),
        "title": conv.title,
        "metadata": conv.metadata_ or {},
        "created_at": conv.created_at.isoformat(),
        "updated_at": conv.updated_at.isoformat(),
        "message_count": 0,
    }


def _msg_to_dict(msg: Message) -> dict:
    return {
        "id": str(msg.id),
        "role": msg.role,
        "content": msg.content,
        "created_at": msg.created_at.isoformat(),
        "token_count": msg.token_count or 0,
        "metadata": msg.metadata_ or {},
    }


@router.post("/conversations")
async def create_conversation(data: ConversationCreate):
    try:
        async with get_db_context() as db:
            conv = Conversation(
                workspace_id=_uuid.UUID(data.workspace_id),
                user_id=DEV_USER_ID,
                title=data.title,
            )
            db.add(conv)
            await db.commit()
            await db.refresh(conv)
        return _conv_to_dict(conv)
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
    except Exception as exc:
        logger.warning("create_conversation error: %s", exc)
        raise HTTPException(status_code=500, detail={"code": "SERVER_ERROR", "message": str(exc)})


@router.get("/conversations")
async def list_conversations(workspace_id: str = ""):
    try:
        ws_uuid = _uuid.UUID(workspace_id) if workspace_id else None
        async with get_db_context() as db:
            query = select(Conversation)
            if ws_uuid:
                query = query.where(Conversation.workspace_id == ws_uuid)
            result = await db.execute(query.order_by(Conversation.updated_at.desc()))
            items = [_conv_to_dict(c) for c in result.scalars().all()]
        return {"conversations": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}
    except Exception as exc:
        logger.warning("list_conversations error: %s", exc)
        return {"conversations": [], "total": 0, "page": 1, "page_size": 50, "total_pages": 0}


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str):
    try:
        conv_uuid = _uuid.UUID(conversation_id)
        async with get_db_context() as db:
            conv = (await db.execute(
                select(Conversation).where(Conversation.id == conv_uuid)
            )).scalar_one_or_none()
            if not conv:
                raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found"})
            msgs = (await db.execute(
                select(Message).where(Message.conversation_id == conv_uuid).order_by(Message.created_at)
            )).scalars().all()
        return {"conversation": _conv_to_dict(conv), "messages": [_msg_to_dict(m) for m in msgs]}
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail={"code": "SERVER_ERROR", "message": str(exc)})


@router.patch("/conversations/{conversation_id}")
async def update_conversation(conversation_id: str, data: ConversationUpdate):
    try:
        conv_uuid = _uuid.UUID(conversation_id)
        async with get_db_context() as db:
            conv = (await db.execute(
                select(Conversation).where(Conversation.id == conv_uuid)
            )).scalar_one_or_none()
            if not conv:
                raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found"})
            if data.title:
                conv.title = data.title
            await db.commit()
            await db.refresh(conv)
        return _conv_to_dict(conv)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail={"code": "SERVER_ERROR", "message": str(exc)})


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str):
    try:
        conv_uuid = _uuid.UUID(conversation_id)
        async with get_db_context() as db:
            conv = (await db.execute(
                select(Conversation).where(Conversation.id == conv_uuid)
            )).scalar_one_or_none()
            if conv:
                await db.delete(conv)
                await db.commit()
    except Exception:
        pass


@router.post("")
async def chat(request: ChatRequest):
    try:
        ws_uuid = _uuid.UUID(request.workspace_id)
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})

    # Get or create conversation
    async with get_db_context() as db:
        conv = None
        if request.conversation_id:
            try:
                conv = (await db.execute(
                    select(Conversation).where(Conversation.id == _uuid.UUID(request.conversation_id))
                )).scalar_one_or_none()
            except Exception:
                pass
        if not conv:
            conv = Conversation(
                workspace_id=ws_uuid,
                user_id=DEV_USER_ID,
                title=request.message[:60],
            )
            db.add(conv)
            await db.flush()

        # Save user message
        user_msg = Message(
            conversation_id=conv.id,
            role="user",
            content=request.message,
        )
        db.add(user_msg)
        await db.commit()
        await db.refresh(conv)
        await db.refresh(user_msg)
        conv_id = conv.id

    reply = ""
    tokens_used = 0
    question_type = "unknown"
    synthesis_method = "native"

    # Native retrieval and synthesis work without Ollama; Ollama is optional for complex questions.
    try:
        from services.cross_doc_synthesis import get_cross_doc_synthesis_service, SynthesisConfig
        from services.unified_retrieval import get_unified_retrieval_service
        from api.dependencies import get_vector_search_service

        vs = get_vector_search_service()
        unified = get_unified_retrieval_service(vector_search=vs)
        synthesis = get_cross_doc_synthesis_service(unified_retrieval=unified)

        result = await synthesis.synthesize(
            query=request.message,
            workspace_id=ws_uuid,
            config=SynthesisConfig(
                vector_search_type=request.search_type,
                max_documents=5, max_chunks_per_doc=3, max_total_chunks=10,
                max_graph_entities=15, enable_llm_synthesis=True,
            ),
        )
        reply = result.answer
        question_type = result.question_type.value
        synthesis_method = result.synthesis_method
        tokens_used = result.tokens_used
    except Exception as exc:
        logger.exception("native_intelligence_failed: %s", exc)
        raise HTTPException(
            status_code=503,
            detail={
                "code": "INTELLIGENCE_UNAVAILABLE",
                "message": "Nexus could not retrieve or synthesize workspace evidence.",
            },
        ) from exc

    # Save assistant message
    async with get_db_context() as db:
        asst_msg = Message(
            conversation_id=conv_id,
            role="assistant",
            content=reply,
            token_count=tokens_used or len(reply.split()),
            metadata_={"question_type": question_type, "synthesis_method": synthesis_method},
        )
        db.add(asst_msg)
        await db.commit()
        await db.refresh(asst_msg)

    return {
        "message": _msg_to_dict(asst_msg),
        "conversation_id": str(conv_id),
        "context_chunks": [],
        "tokens_used": tokens_used or len(reply.split()),
    }


@router.post("/stream")
async def chat_stream(request: ChatRequest):
    try:
        ws_uuid = _uuid.UUID(request.workspace_id)
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})

    # Create/get conversation and save user message upfront
    async with get_db_context() as db:
        conv = None
        if request.conversation_id:
            try:
                conv = (await db.execute(
                    select(Conversation).where(Conversation.id == _uuid.UUID(request.conversation_id))
                )).scalar_one_or_none()
            except Exception:
                pass
        if not conv:
            conv = Conversation(workspace_id=ws_uuid, user_id=DEV_USER_ID, title=request.message[:60])
            db.add(conv)
            await db.flush()
        db.add(Message(conversation_id=conv.id, role="user", content=request.message))
        await db.commit()
        await db.refresh(conv)
        conv_id = conv.id

    async def _stream() -> AsyncGenerator[str, None]:
        full_reply = ""
        synthesis_method = "native"
        final_metadata = {}

        try:
            from services.cross_doc_synthesis import (
                SynthesisConfig,
                get_cross_doc_synthesis_service,
            )
            from services.unified_retrieval import get_unified_retrieval_service
            from api.dependencies import get_vector_search_service

            vs = get_vector_search_service()
            unified = get_unified_retrieval_service(vector_search=vs)
            synthesis = get_cross_doc_synthesis_service(unified_retrieval=unified)

            async for item in synthesis.stream_synthesize(
                query=request.message,
                workspace_id=ws_uuid,
                config=SynthesisConfig(
                    vector_search_type=request.search_type,
                    enable_llm_synthesis=True,
                ),
            ):
                content = item.get("content", "")
                full_reply += content
                if item.get("synthesis_method"):
                    synthesis_method = item["synthesis_method"]
                final_metadata.update({
                    key: value
                    for key, value in item.items()
                    if key not in {"content", "done"}
                })
                yield f"data: {json.dumps(item)}\n\n"
                if item.get("error"):
                    return
        except Exception as exc:
            logger.exception("native_intelligence_stream_failed: %s", exc)
            yield (
                "event: error\n"
                f"data: {json.dumps({'code': 'INTELLIGENCE_UNAVAILABLE', 'message': 'Nexus could not complete this response.'})}\n\n"
            )
            return

        # Save assistant message
        async with get_db_context() as db:
            db.add(Message(
                conversation_id=conv_id,
                role="assistant",
                content=full_reply,
                token_count=len(full_reply.split()),
                metadata_={"synthesis_method": synthesis_method, **final_metadata},
            ))
            await db.commit()

    return StreamingResponse(_stream(), media_type="text/event-stream")


@router.get("/models")
async def list_models():
    try:
        import ollama as _ollama
        result = _ollama.list()
        model_names = [m["name"] for m in (result.get("models") or [])]
        if model_names:
            return {
                "models": model_names,
                "provider": "ollama",
                "healthy": True,
                "native_engine": {"name": "Nexus native", "healthy": True},
            }
    except Exception:
        pass
    return {
        "models": [],
        "provider": "ollama",
        "healthy": False,
        "native_engine": {"name": "Nexus native", "healthy": True},
        "note": "Ollama is optional; native retrieval and synthesis remain available.",
    }


@router.get("/health")
async def chat_health():
    ollama_status = {"healthy": False, "optional": True}
    try:
        from ai.providers.ollama import LLMConfig, OllamaLLMProvider
        result = await OllamaLLMProvider(LLMConfig(timeout=3.0)).health_check()
        ollama_status = {**result, "optional": True}
    except Exception as exc:
        ollama_status["error"] = str(exc)
    try:
        async with get_db_context() as db:
            await db.execute(select(1))
        database_healthy = True
        database_error = None
    except Exception as exc:
        logger.warning("native_engine_database_unavailable: %s", exc)
        database_healthy = False
        database_error = str(exc)
    return {
        "status": "healthy" if database_healthy else "degraded",
        "native_engine": {
            "name": "Nexus native",
            "healthy": database_healthy,
            "capabilities": ["keyword_search", "knowledge_graph", "grounded_synthesis"],
            "database_error": database_error,
        },
        "llm": ollama_status,
        "overall_healthy": database_healthy,
    }
