import { describe, expect, it } from 'vitest';
import { CARD_CATALOG } from '../service/cardCatalog';
import { findCard, parseCardMessage } from './cards';
import { FRUIT_IDS, type EventCode, type ProcessEvent } from './events';
import { qualityGates } from './gates';
import { cellStatus, orderLines } from './orderView';
import { INITIAL_STATE, reduceProcess } from './processState';

type Input = EventCode | Omit<ProcessEvent, 'time'>;

const after = (...inputs: readonly Input[]) => ['OPERATOR_START' as Input, ...inputs].reduce(
  (state, input) => reduceProcess(state, typeof input === 'string' ? { time: 0, code: input } : { time: 0, ...input }),
  INITIAL_STATE,
);

describe('findCard · 로봇의 카드 정의 파일', () => {
  const ids = Object.keys(CARD_CATALOG.cards);

  it('모든 카드를 읽을 수 있고 한 줄은 과일 5개다', () => {
    expect(ids.length).toBeGreaterThan(0);
    expect(ids.filter((id) => findCard(CARD_CATALOG, id) === null)).toEqual([]);
  });

  it('한 카드의 두 줄은 과일 10종을 한 번씩 쓴다 (칸을 과일로 구분하는 근거)', () => {
    for (const id of ids) {
      const fruits = findCard(CARD_CATALOG, id)!.lines.flatMap((line) => line.fruits);
      expect([...fruits].sort()).toEqual([...FRUIT_IDS].sort());
    }
  });

  it('첫째 줄이 1라운드이고 손잡이 쪽부터다', () => {
    const card = findCard(CARD_CATALOG, 'card_17_b')!;

    expect(card).toMatchObject({ number: 17, side: 'b' });
    expect(card.lines[0]).toEqual({ round: 1, fruits: ['blueberry', 'lemon', 'starfruit', 'grape', 'pineapple'] });
  });

  it.each(['card_99_a', 'card_17', 'mock_card', 'toString', ''])('%j 는 없는 카드', (id) => {
    expect(findCard(CARD_CATALOG, id)).toBeNull();
  });

  it('과일이 틀린 정의는 쓰지 않는다', () => {
    const broken = { cards: { card_01_a: { first: ['banana', 'kiwi', 'grape', 'lemon', 'orange'], second: [] } } };

    expect(findCard(broken, 'card_01_a')).toBeNull();
  });
});

describe('parseCardMessage', () => {
  it('card_id 를 꺼낸다', () => {
    expect(parseCardMessage({ card_id: 'card_16_a', fruits: [] })).toBe('card_16_a');
  });

  it.each([null, {}, { card_id: '' }, { card_id: 17 }])('%j 이면 null', (message) => {
    expect(parseCardMessage(message)).toBeNull();
  });
});

describe('주문 카드 칸', () => {
  const card = findCard(CARD_CATALOG, 'card_17_b')!;
  const summaries = (...inputs: readonly Input[]) => orderLines(after(...inputs), card).map((line) => line.summary);

  it('받은 것이 없으면 모두 — 이고, 단계로 추측하지 않는다', () => {
    const lines = orderLines(after('KITTING_DONE', 'SKEWERING'), card);

    expect(lines.flatMap((line) => line.cells).every((cell) => cell.status === 'none')).toBe(true);
  });

  it('담은 과일만 담음이다', () => {
    const state = after({ code: 'ITEM_PACKED', fruit: 'lemon' });

    expect(cellStatus(state, 'lemon', 1)).toBe('packed');
    expect(cellStatus(state, 'blueberry', 1)).toBe('none');
    expect(summaries({ code: 'ITEM_PACKED', fruit: 'lemon' })).toEqual(['담음 1/5', '대기']);
  });

  it('확인을 통과한 라운드의 줄만 확인이다', () => {
    expect(summaries('MATCH_OK')).toEqual(['확인 5/5', '대기']);
  });

  it('꽂음과 없음은 확인보다 먼저 보여 준다', () => {
    const state = after('MATCH_OK', { code: 'ITEM_SKEWERED', fruit: 'blueberry' }, { code: 'MATCH_FAIL', fruit: 'grape' });

    expect(['blueberry', 'grape', 'lemon'].map((fruit) => cellStatus(state, fruit as 'lemon', 1)))
      .toEqual(['skewered', 'missing', 'checked']);
  });

  it('번호는 손잡이 쪽부터 1이고 제목에 좌우를 적는다', () => {
    const [first, second] = orderLines(after(), card);

    expect(first!.cells.map((cell) => cell.no)).toEqual([1, 2, 3, 4, 5]);
    expect([first!.title, second!.title]).toEqual(['그림 1 (오른쪽) → 꼬챙이 1', '그림 2 (왼쪽) → 꼬챙이 2']);
  });
});

describe('품질 게이트', () => {
  const results = (...inputs: readonly Input[]) => qualityGates(after(...inputs)).map((gate) => gate.resultText);
  const values = (...inputs: readonly Input[]) => qualityGates(after(...inputs)).map((gate) => gate.value);

  it('값이 없으면 — 와 대기', () => {
    expect(results()).toEqual(['대기', '대기', '대기', '대기']);
    expect(values()).toEqual(['— / 5 mm', '— / 4 °', '— / 0.05 m', '— / 5']);
  });

  it('재시도와 3회 실패', () => {
    expect(results({ code: 'PACK_RETRY', gapMm: 6.1, retry: 1 })[0]).toBe('재시도 1/3');
    expect(results({ code: 'PACK_FAIL', gapMm: 6.1 })[0]).toBe('실패 3/3');
  });

  it('통과하면 값과 함께 통과를 보여 준다', () => {
    const passed: Input = { code: 'PACK_OK', gapMm: 3.2, tiltDeg: 1.1 };

    expect(results(passed).slice(0, 2)).toEqual(['통과', '통과']);
    expect(values(passed).slice(0, 2)).toEqual(['3.2 / 5 mm', '1.1 / 4 °']);
  });

  it('값 없이 통과하면 실패했던 때의 값을 남기지 않는다', () => {
    const inputs: Input[] = [{ code: 'PACK_RETRY', gapMm: 6.1, tiltDeg: 4 }, 'PACK_OK'];

    expect(values(...inputs).slice(0, 2)).toEqual(['— / 5 mm', '— / 4 °']);
    expect(results(...inputs).slice(0, 2)).toEqual(['통과', '대기']);
  });

  it('통과 뒤 다시 실패하면 통과를 지운다', () => {
    expect(results('PACK_OK', 'PACK_CHECK_FAIL')[0]).toBe('재시도');
  });

  it('기준을 넘는 기울기와 정지 오차는 초과', () => {
    expect(results({ code: 'PACK_OK', tiltDeg: 4.5 })[1]).toBe('초과');
    expect(results({ code: 'ARRIVED', stopErrorM: 0.08 })[2]).toBe('초과');
    expect(results({ code: 'ARRIVED', stopErrorM: 0.03 })[2]).toBe('통과');
  });

  it('물품 불일치와 통과', () => {
    expect(qualityGates(after({ code: 'MATCH_FAIL', fruit: 'grape' }))[3]).toMatchObject({ value: '4 / 5', resultText: '불일치' });
    expect(values('MATCH_FAIL')[3]).toBe('— / 5');
    expect(qualityGates(after('MATCH_OK'))[3]).toMatchObject({ value: '5 / 5', resultText: '통과' });
  });

  it('2라운드가 되면 다시 대기다', () => {
    const second = results({ code: 'PACK_OK', gapMm: 3 }, 'MATCH_OK', 'ALL_SKEWERED', 'KITTING_DONE');

    expect(second).toEqual(['대기', '대기', '대기', '대기']);
  });
});
