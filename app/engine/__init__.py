from app.contracts.engine import RuleEngine
from app.mocks.engine import MockRuleEngine


def build_engine() -> RuleEngine:
    return MockRuleEngine()
