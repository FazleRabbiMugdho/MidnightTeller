from fastapi import APIRouter, Depends

from app.routers import require_admin

router = APIRouter(prefix="/debug/compiler", tags=["track2"], dependencies=[Depends(require_admin)])


@router.get("/ping")
async def ping() -> dict[str, object]:
    return {"track": 2, "impl": "mock"}
