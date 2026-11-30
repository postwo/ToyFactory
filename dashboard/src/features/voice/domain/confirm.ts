export interface ConfirmWords {
  readonly yes: readonly string[];
  readonly no: readonly string[];
}

const normalize = (text: string) => text.replace(/[\s.,!?~]/g, '');

/** 확인을 기다릴 때의 말. AI 를 거치지 않고, 목록과 똑같을 때만 인정합니다. */
export function confirmation(text: string, words: ConfirmWords): 'yes' | 'no' | null {
  const said = normalize(text);
  if (words.yes.some((w) => normalize(w) === said)) return 'yes';
  return words.no.some((w) => normalize(w) === said) ? 'no' : null;
}
