from app.contracts.compiler import RuleCompiler
from app.contracts.engine import RuleEngine
from app.contracts.gateway import Gateway
from app.contracts.storage import Journal, SessionRecovery
from app.gateway.gateway import RealGateway


def build_gateway(
    engine: RuleEngine,
    compiler: RuleCompiler,
    journal: Journal,
    recovery: SessionRecovery,
) -> Gateway:
    return RealGateway(engine=engine, compiler=compiler, journal=journal, recovery=recovery)
