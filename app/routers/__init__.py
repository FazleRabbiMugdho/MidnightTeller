from fastapi import Header, HTTPException

from app.config import get_settings


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Protect /debug/* endpoints via X-Admin-Token; return 404 when ADMIN_TOKEN is unset."""
    settings = get_settings()
    if not settings.admin_token:
        raise HTTPException(status_code=404)
    if x_admin_token != settings.admin_token:
        raise HTTPException(status_code=401)
