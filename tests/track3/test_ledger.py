from datetime import datetime, timedelta, timezone

from app.gateway.ledger import apply_money_out, apply_verdict, credit_money_in, has_hold_capacity
from app.gateway.session import AccountState, SessionState

DHAKA = timezone(timedelta(hours=6))


def _make_session(hold_capacity_per_hour: int = 2) -> SessionState:
    return SessionState(
        session_id="S-1",
        config={},
        gap_timeout_ms=500,
        hold_capacity_per_hour=hold_capacity_per_hour,
        accounts={
            "A-1": AccountState(account_id="A-1", customer_id="C-1", available=10000),
            "A-2": AccountState(account_id="A-2", customer_id="C-2", available=5000),
        },
    )


def _internal_transfer(account_id: str = "A-1", recv_id: str = "A-2", amount: int = 3000) -> dict:
    return {
        "type": "TRANSFER",
        "account_id": account_id,
        "amount": amount,
        "rail": "INTERNAL",
        "counterparty": {"account_id": recv_id, "bank": "Byte City", "name": "Receiver", "first_seen": None},
    }


def test_credit_into_frozen_account() -> None:
    s = _make_session()
    s.accounts["A-1"].frozen = True
    new_bal = credit_money_in(s, "A-1", 2500)
    assert new_bal == 12500
    assert s.accounts["A-1"].available == 12500
    assert s.accounts["A-1"].frozen is True


def test_approve_internal_transfer_credits_receiver_immediately() -> None:
    s = _make_session()
    ts = datetime(2026, 12, 10, 22, 10, 0, tzinfo=DHAKA)
    bal = apply_money_out(s, 2, _internal_transfer(amount=3000), ts, "APPROVE", False)
    assert bal == 7000
    assert s.accounts["A-1"].available == 7000
    assert s.accounts["A-2"].available == 8000


def test_hold_internal_transfer_legit_and_fraud_and_repeat() -> None:
    # LEGIT captures and credits receiver
    s1 = _make_session()
    ts = datetime(2026, 12, 10, 22, 10, 0, tzinfo=DHAKA)
    bal = apply_money_out(s1, 2, _internal_transfer(amount=3000), ts, "HOLD", False)
    s1.transfers_by_seq[2] = "A-2"
    assert bal == 7000
    assert s1.accounts["A-2"].available == 5000  # not credited yet

    apply_verdict(s1, 2, "LEGIT")
    assert s1.accounts["A-1"].available == 7000
    assert s1.accounts["A-2"].available == 8000
    assert s1.holds[2].open is False

    # Repeat verdict is a no-op
    apply_verdict(s1, 2, "FRAUD")
    assert s1.accounts["A-1"].available == 7000
    assert s1.accounts["A-2"].available == 8000

    # FRAUD refunds sender and never credits receiver
    s2 = _make_session()
    apply_money_out(s2, 2, _internal_transfer(amount=3000), ts, "HOLD", False)
    s2.transfers_by_seq[2] = "A-2"
    apply_verdict(s2, 2, "FRAUD")
    assert s2.accounts["A-1"].available == 10000
    assert s2.accounts["A-2"].available == 5000
    assert "A-2" in s2.confirmed_fraud_payees

    # Repeat verdict is a no-op
    apply_verdict(s2, 2, "LEGIT")
    assert s2.accounts["A-1"].available == 10000
    assert s2.accounts["A-2"].available == 5000


def test_fraud_verdict_on_approved_or_declined_transfer() -> None:
    s = _make_session()
    ts = datetime(2026, 12, 10, 22, 10, 0, tzinfo=DHAKA)
    ev = _internal_transfer(recv_id="A-2", amount=1000)
    apply_money_out(s, 2, ev, ts, "APPROVE", False)
    s.transfers_by_seq[2] = "A-2"

    apply_verdict(s, 2, "FRAUD")
    assert "A-2" in s.confirmed_fraud_payees
    assert s.accounts["A-1"].available == 9000
    assert s.accounts["A-2"].available == 6000

    # Also works on DECLINE
    s.transfers_by_seq[3] = "X-999"
    apply_verdict(s, 3, "FRAUD")
    assert "X-999" in s.confirmed_fraud_payees


def test_hold_capacity_per_dhaka_hour() -> None:
    s = _make_session(hold_capacity_per_hour=1)
    ts_h22 = datetime(2026, 12, 10, 22, 15, 0, tzinfo=DHAKA)
    ts_h23 = datetime(2026, 12, 10, 23, 5, 0, tzinfo=DHAKA)

    assert has_hold_capacity(s, ts_h22) is True
    apply_money_out(s, 2, _internal_transfer(amount=1000), ts_h22, "HOLD", False)
    assert has_hold_capacity(s, ts_h22) is False

    # FRAUD verdict does NOT free that hour's slot
    apply_verdict(s, 2, "FRAUD")
    assert has_hold_capacity(s, ts_h22) is False

    # Next Dhaka hour has capacity
    assert has_hold_capacity(s, ts_h23) is True


def test_freeze_persists() -> None:
    s = _make_session()
    ts = datetime(2026, 12, 10, 22, 15, 0, tzinfo=DHAKA)
    bal = apply_money_out(s, 2, _internal_transfer(amount=1000), ts, "DECLINE", True)
    assert bal == 10000
    assert s.accounts["A-1"].frozen is True
    assert s.accounts["A-2"].available == 5000
