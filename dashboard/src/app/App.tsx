import { useCallback, useState } from 'react';
import { LiveView } from '../features/live';
import { LlmView } from '../features/llm';
import { DiagnosticPanels, /* DriveMetrics, */ OrderSide, ProcessHeader, ProcessNotices, ProcessOverview } from '../features/process';
// import { VoiceView } from '../features/voice';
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
        hidden={tab !== 'live'} top={<ProcessOverview />} side={<OrderSide />}
        // 주행·인식 지표는 추후 작업이라 뺐습니다. 되살리려면 아래 줄과 위의 import 주석을 풉니다.
        // beside={<DriveMetrics />}
        details={<DiagnosticPanels />}
      />
      {/* 토톡 탭은 숨겼습니다. 되살리려면 아래 줄과 위의 import 주석을 풉니다. */}
      {/* <VoiceView hidden={tab !== 'voice'} /> */}
      <LlmView hidden={tab !== 'llm'} />
    </div>
  );
}
