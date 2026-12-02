"""
Lightweight SQLite persistence for Call Archive (Форма 110/у).
Stores completed / dispatched emergency calls with full diarized transcripts,
extracted facts, protocol checklists, and XAI explanations.
"""

import os
import json
import sqlite3
from typing import List, Optional
from app.schemas import (
    ArchivedCall, DialogueTurn, ChecklistItem, TriageFact, UrgencyLevel,
    DispatcherState, StressMetric, StressZone, DispatcherStatus, BrigadeUnit
)

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "smp_dispatch.db")


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS call_archive (
                call_id TEXT PRIMARY KEY, timestamp TEXT NOT NULL, urgency TEXT NOT NULL,
                icd10 TEXT NOT NULL, protocol_code TEXT NOT NULL, chief_complaint TEXT NOT NULL,
                patient_summary TEXT NOT NULL, address TEXT NOT NULL, brigade_assigned TEXT NOT NULL,
                outcome_status TEXT NOT NULL, duration_sec INTEGER DEFAULT 0, risk_score INTEGER DEFAULT 0,
                dispatcher_name TEXT DEFAULT 'Диспетчер СМП', xai_reason TEXT DEFAULT '',
                transcript_json TEXT DEFAULT '[]', checklist_json TEXT DEFAULT '[]', facts_json TEXT DEFAULT '[]',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS shift_dispatchers (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, post TEXT NOT NULL, department TEXT NOT NULL,
                shift_started_at TEXT NOT NULL, last_break_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'available', stress_json TEXT NOT NULL,
                calls_completed INTEGER DEFAULT 0, critical_calls_today INTEGER DEFAULT 0,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS brigades (
                id TEXT PRIMARY KEY, callsign TEXT NOT NULL, profile TEXT NOT NULL,
                station TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'available',
                eta_minutes INTEGER DEFAULT 10, distance_km REAL DEFAULT 3.0,
                crew_lead TEXT DEFAULT 'Врач СМП', created_at DATETIME DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS stress_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT, dispatcher_id TEXT NOT NULL,
                score INTEGER NOT NULL, zone TEXT NOT NULL,
                recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_stress_history_dispatcher_time ON stress_history(dispatcher_id, recorded_at)")
        conn.commit()


def save_stress_sample(dispatcher_id: str, score: int, zone: str, limit: int = 2000):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("INSERT INTO stress_history(dispatcher_id, score, zone) VALUES (?, ?, ?)",
                     (dispatcher_id, max(0, min(100, int(score))), zone.value if hasattr(zone, "value") else str(zone)))
        conn.execute("""DELETE FROM stress_history WHERE dispatcher_id = ? AND id NOT IN
            (SELECT id FROM stress_history WHERE dispatcher_id = ? ORDER BY id DESC LIMIT ?)""",
                     (dispatcher_id, dispatcher_id, limit))
        conn.commit()


def load_stress_history(dispatcher_id: str, limit: int = 2000) -> List[int]:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("SELECT score FROM stress_history WHERE dispatcher_id = ? ORDER BY id DESC LIMIT ?",
                            (dispatcher_id, limit)).fetchall()
    return [int(row[0]) for row in reversed(rows)]


def clear_stress_history(dispatcher_id: Optional[str] = None):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        if dispatcher_id is None:
            conn.execute("DELETE FROM stress_history")
        else:
            conn.execute("DELETE FROM stress_history WHERE dispatcher_id = ?", (dispatcher_id,))
        conn.commit()


def get_meta(key: str, default: Optional[str] = None) -> Optional[str]:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT value FROM app_meta WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default


def set_meta(key: str, value: str):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("INSERT OR REPLACE INTO app_meta (key, value) VALUES (?, ?)", (key, value))
        conn.commit()


def load_archive() -> List[ArchivedCall]:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM call_archive ORDER BY created_at DESC, timestamp DESC").fetchall()
    result: List[ArchivedCall] = []
    for r in rows:
        result.append(ArchivedCall(
            call_id=r["call_id"], timestamp=r["timestamp"], urgency=UrgencyLevel(r["urgency"]),
            icd10=r["icd10"], protocol_code=r["protocol_code"], chief_complaint=r["chief_complaint"],
            patient_summary=r["patient_summary"], address=r["address"], brigade_assigned=r["brigade_assigned"],
            outcome_status=r["outcome_status"], duration_sec=r["duration_sec"], risk_score=r["risk_score"],
            dispatcher_name=r["dispatcher_name"], xai_reason=r["xai_reason"],
            transcript=[DialogueTurn(**t) for t in json.loads(r["transcript_json"] or "[]")],
            checklist=[ChecklistItem(**c) for c in json.loads(r["checklist_json"] or "[]")],
            facts=[TriageFact(**f) for f in json.loads(r["facts_json"] or "[]")],
        ))
    return result


def save_archived_call(call: ArchivedCall):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""INSERT OR REPLACE INTO call_archive (
            call_id, timestamp, urgency, icd10, protocol_code, chief_complaint, patient_summary,
            address, brigade_assigned, outcome_status, duration_sec, risk_score, dispatcher_name,
            xai_reason, transcript_json, checklist_json, facts_json
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
            call.call_id, call.timestamp, call.urgency.value, call.icd10, call.protocol_code,
            call.chief_complaint, call.patient_summary, call.address, call.brigade_assigned,
            call.outcome_status, call.duration_sec, call.risk_score, call.dispatcher_name, call.xai_reason,
            json.dumps([t.model_dump() for t in call.transcript], ensure_ascii=False),
            json.dumps([c.model_dump() for c in call.checklist], ensure_ascii=False),
            json.dumps([f.model_dump() for f in call.facts], ensure_ascii=False),
        ))
        conn.commit()


def clear_archive():
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM call_archive")
        conn.commit()


def compute_hourly_load(archive: List[ArchivedCall]) -> List[dict]:
    """Строит реальную почасовую статистику вызовов и среднего риска из SQLite-архива"""
    buckets = {}
    for call in archive:
        hour_part = call.timestamp.split(":")[0] if ":" in call.timestamp else "00"
        if hour_part not in buckets:
            buckets[hour_part] = {"h": hour_part, "calls": 0, "risk_sum": 0}
        buckets[hour_part]["calls"] += 1
        buckets[hour_part]["risk_sum"] += int(call.risk_score or 0)
    if not buckets:
        return []
    return [{"h": h, "calls": b["calls"], "v": round(b["risk_sum"] / max(1, b["calls"]))}
            for h, b in sorted(buckets.items())]


def load_shift_dispatchers() -> List[DispatcherState]:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM shift_dispatchers ORDER BY created_at ASC, id ASC").fetchall()
    out: List[DispatcherState] = []
    for r in rows:
        try:
            stress = StressMetric(**json.loads(r["stress_json"]))
        except Exception:
            stress = StressMetric(score=20, zone=StressZone.GREEN, xai_explanation="Показатели в норме.")
        out.append(DispatcherState(
            id=r["id"], name=r["name"], post=r["post"], department=r["department"],
            shift_started_at=r["shift_started_at"], last_break_at=r["last_break_at"],
            status=DispatcherStatus(r["status"]), stress=stress,
            calls_completed=r["calls_completed"] or 0, critical_calls_today=r["critical_calls_today"] or 0,
        ))
    return out


def save_shift_dispatcher(disp: DispatcherState):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""INSERT OR REPLACE INTO shift_dispatchers (
            id, name, post, department, shift_started_at, last_break_at, status, stress_json,
            calls_completed, critical_calls_today
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
            disp.id, disp.name, disp.post, disp.department, disp.shift_started_at,
            disp.last_break_at, disp.status.value,
            json.dumps(disp.stress.model_dump(), ensure_ascii=False),
            int(disp.calls_completed or 0), int(disp.critical_calls_today or 0),
        ))
        conn.commit()


def delete_shift_dispatcher(dispatcher_id: str):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM shift_dispatchers WHERE id = ?", (dispatcher_id,))
        conn.commit()


def load_brigades() -> List[BrigadeUnit]:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM brigades ORDER BY created_at ASC, id ASC").fetchall()
    return [BrigadeUnit(
        id=r["id"], callsign=r["callsign"], profile=r["profile"], station=r["station"],
        status=r["status"], eta_minutes=int(r["eta_minutes"] or 10),
        distance_km=float(r["distance_km"] or 3.0), crew_lead=r["crew_lead"],
    ) for r in rows]


def save_brigade(b: BrigadeUnit):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""INSERT OR REPLACE INTO brigades (
            id, callsign, profile, station, status, eta_minutes, distance_km, crew_lead
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (
            b.id, b.callsign, b.profile, b.station, b.status, int(b.eta_minutes),
            float(b.distance_km), b.crew_lead,
        ))
        conn.commit()


def delete_brigade(brigade_id: str):
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("DELETE FROM brigades WHERE id = ?", (brigade_id,))
        conn.commit()
