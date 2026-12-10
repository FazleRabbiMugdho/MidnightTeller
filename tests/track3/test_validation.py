import copy
import json
from pathlib import Path

import pytest

from app.gateway.errors import ApiError
from app.gateway.validation import validate_event_schema, validate_raw_json

_NIGHT0_PATH = Path(__file__).resolve().parents[2] / "fixtures" / "night0.json"


def _night0_transfer() -> dict:
    data = json.loads(_NIGHT0_PATH.read_text(encoding="utf-8"))
    return copy.deepcopy(data["deliveries"][5]["event"])


def _night0_deliveries() -> list[dict]:
    data = json.loads(_NIGHT0_PATH.read_text(encoding="utf-8"))
    return [copy.deepcopy(d["event"]) for d in data["deliveries"]]


def _expect_error(ev: dict, code: str) -> None:
    with pytest.raises(ApiError) as exc_info:
        validate_event_schema(ev)
    assert exc_info.value.code == code


@pytest.mark.parametrize("raw", [b"{bad", b"", b"[1,2]", b'"str"'])
def test_malformed_json(raw: bytes) -> None:
    with pytest.raises(ApiError) as exc_info:
        validate_raw_json(raw)
    assert exc_info.value.code == "MALFORMED_JSON"
    assert exc_info.value.to_response() == (400, {"error": "MALFORMED_JSON"})


def test_night0_all_events_valid() -> None:
    for ev in _night0_deliveries():
        validate_event_schema(ev)


def test_missing_field_cases() -> None:
    ev = _night0_transfer()
    del ev["seq"]
    _expect_error(ev, "MISSING_FIELD")

    ev = _night0_transfer()
    del ev["counterparty"]["first_seen"]
    _expect_error(ev, "MISSING_FIELD")

    ev = _night0_transfer()
    ev["customer"]["home_geo"] = None
    _expect_error(ev, "MISSING_FIELD")


def test_valid_optional_and_nullable_fields() -> None:
    # memo omitted is valid
    ev = _night0_transfer()
    ev.pop("memo", None)
    validate_event_schema(ev)

    # memo null is valid
    ev = _night0_transfer()
    ev["memo"] = None
    validate_event_schema(ev)

    # memo empty string is valid
    ev = _night0_transfer()
    ev["memo"] = ""
    validate_event_schema(ev)

    # counterparty.first_seen: null is valid
    ev = _night0_transfer()
    ev["counterparty"]["first_seen"] = None
    validate_event_schema(ev)

    # counterparty.first_seen: YYYY-MM-DD is valid
    ev = _night0_transfer()
    ev["counterparty"]["first_seen"] = "2026-11-01"
    validate_event_schema(ev)


def test_unknown_type() -> None:
    ev = _night0_transfer()
    ev["type"] = "WIRE_TRANSFER"
    _expect_error(ev, "UNKNOWN_TYPE")


@pytest.mark.parametrize(
    ("mutator",),
    [
        (lambda ev: ev.__setitem__("amount", 0),),
        (lambda ev: ev.__setitem__("amount", -5),),
        (lambda ev: ev.__setitem__("amount", True),),
        (lambda ev: ev.__setitem__("amount", 100.5),),
        (lambda ev: ev.__setitem__("seq", True),),
        (lambda ev: ev.__setitem__("seq", 0),),
        (lambda ev: ev.__setitem__("ts", "2026-12-10T23:20:00Z"),),
        (lambda ev: ev.__setitem__("rail", "SWIFT"),),
        (lambda ev: ev["counterparty"].__setitem__("first_seen", "10-12-2026"),),
        (lambda ev: ev["customer"].__setitem__("avg_monthly_out", -1),),
        (lambda ev: ev.__setitem__("memo", 123),),
    ],
)
def test_invalid_field_on_transfer(mutator) -> None:
    ev = _night0_transfer()
    mutator(ev)
    _expect_error(ev, "INVALID_FIELD")


def test_invalid_field_success_int_on_login() -> None:
    deliveries = _night0_deliveries()
    login = deliveries[1]
    assert login["type"] == "LOGIN"
    login["success"] = 1
    _expect_error(login, "INVALID_FIELD")


def test_extra_unknown_fields_ignored() -> None:
    ev = _night0_transfer()
    ev["foo"] = "bar"
    ev["customer"]["extra"] = 42
    ev["counterparty"]["extra"] = True
    validate_event_schema(ev)


def test_session_start_and_rules_update_validation() -> None:
    deliveries = _night0_deliveries()
    start = deliveries[0]
    assert start["type"] == "SESSION_START"

    bad_start = copy.deepcopy(start)
    bad_start["config"]["accounts"] = []
    _expect_error(bad_start, "INVALID_FIELD")

    bad_start = copy.deepcopy(start)
    del bad_start["config"]["gap_timeout_ms"]
    _expect_error(bad_start, "MISSING_FIELD")

    rules_update = deliveries[4]
    assert rules_update["type"] == "RULES_UPDATE"
    del rules_update["rules"]["version"]
    _expect_error(rules_update, "MISSING_FIELD")
