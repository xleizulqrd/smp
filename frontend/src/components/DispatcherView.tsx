import React, { useState, useEffect, useRef } from 'react';
import { CallCard, DialogueTurn, StressMetric, ScenarioMeta } from '../types';
import { EmotionalShieldWidget } from './EmotionalShieldWidget';

interface DispatcherViewProps {
  dispatcherId: string;
  callCard?: CallCard;
  stress?: StressMetric;
  transcript: DialogueTurn[];
  onStartScenario: (scenarioId: string) => void;
  onStopScenario: () => void;
  isSimulating: boolean;
  activeScenarioId?: string;
  onToggleChecklist: (itemId: string) => void;
}

export const DispatcherView: React.FC<DispatcherViewProps> = ({
  dispatcherId,
  callCard,
  stress,
  transcript,
  onStartScenario,
  onStopScenario,
  isSimulating,
  activeScenarioId,
  onToggleChecklist
}) => {
  const transcriptBottomRef = useRef<HTMLDivElement>(null);
  const transcriptScrollRef = useRef<HTMLDivElement>(null);
  const [isTranscriptPinned, setIsTranscriptPinned] = useState(true);

  useEffect(() => {
    if (isTranscriptPinned && transcriptScrollRef.current) {
      transcriptScrollRef.current.scrollTop = transcriptScrollRef.current.scrollHeight;
    }
  }, [transcript, isTranscriptPinned]);

  const handleTranscriptScroll = (e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    setIsTranscriptPinned(el.scrollHeight - el.scrollTop - el.clientHeight < 36);
  };

  const triage = callCard?.triage;
  const isRed = triage?.level === 'RED';
  const isYellow = triage?.level === 'YELLOW';
  const checklistDone = callCard?.checklist ? callCard.checklist.filter((c) => c.checked).length : 0;
  const checklistTotal = callCard?.checklist ? callCard.checklist.length : 0;

  return (
    <div className="flex-1 p-4 lg:p-6 bg-[#F1F1F8] text-[#22223A] space-y-5">

      {/* Заголовок рабочего места */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-[#22223A]">Рабочее место</h1>
          <p className="text-xs text-[#747B94]">Пост {dispatcherId} · Голосовой триаж и форма 110/у</p>
        </div>
        {isSimulating && (
          <span className="pulse-chip pulse-chip--urgent text-xs">
            ● ИДЁТ ВЫЗОВ
          </span>
        )}
      </div>

      {/* Верхняя строка из 4 KPI-карточек (по композиции референса) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <div className="pulse-card p-4 flex items-center justify-between">
          <div>
            <div className="text-xs text-[#747B94] font-medium">Категория срочности</div>
            <div className={`text-lg font-bold mt-1 ${
              isRed ? 'text-[#A33148]' : isYellow ? 'text-[#80520C]' : 'text-[#087E8D]'
            }`}>
              {triage?.protocol_code || 'СМП-СТАНДАРТ'}
            </div>
            <div className="text-xs text-[#747B94] mt-0.5 tabular">
              Доезд до {triage?.target_arrival_minutes || 20} мин
            </div>
          </div>
          <span className={`pulse-chip text-xs ${isRed ? 'pulse-chip--urgent' : isYellow ? 'pulse-chip--warning' : 'pulse-chip--success'}`}>
            {triage?.level || 'БАЗОВЫЙ'}
          </span>
        </div>

        <div className="pulse-card p-4 flex items-center justify-between">
          <div>
            <div className="text-xs text-[#747B94] font-medium">Протокол опроса</div>
            <div className="text-2xl font-bold tabular mt-1 text-[#22223A]">
              {checklistDone} / {checklistTotal}
            </div>
            <div className="text-xs text-[#747B94] mt-0.5">Маркеры формы 110/у</div>
          </div>
          <span className="pulse-chip pulse-chip--neutral text-xs tabular">
            {transcript.length} репл.
          </span>
        </div>

        <div className="pulse-card p-4 flex items-center justify-between">
          <div>
            <div className="text-xs text-[#747B94] font-medium">Рекомендованная бригада</div>
            <div className="text-sm font-bold mt-1 text-[#22223A]">
              {triage?.recommended_brigade || 'Линейная фельдшерская'}
            </div>
            <div className="text-xs text-[#747B94] mt-0.5">По данным триажа</div>
          </div>
        </div>

        <div className="pulse-card p-4 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <div className="w-9 h-9 rounded-full bg-[#E5F7FA] text-[#0C6C87] font-bold text-xs flex items-center justify-center">
              ДП
            </div>
            <div>
              <div className="text-xs text-[#747B94] font-medium">Текущий оператор</div>
              <div className="text-sm font-bold text-[#22223A]">{dispatcherId}</div>
              <div className="text-xs text-[#747B94] tabular">32 вызова за смену</div>
            </div>
          </div>
          <span className="pulse-chip pulse-chip--success text-xs">Смена</span>
        </div>
      </div>

      {/* Двухколоночная рабочая область (6 + 6 колонок) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">

        {/* ЛЕВАЯ КОЛОНКА (6 КОЛОНОК): ВХОДЯЩИЙ ВЫЗОВ, СТЕНОГРАММА, AI-ОБОСНОВАНИЕ */}
        <div className="lg:col-span-6 flex flex-col space-y-4">

          {/* Панель запуска сценариев + живая стенограмма */}
          <div className="pulse-card p-4 space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-[#E4E6F0]">
              <h2 className="text-base font-bold text-[#22223A]">Входящий вызов</h2>
              {isSimulating && (
                <button
                  type="button"
                  onClick={onStopScenario}
                  className="pulse-btn pulse-btn--secondary pulse-btn--compact text-xs"
                >
                  Завершить вызов
                </button>
              )}
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              <button
                type="button"
                onClick={() => onStartScenario('scenario_1')}
                disabled={isSimulating && activeScenarioId === 'scenario_1'}
                className={`min-h-[44px] text-left p-2.5 rounded-xl text-xs font-semibold border transition ${
                  activeScenarioId === 'scenario_1' && isSimulating
                    ? 'bg-[#FBE8EA] border-[#C03C50] text-[#A33148]'
                    : 'bg-[#F8F9FC] hover:bg-[#EEF0F8] border-[#E4E6F0] text-[#22223A]'
                }`}
              >
                <div className="font-bold flex items-center space-x-1.5">
                  <span className="w-2 h-2 rounded-full bg-[#C03C50]" aria-hidden="true" />
                  <span>Инфаркт (Красный)</span>
                </div>
              </button>

              <button
                type="button"
                onClick={() => onStartScenario('scenario_2')}
                disabled={isSimulating && activeScenarioId === 'scenario_2'}
                className={`min-h-[44px] text-left p-2.5 rounded-xl text-xs font-semibold border transition ${
                  activeScenarioId === 'scenario_2' && isSimulating
                    ? 'bg-[#FFF4DD] border-[#F1B84B] text-[#80520C]'
                    : 'bg-[#F8F9FC] hover:bg-[#EEF0F8] border-[#E4E6F0] text-[#22223A]'
                }`}
              >
                <div className="font-bold flex items-center space-x-1.5">
                  <span className="w-2 h-2 rounded-full bg-[#F1B84B]" aria-hidden="true" />
                  <span>Криз (Жёлтый)</span>
                </div>
              </button>

              <button
                type="button"
                onClick={() => onStartScenario('scenario_3')}
                disabled={isSimulating && activeScenarioId === 'scenario_3'}
                className={`min-h-[44px] text-left p-2.5 rounded-xl text-xs font-semibold border transition ${
                  activeScenarioId === 'scenario_3' && isSimulating
                    ? 'bg-[#C9F1F3] border-[#7AD3DF] text-[#087E8D]'
                    : 'bg-[#F8F9FC] hover:bg-[#EEF0F8] border-[#E4E6F0] text-[#22223A]'
                }`}
              >
                <div className="font-bold flex items-center space-x-1.5">
                  <span className="w-2 h-2 rounded-full bg-[#18B5C7]" aria-hidden="true" />
                  <span>ОРВИ (Штатный)</span>
                </div>
              </button>
            </div>

            <div>
              <div className="text-xs font-bold uppercase tracking-wider text-[#747B94] mb-2">
                Транскрипция звонка
              </div>
              <div ref={transcriptScrollRef} onScroll={handleTranscriptScroll} className="max-h-[340px] min-h-[240px] overflow-y-auto space-y-2.5 pr-1 text-xs">
                {transcript.length === 0 ? (
                  <div className="h-[220px] flex flex-col items-center justify-center text-center p-6 text-[#747B94] bg-[#F8F9FC] rounded-xl border border-[#E4E6F0]">
                    <p className="font-semibold text-[#22223A]">Ожидание входящего голосового трафика</p>
                    <p className="text-xs text-[#747B94] mt-1">Выберите сценарий выше для запуска эмуляции</p>
                  </div>
                ) : (
                  transcript.map((turn, idx) => {
                    const isDisp = turn.speaker === 'dispatcher';
                    return (
                      <div
                        key={turn.id}
                        className={`rounded-xl p-3 border ${
                          isDisp
                            ? 'bg-[#F8F9FC] border-[#E4E6F0]'
                            : 'bg-[#FFF4DD] border-[#80520C]/20'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2 mb-1">
                          <span className={`text-xs font-bold uppercase tracking-wider ${
                            isDisp ? 'text-[#0C6C87]' : 'text-[#80520C]'
                          }`}>
                            {isDisp ? 'Диспетчер' : 'Заявитель'}
                          </span>
                          <div className="flex items-center gap-2 font-mono tabular text-xs text-[#747B94]">
                            {turn.wpm && isDisp && <span>{turn.wpm} сл/мин</span>}
                            <span>#{String(idx + 1).padStart(2, '0')}</span>
                          </div>
                        </div>
                        <div className="text-xs text-[#22223A] leading-relaxed">{turn.text}</div>
                      </div>
                    );
                  })
                )}
                <div ref={transcriptBottomRef} />
              </div>
            </div>

            {/* AI-подсказка по протоколу */}
            <div className="p-3 pulse-ai-surface text-xs space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-bold text-[#34356D]">Клиническое обоснование и вопросы</span>
                <span className="pulse-chip pulse-chip--ai text-xs">{triage?.title || 'Триаж'}</span>
              </div>
              <p className="text-[#22223A] leading-relaxed">
                {triage?.xai_reason || 'Анализатор ожидает описания симптомов пациента...'}
              </p>
              {callCard?.next_questions && callCard.next_questions.length > 0 && (
                <ul className="space-y-1 text-[#22223A] pt-1 border-t border-[#E1E1F0]">
                  {callCard.next_questions.map((q, idx) => (
                    <li key={idx} className="flex items-start space-x-1.5">
                      <span className="text-[#34356D] font-bold">•</span>
                      <span>{q}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          {/* Эмоциональный щит и сводка смены */}
          <EmotionalShieldWidget stress={stress} />
        </div>

        {/* ПРАВАЯ КОЛОНКА (6 КОЛОНОК): КАРТОЧКА ВЫЗОВА ФОРМА 110/У */}
        <div className="lg:col-span-6 flex flex-col space-y-4">
          <div className="pulse-card p-4 space-y-4">
            <div className="flex items-center justify-between pb-2 border-b border-[#E4E6F0]">
              <div>
                <h2 className="text-base font-bold text-[#22223A]">Карточка вызова 110/у</h2>
                <p className="text-xs text-[#747B94]">Проверьте адрес, симптомы и протокол</p>
              </div>
              {callCard?.call_id && (
                <span className="text-xs font-mono tabular text-[#747B94]">{callCard.call_id}</span>
              )}
            </div>

            <div className="grid grid-cols-2 gap-3 text-xs">
              <div className="pulse-ai-surface p-2.5 col-span-2">
                <span className="text-[#747B94] block text-xs">Адрес вызова:</span>
                <span className="font-bold text-[#22223A]">{callCard?.address || 'Не назван'}</span>
                <span className="text-[#747B94] block mt-0.5 tabular">
                  {callCard?.apartment ? `кв. ${callCard.apartment}` : 'Уточняется'}
                  {callCard?.entrance ? `, под. ${callCard.entrance}` : ''}
                  {callCard?.floor ? `, эт. ${callCard.floor}` : ''}
                </span>
              </div>
              <div className="pulse-card-subtle p-2.5">
                <span className="text-[#747B94] block text-xs">Пациент / Пол:</span>
                <span className="font-bold text-[#22223A]">
                  {callCard?.patient_age ? `${callCard.patient_age}` : 'Возраст не назван'}
                  {callCard?.patient_gender ? ` (${callCard.patient_gender})` : ''}
                </span>
              </div>
              <div className="pulse-card-subtle p-2.5">
                <span className="text-[#747B94] block text-xs">Телефон заявителя:</span>
                <span className="font-bold font-mono tabular text-[#0C6C87]">{callCard?.caller_phone || '+7 (900) 000-00-00'}</span>
              </div>
            </div>

            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-[#747B94] block mb-1.5">
                Симптомы:
              </span>
              <div className="flex flex-wrap gap-1.5">
                {callCard?.facts.find(f => f.key === 'symptoms')?.value.split(',').map((symptom, idx) => (
                  <span
                    key={idx}
                    className={`pulse-chip text-xs ${
                      isRed
                        ? 'pulse-chip--urgent'
                        : isYellow
                        ? 'pulse-chip--warning'
                        : 'pulse-chip--success'
                    }`}
                  >
                    {symptom.trim()}
                  </span>
                )) || (
                  <span className="text-xs text-[#747B94]">Симптомы ещё не зафиксированы</span>
                )}
              </div>
            </div>

            <div>
              <span className="text-xs font-bold uppercase tracking-wider text-[#747B94] block mb-1.5">
                Протокол опроса СМП (Обязательные маркеры):
              </span>
              <div className="space-y-1.5 text-xs">
                {callCard?.checklist && callCard.checklist.length > 0 ? (
                  callCard.checklist.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      aria-pressed={item.checked}
                      onClick={() => onToggleChecklist(item.id)}
                      className={`w-full text-left min-h-[42px] flex items-start space-x-2 p-2.5 rounded-lg border transition cursor-pointer ${
                        item.checked
                          ? 'bg-[#C9F1F3] border-[#7AD3DF] text-[#22223A]'
                          : 'bg-[#F8F9FC] border-[#E4E6F0] text-[#22223A] hover:border-[#BFC4D8]'
                      }`}
                    >
                      <span className={`text-sm font-bold ${item.checked ? 'text-[#087E8D]' : 'text-[#747B94]'}`}>
                        {item.checked ? '☑' : '☐'}
                      </span>
                      <div className="flex-1">
                        <div className="font-medium">{item.text}</div>
                        {item.extracted_answer && (
                          <div className="text-xs text-[#087E8D] font-semibold mt-0.5">
                            ✓ Услышано: «{item.extracted_answer}»
                          </div>
                        )}
                      </div>
                    </button>
                  ))
                ) : (
                  <div className="text-xs text-[#747B94]">Ожидание протокола...</div>
                )}
              </div>
            </div>
          </div>

          {/* Горячие клавиши */}
          <div className="pulse-card p-3 text-xs text-[#747B94] space-y-1.5">
            <div className="font-bold text-[#22223A] mb-1">Горячие клавиши:</div>
            <div className="flex justify-between"><span>F2</span><span className="text-[#22223A]">Вызвать бригаду</span></div>
            <div className="flex justify-between"><span>F4</span><span className="text-[#22223A]">Передать старшему врачу</span></div>
            <div className="flex justify-between"><span>F8</span><span className="text-[#22223A]">Дыхательная пауза</span></div>
          </div>
        </div>
      </div>
    </div>
  );
};
