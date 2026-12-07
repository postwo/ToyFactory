import type { ReactNode } from 'react';
import { useRobotCameras } from './RobotCameraContext';
import { RobotCameraSheet } from './RobotCameraSheet';
import { UnitySheet } from './UnitySheet';
import './LiveView.css';

interface LiveViewProps {
  readonly hidden: boolean;
  /** 격자 위: 단계 진행 · 조치 알림 */
  readonly top?: ReactNode;
  /** 1행 오른쪽: 주문 카드 · 키트박스 */
  readonly side: ReactNode;
  /** 2행 오른쪽(카메라 옆). 없으면 카메라가 전체 너비를 씁니다. */
  readonly beside?: ReactNode;
  /** 3행부터: 진단 칸들. 격자의 칸으로 바로 들어갑니다. */
  readonly details: ReactNode;
  /** Unity 화면 제목 옆의 안내 */
  readonly unityNote?: string;
}

/**
 * 실시간 관제 탭. 2열 1:1 격자이며 같은 행의 좌우 칸은 높이를 맞춥니다.
 * 1행 Unity | 주문 카드·키트박스 · 2행 카메라 3개(FR5 · 웹캠 · LIMO)(옆 칸이 있으면 왼쪽 절반) · 그 아래 진단 칸
 */
export function LiveView({ hidden, top, side, beside, details, unityNote }: LiveViewProps) {
  const cameras = useRobotCameras();
  return (
    <main className="rt" role="tabpanel" hidden={hidden}>
      {top}
      <div className="rt-grid">
        <UnitySheet note={unityNote} />
        {side}
        <div className={beside ? 'cams' : 'cams span2'}>
          {cameras.map((camera) => <RobotCameraSheet key={camera.id} camera={camera} />)}
        </div>
        {beside}
        {details}
      </div>
    </main>
  );
}
