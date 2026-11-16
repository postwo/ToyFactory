import type { ReactNode } from 'react';
import { cx } from '../lib/classNames';
import { Icon, type IconName } from './Icon';
import { toneClass, type Tone } from './tone';

interface StatusBadgeProps {
  readonly tone?: Tone;
  readonly icon?: IconName;
  readonly dim?: boolean;
  readonly small?: boolean;
  readonly children: ReactNode;
}

/** 아이콘 + 짧은 글자로 된 상태 표시 (.st) */
export function StatusBadge({ tone, icon, dim, small, children }: StatusBadgeProps) {
  const name = icon ?? tone;
  return (
    <span className={cx('st', tone && toneClass(tone), dim && 'dim', small && 'small')}>
      {name && <Icon name={name} />}
      {children}
    </span>
  );
}
