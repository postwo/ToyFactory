/** AI 서버가 만든 소리를 틀고, 안 되면 다른 스피커로 읽습니다. */
import type { Synthesis } from '../api/VoiceAiClient';
import type { Speaker } from './Speaker';

/** 소리 하나를 트는 것. 시험에서는 가짜로 바꿉니다. */
export interface Player {
  /** 다 틀거나 stop 하면 끝납니다. 틀지 못하면 실패합니다. */
  play(audio: Blob): Promise<void>;
  stop(): void;
}

export class BrowserPlayer implements Player {
  private finish: (() => void) | null = null;

  play(audio: Blob): Promise<void> {
    const url = URL.createObjectURL(audio);
    const element = new Audio(url);
    return new Promise<void>((resolve, reject) => {
      this.finish = () => {
        element.pause();
        resolve();
      };
      element.onended = () => resolve();
      element.onerror = () => reject(new Error('소리를 틀지 못했습니다'));
      element.play().catch(reject);
    }).finally(() => {
      this.finish = null;
      URL.revokeObjectURL(url);
    });
  }

  stop(): void {
    this.finish?.();
  }
}

export class ServerSpeaker implements Speaker {
  readonly available = true;
  private generation = 0;

  constructor(
    private readonly synthesis: Synthesis,
    private readonly backup: Speaker,
    private readonly player: Player = new BrowserPlayer(),
  ) {}

  async speak(text: string): Promise<void> {
    const generation = this.generation;
    try {
      const audio = await this.synthesis.synthesize(text);
      // 소리를 받는 동안 멈췄으면 틀지 않습니다.
      if (generation !== this.generation) return;
      await this.player.play(audio);
    } catch {
      if (generation === this.generation) await this.backup.speak(text);
    }
  }

  cancel(): void {
    this.generation += 1;
    this.player.stop();
    this.backup.cancel();
  }
}
