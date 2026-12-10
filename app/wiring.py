from functools import lru_cache

from app.compiler import build_compiler
from app.contracts.gateway import Gateway
from app.engine import build_engine
from app.gateway import build_gateway
from app.storage import build_journal, build_recovery, build_rule_cache


@lru_cache
def get_gateway() -> Gateway:
    rule_cache = build_rule_cache()
    journal = build_journal()
    return build_gateway(
        engine=build_engine(),
        compiler=build_compiler(rule_cache=rule_cache, journal=journal),
        journal=journal,
        recovery=build_recovery(),
    )
