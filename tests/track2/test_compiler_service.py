import asyncio
from time import monotonic

from app.compiler import build_compiler
from app.compiler.llm import LLMCompilerClient
from app.compiler.schema import LLMNode, LLMRule
from app.compiler.service import RealRuleCompiler
from app.contracts.rules import (
    NEVER_MATCH_BODY,
    CompiledRule,
    CompiledRuleset,
    RawDefault,
    RawRule,
    RawRuleset,
    RuleBody,
    Then,
    text_hash,
)
from app.mocks.storage import MemoryRuleCache, NullJournal

_SAMPLE_TEXT = "If the transaction amount is 5000 Taka or more, then hold it for the analysts as mule activity, and don't check any further rules."
_SAMPLE_BODY = RuleBody(
    when={"fact": "event.amount", "op": "gte", "value": 5000},
    then=Then(decision="HOLD", reason="MULE_ACTIVITY", freeze=False),
    stop=True,
)


class _FakeLLMClient(LLMCompilerClient):
    def __init__(self, fn) -> None:
        super().__init__(primary_model="fake/primary", fallback_model="fake/fallback", call_timeout_s=2.0)
        self._fn = fn
        self.calls = 0

    async def compile_one(self, text: str, deadline: float, validator_feedback=None):
        self.calls += 1
        return await self._fn(text, deadline)


async def test_cache_hit_skips_llm() -> None:
    cache = MemoryRuleCache()
    await cache.put(text_hash(_SAMPLE_TEXT), _SAMPLE_TEXT, _SAMPLE_BODY, "llm:seed")
    llm = _FakeLLMClient(lambda t, d: None)
    compiler = RealRuleCompiler(cache, llm_client=llm, journal=NullJournal())

    raw = RawRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[RawRule(id="R-1", priority=10, enabled=True, text=_SAMPLE_TEXT)],
    )
    res = await compiler.compile_ruleset(raw, None, session_id="S-1", seq=1)
    assert res.ok is True
    assert res.sources["R-1"] == "cache"
    assert llm.calls == 0


async def test_primary_fail_then_fallback_succeeds() -> None:
    client = LLMCompilerClient(primary_model="openai/gpt-4.1-mini", fallback_model="google/gemini-2.5-flash")
    # Inject fake clients directly without hitting real APIs
    client._clients["openai/gpt-4.1-mini"] = "broken_primary"
    client._clients["google/gemini-2.5-flash"] = "good_fallback"

    async def _fake_call(model: str, cli, messages, timeout_s: float) -> LLMRule:
        if cli == "broken_primary":
            raise RuntimeError("429 RateLimit")
        return LLMRule(
            root="n0",
            nodes=[LLMNode(id="n0", kind="leaf", fact="event.amount", op="gte", value_json="5000")],
            decision="APPROVE",  # wrong LLM outcome; deterministic parser should override!
            reason="NONE",
            freeze=False,
            stop=False,  # wrong stop flag; deterministic parser should override to True!
        )

    client._call_provider = _fake_call  # type: ignore[method-assign]
    body, src, errs = await client.compile_one(_SAMPLE_TEXT, monotonic() + 5.0)
    assert errs == []
    assert src == "llm:google/gemini-2.5-flash"
    assert body is not None
    assert body.then.decision == "HOLD"
    assert body.then.reason == "MULE_ACTIVITY"
    assert body.stop is True


async def test_slow_primary_is_hedged_by_fallback() -> None:
    client = LLMCompilerClient(primary_model="openai/gpt-4.1-mini", fallback_model="google/gemini-2.5-flash")
    client._clients["openai/gpt-4.1-mini"] = "slow_primary"
    client._clients["google/gemini-2.5-flash"] = "fast_fallback"

    async def _fake_call(model: str, cli, messages, timeout_s: float) -> LLMRule:
        if cli == "slow_primary":
            await asyncio.sleep(timeout_s)
            raise asyncio.TimeoutError
        return LLMRule(
            root="n0",
            nodes=[LLMNode(id="n0", kind="leaf", fact="event.amount", op="gte", value_json="5000")],
            decision="HOLD",
            reason="MULE_ACTIVITY",
            freeze=False,
            stop=True,
        )

    client._call_provider = _fake_call  # type: ignore[method-assign]
    t0 = monotonic()
    body, src, errs = await client.compile_one(_SAMPLE_TEXT, t0 + 5.5)
    assert (src, errs) == ("llm:google/gemini-2.5-flash", [])
    assert body is not None
    assert monotonic() - t0 < 4.5  # fallback launched at the 3.5 s hedge, not after primary's timeout


async def test_fast_failures_retry_within_budget() -> None:
    client = LLMCompilerClient(primary_model="openai/gpt-4.1-mini", fallback_model="google/gemini-2.5-flash")
    client._clients["openai/gpt-4.1-mini"] = "p"
    client._clients["google/gemini-2.5-flash"] = "f"
    calls: list[str] = []

    async def _fake_call(model: str, cli, messages, timeout_s: float) -> LLMRule:
        calls.append(cli)
        if len(calls) <= 2:
            raise RuntimeError("503 UNAVAILABLE")
        return LLMRule(
            root="n0",
            nodes=[LLMNode(id="n0", kind="leaf", fact="event.amount", op="gte", value_json="5000")],
            decision="HOLD", reason="MULE_ACTIVITY", freeze=False, stop=True,
        )

    client._call_provider = _fake_call  # type: ignore[method-assign]
    body, src, errs = await client.compile_one(_SAMPLE_TEXT, monotonic() + 5.5)
    assert calls == ["p", "f", "p"]
    assert (body is not None, src, errs) == (True, "llm:openai/gpt-4.1-mini", [])


async def test_a5_fallback_and_422_without_previous() -> None:
    async def _fail(text: str, deadline: float):
        return None, "failed", ["timeout"]

    llm = _FakeLLMClient(_fail)
    compiler = RealRuleCompiler(MemoryRuleCache(), llm_client=llm)

    raw = RawRuleset(
        version="R-2",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[RawRule(id="R-1", priority=10, enabled=True, text=_SAMPLE_TEXT)],
    )
    prev = CompiledRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[CompiledRule(id="R-1", priority=10, enabled=True, **_SAMPLE_BODY.model_dump())],
    )

    res_a5 = await compiler.compile_ruleset(raw, prev, session_id="S-1", seq=2)
    assert res_a5.ok is True
    assert res_a5.sources["R-1"] == "previous"
    assert res_a5.ruleset is not None
    assert res_a5.ruleset.rules[0].when == _SAMPLE_BODY.when

    res_fail = await compiler.compile_ruleset(raw, None, session_id="S-1", seq=1)
    assert res_fail.ok is False
    assert res_fail.ruleset is None
    assert res_fail.sources["R-1"] == "failed"


async def test_disabled_rule_never_calls_llm() -> None:
    llm = _FakeLLMClient(lambda t, d: None)
    compiler = RealRuleCompiler(MemoryRuleCache(), llm_client=llm)
    raw = RawRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[RawRule(id="R-DIS", priority=5, enabled=False, text=_SAMPLE_TEXT)],
    )
    res = await compiler.compile_ruleset(raw, None, session_id="S-1", seq=1)
    assert res.ok is True
    assert res.sources["R-DIS"] == "disabled"
    assert llm.calls == 0
    assert res.ruleset is not None
    assert res.ruleset.rules[0].when == NEVER_MATCH_BODY.when


async def test_prefetch_inflight_dedup() -> None:
    async def _slow_ok(text: str, deadline: float):
        await asyncio.sleep(0.05)
        return _SAMPLE_BODY, "llm:fake", []

    llm = _FakeLLMClient(_slow_ok)
    compiler = RealRuleCompiler(MemoryRuleCache(), llm_client=llm)
    raw = RawRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[RawRule(id="R-1", priority=10, enabled=True, text=_SAMPLE_TEXT)],
    )

    compiler.prefetch(raw)
    res = await compiler.compile_ruleset(raw, None, session_id="S-1", seq=5)
    assert res.ok is True
    assert llm.calls == 1


def test_build_compiler_factory_compatible_with_wiring() -> None:
    compiler = build_compiler(rule_cache=MemoryRuleCache())
    assert isinstance(compiler, RealRuleCompiler)


def test_debug_compiler_router(monkeypatch) -> None:
    from fastapi.testclient import TestClient
    import app.config as config
    import app.routers.track2 as track2_router
    from app.main import app

    monkeypatch.setenv("ADMIN_TOKEN", "test-secret")
    config.get_settings.cache_clear()

    async def _ok_llm(text: str, deadline: float):
        return _SAMPLE_BODY, "llm:mock", []

    fake_cache = MemoryRuleCache()
    monkeypatch.setattr(track2_router, "_DEBUG_CACHE", fake_cache)
    monkeypatch.setattr(
        track2_router,
        "_DEBUG_COMPILER",
        RealRuleCompiler(fake_cache, llm_client=_FakeLLMClient(_ok_llm)),
    )

    try:
        with TestClient(app) as tc:
            assert tc.get("/debug/compiler/ping").status_code == 401
            headers = {"X-Admin-Token": "test-secret"}
            assert tc.get("/debug/compiler/ping", headers=headers).json() == {"track": 2, "impl": "real"}
            c_res = tc.post(
                "/debug/compiler/compile",
                headers=headers,
                json={
                    "ruleset": {
                        "version": "R-DBG",
                        "default": {"decision": "APPROVE", "reason": "NONE"},
                        "rules": [{"id": "R-1", "priority": 10, "enabled": True, "text": _SAMPLE_TEXT}],
                    }
                },
            )
            assert c_res.status_code == 200
            assert c_res.json()["ok"] is True
            assert tc.get("/debug/compiler/cache", headers=headers).json() == {
                "memory_entries": 1,
                "supabase": False,
            }
    finally:
        config.get_settings.cache_clear()
