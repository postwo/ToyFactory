import { ASSISTANT_NAME } from '../domain/labels';
import { useVoice, useVoiceState } from './VoiceContext';

/**
 * 머리줄의 AI 대화·토톡 마크(마이크 모양만, 경과 시간 왼쪽): 어느 탭에서든 누르면 마이크를 켜고 토톡과 실시간으로 주고받습니다. 다시 누르면 끕니다.
 * 말한 것은 AI 대화 탭에서 쓰는 것과 같은 처리(주문 순서 바꾸기, 시작·재개 확인, 정지)로 바로 적용됩니다.
 */
export function VoiceButton() {
  const voice = useVoice();
  const { listening, speaking, talking, phase } = useVoiceState();
  const note = talking ? `${ASSISTANT_NAME} 말하는 중` : phase !== 'idle' ? '처리 중' : listening ? (speaking ? '듣는 중…' : '대화 중') : '눌러서 시작';
  return (
    <button
      type="button" className={`voice-btn${listening ? ' on' : ''}${listening && speaking ? ' speaking' : ''}`} aria-pressed={listening}
      aria-label={`AI 대화 · ${ASSISTANT_NAME}: ${note}`}
      title={`AI 대화 · ${ASSISTANT_NAME} (${note})${listening ? ' · 누르면 끝냅니다 · Esc 는 읽던 답만 멈춤' : ''}`}
      onClick={() => void voice.toggleListening()}
    >
      <svg width="22" height="22" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2">
        <rect x="9" y="3" width="6" height="12" rx="3" fill="currentColor" />
        <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
      </svg>
    </button>
  );
}
