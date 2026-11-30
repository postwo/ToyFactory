/** 글을 소리 내어 읽습니다. 다른 음성 엔진을 쓰려면 이 인터페이스를 구현합니다. */
export interface Speaker {
  readonly available: boolean;
  /** 다 읽거나 멈추면 끝납니다. */
  speak(text: string): Promise<void>;
  cancel(): void;
}

export interface SpeechOptions {
  readonly lang: string;
  /** 비우면 lang 의 첫 음성 */
  readonly voiceName: string;
  readonly rate: number;
}

/** 끝났다는 알림이 오지 않아도 풀리도록, 글자 수로 어림한 상한 */
const limitMs = (text: string, rate: number) => 3000 + (text.length * 300) / rate;

/** 브라우저 내장 음성. 온라인 음성(예: "Google 한국의")은 읽는 문장이 그 회사 서버로 갑니다. */
export class BrowserSpeaker implements Speaker {
  constructor(private readonly options: SpeechOptions) {}

  get available(): boolean {
    return typeof window !== 'undefined' && 'speechSynthesis' in window;
  }

  speak(text: string): Promise<void> {
    if (!this.available) return Promise.resolve();
    const { lang, voiceName, rate } = this.options;
    const utterance = new SpeechSynthesisUtterance(text);
    const voices = window.speechSynthesis.getVoices();
    const voice = voices.find((v) => v.name === voiceName) ?? voices.find((v) => v.lang === lang);
    if (voice) utterance.voice = voice;
    utterance.lang = lang;
    utterance.rate = rate;
    return new Promise((resolve) => {
      const timer = window.setTimeout(() => done(), limitMs(text, rate));
      const done = () => {
        window.clearTimeout(timer);
        resolve();
      };
      utterance.onend = done;
      utterance.onerror = done;
      window.speechSynthesis.speak(utterance);
    });
  }

  cancel(): void {
    if (this.available) window.speechSynthesis.cancel();
  }
}
