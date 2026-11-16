import type { ReactNode } from 'react';
import { cx } from '../lib/classNames';

interface KeyValueProps {
  readonly label: ReactNode;
  readonly value: ReactNode;
  readonly className?: string;
}

export function KeyValue({ label, value, className }: KeyValueProps) {
  return (
    <div className={cx('kv', className)}>
      <span>{label}</span>
      <span>{value}</span>
    </div>
  );
}
