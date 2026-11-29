import type { ReactNode } from 'react';
import { cx } from '../../../shared/lib/classNames';
import { useRobotCameras } from './RobotCameraContext';
import { RobotCameraSheet } from './RobotCameraSheet';
import { UnitySheet } from './UnitySheet';
import './LiveView.css';

interface LiveViewProps {
  readonly hidden: boolean;
  readonly engineer: boolean;
  /** Unity 화면 오른쪽에 둘 내용 */
  readonly side: ReactNode;
  /** 엔지니어 모드에서 아래에 이어 붙일 내용 */
  readonly details: ReactNode;
  /** Unity 화면 제목 옆의 안내 */
  readonly unityNote?: string;
}

/** 실시간 관제 본문: Unity 화면 · 오른쪽 칸 · 카메라 2개 · 엔지니어 패널 */
export function LiveView({ hidden, engineer, side, details, unityNote }: LiveViewProps) {
  const cameras = useRobotCameras();
  return (
    <main className={cx('live-view', engineer && 'engineer')} hidden={hidden}>
      <div className="live-main">
        <UnitySheet note={unityNote} />
        <div className="side">{side}</div>
      </div>
      <div className="live-cameras">
        {cameras.map((camera) => (
          <RobotCameraSheet key={camera.id} camera={camera} />
        ))}
      </div>
      {engineer && details}
    </main>
  );
}
