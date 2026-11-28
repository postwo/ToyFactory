import { useCallback, useState } from 'react';
import { LiveView } from '../features/live';
import { LlmView } from '../features/llm';
import { EngineerPanels, OrderPlaceholder, ProcessHeader } from '../features/process';
import { HashRoute, type Tab } from './HashRoute';
import { TabBar } from './layout/TabBar';
import './App.css';

export function App() {
  const [tab, setTab] = useState<Tab>(HashRoute.initialTab);
  const [engineer, setEngineer] = useState(false);

  const selectTab = useCallback((next: Tab) => {
    setTab(next);
    HashRoute.showTab(next);
  }, []);

  const live = tab === 'live';
  return (
    <div className="wrap">
      <TabBar tab={tab} onTab={selectTab} />
      {/* 비상 정지는 어느 탭에서도 보여야 하므로 상단 바는 항상 그립니다. */}
      <ProcessHeader compact={!live} engineer={engineer} onEngineer={setEngineer} />
      <LiveView hidden={!live} engineer={engineer} side={<OrderPlaceholder />} details={<EngineerPanels />} />
      <LlmView hidden={live} />
    </div>
  );
}
