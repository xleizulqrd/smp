import React, { useState, useEffect } from 'react';

interface BreathingModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const BreathingModal: React.FC<BreathingModalProps> = ({ isOpen, onClose }) => {
  const [phase, setPhase] = useState<'вдох' | 'задержка' | 'выдох'>('вдох');
  const [secondsLeft, setSecondsLeft] = useState<number>(4);

  useEffect(() => {
    if (!isOpen) return;

    let timer: any = null;
    let currentPhase: 'вдох' | 'задержка' | 'выдох' = 'вдох';
    let timeLeft = 4;

    timer = setInterval(() => {
      timeLeft -= 1;
      if (timeLeft <= 0) {
        if (currentPhase === 'вдох') {
          currentPhase = 'задержка';
          timeLeft = 7;
        } else if (currentPhase === 'задержка') {
          currentPhase = 'выдох';
          timeLeft = 8;
        } else {
          currentPhase = 'вдох';
          timeLeft = 4;
        }
        setPhase(currentPhase);
      }
      setSecondsLeft(timeLeft);
    }, 1000);

    const onEsc = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onEsc);
    return () => { clearInterval(timer); window.removeEventListener('keydown', onEsc); };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const getPhaseInstruction = () => {
    switch (phase) {
      case 'вдох':
        return 'Глубокий спокойный вдох через нос (4 сек)';
      case 'задержка':
        return 'Задержите дыхание, расслабьте плечи (7 сек)';
      case 'выдох':
        return 'Плавный полный выдох через рот (8 сек)';
    }
  };

  return (
    <div
      onClick={onClose}
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#22223A]/45 p-4"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="pulse-card bg-white rounded-2xl p-8 max-w-md w-full text-center shadow-xl relative"
      >
        <button
          type="button"
          onClick={onClose}
          aria-label="Закрыть окно дыхательной паузы"
          className="absolute top-4 right-4 w-11 h-11 rounded-lg border border-[#D6D9E8] bg-white text-[#22223A] hover:bg-[#F8F9FC] font-bold flex items-center justify-center"
        >
          ✕
        </button>

        <div className="pulse-chip pulse-chip--success mb-4">
          МЕДИЦИНСКИЙ ПРОТОКОЛ САМОРЕГУЛЯЦИИ 4-7-8
        </div>

        <h3 className="text-xl font-bold text-[#22223A] mb-2">Сброс психоэмоционального напряжения</h3>
        <p className="text-sm text-[#747B94] mb-6">{getPhaseInstruction()}</p>

        {/* Круг дыхания */}
        <div className="relative flex items-center justify-center h-52 w-52 mx-auto my-6">
          <div
            className={`absolute inset-0 rounded-full transition-transform duration-1000 ease-in-out ${
              phase === 'вдох'
                ? 'scale-105 bg-[#C9F1F3] border-2 border-[#087E8D]'
                : phase === 'задержка'
                ? 'scale-100 bg-[#FFF4DD] border-2 border-[#80520C]'
                : 'scale-90 bg-[#E5F7FA] border-2 border-[#0C6C87]'
            }`}
          />
          <div className="relative z-10">
            <div className="text-4xl font-bold tabular text-[#22223A]">{secondsLeft}</div>
            <div className="text-xs font-bold uppercase tracking-wider text-[#22223A] mt-1">{phase}</div>
          </div>
        </div>

        <p className="text-xs text-[#747B94] italic mb-6">
          «Техника восстанавливает вариабельность сердечного ритма и снижает речевой тремор за 2 минуты»
        </p>

        <button
          type="button"
          onClick={onClose}
          className="pulse-btn pulse-btn--secondary w-full"
        >
          Я готов продолжить работу
        </button>
      </div>
    </div>
  );
};
