import { describe, expect, it } from 'vitest';
import { ServerSpeaker, type Player } from './ServerSpeaker';
import type { Speaker } from './Speaker';

function setup(synthesize: (text: string) => Promise<Blob>, play: Player['play'] = async () => undefined) {
  const done: string[] = [];
  const backup: Speaker = { available: true, speak: async (text) => void done.push(`backup:${text}`), cancel: () => undefined };
  const player: Player = { play: async (audio) => { done.push('play'); await play(audio); }, stop: () => done.push('stop') };
  return { speaker: new ServerSpeaker({ synthesize }, backup, player), done };
}

const sound = async () => new Blob(['mp3']);

describe('ServerSpeaker', () => {
  it('서버 소리를 튼다', async () => {
    const { speaker, done } = setup(sound);
    await speaker.speak('네');
    expect(done).toEqual(['play']);
  });

  it.each([
    ['서버가 못 만들면', async () => { throw new Error('HTTP 502'); }, undefined, ['backup:네']],
    ['틀지 못하면', sound, async () => { throw new Error('blocked'); }, ['play', 'backup:네']],
  ])('%s 다른 스피커로 읽는다', async (_name, synthesize, play, expected) => {
    const { speaker, done } = setup(synthesize, play);
    await speaker.speak('네');
    expect(done).toEqual(expected);
  });

  it('받는 동안 멈추면 틀지 않는다', async () => {
    const { speaker, done } = setup(sound);
    const speaking = speaker.speak('네');
    speaker.cancel();
    await speaking;
    expect(done).toEqual(['stop']);
  });
});
