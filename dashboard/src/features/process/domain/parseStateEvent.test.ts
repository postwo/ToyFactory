import { describe, expect, it } from 'vitest';
import { EVENT_CODES } from './events';
import { parseStateEvent, toStateMessage } from './parseStateEvent';

const message = (body: unknown) => ({ data: JSON.stringify(body) });

describe('parseStateEvent', () => {
  it('코드와 측정값을 읽고, 시각은 받은 시각을 쓴다', () => {
    const event = parseStateEvent(message({ stamp: 1, code: 'PACK_RETRY', round: 2, retry: 1, gap_mm: 6.1, tilt_deg: 1.1 }), 5000);

    expect(event).toMatchObject({ time: 5000, code: 'PACK_RETRY', round: 2, retry: 1, gapMm: 6.1, tiltDeg: 1.1 });
  });

  it.each(EVENT_CODES)('%s 를 받는다', (code) => {
    expect(parseStateEvent(message({ code }), 0)?.code).toBe(code);
  });

  it('계획안의 cause_code 도 받는다', () => {
    expect(parseStateEvent(message({ cause_code: 'DRIVING' }), 0)?.code).toBe('DRIVING');
  });

  it('형식이 틀린 측정값은 버리고 사건은 살린다', () => {
    const event = parseStateEvent(message({ code: 'MATCH_FAIL', item_no: 0, gap_mm: '6', round: 3, retry: 1.5 }), 0);

    expect(event?.code).toBe('MATCH_FAIL');
    expect([event?.itemNo, event?.gapMm, event?.round, event?.retry]).toEqual([undefined, undefined, undefined, undefined]);
  });

  it.each([
    ['메시지가 아님', null],
    ['data 없음', {}],
    ['JSON 이 아님', { data: 'PACKING' }],
    ['객체가 아님', message(['PACKING'])],
    ['모르는 코드', message({ code: 'HAND_START' })],
    ['쓰지 않기로 한 RESET', message({ code: 'RESET' })],
  ])('%s 이면 null', (_name, input) => {
    expect(parseStateEvent(input, 0)).toBeNull();
  });
});

describe('parseStateEvent 의 과일', () => {
  it('과일 ID 를 읽는다', () => {
    expect(parseStateEvent(message({ code: 'ITEM_PACKED', fruit: 'kiwi' }), 0)?.fruit).toBe('kiwi');
  });

  it.each([['banana'], ['Kiwi'], [3], [null]])('모르는 값 %j 은 버리고 사건은 살린다', (fruit) => {
    const event = parseStateEvent(message({ code: 'ITEM_SKEWERED', fruit }), 0);

    expect(event?.code).toBe('ITEM_SKEWERED');
    expect(event?.fruit).toBeUndefined();
  });
});

describe('RUN_STOPPED', () => {
  it('멈춘 이유와 원인 코드를 읽고, 녹화했다가 다시 읽어도 같다', () => {
    const body = { code: 'RUN_STOPPED', reason: '  카드를 확정하지 못했습니다  ', stop_code: 'CARD_NOT_READ' };
    const event = parseStateEvent({ data: JSON.stringify(body) }, 5)!;

    expect(event).toMatchObject({ code: 'RUN_STOPPED', reason: '카드를 확정하지 못했습니다', stopCode: 'CARD_NOT_READ' });
    expect(parseStateEvent(toStateMessage(event), 5)).toEqual(event);
  });

  it('원인 코드 모양이 아니면 버리고, 긴 이유는 자른다', () => {
    const event = parseStateEvent({ data: JSON.stringify({ code: 'RUN_STOPPED', reason: 'x'.repeat(500), stop_code: 'rm -rf' }) }, 0)!;

    expect(event.stopCode).toBeUndefined();
    expect(event.reason).toHaveLength(200);
  });
});

describe('CARD_PARSED 의 카드 이름', () => {
  it('card_<번호>_<면> 모양만 받는다', () => {
    const read = (cardId: unknown) => parseStateEvent({ data: JSON.stringify({ code: 'CARD_PARSED', card_id: cardId }) }, 0)!.cardId;

    expect(read('card_17_b')).toBe('card_17_b');
    expect(read('mock_card')).toBeUndefined();
    expect(read(17)).toBeUndefined();
  });
});
