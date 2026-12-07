/*
 * /state_event 의 사건 코드(명세 7장)와 작업자 명령.
 * 아직 발행하는 로봇 코드가 없어, 형식은 대시보드가 먼저 정한 임시 약속입니다.
 */

export const EVENT_CODES = [
  'OPERATOR_START', 'CARD_PARSED', 'ITEM_PACKED', 'KITTING_DONE',
  'PACKING', 'PACK_CHECK_FAIL', 'PACK_RETRY', 'PACK_FAIL', 'PACK_OK',
  'LOADED', 'DRIVING', 'ARRIVED', 'LID_OPEN',
  'MATCH_FAIL', 'MATCH_OK', 'SKEWERING', 'ITEM_SKEWERED', 'ALL_SKEWERED', 'DONE',
  'PERSON_STOP', 'PERSON_CLEARED', 'OPERATOR_PAUSE', 'OPERATOR_RESUME', 'ESTOP_BUTTON',
  // 공정 실행기가 보냅니다: 실행이 중간에 멈춰 끝남 (reason · stop_code 와 함께)
  'RUN_STOPPED',
  // 로봇이 아니라 대시보드가 /twin/metrics 를 보고 남깁니다.
  'TWIN_LAG', 'TWIN_STALE',
] as const;

export type EventCode = (typeof EVENT_CODES)[number];

export type Round = 1 | 2;

/** 로봇과 함께 쓰는 과일 ID (ros/src/glr_bringup/config/system.yaml 의 workflow.fruits) */
export const FRUIT_IDS = [
  'strawberry', 'watermelon', 'blueberry', 'dragonfruit', 'lemon', 'grape', 'orange', 'pineapple', 'kiwi', 'starfruit',
] as const;

export type FruitId = (typeof FRUIT_IDS)[number];

/** 사건과 함께 오는 측정값. 없는 값은 비웁니다. */
export interface Measurements {
  readonly gapMm?: number;
  readonly tiltDeg?: number;
  readonly stopErrorM?: number;
  readonly retry?: number;
  /** 불일치 물품의 번호(1 부터) */
  readonly itemNo?: number;
}

export interface ProcessEvent extends Measurements {
  /** 대시보드가 받은 시각(ms). 로봇 PC 와 시계를 맞추지 않아도 경과 시간이 어긋나지 않습니다. */
  readonly time: number;
  readonly code: EventCode;
  readonly round?: Round;
  /** 물품 하나에 관한 사건(담음·꽂음·불일치)의 대상 */
  readonly fruit?: FruitId;
  /** ITEM_PACKED: 넣은 키트박스 칸 (1~5). 꼬치 순서와 다릅니다. */
  readonly slot?: number;
  /** RUN_STOPPED: 사람이 읽는 멈춘 이유 */
  readonly reason?: string;
  /** RUN_STOPPED: 원인 코드 (예: CARD_NOT_READ) */
  readonly stopCode?: string;
  /** CARD_PARSED: 읽은 카드 이름 (예: card_17_b). 카드 토픽이 서버 도메인으로 넘어오지 않아도 주문 카드를 채웁니다. */
  readonly cardId?: string;
}

/**
 * /operator_command 로 보내는 명령. 비상 정지와 리셋은 메인 서버로 직접 보냅니다.
 * TODO: ACK_* 이름은 임시입니다. 로봇 담당자와 정해야 합니다.
 */
export type OperatorCommand = 'START' | 'PAUSE' | 'RESUME' | 'ACK_PACK_CHECK' | 'ACK_MATCH' | 'ACK_COLLECTED';
