/* 데이터 수신 상태(명세 3-3). 토픽마다 마지막 수신 뒤 흐른 시간을 끊김 기준과 비교합니다. */

export interface ReceptionTopic {
  readonly name: string;
  /** rosbridge 에 구독을 요청할 때의 메시지 형식 */
  readonly type: string;
  /** 이 시간(초) 넘게 새 값이 없으면 끊김 */
  readonly limitS: number;
  readonly unityInput: boolean;
  /** 명령처럼 일이 있을 때만 오는 토픽. 한 번 받은 뒤에는 오래 안 와도 끊김으로 보지 않습니다. */
  readonly onDemand: boolean;
}

export interface ReceptionTopicNames {
  readonly command: string;
  readonly jointStates: string;
  readonly odometry: string;
  readonly lineError?: string;
}

const topic = (name: string, type: string, limitS: number, unityInput = false, onDemand = false): ReceptionTopic =>
  ({ name, type, limitS, unityInput, onDemand });

/**
 * 지켜보는 8개. 이름과 형식은 로봇 코드(dev)에 맞췄습니다.
 * TODO: /arm_status 는 보내는 코드가 없습니다. 로봇 담당자와 확인해야 합니다.
 */
export function receptionTopics(names: ReceptionTopicNames): ReceptionTopic[] {
  return [
    // 작업자 명령은 버튼을 누를 때만 옵니다 (2026-12-02: 2 초 기준을 두면 누른 뒤 늘 '끊김' 으로 보였다).
    topic(names.command, 'std_msgs/String', 2.0, false, true),
    topic('/perception/detections', 'glr_interfaces/DetectionArray', 1.0),
    topic(names.lineError ?? '/line_error', 'limo_msgs/LineError', 0.5),
    topic('/station', 'limo_msgs/StationMarker', 0.5),
    topic('/arm_status', 'std_msgs/String', 2.0),
    topic(names.jointStates, 'sensor_msgs/JointState', 1.0, true),
    topic('/fr5/gripper_position', 'std_msgs/Float32', 1.0, true),
    topic(names.odometry, 'nav_msgs/Odometry', 1.0, true),
  ];
}

/** waiting: 한 번도 못 받음 · ok: 기준 안 · lost: 받다가 끊김 */
export type ReceptionState = 'waiting' | 'ok' | 'lost';

export interface ReceptionRow extends ReceptionTopic {
  /** 마지막 수신 뒤 흐른 시간(초). 받은 적 없으면 null */
  readonly ageS: number | null;
  readonly state: ReceptionState;
}

export function receptionRow(rule: ReceptionTopic, receivedAt: number | null, now: number): ReceptionRow {
  if (receivedAt === null) return { ...rule, ageS: null, state: 'waiting' };
  const ageS = Math.max(0, (now - receivedAt) / 1000);
  return { ...rule, ageS, state: !rule.onDemand && ageS > rule.limitS ? 'lost' : 'ok' };
}
