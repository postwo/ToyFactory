import { formatClock } from '../../../shared/lib/math';
import { Panel, Pill } from '../../../shared/ui';
import { LINE_LENGTH } from '../domain/cards';
import { fruitName } from '../domain/fruitNames';
import type { DoneSummary, KitboxView } from '../domain/kitbox';
import { stepOf, type StepNo } from '../domain/steps';
import { FruitIcon } from './FruitIcon';

const clock = (seconds: number | null) => (seconds === null ? '—' : formatClock(seconds).replace(/\.\d$/, ''));

/** 빈 칸 그림: 칸 바닥과 점선 테두리. 어느 물품이 들어갈지는 정해 두지 않습니다. */
function EmptySlotIcon() {
  return (
    <svg className="p-fruit empty-slot" width="30" height="30" viewBox="0 0 32 32" aria-hidden="true">
      <rect x="4" y="6" width="24" height="20" rx="3" fill="none" stroke="currentColor" strokeWidth="1.6" strokeDasharray="3 2.5" />
      <path d="M9 21h14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

export function KitboxPanel({ view }: { readonly view: KitboxView | null }) {
  if (view === null) {
    return (
      <Panel title="키트박스" label="키트박스" aside={<Pill kind="idle">… 대기</Pill>} padded={false}>
        <div className="panel-empty">키팅 전 — 시작하면 넣은 칸이 채워져요</div>
      </Panel>
    );
  }
  return (
    <Panel
      title="키트박스" label="키트박스" note="칸 번호 = 실제 키트박스 칸"
      aside={<span className="mono kb-count">{view.placed} / {LINE_LENGTH}</span>}
    >
      <div className="kb-head">
        <span className="big">{view.headline}</span>
        {view.where && <span className="muted">{view.where}</span>}
        {view.unknownSlot.length > 0 && (
          <span className="muted">칸 모름: {view.unknownSlot.map(fruitName).join(', ')}</span>
        )}
      </div>
      <ol className="kbox">
        {view.cells.map((cell) => (
          <li key={cell.no} className={cell.fruit ? 'kcell' : 'kcell empty'}>
            <span className="no">{cell.no}</span>
            {cell.fruit
              ? (
                <>
                  <span className={cell.missing ? 'ghost' : undefined}><FruitIcon fruit={cell.fruit} /></span>
                  <span className="fn">{fruitName(cell.fruit)}</span>
                  {cell.missing && <span className="tg miss">✕ 없음</span>}
                </>
              )
              : <><EmptySlotIcon /><span className="tg">비어 있음</span></>}
          </li>
        ))}
      </ol>
    </Panel>
  );
}

export interface DonePanelProps {
  readonly summary: DoneSummary;
  readonly longest: { readonly step: StepNo; readonly roundSeconds: readonly [number | null, number | null] } | null;
}

export function DonePanel({ summary, longest }: DonePanelProps) {
  const stops = [
    `패킹 재시도 ${summary.retries}회`, `사람 감지 ${summary.personStops}회`, ...(summary.pauses ? [`작업자 정지 ${summary.pauses}회`] : []),
  ].join(' · ');
  const longestText = longest
    ? `${longest.step}. ${stepOf(longest.step).title}${longest.roundSeconds.map((s, i) => (s === null ? '' : ` · R${i + 1} ${clock(s)}`)).join('')}`
    : '—';
  return (
    <Panel title="결과 요약" label="결과 요약" aside={<Pill kind="ok">✓ 완료</Pill>}>
      <div className="ds-grid">
        <div className="ds-big"><span className="ds-k">총 소요 시간</span><span className="v mono">{clock(summary.totalS)}</span></div>
        <div><div className="ds-k">라운드 1</div><div className="ds-v mono">{clock(summary.roundS[0])}</div></div>
        <div><div className="ds-k">라운드 2</div><div className="ds-v mono">{clock(summary.roundS[1])}</div></div>
        <div><div className="ds-k">재시도 · 정지</div><div className="ds-v">{stops}</div></div>
        <div><div className="ds-k">가장 오래 걸린 단계</div><div className="ds-v">{longestText}</div></div>
      </div>
    </Panel>
  );
}
