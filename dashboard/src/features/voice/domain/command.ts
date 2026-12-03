/**
 * 화면의 시작·정지·비상 정지 버튼에 해당하는 말. 안전과 직결되므로 AI 를 거치지 않고 낱말 목록으로만 가립니다.
 */
export interface CommandWords {
  readonly enabled: boolean;
  /** 이 낱말이 들어 있으면 비상 정지 */
  readonly estop: readonly string[];
  /** 말 전체가 이것이면 비상 정지 ("멈춰") */
  readonly stopNow: readonly string[];
  /** 이 낱말이 들어 있으면 명령이 아니다 ("비상정지 풀어줘", "왜 멈췄어") */
  readonly notCommand: readonly string[];
  /** 아래 셋은 말 전체가 같아야 한다 */
  readonly pause: readonly string[];
  readonly start: readonly string[];
  readonly resume: readonly string[];
}

export type VoiceCommand = 'estop' | 'pause' | 'start' | 'resume';

const normalize = (text: string) => text.replace(/[\s.,!?~]/g, '');

/**
 * 답을 읽는 중에 끼어든 말. 스피커 소리가 마이크로 들어올 수 있어, 말 전체가 낱말 하나와 같을 때만 받습니다.
 * hush: 읽기만 멈춤. stop: 비상 정지·정지 명령. 시작·재개·승인은 받지 않습니다.
 */
export function parseInterrupt(text: string, words: CommandWords, hush: readonly string[]): 'hush' | 'stop' | null {
  const said = normalize(text);
  const is = (list: readonly string[]) => list.some((w) => normalize(w) === said);
  if (!said) return null;
  if (is(hush)) return 'hush';
  return words.enabled && (is(words.estop) || is(words.stopNow) || is(words.pause)) ? 'stop' : null;
}

export function parseCommand(text: string, words: CommandWords): VoiceCommand | null {
  const said = normalize(text);
  if (!words.enabled || !said) return null;
  const has = (list: readonly string[]) => list.some((w) => said.includes(normalize(w)));
  const is = (list: readonly string[]) => list.some((w) => normalize(w) === said);
  if (has(words.notCommand)) return null;
  if (has(words.estop) || is(words.stopNow)) return 'estop';
  if (is(words.pause)) return 'pause';
  if (is(words.start)) return 'start';
  return is(words.resume) ? 'resume' : null;
}
