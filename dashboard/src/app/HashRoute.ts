export type Tab = 'live' | 'llm';

/** 주소 # 조각으로 탭(#live, #llm)을 기억합니다. */
export class HashRoute {
  static initialTab(): Tab {
    const hash = window.location.hash;
    return hash === '#llm' ? 'llm' : 'live';
  }

  static showTab(tab: Tab): void {
    HashRoute.write(tab);
  }

  private static write(fragment: string): void {
    try {
      window.history.replaceState(null, '', `#${fragment}`);
    } catch {
      /* 미리보기 등 history 를 쓸 수 없는 환경은 무시 */
    }
  }
}
