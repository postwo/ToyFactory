/** 저장된 실행 분석을 말로 전할 문장으로 바꿉니다. 분석에 적힌 내용만 말합니다. */
import { rankedCauses, runTitle, type StoredRunDetail } from '../../llm';

/** 읽기에 너무 길지 않도록 확인 항목은 이만큼만 */
const CHECKS = 2;
/** AI 서버 voice.tts.max_chars 를 넘지 않게 */
const MAX_CHARS = 480;

const sentence = (text: string) => text.trim().replace(/[.。]*$/, '.');

export function describeAnalysis(run: StoredRunDetail): string {
  const { analysis } = run;
  if (!analysis) return `${runTitle(run)} 실행은 아직 분석 결과가 없어요.`;
  const parts = [`가장 최근 ${runTitle(run)} 실행의 분석 결과예요.`];
  if (analysis.overall_assessment) parts.push(sentence(analysis.overall_assessment));
  const [top] = rankedCauses(analysis);
  if (top?.explanation && top.cause_code !== 'NONE') parts.push(`가장 유력한 원인은 이거예요. ${sentence(top.explanation)}`);
  const checks = (analysis.recommended_checks ?? []).slice(0, CHECKS);
  if (checks.length > 0) parts.push(`해결하려면 이렇게 확인해 보세요. ${checks.map(sentence).join(' ')}`);
  else parts.push('따로 권장하는 확인 항목은 없어요.');
  const text = parts.join(' ');
  return text.length > MAX_CHARS ? `${text.slice(0, MAX_CHARS)}… 자세한 내용은 LLM 분석 탭에서 확인해 주세요.` : text;
}
