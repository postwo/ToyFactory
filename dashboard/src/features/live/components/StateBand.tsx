import type { CSSProperties } from 'react';
import { cx } from '../../../shared/lib/classNames';
import { Icon, toneClass, type Tone } from '../../../shared/ui';
import type { CommandMapItemView, FlowStepView, LiveSnapshot, StatusView, VoiceView } from '../presentation/types';
import './StateBand.css';

function StatusSlab({ status }: { readonly status: StatusView }) {
  return (
    <div className={cx('slab', toneClass(status.tone))}>
      <span className="k">현재 상태</span>
      <b><Icon name={status.tone} size={26} />{status.title}</b>
      <code>{status.detail}</code>
    </div>
  );
}

function FlowSteps({ steps, tone }: { readonly steps: readonly FlowStepView[]; readonly tone: Tone }) {
  return (
    <ol className="flow" aria-label="반복 운반 단계">
      {steps.map((step) => (
        <li
          key={step.title}
          className={cx(step.status === 'done' && 'done', step.status === 'now' && `now ${toneClass(tone)}`)}
          style={step.status === 'now' ? ({ '--p': `${step.progress}%` } as CSSProperties) : undefined}
        >
          <b>{step.title}{step.byHuman && <span className="who">사람</span>}</b>
          <small>{step.subtitle}</small>
        </li>
      ))}
    </ol>
  );
}

function CommandMap({ items, tone }: { readonly items: readonly CommandMapItemView[]; readonly tone: Tone }) {
  return (
    <ol className="cmdmap" aria-label="손동작별 수동 명령">
      {items.map((item) => (
        <li key={item.command} className={item.active ? `on ${toneClass(tone)}` : undefined} title={`${item.gestureCode} → ${item.command}`}>
          <b>{item.label}</b>
          <code>{item.command}</code>
          <small>{item.detail}</small>
        </li>
      ))}
    </ol>
  );
}

function VoiceBox({ voice }: { readonly voice: VoiceView }) {
  return (
    <div className={cx('voice', voice.active ? 'live' : 'quiet', voice.tone && toneClass(voice.tone))}>
      <svg width="22" height="22" viewBox="0 0 16 16" aria-hidden="true">
        <path d="M2.5 6.2h2.4L8.5 3v10L4.9 9.8H2.5z" fill="currentColor" />
        <path d="M11 5.5c.8.7 1.2 1.6 1.2 2.5s-.4 1.8-1.2 2.5M12.8 3.8c1.3 1.1 2 2.6 2 4.2s-.7 3.1-2 4.2" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
      </svg>
      <div>
        <q>{voice.text}</q>
        <span className="k">{voice.meta}</span>
      </div>
    </div>
  );
}

/** 상단 상태 띠: 현재 상태 · 단계(자동) 또는 명령 지도(수동) · 음성 안내 */
export function StateBand({ snapshot }: { readonly snapshot: LiveSnapshot }) {
  const { status, panel, voice } = snapshot;
  return (
    <section className="band" aria-label="현재 상태">
      <StatusSlab status={status} />
      {panel.kind === 'auto'
        ? <FlowSteps steps={panel.flow} tone={status.tone} />
        : <CommandMap items={panel.commands} tone={panel.tone} />}
      <VoiceBox voice={voice} />
    </section>
  );
}
