/**
 * config/*.yaml 의 값을 VITE_* 이름으로 바꿉니다. 이름은 YAML 의 단계를 _ 로 이어 대문자로 만든 것입니다.
 *   unity: { camera: { interval_ms: 50 } }  →  VITE_UNITY_CAMERA_INTERVAL_MS=50
 * 목록은 쉼표로 잇고, 값이 비어 있으면 빈 문자열입니다.
 * vite.config.ts 와 설정 시험(src/config/env.test.ts)이 함께 씁니다.
 */
import { parse } from 'yaml';

export function yamlToEnv(files: Readonly<Record<string, string>>): Record<string, string> {
  const out: Record<string, string> = {};
  const walk = (file: string, key: string, value: unknown): void => {
    if (typeof value === 'object' && value !== null && !Array.isArray(value)) {
      for (const [name, child] of Object.entries(value)) walk(file, `${key}_${name.toUpperCase()}`, child);
      return;
    }
    if (key === 'VITE') {
      if (value === null) return; // 주석만 있는 파일
      throw new Error(`${file}: 맨 위는 이름: 값 형식이어야 합니다.`);
    }
    if (key in out) throw new Error(`${file}: ${key} 가 두 번 정의되었습니다.`);
    out[key] = Array.isArray(value) ? value.join(',') : value === null ? '' : String(value);
  };
  for (const [file, text] of Object.entries(files)) walk(file, 'VITE', parse(text));
  return out;
}
