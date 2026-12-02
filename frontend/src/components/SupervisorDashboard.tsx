import React, { useState } from 'react';
import { DispatcherState } from '../types';

interface SupervisorDashboardProps {
  dispatchers: DispatcherState[];
  onSendToRest: (dispatcherId: string) => void;
  alertBanner?: {
    dispatcherName: string;
    stressScore: number;
    reason: string;
  } | null;
}

export const SupervisorDashboard: React.FC<SupervisorDashboardProps> = ({
  dispatchers,
  onSendToRest,
  alertBanner
}) => {
  const [selectedDispatcher, setSelectedDispatcher] = useState<DispatcherState | null>(null);

  const redCount = dispatchers.filter(d => d.stress.zone === 'RED').length;
  const yellowCount = dispatchers.filter(d => d.stress.zone === 'YELLOW').length;
  const activeCount = dispatchers.length;

  return (
    <div className="p-4 lg:p-6 bg-[#F1F1F8] text-[#22223A] min-h-screen space-y-6">
      
      {/* Шапка дашборда старшего врача */}
      <div className="flex flex-wrap items-center justify-between border-b border-[#E4E6F0] pb-4 gap-4">
        <div>
          <h1 className="text-lg font-bold text-[#22223A]">
            Пульт старшего врача смены: Мониторинг психоэмоционального контура
          </h1>
          <p className="text-xs text-[#747B94] mt-0.5">
            Выявление перегрузки, тахилалии и утомления диспетчеров СМП
          </p>
        </div>

        <div className="flex items-center space-x-2 text-xs">
          <span className="pulse-chip pulse-chip--neutral font-mono">
            Смена: <b>СМЕНА-СУБ-02</b>
          </span>
        </div>
      </div>

      {/* Экстренный PUSH-баннер при попадании сотрудника в красную зону */}
      {alertBanner && (
        <div role="alert" className="p-4 rounded-xl bg-[#FBE8EA] border border-[#C03C50] flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-xs font-bold uppercase tracking-wider text-[#A33148]">
              ! ОПОВЕЩЕНИЕ СИСТЕМЫ «ЭМОЦИОНАЛЬНЫЙ ЩИТ»
            </div>
            <div className="text-sm font-bold text-[#22223A] mt-0.5 tabular">
              {alertBanner.dispatcherName}: Критический уровень стресса ({alertBanner.stressScore}%)
            </div>
            <div className="text-xs text-[#22223A] mt-1">
              {alertBanner.reason}
            </div>
          </div>

          <div className="flex items-center space-x-2">
            <button
              type="button"
              onClick={() => onSendToRest('disp-02')}
              className="pulse-btn pulse-btn--primary pulse-btn--compact text-xs"
            >
              Перевести сотрудника на 15-мин отдых
            </button>
          </div>
        </div>
      )}

      {/* Метрики смены (KPI верхнего уровня) */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="pulse-card p-4">
          <div className="text-xs text-[#747B94] font-medium">Диспетчеров на смене</div>
          <div className="text-3xl font-bold tabular text-[#22223A] mt-1">{activeCount} чел.</div>
          <div className="text-xs text-[#747B94] mt-1">Все рабочие места укомплектованы</div>
        </div>

        <div className="pulse-card p-4">
          <div className="text-xs text-[#A33148] font-semibold">В «Красной зоне» стресса</div>
          <div className="text-3xl font-bold tabular text-[#A33148] mt-1">{redCount} чел.</div>
          <div className="text-xs text-[#747B94] mt-1">Требуют немедленной ротации</div>
        </div>

        <div className="pulse-card p-4">
          <div className="text-xs text-[#80520C] font-semibold">В «Жёлтой зоне» (напряжение)</div>
          <div className="text-3xl font-bold tabular text-[#80520C] mt-1">{yellowCount} чел.</div>
          <div className="text-xs text-[#747B94] mt-1">Рекомендован контроль нагрузки</div>
        </div>

        <div className="pulse-card p-4">
          <div className="text-xs text-[#747B94] font-medium">Средняя скорость речи по смене</div>
          <div className="text-3xl font-bold tabular text-[#0C6C87] mt-1">138 <span className="text-sm font-normal text-[#747B94]">сл/мин</span></div>
          <div className="text-xs text-[#087E8D] font-semibold mt-1">✓ Физиологическая норма (110–145)</div>
        </div>
      </div>

      {/* Сетка карточек диспетчеров */}
      <div>
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-bold uppercase tracking-wider text-[#22223A]">
            Состояние персонала смены в реальном времени
          </h2>
          <span className="text-xs text-[#747B94]">
            Обновление метрик по аудиоканалу
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
          {dispatchers.map((disp) => {
            const isRed = disp.stress.zone === 'RED';
            const isYellow = disp.stress.zone === 'YELLOW';
            const isOnRest = disp.status === 'on_rest';

            return (
              <div
                key={disp.id}
                className={`pulse-card p-4 flex flex-col justify-between transition-colors ${
                  isRed
                    ? 'border-[#C03C50]'
                    : isYellow
                    ? 'border-[#F1B84B]'
                    : ''
                }`}
              >
                <div>
                  {/* Заголовок карточки диспетчера */}
                  <div className="flex items-start justify-between pb-3 border-b border-[#E4E6F0] gap-2">
                    <div>
                      <div className="font-bold text-[#22223A] text-sm">{disp.name}</div>
                      <div className="text-xs text-[#747B94]">{disp.post}</div>
                    </div>
                    <span className={`pulse-chip text-xs ${
                      isOnRest
                        ? 'pulse-chip--info'
                        : isRed
                        ? 'pulse-chip--urgent'
                        : isYellow
                        ? 'pulse-chip--warning'
                        : 'pulse-chip--success'
                    }`}>
                      {isOnRest ? '● На отдыхе' : isRed ? '! Критический стресс' : isYellow ? '▲ Напряжение' : '✓ В норме'}
                    </span>
                  </div>

                  {/* Шкала стресса */}
                  <div className="my-3">
                    <div className="flex items-baseline justify-between text-xs mb-1">
                      <span className="text-[#747B94]">Индекс стресса:</span>
                      <span className={`font-bold tabular text-sm ${
                        isRed ? 'text-[#A33148]' : isYellow ? 'text-[#80520C]' : 'text-[#087E8D]'
                      }`}>
                        {disp.stress.score}%
                      </span>
                    </div>

                    <div className="w-full bg-[#F1F1F8] rounded-full h-2 overflow-hidden border border-[#E4E6F0]">
                      <div
                        className={`h-full transition-all duration-300 ${
                          isRed ? 'bg-[#C03C50]' : isYellow ? 'bg-[#F1B84B]' : 'bg-[#18B5C7]'
                        }`}
                        style={{ width: `${Math.max(8, disp.stress.score)}%` }}
                      />
                    </div>
                  </div>

                  {/* Речевые и сменные характеристики */}
                  <div className="space-y-1.5 text-xs pulse-card-subtle p-2.5 my-2">
                    <div className="flex justify-between">
                      <span className="text-[#747B94]">Скорость речи:</span>
                      <span className={`font-semibold tabular ${disp.stress.speech_rate_wpm > 155 ? 'text-[#A33148] font-bold' : 'text-[#22223A]'}`}>
                        {Math.round(disp.stress.speech_rate_wpm)} сл/мин
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#747B94]">Часов без перерыва:</span>
                      <span className="font-semibold tabular text-[#22223A]">{disp.shift_hours} ч</span>
                    </div>
                    <div className="flex justify-between">
                      <span className="text-[#747B94]">Экстренных вызовов:</span>
                      <span className="font-bold tabular text-[#A33148]">{disp.critical_calls_today}</span>
                    </div>
                  </div>

                  {/* XAI Диагностика */}
                  <div className="text-xs text-[#747B94] p-2.5 pulse-ai-surface leading-snug">
                    {disp.stress.xai_explanation}
                  </div>
                </div>

                {/* Действия супервайзера */}
                <div className="mt-4 pt-3 border-t border-[#E4E6F0] flex items-center space-x-2">
                  <button
                    type="button"
                    onClick={() => onSendToRest(disp.id)}
                    disabled={isOnRest}
                    className={`pulse-btn pulse-btn--compact flex-1 text-xs ${
                      isRed ? 'pulse-btn--primary' : 'pulse-btn--secondary'
                    }`}
                  >
                    {isOnRest ? 'Отдыхает (15 мин)' : 'Перевести на отдых'}
                  </button>
                </div>

              </div>
            );
          })}
        </div>
      </div>

    </div>
  );
};
