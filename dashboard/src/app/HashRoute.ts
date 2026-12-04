export type Tab = 'live' | 'voice' | 'llm';

/** 주소 # 조각으로 탭(#live, #voice, #llm)을 기억합니다. */
export class HashRoute {
  static initialTab(): Tab {
    const hash = window.location.hash;
    // 토톡 탭은 숨겼습니다 (TabBar.tsx 참고).
    // if (hash === '#voice') return 'voice';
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
