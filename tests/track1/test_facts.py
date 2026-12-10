import copy

from app.contracts.engine import EvalContext, HistoryEntry
from app.contracts.timeutil import parse_ts
from app.engine.facts import MISSING, Resolver, get_path, same_value, type_tag


def _base_transfer() -> dict:
    return {
        "session_id": "S-014",
        "seq": 6,
        "type": "TRANSFER",
        "ts": "2026-12-10T23:20:00+06:00",
        "received_at": "2026-12-10T23:20:03+06:00",
        "customer": {
            "id": "C-113",
            "segment": "SALARIED",
            "age_band": "26-35",
            "avg_monthly_out": 30000,
            "home_geo": "Rajshahi",
            "account_age_days": 1460,
            "last_active_days": 1,
        },
        "account_id": "A-113",
        "rail": "NPSB",
        "device_id": "D-ff02",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": "X-771",
            "bank": "Eastern Bank",
            "name": "Rakib Traders",
            "first_seen": None,
        },
        "amount": 15000,
        "memo": "invest bonus",
    }


def test_builtin_facts_on_transfer() -> None:
    ev = _base_transfer()
    ts = parse_ts(ev["ts"])
    assert ts is not None
    ctx = EvalContext(event=ev, ts=ts, history=[], available_balance=80000)
    res = Resolver(ctx)

    assert res.get("txn.hour") == 23
    assert res.get("account.balance") == 80000
    assert res.get("txn.geo_is_home") is False
    assert res.get("txn.amount_pct_of_monthly_avg") == 50

    ev_zero_avg = copy.deepcopy(ev)
    ev_zero_avg["customer"]["avg_monthly_out"] = 0
    ctx_zero = EvalContext(event=ev_zero_avg, ts=ts, history=[], available_balance=80000)
    assert Resolver(ctx_zero).get("txn.amount_pct_of_monthly_avg") == 1500000


def test_counterparty_builtins() -> None:
    ev = _base_transfer()
    ts = parse_ts(ev["ts"])
    assert ts is not None

    ctx = EvalContext(event=ev, ts=ts, history=[], available_balance=80000)
    res = Resolver(ctx)
    assert res.get("counterparty.is_new") is True
    assert res.get("counterparty.first_seen_days") is MISSING
    assert res.get("counterparty.confirmed_fraud") is False

    ev_seen = copy.deepcopy(ev)
    ev_seen["counterparty"]["first_seen"] = "2026-12-01"
    ctx_seen = EvalContext(
        event=ev_seen,
        ts=ts,
        history=[],
        available_balance=80000,
        confirmed_fraud_payees=frozenset({"X-771"}),
    )
    res_seen = Resolver(ctx_seen)
    assert res_seen.get("counterparty.is_new") is False
    assert res_seen.get("counterparty.first_seen_days") == 9
    assert res_seen.get("counterparty.confirmed_fraud") is True


def test_mins_since_beneficiary_add() -> None:
    ev = _base_transfer()
    ts = parse_ts(ev["ts"])
    assert ts is not None

    ben_other_payee = HistoryEntry(
        seq=2,
        type="BENEFICIARY_ADD",
        ts=parse_ts("2026-12-10T23:00:00+06:00"),  # type: ignore[arg-type]
        event={
            "type": "BENEFICIARY_ADD",
            "customer": {"id": "C-113"},
            "beneficiary": {"account_id": "X-999"},
        },
    )
    ben_other_cust = HistoryEntry(
        seq=3,
        type="BENEFICIARY_ADD",
        ts=parse_ts("2026-12-10T23:10:00+06:00"),  # type: ignore[arg-type]
        event={
            "type": "BENEFICIARY_ADD",
            "customer": {"id": "C-999"},
            "beneficiary": {"account_id": "X-771"},
        },
    )
    ben_match = HistoryEntry(
        seq=4,
        type="BENEFICIARY_ADD",
        ts=parse_ts("2026-12-10T23:05:30+06:00"),  # type: ignore[arg-type]
        event={
            "type": "BENEFICIARY_ADD",
            "customer": {"id": "C-113"},
            "beneficiary": {"account_id": "X-771"},
        },
    )

    assert (
        Resolver(EvalContext(ev, ts, [ben_other_payee, ben_other_cust], 80000)).get(
            "counterparty.mins_since_beneficiary_add"
        )
        is MISSING
    )
    assert (
        Resolver(EvalContext(ev, ts, [ben_other_payee, ben_other_cust, ben_match], 80000)).get(
            "counterparty.mins_since_beneficiary_add"
        )
        == 14
    )


def test_non_applicable_event_and_paths_and_types() -> None:
    login_ev = {
        "session_id": "S-014",
        "seq": 2,
        "type": "LOGIN",
        "ts": "2026-12-10T22:40:00+06:00",
        "customer": {"id": "C-113", "home_geo": "Rajshahi"},
        "geo": "Dhaka",
        "success": False,
    }
    ts = parse_ts(login_ev["ts"])
    assert ts is not None
    res = Resolver(EvalContext(login_ev, ts, [], 80000))
    assert res.get("account.balance") is MISSING
    assert res.get("txn.hour") is MISSING
    assert res.get("txn.geo_is_home") is MISSING
    assert res.get("txn.amount_pct_of_monthly_avg") is MISSING
    assert res.get("counterparty.is_new") is MISSING
    assert res.get("counterparty.first_seen_days") is MISSING
    assert res.get("counterparty.confirmed_fraud") is MISSING
    assert res.get("counterparty.mins_since_beneficiary_add") is MISSING

    assert get_path({"a": 1}, "memo") is MISSING
    assert get_path({"memo": None}, "memo") is MISSING
    assert get_path({"memo": ""}, "memo") == ""

    assert type_tag(True) == "boolean"
    assert same_value(True, 1) is False
    assert same_value(1, 1) is True

    assert res.get("UNDEFINED:risk score") is MISSING
    assert res.get("f.risk") is MISSING
