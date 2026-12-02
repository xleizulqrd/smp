"""
Main FastAPI Application for Intelligent SMP Dispatching System:
AI-Triage of Emergency Calls, Form 110/у Archive, Brigade Fleet & Emotional Shield.
"""

import os
import json
import logging
from typing import Optional
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException, UploadFile, File, Form, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from app.schemas import (
    ClientWSMessage, ClientWSAction, ServerWSMessage, ServerWSEventType,
    SpeakerRole
)
from app.scenarios import SCENARIOS
from app.ws_manager import manager
from app.call_hub import call_hub
from app.llm_engine import LLMConfig, LLMOrchestrator
from app.net_tls import get_lan_ips

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("smp_main")

app = FastAPI(
    title="АИС СМП-103 · Интеллектуальный контур диспетчерской",
    description="WebSocket & REST API: клинический триаж по полному классификатору МКБ-10, Эмоциональный щит, Управление бригадами",
    version="3.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

static_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


# ==========================================
# REST API: UI, СЦЕНАРИИ, БРИГАДЫ, ЖУРНАЛ 110/у
# ==========================================

@app.get("/")
def root():
    index_file = os.path.join(static_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    return {"system": "АИС СМП-103", "status": "online", "docs_url": "/docs"}


@app.get("/ui")
def ui_page():
    index_file = os.path.join(static_dir, "index.html")
    if os.path.exists(index_file):
        return FileResponse(index_file)
    raise HTTPException(status_code=404, detail="UI index.html not found")


@app.get("/caller")
def caller_mobile_page():
    """Мобильный интерфейс заявителя (для звонка с телефона на ноутбук)"""
    caller_file = os.path.join(static_dir, "caller.html")
    if os.path.exists(caller_file):
        return FileResponse(caller_file)
    raise HTTPException(status_code=404, detail="Caller UI caller.html not found")


@app.get("/api/network/info")
def get_network_info(dispatcher_id: str = "disp-01"):
    """Возвращает LAN IP ноутбука, публичный URL (если задан PUBLIC_URL) и ICE/TURN конфиг"""
    ips = get_lan_ips()
    primary = ips[0] if ips else "127.0.0.1"
    public_url = (os.getenv("PUBLIC_URL") or "").strip().rstrip("/")
    ice_servers = [
        {"urls": "stun:stun.l.google.com:19302"},
        {"urls": "stun:stun1.l.google.com:19302"},
    ]
    turn_url = (os.getenv("TURN_URL") or "").strip()
    if turn_url:
        ice_servers.append({
            "urls": turn_url,
            "username": (os.getenv("TURN_USER") or "smp").strip(),
            "credential": (os.getenv("TURN_PASS") or "smp_turn_pass").strip(),
        })
    return {
        "lan_ips": ips,
        "primary_ip": primary,
        "http_port": 8000,
        "https_port": 8443,
        "public_url": public_url,
        "public_caller_url": f"{public_url}/caller?post={dispatcher_id}" if public_url else "",
        "caller_url_https": f"https://{primary}:8443/caller?post={dispatcher_id}",
        "caller_url_http": f"http://{primary}:8000/caller?post={dispatcher_id}",
        "ice_servers": ice_servers,
    }


@app.get("/api/scenarios")
def list_scenarios():
    """Возвращает каталог клинических сценариев для демонстрации"""
    return [
        {
            "id": s["id"],
            "title": s["title"],
            "badge": s["badge"],
            "expected_urgency": s["expected_urgency"],
            "description": s["description"],
            "steps_count": len(s["dialogue_steps"])
        }
        for s in SCENARIOS.values()
    ]


@app.post("/api/scenarios/{scenario_id}/start")
async def start_scenario_rest(scenario_id: str, dispatcher_id: str = "disp-01"):
    if scenario_id not in SCENARIOS:
        raise HTTPException(status_code=404, detail="Сценарий не найден")
    await manager.start_scenario(dispatcher_id, scenario_id)
    return {"status": "started", "scenario_id": scenario_id, "dispatcher_id": dispatcher_id}


@app.post("/api/scenarios/stop")
async def stop_scenario_rest(dispatcher_id: str = "disp-01"):
    await manager.stop_scenario(dispatcher_id)
    return {"status": "stopped", "dispatcher_id": dispatcher_id}


@app.get("/api/dispatchers")
def get_all_dispatchers():
    overview = manager.get_shift_overview()
    return {
        "overview": overview.model_dump(),
        "dispatchers": [d.model_dump() for d in manager.dispatchers_db.values()]
    }


class CreateDispatcherRequest(BaseModel):
    name: str
    post: str = "Фельдшер по приему вызовов СМП"
    department: str = "Подстанция №1 Центральная"


@app.post("/api/dispatchers")
async def create_dispatcher_rest(body: CreateDispatcherRequest):
    """Добавить нового диспетчера в активную смену"""
    res = await manager.add_dispatcher(body.name, body.post, body.department)
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail=res.get("message", "Ошибка добавления"))
    return res


@app.delete("/api/dispatchers/{dispatcher_id}")
async def delete_dispatcher_rest(dispatcher_id: str):
    """Удалить диспетчера с текущей смены"""
    res = await manager.remove_dispatcher(dispatcher_id)
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail=res.get("message", "Ошибка удаления"))
    return res


class LLMModeRequest(BaseModel):
    mode: str = "gemini"  # "gemini" | "local"


@app.get("/api/settings/llm")
def get_llm_settings():
    return {
        "mode": LLMConfig.mode,
        "resolved_provider": LLMConfig.resolved_provider(),
        "label": LLMConfig.label(),
        "has_api_key": bool(LLMConfig.api_key),
        "fixed_model": LLMConfig.model,
        "last_error": LLMConfig.last_error,
    }


@app.post("/api/settings/llm/mode")
def toggle_llm_mode(body: LLMModeRequest):
    """Переключение только между ИИ API (gemini-3.8-flash) и локальным ИИ (модель и ключ зафиксированы в коде)"""
    req_mode = body.mode.lower()
    LLMConfig.mode = "gemini" if req_mode == "gemini" else "local"
    LLMConfig.last_error = ""
    return get_llm_settings()


@app.post("/api/settings/llm/test")
async def test_llm_connection():
    """Тестовый запрос к текущему ИИ-движку"""
    return await LLMOrchestrator.test_external_llm()


class ShiftConfigRequest(BaseModel):
    shift_code: Optional[str] = None
    supervisor_name: Optional[str] = None


@app.post("/api/shift/config")
async def update_shift_config_rest(body: ShiftConfigRequest):
    """Обновить код смены и ФИО супервайзера смены"""
    return await manager.update_shift_config(body.shift_code, body.supervisor_name)


class CreateBrigadeRequest(BaseModel):
    callsign: str
    profile: str = "Линейная фельдшерская"
    station: str = "Подстанция №1 Центральная"
    crew_lead: str = "Врач СМП"
    eta_minutes: int = 10
    distance_km: float = 3.5


@app.get("/api/brigades")
def list_brigades():
    """Список оперативных бригад СМП на подстанциях"""
    return {"brigades": [b.model_dump() for b in manager.brigades_db.values()]}


@app.post("/api/brigades")
async def create_brigade_rest(body: CreateBrigadeRequest):
    """Добавить оперативную бригаду СМП"""
    res = await manager.add_brigade(
        callsign=body.callsign,
        profile=body.profile,
        station=body.station,
        crew_lead=body.crew_lead,
        eta_minutes=body.eta_minutes,
        distance_km=body.distance_km,
    )
    if res.get("status") == "error":
        raise HTTPException(status_code=400, detail=res.get("message", "Ошибка добавления бригады"))
    return res


@app.delete("/api/brigades/{brigade_id}")
async def delete_brigade_rest(brigade_id: str):
    """Удалить бригаду СМП"""
    res = await manager.remove_brigade(brigade_id)
    if res.get("status") == "error":
        raise HTTPException(status_code=404, detail=res.get("message", "Бригада не найдена"))
    return res


@app.post("/api/brigades/{brigade_id}/return")
async def return_brigade_rest(brigade_id: str):
    """Вернуть бригаду в статус свободной"""
    return await manager.return_brigade(brigade_id)


@app.get("/api/calls/archive")
def list_call_archive(dispatcher_id: Optional[str] = None):
    """Журнал вызовов смены + текущий активный вызов в реальном времени"""
    live_row = manager.build_live_archive_row(dispatcher_id)
    return {
        "calls": [c.model_dump() for c in manager.call_archive],
        "active_call": live_row.model_dump() if live_row else None
    }


@app.delete("/api/calls/archive")
async def clear_call_archive_rest():
    """Очистка журнала вызовов"""
    return await manager.clear_call_archive()


class CallActionRequest(BaseModel):
    dispatcher_id: str = "disp-01"
    duration_sec: int = 0


@app.post("/api/calls/finish")
async def finish_call_rest(body: CallActionRequest):
    """Завершить текущий вызов и сохранить его в журнал (Форма 110/у)"""
    return await manager.finish_call(body.dispatcher_id, duration_sec=body.duration_sec)


@app.post("/api/calls/new")
async def new_call_rest(body: CallActionRequest):
    """Начать новый вызов (автоматически сохранив предыдущий активный вызов в журнал)"""
    return await manager.new_call(body.dispatcher_id, duration_sec=body.duration_sec)


class ChecklistToggleRequest(BaseModel):
    dispatcher_id: str = "disp-01"
    id: str
    checked: Optional[bool] = None


@app.post("/api/calls/checklist")
async def toggle_checklist_rest(body: ChecklistToggleRequest):
    return await manager.toggle_checklist_item(body.dispatcher_id, body.id, body.checked)


class UpdateCallCardRequest(BaseModel):
    dispatcher_id: str = "disp-01"
    address: Optional[str] = None
    entrance: Optional[str] = None
    floor: Optional[str] = None
    apartment: Optional[str] = None
    intercom_code: Optional[str] = None
    patient_name: Optional[str] = None
    patient_age: Optional[str] = None
    patient_gender: Optional[str] = None
    caller_phone: Optional[str] = None
    chief_complaint: Optional[str] = None


@app.patch("/api/calls/card")
async def update_call_card_rest(body: UpdateCallCardRequest):
    """Ручное редактирование реквизитов активной карты вызова 110/у"""
    updates = body.model_dump(exclude={"dispatcher_id"}, exclude_unset=True)
    return await manager.update_active_card(body.dispatcher_id, updates)


class DispatchBrigadeRequest(BaseModel):
    dispatcher_id: str = "disp-01"
    brigade_id: Optional[str] = None
    duration_sec: int = 0


@app.post("/api/calls/dispatch")
async def dispatch_brigade_rest(body: DispatchBrigadeRequest):
    """Назначить бригаду СМП на активный вызов и зафиксировать в журнале"""
    return await manager.dispatch_brigade(
        dispatcher_id=body.dispatcher_id,
        brigade_id=body.brigade_id,
        duration_sec=body.duration_sec
    )


class EscalateRequest(BaseModel):
    dispatcher_id: str = "disp-01"
    duration_sec: int = 0


@app.post("/api/calls/escalate")
async def escalate_call_rest(body: EscalateRequest):
    """Передать вызов старшему врачу смены (F4) и завершить на посту диспетчера"""
    return await manager.escalate_call(body.dispatcher_id, duration_sec=body.duration_sec)


@app.get("/api/calls/export/{dispatcher_id}")
def export_active_card(dispatcher_id: str):
    """Экспорт карты вызова Форма 110/у в текстовый документ"""
    card = manager.active_cards.get(dispatcher_id)
    if not card:
        raise HTTPException(status_code=404, detail="Активная карта вызова не найдена")

    vitals_lines = [
        f"АД: {card.vitals.bp or '—'}",
        f"ЧСС/Пульс: {card.vitals.pulse or '—'}",
        f"Температура: {card.vitals.temperature or '—'}",
        f"SpO2: {card.vitals.spo2 or '—'}",
        f"Сознание: {card.vitals.consciousness or '—'}"
    ]
    report = "\n".join([
        "==================================================",
        "КАРТА ВЫЗОВА СКОРОЙ МЕДИЦИНСКОЙ ПОМОЩИ (Ф. 110/у)",
        "==================================================",
        f"Номер вызова: {card.call_id}",
        f"Время фиксации: {card.start_time}",
        f"Категория срочности: {card.triage.title}",
        f"Протокол: {card.triage.protocol_code} | МКБ-10: {card.triage.icd10}",
        f"Индекс клинического риска: {card.triage.risk_score}/100",
        "--------------------------------------------------",
        f"Адрес: {card.address or '—'} (под. {card.entrance or '-'}, эт. {card.floor or '-'}, кв. {card.apartment or '-'}, дом. {card.intercom_code or '-'})",
        f"Пациент: {card.patient_gender or '—'}, {card.patient_age or '—'}",
        f"Телефон: {card.caller_phone}",
        f"Повод к вызову: {card.chief_complaint}",
        "--------------------------------------------------",
        "ВИТАЛЬНЫЕ ПОКАЗАТЕЛИ:",
        *[f"  * {v}" for v in vitals_lines],
        "--------------------------------------------------",
        f"Обоснование XAI: {card.triage.xai_reason}",
        f"Рекомендованная бригада: {card.triage.recommended_brigade}",
        f"Назначено: {card.dispatched_brigade or 'Ожидает назначения'} ({card.dispatched_at or '—'})",
        "=================================================="
    ])
    return PlainTextResponse(
        content=report,
        headers={"Content-Disposition": f'attachment; filename="form_110u_{card.call_id}.txt"'}
    )


class SupervisorRestAction(BaseModel):
    dispatcher_id: str
    action: str = "send_to_rest"


class LiveTurnRequest(BaseModel):
    dispatcher_id: str = "disp-01"
    speaker: SpeakerRole = SpeakerRole.CALLER
    text: str
    wpm: float = 125.0
    jitter: float = 1.1
    stream_id: Optional[str] = None
    is_final: bool = True


@app.post("/api/live/turn")
async def post_live_turn(body: LiveTurnRequest):
    await manager.append_live_turn(
        dispatcher_id=body.dispatcher_id,
        speaker=body.speaker,
        text=body.text,
        wpm=body.wpm,
        jitter=body.jitter,
        stream_id=body.stream_id,
        is_final=body.is_final,
    )
    return {"status": "ok"}


@app.post("/api/live/audio_turn")
async def post_live_audio_turn(
    audio: UploadFile = File(...),
    dispatcher_id: str = Form("disp-01"),
    speaker: str = Form("caller"),
    wpm: float = Form(130.0),
    jitter: float = Form(1.1),
    stream_id: str = Form(""),
    is_final: str = Form("true"),
    speech_sec: float = Form(0.0),
):
    """Прием голосового фрагмента (потоковое / резервное распознавание речи)"""
    raw = await audio.read()
    text = await LLMOrchestrator.transcribe_audio_bytes(raw, audio.content_type or "audio/webm")
    if not text:
        return {"status": "empty", "text": ""}
    role = SpeakerRole.DISPATCHER if speaker == "dispatcher" else SpeakerRole.CALLER
    final_flag = str(is_final).lower() not in ("false", "0", "no")
    eff_wpm = float(wpm)
    if speech_sec and speech_sec > 0.35:
        words_cnt = len(text.split())
        est_sec = max(0.45, float(speech_sec))
        if words_cnt <= 2:
            chars_cnt = len(text.replace(" ", ""))
            est_sec = min(est_sec, max(0.45, chars_cnt / 12.0))
        eff_wpm = float(min(220, max(85, round((words_cnt / est_sec) * 60))))
    await manager.append_live_turn(
        dispatcher_id=dispatcher_id,
        speaker=role,
        text=text,
        wpm=eff_wpm,
        jitter=jitter,
        stream_id=stream_id.strip() or None,
        is_final=final_flag,
    )
    return {"status": "ok", "text": text, "wpm": eff_wpm}


@app.post("/api/supervisor/action")
async def trigger_supervisor_action(body: SupervisorRestAction):
    return await manager.handle_supervisor_action(body.dispatcher_id, body.action)


# ==========================================
# WEBSOCKET КАНАЛЫ: ДИСПЕТЧЕР И СУПЕРВАЙЗЕР
# ==========================================

@app.websocket("/ws/dispatcher/{dispatcher_id}")
async def websocket_dispatcher_endpoint(websocket: WebSocket, dispatcher_id: str):
    await manager.connect_dispatcher(dispatcher_id, websocket)

    await websocket.send_text(ServerWSMessage(
        event=ServerWSEventType.CONNECTED,
        dispatcher_id=dispatcher_id,
        payload={"message": f"Контур диспетчера {dispatcher_id} подключен успешно"}
    ).model_dump_json())

    try:
        while True:
            data_text = await websocket.receive_text()
            try:
                raw_json = json.loads(data_text)
                msg = ClientWSMessage(**raw_json)

                if msg.action == ClientWSAction.START_SCENARIO:
                    await manager.start_scenario(dispatcher_id, msg.scenario_id or "scenario_1")
                elif msg.action == ClientWSAction.STOP_SCENARIO:
                    await manager.stop_scenario(dispatcher_id)
                elif msg.action == ClientWSAction.APPEND_TRANSCRIPT:
                    speaker_raw = msg.payload.get("speaker", "caller")
                    speaker_role = SpeakerRole.DISPATCHER if speaker_raw == "dispatcher" else SpeakerRole.CALLER
                    await manager.append_live_turn(
                        dispatcher_id=dispatcher_id,
                        speaker=speaker_role,
                        text=msg.payload.get("text", ""),
                        wpm=float(msg.payload.get("wpm", 125.0)),
                        jitter=float(msg.payload.get("jitter", 1.1)),
                        stream_id=msg.payload.get("stream_id"),
                        is_final=bool(msg.payload.get("is_final", True)),
                    )
                elif msg.action == ClientWSAction.DISPATCH_BRIGADE:
                    await manager.dispatch_brigade(
                        dispatcher_id=dispatcher_id,
                        brigade_id=msg.payload.get("brigade_id"),
                        duration_sec=int(msg.payload.get("duration_sec", 0))
                    )
                elif msg.action == ClientWSAction.ESCALATE_CALL:
                    await manager.escalate_call(dispatcher_id)
                elif msg.action == ClientWSAction.TOGGLE_CHECKLIST:
                    item_id = msg.payload.get("id")
                    if item_id:
                        await manager.toggle_checklist_item(
                            dispatcher_id,
                            item_id,
                            msg.payload.get("checked")
                        )

            except json.JSONDecodeError:
                logger.warning(f"Invalid JSON from dispatcher {dispatcher_id}")
            except Exception as e:
                logger.error(f"Error handling dispatcher message: {e}")

    except WebSocketDisconnect:
        manager.disconnect_dispatcher(dispatcher_id)


@app.websocket("/ws/supervisor/{supervisor_id}")
async def websocket_supervisor_endpoint(websocket: WebSocket, supervisor_id: str):
    await manager.connect_supervisor(websocket)
    try:
        while True:
            data_text = await websocket.receive_text()
            try:
                raw_json = json.loads(data_text)
                msg = ClientWSMessage(**raw_json)

                if msg.action == ClientWSAction.SUPERVISOR_COMMAND:
                    target_disp = msg.payload.get("target_dispatcher_id", "disp-01")
                    cmd = msg.payload.get("command", "send_to_rest")
                    await manager.handle_supervisor_action(target_disp, cmd)

            except Exception as e:
                logger.error(f"Error handling supervisor message: {e}")

    except WebSocketDisconnect:
        manager.disconnect_supervisor(websocket)


class CallRingRequest(BaseModel):
    dispatcher_id: str = "disp-01"
    caller_device: str = "Мобильный телефон"
    caller_id: str = ""


@app.post("/api/calls/ring")
async def trigger_phone_ring(body: CallRingRequest, request: Request):
    """Резервный HTTP-сигнал входящего звонка с телефона на пост диспетчера"""
    xff = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    client_ip = xff or request.headers.get("x-real-ip", "") or (request.client.host if request.client else "")
    ua = request.headers.get("user-agent", "")
    return await call_hub.trigger_ring(
        body.dispatcher_id,
        body.caller_device,
        caller_id=body.caller_id,
        client_ip=client_ip,
        user_agent=ua,
    )


@app.websocket("/ws/call/{dispatcher_id}")
async def websocket_call_signaling_endpoint(websocket: WebSocket, dispatcher_id: str, role: str = "caller", cid: str = ""):
    """Двусторонний канал WebRTC-сигналинга и live-транскрипции между телефоном (caller) и ноутбуком (dispatcher)"""
    clean_role = "dispatcher" if role == "dispatcher" else "caller"
    xff = websocket.headers.get("x-forwarded-for", "").split(",")[0].strip()
    client_ip = xff or websocket.headers.get("x-real-ip", "") or (websocket.client.host if websocket.client else "")
    ua = websocket.headers.get("user-agent", "")
    caller_cid = cid or (f"c-{id(websocket) & 0xFFFFF:x}" if clean_role == "caller" else "")

    await call_hub.connect(
        dispatcher_id,
        clean_role,
        websocket,
        caller_id=caller_cid,
        client_ip=client_ip,
        user_agent=ua,
    )
    if clean_role == "caller":
        await manager._sync_caller_phone_state(dispatcher_id)
    try:
        while True:
            raw_text = await websocket.receive_text()
            try:
                data = json.loads(raw_text)
                await call_hub.relay(
                    dispatcher_id,
                    clean_role,
                    data,
                    manager.handle_call_transcript,
                    sender_ws=websocket,
                    sender_caller_id=caller_cid,
                    on_switch_call=manager.switch_call,
                )
                if clean_role == "caller" and data.get("type") == "call_hangup":
                    room = call_hub.rooms.get(dispatcher_id, {})
                    if not room.get("dispatchers"):
                        await manager.finish_call(dispatcher_id, outcome="Завершён заявителем")
            except json.JSONDecodeError:
                logger.warning(f"Invalid call signal JSON from {clean_role}")
            except Exception as e:
                logger.error(f"Error handling call signal ({clean_role}): {e}")
    except WebSocketDisconnect:
        await call_hub.disconnect(dispatcher_id, clean_role, websocket, caller_id=caller_cid)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
