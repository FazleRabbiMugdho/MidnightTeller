from app.compiler.service import RealRuleCompiler
from app.contracts.compiler import RuleCompiler
from app.contracts.storage import Journal, RuleCache


def build_compiler(rule_cache: RuleCache, journal: Journal | None = None) -> RuleCompiler:
    """Build the production RuleCompiler (journal optional for Wave 0 wiring compatibility)."""
    return RealRuleCompiler(rule_cache=rule_cache, journal=journal)
