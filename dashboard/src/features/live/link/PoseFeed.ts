import type { ReadableStore } from '../../../shared/lib/Store';
import type { UnityLinkState } from './linkState';
import type { RobotPoseSource } from './RobotPlacement';

/** 화면이 LIMO 위치를 보여 주는 데 필요한 것: 위치, 연결 상태, 출처 이름 */
export interface PoseFeed extends RobotPoseSource {
  readonly topic: string;
  readonly state: ReadableStore<UnityLinkState>;
}
