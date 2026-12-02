"""
Prosody & Speech Stress Analyzer for Emergency Dispatchers (Contour 2: Emotional Shield).
Evaluates speech rate (WPM), vocal jitter, lexical tension markers, call complexity,
and shift workload on the shared transcription stream with full XAI explainability.
"""

import re
from typing import List, Dict, Any
from app.schemas import StressMetric, StressZone, DialogueTurn


class ProsodyAnalyzer:
    """
    Анализатор психоэмоционального состояния диспетчера СМП:
    - Скорость речи (норма: 105–140 сл/мин; напряжение: 145–160; тахилалия/стресс: >160)
    - Вариативность амплитуды/высоты тона (jitter %)
    - Лексические маркеры эмоциональной мобилизации и напряжения
    - Сложность активного вызова и накопленная нагрузка за смену
    """

    CRITICAL_STRESS_WORDS = [
        "быстрее", "срочно", "боже", "не кричите", "подождите", "успокойтесь",
        "не понимаю", "что вы говорите", "умирает", "синеет", "кровь",
        "немедленно", "реанимация", "держитесь", "осторожно", "задыхается"
    ]

    @classmethod
    def calculate_wpm(cls, text: str, duration_sec: float) -> float:
        words = len(re.findall(r'\b\w+\b', text))
        if duration_sec <= 0.5:
            return 120.0
        return round((words / duration_sec) * 60, 1)

    @classmethod
    def evaluate_dispatcher_stress(
        cls,
        current_turn: DialogueTurn,
        recent_turns: List[DialogueTurn],
        shift_context: Dict[str, Any] = None
    ) -> StressMetric:
        shift_context = shift_context or {
            "critical_calls_today": 3,
            "hours_without_break": 4.0,
            "urgency": "GREEN",
            "caller_panic": False
        }

        text = current_turn.text.lower()
        words = re.findall(r'\b\w+\b', text)
        word_count = len(words)

        wpm = float(current_turn.wpm or 122.0)
        jitter = float(current_turn.pitch_hz or 1.1)

        # 1. Базовый фон смены (калиброван так, чтобы спокойная речь всегда была в GREEN ~22-35%)
        base_stress = 14.0
        hours = float(shift_context.get("hours_without_break", 3.0))
        crit_calls = int(shift_context.get("critical_calls_today", 2))
        shift_fatigue = min(18.0, hours * 1.4 + crit_calls * 1.5)

        # 2. Темп речи диспетчера
        tempo_penalty = 0.0
        if wpm > 138:
            tempo_penalty = (wpm - 138) * 0.95
        elif wpm < 90 and word_count > 4:
            tempo_penalty = (90 - wpm) * 0.7

        # 3. Микротремор голоса (jitter)
        jitter_penalty = max(0.0, (jitter - 1.5) * 6.5)

        # 4. Лексические маркеры напряжения в текущей и последних репликах
        recent_text = " ".join(t.text.lower() for t in recent_turns[-3:])
        matched_markers = [w for w in cls.CRITICAL_STRESS_WORDS if w in recent_text]
        marker_penalty = min(22.0, len(matched_markers) * 6.5)

        # 5. Влияние сложности текущего вызова и паники заявителя (общий контур)
        call_load_penalty = 0.0
        urgency = str(shift_context.get("urgency", "GREEN")).upper()
        if urgency == "RED":
            call_load_penalty += 14.0
        elif urgency == "YELLOW":
            call_load_penalty += 6.0
        if shift_context.get("caller_panic"):
            call_load_penalty += 7.0

        total_score = min(98.0, max(12.0, base_stress + shift_fatigue + tempo_penalty + jitter_penalty + marker_penalty + call_load_penalty))
        int_score = int(round(total_score))

        if int_score >= 70:
            zone = StressZone.RED
        elif int_score >= 42:
            zone = StressZone.YELLOW
        else:
            zone = StressZone.GREEN

        # Детальное XAI-обоснование
        reasons = []
        if tempo_penalty >= 8:
            reasons.append(f"ускорение темпа речи до {int(wpm)} сл/мин (норма 110–140)")
        if jitter_penalty >= 6:
            reasons.append(f"нестабильность тона F0 / микротремор ({jitter:.1f}%)")
        if matched_markers:
            reasons.append(f"маркеры напряжения: {', '.join(matched_markers[:3])}")
        if urgency == "RED":
            reasons.append("экстренный вызов категории КРАСНАЯ")
        if shift_context.get("caller_panic"):
            reasons.append("высокий эмоциональный накал заявителя")
        if crit_calls >= 4:
            reasons.append(f"накопленная нагрузка смены ({crit_calls} экстр. вызовов, {hours:.1f}ч)")

        if not reasons:
            reasons.append("темп речи, интонация и когнитивная нагрузка в физиологической норме")

        xai_text = f"Индикатор {int_score}% ({zone.value}): " + "; ".join(reasons) + "."

        return StressMetric(
            score=int_score,
            zone=zone,
            speech_rate_wpm=round(wpm, 1),
            pitch_jitter_pct=round(jitter, 2),
            cognitive_load_index=round(min(1.0, total_score / 100.0), 2),
            negative_markers_count=len(matched_markers),
            xai_explanation=xai_text,
            breathing_guidance_active=(zone == StressZone.RED)
        )
