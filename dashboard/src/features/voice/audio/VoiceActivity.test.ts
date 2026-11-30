import { describe, expect, it } from 'vitest';
import { addressed } from '../domain/wake';
import { VoiceActivity } from './VoiceActivity';

const options = { minLevel: 0.01, noiseRatio: 3, minSpeechMs: 100, silenceMs: 300, maxMs: 2000 };

/** [크기, 이어지는 ms] 를 50ms 간격으로 넣고, 난 사건과 시각을 모읍니다. */
function feed(parts: ReadonlyArray<readonly [number, number]>) {
  const activity = new VoiceActivity(options);
  const events: Array<[string, number]> = [];
  let now = 0;
  for (const [level, ms] of parts) {
    for (let t = 0; t < ms; t += 50, now += 50) {
      const event = activity.push(level, now);
      if (event) events.push([event, now]);
    }
  }
  return events;
}

describe('VoiceActivity', () => {
  it('말이 이어지면 시작, 조용해지면 끝', () => {
    expect(feed([[0.001, 500], [0.2, 600], [0.001, 500]])).toEqual([['start', 600], ['end', 1400]]);
  });

  it('짧은 잡음과 말 사이의 짧은 쉼은 넘긴다', () => {
    expect(feed([[0.2, 50], [0.001, 500]])).toEqual([]);
    expect(feed([[0.2, 300], [0.001, 200], [0.2, 300], [0.001, 400]]).map(([e]) => e)).toEqual(['start', 'end']);
  });

  it('주변 소음이 크면 그보다 확실히 커야 말로 본다', () => {
    expect(feed([[0.009, 3000], [0.02, 500]])).toEqual([]);
    expect(feed([[0.009, 3000], [0.2, 500]]).map(([e]) => e)).toEqual(['start']);
  });

  it('너무 길면 끊는다', () => {
    expect(feed([[0.2, 2100]])[1]).toEqual(['end', 2000]);
  });
});

describe('addressed', () => {
  it.each([
    ['토톡, 수박 먼저 해줘', '수박 먼저 해줘'],
    ['토톡아 순서 알려줘', '순서 알려줘'],
    ['토 톡 네', '네'],
    ['토톡.', ''],
  ])('%j 는 부른 말', (text, rest) => {
    expect(addressed(text, ['토톡'])).toEqual({ called: true, rest });
  });

  it('이름이 없으면 부르지 않은 것', () => {
    expect(addressed('수박 먼저 해줘', ['토톡', ''])).toEqual({ called: false, rest: '수박 먼저 해줘' });
  });
});
