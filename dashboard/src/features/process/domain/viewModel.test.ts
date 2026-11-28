import { describe, expect, it } from 'vitest';
import type { EventCode, ProcessEvent } from './events';
import { INITIAL_STATE, reduceProcess } from './processState';
import { STEPS } from './steps';
import { describeProcess } from './viewModel';

const view = (...events: ReadonlyArray<EventCode | ProcessEvent>) =>
  describeProcess(events.reduce(
    (state, input) => reduceProcess(state, typeof input === 'string' ? { time: 0, code: input } : input),
    INITIAL_STATE,
  ));

describe('STEPS', () => {
  it('1 부터 12 까지 차례로 있다', () => {
    expect(STEPS.map((step) => step.no)).toEqual([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]);
  });
});

describe('describeProcess', () => {
  it.each([
    ['대기', [], 'idle', 'START'],
    ['진행', ['OPERATOR_START'], 'running', 'PAUSE'],
    ['정지', ['OPERATOR_START', 'OPERATOR_PAUSE'], 'warn', 'RESUME'],
    ['비상 정지', ['OPERATOR_START', 'ESTOP_BUTTON'], 'estop', 'RESET'],
    ['완료', ['OPERATOR_START', 'DONE'], 'done', null],
    ['사람 감지', ['OPERATOR_START', 'DRIVING', 'PERSON_STOP'], 'person', 'PAUSE'],
  ] as const)('%s: 배너 분류와 제어 버튼', (_name, codes, kind, control) => {
    const result = view(...codes);

    expect(result.banner.kind).toBe(kind);
    expect(result.control).toBe(control);
  });

  it('패킹 재시도는 측정값과 횟수를 보여 주고 할 일은 없다', () => {
    const result = view('OPERATOR_START', { time: 0, code: 'PACK_RETRY', gapMm: 6.1, retry: 1 });

    expect(result.banner.code).toBe('PACK_RETRY · 틈 6.1 / 5 mm · 재시도 1/3');
    expect(result.task.active).toBe(false);
  });

  it('값이 없으면 — 로 보여 준다', () => {
    expect(view('OPERATOR_START', 'PACK_FAIL').banner.code).toBe('PACK_FAIL · 틈 — / 5 mm');
  });

  it.each([
    ['PACK_FAIL', 'ACK_PACK_CHECK'],
    ['MATCH_FAIL', 'ACK_MATCH'],
    ['DONE', 'ACK_COLLECTED'],
  ] as const)('%s 는 작업자 버튼을 보여 준다', (code, command) => {
    const result = view('OPERATOR_START', code);

    expect(result.task.active).toBe(true);
    expect(result.task.action?.command).toBe(command);
  });

  it('불일치 물품 번호를 문구에 넣는다', () => {
    expect(view('OPERATOR_START', { time: 0, code: 'MATCH_FAIL', itemNo: 3 }).task.title).toBe('3번 물품을 확인해 주세요');
  });

  it('완료하면 총 시간을 보여 준다', () => {
    const result = view({ time: 1000, code: 'OPERATOR_START' }, { time: 916000, code: 'DONE' });

    expect(result.banner.code).toBe('DONE · 총 15:15.0');
  });

  it('정지 중에는 사람 감지보다 작업자 정지를 보여 준다', () => {
    expect(view('OPERATOR_START', 'PERSON_STOP', 'OPERATOR_PAUSE').control).toBe('RESUME');
  });

  it('비상 정지 화면은 리셋을 안내하고 작업자 버튼은 없다', () => {
    const result = view('ESTOP_BUTTON');

    expect(result.banner.next).toContain('리셋');
    expect(result.task.action).toBeNull();
  });
});

describe('불일치 문구', () => {
  it('과일 ID 가 오면 번호 대신 쓴다', () => {
    const result = view('OPERATOR_START', { time: 0, code: 'MATCH_FAIL', fruit: 'starfruit', itemNo: 3 });

    expect(result.task.title).toBe('starfruit 물품을 확인해 주세요');
  });
});
