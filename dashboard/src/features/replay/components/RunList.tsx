import { useStore } from '../../../shared/hooks/useStore';
import { formatClock } from '../../../shared/lib/math';
import { RESULT_TEXT, runDuration, runLabel, type RunMeta } from '../domain/recording';
import { useReplayServices } from './ReplayContext';
import './replay.css';

export interface RunListViewProps {
  readonly runs: readonly RunMeta[];
  readonly selected: string | null;
  readonly loading: boolean;
  readonly error: string | null;
  readonly onOpen: (run: RunMeta) => void;
}

export function RunListView({ runs, selected, loading, error, onOpen }: RunListViewProps) {
  return (
    <section className="r-list">
      <h3>기록 목록 <small>시작할 때 자동 녹화</small></h3>
      {error !== null && <p role="alert">기록을 읽지 못했어요: {error}</p>}
      {loading && <p>불러오는 중…</p>}
      {!loading && error === null && runs.length === 0 && <p>아직 녹화한 실행이 없어요</p>}
      {runs.map((run) => (
        <button key={run.id} type="button" aria-pressed={run.id === selected} onClick={() => onOpen(run)}>
          <code>{runLabel(run.startedAt)}</code>
          <span>카드 {run.cardId ?? '—'}</span>
          <b className={`is-${run.result}`}>{RESULT_TEXT[run.result]}</b>
          <code>{formatClock(runDuration(run) / 1000)}</code>
        </button>
      ))}
    </section>
  );
}

/** 재현 모드일 때만 보이는 목록 */
export function RunList() {
  const { controller } = useReplayServices();
  const { view, runs, run, loading, error } = useStore(controller.state);
  if (view === null) return null;
  return (
    <RunListView
      runs={runs} selected={run?.id ?? null} loading={loading} error={error}
      onOpen={(next) => void controller.open(next)}
    />
  );
}
