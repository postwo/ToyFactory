import { useCallback, useState } from 'react';
import { LiveView } from '../features/live';
import { LlmView } from '../features/llm';
import { EngineerPanels, OperatorTask, OrderSide, ProcessHeader } from '../features/process';
import { RecordTools, ReplayBar, RunList, useReplayServices } from '../features/replay';
import { useStore } from '../shared/hooks/useStore';
import { cx } from '../shared/lib/classNames';
import { VoiceView } from '../features/voice';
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
  const { controller } = useReplayServices();
  const replaying = useStore(controller.state).view !== null;
  // 재현 중에는 엔지니어 모드를 고정합니다.
  const engineering = engineer || replaying;
  return (
    <div className={cx('wrap', replaying && 'replaying')}>
      <TabBar tab={tab} onTab={selectTab} />
      {/* 비상 정지는 어느 탭에서도 보여야 하므로 상단 바는 항상 그립니다. */}
      <ReplayBar />
      <ProcessHeader
        compact={!live} engineer={engineering} onEngineer={setEngineer}
        tools={<RecordTools engineer={engineering && live} />}
      />
      <LiveView
        hidden={!live} engineer={engineering} lead={<OperatorTask />} side={<OrderSide />} details={<EngineerPanels top={<RunList />} />}
        unityNote={replaying ? '재현 중 · /replay/* 발행 (Unity 재현 모드 전까지 이 영상은 실시간)' : undefined}
      />
      <VoiceView hidden={tab !== 'voice'} />
      <LlmView hidden={tab !== 'llm'} />
    </div>
  );
}
