import { CanvasView } from '../../../shared/canvas/CanvasView';
import { Sheet, StatusBadge } from '../../../shared/ui';
import type { ArmView } from '../presentation/types';
import { ArmRenderer } from '../rendering/ArmRenderer';
import { useEngine, useRenderer } from './EngineContext';
import './ArmSheet.css';

export function ArmSheet({ arm }: { readonly arm: ArmView }) {
  const engine = useEngine();
  const renderer = useRenderer(ArmRenderer);
  const joints = [
    { label: 'J1 회전', value: arm.joints.yaw },
    { label: 'J2 어깨', value: arm.joints.shoulder },
    { label: 'J3 팔꿈치', value: arm.joints.elbow },
    { label: '그리퍼', value: arm.joints.grip },
  ];
  return (
    <Sheet
      title="로봇팔 측면"
      meta="MoveIt 2 · /arm_status"
      aside={<StatusBadge tone={arm.tone}>{arm.status}{arm.status === 'FAILED' && ' · NO_OBJECT'}</StatusBadge>}
    >
      <CanvasView renderer={renderer} scene={engine.armScene} subscribe={engine.onFrame} label="로봇팔 측면도: 선반에서 상자를 집어 LIMO 적재함에 내려놓는 동작" />
      <div className="armstep"><b>{arm.step}</b><span className="k">{arm.slot}</span></div>
      <dl className="joints">
        {joints.map((j) => (
          <div key={j.label}><dt className="k">{j.label}</dt><dd>{j.value}</dd></div>
        ))}
      </dl>
    </Sheet>
  );
}
