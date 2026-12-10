import hashlib
import re
import unicodedata
from typing import Any, Literal
from pydantic import BaseModel

Decision = Literal["APPROVE", "HOLD", "DECLINE"]
Reason = Literal[
    "ACCOUNT_TAKEOVER",
    "MULE_ACTIVITY",
    "SOCIAL_ENGINEERING_SCAM",
    "CARD_TESTING",
    "DORMANT_REACTIVATION",
    "NONE",
]
OPS = ("eq", "neq", "gt", "gte", "lt", "lte", "in", "not_in", "contains_any", "is_missing")


class RawDefault(BaseModel):
    decision: Decision
    reason: Reason


class RawRule(BaseModel):
    id: str
    priority: int
    enabled: bool
    text: str


class RawRuleset(BaseModel):
    version: str
    default: RawDefault
    rules: list[RawRule]


class Then(BaseModel):
    decision: Decision
    reason: Reason
    freeze: bool = False


class RuleBody(BaseModel):
    when: dict[str, Any]
    then: Then
    stop: bool


class CompiledRule(RuleBody):
    id: str
    priority: int
    enabled: bool


class CompiledRuleset(BaseModel):
    version: str
    default: RawDefault
    rules: list[CompiledRule]

    def ordered_enabled(self) -> list[CompiledRule]:
        """Return enabled rules sorted by priority ascending, then id ascending."""
        return sorted((r for r in self.rules if r.enabled), key=lambda r: (r.priority, r.id))


NEVER_MATCH_BODY = RuleBody(
    when={"any": []},
    then=Then(decision="APPROVE", reason="NONE"),
    stop=False,
)


def normalize_text(t: str) -> str:
    """Normalize rule text with NFC and collapsed whitespace."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", t)).strip()


def text_hash(t: str) -> str:
    """Return SHA-256 hex digest of normalized rule text."""
    return hashlib.sha256(normalize_text(t).encode("utf-8")).hexdigest()


def empty_ruleset(raw: RawRuleset) -> CompiledRuleset:
    """Return an empty compiled ruleset preserving version and default."""
    return CompiledRuleset(version=raw.version, default=raw.default, rules=[])


def leaf_facts(cond: dict[str, Any]) -> list[str]:
    """Walk a condition tree and return leaf fact names in first-occurrence order without duplicates."""
    seen: set[str] = set()
    ordered: list[str] = []

    def _walk(node: Any) -> None:
        if not isinstance(node, dict):
            return
        if "fact" in node and isinstance(node["fact"], str):
            fact = node["fact"]
            if fact not in seen:
                seen.add(fact)
                ordered.append(fact)
            return
        for key in ("all", "any"):
            if key in node and isinstance(node[key], list):
                for child in node[key]:
                    _walk(child)
                return
        if "not" in node and isinstance(node["not"], dict):
            _walk(node["not"])

    _walk(cond)
    return ordered
