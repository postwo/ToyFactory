/** 키트박스에 담긴 것을 말로 답합니다. 로봇이 '칸에 넣었다'고 알린 기록이며 카메라로 다시 확인한 값은 아닙니다. */
import type { FruitId } from '../../process';
import { count } from './korean';
import { FRUIT_NAMES, fruitList } from './labels';
import type { Answer } from './types';

export interface KitContents {
  /** 아직 박스에 있는 것: 칸 번호 순 */
  readonly slots: ReadonlyArray<{ readonly no: number; readonly fruit: FruitId }>;
  /** 넣었다고 받았지만 칸 번호가 없는 것 */
  readonly unknownSlot: readonly FruitId[];
  /** 박스에서 꺼내 꼬챙이에 꽂은 것 */
  readonly skewered: readonly FruitId[];
}

export const NO_KITBOX = '아직 키트박스에 담은 기록이 없어요. 시작해서 과일을 담으면 알려 드릴게요.';

export function answerKitbox(kit: KitContents | null): Answer {
  const tell = (text: string): Answer => ({ text, answered: true });
  if (!kit) return tell(NO_KITBOX);
  const inside = kit.slots.length + kit.unknownSlot.length;
  const out = kit.skewered.length ? ` ${fruitList(kit.skewered)}, ${count(kit.skewered.length)} 개는 꼬챙이에 꽂았어요.` : '';
  if (!inside) return tell(kit.skewered.length ? `키트박스에 남은 과일은 없어요.${out}` : NO_KITBOX);
  const parts = [...kit.slots.map(({ no, fruit }) => `${no}번 칸 ${FRUIT_NAMES[fruit]}`), ...kit.unknownSlot.map((fruit) => `칸 번호를 모르는 ${FRUIT_NAMES[fruit]}`)];
  return tell(`키트박스에 ${count(inside)} 개 담겨 있어요. ${parts.join(', ')}예요.${out}`);
}
