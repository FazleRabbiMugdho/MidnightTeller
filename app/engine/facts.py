from collections.abc import Callable
from typing import Any

from app.contracts.engine import EvalContext
from app.contracts.events import MONEY_OUT
from app.contracts.keywords import KEYWORDS, UNDEFINED_PREFIX
from app.contracts.timeutil import dhaka_date, dhaka_hour, floor_minutes, parse_date


class _Missing:
    """Sentinel representing an absent, null, or inapplicable fact."""

    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING = _Missing()

_GEO_MONEY_OUT = frozenset({"TRANSFER", "MFS_CASHOUT"})


def type_tag(value: Any) -> str:
    """Return strict JSON type tag; check bool before int since bool subclasses int."""
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return type(value).__name__


def same_value(a: Any, b: Any) -> bool:
    """Return True iff a and b share the same JSON type tag and equal value."""
    return type_tag(a) == type_tag(b) and a == b


def get_path(obj: dict[str, Any], path: str) -> Any:
    """Walk dotted keys through nested dicts; return MISSING on absent key, non-dict, or None."""
    if not isinstance(obj, dict) or not path:
        return MISSING
    cur: Any = obj
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return MISSING
        cur = cur[part]
    return MISSING if cur is None else cur


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def resolve_builtin(name: str, ctx: EvalContext) -> Any:
    """Resolve one of the 8 built-in facts for the current EvalContext."""
    event = ctx.event
    ev_type = event.get("type")
    money_out = ev_type in MONEY_OUT

    if name == "account.balance":
        return ctx.available_balance if money_out else MISSING

    if name == "txn.hour":
        return dhaka_hour(ctx.ts) if money_out else MISSING

    if name == "txn.geo_is_home":
        if ev_type not in _GEO_MONEY_OUT:
            return MISSING
        geo = get_path(event, "geo")
        home = get_path(event, "customer.home_geo")
        if geo is MISSING or home is MISSING:
            return MISSING
        if isinstance(geo, str) and isinstance(home, str):
            return geo == home
        return False

    if name == "txn.amount_pct_of_monthly_avg":
        if not money_out:
            return MISSING
        amount = get_path(event, "amount")
        avg = get_path(event, "customer.avg_monthly_out")
        if not _is_strict_int(amount) or not _is_strict_int(avg):
            return MISSING
        return (amount * 100) // max(1, avg)

    if ev_type != "TRANSFER":
        return MISSING

    if name == "counterparty.is_new":
        cp = event.get("counterparty")
        if not isinstance(cp, dict) or "first_seen" not in cp:
            return MISSING
        return cp["first_seen"] is None

    if name == "counterparty.first_seen_days":
        first_seen = get_path(event, "counterparty.first_seen")
        if first_seen is MISSING:
            return MISSING
        parsed = parse_date(first_seen)
        if parsed is None:
            return MISSING
        return (dhaka_date(ctx.ts) - parsed).days

    if name == "counterparty.confirmed_fraud":
        cp_id = get_path(event, "counterparty.account_id")
        if not isinstance(cp_id, str):
            return MISSING
        return cp_id in ctx.confirmed_fraud_payees

    if name == "counterparty.mins_since_beneficiary_add":
        cust_id = get_path(event, "customer.id")
        cp_id = get_path(event, "counterparty.account_id")
        if cust_id is MISSING or cp_id is MISSING:
            return MISSING
        for entry in reversed(ctx.history):
            if entry.type != "BENEFICIARY_ADD":
                continue
            if same_value(get_path(entry.event, "customer.id"), cust_id) and same_value(
                get_path(entry.event, "beneficiary.account_id"), cp_id
            ):
                return floor_minutes(entry.ts, ctx.ts)
        return MISSING

    return MISSING


def resolve_event_field(name: str, ctx: EvalContext) -> Any:
    """Resolve an event.<path> field from the current event."""
    if not name.startswith("event."):
        return MISSING
    return get_path(ctx.event, name[6:])


class Resolver:
    """Memoizing fact resolver for event fields, built-ins, and features."""

    def __init__(
        self,
        ctx: EvalContext,
        feature_fn: Callable[[str, EvalContext], Any] | None = None,
    ) -> None:
        self._ctx = ctx
        if feature_fn is None:
            from app.engine.features import compute_feature

            self._feature_fn: Callable[[str, EvalContext], Any] = compute_feature
        else:
            self._feature_fn = feature_fn
        self._cache: dict[str, Any] = {}

    def get(self, name: str) -> Any:
        if name in self._cache:
            return self._cache[name]
        if name.startswith(UNDEFINED_PREFIX):
            val: Any = MISSING
        elif name.startswith("event."):
            val = resolve_event_field(name, self._ctx)
        else:
            kw = KEYWORDS.get(name)
            if kw is None:
                val = MISSING
            elif kw.kind == "builtin":
                val = resolve_builtin(name, self._ctx)
            elif kw.kind == "feature":
                val = self._feature_fn(name, self._ctx)
            else:
                val = MISSING
        self._cache[name] = val
        return val
