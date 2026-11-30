/** 날씨·일정 답 문장. 받은 값만 말합니다. */
import { count, josa } from './korean';
import type { Answer, DaySchedule, WeatherReport } from './types';

const DAY_NAMES = { today: '오늘', tomorrow: '내일' } as const;

/** 비 올 확률이 이 이상이면 우산을 권합니다. */
const UMBRELLA_PERCENT = 50;

export function answerWeather(w: WeatherReport): Answer {
  if (!w.found) return { answered: false, text: `죄송해요, ${w.place}의 위치를 못 찾았어요. 도시 이름으로 다시 말씀해 주세요.` };
  const day = DAY_NAMES[w.day];
  const now = w.now_c === null ? '' : `지금 기온은 ${w.now_c}도이고, `;
  const rain = w.rain_percent === null ? '' : ` 비 올 확률은 ${w.rain_percent}퍼센트예요.`;
  const advice = (w.rain_percent ?? 0) >= UMBRELLA_PERCENT ? ' 우산을 챙기시면 좋겠어요.' : '';
  return { answered: true, text: `${day} ${w.place} 날씨는 ${w.condition}이에요. ${now}최저 ${w.min_c}도, 최고 ${w.max_c}도예요.${rain}${advice}` };
}

export function answerSchedule(s: DaySchedule): Answer {
  const day = DAY_NAMES[s.day];
  if (!s.configured) return { answered: false, text: '아직 일정 파일이 없어요. 일정을 적어 두시면 알려 드릴게요.' };
  if (s.items.length === 0) return { answered: true, text: `${josa(day, '은', '는')} 적어 둔 일정이 없어요.` };
  const list = s.items.map((i) => (i.time ? `${spokenTime(i.time)} ${i.title}` : i.title)).join(', ');
  return { answered: true, text: `${day} 일정은 ${count(s.items.length)} 개예요. ${list}.` };
}

/** "14:30" → "오후 2시 30분" */
export function spokenTime(time: string): string {
  const [h, m] = time.split(':').map(Number);
  if (!Number.isInteger(h) || !Number.isInteger(m)) return time;
  const hour = h % 12 === 0 ? 12 : h % 12;
  return `${h < 12 ? '오전' : '오후'} ${hour}시${m ? ` ${m}분` : ''}`;
}
