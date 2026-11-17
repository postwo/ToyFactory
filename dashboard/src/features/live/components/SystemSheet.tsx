import { cx } from '../../../shared/lib/classNames';
import { Bar, Sheet, SheetHeader, StatusBadge, toneClass, type Tone } from '../../../shared/ui';
import { PRIORITY_RULES, type PriorityKey } from '../domain/vocabulary';
import type { DetectionView, TopicReading } from '../presentation/types';
import './SystemSheet.css';

function TopicTable({ topics }: { readonly topics: readonly TopicReading[] }) {
  return (
    <table>
      <tbody>
        {topics.map((t) => (
          <tr key={t.name} className={toneClass(t.tone)}>
            <td>
              <code className="topic">{t.name}</code>
              <div className="sub">{t.description}</div>
              <Bar kind="agebar" fill={t.ratio} />
            </td>
            <td className="mono age">{t.age.toFixed(2)} / {t.limit.toFixed(1)} s</td>
            <td className="right"><StatusBadge tone={t.tone} icon={t.tone === 'go' ? 'check' : t.tone}>{t.label}</StatusBadge></td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PriorityList({ active, tone }: { readonly active: PriorityKey | null; readonly tone: Tone }) {
  return (
    <ol className="prio">
      {PRIORITY_RULES.map((rule, i) => (
        <li key={rule.key} className={cx(rule.key === active && `on ${toneClass(tone)}`)}>
          <b>{i + 1}</b><span>{rule.label}</span><em>{rule.scope}</em>
        </li>
      ))}
    </ol>
  );
}

function DetectionTable({ detections }: { readonly detections: readonly DetectionView[] }) {
  return (
    <table>
      <tbody>
        {detections.length ? detections.map((d) => (
          <tr key={d.className}>
            <td><StatusBadge tone={d.tone}>{d.label}</StatusBadge></td>
            <td className="mono muted">{d.className}</td>
            <td className="mono">{d.distance.toFixed(2)} m</td>
            <td className="mono muted">{d.confidence.toFixed(2)}</td>
            <td className="sub">{d.inPath ? '경로 안' : '경로 옆'}</td>
          </tr>
        )) : (
          <tr><td className="muted">경로 위 감지 없음</td></tr>
        )}
      </tbody>
    </table>
  );
}

interface SystemSheetProps {
  readonly topics: readonly TopicReading[];
  readonly priority: PriorityKey | null;
  readonly tone: Tone;
  readonly detections: readonly DetectionView[];
}

/** 입력 토픽 · 우선순위 · 경로 위 감지 */
export function SystemSheet({ topics, priority, tone, detections }: SystemSheetProps) {
  return (
    <Sheet>
      <div className="cols2">
        <div>
          <SheetHeader title="입력 토픽" meta="끊김 기준" />
          <TopicTable topics={topics} />
        </div>
        <div>
          <SheetHeader title="우선순위" meta="지금 이기는 규칙" />
          <PriorityList active={priority} tone={tone} />
        </div>
      </div>
      <div className="divided">
        <SheetHeader title="경로 위 감지" meta="/detections · YOLO" />
        <DetectionTable detections={detections} />
      </div>
    </Sheet>
  );
}
