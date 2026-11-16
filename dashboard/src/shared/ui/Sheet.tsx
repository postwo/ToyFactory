import type { ReactNode } from 'react';
import { cx } from '../lib/classNames';
import { toneClass, type Tone } from './tone';

interface SheetHeaderProps {
  readonly title: ReactNode;
  readonly meta?: ReactNode;
  readonly aside?: ReactNode;
  readonly className?: string;
}

export function SheetHeader({ title, meta, aside, className }: SheetHeaderProps) {
  return (
    <div className={cx('sheet-h', className)}>
      <h2>
        {title}
        {meta != null && <span className="k">{meta}</span>}
      </h2>
      {aside}
    </div>
  );
}

interface SheetProps extends Partial<SheetHeaderProps> {
  readonly tone?: Tone;
  readonly className?: string;
  readonly label?: string;
  readonly hidden?: boolean;
  readonly children: ReactNode;
}

/** 얇은 테두리의 도면 칸. title 이 있으면 머리줄을 함께 그립니다. */
export function Sheet({ title, meta, aside, tone, className, label, hidden, children }: SheetProps) {
  return (
    <section className={cx('sheet', tone && toneClass(tone), className)} aria-label={label} hidden={hidden}>
      {title != null && <SheetHeader title={title} meta={meta} aside={aside} />}
      {children}
    </section>
  );
}
