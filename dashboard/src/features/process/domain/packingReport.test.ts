import { describe, expect, it } from 'vitest';
import type { ProcessEvent } from './events';
import { DUPLICATE_WINDOW_MS, isDuplicateEvent, isRepeatedPacking, parsePackingReport } from './packingReport';

const report = (body: object) => ({ data: JSON.stringify(body) });
const history = (...codes: ProcessEvent['code'][]): ProcessEvent[] => codes.map((code) => ({ time: 0, code }));

describe('parsePackingReport', () => {
  it('하강 중이면 패킹, 하강 중의 값은 쓰지 않는다', () => {
    const message = report({ phase: 'DESCEND', state: 'DESCENT_STEP', stopped: false, gap_mm: null, tilt_deg: 0.4 });

    expect(parsePackingReport(message)).toEqual({ code: 'PACKING' });
  });

  it('밀림으로 멈추면 검사 실패', () => {
    const message = report({ phase: 'DESCEND', state: 'STOP_LID_SLIP', stopped: true });

    expect(parsePackingReport(message)).toEqual({ code: 'PACK_CHECK_FAIL' });
  });

  it.each([
    ['KIT_READY', 'PACK_OK'],
    ['RETRY_CLOSURE', 'PACK_RETRY'],
    ['PACK_FAILED', 'PACK_FAIL'],
  ])('완료 판정 %s 는 %s 이고 틈과 기울기를 담는다', (state, code) => {
    const message = report({ phase: 'CLOSURE', state, stopped: false, gap_mm: 3.2, tilt_deg: 1.1 });

    expect(parsePackingReport(message)).toEqual({ code, gapMm: 3.2, tiltDeg: 1.1 });
  });

  it('못 잰 값(null)은 0 으로 만들지 않는다', () => {
    const message = report({ phase: 'CLOSURE', state: 'RETRY_CLOSURE', gap_mm: null, tilt_deg: null });

    expect(parsePackingReport(message)).toEqual({ code: 'PACK_RETRY', gapMm: undefined, tiltDeg: undefined });
  });

  it.each([
    ['판정 보류', report({ phase: 'CLOSURE', state: 'HOLD_CLOSURE_CHECK' })],
    ['정렬 단계', report({ phase: 'ALIGN', state: 'ALIGNED' })],
    ['모르는 상태', report({ phase: 'CLOSURE', state: 'toString' })],
    ['JSON 아님', { data: '{' }],
    ['data 없음', {}],
  ])('%s 는 무시한다', (_name, message) => {
    expect(parsePackingReport(message)).toBeNull();
  });
});

describe('isRepeatedPacking', () => {
  it('마지막 패킹 사건과 같으면 반복', () => {
    expect(isRepeatedPacking(history('OPERATOR_PAUSE', 'PACKING'), { code: 'PACKING' })).toBe(true);
  });

  it('상태가 달라지면 새 사건', () => {
    expect(isRepeatedPacking(history('PACKING'), { code: 'PACK_CHECK_FAIL' })).toBe(false);
  });

  it.each(['OPERATOR_START', 'LOADED', 'DONE'] as const)('%s 뒤의 패킹은 새 작업', (code) => {
    expect(isRepeatedPacking(history(code, 'PACKING'), { code: 'PACKING' })).toBe(false);
  });
});

describe('isDuplicateEvent', () => {
  const at = (time: number, code: ProcessEvent['code'], extra: Partial<ProcessEvent> = {}): ProcessEvent => ({ time, code, ...extra });

  it('패킹 재시도를 두 길로 받으면 한 번만 남긴다 (값이 달라도)', () => {
    const history = [at(1000, 'PACK_RETRY', { gapMm: 6.1 })];

    expect(isDuplicateEvent(history, at(1200, 'PACK_RETRY'))).toBe(true);
    expect(isDuplicateEvent(history, at(60_000, 'PACK_RETRY'))).toBe(true);
  });

  it('다시 덮은 뒤의 재시도는 새 사건이다', () => {
    const history = [at(2000, 'PACKING'), at(1000, 'PACK_RETRY')];

    expect(isDuplicateEvent(history, at(3000, 'PACK_RETRY'))).toBe(false);
  });

  it('내용이 같은 사건이 곧바로 또 오면 버리고, 과일이 다르거나 시간이 지났으면 남긴다', () => {
    const history = [at(1000, 'ITEM_PACKED', { fruit: 'lemon' })];

    expect(isDuplicateEvent(history, at(1500, 'ITEM_PACKED', { fruit: 'lemon' }))).toBe(true);
    expect(isDuplicateEvent(history, at(1500, 'ITEM_PACKED', { fruit: 'kiwi' }))).toBe(false);
    expect(isDuplicateEvent(history, at(1000 + DUPLICATE_WINDOW_MS + 1, 'ITEM_PACKED', { fruit: 'lemon' }))).toBe(false);
  });
});
