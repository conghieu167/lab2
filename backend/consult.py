"""WebSocket rooms for live telemedicine consultations."""

import asyncio
import os
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from itsdangerous import BadSignature

from .auth import current_user, serializer
from .config import MAIN_ORIGIN, MAIN_PORT
from .db import get_db
from .logger import log_request

router = APIRouter()
CONSULT_ROLES = {"Doctor", "Nurse", "Patient"}
TOKEN_MAX_AGE_SECONDS = 300


@dataclass
class ConsultRoom:
    members: set[WebSocket] = field(default_factory=set)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    connections: int = 0

    async def broadcast(self, payload: dict) -> None:
        async with self.lock:
            for peer in tuple(self.members):
                try:
                    await peer.send_json(payload)
                except (WebSocketDisconnect, RuntimeError, OSError):
                    self.members.discard(peer)


def can_join(room_id: str, user: dict | None) -> bool:
    if not user or user["role"] not in CONSULT_ROLES:
        return False
    with get_db() as db:
        appointment = db.execute(
            "SELECT patient_id FROM appointments WHERE room_id = ? AND mode = 'telemed'",
            (room_id,),
        ).fetchone()
    return appointment is not None and (
        user["role"] != "Patient" or appointment["patient_id"] == user["patient_id"]
    )


def has_room_token(token: str | None, room_id: str, user: dict | None) -> bool:
    if not token or not user:
        return False
    try:
        claims = serializer.loads(token, salt="consult", max_age=TOKEN_MAX_AGE_SECONDS)
    except BadSignature:
        return False
    return claims == {"user_id": user["id"], "room_id": room_id}


@router.websocket("/ws/consult/{room_id}")
async def consult(socket: WebSocket, room_id: str) -> None:
    start = time.monotonic()
    user = current_user(socket)
    origin = socket.headers.get('origin', MAIN_ORIGIN)
    remote_origin = urlsplit(origin)
    origin_allowed = origin == MAIN_ORIGIN or (
        os.environ.get('MEDFLOW_PUBLIC_ACCESS') == '1'
        and remote_origin.scheme in ('http', 'https')
        and remote_origin.netloc == socket.headers.get('host')
    )
    if (
        not origin_allowed
        or not has_room_token(socket.query_params.get("token"), room_id, user)
        or not can_join(room_id, user)
    ):
        await socket.close(code=1008)
        log_request(MAIN_PORT, "GET", socket.url.path, 403, (time.monotonic() - start) * 1000, user)
        return

    state = socket.app.state
    if not hasattr(state, "consult_rooms"):
        state.consult_rooms = {}
    rooms = state.consult_rooms
    if room_id not in rooms:
        rooms[room_id] = ConsultRoom()
    room = rooms[room_id]
    room.connections += 1
    try:
        async with room.lock:
            await socket.accept()
            room.members.add(socket)
        log_request(MAIN_PORT, "GET", socket.url.path, 101, (time.monotonic() - start) * 1000, user)
        while True:
            received = await socket.receive()
            if received["type"] == "websocket.disconnect":
                break
            message = received.get("text")
            if message is None:
                async with room.lock:
                    await socket.close(code=1003)
                break
            await room.broadcast({
                "room_id": room_id,
                "sender": user["display_name"],
                "message": message,
            })
    except WebSocketDisconnect:
        pass
    finally:
        room.members.discard(socket)
        room.connections -= 1
        if room.connections == 0:
            del rooms[room_id]
