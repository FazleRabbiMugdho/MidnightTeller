"""Deterministic parser for spoken rule outcomes (decision, reason, freeze, stop)."""

from dataclasses import dataclass
import re

from app.contracts.rules import Decision, Reason


@dataclass(frozen=True)
class ParsedOutcome:
    """Outcome fields deterministically extracted from rule text."""

    decision: Decision
    reason: Reason
    freeze: bool
    stop: bool
    confident: bool


_REASON_PHRASES: tuple[tuple[str, Reason], ...] = (
    ("account takeover", "ACCOUNT_TAKEOVER"),
    ("mule activity", "MULE_ACTIVITY"),
    ("social engineering scam", "SOCIAL_ENGINEERING_SCAM"),
    ("card testing", "CARD_TESTING"),
    ("dormant reactivation", "DORMANT_REACTIVATION"),
    ("no fraud reason", "NONE"),
)


def parse_outcome(text: str) -> ParsedOutcome:
    """Deterministically extract decision, reason, freeze, and stop from rule text."""
    # Strip quoted literals so memo words like "decline" inside quotes never interfere.
    stripped = re.sub(r'"[^"]*"', ' "" ', text)
    norm = re.sub(r"\s+", " ", stripped).strip().lower()

    decisions_found: list[Decision] = []
    if re.search(r"\bapprove\b", norm):
        decisions_found.append("APPROVE")
    if re.search(r"\bhold\b", norm):
        decisions_found.append("HOLD")
    if re.search(r"\bdecline\b", norm):
        decisions_found.append("DECLINE")

    reasons_found: list[Reason] = []
    for phrase, code in _REASON_PHRASES:
        if re.search(rf"\b{re.escape(phrase)}\b", norm):
            reasons_found.append(code)

    has_stop_true = (
        "don't check any further rules" in norm
        or "do not check any further rules" in norm
    )
    has_stop_false = "keep checking the rest" in norm

    confident = (
        len(decisions_found) == 1
        and len(reasons_found) == 1
        and (has_stop_true ^ has_stop_false)
    )

    decision: Decision = decisions_found[0] if len(decisions_found) == 1 else "APPROVE"
    reason: Reason = reasons_found[0] if len(reasons_found) == 1 else "NONE"
    freeze = ("freeze the account" in norm) and decision == "DECLINE"
    stop = has_stop_true

    return ParsedOutcome(
        decision=decision,
        reason=reason,
        freeze=freeze,
        stop=stop,
        confident=confident,
    )
