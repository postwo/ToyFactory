import { useEffect, useRef } from 'react';
import type { CanvasRenderer } from './CanvasRenderer';

export type FrameSubscribe = (onFrame: () => void) => () => void;

interface CanvasViewProps<TScene> {
  readonly renderer: CanvasRenderer<TScene>;
  readonly scene: () => TScene;
  /** 매 애니메이션 프레임마다 호출되는 구독 함수 */
  readonly subscribe: FrameSubscribe;
  readonly label: string;
}

/** 프레임 신호가 올 때마다 renderer 로 scene 을 다시 그리는 캔버스 */
export function CanvasView<TScene>({ renderer, scene, subscribe, label }: CanvasViewProps<TScene>) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const sceneRef = useRef(scene);
  sceneRef.current = scene;

  useEffect(
    () =>
      subscribe(() => {
        if (canvasRef.current) renderer.render(canvasRef.current, sceneRef.current());
      }),
    [renderer, subscribe],
  );

  return <canvas ref={canvasRef} aria-label={label} />;
}
