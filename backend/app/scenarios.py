"""
Pre-defined clinical scenarios for Emergency Medical Dispatch (СМП) simulation.
6 comprehensive clinical cases across RED, YELLOW, and GREEN triage categories.
"""

from typing import Dict, Any
from app.schemas import SpeakerRole, UrgencyLevel

SCENARIOS: Dict[str, Dict[str, Any]] = {
    "scenario_1": {
        "id": "scenario_1",
        "title": "Острый коронарный синдром / Инфаркт миокарда",
        "badge": "КРАСНЫЙ · ОКС",
        "expected_urgency": UrgencyLevel.RED,
        "description": "Мужчина 61 год, давящая загрудинная боль, иррадиация в левую руку, холодный пот. Рост стресса оператора.",
        "dialogue_steps": [
            {
                "id": "s1_r1", "speaker": SpeakerRole.DISPATCHER,
                "text": "Скорая помощь, диспетчер номер четыре, слушаю вас. Говорите точный адрес.",
                "delay_sec": 1.8, "wpm": 128, "stress_score": 25, "jitter": 0.9,
                "stress_note": "Штатный темп приема вызова, спокойная интонация."
            },
            {
                "id": "s1_r2", "speaker": SpeakerRole.CALLER,
                "text": "Здравствуйте! Срочно пришлите скорую! Мужу очень плохо, упал на диван, давит в груди со страшной силой! Он синеет!",
                "delay_sec": 3.5, "wpm": 175, "stress_score": 38, "jitter": 1.2,
                "stress_note": "Заявитель в паническом состоянии. Когнитивная нагрузка на диспетчера возрастает."
            },
            {
                "id": "s1_r3", "speaker": SpeakerRole.DISPATCHER,
                "text": "Успокойтесь, бригаду оформляем прямо сейчас! Назовите улицу, номер дома и квартиру!",
                "delay_sec": 3.0, "wpm": 152, "stress_score": 52, "jitter": 2.1,
                "stress_note": "Ускорение речи диспетчера до 152 сл/мин, эмоциональная концентрация."
            },
            {
                "id": "s1_r4", "speaker": SpeakerRole.CALLER,
                "text": "Проспект Ленина, дом 42, подъезд 3, этаж 5, квартира 87! Домофон 87В! Давление 80 на 50, пульс 124!",
                "delay_sec": 3.5, "wpm": 160, "stress_score": 58, "jitter": 2.3,
                "stress_note": "Адрес и критическая гипотония зафиксированы в карточке."
            },
            {
                "id": "s1_r5", "speaker": SpeakerRole.DISPATCHER,
                "text": "Возраст мужа? Боль отдает в левую руку или под лопатку? В сознании?",
                "delay_sec": 3.5, "wpm": 164, "stress_score": 68, "jitter": 3.4,
                "stress_note": "Следование протоколу ОКС. Увеличение темпа речи."
            },
            {
                "id": "s1_r6", "speaker": SpeakerRole.CALLER,
                "text": "Ему 61 год. В сознании, но руку левую отняло, жжет как огнем за грудиной, весь в холодном поту, задыхается!",
                "delay_sec": 3.8, "wpm": 168, "stress_score": 79, "jitter": 4.2,
                "stress_note": "Критическая симптоматика ОКС. Переход диспетчера в Красную зону стресса."
            },
            {
                "id": "s1_r7", "speaker": SpeakerRole.DISPATCHER,
                "text": "Слушайте меня внимательно! Кардиореанимация выехала экстренно! Расстегните воротник, откройте окно, дайте разжевать полтаблетки аспирина!",
                "delay_sec": 4.0, "wpm": 178, "stress_score": 88, "jitter": 5.1,
                "stress_note": "Внимание! Темп 178 сл/мин, речевой тремор. Сработал индикатор 'Эмоциональный щит'."
            },
            {
                "id": "s1_r8", "speaker": SpeakerRole.CALLER,
                "text": "Дала аспирин разжевать, окно открыла. Встречаем бригаду у подъезда!",
                "delay_sec": 3.0, "wpm": 140, "stress_score": 82, "jitter": 4.5,
                "stress_note": "Карточка передана на пульт БИТ. Рекомендована дыхательная пауза 4-7-8."
            }
        ]
    },

    "scenario_2": {
        "id": "scenario_2",
        "title": "ОНМК / Ишемический инсульт (FAST+)",
        "badge": "КРАСНЫЙ · ОНМК",
        "expected_urgency": UrgencyLevel.RED,
        "description": "Женщина 68 лет, внезапная асимметрия лица, невнятная речь, парез правой руки. Окно тромболизиса.",
        "dialogue_steps": [
            {
                "id": "s2n_r1", "speaker": SpeakerRole.DISPATCHER,
                "text": "Скорая помощь, пост четыре, слушаю вас.",
                "delay_sec": 1.8, "wpm": 122, "stress_score": 22, "jitter": 0.8,
                "stress_note": "Спокойный рабочий фон."
            },
            {
                "id": "s2n_r2", "speaker": SpeakerRole.CALLER,
                "text": "Помогите, у мамы минут 15 назад внезапно перекосило лицо и речь невнятная стала! Правая рука не поднимается вообще!",
                "delay_sec": 3.5, "wpm": 158, "stress_score": 45, "jitter": 1.6,
                "stress_note": "Положительный FAST-тест: высокая вероятность ОНМК."
            },
            {
                "id": "s2n_r3", "speaker": SpeakerRole.DISPATCHER,
                "text": "Похоже на острый инсульт! Назовите точный адрес и возраст мамы!",
                "delay_sec": 3.0, "wpm": 148, "stress_score": 56, "jitter": 2.2,
                "stress_note": "Мобилизация оператора на неврологический протокол."
            },
            {
                "id": "s2n_r4", "speaker": SpeakerRole.CALLER,
                "text": "Улица Нефтяников, дом 19, подъезд 1, этаж 4, квартира 28. Маме 68 лет, давление померили — 190 на 100.",
                "delay_sec": 3.5, "wpm": 150, "stress_score": 61, "jitter": 2.4,
                "stress_note": "Адрес и АД 190/100 занесены в карту 110/у."
            },
            {
                "id": "s2n_r5", "speaker": SpeakerRole.DISPATCHER,
                "text": "Неврологическая реанимация направлена! Уложите ее с приподнятой головой на 30 градусов, воду и таблетки не давайте! Она в сознании?",
                "delay_sec": 4.0, "wpm": 155, "stress_score": 71, "jitter": 3.2,
                "stress_note": "Высокая когнитивная нагрузка: контроль окна тромболизиса и риск аспирации."
            },
            {
                "id": "s2n_r6", "speaker": SpeakerRole.CALLER,
                "text": "Да, в сознании, но говорит с трудом. Положили как вы сказали, таблетки не даем, ждем у домофона.",
                "delay_sec": 3.0, "wpm": 135, "stress_score": 64, "jitter": 2.6,
                "stress_note": "Инструкции выполнены. Стресс снижается."
            }
        ]
    },

    "scenario_3": {
        "id": "scenario_3",
        "title": "Анафилактический шок / Отек Квинке",
        "badge": "КРАСНЫЙ · ШОК",
        "expected_urgency": UrgencyLevel.RED,
        "description": "Женщина 34 года, укус осы, стремительный отек губ и языка, осиплость, АД 75/40.",
        "dialogue_steps": [
            {
                "id": "s3a_r1", "speaker": SpeakerRole.DISPATCHER,
                "text": "Скорая помощь, слушаю вас, назовите адрес!",
                "delay_sec": 1.8, "wpm": 126, "stress_score": 24, "jitter": 0.9,
                "stress_note": "Штатное начало вызова."
            },
            {
                "id": "s3a_r2", "speaker": SpeakerRole.CALLER,
                "text": "У девушки 34 года после укуса осы за 5 минут распух язык и губы, голос осип, покрылась крапивницей и задыхается!",
                "delay_sec": 3.5, "wpm": 170, "stress_score": 55, "jitter": 2.4,
                "stress_note": "Угроза асфиксии и анафилактического шока!"
            },
            {
                "id": "s3a_r3", "speaker": SpeakerRole.DISPATCHER,
                "text": "Реанимация выезжает незамедлительно! Где вы находитесь? Какое давление, в сознании ли?",
                "delay_sec": 3.0, "wpm": 168, "stress_score": 73, "jitter": 3.8,
                "stress_note": "Резкий скачок темпа речи (168 сл/мин) — угроза обструкции дыхательных путей."
            },
            {
                "id": "s3a_r4", "speaker": SpeakerRole.CALLER,
                "text": "Улица Университетская, дом 11, квартира 5, этаж 2. Давление 75 на 40, сатурация 88! Есть автоинжектор адреналина ЭпиПен!",
                "delay_sec": 3.5, "wpm": 162, "stress_score": 81, "jitter": 4.4,
                "stress_note": "Подтвержден шок (АД 75/40, SpO2 88%). Красная зона стресса."
            },
            {
                "id": "s3a_r5", "speaker": SpeakerRole.DISPATCHER,
                "text": "Немедленно вколите ЭпиПен в наружную поверхность бедра прямо через одежду! Уложите с приподнятыми ногами, бригада будет через 6 минут!",
                "delay_sec": 3.5, "wpm": 172, "stress_score": 76, "jitter": 3.9,
                "stress_note": "Четкая команда по жизненным показаниям. Своевременная реанимационная помощь."
            }
        ]
    },

    "scenario_4": {
        "id": "scenario_4",
        "title": "ДТП / Политравма с кровотечением",
        "badge": "КРАСНЫЙ · ТРАВМА",
        "expected_urgency": UrgencyLevel.RED,
        "description": "Мужчина 27 лет, наезд автомобиля, открытый перелом голени, пульсирующее кровотечение.",
        "dialogue_steps": [
            {
                "id": "s4t_r1", "speaker": SpeakerRole.CALLER,
                "text": "Алло, срочно! На проспекте Мира, дом 24 человека сбила машина! Мужчина лет 27, открытый перелом ноги, хлещет кровь алой струей!",
                "delay_sec": 3.0, "wpm": 182, "stress_score": 60, "jitter": 2.5,
                "stress_note": "Экстренный уличный вызов: ДТП, артериальное кровотечение."
            },
            {
                "id": "s4t_r2", "speaker": SpeakerRole.DISPATCHER,
                "text": "Бригада травматологии и реанимации уже отправлена! Он в сознании и дышит? Берите ремень или ткань и туго перетягивайте ногу выше раны!",
                "delay_sec": 3.5, "wpm": 172, "stress_score": 77, "jitter": 4.0,
                "stress_note": "Высокая скорость речи при инструктаже по остановке кровотечения."
            },
            {
                "id": "s4t_r3", "speaker": SpeakerRole.CALLER,
                "text": "В сознании, стонет, бледный весь и в холодном поту. Наложили жгут выше раны, кровь остановилась! Не двигаем его.",
                "delay_sec": 3.5, "wpm": 150, "stress_score": 66, "jitter": 3.0,
                "stress_note": "Гемостаз достигнут, риск травмы позвоночника учтен."
            },
            {
                "id": "s4t_r4", "speaker": SpeakerRole.DISPATCHER,
                "text": "Молодцы! Запишите точное время наложения жгута, укройте его курткой чтобы не замерз, и оставайтесь на связи до приезда реанимобиля.",
                "delay_sec": 3.5, "wpm": 144, "stress_score": 55, "jitter": 2.1,
                "stress_note": "Стабилизация голоса диспетчера после подтверждения гемостаза."
            }
        ]
    },

    "scenario_5": {
        "id": "scenario_5",
        "title": "Гипертонический криз (неосложненный)",
        "badge": "ЖЕЛТЫЙ · НЕОТЛОЖНЫЙ",
        "expected_urgency": UrgencyLevel.YELLOW,
        "description": "Женщина 74 года, подъем АД 210/110, тошнота, головная боль. FAST-тест отрицательный.",
        "dialogue_steps": [
            {
                "id": "s2_r1", "speaker": SpeakerRole.DISPATCHER,
                "text": "Скорая помощь, оператор шесть. Слушаю вас, что случилось?",
                "delay_sec": 1.8, "wpm": 120, "stress_score": 20, "jitter": 0.8,
                "stress_note": "Штатная работа, спокойный голос."
            },
            {
                "id": "s2_r2", "speaker": SpeakerRole.CALLER,
                "text": "Здравствуйте, доктор. У бабушки давление подскочило, тонометр показывает 210 на 110. Голова кружится, тошнит.",
                "delay_sec": 3.2, "wpm": 130, "stress_score": 28, "jitter": 1.0,
                "stress_note": "Заявитель взволнован, речь разборчива."
            },
            {
                "id": "s2_r3", "speaker": SpeakerRole.DISPATCHER,
                "text": "Назовите адрес вызова и возраст бабушки.",
                "delay_sec": 2.5, "wpm": 125, "stress_score": 30, "jitter": 1.1,
                "stress_note": "Сбор паспортной части."
            },
            {
                "id": "s2_r4", "speaker": SpeakerRole.CALLER,
                "text": "Улица Энергетиков, дом 15, корпус 2, квартира 44. Бабушке 74 года, зовут Мария Ивановна.",
                "delay_sec": 3.2, "wpm": 128, "stress_score": 32, "jitter": 1.0,
                "stress_note": "Адрес и ФИО внесены."
            },
            {
                "id": "s2_r5", "speaker": SpeakerRole.DISPATCHER,
                "text": "Лицо симметрично? Улыбнуться может? Руки обе поднимает одинаково, речь внятная?",
                "delay_sec": 3.2, "wpm": 132, "stress_score": 40, "jitter": 1.4,
                "stress_note": "Обязательный FAST-тест на исключение инсульта."
            },
            {
                "id": "s2_r6", "speaker": SpeakerRole.CALLER,
                "text": "Да, проверила — улыбается ровно, обе руки держит уверенно, говорит четко. Просто раскалывается затылок.",
                "delay_sec": 3.5, "wpm": 135, "stress_score": 35, "jitter": 1.1,
                "stress_note": "ОНМК исключен предварительно. Неосложненный криз."
            },
            {
                "id": "s2_r7", "speaker": SpeakerRole.DISPATCHER,
                "text": "Линейная бригада направлена, время прибытия до 2 часов. Приподнимите изголовье, дайте капотен под язык если принимает постоянно.",
                "delay_sec": 3.8, "wpm": 126, "stress_score": 30, "jitter": 1.0,
                "stress_note": "Диспетчер в Зеленой зоне стабильности (30%)."
            }
        ]
    },

    "scenario_6": {
        "id": "scenario_6",
        "title": "ОРВИ / Температура 37.5°C у взрослого",
        "badge": "ЗЕЛЕНЫЙ · АМБУЛАТОРНЫЙ",
        "expected_urgency": UrgencyLevel.GREEN,
        "description": "Мужчина 29 лет, температура 37.5, слабость и насморк, красных флагов нет. Маршрутизация в поликлинику.",
        "dialogue_steps": [
            {
                "id": "s3_r1", "speaker": SpeakerRole.DISPATCHER,
                "text": "Скорая помощь, диспетчер номер четыре, слушаю вас.",
                "delay_sec": 1.8, "wpm": 118, "stress_score": 15, "jitter": 0.7,
                "stress_note": "Штатный режим."
            },
            {
                "id": "s3_r2", "speaker": SpeakerRole.CALLER,
                "text": "Алло, здравствуйте. У меня температура 37.5, небольшая слабость и нос заложен. Можно бригаду вызвать?",
                "delay_sec": 3.2, "wpm": 122, "stress_score": 18, "jitter": 0.8,
                "stress_note": "Амбулаторный повод ОРВИ."
            },
            {
                "id": "s3_r3", "speaker": SpeakerRole.DISPATCHER,
                "text": "Сколько вам полных лет? Затруднения дыхания, сыпи, боли в груди нет?",
                "delay_sec": 2.8, "wpm": 120, "stress_score": 20, "jitter": 0.7,
                "stress_note": "Скрининг красных флагов."
            },
            {
                "id": "s3_r4", "speaker": SpeakerRole.CALLER,
                "text": "Мне 29 лет. Дышу абсолютно нормально, просто морозит и горло першит.",
                "delay_sec": 2.8, "wpm": 120, "stress_score": 18, "jitter": 0.7,
                "stress_note": "Угрожающих симптомов нет."
            },
            {
                "id": "s3_r5", "speaker": SpeakerRole.CALLER,
                "text": "Адрес: улица Мира, дом 8, квартира 12.",
                "delay_sec": 2.5, "wpm": 115, "stress_score": 17, "jitter": 0.6,
                "stress_note": "Адрес зафиксирован."
            },
            {
                "id": "s3_r6", "speaker": SpeakerRole.DISPATCHER,
                "text": "Вызов передан в неотложную службу вашей поликлиники, врач подойдет сегодня. Пейте больше теплой жидкости.",
                "delay_sec": 3.5, "wpm": 122, "stress_score": 16, "jitter": 0.6,
                "stress_note": "Корректная разгрузка бригад СМП. Стресс минимальный (16%)."
            }
        ]
    }
}
