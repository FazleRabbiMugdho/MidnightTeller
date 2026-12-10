from typing import Any

from app.contracts.rules import RuleBody
from app.contracts.storage import JournalRecord, RecoveredSession


class NullJournal:
    """No-op journal implementation when persistence is disabled."""

    async def start(self) -> None:
        return None

    async def stop(self) -> None:
        return None

    def record_session(self, session_id: str, config: dict[str, Any]) -> None:
        return None

    def record(self, rec: JournalRecord) -> None:
        return None

    def record_compile(self, row: dict[str, Any]) -> None:
        return None


class MemoryRuleCache:
    """Process-local in-memory rule cache."""

    def __init__(self) -> None:
        self._store: dict[str, RuleBody] = {}

    async def get(self, text_hash: str) -> RuleBody | None:
        return self._store.get(text_hash)

    async def put(self, text_hash: str, rule_text: str, body: RuleBody, model: str) -> None:
        self._store[text_hash] = body

    def size(self) -> int:
        return len(self._store)

    def remote_enabled(self) -> bool:
        return False


class NullRecovery:
    """No-op session recovery implementation."""

    async def load(self, session_id: str) -> RecoveredSession | None:
        return None
