"""
Agent auto-discovery registry.

Scans engine/agents/ for any Python file that contains a class
inheriting AgentBase, instantiates it, and registers it.

Usage:
    from engine.agents.registry import agent_registry

    # Route a query
    response = await agent_registry.route(ctx)

    # List all agents
    for agent in agent_registry.agents:
        print(agent.name, agent.description)

Adding a new agent:
    1. Create engine/agents/my_agent.py
    2. Define a class inheriting AgentBase
    3. That's it — it's auto-discovered on next startup
"""
import importlib
import inspect
import logging
import pkgutil
from pathlib import Path
from typing import TYPE_CHECKING

from engine.agents.base_agent import AgentBase, AgentContext, AgentResponse

if TYPE_CHECKING:
    pass

logger = logging.getLogger("nexusai.agents")


class AgentRegistry:
    def __init__(self):
        self._agents: list[AgentBase] = []
        self._discovered = False

    def _discover(self) -> None:
        """Scan engine/agents/ and register all AgentBase subclasses."""
        if self._discovered:
            return
        self._discovered = True

        agents_dir = Path(__file__).parent
        package_name = "engine.agents"

        for _, module_name, _ in pkgutil.iter_modules([str(agents_dir)]):
            if module_name in ("base_agent", "registry"):
                continue
            try:
                module = importlib.import_module(f"{package_name}.{module_name}")
                for _, obj in inspect.getmembers(module, inspect.isclass):
                    if (
                        issubclass(obj, AgentBase)
                        and obj is not AgentBase
                        and not inspect.isabstract(obj)
                    ):
                        instance = obj()
                        self._agents.append(instance)
                        logger.info("Registered agent: %s — %s", instance.name, instance.description)
            except Exception as exc:
                logger.warning("Failed to load agent module %s: %s", module_name, exc)

        # Sort by priority descending (higher = checked first)
        self._agents.sort(key=lambda a: a.priority, reverse=True)
        logger.info("Agent registry ready: %d agents loaded", len(self._agents))

    @property
    def agents(self) -> list[AgentBase]:
        self._discover()
        return self._agents

    def get(self, name: str) -> AgentBase | None:
        """Get a specific agent by name."""
        self._discover()
        return next((a for a in self._agents if a.name == name), None)

    async def route(self, ctx: AgentContext) -> AgentResponse:
        """
        Route a query to the best agent.

        Checks agents in priority order. The first one that returns
        can_handle=True gets to run. Falls back to a default response
        if no agent claims the query.
        """
        self._discover()

        for agent in self._agents:
            try:
                if agent.can_handle(ctx):
                    logger.info("Routing '%s...' → %s", ctx.query[:40], agent.name)
                    return await agent.run(ctx)
            except Exception as exc:
                logger.warning("Agent %s failed: %s", agent.name, exc)
                continue

        # No agent handled it
        return AgentResponse(
            answer="I don't have enough information to answer that. Upload relevant documents to get started.",
            agent_name="fallback",
            confidence=0.0,
        )

    async def route_all(self, ctx: AgentContext) -> list[AgentResponse]:
        """
        Run ALL capable agents and return all responses.
        Useful for multi-agent synthesis.
        """
        self._discover()
        results = []
        for agent in self._agents:
            try:
                if agent.can_handle(ctx):
                    resp = await agent.run(ctx)
                    results.append(resp)
            except Exception as exc:
                logger.warning("Agent %s failed: %s", agent.name, exc)
        return results


# Global singleton
agent_registry = AgentRegistry()
