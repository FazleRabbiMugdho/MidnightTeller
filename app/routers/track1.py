from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.contracts.engine import EvalContext, HistoryEntry
from app.contracts.rules import CompiledRuleset
from app.contracts.timeutil import parse_ts
from app.engine.runner import RealRuleEngine
from app.routers import require_admin

router = APIRouter(prefix="/debug/engine", tags=["track1"], dependencies=[Depends(require_admin)])


class EvaluateRequest(BaseModel):
    ruleset: CompiledRuleset
    event: dict[str, Any]
    history: list[dict[str, Any]] = Field(default_factory=list)
    available_balance: int = 0
    confirmed_fraud_payees: list[str] = Field(default_factory=list)


@router.get("/ping")
async def ping() -> dict[str, object]:
    return {"track": 1, "impl": "real"}


@router.post("/evaluate")
async def evaluate_debug(req: EvaluateRequest) -> dict[str, Any]:
    ev_ts = parse_ts(req.event.get("ts"))
    if ev_ts is None:
        raise HTTPException(status_code=400, detail="Invalid event.ts")

    entries: list[HistoryEntry] = []
    for item in req.history:
        hts = parse_ts(item.get("ts"))
        if hts is None:
            raise HTTPException(status_code=400, detail=f"Invalid history ts on seq {item.get('seq')}")
        entries.append(
            HistoryEntry(
                seq=int(item["seq"]),
                type=str(item["type"]),
                ts=hts,
                event=item,
            )
        )
    entries.sort(key=lambda e: e.seq)

    ctx = EvalContext(
        event=req.event,
        ts=ev_ts,
        history=entries,
        available_balance=req.available_balance,
        confirmed_fraud_payees=frozenset(req.confirmed_fraud_payees),
    )
    res = RealRuleEngine().evaluate(req.ruleset, ctx)
    return res.model_dump()
