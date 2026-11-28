import { useStore } from '../../../shared/hooks/useStore';
import { activeRule, logRows, METRICS, PRIORITY_RULES, RECEPTION_TOPICS, type LogRow } from '../domain/engineer';
import { useProcessServices } from './ProcessContext';
import './process.css';

export function MetricsPanel() {
  return (
    <section className="p-card p-panel">
      <h3>주행·인식 지표 <small>데이터 연결 전</small></h3>
      <div className="p-metrics">
        {METRICS.map((metric) => (
          <div key={metric.label}><span>{metric.label}</span><b>—</b><small>{metric.hint}</small></div>
        ))}
      </div>
    </section>
  );
}

export function PriorityPanel({ active }: { readonly active: number | null }) {
  return (
    <section className="p-card p-panel">
      <h3>우선순위 — 지금 이기는 규칙</h3>
      <ol className="p-rules">
        {PRIORITY_RULES.map((rule, i) => (
          <li key={rule.label} className={active === i + 1 ? 'on' : undefined} aria-current={active === i + 1 || undefined}>
            <b>{i + 1}</b><span>{rule.label}</span><small>{rule.scope}</small>
          </li>
        ))}
      </ol>
    </section>
  );
}

export function ReceptionPanel() {
  return (
    <section className="p-card p-panel">
      <h3>데이터 수신 상태 <small>마지막 수신 / 끊김 기준 · 데이터 연결 전</small></h3>
      <ul className="p-rows">
        {RECEPTION_TOPICS.map((topic) => (
          <li key={topic.name}>
            <code>{topic.name}</code>
            {topic.unityInput && <em>Unity 입력</em>}
            <span>— / {topic.limitS.toFixed(1)} s</span>
            <b>대기</b>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function EventLogPanel({ rows }: { readonly rows: readonly LogRow[] }) {
  return (
    <section className="p-card p-panel">
      <h3>상태 전이 로그 <small>/state_event · 최신 순</small></h3>
      <ul className="p-rows p-log">
        {rows.length === 0 && <li>아직 기록 없음</li>}
        {rows.map((row, i) => (
          // 같은 시각에 같은 코드가 올 수 있어 뒤에서부터 센 번호를 함께 씁니다.
          <li key={`${rows.length - i}-${row.code}`}><time>{row.time}</time><span>{row.text}</span><code>{row.code}</code></li>
        ))}
      </ul>
    </section>
  );
}

/** 본문 아래에 펼쳐지는 진단 패널. 두 열을 따로 쌓습니다. */
export function EngineerPanels() {
  const { store } = useProcessServices();
  const { process, history } = useStore(store.snapshot);
  return (
    <aside className="process p-engineer" aria-label="엔지니어 패널">
      <div>
        <MetricsPanel />
        <PriorityPanel active={activeRule(process)} />
      </div>
      <div>
        <ReceptionPanel />
        <EventLogPanel rows={logRows(history, process.startedAt)} />
      </div>
    </aside>
  );
}
