"""RealRuleCompiler implementing caching, parallel compilation, prefetch, and A5 fallback."""

import asyncio
import logging
from time import monotonic

from app.compiler.llm import LLMCompilerClient
from app.config import get_settings
from app.contracts.compiler import CompileResult, RuleCompiler
from app.contracts.rules import (
    NEVER_MATCH_BODY,
    CompiledRule,
    CompiledRuleset,
    RawRule,
    RawRuleset,
    RuleBody,
    text_hash,
)
from app.contracts.storage import Journal, RuleCache

logger = logging.getLogger(__name__)


class RealRuleCompiler:
    """Production RuleCompiler backed by RuleCache, LLMCompilerClient, and A5 fallback."""

    def __init__(
        self,
        rule_cache: RuleCache,
        llm_client: LLMCompilerClient | None = None,
        journal: Journal | None = None,
        budget_s: float | None = None,
    ) -> None:
        self._cache = rule_cache
        self._llm = llm_client or LLMCompilerClient()
        self._journal = journal
        self._budget_s = budget_s if budget_s is not None else get_settings().compile_budget_s
        self._inflight: dict[str, asyncio.Task[tuple[RuleBody | None, str, list[str]]]] = {}

    async def warmup(self) -> None:
        """Warm up the underlying LLM compiler clients and connection pools."""
        await self._llm.warmup()

    async def _compile_and_cache(
        self,
        text: str,
        h: str,
        deadline: float,
    ) -> tuple[RuleBody | None, str, list[str]]:
        try:
            cached = await self._cache.get(h)
            if cached is not None:
                return cached, "cache", []
            body, source, errors = await self._llm.compile_one(text, deadline)
            if body is not None:
                try:
                    await self._cache.put(h, text, body, source)
                except Exception as exc:
                    logger.warning("RuleCache.put failed (ignored): %s", exc)
            return body, source, errors
        finally:
            self._inflight.pop(h, None)

    async def _compile_single(
        self,
        text: str,
        h: str,
        deadline: float,
    ) -> tuple[RuleBody | None, str, list[str]]:
        cached = await self._cache.get(h)
        if cached is not None:
            return cached, "cache", []

        task = self._inflight.get(h)
        if task is None or task.done():
            task = asyncio.create_task(self._compile_and_cache(text, h, deadline))
            self._inflight[h] = task

        rem = max(0.05, deadline - monotonic())
        return await asyncio.wait_for(asyncio.shield(task), timeout=rem)

    def prefetch(self, raw: RawRuleset) -> None:
        """Start background compilation for enabled rules not already cached/in-flight."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        deadline = monotonic() + self._budget_s
        for rule in raw.rules:
            if not rule.enabled:
                continue
            h = text_hash(rule.text)
            if h not in self._inflight:
                task = loop.create_task(self._compile_and_cache(rule.text, h, deadline))
                self._inflight[h] = task

    def _log_compile(
        self,
        *,
        session_id: str,
        seq: int,
        rule_id: str,
        h: str,
        source: str,
        latency_ms: int,
        ok: bool,
        error: str | None = None,
    ) -> None:
        if self._journal is None:
            return
        try:
            self._journal.record_compile(
                {
                    "session_id": session_id,
                    "seq": seq,
                    "rule_id": rule_id,
                    "text_hash": h,
                    "source": source,
                    "latency_ms": latency_ms,
                    "ok": ok,
                    "error": error,
                }
            )
        except Exception as exc:
            logger.debug("Journal record_compile failed: %s", exc)

    async def compile_ruleset(
        self,
        raw: RawRuleset,
        previous: CompiledRuleset | None,
        *,
        session_id: str,
        seq: int,
    ) -> CompileResult:
        """Compile all enabled rules in parallel with A5 previous-rule fallback."""
        t0 = monotonic()
        deadline = t0 + self._budget_s
        prev_by_id: dict[str, CompiledRule] = (
            {r.id: r for r in previous.rules} if previous is not None else {}
        )

        sources: dict[str, str] = {}
        errors: list[str] = []
        compiled_by_id: dict[str, CompiledRule] = {}

        enabled_rules: list[RawRule] = []
        for r in raw.rules:
            if not r.enabled:
                compiled_by_id[r.id] = CompiledRule(
                    id=r.id,
                    priority=r.priority,
                    enabled=False,
                    **NEVER_MATCH_BODY.model_dump(),
                )
                sources[r.id] = "disabled"
            else:
                enabled_rules.append(r)

        async def _compile_one_rule(r: RawRule) -> tuple[RawRule, RuleBody | None, str, list[str], int]:
            rt0 = monotonic()
            h = text_hash(r.text)
            try:
                body, src, errs = await self._compile_single(r.text, h, deadline)
            except Exception as exc:
                body, src, errs = None, "failed", [f"Compile timeout/error: {exc}"]
            lat = int((monotonic() - rt0) * 1000)
            return r, body, src, errs, lat

        if enabled_rules:
            results = await asyncio.gather(
                *[_compile_one_rule(r) for r in enabled_rules],
                return_exceptions=True,
            )
            for idx, item in enumerate(results):
                r = enabled_rules[idx]
                h = text_hash(r.text)
                if isinstance(item, BaseException):
                    body, src, errs, lat = None, "failed", [str(item)], int((monotonic() - t0) * 1000)
                else:
                    _, body, src, errs, lat = item

                if body is not None:
                    compiled_by_id[r.id] = CompiledRule(
                        id=r.id,
                        priority=r.priority,
                        enabled=True,
                        when=body.when,
                        then=body.then,
                        stop=body.stop,
                    )
                    sources[r.id] = src
                    self._log_compile(
                        session_id=session_id, seq=seq, rule_id=r.id, h=h, source=src, latency_ms=lat, ok=True
                    )
                elif r.id in prev_by_id:
                    prev_rule = prev_by_id[r.id]
                    compiled_by_id[r.id] = CompiledRule(
                        id=r.id,
                        priority=r.priority,
                        enabled=True,
                        when=prev_rule.when,
                        then=prev_rule.then,
                        stop=prev_rule.stop,
                    )
                    sources[r.id] = "previous"
                    self._log_compile(
                        session_id=session_id,
                        seq=seq,
                        rule_id=r.id,
                        h=h,
                        source="previous",
                        latency_ms=lat,
                        ok=True,
                        error="; ".join(errs) if errs else None,
                    )
                else:
                    sources[r.id] = "failed"
                    err_msg = f"Rule {r.id}: " + ("; ".join(errs) if errs else "compilation failed")
                    errors.append(err_msg)
                    self._log_compile(
                        session_id=session_id,
                        seq=seq,
                        rule_id=r.id,
                        h=h,
                        source="failed",
                        latency_ms=lat,
                        ok=False,
                        error=err_msg,
                    )

        total_ms = int((monotonic() - t0) * 1000)
        if errors:
            return CompileResult(ok=False, ruleset=None, sources=sources, errors=errors, latency_ms=total_ms)

        compiled_list = [compiled_by_id[r.id] for r in raw.rules]
        return CompileResult(
            ok=True,
            ruleset=CompiledRuleset(version=raw.version, default=raw.default, rules=compiled_list),
            sources=sources,
            errors=[],
            latency_ms=total_ms,
        )
