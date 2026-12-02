import React, { useState } from 'react';
import { StressMetric } from '../types';
import { BreathingModal } from './BreathingModal';

interface EmotionalShieldWidgetProps {
  stress?: StressMetric;
}

export const EmotionalShieldWidget: React.FC<EmotionalShieldWidgetProps> = ({ stress }) => {
  const [showBreathing, setShowBreathing] = useState(false);
  const [showExplain, setShowExplain] = useState(false);

  const score = stress?.score ?? 24;
  const zone = stress?.zone ?? 'GREEN';
  const wpm = stress?.speech_rate_wpm ?? 125;
  const explanation = stress?.xai_explanation ?? 'Показатели речи и ритм дыхания в норме.';

  const isRed = zone === 'RED';
  const isYellow = zone === 'YELLOW';

  const zoneColor = isRed ? 'rose' : isYellow ? 'amber' : 'emerald';

  return (
    <>
      <div className={`pulse-card p-4 transition-colors duration-200 ${
        isRed
          ? 'border-[#C03C50]'
          : isYellow
          ? 'border-[#F1B84B]'
          : ''
      }`}>
        <div className="flex items-center justify-between mb-3 gap-2">
          <div className="flex items-center space-x-2">
            <span className={`inline-flex rounded-full h-2.5 w-2.5 ${
              isRed ? 'bg-[#C03C50]' : isYellow ? 'bg-[#F1B84B]' : 'bg-[#18B5C7]'
            }`} aria-hidden="true" />
            <span className="text-xs font-bold uppercase tracking-wider text-[#22223A]">
              Контур 2: Эмоциональный щит
            </span>
          </div>

          <span className={`pulse-chip text-xs ${
            isRed
              ? 'pulse-chip--urgent'
              : isYellow
              ? 'pulse-chip--warning'
              : 'pulse-chip--success'
          }`}>
            {zone === 'RED' ? '! Критический стресс' : zone === 'YELLOW' ? '▲ Напряжение' : '✓ Оптимум'}
          </span>
        </div>

        {/* Шкала стресса и число */}
        <div className="flex items-baseline justify-between my-2">
          <div>
            <div className={`text-4xl font-bold tabular ${
              isRed ? 'text-[#A33148]' : isYellow ? 'text-[#80520C]' : 'text-[#087E8D]'
            }`}>
              {score}%
            </div>
            <div className="text-xs font-medium text-[#747B94] mt-0.5">
              Индекс когнитивной нагрузки
            </div>
          </div>

          <div className="text-right">
            <div className="text-sm font-bold tabular text-[#22223A]">
              {Math.round(wpm)} <span className="text-xs font-normal text-[#747B94]">сл/мин</span>
            </div>
            <div className={`text-xs ${wpm > 150 ? 'text-[#A33148] font-semibold' : 'text-[#747B94]'}`}>
              {wpm > 150 ? '! Ускоренный темп речи' : 'Темп в норме'}
            </div>
          </div>
        </div>

        {/* Графический индикатор полосы */}
        <div className="w-full bg-[#F1F1F8] rounded-full h-2.5 overflow-hidden my-2 border border-[#E4E6F0]">
          <div
            className={`h-full transition-all duration-300 ${
              isRed ? 'bg-[#C03C50]' : isYellow ? 'bg-[#F1B84B]' : 'bg-[#18B5C7]'
            }`}
            style={{ width: `${Math.min(100, Math.max(5, score))}%` }}
          />
        </div>

        {/* XAI Раскрывающийся блок объяснения */}
        <div className="mt-3 pt-2 border-t border-[#E4E6F0] text-xs">
          <button
            type="button"
            onClick={() => setShowExplain(!showExplain)}
            className="flex items-center justify-between w-full min-h-[36px] text-[#747B94] hover:text-[#22223A] font-semibold py-1"
          >
            <span>Почему сработал индикатор? (XAI)</span>
            <span>{showExplain ? '▲' : '▼'}</span>
          </button>

          {showExplain && (
            <div className="mt-2 p-2.5 pulse-ai-surface text-[#22223A] leading-relaxed text-xs">
              {explanation}
            </div>
          )}
        </div>

        {/* Кнопка саморегуляции дыхания при красном стрессе */}
        {isRed && (
          <div className="mt-3">
            <button
              type="button"
              onClick={() => setShowBreathing(true)}
              className="pulse-btn pulse-btn--primary w-full text-xs"
            >
              Включить подсказку дыхания (4-7-8)
            </button>
          </div>
        )}
      </div>

      <BreathingModal isOpen={showBreathing} onClose={() => setShowBreathing(false)} />
    </>
  );
};
