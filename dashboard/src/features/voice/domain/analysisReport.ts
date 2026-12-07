/** 저장된 실행 분석을 말로 전할 문장으로 바꿉니다. 분석에 적힌 내용만 말합니다. */
import { rankedCauses, runTitle, type StoredRunDetail, type StoredRunItem } from '../../llm';

/** 읽기에 너무 길지 않도록 확인 항목은 이만큼만 */
const CHECKS = 2;
/** AI 서버 voice.tts.max_chars 를 넘지 않게 */
const MAX_CHARS = 480;

const sentence = (text: string) => text.trim().replace(/[.。]*$/, '.');

/** 끝까지 가지 못한 실행인지 */
export const stopped = (run: StoredRunItem) => !!run.outcome && run.outcome !== 'done';

/** 실행 폴더 이름(YYYYMMDD_HHMMSS_…)의 시작 시각. 형식이 다르면 빈 문자열 */
function startedAt(name: string): string {
  const m = /^\d{4}(\d{2})(\d{2})_(\d{2})(\d{2})/.exec(name);
  return m ? `${Number(m[1])}월 ${Number(m[2])}일 ${Number(m[3])}시 ${Number(m[4])}분 ` : '';
}

/** 짧게 말해 달라는 말인지 */
export const wantsBrief = (said: string) => /요약|간단|짧게|한\s*줄|핵심/.test(said);

/** newer: 이 실행 뒤에 시작한 실행이 더 있습니다(모두 멈추지 않았습니다). brief: 평가와 첫 확인 항목만 전합니다. */
export function describeAnalysis(run: StoredRunDetail, newer = false, brief = false): string {
  const { analysis } = run;
  if (!analysis) return `${runTitle(run)} 실행은 아직 분석 결과가 없어요.`;
  const which = `${startedAt(run.name)}${runTitle(run)} 실행`;
  if (brief && analysis.overall_assessment) {
    const [first] = analysis.recommended_checks ?? [];
    const check = first ? ` 먼저 이것부터 확인해 보세요. ${sentence(first)}` : '';
    return `요약하면, ${startedAt(run.name)}${runTitle(run)}에서 ${sentence(analysis.overall_assessment)}${check}`;
  }
  const parts = [stopped(run) ? `가장 최근에 멈춘 건 ${which}이에요.` : `가장 최근 ${which}의 분석 결과예요.`];
  if (newer) parts.push('그 뒤에 한 실행은 멈추지 않았어요.');
  if (analysis.overall_assessment) parts.push(sentence(analysis.overall_assessment));
  const [top] = rankedCauses(analysis);
  if (top?.explanation && top.cause_code !== 'NONE') parts.push(`가장 유력한 원인은 이거예요. ${sentence(top.explanation)}`);
  const checks = (analysis.recommended_checks ?? []).slice(0, CHECKS);
  if (checks.length > 0) parts.push(`해결하려면 이렇게 확인해 보세요. ${checks.map(sentence).join(' ')}`);
  else parts.push('따로 권장하는 확인 항목은 없어요.');
  const text = parts.join(' ');
  return text.length > MAX_CHARS ? `${text.slice(0, MAX_CHARS)}… 자세한 내용은 LLM 분석 탭에서 확인해 주세요.` : text;
}
