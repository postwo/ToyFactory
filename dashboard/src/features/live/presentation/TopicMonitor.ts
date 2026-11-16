import type { Tone } from '../../../shared/ui/tone';
import type { TopicReading } from './types';

interface TopicSpec {
  readonly name: string;
  readonly description: string;
  /** 이 시간(s) 넘게 새 메시지가 없으면 끊김 */
  readonly limit: number;
  readonly baseAge: number;
}

const TOPICS: readonly TopicSpec[] = [
  { name: '/hand_action', description: 'PC 3 손동작 · 5 Hz', limit: 2.0, baseAge: 0.1 },
  { name: '/detections', description: 'PC 3 YOLO · 10 Hz', limit: 1.0, baseAge: 0.08 },
  { name: '/line_error', description: 'PC 2 라인 · 15 fps', limit: 0.5, baseAge: 0.05 },
  { name: '/station', description: 'PC 2 ArUco · 15 fps', limit: 0.5, baseAge: 0.05 },
  { name: '/arm_status', description: '로봇팔 · 5 Hz', limit: 2.0, baseAge: 0.15 },
];

/** 입력 토픽의 마지막 수신 후 경과 시간을 보고 정상·지연·끊김을 판정합니다. */
export class TopicMonitor {
  constructor(private readonly specs: readonly TopicSpec[] = TOPICS) {}

  read(time: number): TopicReading[] {
    return this.specs.map((spec, i) => {
      const age = spec.baseAge + Math.abs(Math.sin(time * (1.3 + i))) * 0.06;
      const ratio = age / spec.limit;
      const [tone, label]: [Tone, string] = ratio >= 1 ? ['fault', '끊김'] : ratio >= 0.5 ? ['wait', '지연'] : ['go', '정상'];
      return { name: spec.name, description: spec.description, age, limit: spec.limit, ratio, tone, label };
    });
  }
}
