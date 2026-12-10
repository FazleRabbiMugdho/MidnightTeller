import argparse
import asyncio
from datetime import datetime, timedelta, timezone
import json
import math
from time import monotonic
from typing import Any

import httpx

try:
    from rich.console import Console
    from rich.table import Table
except ImportError:
    Console = None  # type: ignore[assignment]
    Table = None  # type: ignore[assignment]

DHAKA = timezone(timedelta(hours=6))


def _ts(offset_s: int) -> str:
    base = datetime(2026, 12, 10, 23, 0, 0, tzinfo=DHAKA)
    return (base + timedelta(seconds=offset_s)).isoformat()


def _customer(cid: str = "C-LOAD") -> dict[str, Any]:
    return {
        "id": cid,
        "segment": "SALARIED",
        "age_band": "26-35",
        "account_age_days": 900,
        "last_active_days": 1,
        "avg_monthly_out": 50000,
        "home_geo": "Dhaka",
    }


def _session_start(sid: str) -> dict[str, Any]:
    return {
        "session_id": sid,
        "seq": 1,
        "type": "SESSION_START",
        "ts": _ts(0),
        "received_at": _ts(1),
        "config": {
            "night_start": _ts(0),
            "night_end": _ts(7200),
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 500,
            "accounts": [{"account_id": "A-LOAD", "customer_id": "C-LOAD", "balance": 1000000}],
            "rules": {
                "version": "v1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [],
            },
        },
    }


def _make_event(sid: str, seq: int) -> dict[str, Any]:
    mod = seq % 3
    if mod == 0:
        return {
            "session_id": sid,
            "seq": seq,
            "type": "LOGIN",
            "ts": _ts(seq),
            "received_at": _ts(seq + 1),
            "customer": _customer(),
            "device_id": "D-1",
            "geo": "Dhaka",
            "success": True,
        }
    if mod == 1:
        return {
            "session_id": sid,
            "seq": seq,
            "type": "MFS_CASHOUT",
            "ts": _ts(seq),
            "received_at": _ts(seq + 1),
            "customer": _customer(),
            "account_id": "A-LOAD",
            "amount": 500,
            "agent_id": "AG-1",
            "geo": "Dhaka",
        }
    return {
        "session_id": sid,
        "seq": seq,
        "type": "TRANSFER",
        "ts": _ts(seq),
        "received_at": _ts(seq + 1),
        "customer": _customer(),
        "account_id": "A-LOAD",
        "amount": 1000,
        "rail": "NPSB",
        "device_id": "D-1",
        "geo": "Dhaka",
        "counterparty": {
            "account_id": "X-100",
            "bank": "City Bank",
            "name": "Test Payee",
            "first_seen": None,
        },
    }


async def _post(client: httpx.AsyncClient, url: str, event: dict[str, Any], latencies: list[float], errors: list[str]) -> dict[str, Any] | None:
    t0 = monotonic()
    try:
        resp = await client.post(url, content=json.dumps(event), timeout=8.0)
    except Exception as exc:
        errors.append(f"{event['session_id']}:{event['seq']} exception={exc}")
        return None
    elapsed_ms = (monotonic() - t0) * 1000.0
    latencies.append(elapsed_ms)
    if resp.status_code >= 500:
        errors.append(f"{event['session_id']}:{event['seq']} status={resp.status_code}")
        return None
    body = resp.json()
    if "balance_after" in body and body["balance_after"] < 0:
        errors.append(f"{event['session_id']}:{event['seq']} negative balance={body['balance_after']}")
    return body


async def _run_night(client: httpx.AsyncClient, base_url: str, night_idx: int, latencies: list[float], errors: list[str]) -> None:
    sid = f"S-LOAD-{night_idx}"
    url = f"{base_url.rstrip('/')}/decide"

    start_body = await _post(client, url, _session_start(sid), latencies, errors)
    if start_body is None or start_body.get("decision") != "ACK":
        errors.append(f"{sid} SESSION_START failed: {start_body}")
        return

    # 30-request burst: seqs 2..29 sequential, [31, 30] out-of-order, plus duplicate of seq 5
    for seq in range(2, 30):
        await _post(client, url, _make_event(sid, seq), latencies, errors)
        if seq == 5:
            dup = _make_event(sid, 5)
            dup["received_at"] = _ts(99)
            await _post(client, url, dup, latencies, errors)

    t31 = asyncio.create_task(_post(client, url, _make_event(sid, 31), latencies, errors))
    await asyncio.sleep(0.01)
    t30 = asyncio.create_task(_post(client, url, _make_event(sid, 30), latencies, errors))
    await asyncio.gather(t31, t30)

    end_ev = {
        "session_id": sid,
        "seq": 32,
        "type": "SESSION_END",
        "ts": _ts(32),
        "received_at": _ts(33),
    }
    await _post(client, url, end_ev, latencies, errors)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return sorted_vals[idx]


async def main_async(base_url: str, nights: int) -> int:
    latencies: list[float] = []
    errors: list[str] = []
    async with httpx.AsyncClient() as client:
        await asyncio.gather(*(_run_night(client, base_url, i, latencies, errors) for i in range(nights)))

    latencies.sort()
    p50 = _percentile(latencies, 50)
    p95 = _percentile(latencies, 95)
    mx = latencies[-1] if latencies else 0.0

    if Console and Table:
        console = Console()
        table = Table(title=f"Night Watch Load Test ({nights} nights)")
        table.add_column("Metric")
        table.add_column("Value", justify="right")
        table.add_row("Requests", str(len(latencies)))
        table.add_row("Errors", str(len(errors)))
        table.add_row("p50 latency", f"{p50:.1f} ms")
        table.add_row("p95 latency", f"{p95:.1f} ms")
        table.add_row("max latency", f"{mx:.1f} ms")
        console.print(table)
    else:
        print(f"requests={len(latencies)} errors={len(errors)} p50={p50:.1f}ms p95={p95:.1f}ms max={mx:.1f}ms")

    for err in errors:
        print(f"ERROR: {err}")
    return 1 if errors else 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Night Watch concurrent load test")
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--nights", type=int, default=5)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main_async(args.base_url, args.nights)))


if __name__ == "__main__":
    main()
