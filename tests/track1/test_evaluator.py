from app.contracts.engine import EvalContext
from app.contracts.timeutil import parse_ts
from app.engine.evaluator import eval_condition, eval_leaf
from app.engine.facts import MISSING, Resolver


def test_leaf_strict_types_and_missing() -> None:
    assert eval_leaf(True, "eq", 1) is False
    assert eval_leaf(True, "eq", True) is True
    assert eval_leaf(MISSING, "neq", "GROCERY") is False
    assert eval_leaf(MISSING, "not_in", ["BD"]) is False
    assert eval_leaf(MISSING, "is_missing", None) is True
    assert eval_leaf("", "is_missing", None) is False
    assert eval_leaf("US", "not_in", []) is True
    assert eval_leaf("US", "in", []) is False
    assert eval_leaf(1, "in", ["1"]) is False
    assert eval_leaf("7000", "gt", 5000) is False
    assert eval_leaf(8000, "gte", "7000") is False


def test_contains_any_and_nfc() -> None:
    assert eval_leaf("House RENT", "contains_any", ["rent"]) is True
    assert eval_leaf("House RENT", "contains_any", []) is False
    assert eval_leaf("House RENT", "contains_any", [""]) is True
    assert eval_leaf(123, "contains_any", ["1"]) is False
    assert eval_leaf("cafe\u0301", "contains_any", ["caf\u00e9"]) is True


def test_condition_groups_and_depth5() -> None:
    ts = parse_ts("2026-12-10T23:20:00+06:00")
    assert ts is not None
    ev = {"type": "TRANSFER", "amount": 5000, "memo": "ok"}
    res = Resolver(EvalContext(event=ev, ts=ts, history=[], available_balance=10000))

    assert eval_condition({"all": []}, res) is True
    assert eval_condition({"any": []}, res) is False
    assert eval_condition({"not": {"fact": "event.merchant.category", "op": "neq", "value": "GROCERY"}}, res) is True

    deep = {
        "all": [
            {
                "any": [
                    {
                        "not": {
                            "all": [
                                {"fact": "event.amount", "op": "lt", "value": 1000},
                            ]
                        }
                    }
                ]
            }
        ]
    }
    assert eval_condition(deep, res) is True
