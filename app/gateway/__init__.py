from app.contracts.compiler import RuleCompiler
from app.contracts.engine import RuleEngine
from app.contracts.gateway import Gateway
from app.contracts.storage import Journal, SessionRecovery
from app.mocks.gateway import MockGateway


def build_gateway(
    engine: RuleEngine,
    compiler: RuleCompiler,
    journal: Journal,
    recovery: SessionRecovery,
) -> Gateway:
    return MockGateway()
