import { describe, expect, it } from 'vitest';
import { FRUIT_IDS } from '../../process';
import { answerQuery } from './answer';
import { confirmation } from './confirm';
import { FRUIT_NAMES } from './labels';
import { currentOrder, progress } from './progress';
import { propose } from './reorder';
import { spokenText } from './spokenText';
import { order } from '../testOrder';
import type { Position } from './types';

it('과일 이름 파일은 로봇이 쓰는 과일 ID 와 같다', () => {
  expect(Object.keys(FRUIT_NAMES).sort()).toEqual([...FRUIT_IDS].sort());
});

describe('progress', () => {
  it.each([
    ['2:kiwi:pick', { done: 1, current: 1, skill: 'pick' }],
    ['open_lid', { done: 0, current: null, skill: 'open_lid' }],
    ['release', { done: 4, current: null, skill: 'release' }],
    [null, { done: 4, current: null, skill: null }],
  ])('단계 %j', (step, expected) => {
    expect(progress(order({ step }))).toEqual(expected);
  });

  it('진행 중인 주문을 먼저, 없으면 가장 최근 주문', () => {
    const done = order({ id: 'o-2', state: 'DONE' });
    expect(currentOrder([order(), done])?.id).toBe('o-1');
    expect(currentOrder([order({ state: 'ABORTED' }), done])?.id).toBe('o-2');
    expect(currentOrder([])).toBeNull();
  });
});

describe('answerQuery', () => {
  it('상태·남은 과일·순서를 과일 이름으로 답한다', () => {
    expect(answerQuery('status', order()).text).toBe('진행 중입니다. 지금 단계는 2번째 키위 · 과일 집기이고, 4개 중 1개를 꽂았습니다.');
    expect(answerQuery('remaining', order()).text).toContain('3개 남았습니다: 키위, 레몬, 포도');
    expect(answerQuery('order', order()).text).toContain('1. 수박, 2. 키위');
  });

  it('멈춘 이유는 기록된 값만 말한다', () => {
    expect(answerQuery('stop_reason', order({ state: 'PAUSED', pause_reason: '비상 정지 중' })).text).toContain('비상 정지 중');
    expect(answerQuery('stop_reason', order({ state: 'FAILED' }), '파지 실패').text).toContain('파지 실패');
    expect(answerQuery('stop_reason', order()).text).toContain('멈춰 있지 않습니다');
    expect(answerQuery('status', null).text).toContain('주문이 없습니다');
  });
});

describe('propose · 남은 과일만 바꾼다 (앞의 2개는 고정)', () => {
  const now = order({ fixed_count: 2 });
  const fruitsOf = (position: Position, fruit: 'grape' | 'lemon' | null = null, base = now) => {
    const result = propose(base, { position, fruit });
    return result.ok ? result.proposal.fruits : result.reason;
  };

  it('먼저·마지막·반대로·카드대로', () => {
    expect(fruitsOf('first', 'grape')).toEqual(['watermelon', 'kiwi', 'grape', 'lemon']);
    expect(fruitsOf('last', 'lemon')).toEqual(['watermelon', 'kiwi', 'grape', 'lemon']);
    expect(fruitsOf('reverse')).toEqual(['watermelon', 'kiwi', 'grape', 'lemon']);
    const swapped = order({ fixed_count: 2, fruits: ['watermelon', 'kiwi', 'grape', 'lemon'] });
    expect(fruitsOf('card', null, swapped)).toEqual(['watermelon', 'kiwi', 'lemon', 'grape']);
  });

  it.each([
    [{ position: 'first', fruit: 'kiwi' }, '이미 꽂았거나'],
    [{ position: 'first', fruit: 'orange' }, '주문에 없습니다'],
    [{ position: 'first', fruit: 'lemon' }, '이미 그 순서'],
    [{ position: 'first', fruit: null }, '이름을'],
    [{ position: null, fruit: 'lemon' }, '알 수 없습니다'],
    [{ position: 'card', fruit: null }, '이미 그 순서'],
  ] as const)('%j 는 거절한다', (said, reason) => {
    const result = propose(now, said);
    expect(result.ok ? '' : result.reason).toContain(reason);
  });

  it('끝난 주문, 남은 과일이 하나인 주문은 거절한다', () => {
    expect(propose(order({ state: 'DONE' }), { position: 'reverse', fruit: null }).ok).toBe(false);
    expect(propose(order({ fixed_count: 3 }), { position: 'reverse', fruit: null }).ok).toBe(false);
    expect(propose(null, { position: 'reverse', fruit: null }).ok).toBe(false);
  });
});

describe('confirmation', () => {
  const words = { yes: ['네', '좋아'], no: ['아니'] };

  it.each([['네', 'yes'], [' 네! ', 'yes'], ['아니', 'no'], ['네 근데 레몬 먼저', null], ['네덜란드', null]])('%j → %j', (said, expected) => {
    expect(confirmation(said, words)).toBe(expected);
  });
});

describe('spokenText', () => {
  it('목록 번호와 따옴표만 빼고 읽는다', () => {
    expect(spokenText('순서를 1. 레몬, 2. 수박 로 바꿀까요? "네" 라고 답해 주세요.')).toBe('순서를 레몬, 수박 로 바꿀까요? 네 라고 답해 주세요.');
    expect(spokenText('바꿨습니다. 순서: 1. 포도, 2. 키위')).toBe('바꿨습니다. 순서: 포도, 키위');
    expect(spokenText('정렬 오차 2.5 mm, 3개 중 1개')).toBe('정렬 오차 2.5 mm, 3개 중 1개');
  });
});
