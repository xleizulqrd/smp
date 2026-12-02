"""
Pydantic v2 Contract for Emergency Medical Dispatch (СМП) Triage & Emotional Shield System.
Defines unified data models across WebSocket and REST interfaces.
"""

from enum import Enum
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime


class SpeakerRole(str, Enum):
    CALLER = "caller"          # Заявитель
    DISPATCHER = "dispatcher"  # Диспетчер 112 / СМП
    SYSTEM = "system"          # Системное уведомление


class UrgencyLevel(str, Enum):
    RED = "RED"       # Экстренная (доезд до 20 минут, прямая угроза жизни)
    YELLOW = "YELLOW" # Неотложная (до 120 минут, острая патология без угрозы жизни)
    GREEN = "GREEN"   # Амбулаторная / Неотложная поликлиника (консультация / передача)


class StressZone(str, Enum):
    GREEN = "GREEN"   # Оптимальная работоспособность (0-41%)
    YELLOW = "YELLOW" # Повышенное напряжение (42-69%)
    RED = "RED"       # Критический стресс / Перегрузка (70-100%)


class DispatcherStatus(str, Enum):
    AVAILABLE = "available"
    ACTIVE_CALL = "active_call"
    POST_CALL_DOCUMENTATION = "post_call_doc"
    ON_REST = "on_rest"
    ALERT_TRIGGERED = "alert_triggered"


# ==========================================
# 1. ТРАНСКРИПЦИЯ И РЕЧЕВЫЕ ЧАНКИ
# ==========================================

class DialogueTurn(BaseModel):
    id: str = Field(..., description="Уникальный ID реплики")
    speaker: SpeakerRole = Field(..., description="Кто говорит (caller/dispatcher)")
    text: str = Field(..., description="Распознанный текст реплики")
    timestamp: float = Field(..., description="Время смещения от начала звонка (в секундах)")
    confidence: float = Field(default=0.95, ge=0.0, le=1.0, description="Достоверность ASR")
    wpm: Optional[float] = Field(default=None, description="Скорость речи в данной реплике (слов/мин)")
    pitch_hz: Optional[float] = Field(default=None, description="Джиттер / средняя частота основного тона")


class AudioChunkAnalysis(BaseModel):
    """Прием данных аудио-стрима / просодических признаков"""
    chunk_index: int
    speaker: SpeakerRole
    duration_ms: int
    rms_energy: float = Field(default=0.0, description="Громкость / интенсивность")
    pitch_f0_hz: float = Field(default=120.0, description="Высота тона F0")
    jitter_pct: float = Field(default=0.0, description="Микротремор голоса (нестабильность частоты)")
    shimmer_pct: float = Field(default=0.0, description="Нестабильность амплитуды")
    silence_duration_ratio: float = Field(default=0.0, description="Доля пауз")


# ==========================================
# 2. КОНТУР 1: КЛИНИЧЕСКИЙ ТРИАЖ, ВИТАЛЬНЫЕ ПОКАЗАТЕЛИ И ФАКТЫ
# ==========================================

class VitalSigns(BaseModel):
    """Извлеченные витальные показатели пациента"""
    bp: Optional[str] = Field(default=None, description="Артериальное давление (напр. 210/110)")
    pulse: Optional[str] = Field(default=None, description="Пульс / ЧСС (уд/мин)")
    temperature: Optional[str] = Field(default=None, description="Температура тела (°C)")
    spo2: Optional[str] = Field(default=None, description="Сатурация SpO2 (%)")
    resp_rate: Optional[str] = Field(default=None, description="Частота дыхания")
    glucose: Optional[str] = Field(default=None, description="Глюкоза крови (ммоль/л)")
    consciousness: Optional[str] = Field(default=None, description="Уровень сознания (Ясное / Спутанное / Без сознания)")


class TriageFact(BaseModel):
    """Извлеченный медицинский или адресный факт из диалога"""
    key: str = Field(..., description="Идентификатор факта (age, sex, address, symptoms, vitals, etc.)")
    label: str = Field(..., description="Человекочитаемое название")
    value: str = Field(..., description="Извлеченное значение")
    confidence: float = Field(default=1.0, ge=0.0, le=1.0, description="Уверенность модели")
    source_quote: Optional[str] = Field(default=None, description="Цитата из стенограммы для XAI")
    verified: bool = Field(default=False, description="Подтверждено ли диспетчером вручную")


class ChecklistItem(BaseModel):
    """Пункт обязательного медицинского протокола опроса СМП"""
    id: str
    text: str = Field(..., description="Вопрос протокола")
    checked: bool = Field(default=False)
    extracted_answer: Optional[str] = Field(default=None, description="Ответ, услышанный ИИ")
    mandatory_for_level: UrgencyLevel = UrgencyLevel.RED


class TriageAssessment(BaseModel):
    """Оценка срочности, МКБ-10 и XAI-объяснение"""
    level: UrgencyLevel = Field(default=UrgencyLevel.GREEN)
    color: str = Field(default="green", description="red | yellow | green")
    title: str = Field(default="Ожидание данных", description="Название категории")
    protocol_code: str = Field(default="СМП-СТАНДАРТ-00", description="Код клинического протокола СМП")
    icd10: str = Field(default="R69", description="Предварительный код по МКБ-10")
    risk_score: int = Field(default=10, ge=0, le=100, description="Интегральный индекс клинического риска (0-100)")
    target_arrival_minutes: int = Field(default=20, description="Норматив времени доезда бригады")
    xai_reason: str = Field(..., description="Детальное объяснение ИИ: почему присвоена данная категория")
    recommended_brigade: str = Field(default="Фельдшерская линейная", description="Тип бригады СМП")
    differential_diagnosis: List[str] = Field(default_factory=list, description="Дифференциальный диагноз / вероятные синдромы")
    red_flags: List[str] = Field(default_factory=list, description="Выявленные красные флаги угрозы")
    pre_arrival_instructions: List[str] = Field(default_factory=list, description="Инструкции первой помощи до приезда бригады")


class CallCard(BaseModel):
    """Интерактивная карта вызова скорой медицинской помощи (форма 110/у)"""
    call_id: str
    caller_phone: Optional[str] = None
    start_time: str
    ai_engine: str = Field(default="Локальный клинический NLP", description="Движок анализа (LLM или локальный NLP)")
    patient_name: Optional[str] = None
    patient_age: Optional[str] = None
    patient_gender: Optional[str] = None
    address: Optional[str] = None
    intercom_code: Optional[str] = None
    entrance: Optional[str] = None
    floor: Optional[str] = None
    apartment: Optional[str] = None
    chief_complaint: str = Field(default="", description="Повод к вызову")
    anamnesis_notes: str = Field(default="", description="Краткий анамнез")
    vitals: VitalSigns = Field(default_factory=VitalSigns)
    facts: List[TriageFact] = Field(default_factory=list)
    checklist: List[ChecklistItem] = Field(default_factory=list)
    next_questions: List[str] = Field(default_factory=list, description="Приоритетные вопросы для диспетчера")
    dispatched_brigade: Optional[str] = None
    dispatched_at: Optional[str] = None
    escalated_to_senior: bool = False
    triage: TriageAssessment = Field(default_factory=lambda: TriageAssessment(
        level=UrgencyLevel.GREEN,
        color="green",
        title="Ожидание данных",
        xai_reason="Недостаточно данных для классификации угрозы"
    ))


# ==========================================
# 3. БРИГАДЫ И ЖУРНАЛ ВЫЗОВОВ (ПРОДАКШН-КОНТУР)
# ==========================================

class BrigadeUnit(BaseModel):
    """Оперативная бригада СМП на подстанции"""
    id: str
    callsign: str
    profile: str
    station: str
    status: str = Field(default="available", description="available | dispatched | on_scene | returning")
    eta_minutes: int = Field(default=9)
    distance_km: float = Field(default=3.2)
    crew_lead: str = Field(default="Врач СМП")


class ArchivedCall(BaseModel):
    """Запись журнала вызовов (Форма 110/у) с полной транскрипцией и протоколом"""
    call_id: str
    timestamp: str
    urgency: UrgencyLevel
    icd10: str
    protocol_code: str
    chief_complaint: str
    patient_summary: str
    address: str
    brigade_assigned: str
    outcome_status: str
    duration_sec: int = 0
    risk_score: int = 0
    dispatcher_name: str = "Смирнова Е.А."
    xai_reason: str = ""
    is_live: bool = False
    transcript: List[DialogueTurn] = Field(default_factory=list)
    checklist: List[ChecklistItem] = Field(default_factory=list)
    facts: List[TriageFact] = Field(default_factory=list)


# ==========================================
# 4. КОНТУР 2: ЭМОЦИОНАЛЬНЫЙ ЩИТ И МОНИТОРИНГ
# ==========================================

class StressMetric(BaseModel):
    """Оценка психоэмоционального напряжения диспетчера в реальном времени"""
    score: int = Field(..., ge=0, le=100, description="Индекс стресса от 0 до 100")
    zone: StressZone = Field(..., description="GREEN (0-41) | YELLOW (42-69) | RED (70-100)")
    speech_rate_wpm: float = Field(default=120.0, description="Темп речи (слов/мин, норма 110-140)")
    pitch_jitter_pct: float = Field(default=1.2, description="Микротремор голосовых связок %")
    cognitive_load_index: float = Field(default=0.3, ge=0.0, le=1.0, description="Когнитивная нагрузка")
    negative_markers_count: int = Field(default=0, description="Маркеры раздражительности/растерянности")
    xai_explanation: str = Field(..., description="XAI: почему индикатор изменился")
    breathing_guidance_active: bool = Field(default=False, description="Требуется ли дыхательная микро-пауза 4-7-8")


class DispatcherState(BaseModel):
    """Полное состояние рабочего места диспетчера (для комнаты супервайзера)"""
    id: str = Field(..., description="ID диспетчера")
    name: str = Field(..., description="ФИО сотрудника")
    post: str = Field(default="Фельдшер по приему вызовов СМП")
    department: str = Field(default="Подстанция №1 Центральная", description="Подразделение / подстанция")
    shift_started_at: str = Field(default_factory=lambda: datetime.now().isoformat(), description="Начало смены ISO")
    last_break_at: str = Field(default_factory=lambda: datetime.now().isoformat(), description="Время последнего перерыва ISO")
    shift_hours: float = Field(default=0.0, description="Отработано часов в текущей смене")
    minutes_without_break: int = Field(default=0, description="Минут без перерыва (реальный таймер)")
    calls_completed: int = Field(default=0, description="Принято звонков за смену")
    critical_calls_today: int = Field(default=0, description="Количество вызовов категории КРАСНАЯ")
    status: DispatcherStatus = Field(default=DispatcherStatus.AVAILABLE)
    current_call_id: Optional[str] = None
    stress: StressMetric
    alert_history: List[str] = Field(default_factory=list, description="Лог срабатываний тревог")


class ShiftOverview(BaseModel):
    """Сводка смены для дашборда старшего смены / супервайзера"""
    shift_code: str = Field(default="СМЕНА-01")
    supervisor_name: str = Field(default="Воропаев М.А. (Супервайзер смены)")
    active_dispatchers_count: int = 1
    dispatchers_in_red_zone: int = 0
    dispatchers_in_yellow_zone: int = 0
    avg_call_duration_sec: int = 0
    total_calls_shift: int = 0
    hourly_load: List[Dict[str, Any]] = Field(default_factory=list, description="Реальная почасовая нагрузка из журнала")


# ==========================================
# 5. WEBSOCKET PROTOCOL ENVELOPE (КОНТРАКТ)
# ==========================================

class ClientWSAction(str, Enum):
    JOIN = "join"
    START_SCENARIO = "start_scenario"
    STOP_SCENARIO = "stop_scenario"
    PUSH_AUDIO_CHUNK = "push_audio"
    APPEND_TRANSCRIPT = "append_text"
    TOGGLE_CHECKLIST = "toggle_checklist"
    SUPERVISOR_COMMAND = "supervisor_cmd"
    DISPATCH_BRIGADE = "dispatch_brigade"
    ESCALATE_CALL = "escalate_call"


class ClientWSMessage(BaseModel):
    action: ClientWSAction
    client_type: str = Field(default="dispatcher", description="'dispatcher' | 'supervisor'")
    dispatcher_id: str = Field(default="disp-01")
    scenario_id: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)


class ServerWSEventType(str, Enum):
    CONNECTED = "connected"
    TRANSCRIPT_CHUNK = "transcript_chunk"
    TRIAGE_UPDATE = "triage_update"
    STRESS_UPDATE = "stress_update"
    FULL_CARD_SYNC = "full_card_sync"
    DISPATCHER_STATE_UPDATE = "dispatcher_state_update"
    SUPERVISOR_ALERT = "supervisor_alert"
    SUPERVISOR_ACTION_CONFIRMED = "supervisor_action_confirmed"
    BRIGADE_DISPATCHED = "brigade_dispatched"
    REALTIME_SYNC = "realtime_sync"
    ERROR = "error"


class ServerWSMessage(BaseModel):
    event: ServerWSEventType
    timestamp: str = Field(default_factory=lambda: datetime.utcnow().isoformat())
    dispatcher_id: str
    call_id: Optional[str] = None
    payload: Dict[str, Any]
