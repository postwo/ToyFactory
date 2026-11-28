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
}

/** 항상 보이는 영역(명세 3-1): 상단 바 · 알림 · 12단계 · 상태 배너 · 작업자 할 일 */
export function ProcessHeader({ compact = false, engineer, onEngineer }: ProcessHeaderProps) {
  const { store, commander, safety, motion, clock, demo } = useProcessServices();
  const { process } = useStore(store.snapshot);
  const command = useStore(commander.status);
  const safetyStatus = useStore(safety.status);
  const robots = useStore(motion.motion);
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
        onEngineer={compact ? undefined : onEngineer}
        controls={(
          <ControlButtons
            control={view.control}
            command={command}
            safety={safetyStatus}
            onCommand={send}
            onReset={() => void safety.reset()}
            onEstop={() => void safety.stop()}
          />
        )}
      />
      <NoticeList notices={noticesFor({ mode: process.mode, safety: safetyStatus, command, motion: robots })} />
      {!compact && (
        <>
          <StepBar cells={stepCells(process)} />
          <StateBanner banner={view.banner} />
          <TaskCard task={view.task} command={command} onCommand={send} />
        </>
      )}
    </div>
  );
}
