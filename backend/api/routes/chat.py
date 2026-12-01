"""
Chat routes — mock data (development mode, Phase 3 stub).
Real RAG + LLM implementation planned for Phase 3.
"""
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import Optional

router = APIRouter(prefix="/chat", tags=["Chat"])

# In-memory conversations store
_conversations: dict[str, dict] = {}
_messages: dict[str, list] = {}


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


@router.get("/conversations")
async def list_conversations(workspace_id: str = ""):
    items = [c for c in _conversations.values() if c["workspace_id"] == workspace_id]
    return {"conversations": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}


@router.post("/conversations")
async def create_conversation(data: ConversationCreate):
    now = datetime.now(timezone.utc).isoformat()
    cid = f"conv-{uuid4().hex[:8]}"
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
    _conversations[cid] = conv
    _messages[cid] = []
    return conv


@router.get("/conversations/{conversation_id}")
async def get_conversation(conversation_id: str):
    conv = _conversations.get(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found"})
    return {"conversation": conv, "messages": _messages.get(conversation_id, [])}


@router.patch("/conversations/{conversation_id}")
async def update_conversation(conversation_id: str, data: ConversationUpdate):
    conv = _conversations.get(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Conversation not found"})
    if data.title:
        conv["title"] = data.title
    conv["updated_at"] = datetime.now(timezone.utc).isoformat()
    return conv


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(conversation_id: str):
    _conversations.pop(conversation_id, None)
    _messages.pop(conversation_id, None)


@router.post("")
async def chat(request: ChatRequest):
    now = datetime.now(timezone.utc).isoformat()

    # Get or create conversation
    if request.conversation_id and request.conversation_id in _conversations:
        cid = request.conversation_id
    else:
        cid = f"conv-{uuid4().hex[:8]}"
        _conversations[cid] = {
            "id": cid,
            "workspace_id": request.workspace_id,
            "user_id": "dev-user",
            "title": request.message[:60],
            "metadata": {},
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
        }
        _messages[cid] = []

    # Add user message
    user_msg = {"id": f"msg-{uuid4().hex[:8]}", "role": "user", "content": request.message, "created_at": now}
    _messages[cid].append(user_msg)

    # Mock assistant response
    reply = (
        f"[Dev mock] You asked: \"{request.message}\"\n\n"
        "Chat with documents is a Phase 3 feature. "
        "Once Ollama and the vector database are connected, "
        "I'll retrieve relevant context from your documents and answer properly."
    )
    assistant_msg = {
        "id": f"msg-{uuid4().hex[:8]}",
        "role": "assistant",
        "content": reply,
        "created_at": now,
        "token_count": len(reply.split()),
        "metadata": {"mock": True},
    }
    _messages[cid].append(assistant_msg)
    _conversations[cid]["message_count"] = len(_messages[cid])
    _conversations[cid]["updated_at"] = now

    return {
        "message": assistant_msg,
        "conversation_id": cid,
        "context_chunks": [],
        "tokens_used": len(reply.split()),
    }


@router.get("/models")
async def list_models():
    return {
        "current_model": "mock",
        "provider": "mock",
        "healthy": False,
        "recommended_models": ["qwen3:8b", "llama3:8b", "deepseek-r1:8b", "phi3:medium"],
        "note": "Ollama not connected in dev mode",
    }


@router.get("/health")
async def chat_health():
    return {
        "status": "mock",
        "llm": {"healthy": False, "note": "Ollama not connected in dev mode"},
        "embeddings": {"healthy": False, "note": "Ollama not connected in dev mode"},
        "overall_healthy": False,
    }
