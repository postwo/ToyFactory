/** 켜 두면 말 한 마디씩 잘라 넘겨 주는 마이크. 시험에서는 가짜로 바꿉니다. */
import { VoiceActivity, type ActivityOptions } from './VoiceActivity';

export interface MicrophoneEvents {
  /** 말하기 시작함(true) · 끝남(false) */
  onSpeaking(speaking: boolean): void;
  /** 말 한 마디의 소리 */
  onUtterance(audio: Blob): void;
}

export interface MicrophoneSession {
  /** true 면 마이크를 켜 둔 채 듣지 않습니다. 듣던 말은 버립니다. */
  setMuted(muted: boolean): void;
  close(): void;
}

export interface Microphone {
  open(events: MicrophoneEvents): Promise<MicrophoneSession>;
}

const SAMPLE_MS = 50;
/** 말이 없으면 이 간격으로 녹음을 새로 시작해 조용한 구간이 쌓이지 않게 합니다. */
const IDLE_RESTART_MS = 5000;

/** 브라우저 마이크. localhost 나 https 에서만 쓸 수 있고, 처음 한 번 마이크 허용이 필요합니다. */
export class BrowserMicrophone implements Microphone {
  constructor(private readonly options: ActivityOptions) {}

  async open(events: MicrophoneEvents): Promise<MicrophoneSession> {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error('이 주소에서는 마이크를 쓸 수 없습니다');
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const context = new AudioContext();
    const analyser = context.createAnalyser();
    context.createMediaStreamSource(stream).connect(analyser);
    const samples = new Float32Array(analyser.fftSize);
    const activity = new VoiceActivity(this.options);

    // 말의 첫머리가 잘리지 않도록, 말이 시작되기 전부터 녹음해 둡니다.
    let take = this.record(stream);
    let muted = false;
    const restart = (keep: boolean) => {
      take.finish(keep ? events.onUtterance : undefined);
      take = this.record(stream);
    };
    const timer = window.setInterval(() => {
      if (muted) return;
      analyser.getFloatTimeDomainData(samples);
      const level = Math.sqrt(samples.reduce((sum, v) => sum + v * v, 0) / samples.length);
      const event = activity.push(level, performance.now());
      if (event === 'start') events.onSpeaking(true);
      else if (event === 'end') {
        events.onSpeaking(false);
        restart(true);
      } else if (!activity.speaking && performance.now() - take.startedAt > IDLE_RESTART_MS) restart(false);
    }, SAMPLE_MS);

    return {
      setMuted: (next) => {
        if (next === muted) return;
        muted = next;
        if (muted) {
          if (activity.speaking) events.onSpeaking(false);
          activity.reset();
          take.finish();
        } else take = this.record(stream);
      },
      close: () => {
        window.clearInterval(timer);
        take.finish();
        stream.getTracks().forEach((track) => track.stop());
        void context.close();
      },
    };
  }

  private record(stream: MediaStream) {
    const media = new MediaRecorder(stream);
    const chunks: Blob[] = [];
    media.ondataavailable = (event) => chunks.push(event.data);
    media.start();
    return {
      startedAt: performance.now(),
      /** deliver 가 없으면 버립니다. */
      finish(deliver?: (audio: Blob) => void) {
        media.onstop = () => deliver?.(new Blob(chunks, { type: media.mimeType }));
        if (media.state !== 'inactive') media.stop();
      },
    };
  }
}
