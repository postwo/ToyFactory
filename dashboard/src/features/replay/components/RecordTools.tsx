import { useStore } from '../../../shared/hooks/useStore';
import type { RecorderStatus } from '../service/Recorder';
import { useReplayServices } from './ReplayContext';
import './replay.css';

export function RecordBadge({ status }: { readonly status: RecorderStatus }) {
  const on = status.recording && !status.paused;
  const text = status.paused ? '녹화 멈춤 (재현 중)' : status.recording ? '녹화 중' : '녹화 대기 (시작하면 녹화)';
  return (
    <span className={`r-badge${on ? ' on' : ''}`} role="status">
      <i aria-hidden="true" />{text}
      {status.error !== null && <b>저장 실패: {status.error}</b>}
    </span>
  );
}

/** 상단 바의 녹화 표시와 [기록·재현] 버튼. 버튼은 엔지니어 모드의 실시간 화면에만 있습니다. */
export function RecordTools({ engineer }: { readonly engineer: boolean }) {
  const { recorder, controller } = useReplayServices();
  const status = useStore(recorder.status);
  const replaying = useStore(controller.state).view !== null;
  return (
    <span className="r-tools">
      <RecordBadge status={status} />
      {engineer && !replaying && (
        <button type="button" className="p-btn toggle r-enter" onClick={() => void controller.enter()}>기록·재현</button>
      )}
    </span>
  );
}
