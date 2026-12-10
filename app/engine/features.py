from datetime import datetime, timedelta
import json
from typing import Any

from app.contracts.engine import EvalContext
from app.contracts.timeutil import floor_minutes
from app.engine.facts import MISSING, get_path, same_value, type_tag
from app.engine.feature_specs import SPECS


def _hashable_distinct_key(val: Any) -> tuple[str, Any]:
    tag = type_tag(val)
    if isinstance(val, (str, int, float, bool)):
        return (tag, val)
    return (tag, json.dumps(val, sort_keys=True, ensure_ascii=False))


def compute_feature(name: str, ctx: EvalContext) -> Any:
    """Compute a declarative keyword-table feature from night history."""
    spec = SPECS.get(name)
    if spec is None:
        return MISSING

    kv = get_path(ctx.event, spec.key)
    if kv is MISSING:
        return MISSING

    t = ctx.ts
    lo = t - timedelta(minutes=spec.window) if spec.window is not None else None

    candidates: list[tuple[datetime, dict[str, Any]]] = []
    for h in ctx.history:
        if h.type not in spec.types:
            continue
        if not same_value(get_path(h.event, spec.key), kv):
            continue
        if spec.filter is not None and not spec.filter(h.event):
            continue
        if lo is not None and not (lo <= h.ts <= t):
            continue
        candidates.append((h.ts, h.event))

    if (
        spec.include_current
        and ctx.event.get("type") in spec.types
        and (spec.filter is None or spec.filter(ctx.event))
    ):
        candidates.append((t, ctx.event))

    agg = spec.agg
    if agg == "count":
        return len(candidates)

    if agg == "sum":
        assert spec.field is not None
        total = 0
        for _ts, ev in candidates:
            val = get_path(ev, spec.field)
            if isinstance(val, int) and not isinstance(val, bool):
                total += val
        return total

    if agg == "max":
        assert spec.field is not None
        nums = [
            val
            for _ts, ev in candidates
            if isinstance((val := get_path(ev, spec.field)), int) and not isinstance(val, bool)
        ]
        return max(nums) if nums else MISSING

    if agg == "distinct":
        assert spec.field is not None
        seen: set[tuple[str, Any]] = set()
        for _ts, ev in candidates:
            val = get_path(ev, spec.field)
            if val is not MISSING:
                seen.add(_hashable_distinct_key(val))
        return len(seen)

    if agg == "latest":
        assert spec.field is not None
        if not candidates:
            return MISSING
        _last_ts, last_ev = candidates[-1]
        return get_path(last_ev, spec.field)

    if agg == "mins_since":
        if not candidates:
            return MISSING
        last_ts, _last_ev = candidates[-1]
        return floor_minutes(last_ts, t)

    return MISSING
