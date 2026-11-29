import type { ReactNode } from 'react';
import { useStore } from '../../../shared/hooks/useStore';
import type { OperatorCommand } from '../domain/events';
import { elapsedSeconds } from '../domain/processState';
import { stepCells } from '../domain/stepBar';
import { describeProcess } from '../domain/viewModel';
import { ControlButtons } from './ControlButtons';
import { NoticeList } from './NoticeList';
import { noticesFor } from './notices';
import { useProcessServices } from './ProcessContext';
import { StateBanner } from './StateBanner';
import { StepBar } from './StepBar';
import { TaskCard } from './TaskCard';
import { elapsedText, TopBar } from './TopBar';
import { useNow } from './useNow';
import './process.css';

export interface ProcessHeaderProps {
  /** 다른 탭: 상단 바와 알림만 그립니다. */
  readonly compact?: boolean;
  readonly engineer: boolean;
  readonly onEngineer: (on: boolean) => void;
  /** 상단 바에 함께 둘 것(녹화 표시 등) */
  readonly tools?: ReactNode;
}

/** 항상 보이는 영역(명세 3-1): 상단 바 · 알림 · 12단계 · 상태 배너 · 작업자 할 일 */
export function ProcessHeader({ compact = false, engineer, onEngineer, tools }: ProcessHeaderProps) {
  const { store, liveStore, commander, safety, motion, clock, demo } = useProcessServices();
  const { process } = useStore(store.snapshot);
  const command = useStore(commander.status);
  const safetyStatus = useStore(safety.status);
  const robots = useStore(motion.motion);
  // 정지 알림은 재현 중에도 실시간 로봇의 상태로 판단합니다.
  const liveMode = useStore((liveStore ?? store).snapshot).process.mode;
  const replaying = liveStore !== null;
  const now = useNow(clock, process.startedAt !== null && process.endedAt === null);
  const view = describeProcess(process);
  const send = (next: OperatorCommand) => commander.send(next);

  return (
    <div className="process">
      <TopBar
        round={process.round}
        elapsed={elapsedText(elapsedSeconds(process, now), process.mode === 'IDLE')}
        demo={demo}
        engineer={engineer}
        onEngineer={compact || replaying ? undefined : onEngineer}
        tools={tools}
        controls={(
          <ControlButtons
            control={replaying ? null : view.control}
            command={command}
            safety={safetyStatus}
            onCommand={send}
            onReset={() => void safety.reset()}
            onEstop={() => void safety.stop()}
          />
        )}
      />
      {replaying && <p className="p-replay-note">재현 중에는 시작·정지 버튼을 숨겨요. 비상 정지는 실시간 로봇에 작동해요.</p>}
      <NoticeList notices={noticesFor({ mode: liveMode, safety: safetyStatus, command, motion: robots })} />
      {!compact && (
        <>
          <StepBar cells={stepCells(process)} />
          <StateBanner banner={view.banner} replaying={replaying} />
          <TaskCard task={view.task} command={command} onCommand={send} replaying={replaying} />
        </>
      )}
    </div>
  );
}
