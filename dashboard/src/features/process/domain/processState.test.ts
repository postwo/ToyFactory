import { describe, expect, it } from 'vitest';
import type { EventCode, ProcessEvent } from './events';
import { acknowledgeDone, acknowledgeReset, elapsedSeconds, INITIAL_STATE, reduceProcess, type ProcessState } from './processState';

const event = (code: EventCode, extra: Partial<ProcessEvent> = {}): ProcessEvent => ({ time: 0, code, ...extra });

const run = (codes: readonly EventCode[], from: ProcessState = INITIAL_STATE): ProcessState =>
  codes.reduce((state, code) => reduceProcess(state, event(code)), from);

describe('reduceProcess', () => {
  it('한 라운드의 사건을 차례로 받으면 단계가 올라간다', () => {
    const codes: readonly EventCode[] = ['OPERATOR_START', 'CARD_PARSED', 'KITTING_DONE', 'LOADED', 'ARRIVED', 'LID_OPEN', 'MATCH_OK', 'ALL_SKEWERED'];
    const steps = codes.map((_, i) => run(codes.slice(0, i + 1)).step);

    expect(steps).toEqual([2, 3, 5, 6, 7, 9, 10, 11]);
  });

  it('정지하면 같은 단계에 머물고 재개하면 이어진다', () => {
    const paused = run(['OPERATOR_START', 'CARD_PARSED', 'OPERATOR_PAUSE']);
    expect(paused).toMatchObject({ mode: 'PAUSED', step: 3 });

    expect(run(['OPERATOR_RESUME'], paused)).toMatchObject({ mode: 'RUNNING', step: 3 });
  });

  it('정지 중에 마무리 동작의 사건이 와도 정지 상태를 유지한다', () => {
    expect(run(['OPERATOR_START', 'OPERATOR_PAUSE', 'KITTING_DONE'])).toMatchObject({ mode: 'PAUSED', step: 5 });
  });

  it('비상 정지는 어떤 사건으로도 풀리지 않는다', () => {
    const stopped = run(['OPERATOR_START', 'CARD_PARSED', 'ESTOP_BUTTON']);

    expect(run(['OPERATOR_RESUME', 'OPERATOR_START', 'DRIVING', 'DONE'], stopped)).toBe(stopped);
    expect(stopped).toMatchObject({ mode: 'ESTOP', step: 3 });
  });

  it('대기 중에도 비상 정지가 걸린다', () => {
    expect(run(['ESTOP_BUTTON']).mode).toBe('ESTOP');
  });

  it('진행 중에 다시 온 시작은 무시한다', () => {
    expect(run(['OPERATOR_START', 'DRIVING', 'OPERATOR_START']).step).toBe(6);
  });

  it('실행 중에 화면을 열면 단계는 따라가고 시작 시각은 모른다', () => {
    const state = run(['DRIVING']);

    expect(state).toMatchObject({ mode: 'RUNNING', step: 6, startedAt: null });
    expect(elapsedSeconds(state, 9000)).toBeNull();
  });

  it('대기 중의 사람 감지·재개는 공정을 시작시키지 않는다', () => {
    expect(run(['PERSON_STOP', 'OPERATOR_RESUME', 'OPERATOR_PAUSE'])).toBe(INITIAL_STATE);
  });

  it.each<EventCode>(['PERSON_CLEARED', 'DRIVING', 'ARRIVED'])('사람 감지는 %s 로 풀린다', (code) => {
    const stopped = run(['OPERATOR_START', 'DRIVING', 'PERSON_STOP']);
    expect(stopped.personStop).toBe(true);

    expect(run([code], stopped).personStop).toBe(false);
  });

  it('재시도 중의 패킹 사건은 재시도 표시를 지우지 않는다', () => {
    expect(run(['OPERATOR_START', 'PACK_RETRY', 'PACKING']).issue).toBe('PACK_RETRY');
  });

  it('작업자 확인 뒤 재검사하면 실패 표시가 지워진다', () => {
    expect(run(['OPERATOR_START', 'PACK_FAIL', 'PACKING']).issue).toBeNull();
  });

  it('다음 단계로 넘어가면 문제 표시가 지워진다', () => {
    expect(run(['OPERATOR_START', 'PACK_RETRY', 'LOADED']).issue).toBeNull();
    expect(run(['OPERATOR_START', 'MATCH_FAIL', 'MATCH_OK']).issue).toBeNull();
  });

  it('측정값은 새로 온 항목만 바꾼다', () => {
    const first = reduceProcess(run(['OPERATOR_START']), event('PACK_RETRY', { gapMm: 6.1, retry: 1 }));
    const second = reduceProcess(first, event('PACK_RETRY', { retry: 2 }));

    expect(second.measurements).toEqual({ gapMm: 6.1, retry: 2 });
  });

  it('반납 뒤에 앞 단계가 오면 2라운드이고 이전 측정값을 지운다', () => {
    const returned = reduceProcess(run(['OPERATOR_START']), event('ALL_SKEWERED', { gapMm: 3.2 }));
    const second = run(['KITTING_DONE'], returned);

    expect(second).toMatchObject({ round: 2, step: 5, measurements: {} });
  });

  it('라운드 번호가 오면 그 값을 쓴다', () => {
    expect(reduceProcess(run(['OPERATOR_START']), event('DRIVING', { round: 2 })).round).toBe(2);
  });

  it('완료 뒤에는 새 시작만 받는다', () => {
    const done = run(['OPERATOR_START', 'DONE']);

    expect(run(['DRIVING', 'OPERATOR_PAUSE'], done)).toBe(done);
    expect(run(['OPERATOR_START'], done)).toMatchObject({ mode: 'RUNNING', step: 2, round: 1 });
  });

  it('회수 확인은 완료 상태에서만 대기로 돌린다', () => {
    expect(acknowledgeDone(run(['OPERATOR_START', 'DONE']))).toBe(INITIAL_STATE);

    const running = run(['OPERATOR_START']);
    expect(acknowledgeDone(running)).toBe(running);
  });
});

describe('acknowledgeReset', () => {
  it('비상 정지를 처음 상태로 돌린다', () => {
    expect(acknowledgeReset(run(['OPERATOR_START', 'DRIVING', 'ESTOP_BUTTON']))).toBe(INITIAL_STATE);
  });

  it('비상 정지가 아니면 바꾸지 않는다', () => {
    const running = run(['OPERATOR_START']);
    expect(acknowledgeReset(running)).toBe(running);
  });
});

describe('PACK_OK', () => {
  it('패킹 단계에 머물고 재시도 표시를 지운다', () => {
    expect(run(['OPERATOR_START', 'PACK_RETRY', 'PACK_OK'])).toMatchObject({ step: 5, issue: null });
  });
});

describe('elapsedSeconds', () => {
  const started = reduceProcess(INITIAL_STATE, event('OPERATOR_START', { time: 1000 }));

  it('시작 사건부터 지금까지를 잰다', () => {
    expect(elapsedSeconds(started, 4500)).toBe(3.5);
  });

  it.each<EventCode>(['DONE', 'ESTOP_BUTTON'])('%s 뒤에는 멈춘다', (code) => {
    expect(elapsedSeconds(reduceProcess(started, event(code, { time: 3000 })), 99000)).toBe(2);
  });
});

describe('물품 진행', () => {
  const feed = (...events: ReadonlyArray<[EventCode, Partial<ProcessEvent>?]>) =>
    events.reduce((state, [code, extra]) => reduceProcess(state, event(code, extra)), run(['OPERATOR_START']));

  it('담음과 꽂음을 과일별로 남긴다', () => {
    const state = feed(['ITEM_PACKED', { fruit: 'kiwi' }], ['ITEM_PACKED', { fruit: 'lemon' }], ['ITEM_SKEWERED', { fruit: 'kiwi' }]);

    expect(state.items).toEqual({ kiwi: 'skewered', lemon: 'packed' });
    expect(state.step).toBe(10);
  });

  it('과일을 알려 주지 않으면 어느 칸도 추측하지 않는다', () => {
    expect(feed(['ITEM_PACKED'], ['MATCH_FAIL']).items).toEqual({});
  });

  it('불일치한 과일을 표시하고, 통과하면 지우고 라운드를 기록한다', () => {
    const failed = feed(['MATCH_FAIL', { fruit: 'grape' }]);
    expect(failed).toMatchObject({ items: { grape: 'missing' }, missingFruit: 'grape', matchedRounds: [] });

    const passed = reduceProcess(failed, event('MATCH_OK'));
    expect(passed).toMatchObject({ items: {}, missingFruit: null, matchedRounds: [1] });
  });

  it('2라운드에도 앞 라운드의 기록을 지우지 않는다', () => {
    const state = feed(['ITEM_SKEWERED', { fruit: 'kiwi' }], ['ALL_SKEWERED'], ['ITEM_PACKED', { fruit: 'lemon' }]);

    expect(state).toMatchObject({ round: 2, step: 4, items: { kiwi: 'skewered', lemon: 'packed' } });
  });

  it('새로 시작하면 비운다', () => {
    const done = feed(['ITEM_PACKED', { fruit: 'kiwi' }], ['DONE']);

    expect(run(['OPERATOR_START'], done).items).toEqual({});
  });
});

describe('RUN_STOPPED (공정 실행기가 알리는 멈춤)', () => {
  const run = (...events: Array<Pick<ProcessEvent, 'code'> & Partial<ProcessEvent>>) =>
    events.reduce((state, event, i) => reduceProcess(state, { time: (i + 1) * 1000, ...event }), INITIAL_STATE);

  it('진행 중에 멈추면 대기로 돌아가 다시 시작할 수 있고, 이유와 멈춘 단계를 남긴다', () => {
    const state = run({ code: 'OPERATOR_START' }, { code: 'RUN_STOPPED', reason: '카드를 확정하지 못했습니다', stopCode: 'CARD_NOT_READ' });

    expect(state.mode).toBe('IDLE');
    expect(state.step).toBe(2);
    expect(state.endedAt).toBe(2000);
    expect(state.stopped).toEqual({ reason: '카드를 확정하지 못했습니다', code: 'CARD_NOT_READ' });
    expect(reduceProcess(state, { time: 9000, code: 'OPERATOR_START' })).toMatchObject({ mode: 'RUNNING', stopped: null, startedAt: 9000 });
  });

  it('시작 전에 멈춰도 이유를 남긴다', () => {
    expect(run({ code: 'RUN_STOPPED', reason: '팔이 시작 자세가 아님' }).stopped?.reason).toBe('팔이 시작 자세가 아님');
  });

  it('비상 정지는 풀지 않는다', () => {
    expect(run({ code: 'OPERATOR_START' }, { code: 'ESTOP_BUTTON' }, { code: 'RUN_STOPPED' }).mode).toBe('ESTOP');
  });
});
