from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.contracts.rules import CompiledRuleset, RawRuleset


class CompileResult(BaseModel):
    ok: bool
    ruleset: CompiledRuleset | None = None
    sources: dict[str, str] = Field(default_factory=dict)  # rule_id -> "cache" | "llm:<model>" | "previous" | "failed"
    errors: list[str] = Field(default_factory=list)
    latency_ms: int = 0


@runtime_checkable
class RuleCompiler(Protocol):
    def prefetch(self, raw: RawRuleset) -> None: ...

    async def compile_ruleset(
        self,
        raw: RawRuleset,
        previous: CompiledRuleset | None,
        *,
        session_id: str,
        seq: int,
    ) -> CompileResult: ...
