from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from app.contracts.events import MONEY_OUT
from app.contracts.keywords import KEYWORDS
from app.engine.facts import MISSING, get_path


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    agg: Literal["count", "sum", "max", "distinct", "latest", "mins_since"]
    types: frozenset[str]
    key: str
    window: int | None
    include_current: bool
    field: str | None = None
    filter: Callable[[dict[str, Any]], bool] | None = None


OUT = MONEY_OUT


def _is_strict_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _failed_login(e: dict[str, Any]) -> bool:
    return get_path(e, "success") is False


def _ok_login(e: dict[str, Any]) -> bool:
    return get_path(e, "success") is True


def _big10k(e: dict[str, Any]) -> bool:
    amt = get_path(e, "amount")
    return _is_strict_int(amt) and amt >= 10000


def _small100(e: dict[str, Any]) -> bool:
    amt = get_path(e, "amount")
    return _is_strict_int(amt) and amt <= 100


def _new_payee(e: dict[str, Any]) -> bool:
    return get_path(e, "counterparty.first_seen") is MISSING


_SPEC_LIST: list[FeatureSpec] = [
    FeatureSpec("f.agents_90m", "distinct", frozenset({"MFS_CASHOUT"}), "account_id", 90, True, "agent_id"),
    FeatureSpec("f.bills_20m", "count", frozenset({"BILL_PAY"}), "account_id", 20, False),
    FeatureSpec("f.card_30m", "count", frozenset({"CARD_TXN"}), "card_id", 30, False),
    FeatureSpec("f.card_cnt_5m", "count", frozenset({"CARD_TXN"}), "card_id", 5, False),
    FeatureSpec("f.card_count_10m", "count", frozenset({"CARD_TXN"}), "card_id", 10, False),
    FeatureSpec("f.card_max_120m", "max", frozenset({"CARD_TXN"}), "card_id", 120, True, "amount"),
    FeatureSpec("f.card_max_30m", "max", frozenset({"CARD_TXN"}), "card_id", 30, False, "amount"),
    FeatureSpec("f.card_txn_15m", "count", frozenset({"CARD_TXN"}), "card_id", 15, False),
    FeatureSpec("f.cash_count_60m", "count", frozenset({"MFS_CASHOUT"}), "customer.id", 60, False),
    FeatureSpec("f.cash_max_45m", "max", frozenset({"MFS_CASHOUT"}), "account_id", 45, False, "amount"),
    FeatureSpec("f.cashouts_10m", "count", frozenset({"MFS_CASHOUT"}), "account_id", 10, False),
    FeatureSpec("f.cp_senders_30m", "distinct", frozenset({"TRANSFER"}), "counterparty.account_id", 30, True, "account_id"),
    FeatureSpec("f.cust_amt_60m", "sum", frozenset({"TRANSFER", "LOGIN"}), "customer.id", 60, False, "amount"),
    FeatureSpec("f.dev_big_60m", "count", frozenset({"TRANSFER", "MFS_CASHOUT"}), "device_id", 60, False, filter=_big10k),
    FeatureSpec("f.dev_fail_30m", "count", frozenset({"LOGIN"}), "device_id", 30, False, filter=_failed_login),
    FeatureSpec("f.dev_people_60m", "distinct", frozenset({"LOGIN", "TRANSFER"}), "device_id", 60, False, "customer.id"),
    FeatureSpec("f.devices_60m", "distinct", frozenset({"LOGIN"}), "customer.id", 60, False, "device_id"),
    FeatureSpec("f.failed_25m", "count", frozenset({"LOGIN"}), "customer.id", 25, False, filter=_failed_login),
    *[
        FeatureSpec(f"f.failed_logins_{n}m", "count", frozenset({"LOGIN"}), "customer.id", n, False, filter=_failed_login)
        for n in (20, 30, 45, 60)
    ],
    FeatureSpec("f.last_memo", "latest", frozenset({"TRANSFER"}), "account_id", None, False, "memo"),
    FeatureSpec("f.last_out_memo", "latest", frozenset({"TRANSFER", "MFS_CASHOUT"}), "account_id", None, False, "memo"),
    FeatureSpec("f.last_reset_method", "latest", frozenset({"PASSWORD_RESET"}), "customer.id", None, False, "method"),
    FeatureSpec("f.mins_since_device_change", "mins_since", frozenset({"DEVICE_CHANGE"}), "customer.id", None, False),
    FeatureSpec("f.mins_since_fail", "mins_since", frozenset({"LOGIN"}), "customer.id", None, False, filter=_failed_login),
    FeatureSpec("f.mins_since_login", "mins_since", frozenset({"LOGIN"}), "customer.id", None, False, filter=_ok_login),
    FeatureSpec("f.mins_since_out", "mins_since", OUT, "account_id", None, False),
    FeatureSpec("f.mins_since_reset", "mins_since", frozenset({"PASSWORD_RESET"}), "customer.id", None, False),
    FeatureSpec("f.mins_since_sim_swap", "mins_since", frozenset({"SIM_SWAP"}), "customer.id", None, False),
    FeatureSpec("f.new_device", "latest", frozenset({"DEVICE_CHANGE"}), "customer.id", None, False, "new_device_id"),
    FeatureSpec("f.out_cnt_60m", "count", OUT, "account_id", 60, False),
    *[
        FeatureSpec(f"f.out_count_{n}m", "count", OUT, "account_id", n, False)
        for n in (10, 15, 20, 25, 30)
    ],
    FeatureSpec("f.out_new_sum_90m", "sum", frozenset({"TRANSFER"}), "account_id", 90, False, "amount", filter=_new_payee),
    FeatureSpec("f.out_sum_30m_inc", "sum", OUT, "account_id", 30, True, "amount"),
    *[
        FeatureSpec(f"f.out_sum_{n}m", "sum", OUT, "account_id", n, False, "amount")
        for n in (15, 30, 60, 90)
    ],
    FeatureSpec("f.payers_60m", "distinct", frozenset({"TRANSFER"}), "counterparty.account_id", 60, False, "account_id"),
    FeatureSpec("f.senders_15m", "distinct", frozenset({"TRANSFER"}), "counterparty.account_id", 15, True, "account_id"),
    FeatureSpec("f.senders_to_cp_60m", "distinct", frozenset({"TRANSFER"}), "counterparty.account_id", 60, True, "account_id"),
    FeatureSpec("f.small_card_10m", "count", frozenset({"CARD_TXN"}), "card_id", 10, False, filter=_small100),
    FeatureSpec("f.tr_max_60m", "max", frozenset({"TRANSFER"}), "account_id", 60, False, "amount"),
]

SPECS: dict[str, FeatureSpec] = {s.name: s for s in _SPEC_LIST}

assert set(SPECS) == {k for k, v in KEYWORDS.items() if v.kind == "feature"}
