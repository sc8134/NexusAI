"""
NexusAI Agent Registry — auto-discovers all agents in this package.

To add a new agent:
  1. Create engine/agents/my_agent.py
  2. Define a class inheriting AgentBase
  3. Done — it's auto-registered on next startup, no config needed.
"""
from engine.agents.registry import agent_registry
from engine.agents.base_agent import AgentBase, AgentContext, AgentResponse

__all__ = ["agent_registry", "AgentBase", "AgentContext", "AgentResponse"]
