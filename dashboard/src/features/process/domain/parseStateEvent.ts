import { EVENT_CODES, FRUIT_IDS, type EventCode, type FruitId, type ProcessEvent, type Round } from './events';

/*
 * std_msgs/String 의 data 에 담긴 JSON 을 읽습니다.
 *   {"code": "PACK_RETRY", "round": 1, "retry": 1, "gap_mm": 6.1}
 *   {"code": "ITEM_SKEWERED", "round": 1, "fruit": "kiwi"}
 * code 대신 계획안의 cause_code 로 와도 받습니다.
 */

type Fields = Readonly<Record<string, unknown>>;

const isObject = (value: unknown): value is Fields => typeof value === 'object' && value !== null && !Array.isArray(value);

const isEventCode = (value: unknown): value is EventCode => (EVENT_CODES as readonly unknown[]).includes(value);

const finite = (value: unknown): number | undefined => (typeof value === 'number' && Number.isFinite(value) ? value : undefined);

const positiveInteger = (value: unknown): number | undefined => {
  const number = finite(value);
  return number !== undefined && Number.isInteger(number) && number > 0 ? number : undefined;
};

const roundOf = (value: unknown): Round | undefined => (value === 1 || value === 2 ? value : undefined);

const fruitOf = (value: unknown): FruitId | undefined =>
  (FRUIT_IDS as readonly unknown[]).includes(value) ? (value as FruitId) : undefined;

function parseJson(text: string): Fields | null {
  try {
    const value: unknown = JSON.parse(text);
    return isObject(value) ? value : null;
  } catch {
    return null;
  }
}

/** 사건을 받은 모양으로 되돌립니다. 녹화한 것을 재현할 때 같은 길로 다시 읽습니다. */
export function toStateMessage(event: ProcessEvent): { data: string } {
  const { code, round, fruit, gapMm, tiltDeg, stopErrorM, retry, itemNo } = event;
  // 없는 값(undefined)은 JSON 에 적히지 않습니다.
  return {
    data: JSON.stringify({
      code, round, fruit, gap_mm: gapMm, tilt_deg: tiltDeg, stop_error_m: stopErrorM, retry, item_no: itemNo,
    }),
  };
}

/** 읽을 수 없거나 모르는 코드면 null */
export function parseStateEvent(message: unknown, receivedAt: number): ProcessEvent | null {
  if (!isObject(message) || typeof message.data !== 'string') return null;
  const body = parseJson(message.data);
  if (!body) return null;
  const code = body.code ?? body.cause_code;
  if (!isEventCode(code)) return null;
  return {
    time: receivedAt,
    code,
    round: roundOf(body.round),
    fruit: fruitOf(body.fruit),
    gapMm: finite(body.gap_mm),
    tiltDeg: finite(body.tilt_deg),
    stopErrorM: finite(body.stop_error_m),
    retry: positiveInteger(body.retry),
    itemNo: positiveInteger(body.item_no),
  };
}
