import type { Mode } from '../features/live';

export type Tab = 'live' | 'test' | 'llm';

/** 주소 # 조각으로 탭(#live, #test, #llm)과 수동 모드(#manual)를 기억합니다. */
export class HashRoute {
  static initialTab(): Tab {
    const hash = window.location.hash;
    return hash === '#test' ? 'test' : hash === '#llm' ? 'llm' : 'live';
  }

  static initialMode(): Mode {
    return window.location.hash === '#manual' ? 'MANUAL' : 'AUTO';
  }

  static showTab(tab: Tab): void {
    HashRoute.write(tab);
  }

  static showMode(mode: Mode): void {
    HashRoute.write(mode === 'MANUAL' ? 'manual' : 'live');
  }

  private static write(fragment: string): void {
    try {
      window.history.replaceState(null, '', `#${fragment}`);
    } catch {
      /* 미리보기 등 history 를 쓸 수 없는 환경은 무시 */
    }
  }
}
