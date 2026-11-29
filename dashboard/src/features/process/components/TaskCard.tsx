import type { OperatorCommand } from '../domain/events';
import type { TaskView } from '../domain/viewModel';
import type { CommandStatus } from '../service/OperatorCommander';

export interface TaskCardProps {
  readonly task: TaskView;
  readonly command: CommandStatus;
  readonly onCommand: (command: OperatorCommand) => void;
  readonly replaying?: boolean;
}

/** 작업자가 지금 해야 할 일 */
export function TaskCard({ task, command, onCommand, replaying = false }: TaskCardProps) {
  // 지난 할 일에는 버튼을 두지 않습니다.
  if (replaying) {
    return (
      <section className="p-task" aria-label="작업자 할 일">
        <span>그때 작업자 할 일: {task.active ? task.title : '없음 · 자동 진행 중'}</span>
      </section>
    );
  }
  const { action } = task;
  const waiting = action !== null && command.kind === 'waiting' && command.command === action.command;
  return (
    <section className={`p-task${task.active ? ' active' : ''}`} aria-live="polite" aria-label="작업자 할 일">
      <span className="p-badge">작업자 할 일</span>
      <div className="p-task-text">
        <b>{task.title}</b>
        <span>{task.detail}</span>
      </div>
      {action && (
        <button type="button" className="p-btn solid" disabled={waiting} onClick={() => onCommand(action.command)}>
          {waiting ? '요청 중…' : action.label}
        </button>
      )}
    </section>
  );
}
