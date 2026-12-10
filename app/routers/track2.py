from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.compiler.service import RealRuleCompiler
from app.contracts.rules import RawRuleset
from app.mocks.storage import MemoryRuleCache
from app.routers import require_admin
from app.storage import build_rule_cache

router = APIRouter(prefix="/debug/compiler", tags=["track2"], dependencies=[Depends(require_admin)])

_DEBUG_CACHE = build_rule_cache()
_DEBUG_COMPILER = RealRuleCompiler(rule_cache=_DEBUG_CACHE)


class CompileDebugRequest(BaseModel):
    ruleset: RawRuleset


@router.get("/ping")
async def ping() -> dict[str, object]:
    return {"track": 2, "impl": "real"}


@router.post("/compile")
async def compile_debug(payload: CompileDebugRequest) -> dict[str, Any]:
    res = await _DEBUG_COMPILER.compile_ruleset(
        payload.ruleset,
        None,
        session_id="debug",
        seq=1,
    )
    return res.model_dump()


@router.get("/cache")
async def cache_stats() -> dict[str, Any]:
    cache = _DEBUG_CACHE if _DEBUG_CACHE is not None else MemoryRuleCache()
    return {
        "memory_entries": cache.size(),
        "supabase": cache.remote_enabled(),
    }
