import asyncio
import random

import pytest

from app.gateway.errors import ApiError
from app.gateway.sequencer import Sequencer, fingerprint
from app.gateway.session import AccountState, SessionState


def _make_session(gap_timeout_ms: int = 120) -> SessionState:
    return SessionState(
        session_id="S-SEQ",
        config={},
        gap_timeout_ms=gap_timeout_ms,
        hold_capacity_per_hour=2,
        accounts={"A-1": AccountState(account_id="A-1", customer_id="C-1", available=10000)},
    )


def _ev(seq: int, amount: int = 100, received_at: str = "2026-12-10T23:00:01+06:00") -> dict:
    return {
        "session_id": "S-SEQ",
        "seq": seq,
        "type": "TRANSFER",
        "ts": f"2026-12-10T23:00:{seq:02d}+06:00",
        "received_at": received_at,
        "amount": amount,
    }


def test_fingerprint_excludes_received_at() -> None:
    e1 = _ev(1, received_at="2026-12-10T23:00:01+06:00")
    e2 = _ev(1, received_at="2026-12-10T23:00:59+06:00")
    e3 = _ev(1, amount=200)
    assert fingerprint(e1) == fingerprint(e2)
    assert fingerprint(e1) != fingerprint(e3)


async def test_sequential_order() -> None:
    seqr = Sequencer()
    sess = _make_session()
    order: list[int] = []

    async def proc(s: SessionState, ev: dict, fp: str) -> tuple[int, dict]:
        order.append(ev["seq"])
        return 200, {"seq": ev["seq"]}

    for n in (1, 2, 3):
        ev = _ev(n)
        status, body = await seqr.submit(sess, ev, fingerprint(ev), proc)
        assert status == 200
        assert body == {"seq": n}

    assert order == [1, 2, 3]


async def test_out_of_order_waits_for_earlier_seq() -> None:
    seqr = Sequencer(on_give_up=None)
    sess = _make_session(gap_timeout_ms=250)
    order: list[int] = []

    async def proc(s: SessionState, ev: dict, fp: str) -> tuple[int, dict]:
        order.append(ev["seq"])
        return 200, {"seq": ev["seq"]}

    ev1 = _ev(1)
    await seqr.submit(sess, ev1, fingerprint(ev1), proc)

    ev3 = _ev(3)
    ev4 = _ev(4)
    t4 = asyncio.create_task(seqr.submit(sess, ev4, fingerprint(ev4), proc))
    await asyncio.sleep(0.02)
    assert order == [1]  # seq 4 is buffered waiting for 2,3

    ev2 = _ev(2)
    await seqr.submit(sess, ev2, fingerprint(ev2), proc)
    await asyncio.sleep(0.02)
    assert order == [1, 2]  # still waiting for 3

    await seqr.submit(sess, ev3, fingerprint(ev3), proc)
    res4 = await t4
    assert res4 == (200, {"seq": 4})
    assert order == [1, 2, 3, 4]


async def test_duplicate_processed_buffered_and_inflight_and_mismatch() -> None:
    seqr = Sequencer()
    sess = _make_session(gap_timeout_ms=200)
    calls = 0
    started = asyncio.Event()
    release = asyncio.Event()

    async def proc(s: SessionState, ev: dict, fp: str) -> tuple[int, dict]:
        nonlocal calls
        calls += 1
        if ev["seq"] == 1:
            started.set()
            await release.wait()
        return 200, {"seq": ev["seq"], "calls": calls}

    # In-flight duplicate + mismatch
    e1 = _ev(1)
    t1 = asyncio.create_task(seqr.submit(sess, e1, fingerprint(e1), proc))
    await started.wait()

    e1_dup = _ev(1, received_at="2026-12-10T23:05:00+06:00")
    t1_dup = asyncio.create_task(seqr.submit(sess, e1_dup, fingerprint(e1_dup), proc))

    e1_bad = _ev(1, amount=999)
    with pytest.raises(ApiError) as exc_inflight:
        await seqr.submit(sess, e1_bad, fingerprint(e1_bad), proc)
    assert exc_inflight.value.code == "PAYLOAD_MISMATCH"

    release.set()
    r1, r1_dup = await asyncio.gather(t1, t1_dup)
    assert r1 == r1_dup == (200, {"seq": 1, "calls": 1})

    # Processed duplicate + mismatch
    r1_late = await seqr.submit(sess, e1_dup, fingerprint(e1_dup), proc)
    assert r1_late == (200, {"seq": 1, "calls": 1})
    with pytest.raises(ApiError) as exc_stored:
        await seqr.submit(sess, e1_bad, fingerprint(e1_bad), proc)
    assert exc_stored.value.code == "PAYLOAD_MISMATCH"

    # Buffered duplicate + mismatch (seq 3 buffered while seq 2 missing)
    e3 = _ev(3)
    e3_dup = _ev(3, received_at="2026-12-10T23:09:00+06:00")
    e3_bad = _ev(3, amount=777)
    t3 = asyncio.create_task(seqr.submit(sess, e3, fingerprint(e3), proc))
    await asyncio.sleep(0.01)
    t3_dup = asyncio.create_task(seqr.submit(sess, e3_dup, fingerprint(e3_dup), proc))

    with pytest.raises(ApiError) as exc_buf:
        await seqr.submit(sess, e3_bad, fingerprint(e3_bad), proc)
    assert exc_buf.value.code == "PAYLOAD_MISMATCH"

    e2 = _ev(2)
    await seqr.submit(sess, e2, fingerprint(e2), proc)
    assert await t3 == await t3_dup == (200, {"seq": 3, "calls": 3})


async def test_gap_timeout_and_stale_seq() -> None:
    given_up_seqs: list[int] = []
    seqr = Sequencer(on_give_up=lambda _s, m: given_up_seqs.append(m))
    sess = _make_session(gap_timeout_ms=100)

    async def proc(s: SessionState, ev: dict, fp: str) -> tuple[int, dict]:
        return 200, {"seq": ev["seq"]}

    for n in (1, 2):
        e = _ev(n)
        await seqr.submit(sess, e, fingerprint(e), proc)

    # Drop seq 3, send seq 4
    e4 = _ev(4)
    res4 = await seqr.submit(sess, e4, fingerprint(e4), proc)
    assert res4 == (200, {"seq": 4})
    assert given_up_seqs == [3]
    assert 3 in sess.given_up

    # Late arrival of seq 3 gets STALE_SEQ
    e3 = _ev(3)
    with pytest.raises(ApiError) as exc_stale:
        await seqr.submit(sess, e3, fingerprint(e3), proc)
    assert exc_stale.value.code == "STALE_SEQ"


async def test_concurrent_30_request_burst() -> None:
    seqr = Sequencer()
    sess = _make_session(gap_timeout_ms=500)
    order: list[int] = []

    async def proc(s: SessionState, ev: dict, fp: str) -> tuple[int, dict]:
        order.append(ev["seq"])
        await asyncio.sleep(0.001)
        return 200, {"seq": ev["seq"]}

    e1 = _ev(1)
    await seqr.submit(sess, e1, fingerprint(e1), proc)

    seqs = list(range(2, 32))
    random.Random(42).shuffle(seqs)
    tasks = [asyncio.create_task(seqr.submit(sess, _ev(n), fingerprint(_ev(n)), proc)) for n in seqs]
    results = await asyncio.gather(*tasks)

    assert len(results) == 30
    assert order == list(range(1, 32))
