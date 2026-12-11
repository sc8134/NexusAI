"""
Code Agent — answers questions about indexed code repositories.

Handles queries that mention code, functions, classes, files, or repos.
"""
import logging
import re

from engine.agents.base_agent import AgentBase, AgentContext, AgentResponse

logger = logging.getLogger("nexusai.agents.code")

# Keywords that suggest a code-related question
CODE_KEYWORDS = re.compile(
    r"\b(function|class|method|module|import|file|repo|repository|code|"
    r"variable|def|async|api|endpoint|route|component|hook|interface|"
    r"typescript|python|javascript|bug|error|exception|stacktrace)\b",
    re.IGNORECASE,
)


class CodeAgent(AgentBase):
    name = "code_agent"
    description = "Answers questions about your code repositories and symbols"
    priority = 8

    def can_handle(self, ctx: AgentContext) -> bool:
        return bool(CODE_KEYWORDS.search(ctx.query))

    async def run(self, ctx: AgentContext) -> AgentResponse:
        try:
            from core.database import get_db_context
            from models.repository import Repository
            from sqlalchemy import select

            # Find repositories in the workspace
            repos = []
            if ctx.workspace_id:
                async with get_db_context() as db:
                    result = await db.execute(
                        select(Repository).where(Repository.workspace_id == ctx.workspace_id)
                    )
                    repos = result.scalars().all()

            if not repos:
                return AgentResponse(
                    answer="No code repositories are indexed yet. Add a repository from the Repositories page.",
                    agent_name=self.name,
                    confidence=0.5,
                )

            repo_names = ", ".join(r.name for r in repos)
            repo_info = "\n".join(
                f"- {r.name}: {r.file_count} files, {r.total_lines} lines, status={r.status}"
                for r in repos
            )

            # Try Ollama for code questions
            try:
                from ai.providers.ollama import OllamaLLMProvider, LLMConfig, ChatMessage
                provider = OllamaLLMProvider(LLMConfig())
                messages = [
                    ChatMessage(role="system", content=f"You are a code assistant. The user has these repositories indexed:\n{repo_info}\nAnswer questions about their code concisely."),
                    ChatMessage(role="user", content=ctx.query),
                ]
                resp = await provider.chat(messages, LLMConfig())
                return AgentResponse(
                    answer=resp.content,
                    agent_name=self.name,
                    confidence=0.85,
                    used_ollama=True,
                )
            except Exception:
                pass

            return AgentResponse(
                answer=f"I found {len(repos)} repositor{'y' if len(repos)==1 else 'ies'}: {repo_names}.\n\n{repo_info}\n\nConnect Ollama (qwen3:8b) for detailed code analysis.",
                agent_name=self.name,
                confidence=0.6,
            )

        except Exception as exc:
            logger.warning("CodeAgent failed: %s", exc)
            return AgentResponse(
                answer="Could not query code repositories.",
                agent_name=self.name,
                confidence=0.1,
            )
