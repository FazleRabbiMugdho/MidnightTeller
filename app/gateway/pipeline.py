from datetime import datetime
from typing import Any

from app.contracts.compiler import RuleCompiler
from app.contracts.engine import EvalContext, HistoryEntry, RuleEngine
from app.contracts.events import MONEY, MONEY_IN
from app.contracts.responses import ack, error_response, money_body
from app.contracts.rules import RawRuleset, empty_ruleset
from app.contracts.storage import Journal, JournalRecord
from app.contracts.timeutil import parse_ts
from app.gateway import ledger
from app.gateway.session import SessionState


def _record_outcome(
    session: SessionState,
    journal: Journal,
    seq: int,
    ev_type: str,
    event: dict[str, Any],
    fp: str,
    status: int,
    body: dict[str, Any],
    compiled: dict[str, Any] | None = None,
) -> tuple[int, dict[str, Any]]:
    journal.record(
        JournalRecord(
            session_id=session.session_id,
            seq=seq,
            kind="processed",
            event_type=ev_type,
            payload=event,
            fingerprint=fp,
            status=status,
            body=body,
            compiled=compiled,
        )
    )
    session.recent.append(
        {
            "seq": seq,
            "type": ev_type,
            "status": status,
            "decision": body.get("decision"),
            "reason_codes": body.get("reason_codes", []),
            "matched_rules": body.get("matched_rules", []),
        }
    )
    return status, body


async def process_event(
    session: SessionState,
    event: dict[str, Any],
    fp: str,
    engine: RuleEngine,
    compiler: RuleCompiler,
    journal: Journal,
) -> tuple[int, dict[str, Any]]:
    """Execute a single sequenced event against session state and return (status, body)."""
    seq: int = event["seq"]
    ev_type: str = event["type"]
    ts: datetime | None = parse_ts(event["ts"])
    assert ts is not None

    if ev_type not in MONEY:
        compiled_dump: dict[str, Any] | None = None
        if ev_type == "SESSION_START":
            raw_rs = RawRuleset.model_validate(event["config"]["rules"])
            res = await compiler.compile_ruleset(raw_rs, None, session_id=session.session_id, seq=seq)
            if res.ok and res.ruleset is not None:
                session.ruleset = res.ruleset
                status, body = 200, ack()
                compiled_dump = res.ruleset.model_dump()
            else:
                session.ruleset = empty_ruleset(raw_rs)
                status, body = error_response("COMPILATION_FAILED")
                compiled_dump = session.ruleset.model_dump()
        elif ev_type == "RULES_UPDATE":
            raw_rs = RawRuleset.model_validate(event["rules"])
            res = await compiler.compile_ruleset(raw_rs, session.ruleset, session_id=session.session_id, seq=seq)
            if res.ok and res.ruleset is not None:
                session.ruleset = res.ruleset
                status, body = 200, ack()
                compiled_dump = res.ruleset.model_dump()
            else:
                status, body = error_response("COMPILATION_FAILED")
        elif ev_type == "ANALYST_VERDICT":
            ledger.apply_verdict(session, event["ref_seq"], event["verdict"])
            status, body = 200, ack()
        elif ev_type == "SESSION_END":
            session.ended = True
            status, body = 200, ack()
        else:
            status, body = 200, ack()

        session.history.append(HistoryEntry(seq=seq, type=ev_type, ts=ts, event=event))
        return _record_outcome(session, journal, seq, ev_type, event, fp, status, body, compiled=compiled_dump)

    account_id: str = event["account_id"]
    amount: int = event["amount"]

    # Step 1: Money coming in
    if ev_type in MONEY_IN:
        bal = ledger.credit_money_in(session, account_id, amount)
        body = money_body("APPROVE", ["NONE"], [], [], bal, f"APPROVE {ev_type} credit of {amount} Taka.")
        session.history.append(HistoryEntry(seq=seq, type=ev_type, ts=ts, event=event))
        return _record_outcome(session, journal, seq, ev_type, event, fp, 200, body)

    acc = session.accounts[account_id]

    # Step 2: Frozen account
    if acc.frozen:
        if ev_type == "TRANSFER":
            session.transfers_by_seq[seq] = event["counterparty"]["account_id"]
        body = money_body(
            "DECLINE",
            ["ACCOUNT_FROZEN"],
            [],
            [],
            acc.available,
            f"DECLINE {ev_type} because account {account_id} is frozen.",
        )
        session.history.append(HistoryEntry(seq=seq, type=ev_type, ts=ts, event=event))
        return _record_outcome(session, journal, seq, ev_type, event, fp, 200, body)

    # Step 3: Insufficient funds
    if acc.available < amount:
        if ev_type == "TRANSFER":
            session.transfers_by_seq[seq] = event["counterparty"]["account_id"]
        body = money_body(
            "DECLINE",
            ["INSUFFICIENT_FUNDS"],
            [],
            [],
            acc.available,
            f"DECLINE {ev_type} due to insufficient funds (available {acc.available} < {amount}).",
        )
        session.history.append(HistoryEntry(seq=seq, type=ev_type, ts=ts, event=event))
        return _record_outcome(session, journal, seq, ev_type, event, fp, 200, body)

    # Step 4: Rule engine (session.history does NOT contain current event yet)
    assert session.ruleset is not None
    ctx = EvalContext(
        event=event,
        ts=ts,
        history=session.history,
        available_balance=acc.available,
        confirmed_fraud_payees=frozenset(session.confirmed_fraud_payees),
    )
    eng = engine.evaluate(session.ruleset, ctx)
    decision = eng.decision
    reasons = list(eng.reason_codes)

    # Step 5: Hold capacity
    if decision == "HOLD" and not ledger.has_hold_capacity(session, ts):
        decision = "APPROVE"
        reasons = ["HOLD_CAPACITY_EXCEEDED"]
        explanation = f"{eng.explanation} Overridden to APPROVE (HOLD_CAPACITY_EXCEEDED)."
    else:
        explanation = eng.explanation

    # Step 6: Freeze
    do_freeze = decision == "DECLINE" and eng.freeze
    actions: list[dict[str, Any]] = [{"type": "FREEZE", "account_id": account_id}] if do_freeze else []

    # Step 7: Apply & store
    bal = ledger.apply_money_out(session, seq, event, ts, decision, do_freeze)
    if ev_type == "TRANSFER":
        session.transfers_by_seq[seq] = event["counterparty"]["account_id"]
    session.history.append(HistoryEntry(seq=seq, type=ev_type, ts=ts, event=event))
    body = money_body(decision, reasons, eng.matched_rules, actions, bal, explanation, facts=eng.facts)
    return _record_outcome(session, journal, seq, ev_type, event, fp, 200, body)
