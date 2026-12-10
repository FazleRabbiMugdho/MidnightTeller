from app.contracts.engine import RuleEngine
from app.engine.runner import RealRuleEngine


def build_engine() -> RuleEngine:
    return RealRuleEngine()
