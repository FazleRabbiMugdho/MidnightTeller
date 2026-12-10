from datetime import datetime
from typing import Any

from app.contracts.rules import Decision
from app.contracts.timeutil import hour_key
from app.gateway.session import HoldState, SessionState


def credit_money_in(session: SessionState, account_id: str, amount: int) -> int:
    """Credit SALARY_CREDIT or REMITTANCE_IN to an account (even if frozen)."""
    acc = session.accounts[account_id]
    acc.available += amount
    return acc.available


def has_hold_capacity(session: SessionState, ts: datetime) -> bool:
    """Return True if the Dhaka hour bucket for ts still has analyst hold capacity."""
    return session.capacity_used.get(hour_key(ts), 0) < session.hold_capacity_per_hour


def apply_money_out(
    session: SessionState,
    seq: int,
    event: dict[str, Any],
    ts: datetime,
    decision: Decision,
    freeze: bool,
) -> int:
    """Apply the balance/hold/freeze effect of a money-out decision; caller holds session.lock."""
    acc = session.accounts[event["account_id"]]
    amt: int = event["amount"]
    is_internal = event["type"] == "TRANSFER" and event.get("rail") == "INTERNAL"
    recv_id: str | None = event["counterparty"]["account_id"] if is_internal else None

    if decision == "APPROVE":
        acc.available -= amt
        if is_internal and recv_id:
            session.accounts[recv_id].available += amt
    elif decision == "HOLD":
        acc.available -= amt
        session.holds[seq] = HoldState(
            seq=seq,
            account_id=acc.account_id,
            amount=amt,
            is_internal=is_internal,
            receiver_account_id=recv_id,
            open=True,
        )
        hk = hour_key(ts)
        session.capacity_used[hk] = session.capacity_used.get(hk, 0) + 1
    elif decision == "DECLINE":
        if freeze:
            acc.frozen = True

    return acc.available


def apply_verdict(session: SessionState, ref_seq: int, verdict: str) -> None:
    """Apply an ANALYST_VERDICT to confirmed_fraud_payees and any open hold."""
    cp = session.transfers_by_seq.get(ref_seq)
    if verdict == "FRAUD" and cp is not None:
        session.confirmed_fraud_payees.add(cp)

    hold = session.holds.get(ref_seq)
    if hold is None or not hold.open:
        return

    hold.open = False
    if verdict == "FRAUD":
        session.accounts[hold.account_id].available += hold.amount
    elif verdict == "LEGIT":
        if hold.is_internal and hold.receiver_account_id:
            session.accounts[hold.receiver_account_id].available += hold.amount
