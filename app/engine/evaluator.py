import unicodedata
from typing import Any

from app.engine.facts import MISSING, Resolver, same_value, type_tag


def eval_leaf(fv: Any, op: Any, value: Any) -> bool:
    """Evaluate a single leaf predicate under strict Night Watch semantics."""
    if op == "is_missing":
        return fv is MISSING
    if fv is MISSING:
        return False

    if op == "eq":
        return same_value(fv, value)
    if op == "neq":
        return type_tag(fv) == type_tag(value) and fv != value

    if op in ("gt", "gte", "lt", "lte"):
        if type_tag(fv) != "number" or type_tag(value) != "number":
            return False
        if op == "gt":
            return fv > value
        if op == "gte":
            return fv >= value
        if op == "lt":
            return fv < value
        return fv <= value

    if op == "in":
        if not isinstance(value, list):
            return False
        return any(same_value(fv, el) for el in value)

    if op == "not_in":
        if not isinstance(value, list):
            return False
        return not any(same_value(fv, el) for el in value)

    if op == "contains_any":
        if not isinstance(fv, str) or not isinstance(value, list):
            return False
        haystack = unicodedata.normalize("NFC", fv).lower()
        for el in value:
            if isinstance(el, str):
                needle = unicodedata.normalize("NFC", el).lower()
                if needle in haystack:
                    return True
        return False

    return False


def eval_condition(cond: Any, resolver: Resolver) -> bool:
    """Recursively evaluate a compiled condition tree without ever raising."""
    if not isinstance(cond, dict):
        return False

    if "fact" in cond:
        fact = cond.get("fact")
        if not isinstance(fact, str):
            return False
        return eval_leaf(resolver.get(fact), cond.get("op"), cond.get("value"))

    if "all" in cond:
        children = cond.get("all")
        if not isinstance(children, list):
            return False
        return all(eval_condition(c, resolver) for c in children)

    if "any" in cond:
        children = cond.get("any")
        if not isinstance(children, list):
            return False
        return any(eval_condition(c, resolver) for c in children)

    if "not" in cond:
        child = cond.get("not")
        if not isinstance(child, dict):
            return False
        return not eval_condition(child, resolver)

    return False
