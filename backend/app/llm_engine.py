"""
Unified Clinical NLP & LLM Orchestrator for Dual-Circuit SMP Triage and Emotional Shield.
Supports unlimited emergency and urgent diagnoses across the full ICD-10 (МКБ-10) spectrum,
vital sign extraction, Russian number normalization, NEWS2-inspired severity scoring,
red flags, and pre-arrival first-aid guidance.
"""

import os
import re
import json
import asyncio
import logging
import aiohttp
from datetime import datetime
from typing import List, Dict, Any, Optional, Tuple
from dotenv import load_dotenv

load_dotenv()
from app.schemas import (
    CallCard, TriageAssessment, TriageFact, ChecklistItem, VitalSigns,
    UrgencyLevel, StressZone, StressMetric, SpeakerRole, DialogueTurn
)
from app.prosody_analyzer import ProsodyAnalyzer

logger = logging.getLogger("smp_llm")


# =====================================================================
# ПРОПИШИТЕ ВАШ GEMINI API КЛЮЧ ЗДЕСЬ (или в переменной GEMINI_API_KEY)
# Модель зафиксирована на gemini-3.8-flash и не меняется с фронтенда.
# =====================================================================
HARDCODED_GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
FIXED_GEMINI_MODEL = "gemini-3.8-flash"


class LLMConfig:
    """Конфигурация ИИ-движка: переключение только между Gemini 3.8 Flash и локальным NLP"""
    api_key: str = HARDCODED_GEMINI_API_KEY
    model: str = FIXED_GEMINI_MODEL
    mode: str = "gemini" if HARDCODED_GEMINI_API_KEY else "local"  # "gemini" | "local"
    last_error: str = ""

    @classmethod
    def resolved_provider(cls) -> str:
        if cls.mode == "gemini" and cls.api_key:
            return "gemini"
        return "local"

    @classmethod
    def label(cls) -> str:
        if cls.resolved_provider() == "gemini":
            return f"ИИ API: {FIXED_GEMINI_MODEL}"
        return "Локальный ИИ (NLP)"


# Словарь русских числительных для распознавания устной речи ASR
RUSSIAN_UNITS = {
    "ноль": 0, "один": 1, "одна": 1, "одного": 1, "два": 2, "две": 2, "двух": 2,
    "три": 3, "трех": 3, "четыре": 4, "четырех": 4, "пять": 5, "пяти": 5,
    "шесть": 6, "шести": 6, "семь": 7, "семи": 7, "восемь": 8, "восьми": 8,
    "девять": 9, "девяти": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12,
    "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16,
    "семнадцать": 17, "восемнадцать": 18, "девятнадцать": 19
}
RUSSIAN_TENS = {
    "двадцать": 20, "двадцати": 20, "тридцать": 30, "тридцати": 30,
    "сорок": 40, "сорока": 40, "пятьдесят": 50, "пятидесяти": 50,
    "шестьдесят": 60, "шестидесяти": 60, "семьдесят": 70, "семидесяти": 70,
    "восемьдесят": 80, "восьмидесяти": 80, "девяносто": 90, "девяноста": 90
}
RUSSIAN_HUNDREDS = {
    "сто": 100, "двести": 200, "триста": 300
}


# База клинических протоколов (20 нозологических профилей)
CLINICAL_PROTOCOLS: Dict[str, Dict[str, Any]] = {
    "cardiac_arrest": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · КЛИНИЧЕСКАЯ СМЕРТЬ / ОСТАНОВКА ДЫХАНИЯ",
        "protocol_code": "СМП-РЕАНИМ-00",
        "icd10": "I46.9",
        "risk_score": 99,
        "target_arrival_minutes": 10,
        "recommended_brigade": "Реанимационная бригада (АиР) — высший приоритет",
        "differential_diagnosis": [
            "Внезапная остановка кровообращения (I46.9)",
            "Фибрилляция желудочков (I49.0)",
            "Асистолия / ЭМД"
        ],
        "xai_reason": "Зафиксировано отсутствие сознания и самостоятельного дыхания. Необходима немедленная диспетчерская СЛР до приезда реанимобиля.",
        "pre_arrival": [
            "Уложите пострадавшего на твердую ровную поверхность на спину.",
            "Начните непрямой массаж сердца: 100–120 нажатий/мин в центр груди на глубину 5–6 см.",
            "Не прерывайте компрессии до прибытия реанимационной бригады!"
        ],
        "next_questions": [
            "«Вы видите движение грудной клетки? Дыхание отсутствует полностью?»",
            "«Положили пациента на твердый пол? Начинайте нажатия на грудину под мой счет!»",
            "«Есть ли поблизости автоматический наружный дефибриллятор (АНД)?»"
        ]
    },
    "acs_mi": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ОСТРЫЙ КОРОНАРНЫЙ СИНДРОМ (ОКС)",
        "protocol_code": "СМП-КАРДИО-01",
        "icd10": "I21.9",
        "risk_score": 92,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Кардиологическая БИТ / Реанимационная бригада (АиР)",
        "differential_diagnosis": [
            "Острый инфаркт миокарда с подъемом ST (I21.0)",
            "Нестабильная стенокардия (I20.0)",
            "Расслоение аорты (I71.0)",
            "Тромбоэмболия легочной артерии (I26.9)"
        ],
        "xai_reason": "Типичный ангинозный статус: загрудинная давящая/жгучая боль с иррадиацией и вегетативной реакцией (холодный пот, одышка). Риск жизнеугрожающих аритмий.",
        "pre_arrival": [
            "Обеспечьте полный физический покой, положение полусидя с опущенными ногами.",
            "Расстегните стесняющую одежду, откройте окно для притока кислорода.",
            "При отсутствии аллергии и язвы: дайте разжевать 250–300 мг аспирина (полтаблетки)."
        ],
        "next_questions": [
            "«Боль давит, жжет или сжимает? Отдает в левую руку, челюсть или под лопатку?»",
            "«Сколько минут длится приступ? Помог ли нитроглицерин?»",
            "«Есть ли холодный пот, резкая слабость или перебои в сердце?»"
        ]
    },
    "stroke_fast": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ОСТРОЕ НАРУШЕНИЕ МОЗГОВОГО КРОВООБРАЩЕНИЯ (ОНМК)",
        "protocol_code": "СМП-НЕВРО-02",
        "icd10": "I64",
        "risk_score": 90,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Специализированная неврологическая / Реанимационная бригада",
        "differential_diagnosis": [
            "Ишемический инсульт в каротидном бассейне (I63.9)",
            "Геморрагический инсульт (I61.9)",
            "Транзиторная ишемическая атака (G45.9)"
        ],
        "xai_reason": "Положительные критерии FAST-теста (асимметрия лица, дизартрия/афазия, гемипарез). Критическое терапевтическое окно для тромболизиса (4.5 часа).",
        "pre_arrival": [
            "Уложите пациента с приподнятым на 30° головным концом, при рвоте поверните на бок.",
            "НЕ давайте воду, еду и таблетки (риск аспирации из-за нарушения глотания!).",
            "Зафиксируйте точное время начала первых симптомов для невролога стационара."
        ],
        "next_questions": [
            "«Во сколько часов и минут пациент еще был абсолютно здоров?»",
            "«Принимает ли пациент антикоагулянты (варфарин, ксарелто, эликвис)?»",
            "«Есть ли реакция зрачков, может ли удержать обе руки перед собой?»"
        ]
    },
    "anaphylaxis": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · АНАФИЛАКТИЧЕСКИЙ ШОК / ОТЕК КВИНКЕ",
        "protocol_code": "СМП-АЛЛЕРГО-03",
        "icd10": "T78.2",
        "risk_score": 95,
        "target_arrival_minutes": 15,
        "recommended_brigade": "Реанимационная бригада (АиР) — экстренный выезд",
        "differential_diagnosis": [
            "Анафилактический шок (T78.2)",
            "Ангионевротический отек гортани (T78.3)",
            "Аспирация инородного тела (T17.9)"
        ],
        "xai_reason": "Быстро прогрессирующий отек верхних дыхательных путей, осиплость/стридор и риск обструкции гортани или анафилактического коллапса.",
        "pre_arrival": [
            "Немедленно прекратите контакт с аллергеном (удалите жало, снимите препарат).",
            "Если есть автоинжектор адреналина (ЭпиПен) — введите в переднебоковую поверхность бедра.",
            "Уложите с приподнятыми ногами (при одышке — полусидя), не оставляйте одного."
        ],
        "next_questions": [
            "«Голос осип или появился свистящий вдох? Затруднено ли глотание?»",
            "«На что возникла реакция (укус, лекарство, пища) и сколько минут прошло?»",
            "«Есть ли под рукой антигистаминные или автоинжектор адреналина?»"
        ]
    },
    "polytrauma_bleeding": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ПОЛИТРАВМА / МАССИВНОЕ КРОВОТЕЧЕНИЕ",
        "protocol_code": "СМП-ТРАВМА-07",
        "icd10": "T07",
        "risk_score": 94,
        "target_arrival_minutes": 15,
        "recommended_brigade": "Реанимационная АиР / Травматологическая бригада",
        "differential_diagnosis": [
            "Травматический / геморрагический шок (T79.4)",
            "Сочетанная автодорожная или кататравма (T07)",
            "Повреждение магистрального сосуда"
        ],
        "xai_reason": "Высокоэнергетическая травма (ДТП / падение с высоты / ранение) или артериальное кровотечение с высоким риском геморрагического шока.",
        "pre_arrival": [
            "При артериальном (пульсирующем, алом) кровотечении наложите давящую повязку или жгут выше раны (зафиксируйте время!).",
            "НЕ перемещайте пострадавшего при подозрении на травму позвоночника (кроме угрозы взрыва/пожара).",
            "Согрейте пострадавшего (накройте пледом/курткой) для профилактики гипотермии."
        ],
        "next_questions": [
            "«Кровь течет пульсирующей алой струей или темным потоком? Удалось прижать рану?»",
            "«Пострадавший в сознании? Чувствует ли руки и ноги?»",
            "«Безопасно ли место происшествия? Есть ли еще пострадавшие?»"
        ]
    },
    "pe_embolism": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ПОДОЗРЕНИЕ НА ТЭЛА (ТРОМБОЭМБОЛИЯ)",
        "protocol_code": "СМП-ПУЛЬМО-04",
        "icd10": "I26.9",
        "risk_score": 91,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Реанимационная бригада (АиР)",
        "differential_diagnosis": [
            "Тромбоэмболия легочной артерии (I26.9)",
            "Спонтанный пневмоторакс (J93.0)",
            "Острый инфаркт миокарда (I21.9)"
        ],
        "xai_reason": "Внезапная выраженная одышка в покое в сочетании с болью в груди, кровохарканьем или факторами риска тромбоза.",
        "pre_arrival": [
            "Строгий горизонтальный или полусидячий покой — малейшая нагрузка опасна!",
            "Обеспечьте доступ свежего воздуха, расстегните воротник."
        ],
        "next_questions": [
            "«Не было ли недавно операций, переломов, длительных перелетов или отека одной ноги?»",
            "«Появилась ли прожилка крови при кашле или резкая бледность?»",
            "«Какой пульс и сатурация, если есть пульсоксиметр?»"
        ]
    },
    "respiratory_distress": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ОСТРАЯ ДЫХАТЕЛЬНАЯ НЕДОСТАТОЧНОСТЬ / СТЕНОЗ",
        "protocol_code": "СМП-ДН-05",
        "icd10": "J96.0",
        "risk_score": 88,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Реанимационная АиР / Педиатрическая бригада",
        "differential_diagnosis": [
            "Астматический статус (J46)",
            "Острый обструктивный ларингит / ложный круп (J05.0)",
            "Отек легких (J81)"
        ],
        "xai_reason": "Критическое нарушение внешнего дыхания (выраженное удушье, невозможность произнести фразу, цианоз, стридор/лающий кашель).",
        "pre_arrival": [
            "Придайте возвышенное положение сидя с опорой на руки.",
            "При бронхиальной астме помогите сделать 2–4 ингаляции бронхолитика (сальбутамол/беродуал).",
            "При крупе у ребенка — доступ прохладного влажного воздуха."
        ],
        "next_questions": [
            "«Больной может произносить полные фразы или говорит только отдельными словами?»",
            "«Есть ли синюшность губ или носогубного треугольника?»",
            "«Пользовался ли ингалятором (небулайзером) и когда в последний раз?»"
        ]
    },
    "seizures_epistatus": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · СУДОРОЖНЫЙ СИНДРОМ / ЭПИСТАТУС",
        "protocol_code": "СМП-СУДОРОГИ-06",
        "icd10": "R56.8",
        "risk_score": 86,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Реанимационная / Неврологическая / Педиатрическая бригада",
        "differential_diagnosis": [
            "Эпилептический статус (G41.9)",
            "Фебрильные судороги у ребенка (R56.0)",
            "Метаболические / гипогликемические судороги"
        ],
        "xai_reason": "Генерализованные или повторяющиеся судороги с нарушением сознания и риском асфиксии/травматизации.",
        "pre_arrival": [
            "Поверните пациента на бок (устойчивое боковое положение), подложите под голову мягкое.",
            "НИЧЕГО не вставляйте в рот и не разжимайте зубы силой!",
            "Засеките длительность приступа и уберите острые предметы вокруг."
        ],
        "next_questions": [
            "«Сколько минут уже продолжаются судороги? Повторяются ли без прихода в сознание?»",
            "«Есть ли у пациента эпилепсия, травма головы или высокая температура?»",
            "«Восстановилось ли ровное дыхание после окончания судорог?»"
        ]
    },
    "gi_bleeding": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ЖЕЛУДОЧНО-КИШЕЧНОЕ КРОВОТЕЧЕНИЕ (ЖКК)",
        "protocol_code": "СМП-ХИРУРГ-08",
        "icd10": "K92.2",
        "risk_score": 85,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Реанимационная / Врачебная хирургическая бригада",
        "differential_diagnosis": [
            "Кровоточащая язва желудка / ДПК (K25.4)",
            "Синдром Меллори-Вейсса (K22.6)",
            "Варикозное кровотечение пищевода (I85.0)"
        ],
        "xai_reason": "Признаки внутреннего кровотечения (рвота «кофейной гущей» или алой кровью, мелена, коллапс). Высокий риск гиповолемического шока.",
        "pre_arrival": [
            "Уложите горизонтально без подушки, при тошноте поверните голову набок.",
            "НЕ поить, НЕ кормить, НЕ давать обезболивающие и грелку!",
            "Можно положить пузырь со льдом (через полотенце) на верхнюю часть живота."
        ],
        "next_questions": [
            "«Рвота свежей алой кровью или темная как кофейная гуща?»",
            "«Не было ли черного дегтеобразного стула, обморока при вставании?»",
            "«Есть ли в анамнезе язва желудка, цирроз печени или прием НПВС/аспирина?»"
        ]
    },
    "hypoglycemia_coma": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ГИПОГЛИКЕМИЯ / ДИАБЕТИЧЕСКАЯ КОМА",
        "protocol_code": "СМП-ЭНДО-09",
        "icd10": "E15",
        "risk_score": 87,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Реанимационная АиР / Врачебная бригада",
        "differential_diagnosis": [
            "Гипогликемическая кома (E15)",
            "Диабетический кетоацидоз (E10.1)",
            "ОНМК / Острая интоксикация"
        ],
        "xai_reason": "Сахарный диабет в анамнезе со спутанностью/потерей сознания, холодным потом или критически низким уровнем глюкозы.",
        "pre_arrival": [
            "Если в сознании и глотает: дайте 15–20 г быстрых углеводов (сладкий чай, сок, 3–4 куска сахара).",
            "Если без сознания: НЕ вливайте жидкость! Поверните на бок. При наличии глюкагона — введите в/м."
        ],
        "next_questions": [
            "«Какой показатель сахара на глюкометре прямо сейчас?»",
            "«Когда в последний раз вводился инсулин и принималась пища?»",
            "«Пациент в сознании, может сам глотать, или есть запах ацетона изо рта?»"
        ]
    },
    "poisoning_overdose": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · ОСТРОЕ ОТРАВЛЕНИЕ / ПЕРЕДОЗИРОВКА",
        "protocol_code": "СМП-ТОКСИКО-10",
        "icd10": "T50.9",
        "risk_score": 85,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Токсикологическая / Реанимационная бригада (АиР)",
        "differential_diagnosis": [
            "Медикаментозное отравление (T50.9)",
            "Отравление угарным газом (T58)",
            "Интоксикация психоактивными веществами (T40)"
        ],
        "xai_reason": "Риск угнетения дыхательного центра, нарушения ритма сердца и быстрой потери сознания.",
        "pre_arrival": [
            "Сохраните упаковки от принятых препаратов или остатки вещества для врача СМП.",
            "При отравлении газом — выведите пострадавшего на свежий воздух, откройте все окна.",
            "При угнетении сознания уложите на бок, контролируйте частоту дыхания."
        ],
        "next_questions": [
            "«Чем именно произошло отравление, какая доза и сколько времени прошло?»",
            "«Реагирует ли пострадавший на громкий голос, дышит ли чаще 8 раз в минуту?»",
            "«Не было ли рвоты или судорог?»"
        ]
    },
    "obstetric_emergency": {
        "level": UrgencyLevel.RED,
        "title": "КРАСНАЯ · АКУШЕРСКАЯ ПАТОЛОГИЯ / СРОЧНЫЕ РОДЫ",
        "protocol_code": "СМП-АКУШ-11",
        "icd10": "O75.9",
        "risk_score": 84,
        "target_arrival_minutes": 20,
        "recommended_brigade": "Акушерско-гинекологическая / Реанимационная бригада",
        "differential_diagnosis": [
            "Срочные или преждевременные роды (O80 / O60)",
            "Отслойка плаценты / акушерское кровотечение (O45)",
            "Преэклампсия (O14)"
        ],
        "xai_reason": "Угроза жизни матери и плода: регулярная родовая деятельность, отхождение вод или кровянистые выделения у беременной.",
        "pre_arrival": [
            "Уложите женщину на левый бок (не на спину!), подложите чистую простыню.",
            "Не сдерживайте роды силой при потугах, приготовьте чистые теплые пеленки для новорожденного."
        ],
        "next_questions": [
            "«Какой срок беременности (недель) и какие по счету роды?»",
            "«Какой интервал между схватками? Отошли ли воды и какого они цвета?»",
            "«Есть ли кровянистые выделения или головная боль с мельканием мушек?»"
        ]
    },
    "acute_abdomen": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · СИНДРОМ «ОСТРОГО ЖИВОТА»",
        "protocol_code": "СМП-ХИРУРГ-12",
        "icd10": "R10.0",
        "risk_score": 66,
        "target_arrival_minutes": 60,
        "recommended_brigade": "Общепрофильная врачебная или фельдшерская бригада СМП",
        "differential_diagnosis": [
            "Острый аппендицит (K35.9)",
            "Острый панкреатит / холецистит (K85 / K81)",
            "Перфоративная язва / Кишечная непроходимость (K56)"
        ],
        "xai_reason": "Острый интенсивный болевой синдром в брюшной полости с тошнотой/рвотой — требует срочного хирургического осмотра.",
        "pre_arrival": [
            "НЕ давайте обезболивающие и спазмолитики (они смажут картину для хирурга!).",
            "НЕ прикладывайте теплую грелку, не ставьте клизму, не кормите и не поите."
        ],
        "next_questions": [
            "«Где именно локализуется боль (справа внизу, под ложечкой, опоясывающая)?»",
            "«Живот мягкий или напряжен как доска? Есть ли температура и задержка стула?»",
            "«У женщин детородного возраста: нет ли задержки менструации?»"
        ]
    },
    "arrhythmia": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · НАРУШЕНИЕ РИТМА СЕРДЦА (АРИТМИЯ)",
        "protocol_code": "СМП-АРИТМ-13",
        "icd10": "I48.9",
        "risk_score": 64,
        "target_arrival_minutes": 45,
        "recommended_brigade": "Кардиологическая / Врачебная линейная бригада",
        "differential_diagnosis": [
            "Пароксизм фибрилляции предсердий (I48.0)",
            "Наджелудочковая тахикардия (I47.1)",
            "Синдром слабости синусового узла (I49.5)"
        ],
        "xai_reason": "Выраженное сердцебиение (ЧСС > 130 или < 45 уд/мин) или перебои ритма без явного шока и загрудинной боли.",
        "pre_arrival": [
            "Усадите или уложите пациента с приподнятой головой, исключите физическую нагрузку.",
            "Подготовьте пленки прошлых ЭКГ для сравнения бригадой."
        ],
        "next_questions": [
            "«Сколько ударов в минуту показывает тонометр или пульс? Ритм ровный или хаотичный?»",
            "«Были ли подобные срывы ритма раньше? Какая обычная схема терапии?»",
            "«Нет ли потемнения в глазах, боли в груди или нехватки воздуха?»"
        ]
    },
    "hypertensive_crisis": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · ГИПЕРТОНИЧЕСКИЙ КРИЗ (НЕОСЛОЖНЕННЫЙ)",
        "protocol_code": "СМП-ГИПЕРТ-14",
        "icd10": "I10",
        "risk_score": 55,
        "target_arrival_minutes": 120,
        "recommended_brigade": "Врачебная или фельдшерская линейная бригада СМП",
        "differential_diagnosis": [
            "Гипертонический криз неосложненный (I10)",
            "Гипертоническая болезнь II–III ст. (I11.9)",
            "Исключить ОНМК (FAST-отрицательный)"
        ],
        "xai_reason": "Значительный подъем артериального давления (>=170 мм рт. ст.) с цефалгией/тошнотой при сохраненном ясном сознании и отсутствии очаговых знаков инсульта.",
        "pre_arrival": [
            "Придайте полусидячее положение, обеспечьте тишину и покой.",
            "Если есть рекомендованный врачом препарат скорой помощи (капотен 25 мг / моксонидин 0.2 мг под язык) — примите, не снижая АД резко."
        ],
        "next_questions": [
            "«Лицо симметрично? Улыбка ровная? Обе руки поднимаются одинаково?»",
            "«Какие препараты от давления уже приняты и сколько времени назад?»",
            "«Какое привычное (рабочее) давление у пациента?»"
        ]
    },
    "renal_colic": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · ПОЧЕЧНАЯ КОЛИКА / ОСТРАЯ БОЛЬ В ПОЯСНИЦЕ",
        "protocol_code": "СМП-УРО-15",
        "icd10": "N23",
        "risk_score": 52,
        "target_arrival_minutes": 120,
        "recommended_brigade": "Фельдшерская линейная бригада СМП",
        "differential_diagnosis": [
            "Мочекаменная болезнь, почечная колика (N23)",
            "Острый пиелонефрит (N10)",
            "Острая задержка мочи (R33)"
        ],
        "xai_reason": "Приступообразная интенсивная боль в поясничной области с иррадиацией в пах и дизурией.",
        "pre_arrival": [
            "Помогите принять удобное положение, при отсутствии температуры и крови в моче допустим спазмолитик (дротаверин)."
        ],
        "next_questions": [
            "«Есть ли повышение температуры или озноб (признак пиелонефрита)?»",
            "«Отмечается ли задержка мочеиспускания или примесь крови в моче?»",
            "«Диагностировали ли ранее камни в почках?»"
        ]
    },
    "high_fever_pediatric_or_severe": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · ВЫРАЖЕННАЯ ЛИХОРАДКА (≥38.5°C)",
        "protocol_code": "СМП-ТЕРАП-17",
        "icd10": "R50.9",
        "risk_score": 48,
        "target_arrival_minutes": 120,
        "recommended_brigade": "Педиатрическая / Врачебная бригада (или неотложка)",
        "differential_diagnosis": [
            "Острая респираторная инфекция с гипертермией (J06.9)",
            "Внебольничная пневмония (J18.9)",
            "Пиелонефрит / Ангина (J03.9)"
        ],
        "xai_reason": "Фебрильная лихорадка >=38.5°C без признаков дыхательной недостаточности, менингеальной сыпи и судорог.",
        "pre_arrival": [
            "Снимите лишнюю теплую одежду (не кутать!), обеспечьте дробное теплое питье.",
            "Если температура >38.5°C и конечности теплые — дайте жаропонижающее (парацетамол или ибупрофен по весу)."
        ],
        "next_questions": [
            "«Конечности теплые или ледяные («бледная лихорадка»)?»",
            "«Нет ли на теле геморрагической сыпи, которая не бледнеет при надавливании стеклом?»",
            "«Какое жаропонижающее и в какой дозе уже давали?»"
        ]
    },
    "mild_ari": {
        "level": UrgencyLevel.GREEN,
        "title": "ЗЕЛЕНАЯ · АМБУЛАТОРНЫЙ ПРОФИЛЬ (ОРВИ / НЕОТЛОЖНАЯ ПОЛИКЛИНИКА)",
        "protocol_code": "СМП-МАРШРУТ-19",
        "icd10": "J06.9",
        "risk_score": 18,
        "target_arrival_minutes": 240,
        "recommended_brigade": "Передача в кабинет неотложной помощи поликлиники",
        "differential_diagnosis": [
            "Острая респираторная вирусная инфекция (J06.9)",
            "Острый ринофарингит легкого течения (J00)"
        ],
        "xai_reason": "Субфебрильная температура или умеренные катаральные проявления без красных флагов (одышки, судорог, боли в груди, нарушения сознания).",
        "pre_arrival": [
            "Соблюдайте постельный режим, теплое обильное питье и проветривание комнаты.",
            "При появлении одышки, температуры >39°C или сыпи — повторно наберите 103."
        ],
        "next_questions": [
            "«Сколько дней сохраняются симптомы и есть ли контакты с инфекционными больными?»",
            "«Есть ли хронические заболевания легких, сердца или сахарный диабет?»"
        ]
    },
    "allergic_reaction": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · ОСТРАЯ АЛЛЕРГИЧЕСКАЯ РЕАКЦИЯ (СКРИНИНГ ОТЁКА)",
        "protocol_code": "СМП-АЛЛЕРГО-04",
        "icd10": "T78.4",
        "risk_score": 62,
        "target_arrival_minutes": 45,
        "recommended_brigade": "Врачебная или фельдшерская линейная бригада СМП",
        "differential_diagnosis": [
            "Острая аллергическая реакция / Крапивница (T78.4 / L50)",
            "Риск развития отёка Квинке (T78.3)",
            "Дебют анафилаксии (требуется исключение стридора)"
        ],
        "xai_reason": "Зафиксирована острая аллергическая реакция. Необходимо немедленно исключить угрожающие симптомы: отёк губ/языка, осиплость голоса, затруднение дыхания и падение АД.",
        "pre_arrival": [
            "Прекратите контакт с предполагаемым аллергеном (пища, лекарство, косметика, жало).",
            "При нарастании отёка лица/горла или затруднении дыхания немедленно сообщите диспетчеру!"
        ],
        "next_questions": [
            "«Есть ли отёк губ, век, языка, осиплость голоса или затруднение дыхания?»",
            "«На что возникла реакция (лекарство, еда, укус) и сколько минут назад?»",
            "«Какие антигистаминные препараты уже приняты и есть ли головокружение?»"
        ]
    },
    "chest_pain_angina": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · КАРДИАЛГИЯ / ПОДОЗРЕНИЕ НА СТЕНОКАРДИЮ",
        "protocol_code": "СМП-КАРДИО-02",
        "icd10": "I20.9",
        "risk_score": 68,
        "target_arrival_minutes": 40,
        "recommended_brigade": "Кардиологическая / Врачебная бригада СМП",
        "differential_diagnosis": [
            "Стенокардия напряжения / впервые возникшая (I20.9)",
            "Исключить ОКС без подъёма ST (I21.4)",
            "Межреберная невралгия / ГЭРБ"
        ],
        "xai_reason": "Жалобы на дискомфорт или боль в области грудной клетки/сердца — требуется срочный ЭКГ-скрининг для исключения ОКС.",
        "pre_arrival": [
            "Обеспечьте физический покой, усадите или уложите с приподнятым изголовьем."
        ],
        "next_questions": [
            "«Боль давящая/жгучая за грудиной или колющая? Отдаёт ли в левую руку, лопатку или челюсть?»",
            "«Есть ли одышка, холодный пот или резкая слабость?»",
            "«Какое сейчас артериальное давление и пульс?»"
        ]
    },
    "general_urgent": {
        "level": UrgencyLevel.YELLOW,
        "title": "ЖЕЛТАЯ · НЕОТЛОЖНОЕ ОБРАЩЕНИЕ (ТРЕБУЕТ УТОЧНЕНИЯ)",
        "protocol_code": "СМП-СОРТ-10",
        "icd10": "R69",
        "risk_score": 50,
        "target_arrival_minutes": 90,
        "recommended_brigade": "Линейная врачебная или фельдшерская бригада СМП",
        "differential_diagnosis": [
            "Острое состояние неуточненного генеза (R69)",
            "Требуется детализация жалоб и витальных показателей"
        ],
        "xai_reason": "Зафиксированы клинические жалобы, не относящиеся к лёгкому ОРВИ. Диспетчеру необходимо уточнить тяжесть состояния и исключить красные флаги.",
        "pre_arrival": [
            "Оставайтесь рядом с пациентом и контролируйте сознание и дыхание до уточнения деталей."
        ],
        "next_questions": [
            "«Пациент в сознании, дышит свободно? Есть ли боль, кровотечение или отёк?»",
            "«Назовите точный адрес, возраст пациента и что именно беспокоит сильнее всего?»"
        ]
    }
}


class LLMOrchestrator:
    """
    Оркестратор извлечения клинических фактов, витальных показателей и эмоционального состояния.
    Поддерживает динамический разбор произвольной живой речи на русском языке.
    """

    @classmethod
    async def analyze_dialogue(
        cls,
        call_id: str,
        dialogue: List[DialogueTurn],
        shift_context: Dict[str, Any] = None,
        prev_checklist: Optional[List[ChecklistItem]] = None,
        manual_overrides: Optional[Dict[str, bool]] = None,
        asked_questions: Optional[List[str]] = None,
        fast_only: bool = False,
    ) -> Dict[str, Any]:
        full_text = " ".join([t.text for t in dialogue])

        # 1. Клинический триаж (Контур 1): при потоковых interim-апдейтах — мгновенный локальный парсер, на финале — Gemini + парсер
        triage_data = None
        ai_engine_label = "Локальный ИИ (NLP)"
        provider = LLMConfig.resolved_provider()
        if not fast_only and provider == "gemini" and len(dialogue) > 0:
            llm_res = await cls._call_external_llm(dialogue, prev_checklist, asked_questions)
            if llm_res:
                triage_data = llm_res
                ai_engine_label = LLMConfig.label()

        if triage_data is None:
            triage_data = cls._dynamic_clinical_parser(full_text, dialogue)
        else:
            # Детерминистически добираем и обновляем исправленные в конце диалога значения (адрес, телефон, пациент, температура > 42 и т.д.)
            norm_det = cls._normalize_spoken_numbers(full_text)
            det_addr = cls._extract_address(norm_det)
            det_pat = cls._extract_patient(norm_det)
            det_phone = cls._extract_phone(norm_det)
            det_vitals, _ = cls._extract_vitals(norm_det)
            facts_d = triage_data.setdefault("facts", {})
            for k_src, k_dst in (
                ("address", "address"), ("entrance", "entrance"), ("floor", "floor"),
                ("apartment", "apartment"), ("intercom", "intercom_code"),
            ):
                if det_addr.get(k_src):
                    facts_d[k_dst] = det_addr[k_src]
            if det_pat.get("age"):
                facts_d["patient_age"] = det_pat["age"]
            if det_pat.get("gender"):
                facts_d["patient_gender"] = det_pat["gender"]
            if det_pat.get("name"):
                facts_d["patient_name"] = det_pat["name"]
            if det_phone:
                facts_d["caller_phone"] = det_phone
            v_obj: VitalSigns = triage_data["vitals"]
            for v_attr in ("bp", "pulse", "temperature", "spo2", "glucose", "consciousness"):
                det_val = getattr(det_vitals, v_attr, None)
                if det_val:
                    if v_attr == "temperature" and not any(ch.isdigit() for ch in det_val) and getattr(v_obj, "temperature", None):
                        continue
                    setattr(v_obj, v_attr, det_val)

        tri_raw = triage_data["triage"]

        # Определение эмоционального накала заявителя из той же транскрипции
        caller_turns = [t for t in dialogue if t.speaker == SpeakerRole.CALLER]
        caller_text = " ".join(t.text.lower() for t in caller_turns)
        caller_panic = any(
            (t.wpm and t.wpm >= 155) for t in caller_turns
        ) or any(w in caller_text for w in ["срочно", "умирает", "синеет", "помогите", "задыха", "быстрее", "кровь"])

        # 2. Оценка психоэмоционального контура (Контур 2 «Эмоциональный щит»)
        dispatcher_turns = [t for t in dialogue if t.speaker == SpeakerRole.DISPATCHER]
        enriched_ctx = dict(shift_context or {})
        enriched_ctx["urgency"] = tri_raw["level"]
        enriched_ctx["caller_panic"] = caller_panic

        if dispatcher_turns:
            last_disp_turn = dispatcher_turns[-1]
            stress_metric = ProsodyAnalyzer.evaluate_dispatcher_stress(
                last_disp_turn, dispatcher_turns, enriched_ctx
            )
        else:
            init_score = 32 if (tri_raw["level"] == "RED" or caller_panic) else 20
            stress_metric = StressMetric(
                score=init_score,
                zone=StressZone.GREEN,
                speech_rate_wpm=120.0,
                pitch_jitter_pct=1.0,
                cognitive_load_index=round(init_score / 100.0, 2),
                xai_explanation=(
                    "Зафиксирован высокий эмоциональный фон заявителя — ожидание ответа оператора."
                    if caller_panic else "Ожидание первой реплики оператора СМП."
                )
            )

        # Вспомогательная функция поиска цитаты из стенограммы (XAI)
        def find_quote(keywords: List[str]) -> Optional[str]:
            for t in reversed(dialogue):
                tl = t.text.lower()
                if any(k in tl for k in keywords):
                    return t.text[:90] + ("..." if len(t.text) > 90 else "")
            return None

        facts_list: List[TriageFact] = []
        raw_facts = triage_data.get("facts", {})
        vitals_data: VitalSigns = triage_data["vitals"]
        norm_full = cls._normalize_spoken_numbers(full_text)

        if raw_facts.get("patient_age"):
            facts_list.append(TriageFact(
                key="age", label="Возраст",
                value=str(raw_facts["patient_age"]), confidence=0.95,
                source_quote=find_quote(["год", "лет", "мес"]), verified=True
            ))
        if raw_facts.get("address"):
            facts_list.append(TriageFact(
                key="address", label="Адрес",
                value=str(raw_facts["address"]), confidence=0.96,
                source_quote=find_quote(["ул", "пр", "дом", "кв", "мира", "ленина", "энергет"]), verified=True
            ))
        if vitals_data.bp:
            facts_list.append(TriageFact(
                key="bp", label="Давление",
                value=vitals_data.bp, confidence=0.97,
                source_quote=find_quote(["давлен", "тонометр", "на", "/"]), verified=True
            ))
        if vitals_data.pulse:
            facts_list.append(TriageFact(
                key="pulse", label="Пульс / ЧСС",
                value=vitals_data.pulse, confidence=0.95,
                source_quote=find_quote(["пульс", "чсс", "сердцебиен"]), verified=True
            ))
        if vitals_data.temperature:
            facts_list.append(TriageFact(
                key="temp", label="Температура",
                value=vitals_data.temperature, confidence=0.95,
                source_quote=find_quote(["температур", "жар", "градус"]), verified=True
            ))
        if vitals_data.spo2:
            facts_list.append(TriageFact(
                key="spo2", label="Сатурация SpO2",
                value=vitals_data.spo2, confidence=0.95,
                source_quote=find_quote(["сатурац", "spo2", "кислород"]), verified=True
            ))
        if vitals_data.consciousness:
            facts_list.append(TriageFact(
                key="consciousness", label="Сознание",
                value=vitals_data.consciousness, confidence=0.93,
                source_quote=find_quote(["сознан", "улыба", "говорит", "отвечает"]), verified=True
            ))

        # Клинические да/нет факты формата «Боль в груди: Да»
        bool_checks = [
            ("chest_pain", "Боль в груди", ["груд", "за грудин", "болит сердц"], "Да"),
            ("irradiation", "Иррадиация боли", ["в левую руку", "в руку", "руку отняло", "лопатку", "челюсть"], "Да (рука/лопатка)"),
            ("dyspnea", "Одышка / Удушье", ["задыха", "одышк", "не хватает воздуха", "удушь"], "Да"),
            ("fast_plus", "Признаки ОНМК (FAST+)", ["перекосил", "речь невнятная", "отнялась рука", "асимметр"], "Да"),
            ("bleeding", "Кровотечение", ["кровь", "кровотечен", "кофейной гущ"], "Да"),
        ]
        # Only caller statements support patient symptom facts. Dispatcher questions and
        # protocol instructions must never be treated as positive findings.
        caller_norm = cls._normalize_spoken_numbers(" ".join(
            t.text for t in dialogue if t.speaker == SpeakerRole.CALLER
        ))
        negation_prefixes = ("не ", "нет ", "ни ", "без ", "отрицает ", "отсутствует ")
        for fk, flabel, fkeys, fval in bool_checks:
            matched = next((k for k in fkeys if k in caller_norm), None)
            if matched and not any(prefix + matched in caller_norm for prefix in negation_prefixes):
                facts_list.append(TriageFact(
                    key=fk, label=flabel, value=fval, confidence=0.94,
                    source_quote=find_quote(fkeys), verified=False
                ))

        if raw_facts.get("symptoms"):
            facts_list.append(TriageFact(
                key="symptoms", label="Ключевые симптомы",
                value=", ".join(raw_facts["symptoms"]), confidence=0.94, verified=True
            ))

        raw_checklist = [
            ChecklistItem(
                id=c["id"],
                text=c["text"],
                checked=c.get("checked", False),
                extracted_answer=c.get("extracted_answer")
            )
            for c in triage_data.get("checklist", [])
        ]
        checklist_items = cls._merge_checklists(prev_checklist, raw_checklist, manual_overrides)

        filtered_next_q = cls._filter_repeated_questions(
            triage_data.get("next_questions", []),
            dialogue,
            asked_questions or [],
            checklist_items
        )

        tri_raw = triage_data["triage"]
        triage_assessment = TriageAssessment(
            level=UrgencyLevel(tri_raw["level"]),
            color=tri_raw["color"],
            title=tri_raw["title"],
            protocol_code=tri_raw.get("protocol_code", "СМП-СТАНДАРТ"),
            icd10=tri_raw.get("icd10", "R69"),
            risk_score=tri_raw.get("risk_score", 20),
            target_arrival_minutes=tri_raw.get("target_arrival_minutes", 20),
            xai_reason=tri_raw["xai_reason"],
            recommended_brigade=tri_raw.get("recommended_brigade", "Линейная фельдшерская"),
            differential_diagnosis=tri_raw.get("differential_diagnosis", []),
            red_flags=tri_raw.get("red_flags", []),
            pre_arrival_instructions=tri_raw.get("pre_arrival_instructions", [])
        )

        call_card = CallCard(
            call_id=call_id,
            caller_phone=raw_facts.get("caller_phone"),
            start_time=datetime.now().strftime("%H:%M:%S"),
            ai_engine=ai_engine_label,
            patient_name=raw_facts.get("patient_name"),
            patient_age=str(raw_facts.get("patient_age")) if raw_facts.get("patient_age") else None,
            patient_gender=raw_facts.get("patient_gender"),
            address=raw_facts.get("address"),
            entrance=raw_facts.get("entrance"),
            floor=raw_facts.get("floor"),
            apartment=raw_facts.get("apartment"),
            intercom_code=raw_facts.get("intercom_code"),
            chief_complaint=raw_facts.get("chief_complaint", "Уточняется..."),
            anamnesis_notes=f"Анализ: {ai_engine_label}.",
            vitals=vitals_data,
            facts=facts_list,
            checklist=checklist_items,
            next_questions=filtered_next_q,
            triage=triage_assessment
        )

        return {
            "call_card": call_card,
            "stress_metric": stress_metric
        }

    @staticmethod
    def _content_roots(text: str) -> set:
        stop = {"что", "как", "где", "какой", "какая", "какие", "есть", "или", "для", "при", "под", "уточн", "назов", "скаж", "пациен", "больн", "ли", "уже", "сейчас", "если", "это", "нет"}
        words = re.findall(r'[а-яёa-z]{3,}', text.lower())
        return {w[:5] for w in words if w[:5] not in stop and w not in stop}

    @classmethod
    def _merge_checklists(
        cls,
        prev_items: Optional[List[ChecklistItem]],
        new_items: List[ChecklistItem],
        manual_overrides: Optional[Dict[str, bool]] = None
    ) -> List[ChecklistItem]:
        """Сохраняет отмеченные оператором пункты и плавно дополняет протокол без затирания старых галочек"""
        overrides = manual_overrides or {}
        if not prev_items:
            for item in new_items:
                if item.id in overrides:
                    item.checked = overrides[item.id]
            return new_items

        merged: List[ChecklistItem] = []
        used_new_idx = set()

        # 1. Сохраняем существующие пункты в их исходном порядке, обновляя ответы если найдено совпадение
        for p in prev_items:
            p_roots = cls._content_roots(p.text)
            matched_idx = None
            for idx, n in enumerate(new_items):
                if idx in used_new_idx:
                    continue
                if n.id == p.id or (len(p_roots & cls._content_roots(n.text)) >= 2):
                    matched_idx = idx
                    break

            if matched_idx is not None:
                used_new_idx.add(matched_idx)
                n = new_items[matched_idx]
                is_checked = overrides[p.id] if p.id in overrides else (p.checked or n.checked)
                merged.append(ChecklistItem(
                    id=p.id,
                    text=p.text,
                    checked=is_checked,
                    extracted_answer=n.extracted_answer or p.extracted_answer
                ))
            else:
                # Если пункт был отмечен вручную или системой — НИКОГДА не теряем его при смене синдрома
                if p.checked or p.id in overrides:
                    is_checked = overrides.get(p.id, p.checked)
                    merged.append(ChecklistItem(
                        id=p.id,
                        text=p.text,
                        checked=is_checked,
                        extracted_answer=p.extracted_answer
                    ))

        # 2. Добавляем новые уникальные пункты (при уточнении диагноза)
        existing_ids = {m.id for m in merged}
        for idx, n in enumerate(new_items):
            if idx in used_new_idx:
                continue
            nid = n.id if n.id not in existing_ids else f"c_{len(merged)+1}"
            existing_ids.add(nid)
            is_checked = overrides[nid] if nid in overrides else n.checked
            merged.append(ChecklistItem(
                id=nid,
                text=n.text,
                checked=is_checked,
                extracted_answer=n.extracted_answer
            ))
        return merged

    @classmethod
    def _filter_repeated_questions(
        cls,
        candidates: List[str],
        dialogue: List[DialogueTurn],
        asked_questions: List[str],
        checklist: List[ChecklistItem]
    ) -> List[str]:
        """Убирает вопросы, которые диспетчер уже задавал (или которые похожи по смыслу на заданные/отвеченные)"""
        prior_texts = [t.text for t in dialogue if t.speaker == SpeakerRole.DISPATCHER] + list(asked_questions)
        prior_root_sets = [cls._content_roots(pt) for pt in prior_texts if pt.strip()]
        checked_texts = [c.text for c in checklist if c.checked]
        checked_root_sets = [cls._content_roots(ct) for ct in checked_texts]

        # Запретные темы, если хотя бы раз спрашивались
        topic_groups = [
            {"адрес", "улиц", "подъе", "этаж", "домоф", "кварти"},
            {"возра", "лет", "сколь", "пол"},
            {"давле", "тоном"},
            {"темпе", "граду"},
            {"созна", "дыш", "дышит"},
            {"отек", "отеч", "губ", "язык", "осип", "горл"},
            {"лекар", "препа", "табле", "приня", "антиг", "нитро", "аспир"},
            {"аллер", "тригг", "укус", "реакц"},
            {"руку", "лопат", "челюс", "отдае"},
        ]
        asked_topics = set()
        for rs in prior_root_sets:
            for ti, tg in enumerate(topic_groups):
                if rs & tg:
                    asked_topics.add(ti)

        out: List[str] = []
        seen_out_roots: List[set] = []
        for q in candidates:
            q_roots = cls._content_roots(q)
            if not q_roots:
                continue
            # Проверка на совпадение с уже заданными вопросами
            is_dup = False
            for prs in prior_root_sets:
                overlap = len(q_roots & prs)
                if overlap >= 2 or (len(q_roots) > 0 and overlap / len(q_roots) >= 0.45):
                    is_dup = True
                    break
            if not is_dup:
                for ti, tg in enumerate(topic_groups):
                    if ti in asked_topics and (q_roots & tg):
                        is_dup = True
                        break
            if not is_dup:
                for crs in checked_root_sets:
                    if len(q_roots & crs) >= 2:
                        is_dup = True
                        break
            if not is_dup:
                for srs in seen_out_roots:
                    if len(q_roots & srs) >= 2:
                        is_dup = True
                        break
            if not is_dup:
                seen_out_roots.append(q_roots)
                out.append(q)

        return out[:3] or ["«Уточните дополнительные жалобы или готовьте выезд бригады (F2).»"]

    @classmethod
    async def _call_external_llm(
        cls,
        dialogue: List[DialogueTurn],
        prev_checklist: Optional[List[ChecklistItem]] = None,
        asked_questions: Optional[List[str]] = None
    ) -> Optional[Dict[str, Any]]:
        """Вызов строго фиксированной модели Gemini (gemini-3.8-flash) со строгим JSON-контрактом"""
        transcript_str = "\n".join(
            f"[{'Диспетчер' if t.speaker == SpeakerRole.DISPATCHER else 'Заявитель'}]: {t.text}"
            for t in dialogue
        )
        prev_chk_str = "\n".join(
            f"- {c.id}: {c.text} [{'ОТМЕЧЕНО' if c.checked else 'не отмечено'}]"
            for c in (prev_checklist or [])
        ) or "Нет"
        asked_str = "\n".join(
            f"- {q}" for q in ([t.text for t in dialogue if t.speaker == SpeakerRole.DISPATCHER] + (asked_questions or []))
        ) or "Нет"

        system_prompt = (
            "Ты — клинический ИИ-ассистент диспетчера СМП 103/112. Проанализируй стенограмму вызова и верни СТРОГИЙ JSON без markdown.\n"
            "ВАЖНО: Ты НЕ ограничен никаким фиксированным списком нозологий — определяй ЛЮБОЙ релевантный диагноз / синдром из всех разделов МКБ-10 (A00–Z99): "
            "терапия, кардиология, неврология, хирургия, травматология, ожоги, обморожения, утопление, ЛОР, офтальмология, стоматология, урология, гинекология/акушерство, "
            "инфекции, педиатрия, токсикология, психиатрия, эндокринология, онкологические осложнения и др.\n"
            "Схема ответа:\n"
            "{\n"
            '  "triage": {"level": "RED"|"YELLOW"|"GREEN", "title": "КАТЕГОРИЯ · ТОЧНЫЙ ДИАГНОЗ/СИНДРОМ", "protocol_code": "СМП-...", "icd10": "точный код МКБ-10", "risk_score": 0-100, "target_arrival_minutes": 20|60|120|240, "xai_reason": "...", "recommended_brigade": "...", "differential_diagnosis": ["..."], "red_flags": ["..."], "pre_arrival_instructions": ["..."]},\n'
            '  "vitals": {"bp": null|"...", "pulse": null|"...", "temperature": null|"...", "spo2": null|"...", "consciousness": null|"...", "glucose": null|"..."},\n'
            '  "facts": {"patient_name": null|"...", "patient_age": null|"...", "patient_gender": null|"...", "caller_phone": null|"...", "address": null|"...", "entrance": null|"...", "floor": null|"...", "apartment": null|"...", "intercom_code": null|"...", "chief_complaint": "...", "symptoms": ["..."]},\n'
            '  "checklist": [{"id": "c1", "text": "Шаг протокола под данный диагноз", "checked": true|false, "extracted_answer": null|"..."}],\n'
            '  "next_questions": ["1-3 совершенно НОВЫХ вопроса, которые ЕЩЁ НЕ задавались"]\n'
            "}\n"
            f"ТЕКУЩИЙ ЧЕК-ЛИСТ (сохрани эти ID и отмеченные пункты, не переименовывай их без нужды):\n{prev_chk_str}\n"
            f"УЖЕ ЗАДАННЫЕ ВОПРОСЫ (НЕ ПОВТОРЯЙ ИХ и похожие формулировки!):\n{asked_str}\n"
            "Правила: не выдумывай факты которых не было в разговоре (ставь null). "
            "Если заявитель исправился и назвал другие данные позже (адрес, телефон, возраст, пол, давление, пульс, температуру) — ВСЕГДА перезаписывай старое значение на последнее названное. "
            "Фиксируй любую температуру, включая экстремальную (от 30 до 46 °C, например 43 °C или 'высокая')."
        )
        try:
            session_timeout = aiohttp.ClientTimeout(total=20)
            req_timeout = aiohttp.ClientTimeout(total=8)
            async with aiohttp.ClientSession(timeout=session_timeout) as session:
                key = LLMConfig.api_key
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{FIXED_GEMINI_MODEL}:generateContent?key={key}"
                payload = {
                    "contents": [{"parts": [{"text": f"{system_prompt}\n\nСтенограмма:\n{transcript_str}"}]}],
                    "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}
                }
                raw_txt = None
                for attempt in range(2):
                    try:
                        async with session.post(url, json=payload, timeout=req_timeout) as resp:
                            if resp.status == 200:
                                data = await resp.json()
                                raw_txt = data["candidates"][0]["content"]["parts"][0]["text"]
                                break
                            err_body = await resp.text()
                            LLMConfig.last_error = f"Gemini ({FIXED_GEMINI_MODEL}) HTTP {resp.status}: {err_body[:200]}"
                            logger.warning(LLMConfig.last_error)
                            if resp.status in (429, 500, 503) and attempt == 0:
                                await asyncio.sleep(0.45)
                                continue
                            return None
                    except asyncio.TimeoutError:
                        LLMConfig.last_error = f"Gemini ({FIXED_GEMINI_MODEL}) Timeout (>8s)"
                        logger.warning(LLMConfig.last_error)
                        return None
                if not raw_txt:
                    return None

            LLMConfig.last_error = ""
            parsed = json.loads(raw_txt.strip().strip("`").removeprefix("json").strip())
            tri = parsed.get("triage", {})
            lvl = str(tri.get("level", "GREEN")).upper()
            if lvl not in ("RED", "YELLOW", "GREEN"):
                lvl = "GREEN"
            tri["level"] = lvl
            tri["color"] = lvl.lower()
            v_raw = parsed.get("vitals") or {}
            parsed["vitals"] = VitalSigns(**{
                k: v_raw.get(k) for k in ("bp", "pulse", "temperature", "spo2", "resp_rate", "glucose", "consciousness")
            })
            return parsed
        except Exception as e:
            LLMConfig.last_error = f"{type(e).__name__}: {e}"
            logger.warning(f"Gemini fallback to local NLP: {LLMConfig.last_error}")
            return None

    @classmethod
    async def test_external_llm(cls) -> Dict[str, Any]:
        """Живая проверка работы Gemini 3.8 Flash или локального ИИ"""
        import time
        provider = LLMConfig.resolved_provider()
        if provider == "local":
            if LLMConfig.mode == "gemini" and not LLMConfig.api_key:
                return {
                    "ok": False,
                    "mode": "local",
                    "label": LLMConfig.label(),
                    "latency_ms": 0,
                    "detail": "GEMINI_API_KEY не задан в backend/app/llm_engine.py — активен локальный ИИ."
                }
            return {
                "ok": True,
                "mode": "local",
                "label": LLMConfig.label(),
                "latency_ms": 1,
                "detail": "Активен локальный 21-протокольный клинический ИИ (NLP)."
            }
        t0 = time.perf_counter()
        sample = [DialogueTurn(
            id="ping", speaker=SpeakerRole.CALLER,
            text="Мужчина 62 года, давит за грудиной, отдает в левую руку, давление 90 на 60",
            timestamp=1.0
        )]
        res = await cls._call_external_llm(sample)
        ms = int((time.perf_counter() - t0) * 1000)
        if res:
            return {
                "ok": True,
                "mode": "gemini",
                "label": LLMConfig.label(),
                "latency_ms": ms,
                "detail": f"Gemini 3.8 Flash ответил за {ms} мс: {res['triage'].get('icd10')} · {res['triage'].get('title')}"
            }
        return {
            "ok": False,
            "mode": "gemini",
            "label": LLMConfig.label(),
            "latency_ms": ms,
            "detail": LLMConfig.last_error or "Gemini 3.8 Flash временно недоступен."
        }

    _whisper_model: Any = None

    @classmethod
    def _get_whisper_model(cls):
        if cls._whisper_model is None:
            from faster_whisper import WhisperModel
            model_size = os.getenv("WHISPER_MODEL", "base")
            cls._whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")
        return cls._whisper_model

    @classmethod
    def _transcribe_with_whisper_sync(cls, audio_bytes: bytes, suffix: str = ".webm") -> Optional[str]:
        import tempfile
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
                f.write(audio_bytes)
                tmp_path = f.name
            model = cls._get_whisper_model()
            segments, _info = model.transcribe(
                tmp_path,
                language="ru",
                beam_size=1,
                vad_filter=True,
                condition_on_previous_text=False,
            )
            text = " ".join(s.text.strip() for s in segments if s.text and s.text.strip()).strip()
            # Отсеиваем частые галлюцинации Whisper на тишине
            low = text.lower().strip(" .!,")
            if low in ("", "субтитры создавал dimatorzok", "продолжение следует", "редактор субтитров а.синецкая", "благодарю за внимание"):
                return None
            return text or None
        except Exception as e:
            logger.warning(f"Local Whisper transcription error: {e}")
            return None
        finally:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except OSError:
                    pass

    @classmethod
    async def transcribe_audio_bytes(cls, audio_bytes: bytes, mime_type: str = "audio/webm") -> Optional[str]:
        """Расшифровка голосового фрагмента с телефона: Gemini 3.8 Flash или локальный Whisper (fallback)."""
        if not audio_bytes:
            return None
        if LLMConfig.api_key and LLMConfig.mode == "gemini":
            import base64
            b64 = base64.b64encode(audio_bytes).decode("ascii")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{FIXED_GEMINI_MODEL}:generateContent?key={LLMConfig.api_key}"
            payload = {
                "contents": [{
                    "parts": [
                        {"text": "Дословно расшифруй русскую речь из аудиозаписи вызова в скорую помощь. Верни только чистый распознанный текст без кавычек и комментариев. Если речи нет или тишина, верни пустую строку."},
                        {"inlineData": {"mimeType": mime_type or "audio/webm", "data": b64}}
                    ]
                }],
                "generationConfig": {"temperature": 0.0}
            }
            try:
                async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=12)) as session:
                    async with session.post(url, json=payload) as resp:
                        if resp.status == 200:
                            data = await resp.json()
                            txt = data["candidates"][0]["content"]["parts"][0]["text"].strip()
                            if txt:
                                return txt
            except Exception as e:
                logger.warning(f"Gemini audio clip fallback to Whisper: {e}")

        suffix = ".mp4" if "mp4" in (mime_type or "") else (".ogg" if "ogg" in (mime_type or "") else ".webm")
        return await asyncio.to_thread(cls._transcribe_with_whisper_sync, audio_bytes, suffix)

    @classmethod
    def _extract_phone(cls, text: str) -> Optional[str]:
        matches = list(re.finditer(r'(?:\+7|8|7)[\s\-\(]*(\d{3})[\s\-\)]*(\d{3})[\s\-]*(\d{2})[\s\-]*(\d{2})', text))
        if matches:
            m = matches[-1]
            return f"+7 ({m.group(1)}) {m.group(2)}-{m.group(3)}-{m.group(4)}"
        return None

    @classmethod
    def _normalize_spoken_numbers(cls, text: str) -> str:
        """Преобразует частые русские числительные прописью в цифры для ASR (напр. 'двести десять на сто десять' -> '210 на 110')"""
        lower = text.lower()
        # Родительный падеж числительных для конструкций вроде "до сорока трех", "около тридцати девяти"
        genitive_phrases = [
            ("тридцати пяти", "35"), ("тридцати шести", "36"), ("тридцати семи", "37"),
            ("тридцати восьми", "38"), ("тридцати девяти", "39"),
            ("сорока одного", "41"), ("сорока двух", "42"), ("сорока трех", "43"), ("сорока трёх", "43"),
            ("сорока четырех", "44"), ("сорока четырёх", "44"), ("сорока пяти", "45"), ("сорока", "40"),
        ]
        for gp, gv in genitive_phrases:
            lower = re.sub(rf'\b{gp}\b', gv, lower)

        # Специфичные десятичные температуры: "тридцать семь и пять" .. "сорок пять и девять" -> "37.5" .. "45.9"
        for t_word, t_val in [
            ("тридцать пять", 35), ("тридцать шесть", 36), ("тридцать семь", 37),
            ("тридцать восемь", 38), ("тридцать девять", 39),
            ("сорок один", 41), ("сорок два", 42), ("сорок три", 43),
            ("сорок четыре", 44), ("сорок пять", 45), ("сорок", 40),
        ]:
            for dec_word, dec_val in [("один", 1), ("два", 2), ("три", 3), ("четыре", 4), ("пять", 5), ("шесть", 6), ("семь", 7), ("восемь", 8), ("девять", 9)]:
                lower = lower.replace(f"{t_word} и {dec_word}", f"{t_val}.{dec_val}")
        # Десятичные с уже распознанными цифрами ("43 и 5" -> "43.5", "43 с половиной" -> "43.5")
        lower = re.sub(r'\b(3[4-9]|4[0-6])\s+и\s+([0-9])\b', r'\1.\2', lower)
        lower = re.sub(r'\b(3[4-9]|4[0-6])\s+с\s+половиной\b', r'\1.5', lower)

        tokens = re.findall(r'[а-яё]+|\d+|[^\sа-яё\d]+|\s+', lower)
        out: List[str] = []
        i = 0
        while i < len(tokens):
            tok = tokens[i]
            if tok in RUSSIAN_HUNDREDS or tok in RUSSIAN_TENS or tok in RUSSIAN_UNITS:
                val = 0
                matched = False
                if tok in RUSSIAN_HUNDREDS:
                    val += RUSSIAN_HUNDREDS[tok]
                    matched = True
                    # check space + tens/units
                    if i + 2 < len(tokens) and tokens[i+1].isspace():
                        nxt = tokens[i+2]
                        if nxt in RUSSIAN_TENS:
                            val += RUSSIAN_TENS[nxt]
                            i += 2
                            if i + 2 < len(tokens) and tokens[i+1].isspace() and tokens[i+2] in RUSSIAN_UNITS:
                                val += RUSSIAN_UNITS[tokens[i+2]]
                                i += 2
                        elif nxt in RUSSIAN_UNITS:
                            val += RUSSIAN_UNITS[nxt]
                            i += 2
                elif tok in RUSSIAN_TENS:
                    val += RUSSIAN_TENS[tok]
                    matched = True
                    if i + 2 < len(tokens) and tokens[i+1].isspace() and tokens[i+2] in RUSSIAN_UNITS:
                        val += RUSSIAN_UNITS[tokens[i+2]]
                        i += 2
                elif tok in RUSSIAN_UNITS:
                    val += RUSSIAN_UNITS[tok]
                    matched = True
                if matched:
                    out.append(str(val))
                    i += 1
                    continue
            out.append(tok)
            i += 1
        res = "".join(out)
        # Десятичные с уже распознанными/преобразованными цифрами ("43 и 5", "до сорока трех с половиной" -> "43.5")
        res = re.sub(r'\b(3[4-9]|4[0-6])\s+и\s+([0-9])\b', r'\1.\2', res)
        res = re.sub(r'\b(3[4-9]|4[0-6])\s+с\s+половиной\b', r'\1.5', res)
        return res

    @classmethod
    def _extract_address(cls, text: str) -> Dict[str, Optional[str]]:
        lower = text.lower()
        # Порядковые числительные -> цифры (для "третий подъезд, пятый этаж")
        ordinals = {
            "первый": "1", "первом": "1", "второй": "2", "втором": "2",
            "третий": "3", "третьем": "3", "четвертый": "4", "четвертом": "4",
            "пятый": "5", "пятом": "5", "шестой": "6", "шестом": "6",
            "седьмой": "7", "седьмом": "7", "восьмой": "8", "восьмом": "8",
            "девятый": "9", "девятом": "9", "десятый": "10", "десятом": "10"
        }
        for ow, od in ordinals.items():
            lower = re.sub(rf'\b{ow}\b', od, lower)

        address = None
        entrance = None
        floor = None
        apartment = None
        intercom = None

        street_matches = list(re.finditer(
            r'(?:ул\.?|улица|пр-т|проспект|пер\.?|переулок|бульвар|б-р|шоссе|набережная|тракт|мкр\.?|микрорайон)\s+([а-яё0-9\-]+(?:\s+[а-яё0-9\-]+)?)(?:[,\s]+(?:д\.?|дом)?\s*(\d+[а-яё]?(?:[/\-]\d+)?))?(?:[,\s]+(?:корп\.?|корпус|стр\.?)\s*(\d+[а-яё]?))?',
            lower
        ))
        if street_matches:
            street_raw = street_matches[-1].group(0).strip(" ,.")
            street_raw = re.split(r'\b(?:кв|квартира|подъезд|этаж|домофон)\b', street_raw, flags=re.IGNORECASE)[0].strip(" ,.")
        else:
            # Без слова "улица": напр. "Ленина 42 квартира 87" или "Энергетиков 15"
            bare_matches = list(re.finditer(
                r'\b([а-яё]{4,}(?:а|о|ова|ева|ина|ына|ого|ой|их|ых|ети|ии|ры|ия))\s+(?:д\.?\s*|дом\s*)?(\d{1,3}[а-яё]?)\b(?=\s*(?:,|кв|квартира|подъезд|этаж|корп|$))',
                lower
            ))
            street_raw = bare_matches[-1].group(0).strip(" ,.") if bare_matches else None

        if street_raw:
            # Аккуратная капитализация слов улицы (кроме служебных)
            skip_cap = {"улица", "ул", "проспект", "пр-т", "бульвар", "б-р", "переулок", "пер", "дом", "д", "корпус", "корп", "стр"}
            parts = street_raw.split()
            titled = [
                (w.capitalize() if (idx == 0 or w not in skip_cap) else w)
                for idx, w in enumerate(parts)
            ]
            address = " ".join(titled)

        apt_matches = list(re.finditer(r'(?:кв\.?|квартира)\s*(\d+)', lower))
        if apt_matches:
            apartment = apt_matches[-1].group(1)

        ent_matches = list(re.finditer(r'(?:под\.?|подъезд)\s*(\d+)', lower)) + list(re.finditer(r'\b(\d+)\s*(?:под\.?|подъезд)\b', lower))
        if ent_matches:
            ent_matches.sort(key=lambda m: m.start())
            entrance = ent_matches[-1].group(1)

        fl_matches = list(re.finditer(r'(?:эт\.?|этаж)\s*(\d+)', lower)) + list(re.finditer(r'\b(\d+)\s*(?:эт\.?|этаж)\b', lower))
        if fl_matches:
            fl_matches.sort(key=lambda m: m.start())
            floor = fl_matches[-1].group(1)

        int_matches = list(re.finditer(r'(?:домофон|код)\s*([0-9а-яё*#]+)', lower))
        if int_matches:
            intercom = int_matches[-1].group(1).upper()

        return {
            "address": address, "entrance": entrance,
            "floor": floor, "apartment": apartment, "intercom": intercom
        }

    @classmethod
    def _extract_patient(cls, norm_text: str) -> Dict[str, Optional[str]]:
        age = None
        gender = None
        name = None

        age_matches = list(re.finditer(r'(\d{1,3})\s*(?:год[а]?|лет|мес[а-я]*)', norm_text))
        if age_matches:
            age = age_matches[-1].group(0)

        last_gender_pos = -1
        for kw_list, g_val in [
            (["мужчин", "муж ", "мужу", "дедушк", "отец", "отцу", "пап", "мальчик", "сын", "парень", "деду"], "Мужской"),
            (["женщин", "жен ", "жене", "бабушк", "мать", "матер", "мам", "девочк", "дочь", "девушк", "беремен"], "Женский"),
            (["ребен", "малыш", "младен", "дочк", "сыноч"], "Ребенок"),
        ]:
            for w in kw_list:
                pos = norm_text.rfind(w)
                if pos > last_gender_pos:
                    last_gender_pos = pos
                    gender = g_val

        name_matches = list(re.finditer(r'(?:зовут|пациент)\s+([а-яё]{2,}(?:\s+[а-яё]{2,})?)', norm_text))
        if name_matches:
            cand = name_matches[-1].group(1).strip()
            stop_words = {"его", "ее", "её", "меня", "нас", "больного", "пациента"}
            tokens = [t for t in cand.split() if t not in stop_words and not t.endswith(("лет", "год", "года"))]
            if tokens:
                name = " ".join(tokens).title()

        return {"age": age, "gender": gender, "name": name}

    @classmethod
    def _extract_vitals(cls, norm_text: str) -> Tuple[VitalSigns, Dict[str, Any]]:
        vitals = VitalSigns()
        meta: Dict[str, Any] = {"sys_bp": None, "temp_val": None, "pulse_val": None, "spo2_val": None}

        # АД: "210 на 110", "давление 80/40" — берем последнее названное значение
        for bp_match in re.finditer(r'(\d{2,3})\s*(?:на|/)\s*(\d{2,3})', norm_text):
            sys_v = int(bp_match.group(1))
            dia_v = int(bp_match.group(2))
            if 50 <= sys_v <= 290 and 20 <= dia_v <= 180:
                vitals.bp = f"{sys_v}/{dia_v} мм рт.ст."
                meta["sys_bp"] = sys_v

        # Пульс / ЧСС — берем последнее значение
        for pulse_match in re.finditer(r'(?:пульс|чсс|сердцебиение)[^\d]{0,12}(\d{2,3})', norm_text):
            pv = int(pulse_match.group(1))
            if 25 <= pv <= 240:
                vitals.pulse = f"{pv} уд/мин"
                meta["pulse_val"] = pv

        # Температура (поддержка значений до 46 °C; приоритет явному контексту температуры и последнему названному значению)
        explicit_temps = [
            m for m in (
                list(re.finditer(r'(?:температур\w*|жар|лихорад\w*|градус\w*|поднялась)\D{0,22}(\d{2}(?:[.,]\d)?)', norm_text))
                + list(re.finditer(r'(\d{2}(?:[.,]\d)?)\s*(?:градус\w*|°\s*c\b|°)', norm_text))
            )
        ]
        explicit_temps.sort(key=lambda m: m.start())
        temp_vals = [m.group(1) for m in explicit_temps]
        if not temp_vals and any(w in norm_text for w in ["температур", "жар", "лихорад", "градус"]):
            temp_vals = re.findall(r'\b(\d{2}(?:[.,]\d)?)\b', norm_text)
        for m_str in temp_vals:
            try:
                t_num = float(m_str.replace(',', '.'))
                if 30.0 <= t_num <= 46.0:
                    t_disp = f"{int(t_num)}" if t_num.is_integer() else f"{t_num}"
                    vitals.temperature = f"{t_disp} °C"
                    meta["temp_val"] = t_num
            except ValueError:
                pass
        if not vitals.temperature and any(w in norm_text for w in ["высокая температур", "очень горяч", "сильный жар", "высокий жар", "горит вес"]):
            vitals.temperature = "Высокая"

        # SpO2
        for spo2_match in re.finditer(r'(?:сатурац|spo2|кислород)[^\d]{0,10}(\d{2,3})', norm_text):
            sv = int(spo2_match.group(1))
            if 40 <= sv <= 100:
                vitals.spo2 = f"{sv}%"
                meta["spo2_val"] = sv

        # Глюкоза
        gluc_matches = list(re.finditer(r'(?:сахар|глюкоз)[^\d]{0,12}(\d{1,2}(?:[.,]\d)?)', norm_text))
        if gluc_matches:
            vitals.glucose = f"{gluc_matches[-1].group(1).replace(',', '.')} ммоль/л"

        # Сознание — приоритет последнему упомянутому состоянию
        last_c_pos = -1
        for cw_list, c_val in [
            (["без сознан", "не просыпа", "в коме", "потерял сознан", "не реагирует"], "Без сознания / Кома"),
            (["спутан", "бред", "заторможен", "вялый", "еле говорит"], "Оглушение / Спутанное"),
            (["в сознан", "разговаривает", "отвечает", "улыбается", "говорит четко"], "Ясное (ШКГ 15)"),
        ]:
            for w in cw_list:
                pos = norm_text.rfind(w)
                if pos > last_c_pos:
                    last_c_pos = pos
                    vitals.consciousness = c_val

        return vitals, meta

    @classmethod
    def _dynamic_clinical_parser(cls, full_text: str, dialogue: List[DialogueTurn]) -> Dict[str, Any]:
        # Clinical evidence should come from the caller's statements, not the
        # dispatcher's protocol questions (which commonly contain emergency keywords).
        caller_text = " ".join(t.text for t in dialogue if t.speaker == SpeakerRole.CALLER)
        norm = cls._normalize_spoken_numbers(caller_text or full_text)
        addr = cls._extract_address(norm)
        pat = cls._extract_patient(norm)
        phone = cls._extract_phone(norm)
        vitals, v_meta = cls._extract_vitals(norm)

        # Сбор симптомов
        symptoms: List[str] = []
        symptom_map = [
            (["боль в груд", "давит в груд", "жжет за груд", "болит сердц", "за грудин", "сжимает груд", "печет в груд"], "Боль за грудиной"),
            (["в левую руку", "отдает в руку", "руку отняло", "в лопатку", "в челюсть", "в плечо"], "Иррадиация боли"),
            (["холодный пот", "в поту", "липкий пот", "от пота", "мокрый", "синеет", "посинел", "бледн"], "Холодный пот / Цианоз"),
            (["задыха", "не дыш", "одышк", "не хватает воздуха", "дышать тяжело", "тяжело дышать", "удушь", "хрипит", "свист", "лающий кашел"], "Одышка / Удушье"),
            (["не дышит вообще", "нет пульса", "остановка сердца", "клиническая смерть"], "Остановка дыхания/сердца"),
            (["без сознан", "потерял сознан", "не просыпается", "упал в обморок", "коме"], "Нарушение сознания"),
            (["судорог", "трясет", "припадок", "эпилепс", "закатил глаза", "пена изо рта"], "Судорожный синдром"),
            (["отек лиц", "отек губ", "распух язык", "отек горл", "осип голос"], "Отёк Квинке / Стридор"),
            (["аллерг", "крапивниц", "укус ос", "сып"], "Аллергическая реакция / Крапивница"),
            (["перекосил", "асимметр", "речь невнятная", "заплетает", "отнялась рука", "отнялась нога", "онемел", "инсульт"], "Очаговая неврология (FAST+)"),
            (["рвота кров", "кофейной гущ", "черный стул", "мелена"], "Признаки ЖКК"),
            (["дтп", "сбила машина", "упал с высот", "ножев", "открытый перелом", "хлещет кровь", "кровь фонтаном", "кровотечен"], "Травма / Кровотечение"),
            (["сахар", "диабет", "инсулин", "запах ацетона", "гипогликем"], "Дисгликемия / Диабет"),
            (["отравил", "выпил таблет", "угарн", "передоз", "химикат"], "Интоксикация / Отравление"),
            (["беремен", "схватк", "отошли воды", "рожает"], "Акушерский статус"),
            (["острый живот", "болит живот", "рези в живот", "режущая боль в живот", "боль в живот", "живот болит", "живот тверд", "опоясывающ"], "Абдоминальный синдром"),
            (["пульс", "сердцебиен", "перебои в сердц", "тахикард", "трепыха"], "Нарушение ритма"),
            (["поясниц", "почечн", "не может помочиться", "кровь в моче"], "Урологический синдром"),
            (["давление", "гипертон", "криз", "тонометр"], f"АД {vitals.bp}" if vitals.bp else "Повышенное АД"),
            (["болит голова", "голова болит", "раскалывается", "затылок", "кружится голова"], "Цефалгия / Головокружение"),
            (["тошнит", "рвота", "тошнота"], "Тошнота / Рвота"),
            (["температур", "жар", "морозит", "озноб"], f"Температура {vitals.temperature}" if vitals.temperature else "Лихорадка"),
            (["горло", "кашел", "насморк", "нос залож", "слабость"], "Катаральные явления")
        ]

        for keywords, label in symptom_map:
            if any(k in norm for k in keywords) and label not in symptoms:
                symptoms.append(label)

        # Детектирование красных флагов
        red_flags: List[str] = []
        if any(w in norm for w in ["не дышит", "остановка сердца", "нет пульса"]):
            red_flags.append("Отсутствие дыхания / пульса")
        if any(w in norm for w in ["без сознан", "не просыпа", "в коме"]):
            red_flags.append("Угнетение сознания")
        if any(w in norm for w in ["синеет", "посинел", "задыха", "удушь", "распух язык", "осип"]):
            red_flags.append("Угроза асфиксии / ДН")
        if v_meta["sys_bp"] and v_meta["sys_bp"] <= 85:
            red_flags.append(f"Гипотензия / Шок (АД {vitals.bp})")
        if v_meta["spo2_val"] and v_meta["spo2_val"] <= 91:
            red_flags.append(f"Гипоксемия (SpO2 {vitals.spo2})")
        if any(w in norm for w in ["хлещет кровь", "кровь фонтаном", "кофейной гущ", "рвота кров"]):
            red_flags.append("Активное кровотечение")
        if any(w in norm for w in ["перекосил", "отнялась рука", "речь невнятная"]):
            red_flags.append("Положительный FAST-тест")
        if any(w in norm for w in ["холодный пот", "давит в груд", "жжет за груд"]):
            red_flags.append("Ангинозный статус")

        # Классификация протокола (от наиболее жизнеугрожающих к легким)
        proto_key: Optional[str] = None

        if any(w in norm for w in ["не дышит", "остановка сердца", "нет пульса", "клиническая смерть"]):
            proto_key = "cardiac_arrest"
        elif any(w in norm for w in ["отек горл", "распух язык", "отек губ", "осип", "крапивниц", "укус ос", "анафилак", "аллергическая реакц"]) and any(w in norm for w in ["задыха", "отек", "давлен", "упал", "осип", "язык"]):
            proto_key = "anaphylaxis"
        elif any(w in norm for w in ["дтп", "сбила машина", "упал с высот", "ножев", "открытый перелом", "хлещет кровь", "кровь фонтаном"]):
            proto_key = "polytrauma_bleeding"
        elif any(w in norm for w in ["инсульт", "перекосил", "асимметр", "речь невнятная", "заплетается язык", "отнялась рука", "отнялась нога"]):
            proto_key = "stroke_fast"
        elif any(w in norm for w in ["груд", "сердц", "инфаркт", "за грудин"]) and (
            any(w in norm for w in ["давит", "жжет", "сжимает", "печет", "пот", "руку", "лопатку", "задыха", "синеет"])
        ):
            proto_key = "acs_mi"
        elif any(w in norm for w in ["тромбоэмбол", "тэла", "кровохаркан"]) or (
            any(w in norm for w in ["после операц", "отек ног", "перелом"]) and any(w in norm for w in ["одышк", "задыха"])
        ):
            proto_key = "pe_embolism"
        elif any(w in norm for w in ["рвота кров", "кофейной гущ", "черный стул", "мелена"]):
            proto_key = "gi_bleeding"
        elif any(w in norm for w in ["судорог", "эпилепс", "припадок", "трясет всего", "пена изо рта"]):
            proto_key = "seizures_epistatus"
        elif any(w in norm for w in ["беремен", "схватк", "отошли воды", "рожает", "роды"]):
            proto_key = "obstetric_emergency"
        elif any(w in norm for w in ["отравил", "выпил таблет", "угарн", "передоз"]):
            proto_key = "poisoning_overdose"
        elif any(w in norm for w in ["сахар", "диабет", "инсулин", "гипогликем", "ацетон"]) and (
            any(w in norm for w in ["без сознан", "спутан", "трясет", "плохо", "упал", "низкий"])
        ):
            proto_key = "hypoglycemia_coma"
        elif any(w in norm for w in ["задыха", "удушь", "синеет", "не хватает воздуха", "лающий кашел", "астм", "стеноз"]):
            proto_key = "respiratory_distress"
        elif any(w in norm for w in ["без сознан", "потерял сознан", "в коме", "не просыпается"]):
            proto_key = "cardiac_arrest"
        elif ("живот" in norm and any(w in norm for w in ["бол", "реж", "рез", "колет", "схват", "тверд", "опояс", "тошн", "рвот"])):
            proto_key = "acute_abdomen"
        elif any(w in norm for w in ["перебои в сердц", "аритм", "тахикард", "пульс 1", "пульс 2", "трепыха"]) or (v_meta["pulse_val"] and (v_meta["pulse_val"] >= 135 or v_meta["pulse_val"] <= 45)):
            proto_key = "arrhythmia"
        elif (v_meta["sys_bp"] and v_meta["sys_bp"] >= 165) or ("давление" in norm and any(w in norm for w in ["тошнит", "голова", "криз", "затылок", "кружит"])):
            proto_key = "hypertensive_crisis"
        elif any(w in norm for w in ["почечн", "поясниц", "не может помочиться", "камни в почк"]):
            proto_key = "renal_colic"
        elif any(w in norm for w in ["аллерг", "крапивниц", "отек губ", "отек лиц", "укус ос"]):
            proto_key = "allergic_reaction"
        elif any(w in norm for w in ["ожог", "ошпарил", "кипятк", "обварил", "глаз", "укус", "укусил", "утонул", "удар ток", "обморож"]):
            proto_key = None  # Передаём напрямую в открытый/расширенный классификатор МКБ-10
        elif any(w in norm for w in ["груд", "сердц", "за грудин"]) and not any(w in norm for w in ["ожог", "кипятк", "ушиб", "царап"]):
            proto_key = "chest_pain_angina"
        elif (v_meta["temp_val"] and v_meta["temp_val"] >= 38.5) or ("39" in norm or "40" in norm):
            proto_key = "high_fever_pediatric_or_severe"
        elif any(w in norm for w in ["горло", "кашел", "насморк", "нос залож", "орви", "простуд", "температур", "озноб", "слабость"]):
            proto_key = "mild_ari"
        elif len(symptoms) > 0:
            proto_key = "general_urgent"

        # ── Расширенная открытая классификация МКБ-10 (без ограничения списком из 21 профиля) ──
        caller_only_text = cls._normalize_spoken_numbers(" ".join(t.text for t in dialogue if t.speaker == SpeakerRole.CALLER))
        disp_only_text = " ".join(t.text.lower() for t in dialogue if t.speaker == SpeakerRole.DISPATCHER)
        if proto_key in (None, "general_urgent", "mild_ari"):
            ext_proto = cls._match_extended_or_open_diagnosis(norm, caller_only_text, disp_only_text, addr, pat, vitals, v_meta, symptoms, red_flags)
            if ext_proto is not None:
                return ext_proto

        if proto_key and proto_key in CLINICAL_PROTOCOLS:
            p = CLINICAL_PROTOCOLS[proto_key]
            disp_only_text = " ".join(t.text.lower() for t in dialogue if t.speaker == SpeakerRole.DISPATCHER)
            caller_only_text = cls._normalize_spoken_numbers(" ".join(t.text for t in dialogue if t.speaker == SpeakerRole.CALLER))
            instr_given = any(w in disp_only_text for w in [
                "аспирин", "нитроглицерин", "окно", "на бок", "приподн", "не давайте",
                "жгут", "не двига", "улож", "сальбутамол", "эпипен", "капотен",
                "не гре", "покой", "массаж сердца", "прижмите", "питье", "жидкост", "поликлиник"
            ])
            # Динамический индивидуальный чек-лист под конкретную патологию
            checklist = cls._build_protocol_checklist(
                proto_key, norm, disp_only_text, caller_only_text,
                addr, pat, vitals, symptoms, p, instr_given
            )
            # Фильтруем уже закрытые в диалоге вопросы протокола
            filtered_questions: List[str] = []
            for q in p["next_questions"]:
                ql = q.lower()
                if "руку" in ql and any(w in norm for w in ["в руку", "левую руку", "руку отняло"]):
                    continue
                if "сознании" in ql and vitals.consciousness:
                    continue
                if "синюшность" in ql and any(w in norm for w in ["синеет", "посинел"]):
                    continue
                if "улыбка" in ql and any(w in norm for w in ["улыба", "перекосил", "симметрич"]):
                    continue
                if "нитроглицерин" in ql and any(w in norm for w in ["нитроглицерин", "аспирин"]):
                    continue
                if ("во сколько" in ql or "сколько минут" in ql) and re.search(r'(?:назад|начал|длится)', caller_only_text):
                    continue
                if "где именно локализуется" in ql and any(w in caller_only_text for w in ["справа", "слева", "внизу", "вверху", "под ложечк", "опоясыв"]):
                    continue
                if "какие препараты" in ql and any(w in caller_only_text for w in ["выпил", "принял", "дала", "капотен", "моксонидин", "таблет"]):
                    continue
                if "температура" in ql and vitals.temperature:
                    continue
                filtered_questions.append(q)

            if not addr["address"]:
                filtered_questions.insert(0, "«Уточните точный адрес, подъезд, этаж и код домофона?»")
            if not pat["age"]:
                filtered_questions.append("«Укажите точный возраст и пол пациента?»")

            return {
                "triage": {
                    "level": p["level"].value,
                    "color": p["level"].value.lower(),
                    "title": p["title"],
                    "protocol_code": p["protocol_code"],
                    "icd10": p["icd10"],
                    "risk_score": min(100, p["risk_score"] + (len(red_flags) * 2)),
                    "target_arrival_minutes": p["target_arrival_minutes"],
                    "xai_reason": p["xai_reason"],
                    "recommended_brigade": p["recommended_brigade"],
                    "differential_diagnosis": p["differential_diagnosis"],
                    "red_flags": red_flags,
                    "pre_arrival_instructions": p["pre_arrival"]
                },
                "vitals": vitals,
                "facts": {
                    "patient_name": pat["name"],
                    "patient_age": pat["age"],
                    "patient_gender": pat["gender"],
                    "caller_phone": phone,
                    "address": addr["address"],
                    "entrance": addr["entrance"],
                    "floor": addr["floor"],
                    "apartment": addr["apartment"],
                    "intercom_code": addr["intercom"],
                    "chief_complaint": ", ".join(symptoms) if symptoms else p["title"],
                    "symptoms": symptoms
                },
                "checklist": checklist,
                "next_questions": filtered_questions[:3] or ["«Все ключевые пункты протокола уточнены — направляйте бригаду (F2).»"]
            }

        # Начальное состояние
        return {
            "triage": {
                "level": "GREEN",
                "color": "green",
                "title": "ОЖИДАНИЕ ДАННЫХ ВЫЗОВА",
                "protocol_code": "СМП-ДИСПЕТЧЕР-00",
                "icd10": "—",
                "risk_score": 10,
                "target_arrival_minutes": 120,
                "xai_reason": "Идет первичный сбор жалоб, витальных параметров и адресных данных в живом диалоге.",
                "recommended_brigade": "Определяется автоматически...",
                "differential_diagnosis": [],
                "red_flags": [],
                "pre_arrival_instructions": [
                    "Установите контакт с заявителем и зафиксируйте точный адрес вызова.",
                    "В первые 15 секунд оцените сознание и самостоятельное дыхание пациента."
                ]
            },
            "vitals": vitals,
            "facts": {
                "patient_name": pat["name"],
                "patient_age": pat["age"],
                "patient_gender": pat["gender"],
                "caller_phone": phone,
                "address": addr["address"],
                "entrance": addr["entrance"],
                "floor": addr["floor"],
                "apartment": addr["apartment"],
                "intercom_code": addr["intercom"],
                "chief_complaint": "Первичный опрос заявителя...",
                "symptoms": []
            },
            "checklist": [
                {"id": "c1", "text": "Уточнить точный адрес вызова (улица, дом, кв.)", "checked": bool(addr["address"]), "extracted_answer": addr["address"]},
                {"id": "c2", "text": "Уточнить возраст, пол и телефон заявителя", "checked": bool(pat["age"] or phone), "extracted_answer": " · ".join(filter(None, [pat["age"], phone])) or None},
                {"id": "c3", "text": "Выяснить главную жалобу, сознание и дыхание", "checked": False, "extracted_answer": None}
            ],
            "next_questions": [
                "«Скорая помощь, назовите точный адрес: улица, дом, квартира?»",
                "«Что случилось, сколько лет больному, он в сознании и дышит?»"
            ]
        }

    @classmethod
    def _match_extended_or_open_diagnosis(
        cls,
        norm: str,
        caller_only_text: str,
        disp_only_text: str,
        addr: Dict[str, Optional[str]],
        pat: Dict[str, Optional[str]],
        vitals: VitalSigns,
        v_meta: Dict[str, Any],
        symptoms: List[str],
        red_flags: List[str]
    ) -> Optional[Dict[str, Any]]:
        """Открытая классификация любых клинических состояний по МКБ-10 (без ограничения фиксированным списком)"""
        if not caller_only_text or len(caller_only_text.strip()) < 6:
            return None

        instr_given = any(w in disp_only_text for w in [
            "не трог", "промой", "охлад", "прижм", "улож", "на бок", "не двиг", "лед", "холод", "повязк", "скор", "бригад", "успокой"
        ])

        # Расширенная таблица клинических синдромов (за пределами базовых 21 профилей)
        extended_rules = [
            (["ожог", "ошпарил", "кипятк", "обварил", "пламен"], "RED" if any(w in norm for w in ["лицо", "дыха", "больш", "ребен", "волдыр", "пузыр"]) else "YELLOW",
             "T30.0", "T30.0", "СМП-КОМБУСТ-21", "ТЕРМИЧЕСКИЙ / ХИМИЧЕСКИЙ ОЖОГ", "Комбустиологическая / Реанимационная" if ("лицо" in norm or "ребен" in norm) else "Травматологическая / Линейная",
             ["Не отрывайте прилипшую одежду, охлаждайте место ожога прохладной водой 15–20 мин.", "Не наносите масло, мази или сметану; накройте чистой сухой тканью."],
             ["«Какова примерная площадь и локализация ожога? Есть ли ожог лица или дыхательных путей?»"]),
            (["утонул", "утоплени", "наглотал", "вытащили из воды"], "RED", "T75.1", "T75.1", "СМП-РЕАНИМ-22", "УТОПЛЕНИЕ / АСПИРАЦИЯ ВОДЫ", "Реанимационная (АиР)",
             ["Очистите полость рта, проверьте дыхание и пульс; при отсутствии — немедленно начните СЛР."],
             ["«Дышит ли пострадавший самостоятельно и находится ли в сознании?»"]),
            (["подавил", "застрял", "инородное тело", "косточк", "не может дышать"], "RED" if any(w in norm for w in ["задыха", "синеет", "не дыш", "кашл"]) else "YELLOW",
             "T17.9", "T17.9", "СМП-ОБСТР-23", "ИНОРОДНОЕ ТЕЛО ДЫХАТЕЛЬНЫХ ПУТЕЙ / ЛОР", "Реанимационная (АиР)" if "задыха" in norm else "Линейная врачебная / ЛОР",
             ["Если человек кашляет — поощряйте кашель; при полном перекрытии дыхания выполните приём Геймлиха (5 толчков в живот)."],
             ["«Пациент может кашлять, говорить или дышать?»"]),
            (["удар ток", "ударило током", "электротравм", "высоким напряж"], "RED", "T75.4", "T75.4", "СМП-ЭЛЕКТР-24", "ЭЛЕКТРОТРАВМА / ПОРАЖЕНИЕ ТОКОМ", "Реанимационная (АиР)",
             ["Убедитесь, что источник тока обесточен! Контролируйте дыхание и ритм сердца до приезда бригады."],
             ["«Источник электричества отключён? Пациент в сознании, дыхание и пульс есть?»"]),
            (["обморож", "замерз", "переохлажд", "гипотерм"], "RED" if any(w in norm for w in ["без сознан", "сонлив", "не шевел"]) else "YELLOW",
             "T68", "T68", "СМП-ТЕРМ-25", "ПЕРЕОХЛАЖДЕНИЕ / ОТМОРОЖЕНИЕ", "Линейная врачебная / Травматологическая",
             ["Перенесите в тёплое помещение, снимите мокрую одежду, согревайте постепенно. Не растирайте снегом!"],
             ["«Как долго человек находился на холоде и какие участки тела побелели/потеряли чувствительность?»"]),
            (["тепловой удар", "солнечный удар", "перегрев", "в бане плохо"], "YELLOW", "T67.0", "T67.0", "СМП-ТЕРМ-26", "ТЕПЛОВОЙ / СОЛНЕЧНЫЙ УДАР", "Линейная врачебная СМП",
             ["Переместите в прохладное место, расстегните одежду, приложите прохладный компресс ко лбу и подмышкам."],
             ["«Есть ли рвота, спутанность сознания или температура выше 39°C?»"]),
            (["геморрагическ", "звездчатая сыпь", "не бледнеет", "менингит", "ригидность затылк", "сепсис"], "RED", "A39.9", "A39.9", "СМП-ИНФЕКЦ-27", "ПОДОЗРЕНИЕ НА МЕНИНГОКОКЦЕМИЮ / СЕПСИС", "Реанимационная / Инфекционная СМП",
             ["Изолируйте пациента, не сбивайте температуру аспирином, фиксируйте динамику сыпи и сознания."],
             ["«Сыпь исчезает при надавливании стеклом? Есть ли сильная головная боль, рвота, светобоязнь?»"]),
            (["пневмоторакс", "проникающее в груд", "свист из раны груд"], "RED", "J93.9", "J93.9", "СМП-ТОРАК-28", "ПНЕВМОТОРАКС / РАНА ГРУДНОЙ КЛЕТКИ", "Реанимационная / Торакальная СМП",
             ["При открытой ране грудной клетки наложите герметичную (окклюзионную) повязку, усадите полусидя."],
             ["«Дыхание резко затруднено? Имеется ли открытое повреждение грудной клетки?»"]),
            (["кровь из нос", "носовое кровотеч", "кровит из носа"], "YELLOW" if v_meta["sys_bp"] or "час" in norm or "не останав" in norm else "GREEN",
             "R04.0", "R04.0", "СМП-ЛОР-29", "НОСОВОЕ КРОВОТЕЧЕНИЕ (ЭПИСТАКСИС)", "Линейная фельдшерская СМП",
             ["Усадите с лёгким наклоном головы ВПЕРЁД (не запрокидывать!), прижмите крылья носа на 10 мин и приложите холод к переносице."],
             ["«Как давно идёт кровь и измеряли ли артериальное давление?»"]),
            (["глаз", "в глаз попа", "ожог глаз", "травма глаз", "не видит глаз"], "YELLOW", "S05.9", "S05.9", "СМП-ОФТАЛЬМ-30", "ТРАВМА / ХИМИЧЕСКИЙ ОЖОГ ГЛАЗА", "Линейная СМП (маршрутизация в офтальмотравму)",
             ["При попадании химии промывайте глаз проточной водой 15 мин от внешнего угла к носу. Не трите глаз!"],
             ["«Это механическая травма или попадание химического вещества? Зрение сохранено?»"]),
            (["укус зме", "укусила змея", "гадюк", "укус собак", "укусила собака", "укус клещ", "укусил"], "RED" if any(w in norm for w in ["зме", "гадюк", "отек", "задыха"]) else "YELLOW",
             "T14.1", "T63.0" if any(w in norm for w in ["зме", "гадюк"]) else "T14.1", "СМП-ТОКС-31", "УКУС ЖИВОТНОГО / ЗМЕИ / НАСЕКОМОГО", "Линейная / Токсикологическая СМП",
             ["Обездвижьте конечность, промойте рану чистой водой; не накладывайте жгут и не прижигайте рану при укусе змеи."],
             ["«Кто именно укусил, как давно и есть ли нарастающий отёк или слабость?»"]),
            (["попытка суицид", "хочет покончить", "порезал вен", "психоз", "галлюцинац", "бред", "агрессив", "буйн"], "RED" if any(w in norm for w in ["вен", "порезал", "кров", "оружи", "выпрыг"]) else "YELLOW",
             "R45.8", "R45.8", "СМП-ПСИХ-32", "ОСТРОЕ ПСИХИЧЕСКОЕ / СУИЦИДАЛЬНОЕ СОСТОЯНИЕ", "Специализированная психиатрическая бригада СМП",
             ["Уберите опасные предметы, разговаривайте спокойно; при наличии порезов прижмите рану повязкой."],
             ["«Пострадавший сейчас в безопасности? Есть ли телесные повреждения или кровотечение?»"]),
            (["паническая атак", "паническ", "страх смерти", "нехватка воздуха от волнен"], "YELLOW", "F41.0", "F41.0", "СМП-ТЕРАП-33", "ВЕГЕТАТИВНЫЙ КРИЗ / ПАНИЧЕСКАЯ АТАКА", "Линейная фельдшерская СМП",
             ["Помогите замедлить дыхание: вдох на 4 счёта, спокойный выдох на 6–8 счётов."],
             ["«Есть ли давящая боль за грудиной или хронические болезни сердца?»"]),
            (["поясниц прострел", "люмбаго", "защемило спин", "радикулит", "не может разогнуться"], "YELLOW", "M54.4", "M54.4", "СМП-НЕВРО-34", "ОСТРАЯ ДОРСАЛГИЯ / КОРЕШКОВЫЙ СИНДРОМ", "Линейная фельдшерская СМП",
             ["Обеспечьте щадящее положение лёжа на ровной поверхности с согнутыми в коленях ногами."],
             ["«Есть ли онемение ног, слабость в стопах или нарушение мочеиспускания?»"]),
            (["болит ухо", "стреляет в ух", "отит"], "GREEN" if not v_meta["temp_val"] or v_meta["temp_val"] < 38.5 else "YELLOW",
             "H66.9", "H66.9", "СМП-ЛОР-35", "ОСТРЫЙ ОТИТ / ОТАЛГИЯ", "Неотложная помощь поликлиники / Линейная",
             ["Не закапывайте спиртовые капли без осмотра врача при подозрении на перфорацию барабанной перепонки."],
             ["«Есть ли выделения из уха и какая температура тела?»"]),
            (["острая задержка мочи", "не могу помочиться", "не ходит в туалет по маленькому"], "YELLOW", "R33", "R33", "СМП-УРО-36", "ОСТРАЯ ЗАДЕРЖКА МОЧЕИСПУСКАНИЯ", "Линейная врачебная СМП",
             ["Не принимайте мочегонные препараты до осмотра врача."],
             ["«Как давно отсутствует мочеиспускание и есть ли распирающая боль внизу живота?»"]),
            (["вывих", "растяжен", "подвернул", "сломал палец", "ушиб", "гематом"], "YELLOW", "T14.3", "T14.3", "СМП-ТРАВМА-37", "ЛОКАЛЬНАЯ ТРАВМА / ВЫВИХ / УШИБ", "Травматологическая / Линейная СМП",
             ["Обездвижьте повреждённый сустав/конечность, приложите холод через ткань, не вправляйте самостоятельно."],
             ["«Есть ли деформация сустава, открытая рана или онемение пальцев?»"]),
            (["флюс", "зубн бол", "раздуло щек", "абсцесс"], "YELLOW", "K04.7", "K04.7", "СМП-ЧЛХ-38", "ПЕРИАПИКАЛЬНЫЙ АБСЦЕСС / ОСТРАЯ ЧЛХ-ПАТОЛОГИЯ", "Линейная СМП / Дежурная стоматология",
             ["Не прикладывайте горячие компрессы к щеке — это ускоряет распространение гнойного процесса."],
             ["«Есть ли температура выше 38°C, затруднение глотания или открывания рта?»"]),
        ]

        for kws, lvl, icd, _dup, pcode, title, brigade, pre_arr, qs in extended_rules:
            if any(k in norm for k in kws):
                eff_lvl = "RED" if red_flags else lvl
                risk = 82 if eff_lvl == "RED" else (55 if eff_lvl == "YELLOW" else 24)
                risk = min(100, risk + len(red_flags) * 3)
                checklist = [
                    {"id": "c1", "text": "Точный адрес, подъезд, этаж и код домофона", "checked": bool(addr["address"]), "extracted_answer": addr["address"]},
                    {"id": "c2", "text": "Возраст, пол и уровень сознания пациента", "checked": bool(pat["age"] or vitals.consciousness), "extracted_answer": " · ".join(filter(None, [pat["age"], vitals.consciousness])) or None},
                    {"id": "c3", "text": f"Детализация синдрома ({icd}): тяжесть и длительность", "checked": True, "extracted_answer": title},
                    {"id": "c4", "text": "Витальные показатели (АД / ЧСС / Темп. / SpO2)", "checked": bool(vitals.bp or vitals.pulse or vitals.temperature or vitals.spo2), "extracted_answer": " · ".join(filter(None, [vitals.bp, vitals.pulse, vitals.temperature, vitals.spo2])) or None},
                    {"id": "c5", "text": "Инструкции первой помощи заявителю", "checked": instr_given, "extracted_answer": "Переданы" if instr_given else None},
                ]
                out_qs = list(qs)
                if not addr["address"]:
                    out_qs.insert(0, "«Уточните точный адрес, подъезд, этаж и код домофона?»")
                if not pat["age"]:
                    out_qs.append("«Укажите точный возраст и пол пациента?»")
                lvl_ru = "КРАСНАЯ" if eff_lvl == "RED" else ("ЖЕЛТАЯ" if eff_lvl == "YELLOW" else "ЗЕЛЕНАЯ")
                return {
                    "triage": {
                        "level": eff_lvl,
                        "color": eff_lvl.lower(),
                        "title": f"{lvl_ru} · {title}",
                        "protocol_code": pcode,
                        "icd10": icd,
                        "risk_score": risk,
                        "target_arrival_minutes": 20 if eff_lvl == "RED" else (90 if eff_lvl == "YELLOW" else 240),
                        "xai_reason": f"Выявлен клинический синдром «{title}» ({icd}) на основании живой речи заявителя.",
                        "recommended_brigade": brigade,
                        "differential_diagnosis": [f"{title} ({icd})"],
                        "red_flags": red_flags,
                        "pre_arrival_instructions": pre_arr,
                    },
                    "vitals": vitals,
                    "facts": {
                        "patient_name": pat["name"], "patient_age": pat["age"], "patient_gender": pat["gender"],
                        "caller_phone": phone if (phone := cls._extract_phone(norm)) else None,
                        "address": addr["address"], "entrance": addr["entrance"], "floor": addr["floor"],
                        "apartment": addr["apartment"], "intercom_code": addr["intercom"],
                        "chief_complaint": ", ".join(symptoms) if symptoms else title,
                        "symptoms": symptoms or [title],
                    },
                    "checklist": checklist,
                    "next_questions": out_qs[:3],
                }

        # ── Универсальный открытый синтез диагноза для ЛЮБЫХ других жалоб ──
        # Очищаем реплику заявителя от приветствий, чтобы выделить суть обращения
        cleaned = re.sub(r'\b(алло|здравствуйте|добрый день|добрый вечер|помогите|срочно|пожалуйста|пришлите скорую|вызовите скорую)\b', '', caller_only_text, flags=re.I)
        cleaned = re.sub(r'\s+', ' ', cleaned).strip(" ,.!?;:-")
        if len(cleaned) < 5:
            return None

        # Если обращение не содержит никаких клинических жалоб (только адрес/цифры), не придумываем диагноз
        clinical_cues = [
            "бол", "кров", "отек", "отёк", "сып", "температур", "рвот", "тошн", "понос", "диаре",
            "кружит", "слабост", "упал", "ударил", "сломал", "порез", "рану", "рана", "жжет", "колет",
            "тянет", "ломит", "кашл", "залож", "одыш", "дыш", "сердц", "давлен", "пульс", "судорог",
            "сознан", "обморок", "плохо", "неме", "зрен", "слух", "ухо", "глаз", "горл", "живот",
            "спин", "ног", "рук", "голов", "зуб", "груд", "гной", "воспал", "аллерг", "чешется", "зуд"
        ]
        if not any(c in norm for c in clinical_cues) and not symptoms and not vitals.bp and not vitals.temperature:
            return None

        # Определение раздела МКБ-10 и профиля бригады по смысловому контексту
        domain_rules = [
            (["сердц", "давлен", "пульс", "груд"], "I51.9", "СМП-КАРДИО-МКБ", "Кардиологический синдром", "Кардиологическая / Линейная бригада СМП"),
            (["голов", "головокруж", "онеме", "память", "сознан", "обморок"], "G93.9", "СМП-НЕВРО-МКБ", "Неврологическая симптоматика", "Неврологическая / Линейная бригада СМП"),
            (["дыш", "кашл", "бронх", "легк", "лёгк", "хрип"], "J98.9", "СМП-ПУЛЬМО-МКБ", "Респираторный синдром", "Линейная врачебная / Пульмонологическая СМП"),
            (["живот", "тошн", "рвот", "понос", "диаре", "желуд", "печен"], "K92.9", "СМП-ГАСТРО-МКБ", "Гастроинтестинальный / Абдоминальный синдром", "Хирургическая / Линейная бригада СМП"),
            (["упал", "удар", "порез", "ран", "перелом", "травм", "гематом"], "T14.9", "СМП-ТРАВМА-МКБ", "Травматологическое обращение", "Травматологическая / Линейная бригада СМП"),
            (["спин", "сустав", "колен", "плеч", "мышц", "шея", "нога", "рука"], "M79.1", "СМП-ОРТО-МКБ", "Скелетно-мышечный болевой синдром", "Линейная фельдшерская СМП"),
            (["сып", "зуд", "красн", "волдыр", "кож"], "L30.9", "СМП-ДЕРМ-МКБ", "Острая дерматологическая реакция", "Линейная СМП / Неотложная помощь"),
            (["глаз", "ух", "нос", "горл", "глот"], "H93.9", "СМП-ЛОР-МКБ", "ЛОР / Офтальмологическое обращение", "Линейная СМП / Поликлиника"),
            (["моч", "почк", "цистит", "кровотеч"], "N39.9", "СМП-УРО-МКБ", "Урогинекологическое обращение", "Линейная врачебная СМП"),
        ]
        icd, pcode, domain_title, brigade = "R68.8", "СМП-УНИВЕРС-01", "Неуточнённый клинический синдром", "Линейная фельдшерская СМП"
        for kws, d_icd, d_code, d_title, d_brig in domain_rules:
            if any(k in norm for k in kws):
                icd, pcode, domain_title, brigade = d_icd, d_code, d_title, d_brig
                break

        severe_words = ["нестерпим", "резк", "сильн", "хлещет", "теряет", "не может", "кровотечен", "гной"]
        eff_lvl = "RED" if red_flags else ("YELLOW" if (any(w in norm for w in severe_words) or (v_meta["temp_val"] and v_meta["temp_val"] >= 38.0)) else "YELLOW")
        risk = 78 if eff_lvl == "RED" else 48
        snippet = cleaned[:72] + ("..." if len(cleaned) > 72 else "")
        lvl_ru = "КРАСНАЯ" if eff_lvl == "RED" else "ЖЕЛТАЯ"

        checklist = [
            {"id": "c1", "text": "Точный адрес, подъезд, этаж и код домофона", "checked": bool(addr["address"]), "extracted_answer": addr["address"]},
            {"id": "c2", "text": "Возраст, пол и уровень сознания пациента", "checked": bool(pat["age"] or vitals.consciousness), "extracted_answer": " · ".join(filter(None, [pat["age"], vitals.consciousness])) or None},
            {"id": "c3", "text": f"Уточнение характера жалобы: {domain_title}", "checked": True, "extracted_answer": snippet},
            {"id": "c4", "text": "Оценка витальных показателей и красных флагов", "checked": bool(vitals.bp or vitals.pulse or vitals.temperature or vitals.spo2), "extracted_answer": " · ".join(filter(None, [vitals.bp, vitals.pulse, vitals.temperature])) or None},
            {"id": "c5", "text": "Рекомендации до приезда бригады / маршрутизация", "checked": instr_given, "extracted_answer": "Переданы" if instr_given else None},
        ]
        out_qs = []
        if not addr["address"]:
            out_qs.append("«Назовите точный адрес, подъезд, этаж и код домофона?»")
        if not pat["age"]:
            out_qs.append("«Сколько лет пациенту, он в сознании и свободно ли дышит?»")
        out_qs.append("«Как давно начались симптомы, усиливаются ли они и какие лекарства уже принимали?»")

        return {
            "triage": {
                "level": eff_lvl,
                "color": eff_lvl.lower(),
                "title": f"{lvl_ru} · {domain_title.upper()}",
                "protocol_code": pcode,
                "icd10": icd,
                "risk_score": risk,
                "target_arrival_minutes": 20 if eff_lvl == "RED" else 90,
                "xai_reason": f"Открытая классификация обращения ({icd}): зафиксированы жалобы «{snippet}».",
                "recommended_brigade": brigade,
                "differential_diagnosis": [f"{domain_title} ({icd})", f"Повод: {snippet}"],
                "red_flags": red_flags,
                "pre_arrival_instructions": [
                    "Обеспечьте пациенту покой и контроль сознания и дыхания до прибытия медработника.",
                    "При резком ухудшении состояния, одышке или потере сознания немедленно сообщите на линию 103."
                ],
            },
            "vitals": vitals,
            "facts": {
                "patient_name": pat["name"], "patient_age": pat["age"], "patient_gender": pat["gender"],
                "caller_phone": cls._extract_phone(norm),
                "address": addr["address"], "entrance": addr["entrance"], "floor": addr["floor"],
                "apartment": addr["apartment"], "intercom_code": addr["intercom"],
                "chief_complaint": snippet,
                "symptoms": symptoms or [domain_title],
            },
            "checklist": checklist,
            "next_questions": out_qs[:3],
        }

    @classmethod
    def _build_protocol_checklist(
        cls,
        proto_key: str,
        norm: str,
        disp_only: str,
        caller_only: str,
        addr: Dict[str, Optional[str]],
        pat: Dict[str, Optional[str]],
        vitals: VitalSigns,
        symptoms: List[str],
        proto: Dict[str, Any],
        instr_given: bool
    ) -> List[Dict[str, Any]]:
        """Формирует уникальный клинический чек-лист под конкретную патологию"""
        base_addr = {"id": "c1", "text": "Точный адрес, подъезд, этаж и код домофона", "checked": bool(addr["address"]), "extracted_answer": addr["address"]}
        base_pat = {"id": "c2", "text": "Возраст, пол и уровень сознания пациента", "checked": bool(pat["age"] or vitals.consciousness), "extracted_answer": " · ".join(filter(None, [pat["age"], vitals.consciousness])) or None}

        if proto_key == "acs_mi":
            return [
                base_addr,
                base_pat,
                {"id": "c3", "text": "Характер и иррадиация боли (рука, лопатка, челюсть)", "checked": any(w in norm for w in ["давит", "жжет", "руку", "лопатку", "челюсть"]), "extracted_answer": "Ангинозная боль" if any(w in norm for w in ["давит", "жжет"]) else None},
                {"id": "c4", "text": "Одышка, холодный пот, измерение АД и пульса", "checked": bool(vitals.bp or vitals.pulse or "пот" in norm or "дыш" in norm), "extracted_answer": " · ".join(filter(None, [vitals.bp, vitals.pulse])) or ("Вегетативные реакции" if "пот" in norm else None)},
                {"id": "c5", "text": "Прием нитроглицерина / аспирина 250 мг и доступ воздуха", "checked": instr_given or any(w in norm for w in ["аспирин", "нитроглицерин"]), "extracted_answer": "Выполнено" if (instr_given or "аспирин" in norm) else None}
            ]
        if proto_key == "stroke_fast":
            return [
                base_addr,
                {"id": "c2", "text": "FAST-тест: асимметрия лица, речь, слабость в конечности", "checked": any(w in norm for w in ["перекосил", "речь", "рука", "нога", "улыб"]), "extracted_answer": "FAST+ подтвержден"},
                {"id": "c3", "text": "Точное время начала симптомов (окно тромболизиса 4.5ч)", "checked": bool(re.search(r'(?:назад|час|минут)', caller_only)), "extracted_answer": "Время уточнено" if re.search(r'(?:назад|час|минут)', caller_only) else None},
                {"id": "c4", "text": "Уровень АД и прием антикоагулянтов", "checked": bool(vitals.bp or "антикоагул" in norm), "extracted_answer": vitals.bp},
                {"id": "c5", "text": "Запрет воды/еды/таблеток (риск аспирации), изголовье 30°", "checked": instr_given, "extracted_answer": "Передано заявителю" if instr_given else None}
            ]
        if proto_key == "anaphylaxis":
            return [
                base_addr,
                {"id": "c2", "text": "Аллерген-триггер и время от контакта", "checked": any(w in norm for w in ["укус", "лекарств", "еда", "пищ", "препарат"]), "extracted_answer": "Триггер установлен" if any(w in norm for w in ["укус", "лекарств"]) else None},
                {"id": "c3", "text": "Отек языка/гортани, осиплость голоса, стридор", "checked": any(w in norm for w in ["язык", "осип", "горл", "задыха"]), "extracted_answer": "Угроза асфиксии"},
                {"id": "c4", "text": "Уровень АД и сатурации SpO2 (признаки шока)", "checked": bool(vitals.bp or vitals.spo2), "extracted_answer": " · ".join(filter(None, [vitals.bp, vitals.spo2])) or None},
                {"id": "c5", "text": "Инструкция по адреналину (ЭпиПен) и укладке с поднятыми ногами", "checked": instr_given or "эпипен" in norm, "extracted_answer": "Выполнено" if (instr_given or "эпипен" in norm) else None}
            ]
        if proto_key == "allergic_reaction":
            return [
                base_addr,
                base_pat,
                {"id": "c3", "text": "Исключить отёк губ/языка, осиплость голоса и затруднение дыхания", "checked": any(w in norm for w in ["дыш", "отек", "осип", "язык"]), "extracted_answer": "Отёка нет" if "нет отека" in norm else None},
                {"id": "c4", "text": "Уточнить аллерген-триггер и время возникновения реакции", "checked": any(w in norm for w in ["укус", "лекарств", "еда", "пищ", "препарат", "назад"]), "extracted_answer": None},
                {"id": "c5", "text": "Прекратить контакт с аллергеном и уточнить приём антигистаминных", "checked": instr_given or any(w in norm for w in ["супрастин", "цетрин", "тавегил", "антигистамин"]), "extracted_answer": "Выполнено" if instr_given else None}
            ]
        if proto_key == "polytrauma_bleeding":
            return [
                base_addr,
                base_pat,
                {"id": "c3", "text": "Механизм травмы и характер кровотечения (артериальное/венозное)", "checked": any(w in norm for w in ["дтп", "сбила", "перелом", "кровь", "ножев"]), "extracted_answer": ", ".join(symptoms[:2])},
                {"id": "c4", "text": "Исключение смещения позвоночника (запрет перемещения)", "checked": any(w in norm for w in ["не двига", "позвоночник"]), "extracted_answer": "Соблюдено" if "не двига" in norm else None},
                {"id": "c5", "text": "Гемостаз: давящая повязка / жгут и фиксация времени", "checked": instr_given or "жгут" in norm, "extracted_answer": "Жгут/повязка" if "жгут" in norm else None}
            ]
        if proto_key == "acute_abdomen":
            return [
                base_addr,
                base_pat,
                {"id": "c3", "text": "Точная локализация боли и напряжение мышц живота", "checked": any(w in norm for w in ["справа", "слева", "внизу", "тверд", "опояс"]), "extracted_answer": "Локализация уточнена" if any(w in norm for w in ["справа", "слева", "внизу"]) else None},
                {"id": "c4", "text": "Тошнота, рвота, температура, задержка стула", "checked": bool(vitals.temperature or "тошн" in norm or "рвот" in norm), "extracted_answer": " · ".join(filter(None, [vitals.temperature, "тошнота" if "тошн" in norm else None])) or None},
                {"id": "c5", "text": "Предупреждение: НЕ давать обезболивающие и не греть живот", "checked": instr_given, "extracted_answer": "Предупрежден" if instr_given else None}
            ]
        if proto_key == "hypertensive_crisis":
            return [
                base_addr,
                base_pat,
                {"id": "c3", "text": "Показатели АД и привычное рабочее давление", "checked": bool(vitals.bp), "extracted_answer": vitals.bp},
                {"id": "c4", "text": "FAST-скрининг (исключение инсульта: улыбка, руки, речь)", "checked": any(w in norm for w in ["улыба", "руки", "речь", "симметрич"]), "extracted_answer": "ОНМК исключен" if any(w in norm for w in ["улыба", "симметрич"]) else None},
                {"id": "c5", "text": "Уточнен прием базисных препаратов и плавное снижение АД", "checked": instr_given or any(w in norm for w in ["капотен", "моксонидин", "таблет"]), "extracted_answer": "Уточнено" if any(w in norm for w in ["капотен", "моксонидин"]) else None}
            ]
        if proto_key == "mild_ari":
            return [
                base_addr,
                base_pat,
                {"id": "c3", "text": "Температура тела и длительность симптомов", "checked": bool(vitals.temperature), "extracted_answer": vitals.temperature},
                {"id": "c4", "text": "Исключение красных флагов (одышка, сыпь, судороги, боль в груди)", "checked": any(w in norm for w in ["дыш", "сып", "судорог"]), "extracted_answer": "Красные флаги исключены" if any(w in norm for w in ["дыш", "сып"]) else None},
                {"id": "c5", "text": "Маршрутизация в неотложную службу поликлиники", "checked": instr_given, "extracted_answer": "Передано в поликлинику" if instr_given else None}
            ]
        return [
            base_addr,
            base_pat,
            {"id": "c3", "text": f"Ключевые симптомы протокола ({proto['icd10']})", "checked": len(symptoms) > 0, "extracted_answer": ", ".join(symptoms[:3]) if symptoms else None},
            {"id": "c4", "text": "Витальные показатели (АД / ЧСС / Темп. / SpO2)", "checked": bool(vitals.bp or vitals.pulse or vitals.temperature or vitals.spo2 or "дыш" in norm), "extracted_answer": " · ".join(filter(None, [vitals.bp, vitals.pulse, vitals.temperature, vitals.spo2])) or None},
            {"id": "c5", "text": "Инструкции первой помощи заявителю", "checked": instr_given, "extracted_answer": "Переданы" if instr_given else None}
        ]
