import { clamp } from '../lib/math';
import { cx } from '../lib/classNames';

export type BarKind = 'meter' | 'holdbar' | 'agebar' | 'cbar';

interface BarProps {
  readonly kind: BarKind;
  /** 0–1 */
  readonly fill: number;
  /** 기준선 위치(0–1). true 면 CSS 가 정한 위치에 둡니다. */
  readonly marker?: number | boolean;
  readonly title?: string;
  readonly className?: string;
}

/** 채움 막대 + 선택적 기준선. 확률, 유지 시간, 토픽 나이, 확신도에 같이 씁니다. */
export function Bar({ kind, fill, marker, title, className }: BarProps) {
  return (
    <div className={cx(kind, className)} title={title}>
      <i style={{ width: `${Math.round(clamp(fill, 0, 1) * 100)}%` }} />
      {marker === true && <u />}
      {typeof marker === 'number' && <u style={{ left: `${marker * 100}%` }} />}
    </div>
  );
}
