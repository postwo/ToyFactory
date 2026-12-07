import type { ReactNode } from 'react';
import type { Tone } from './tone';

export type IconName = Tone | 'check' | 'cross' | 'ring' | 'expand';

const SHAPES: Readonly<Record<IconName, ReactNode>> = {
  go: <path d="M5 3.5l7 4.5-7 4.5z" fill="currentColor" />,
  wait: <path d="M5.5 3.5v9M10.5 3.5v9" stroke="currentColor" strokeWidth="2" fill="none" />,
  alert: (
    <>
      <path d="M8 2.5l6 10.5H2z" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinejoin="round" />
      <path d="M8 6.5v3M8 11.4v.1" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" />
    </>
  ),
  fault: (
    <>
      <path d="M5.5 2h5L14 5.5v5L10.5 14h-5L2 10.5v-5z" stroke="currentColor" strokeWidth="1.8" fill="none" />
      <path d="M6 6l4 4M10 6l-4 4" stroke="currentColor" strokeWidth="1.8" />
    </>
  ),
  manual: <circle cx="8" cy="8" r="5" stroke="currentColor" strokeWidth="1.8" fill="none" />,
  hold: <rect x="3.5" y="3.5" width="9" height="9" fill="currentColor" />,
  check: <path d="M3 8.5l3.2 3L13 4.5" stroke="currentColor" strokeWidth="2" fill="none" />,
  cross: <path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" strokeWidth="2" fill="none" />,
  ring: <circle cx="8" cy="8" r="4.5" stroke="currentColor" strokeWidth="1.6" fill="none" />,
  // 크게 보기: 왼쪽 위와 오른쪽 아래로 벌어지는 두 화살표
  expand: <path d="M2.5 7V2.5H7M2.5 2.5L6.5 6.5M13.5 9v4.5H9M13.5 13.5L9.5 9.5" stroke="currentColor" strokeWidth="1.7" fill="none" strokeLinecap="round" strokeLinejoin="round" />,
};

export function Icon({ name, size = 12 }: { readonly name: IconName; readonly size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 16 16" aria-hidden="true">
      {SHAPES[name]}
    </svg>
  );
}
