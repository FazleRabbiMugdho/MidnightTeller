import json

import app.contracts.keywords as keywords


def test_health(client) -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_night0_exact_replay(client, night0) -> None:
    for delivery in night0["deliveries"]:
        resp = client.post("/decide", content=json.dumps(delivery["event"]))
        assert resp.status_code == delivery["status"]
        assert resp.json() == delivery["body"]


def test_decide_malformed_json_array(client) -> None:
    resp = client.post("/decide", content="[1,2]")
    assert resp.status_code == 400
    assert resp.json() == {"error": "MALFORMED_JSON"}


def test_keywords_counts() -> None:
    assert len([k for k in keywords.KEYWORDS.values() if k.kind == "feature"]) == 49
    assert len([k for k in keywords.KEYWORDS.values() if k.kind == "builtin"]) == 8
    assert len([k for k in keywords.KEYWORDS.values() if k.kind == "event"]) == 36
