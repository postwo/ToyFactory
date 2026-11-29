import type { ReactNode } from 'react';
import { formatClock } from '../../../shared/lib/math';
import type { Round } from '../domain/events';

/** 대기 중에는 0, 시작을 못 본 실행은 — */
export function elapsedText(seconds: number | null, idle: boolean): string {
  if (seconds !== null) return formatClock(seconds);
  return idle ? formatClock(0) : '—';
}

function Readout({ label, value }: { readonly label: string; readonly value: string }) {
  return <div className="p-read"><span>{label}</span><b>{value}</b></div>;
}

export interface TopBarProps {
  readonly round: Round;
  readonly elapsed: string;
  /** 데모면 상황 이름 */
  readonly demo: string | null;
  readonly engineer: boolean;
  /** 없으면 엔지니어 모드 버튼을 숨깁니다. */
  readonly onEngineer?: (on: boolean) => void;
  readonly controls: ReactNode;
  readonly tools?: ReactNode;
}

export function TopBar({ round, elapsed, demo, engineer, onEngineer, controls, tools }: TopBarProps) {
  return (
    <header className="p-card p-top">
      <div className="p-ident">
        <div>
          <b>ToyFactory 관제</b>
          {demo !== null && <span className="p-demo">데모({demo}) · 실제 로봇 신호가 아닙니다</span>}
        </div>
        <span>FR5 키팅·꼬챙이 공정 · LIMO 운반 · Unity 디지털트윈</span>
      </div>
      <Readout label="라운드" value={`${round} / 2`} />
      <Readout label="경과" value={elapsed} />
      <div className="p-grow" />
      {tools}
      {onEngineer && (
        <button type="button" className="p-btn toggle" aria-pressed={engineer} onClick={() => onEngineer(!engineer)}>
          <span className="p-knob" aria-hidden="true" />
          엔지니어 모드 {engineer ? 'ON' : 'OFF'}
        </button>
      )}
      {controls}
    </header>
  );
}
