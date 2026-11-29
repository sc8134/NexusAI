"""
Conversation and chat schemas.
"""
from datetime import datetime
from uuid import UUID
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, ConfigDict


class ConversationBase(BaseModel):
    """Base conversation schema."""
    title: str = Field(..., min_length=1, max_length=500)


class ConversationCreate(ConversationBase):
    """Schema for creating a new conversation."""
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "title": "Research on Transformers",
            }
        }
    )


class ConversationUpdate(BaseModel):
    """Schema for updating a conversation."""
    title: Optional[str] = Field(None, min_length=1, max_length=500)
    metadata: Optional[Dict[str, Any]] = None
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "title": "Updated: Research on Transformers",
            }
        }
    )


class ConversationResponse(ConversationBase):
    """Schema for conversation response."""
    id: UUID
    workspace_id: UUID
    user_id: UUID
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime
    message_count: int = 0
    
    model_config = ConfigDict(from_attributes=True)


class ConversationListResponse(BaseModel):
    """Schema for paginated conversation list response."""
    conversations: List[ConversationResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class MessageBase(BaseModel):
    """Base message schema."""
    role: str = Field(..., pattern="^(user|assistant|system)$")
    content: str = Field(..., min_length=1)


class MessageCreate(MessageBase):
    """Schema for creating a message."""
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "role": "user",
                "content": "Summarize the key findings in the uploaded research papers.",
            }
        }
    )


class MessageResponse(MessageBase):
    """Schema for message response."""
    id: UUID
    conversation_id: UUID
    metadata: Dict[str, Any]
    token_count: int
    created_at: datetime
    
    model_config = ConfigDict(from_attributes=True)


class ChatRequest(BaseModel):
    """Schema for chat request with context."""
    message: str = Field(..., min_length=1, description="User's message")
    conversation_id: Optional[UUID] = Field(None, description="Existing conversation ID")
    workspace_id: UUID = Field(..., description="Workspace ID for context retrieval")
    use_context: bool = Field(default=True, description="Whether to use document context")
    max_context_chunks: int = Field(default=5, ge=1, le=20, description="Max chunks to retrieve")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="Model temperature")
    max_tokens: int = Field(default=2000, ge=100, le=8000, description="Max response tokens")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "message": "What are the main findings in my documents?",
                "workspace_id": "123e4567-e89b-12d3-a456-426614174000",
                "use_context": True,
                "max_context_chunks": 5,
            }
        }
    )


class ChatResponse(BaseModel):
    """Schema for chat response."""
    message: MessageResponse
    conversation_id: UUID
    context_chunks: List[Dict[str, Any]] = Field(default_factory=list)
    tokens_used: int = 0
    
    model_config = ConfigDict(from_attributes=True)