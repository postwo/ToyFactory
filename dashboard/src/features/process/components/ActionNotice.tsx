import { cx } from '../../../shared/lib/classNames';
import type { OperatorCommand } from '../domain/events';
import type { ProcessState } from '../domain/processState';
import type { TaskView } from '../domain/viewModel';
import type { CommandStatus } from '../service/OperatorCommander';

export interface ActionNoticeProps {
  readonly state: ProcessState;
  readonly task: TaskView;
  readonly command: CommandStatus;
  readonly onCommand: (command: OperatorCommand) => void;
  readonly replaying?: boolean;
}

/** 작업자 조치가 필요할 때만 한 줄로 보여 줍니다: 누를 버튼이 있거나, 비상 정지, 사람 감지. */
export function ActionNotice({ state, task, command, onCommand, replaying = false }: ActionNoticeProps) {
  const estop = state.mode === 'ESTOP';
  const person = state.personStop && state.mode === 'RUNNING';
  const stopped = state.mode === 'IDLE' && state.stopped !== null;
  if (!task.active || !(task.action || estop || person || stopped)) return null;
  const failed = estop || stopped || state.issue === 'PACK_FAIL' || state.issue === 'MATCH_FAIL';
  const kind = failed ? 'danger' : state.mode === 'DONE' ? 'accent' : null;
  const icon = estop ? '■' : failed ? '!' : person ? '⚠' : '✓';
  const { action } = task;
  const waiting = action !== null && command.kind === 'waiting' && command.command === action.command;
  return (
    <section className={cx('notice', kind)} role="alert" aria-label="작업자 할 일">
      <span className="ic" aria-hidden="true">{icon}</span>
      <div>
        <b>{task.title}</b>
        <div className="sub">{task.detail}</div>
      </div>
      {/* 재현 중에는 지난 할 일이라 누를 수 없습니다. */}
      {action && !replaying && (
        <button type="button" className="btn" disabled={waiting} onClick={() => onCommand(action.command)}>
          {waiting && <span className="spin" aria-hidden="true" />}
          {waiting ? '요청 중…' : action.label}
        </button>
      )}
    </section>
  );
}
