import json
import shutil
from pathlib import Path

import pytest
from fastapi import FastAPI, WebSocketDisconnect
from fastapi.testclient import TestClient
from itsdangerous import TimestampSigner

from backend import config, logger
from backend.auth import COOKIE, serializer
from backend.consult import router
from backend.seed import seed_lab


@pytest.fixture
def consult_client(tmp_path, monkeypatch):
    ground_truth = tmp_path / "ground-truth"
    ground_truth.mkdir()
    shutil.copyfile(Path(__file__).resolve().parents[1] / "ground-truth/apis.json",
                    ground_truth / "apis.json")
    seed_lab(tmp_path)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "data/lab.db")
    traffic = tmp_path / "logs/traffic.jsonl"
    monkeypatch.setattr(logger, "TRAFFIC_PATH", traffic)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app, base_url=config.MAIN_ORIGIN) as client:
        yield client, traffic


def session_headers(user_id, origin=config.MAIN_ORIGIN):
    return {"cookie": f"{COOKIE}={serializer.dumps(user_id)}", "origin": origin}


def consult_path(room_id, user_id):
    token = serializer.dumps({"user_id": user_id, "room_id": room_id}, salt="consult")
    return f"/ws/consult/{room_id}?token={token}"


def test_consult_broadcasts_only_to_room_and_keeps_room_after_peer_leaves(consult_client):
    client, traffic = consult_client
    with client.websocket_connect(consult_path("room-1001", 5), headers=session_headers(5)) as doctor:
        with (
            client.websocket_connect(consult_path("room-1001", 1), headers=session_headers(1)) as alice,
            client.websocket_connect(consult_path("room-1009", 2), headers=session_headers(2)) as bob,
        ):
            alice.send_text("Ready for the appointment")
            message = {
                "room_id": "room-1001", "sender": "Alice Nguyen",
                "message": "Ready for the appointment",
            }
            assert doctor.receive_json() == message
            assert alice.receive_json() == message
            bob.send_text("Waiting in the other room")
            assert bob.receive_json()["message"] == "Waiting in the other room"
        doctor.send_text("Closing the visit")
        assert doctor.receive_json()["sender"] == "Dr. Evelyn Chen"

    entries = [json.loads(line) for line in traffic.read_text(encoding="utf-8").splitlines()]
    assert {(entry["path"], entry["role"], entry["status"]) for entry in entries} == {
        ("/ws/consult/room-1001", "Doctor", 101),
        ("/ws/consult/room-1001", "Patient", 101),
        ("/ws/consult/room-1009", "Patient", 101),
    }


@pytest.mark.parametrize(("path", "headers"), [
    (consult_path("room-1001", 5), {}),
    (consult_path("room-1001", 2), session_headers(2)),
    (consult_path("room-1001", 3), session_headers(3)),
    (consult_path("room-1001", 5), session_headers(5, "https://example.test")),
    (consult_path("room-9999", 5), session_headers(5)),
])
def test_consult_rejects_unauthorized_or_unknown_room(consult_client, path, headers):
    client, traffic = consult_client
    with pytest.raises(WebSocketDisconnect) as response, client.websocket_connect(path, headers=headers):
        pytest.fail("Unauthorized WebSocket was accepted")
    assert response.value.code == 1008
    assert json.loads(traffic.read_text(encoding="utf-8"))["status"] == 403


@pytest.mark.parametrize("token_case", ["missing", "invalid", "wrong-user", "wrong-room", "expired"])
def test_consult_requires_a_valid_token_bound_to_session_and_room(consult_client, monkeypatch, token_case):
    client, _ = consult_client
    path = "/ws/consult/room-1001"
    if token_case == "invalid":
        path += "?token=invalid"
    elif token_case == "wrong-user":
        path = consult_path("room-1001", 1)
    elif token_case == "wrong-room":
        token = serializer.dumps({"user_id": 5, "room_id": "room-1009"}, salt="consult")
        path += f"?token={token}"
    elif token_case == "expired":
        old_timestamp = TimestampSigner("test-only").get_timestamp() - 301
        with monkeypatch.context() as clock:
            clock.setattr(TimestampSigner, "get_timestamp", lambda self: old_timestamp)
            path = consult_path("room-1001", 5)

    with pytest.raises(WebSocketDisconnect) as response, client.websocket_connect(path, headers=session_headers(5)):
        pytest.fail("WebSocket accepted an invalid room token")
    assert response.value.code == 1008
