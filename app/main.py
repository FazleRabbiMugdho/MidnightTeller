from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.config import get_settings
from app.routers.core import router as core_router
from app.routers.track1 import router as track1_router
from app.routers.track2 import router as track2_router
from app.routers.track3 import router as track3_router
from app.wiring import get_gateway

settings = get_settings()
logging.basicConfig(level=settings.log_level)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    gw = get_gateway()
    await gw.startup()
    compiler = getattr(gw, "_compiler", None)
    warmup = getattr(compiler, "warmup", None)
    if callable(warmup):
        try:
            await warmup()
        except Exception as exc:
            logging.getLogger(__name__).warning("Compiler warmup failed (ignored): %s", exc)
    try:
        yield
    finally:
        await gw.shutdown()


app = FastAPI(title="Night Watch", version="1.0.0", lifespan=lifespan)
app.include_router(core_router)
app.include_router(track1_router)
app.include_router(track2_router)
app.include_router(track3_router)


@app.get("/", include_in_schema=False)
async def root() -> dict[str, str]:
    return {"service": "Night Watch", "status": "ok"}


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logging.getLogger(__name__).exception("Unhandled error on %s", request.url.path)
    return JSONResponse(status_code=500, content={"error": "INTERNAL"})
