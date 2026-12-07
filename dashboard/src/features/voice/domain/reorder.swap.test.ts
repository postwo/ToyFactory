import { describe, expect, it } from 'vitest';
import { order } from '../testOrder';
import { propose } from './reorder';

const base = order();
const head = base.fruits.slice(0, base.fixed_count);
const [a, b, ...rest] = base.fruits.slice(base.fixed_count);

describe('두 과일 맞바꾸기', () => {
  it('두 과일의 자리만 바꾼다', () => {
    const result = propose(base, { position: 'swap', fruit: a!, fruit2: b! });
    expect(result.ok && result.proposal.fruits).toEqual([...head, b, a, ...rest]);
  });

  it('과일이 하나뿐이거나 이미 작업 중이면 바꾸지 않는다', () => {
    expect(propose(base, { position: 'swap', fruit: a!, fruit2: null }).ok).toBe(false);
    if (head.length) expect(propose(base, { position: 'swap', fruit: head[0]!, fruit2: a! }).ok).toBe(false);
  });
});
