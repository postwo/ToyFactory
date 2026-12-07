/** 시간 예약. 값은 취소 함수. 테스트에서 가짜 시계로 바꿉니다. */
export interface Timers {
  after(ms: number, task: () => void): () => void;
  every(ms: number, task: () => void): () => void;
}

export const browserTimers: Timers = {
  after(ms, task) {
    const id = setTimeout(task, ms);
    return () => clearTimeout(id);
  },
  every(ms, task) {
    const id = setInterval(task, ms);
    return () => clearInterval(id);
  },
};
