import type { ReactNode } from 'react';
import { cx } from '../../../shared/lib/classNames';
import { Bar, KeyValue, Markdown, StatusBadge, toneClass, type Tone } from '../../../shared/ui';
import { rankedCauses, sourceLabel, type RankedCause } from '../model/storedRuns';
import type { StoredAnalysis, StoredRunDetail } from '../model/types';

const CONFIDENCE_MARK = 0.6;
const STEP_LABEL: Readonly<Record<string, string>> = {
  move: '이동', approach: '접근', grasp: '잡기', carry: '운반', place: '놓기', release: '놓아주기',
};

type Obj = Readonly<Record<string, unknown>>;
const obj = (v: unknown): Obj | null => (v && typeof v === 'object' && !Array.isArray(v) ? (v as Obj) : null);
const arr = (v: unknown): readonly unknown[] => (Array.isArray(v) ? v : []);
const num = (v: unknown, digits = 0): string => (typeof v === 'number' ? v.toFixed(digits) : '—');
const text = (v: unknown): string => (v === null || v === undefined ? '—' : typeof v === 'object' ? JSON.stringify(v) : String(v));

function Section({ title, children }: { readonly title: string; readonly children: ReactNode }) {
  return <div className="stored-sec"><span className="k">{title}</span>{children}</div>;
}

/** FR5 실행 결과: 결과 · 팔 실패 단계 · 카드 인식 · YOLO 재료 인식 */
function Fr5Facts({ summary }: { readonly summary: Obj }) {
  const outcome = obj(summary.outcome);
  const vision = obj(summary.vision);
  const card = obj(vision?.card);
  const tray = obj(vision?.tray);
  const failures = arr(summary.failures).map(obj).filter((f): f is Obj => f !== null);
  const done = outcome?.status === 'done';
  return (
    <>
      <div className="verdict-line">
        <StatusBadge tone={done ? 'go' : 'fault'} icon={done ? 'check' : 'cross'}>{done ? '완료' : '중단'}</StatusBadge>
        <KeyValue label="넣은 개수" value={`${num(outcome?.items_placed)} / ${num(outcome?.items_planned)}`} />
        {outcome?.stopped_by ? <KeyValue label="멈춘 증상" value={text(outcome.stopped_by)} /> : null}
      </div>
      <Section title="팔 실패 단계">
        {failures.length ? (
          <ul>
            {failures.map((f) => (
              <li key={`${text(f.t)}-${text(f.step)}`}>
                <code>{text(f.cause_code)}</code> {text(f.item)} · {STEP_LABEL[text(f.step)] ?? text(f.step)} · 사이클 {text(f.cycle)} 칸 {text(f.slot)}
                {' '}· 시도 {text(f.attempt)} · 속도 {text(f.vel)}% · {num(f.t, 1)} s
                <div className="muted mono">{text(f.detail)}</div>
              </li>
            ))}
          </ul>
        ) : <p className="muted">팔 동작 실패 없음</p>}
      </Section>
      {card && (
        <Section title="카드 인식 (SIFT)">
          <p>
            <StatusBadge tone={card.recognized ? 'go' : 'fault'} small>{card.recognized ? `인식 ${text(card.card_id)}` : '인식 실패'}</StatusBadge>
            {' '}시도 {text(card.attempts)}회 · 특징점 {text(card.best_inliers)} (2등 {text(card.runner_up_inliers)}) · 카드 {text(card.card_px)} px
            {' '}· 카메라 높이 {text(card.camera_height_mm)} mm{card.sharpness !== null && card.sharpness !== undefined ? ` · 선명도 ${text(card.sharpness)}` : ''}
          </p>
        </Section>
      )}
      {tray && (
        <Section title="재료 인식 (YOLO)">
          <p>
            인식 {text(tray.items_seen_first_scan)} / {text(tray.items_expected)}개 · 최저 신뢰도 {num(tray.min_conf, 2)} · 중간값 {num(tray.median_conf, 2)}
            {' '}· 다시 인식 {arr(tray.rescans).length}회
          </p>
          {arr(tray.low_conf_items).map(obj).map((it, i) => it && (
            <div key={`low-${i}`} className="chip">낮은 신뢰도 {text(it.fruit)} {num(it.conf, 2)}</div>
          ))}
          {arr(tray.rescans).map(obj).map((it, i) => it && (
            <div key={`re-${i}`} className="chip">다시 인식 {text(it.fruit)} · 위치 {num(it.moved_from_previous_mm, 1)} mm 이동 · 신뢰도 {num(it.conf, 2)}</div>
          ))}
        </Section>
      )}
    </>
  );
}

function CauseLine({ cause }: { readonly cause: RankedCause }) {
  const conf = typeof cause.confidence === 'number' ? cause.confidence : 0;
  const tone: Tone = cause.cause_code === 'UNKNOWN' || conf < CONFIDENCE_MARK ? 'wait' : 'go';
  return (
    <div className={cx('cause-line', toneClass(tone), cause.rank > 1 && 'r2')}>
      <span className="mono muted">{cause.rank}</span>
      <div>
        <code>{cause.cause_code}</code>
        <div className="cause-desc">{cause.explanation}</div>
        {cause.anomaly && <div className="chips mt4"><span className="chip">{cause.anomaly}</span></div>}
      </div>
      <div>
        <KeyValue label="확신도" value={typeof cause.confidence === 'number' ? cause.confidence.toFixed(2) : 'N/A'} />
        <Bar kind="cbar" className="mt4" fill={conf} marker={CONFIDENCE_MARK} />
      </div>
    </div>
  );
}

const EMPTY_ANALYSIS = { overall_assessment: '아직 분석하지 않았습니다.' } as StoredAnalysis;

/** 저장된 실행 한 건: 실행 정보 카드 + 분석 결과 카드 */
export function StoredRunCards({ detail }: { readonly detail: StoredRunDetail }) {
  // 분석 전 실행(프롬프트만 있음)은 분석 결과가 없다. 화면은 4단계에서 프롬프트·상태를 보여 주도록 바꾼다.
  const analysis = detail.analysis ?? EMPTY_ANALYSIS;
  const byClaude = analysis.source === 'claude_code';
  const ollamaMs = analysis.attempts?.find((a) => a.stage === 'ollama')?.latency_ms;
  return (
    <>
      <div className="card">
        <div className="card-h">
          <b>{detail.robot === 'fr5' ? 'FR5 실행 결과' : 'LIMO 실행 결과'}</b>
          <span className="k">{detail.name} · 시나리오 {text(detail.scenario)}</span>
        </div>
        <div className="card-b">
          {detail.robot === 'fr5' ? <Fr5Facts summary={detail.summary} /> : (
            <Section title="이상 지표">
              <ul>{arr(detail.summary.anomalies).map((a, i) => <li key={i} className="mono">{text(a)}</li>)}</ul>
            </Section>
          )}
        </div>
      </div>

      {analysis.escalated && (
        <div className={cx('esc', toneClass('manual'))}>
          <b>Claude Code로 넘김</b><span>{(analysis.escalation_reasons ?? []).join(', ') || '사유 없음'}</span>
        </div>
      )}
      {(analysis.attempts ?? []).filter((a) => a.error).map((a) => (
        <div key={a.stage} className={cx('esc', toneClass(a.skipped ? 'wait' : 'fault'))}>
          <b>{a.stage} {a.skipped ? '건너뜀' : '실패'}</b><span>{a.error}</span>
        </div>
      ))}

      <div className={cx('card', toneClass(byClaude ? 'manual' : 'wait'))}>
        <div className="card-h">
          <b><span className={cx('who-ic', byClaude ? 'claude' : 'ollama')}>{byClaude ? 'CC' : 'OL'}</span>{sourceLabel(analysis.source)} 분석</b>
          <span className="k">{typeof ollamaMs === 'number' ? `Ollama ${(ollamaMs / 1000).toFixed(1)} s · ` : ''}상태 {text(analysis.status)} · analysis.json</span>
        </div>
        <div className="card-b">
          <p><b>종합 평가</b> {analysis.overall_assessment ?? '(없음)'}</p>
          {rankedCauses(analysis).map((c) => <CauseLine key={`${c.rank}-${c.cause_code}`} cause={c} />)}
          {(analysis.recommended_checks ?? []).length > 0 && (
            <div><b>권장 확인 방법</b><ul>{analysis.recommended_checks?.map((c) => <li key={c}>{c}</li>)}</ul></div>
          )}
        </div>
      </div>
    </>
  );
}

/** analysis/fix.py 의 코드 수정 기록 (results/fix.md) */
export function FixCard({ markdown }: { readonly markdown: string }) {
  return (
    <div className="card">
      <div className="card-h">
        <b><span className="who-ic claude">CC</span>Claude Code 코드 수정 기록</b>
        <span className="k">results/fix.md</span>
      </div>
      <div className="card-b"><Markdown source={markdown} /></div>
    </div>
  );
}
