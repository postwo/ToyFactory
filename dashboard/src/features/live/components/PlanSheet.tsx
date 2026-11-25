import { useCallback, useMemo } from 'react';
import { CanvasView } from '../../../shared/canvas/CanvasView';
import { usePalette } from '../../../shared/theme/PaletteContext';
import { Sheet } from '../../../shared/ui';
import { WorkcellRenderer } from '../rendering/WorkcellRenderer';
import { useEngine } from './EngineContext';
import { LinkStateBadge } from './LinkStateBadge';
import { usePlan, usePoseState } from './PlanContext';
import './PlanSheet.css';

const LEGEND: ReadonlyArray<{ readonly label: string; readonly swatch: string }> = [
  { label: '주행 라인', swatch: 'swatch-safety' },
  { label: 'LIMO', swatch: 'swatch-tape' },
  { label: 'FR5 (초기 자세 고정)', swatch: 'swatch-arm' },
];

/** Unity 작업 셀 평면도. LIMO 위치만 Unity 에서 받아 움직입니다. */
export function PlanSheet() {
  const engine = useEngine();
  const { pose, layout } = usePlan();
  const state = usePoseState();
  const palette = usePalette();
  const renderer = useMemo(() => new WorkcellRenderer(palette, layout), [palette, layout]);
  const scene = useCallback(() => ({ robot: pose.current(performance.now()) }), [pose]);
  return (
    <Sheet title="평면도" meta={`${pose.topic} · 격자 0.5 m`} aside={<LinkStateBadge state={state} />}>
      <CanvasView renderer={renderer} scene={scene} subscribe={engine.onFrame} label="Unity 작업 셀 평면도: 작업대, 주행 라인, FR5, LIMO 위치" />
      <div className="legend">
        {LEGEND.map((item) => (
          <span key={item.label}><i className={item.swatch} />{item.label}</span>
        ))}
      </div>
    </Sheet>
  );
}
