/** 고정 길이 숫자 버퍼. 가득 차면 가장 오래된 값을 버립니다. */
export class RingBuffer {
  private readonly items: number[] = [];

  constructor(private readonly capacity: number) {}

  push(value: number): void {
    this.items.push(value);
    if (this.items.length > this.capacity) this.items.shift();
  }

  toArray(): number[] {
    return this.items.slice();
  }
}

/** id 별 RingBuffer 를 필요할 때 만들어 돌려줍니다. */
export class HistoryStore {
  private readonly buffers = new Map<string, RingBuffer>();

  constructor(private readonly capacity: number) {}

  buffer(id: string): RingBuffer {
    let buffer = this.buffers.get(id);
    if (!buffer) {
      buffer = new RingBuffer(this.capacity);
      this.buffers.set(id, buffer);
    }
    return buffer;
  }
}
