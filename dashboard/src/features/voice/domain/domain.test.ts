import { describe, expect, it } from 'vitest';
import { FRUIT_IDS } from '../../process';
import { answerQuery } from './answer';
import { parseCommand } from './command';
import { confirmation } from './confirm';
import { josa } from './korean';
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
  it('상태·남은 과일·순서를 대화하듯 답한다', () => {
    expect(answerQuery('status', order()).text).toBe('두 번째 과일인 키위 차례이고, 지금은 과일을 집는 중이에요. 지금까지 네 개 중에 1개를 조립했어요.');
    expect(answerQuery('remaining', order()).text).toBe('이제 세 개 남았어요. 키위, 레몬, 포도가 남아 있어요.');
    expect(answerQuery('order', order()).text).toBe('수박, 키위, 레몬, 포도 순서로 조립할게요.');
  });

  it('멈춘 이유는 기록된 값만 말한다', () => {
    expect(answerQuery('stop_reason', order({ state: 'PAUSED', pause_reason: '비상 정지 중' })).text).toContain('비상 정지 중');
    expect(answerQuery('stop_reason', order({ state: 'FAILED' }), '파지 실패').text).toContain('파지 실패');
    expect(answerQuery('stop_reason', order()).text).toContain('멈춰 있지 않아요');
    expect(answerQuery('status', null).text).toContain('주문이 없어요');
  });
});

it('받침에 맞는 조사를 붙인다', () => {
  expect([josa('수박', '은', '는'), josa('키위', '은', '는'), josa('LIMO', '이', '가')]).toEqual(['수박은', '키위는', 'LIMO가']);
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
    [{ position: 'first', fruit: 'kiwi' }, '이미 조립했거나'],
    [{ position: 'first', fruit: 'orange' }, '주문에 없어요'],
    [{ position: 'first', fruit: 'lemon' }, '이미 그 순서'],
    [{ position: 'first', fruit: null }, '이름을'],
    [{ position: null, fruit: 'lemon' }, '모르겠어요'],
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
    expect(spokenText('못 보냈어요. (HTTP 500)')).toBe('못 보냈어요.');
  });
});

describe('parseCommand', () => {
  const words = {
    enabled: true, estop: ['비상정지'], stopNow: ['멈춰'], notCommand: ['풀', '왜'],
    pause: ['정지'], start: ['시작해'], resume: ['재개'],
  };

  it.each([
    ['비상 정지!', 'estop'], ['지금 당장 비상정지 해', 'estop'], ['멈춰', 'estop'], ['정지', 'pause'], ['시작해', 'start'], ['재개', 'resume'],
    ['비상정지 풀어줘', null], ['왜 멈춰', null], ['순서 시작해 줄래', null], ['아까 멈춰 있던데', null],
  ])('%j → %j', (said, expected) => {
    expect(parseCommand(said, words)).toBe(expected);
  });

  it('끄면 아무것도 명령이 아니다', () => {
    expect(parseCommand('비상정지', { ...words, enabled: false })).toBeNull();
  });
});
