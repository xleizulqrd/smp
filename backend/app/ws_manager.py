"""
WebSocket Connection Manager & Production Dispatch Hub.
Maintains live channels for dispatchers and supervisor control rooms,
active CallCards, ambulance brigade fleet, and Form 110/у call archive.
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import Dict, List, Set, Optional, Any
from fastapi import WebSocket

from app.schemas import (
    ServerWSMessage, ServerWSEventType,
    DispatcherState, StressMetric, StressZone, DispatcherStatus,
    DialogueTurn, SpeakerRole, ShiftOverview, CallCard,
    BrigadeUnit, ArchivedCall, UrgencyLevel, ChecklistItem, TriageFact
)
from app.scenarios import SCENARIOS
from app.llm_engine import LLMOrchestrator
from app.database import (
    load_archive, save_archived_call, clear_archive as db_clear_archive, compute_hourly_load,
    load_shift_dispatchers, save_shift_dispatcher, delete_shift_dispatcher,
    load_brigades, save_brigade, delete_brigade, get_meta, set_meta,
    load_stress_history, save_stress_sample
)
from app.call_hub import call_hub

logger = logging.getLogger("smp_ws")


class ConnectionManager:
    def __init__(self):
        self.dispatcher_sockets: Dict[str, WebSocket] = {}
        self.supervisor_sockets: Set[WebSocket] = set()
        self.simulation_tasks: Dict[str, asyncio.Task] = {}
        self.active_dialogues: Dict[str, List[DialogueTurn]] = {}
        self.active_cards: Dict[str, CallCard] = {}
        self.manual_checklist_overrides: Dict[str, Dict[str, bool]] = {}
        self.asked_questions: Dict[str, List[str]] = {}
        self.archived_call_ids: Set[str] = set()
        self.rest_started_at: Dict[str, datetime] = {}
        self._last_rest_decay_at: Dict[str, datetime] = {}
        self.stress_history: Dict[str, List[int]] = {}
        self.call_rooms: Dict[str, Dict[str, Optional[WebSocket]]] = {}
        self.heartbeat_task: Optional[asyncio.Task] = None

        self.shift_code: str = get_meta("shift_code", "СМЕНА-01") or "СМЕНА-01"
        self.supervisor_name: str = get_meta("supervisor_name", "Воропаев М.А.") or "Воропаев М.А."

        # Оперативные бригады СМП (SQLite smp_dispatch.db)
        loaded_brigades = load_brigades()
        if loaded_brigades or get_meta("brigades_initialized") == "1":
            self.brigades_db: Dict[str, BrigadeUnit] = {b.id: b for b in loaded_brigades}
        else:
            default_brigades = [
                BrigadeUnit(
                    id="brig-01", callsign="Бригада №14 (АиР)", profile="Реанимационно-анестезиологическая",
                    station="Подстанция №1 Центральная", status="available", eta_minutes=6, distance_km=2.1, crew_lead="Д-р Соколов И.В."
                ),
                BrigadeUnit(
                    id="brig-02", callsign="Бригада №03 (БИТ)", profile="Кардиологическая БИТ",
                    station="Подстанция №1 Центральная", status="available", eta_minutes=8, distance_km=3.4, crew_lead="Д-р Громова Н.П."
                ),
                BrigadeUnit(
                    id="brig-03", callsign="Бригада №05 (Невро)", profile="Неврологическая (ОНМК)",
                    station="Подстанция №2 Северная", status="available", eta_minutes=9, distance_km=4.0, crew_lead="Д-р Белов А.С."
                ),
                BrigadeUnit(
                    id="brig-04", callsign="Бригада №07 (Травма)", profile="Травматологическая",
                    station="Подстанция №3 Западная", status="available", eta_minutes=11, distance_km=5.2, crew_lead="Д-р Кравцов О.М."
                ),
                BrigadeUnit(
                    id="brig-05", callsign="Бригада №09 (Педиатр)", profile="Педиатрическая",
                    station="Подстанция №2 Северная", status="available", eta_minutes=12, distance_km=5.8, crew_lead="Д-р Литвинова Т.А."
                ),
                BrigadeUnit(
                    id="brig-06", callsign="Бригада №12 (Лин.)", profile="Линейная фельдшерская",
                    station="Подстанция №1 Центральная", status="available", eta_minutes=14, distance_km=6.1, crew_lead="Ф-р Захаров В.Р."
                ),
            ]
            self.brigades_db = {b.id: b for b in default_brigades}
            for b in default_brigades:
                save_brigade(b)
            set_meta("brigades_initialized", "1")

        # Журнал завершенных / переданных вызовов (SQLite smp_dispatch.db, Форма 110/у)
        self.call_archive: List[ArchivedCall] = load_archive()
        if not self.call_archive and get_meta("archive_initialized") != "1":
            seed_calls = [
                ArchivedCall(
                    call_id="CALL-8939",
                    timestamp="11:18:40",
                    urgency=UrgencyLevel.RED,
                    icd10="I21.0",
                    protocol_code="СМП-КАРДИО-01",
                    chief_complaint="Загрудинная боль, холодный пот, АД 90/60",
                    patient_summary="Мужчина, 58 лет",
                    address="ул. Маяковского, д. 21, кв. 14",
                    brigade_assigned="Бригада №03 (БИТ)",
                    outcome_status="ДЕМО · Направлена бригада БИТ (доезд 7 мин)",
                    duration_sec=114,
                    risk_score=91,
                    dispatcher_name="Смирнова Е.А.",
                    xai_reason="Выявлены признаки ОКС: давящая загрудинная боль с иррадиацией в левую руку, холодный пот, гипотензия 90/60.",
                    transcript=[
                        DialogueTurn(id="a1", speaker=SpeakerRole.DISPATCHER, text="Скорая помощь, пост четыре, назовите адрес и что случилось.", timestamp=2.0, wpm=124),
                        DialogueTurn(id="a2", speaker=SpeakerRole.CALLER, text="Улица Маяковского 21, кв 14! Отцу 58 лет, сильно жжет в груди, холодный пот, давление упало 90 на 60!", timestamp=8.5, wpm=168),
                        DialogueTurn(id="a3", speaker=SpeakerRole.DISPATCHER, text="Кардиореанимация выехала экстренно! Уложите полусидя, дайте разжевать полтаблетки аспирина.", timestamp=15.0, wpm=148),
                    ],
                    checklist=[
                        ChecklistItem(id="c1", text="Зафиксированы точный адрес, подъезд и этаж", checked=True, extracted_answer="ул. Маяковского, д. 21, кв. 14"),
                        ChecklistItem(id="c2", text="Уточнены возраст, пол и уровень сознания", checked=True, extracted_answer="58 лет · В сознании"),
                        ChecklistItem(id="c3", text="Озвучены инструкции первой помощи (аспирин, покой)", checked=True, extracted_answer="Передано заявителю"),
                    ],
                    facts=[
                        TriageFact(key="chest_pain", label="Боль в груди", value="Да", verified=True),
                        TriageFact(key="age", label="Возраст", value="58 лет", verified=True),
                        TriageFact(key="bp", label="Давление", value="90/60 мм рт.ст.", verified=True),
                    ]
                ),
                ArchivedCall(
                    call_id="CALL-8938",
                    timestamp="10:52:12",
                    urgency=UrgencyLevel.YELLOW,
                    icd10="I10",
                    protocol_code="СМП-ГИПЕРТ-14",
                    chief_complaint="АД 195/105 мм рт.ст., головокружение",
                    patient_summary="Женщина, 69 лет",
                    address="пр. Пролетарский, д. 10, кв. 62",
                    brigade_assigned="Бригада №12 (Лин.)",
                    outcome_status="ДЕМО · Направлена линейная бригада",
                    duration_sec=148,
                    risk_score=54,
                    dispatcher_name="Иванова О.С.",
                    xai_reason="Неосложненный гипертонический криз без признаков инсульта (FAST-тест отрицательный).",
                    transcript=[
                        DialogueTurn(id="b1", speaker=SpeakerRole.CALLER, text="Проспект Пролетарский 10, кв 62. Маме 69 лет, давление 195 на 105, кружится голова.", timestamp=4.0, wpm=132),
                        DialogueTurn(id="b2", speaker=SpeakerRole.DISPATCHER, text="Лицо симметрично, речь четкая? Линейная бригада назначена.", timestamp=11.0, wpm=126),
                    ],
                    checklist=[
                        ChecklistItem(id="c1", text="Зафиксированы адрес и возраст", checked=True, extracted_answer="пр. Пролетарский 10, 69 лет"),
                        ChecklistItem(id="c2", text="Проведен FAST-скрининг (ОНМК исключен)", checked=True, extracted_answer="Симметрия сохранена"),
                    ],
                    facts=[
                        TriageFact(key="bp", label="Давление", value="195/105 мм рт.ст.", verified=True),
                        TriageFact(key="age", label="Возраст", value="69 лет", verified=True),
                    ]
                ),
                ArchivedCall(
                    call_id="CALL-8937",
                    timestamp="10:31:05",
                    urgency=UrgencyLevel.GREEN,
                    icd10="J06.9",
                    protocol_code="СМП-МАРШРУТ-19",
                    chief_complaint="Температура 37.4°C, першение в горле",
                    patient_summary="Мужчина, 31 год",
                    address="ул. Гагарина, д. 4, кв. 9",
                    brigade_assigned="Неотложная поликлиника №2",
                    outcome_status="ДЕМО · Передано в поликлинику",
                    duration_sec=86,
                    risk_score=18,
                    dispatcher_name="Смирнова Е.А.",
                    xai_reason="Субфебрильная температура без одышки, сыпи и признаков экстренной патологии.",
                    transcript=[
                        DialogueTurn(id="g1", speaker=SpeakerRole.CALLER, text="Ул. Гагарина 4 кв 9, мне 31 год, температура 37.4, першит горло.", timestamp=3.0, wpm=118),
                        DialogueTurn(id="g2", speaker=SpeakerRole.DISPATCHER, text="Передаю вызов в неотложную помощь поликлиники №2, врач подойдет сегодня.", timestamp=9.0, wpm=120),
                    ],
                    checklist=[
                        ChecklistItem(id="c1", text="Исключены красные флаги (одышка, сыпь, судороги)", checked=True, extracted_answer="Отсутствуют"),
                    ],
                    facts=[
                        TriageFact(key="temp", label="Температура", value="37.4 °C", verified=True),
                        TriageFact(key="age", label="Возраст", value="31 год", verified=True),
                    ]
                ),
            ]
            for sc in seed_calls:
                save_archived_call(sc)
            self.call_archive = load_archive()
            set_meta("archive_initialized", "1")
        else:
            set_meta("archive_initialized", "1")

        # Реестр диспетчеров смены (SQLite + live-показатели)
        now = datetime.now()
        now_iso = now.isoformat()
        loaded_disps = load_shift_dispatchers()
        if loaded_disps or get_meta("dispatchers_initialized") == "1":
            self.dispatchers_db = {d.id: d for d in loaded_disps}
        else:
            disp01_calls = [c for c in self.call_archive if c.dispatcher_name.startswith("Смирнова")]
            disp01_crit = [c for c in disp01_calls if c.urgency == UrgencyLevel.RED]
            self.dispatchers_db = {
                "disp-01": DispatcherState(
                    id="disp-01",
                    name="Смирнова Елена",
                    post="Фельдшер по приему вызовов 1 категории",
                    department="ЕДДС Оперативный отдел",
                    shift_started_at=now_iso,
                    last_break_at=now_iso,
                    shift_hours=0.0,
                    minutes_without_break=0,
                    calls_completed=len(disp01_calls),
                    critical_calls_today=len(disp01_crit),
                    status=DispatcherStatus.AVAILABLE,
                    current_call_id=None,
                    stress=StressMetric(
                        score=20, zone=StressZone.GREEN, speech_rate_wpm=120,
                        pitch_jitter_pct=0.9, cognitive_load_index=0.20,
                        xai_explanation="Пост в режиме ожидания. Показатели в норме."
                    )
                ),
                "disp-02": DispatcherState(
                    id="disp-02",
                    name="Ковалев Артем",
                    post="Фельдшер по приему вызовов СМП",
                    department="Подстанция №1 Центральная",
                    shift_started_at=(now - timedelta(hours=3, minutes=20)).isoformat(),
                    last_break_at=(now - timedelta(minutes=85)).isoformat(),
                    shift_hours=3.33,
                    minutes_without_break=85,
                    calls_completed=sum(1 for c in self.call_archive if c.dispatcher_name.startswith("Ковалев")),
                    critical_calls_today=0,
                    status=DispatcherStatus.ACTIVE_CALL,
                    current_call_id=None,
                    stress=StressMetric(
                        score=64, zone=StressZone.YELLOW, speech_rate_wpm=148,
                        pitch_jitter_pct=2.4, cognitive_load_index=0.64, negative_markers_count=1,
                        xai_explanation="Умеренная нагрузка: ускорение темпа речи до 148 сл/мин.",
                        breathing_guidance_active=False
                    )
                ),
                "disp-03": DispatcherState(
                    id="disp-03",
                    name="Иванова Ольга",
                    post="Медицинская сестра по приему вызовов",
                    department="Подстанция №2 Северная",
                    shift_started_at=(now - timedelta(hours=2, minutes=10)).isoformat(),
                    last_break_at=(now - timedelta(minutes=55)).isoformat(),
                    shift_hours=2.17,
                    minutes_without_break=55,
                    calls_completed=sum(1 for c in self.call_archive if c.dispatcher_name.startswith("Иванова")),
                    critical_calls_today=0,
                    status=DispatcherStatus.ACTIVE_CALL,
                    current_call_id=None,
                    stress=StressMetric(
                        score=34, zone=StressZone.GREEN, speech_rate_wpm=126,
                        pitch_jitter_pct=1.1, cognitive_load_index=0.34,
                        xai_explanation="Стабильный ритм работы."
                    )
                ),
                "disp-04": DispatcherState(
                    id="disp-04",
                    name="Петров Дмитрий",
                    post="Фельдшер СМП",
                    department="Подстанция №1 Центральная",
                    shift_started_at=(now - timedelta(hours=3)).isoformat(),
                    last_break_at=now_iso,
                    shift_hours=3.0,
                    minutes_without_break=0,
                    calls_completed=0,
                    critical_calls_today=0,
                    status=DispatcherStatus.ON_REST,
                    current_call_id=None,
                    stress=StressMetric(
                        score=28, zone=StressZone.GREEN, speech_rate_wpm=114,
                        pitch_jitter_pct=0.9, cognitive_load_index=0.22,
                        xai_explanation="На технологическом отдыхе: постепенное восстановление, стресс 28%."
                    )
                )
            }
            for d in self.dispatchers_db.values():
                save_shift_dispatcher(d)
            set_meta("dispatchers_initialized", "1")
        for d in self.dispatchers_db.values():
            history = load_stress_history(d.id)
            if not history:
                save_stress_sample(d.id, d.stress.score, d.stress.zone.value)
                history = [d.stress.score]
            self.stress_history[d.id] = history[-2000:]
            if d.status == DispatcherStatus.ON_REST:
                self.rest_started_at[d.id] = datetime.now()
                self._last_rest_decay_at[d.id] = datetime.now()

    async def connect_dispatcher(self, dispatcher_id: str, websocket: WebSocket):
        await websocket.accept()
        self.dispatcher_sockets[dispatcher_id] = websocket
        if dispatcher_id not in self.dispatchers_db:
            now_iso = datetime.now().isoformat()
            new_disp = DispatcherState(
                id=dispatcher_id,
                name=f"Диспетчер {dispatcher_id}",
                shift_started_at=now_iso,
                last_break_at=now_iso,
                stress=StressMetric(score=20, zone=StressZone.GREEN, xai_explanation="Инициализация смены")
            )
            self.dispatchers_db[dispatcher_id] = new_disp
            save_shift_dispatcher(new_disp)
        disp = self.dispatchers_db[dispatcher_id]
        hist = self.stress_history.setdefault(dispatcher_id, load_stress_history(dispatcher_id) or [disp.stress.score])
        # Восстанавливаем активный вызов и историю стресса при обновлении страницы
        await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
            event=ServerWSEventType.FULL_CARD_SYNC,
            dispatcher_id=dispatcher_id,
            call_id=disp.current_call_id,
            payload={
                "restore": True,
                "transcript": [t.model_dump() for t in self.active_dialogues.get(dispatcher_id, [])],
                "call_card": self.active_cards[dispatcher_id].model_dump() if dispatcher_id in self.active_cards else None,
                "stress": disp.stress.model_dump(),
                "stress_history": list(hist),
            }
        ))
        self.ensure_heartbeat()
        logger.info(f"Dispatcher {dispatcher_id} connected")
        await self.broadcast_realtime_sync()

    def disconnect_dispatcher(self, dispatcher_id: str):
        self.dispatcher_sockets.pop(dispatcher_id, None)
        task = self.simulation_tasks.pop(dispatcher_id, None)
        if task:
            task.cancel()
        logger.info(f"Dispatcher {dispatcher_id} disconnected")

    async def connect_supervisor(self, websocket: WebSocket):
        await websocket.accept()
        self.supervisor_sockets.add(websocket)
        logger.info("Supervisor joined control room")
        await self.send_to_supervisor_socket(websocket, ServerWSMessage(
            event=ServerWSEventType.FULL_CARD_SYNC,
            dispatcher_id="system",
            payload={
                "dispatchers": [d.model_dump() for d in self.dispatchers_db.values()],
                "overview": self.get_shift_overview().model_dump()
            }
        ))

    def disconnect_supervisor(self, websocket: WebSocket):
        self.supervisor_sockets.discard(websocket)
        logger.info("Supervisor disconnected")

    @staticmethod
    def _zone_for_score(score: int) -> StressZone:
        if score >= 70:
            return StressZone.RED
        if score >= 42:
            return StressZone.YELLOW
        return StressZone.GREEN

    def refresh_dispatcher_timers(self):
        """Пересчитывает реальное время на линии, без перерыва и плавное восстановление на отдыхе"""
        now = datetime.now()
        for d in self.dispatchers_db.values():
            try:
                started = datetime.fromisoformat(d.shift_started_at)
                d.shift_hours = round((now - started).total_seconds() / 3600.0, 2)
            except Exception:
                pass
            if d.status == DispatcherStatus.ON_REST:
                d.minutes_without_break = 0
                rest_start = self.rest_started_at.setdefault(d.id, now)
                last_tick = self._last_rest_decay_at.setdefault(d.id, now)
                elapsed = (now - last_tick).total_seconds()
                if elapsed >= 4.0 and d.stress.score > 14:
                    step = max(1, min(5, int(elapsed // 3.0)))
                    new_score = max(14, d.stress.score - step)
                    d.stress.score = new_score
                    d.stress.zone = self._zone_for_score(new_score)
                    d.stress.speech_rate_wpm = round(max(110.0, d.stress.speech_rate_wpm - step * 1.5), 1)
                    d.stress.pitch_jitter_pct = round(max(0.8, d.stress.pitch_jitter_pct - step * 0.08), 2)
                    d.stress.cognitive_load_index = round(max(0.15, new_score / 100.0), 2)
                    d.stress.negative_markers_count = 0
                    d.stress.breathing_guidance_active = False
                    rest_mins = max(1, int((now - rest_start).total_seconds() // 60) + 1)
                    d.stress.xai_explanation = f"На технологическом отдыхе (~{rest_mins} мин): стресс плавно снижается ({new_score}%)."
                    self._last_rest_decay_at[d.id] = now
                    save_shift_dispatcher(d)
            else:
                try:
                    last_br = datetime.fromisoformat(d.last_break_at)
                    d.minutes_without_break = max(0, int((now - last_br).total_seconds() // 60))
                except Exception:
                    pass

    def get_shift_overview(self) -> ShiftOverview:
        self.refresh_dispatcher_timers()
        disps = list(self.dispatchers_db.values())
        avg_dur = round(sum(c.duration_sec for c in self.call_archive) / max(1, len(self.call_archive))) if self.call_archive else 0
        return ShiftOverview(
            shift_code=self.shift_code,
            supervisor_name=self.supervisor_name,
            active_dispatchers_count=sum(1 for d in disps if d.status != DispatcherStatus.ON_REST),
            dispatchers_in_red_zone=sum(1 for d in disps if d.stress.zone == StressZone.RED),
            dispatchers_in_yellow_zone=sum(1 for d in disps if d.stress.zone == StressZone.YELLOW),
            avg_call_duration_sec=avg_dur,
            total_calls_shift=len(self.call_archive),
            hourly_load=compute_hourly_load(self.call_archive)
        )

    def build_live_archive_row(self, dispatcher_id: Optional[str] = None) -> Optional[ArchivedCall]:
        """Формирует живую запись для журнала из текущего незавершённого вызова"""
        target_id = dispatcher_id
        if not target_id or target_id not in self.active_cards:
            # Берём первый активный вызов среди всех постов
            target_id = next(iter(self.active_cards.keys()), None)
        if not target_id:
            return None
        card = self.active_cards.get(target_id)
        turns = self.active_dialogues.get(target_id, [])
        if not card:
            return None
        disp = self.dispatchers_db.get(target_id)
        return ArchivedCall(
            call_id=card.call_id,
            timestamp=card.start_time,
            urgency=card.triage.level,
            icd10=card.triage.icd10,
            protocol_code=card.triage.protocol_code,
            chief_complaint=card.chief_complaint or card.triage.title,
            patient_summary=" · ".join(filter(None, [card.patient_name, card.patient_gender, card.patient_age])) or "Уточняется...",
            address=card.address or "Уточняется...",
            brigade_assigned=card.dispatched_brigade or card.triage.recommended_brigade,
            outcome_status=f"В ЭФИРЕ · {card.dispatched_brigade}" if card.dispatched_brigade else "В ЭФИРЕ · Идёт приём вызова",
            duration_sec=0,
            risk_score=card.triage.risk_score,
            dispatcher_name=disp.name.split(" (")[0] if disp else "Диспетчер СМП",
            xai_reason=card.triage.xai_reason,
            is_live=True,
            transcript=list(turns),
            checklist=list(card.checklist),
            facts=list(card.facts)
        )

    async def broadcast_realtime_sync(self):
        """Мгновенная синхронизация всех дашбордов, бригад и журнала по WebSocket"""
        overview = self.get_shift_overview()
        live_rows_map = {}
        for d_id in list(self.active_cards.keys()):
            row = self.build_live_archive_row(d_id)
            if row:
                live_rows_map[d_id] = row.model_dump()
        default_live = self.build_live_archive_row(None)
        payload = {
            "dispatchers": [d.model_dump() for d in self.dispatchers_db.values()],
            "overview": overview.model_dump(),
            "brigades": [b.model_dump() for b in self.brigades_db.values()],
            "archive": [c.model_dump() for c in self.call_archive],
            "active_archive_row": default_live.model_dump() if default_live else None,
            "active_archive_rows": live_rows_map,
        }
        for disp_id, ws in list(self.dispatcher_sockets.items()):
            try:
                await ws.send_text(ServerWSMessage(
                    event=ServerWSEventType.REALTIME_SYNC,
                    dispatcher_id=disp_id,
                    payload=payload
                ).model_dump_json())
            except Exception as e:
                logger.error(f"Realtime sync error to {disp_id}: {e}")
        await self.broadcast_to_supervisors(ServerWSMessage(
            event=ServerWSEventType.REALTIME_SYNC,
            dispatcher_id="system",
            payload=payload
        ))

    def ensure_heartbeat(self):
        if self.heartbeat_task is None or self.heartbeat_task.done():
            self.heartbeat_task = asyncio.create_task(self._heartbeat_loop())

    async def _heartbeat_loop(self):
        try:
            while True:
                await asyncio.sleep(5)
                if self.dispatcher_sockets or self.supervisor_sockets:
                    await self.broadcast_realtime_sync()
        except asyncio.CancelledError:
            pass

    async def send_to_dispatcher(self, dispatcher_id: str, message: ServerWSMessage):
        ws = self.dispatcher_sockets.get(dispatcher_id)
        if ws:
            try:
                await ws.send_text(message.model_dump_json())
            except Exception as e:
                logger.error(f"Error sending to dispatcher {dispatcher_id}: {e}")

    async def broadcast_to_supervisors(self, message: ServerWSMessage):
        payload_json = message.model_dump_json()
        for ws in list(self.supervisor_sockets):
            try:
                await ws.send_text(payload_json)
            except Exception as e:
                logger.error(f"Error broadcasting to supervisor: {e}")
                self.supervisor_sockets.discard(ws)

    async def send_to_supervisor_socket(self, ws: WebSocket, message: ServerWSMessage):
        try:
            await ws.send_text(message.model_dump_json())
        except Exception as e:
            logger.error(f"Error sending to supervisor: {e}")

    # ==========================================
    # СИМУЛЯЦИЯ СЦЕНАРИЕВ В РЕАЛЬНОМ ВРЕМЕНИ
    # ==========================================

    async def start_scenario(self, dispatcher_id: str, scenario_id: str):
        await self.new_call(dispatcher_id, duration_sec=0)
        scenario = SCENARIOS.get(scenario_id)
        if not scenario:
            return

        call_id = f"CALL-{datetime.now().strftime('%H%M%S')}-{scenario_id.split('_')[-1]}"
        self.active_dialogues[dispatcher_id] = []
        self.active_cards.pop(dispatcher_id, None)
        self.manual_checklist_overrides[dispatcher_id] = {}
        self.asked_questions[dispatcher_id] = []

        task = asyncio.create_task(
            self._run_scenario_loop(dispatcher_id, call_id, scenario)
        )
        self.simulation_tasks[dispatcher_id] = task

    async def stop_scenario(self, dispatcher_id: str):
        task = self.simulation_tasks.pop(dispatcher_id, None)
        if task:
            task.cancel()
        self.active_dialogues[dispatcher_id] = []
        self.active_cards.pop(dispatcher_id, None)
        self.manual_checklist_overrides[dispatcher_id] = {}
        self.asked_questions[dispatcher_id] = []

        if dispatcher_id in self.dispatchers_db:
            disp = self.dispatchers_db[dispatcher_id]
            if disp.status != DispatcherStatus.ON_REST:
                disp.status = DispatcherStatus.ALERT_TRIGGERED if disp.stress.score >= 70 else DispatcherStatus.AVAILABLE
            disp.current_call_id = None
            save_shift_dispatcher(disp)
            await self._broadcast_dispatcher_update(disp)
        await self.broadcast_realtime_sync()

    async def _run_scenario_loop(self, dispatcher_id: str, call_id: str, scenario: Dict[str, Any]):
        try:
            disp = self.dispatchers_db[dispatcher_id]
            disp.status = DispatcherStatus.ACTIVE_CALL
            disp.current_call_id = call_id
            await self._broadcast_dispatcher_update(disp)

            steps: List[Dict[str, Any]] = scenario["dialogue_steps"]

            for step in steps:
                await asyncio.sleep(step.get("delay_sec", 3.0))

                turn = DialogueTurn(
                    id=step["id"],
                    speaker=step["speaker"],
                    text=step["text"],
                    timestamp=round(asyncio.get_event_loop().time(), 1),
                    wpm=float(step.get("wpm", 125)),
                    pitch_hz=float(step.get("jitter", 1.2))
                )
                self.active_dialogues[dispatcher_id].append(turn)

                await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
                    event=ServerWSEventType.TRANSCRIPT_CHUNK,
                    dispatcher_id=dispatcher_id,
                    call_id=call_id,
                    payload={"turn": turn.model_dump()}
                ))

                prev_card = self.active_cards.get(dispatcher_id)
                analysis = await LLMOrchestrator.analyze_dialogue(
                    call_id=call_id,
                    dialogue=self.active_dialogues[dispatcher_id],
                    shift_context={
                        "critical_calls_today": disp.critical_calls_today,
                        "hours_without_break": disp.shift_hours
                    },
                    prev_checklist=prev_card.checklist if prev_card else None,
                    manual_overrides=self.manual_checklist_overrides.get(dispatcher_id),
                    asked_questions=self.asked_questions.get(dispatcher_id)
                )

                call_card: CallCard = analysis["call_card"]
                if prev_card:
                    call_card.dispatched_brigade = prev_card.dispatched_brigade
                    call_card.dispatched_at = prev_card.dispatched_at
                    call_card.escalated_to_senior = prev_card.escalated_to_senior
                self.active_cards[dispatcher_id] = call_card

                simulated_score = step.get("stress_score", 30)
                sim_zone = StressZone.RED if simulated_score >= 70 else (
                    StressZone.YELLOW if simulated_score >= 42 else StressZone.GREEN
                )

                stress = StressMetric(
                    score=simulated_score,
                    zone=sim_zone,
                    speech_rate_wpm=step.get("wpm", 125),
                    pitch_jitter_pct=step.get("jitter", 1.2),
                    cognitive_load_index=round(simulated_score / 100, 2),
                    xai_explanation=step.get("stress_note", "Анализ психоэмоционального фона."),
                    breathing_guidance_active=(sim_zone == StressZone.RED)
                )

                disp.stress = stress
                if sim_zone == StressZone.RED:
                    disp.status = DispatcherStatus.ALERT_TRIGGERED
                hist = self.stress_history.setdefault(dispatcher_id, [])
                hist.append(stress.score)
                if len(hist) > 2000:
                    del hist[:-2000]
                save_stress_sample(dispatcher_id, stress.score, stress.zone.value)
                save_shift_dispatcher(disp)

                await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
                    event=ServerWSEventType.FULL_CARD_SYNC,
                    dispatcher_id=dispatcher_id,
                    call_id=call_id,
                    payload={
                        "call_card": call_card.model_dump(),
                        "stress": stress.model_dump(),
                        "stress_history": list(hist),
                    }
                ))

                await self._broadcast_dispatcher_update(disp)
                await self.broadcast_realtime_sync()

                if sim_zone == StressZone.RED:
                    await self.broadcast_to_supervisors(ServerWSMessage(
                        event=ServerWSEventType.SUPERVISOR_ALERT,
                        dispatcher_id=dispatcher_id,
                        call_id=call_id,
                        payload={
                            "alert_type": "DISPATCHER_STRESS_CRITICAL",
                            "dispatcher_name": disp.name,
                            "stress_score": stress.score,
                            "reason": stress.xai_explanation,
                            "recommended_action": "Рекомендуется перевод на технологический перерыв 15 минут."
                        }
                    ))

        except asyncio.CancelledError:
            logger.info(f"Simulation for {dispatcher_id} was stopped")
        except Exception as e:
            logger.error(f"Error in simulation loop: {e}", exc_info=True)

    async def append_live_turn(
        self,
        dispatcher_id: str,
        speaker: SpeakerRole,
        text: str,
        wpm: float = 125.0,
        jitter: float = 1.1,
        stream_id: Optional[str] = None,
        is_final: bool = True,
    ):
        if not text or not text.strip():
            return

        if dispatcher_id not in self.active_dialogues:
            self.active_dialogues[dispatcher_id] = []

        disp = self.dispatchers_db.get(dispatcher_id)
        if disp:
            disp.status = DispatcherStatus.ACTIVE_CALL
            if not disp.current_call_id or not disp.current_call_id.startswith("103-"):
                disp.current_call_id = f"103-{datetime.now().strftime('%d%m-%H%M%S')}"
            call_id = disp.current_call_id
        else:
            call_id = "103-0001"

        clean_text = text.strip()
        dialogue_list = self.active_dialogues[dispatcher_id]
        existing_turn = next((t for t in dialogue_list if stream_id and t.id == stream_id), None)
        if existing_turn:
            existing_turn.text = clean_text
            existing_turn.wpm = wpm
            existing_turn.pitch_hz = jitter
            turn = existing_turn
        else:
            turn = DialogueTurn(
                id=stream_id or f"live_{len(dialogue_list) + 1}",
                speaker=speaker,
                text=clean_text,
                timestamp=round(asyncio.get_event_loop().time(), 1),
                wpm=wpm,
                pitch_hz=jitter
            )
            dialogue_list.append(turn)

        await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
            event=ServerWSEventType.TRANSCRIPT_CHUNK,
            dispatcher_id=dispatcher_id,
            call_id=call_id,
            payload={"turn": turn.model_dump(), "upsert": True, "is_final": is_final}
        ))

        if speaker == SpeakerRole.DISPATCHER and is_final:
            self.asked_questions.setdefault(dispatcher_id, []).append(clean_text)

        prev_card = self.active_cards.get(dispatcher_id)
        recent_caller_panic = any(
            (t.speaker == SpeakerRole.CALLER and ("!" in t.text or (t.wpm or 0) > 155 or "быстрее" in t.text.lower() or "умирает" in t.text.lower()))
            for t in self.active_dialogues[dispatcher_id][-3:]
        )
        analysis = await LLMOrchestrator.analyze_dialogue(
            call_id=call_id,
            dialogue=self.active_dialogues[dispatcher_id],
            shift_context={
                "critical_calls_today": disp.critical_calls_today if disp else 0,
                "hours_without_break": round((disp.minutes_without_break if disp else 0) / 60.0, 2),
                "urgency": prev_card.triage.level.value if prev_card else "GREEN",
                "caller_panic": recent_caller_panic,
            },
            prev_checklist=prev_card.checklist if prev_card else None,
            manual_overrides=self.manual_checklist_overrides.get(dispatcher_id),
            asked_questions=self.asked_questions.get(dispatcher_id),
            fast_only=not is_final,
        )

        call_card: CallCard = analysis["call_card"]
        if prev_card:
            call_card.dispatched_brigade = prev_card.dispatched_brigade
            call_card.dispatched_at = prev_card.dispatched_at
            call_card.escalated_to_senior = prev_card.escalated_to_senior
            # Сохраняем ручные правки паспортной/адресной части
            for attr in ("address", "entrance", "floor", "apartment", "intercom_code", "patient_name", "patient_age", "patient_gender", "caller_phone"):
                if getattr(prev_card, attr) and not getattr(call_card, attr):
                    setattr(call_card, attr, getattr(prev_card, attr))
        self.active_cards[dispatcher_id] = call_card

        stress = analysis["stress_metric"]

        hist = self.stress_history.setdefault(dispatcher_id, [])
        hist.append(stress.score)
        if len(hist) > 2000:
            del hist[:-2000]

        if disp:
            disp.stress = stress
            if stress.zone == StressZone.RED:
                disp.status = DispatcherStatus.ALERT_TRIGGERED
            save_stress_sample(dispatcher_id, stress.score, stress.zone.value)
            save_shift_dispatcher(disp)
        else:
            save_stress_sample(dispatcher_id, stress.score, stress.zone.value)

        await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
            event=ServerWSEventType.FULL_CARD_SYNC,
            dispatcher_id=dispatcher_id,
            call_id=call_id,
            payload={
                "call_card": call_card.model_dump(),
                "stress": stress.model_dump(),
                "stress_history": list(hist),
            }
        ))

        if disp:
            await self._broadcast_dispatcher_update(disp)
            if stress.zone == StressZone.RED:
                await self.broadcast_to_supervisors(ServerWSMessage(
                    event=ServerWSEventType.SUPERVISOR_ALERT,
                    dispatcher_id=dispatcher_id,
                    call_id=call_id,
                    payload={
                        "alert_type": "DISPATCHER_STRESS_CRITICAL",
                        "dispatcher_name": disp.name,
                        "stress_score": stress.score,
                        "reason": stress.xai_explanation,
                        "recommended_action": "Перевод на технологический перерыв 15 минут."
                    }
                ))
        await self.broadcast_realtime_sync()
        await self._sync_caller_phone_state(dispatcher_id)

    async def dispatch_brigade(self, dispatcher_id: str, brigade_id: Optional[str] = None, duration_sec: int = 0) -> Dict[str, Any]:
        """Назначение бригады на активный вызов и запись в журнал 110/у (SQLite)"""
        card = self.active_cards.get(dispatcher_id)
        disp = self.dispatchers_db.get(dispatcher_id)
        turns = self.active_dialogues.get(dispatcher_id, [])

        # Защита: нельзя назначить бригаду если вызов не начат
        if not card and not turns:
            return {"status": "error", "message": "Звонок не начат: нет активного вызова для назначения бригады"}

        if not card:
            call_id = (disp.current_call_id if disp and disp.current_call_id else None) or f"CALL-{datetime.now().strftime('%H%M%S')}"
            analysis = await LLMOrchestrator.analyze_dialogue(call_id=call_id, dialogue=turns)
            card = analysis["call_card"]
            self.active_cards[dispatcher_id] = card

        # Защита: нельзя отправить бригаду без указанного адреса
        addr = (card.address or "").strip()
        if not addr or addr in ("Адрес не указан", "Уточняется...", "Адрес уточняется"):
            return {"status": "error", "message": "Адрес вызова не указан. Уточните адрес перед отправкой бригады"}

        chosen_brigade: Optional[BrigadeUnit] = None
        if brigade_id and brigade_id in self.brigades_db:
            chosen_brigade = self.brigades_db[brigade_id]
            if chosen_brigade.status != "available":
                return {"status": "error", "message": f"Бригада {chosen_brigade.callsign} уже находится на вызове"}
        else:
            rec_text = card.triage.recommended_brigade.lower()
            avail = [b for b in self.brigades_db.values() if b.status == "available"] or list(self.brigades_db.values())
            for b in avail:
                if ("кардио" in rec_text and "бит" in b.callsign.lower()) or \
                   ("невро" in rec_text and "невро" in b.callsign.lower()) or \
                   ("травм" in rec_text and "травм" in b.callsign.lower()) or \
                   ("педиатр" in rec_text and "педиатр" in b.callsign.lower()) or \
                   ("реаним" in rec_text and "аир" in b.callsign.lower()):
                    chosen_brigade = b
                    break
            if not chosen_brigade and avail:
                chosen_brigade = avail[0]

        now_str = datetime.now().strftime("%H:%M:%S")
        is_green = card.triage.level == UrgencyLevel.GREEN
        brig_label = "Неотложная помощь поликлиники" if is_green and not brigade_id else (chosen_brigade.callsign if chosen_brigade else "Свободный ресурс СМП")

        # Prevent retry/double-click from writing the same call and workload count twice.
        if card.dispatched_brigade:
            return {
                "status": "already_dispatched",
                "brigade": card.dispatched_brigade,
                "eta_minutes": chosen_brigade.eta_minutes if chosen_brigade else 10,
                "dispatched_at": card.dispatched_at,
            }

        if chosen_brigade and not (is_green and not brigade_id):
            chosen_brigade.status = "dispatched"
            save_brigade(chosen_brigade)

        card.dispatched_brigade = brig_label
        card.dispatched_at = now_str
        archived = ArchivedCall(
            call_id=card.call_id,
            timestamp=now_str,
            urgency=card.triage.level,
            icd10=card.triage.icd10,
            protocol_code=card.triage.protocol_code,
            chief_complaint=card.chief_complaint or card.triage.title,
            patient_summary=" · ".join(filter(None, [card.patient_name, card.patient_gender, card.patient_age])) or "Не уточнено",
            address=card.address or "Адрес уточняется",
            brigade_assigned=brig_label,
            outcome_status="Передано в поликлинику" if (is_green and not brigade_id) else f"Выехала {brig_label} (ETA {chosen_brigade.eta_minutes if chosen_brigade else 10} мин)",
            duration_sec=duration_sec,
            risk_score=card.triage.risk_score,
            dispatcher_name=disp.name.split(" (")[0] if disp else "Диспетчер СМП",
            xai_reason=card.triage.xai_reason,
            transcript=list(self.active_dialogues.get(dispatcher_id, [])),
            checklist=list(card.checklist),
            facts=list(card.facts)
        )
        save_archived_call(archived)
        self.archived_call_ids.add(card.call_id)
        self.call_archive = load_archive()

        if disp:
            disp.calls_completed += 1
            if card.triage.level == UrgencyLevel.RED:
                disp.critical_calls_today += 1
            save_shift_dispatcher(disp)
            await self._broadcast_dispatcher_update(disp)

        await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
            event=ServerWSEventType.BRIGADE_DISPATCHED,
            dispatcher_id=dispatcher_id,
            call_id=card.call_id,
            payload={
                "brigade": brig_label,
                "eta_minutes": chosen_brigade.eta_minutes if chosen_brigade else 10,
                "dispatched_at": now_str,
                "call_card": card.model_dump()
            }
        ))
        await self.broadcast_realtime_sync()
        await self._sync_caller_phone_state(dispatcher_id)

        return {
            "status": "ok",
            "brigade": brig_label,
            "eta_minutes": chosen_brigade.eta_minutes if chosen_brigade else 10,
            "dispatched_at": now_str
        }

    async def toggle_checklist_item(self, dispatcher_id: str, item_id: str, checked: Optional[bool] = None) -> Dict[str, Any]:
        """Фиксирует ручную отметку пункта протокола на бэкенде чтобы галочки не слетали"""
        overrides = self.manual_checklist_overrides.setdefault(dispatcher_id, {})
        card = self.active_cards.get(dispatcher_id)
        new_val = checked
        if card:
            for c in card.checklist:
                if c.id == item_id:
                    new_val = (not c.checked) if checked is None else checked
                    c.checked = new_val
                    break
        if new_val is None:
            new_val = not overrides.get(item_id, False)
        overrides[item_id] = new_val
        await self.broadcast_realtime_sync()
        return {"status": "ok", "id": item_id, "checked": new_val}

    async def finish_call(self, dispatcher_id: str, duration_sec: int = 0, outcome: str = "Завершён оператором") -> Dict[str, Any]:
        """Завершает активный вызов, сохраняет его в журнал (SQLite) и очищает терминал"""
        card = self.active_cards.get(dispatcher_id)
        turns = self.active_dialogues.get(dispatcher_id, [])
        disp = self.dispatchers_db.get(dispatcher_id)
        saved_id = None

        if card or turns:
            if not card:
                call_id = (disp.current_call_id if disp and disp.current_call_id else None) or f"103-{datetime.now().strftime('%d%m-%H%M%S')}"
                analysis = await LLMOrchestrator.analyze_dialogue(call_id=call_id, dialogue=turns)
                card = analysis["call_card"]

            now_str = datetime.now().strftime("%H:%M:%S")
            already_counted = card.call_id in self.archived_call_ids
            archived = ArchivedCall(
                call_id=card.call_id,
                timestamp=card.start_time or now_str,
                urgency=card.triage.level,
                icd10=card.triage.icd10,
                protocol_code=card.triage.protocol_code,
                chief_complaint=card.chief_complaint or card.triage.title,
                patient_summary=" · ".join(filter(None, [card.patient_name, card.patient_gender, card.patient_age])) or "Не уточнено",
                address=card.address or "Не указан",
                brigade_assigned=card.dispatched_brigade or ("Неотложная помощь поликлиники" if card.triage.level == UrgencyLevel.GREEN else "Без выезда / Консультация"),
                outcome_status=f"Завершён · {card.dispatched_brigade}" if card.dispatched_brigade else outcome,
                duration_sec=duration_sec,
                risk_score=card.triage.risk_score,
                dispatcher_name=disp.name.split(" (")[0] if disp else "Диспетчер СМП",
                xai_reason=card.triage.xai_reason,
                is_live=False,
                transcript=list(turns),
                checklist=list(card.checklist),
                facts=list(card.facts)
            )
            save_archived_call(archived)
            self.archived_call_ids.add(card.call_id)
            self.call_archive = load_archive()
            saved_id = card.call_id

            if disp and not already_counted:
                disp.calls_completed += 1
                if card.triage.level == UrgencyLevel.RED:
                    disp.critical_calls_today += 1
                save_shift_dispatcher(disp)

        await self.stop_scenario(dispatcher_id)
        return {"status": "ok", "saved_call_id": saved_id}

    async def new_call(self, dispatcher_id: str, duration_sec: int = 0) -> Dict[str, Any]:
        """Перед началом нового вызова автоматически сохраняет предыдущий в журнал"""
        return await self.finish_call(dispatcher_id, duration_sec=duration_sec, outcome="Архивирован при новом вызове")

    async def switch_call(self, dispatcher_id: str) -> Dict[str, Any]:
        """Архивирует предыдущий вызов и синхронизирует пустой чат/карту при переключении в очереди"""
        res = await self.new_call(dispatcher_id, duration_sec=0)
        await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
            event=ServerWSEventType.FULL_CARD_SYNC,
            dispatcher_id=dispatcher_id,
            call_id="NEW",
            payload={
                "restore": True,
                "transcript": [],
                "call_card": None,
            }
        ))
        await self._sync_caller_phone_state(dispatcher_id)
        return res

    async def update_active_card(self, dispatcher_id: str, updates: Dict[str, Any]) -> Dict[str, Any]:
        """Позволяет диспетчеру вручную править/дополнять реквизиты карты 110/у"""
        card = self.active_cards.get(dispatcher_id)
        disp = self.dispatchers_db.get(dispatcher_id)
        if not card:
            call_id = (disp.current_call_id if disp and disp.current_call_id else None) or f"103-{datetime.now().strftime('%d%m-%H%M%S')}"
            analysis = await LLMOrchestrator.analyze_dialogue(call_id=call_id, dialogue=self.active_dialogues.get(dispatcher_id, []))
            card = analysis["call_card"]
            self.active_cards[dispatcher_id] = card

        editable_fields = {
            "address", "entrance", "floor", "apartment", "intercom_code",
            "patient_name", "patient_age", "patient_gender", "caller_phone", "chief_complaint"
        }
        for field in editable_fields:
            if field in updates:
                val = updates[field]
                setattr(card, field, str(val).strip() if val is not None and str(val).strip() else ("" if field == "chief_complaint" else None))

        await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
            event=ServerWSEventType.FULL_CARD_SYNC,
            dispatcher_id=dispatcher_id,
            call_id=card.call_id,
            payload={
                "call_card": card.model_dump(),
                "stress": disp.stress.model_dump() if disp else None,
                "stress_history": list(self.stress_history.get(dispatcher_id, [])),
            }
        ))
        await self.broadcast_realtime_sync()
        return {"status": "ok", "call_card": card.model_dump()}

    async def return_brigade(self, brigade_id: str) -> Dict[str, Any]:
        b = self.brigades_db.get(brigade_id)
        if not b:
            return {"status": "error"}
        b.status = "available"
        save_brigade(b)
        await self.broadcast_realtime_sync()
        return {"status": "ok", "brigade": b.model_dump()}

    async def add_brigade(
        self, callsign: str, profile: str, station: str, crew_lead: str, eta_minutes: int = 10, distance_km: float = 3.5
    ) -> Dict[str, Any]:
        clean_callsign = (callsign or "").strip()
        if not clean_callsign:
            return {"status": "error", "message": "Укажите позывной бригады"}
        bid = f"brig-{uuid.uuid4().hex[:6]}"
        unit = BrigadeUnit(
            id=bid,
            callsign=clean_callsign,
            profile=(profile or "Линейная фельдшерская").strip(),
            station=(station or "Подстанция №1 Центральная").strip(),
            status="available",
            eta_minutes=max(1, int(eta_minutes or 10)),
            distance_km=max(0.2, float(distance_km or 3.5)),
            crew_lead=(crew_lead or "Врач СМП").strip(),
        )
        self.brigades_db[bid] = unit
        save_brigade(unit)
        await self.broadcast_realtime_sync()
        return {"status": "ok", "brigade": unit.model_dump()}

    async def remove_brigade(self, brigade_id: str) -> Dict[str, Any]:
        if brigade_id not in self.brigades_db:
            return {"status": "error", "message": "Бригада не найдена"}
        self.brigades_db.pop(brigade_id, None)
        delete_brigade(brigade_id)
        await self.broadcast_realtime_sync()
        return {"status": "ok", "removed_id": brigade_id}

    async def clear_call_archive(self) -> Dict[str, Any]:
        db_clear_archive()
        set_meta("archive_initialized", "1")
        self.call_archive = []
        self.archived_call_ids.clear()
        await self.broadcast_realtime_sync()
        return {"status": "ok", "count": 0}

    async def escalate_call(self, dispatcher_id: str, duration_sec: int = 0) -> Dict[str, Any]:
        """Эскалация вызова старшему врачу смены (F4) с завершением вызова на посту диспетчера"""
        card = self.active_cards.get(dispatcher_id)
        disp = self.dispatchers_db.get(dispatcher_id)
        if card:
            card.escalated_to_senior = True

        post_label = disp.name if disp else dispatcher_id
        await self.broadcast_to_supervisors(ServerWSMessage(
            event=ServerWSEventType.SUPERVISOR_ALERT,
            dispatcher_id=dispatcher_id,
            call_id=card.call_id if card else "103",
            payload={
                "alert_type": "SENIOR_PHYSICIAN_CONSULT",
                "dispatcher_name": post_label,
                "stress_score": disp.stress.score if disp else 50,
                "reason": f"Передача вызова старшему врачу {card.call_id if card else ''} ({card.triage.icd10 if card else 'СМП'}). Повод: {card.chief_complaint if card else 'Уточняется'}.",
                "recommended_action": f"Подключитесь к аудиоканалу: {post_label}."
            }
        ))

        finish_res = await self.finish_call(dispatcher_id, duration_sec=duration_sec, outcome="Передан старшему врачу")
        return {
            "status": "ok",
            "saved_call_id": finish_res.get("saved_call_id"),
            "message": f"Вызов передан старшему врачу смены ({self.supervisor_name}) и завершён на посту."
        }

    async def update_shift_config(self, shift_code: Optional[str] = None, supervisor_name: Optional[str] = None) -> Dict[str, Any]:
        if shift_code and shift_code.strip():
            self.shift_code = shift_code.strip()
            set_meta("shift_code", self.shift_code)
        if supervisor_name and supervisor_name.strip():
            self.supervisor_name = supervisor_name.strip()
            set_meta("supervisor_name", self.supervisor_name)
        await self.broadcast_realtime_sync()
        return {"status": "ok", "shift_code": self.shift_code, "supervisor_name": self.supervisor_name}

    async def _broadcast_dispatcher_update(self, disp: DispatcherState):
        await self.broadcast_to_supervisors(ServerWSMessage(
            event=ServerWSEventType.DISPATCHER_STATE_UPDATE,
            dispatcher_id=disp.id,
            payload={"dispatcher": disp.model_dump()}
        ))

    async def add_dispatcher(self, name: str, post: str, department: str) -> Dict[str, Any]:
        clean_name = (name or "").strip()
        if not clean_name:
            return {"status": "error", "message": "Укажите ФИО диспетчера"}
        now_iso = datetime.now().isoformat()
        disp_id = f"disp-{uuid.uuid4().hex[:6]}"
        disp = DispatcherState(
            id=disp_id,
            name=clean_name,
            post=(post or "Фельдшер по приему вызовов СМП").strip(),
            department=(department or "Подстанция №1 Центральная").strip(),
            shift_started_at=now_iso,
            last_break_at=now_iso,
            shift_hours=0.0,
            minutes_without_break=0,
            calls_completed=0,
            critical_calls_today=0,
            status=DispatcherStatus.AVAILABLE,
            current_call_id=None,
            stress=StressMetric(
                score=20, zone=StressZone.GREEN, speech_rate_wpm=120.0,
                pitch_jitter_pct=0.9, cognitive_load_index=0.20,
                xai_explanation="Вышел на смену. Показатели в норме."
            )
        )
        self.dispatchers_db[disp_id] = disp
        save_shift_dispatcher(disp)
        await self.broadcast_realtime_sync()
        return {"status": "ok", "dispatcher": disp.model_dump()}

    async def remove_dispatcher(self, dispatcher_id: str) -> Dict[str, Any]:
        if len(self.dispatchers_db) <= 1:
            return {"status": "error", "message": "На смене должен оставаться хотя бы один диспетчер"}
        if dispatcher_id not in self.dispatchers_db:
            return {"status": "error", "message": "Диспетчер не найден"}
        task = self.simulation_tasks.pop(dispatcher_id, None)
        if task:
            task.cancel()
        self.rest_started_at.pop(dispatcher_id, None)
        self._last_rest_decay_at.pop(dispatcher_id, None)
        self.stress_history.pop(dispatcher_id, None)
        self.dispatchers_db.pop(dispatcher_id, None)
        delete_shift_dispatcher(dispatcher_id)
        await self.broadcast_realtime_sync()
        return {"status": "ok", "removed_id": dispatcher_id}

    async def handle_supervisor_action(self, dispatcher_id: str, command: str) -> Dict[str, Any]:
        disp = self.dispatchers_db.get(dispatcher_id)
        if not disp:
            return {"status": "error", "message": "Диспетчер не найден"}

        if command == "send_to_rest":
            now = datetime.now()
            disp.status = DispatcherStatus.ON_REST
            disp.current_call_id = None
            disp.minutes_without_break = 0
            self.rest_started_at[dispatcher_id] = now
            self._last_rest_decay_at[dispatcher_id] = now
            # Стресс НЕ сбрасывается мгновенно — снижается лишь острая фаза на 1–2%, далее падает плавно во время отдыха
            current_score = max(14, disp.stress.score - 1)
            disp.stress.score = current_score
            disp.stress.zone = self._zone_for_score(current_score)
            disp.stress.breathing_guidance_active = False
            disp.stress.xai_explanation = (
                f"Переведён на отдых ({current_score}%). Уровень напряжения будет плавно снижаться по ходу перерыва."
            )
            save_shift_dispatcher(disp)
            task = self.simulation_tasks.pop(dispatcher_id, None)
            if task:
                task.cancel()

            await self._broadcast_dispatcher_update(disp)
            await self.broadcast_realtime_sync()
            await self.send_to_dispatcher(dispatcher_id, ServerWSMessage(
                event=ServerWSEventType.SUPERVISOR_ACTION_CONFIRMED,
                dispatcher_id=dispatcher_id,
                payload={
                    "message": "Старший врач смены перевел вас на технологический перерыв (15 мин).",
                    "action": "REST_ACTIVATED"
                }
            ))
            return {"status": "ok", "message": f"Диспетчер {disp.name} переведен на отдых.", "dispatcher": disp.model_dump()}

        elif command == "return_to_line":
            disp.last_break_at = datetime.now().isoformat()
            disp.minutes_without_break = 0
            self.rest_started_at.pop(dispatcher_id, None)
            self._last_rest_decay_at.pop(dispatcher_id, None)
            # Сохраняется фактический уровень стресса, достигнутый за время отдыха (без скачка на фиксированное число)
            cur_score = disp.stress.score
            disp.stress.zone = self._zone_for_score(cur_score)
            disp.status = DispatcherStatus.ALERT_TRIGGERED if cur_score >= 70 else DispatcherStatus.AVAILABLE
            disp.stress.xai_explanation = f"Возвращён на линию после перерыва (фактический стресс {cur_score}%)."
            save_shift_dispatcher(disp)
            await self._broadcast_dispatcher_update(disp)
            await self.broadcast_realtime_sync()
            return {"status": "ok", "message": f"Диспетчер {disp.name} возвращен на линию.", "dispatcher": disp.model_dump()}

        return {"status": "unknown_command"}

    async def _sync_caller_phone_state(self, dispatcher_id: str):
        """Отправляет на экран телефона актуальную стенограмму, статус бригады и инструкции первой помощи."""
        card = self.active_cards.get(dispatcher_id)
        turns = self.active_dialogues.get(dispatcher_id, [])
        await call_hub.sync_caller_state(dispatcher_id, {
            "type": "live_state",
            "transcript": [
                {"id": t.id, "speaker": t.speaker.value, "text": t.text}
                for t in turns[-10:]
            ],
            "brigade": card.dispatched_brigade if card else None,
            "dispatched_at": card.dispatched_at if card else None,
            "urgency": card.triage.level.value if card else None,
            "triage_title": card.triage.title if card else None,
            "pre_arrival": list(card.triage.pre_arrival_instructions) if card else [],
        })

    async def handle_call_transcript(
        self,
        dispatcher_id: str,
        sender_role: str,
        text: str,
        wpm: float,
        jitter: float,
        stream_id: Optional[str] = None,
        is_final: bool = True,
    ):
        speaker = SpeakerRole.CALLER if sender_role == "caller" else SpeakerRole.DISPATCHER
        await self.append_live_turn(
            dispatcher_id=dispatcher_id,
            speaker=speaker,
            text=text,
            wpm=wpm,
            jitter=jitter,
            stream_id=stream_id,
            is_final=is_final,
        )


manager = ConnectionManager()
