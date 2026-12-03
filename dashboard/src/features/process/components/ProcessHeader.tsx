import type { ReactNode } from 'react';
import { useStore } from '../../../shared/hooks/useStore';
import type { OperatorCommand } from '../domain/events';
import { elapsedSeconds } from '../domain/processState';
import type { ProcessMode } from '../domain/processState';
import { ControlButtons } from './ControlButtons';
import { TempKitboxButton } from './TempKitboxButton';
import { NoticeList } from './NoticeList';
import { noticesFor } from './notices';
import { useProcessServices } from './ProcessContext';
import { elapsedText, TopBar } from './TopBar';
import { useNow } from './useNow';
import './process.css';

/** 상단 바에는 시작과 비상 정지만 둡니다. 비상 정지 중에만 시작 자리가 리셋이 됩니다. 재개는 토톡(말)으로 합니다. */
const LOCKED: Readonly<Record<ProcessMode, string | null>> = {
  IDLE: null, RUNNING: '동작 중', PAUSED: '일시정지 중', DONE: '완료', ESTOP: null,
};

/** 모든 탭 공통 상단 바. 연결 요약은 여러 기능의 상태를 모으므로 앱이 넣어 줍니다. */
export function ProcessHeader({ connection }: { readonly connection?: ReactNode }) {
  const { store, liveStore, commander, safety, clock, demo } = useProcessServices();
  const { process } = useStore(store.snapshot);
  const command = useStore(commander.status);
  const safetyStatus = useStore(safety.status);
  const replaying = liveStore !== null;
  const now = useNow(clock, process.startedAt !== null && process.endedAt === null);
  const send = (next: OperatorCommand) => commander.send(next);

  return (
    <TopBar
      elapsed={elapsedText(elapsedSeconds(process, now), process.mode === 'IDLE')}
      demo={demo}
      middle={<TempKitboxButton />}
      connection={connection}
      controls={(
        <ControlButtons
          control={replaying ? null : process.mode === 'ESTOP' ? 'RESET' : 'START'}
          lockedLabel={LOCKED[process.mode]}
          command={command}
          safety={safetyStatus}
          onCommand={send}
          onReset={() => void safety.reset()}
          onEstop={() => void safety.stop()}
        />
      )}
    />
  );
}

/** 요청 결과·정지 확인 알림. 비상 정지와 관련 있어 어느 탭에서도 보입니다. */
export function ProcessNotices() {
  const { store, liveStore, commander, safety, motion } = useProcessServices();
  const command = useStore(commander.status);
  const safetyStatus = useStore(safety.status);
  const robots = useStore(motion.motion);
  // 정지 알림은 재현 중에도 실시간 로봇의 상태로 판단합니다.
  const mode = useStore((liveStore ?? store).snapshot).process.mode;
  const notices = noticesFor({ mode, safety: safetyStatus, command, motion: robots });
  if (!notices.length) return null;
  return <div className="process app-notices"><NoticeList notices={notices} /></div>;
}
