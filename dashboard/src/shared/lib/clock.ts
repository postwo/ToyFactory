/** 화면의 모든 시간 계산이 쓰는 시계. 재현 모드는 다른 시계를 끼워 넣습니다(명세 5-3). */
export interface Clock {
  /** 지금 시각(ms) */
  now(): number;
}

export const systemClock: Clock = { now: () => Date.now() };
