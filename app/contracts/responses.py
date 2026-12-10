from typing import Any

ERROR_STATUS: dict[str, int] = {
    "MALFORMED_JSON": 400,
    "MISSING_FIELD": 400,
    "INVALID_FIELD": 400,
    "UNKNOWN_TYPE": 400,
    "UNKNOWN_SESSION": 400,
    "UNKNOWN_ACCOUNT": 400,
    "PAYLOAD_MISMATCH": 409,
    "STALE_SEQ": 409,
    "COMPILATION_FAILED": 422,
}


def ack() -> dict[str, Any]:
    """Return the standard non-money ACK response body."""
    return {
        "decision": "ACK",
        "reason_codes": ["NONE"],
        "matched_rules": [],
        "actions": [],
    }


def error_body(code: str) -> dict[str, str]:
    """Return the canonical error payload."""
    return {"error": code}


def error_response(code: str) -> tuple[int, dict[str, str]]:
    """Return (status_code, error_body) for a known Night Watch error code."""
    return ERROR_STATUS[code], error_body(code)


def money_body(
    decision: str,
    reason_codes: list[str],
    matched_rules: list[str],
    actions: list[dict[str, Any]],
    balance_after: int,
    explanation: str,
    facts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a money-event response body with canonical key order."""
    body: dict[str, Any] = {
        "decision": decision,
        "reason_codes": reason_codes,
        "matched_rules": matched_rules,
        "actions": actions,
        "balance_after": balance_after,
    }
    if facts is not None:
        body["facts"] = facts
    body["explanation"] = explanation
    return body
