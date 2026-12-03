import { cx } from '../../../shared/lib/classNames';
import { toneClass } from '../../../shared/ui';
import type { ConnectionStatus } from '../service/LlmService';
import { useLlm, useLlmState } from './LlmContext';

/** 주소 칸: .env 값을 글자로만 보여 준다 (화면에서 바꾸지 않음) */
function Endpoint({ label, address, status }: { readonly label: string; readonly address: string; readonly status: ConnectionStatus }) {
  return (
    <div className={cx('llm-ep', toneClass(status.tone))}>
      <span className="llm-ep-k">{label}</span>
      <code className="llm-ep-addr" title={address}>{address}</code>
      <span className="llm-ep-st"><i />{status.text}</span>
    </div>
  );
}

/** LLM 분석 탭 위 상태 띠: 연결 주소·상태, 모델 선택, 오늘 넘김 수 */
export function ConnectionBar() {
  const llm = useLlm();
  const { settings, models, ollamaStatus, bridgeStatus, aiStatus, escalations, escalationLimit, connectionMessage } = useLlmState();
  return (
    <section className="llm-strip" aria-label="LLM 연결">
      <div className="llm-eps">
        <Endpoint label="AI 서버" address={settings.aiServerHost} status={aiStatus} />
        <Endpoint label="Ollama · PC 1" address={settings.ollamaHost} status={ollamaStatus} />
        <div className="llm-ep llm-model">
          <label className="llm-ep-k" htmlFor="llm-model">모델</label>
          <input
            id="llm-model"
            list="llm-models"
            spellCheck={false}
            value={settings.model}
            onChange={(e) => llm.setModel(e.target.value)}
          />
          <datalist id="llm-models">
            {models.map((m) => <option key={m} value={m} />)}
          </datalist>
        </div>
        <Endpoint label="Claude Code 브리지 · PC 2" address={settings.bridgeHost} status={bridgeStatus} />
      </div>
      <div className="llm-side">
        <div className="llm-count">
          <small>오늘 Claude 넘김</small>
          <p><b>{escalations}</b> / {escalationLimit}</p>
        </div>
        <div className="llm-actions">
          <button className="btn sm" type="button" onClick={() => void llm.probe()}>연결 확인</button>
          <button className="btn sm" type="button" onClick={() => void llm.loadStoredRuns()}>결과 새로 읽기</button>
        </div>
      </div>
      <p className="llm-msg" aria-live="polite">{connectionMessage}</p>
    </section>
  );
}
