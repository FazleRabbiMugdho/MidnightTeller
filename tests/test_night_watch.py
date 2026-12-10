"""Strict black-box async HTTP test suite for Night Watch.

Only calls GET {BASE_URL}/health and POST {BASE_URL}/decide with an 8s timeout.
Targets BASE_URL (default: http://localhost:8000).
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
import json
import os
from pathlib import Path
import time
from typing import Any
import uuid

import httpx
import pytest

BASE_URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")
REQUEST_TIMEOUT_S = 8.0

_ROOT_DIR = Path(__file__).resolve().parents[1]
_NIGHT0_PATH = _ROOT_DIR / "problem_set" / "Night_Watch_Night_0.json"
if not _NIGHT0_PATH.exists():
    _NIGHT0_PATH = _ROOT_DIR / "fixtures" / "night0.json"

DIMENSION_WEIGHTS: dict[str, int] = {
    "facts": 18,
    "rules": 14,
    "concurrency": 12,
    "ooo": 12,
    "verdicts": 12,
    "ledger": 10,
    "idempotency": 9,
    "validation": 7,
    "isolation": 6,
}

# Module-level scorecard state collected during the pytest session.
_SCORES: dict[str, list[bool]] = defaultdict(list)
_LATENCIES_S: list[float] = []


@pytest.fixture(scope="session", autouse=True)
def _scorecard_reporter():
    yield
    if not _SCORES and not _LATENCIES_S:
        return

    print("\n" + "=" * 64)
    print("NIGHT WATCH · BLACK-BOX SCORECARD")
    print("=" * 64)
    total_estimated = 0.0
    total_weight_run = 0

    for dim, weight in DIMENSION_WEIGHTS.items():
        checks = _SCORES.get(dim, [])
        if not checks:
            print(f"  {dim:<13} weight={weight:>2} | not run")
            continue
        passed = sum(1 for c in checks if c)
        total = len(checks)
        earned = weight * (passed / total)
        total_estimated += earned
        total_weight_run += weight
        print(
            f"  {dim:<13} weight={weight:>2} | checks={passed:>3}/{total:<3} | score={earned:>5.2f}/{weight}"
        )

    max_lat = max(_LATENCIES_S) if _LATENCIES_S else 0.0
    p95_lat = sorted(_LATENCIES_S)[int(0.95 * (len(_LATENCIES_S) - 1))] if _LATENCIES_S else 0.0
    print("-" * 64)
    print(
        f"  ESTIMATED SCORE: {total_estimated:.2f} / 100.00 (executed weight: {total_weight_run}/100)"
    )
    print(
        f"  REQUEST LATENCY: max={max_lat * 1000:.1f} ms | p95={p95_lat * 1000:.1f} ms | "
        f"requests={len(_LATENCIES_S)} (limit: {REQUEST_TIMEOUT_S * 1000:.0f} ms)"
    )
    print("=" * 64)


def _uid(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _customer(
    cid: str = "C-1",
    *,
    segment: str = "SALARIED",
    age_band: str = "26-35",
    account_age_days: int = 365,
    last_active_days: int = 1,
    avg_monthly_out: int = 20000,
    home_geo: str = "Dhaka",
) -> dict[str, Any]:
    return {
        "id": cid,
        "segment": segment,
        "age_band": age_band,
        "account_age_days": account_age_days,
        "last_active_days": last_active_days,
        "avg_monthly_out": avg_monthly_out,
        "home_geo": home_geo,
    }


def _record_check(dim: str | None, ok: bool) -> None:
    if dim is not None:
        _SCORES[dim].append(ok)


def _assert_check(dim: str | None, cond: bool, msg: str) -> None:
    _record_check(dim, bool(cond))
    assert cond, msg


async def _post_decide(
    client: httpx.AsyncClient,
    payload: dict[str, Any] | str | bytes,
) -> tuple[int, dict[str, Any], float]:
    t0 = time.perf_counter()
    if isinstance(payload, (str, bytes)):
        resp = await client.post(
            f"{BASE_URL}/decide",
            content=payload,
            headers={"Content-Type": "application/json"},
            timeout=REQUEST_TIMEOUT_S,
        )
    else:
        resp = await client.post(
            f"{BASE_URL}/decide",
            json=payload,
            timeout=REQUEST_TIMEOUT_S,
        )
    elapsed = time.perf_counter() - t0
    _LATENCIES_S.append(elapsed)
    return resp.status_code, resp.json(), elapsed


def _assert_response_matches(
    dim: str | None,
    actual_status: int,
    actual_body: dict[str, Any],
    expected_status: int,
    expected_body: dict[str, Any],
    *,
    label: str = "",
) -> None:
    _assert_check(
        dim,
        actual_status == expected_status,
        f"[{label}] status {actual_status} != {expected_status}; body={actual_body}",
    )
    if expected_status != 200:
        _assert_check(
            dim,
            actual_body.get("error") == expected_body.get("error"),
            f"[{label}] error {actual_body} != {expected_body}",
        )
        return

    for key in ("decision", "reason_codes", "matched_rules", "actions"):
        if key in expected_body:
            _assert_check(
                dim,
                actual_body.get(key) == expected_body[key],
                f"[{label}] {key}: {actual_body.get(key)!r} != {expected_body[key]!r}",
            )
    if "balance_after" in expected_body and expected_body["balance_after"] is not None:
        _assert_check(
            dim,
            actual_body.get("balance_after") == expected_body["balance_after"],
            f"[{label}] balance_after: {actual_body.get('balance_after')!r} != {expected_body['balance_after']!r}",
        )
    if "facts" in expected_body:
        actual_facts = actual_body.get("facts", {})
        for fk, fv in expected_body["facts"].items():
            _assert_check(
                dim,
                fk in actual_facts and actual_facts[fk] == fv,
                f"[{label}] facts[{fk!r}]: {actual_facts.get(fk, '<MISSING>')!r} != {fv!r}",
            )


@pytest.fixture
async def http() -> httpx.AsyncClient:
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S) as client:
        yield client


# ---------------------------------------------------------------------------
# Health & Night 0 Exact Replay
# ---------------------------------------------------------------------------


async def test_health(http: httpx.AsyncClient) -> None:
    t0 = time.perf_counter()
    resp = await http.get(f"{BASE_URL}/health", timeout=REQUEST_TIMEOUT_S)
    _LATENCIES_S.append(time.perf_counter() - t0)
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


@pytest.mark.night0
async def test_night0_exact_replay(http: httpx.AsyncClient) -> None:
    night0 = json.loads(_NIGHT0_PATH.read_text(encoding="utf-8"))
    deliveries = night0["deliveries"]

    # seq 1 (SESSION_START) sent alone first
    first = deliveries[0]
    st, body, _ = await _post_decide(http, first["event"])
    _assert_response_matches(None, st, body, first["status"], first["body"], label="night0 seq 1")

    # Remaining deliveries, grouping consecutive "ooo" deliveries of the same block with 50ms stagger
    idx = 1
    while idx < len(deliveries):
        d = deliveries[idx]
        if d.get("wave") == "ooo":
            block = d.get("block")
            group = [d]
            idx += 1
            while idx < len(deliveries) and deliveries[idx].get("wave") == "ooo" and deliveries[idx].get("block") == block:
                group.append(deliveries[idx])
                idx += 1

            async def _send_staggered(item: dict[str, Any], delay_s: float) -> tuple[dict[str, Any], int, dict[str, Any]]:
                if delay_s > 0:
                    await asyncio.sleep(delay_s)
                s, b, _ = await _post_decide(http, item["event"])
                return item, s, b

            results = await asyncio.gather(
                *[_send_staggered(item, i * 0.05) for i, item in enumerate(group)]
            )
            for item, s, b in results:
                _assert_response_matches(
                    None, s, b, item["status"], item["body"], label=f"night0 ooo seq {item['event']['seq']}"
                )
        else:
            st, body, _ = await _post_decide(http, d["event"])
            _assert_response_matches(None, st, body, d["status"], d["body"], label=f"night0 seq {d['event']['seq']}")
            idx += 1


# ---------------------------------------------------------------------------
# 1. Facts & Features (18 marks)
# ---------------------------------------------------------------------------


@pytest.mark.facts
async def test_facts_echo_windows_floor_and_pre_update(http: httpx.AsyncClient) -> None:
    sid = _uid("S-F01")
    cust = _customer("C-1", avg_monthly_out=20000, home_geo="Dhaka")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000}],
            "rules": {
                "version": "R-F1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-DIS", "priority": 5, "enabled": False,
                        "text": "If the hour a clock in Dhaka showed when the event happened is 22 or more, then decline it as card testing, and don't check any further rules.",
                    },
                    {
                        "id": "R-UNDEF", "priority": 10, "enabled": True,
                        "text": "If either the customer's external risk score is 50 or more or the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 45 minutes before this one is 1 or more, then decline it as an account takeover, and don't check any further rules.",
                    },
                    {
                        "id": "R-STOP", "priority": 20, "enabled": True,
                        "text": "If both the transaction amount is 5000 Taka or more and the customer's latest SIM swap was 60 minutes ago or less, then hold it for the analysts as an account takeover, and don't check any further rules.",
                    },
                    {
                        "id": "R-UNREACHED", "priority": 30, "enabled": True,
                        "text": "If both the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one is at least 1 and the largest amount among earlier transfers of the same account in the 60 minutes before this one is 1000 Taka or more, then decline it as mule activity, and don't check any further rules.",
                    },
                ],
            },
        },
    })
    _assert_response_matches("facts", st, body, 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, label="S-F01 seq1")

    # seq 2: failed login before RULES_UPDATE
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "LOGIN",
        "ts": "2026-12-10T22:04:00+06:00", "received_at": "2026-12-10T22:04:02+06:00",
        "customer": cust, "device_id": "D-1", "geo": "Dhaka", "success": False,
    })
    _assert_response_matches("facts", st, body, 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, label="S-F01 seq2")

    # seq 3: SIM_SWAP with huge received_at delay trap
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 3, "type": "SIM_SWAP",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:19:50+06:00",
        "customer": cust,
    })
    _assert_response_matches("facts", st, body, 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, label="S-F01 seq3")

    # seq 4: BILL_PAY at 22:15:59 -> floor_minutes(22:05:00, 22:15:59) == 10
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 4, "type": "BILL_PAY",
        "ts": "2026-12-10T22:15:59+06:00", "received_at": "2026-12-10T22:19:55+06:00",
        "customer": cust, "account_id": "A-1", "amount": 5000, "biller_category": "GAS",
    })
    _assert_response_matches("facts", st, body, 200, {
        "decision": "HOLD", "reason_codes": ["ACCOUNT_TAKEOVER"], "matched_rules": ["R-STOP"],
        "actions": [], "balance_after": 95000,
        "facts": {"f.mins_since_sim_swap": 10, "f.out_count_10m": 0, "f.tr_max_60m": None},
    }, label="S-F01 seq4")
    _assert_check("facts", "txn.hour" not in body.get("facts", {}), "disabled rule's txn.hour leaked into facts")
    _assert_check("facts", "event.amount" not in body.get("facts", {}), "event.amount leaked into facts")

    # seq 5: RULES_UPDATE adding f.failed_25m rule
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 5, "type": "RULES_UPDATE",
        "ts": "2026-12-10T22:20:00+06:00", "received_at": "2026-12-10T22:20:00+06:00",
        "rules": {
            "version": "R-F2",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [
                {
                    "id": "R-STOP", "priority": 20, "enabled": True,
                    "text": "If both the transaction amount is 5000 Taka or more and the customer's latest SIM swap was 60 minutes ago or less, then hold it for the analysts as an account takeover, and don't check any further rules.",
                },
                {
                    "id": "R-LOG", "priority": 25, "enabled": True,
                    "text": "If the customer has failed to log in 1 or more times in the 25 minutes before this event, then hold it for the analysts as an account takeover, and keep checking the rest.",
                },
                {
                    "id": "R-UNREACHED", "priority": 30, "enabled": True,
                    "text": "If both the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one is at least 1 and the largest amount among earlier transfers of the same account in the 60 minutes before this one is 1000 Taka or more, then decline it as mule activity, and don't check any further rules.",
                },
            ],
        },
    })
    _assert_response_matches("facts", st, body, 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, label="S-F01 seq5")

    # seq 6: TRANSFER at 22:25:59 -> exact lower bound 22:15:59 in f.out_count_10m == 1, f.failed_25m == 1
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 6, "type": "TRANSFER",
        "ts": "2026-12-10T22:25:59+06:00", "received_at": "2026-12-10T22:26:01+06:00",
        "customer": cust, "account_id": "A-1", "amount": 6000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "BRAC Bank", "name": "Payee One", "first_seen": None},
        "memo": None,
    })
    _assert_response_matches("facts", st, body, 200, {
        "decision": "HOLD", "reason_codes": ["ACCOUNT_TAKEOVER"], "matched_rules": ["R-STOP"],
        "actions": [], "balance_after": 89000,
        "facts": {"f.mins_since_sim_swap": 20, "f.failed_25m": 1, "f.out_count_10m": 1, "f.tr_max_60m": None},
    }, label="S-F01 seq6")


@pytest.mark.facts
async def test_facts_all_six_inclusive_features_and_dhaka_midnight(http: httpx.AsyncClient) -> None:
    sid = _uid("S-F02")
    cust = _customer("C-1", segment="GENERAL", age_band="36-45", avg_monthly_out=0, home_geo="Rajshahi")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T23:50:00+06:00", "received_at": "2026-12-10T23:50:00+06:00",
        "config": {
            "night_start": "2026-12-10T23:50:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
            "rules": {
                "version": "R-INC",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-INC-1", "priority": 10, "enabled": True,
                        "text": "If all of these: the number of different MFS agents among MFS cash-outs of the same account in the 90 minutes before this event, including this one, is at least 2, the largest amount among card payments of the same card in the 120 minutes before this event, including this one, is at least 5000, the largest amount among earlier card payments of the same card in the 30 minutes before this event is at least 5000, the sum of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one, including this one, is at least 999999, and the sum of earlier outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one is at least 999999, then hold it for the analysts as mule activity, and keep checking the rest.",
                    },
                    {
                        "id": "R-INC-2", "priority": 20, "enabled": True,
                        "text": "If all of these: the number of different sending accounts among transfers to the same payee account in the 30 minutes before this event, including this one, is at least 2, the number of different sending accounts among transfers to the same payee account in the 15 minutes before this event, including this one, is at least 2, the number of different sending accounts among transfers to the same payee account in the 60 minutes before this event, including this one, is at least 2, and the number of different sending accounts among earlier transfers to the same payee account in the 60 minutes before this event is at least 2, then decline it as mule activity, and don't check any further rules.",
                    },
                    {
                        "id": "R-BI", "priority": 30, "enabled": True,
                        "text": "If all of these: the hour a clock in Dhaka showed when the event happened is 0, the amount as a percentage of the customer's average monthly outgoing amount is at least 50000, how many days ago the customer first paid this payee is 1, and whether the event was made in the customer's home city is equal to true, then hold it for the analysts as a dormant reactivation, and don't check any further rules.",
                    },
                ],
            },
        },
    })
    _assert_response_matches("facts", st, body, 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, label="S-F02 seq1")

    # seq 2: MFS_CASHOUT at 00:10+06:00 (avg_monthly_out=0, geo != home_geo)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "MFS_CASHOUT",
        "ts": "2026-12-11T00:10:00+06:00", "received_at": "2026-12-11T00:10:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 1000, "agent_id": "AG-1", "geo": "Dhaka",
    })
    _assert_response_matches("facts", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 49000,
        "facts": {
            "f.agents_90m": 1, "f.card_max_120m": None, "f.card_max_30m": None,
            "f.out_sum_30m_inc": 1000, "f.out_sum_30m": 0,
            "f.cp_senders_30m": None, "f.senders_15m": None, "f.senders_to_cp_60m": None, "f.payers_60m": None,
            "txn.hour": 0, "txn.amount_pct_of_monthly_avg": 100000,
            "counterparty.first_seen_days": None, "txn.geo_is_home": False,
        },
    }, label="S-F02 seq2")

    # seq 3: CARD_TXN at 00:15+06:00 (card_max_120m includes current, card_max_30m excludes current, geo_is_home null)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 3, "type": "CARD_TXN",
        "ts": "2026-12-11T00:15:00+06:00", "received_at": "2026-12-11T00:15:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 2500, "card_id": "CARD-1",
        "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"}, "entry_mode": "POS",
    })
    _assert_response_matches("facts", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 46500,
        "facts": {
            "f.agents_90m": 1, "f.card_max_120m": 2500, "f.card_max_30m": None,
            "f.out_sum_30m_inc": 3500, "f.out_sum_30m": 1000, "txn.geo_is_home": None,
        },
    }, label="S-F02 seq3")

    # seq 4: TRANSFER at 00:20+06:00 (cp_senders_30m/senders_15m/senders_to_cp_60m == 1, payers_60m == 0, first_seen_days == 1)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 4, "type": "TRANSFER",
        "ts": "2026-12-11T00:20:00+06:00", "received_at": "2026-12-11T00:20:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 4000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Rajshahi",
        "counterparty": {"account_id": "X-MULE", "bank": "City Bank", "name": "Mule", "first_seen": "2026-12-10"},
    })
    _assert_response_matches("facts", st, body, 200, {
        "decision": "HOLD", "reason_codes": ["DORMANT_REACTIVATION"], "matched_rules": ["R-BI"],
        "actions": [], "balance_after": 42500,
        "facts": {
            "f.cp_senders_30m": 1, "f.senders_15m": 1, "f.senders_to_cp_60m": 1, "f.payers_60m": 0,
            "f.out_sum_30m_inc": 7500, "f.out_sum_30m": 3500,
            "txn.hour": 0, "counterparty.first_seen_days": 1, "txn.geo_is_home": True,
        },
    }, label="S-F02 seq4")


# ---------------------------------------------------------------------------
# 2. Rule Engine & Natural-Language Compilation (14 marks)
# ---------------------------------------------------------------------------


@pytest.mark.rules
async def test_rules_types_missing_not_nfc_tiebreak_and_replacement(http: httpx.AsyncClient) -> None:
    sid = _uid("S-E01")
    cust = _customer("C-1", segment="ELDERLY", age_band="60+", avg_monthly_out=10000)

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 100000}],
            "rules": {
                "version": "R-ENG-1",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-TYPE", "priority": 5, "enabled": True,
                        "text": "Decline it as card testing and don't check any further rules if either whether the payee is new equals the number 1 or the transaction amount equals the string \"7000\".",
                    },
                    {
                        "id": "R-2", "priority": 10, "enabled": True,
                        "text": "If both all of an empty list of conditions are met, which is always true, and it is not the case that either what the merchant sells is not equal to \"GROCERY\" or the merchant's country is none of these: \"BD\", then hold it for the analysts as a dormant reactivation, and keep checking the rest.",
                    },
                    {
                        "id": "R-10", "priority": 10, "enabled": True,
                        "text": "If all of these: the memo contains any of these, ignoring case: \"café\", \"জরুরি\", \"bkash\", it is not the case that the transfer rail is one of an empty list of values, which is never true, and either the memo contains any of these, ignoring case: \"\" or the transaction amount is less than 0, then decline it as a social engineering scam, and don't check any further rules.",
                    },
                    {
                        "id": "R-AFTER", "priority": 20, "enabled": True,
                        "text": "If the transaction amount is at least 1 Taka, then approve it with no fraud reason, and keep checking the rest.",
                    },
                ],
            },
        },
    })
    _assert_response_matches("rules", st, body, 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, label="S-E01 seq1")

    # seq 2: R-10 ("R-10" < "R-2" codepoint tie-break!) matches NFC decomposed "cafe\u0301" and stops
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "TRANSFER",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 7000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "DBBL", "name": "Caller", "first_seen": None},
        "memo": "urgent cafe\u0301 ফি",
    })
    _assert_response_matches("rules", st, body, 200, {
        "decision": "DECLINE", "reason_codes": ["SOCIAL_ENGINEERING_SCAM"],
        "matched_rules": ["R-10"], "actions": [], "balance_after": 100000,
        "facts": {"counterparty.is_new": True},
    }, label="S-E01 seq2")

    # seq 3: memo "" does not trigger R-10; R-2 (not(any([missing, missing]))) + R-AFTER match
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 3, "type": "TRANSFER",
        "ts": "2026-12-10T22:10:00+06:00", "received_at": "2026-12-10T22:10:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 7000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "DBBL", "name": "Caller", "first_seen": None},
        "memo": "",
    })
    _assert_response_matches("rules", st, body, 200, {
        "decision": "HOLD", "reason_codes": ["DORMANT_REACTIVATION"],
        "matched_rules": ["R-2", "R-AFTER"], "actions": [], "balance_after": 93000,
        "facts": {"counterparty.is_new": True},
    }, label="S-E01 seq3")

    # seq 4: RULES_UPDATE complete replacement (empty ruleset drops R-2/R-10/R-AFTER)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 4, "type": "RULES_UPDATE",
        "ts": "2026-12-10T22:12:00+06:00", "received_at": "2026-12-10T22:12:00+06:00",
        "rules": {"version": "R-ENG-2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
    })
    _assert_response_matches("rules", st, body, 200, {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [], "actions": []}, label="S-E01 seq4")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 5, "type": "TRANSFER",
        "ts": "2026-12-10T22:15:00+06:00", "received_at": "2026-12-10T22:15:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 1000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "DBBL", "name": "Caller", "first_seen": None},
        "memo": "জরুরি",
    })
    _assert_response_matches("rules", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 92000,
    }, label="S-E01 seq5")


# ---------------------------------------------------------------------------
# 3. Concurrency / Rush Hour (12 marks)
# ---------------------------------------------------------------------------


@pytest.mark.concurrency
async def test_concurrency_rush_hour_30_requests(http: httpx.AsyncClient) -> None:
    sid = _uid("S-C30")
    cust = _customer("C-1")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 50,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
            "rules": {"version": "R-RUSH", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
        },
    })
    _assert_response_matches("concurrency", st, body, 200, {"decision": "ACK"}, label="S-C30 seq1")

    # Fire 30 concurrent money-out events (seq 2..31, amount 5000 each -> first 10 APPROVE, next 20 INSUFFICIENT_FUNDS)
    async def _send_bill(seq: int) -> tuple[int, int, dict[str, Any]]:
        sec = seq
        ts = f"2026-12-10T22:00:{sec:02d}+06:00"
        s, b, _ = await _post_decide(http, {
            "session_id": sid, "seq": seq, "type": "BILL_PAY",
            "ts": ts, "received_at": ts,
            "customer": cust, "account_id": "A-1", "amount": 5000, "biller_category": "UTILITY",
        })
        return seq, s, b

    # Launch in interleaved order so sequencer & per-session lock are both stressed
    seqs = list(range(2, 32))
    shuffled = seqs[1::2] + seqs[0::2]
    results = await asyncio.gather(*[_send_bill(seq) for seq in shuffled])

    by_seq = {seq: (s, b) for seq, s, b in results}
    for seq in seqs:
        s, b = by_seq[seq]
        if seq <= 11:
            expected_bal = 50000 - (seq - 1) * 5000
            _assert_response_matches("concurrency", s, b, 200, {
                "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
                "balance_after": expected_bal,
            }, label=f"S-C30 seq{seq}")
        else:
            _assert_response_matches("concurrency", s, b, 200, {
                "decision": "DECLINE", "reason_codes": ["INSUFFICIENT_FUNDS"], "matched_rules": [], "actions": [],
                "balance_after": 0,
            }, label=f"S-C30 seq{seq}")
        _assert_check("concurrency", b["balance_after"] >= 0, f"negative balance on seq {seq}")


# ---------------------------------------------------------------------------
# 4. Out-of-Order & Gap Handling (12 marks)
# ---------------------------------------------------------------------------


@pytest.mark.ooo
async def test_ooo_staggered_arrival(http: httpx.AsyncClient) -> None:
    sid = _uid("S-OOO1")
    cust = _customer("C-1")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 20000}],
            "rules": {
                "version": "R-OOO",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [{
                    "id": "R-FAIL1", "priority": 10, "enabled": True,
                    "text": "If the customer has failed to log in 1 or more times in the 30 minutes before this event, then hold it for the analysts as an account takeover, and don't check any further rules.",
                }],
            },
        },
    })
    _assert_response_matches("ooo", st, body, 200, {"decision": "ACK"}, label="S-OOO1 seq1")

    async def _send_seq3() -> tuple[int, dict[str, Any]]:
        s, b, _ = await _post_decide(http, {
            "session_id": sid, "seq": 3, "type": "TRANSFER",
            "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:02+06:00",
            "customer": cust, "account_id": "A-1", "amount": 5000, "rail": "NPSB",
            "device_id": "D-1", "geo": "Dhaka",
            "counterparty": {"account_id": "X-1", "bank": "EBL", "name": "Payee", "first_seen": None},
        })
        return s, b

    async def _send_seq2() -> tuple[int, dict[str, Any]]:
        await asyncio.sleep(0.08)  # 80ms stagger
        s, b, _ = await _post_decide(http, {
            "session_id": sid, "seq": 2, "type": "LOGIN",
            "ts": "2026-12-10T22:02:00+06:00", "received_at": "2026-12-10T22:02:01+06:00",
            "customer": cust, "device_id": "D-1", "geo": "Dhaka", "success": False,
        })
        return s, b

    (s3, b3), (s2, b2) = await asyncio.gather(_send_seq3(), _send_seq2())
    _assert_response_matches("ooo", s2, b2, 200, {"decision": "ACK"}, label="S-OOO1 seq2")
    _assert_response_matches("ooo", s3, b3, 200, {
        "decision": "HOLD", "reason_codes": ["ACCOUNT_TAKEOVER"], "matched_rules": ["R-FAIL1"],
        "actions": [], "balance_after": 15000, "facts": {"f.failed_logins_30m": 1},
    }, label="S-OOO1 seq3")


@pytest.mark.ooo
async def test_ooo_gap_timeout_stale_seq_and_history_exclusion(http: httpx.AsyncClient) -> None:
    sid = _uid("S-GAP")
    cust = _customer("C-1")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 20000}],
            "rules": {
                "version": "R-GAP",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [{
                    "id": "R-FAIL1", "priority": 10, "enabled": True,
                    "text": "If the customer has failed to log in 1 or more times in the 30 minutes before this event, then hold it for the analysts as an account takeover, and don't check any further rules.",
                }],
            },
        },
    })
    _assert_response_matches("ooo", st, body, 200, {"decision": "ACK"}, label="S-GAP seq1")

    # Skip seq 2, send seq 3 -> waits ~1500ms, then completes < 8s
    st3, b3, elapsed3 = await _post_decide(http, {
        "session_id": sid, "seq": 3, "type": "TRANSFER",
        "ts": "2026-12-10T22:08:00+06:00", "received_at": "2026-12-10T22:08:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 2000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "EBL", "name": "Payee", "first_seen": None},
    })
    _assert_check("ooo", 1.3 <= elapsed3 < 8.0, f"gap timeout latency out of range: {elapsed3:.3f}s")
    _assert_response_matches("ooo", st3, b3, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
        "balance_after": 18000, "facts": {"f.failed_logins_30m": 0},
    }, label="S-GAP seq3")

    # Wait 4.2s, then send dropped seq 2 -> 409 STALE_SEQ
    await asyncio.sleep(4.2)
    st2, b2, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "LOGIN",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:13:00+06:00",
        "customer": cust, "device_id": "D-1", "geo": "Dhaka", "success": False,
    })
    _assert_response_matches("ooo", st2, b2, 409, {"error": "STALE_SEQ"}, label="S-GAP late seq2")

    # seq 4 must NOT see dropped seq 2 in history
    st4, b4, _ = await _post_decide(http, {
        "session_id": sid, "seq": 4, "type": "TRANSFER",
        "ts": "2026-12-10T22:10:00+06:00", "received_at": "2026-12-10T22:10:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 1000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "EBL", "name": "Payee", "first_seen": "2026-12-10"},
    })
    _assert_response_matches("ooo", st4, b4, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
        "balance_after": 17000, "facts": {"f.failed_logins_30m": 0},
    }, label="S-GAP seq4")


# ---------------------------------------------------------------------------
# 5. Consequences / Taka Saved & Analyst Verdicts (12 marks)
# ---------------------------------------------------------------------------


@pytest.mark.verdicts
async def test_verdicts_internal_hold_fraud_and_confirmed_fraud(http: httpx.AsyncClient) -> None:
    sid = _uid("S-VER")
    c1 = _customer("C-1", avg_monthly_out=30000)
    c2 = _customer("C-2", avg_monthly_out=10000)

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 10,
            "gap_timeout_ms": 1500,
            "accounts": [
                {"account_id": "A-1", "customer_id": "C-1", "balance": 50000},
                {"account_id": "A-2", "customer_id": "C-2", "balance": 10000},
            ],
            "rules": {
                "version": "R-VER",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-CF", "priority": 10, "enabled": True,
                        "text": "If the bank's analysts have confirmed this payee as a fraudster, then decline it as mule activity, and don't check any further rules.",
                    },
                    {
                        "id": "R-HOLD-AMT", "priority": 20, "enabled": True,
                        "text": "If the transaction amount is 20000 Taka or more, then hold it for the analysts as mule activity, and don't check any further rules.",
                    },
                ],
            },
        },
    })
    _assert_response_matches("verdicts", st, body, 200, {"decision": "ACK"}, label="S-VER seq1")

    # seq 2: INTERNAL transfer 20000 A-1 -> A-2 -> HOLD
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "TRANSFER",
        "ts": "2026-12-10T22:02:00+06:00", "received_at": "2026-12-10T22:02:00+06:00",
        "customer": c1, "account_id": "A-1", "amount": 20000, "rail": "INTERNAL",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "A-2", "bank": "Byte City Bank", "name": "C2", "first_seen": None},
    })
    _assert_response_matches("verdicts", st, body, 200, {
        "decision": "HOLD", "reason_codes": ["MULE_ACTIVITY"], "matched_rules": ["R-HOLD-AMT"],
        "actions": [], "balance_after": 30000, "facts": {"counterparty.confirmed_fraud": False},
    }, label="S-VER seq2")

    # seq 3: A-2 tries 15000 -> INSUFFICIENT_FUNDS (hold not credited yet)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 3, "type": "BILL_PAY",
        "ts": "2026-12-10T22:03:00+06:00", "received_at": "2026-12-10T22:03:00+06:00",
        "customer": c2, "account_id": "A-2", "amount": 15000, "biller_category": "GAS",
    })
    _assert_response_matches("verdicts", st, body, 200, {
        "decision": "DECLINE", "reason_codes": ["INSUFFICIENT_FUNDS"], "balance_after": 10000,
    }, label="S-VER seq3")

    # seq 4 & seq 5: LEGIT verdict credits A-2 (+20000); repeat verdict is no-op
    for seq in (4, 5):
        st, body, _ = await _post_decide(http, {
            "session_id": sid, "seq": seq, "type": "ANALYST_VERDICT",
            "ts": f"2026-12-10T22:0{seq}:00+06:00", "received_at": f"2026-12-10T22:0{seq}:00+06:00",
            "ref_seq": 2, "verdict": "LEGIT",
        })
        _assert_response_matches("verdicts", st, body, 200, {"decision": "ACK"}, label=f"S-VER seq{seq}")

    # seq 6: A-2 spends 15000 -> balance_after 15000 (not 35000)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 6, "type": "BILL_PAY",
        "ts": "2026-12-10T22:06:00+06:00", "received_at": "2026-12-10T22:06:00+06:00",
        "customer": c2, "account_id": "A-2", "amount": 15000, "biller_category": "GAS",
    })
    _assert_response_matches("verdicts", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "balance_after": 15000,
    }, label="S-VER seq6")

    # seq 7: APPROVED transfer to X-MULE (5000), then seq 8 FRAUD verdict marks X-MULE confirmed_fraud
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 7, "type": "TRANSFER",
        "ts": "2026-12-10T22:07:00+06:00", "received_at": "2026-12-10T22:07:00+06:00",
        "customer": c1, "account_id": "A-1", "amount": 5000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-MULE", "bank": "City Bank", "name": "Mule", "first_seen": None},
    })
    _assert_response_matches("verdicts", st, body, 200, {
        "decision": "APPROVE", "balance_after": 25000, "facts": {"counterparty.confirmed_fraud": False},
    }, label="S-VER seq7")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 8, "type": "ANALYST_VERDICT",
        "ts": "2026-12-10T22:08:00+06:00", "received_at": "2026-12-10T22:08:00+06:00",
        "ref_seq": 7, "verdict": "FRAUD",
    })
    _assert_response_matches("verdicts", st, body, 200, {"decision": "ACK"}, label="S-VER seq8")

    # seq 9: transfer to X-MULE declined as confirmed fraud; balance stays 25000
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 9, "type": "TRANSFER",
        "ts": "2026-12-10T22:09:00+06:00", "received_at": "2026-12-10T22:09:00+06:00",
        "customer": c1, "account_id": "A-1", "amount": 1000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-MULE", "bank": "City Bank", "name": "Mule", "first_seen": "2026-12-10"},
    })
    _assert_response_matches("verdicts", st, body, 200, {
        "decision": "DECLINE", "reason_codes": ["MULE_ACTIVITY"], "matched_rules": ["R-CF"],
        "balance_after": 25000, "facts": {"counterparty.confirmed_fraud": True},
    }, label="S-VER seq9")

    # seq 10: HOLD 20000 -> seq 11 FRAUD verdict refunds 20000 + future ref_seq 999 no-op -> seq 13 balance 25000
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 10, "type": "TRANSFER",
        "ts": "2026-12-10T22:10:00+06:00", "received_at": "2026-12-10T22:10:00+06:00",
        "customer": c1, "account_id": "A-1", "amount": 20000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-HF", "bank": "EBL", "name": "Fraud", "first_seen": None},
    })
    _assert_response_matches("verdicts", st, body, 200, {"decision": "HOLD", "balance_after": 5000}, label="S-VER seq10")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 11, "type": "ANALYST_VERDICT",
        "ts": "2026-12-10T22:11:00+06:00", "received_at": "2026-12-10T22:11:00+06:00",
        "ref_seq": 10, "verdict": "FRAUD",
    })
    _assert_response_matches("verdicts", st, body, 200, {"decision": "ACK"}, label="S-VER seq11")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 12, "type": "ANALYST_VERDICT",
        "ts": "2026-12-10T22:12:00+06:00", "received_at": "2026-12-10T22:12:00+06:00",
        "ref_seq": 999, "verdict": "FRAUD",
    })
    _assert_response_matches("verdicts", st, body, 200, {"decision": "ACK"}, label="S-VER seq12")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 13, "type": "TRANSFER",
        "ts": "2026-12-10T22:13:00+06:00", "received_at": "2026-12-10T22:13:00+06:00",
        "customer": c1, "account_id": "A-1", "amount": 25000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-HF", "bank": "EBL", "name": "Fraud", "first_seen": None},
    })
    _assert_response_matches("verdicts", st, body, 200, {
        "decision": "DECLINE", "reason_codes": ["MULE_ACTIVITY"], "matched_rules": ["R-CF"],
        "balance_after": 25000, "facts": {"counterparty.confirmed_fraud": True},
    }, label="S-VER seq13")


# ---------------------------------------------------------------------------
# 6. Ledger, Hold Capacity & Freeze (10 marks)
# ---------------------------------------------------------------------------


@pytest.mark.ledger
async def test_ledger_capacity_freeze_and_pipeline_order(http: httpx.AsyncClient) -> None:
    sid = _uid("S-LED")
    cust = _customer("C-1", segment="GENERAL", age_band="36-45")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 1,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 20000}],
            "rules": {
                "version": "R-LED",
                "default": {"decision": "APPROVE", "reason": "NONE"},
                "rules": [
                    {
                        "id": "R-FREEZE", "priority": 10, "enabled": True,
                        "text": "If the memo contains any of these, ignoring case: \"scam\", then decline it as a social engineering scam, freeze the account, and don't check any further rules.",
                    },
                    {
                        "id": "R-HOLD", "priority": 20, "enabled": True,
                        "text": "If the transaction amount is 5000 Taka or more, then hold it for the analysts as an account takeover, and don't check any further rules.",
                    },
                ],
            },
        },
    })
    _assert_response_matches("ledger", st, body, 200, {"decision": "ACK"}, label="S-LED seq1")

    # seq 2: uses hour-22 hold capacity (1/1)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "BILL_PAY",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 5000, "biller_category": "INTERNET",
    })
    _assert_response_matches("ledger", st, body, 200, {
        "decision": "HOLD", "reason_codes": ["ACCOUNT_TAKEOVER"], "matched_rules": ["R-HOLD"], "balance_after": 15000,
    }, label="S-LED seq2")

    # seq 3: FRAUD verdict refunds 5000, does NOT restore hour-22 capacity
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 3, "type": "ANALYST_VERDICT",
        "ts": "2026-12-10T22:10:00+06:00", "received_at": "2026-12-10T22:10:00+06:00",
        "ref_seq": 2, "verdict": "FRAUD",
    })
    _assert_response_matches("ledger", st, body, 200, {"decision": "ACK"}, label="S-LED seq3")

    # seq 4: hour 22 capacity exceeded -> APPROVE HOLD_CAPACITY_EXCEEDED preserving matched_rules
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 4, "type": "BILL_PAY",
        "ts": "2026-12-10T22:15:00+06:00", "received_at": "2026-12-10T22:15:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 5000, "biller_category": "INTERNET",
    })
    _assert_response_matches("ledger", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["HOLD_CAPACITY_EXCEEDED"], "matched_rules": ["R-HOLD"],
        "actions": [], "balance_after": 15000,
    }, label="S-LED seq4")

    # seq 5: new Dhaka hour 23 -> HOLD succeeds
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 5, "type": "BILL_PAY",
        "ts": "2026-12-10T23:01:00+06:00", "received_at": "2026-12-10T23:01:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 5000, "biller_category": "ELECTRICITY",
    })
    _assert_response_matches("ledger", st, body, 200, {
        "decision": "HOLD", "reason_codes": ["ACCOUNT_TAKEOVER"], "matched_rules": ["R-HOLD"], "balance_after": 10000,
    }, label="S-LED seq5")

    # seq 6: Step 3 INSUFFICIENT_FUNDS stops BEFORE Step 4 R-FREEZE
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 6, "type": "MFS_CASHOUT",
        "ts": "2026-12-10T23:05:00+06:00", "received_at": "2026-12-10T23:05:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 20000, "agent_id": "AG-1", "geo": "Dhaka", "memo": "scam",
    })
    _assert_response_matches("ledger", st, body, 200, {
        "decision": "DECLINE", "reason_codes": ["INSUFFICIENT_FUNDS"], "matched_rules": [], "actions": [], "balance_after": 10000,
    }, label="S-LED seq6")

    # seq 7: R-FREEZE fires and freezes A-1
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 7, "type": "MFS_CASHOUT",
        "ts": "2026-12-10T23:10:00+06:00", "received_at": "2026-12-10T23:10:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 1000, "agent_id": "AG-1", "geo": "Dhaka", "memo": "SCAM",
    })
    _assert_response_matches("ledger", st, body, 200, {
        "decision": "DECLINE", "reason_codes": ["SOCIAL_ENGINEERING_SCAM"], "matched_rules": ["R-FREEZE"],
        "actions": [{"type": "FREEZE", "account_id": "A-1"}], "balance_after": 10000,
    }, label="S-LED seq7")

    # seq 8: SALARY_CREDIT still credits frozen A-1
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 8, "type": "SALARY_CREDIT",
        "ts": "2026-12-10T23:15:00+06:00", "received_at": "2026-12-10T23:15:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 5000, "source": "Byte Corp",
    })
    _assert_response_matches("ledger", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 15000,
    }, label="S-LED seq8")

    # seq 9: money-out from frozen A-1 -> ACCOUNT_FROZEN at Step 2
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 9, "type": "BILL_PAY",
        "ts": "2026-12-10T23:20:00+06:00", "received_at": "2026-12-10T23:20:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 100, "biller_category": "WATER",
    })
    _assert_response_matches("ledger", st, body, 200, {
        "decision": "DECLINE", "reason_codes": ["ACCOUNT_FROZEN"], "matched_rules": [], "actions": [], "balance_after": 15000,
    }, label="S-LED seq9")


# ---------------------------------------------------------------------------
# 7. Idempotency (9 marks)
# ---------------------------------------------------------------------------


@pytest.mark.idempotency
async def test_idempotency_replay_across_rules_and_payload_mismatch(http: httpx.AsyncClient) -> None:
    sid = _uid("S-IDEM")
    cust = _customer("C-1")

    start_ev = {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
            "rules": {"version": "R-I1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
        },
    }
    st, body, _ = await _post_decide(http, start_ev)
    _assert_response_matches("idempotency", st, body, 200, {"decision": "ACK"}, label="S-IDEM seq1")

    ev2 = {
        "session_id": sid, "seq": 2, "type": "BILL_PAY",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:01+06:00",
        "customer": cust, "account_id": "A-1", "amount": 10000, "biller_category": "GAS",
    }
    st, body, _ = await _post_decide(http, ev2)
    _assert_response_matches("idempotency", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 40000,
    }, label="S-IDEM seq2")

    # RULES_UPDATE that would decline ev2, followed by SESSION_END
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 3, "type": "RULES_UPDATE",
        "ts": "2026-12-10T22:10:00+06:00", "received_at": "2026-12-10T22:10:00+06:00",
        "rules": {
            "version": "R-I2",
            "default": {"decision": "APPROVE", "reason": "NONE"},
            "rules": [{
                "id": "R-ALL", "priority": 10, "enabled": True,
                "text": "If the transaction amount is 1 Taka or more, then decline it as card testing, and don't check any further rules.",
            }],
        },
    })
    _assert_response_matches("idempotency", st, body, 200, {"decision": "ACK"}, label="S-IDEM seq3")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 4, "type": "SESSION_END",
        "ts": "2026-12-10T22:15:00+06:00", "received_at": "2026-12-10T22:15:00+06:00",
    })
    _assert_response_matches("idempotency", st, body, 200, {"decision": "ACK"}, label="S-IDEM seq4")

    # Duplicate of seq 2 with different received_at -> exact original response
    dup_ev2 = {**ev2, "received_at": "2026-12-10T22:20:00+06:00"}
    st, body, _ = await _post_decide(http, dup_ev2)
    _assert_response_matches("idempotency", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 40000,
    }, label="S-IDEM dup seq2")

    # Modified seq 2 -> 409 PAYLOAD_MISMATCH
    bad_ev2 = {**ev2, "amount": 10001}
    st, body, _ = await _post_decide(http, bad_ev2)
    _assert_response_matches("idempotency", st, body, 409, {"error": "PAYLOAD_MISMATCH"}, label="S-IDEM mismatch seq2")

    # Modified seq 1 -> 409 PAYLOAD_MISMATCH
    bad_ev1 = json.loads(json.dumps(start_ev))
    bad_ev1["config"]["hold_capacity_per_hour"] = 9
    st, body, _ = await _post_decide(http, bad_ev1)
    _assert_response_matches("idempotency", st, body, 409, {"error": "PAYLOAD_MISMATCH"}, label="S-IDEM mismatch seq1")


# ---------------------------------------------------------------------------
# 8. Validation (7 marks)
# ---------------------------------------------------------------------------


@pytest.mark.validation
async def test_validation_all_400_codes_and_turn_preservation(http: httpx.AsyncClient) -> None:
    sid = _uid("S-VLD")
    cust = _customer("C-1", segment="GENERAL", avg_monthly_out=5000)

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 1, "type": "SESSION_START",
        "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
        "config": {
            "night_start": "2026-12-10T22:00:00+06:00",
            "night_end": "2026-12-11T04:00:00+06:00",
            "hold_capacity_per_hour": 5,
            "gap_timeout_ms": 1500,
            "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 10000}],
            "rules": {"version": "R-V", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
        },
    })
    _assert_response_matches("validation", st, body, 200, {"decision": "ACK"}, label="S-VLD seq1")

    # 1. MALFORMED_JSON
    for raw in ("[1, 2]", "{not json", ""):
        st, body, _ = await _post_decide(http, raw)
        _assert_response_matches("validation", st, body, 400, {"error": "MALFORMED_JSON"}, label=f"S-VLD raw={raw!r}")

    # 2. UNKNOWN_TYPE
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "WIRE_TRANSFER",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
    })
    _assert_response_matches("validation", st, body, 400, {"error": "UNKNOWN_TYPE"}, label="S-VLD UNKNOWN_TYPE")

    # 3. MISSING_FIELD (omitted first_seen key & null customer.home_geo)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "TRANSFER",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 500, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "EBL", "name": "Vendor"},
    })
    _assert_response_matches("validation", st, body, 400, {"error": "MISSING_FIELD"}, label="S-VLD MISSING_FIELD first_seen")

    # 4. INVALID_FIELD (bool amount, 0 amount, bad ts)
    for bad_ev in (
        {"session_id": sid, "seq": 2, "type": "BILL_PAY", "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00", "customer": cust, "account_id": "A-1", "amount": True, "biller_category": "GAS"},
        {"session_id": sid, "seq": 2, "type": "BILL_PAY", "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00", "customer": cust, "account_id": "A-1", "amount": 0, "biller_category": "GAS"},
        {"session_id": sid, "seq": 2, "type": "BILL_PAY", "ts": "2026-12-10T22:05:00Z", "received_at": "2026-12-10T22:05:00+06:00", "customer": cust, "account_id": "A-1", "amount": 100, "biller_category": "GAS"},
    ):
        st, body, _ = await _post_decide(http, bad_ev)
        _assert_response_matches("validation", st, body, 400, {"error": "INVALID_FIELD"}, label="S-VLD INVALID_FIELD")

    # 5. UNKNOWN_SESSION
    st, body, _ = await _post_decide(http, {
        "session_id": _uid("S-MISSING"), "seq": 2, "type": "BILL_PAY",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 500, "biller_category": "GAS",
    })
    _assert_response_matches("validation", st, body, 400, {"error": "UNKNOWN_SESSION"}, label="S-VLD UNKNOWN_SESSION")

    # 6. UNKNOWN_ACCOUNT (source & INTERNAL counterparty)
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "BILL_PAY",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
        "customer": cust, "account_id": "A-999", "amount": 500, "biller_category": "GAS",
    })
    _assert_response_matches("validation", st, body, 400, {"error": "UNKNOWN_ACCOUNT"}, label="S-VLD UNKNOWN_ACCOUNT src")

    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "TRANSFER",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 500, "rail": "INTERNAL",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "A-999", "bank": "Byte City Bank", "name": "Missing", "first_seen": None},
    })
    _assert_response_matches("validation", st, body, 400, {"error": "UNKNOWN_ACCOUNT"}, label="S-VLD UNKNOWN_ACCOUNT recv")

    # 7. Valid seq 2 (omits memo, first_seen: null, extra unknown field) proves 400s did NOT consume turn
    st, body, _ = await _post_decide(http, {
        "session_id": sid, "seq": 2, "type": "TRANSFER",
        "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
        "customer": cust, "account_id": "A-1", "amount": 1000, "rail": "NPSB",
        "device_id": "D-1", "geo": "Dhaka",
        "counterparty": {"account_id": "X-1", "bank": "EBL", "name": "Vendor", "first_seen": None},
        "extra_ignored_field": "ok",
    })
    _assert_response_matches("validation", st, body, 200, {
        "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [], "balance_after": 9000,
    }, label="S-VLD valid seq2")


# ---------------------------------------------------------------------------
# 9. Isolation (6 marks)
# ---------------------------------------------------------------------------


@pytest.mark.isolation
async def test_isolation_4_concurrent_sessions(http: httpx.AsyncClient) -> None:
    s1, s2, s3, s4 = _uid("ISO-1"), _uid("ISO-2"), _uid("ISO-3"), _uid("ISO-4")
    cust = _customer("C-100")

    async def _run_s1() -> None:
        st, b, _ = await _post_decide(http, {
            "session_id": s1, "seq": 1, "type": "SESSION_START",
            "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-100", "customer_id": "C-100", "balance": 50000}],
                "rules": {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
                    {"id": "R-FRZ", "priority": 10, "enabled": True, "text": "If the memo contains any of these, ignoring case: \"scam\", then decline it as a social engineering scam, freeze the account, and don't check any further rules."},
                ]},
            },
        })
        _assert_response_matches("isolation", st, b, 200, {"decision": "ACK"}, label="ISO-1 seq1")

        st, b, _ = await _post_decide(http, {
            "session_id": s1, "seq": 2, "type": "LOGIN",
            "ts": "2026-12-10T22:01:00+06:00", "received_at": "2026-12-10T22:01:00+06:00",
            "customer": cust, "device_id": "D-1", "geo": "Dhaka", "success": False,
        })
        _assert_response_matches("isolation", st, b, 200, {"decision": "ACK"}, label="ISO-1 seq2")

        st, b, _ = await _post_decide(http, {
            "session_id": s1, "seq": 3, "type": "TRANSFER",
            "ts": "2026-12-10T22:02:00+06:00", "received_at": "2026-12-10T22:02:00+06:00",
            "customer": cust, "account_id": "A-100", "amount": 5000, "rail": "NPSB",
            "device_id": "D-1", "geo": "Dhaka",
            "counterparty": {"account_id": "X-100", "bank": "EBL", "name": "Mule", "first_seen": None},
            "memo": "scam",
        })
        _assert_response_matches("isolation", st, b, 200, {
            "decision": "DECLINE", "actions": [{"type": "FREEZE", "account_id": "A-100"}], "balance_after": 50000,
        }, label="ISO-1 seq3")

        st, b, _ = await _post_decide(http, {
            "session_id": s1, "seq": 4, "type": "ANALYST_VERDICT",
            "ts": "2026-12-10T22:03:00+06:00", "received_at": "2026-12-10T22:03:00+06:00",
            "ref_seq": 3, "verdict": "FRAUD",
        })
        _assert_response_matches("isolation", st, b, 200, {"decision": "ACK"}, label="ISO-1 seq4")

    async def _run_s2() -> None:
        st, b, _ = await _post_decide(http, {
            "session_id": s2, "seq": 1, "type": "SESSION_START",
            "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 0, "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-100", "customer_id": "C-100", "balance": 20000}],
                "rules": {"version": "R-2", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
                    {"id": "R-CF", "priority": 10, "enabled": True, "text": "If the bank's analysts have confirmed this payee as a fraudster, then decline it as mule activity, and don't check any further rules."},
                    {"id": "R-LOG", "priority": 20, "enabled": True, "text": "If the customer has failed to log in 1 or more times in the 30 minutes before this event, then hold it for the analysts as an account takeover, and don't check any further rules."},
                ]},
            },
        })
        _assert_response_matches("isolation", st, b, 200, {"decision": "ACK"}, label="ISO-2 seq1")

        st, b, _ = await _post_decide(http, {
            "session_id": s2, "seq": 2, "type": "TRANSFER",
            "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
            "customer": cust, "account_id": "A-100", "amount": 5000, "rail": "NPSB",
            "device_id": "D-1", "geo": "Dhaka",
            "counterparty": {"account_id": "X-100", "bank": "EBL", "name": "Mule", "first_seen": None},
        })
        _assert_response_matches("isolation", st, b, 200, {
            "decision": "APPROVE", "reason_codes": ["NONE"], "matched_rules": [], "actions": [],
            "balance_after": 15000, "facts": {"counterparty.confirmed_fraud": False, "f.failed_logins_30m": 0},
        }, label="ISO-2 seq2")

    async def _run_s3() -> None:
        st, b, _ = await _post_decide(http, {
            "session_id": s3, "seq": 1, "type": "SESSION_START",
            "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-100", "customer_id": "C-100", "balance": 10000}],
                "rules": {"version": "R-3", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
                    {"id": "R-CARD", "priority": 10, "enabled": True, "text": "If the number of earlier card payments of the same card in the 5 minutes before this event is 1 or more, then decline it as card testing, and don't check any further rules."},
                ]},
            },
        })
        _assert_response_matches("isolation", st, b, 200, {"decision": "ACK"}, label="ISO-3 seq1")

        st, b, _ = await _post_decide(http, {
            "session_id": s3, "seq": 2, "type": "CARD_TXN",
            "ts": "2026-12-10T22:01:00+06:00", "received_at": "2026-12-10T22:01:00+06:00",
            "customer": cust, "account_id": "A-100", "amount": 1000, "card_id": "CARD-100",
            "merchant": {"id": "M-1", "category": "GROCERY", "country": "BD"}, "entry_mode": "POS",
        })
        _assert_response_matches("isolation", st, b, 200, {
            "decision": "APPROVE", "balance_after": 9000, "facts": {"f.card_cnt_5m": 0},
        }, label="ISO-3 seq2")

    async def _run_s4() -> None:
        st, b, _ = await _post_decide(http, {
            "session_id": s4, "seq": 1, "type": "SESSION_START",
            "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-100", "customer_id": "C-100", "balance": 1000}],
                "rules": {"version": "R-4", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": []},
            },
        })
        _assert_response_matches("isolation", st, b, 200, {"decision": "ACK"}, label="ISO-4 seq1")

        st, b, _ = await _post_decide(http, {
            "session_id": s4, "seq": 2, "type": "SALARY_CREDIT",
            "ts": "2026-12-10T22:01:00+06:00", "received_at": "2026-12-10T22:01:00+06:00",
            "customer": cust, "account_id": "A-100", "amount": 4000, "source": "Acme",
        })
        _assert_response_matches("isolation", st, b, 200, {
            "decision": "APPROVE", "balance_after": 5000,
        }, label="ISO-4 seq2")

    await asyncio.gather(_run_s1(), _run_s2(), _run_s3(), _run_s4())
