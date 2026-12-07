import { useCallback, useEffect, useState } from 'react';

/** 상단 바(app/App.css 의 .top)의 아래쪽 위치. 확대 화면은 여기서부터 덮습니다. */
const headerBottom = () => Math.max(0, Math.round(document.querySelector('.top')?.getBoundingClientRect().bottom ?? 0));

/** 크게 보기. top 이 null 이면 평소 크기이고, 숫자면 그 높이부터 화면을 채웁니다. Esc 로도 닫습니다. */
export function useZoom() {
  const [top, setTop] = useState<number | null>(null);
  const toggle = useCallback(() => setTop((now) => (now === null ? headerBottom() : null)), []);
  const open = top !== null;

  useEffect(() => {
    if (!open) return undefined;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setTop(null);
    };
    // 창 크기가 바뀌면 상단 바 높이도 바뀔 수 있습니다.
    const onResize = () => setTop(headerBottom());
    window.addEventListener('keydown', onKey);
    window.addEventListener('resize', onResize);
    return () => {
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('resize', onResize);
    };
  }, [open]);

  return { top, toggle };
}
