import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
import pytest

from app.main import app

_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


@pytest.fixture
def night0() -> dict[str, Any]:
    return json.loads((_FIXTURES_DIR / "night0.json").read_text(encoding="utf-8"))


@pytest.fixture
def client():
    with TestClient(app) as tc:
        yield tc
