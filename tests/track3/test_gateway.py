import asyncio
import copy
import json
from pathlib import Path
from time import monotonic
from typing import Any

from app.contracts.compiler import CompileResult
from app.contracts.engine import EngineResult, EvalContext
from app.contracts.rules import CompiledRule, CompiledRuleset, RawDefault, RawRuleset, Then
from app.contracts.storage import JournalRecord, RecoveredSession
from app.gateway.gateway import RealGateway
from app.mocks.compiler import MockRuleCompiler
from app.mocks.engine import MockRuleEngine
from app.mocks.storage import NullJournal, NullRecovery

_NIGHT0_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "night0.json"


def _session_start(
    sid: str,
    *,
    balance: int = 10000,
    accounts: list[dict[str, Any]] | None = None,
    rules: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "session_id": sid,
        "seq": 1,
        "type": "SESSION_START",
        "ts": "2026-12-10T23:00:00+06:00",
        "received_at": "2026-12-10T23:00:01+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 2,
            "gap_timeout_ms": 200,
            "accounts": accounts or [{"account_id": "A-1", "customer_id": "C-1", "balance": balance}],
            "rules": {
                "version": "v1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": rules or [],
            },
        },
    }


def _transfer(
    sid: str,
    seq: int,
    *,
    account_id: str = "A-1",
    amount: int = 1000,
    rail: str = "NPSB",
    cp_account: str = "X-1",
) -> dict[str, Any]:
    return {
        "session_id": sid,
        "seq": seq,
        "type": "TRANSFER",
        "ts": f"2026-12-10T23:00:{seq:02d}+06:00",
        "received_at": f"2026-12-10T23:00:{seq + 1:02d}+06:00",
        "customer": {
            "id": "C-1",
            "segment": "SALARIED",
            "age_band": "26-35",
            "account_age_days": 500,
            "last_active_days": 1,
            "avg_monthly_out": 20000,
            "home_geo": "Dhaka",
        },
        "account_id": account_id,
        "amount": amount,
        "rail": rail,
        "device_id": "D-1",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": cp_account,
            "bank": "City Bank",
            "name": "Payee",
            "first_seen": None,
        },
    }


def _encode(ev: dict[str, Any]) -> bytes:
    return json.dumps(ev).encode("utf-8")


async def test_night0_exact_replay_through_real_gateway() -> None:
    gw = RealGateway(MockRuleEngine(), MockRuleCompiler(), NullJournal(), NullRecovery())
    await gw.startup()
    try:
        night0 = json.loads(_NIGHT0_PATH.read_text(encoding="utf-8"))
        for delivery in night0["deliveries"]:
            status, body = await gw.decide(_encode(delivery["event"]))
            assert status == delivery["status"]
            assert body == delivery["body"]
    finally:
        await gw.shutdown()


async def test_session_isolation_concurrent_nights() -> None:
    class FreezeOnHighAmountEngine:
        def evaluate(self, ruleset: CompiledRuleset, ctx: EvalContext) -> EngineResult:
            if ctx.event["amount"] >= 5000:
                return EngineResult(
                    decision="DECLINE",
                    reason_codes=["ACCOUNT_TAKEOVER"],
                    matched_rules=["R-FREEZE"],
                    freeze=True,
                    facts={},
                    explanation="frozen",
                )
            return EngineResult(
                decision="APPROVE",
                reason_codes=["NONE"],
                matched_rules=[],
                facts={},
                explanation="ok",
            )

    gw = RealGateway(FreezeOnHighAmountEngine(), MockRuleCompiler(), NullJournal(), NullRecovery())
    await gw.startup()
    try:
        await asyncio.gather(
            gw.decide(_encode(_session_start("S-A", balance=10000))),
            gw.decide(_encode(_session_start("S-B", balance=10000))),
        )
        # Freeze S-A's A-1, approve S-B's A-1
        res_a1, res_b1 = await asyncio.gather(
            gw.decide(_encode(_transfer("S-A", 2, amount=6000))),
            gw.decide(_encode(_transfer("S-B", 2, amount=1000))),
        )
        assert res_a1[1]["decision"] == "DECLINE"
        assert res_a1[1]["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
        assert res_b1[1]["decision"] == "APPROVE"
        assert res_b1[1]["balance_after"] == 9000

        # S-A is frozen on seq 3; S-B is still healthy
        res_a2 = await gw.decide(_encode(_transfer("S-A", 3, amount=100)))
        res_b2 = await gw.decide(_encode(_transfer("S-B", 3, amount=2000)))
        assert res_a2[1]["reason_codes"] == ["ACCOUNT_FROZEN"]
        assert res_b2[1]["decision"] == "APPROVE"
        assert res_b2[1]["balance_after"] == 7000
    finally:
        await gw.shutdown()


async def test_unknown_session_and_unknown_account_do_not_consume_seq() -> None:
    gw = RealGateway(MockRuleEngine(), MockRuleCompiler(), NullJournal(), NullRecovery())
    await gw.startup()
    try:
        st, body = await gw.decide(_encode(_transfer("NO-SUCH", 2)))
        assert (st, body) == (400, {"error": "UNKNOWN_SESSION"})

        await gw.decide(_encode(_session_start("S-ACC", balance=5000)))

        # Unknown sender account at seq 2
        st, body = await gw.decide(_encode(_transfer("S-ACC", 2, account_id="A-MISSING")))
        assert (st, body) == (400, {"error": "UNKNOWN_ACCOUNT"})

        # Unknown INTERNAL receiver account at seq 2
        st, body = await gw.decide(
            _encode(_transfer("S-ACC", 2, rail="INTERNAL", cp_account="A-MISSING"))
        )
        assert (st, body) == (400, {"error": "UNKNOWN_ACCOUNT"})

        # Valid event at seq 2 still succeeds (400 did not consume seq 2)
        st, body = await gw.decide(_encode(_transfer("S-ACC", 2, amount=1000)))
        assert st == 200
        assert body["decision"] == "APPROVE"
        assert body["balance_after"] == 4000
    finally:
        await gw.shutdown()


async def test_compilation_failed_422_behavior_and_idempotency() -> None:
    class FailingCompiler:
        def __init__(self) -> None:
            self.fail_next = True

        def prefetch(self, raw: RawRuleset) -> None:
            return None

        async def compile_ruleset(
            self, raw: RawRuleset, previous: CompiledRuleset | None, *, session_id: str, seq: int
        ) -> CompileResult:
            if self.fail_next:
                return CompileResult(ok=False, errors=["bad rule"])
            return CompileResult(
                ok=True,
                ruleset=CompiledRuleset(
                    version=raw.version,
                    default=raw.default,
                    rules=[
                        CompiledRule(
                            id="R-1",
                            priority=1,
                            enabled=True,
                            when={"all": []},
                            then=Then(decision="HOLD", reason="ACCOUNT_TAKEOVER"),
                            stop=False,
                        )
                    ],
                ),
            )

    compiler = FailingCompiler()
    gw = RealGateway(MockRuleEngine(), compiler, NullJournal(), NullRecovery())
    await gw.startup()
    try:
        # 422 on SESSION_START leaves session alive on default rules
        start_ev = _session_start("S-422")
        st, body = await gw.decide(_encode(start_ev))
        assert (st, body) == (422, {"error": "COMPILATION_FAILED"})

        # Duplicate of 422 returns 422
        dup_start = copy.deepcopy(start_ev)
        dup_start["received_at"] = "2026-12-10T23:00:09+06:00"
        assert await gw.decide(_encode(dup_start)) == (422, {"error": "COMPILATION_FAILED"})

        # Next seq (2) works with default rules
        st, body = await gw.decide(_encode(_transfer("S-422", 2, amount=500)))
        assert st == 200
        assert body["decision"] == "APPROVE"

        # Valid RULES_UPDATE at seq 3 succeeds
        compiler.fail_next = False
        upd3 = {
            "session_id": "S-422",
            "seq": 3,
            "type": "RULES_UPDATE",
            "ts": "2026-12-10T23:00:03+06:00",
            "received_at": "2026-12-10T23:00:04+06:00",
            "rules": {"version": "v2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
        }
        assert (await gw.decide(_encode(upd3)))[0] == 200

        # Failing RULES_UPDATE at seq 4 returns 422 and keeps v2
        compiler.fail_next = True
        upd4 = {
            "session_id": "S-422",
            "seq": 4,
            "type": "RULES_UPDATE",
            "ts": "2026-12-10T23:00:04+06:00",
            "received_at": "2026-12-10T23:00:05+06:00",
            "rules": {"version": "v3", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
        }
        assert await gw.decide(_encode(upd4)) == (422, {"error": "COMPILATION_FAILED"})
        snap = gw.session_snapshot("S-422")
        assert snap is not None
        assert snap.ruleset_version == "v2"
    finally:
        await gw.shutdown()


async def test_session_recovery_continuity() -> None:
    class MemoryJournal:
        def __init__(self) -> None:
            self.configs: dict[str, dict[str, Any]] = {}
            self.records: dict[str, list[JournalRecord]] = {}

        async def start(self) -> None:
            return None

        async def stop(self) -> None:
            return None

        def record_session(self, session_id: str, config: dict[str, Any]) -> None:
            self.configs[session_id] = config
            self.records.setdefault(session_id, [])

        def record(self, rec: JournalRecord) -> None:
            self.records.setdefault(rec.session_id, []).append(rec)

        def record_compile(self, row: dict[str, Any]) -> None:
            return None

    class DictRecovery:
        def __init__(self, journal: MemoryJournal) -> None:
            self._journal = journal

        async def load(self, session_id: str) -> RecoveredSession | None:
            cfg = self._journal.configs.get(session_id)
            if cfg is None:
                return None
            return RecoveredSession(
                session_id=session_id,
                config=cfg,
                records=list(self._journal.records.get(session_id, [])),
            )

    class HoldThenFreezeEngine:
        def evaluate(self, ruleset: CompiledRuleset, ctx: EvalContext) -> EngineResult:
            if ctx.event["seq"] == 2:
                return EngineResult(
                    decision="HOLD",
                    reason_codes=["MULE_ACTIVITY"],
                    matched_rules=["R-HOLD"],
                    facts={},
                    explanation="hold",
                )
            return EngineResult(
                decision="DECLINE",
                reason_codes=["ACCOUNT_TAKEOVER"],
                matched_rules=["R-FRZ"],
                freeze=True,
                facts={},
                explanation="freeze",
            )

    journal = MemoryJournal()
    gw1 = RealGateway(HoldThenFreezeEngine(), MockRuleCompiler(), journal, NullRecovery())
    await gw1.startup()
    try:
        await gw1.decide(
            _encode(
                _session_start(
                    "S-REC",
                    accounts=[
                        {"account_id": "A-1", "customer_id": "C-1", "balance": 10000},
                        {"account_id": "A-2", "customer_id": "C-2", "balance": 5000},
                    ],
                )
            )
        )
        t2 = _transfer("S-REC", 2, account_id="A-1", amount=2000)
        st2, body2 = await gw1.decide(_encode(t2))
        assert body2["decision"] == "HOLD"

        t3 = _transfer("S-REC", 3, account_id="A-2", amount=1000)
        st3, body3 = await gw1.decide(_encode(t3))
        assert body3["actions"] == [{"type": "FREEZE", "account_id": "A-2"}]
    finally:
        await gw1.shutdown()

    # Fresh gateway recovers S-REC
    gw2 = RealGateway(HoldThenFreezeEngine(), MockRuleCompiler(), NullJournal(), DictRecovery(journal))
    await gw2.startup()
    try:
        # Duplicate of seq 2 returns exact stored response
        dup2 = copy.deepcopy(t2)
        dup2["received_at"] = "2026-12-10T23:10:00+06:00"
        assert await gw2.decide(_encode(dup2)) == (st2, body2)

        # Next seq (4) on frozen A-2 is declined at step 2
        st4, body4 = await gw2.decide(_encode(_transfer("S-REC", 4, account_id="A-2", amount=100)))
        assert st4 == 200
        assert body4["reason_codes"] == ["ACCOUNT_FROZEN"]
    finally:
        await gw2.shutdown()


async def test_eviction_keeps_ended_session_until_idle_threshold() -> None:
    gw = RealGateway(
        MockRuleEngine(),
        MockRuleCompiler(),
        NullJournal(),
        NullRecovery(),
        session_idle_evict_s=10.0,
    )
    await gw.startup()
    try:
        await gw.decide(_encode(_session_start("S-EV")))
        t2 = _transfer("S-EV", 2, amount=500)
        st2, body2 = await gw.decide(_encode(t2))
        end_ev = {
            "session_id": "S-EV",
            "seq": 3,
            "type": "SESSION_END",
            "ts": "2026-12-10T23:00:03+06:00",
            "received_at": "2026-12-10T23:00:04+06:00",
        }
        await gw.decide(_encode(end_ev))

        # Ended session is NOT evicted while idle <= 10s
        assert gw.evict_idle_once() == 0
        assert await gw.decide(_encode(t2)) == (st2, body2)

        # Once idle > 10s, session IS evicted
        gw._sessions["S-EV"].last_touch = monotonic() - 20.0
        assert gw.evict_idle_once() == 1
        assert gw.session_snapshot("S-EV") is None
    finally:
        await gw.shutdown()
