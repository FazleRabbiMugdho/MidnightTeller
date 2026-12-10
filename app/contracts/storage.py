from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel

from app.contracts.rules import RuleBody


class JournalRecord(BaseModel):
    session_id: str
    seq: int
    kind: Literal["processed", "given_up"]
    event_type: str | None = None
    payload: dict[str, Any] | None = None
    fingerprint: str | None = None
    status: int | None = None
    body: dict[str, Any] | None = None
    compiled: dict[str, Any] | None = None


class RecoveredSession(BaseModel):
    session_id: str
    config: dict[str, Any]
    records: list[JournalRecord]


@runtime_checkable
class Journal(Protocol):
    async def start(self) -> None: ...

    async def stop(self) -> None: ...

    def record_session(self, session_id: str, config: dict[str, Any]) -> None: ...

    def record(self, rec: JournalRecord) -> None: ...

    def record_compile(self, row: dict[str, Any]) -> None: ...


@runtime_checkable
class RuleCache(Protocol):
    async def get(self, text_hash: str) -> RuleBody | None: ...

    async def put(self, text_hash: str, rule_text: str, body: RuleBody, model: str) -> None: ...

    def size(self) -> int: ...

    def remote_enabled(self) -> bool: ...


@runtime_checkable
class SessionRecovery(Protocol):
    async def load(self, session_id: str) -> RecoveredSession | None: ...
