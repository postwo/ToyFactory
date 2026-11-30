import type { VoiceConfig } from '../../../config/env';
import type { Synthesis } from '../api/VoiceAiClient';
import { ServerSpeaker } from './ServerSpeaker';
import { BrowserSpeaker, type Speaker } from './Speaker';

/** 설정(VITE_VOICE_SPEAK_ENGINE)에 맞는 스피커 */
export function createSpeaker(speech: VoiceConfig['speech'], synthesis: Synthesis): Speaker {
  const browser = new BrowserSpeaker(speech);
  return speech.engine === 'server' ? new ServerSpeaker(synthesis, browser) : browser;
}
