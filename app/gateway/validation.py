import json
from typing import Any

from pydantic import ValidationError

from app.contracts.events import (
    ACCOUNT_FIELDS,
    AGE_BANDS,
    BENEFICIARY_FIELDS,
    CONFIG_FIELDS,
    COUNTERPARTY_FIELDS,
    CUSTOMER_FIELDS,
    ENTRY_MODES,
    ENVELOPE_FIELDS,
    EVENT_TYPES,
    MERCHANT_FIELDS,
    RAILS,
    REQUIRED_FIELDS,
    RULESET_FIELDS,
    SEGMENTS,
    VERDICTS,
)
from app.contracts.rules import RawRuleset
from app.contracts.timeutil import parse_date, parse_ts
from app.gateway.errors import ApiError

_STRING_FIELDS = frozenset(
    {
        "device_id",
        "geo",
        "agent_id",
        "card_id",
        "biller_category",
        "source",
        "source_country",
        "old_device_id",
        "new_device_id",
        "method",
    }
)


def is_strict_int(v: Any) -> bool:
    """Return True if v is an int and not a bool."""
    return isinstance(v, int) and not isinstance(v, bool)


def is_nonempty_str(v: Any) -> bool:
    """Return True if v is a non-empty str."""
    return isinstance(v, str) and len(v) > 0


def validate_raw_json(raw: bytes) -> dict[str, Any]:
    """Decode UTF-8 JSON bytes and ensure the top-level value is a JSON object."""
    try:
        obj = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise ApiError("MALFORMED_JSON") from exc
    if not isinstance(obj, dict):
        raise ApiError("MALFORMED_JSON")
    return obj


def _require_fields(obj: dict[str, Any], fields: tuple[str, ...]) -> None:
    for field in fields:
        if field not in obj or obj[field] is None:
            raise ApiError("MISSING_FIELD")


def _validate_customer(customer: Any) -> None:
    if not isinstance(customer, dict):
        raise ApiError("INVALID_FIELD")
    _require_fields(customer, CUSTOMER_FIELDS)
    if not is_nonempty_str(customer["id"]) or not is_nonempty_str(customer["home_geo"]):
        raise ApiError("INVALID_FIELD")
    if not isinstance(customer["segment"], str) or customer["segment"] not in SEGMENTS:
        raise ApiError("INVALID_FIELD")
    if not isinstance(customer["age_band"], str) or customer["age_band"] not in AGE_BANDS:
        raise ApiError("INVALID_FIELD")
    for int_field in ("account_age_days", "last_active_days", "avg_monthly_out"):
        val = customer[int_field]
        if not (is_strict_int(val) and val >= 0):
            raise ApiError("INVALID_FIELD")


def _validate_counterparty(cp: Any) -> None:
    if not isinstance(cp, dict):
        raise ApiError("INVALID_FIELD")
    _require_fields(cp, COUNTERPARTY_FIELDS)
    if not is_nonempty_str(cp["account_id"]):
        raise ApiError("INVALID_FIELD")
    if not isinstance(cp["bank"], str) or not isinstance(cp["name"], str):
        raise ApiError("INVALID_FIELD")
    if "first_seen" not in cp:
        raise ApiError("MISSING_FIELD")
    first_seen = cp["first_seen"]
    if first_seen is not None and parse_date(first_seen) is None:
        raise ApiError("INVALID_FIELD")


def _validate_string_block(block: Any, fields: tuple[str, ...]) -> None:
    if not isinstance(block, dict):
        raise ApiError("INVALID_FIELD")
    _require_fields(block, fields)
    for field in fields:
        if not isinstance(block[field], str):
            raise ApiError("INVALID_FIELD")


def _validate_ruleset(ruleset: Any) -> None:
    if not isinstance(ruleset, dict):
        raise ApiError("INVALID_FIELD")
    _require_fields(ruleset, RULESET_FIELDS)
    try:
        RawRuleset.model_validate(ruleset)
    except ValidationError as exc:
        raise ApiError("INVALID_FIELD") from exc


def _validate_config(config: Any) -> None:
    if not isinstance(config, dict):
        raise ApiError("INVALID_FIELD")
    _require_fields(config, CONFIG_FIELDS)
    if parse_ts(config["night_start"]) is None or parse_ts(config["night_end"]) is None:
        raise ApiError("INVALID_FIELD")
    if not (is_strict_int(config["hold_capacity_per_hour"]) and config["hold_capacity_per_hour"] >= 0):
        raise ApiError("INVALID_FIELD")
    if not (is_strict_int(config["gap_timeout_ms"]) and config["gap_timeout_ms"] >= 0):
        raise ApiError("INVALID_FIELD")
    accounts = config["accounts"]
    if not isinstance(accounts, list) or len(accounts) == 0:
        raise ApiError("INVALID_FIELD")
    for acc in accounts:
        if not isinstance(acc, dict):
            raise ApiError("INVALID_FIELD")
        _require_fields(acc, ACCOUNT_FIELDS)
        if not is_nonempty_str(acc["account_id"]) or not is_nonempty_str(acc["customer_id"]):
            raise ApiError("INVALID_FIELD")
        if not (is_strict_int(acc["balance"]) and acc["balance"] >= 0):
            raise ApiError("INVALID_FIELD")
    _validate_ruleset(config["rules"])


def validate_event_schema(ev: dict[str, Any]) -> None:
    """Validate envelope, event type, required fields, and nested blocks before session lookup."""
    # Step A: Envelope presence & types
    _require_fields(ev, ENVELOPE_FIELDS)

    ev_type = ev["type"]
    if not isinstance(ev_type, str):
        raise ApiError("INVALID_FIELD")
    if ev_type not in EVENT_TYPES:
        raise ApiError("UNKNOWN_TYPE")

    if not is_nonempty_str(ev["session_id"]):
        raise ApiError("INVALID_FIELD")
    if not (is_strict_int(ev["seq"]) and ev["seq"] >= 1):
        raise ApiError("INVALID_FIELD")
    if parse_ts(ev["ts"]) is None or parse_ts(ev["received_at"]) is None:
        raise ApiError("INVALID_FIELD")

    # Step B: Type-specific required fields & optional memo
    req_fields = REQUIRED_FIELDS[ev_type]
    _require_fields(ev, req_fields)

    if ev_type in ("TRANSFER", "MFS_CASHOUT") and "memo" in ev and ev["memo"] is not None:
        if not isinstance(ev["memo"], str):
            raise ApiError("INVALID_FIELD")

    # Step C: Nested blocks & field types/enums
    for field in req_fields:
        val = ev[field]
        if field == "customer":
            _validate_customer(val)
        elif field == "counterparty":
            _validate_counterparty(val)
        elif field == "beneficiary":
            _validate_string_block(val, BENEFICIARY_FIELDS)
        elif field == "merchant":
            _validate_string_block(val, MERCHANT_FIELDS)
        elif field == "config":
            _validate_config(val)
        elif field == "rules":
            _validate_ruleset(val)
        elif field == "account_id":
            if not is_nonempty_str(val):
                raise ApiError("INVALID_FIELD")
        elif field == "amount":
            if not (is_strict_int(val) and val > 0):
                raise ApiError("INVALID_FIELD")
        elif field == "rail":
            if not isinstance(val, str) or val not in RAILS:
                raise ApiError("INVALID_FIELD")
        elif field == "entry_mode":
            if not isinstance(val, str) or val not in ENTRY_MODES:
                raise ApiError("INVALID_FIELD")
        elif field == "verdict":
            if not isinstance(val, str) or val not in VERDICTS:
                raise ApiError("INVALID_FIELD")
        elif field == "success":
            if not isinstance(val, bool):
                raise ApiError("INVALID_FIELD")
        elif field == "ref_seq":
            if not (is_strict_int(val) and val >= 1):
                raise ApiError("INVALID_FIELD")
        elif field in _STRING_FIELDS:
            if not isinstance(val, str):
                raise ApiError("INVALID_FIELD")
