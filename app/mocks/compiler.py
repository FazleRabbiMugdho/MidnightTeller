import json
from pathlib import Path
from typing import Any

from app.contracts.compiler import CompileResult
from app.contracts.rules import (
    NEVER_MATCH_BODY,
    CompiledRule,
    CompiledRuleset,
    RawRuleset,
    RuleBody,
    text_hash,
)

_FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"


class MockRuleCompiler:
    """Fixture-backed mock rule compiler for Wave 0 and Track 3 testing."""

    def __init__(self, path: Path | None = None) -> None:
        target = path or (_FIXTURES_DIR / "compiled_rules.json")
        entries: list[dict[str, Any]] = json.loads(target.read_text(encoding="utf-8"))
        self._by_hash: dict[str, RuleBody] = {
            text_hash(entry["text"]): RuleBody.model_validate(entry["body"])
            for entry in entries
        }

    def prefetch(self, raw: RawRuleset) -> None:
        return None

    async def compile_ruleset(
        self,
        raw: RawRuleset,
        previous: CompiledRuleset | None,
        *,
        session_id: str,
        seq: int,
    ) -> CompileResult:
        compiled: list[CompiledRule] = []
        sources: dict[str, str] = {}
        for rule in raw.rules:
            h = text_hash(rule.text)
            if h in self._by_hash:
                body = self._by_hash[h]
                sources[rule.id] = "cache"
            else:
                body = NEVER_MATCH_BODY
                sources[rule.id] = "mock"
            compiled.append(
                CompiledRule(
                    id=rule.id,
                    priority=rule.priority,
                    enabled=rule.enabled,
                    when=body.when,
                    then=body.then,
                    stop=body.stop,
                )
            )
        return CompileResult(
            ok=True,
            ruleset=CompiledRuleset(version=raw.version, default=raw.default, rules=compiled),
            sources=sources,
            latency_ms=0,
        )
