import React, { useState, useEffect, useRef } from 'react';
import { DispatcherView } from './components/DispatcherView';
import { SupervisorDashboard } from './components/SupervisorDashboard';
import { CallCard, DialogueTurn, StressMetric, DispatcherState } from './types';

export const App: React.FC = () => {
  const [activeTab, setActiveTab] = useState<'dispatcher' | 'supervisor'>('dispatcher');
  const [, setWsConnected] = useState<boolean>(false);
  const [isSimulating, setIsSimulating] = useState<boolean>(false);
  const [activeScenarioId, setActiveScenarioId] = useState<string>('scenario_1');

  // Данные звонка
  const [callCard, setCallCard] = useState<CallCard | undefined>(undefined);
  const [stress, setStress] = useState<StressMetric | undefined>(undefined);
  const [transcript, setTranscript] = useState<DialogueTurn[]>([]);
  
  // Данные смены супервайзера
  const [dispatchers, setDispatchers] = useState<DispatcherState[]>([]);
  const [alertBanner, setAlertBanner] = useState<{
    dispatcherName: string;
    stressScore: number;
    reason: string;
  } | null>(null);

  const socketRef = useRef<WebSocket | null>(null);

  // Инициализация WebSocket
  useEffect(() => {
    const wsUrl = `ws://${window.location.hostname || 'localhost'}:8000/ws/dispatcher/disp-01`;
    let socket: WebSocket;

    try {
      socket = new WebSocket(wsUrl);
      socketRef.current = socket;

      socket.onopen = () => {
        setWsConnected(true);
      };

      socket.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          
          if (msg.event === 'transcript_chunk') {
            const turn: DialogueTurn = msg.payload.turn;
            setTranscript((prev) => [...prev, turn]);
          } else if (msg.event === 'full_card_sync') {
            if (msg.payload.call_card) setCallCard(msg.payload.call_card);
            if (msg.payload.stress) setStress(msg.payload.stress);
          } else if (msg.event === 'supervisor_alert') {
            setAlertBanner({
              dispatcherName: msg.payload.dispatcher_name,
              stressScore: msg.payload.stress_score,
              reason: msg.payload.reason
            });
          } else if (msg.event === 'dispatcher_state_update') {
            const updatedDisp: DispatcherState = msg.payload.dispatcher;
            setDispatchers((prev) => {
              const idx = prev.findIndex((d) => d.id === updatedDisp.id);
              if (idx >= 0) {
                const next = [...prev];
                next[idx] = updatedDisp;
                return next;
              }
              return [...prev, updatedDisp];
            });
          }
        } catch (e) {
          console.error('Error parsing WS message:', e);
        }
      };

      socket.onclose = () => {
        setWsConnected(false);
      };
    } catch (err) {
      console.warn('WebSocket connection not available:', err);
    }

    // Первичная загрузка списка диспетчеров через REST
    fetch(`http://${window.location.hostname || 'localhost'}:8000/api/dispatchers`)
      .then((res) => res.json())
      .then((data) => {
        if (data.dispatchers) setDispatchers(data.dispatchers);
      })
      .catch((err) => console.log('REST fallback fetch error:', err));

    return () => {
      if (socketRef.current) socketRef.current.close();
    };
  }, []);

  const handleStartScenario = (scenarioId: string) => {
    setActiveScenarioId(scenarioId);
    setIsSimulating(true);
    setTranscript([]);

    if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({
        action: 'start_scenario',
        scenario_id: scenarioId,
        dispatcher_id: 'disp-01'
      }));
    } else {
      // REST fallback
      fetch(`http://${window.location.hostname || 'localhost'}:8000/api/scenarios/${scenarioId}/start`, {
        method: 'POST'
      }).catch(console.error);
    }
  };

  const handleStopScenario = () => {
    setIsSimulating(false);
    if (socketRef.current && socketRef.current.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({
        action: 'stop_scenario',
        dispatcher_id: 'disp-01'
      }));
    } else {
      fetch(`http://${window.location.hostname || 'localhost'}:8000/api/scenarios/stop`, {
        method: 'POST'
      }).catch(console.error);
    }
  };

  const handleSendToRest = (dispId: string) => {
    fetch(`http://${window.location.hostname || 'localhost'}:8000/api/supervisor/action`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dispatcher_id: dispId, action: 'send_to_rest' })
    })
      .then((res) => res.json())
      .then(() => {
        setAlertBanner(null);
        // Обновляем статус локально
        setDispatchers((prev) =>
          prev.map((d) =>
            d.id === dispId
              ? {
                  ...d,
                  status: 'on_rest' as const,
                  stress: { ...d.stress, score: 15, zone: 'GREEN' as const }
                }
              : d
          )
        );
      })
      .catch(console.error);
  };

  const handleToggleChecklist = (itemId: string) => {
    if (!callCard) return;
    setCallCard({
      ...callCard,
      checklist: callCard.checklist.map((c) =>
        c.id === itemId ? { ...c, checked: !c.checked } : c
      )
    });
  };

  return (
    <div className="min-h-screen bg-[#F1F1F8] text-[#22223A] flex flex-col font-sans">
      
      {/* Верхняя горизонтальная шапка (референс ПУЛЬС 112) */}
      <header className="bg-white border-b border-[#E4E6F0] px-5 py-2.5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center space-x-3">
          <div className="bg-[#101064] text-white font-bold text-sm px-3 py-1.5 rounded-lg flex items-center space-x-2">
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
              <polyline points="22 12 18 12 15 21 9 3 6 12 2 12" />
            </svg>
            <span>103 СМП</span>
          </div>
          <div>
            <div className="text-sm font-bold text-[#22223A] leading-tight">
              АИС СМП-103
            </div>
            <div className="text-xs text-[#747B94]">
              Триаж экстренных вызовов & «Эмоциональный щит»
            </div>
          </div>
        </div>

        <div className="flex items-center space-x-3">
          <span className="pulse-chip pulse-chip--neutral text-xs">
            Пост № 01 · disp-01
          </span>
        </div>
      </header>

      <div className="flex-1 flex flex-col md:flex-row min-h-0">
        {/* Обязательная левая тёмно-графитовая навигационная рейка (#1D212C) */}
        <aside className="pulse-rail" aria-label="Навигация разделов">
          <nav aria-label="Разделы интерфейса" className="flex md:flex-col items-center gap-2">
            <button
              type="button"
              onClick={() => setActiveTab('dispatcher')}
              aria-label="Рабочее место диспетчера"
              title="Рабочее место диспетчера"
              aria-current={activeTab === 'dispatcher' ? 'page' : undefined}
              className="pulse-rail-btn"
            >
              <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
                <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.361 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.339 1.85.573 2.81.7A2 2 0 0 1 22 16.92z" />
              </svg>
            </button>

            <button
              type="button"
              onClick={() => setActiveTab('supervisor')}
              aria-label="Пульт старшего врача"
              title="Пульт старшего врача"
              aria-current={activeTab === 'supervisor' ? 'page' : undefined}
              className="pulse-rail-btn"
            >
              <svg className="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
                <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" />
                <circle cx="9" cy="7" r="4" />
                <path d="M23 21v-2a4 4 0 0 0-3-3.87" />
                <path d="M16 3.13a4 4 0 0 1 0 7.75" />
              </svg>
            </button>
          </nav>
        </aside>

        {/* Основной контент */}
        <main className="flex-1 flex flex-col min-w-0">
          {activeTab === 'dispatcher' ? (
            <DispatcherView
              dispatcherId="disp-01"
              callCard={callCard}
              stress={stress}
              transcript={transcript}
              onStartScenario={handleStartScenario}
              onStopScenario={handleStopScenario}
              isSimulating={isSimulating}
              activeScenarioId={activeScenarioId}
              onToggleChecklist={handleToggleChecklist}
            />
          ) : (
            <SupervisorDashboard
              dispatchers={dispatchers}
              onSendToRest={handleSendToRest}
              alertBanner={alertBanner}
            />
          )}
        </main>
      </div>

    </div>
  );
};
