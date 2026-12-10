"""Deterministic semantic validators for compiled rules."""

import logging
import re
from typing import Any
import unicodedata

from app.compiler.outcome import parse_outcome
from app.contracts.keywords import KEYWORDS, UNDEFINED_PREFIX, is_keyword
from app.contracts.rules import Then

logger = logging.getLogger(__name__)

AGE_BAND_DIGITS: dict[str, tuple[int, ...]] = {
    "18-25": (18, 25),
    "26-35": (26, 35),
    "36-45": (36, 45),
    "46-59": (46, 59),
    "60+": (60,),
}

_FEATURE_IMPLICIT_DIGITS: dict[str, tuple[int, ...]] = {
    "f.dev_big_60m": (60, 10000),
    "f.small_card_10m": (10, 100),
}

_QUOTED_RE = re.compile(r'"([^"]*)"')
_AGE_RANGE_RE = re.compile(r"\b(?:18-25|26-35|36-45|46-59)\b")
_SIXTY_PLUS_RE = re.compile(r"\b60\+")
# A sentence-ending period ("over 50000.") must not hide the number; only a decimal point does.
_INT_RE = re.compile(r"(?<![A-Za-z0-9_.])-?\d+(?![A-Za-z0-9_]|\.\d)")


def extract_quoted_strings(text: str) -> list[str]:
    """Return all double-quoted string literals in order, NFC-normalized."""
    return [unicodedata.normalize("NFC", m) for m in _QUOTED_RE.findall(text)]


def extract_text_numbers(text: str) -> list[int]:
    """Extract unquoted standalone integers while handling age-band tokens cleanly."""
    no_quotes = _QUOTED_RE.sub(" ", text)
    no_ranges = _AGE_RANGE_RE.sub(" ", no_quotes)
    no_60_plus = _SIXTY_PLUS_RE.sub(" ", no_ranges)
    return [int(tok) for tok in _INT_RE.findall(no_60_plus)]


def _extract_age_band_digits_in_text(text: str) -> set[int]:
    no_quotes = _QUOTED_RE.sub(" ", text)
    digits: set[int] = set()
    for token in _AGE_RANGE_RE.findall(no_quotes):
        digits.update(AGE_BAND_DIGITS[token])
    if _SIXTY_PLUS_RE.search(no_quotes):
        digits.add(60)
    return digits


def _is_strict_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def validate_compiled(text: str, cond: dict[str, Any], then: Then, stop: bool) -> list[str]:
    """Validate compiled AST, types, quotes, outcomes, and invented numbers.

    Unconsumed text numbers (such as age-band prose or descriptive feature-window
    phrasings) are logged as warnings rather than hard errors so valid rules never
    trigger unnecessary 422 failures.
    """
    errors: list[str] = []
    cond_strings: set[str] = set()
    cond_ints: set[int] = set()
    used_facts: set[str] = set()
    lower_text = text.lower()

    def _collect_value_literals(val: Any) -> None:
        if isinstance(val, str):
            cond_strings.add(unicodedata.normalize("NFC", val))
        elif _is_strict_int(val):
            cond_ints.add(val)
        elif isinstance(val, list):
            for el in val:
                if isinstance(el, str):
                    cond_strings.add(unicodedata.normalize("NFC", el))
                elif _is_strict_int(el):
                    cond_ints.add(el)

    def _walk(node: Any, depth: int) -> None:
        if depth > 5:
            errors.append(f"Condition nesting exceeds max depth 5 (depth={depth})")
            return
        if not isinstance(node, dict):
            errors.append("Condition node must be a dict")
            return
        if "fact" in node:
            fact = node.get("fact")
            op = node.get("op")
            val = node.get("value")
            if not isinstance(fact, str) or not fact:
                errors.append("Leaf condition missing non-empty string 'fact'")
                return
            used_facts.add(fact)
            if not is_keyword(fact) and not fact.startswith(UNDEFINED_PREFIX):
                errors.append(
                    f"Unknown keyword {fact}; use {UNDEFINED_PREFIX}<slug> if not in table"
                )

            if op in ("gt", "gte", "lt", "lte"):
                if not _is_strict_int(val):
                    errors.append(f"Operator {op} on {fact} requires integer value, got {val!r}")
            elif op in ("in", "not_in"):
                if not isinstance(val, list):
                    errors.append(f"Operator {op} on {fact} requires list value, got {val!r}")
            elif op == "contains_any":
                if not isinstance(val, list) or not all(isinstance(el, str) for el in val):
                    errors.append(f"Operator contains_any on {fact} requires list of strings")
            elif op in ("eq", "neq"):
                kw = KEYWORDS.get(fact)
                if kw is not None:
                    if kw.type == "boolean" and not isinstance(val, bool):
                        if "the number " not in lower_text and "the string " not in lower_text:
                            errors.append(
                                f"Boolean fact {fact} compared with non-boolean {val!r} without explicit type phrase"
                            )
                    elif kw.type == "integer" and not _is_strict_int(val):
                        if "the string " not in lower_text and "the boolean " not in lower_text:
                            errors.append(
                                f"Integer fact {fact} compared with non-integer {val!r} without explicit type phrase"
                            )
                    elif kw.type == "string" and not isinstance(val, str):
                        if "the number " not in lower_text and "the boolean " not in lower_text:
                            errors.append(
                                f"String fact {fact} compared with non-string {val!r} without explicit type phrase"
                            )
            elif op != "is_missing":
                errors.append(f"Unknown operator {op!r} on {fact}")

            if op != "is_missing":
                _collect_value_literals(val)
            return

        if "all" in node or "any" in node:
            key = "all" if "all" in node else "any"
            children = node.get(key)
            if not isinstance(children, list):
                errors.append(f"'{key}' node must contain a list")
                return
            for child in children:
                _walk(child, depth + 1)
            return

        if "not" in node:
            _walk(node["not"], depth + 1)
            return

        errors.append(f"Malformed condition node keys: {list(node.keys())}")

    _walk(cond, 1)

    if then.freeze and then.decision != "DECLINE":
        errors.append("freeze=true is only allowed when decision is DECLINE")

    for q in extract_quoted_strings(text):
        if q not in cond_strings:
            errors.append(f"Quoted literal {q!r} from rule text is missing in compiled values")

    # Softened number validation: whitelist all age bands + feature implicit digits.
    text_ints = set(extract_text_numbers(text)) | _extract_age_band_digits_in_text(text)
    implicit_ints: set[int] = set()
    for fact in used_facts:
        if fact in _FEATURE_IMPLICIT_DIGITS:
            implicit_ints.update(_FEATURE_IMPLICIT_DIGITS[fact])
        elif fact.startswith("f."):
            for m in re.findall(r"\d+", fact):
                implicit_ints.add(int(m))
        if fact == "event.customer.age_band":
            for nums in AGE_BAND_DIGITS.values():
                implicit_ints.update(nums)
    for band, nums in AGE_BAND_DIGITS.items():
        if band in cond_strings:
            implicit_ints.update(nums)

    invented = cond_ints - (text_ints | implicit_ints)
    if invented:
        errors.append(f"Invented integer value(s) not present in rule text: {sorted(invented)}")

    unconsumed = text_ints - (cond_ints | implicit_ints)
    if unconsumed:
        logger.warning(
            "Unconsumed number(s) %s in rule text (soft warning only): %s",
            sorted(unconsumed),
            text,
        )

    parsed = parse_outcome(text)
    if parsed.confident:
        if (parsed.decision, parsed.reason, parsed.freeze, parsed.stop) != (
            then.decision,
            then.reason,
            then.freeze,
            stop,
        ):
            errors.append(
                "Outcome mismatch vs deterministic parser: "
                f"expected ({parsed.decision}, {parsed.reason}, freeze={parsed.freeze}, stop={parsed.stop}), "
                f"got ({then.decision}, {then.reason}, freeze={then.freeze}, stop={stop})"
            )

    return errors
