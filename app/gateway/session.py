import asyncio
from collections import deque
from dataclasses import dataclass, field
from time import monotonic
from typing import Any

from app.contracts.engine import HistoryEntry
from app.contracts.rules import CompiledRuleset


@dataclass(slots=True)
class AccountState:
    account_id: str
    customer_id: str
    available: int
    frozen: bool = False


@dataclass(slots=True)
class HoldState:
    seq: int
    account_id: str
    amount: int
    is_internal: bool
    receiver_account_id: str | None
    open: bool = True


@dataclass(slots=True)
class StoredResponse:
    fingerprint: str
    status: int
    body: dict[str, Any]


@dataclass(slots=True)
class BufferedItem:
    event: dict[str, Any]
    fingerprint: str
    future: asyncio.Future[tuple[int, dict[str, Any]]]


@dataclass(slots=True)
class SessionState:
    session_id: str
    config: dict[str, Any]
    gap_timeout_ms: int
    hold_capacity_per_hour: int
    accounts: dict[str, AccountState]
    ruleset: CompiledRuleset | None = None
    history: list[HistoryEntry] = field(default_factory=list)
    holds: dict[int, HoldState] = field(default_factory=dict)
    capacity_used: dict[str, int] = field(default_factory=dict)
    confirmed_fraud_payees: set[str] = field(default_factory=set)
    transfers_by_seq: dict[int, str] = field(default_factory=dict)
    next_seq: int = 1
    stored: dict[int, StoredResponse] = field(default_factory=dict)
    given_up: set[int] = field(default_factory=set)
    buffer: dict[int, BufferedItem] = field(default_factory=dict)
    first_observed: dict[int, float] = field(default_factory=dict)
    in_flight_seq: int | None = None
    in_flight_fp: str | None = None
    in_flight_future: asyncio.Future[tuple[int, dict[str, Any]]] | None = None
    pump_task: asyncio.Task[None] | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    cond: asyncio.Condition = field(init=False)
    ended: bool = False
    last_touch: float = field(default_factory=monotonic)
    recent: deque[dict[str, Any]] = field(default_factory=lambda: deque(maxlen=25))

    def __post_init__(self) -> None:
        self.cond = asyncio.Condition(self.lock)
