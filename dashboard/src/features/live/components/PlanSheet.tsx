import { CanvasView } from '../../../shared/canvas/CanvasView';
import { Sheet } from '../../../shared/ui';
import { LinkBadge } from './LinkBadge';
import { PlanRenderer } from '../rendering/PlanRenderer';
import { useEngine, useRenderer } from './EngineContext';

const LEGEND: ReadonlyArray<{ readonly label: string; readonly swatch: string }> = [
  { label: '바닥 라인 1 → 2 → 1', swatch: 'swatch-tape' },
  { label: '로봇팔', swatch: 'swatch-safety' },
  { label: '상자', swatch: 'swatch-kraft' },
  { label: '경로 위 감지', swatch: 'swatch-alert' },
  { label: '경로 영역 1.0 m', swatch: 'swatch-dashed' },
];

export function PlanSheet({ position }: { readonly position: string }) {
  const engine = useEngine();
  const renderer = useRenderer(PlanRenderer);
  return (
    <Sheet title="평면도" meta="/sim/ground_truth · 격자 0.5 m" aside={<><LinkBadge /><span className="k">{position}</span></>}>
      <CanvasView renderer={renderer} scene={engine.planScene} subscribe={engine.onFrame} label="작업장 평면도: 1번 창고, 2번 하역 장소, LIMO 위치" />
      <div className="legend">
        {LEGEND.map((item) => (
          <span key={item.label}><i className={item.swatch} />{item.label}</span>
        ))}
      </div>
    </Sheet>
  );
}
