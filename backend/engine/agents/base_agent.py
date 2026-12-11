"""
Base agent interface.

Every agent in engine/agents/ must inherit AgentBase and define:
  - name        : unique string identifier  e.g. "document_agent"
  - description : one sentence explaining what this agent does
  - can_handle  : returns True if this agent should answer the query
  - run         : executes the query and returns a string answer

Agents are auto-discovered by the registry — just drop a file here.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class AgentContext:
    """Everything an agent needs to answer a query."""
    query: str
    workspace_id: str | None = None
    conversation_id: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentResponse:
    """What an agent returns."""
    answer: str
    agent_name: str
    confidence: float = 1.0          # 0.0 – 1.0
    citations: list[dict] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    used_ollama: bool = False


class AgentBase(ABC):
    """Base class all NexusAI agents must inherit."""

    #: Unique name — used for routing and logging
    name: str = "base_agent"

    #: One-line description shown in UI and logs
    description: str = "Base agent"

    #: Priority — higher priority agents are checked first (0 = lowest)
    priority: int = 0

    @abstractmethod
    def can_handle(self, ctx: AgentContext) -> bool:
        """
        Return True if this agent should handle the given query.
        Called before run() — fast, no I/O.
        """
        ...

    @abstractmethod
    async def run(self, ctx: AgentContext) -> AgentResponse:
        """
        Execute the query and return a response.
        May be async — use asyncio/httpx for I/O.
        """
        ...

    def __repr__(self) -> str:
        return f"<Agent:{self.name} priority={self.priority}>"
