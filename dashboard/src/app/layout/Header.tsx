import type { ReactNode } from 'react';
import { useLiveSnapshot } from '../../features/live';
import type { Tab } from '../HashRoute';
import './Header.css';

const TABS: ReadonlyArray<{ readonly id: Tab; readonly label: string }> = [
  { id: 'live', label: '실시간 관제' },
  { id: 'llm', label: 'LLM 분석' },
];

function Readout({ label, value }: { readonly label: string; readonly value: ReactNode }) {
  return <div className="read"><span className="k">{label}</span><b>{value}</b></div>;
}

function TabBar({ tab, onChange }: { readonly tab: Tab; readonly onChange: (tab: Tab) => void }) {
  return (
    <nav className="tabs" role="tablist">
      {TABS.map((t) => (
        <button key={t.id} role="tab" type="button" aria-selected={tab === t.id} onClick={() => onChange(t.id)}>{t.label}</button>
      ))}
    </nav>
  );
}

function PauseButton({ paused, onToggle }: { readonly paused: boolean; readonly onToggle: () => void }) {
  return (
    <button className="btn" type="button" aria-pressed={paused} onClick={onToggle}>
      <svg width="10" height="10" viewBox="0 0 10 10" aria-hidden="true">
        {paused
          ? <path d="M2 1l7 4-7 4z" fill="currentColor" />
          : <path d="M2 1v8M8 1v8" stroke="currentColor" strokeWidth="2" fill="none" />}
      </svg>
      <span>{paused ? '시작' : '비상 정지'}</span>
    </button>
  );
}

interface HeaderProps {
  readonly tab: Tab;
  readonly onTab: (tab: Tab) => void;
  readonly onPause: () => void;
}

export function Header({ tab, onTab, onPause }: HeaderProps) {
  const live = useLiveSnapshot();
  return (
    <header className="bar">
      <div className="ident"><b>LIMO-01 관제</b><span>손동작 물류 로봇 · Unity 시뮬레이션 · 보기 전용</span></div>
      <Readout label="목적지" value={live.destination} />
      <Readout label="사이클" value={live.cycles} />
      <Readout label="경과" value={live.clock} />
      <div className="grow" />
      <TabBar tab={tab} onChange={onTab} />
      <div><PauseButton paused={live.paused} onToggle={onPause} /></div>
    </header>
  );
}
