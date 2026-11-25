import { CAUSE_CODES } from './types';

export const SYSTEM_PROMPT =
  '너는 ROS 2 물류 로봇 시나리오 실패 원인 분석가다. 주어진 summary.json만 근거로 삼고, root_cause_options 안의 코드만 고른다. ' +
  '근거는 events의 id로 인용한다. 확실하지 않으면 UNKNOWN과 낮은 확신도를 준다. 로봇에 명령하거나 코드를 고치지 않는다. 한국어로 답한다.';

/** 저장된 실행(FR5·LIMO)에 대해 질문할 때. 요약과 저장된 분석 결과를 함께 준다. */
export const STORED_CHAT_PROMPT =
  '너는 로봇 실행 실패 원인 분석가다. FR5 로봇팔(키팅: 카드 인식, YOLO 재료 인식, 잡기·운반·놓기) 또는 LIMO 실행의 요약과 ' +
  '이미 나온 분석 결과를 받는다. 요약에 있는 값만 근거로 삼고, 근거가 없으면 모른다고 한다. 로봇에 명령하거나 코드를 고치지 않는다. 한국어로 답한다.';

/** Ollama format 에 넘기는 JSON 스키마 */
export const ANALYSIS_SCHEMA = {
  type: 'object',
  required: ['phenomenon', 'root_causes', 'how_to_verify', 'actions'],
  properties: {
    phenomenon: { type: 'string' },
    root_causes: {
      type: 'array',
      items: {
        type: 'object',
        required: ['rank', 'code', 'confidence', 'description', 'evidence'],
        properties: {
          rank: { type: 'integer' },
          code: { type: 'string', enum: CAUSE_CODES },
          confidence: { type: 'number' },
          description: { type: 'string' },
          evidence: { type: 'array', items: { type: 'integer' } },
        },
      },
    },
    how_to_verify: { type: 'string' },
    actions: { type: 'array', items: { type: 'string' } },
  },
} as const;

export const APPROVAL_MESSAGE = '승인합니다. 계획대로 수정하고 make check를 실행하세요.';

/** 이 낱말이 들어간 질문은 수정 요청으로 봅니다. */
export const FIX_REQUEST = /고쳐|수정해|바꿔/;
