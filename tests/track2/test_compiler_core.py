import json
import logging
from pathlib import Path

import pytest

from app.compiler.convert import ConversionError, nodes_to_condition
from app.compiler.glossary import render_glossary
from app.compiler.outcome import parse_outcome
from app.compiler.schema import LLMNode
from app.compiler.validators import extract_quoted_strings, extract_text_numbers, validate_compiled
from app.contracts.keywords import KEYWORDS
from app.contracts.rules import Then

_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def test_glossary_includes_all_93_keywords() -> None:
    glossary = render_glossary()
    for name in KEYWORDS:
        assert name in glossary
    assert "f.out_cnt_60m" in glossary
    assert "UNDEFINED:<short_snake_slug>" in glossary


def test_parse_outcome_cases() -> None:
    night0 = json.loads((_FIXTURES / "night0.json").read_text(encoding="utf-8"))
    r1_text = night0["deliveries"][0]["event"]["config"]["rules"]["rules"][0]["text"]
    r2_ato2 = night0["deliveries"][4]["event"]["rules"]["rules"][0]["text"]
    r2_ato3 = night0["deliveries"][4]["event"]["rules"]["rules"][1]["text"]

    p1 = parse_outcome(r1_text)
    assert (p1.decision, p1.reason, p1.freeze, p1.stop, p1.confident) == (
        "DECLINE", "ACCOUNT_TAKEOVER", True, True, True
    )
    p2 = parse_outcome(r2_ato2)
    assert (p2.decision, p2.reason, p2.freeze, p2.stop, p2.confident) == (
        "DECLINE", "ACCOUNT_TAKEOVER", True, True, True
    )
    p3 = parse_outcome(r2_ato3)
    assert (p3.decision, p3.reason, p3.freeze, p3.stop, p3.confident) == (
        "HOLD", "ACCOUNT_TAKEOVER", False, False, True
    )

    # Outcome-first + quoted decoy words must not confuse parser
    tricky = (
        'Hold it for the analysts as card testing and keep checking the rest '
        'if the memo equals "decline and freeze the account".'
    )
    pt = parse_outcome(tricky)
    assert (pt.decision, pt.reason, pt.freeze, pt.stop, pt.confident) == (
        "HOLD", "CARD_TESTING", False, False, True
    )


def test_nodes_to_condition_valid_and_errors() -> None:
    cond = nodes_to_condition(
        "n0",
        [
            LLMNode(id="n0", kind="all", children=["n1", "n2"]),
            LLMNode(id="n1", kind="any", children=[]),
            LLMNode(id="n2", kind="not", children=["n3"]),
            LLMNode(id="n3", kind="leaf", fact="event.amount", op="gte", value_json="50000"),
        ],
    )
    assert cond == {
        "all": [
            {"any": []},
            {"not": {"fact": "event.amount", "op": "gte", "value": 50000}},
        ]
    }

    with pytest.raises(ConversionError, match="Cycle"):
        nodes_to_condition(
            "n0",
            [
                LLMNode(id="n0", kind="all", children=["n1"]),
                LLMNode(id="n1", kind="all", children=["n0"]),
            ],
        )

    with pytest.raises(ConversionError, match="max depth 5"):
        nodes_to_condition(
            "n1",
            [
                LLMNode(id="n1", kind="not", children=["n2"]),
                LLMNode(id="n2", kind="not", children=["n3"]),
                LLMNode(id="n3", kind="not", children=["n4"]),
                LLMNode(id="n4", kind="not", children=["n5"]),
                LLMNode(id="n5", kind="not", children=["n6"]),
                LLMNode(id="n6", kind="leaf", fact="event.amount", op="gt", value_json="1"),
            ],
        )

    with pytest.raises(ConversionError, match="invalid value_json"):
        nodes_to_condition(
            "n0",
            [LLMNode(id="n0", kind="leaf", fact="event.amount", op="eq", value_json="{bad")],
        )


def test_validate_compiled_night0_and_error_cases(caplog: pytest.LogCaptureFixture) -> None:
    compiled = json.loads((_FIXTURES / "compiled_rules.json").read_text(encoding="utf-8"))
    for entry in compiled:
        body = entry["body"]
        errs = validate_compiled(
            entry["text"],
            body["when"],
            Then(**body["then"]),
            body["stop"],
        )
        assert errs == []

    # Invented number 40000 instead of 50000 fails
    r1 = compiled[0]
    bad_num_when = json.loads(json.dumps(r1["body"]["when"]).replace("50000", "40000"))
    errs = validate_compiled(r1["text"], bad_num_when, Then(**r1["body"]["then"]), r1["body"]["stop"])
    assert any("40000" in e for e in errs)

    # Missing Bangla/mixed quoted string fails
    bangla_text = 'If the memo contains any of these, ignoring case: "বিকাশ Cash", then hold it for the analysts as mule activity, and don\'t check any further rules.'
    assert extract_quoted_strings(bangla_text) == ["বিকাশ Cash"]
    errs = validate_compiled(
        bangla_text,
        {"fact": "event.memo", "op": "contains_any", "value": ["Cash"]},
        Then(decision="HOLD", reason="MULE_ACTIVITY"),
        True,
    )
    assert any("বিকাশ Cash" in e for e in errs)

    # Invented f.out_count_60m fails with UNDEFINED hint
    errs = validate_compiled(
        'If the outgoing count in 60 minutes is 1 or more, then hold it for the analysts as mule activity, and keep checking the rest.',
        {"fact": "f.out_count_60m", "op": "gte", "value": 1},
        Then(decision="HOLD", reason="MULE_ACTIVITY"),
        False,
    )
    assert any("Unknown keyword f.out_count_60m" in e for e in errs)

    # UNDEFINED:risk_score passes
    errs = validate_compiled(
        'If the customer external risk score is 80 or more, then decline it as an account takeover, and don\'t check any further rules.',
        {"fact": "UNDEFINED:risk_score", "op": "gte", "value": 80},
        Then(decision="DECLINE", reason="ACCOUNT_TAKEOVER"),
        True,
    )
    assert errs == []

    # Explicit typed mismatch "the number 1" passes
    errs = validate_compiled(
        'If whether the payee is new equals the number 1, then decline it as card testing, and don\'t check any further rules.',
        {"fact": "counterparty.is_new", "op": "eq", "value": 1},
        Then(decision="DECLINE", reason="CARD_TESTING"),
        True,
    )
    assert errs == []

    # All 5 age bands pass without false 422s (including prose phrasing)
    for phrase, band in (
        ("aged 18 to 25", "18-25"),
        ("aged 26-35", "26-35"),
        ("aged 36 to 45", "36-45"),
        ("aged 46-59", "46-59"),
        ("aged 60 or more", "60+"),
    ):
        txt = f"If the customer is {phrase}, then hold it for the analysts as a social engineering scam, and keep checking the rest."
        errs = validate_compiled(
            txt,
            {"fact": "event.customer.age_band", "op": "eq", "value": band},
            Then(decision="HOLD", reason="SOCIAL_ENGINEERING_SCAM"),
            False,
        )
        assert errs == [], f"Unexpected errors for {band}: {errs}"

    # Descriptive feature window / extra prose digits log warning, 0 hard errors
    assert -35 not in extract_text_numbers("aged 26-35 with 4 kinds in 10 minutes")
    # Sentence-final numbers count; decimals do not leak their parts.
    assert extract_text_numbers("amount is more than 50000. Then -5.") == [50000, -5]
    assert extract_text_numbers("ratio 1.5 here") == []
    with caplog.at_level(logging.WARNING):
        errs = validate_compiled(
            "If the number of outgoing payments (4 kinds) in the 10 minutes before this one is 1 or more, then hold it for the analysts as mule activity, and keep checking the rest.",
            {"fact": "f.out_count_10m", "op": "gte", "value": 1},
            Then(decision="HOLD", reason="MULE_ACTIVITY"),
            False,
        )
    assert errs == []
    assert any("Unconsumed number(s)" in rec.message for rec in caplog.records)
