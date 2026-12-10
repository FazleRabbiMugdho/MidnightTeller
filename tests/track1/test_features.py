import json
from pathlib import Path

from app.contracts.engine import EvalContext, HistoryEntry
from app.contracts.keywords import KEYWORDS
from app.contracts.timeutil import parse_ts
from app.engine.facts import MISSING, Resolver
from app.engine.feature_specs import SPECS
from app.engine.features import compute_feature


def _ev(seq: int, ev_type: str, ts_str: str, **fields) -> HistoryEntry:
    ts = parse_ts(ts_str)
    assert ts is not None
    event = {"seq": seq, "type": ev_type, "ts": ts_str, **fields}
    return HistoryEntry(seq=seq, type=ev_type, ts=ts, event=event)


def _ctx(ev_type: str, ts_str: str, history: list[HistoryEntry], **fields) -> EvalContext:
    ts = parse_ts(ts_str)
    assert ts is not None
    event = {"seq": 99, "type": ev_type, "ts": ts_str, **fields}
    return EvalContext(event=event, ts=ts, history=history, available_balance=100000)


def test_night0_seq6_features() -> None:
    night0_path = Path(__file__).resolve().parents[2] / "fixtures" / "night0.json"
    night0 = json.loads(night0_path.read_text(encoding="utf-8"))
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
    r = Resolver(ctx)
    assert r.get("f.mins_since_sim_swap") == 15
    assert r.get("f.failed_logins_45m") == 2
    assert r.get("f.out_count_10m") == 0
    assert r.get("f.failed_logins_20m") == 1
    assert r.get("f.failed_25m") == 1
    assert r.get("f.mins_since_fail") == 17
    assert r.get("f.mins_since_login") is MISSING


def test_window_boundaries_and_include_current() -> None:
    h = [
        _ev(1, "BILL_PAY", "2026-12-10T22:00:00+06:00", account_id="A-1", amount=200),
        _ev(2, "TRANSFER", "2026-12-10T22:10:00+06:00", account_id="A-1", amount=500, counterparty={"account_id": "X-1", "first_seen": None}),
    ]
    ctx_exact = _ctx(
        "TRANSFER",
        "2026-12-10T22:10:00+06:00",
        [h[0]],
        account_id="A-1",
        amount=500,
        counterparty={"account_id": "X-1", "first_seen": None},
    )
    assert compute_feature("f.out_count_10m", ctx_exact) == 1
    assert compute_feature("f.out_sum_30m_inc", ctx_exact) == 700
    assert compute_feature("f.out_sum_30m", ctx_exact) == 200
    assert compute_feature("f.senders_15m", ctx_exact) == 1
    assert compute_feature("f.payers_60m", ctx_exact) == 0

    ctx_outside = _ctx("TRANSFER", "2026-12-10T22:10:01+06:00", [h[0]], account_id="A-1", amount=500)
    assert compute_feature("f.out_count_10m", ctx_outside) == 0


def test_distinct_sum_filter_latest_missing_and_floor() -> None:
    h_cash = [
        _ev(1, "MFS_CASHOUT", "2026-12-10T22:00:00+06:00", account_id="A-1", agent_id="AG-1", amount=1000, customer={"id": "C-1"}),
        _ev(2, "MFS_CASHOUT", "2026-12-10T22:10:00+06:00", account_id="A-1", agent_id="AG-1", amount=2500, customer={"id": "C-1"}),
    ]
    ctx_cash = _ctx("MFS_CASHOUT", "2026-12-10T22:30:00+06:00", h_cash, account_id="A-1", agent_id="AG-2", amount=500, customer={"id": "C-1"})
    assert compute_feature("f.agents_90m", ctx_cash) == 2
    assert compute_feature("f.cash_max_45m", ctx_cash) == 2500
    assert compute_feature("f.cash_count_60m", ctx_cash) == 2

    h_amt = [
        _ev(1, "TRANSFER", "2026-12-10T22:05:00+06:00", customer={"id": "C-1"}, account_id="A-1", amount=700, memo="rent", counterparty={"account_id": "X-1", "first_seen": None}),
        _ev(2, "LOGIN", "2026-12-10T22:10:00+06:00", customer={"id": "C-1"}, device_id="D-1", success=False),
        _ev(3, "LOGIN", "2026-12-10T22:15:00+06:00", customer={"id": "C-1"}, device_id="D-2", success=True),
        _ev(4, "TRANSFER", "2026-12-10T22:20:00+06:00", customer={"id": "C-1"}, account_id="A-1", amount=10000, device_id="D-1", memo=None, counterparty={"account_id": "X-2", "first_seen": "2026-12-01"}),
    ]
    ctx_amt = _ctx("TRANSFER", "2026-12-10T22:30:00+06:00", h_amt, customer={"id": "C-1"}, account_id="A-1", device_id="D-1", amount=9999)
    assert compute_feature("f.cust_amt_60m", ctx_amt) == 10700
    assert compute_feature("f.last_memo", ctx_amt) is MISSING

    h_dev = [
        _ev(1, "MFS_CASHOUT", "2026-12-10T22:00:00+06:00", account_id="A-1", amount=20000),
        _ev(2, "TRANSFER", "2026-12-10T22:05:00+06:00", account_id="A-1", device_id="D-1", amount=10000),
        _ev(3, "TRANSFER", "2026-12-10T22:10:00+06:00", account_id="A-1", device_id="D-1", amount=9999),
    ]
    ctx_dev = _ctx("TRANSFER", "2026-12-10T22:20:00+06:00", h_dev, account_id="A-1", device_id="D-1", amount=5000)
    assert compute_feature("f.dev_big_60m", ctx_dev) == 1

    # Key missing on current -> MISSING even for count features
    assert compute_feature("f.card_30m", ctx_dev) is MISSING

    # Floor check: 59m 59s -> 59
    h_sim = [_ev(1, "SIM_SWAP", "2026-12-10T22:00:00+06:00", customer={"id": "C-1"})]
    ctx_sim = _ctx("TRANSFER", "2026-12-10T22:59:59+06:00", h_sim, customer={"id": "C-1"}, account_id="A-1")
    assert compute_feature("f.mins_since_sim_swap", ctx_sim) == 59


def test_all_49_features_covered() -> None:
    history = [
        _ev(1, "LOGIN", "2026-12-10T22:00:00+06:00", customer={"id": "C-1"}, device_id="D-1", success=False),
        _ev(2, "LOGIN", "2026-12-10T22:01:00+06:00", customer={"id": "C-1"}, device_id="D-2", success=True),
        _ev(3, "DEVICE_CHANGE", "2026-12-10T22:02:00+06:00", customer={"id": "C-1"}, old_device_id="D-1", new_device_id="D-2"),
        _ev(4, "SIM_SWAP", "2026-12-10T22:03:00+06:00", customer={"id": "C-1"}),
        _ev(5, "PASSWORD_RESET", "2026-12-10T22:04:00+06:00", customer={"id": "C-1"}, device_id="D-2", method="SMS_OTP"),
        _ev(6, "BILL_PAY", "2026-12-10T22:05:00+06:00", customer={"id": "C-1"}, account_id="A-1", amount=300),
        _ev(7, "CARD_TXN", "2026-12-10T22:06:00+06:00", customer={"id": "C-1"}, account_id="A-1", card_id="CARD-1", amount=50),
        _ev(8, "CARD_TXN", "2026-12-10T22:07:00+06:00", customer={"id": "C-1"}, account_id="A-1", card_id="CARD-1", amount=1500),
        _ev(9, "MFS_CASHOUT", "2026-12-10T22:08:00+06:00", customer={"id": "C-1"}, account_id="A-1", agent_id="AG-1", amount=2000, memo="cash"),
        _ev(10, "TRANSFER", "2026-12-10T22:09:00+06:00", customer={"id": "C-1"}, account_id="A-1", device_id="D-2", amount=12000, memo="pay", counterparty={"account_id": "X-1", "first_seen": None}),
    ]
    ctx_full = _ctx(
        "TRANSFER",
        "2026-12-10T22:10:00+06:00",
        history,
        customer={"id": "C-1"},
        account_id="A-1",
        device_id="D-2",
        card_id="CARD-1",
        agent_id="AG-2",
        amount=4000,
        counterparty={"account_id": "X-1", "first_seen": None},
    )
    expected = {
        "f.agents_90m": 1,
        "f.bills_20m": 1,
        "f.card_30m": 2,
        "f.card_cnt_5m": 2,
        "f.card_count_10m": 2,
        "f.card_max_120m": 1500,
        "f.card_max_30m": 1500,
        "f.card_txn_15m": 2,
        "f.cash_count_60m": 1,
        "f.cash_max_45m": 2000,
        "f.cashouts_10m": 1,
        "f.cp_senders_30m": 1,
        "f.cust_amt_60m": 12000,
        "f.dev_big_60m": 1,
        "f.dev_fail_30m": 0,
        "f.dev_people_60m": 1,
        "f.devices_60m": 2,
        "f.failed_25m": 1,
        "f.failed_logins_20m": 1,
        "f.failed_logins_30m": 1,
        "f.failed_logins_45m": 1,
        "f.failed_logins_60m": 1,
        "f.last_memo": "pay",
        "f.last_out_memo": "pay",
        "f.last_reset_method": "SMS_OTP",
        "f.mins_since_device_change": 8,
        "f.mins_since_fail": 10,
        "f.mins_since_login": 9,
        "f.mins_since_out": 1,
        "f.mins_since_reset": 6,
        "f.mins_since_sim_swap": 7,
        "f.new_device": "D-2",
        "f.out_cnt_60m": 5,
        "f.out_count_10m": 5,
        "f.out_count_15m": 5,
        "f.out_count_20m": 5,
        "f.out_count_25m": 5,
        "f.out_count_30m": 5,
        "f.out_new_sum_90m": 12000,
        "f.out_sum_30m_inc": 19850,
        "f.out_sum_15m": 15850,
        "f.out_sum_30m": 15850,
        "f.out_sum_60m": 15850,
        "f.out_sum_90m": 15850,
        "f.payers_60m": 1,
        "f.senders_15m": 1,
        "f.senders_to_cp_60m": 1,
        "f.small_card_10m": 1,
        "f.tr_max_60m": 12000,
    }
    assert set(expected) == set(SPECS)
    assert len(expected) == 49
    for feat, exp_val in expected.items():
        assert compute_feature(feat, ctx_full) == exp_val, f"Mismatch on {feat}"
