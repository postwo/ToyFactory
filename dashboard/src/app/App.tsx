import { useCallback, useState } from 'react';
import { LiveView } from '../features/live';
import { LlmView } from '../features/llm';
import { DiagnosticPanels, DriveMetrics, OrderSide, ProcessHeader, ProcessNotices, ProcessOverview } from '../features/process';
import { VoiceView } from '../features/voice';
import { HashRoute, type Tab } from './HashRoute';
import { ConnectionSummary } from './layout/ConnectionSummary';
import { TabBar } from './layout/TabBar';
import './App.css';

export function App() {
  const [tab, setTab] = useState<Tab>(HashRoute.initialTab);

  const selectTab = useCallback((next: Tab) => {
    setTab(next);
    HashRoute.showTab(next);
  }, []);

  return (
    <div className="app">
      {/* 비상 정지가 어느 탭에서도 보이도록 상단 바는 화면 위에 붙여 둡니다. */}
      <header className="top">
        <ProcessHeader connection={<ConnectionSummary />} />
        <TabBar tab={tab} onTab={selectTab} />
      </header>
      <ProcessNotices />
      <LiveView
        hidden={tab !== 'live'} top={<ProcessOverview />} side={<OrderSide />} beside={<DriveMetrics />}
        details={<DiagnosticPanels />}
      />
      <VoiceView hidden={tab !== 'voice'} />
      <LlmView hidden={tab !== 'llm'} />
    </div>
  );
}
