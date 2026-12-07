export type Listener = () => void;

/** 값을 읽고 변화를 듣기만 하는 쪽이 아는 모습 */
export interface ReadableStore<T> {
  readonly subscribe: (listener: Listener) => () => void;
  readonly getSnapshot: () => T;
}

/** React 의 useSyncExternalStore 와 연결되는 최소한의 관찰 가능 저장소 */
export class Store<T> implements ReadableStore<T> {
  private readonly listeners = new Set<Listener>();

  constructor(private value: T) {}

  readonly subscribe = (listener: Listener): (() => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  readonly getSnapshot = (): T => this.value;

  set(next: T): void {
    this.value = next;
    this.listeners.forEach((listener) => listener());
  }

  update(fn: (previous: T) => T): void {
    this.set(fn(this.value));
  }
}
