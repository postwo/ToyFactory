import { describe, expect, it } from 'vitest';
import type { EventCode, Round } from './events';
import { INITIAL_STATE, reduceProcess } from './processState';
import { receptionRow, receptionTopics } from './reception';
import { AXIS_MIN_S, layoutTimeline, recordTimeline, type TimelineRecord } from './timeline';

type Step = readonly [number, EventCode, Round?];

/** [초, 사건, 라운드] 를 차례로 받은 뒤의 기록 */
function play(...events: readonly Step[]): TimelineRecord | null {
  let state = INITIAL_STATE;
  return events.reduce<TimelineRecord | null>((record, [seconds, code, round]) => {
    const event = { time: seconds * 1000, code, round };
    state = reduceProcess(state, event);
    return recordTimeline(record, event, state);
  }, null);
}

const brief = (record: TimelineRecord) => record.segments.map(({ round, step, start, end }) =>
  [round, step, start / 1000, end === null ? null : end / 1000]);

describe('recordTimeline', () => {
  it('시작 전의 사건은 기록하지 않는다', () => {
    expect(play([0, 'TWIN_STALE'], [1, 'PERSON_STOP'])).toBeNull();
  });

  it('단계가 바뀔 때만 막대를 나눈다', () => {
    const record = play([0, 'OPERATOR_START'], [10, 'CARD_PARSED'], [20, 'ITEM_PACKED'], [50, 'KITTING_DONE'])!;

    expect(brief(record)).toEqual([[1, 2, 0, 10], [1, 3, 10, 20], [1, 4, 20, 50], [1, 5, 50, null]]);
    expect(record.partial).toBe(false);
  });

  it('중간부터 보면 처음 받은 사건이 0 이다', () => {
    const record = play([100, 'DRIVING'])!;

    expect(record).toMatchObject({ origin: 100_000, partial: true });
  });

  it('비상 정지와 완료에서 막대를 닫는다', () => {
    expect(brief(play([0, 'OPERATOR_START'], [5, 'ESTOP_BUTTON'])!)).toEqual([[1, 2, 0, 5]]);
    expect(brief(play([0, 'OPERATOR_START'], [5, 'DONE'], [9, 'TWIN_LAG'])!)).toEqual([[1, 2, 0, 5]]);
  });

  it('새로 시작하면 지난 기록을 지운다', () => {
    const record = play([0, 'OPERATOR_START'], [5, 'DONE'], [20, 'OPERATOR_START'])!;

    expect(record.origin).toBe(20_000);
    expect(brief(record)).toEqual([[1, 2, 20, null]]);
  });

  it('표시할 사건만 남긴다', () => {
    const record = play([0, 'OPERATOR_START'], [3, 'OPERATOR_PAUSE'], [4, 'OPERATOR_RESUME'], [5, 'TWIN_LAG'])!;

    expect(record.marks.map((mark) => mark.label)).toEqual(['작업자 정지', '동기화 지연']);
  });
});

describe('layoutTimeline', () => {
  const twoRounds = play(
    [0, 'OPERATOR_START'], [10, 'CARD_PARSED'], [170, 'KITTING_DONE'], [200, 'DRIVING'], [260, 'ARRIVED'],
    [300, 'CARD_PARSED', 2],
  )!;

  it('담당에 따라 두 줄로 나눈다', () => {
    const { lanes } = layoutTimeline(twoRounds, 320_000);

    expect(lanes.fr5.filter((block) => block.status !== 'predicted').map((block) => block.step)).toEqual([2, 3, 5, 3]);
    expect(lanes.limo.filter((block) => block.status !== 'predicted').map((block) => block.step)).toEqual([6, 7]);
  });

  it('2라운드의 남은 단계는 1라운드 시간으로 이어 그린다', () => {
    const { lanes, round2AtS } = layoutTimeline(twoRounds, 320_000);
    const ahead = [...lanes.fr5, ...lanes.limo].filter((block) => block.status === 'predicted');

    expect(round2AtS).toBe(300);
    // 지금 3단계는 1라운드에 160초 → 460초에 끝난다고 보고 5, 6, 7 을 잇는다.
    expect(ahead.map(({ step, startS, endS }) => [step, startS, endS])).toEqual([
      [5, 460, 490], [6, 490, 550], [7, 550, 590],
    ]);
  });

  it('1라운드에는 어림값을 그리지 않는다', () => {
    const { lanes } = layoutTimeline(play([0, 'OPERATOR_START'])!, 5000);

    expect(lanes.fr5.map((block) => block.status)).toEqual(['current']);
  });

  it('가장 긴 단계는 끝난 시간으로 고른다', () => {
    expect(layoutTimeline(twoRounds, 320_000).longest).toEqual({ step: 3, roundSeconds: [160, null] });
  });

  it('가로축은 16분이고 넘으면 2분씩 늘린다', () => {
    const record = play([0, 'OPERATOR_START'])!;

    expect(layoutTimeline(record, 1000).axisS).toBe(AXIS_MIN_S);
    expect(layoutTimeline(record, 1_000_000).axisS).toBe(1080);
  });
});

describe('receptionRow', () => {
  const rules = receptionTopics({ command: '/operator_command', jointStates: '/joints', odometry: '/odom' });
  const joints = rules.find((rule) => rule.name === '/joints')!;
  const command = rules.find((rule) => rule.name === '/operator_command')!;

  it.each([[null, 0, 'waiting'], [0, 1000, 'ok'], [0, 1001, 'lost']] as const)('주기 토픽: 받은 시각 %s, 지금 %s → %s', (at, now, state) => {
    expect(receptionRow(joints, at, now).state).toBe(state);
  });

  it('명령 토픽은 누를 때만 오므로 한 번 받은 뒤에는 오래 지나도 끊김이 아니다', () => {
    expect(command.onDemand).toBe(true);
    expect(receptionRow(command, null, 0).state).toBe('waiting');
    expect(receptionRow(command, 0, 600_000)).toMatchObject({ state: 'ok', ageS: 600 });
  });
});
