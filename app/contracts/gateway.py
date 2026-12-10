from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel


class AccountSnapshot(BaseModel):
    account_id: str
    customer_id: str
    available: int
    frozen: bool


class SessionSnapshot(BaseModel):
    session_id: str
    next_seq: int
    processed: int
    given_up: list[int]
    buffered: list[int]
    ruleset_version: str | None
    rule_ids: list[str]
    accounts: list[AccountSnapshot]
    open_holds: int
    capacity_used: dict[str, int]
    confirmed_fraud_payees: list[str]
    ended: bool
    recent: list[dict[str, Any]]  # last 25 items: {"seq","type","status","decision","reason_codes","matched_rules"}


@runtime_checkable
class Gateway(Protocol):
    async def startup(self) -> None: ...

    async def shutdown(self) -> None: ...

    async def decide(self, raw_body: bytes) -> tuple[int, dict[str, Any]]: ...

    def list_sessions(self) -> list[dict[str, Any]]: ...

    def session_snapshot(self, session_id: str) -> SessionSnapshot | None: ...
