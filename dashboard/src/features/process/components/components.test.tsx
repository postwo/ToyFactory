import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import type { EventCode, FruitId } from '../domain/events';
import type { ProcessState } from '../domain/processState';
import { INITIAL_STATE, reduceProcess } from '../domain/processState';
import { findCard } from '../domain/cards';
import { activeRule, logRows, PRIORITY_RULES } from '../domain/engineer';
import { FRUIT_IDS } from '../domain/events';
import { FRUIT_NAMES } from '../domain/fruitNames';
import { doneSummary, kitboxView } from '../domain/kitbox';
import { receptionRow, receptionTopics } from '../domain/reception';
import { qualityGates } from '../domain/gates';
import { orderLines } from '../domain/orderView';
import { stepCells } from '../domain/stepBar';
import { describeProcess } from '../domain/viewModel';
import { CARD_CATALOG } from '../service/cardCatalog';
import { ActionNotice } from './ActionNotice';
import { KitboxPanel } from './KitboxPanel';
import { ControlButtons, type ControlButtonsProps } from './ControlButtons';
import { EventLogPanel, PriorityPanel, ReceptionPanel } from './EngineerPanels';
import { FruitIcon } from './FruitIcon';
import { GatePanel } from './GatePanel';
import { OrderPanel } from './OrderPanel';
import { noticesFor, type NoticeInput } from './notices';
import { StateBanner } from './StateBanner';
import { StepBar } from './StepBar';
import { TaskCard } from './TaskCard';
import { elapsedText, TopBar } from './TopBar';

const stateAfter = (...codes: readonly EventCode[]) =>
  codes.reduce((state, code) => reduceProcess(state, { time: 0, code }), INITIAL_STATE);

const noop = () => undefined;

const controls = (props: Partial<ControlButtonsProps>) => renderToStaticMarkup(
  <ControlButtons
    control="PAUSE" command={{ kind: 'idle' }} safety={{ kind: 'idle' }}
    onCommand={noop} onReset={noop} onEstop={noop} {...props}
  />,
);

describe('stepCells', () => {
  const summary = (...codes: readonly EventCode[]) =>
    stepCells(stateAfter(...codes)).map((cell) => cell.status[0]).join('');

  it('대기는 모두 남은 단계, 완료는 모두 끝난 단계', () => {
    expect(summary()).toBe('t'.repeat(12));
    expect(summary('OPERATOR_START', 'DONE')).toBe('d'.repeat(12));
  });

  it('현재 단계 앞은 끝난 단계', () => {
    expect(summary('OPERATOR_START', 'DRIVING')).toBe('dddddc' + 't'.repeat(6));
  });

  it.each([
    [['OPERATOR_START'], 'owner'],
    [['OPERATOR_START', 'PACK_RETRY'], 'warn'],
    [['OPERATOR_START', 'OPERATOR_PAUSE'], 'warn'],
    [['OPERATOR_START', 'PACK_FAIL'], 'fail'],
    [['OPERATOR_START', 'ESTOP_BUTTON'], 'fail'],
    [['OPERATOR_START', 'DRIVING', 'PERSON_STOP'], 'person'],
  ] as const)('%j 의 현재 단계 색은 %s', (codes, tone) => {
    expect(stepCells(stateAfter(...codes)).find((cell) => cell.status === 'current')?.tone).toBe(tone);
  });
});

describe('ControlButtons', () => {
  it.each([
    ['START', '시작'], ['PAUSE', '정지'], ['RESUME', '재개'], ['RESET', '원인 확인 후 리셋'], [null, null],
  ] as const)('%s 상태의 버튼', (control, label) => {
    const html = controls({ control });

    expect(html.match(/<button/g)).toHaveLength(label === null ? 1 : 2);
    if (label !== null) expect(html).toContain(label);
    // 비상 정지는 항상 마지막(오른쪽 끝)
    expect(html.lastIndexOf('비상 정지')).toBeGreaterThan(label === null ? -1 : html.indexOf(label));
  });

  it('요청 중에는 제어 버튼만 잠기고 비상 정지는 잠기지 않는다', () => {
    const html = controls({ command: { kind: 'waiting', command: 'PAUSE' }, safety: { kind: 'stopping' } });

    expect(html).toContain('요청 중…');
    expect(html.match(/disabled/g)).toHaveLength(1);
    expect(html.slice(html.indexOf('estop'))).not.toContain('disabled');
  });

  it('진행 중에는 시작 버튼이 동작 중으로 잠기고, 비상 정지는 잠기지 않는다', () => {
    const html = controls({ control: 'START', lockedLabel: '동작 중' });

    expect(html).toContain('동작 중');
    expect(html).not.toContain('시작');
    expect(html).not.toContain('ctrl-note');
    expect(html.match(/disabled/g)).toHaveLength(1);
    expect(html.slice(html.indexOf('class="estop"'))).not.toContain('disabled');
  });

  it('잠그지 않으면 시작 버튼을 누를 수 있다', () => {
    expect(controls({ control: 'START' })).not.toContain('disabled');
  });

  it('리셋을 기다리는 동안 리셋 버튼이 잠긴다', () => {
    expect(controls({ control: 'RESET', safety: { kind: 'resetting' } })).toContain('요청 중…');
  });
});

describe('StateBanner · TaskCard · StepBar', () => {
  it('배너에 상태·다음 행동·음성 문구를 그린다', () => {
    const html = renderToStaticMarkup(<StateBanner banner={describeProcess(stateAfter('OPERATOR_START', 'PACK_FAIL')).banner} />);

    expect(html).toContain('kind-fail');
    expect(html).toContain('작업자 확인 필요');
    expect(html).toContain('<q>작업자 확인이 필요합니다</q>');
  });

  it('정해진 음성 문구가 없으면 음성 칸을 그리지 않는다', () => {
    const html = renderToStaticMarkup(<StateBanner banner={describeProcess(stateAfter('OPERATOR_START', 'DRIVING')).banner} />);

    expect(html).not.toContain('<q>');
  });

  it('할 일이 있으면 강조하고 버튼을 보여 준다', () => {
    const { task } = describeProcess(stateAfter('OPERATOR_START', 'MATCH_FAIL'));
    const html = renderToStaticMarkup(<TaskCard task={task} command={{ kind: 'idle' }} onCommand={noop} />);

    expect(html).toContain('p-task active');
    expect(html).toContain('조치 완료 — 다시 인식');
  });

  it('할 일이 없으면 버튼이 없다', () => {
    const { task } = describeProcess(stateAfter('OPERATOR_START'));

    expect(renderToStaticMarkup(<TaskCard task={task} command={{ kind: 'idle' }} onCommand={noop} />)).not.toContain('<button');
  });

  it('진행 바는 12칸이고 현재 단계를 표시한다', () => {
    const html = renderToStaticMarkup(<StepBar cells={stepCells(stateAfter('OPERATOR_START', 'DRIVING'))} />);

    expect(html.match(/<li/g)).toHaveLength(12);
    expect(html.match(/aria-current="step"/g)).toHaveLength(1);
  });
});

describe('noticesFor', () => {
  const input = (change: Partial<NoticeInput>): NoticeInput => ({
    mode: 'RUNNING', safety: { kind: 'idle' }, command: { kind: 'idle' }, motion: { limo: 'unknown', fr5: 'unknown' }, ...change,
  });

  it('평소에는 알림이 없다', () => {
    expect(noticesFor(input({}))).toEqual([]);
  });

  it('비상 정지 중에는 로봇별로 정지 확인 결과를 알린다', () => {
    const notices = noticesFor(input({ mode: 'ESTOP', motion: { limo: 'still', fr5: 'moving' } }));

    expect(notices.map((n) => n.level)).toEqual(['info', 'alert']);
    expect(notices[1]!.text).toContain('물리 비상 정지');
  });

  it('값이 없으면 멈췄다고 하지 않는다', () => {
    const notices = noticesFor(input({ mode: 'ESTOP' }));

    expect(notices.every((n) => n.level === 'alert' && n.text.includes('확인할 수 없습니다'))).toBe(true);
  });

  it('정지 전송에 실패하면 물리 버튼을 안내한다', () => {
    const notices = noticesFor(input({ safety: { kind: 'stopFailed', reason: '시간 초과' } }));

    expect(notices[0]!.text).toContain('물리 비상 정지 버튼');
    expect(notices).toHaveLength(3);
  });

  it.each([
    ['timeout', '응답이 없습니다'], ['unsent', '보내지 못했습니다'],
  ] as const)('명령 %s 를 알린다', (kind, text) => {
    expect(noticesFor(input({ command: { kind, command: 'PAUSE' } }))[0]!.text).toContain(text);
  });
});

describe('elapsedText', () => {
  it('대기는 0, 시작을 못 본 실행은 —', () => {
    expect([elapsedText(null, true), elapsedText(null, false), elapsedText(222.6, false)]).toEqual(['00:00.0', '—', '03:42.6']);
  });
});

describe('주문 카드 · 품질 게이트', () => {
  const card = findCard(CARD_CATALOG, 'card_17_b')!;

  it('카드 번호와 과일 열 칸을 한글 이름으로 그린다', () => {
    const html = renderToStaticMarkup(
      <OrderPanel cardId={card.id} card={card} lines={orderLines(stateAfter('OPERATOR_START'), card)} />,
    );

    expect(html).toContain('No. 17');
    expect(html.match(/<li/g)).toHaveLength(10);
    FRUIT_IDS.forEach((fruit) => expect(html).toContain(`<span class="fn">${FRUIT_NAMES[fruit]}</span>`));
  });

  it.each([
    [null, '기다리는 중'], ['card_99_a', '카드 정의에 없는 카드: card_99_a'],
  ])('카드가 %j 이면 칸 대신 이유를 알려 준다', (cardId, text) => {
    const html = renderToStaticMarkup(<OrderPanel cardId={cardId} card={null} lines={[]} />);

    expect(html).toContain(text);
    expect(html).toContain('No. —');
    expect(html).not.toContain('<li');
  });

  it('과일 10종의 아이콘이 서로 다르다', () => {
    const icons = FRUIT_IDS.map((fruit) => renderToStaticMarkup(<FruitIcon fruit={fruit} />));

    expect(new Set(icons).size).toBe(FRUIT_IDS.length);
  });

  it('품질 게이트 네 줄과 결과 칩', () => {
    const html = renderToStaticMarkup(<GatePanel gates={qualityGates(stateAfter('OPERATOR_START', 'PACK_FAIL'))} />);

    expect(html.match(/<li/g)).toHaveLength(4);
    expect(html).toContain('result-fail');
    expect(html).toContain('실패 3/3');
  });
});

describe('TopBar', () => {
  const bar = (demo: string | null = null) => renderToStaticMarkup(
    <TopBar elapsed="03:42.6" demo={demo} connection={<i>conn</i>} controls={<i>controls</i>} />,
  );

  it('경과 시간 · 연결 요약 · 제어 버튼을 함께 그리고 라운드와 엔지니어 모드 버튼은 없다', () => {
    const html = bar();

    expect(html).not.toContain('라운드');
    expect(html).toContain('03:42.6');
    expect(html.indexOf('conn')).toBeLessThan(html.indexOf('controls'));
    expect(html).not.toContain('엔지니어 모드');
  });

  it('데모면 실제 로봇 신호가 아니라고 알린다', () => {
    expect(bar('pack')).toContain('실제 로봇 신호가 아닙니다');
    expect(bar()).not.toContain('데모');
  });
});

describe('엔지니어 패널', () => {
  it.each([
    [[], null],
    [['OPERATOR_START', 'ESTOP_BUTTON'], 1],
    [['OPERATOR_START', 'DRIVING', 'PERSON_STOP'], 2],
    [['OPERATOR_START', 'OPERATOR_PAUSE'], 3],
    [['OPERATOR_START', 'PACK_OK'], 4],
    [['OPERATOR_START', 'ARRIVED'], 6],
    [['OPERATOR_START', 'DRIVING'], 8],
    [['OPERATOR_START'], null],
  ] as const)('%j 에서 이기는 규칙은 %s', (codes, rule) => {
    expect(activeRule(stateAfter(...codes))).toBe(rule);
  });

  it('이기는 규칙 한 줄만 강조한다', () => {
    const html = renderToStaticMarkup(<PriorityPanel active={3} />);

    expect(html.match(/<li/g)).toHaveLength(PRIORITY_RULES.length);
    expect(html.match(/class="on"/g)).toHaveLength(1);
    expect(html).not.toContain('주먹');
  });

  it('받는 곳이 없는 토픽은 정상이라고 하지 않는다', () => {
    const topics = receptionTopics({ command: '/operator_command', jointStates: '/joints', odometry: '/odom' });
    const rows = topics.map((topic) => receptionRow(topic, null, 0));
    const html = renderToStaticMarkup(<ReceptionPanel rows={rows} connection="open" />);

    expect(html).not.toContain('정상');
    expect(html).not.toContain('/hand_action');
  });

  it('기록은 시작부터의 경과 시간으로 보여 준다', () => {
    const rows = logRows([{ time: 66000, code: 'DRIVING' }, { time: 1000, code: 'OPERATOR_START' }], 1000);

    expect(rows.map((row) => [row.time, row.text])).toEqual([['01:05.0', '자동 주행 시작'], ['00:00.0', '작업 시작']]);
  });

  it('시작을 못 본 기록은 시각으로 보여 준다', () => {
    expect(logRows([{ time: 0, code: 'DRIVING' }], null)[0]!.time).toMatch(/\d{2}:\d{2}:\d{2}/);
  });

  it('기록이 없으면 없다고 알려 준다', () => {
    expect(renderToStaticMarkup(<EventLogPanel rows={[]} />)).toContain('아직 기록 없음');
  });
});

describe('키트박스 · 결과 요약', () => {
  const card = findCard(CARD_CATALOG, 'card_17_b')!;
  const pack = (state: ProcessState, fruit: FruitId, slot?: number) => reduceProcess(state, { time: 0, code: 'ITEM_PACKED', fruit, slot });
  const kitting = () => stateAfter('OPERATOR_START', 'CARD_PARSED');

  it('대기면 그리지 않는다', () => {
    expect(kitboxView(stateAfter(), card)).toBeNull();
  });

  it('칸은 실제로 넣은 칸 번호로 채운다 (꼬치 순서와 다름)', () => {
    // 블루베리는 꼬치 1번이지만 키트박스 3번 칸에 들어간다
    const state = pack(pack(kitting(), 'blueberry', 3), 'grape', 1);
    const view = kitboxView(state, card)!;

    expect(view.cells.map((cell) => cell.fruit)).toEqual(['grape', null, 'blueberry', null, null]);
    expect(view.placed).toBe(2);
    expect(view.headline).toBe('물품 담는 중 · 2 / 5');
  });

  it('칸 번호 없이 온 물품은 세되 칸에 그리지 않는다', () => {
    const view = kitboxView(pack(kitting(), 'lemon'), card)!;

    expect(view.cells.every((cell) => cell.fruit === null)).toBe(true);
    expect(view.unknownSlot).toEqual(['lemon']);
    expect(view.placed).toBe(1);
  });

  it('빈 칸은 같은 빈 칸 그림, 찬 칸은 넣은 물품 그림', () => {
    const html = renderToStaticMarkup(<KitboxPanel view={kitboxView(pack(kitting(), 'blueberry', 3), card)} />);

    expect(html.match(/empty-slot/g)).toHaveLength(4);
    expect(html).toContain('블루베리');
  });

  it('라운드가 바뀌면 새 키트박스다', () => {
    const state = reduceProcess(pack(kitting(), 'blueberry', 3), { time: 0, code: 'CARD_PARSED', round: 2 });

    expect(state.kitSlots).toEqual({});
  });

  it('키팅 뒤에는 박스가 있는 곳을 알려 준다', () => {
    expect(kitboxView(stateAfter('OPERATOR_START', 'DRIVING'), card)!.where).toBe('LIMO에 실려 이동 중');
  });

  it('결과 요약은 이번 실행의 재시도·정지만 센다', () => {
    const state = { ...stateAfter('OPERATOR_START', 'DONE'), startedAt: 1000, endedAt: 61_000 };
    const history = [
      { time: 500, code: 'PACK_RETRY' as const }, { time: 2000, code: 'PACK_RETRY' as const }, { time: 3000, code: 'PERSON_STOP' as const },
    ];
    const summary = doneSummary(state, history, 31_000);

    expect(summary).toEqual({ totalS: 60, roundS: [30, 30], retries: 1, personStops: 1, pauses: 0 });
  });
});

describe('ActionNotice', () => {
  const notice = (...codes: readonly EventCode[]) => {
    const state = stateAfter(...codes);
    return renderToStaticMarkup(
      <ActionNotice state={state} task={describeProcess(state).task} command={{ kind: 'idle' }} onCommand={noop} />,
    );
  };

  it('누를 버튼도 비상 정지도 사람 감지도 없으면 그리지 않는다', () => {
    expect(notice()).toBe('');
    expect(notice('OPERATOR_START')).toBe('');
  });

  it('실패는 빨간 줄과 조치 버튼', () => {
    const html = notice('OPERATOR_START', 'MATCH_FAIL');

    expect(html).toContain('notice danger');
    expect(html).toContain('조치 완료 — 다시 인식');
  });

  it('비상 정지는 버튼 없이 알린다', () => {
    const html = notice('OPERATOR_START', 'ESTOP_BUTTON');

    expect(html).toContain('notice danger');
    expect(html).not.toContain('<button');
  });
});

describe('키팅 멈춤', () => {
  const stopped = () => reduceProcess(stateAfter('OPERATOR_START'), {
    time: 0, code: 'RUN_STOPPED', reason: '카드를 확정하지 못했습니다', stopCode: 'CARD_NOT_READ',
  });

  it('조치 알림 줄에 빨갛게 이유를 보여 주고, 버튼은 상단 시작을 쓴다', () => {
    const state = stopped();
    const html = renderToStaticMarkup(
      <ActionNotice state={state} task={describeProcess(state).task} command={{ kind: 'idle' }} onCommand={noop} />,
    );

    expect(html).toContain('notice danger');
    expect(html).toContain('카드를 확정하지 못했습니다');
    expect(html).not.toContain('<button');
    expect(describeProcess(state).control).toBe('START');
  });

  it('12단계에서 멈춘 단계를 빨갛게 남긴다', () => {
    expect(stepCells(stopped()).find((cell) => cell.status === 'current')).toMatchObject({ tone: 'fail' });
  });
});
