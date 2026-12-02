import { useStore } from '../../../shared/hooks/useStore';
import { Panel } from '../../../shared/ui';
import { stepOf } from '../domain/steps';
import { AXIS_MIN_S, layoutTimeline, TICK_S, type TimelineBlock, type TimelineLayout } from '../domain/timeline';
import { spacedTicks, timelineScale, type TimelineScale } from '../domain/timelineScale';
import { useProcessServices } from './ProcessContext';
import { useNow } from './useNow';
import './process.css';

const LANES = [{ owner: 'fr5', name: 'FR5' }, { owner: 'limo', name: 'LIMO' }] as const;

/** 분:초 */
export function duration(seconds: number): string {
  const whole = Math.round(seconds);
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`;
}

const STATUS_TEXT = { done: '', current: ' · 진행 중', predicted: ' · 예상' } as const;

function Block({ block, scale }: { readonly block: TimelineBlock; readonly scale: TimelineScale }) {
  const step = stepOf(block.step);
  const seconds = block.endS - block.startS;
  const title = `R${block.round} ${step.no}. ${step.title} ${duration(seconds)}${STATUS_TEXT[block.status]}`;
  return (
    <span
      className={`p-tl-block is-${block.status}`} title={title}
      style={{ left: `${scale(block.startS)}%`, width: `${scale(block.endS) - scale(block.startS)}%` }}
    >
      <span>{Math.round(seconds)}초</span>
    </span>
  );
}

interface TimelineViewProps {
  /** 기록이 없으면 null */
  readonly layout: TimelineLayout | null;
  readonly partial: boolean;
}

/** 기록이 없을 때도 빈 축(0~16분)과 FR5·LIMO 줄은 보여 줍니다. */
export const EMPTY_LAYOUT: TimelineLayout = {
  axisS: AXIS_MIN_S,
  ticksS: Array.from({ length: AXIS_MIN_S / TICK_S + 1 }, (_, i) => i * TICK_S),
  lanes: { fr5: [], limo: [] },
  marks: [],
  round2AtS: null,
  longest: null,
};

export function TimelineView({ layout: recorded, partial }: TimelineViewProps) {
  const layout = recorded ?? EMPTY_LAYOUT;
  const scale: TimelineScale = timelineScale(layout);
  const at = (seconds: number) => ({ left: `${scale(seconds)}%` });
  const longest = layout.longest;
  return (
    <Panel
      title="단계별 타임라인" className="span2 p-timeline"
      note={recorded === null ? '아직 기록 없음 · 작업을 시작하면 그려져요' : `숫자 = 걸린 초 · 굵은 테두리 = 지금 · 점선 = 아직 안 한 단계(1라운드 시간)${partial ? ' · 시작을 보지 못해 처음 받은 사건부터' : ''}`}
      aside={longest && (
        <span className="tl-longest">
          가장 긴 단계 <b>{longest.step}. {stepOf(longest.step).title}</b>
          {longest.roundSeconds.map((seconds, i) => seconds !== null && <span key={i} className="mono"> · R{i + 1} {duration(seconds)}</span>)}
        </span>
      )}
    >
      <>
        <div className="p-tl-row p-tl-axis">
          <span />
          <div>{spacedTicks(layout.ticksS, scale).map((tick) => <small key={tick} style={at(tick)}>{tick / 60}분</small>)}</div>
        </div>
        {LANES.map(({ owner, name }) => (
          <div key={owner} className={`p-tl-row owner-${owner}`}>
            <span>{name}</span>
            <div className="p-tl-lane">
              {layout.lanes[owner].map((block) => (
                <Block key={`${block.status}-${block.round}-${block.step}-${block.startS}`} block={block} scale={scale} />
              ))}
              {layout.round2AtS !== null && <i className="p-tl-round" style={at(layout.round2AtS)} />}
            </div>
          </div>
        ))}
        <div className="p-tl-row">
          <span>사건</span>
          <div className="p-tl-marks">
            {layout.round2AtS !== null && <small style={at(layout.round2AtS)}>2라운드 →</small>}
            {layout.marks.map((mark, i) => (
              // 같은 시각에 사건이 겹칠 수 있어 번호를 함께 씁니다.
              <b key={`${i}-${mark.atS}`} style={at(mark.atS)} title={`${duration(mark.atS)} ${mark.label}`}>◆</b>
            ))}
          </div>
        </div>
        {layout.marks.length > 0 && (
          <ul className="p-tl-list">
            {layout.marks.map((mark, i) => <li key={`${i}-${mark.atS}`}>◆ {duration(mark.atS)} {mark.label}</li>)}
          </ul>
        )}
      </>
    </Panel>
  );
}

export function TimelinePanel() {
  const { timeline, clock } = useProcessServices();
  const record = useStore(timeline.record);
  const running = record?.segments.some((segment) => segment.end === null) ?? false;
  const now = useNow(clock, running, 500);
  return <TimelineView layout={record && layoutTimeline(record, now)} partial={record?.partial ?? false} />;
}
