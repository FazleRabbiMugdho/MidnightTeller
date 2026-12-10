import json
from typing import Any

from app.contracts.engine import EngineResult, EvalContext
from app.contracts.keywords import response_fact_names
from app.contracts.rules import CompiledRule, CompiledRuleset, leaf_facts
from app.engine.evaluator import eval_condition
from app.engine.facts import MISSING, Resolver

SEVERITY: dict[str, int] = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}
REASON_POLICY = "all_matched"  # alternative: "decisive_only"


class RealRuleEngine:
    """Exact Night Watch rule engine."""

    def evaluate(self, ruleset: CompiledRuleset, ctx: EvalContext) -> EngineResult:
        rules = ruleset.ordered_enabled()

        ordered_names: list[str] = []
        seen_names: set[str] = set()
        for rule in rules:
            for name in leaf_facts(rule.when):
                if name not in seen_names:
                    seen_names.add(name)
                    ordered_names.append(name)
        fact_names = response_fact_names(ordered_names)

        resolver = Resolver(ctx)
        matched: list[CompiledRule] = []
        for rule in rules:
            if eval_condition(rule.when, resolver):
                matched.append(rule)
                if rule.stop:
                    break

        if matched:
            decision = max(matched, key=lambda r: SEVERITY[r.then.decision]).then.decision
            source_rules = (
                matched
                if REASON_POLICY == "all_matched"
                else [r for r in matched if r.then.decision == decision]
            )
            reasons: list[str] = []
            for r in source_rules:
                if r.then.reason != "NONE" and r.then.reason not in reasons:
                    reasons.append(r.then.reason)
            if not reasons:
                reasons = ["NONE"]
            freeze = decision == "DECLINE" and any(
                r.then.decision == "DECLINE" and r.then.freeze for r in matched
            )
        else:
            decision = ruleset.default.decision
            reasons = [ruleset.default.reason]
            freeze = False

        facts: dict[str, Any] = {
            name: (None if (val := resolver.get(name)) is MISSING else val)
            for name in fact_names
        }
        fact_part = (
            f"facts: {', '.join(f'{k}={json.dumps(v, ensure_ascii=False)}' for k, v in facts.items())}"
            if facts
            else "no facts read"
        )
        if matched:
            explanation = f"{decision} by {', '.join(r.id for r in matched)} ({', '.join(reasons)}); {fact_part}."
        else:
            explanation = f"{decision} by default of ruleset {ruleset.version} ({reasons[0]}); {fact_part}."

        return EngineResult(
            decision=decision,
            reason_codes=reasons,
            matched_rules=[r.id for r in matched],
            freeze=freeze,
            facts=facts,
            explanation=explanation,
        )
