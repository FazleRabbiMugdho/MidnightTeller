"""Flat LLMNode list to nested condition dict converter."""

import json
from typing import Any

from app.compiler.schema import LLMNode
from app.contracts.rules import OPS


class ConversionError(ValueError):
    """Raised when a flat node graph cannot form a valid condition tree."""


def nodes_to_condition(root: str, nodes: list[LLMNode]) -> dict[str, Any]:
    """Convert flat LLMNode list rooted at `root` into a nested condition dict."""
    by_id: dict[str, LLMNode] = {}
    for node in nodes:
        if node.id in by_id:
            raise ConversionError(f"Duplicate node id: {node.id}")
        by_id[node.id] = node

    if root not in by_id:
        raise ConversionError(f"Root node {root!r} not found in nodes")

    visiting: set[str] = set()

    def _build(node_id: str, depth: int) -> dict[str, Any]:
        if depth > 5:
            raise ConversionError(f"Condition nesting exceeds max depth 5 at node {node_id!r}")
        if node_id in visiting:
            raise ConversionError(f"Cycle detected at node {node_id!r}")
        node = by_id.get(node_id)
        if node is None:
            raise ConversionError(f"Missing child node {node_id!r}")

        visiting.add(node_id)
        try:
            if node.kind in ("all", "any"):
                return {node.kind: [_build(cid, depth + 1) for cid in node.children]}
            if node.kind == "not":
                if len(node.children) != 1:
                    raise ConversionError(f"'not' node {node_id!r} must have exactly 1 child")
                return {"not": _build(node.children[0], depth + 1)}
            if node.kind == "leaf":
                if not node.fact or not isinstance(node.fact, str):
                    raise ConversionError(f"Leaf node {node_id!r} missing fact")
                if node.op not in OPS:
                    raise ConversionError(f"Leaf node {node_id!r} has invalid op {node.op!r}")
                if node.op == "is_missing":
                    value: Any = None
                else:
                    if node.value_json is None:
                        raise ConversionError(f"Leaf node {node_id!r} missing value_json for op {node.op}")
                    try:
                        value = json.loads(node.value_json)
                    except json.JSONDecodeError as exc:
                        if '\\"' in node.value_json:
                            try:
                                value = json.loads(node.value_json.replace('\\"', '"'))
                            except json.JSONDecodeError:
                                raise ConversionError(
                                    f"Leaf node {node_id!r} invalid value_json {node.value_json!r}: {exc}"
                                ) from exc
                        else:
                            raise ConversionError(
                                f"Leaf node {node_id!r} invalid value_json {node.value_json!r}: {exc}"
                            ) from exc
                return {"fact": node.fact, "op": node.op, "value": value}
            raise ConversionError(f"Unknown node kind: {node.kind!r}")
        finally:
            visiting.remove(node_id)

    return _build(root, 1)
