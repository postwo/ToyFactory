import { useCallback, useEffect, useState } from 'react';
import { LiveView, useEngine, type Mode } from '../features/live';
import { LlmView } from '../features/llm';
import { ScenarioView } from '../features/scenario';
import { HashRoute, type Tab } from './HashRoute';
import { Footer } from './layout/Footer';
import { Header } from './layout/Header';
import './App.css';

export function App() {
  const engine = useEngine();
  const [tab, setTab] = useState<Tab>(HashRoute.initialTab);

  useEffect(() => {
    engine.start();
    engine.setMode(HashRoute.initialMode());
    return () => engine.stop();
  }, [engine]);

  useEffect(() => {
    engine.setVisible(tab === 'live');
  }, [engine, tab]);

  const selectTab = useCallback((next: Tab) => {
    setTab(next);
    HashRoute.showTab(next);
  }, []);

  const selectMode = useCallback((mode: Mode) => {
    selectTab('live');
    engine.setMode(mode);
    HashRoute.showMode(mode);
  }, [engine, selectTab]);

  return (
    <div className="wrap">
      <Header tab={tab} onTab={selectTab} onMode={selectMode} onPause={() => engine.togglePause()} />
      <LiveView hidden={tab !== 'live'} />
      <ScenarioView hidden={tab !== 'test'} onOpenLlm={() => selectTab('llm')} />
      <LlmView hidden={tab !== 'llm'} />
      <Footer />
    </div>
  );
}
