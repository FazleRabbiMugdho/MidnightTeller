from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from app.contracts.rules import CompiledRuleset, Decision


@dataclass(frozen=True, slots=True)
class HistoryEntry:
    seq: int
    type: str
    ts: datetime
    event: dict[str, Any]


@dataclass(slots=True)
class EvalContext:
    event: dict[str, Any]
    ts: datetime
    history: Sequence[HistoryEntry]
    available_balance: int
    confirmed_fraud_payees: frozenset[str] = frozenset()


class EngineResult(BaseModel):
    decision: Decision
    reason_codes: list[str]
    matched_rules: list[str]
    freeze: bool = False
    facts: dict[str, Any] = Field(default_factory=dict)
    explanation: str = ""


@runtime_checkable
class RuleEngine(Protocol):
    def evaluate(self, ruleset: CompiledRuleset, ctx: EvalContext) -> EngineResult: ...
