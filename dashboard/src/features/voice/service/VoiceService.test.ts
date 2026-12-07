import { describe, expect, it } from 'vitest';
import type { KeyValueStorage } from '../../../shared/lib/SessionSaved';
import { memoryStorage } from '../../../shared/lib/memoryStorage';
import { FakeTimers } from '../../../shared/rosbridge/testDoubles';
import type { MicrophoneEvents } from '../audio/Microphone';
import type { Orders } from '../api/OrderClient';
import type { RobotControl } from '../api/RobotControl';
import type { DaySchedule, Interpretation, WeatherReport } from '../domain/types';
import { order } from '../testOrder';
import { VoiceService } from './VoiceService';

const settings = { refreshMs: 1000, confirmSeconds: 3, maxChars: 200, activity: { minLevel: 0.01, noiseRatio: 3, minSpeechMs: 200, silenceMs: 900, maxMs: 8000 },
  requireName: true, nameAliases: ['도톡'], bargeIn: false, hush: ['그만'], stopNeedsName: false, motionNeedsName: true,
  control: { enabled: true, estop: ['비상정지'], stopNow: ['멈춰'], notCommand: ['풀', '왜'], pause: ['정지'], start: ['시작해'], resume: ['재개'] }, followUpSeconds: 8, followUpAfterReply: false, historyTurns: 4, analysis: { pollSeconds: 5, timeoutSeconds: 10 }, idleStopSeconds: 120,
  speech: { enabled: true, engine: 'browser' as const, lang: 'ko-KR', voiceName: '', rate: 1, tailMs: 400 }, yes: ['네'], no: ['아니'] };
const heard = (patch: Partial<Interpretation>): Interpretation => ({ intent: 'order', fruit: null, position: null, elapsed_s: 1.2, ...patch });
const reverse = heard({ intent: 'reorder', position: 'reverse' });

const idle: RobotControl = { emergencyStop: async () => '', button: () => null, send: () => false, summary: () => '대기 중', cardLine: () => null, kitbox: () => null };
const weather: WeatherReport = { found: true, place: '서울', day: 'today', condition: '맑음', now_c: 3, min_c: -1, max_c: 8, rain_percent: 60 };
const schedule: DaySchedule = { day: 'tomorrow', configured: true, items: [{ time: '14:30', title: '회의' }] };
const info = { weather: async () => weather, schedule: async () => schedule };

function setup(said: Interpretation = reverse, patch: Partial<Orders> = {}, options: Partial<typeof settings> = {}, storage?: KeyValueStorage) {
  const asked: Array<{ text: string; history: unknown }> = [];
  const applied: unknown[] = [];
  const timers = new FakeTimers();
  let spoken = said;
  const orders: Orders = {
    list: async () => [order()],
    failureReason: async () => '',
    reorder: async (id, fruits, base) => {
      applied.push({ id, fruits, base });
      return order({ fruits });
    },
    ...patch,
  };
  const mic = { text: '', closed: 0, muted: false, events: null as MicrophoneEvents | null };
  const read: Array<{ text: string; done: () => void }> = [];
  const speaker = {
    available: true,
    speak: (text: string) => new Promise<void>((done) => read.push({ text, done })),
    cancel: () => read.splice(0).forEach((s) => s.done()),
  };
  const microphone = {
    open: async (events: MicrophoneEvents) => {
      mic.events = events;
      return { close: () => { mic.closed += 1; }, setMuted: (muted: boolean) => { mic.muted = muted; } };
    },
  };
  const ai = { ...info, interpret: async (text: string, history?: unknown) => { asked.push({ text, history }); return spoken; }, transcribe: async () => ({ text: mic.text, elapsed_s: 0.7 }) };
  const robot = {
    button: 'START' as ReturnType<RobotControl['button']>,
    estops: 0,
    estopFailure: '',
    sent: [] as string[],
    connected: true,
    card: null as ReturnType<RobotControl['cardLine']>,
  };
  const control: RobotControl = {
    summary: () => '대기 중',
    cardLine: () => robot.card,
    kitbox: () => null,
    emergencyStop: async () => { robot.estops += 1; return robot.estopFailure; },
    button: () => robot.button,
    send: (command) => { if (robot.connected) robot.sent.push(command); return robot.connected; },
  };
  const voice = new VoiceService(ai, orders, control, { ...settings, ...options }, timers, () => '10:00:00', microphone, speaker, undefined, storage);
  /** 마이크에 한 마디 들어온 것처럼 */
  const hear = async (text: string) => {
    mic.text = text;
    mic.events?.onUtterance(new Blob(['a']));
    await voice.settled();
  };
  const state = () => voice.store.getSnapshot();
  const tick = () => timers.pending.shift()?.task();
  return { voice, applied, asked, robot, state, tick, mic, timers, hear, read, say: (next: Interpretation) => { spoken = next; } };
}

describe('VoiceService', () => {
  it('묻는 말에는 주문 값으로 답하고 로그를 남긴다', async () => {
    const { voice, state } = setup(heard({}));
    await voice.ask(' 순서 알려줘 ');
    expect(state().messages.map((m) => m.kind)).toEqual(['worker', 'robot']);
    expect(state().log[0]).toMatchObject({ said: '순서 알려줘', intent: 'order()', result: '응답', seconds: 1.2 });
  });

  it('순서 변경은 "네"를 받아야 적용한다', async () => {
    const { voice, applied, state } = setup();
    await voice.ask('반대로 해줘');
    expect(applied).toEqual([]);
    expect(state().pending?.type === 'reorder' && state().pending).toMatchObject({ proposal: { fruits: ['watermelon', 'kiwi', 'grape', 'lemon'] } });

    await voice.ask('네');
    expect(applied).toEqual([{ id: 'o-1', fruits: ['watermelon', 'kiwi', 'grape', 'lemon'], base: ['watermelon', 'kiwi', 'lemon', 'grape'] }]);
    expect(state()).toMatchObject({ pending: null, phase: 'idle' });
    expect(state().log[0].result).toBe('적용');
  });

  it('"아니"면 바꾸지 않는다', async () => {
    const { voice, applied, state } = setup();
    await voice.ask('반대로');
    await voice.ask('아니');
    expect(applied).toEqual([]);
    expect(state().log[0].result).toBe('취소');
  });

  it('답이 없으면 바꾸지 않는다', async () => {
    const { voice, applied, state, tick } = setup();
    voice.setVoice(false);                          // 읽는 동안에는 시간을 세지 않는다
    await voice.ask('반대로');
    tick();
    tick();
    expect(state().pending?.secondsLeft).toBe(1);
    tick();
    expect(applied).toEqual([]);
    expect(state().pending).toBeNull();
    await voice.confirm();
    expect(applied).toEqual([]);
  });

  it('확인을 기다리는 동안 물어볼 수는 있지만 새 변경은 받지 않는다', async () => {
    const { voice, state, say } = setup();
    await voice.ask('반대로');
    say(heard({}));
    await voice.ask('순서 알려줘');
    say(reverse);
    await voice.ask('카드대로');
    expect(state().log.map((e) => e.result)).toEqual(['확인 대기', '응답', '안내만']);
    expect(state().pending).not.toBeNull();
  });

  it('메인 서버가 거절하면 바꾸지 않았다고 알린다', async () => {
    const { voice, state } = setup(reverse, { reorder: async () => { throw new Error('HTTP 409'); } });
    await voice.ask('반대로');
    await voice.confirm();
    expect(state().messages.at(-1)?.text).toContain('바꾸지 못했어요');
    expect(state().log[0].result).toBe('오류');
  });

  it('AI 서버와 메인 서버 오류를 구분해 보여 준다', async () => {
    const down = async () => { throw new Error('HTTP 503'); };
    const noAi = new VoiceService({ ...info, interpret: down, transcribe: down }, { list: down, failureReason: down, reorder: down }, idle, settings);
    await noAi.ask('뭐 해?');
    expect(noAi.store.getSnapshot().messages[1].text).toContain('AI 서버');

    const { voice, state } = setup(heard({ intent: 'status' }), { list: down });
    await voice.ask('뭐 해?');
    expect(state().messages[1].text).toContain('메인 서버');
    expect(state().phase).toBe('idle');
  });

  it('한 번 켜면 계속 듣고, 이름을 부른 말만 처리한다', async () => {
    const { voice, state, hear, mic } = setup();
    await voice.toggleListening();
    await hear('오늘 점심 뭐 먹지');
    expect(state().log).toEqual([]);
    expect(state().messages.at(-1)).toMatchObject({ kind: 'ignored' });

    await hear('토톡, 순서 반대로 해줘');
    expect(state().pending).not.toBeNull();
    expect(state().log[0].said).toBe('순서 반대로 해줘');
    expect(state()).toMatchObject({ listening: true, sttSeconds: 0.7 });

    await voice.toggleListening();
    expect(mic.closed).toBe(1);
    expect(state().listening).toBe(false);
  });

  it('확인을 기다릴 때는 이름 없이 "네"로 승인한다', async () => {
    const { voice, applied, hear } = setup();
    await voice.toggleListening();
    await hear('도톡 반대로');
    await hear('그래서 말인데');
    expect(applied).toEqual([]);
    await hear('네.');
    expect(applied).toHaveLength(1);
  });

  it('이름만 부르면 다음 말은 이름 없이 받는다', async () => {
    const { voice, state, hear } = setup(heard({}));
    await voice.toggleListening();
    await hear('토톡아');
    expect(state().messages.at(-1)?.text).toBe('네, 말씀하세요.');
    await hear('순서 알려줘');
    expect(state().log).toHaveLength(1);
    await hear('순서 알려줘');
    expect(state().log).toHaveLength(1);
  });

  it('말하는 동안에는 확인 시간을 세지 않는다', async () => {
    const { voice, state, mic, timers } = setup();
    await voice.toggleListening();
    await voice.ask('반대로');
    mic.events?.onSpeaking(true);
    const countdown = timers.pending.find((t) => t.ms === 1000)!;
    countdown.task();
    expect(state().pending?.secondsLeft).toBe(3);
  });

  it('말이 아닌 소리는 넘기고, 오래 조용하면 마이크를 끈다', async () => {
    const { voice, state, hear, timers, mic } = setup();
    await voice.toggleListening();
    await hear('');
    expect(state().messages).toEqual([]);
    timers.pending.find((t) => t.ms === 120000)!.task();
    expect(state().listening).toBe(false);
    expect(mic.closed).toBe(1);
  });

  it('마이크를 못 켜면 알려 준다', async () => {
    const down = async () => { throw new Error('Permission denied'); };
    const voice = new VoiceService({ ...info, interpret: down, transcribe: down }, { list: down, failureReason: down, reorder: down },
      idle, settings, new FakeTimers(), () => '10:00:00', { open: down });
    await voice.toggleListening();
    expect(voice.store.getSnapshot().listening).toBe(false);
    expect(voice.store.getSnapshot().messages[0].text).toContain('마이크');
  });

  describe('답 읽어 주기', () => {
    const flush = () => new Promise((resolve) => setTimeout(resolve));

    it('답만 읽고, 읽는 동안에는 마이크를 닫는다', async () => {
      const { voice, state, hear, read, mic, timers } = setup(heard({}));
      await voice.toggleListening();
      await hear('그냥 하는 말');
      expect(read).toEqual([]);

      await voice.ask('순서 알려줘');
      await flush();
      expect(read[0].text).toContain('순서로 조립할게요');
      expect(mic.muted).toBe(true);
      read[0].done();
      await voice.spoken();
      expect(mic.muted).toBe(true);                   // 스피커 소리가 가라앉을 때까지
      timers.pending.find((t) => t.ms === 400)!.task();
      expect(mic.muted).toBe(false);
      expect(state().talking).toBe(false);
    });

    it('질문을 읽는 동안에는 확인 시간을 세지 않는다', async () => {
      const { voice, state, timers } = setup();
      await voice.ask('반대로');
      timers.pending.find((t) => t.ms === 1000)!.task();
      expect(state()).toMatchObject({ talking: true, pending: { secondsLeft: 3 } });
    });

    it('끄면 읽지 않고, 화면을 벗어나면 멈춘다', async () => {
      const { voice, state, read, mic } = setup(heard({}));
      await voice.toggleListening();
      await voice.ask('순서');
      await flush();
      voice.stopListening();
      expect(state().talking).toBe(false);
      expect(mic.closed).toBe(1);

      voice.setVoice(false);
      await voice.ask('순서');
      await flush();
      expect(read).toEqual([]);
    });
  });

  describe('말로 하는 버튼 명령', () => {
    it('비상 정지는 이름도 확인도 없이 바로 보내고, 기다리던 변경을 버린다', async () => {
      const { voice, robot, state, hear, applied } = setup();
      voice.setVoice(false);
      await voice.toggleListening();
      await hear('토톡 반대로');
      await hear('비상정지!');
      expect(robot.estops).toBe(1);
      expect(state().pending).toBeNull();
      expect(applied).toEqual([]);
      expect(state().log.map((e) => e.result)).toEqual(['취소', '응답']);
      expect(state().messages.at(-1)?.text).toContain('비상 정지를 걸었어요');
    });

    it('비상 정지를 못 보내면 물리 버튼을 누르라고 알린다', async () => {
      const { voice, robot, state } = setup();
      robot.estopFailure = 'HTTP 500';
      await voice.ask('멈춰');
      expect(state().messages.at(-1)).toMatchObject({ kind: 'error' });
      expect(state().messages.at(-1)?.text).toContain('물리 비상 정지 버튼');
    });

    it('다른 말을 처리하는 중에도 비상 정지는 받는다', async () => {
      const { voice, robot } = setup();
      const asking = voice.ask('반대로');
      await voice.ask('비상정지');
      expect(robot.estops).toBe(1);
      await asking;
    });

    it('시작은 확인을 받아야 보내고, 말로는 이름까지 불러야 한다', async () => {
      const { voice, robot, state, hear } = setup();
      voice.setVoice(false);
      await voice.toggleListening();
      await hear('토톡 시작해');
      expect(robot.sent).toEqual([]);
      expect(state().pending).toMatchObject({ type: 'command', command: 'START' });

      await hear('네');
      expect(robot.sent).toEqual([]);
      await hear('토톡 네');
      expect(robot.sent).toEqual(['START']);
      expect(state().pending).toBeNull();
    });

    it('확인하는 사이 상태가 바뀌거나 비상 정지 중이면 움직이지 않는다', async () => {
      const { voice, robot, state } = setup();
      await voice.ask('시작해');
      robot.button = 'PAUSE';
      await voice.confirm();
      robot.button = 'RESET';
      await voice.ask('시작해');
      expect(robot.sent).toEqual([]);
      expect(state().pending).toBeNull();
      expect(state().messages.at(-1)?.text).toContain('비상 정지 중');
    });

    it('정지는 바로 보내고, 멈춘 상태의 "시작해"는 재개를 확인한다', async () => {
      const { voice, robot, state } = setup();
      robot.button = 'PAUSE';
      await voice.ask('정지');
      expect(robot.sent).toEqual(['PAUSE']);
      robot.button = 'RESUME';
      await voice.ask('시작해');
      expect(state().pending).toMatchObject({ command: 'RESUME' });
      await voice.ask('네');
      expect(robot.sent).toEqual(['PAUSE', 'RESUME']);
    });

    it('연결이 없으면 보냈다고 하지 않는다', async () => {
      const { voice, robot, state } = setup();
      robot.connected = false;
      await voice.ask('시작해');
      await voice.confirm();
      expect(state().messages.at(-1)?.text).toContain('보내지 못했어요');
      expect(state().log[0].result).toBe('오류');
    });
  });

  describe('일상 대화', () => {
    const chat = heard({ intent: 'chat', reply: '네, 반가워요.' });

    it('대답을 그대로 말하고, 앞 대화를 함께 보낸다', async () => {
      const { voice, state, asked, applied, robot } = setup(chat);
      voice.setVoice(false);
      await voice.ask('안녕');
      await voice.ask('오늘 어때');
      expect(state().messages.at(-1)?.text).toBe('네, 반가워요.');
      expect(asked[0].history).toEqual([]);
      expect(asked[1].history).toEqual([{ role: 'user', text: '안녕' }, { role: 'assistant', text: '네, 반가워요.' }]);
      expect(applied).toEqual([]);
      expect(robot.sent).toEqual([]);
    });

    it('답을 들은 뒤 잠시는 이름 없이 이어 말한다', async () => {
      const { voice, asked, hear, timers } = setup(chat, {}, { followUpAfterReply: true });
      voice.setVoice(false);
      await voice.toggleListening();
      await hear('토톡 안녕');
      await hear('점심 뭐 먹지');
      expect(asked.map((a) => a.text)).toEqual(['안녕', '점심 뭐 먹지']);
      timers.pending.filter((t) => t.ms === 8000).at(-1)!.task();
      await hear('그러게 말이야');
      expect(asked).toHaveLength(2);
    });
  });

  describe('날씨·일정·공정 상태', () => {
    it.each([
      [heard({ intent: 'weather', day: 'today' }), '서울 날씨는 맑음이에요. 지금 기온은 3도'],
      [heard({ intent: 'schedule', day: 'tomorrow' }), '내일 일정은 한 개예요. 오후 2시 30분 회의'],
      [heard({ intent: 'status' }), '공정 화면은 지금 대기 중 상태예요. 두 번째 과일인 키위'],
    ])('%o', async (said, expected) => {
      const { voice, state } = setup(said);
      await voice.ask('알려줘');
      expect(state().messages.at(-1)?.text).toContain(expected);
    });
  });

  it('말한 도시의 날씨를 묻고, 못 찾으면 알려 준다', async () => {
    const asked: unknown[] = [];
    const ai = {
      ...info,
      weather: async (...args: unknown[]) => { asked.push(args); return { found: false as const, place: '없는곳', day: 'today' as const }; },
      interpret: async () => heard({ intent: 'weather', day: 'tomorrow', place: 'Nowhere', place_ko: '없는곳' }),
      transcribe: async () => ({ text: '', elapsed_s: 0 }),
    };
    const voice = new VoiceService(ai, { list: async () => [], failureReason: async () => '', reorder: async () => order() }, idle, settings, new FakeTimers());
    await voice.ask('없는곳 날씨');
    expect(asked).toEqual([['tomorrow', 'Nowhere', '없는곳']]);
    expect(voice.store.getSnapshot().messages.at(-1)?.text).toContain('못 찾았어요');
  });
});

describe('읽는 중에 끼어들기', () => {
  const reading = async () => {
    const context = setup(heard({}), {}, { bargeIn: true });
    await context.voice.toggleListening();
    await context.voice.ask('순서 알려줘');
    await new Promise((resolve) => setTimeout(resolve));
    expect(context.state().talking).toBe(true);
    return context;
  };

  it('마이크를 열어 두고, "그만"이면 읽기만 멈춘다', async () => {
    const { hear, state, mic, robot } = await reading();
    expect(mic.muted).toBe(false);
    await hear('토톡 그만');
    expect(state().talking).toBe(false);
    expect(robot.estops).toBe(0);
  });

  it('"멈춰"는 비상 정지를 걸고 읽기를 멈춘다', async () => {
    const { hear, robot } = await reading();
    await hear('멈춰');
    expect(robot.estops).toBe(1);
  });

  it('스피커 소리처럼 긴 말, 시작 명령은 버린다', async () => {
    const { hear, state, robot, asked } = await reading();
    const before = state().messages.length;
    await hear('가장 최근에 멈춘 건 키팅이에요 비상정지를 확인하세요');
    await hear('토톡 시작해');
    expect(state().messages.length).toBe(before);
    expect(state().talking).toBe(true);
    expect(robot.estops).toBe(0);
    expect(asked.length).toBe(1);
  });
});

describe('카드의 꽂는 순서', () => {
  const line = { card: 16, round: 1, fruits: ['strawberry', 'grape'] as const };
  const last = (state: () => { messages: readonly { text: string }[] }) => state().messages.slice(-1)[0]!.text;

  it('실물처럼 주문이 없으면 읽은 카드로 답한다', async () => {
    const { voice, robot, state } = setup(heard({}), { list: async () => [] });
    robot.card = line;
    await voice.ask('순서 알려줘');
    expect(last(state)).toBe('카드 16번이에요. 지금 1번 꼬챙이 조립 순서는 딸기, 포도 순이에요.');
  });

  it('메인 서버가 안 돼도 카드로 답한다', async () => {
    const { voice, robot, state } = setup(heard({}), { list: () => Promise.reject(new Error('끊김')) });
    robot.card = line;
    await voice.ask('순서 알려줘');
    expect(last(state)).toContain('카드 16번');
  });

  it('카드도 주문도 없으면 아직 읽지 않았다고 한다', async () => {
    const { voice, state } = setup(heard({}), { list: async () => [] });
    await voice.ask('순서 알려줘');
    expect(last(state)).toContain('아직 읽은 카드가 없어요');
  });
});

describe('새로고침 뒤의 대화', () => {
  it('대화를 되살리고, 다시 읽거나 승인 대기를 되살리지 않는다', async () => {
    const storage = memoryStorage();
    const first = setup(reverse, {}, {}, storage);
    await first.voice.ask('반대로 해줘');
    expect(first.state().pending).not.toBeNull();

    const next = setup(heard({}), {}, {}, storage);
    expect(next.state().messages.map((m) => m.text)).toEqual(first.state().messages.map((m) => m.text));
    expect(next.state().pending).toBeNull();
    expect(next.read).toEqual([]);
    await next.voice.ask('네');
    expect(next.applied).toEqual([]);
    expect(next.state().messages.map((m) => m.id)).toEqual(next.state().messages.map((_, i) => i + 1));
  });
});
