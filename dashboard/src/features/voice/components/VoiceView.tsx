import { useEffect } from 'react';
import { ConversationSheet } from './ConversationSheet';
import { PendingSheet } from './PendingSheet';
import { PlanSheet } from './PlanSheet';
import { RecordSheet } from './RecordSheet';
import { StatusStrip } from './StatusStrip';
import { useVoice } from './VoiceContext';
import './VoiceView.css';

export function VoiceView({ hidden }: { readonly hidden: boolean }) {
  const voice = useVoice();
  // 탭이 보일 때만 주문을 읽습니다.
  useEffect(() => {
    if (hidden) {
      // 화면을 벗어나면 마이크를 끕니다.
      voice.stopListening();
      return undefined;
    }
    void voice.refresh();
    const timer = window.setInterval(() => void voice.refresh(), voice.settings.refreshMs);
    return () => window.clearInterval(timer);
  }, [hidden, voice]);

  // Esc: 읽던 답만 멈춥니다. 스피커 소리에 말이 묻힐 때 쓰는 확실한 방법입니다.
  useEffect(() => {
    if (hidden) return undefined;
    const onKey = (event: KeyboardEvent) => event.key === 'Escape' && voice.hush();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [hidden, voice]);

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
