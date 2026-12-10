from app.contracts.compiler import RuleCompiler
from app.contracts.storage import RuleCache
from app.mocks.compiler import MockRuleCompiler


def build_compiler(rule_cache: RuleCache) -> RuleCompiler:
    return MockRuleCompiler()
