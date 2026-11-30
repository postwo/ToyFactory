import { useStore } from '../../../shared/hooks/useStore';
import { describeProcess } from '../domain/viewModel';
import { useProcessServices } from './ProcessContext';
import { TaskCard } from './TaskCard';
import './process.css';

/** 본문 왼쪽 열 맨 위: 작업자가 지금 해야 할 일 */
export function OperatorTask() {
  const { store, liveStore, commander } = useProcessServices();
  const { process } = useStore(store.snapshot);
  const command = useStore(commander.status);
  return (
    <div className="process">
      <TaskCard
        task={describeProcess(process).task} command={command} replaying={liveStore !== null}
        onCommand={(next) => commander.send(next)}
      />
    </div>
  );
}
