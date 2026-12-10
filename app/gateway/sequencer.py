import asyncio
from collections.abc import Awaitable, Callable
import hashlib
import json
from time import monotonic
from typing import Any

from app.gateway.errors import ApiError
from app.gateway.session import BufferedItem, SessionState, StoredResponse

ProcessFn = Callable[[SessionState, dict[str, Any], str], Awaitable[tuple[int, dict[str, Any]]]]
GiveUpFn = Callable[[SessionState, int], None]


def fingerprint(event: dict[str, Any]) -> str:
    """Return canonical SHA-256 fingerprint of an event excluding received_at."""
    canonical = json.dumps(
        {k: v for k, v in event.items() if k != "received_at"},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class Sequencer:
    """Per-session sequencing pump enforcing strict seq order, gap timeout, and idempotency."""

    def __init__(self, on_give_up: GiveUpFn | None = None) -> None:
        self._on_give_up = on_give_up

    async def submit(
        self,
        session: SessionState,
        event: dict[str, Any],
        fp: str,
        process_fn: ProcessFn,
    ) -> tuple[int, dict[str, Any]]:
        """Submit a validated event into the session's sequencing pipeline."""
        seq: int = event["seq"]
        fut: asyncio.Future[tuple[int, dict[str, Any]]]

        async with session.lock:
            session.last_touch = monotonic()

            if seq in session.stored:
                rec = session.stored[seq]
                if rec.fingerprint != fp:
                    raise ApiError("PAYLOAD_MISMATCH")
                return rec.status, rec.body

            if seq in session.given_up:
                raise ApiError("STALE_SEQ")

            if seq == session.in_flight_seq:
                if session.in_flight_fp != fp:
                    raise ApiError("PAYLOAD_MISMATCH")
                assert session.in_flight_future is not None
                fut = session.in_flight_future
            elif seq in session.buffer:
                item = session.buffer[seq]
                if item.fingerprint != fp:
                    raise ApiError("PAYLOAD_MISMATCH")
                fut = item.future
            else:
                fut = asyncio.get_running_loop().create_future()
                session.buffer[seq] = BufferedItem(event=event, fingerprint=fp, future=fut)

                if seq > session.next_seq:
                    now = monotonic()
                    for missing_seq in range(session.next_seq, seq):
                        if (
                            missing_seq not in session.stored
                            and missing_seq not in session.given_up
                            and missing_seq not in session.buffer
                            and missing_seq != session.in_flight_seq
                        ):
                            session.first_observed.setdefault(missing_seq, now)

                if session.pump_task is None or session.pump_task.done():
                    session.pump_task = asyncio.create_task(self._pump(session, process_fn))
                session.cond.notify_all()

        return await asyncio.shield(fut)

    async def _pump(self, session: SessionState, process_fn: ProcessFn) -> None:
        async with session.lock:
            while True:
                while session.next_seq in session.buffer:
                    seq = session.next_seq
                    item = session.buffer.pop(seq)
                    session.first_observed.pop(seq, None)
                    session.in_flight_seq = seq
                    session.in_flight_fp = item.fingerprint
                    session.in_flight_future = item.future

                    session.lock.release()
                    try:
                        status, body = await process_fn(session, item.event, item.fingerprint)
                    except BaseException as exc:
                        await session.lock.acquire()
                        session.in_flight_seq = None
                        session.in_flight_fp = None
                        session.in_flight_future = None
                        if not item.future.done():
                            if isinstance(exc, asyncio.CancelledError):
                                item.future.cancel()
                            else:
                                item.future.set_exception(exc)
                        raise

                    await session.lock.acquire()
                    session.in_flight_seq = None
                    session.in_flight_fp = None
                    session.in_flight_future = None
                    session.stored[seq] = StoredResponse(
                        fingerprint=item.fingerprint,
                        status=status,
                        body=body,
                    )
                    session.next_seq = seq + 1
                    if not item.future.done():
                        item.future.set_result((status, body))

                if not session.buffer:
                    break

                missing_seq = session.next_seq
                now = monotonic()
                first = session.first_observed.setdefault(missing_seq, now)
                deadline = first + (session.gap_timeout_ms / 1000.0)
                if now >= deadline:
                    session.given_up.add(missing_seq)
                    session.first_observed.pop(missing_seq, None)
                    if self._on_give_up is not None:
                        self._on_give_up(session, missing_seq)
                    session.next_seq = missing_seq + 1
                    continue

                try:
                    await asyncio.wait_for(session.cond.wait(), timeout=max(0.005, deadline - now))
                except asyncio.TimeoutError:
                    pass
