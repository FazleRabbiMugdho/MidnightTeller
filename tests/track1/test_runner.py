import json
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import get_settings
from app.contracts.engine import EvalContext, HistoryEntry
from app.contracts.rules import CompiledRule, CompiledRuleset, RawDefault, Then
from app.contracts.timeutil import parse_ts
from app.engine.runner import RealRuleEngine
from app.main import app


def _load_night0_and_compiled():
    root = Path(__file__).resolve().parents[2] / "fixtures"
    night0 = json.loads((root / "night0.json").read_text(encoding="utf-8"))
    compiled_list = json.loads((root / "compiled_rules.json").read_text(encoding="utf-8"))
    return night0, compiled_list


def test_runner_night0_r1_and_r2() -> None:
    night0, compiled_list = _load_night0_and_compiled()
    history = [
        HistoryEntry(
            seq=d["event"]["seq"],
            type=d["event"]["type"],
            ts=parse_ts(d["event"]["ts"]),  # type: ignore[arg-type]
            event=d["event"],
        )
        for d in night0["deliveries"][:5]
    ]
    seq6 = night0["deliveries"][5]["event"]
    ctx = EvalContext(
        event=seq6,
        ts=parse_ts(seq6["ts"]),  # type: ignore[arg-type]
        history=history,
        available_balance=80000,
    )
    engine = RealRuleEngine()

    r1 = CompiledRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[CompiledRule(id="R-ATO-02", priority=10, enabled=True, **compiled_list[0]["body"])],
    )
    res1 = engine.evaluate(r1, ctx)
    assert res1.decision == "APPROVE"
    assert res1.matched_rules == []
    assert res1.facts == {
        "f.mins_since_sim_swap": 15,
        "counterparty.is_new": True,
        "f.out_count_10m": 0,
    }

    r2 = CompiledRuleset(
        version="R-2",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[
            CompiledRule(id="R-ATO-02", priority=10, enabled=True, **compiled_list[1]["body"]),
            CompiledRule(id="R-ATO-03", priority=20, enabled=True, **compiled_list[2]["body"]),
        ],
    )
    res2 = engine.evaluate(r2, ctx)
    assert res2.decision == "HOLD"
    assert res2.reason_codes == ["ACCOUNT_TAKEOVER"]
    assert res2.matched_rules == ["R-ATO-03"]
    assert res2.facts == {
        "f.mins_since_sim_swap": 15,
        "counterparty.is_new": True,
        "f.out_count_10m": 0,
        "f.failed_logins_45m": 2,
    }
    assert res2.explanation == night0["deliveries"][5]["body"]["explanation"]


def test_ordering_stop_disabled_combine_and_undefined() -> None:
    ts = parse_ts("2026-12-10T23:20:00+06:00")
    assert ts is not None
    ev = {"seq": 1, "type": "TRANSFER", "ts": "2026-12-10T23:20:00+06:00", "amount": 5000}
    ctx = EvalContext(event=ev, ts=ts, history=[], available_balance=10000)
    engine = RealRuleEngine()

    rs = CompiledRuleset(
        version="R-X",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[
            CompiledRule(
                id="R-DIS",
                priority=1,
                enabled=False,
                when={"fact": "txn.hour", "op": "gte", "value": 0},
                then=Then(decision="DECLINE", reason="CARD_TESTING", freeze=True),
                stop=True,
            ),
            CompiledRule(
                id="R-9",
                priority=10,
                enabled=True,
                when={"fact": "event.amount", "op": "gte", "value": 1000},
                then=Then(decision="DECLINE", reason="MULE_ACTIVITY", freeze=True),
                stop=True,
            ),
            CompiledRule(
                id="R-10",
                priority=10,
                enabled=True,
                when={"fact": "event.amount", "op": "gte", "value": 1000},
                then=Then(decision="HOLD", reason="ACCOUNT_TAKEOVER", freeze=False),
                stop=False,
            ),
            CompiledRule(
                id="R-5",
                priority=5,
                enabled=True,
                when={"fact": "UNDEFINED:risk_score", "op": "gte", "value": 50},
                then=Then(decision="DECLINE", reason="ACCOUNT_TAKEOVER", freeze=False),
                stop=True,
            ),
            CompiledRule(
                id="R-NONE",
                priority=7,
                enabled=True,
                when={"fact": "event.amount", "op": "gte", "value": 1000},
                then=Then(decision="APPROVE", reason="NONE", freeze=False),
                stop=False,
            ),
        ],
    )
    res = engine.evaluate(rs, ctx)
    # Evaluation order: R-5 (unmatched, stop has no effect), R-NONE (matched), R-10 ("R-10" < "R-9" codepoint, matched), R-9 (matched, stops)
    assert res.matched_rules == ["R-NONE", "R-10", "R-9"]
    assert res.decision == "DECLINE"
    assert res.reason_codes == ["ACCOUNT_TAKEOVER", "MULE_ACTIVITY"]
    assert res.freeze is True
    # Disabled R-DIS (txn.hour) and UNDEFINED:risk_score are not in facts
    assert res.facts == {}

    empty_rs = CompiledRuleset(
        version="R-EMPTY",
        default=RawDefault(decision="HOLD", reason="NONE"),
        rules=[],
    )
    empty_res = engine.evaluate(empty_rs, ctx)
    assert empty_res.decision == "HOLD"
    assert empty_res.reason_codes == ["NONE"]
    assert empty_res.facts == {}


def test_debug_engine_evaluate_endpoint(monkeypatch) -> None:
    monkeypatch.setenv("ADMIN_TOKEN", "secret-t1")
    get_settings.cache_clear()
    try:
        night0, compiled_list = _load_night0_and_compiled()
        r2 = CompiledRuleset(
            version="R-2",
            default=RawDefault(decision="APPROVE", reason="NONE"),
            rules=[
                CompiledRule(id="R-ATO-02", priority=10, enabled=True, **compiled_list[1]["body"]),
                CompiledRule(id="R-ATO-03", priority=20, enabled=True, **compiled_list[2]["body"]),
            ],
        )
        with TestClient(app) as client:
            ping = client.get("/debug/engine/ping", headers={"X-Admin-Token": "secret-t1"})
            assert ping.status_code == 200
            assert ping.json() == {"track": 1, "impl": "real"}

            resp = client.post(
                "/debug/engine/evaluate",
                headers={"X-Admin-Token": "secret-t1"},
                json={
                    "ruleset": r2.model_dump(),
                    "event": night0["deliveries"][5]["event"],
                    "history": [d["event"] for d in night0["deliveries"][:5]],
                    "available_balance": 80000,
                    "confirmed_fraud_payees": [],
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["decision"] == "HOLD"
            assert body["matched_rules"] == ["R-ATO-03"]
            assert body["facts"] == night0["deliveries"][5]["body"]["facts"]
            assert body["explanation"] == night0["deliveries"][5]["body"]["explanation"]
    finally:
        get_settings.cache_clear()
