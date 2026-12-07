import { describe, expect, it } from 'vitest';
import { answerKitbox, NO_KITBOX } from './kitbox';

describe('키트박스에 담긴 것 답하기', () => {
  it('칸 번호와 이름, 개수를 말한다', () => {
    const { text } = answerKitbox({ slots: [{ no: 1, fruit: 'strawberry' }, { no: 4, fruit: 'starfruit' }], unknownSlot: [], skewered: [] });
    expect(text).toContain('두 개 담겨 있어요');
    expect(text).toContain('1번 칸 딸기');
    expect(text).toContain('4번 칸');
  });

  it('꼬챙이에 꽂은 것은 박스에서 뺀 것으로 말한다', () => {
    const { text } = answerKitbox({ slots: [], unknownSlot: [], skewered: ['lemon'] });
    expect(text).toContain('남은 과일은 없어요');
    expect(text).toContain('레몬');
  });

  it('기록이 없으면 없다고 말한다', () => {
    expect(answerKitbox(null).text).toBe(NO_KITBOX);
  });
});
