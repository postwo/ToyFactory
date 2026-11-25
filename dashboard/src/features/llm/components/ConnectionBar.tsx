import { cx } from '../../../shared/lib/classNames';
import { toneClass } from '../../../shared/ui';
import type { ConnectionStatus, LlmSettings } from '../service/LlmService';
import { useLlm, useLlmState } from './LlmContext';

type TextSetting = Exclude<keyof LlmSettings, 'demo'>;

const FIELDS: ReadonlyArray<{ readonly key: TextSetting; readonly label: string; readonly type: 'url' | 'text' }> = [
  { key: 'ollamaHost', label: 'Ollama 주소 · PC 1', type: 'url' },
  { key: 'model', label: '모델', type: 'text' },
  { key: 'bridgeHost', label: 'Claude Code 브리지 · PC 2', type: 'url' },
  { key: 'aiServerHost', label: 'AI 서버 · 저장된 결과', type: 'url' },
];

function StatusDot({ status }: { readonly status: ConnectionStatus }) {
  return <span className={cx('dotst', toneClass(status.tone))}><i />{status.text}</span>;
}

export function ConnectionBar() {
  const llm = useLlm();
  const { settings, ollamaStatus, bridgeStatus, aiStatus, escalations, escalationLimit, connectionMessage } = useLlmState();
  return (
    <section className="sheet conn" aria-label="LLM 연결">
      {FIELDS.map((field) => (
        <div key={field.key} className="fld">
          <label className="k" htmlFor={`llm-${field.key}`}>{field.label}</label>
          <input
            id={`llm-${field.key}`}
            type={field.type}
            spellCheck={false}
            value={settings[field.key]}
            onChange={(e) => llm.updateSettings({ [field.key]: e.target.value })}
          />
        </div>
      ))}
      <label className="chk">
        <input type="checkbox" checked={settings.demo} onChange={(e) => llm.updateSettings({ demo: e.target.checked })} /> 시연 모드
      </label>
      <button className="btn" type="button" onClick={() => void llm.probe()}>연결 확인</button>
      <StatusDot status={ollamaStatus} />
      <StatusDot status={bridgeStatus} />
      <StatusDot status={aiStatus} />
      {!settings.demo && <button className="btn" type="button" onClick={() => void llm.loadStoredRuns()}>결과 새로 읽기</button>}
      <span className="dotst push"><span className="k">오늘 넘김</span><b className="mono">{escalations} / {escalationLimit}</b></span>
      <div className="connmsg">{connectionMessage}</div>
    </section>
  );
}
