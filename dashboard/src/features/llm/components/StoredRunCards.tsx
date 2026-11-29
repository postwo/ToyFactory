import { useEffect, useState, type ReactNode } from 'react';
import { cx } from '../../../shared/lib/classNames';
import { Bar, KeyValue, Markdown, StatusBadge, toneClass, type Tone } from '../../../shared/ui';
import { rankedCauses, sourceLabel, type RankedCause } from '../model/storedRuns';
import { formatTime } from '../model/time';
import type { StoredAnalysis, StoredRunDetail } from '../model/types';
import { useLlm } from './LlmContext';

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
      <StopPoint stop={obj(outcome?.motion_stopped_midway)} />
      <HumanNotes notes={arr(summary.human_notes).map(obj).filter((n): n is Obj => n !== null)} />
      {outcome?.reason ? <Section title="끝낼 때 남긴 이유"><p>{text(outcome.reason)}</p></Section> : null}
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

/** 이동 중 멈춤(비상정지): 어느 단계·재료에서 멈췄고 누른 사람이 남긴 이유 */
function StopPoint({ stop }: { readonly stop: Obj | null }) {
  if (!stop) return null;
  const reason = stop.estop_reason_by_human;
  return (
    <Section title="이동 중 멈춤 (비상정지)">
      <p>
        {STEP_LABEL[text(stop.step)] ?? text(stop.step)} 단계 · 재료 {text(stop.item)} · SDK {text(stop.sdk_code)}
      </p>
      {reason
        ? <p><b>누른 사람이 남긴 이유</b> {text(reason)}</p>
        : <p className="muted">누른 사람이 남긴 이유가 없습니다. 아래 증거 사진을 보고 원인을 확인하세요.</p>}
    </Section>
  );
}

/** 사람이 남긴 메모 (fr5_run note, 대시보드). 정정된 메모는 흐리게. */
function HumanNotes({ notes }: { readonly notes: readonly Obj[] }) {
  if (!notes.length) return null;
  return (
    <Section title={`사람 메모 ${notes.length}개`}>
      <ul>
        {notes.map((n, i) => (
          <li key={`${text(n.t)}-${i}`} className={n.superseded ? 'muted' : undefined}>
            {n.item ? <code>{text(n.item)}</code> : null} {text(n.text)}
            {n.superseded ? ' (정정됨)' : ''}
          </li>
        ))}
      </ul>
    </Section>
  );
}

/** 사람 메모 남기기: 비상정지를 누른 이유나 본 것. 저장하면 프롬프트를 다시 만들고 '다시 분석 필요' 가 된다. */
function NoteForm({ detail }: { readonly detail: StoredRunDetail }) {
  const llm = useLlm();
  const outcome = obj(detail.summary.outcome);
  const stop = obj(outcome?.motion_stopped_midway);
  const needsReason = Boolean(stop && !stop.estop_reason_by_human);
  const [kind, setKind] = useState<'estop_reason' | 'note'>(needsReason ? 'estop_reason' : 'note');
  const [value, setValue] = useState('');
  const [saving, setSaving] = useState(false);
  if (detail.robot !== 'fr5') return null;
  const save = async () => {
    setSaving(true);
    const ok = await llm.addNote(value, kind, stop ? text(stop.item) : null);
    setSaving(false);
    if (ok) setValue('');
  };
  return (
    <Section title={needsReason ? '비상정지 이유 남기기 (누른 사람)' : '사람 메모 남기기'}>
      <div className="seg" role="group" aria-label="메모 종류">
        <button type="button" aria-pressed={kind === 'estop_reason'} onClick={() => setKind('estop_reason')}>비상정지 이유</button>
        <button type="button" aria-pressed={kind === 'note'} onClick={() => setKind('note')}>일반 메모</button>
      </div>
      <textarea className="note-input" value={value} maxLength={500} onChange={(e) => setValue(e.target.value)}
        placeholder={kind === 'estop_reason' ? '예: 정면에 무늬 면이 보이는데 그대로 내려가 민무늬 면을 잡으려 해서 멈춤' : '예: 오렌지가 작업박스 벽에 기대 있었음'} />
      <div className="comprow">
        <span className="muted">실행 로그에 사람 메모로 남고, LLM 은 이것을 가장 강한 근거로 씁니다.</span>
        <button className="btn" type="button" disabled={saving || !value.trim()} onClick={() => void save()}>
          {saving ? '저장 중…' : '메모 저장'}
        </button>
      </div>
    </Section>
  );
}

/** 실행 상태(results/status.json)와 확인 필요 표시 */
function StateStrip({ detail }: { readonly detail: StoredRunDetail }) {
  const state = detail.state ?? (detail.analysis ? 'done' : 'prompt_ready');
  const label: Readonly<Record<string, [Tone, string]>> = {
    prompt_ready: ['hold', '분석 전 (프롬프트만 있음)'], pending: ['hold', '분석 대기'], analyzing: ['wait', '분석 중'],
    failed: ['fault', '분석 실패'], stale: ['wait', '다시 분석 필요'], done: ['go', '분석 완료'],
  };
  const [tone, name] = label[state] ?? ['hold', state];
  return (
    <>
      {state !== 'done' && (
        <div className={cx('esc', toneClass(tone))}><b>{name}</b><span>{detail.state_reason ?? ''}</span></div>
      )}
      {detail.needs_review && (
        <div className={cx('esc', toneClass('alert'))}>
          <b>확인 필요</b><span>{detail.review_reason ?? 'LLM 결과를 그대로 믿지 말고 증거 사진을 보고 확인하세요.'}</span>
        </div>
      )}
    </>
  );
}

/** 증거 사진: 멈춘 단계의 손목 카메라 사진. 누르면 크게 본다. AI 서버에서 토큰을 붙여 받는다. */
function EvidenceGallery({ detail }: { readonly detail: StoredRunDetail }) {
  const llm = useLlm();
  const files = detail.evidence ?? [];
  const [urls, setUrls] = useState<Readonly<Record<string, string>>>({});
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const key = `${detail.name}|${detail.updated_at ?? ''}|${files.map((f) => f.file).join(',')}`;

  useEffect(() => {
    let alive = true;
    const made: string[] = [];
    setUrls({});
    setError(null);
    void Promise.all(files.map(async (f) => {
      const url = await llm.evidenceImageUrl(detail.name, f.file);
      made.push(url);
      if (alive) setUrls((u) => ({ ...u, [f.file]: url }));
    })).catch((e: unknown) => alive && setError(String(e)));
    return () => {
      alive = false;
      made.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [key]);   // 실행·사진 목록이 바뀔 때만 다시 받는다

  if (!files.length) return null;
  return (
    <Section title={`증거 사진 ${files.length}장 (멈춘 단계)`}>
      {error && <p className="muted">사진을 받지 못했습니다: {error}</p>}
      <div className="evidence-grid">
        {files.map((f) => (
          <button key={f.file} type="button" className="evidence-thumb" onClick={() => setOpen(f.file)} title={f.caption}>
            {urls[f.file] ? <img src={urls[f.file]} alt={f.caption || f.file} /> : <span className="muted">불러오는 중</span>}
            <small>{f.caption || f.file}</small>
          </button>
        ))}
      </div>
      {open && urls[open] && (
        <div className="evidence-modal" role="dialog" aria-label="증거 사진" onClick={() => setOpen(null)}>
          <img src={urls[open]} alt={open} />
          <small>{files.find((f) => f.file === open)?.caption ?? open} · 누르면 닫힘</small>
        </div>
      )}
    </Section>
  );
}

/** LLM 에 보낸(보낼) 프롬프트 원문. 분석 전이면 펼쳐 둔다. */
function PromptBox({ detail }: { readonly detail: StoredRunDetail }) {
  if (!detail.prompt) return null;
  return (
    <details className="prompt-box" open={!detail.analysis}>
      <summary>LLM 프롬프트 (prompts/cause_prompt.txt, {detail.prompt.length.toLocaleString()}자)</summary>
      <pre className="json">{detail.prompt}</pre>
    </details>
  );
}

/** 다시 분석 / Claude로 분석 (AI 서버가 백그라운드로 돌린다) */
function RerunButtons({ detail }: { readonly detail: StoredRunDetail }) {
  const llm = useLlm();
  const busy = detail.state === 'analyzing';
  if (detail.robot !== 'fr5') return <p className="muted">LIMO 실행은 아직 터미널에서 분석합니다 (python3 -m analysis.analyze).</p>;
  return (
    <div className="comprow">
      <button className="btn" type="button" disabled={busy} onClick={() => void llm.rerun(false)}>
        {busy ? '분석 중…' : '다시 분석 (Ollama → 필요하면 Claude)'}
      </button>
      <button className="btn" type="button" disabled={busy} onClick={() => void llm.rerun(true)}>Claude로 분석</button>
    </div>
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
  // 분석 전 실행(프롬프트만 있음)은 분석 결과가 없다 → 상태·프롬프트·증거 사진을 보여 주고 분석 카드는 빈 채로 둔다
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
          <EvidenceGallery detail={detail} />
          <NoteForm detail={detail} />
          <PromptBox detail={detail} />
          <RerunButtons detail={detail} />
        </div>
      </div>

      <StateStrip detail={detail} />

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
          <span className="k">
            {typeof ollamaMs === 'number' ? `Ollama ${(ollamaMs / 1000).toFixed(1)} s · ` : ''}상태 {text(analysis.status)} · analysis.json
            {detail.analyzed_at ? ` · ${formatTime(detail.analyzed_at)}` : ' · 분석 전'}
          </span>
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
