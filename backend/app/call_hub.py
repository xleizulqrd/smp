"""
Clean WebRTC Call Signaling & Room State Hub for Phone (Caller) <-> Laptop (Dispatcher).
"""

import json
import logging
from datetime import datetime
from typing import Dict, Optional, Any, Callable, Awaitable, Set, Iterable, List
from fastapi import WebSocket

logger = logging.getLogger("smp_call_hub")


def format_caller_label(ua: str = "", ip: str = "", explicit_device: str = "") -> str:
    """Формирует понятную подпись источника вызова из реальных данных устройства и IP."""
    ua_l = (ua or "").lower()
    os_name = ""
    if "iphone" in ua_l:
        os_name = "iPhone"
    elif "ipad" in ua_l:
        os_name = "iPad"
    elif "android" in ua_l:
        os_name = "Android"
    elif "windows" in ua_l:
        os_name = "ПК Windows"
    elif "macintosh" in ua_l or "mac os" in ua_l:
        os_name = "Mac"
    elif "linux" in ua_l:
        os_name = "Linux"

    browser = ""
    if "telegram" in ua_l:
        browser = "Telegram"
    elif "edg/" in ua_l:
        browser = "Edge"
    elif "yabrowser" in ua_l:
        browser = "Яндекс"
    elif "chrome" in ua_l or "crios" in ua_l:
        browser = "Chrome"
    elif "firefox" in ua_l or "fxios" in ua_l:
        browser = "Firefox"
    elif "safari" in ua_l:
        browser = "Safari"

    dev_part = " · ".join(p for p in (os_name, browser) if p)
    if not dev_part:
        dev_part = (explicit_device or "").strip() or "Веб-клиент"

    clean_ip = (ip or "").split(",")[0].strip()
    if clean_ip:
        return f"{dev_part} ({clean_ip})"
    return dev_part


class CallHub:
    def __init__(self):
        # dispatcher_id -> {
        #   "callers": {caller_id: {"ws": WebSocket, "ip": str, "ua": str, "label": str}},
        #   "dispatchers": set[WebSocket],
        #   "queue": list[dict],
        #   "active_caller_id": str|None,
        #   "active_dispatcher_ws": WebSocket|None,
        #   "state": "idle"|"ringing"|"active",
        #   "caller_device": str,
        # }
        self.rooms: Dict[str, Dict[str, Any]] = {}

    def _get_room(self, dispatcher_id: str) -> Dict[str, Any]:
        return self.rooms.setdefault(dispatcher_id, {
            "callers": {},
            "dispatchers": set(),
            "queue": [],
            "active_caller_id": None,
            "active_dispatcher_ws": None,
            "state": "idle",
            "caller_device": "Мобильный телефон",
        })

    async def _send(self, ws: Optional[WebSocket], payload: Dict[str, Any]) -> bool:
        if not ws:
            return False
        try:
            await ws.send_text(json.dumps(payload, ensure_ascii=False))
            return True
        except Exception as e:
            logger.debug(f"CallHub send failed: {e}")
            return False

    async def _send_many(self, sockets: Iterable[WebSocket], payload: Dict[str, Any]):
        for ws in list(sockets):
            await self._send(ws, payload)

    def _caller_sockets(self, room: Dict[str, Any]) -> List[WebSocket]:
        return [info["ws"] for info in room["callers"].values() if info.get("ws")]

    def _public_queue(self, room: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [
            {
                "caller_id": item["caller_id"],
                "label": item["label"],
                "ip": item.get("ip", ""),
                "status": item["status"],
                "queued_at": item.get("queued_at", ""),
                "position": idx + 1,
            }
            for idx, item in enumerate(room["queue"])
        ]

    async def broadcast_status(self, dispatcher_id: str):
        room = self._get_room(dispatcher_id)
        queue_pub = self._public_queue(room)
        status = {
            "type": "peer_status",
            "dispatcher_id": dispatcher_id,
            "caller_connected": len(room["callers"]) > 0,
            "dispatcher_connected": len(room["dispatchers"]) > 0,
            "room_state": room["state"],
            "caller_device": room.get("caller_device", "Мобильный телефон"),
            "active_caller_id": room.get("active_caller_id"),
            "queue": queue_pub,
        }
        await self._send_many(self._caller_sockets(room), status)
        await self._send_many(room["dispatchers"], status)

    async def _promote_next_in_queue(self, dispatcher_id: str):
        room = self._get_room(dispatcher_id)
        if not room["queue"]:
            room["state"] = "idle"
            room["active_caller_id"] = None
            room["active_dispatcher_ws"] = None
            room["caller_device"] = "Мобильный телефон"
            return

        nxt = room["queue"][0]
        nxt["status"] = "ringing"
        room["state"] = "ringing"
        room["active_caller_id"] = nxt["caller_id"]
        room["active_dispatcher_ws"] = None
        room["caller_device"] = nxt["label"]

        # Уведомляем диспетчеров о следующем звонке в очереди
        await self._send_many(room["dispatchers"], {
            "type": "call_ring",
            "from": "caller",
            "caller_id": nxt["caller_id"],
            "caller_device": nxt["label"],
        })
        # Уведомляем очередного заявителя, что он теперь первый на линии
        c_info = room["callers"].get(nxt["caller_id"])
        if c_info:
            await self._send(c_info["ws"], {
                "type": "call_ringing_now",
                "caller_id": nxt["caller_id"],
                "label": nxt["label"],
            })

    async def connect(
        self,
        dispatcher_id: str,
        role: str,
        ws: WebSocket,
        caller_id: str = "",
        client_ip: str = "",
        user_agent: str = "",
    ):
        await ws.accept()
        room = self._get_room(dispatcher_id)
        if role == "dispatcher":
            room["dispatchers"].add(ws)
            logger.info(f"CallHub connected: room={dispatcher_id}, role=dispatcher, count={len(room['dispatchers'])}")
            await self.broadcast_status(dispatcher_id)
            if room["state"] == "ringing" and room.get("active_caller_id"):
                await self._send(ws, {
                    "type": "call_ring",
                    "from": "caller",
                    "caller_id": room["active_caller_id"],
                    "caller_device": room.get("caller_device", "Мобильный телефон"),
                })
        else:
            cid = caller_id or f"c-{id(ws) & 0xFFFFF:x}"
            label = format_caller_label(user_agent, client_ip)
            room["callers"][cid] = {
                "ws": ws,
                "ip": client_ip,
                "ua": user_agent,
                "label": label,
            }
            logger.info(f"CallHub connected: room={dispatcher_id}, role=caller, cid={cid}, label={label}")
            await self.broadcast_status(dispatcher_id)

    async def disconnect(self, dispatcher_id: str, role: str, ws: WebSocket, caller_id: str = ""):
        room = self.rooms.get(dispatcher_id)
        if not room:
            return

        if role == "dispatcher":
            if ws not in room["dispatchers"]:
                return
            room["dispatchers"].discard(ws)
            if ws is room.get("active_dispatcher_ws"):
                room["active_dispatcher_ws"] = None
            if room["state"] == "active" and len(room["dispatchers"]) == 0:
                room["state"] = "idle"
                room["active_caller_id"] = None
                room["queue"].clear()
                await self._send_many(self._caller_sockets(room), {"type": "call_hangup", "reason": "peer_disconnected"})
            await self.broadcast_status(dispatcher_id)
            return

        # Caller disconnect
        dead_cid = caller_id
        if not dead_cid or (dead_cid in room["callers"] and room["callers"][dead_cid].get("ws") is not ws):
            for cid, info in list(room["callers"].items()):
                if info.get("ws") is ws:
                    dead_cid = cid
                    break
        if dead_cid and dead_cid in room["callers"] and room["callers"][dead_cid].get("ws") is ws:
            del room["callers"][dead_cid]

        was_in_queue = any(q["caller_id"] == dead_cid for q in room["queue"])
        room["queue"] = [q for q in room["queue"] if q["caller_id"] != dead_cid]

        if dead_cid and dead_cid == room.get("active_caller_id"):
            await self._send_many(room["dispatchers"], {
                "type": "call_hangup",
                "caller_id": dead_cid,
                "reason": "peer_disconnected",
            })
            await self._promote_next_in_queue(dispatcher_id)
        elif was_in_queue:
            # Обновляем позиции оставшимся в очереди
            for idx, item in enumerate(room["queue"]):
                if item["status"] == "queued":
                    c_info = room["callers"].get(item["caller_id"])
                    if c_info:
                        await self._send(c_info["ws"], {"type": "call_queued", "caller_id": item["caller_id"], "position": idx + 1})

        await self.broadcast_status(dispatcher_id)

    async def sync_caller_state(self, dispatcher_id: str, live_state: Dict[str, Any]):
        room = self.rooms.get(dispatcher_id)
        if not room or not room["callers"]:
            return
        active_cid = room.get("active_caller_id")
        if active_cid:
            c_info = room["callers"].get(active_cid)
            if c_info:
                await self._send(c_info["ws"], live_state)

    async def _enqueue_ring(
        self,
        dispatcher_id: str,
        caller_id: str,
        explicit_device: str = "",
        client_ip: str = "",
        user_agent: str = "",
    ) -> Dict[str, Any]:
        room = self._get_room(dispatcher_id)
        c_info = room["callers"].get(caller_id, {})
        label = format_caller_label(
            user_agent or c_info.get("ua", ""),
            client_ip or c_info.get("ip", ""),
            explicit_device,
        )
        if c_info:
            c_info["label"] = label

        existing = next((q for q in room["queue"] if q["caller_id"] == caller_id), None)
        if not existing:
            is_busy = room["state"] in ("ringing", "active") and room.get("active_caller_id") not in (None, caller_id)
            item = {
                "caller_id": caller_id,
                "label": label,
                "ip": client_ip or c_info.get("ip", ""),
                "status": "queued" if is_busy else "ringing",
                "queued_at": datetime.now().strftime("%H:%M:%S"),
            }
            room["queue"].append(item)

            if is_busy:
                pos = len(room["queue"])
                if c_info.get("ws"):
                    await self._send(c_info["ws"], {
                        "type": "call_queued",
                        "caller_id": caller_id,
                        "position": pos,
                        "label": label,
                    })
            else:
                room["state"] = "ringing"
                room["active_caller_id"] = caller_id
                room["caller_device"] = label
                await self._send_many(room["dispatchers"], {
                    "type": "call_ring",
                    "from": "caller",
                    "caller_id": caller_id,
                    "caller_device": label,
                })
        elif room.get("active_caller_id") == caller_id and room["state"] == "ringing":
            await self._send_many(room["dispatchers"], {
                "type": "call_ring",
                "from": "caller",
                "caller_id": caller_id,
                "caller_device": existing["label"],
            })

        await self.broadcast_status(dispatcher_id)
        return {
            "status": "ok",
            "dispatcher_connected": len(room["dispatchers"]) > 0,
            "room_state": room["state"],
            "caller_id": caller_id,
            "queue": self._public_queue(room),
        }

    async def trigger_ring(
        self,
        dispatcher_id: str,
        caller_device: str = "Мобильный телефон",
        caller_id: str = "",
        client_ip: str = "",
        user_agent: str = "",
    ) -> Dict[str, Any]:
        cid = caller_id or next(iter(self._get_room(dispatcher_id)["callers"].keys()), "http-caller")
        return await self._enqueue_ring(dispatcher_id, cid, caller_device, client_ip, user_agent)

    async def relay(
        self,
        dispatcher_id: str,
        sender_role: str,
        data: Dict[str, Any],
        on_transcript: Callable[[str, str, str, float, float], Awaitable[None]],
        sender_ws: Optional[WebSocket] = None,
        sender_caller_id: str = "",
        on_switch_call: Optional[Callable[[str], Awaitable[Any]]] = None,
    ):
        room = self._get_room(dispatcher_id)
        msg_type = data.get("type")

        if msg_type == "ping":
            if sender_ws:
                await self._send(sender_ws, {"type": "pong"})
            return

        if msg_type in ("caller_interim", "dispatcher_interim"):
            if sender_role == "caller" and room.get("active_caller_id") and sender_caller_id and sender_caller_id != room["active_caller_id"]:
                return
            text = (data.get("text") or "").strip()
            interim_payload = {
                "type": "live_interim",
                "speaker": sender_role,
                "text": text,
                "stream_id": str(data.get("stream_id") or ""),
            }
            if sender_role == "caller":
                await self._send_many(room["dispatchers"], interim_payload)
            else:
                active_cid = room.get("active_caller_id")
                c_info = room["callers"].get(active_cid) if active_cid else None
                if c_info:
                    await self._send(c_info["ws"], interim_payload)
            return

        if msg_type in ("caller_transcript", "dispatcher_transcript"):
            if sender_role == "caller" and room.get("active_caller_id") and sender_caller_id and sender_caller_id != room["active_caller_id"]:
                return
            text = (data.get("text") or "").strip()
            if text:
                await on_transcript(
                    dispatcher_id,
                    sender_role,
                    text,
                    float(data.get("wpm", 125.0)),
                    float(data.get("jitter", 1.1)),
                    str(data.get("stream_id") or "") or None,
                    bool(data.get("is_final", True)),
                )
            return

        if msg_type == "call_ring":
            cid = data.get("caller_id") or sender_caller_id or f"c-{id(sender_ws) & 0xFFFFF:x}"
            await self._enqueue_ring(
                dispatcher_id,
                cid,
                explicit_device=data.get("caller_device", ""),
            )
            return

        if msg_type == "call_accept":
            target_cid = data.get("caller_id") or room.get("active_caller_id")
            if not target_cid and room["queue"]:
                target_cid = room["queue"][0]["caller_id"]
            if not target_cid:
                return

            prev_cid = room.get("active_caller_id")
            prev_accepted = room.get("last_accepted_caller_id")
            switching_call = bool(
                (prev_cid and prev_cid != target_cid)
                or (prev_accepted and prev_accepted != target_cid)
            )
            if prev_cid and prev_cid != target_cid and room["state"] == "active":
                prev_info = room["callers"].get(prev_cid)
                if prev_info:
                    await self._send(prev_info["ws"], {"type": "call_hangup", "caller_id": prev_cid, "from": "dispatcher"})
                room["queue"] = [q for q in room["queue"] if q["caller_id"] != prev_cid]

            for q in room["queue"]:
                if q["caller_id"] == target_cid:
                    q["status"] = "active"
                elif q["status"] == "ringing":
                    q["status"] = "queued"
                    c_other = room["callers"].get(q["caller_id"])
                    if c_other:
                        await self._send(c_other["ws"], {"type": "call_queued", "caller_id": q["caller_id"], "position": room["queue"].index(q) + 1})

            # Помещаем активного звонящего на 1-е место в queue
            room["queue"].sort(key=lambda x: 0 if x["caller_id"] == target_cid else 1)
            target_item = next((q for q in room["queue"] if q["caller_id"] == target_cid), None)
            room["state"] = "active"
            room["active_caller_id"] = target_cid
            room["last_accepted_caller_id"] = target_cid
            room["active_dispatcher_ws"] = sender_ws
            if target_item:
                room["caller_device"] = target_item["label"]

            if switching_call and on_switch_call:
                await on_switch_call(dispatcher_id)

            c_info = room["callers"].get(target_cid)
            if c_info:
                await self._send(c_info["ws"], {"type": "call_accept", "from": "dispatcher", "caller_id": target_cid})
            await self.broadcast_status(dispatcher_id)
            return

        if msg_type in ("call_reject", "call_hangup"):
            if sender_role == "dispatcher":
                target_cid = data.get("caller_id") or room.get("active_caller_id")
                if not target_cid:
                    room["state"] = "idle"
                    await self.broadcast_status(dispatcher_id)
                    return

                c_info = room["callers"].get(target_cid)
                if c_info:
                    await self._send(c_info["ws"], {"type": msg_type, "from": "dispatcher", "caller_id": target_cid})
                room["queue"] = [q for q in room["queue"] if q["caller_id"] != target_cid]

                if target_cid == room.get("active_caller_id"):
                    await self._promote_next_in_queue(dispatcher_id)
                else:
                    # Обновляем позиции оставшимся в очереди
                    for idx, item in enumerate(room["queue"]):
                        if item["status"] == "queued":
                            c_wait = room["callers"].get(item["caller_id"])
                            if c_wait:
                                await self._send(c_wait["ws"], {"type": "call_queued", "caller_id": item["caller_id"], "position": idx + 1})
                await self.broadcast_status(dispatcher_id)
                return
            else:
                cid = data.get("caller_id") or sender_caller_id
                was_active = cid == room.get("active_caller_id")
                room["queue"] = [q for q in room["queue"] if q["caller_id"] != cid]
                if was_active:
                    await self._send_many(room["dispatchers"], {"type": msg_type, "from": "caller", "caller_id": cid})
                    await self._promote_next_in_queue(dispatcher_id)
                else:
                    for idx, item in enumerate(room["queue"]):
                        if item["status"] == "queued":
                            c_wait = room["callers"].get(item["caller_id"])
                            if c_wait:
                                await self._send(c_wait["ws"], {"type": "call_queued", "caller_id": item["caller_id"], "position": idx + 1})
                await self.broadcast_status(dispatcher_id)
                return

        # WebRTC signaling (rtc_offer, rtc_answer, rtc_ice)
        payload = {**data, "from": sender_role}
        if sender_role == "caller":
            if room.get("active_caller_id") and sender_caller_id and sender_caller_id != room["active_caller_id"]:
                return
            target_ws = room.get("active_dispatcher_ws")
            if target_ws and target_ws in room["dispatchers"]:
                await self._send(target_ws, payload)
            else:
                await self._send_many(room["dispatchers"], payload)
        else:
            target_cid = data.get("caller_id") or room.get("active_caller_id")
            c_info = room["callers"].get(target_cid) if target_cid else None
            if c_info:
                await self._send(c_info["ws"], payload)
            else:
                await self._send_many(self._caller_sockets(room), payload)


call_hub = CallHub()
