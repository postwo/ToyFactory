import { createContext, useContext, type ReactNode } from 'react';

/**
 * 서비스 객체 하나를 React 트리에 내려주는 Provider 와 hook 을 한 번에 만듭니다.
 * 기능 패키지마다 같은 보일러플레이트를 반복하지 않기 위한 공장 함수입니다.
 */
export function createServiceContext<T>(name: string) {
  const Context = createContext<T | null>(null);

  function Provider({ value, children }: { readonly value: T; readonly children: ReactNode }) {
    return <Context.Provider value={value}>{children}</Context.Provider>;
  }

  function useService(): T {
    const value = useContext(Context);
    if (value == null) throw new Error(`${name} Provider 밖에서 사용했습니다.`);
    return value;
  }

  return [Provider, useService] as const;
}
