import json
from pathlib import Path
from typing import Any

from app.contracts.engine import EngineResult, EvalContext
from app.contracts.rules import CompiledRuleset

_FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"


class MockRuleEngine:
    """Fixture-backed mock rule engine for Wave 0 and Track 3 testing."""

    def __init__(self, path: Path | None = None) -> None:
        target = path or (_FIXTURES_DIR / "mock_engine_results.json")
        raw: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
        self._results: dict[str, EngineResult] = {
            k: EngineResult.model_validate(v) for k, v in raw.items()
        }

    def evaluate(self, ruleset: CompiledRuleset, ctx: EvalContext) -> EngineResult:
        key = f"{ctx.event.get('session_id')}:{ctx.event.get('seq')}"
        if key in self._results:
            return self._results[key]
        return EngineResult(
            decision=ruleset.default.decision,
            reason_codes=[ruleset.default.reason],
            matched_rules=[],
            facts={},
            explanation=f"{ruleset.default.decision} by default of ruleset {ruleset.version} (mock engine)",
        )
