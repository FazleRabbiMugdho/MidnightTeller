import json
from pathlib import Path
from typing import Any

from app.contracts.events import MONEY
from app.contracts.gateway import SessionSnapshot
from app.contracts.responses import ack, error_response, money_body

_FIXTURES_DIR = Path(__file__).resolve().parents[2] / "fixtures"


class MockGateway:
    """Fixture-driven gateway reproducing Night 0 exactly."""

    def __init__(self, path: Path | None = None) -> None:
        target = path or (_FIXTURES_DIR / "night0.json")
        data: dict[str, Any] = json.loads(target.read_text(encoding="utf-8"))
        self._index: dict[tuple[str, int], tuple[int, dict[str, Any]]] = {}
        for delivery in data.get("deliveries", []):
            ev = delivery["event"]
            self._index[(ev["session_id"], ev["seq"])] = (delivery["status"], delivery["body"])

    async def startup(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    async def decide(self, raw_body: bytes) -> tuple[int, dict[str, Any]]:
        try:
            obj = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return error_response("MALFORMED_JSON")
        if not isinstance(obj, dict):
            return error_response("MALFORMED_JSON")

        key = (obj.get("session_id"), obj.get("seq"))
        if isinstance(key[0], str) and isinstance(key[1], int) and not isinstance(key[1], bool):
            hit = self._index.get((key[0], key[1]))
            if hit is not None:
                return hit

        if obj.get("type") in MONEY:
            return 200, money_body("APPROVE", ["NONE"], [], [], 0, "mock gateway", facts={})
        return 200, ack()

    def list_sessions(self) -> list[dict[str, Any]]:
        return []

    def session_snapshot(self, session_id: str) -> SessionSnapshot | None:
        return None
