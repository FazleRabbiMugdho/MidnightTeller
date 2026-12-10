from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.compiler.llm import LLMCompilerClient
from app.config import get_settings
from app.contracts.rules import RuleBody, normalize_text
from app.main import app
from app.wiring import get_gateway

_ROOT = Path(__file__).resolve().parents[2]
_FIXTURES = _ROOT / "fixtures"
_SCENARIOS = _ROOT / "tools" / "scenarios"


def _build_rule_lookup() -> dict[str, RuleBody]:
    lookup: dict[str, RuleBody] = {}
    for entry in json.loads((_FIXTURES / "compiled_rules.json").read_text(encoding="utf-8")):
        lookup[normalize_text(entry["text"])] = RuleBody.model_validate(entry["body"])

    scenario_rules = [
        (
            "If the amount is 20000 Taka or more, then hold it for the analysts as mule activity, and don't check any further rules.",
            {"when": {"fact": "event.amount", "op": "gte", "value": 20000}, "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": True},
        ),
        (
            "If the bank's analysts have confirmed this payee as a fraudster, then decline it as mule activity, and don't check any further rules.",
            {"when": {"fact": "counterparty.confirmed_fraud", "op": "eq", "value": True}, "then": {"decision": "DECLINE", "reason": "MULE_ACTIVITY", "freeze": False}, "stop": True},
        ),
        (
            'If the customer\'s segment equals "ELDERLY", then hold it for the analysts as a social engineering scam, and keep checking the rest.',
            {"when": {"fact": "event.customer.segment", "op": "eq", "value": "ELDERLY"}, "then": {"decision": "HOLD", "reason": "SOCIAL_ENGINEERING_SCAM", "freeze": False}, "stop": False},
        ),
        (
            'If the memo contains any of these, ignoring case: "জরুরি", "urgent", then decline it as a social engineering scam, freeze the account, and keep checking the rest.',
            {"when": {"fact": "event.memo", "op": "contains_any", "value": ["জরুরি", "urgent"]}, "then": {"decision": "DECLINE", "reason": "SOCIAL_ENGINEERING_SCAM", "freeze": True}, "stop": False},
        ),
        (
            "If the customer has failed to log in 1 or more times in the 30 minutes before this event, then hold it for the analysts as an account takeover, and don't check any further rules.",
            {"when": {"fact": "f.failed_logins_30m", "op": "gte", "value": 1}, "then": {"decision": "HOLD", "reason": "ACCOUNT_TAKEOVER", "freeze": False}, "stop": True},
        ),
        (
            "If the hour a clock in Dhaka showed when the event happened is 22 or more, then decline it as card testing, and don't check any further rules.",
            {"when": {"fact": "txn.hour", "op": "gte", "value": 22}, "then": {"decision": "DECLINE", "reason": "CARD_TESTING", "freeze": False}, "stop": True},
        ),
        (
            "If whether the payee is new equals the number 1, then decline it as card testing, and don't check any further rules.",
            {"when": {"fact": "counterparty.is_new", "op": "eq", "value": 1}, "then": {"decision": "DECLINE", "reason": "CARD_TESTING", "freeze": False}, "stop": True},
        ),
        (
            'If both it is not the case that the memo is missing or null and the memo contains any of these, ignoring case: "বিকাশ", "Cash", then hold it for the analysts as mule activity, and keep checking the rest.',
            {
                "when": {
                    "all": [
                        {"not": {"fact": "event.memo", "op": "is_missing", "value": None}},
                        {"fact": "event.memo", "op": "contains_any", "value": ["বিকাশ", "Cash"]},
                    ]
                },
                "then": {"decision": "HOLD", "reason": "MULE_ACTIVITY", "freeze": False},
                "stop": False,
            },
        ),
        (
            "If both the sum of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 30 minutes before this one, including this one, is 25000 Taka or more and the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one is at least 1, then hold it for the analysts as a dormant reactivation, and don't check any further rules.",
            {
                "when": {
                    "all": [
                        {"fact": "f.out_sum_30m_inc", "op": "gte", "value": 25000},
                        {"fact": "f.out_count_10m", "op": "gte", "value": 1},
                    ]
                },
                "then": {"decision": "HOLD", "reason": "DORMANT_REACTIVATION", "freeze": False},
                "stop": True,
            },
        ),
        (
            "If the customer's external risk score is 50 or more, then decline it as an account takeover, and don't check any further rules.",
            {"when": {"fact": "UNDEFINED:external_risk_score", "op": "gte", "value": 50}, "then": {"decision": "DECLINE", "reason": "ACCOUNT_TAKEOVER", "freeze": False}, "stop": True},
        ),
    ]
    for txt, body in scenario_rules:
        lookup[normalize_text(txt)] = RuleBody.model_validate(body)
    return lookup


def _strict_eq(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool) and a == b
    return type(a) is type(b) and a == b


def _assert_delivery_match(expected_status: int, expected_body: dict[str, Any], actual_status: int, actual_body: dict[str, Any], *, check_explanation: bool = False) -> None:
    assert actual_status == expected_status, f"status {actual_status} != {expected_status}: {actual_body}"
    if expected_status != 200:
        assert actual_body.get("error") == expected_body.get("error")
        return
    for key in ("decision", "reason_codes", "matched_rules", "actions"):
        assert actual_body.get(key) == expected_body.get(key), f"{key}: {actual_body.get(key)} != {expected_body.get(key)}"
    if "balance_after" in expected_body and expected_body["balance_after"] is not None:
        assert _strict_eq(actual_body.get("balance_after"), expected_body["balance_after"])
    if "facts" in expected_body and isinstance(expected_body["facts"], dict):
        act_facts = actual_body.get("facts", {})
        for k, v in expected_body["facts"].items():
            assert k in act_facts and _strict_eq(act_facts[k], v), f"facts[{k}]: {act_facts.get(k)} != {v}"
    if check_explanation and "explanation" in expected_body:
        assert actual_body.get("explanation") == expected_body["explanation"]


async def _replay_via_asgi(client: httpx.AsyncClient, data: dict[str, Any], *, check_explanation: bool = False) -> None:
    waves = data.get("waves", [])
    deliveries = data["deliveries"]

    async def _send_one(d: dict[str, Any]):
        sleep_ms = d.get("sleep_before_ms")
        if isinstance(sleep_ms, int) and sleep_ms > 0:
            await asyncio.sleep(sleep_ms / 1000.0)
        raw = d["raw_body"].encode("utf-8") if "raw_body" in d else json.dumps(d["event"], ensure_ascii=False).encode("utf-8")
        resp = await client.post("/decide", content=raw, headers={"Content-Type": "application/json"})
        return d, resp.status_code, resp.json()

    idx = 0
    while idx < len(deliveries):
        d = deliveries[idx]
        if d.get("wave") == "ooo":
            block_id = d.get("block", 0)
            block_items: list[dict[str, Any]] = []
            while idx < len(deliveries) and deliveries[idx].get("wave") == "ooo" and deliveries[idx].get("block", 0) == block_id:
                block_items.append(deliveries[idx])
                idx += 1
            if isinstance(block_id, int) and 0 <= block_id < len(waves) and "order" in waves[block_id]:
                pos = {s: i for i, s in enumerate(waves[block_id]["order"])}
                block_items.sort(key=lambda item: pos.get(item.get("event", {}).get("seq"), 999))
            tasks: list[asyncio.Task] = []
            for pos_i, item in enumerate(block_items):
                if pos_i > 0:
                    await asyncio.sleep(0.05)
                tasks.append(asyncio.create_task(_send_one(item)))
            for item, st, body in await asyncio.gather(*tasks):
                _assert_delivery_match(item["status"], item["body"], st, body, check_explanation=check_explanation)
        else:
            item, st, body = await _send_one(d)
            _assert_delivery_match(item["status"], item["body"], st, body, check_explanation=check_explanation)
            idx += 1


@pytest.fixture
def patched_llm(monkeypatch):
    lookup = _build_rule_lookup()

    async def _fake_compile_one(self, text: str, deadline: float, validator_feedback=None):
        norm = normalize_text(text)
        if "UNCOMPILABLE" in text:
            return None, "failed", ["forced compilation failure"]
        body = lookup.get(norm)
        if body is None:
            return None, "failed", [f"unmapped test rule: {norm}"]
        return body, "llm:mocked-e2e", []

    monkeypatch.setattr(LLMCompilerClient, "compile_one", _fake_compile_one)


async def test_e2e_night0_with_mocked_llm(patched_llm) -> None:
    get_gateway.cache_clear()
    night0 = json.loads((_FIXTURES / "night0.json").read_text(encoding="utf-8"))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            await _replay_via_asgi(client, night0, check_explanation=True)
    get_gateway.cache_clear()


@pytest.mark.parametrize(
    "scenario_file",
    [
        "S-T01_ledger_capacity.json",
        "S-T02_freeze.json",
        "S-T03_ordering.json",
        "S-T04_validation.json",
        "S-T05_types_windows.json",
    ],
)
async def test_e2e_all_scenarios_with_mocked_llm(patched_llm, scenario_file: str) -> None:
    get_gateway.cache_clear()
    data = json.loads((_SCENARIOS / scenario_file).read_text(encoding="utf-8"))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            await _replay_via_asgi(client, data)
    get_gateway.cache_clear()


async def test_e2e_concurrent_nights_and_422_recovery(patched_llm) -> None:
    get_gateway.cache_clear()
    cust = {
        "id": "C-1", "segment": "SALARIED", "age_band": "26-35",
        "account_age_days": 365, "last_active_days": 1, "avg_monthly_out": 30000, "home_geo": "Dhaka",
    }

    async def _run_valid(client: httpx.AsyncClient) -> None:
        r1 = await client.post("/decide", json={
            "session_id": "E2E-OK", "seq": 1, "type": "SESSION_START",
            "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
                "rules": {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
                    {"id": "R-HOLD-1", "priority": 10, "enabled": True, "text": "If the amount is 20000 Taka or more, then hold it for the analysts as mule activity, and don't check any further rules."}
                ]},
            },
        })
        assert r1.status_code == 200
        r2 = await client.post("/decide", json={
            "session_id": "E2E-OK", "seq": 2, "type": "BILL_PAY",
            "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
            "customer": cust, "account_id": "A-1", "amount": 25000, "biller_category": "GAS",
        })
        assert r2.status_code == 200 and r2.json()["decision"] == "HOLD" and r2.json()["balance_after"] == 25000

    async def _run_start_422(client: httpx.AsyncClient) -> None:
        start_payload = {
            "session_id": "E2E-422-START", "seq": 1, "type": "SESSION_START",
            "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
                "rules": {"version": "R-BAD", "default": {"decision": "HOLD", "reason": "NONE"}, "rules": [
                    {"id": "R-BAD", "priority": 10, "enabled": True, "text": "UNCOMPILABLE rule"}
                ]},
            },
        }
        r1 = await client.post("/decide", json=start_payload)
        assert r1.status_code == 422 and r1.json() == {"error": "COMPILATION_FAILED"}
        dup = await client.post("/decide", json=start_payload)
        assert dup.status_code == 422 and dup.json() == {"error": "COMPILATION_FAILED"}
        r2 = await client.post("/decide", json={
            "session_id": "E2E-422-START", "seq": 2, "type": "BILL_PAY",
            "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
            "customer": cust, "account_id": "A-1", "amount": 5000, "biller_category": "GAS",
        })
        assert r2.status_code == 200 and r2.json()["decision"] == "HOLD" and r2.json()["matched_rules"] == []

    async def _run_update_422(client: httpx.AsyncClient) -> None:
        r1 = await client.post("/decide", json={
            "session_id": "E2E-422-UPD", "seq": 1, "type": "SESSION_START",
            "ts": "2026-12-10T22:00:00+06:00", "received_at": "2026-12-10T22:00:00+06:00",
            "config": {
                "night_start": "2026-12-10T22:00:00+06:00", "night_end": "2026-12-11T04:00:00+06:00",
                "hold_capacity_per_hour": 5, "gap_timeout_ms": 1500,
                "accounts": [{"account_id": "A-1", "customer_id": "C-1", "balance": 50000}],
                "rules": {"version": "R-1", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
                    {"id": "R-HOLD-1", "priority": 10, "enabled": True, "text": "If the amount is 20000 Taka or more, then hold it for the analysts as mule activity, and don't check any further rules."}
                ]},
            },
        })
        assert r1.status_code == 200
        upd = {
            "session_id": "E2E-422-UPD", "seq": 2, "type": "RULES_UPDATE",
            "ts": "2026-12-10T22:03:00+06:00", "received_at": "2026-12-10T22:03:00+06:00",
            "rules": {"version": "R-BAD", "default": {"decision": "APPROVE", "reason": "NONE"}, "rules": [
                {"id": "R-NEW-BAD", "priority": 10, "enabled": True, "text": "UNCOMPILABLE update"}
            ]},
        }
        r2 = await client.post("/decide", json=upd)
        assert r2.status_code == 422 and r2.json() == {"error": "COMPILATION_FAILED"}
        dup = await client.post("/decide", json=upd)
        assert dup.status_code == 422 and dup.json() == {"error": "COMPILATION_FAILED"}
        r3 = await client.post("/decide", json={
            "session_id": "E2E-422-UPD", "seq": 3, "type": "BILL_PAY",
            "ts": "2026-12-10T22:05:00+06:00", "received_at": "2026-12-10T22:05:00+06:00",
            "customer": cust, "account_id": "A-1", "amount": 25000, "biller_category": "GAS",
        })
        # Prior R-1 stays in force!
        assert r3.status_code == 200 and r3.json()["decision"] == "HOLD" and r3.json()["matched_rules"] == ["R-HOLD-1"]

    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            await asyncio.gather(_run_valid(client), _run_start_422(client), _run_update_422(client))
    get_gateway.cache_clear()


@pytest.mark.live
async def test_e2e_night0_live_llm() -> None:
    s = get_settings()
    if not (s.openrouter_api_key or s.openai_api_key or s.google_api_key or s.groq_api_key):
        pytest.skip("No LLM API key configured")
    get_gateway.cache_clear()
    night0 = json.loads((_FIXTURES / "night0.json").read_text(encoding="utf-8"))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            await _replay_via_asgi(client, night0, check_explanation=True)
    get_gateway.cache_clear()
