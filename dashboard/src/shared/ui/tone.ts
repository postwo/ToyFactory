/** 화면 전체에서 쓰는 상태 색 이름. CSS 의 .t-{tone} 클래스, --{tone} 변수와 1:1 로 대응합니다. */
export type Tone = 'go' | 'wait' | 'alert' | 'fault' | 'manual' | 'hold';

export const toneClass = (tone: Tone): string => `t-${tone}`;
