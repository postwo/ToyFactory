import type { EventCode, ProcessEvent } from './events';

/*
 * 패킹 도구(packing_tool --ros)의 /packing/report 를 공정 사건으로 바꿉니다.
 * std_msgs/String 의 data 에 담긴 JSON 입니다. 형식은 ros/manipulator/src/packing/packing_report.cpp.
 *   {"phase":"DESCEND","state":"DESCENT_STEP","stopped":false,"gap_mm":null,"tilt_deg":null, …}
 * 못 잰 값은 null 입니다.
 */

export type PackingEvent = Pick<ProcessEvent, 'code' | 'gapMm' | 'tiltDeg'>;

/** 다 덮은 뒤의 판정(packing_logic.cpp 의 assess_closure) */
const CLOSURE_CODES: Readonly<Record<string, EventCode>> = {
  KIT_READY: 'PACK_OK',
  RETRY_CLOSURE: 'PACK_RETRY',
  PACK_FAILED: 'PACK_FAIL',
};

type Fields = Readonly<Record<string, unknown>>;

const isObject = (value: unknown): value is Fields => typeof value === 'object' && value !== null && !Array.isArray(value);

const finite = (value: unknown): number | undefined => (typeof value === 'number' && Number.isFinite(value) ? value : undefined);

function body(message: unknown): Fields | null {
  if (!isObject(message) || typeof message.data !== 'string') return null;
  try {
    const value: unknown = JSON.parse(message.data);
    return isObject(value) ? value : null;
  } catch {
    return null;
  }
}

/** 화면에 알릴 것이 없으면 null */
export function parsePackingReport(message: unknown): PackingEvent | null {
  const report = body(message);
  if (!report) return null;
  // 하강 중의 기울기는 뚜껑 선이 돈 각도라 완료 판정의 기울기와 다릅니다. 값은 CLOSURE 에서만 씁니다.
  if (report.phase === 'DESCEND') return { code: report.stopped === true ? 'PACK_CHECK_FAIL' : 'PACKING' };
  if (report.phase !== 'CLOSURE' || typeof report.state !== 'string') return null;
  const code = Object.prototype.hasOwnProperty.call(CLOSURE_CODES, report.state) ? CLOSURE_CODES[report.state] : undefined;
  return code ? { code, gapMm: finite(report.gap_mm), tiltDeg: finite(report.tilt_deg) } : null;
}

/** 이 사건들 중 가장 최근 것과 같으면 이미 알린 것입니다. 작업이 새로 시작되거나 넘어가면 다시 알립니다. */
const COMPARED: ReadonlySet<EventCode> = new Set([
  'PACKING', 'PACK_CHECK_FAIL', 'PACK_RETRY', 'PACK_FAIL', 'PACK_OK', 'OPERATOR_START', 'LOADED', 'DONE',
]);

/**
 * 패킹 도구는 한 단계마다 보고하고, run_packing.py 는 같은 사건을 /state_event 로도 보냅니다.
 * history 는 최신 순입니다.
 */
export function isRepeatedPacking(history: readonly ProcessEvent[], next: PackingEvent): boolean {
  return history.find((event) => COMPARED.has(event.code))?.code === next.code;
}

/** 패킹 진행 사건. 같은 것이 연달아 오면 같은 일을 두 번 알린 것입니다. */
export const PACKING_CODES: ReadonlySet<EventCode> = new Set(['PACKING', 'PACK_CHECK_FAIL', 'PACK_RETRY', 'PACK_FAIL', 'PACK_OK']);

/** 같은 사건이 이 시간 안에 또 오면 중계·재전송으로 두 번 받은 것으로 봅니다. */
export const DUPLICATE_WINDOW_MS = 2000;

const sameBody = (a: ProcessEvent, b: ProcessEvent) => {
  const { time: _a, ...left } = a;
  const { time: _b, ...right } = b;
  return JSON.stringify(left, Object.keys(left).sort()) === JSON.stringify(right, Object.keys(right).sort());
};

/**
 * 이미 받은 사건을 또 받았는지. history 는 최신 순입니다.
 * - 패킹 사건: 패킹 도구(/packing/report)와 실행 스크립트(/state_event)가 같은 일을 각자 알리므로, 가장 최근 패킹 사건과 같으면 버립니다.
 * - 그 밖의 사건: 내용이 똑같은 사건이 바로 앞에 짧은 간격으로 왔으면 버립니다(물품 담음처럼 과일이 다르면 다른 사건).
 */
export function isDuplicateEvent(history: readonly ProcessEvent[], next: ProcessEvent): boolean {
  if (PACKING_CODES.has(next.code)) return isRepeatedPacking(history, next);
  const last = history[0];
  return last !== undefined && next.time - last.time <= DUPLICATE_WINDOW_MS && sameBody(last, next);
}
