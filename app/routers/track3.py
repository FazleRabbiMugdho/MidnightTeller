from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.contracts.gateway import SessionSnapshot
from app.routers import require_admin
from app.wiring import get_gateway

router = APIRouter(prefix="/debug/sessions", tags=["track3"], dependencies=[Depends(require_admin)])


@router.get("/ping")
async def ping() -> dict[str, object]:
    return {"track": 3, "impl": "real"}


@router.get("/")
async def list_sessions() -> list[dict[str, Any]]:
    return get_gateway().list_sessions()


@router.get("/{session_id}")
async def get_session(session_id: str) -> SessionSnapshot:
    snap = get_gateway().session_snapshot(session_id)
    if snap is None:
        raise HTTPException(status_code=404)
    return snap
