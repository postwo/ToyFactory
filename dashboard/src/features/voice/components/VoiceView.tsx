import { useEffect } from 'react';
import { ConversationSheet } from './ConversationSheet';
import { PendingSheet } from './PendingSheet';
import { PlanSheet } from './PlanSheet';
import { RecordSheet } from './RecordSheet';
import { StatusStrip } from './StatusStrip';
import { useVoice, useVoiceState } from './VoiceContext';
import './VoiceView.css';

export function VoiceView({ hidden }: { readonly hidden: boolean }) {
  const voice = useVoice();
  const { listening } = useVoiceState();
  // 탭이 보이거나, 머리줄 토톡 버튼으로 대화 중이면 주문을 읽고 Esc 를 받습니다. 마이크는 탭을 옮겨도 끄지 않습니다.
  const active = !hidden || listening;
  useEffect(() => {
    if (!active) return undefined;
    void voice.refresh();
    const timer = window.setInterval(() => void voice.refresh(), voice.settings.refreshMs);
    return () => window.clearInterval(timer);
  }, [active, voice]);

  // Esc: 읽던 답만 멈춥니다. 스피커 소리에 말이 묻힐 때 쓰는 확실한 방법입니다.
  useEffect(() => {
    if (!active) return undefined;
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && voice.hush();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [active, voice]);

  return (
    <main hidden={hidden} className="ai-page">
      <div className="ai-main">
        <StatusStrip />
        <ConversationSheet />
      </div>
      <div className="ai-side">
        <PendingSheet />
        <PlanSheet />
        <RecordSheet />
      </div>
    </main>
  );
}
