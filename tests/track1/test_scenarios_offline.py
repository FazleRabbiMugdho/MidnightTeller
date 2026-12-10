import json
from pathlib import Path

from app.contracts.engine import EvalContext, HistoryEntry
from app.contracts.rules import CompiledRule, CompiledRuleset, RawDefault, Then
from app.contracts.timeutil import parse_ts
from app.engine.runner import RealRuleEngine

_SCENARIOS = Path(__file__).resolve().parents[2] / "tools" / "scenarios"


def _load(name: str) -> dict:
    return json.loads((_SCENARIOS / name).read_text(encoding="utf-8"))


def test_st01_engine_offline() -> None:
    data = _load("S-T01_ledger_capacity.json")
    rs = CompiledRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[
            CompiledRule(
                id="R-HOLD-1",
                priority=10,
                enabled=True,
                when={"fact": "event.amount", "op": "gte", "value": 20000},
                then=Then(decision="HOLD", reason="MULE_ACTIVITY", freeze=False),
                stop=True,
            ),
            CompiledRule(
                id="R-CF-1",
                priority=20,
                enabled=True,
                when={"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True},
                then=Then(decision="DECLINE", reason="MULE_ACTIVITY", freeze=False),
                stop=True,
            ),
        ],
    )
    engine = RealRuleEngine()
    history: list[HistoryEntry] = []
    confirmed: set[str] = set()
    by_seq = {d["event"]["seq"]: d for d in data["deliveries"]}

    for seq in range(1, 10):
        d = by_seq[seq]
        ev = d["event"]
        ts = parse_ts(ev["ts"])
        assert ts is not None
        if ev["type"] == "ANALYST_VERDICT" and ev["verdict"] == "FRAUD":
            ref = by_seq[ev["ref_seq"]]["event"]
            if ref["type"] == "TRANSFER":
                confirmed.add(ref["counterparty"]["account_id"])
        elif "facts" in d["body"]:
            ctx = EvalContext(
                event=ev,
                ts=ts,
                history=list(history),
                available_balance=55000,
                confirmed_fraud_payees=frozenset(confirmed),
            )
            res = engine.evaluate(rs, ctx)
            assert res.matched_rules == d["body"]["matched_rules"]
            assert res.facts == d["body"]["facts"]
            if d["body"]["reason_codes"] != ["HOLD_CAPACITY_EXCEEDED"]:
                assert res.decision == d["body"]["decision"]
                assert res.reason_codes == d["body"]["reason_codes"]
        history.append(HistoryEntry(seq=seq, type=ev["type"], ts=ts, event=ev))


def test_st02_engine_offline() -> None:
    data = _load("S-T02_freeze.json")
    rs = CompiledRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[
            CompiledRule(
                id="R-B",
                priority=10,
                enabled=True,
                when={"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"},
                then=Then(decision="HOLD", reason="SOCIAL_ENGINEERING_SCAM", freeze=False),
                stop=False,
            ),
            CompiledRule(
                id="R-A",
                priority=10,
                enabled=True,
                when={"fact": "event.memo", "op": "contains_any", "value": ["জরুরি", "urgent"]},
                then=Then(decision="DECLINE", reason="SOCIAL_ENGINEERING_SCAM", freeze=True),
                stop=False,
            ),
        ],
    )
    seq2 = data["deliveries"][1]
    ev = seq2["event"]
    ts = parse_ts(ev["ts"])
    assert ts is not None
    res = RealRuleEngine().evaluate(rs, EvalContext(event=ev, ts=ts, history=[], available_balance=30000))
    assert res.decision == seq2["body"]["decision"]
    assert res.reason_codes == seq2["body"]["reason_codes"]
    assert res.matched_rules == seq2["body"]["matched_rules"]
    assert res.freeze is True
    assert res.facts == seq2["body"]["facts"]


def test_st05_engine_offline() -> None:
    data = _load("S-T05_types_windows.json")
    rs = CompiledRuleset(
        version="R-1",
        default=RawDefault(decision="APPROVE", reason="NONE"),
        rules=[
            CompiledRule(
                id="R-DIS",
                priority=5,
                enabled=False,
                when={"fact": "txn.hour", "op": "gte", "value": 22},
                then=Then(decision="DECLINE", reason="CARD_TESTING", freeze=False),
                stop=True,
            ),
            CompiledRule(
                id="R-TYPE-MISMATCH",
                priority=10,
                enabled=True,
                when={"fact": "counterparty.is_new", "op": "eq", "value": 1},
                then=Then(decision="DECLINE", reason="CARD_TESTING", freeze=False),
                stop=True,
            ),
            CompiledRule(
                id="R-NOT-MEMO",
                priority=20,
                enabled=True,
                when={
                    "all": [
                        {"not": {"fact": "event.memo", "op": "is_missing", "value": None}},
                        {"fact": "event.memo", "op": "contains_any", "value": ["বিকাশ", "Cash"]},
                    ]
                },
                then=Then(decision="HOLD", reason="MULE_ACTIVITY", freeze=False),
                stop=False,
            ),
            CompiledRule(
                id="R-WIN-INC",
                priority=30,
                enabled=True,
                when={
                    "all": [
                        {"fact": "f.out_sum_30m_inc", "op": "gte", "value": 25000},
                        {"fact": "f.out_count_10m", "op": "gte", "value": 1},
                    ]
                },
                then=Then(decision="HOLD", reason="DORMANT_REACTIVATION", freeze=False),
                stop=True,
            ),
            CompiledRule(
                id="R-UNDEF",
                priority=40,
                enabled=True,
                when={"fact": "UNDEFINED:external_risk_score", "op": "gte", "value": 50},
                then=Then(decision="DECLINE", reason="ACCOUNT_TAKEOVER", freeze=False),
                stop=True,
            ),
        ],
    )
    engine = RealRuleEngine()
    history: list[HistoryEntry] = []
    for d in data["deliveries"]:
        ev = d["event"]
        ts = parse_ts(ev["ts"])
        assert ts is not None
        if "facts" in d["body"]:
            res = engine.evaluate(rs, EvalContext(event=ev, ts=ts, history=list(history), available_balance=100000))
            assert res.decision == d["body"]["decision"]
            assert res.reason_codes == d["body"]["reason_codes"]
            assert res.matched_rules == d["body"]["matched_rules"]
            assert res.facts == d["body"]["facts"]
        history.append(HistoryEntry(seq=ev["seq"], type=ev["type"], ts=ts, event=ev))
