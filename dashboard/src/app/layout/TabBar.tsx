import type { Tab } from '../HashRoute';
import './TabBar.css';

const TABS: ReadonlyArray<{ readonly id: Tab; readonly label: string }> = [
  { id: 'live', label: '실시간 관제' },
  { id: 'voice', label: 'AI 대화' },
  { id: 'llm', label: 'LLM 분석' },
];

export function TabBar({ tab, onTab }: { readonly tab: Tab; readonly onTab: (tab: Tab) => void }) {
  return (
    <nav className="tabs" role="tablist">
      {TABS.map((t) => (
        <button key={t.id} role="tab" type="button" aria-selected={tab === t.id} onClick={() => onTab(t.id)}>{t.label}</button>
      ))}
    </nav>
  );
}
