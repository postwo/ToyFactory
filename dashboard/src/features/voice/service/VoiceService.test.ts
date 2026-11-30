import { describe, expect, it } from 'vitest';
import { FakeTimers } from '../../../shared/rosbridge/testDoubles';
import type { MicrophoneEvents } from '../audio/Microphone';
import type { Orders } from '../api/OrderClient';
import type { Interpretation } from '../domain/types';
import { order } from '../testOrder';
import { VoiceService } from './VoiceService';

const settings = { refreshMs: 1000, confirmSeconds: 3, maxChars: 200, activity: { minLevel: 0.01, noiseRatio: 3, minSpeechMs: 200, silenceMs: 900, maxMs: 8000 },
  requireName: true, nameAliases: ['도톡'], followUpSeconds: 8, idleStopSeconds: 120,
  speech: { enabled: true, engine: 'browser' as const, lang: 'ko-KR', voiceName: '', rate: 1, tailMs: 400 }, yes: ['네'], no: ['아니'], examples: [] };
const heard = (patch: Partial<Interpretation>): Interpretation => ({ intent: 'order', fruit: null, position: null, elapsed_s: 1.2, ...patch });
const reverse = heard({ intent: 'reorder', position: 'reverse' });

function setup(said: Interpretation = reverse, patch: Partial<Orders> = {}) {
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
  const ai = { interpret: async () => spoken, transcribe: async () => ({ text: mic.text, elapsed_s: 0.7 }) };
  const voice = new VoiceService(ai, orders, settings, timers, () => '10:00:00', microphone, speaker);
  /** 마이크에 한 마디 들어온 것처럼 */
  const hear = async (text: string) => {
    mic.text = text;
    mic.events?.onUtterance(new Blob(['a']));
    await voice.settled();
  };
  const state = () => voice.store.getSnapshot();
  const tick = () => timers.pending.shift()?.task();
  return { voice, applied, state, tick, mic, timers, hear, read, say: (next: Interpretation) => { spoken = next; } };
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
    expect(state().pending?.proposal.fruits).toEqual(['watermelon', 'kiwi', 'grape', 'lemon']);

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
    expect(state().messages.at(-1)?.text).toContain('바꾸지 않았습니다');
    expect(state().log[0].result).toBe('오류');
  });

  it('AI 서버와 메인 서버 오류를 구분해 보여 준다', async () => {
    const down = async () => { throw new Error('HTTP 503'); };
    const noAi = new VoiceService({ interpret: down, transcribe: down }, { list: down, failureReason: down, reorder: down }, settings);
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
    const voice = new VoiceService({ interpret: down, transcribe: down }, { list: down, failureReason: down, reorder: down },
      settings, new FakeTimers(), () => '10:00:00', { open: down });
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
      expect(read[0].text).toContain('꽂는 순서는');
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
});
