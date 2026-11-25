import { useCallback, useRef, type MouseEvent, type PointerEvent } from 'react';
import { useCameraControl } from './CameraContext';

const PRIMARY_BUTTON = 1;

/** 영상 칸의 끌기와 휠을 카메라 조작으로 바꿉니다. */
export function useCameraGestures() {
  const camera = useCameraControl();
  const last = useRef<{ x: number; y: number } | null>(null);
  const detach = useRef<(() => void) | null>(null);

  // React 의 onWheel 은 passive 라 화면 스크롤을 막을 수 없어 직접 등록합니다.
  const ref = useCallback(
    (element: HTMLDivElement | null) => {
      detach.current?.();
      detach.current = null;
      if (!element || !camera.enabled) return;
      const onWheel = (event: WheelEvent) => {
        event.preventDefault();
        camera.zoom(event.deltaY);
      };
      element.addEventListener('wheel', onWheel, { passive: false });
      detach.current = () => element.removeEventListener('wheel', onWheel);
    },
    [camera],
  );

  const end = () => {
    last.current = null;
  };

  const handlers = {
    onPointerDown: (event: PointerEvent<HTMLDivElement>) => {
      event.currentTarget.setPointerCapture(event.pointerId);
      last.current = { x: event.clientX, y: event.clientY };
    },
    onPointerMove: (event: PointerEvent<HTMLDivElement>) => {
      if (!last.current || event.buttons === 0) return;
      const dx = event.clientX - last.current.x;
      const dy = event.clientY - last.current.y;
      last.current = { x: event.clientX, y: event.clientY };
      // 왼쪽 버튼은 회전, 오른쪽 버튼이나 Shift 끌기는 이동
      if (event.buttons === PRIMARY_BUTTON && !event.shiftKey) camera.rotate(dx, dy);
      else camera.pan(dx, dy);
    },
    onPointerUp: end,
    onPointerCancel: end,
    onContextMenu: (event: MouseEvent) => event.preventDefault(),
  };

  return {
    enabled: camera.enabled,
    hint: camera.enabled ? '끌기: 회전 · 오른쪽 끌기: 이동 · 휠: 확대' : undefined,
    props: { ref, ...(camera.enabled ? handlers : {}) },
  };
}
