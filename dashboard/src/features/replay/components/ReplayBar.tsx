import { useStore } from '../../../shared/hooks/useStore';
import { formatClock } from '../../../shared/lib/math';
import { positionBefore, RESULT_TEXT, runDuration, runLabel, type RunMeta } from '../domain/recording';
import { useReplayServices } from './ReplayContext';
import './replay.css';

export interface ReplayBarViewProps {
  readonly run: RunMeta | null;
  readonly position: number;
  readonly playing: boolean;
  readonly onExit: () => void;
  readonly onToggle: () => void;
  readonly onSeek: (position: number) => void;
}

export function ReplayBarView({ run, position, playing, onExit, onToggle, onSeek }: ReplayBarViewProps) {
  return (
    <section className="r-bar" aria-label="재현 컨트롤">
      <div className="r-line">
        <b className="r-tag">재현 중</b>
        <span className="r-name">
          {run
            ? `${runLabel(run.startedAt)} · 카드 ${run.cardId ?? '—'} · ${RESULT_TEXT[run.result]}${run.gaps ? ' · 빠진 구간 있음' : ''}`
            : '아래 기록 목록에서 실행을 골라 주세요'}
        </span>
        <button type="button" className="r-btn" onClick={onExit}>실시간으로 돌아가기</button>
        {run && <button type="button" className="r-btn" onClick={onToggle}>{playing ? '⏸ 일시정지' : '▶ 재생'}</button>}
      </div>
      {run && (
        <>
          {run.events.length > 0 && (
            <div className="r-events">
              {run.events.map((event, i) => (
                // 같은 시각에 사건이 겹칠 수 있어 번호를 함께 씁니다.
                <button key={`${i}-${event.t}`} type="button" onClick={() => onSeek(positionBefore(run, event))}>
                  ◆ {formatClock((event.t - run.startedAt) / 1000)} {event.label}
                </button>
              ))}
            </div>
          )}
          <input
            type="range" min={0} max={runDuration(run)} step={100} value={position} aria-label="재현 시점"
            onChange={(change) => onSeek(Number(change.target.value))}
          />
          <div className="r-line">
            <span>사건을 누르면 그 5초 전으로 이동해요</span>
            <code>{formatClock(position / 1000)} / {formatClock(runDuration(run) / 1000)}</code>
          </div>
        </>
      )}
    </section>
  );
}

export function ReplayBar() {
  const { controller } = useReplayServices();
  const { view, run, position, playing } = useStore(controller.state);
  if (view === null) return null;
  return (
    <ReplayBarView
      run={run} position={position} playing={playing}
      onExit={() => controller.exit()}
      onToggle={() => (playing ? controller.pause() : controller.play())}
      onSeek={(next) => controller.seek(next)}
    />
  );
}
