import type { ReactNode } from 'react';
import { formatClock } from '../../../shared/lib/math';

/** 대기 중에는 0, 시작을 못 본 실행은 — */
export function elapsedText(seconds: number | null, idle: boolean): string {
  if (seconds !== null) return formatClock(seconds);
  return idle ? formatClock(0) : '—';
}

function Readout({ label, value }: { readonly label: string; readonly value: string }) {
  return <div className="ri"><span className="ri-l">{label}</span><span className="ri-v mono">{value}</span></div>;
}

export interface TopBarProps {
  readonly elapsed: string;
  /** 데모면 상황 이름 */
  readonly demo: string | null;
  /** 가운데 빈 자리에 두는 것 */
  readonly middle?: ReactNode;
  /** 연결 요약 */
  readonly connection?: ReactNode;
  readonly controls: ReactNode;
}

/** 모든 탭 공통 상단 바: 이름 · 경과 시간 · 연결 요약 · 제어 버튼과 비상 정지 */
export function TopBar({ elapsed, demo, middle, connection, controls }: TopBarProps) {
  return (
    <div className="topbar">
      <div className="brand">
        <h1>ToyFactory 관제</h1>
        <div className="subtitle">FR5 키팅·꼬챙이 공정 · LIMO 운반</div>
        {demo !== null && <span className="p-demo">데모({demo}) · 실제 로봇 신호가 아닙니다</span>}
      </div>
      <div className="topbar-mid">{middle}</div>
      <div className="runinfo">
        <Readout label="경과 시간" value={elapsed} />
      </div>
      {connection}
      {controls}
    </div>
  );
}
