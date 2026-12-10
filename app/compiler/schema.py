"""Pydantic models for flat-graph structured output from instructor."""

from typing import Literal

from pydantic import BaseModel, Field

from app.contracts.rules import Decision, Reason


class LLMNode(BaseModel):
    """Single node in a flat condition graph emitted by the LLM."""

    id: str
    kind: Literal["leaf", "all", "any", "not"]
    fact: str | None = None
    op: Literal[
        "eq",
        "neq",
        "gt",
        "gte",
        "lt",
        "lte",
        "in",
        "not_in",
        "contains_any",
        "is_missing",
    ] | None = None
    value_json: str | None = None
    children: list[str] = Field(default_factory=list)


class LLMRule(BaseModel):
    """Complete compiled rule returned by the LLM before tree conversion."""

    root: str
    nodes: list[LLMNode]
    decision: Decision
    reason: Reason
    freeze: bool = False
    stop: bool
