import { cycleTheme, THEME_LABEL, useThemeMode } from '../../shared/theme/ThemeMode';
import type { Tab } from '../HashRoute';
import './TabBar.css';

const TABS: ReadonlyArray<{ readonly id: Tab; readonly label: string }> = [
  { id: 'live', label: '실시간 관제' },
  // 토톡 탭은 숨겼습니다. 되살리려면 아래 줄과 App.tsx·HashRoute.ts 의 주석을 풉니다.
  // { id: 'voice', label: 'AI 대화 · 토톡' },
  { id: 'llm', label: 'LLM 분석' },
];

export function TabBar({ tab, onTab }: { readonly tab: Tab; readonly onTab: (tab: Tab) => void }) {
  const theme = useThemeMode();
  return (
    <nav className="tabs" role="tablist">
      {TABS.map((t) => (
        <button key={t.id} className="tab" role="tab" type="button" aria-selected={tab === t.id} onClick={() => onTab(t.id)}>{t.label}</button>
      ))}
      <span className="grow" />
      <button type="button" className="theme-btn" onClick={cycleTheme}>테마: {THEME_LABEL[theme]}</button>
    </nav>
  );
}
