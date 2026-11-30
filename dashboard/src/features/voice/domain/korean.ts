/** 받침에 맞는 조사를 붙입니다. josa('수박', '을', '를') → '수박을' */
export function josa(word: string, withBatchim: string, without: string): string {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  return word + (code >= 0 && code <= 11171 && code % 28 !== 0 ? withBatchim : without);
}

const COUNTS = ['', '한', '두', '세', '네', '다섯', '여섯', '일곱', '여덟', '아홉', '열'];

/** 세는 말: 3 → "세" (열보다 크면 숫자) */
export const count = (n: number): string => COUNTS[n] ?? String(n);
