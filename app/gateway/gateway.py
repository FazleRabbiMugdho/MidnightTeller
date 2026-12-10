import asyncio
from time import monotonic
from typing import Any

from app.config import get_settings
from app.contracts.compiler import RuleCompiler
from app.contracts.engine import HistoryEntry, RuleEngine
from app.contracts.events import MONEY, MONEY_IN, MONEY_OUT
from app.contracts.gateway import AccountSnapshot, SessionSnapshot
from app.contracts.rules import CompiledRuleset, RawRuleset
from app.contracts.storage import Journal, JournalRecord, RecoveredSession, SessionRecovery
from app.contracts.timeutil import parse_ts
from app.gateway import ledger
from app.gateway.errors import ApiError
from app.gateway.pipeline import process_event
from app.gateway.sequencer import ProcessFn, Sequencer, fingerprint
from app.gateway.session import AccountState, SessionState, StoredResponse
from app.gateway.validation import validate_event_schema, validate_raw_json


class RealGateway:
    """Production Night Watch gateway with validation, sequencing, ledger, and recovery."""

    def __init__(
        self,
        engine: RuleEngine,
        compiler: RuleCompiler,
        journal: Journal,
        recovery: SessionRecovery,
        *,
        session_idle_evict_s: float | None = None,
    ) -> None:
        self._engine = engine
        self._compiler = compiler
        self._journal = journal
        self._recovery = recovery
        self._idle_evict_s = (
            float(session_idle_evict_s)
            if session_idle_evict_s is not None
            else float(get_settings().session_idle_evict_s)
        )
        self._sessions: dict[str, SessionState] = {}
        self._create_locks: dict[str, asyncio.Lock] = {}
        self._sequencer = Sequencer(on_give_up=self._on_give_up)
        self._evict_task: asyncio.Task[None] | None = None

    def _on_give_up(self, session: SessionState, seq: int) -> None:
        self._journal.record(
            JournalRecord(session_id=session.session_id, seq=seq, kind="given_up")
        )

    def _make_process_fn(self) -> ProcessFn:
        async def _run(session: SessionState, event: dict[str, Any], fp: str) -> tuple[int, dict[str, Any]]:
            return await process_event(session, event, fp, self._engine, self._compiler, self._journal)

        return _run

    @staticmethod
    def _session_from_config(session_id: str, config: dict[str, Any]) -> SessionState:
        accounts = {
            acc["account_id"]: AccountState(
                account_id=acc["account_id"],
                customer_id=acc["customer_id"],
                available=acc["balance"],
            )
            for acc in config["accounts"]
        }
        return SessionState(
            session_id=session_id,
            config=config,
            gap_timeout_ms=config["gap_timeout_ms"],
            hold_capacity_per_hour=config["hold_capacity_per_hour"],
            accounts=accounts,
        )

    @classmethod
    def _reconstruct_session(cls, rec: RecoveredSession) -> SessionState:
        session = cls._session_from_config(rec.session_id, rec.config)
        max_seq = 0
        for r in sorted(rec.records, key=lambda item: item.seq):
            max_seq = max(max_seq, r.seq)
            if r.kind == "given_up":
                session.given_up.add(r.seq)
                continue

            if r.fingerprint is not None and r.status is not None and r.body is not None:
                session.stored[r.seq] = StoredResponse(
                    fingerprint=r.fingerprint,
                    status=r.status,
                    body=r.body,
                )
                session.recent.append(
                    {
                        "seq": r.seq,
                        "type": r.event_type,
                        "status": r.status,
                        "decision": r.body.get("decision"),
                        "reason_codes": r.body.get("reason_codes", []),
                        "matched_rules": r.body.get("matched_rules", []),
                    }
                )
            if r.compiled is not None:
                session.ruleset = CompiledRuleset.model_validate(r.compiled)

            ev = r.payload
            if ev is None:
                continue
            ts = parse_ts(ev["ts"])
            if ts is not None:
                session.history.append(HistoryEntry(seq=r.seq, type=ev["type"], ts=ts, event=ev))

            ev_type = ev["type"]
            if ev_type == "SESSION_END":
                session.ended = True
            elif ev_type == "ANALYST_VERDICT":
                ledger.apply_verdict(session, ev["ref_seq"], ev["verdict"])
            elif ev_type in MONEY_IN:
                ledger.credit_money_in(session, ev["account_id"], ev["amount"])
            elif ev_type in MONEY_OUT:
                if ev_type == "TRANSFER":
                    session.transfers_by_seq[r.seq] = ev["counterparty"]["account_id"]
                body = r.body or {}
                decision = body.get("decision")
                if decision in ("APPROVE", "HOLD", "DECLINE") and ts is not None:
                    actions = body.get("actions") or []
                    do_freeze = any(
                        isinstance(a, dict) and a.get("type") == "FREEZE" for a in actions
                    )
                    ledger.apply_money_out(session, r.seq, ev, ts, decision, do_freeze)

        session.next_seq = max_seq + 1
        return session

    def evict_idle_once(self) -> int:
        """Evict sessions idle beyond threshold with empty buffers and no active pump."""
        now = monotonic()
        to_evict = [
            sid
            for sid, sess in self._sessions.items()
            if (now - sess.last_touch) > self._idle_evict_s
            and not sess.buffer
            and (sess.pump_task is None or sess.pump_task.done())
        ]
        for sid in to_evict:
            self._sessions.pop(sid, None)
            self._create_locks.pop(sid, None)
        return len(to_evict)

    async def _evict_loop(self) -> None:
        while True:
            await asyncio.sleep(300)
            self.evict_idle_once()

    async def startup(self) -> None:
        await self._journal.start()
        if self._evict_task is None or self._evict_task.done():
            self._evict_task = asyncio.create_task(self._evict_loop())

    async def shutdown(self) -> None:
        if self._evict_task is not None and not self._evict_task.done():
            self._evict_task.cancel()
            try:
                await self._evict_task
            except asyncio.CancelledError:
                pass
        self._evict_task = None

        for sess in self._sessions.values():
            if sess.pump_task is not None and not sess.pump_task.done():
                sess.pump_task.cancel()
                try:
                    await sess.pump_task
                except asyncio.CancelledError:
                    pass

        await self._journal.stop()

    async def decide(self, raw_body: bytes) -> tuple[int, dict[str, Any]]:
        try:
            event = validate_raw_json(raw_body)
            validate_event_schema(event)

            sid: str = event["session_id"]
            ev_type: str = event["type"]

            if ev_type == "RULES_UPDATE":
                self._compiler.prefetch(RawRuleset.model_validate(event["rules"]))

            if ev_type == "SESSION_START":
                lock = self._create_locks.setdefault(sid, asyncio.Lock())
                async with lock:
                    session = self._sessions.get(sid)
                    if session is None:
                        session = self._session_from_config(sid, event["config"])
                        self._sessions[sid] = session
                        self._journal.record_session(sid, event["config"])
            else:
                session = self._sessions.get(sid)
                if session is None:
                    lock = self._create_locks.setdefault(sid, asyncio.Lock())
                    async with lock:
                        session = self._sessions.get(sid)
                        if session is None:
                            rec = await self._recovery.load(sid)
                            if rec is None:
                                raise ApiError("UNKNOWN_SESSION")
                            session = self._reconstruct_session(rec)
                            self._sessions[sid] = session

            if ev_type in MONEY:
                if event["account_id"] not in session.accounts:
                    raise ApiError("UNKNOWN_ACCOUNT")
                if (
                    ev_type == "TRANSFER"
                    and event["rail"] == "INTERNAL"
                    and event["counterparty"]["account_id"] not in session.accounts
                ):
                    raise ApiError("UNKNOWN_ACCOUNT")

            fp = fingerprint(event)
            return await self._sequencer.submit(session, event, fp, self._make_process_fn())
        except ApiError as err:
            return err.to_response()

    def list_sessions(self) -> list[dict[str, Any]]:
        return [
            {
                "session_id": s.session_id,
                "next_seq": s.next_seq,
                "processed": len(s.stored),
                "ended": s.ended,
            }
            for s in self._sessions.values()
        ]

    def session_snapshot(self, session_id: str) -> SessionSnapshot | None:
        s = self._sessions.get(session_id)
        if s is None:
            return None
        return SessionSnapshot(
            session_id=s.session_id,
            next_seq=s.next_seq,
            processed=len(s.stored),
            given_up=sorted(s.given_up),
            buffered=sorted(s.buffer),
            ruleset_version=s.ruleset.version if s.ruleset else None,
            rule_ids=[r.id for r in s.ruleset.rules] if s.ruleset else [],
            accounts=[
                AccountSnapshot(
                    account_id=acc.account_id,
                    customer_id=acc.customer_id,
                    available=acc.available,
                    frozen=acc.frozen,
                )
                for acc in s.accounts.values()
            ],
            open_holds=sum(1 for h in s.holds.values() if h.open),
            capacity_used=dict(s.capacity_used),
            confirmed_fraud_payees=sorted(s.confirmed_fraud_payees),
            ended=s.ended,
            recent=list(s.recent),
        )
