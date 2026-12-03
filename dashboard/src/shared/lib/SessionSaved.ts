/*
 * 새로고침해도 화면이 처음으로 돌아가지 않게, 값을 브라우저 탭 안(sessionStorage)에 저장합니다.
 * 탭을 닫으면 사라집니다. 저장소를 쓸 수 없거나 내용이 깨졌으면 저장하지 않은 것처럼 동작합니다.
 */
export interface KeyValueStorage {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/** 저장하는 모양이 바뀌면 숫자를 올려 옛 값을 버립니다. */
const PREFIX = 'toyfactory.v1.';

export class SessionSaved<T> {
  constructor(private readonly storage: KeyValueStorage, private readonly name: string) {}

  /** 저장한 적이 없거나 모양이 다르면 null */
  load(valid: (value: unknown) => boolean): T | null {
    try {
      const text = this.storage.getItem(PREFIX + this.name);
      if (text === null) return null;
      const value: unknown = JSON.parse(text);
      return valid(value) ? (value as T) : null;
    } catch {
      return null;
    }
  }

  save(value: T): void {
    try {
      this.storage.setItem(PREFIX + this.name, JSON.stringify(value));
    } catch {
      /* 가득 찼거나 막혀 있으면 저장만 건너뜁니다. */
    }
  }
}

/** 이 탭의 저장소. 쓸 수 없는 환경이면 undefined */
export function tabStorage(): KeyValueStorage | undefined {
  try {
    return window.sessionStorage;
  } catch {
    return undefined;
  }
}
