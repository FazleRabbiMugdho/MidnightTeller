from app.contracts.storage import Journal, RuleCache, SessionRecovery
from app.mocks.storage import MemoryRuleCache, NullJournal, NullRecovery


def build_journal() -> Journal:
    return NullJournal()


def build_rule_cache() -> RuleCache:
    return MemoryRuleCache()


def build_recovery() -> SessionRecovery:
    return NullRecovery()
