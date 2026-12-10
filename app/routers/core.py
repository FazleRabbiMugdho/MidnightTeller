from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.wiring import get_gateway

router = APIRouter()


@router.get("/health")
async def health() -> JSONResponse:
    return JSONResponse({"status": "ok"})


@router.post("/decide")
async def decide(request: Request) -> JSONResponse:
    raw = await request.body()
    status, payload = await get_gateway().decide(raw)
    return JSONResponse(status_code=status, content=payload)
