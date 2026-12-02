import type { ReactNode } from 'react';
import { cx } from '../lib/classNames';

interface PanelProps {
  readonly title: ReactNode;
  /** 제목 바로 옆의 작은 설명 */
  readonly note?: ReactNode;
  /** 머리줄 오른쪽 끝 */
  readonly aside?: ReactNode;
  readonly className?: string;
  readonly label?: string;
  /** false 면 본문을 .panel-b 로 감싸지 않습니다(영상 칸 등). */
  readonly padded?: boolean;
  readonly children: ReactNode;
}

/** 관제 화면의 칸: 머리줄(제목 · 설명 · 오른쪽 표시) + 본문 */
export function Panel({ title, note, aside, className, label, padded = true, children }: PanelProps) {
  return (
    <section className={cx('panel', className)} aria-label={label}>
      <div className="panel-h">
        <h3>{title}</h3>
        {note != null && <span className="note">{note}</span>}
        <span className="grow" />
        {aside}
      </div>
      {padded ? <div className="panel-b">{children}</div> : children}
    </section>
  );
}

export type PillKind = 'ok' | 'wait' | 'fail' | 'idle';

export function Pill({ kind, code = false, children }: { readonly kind: PillKind; readonly code?: boolean; readonly children: ReactNode }) {
  return <span className={cx('pill', kind, code && 'code')}>{children}</span>;
}
