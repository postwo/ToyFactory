/** 계속 듣는 동안, 이름을 부른 말만 받습니다. */
const normalize = (text: string) => text.replace(/[\s.,!?~]/g, '');

export interface Addressed {
  readonly called: boolean;
  /** 이름을 뺀 나머지 말 */
  readonly rest: string;
}

export function addressed(text: string, names: readonly string[]): Addressed {
  // "토톡아" 처럼 긴 것을 먼저 뗍니다.
  for (const name of [...names].sort((a, b) => b.length - a.length)) {
    const letters = [...normalize(name)];
    if (letters.length === 0) continue;
    const pattern = new RegExp(letters.join('[\\s.,!?~]*') + '(?:아|야)?[\\s.,!?~]*');
    if (pattern.test(text)) return { called: true, rest: text.replace(pattern, ' ').trim() };
  }
  return { called: false, rest: text.trim() };
}
