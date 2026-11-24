/** ROS 좌표계(x 앞, y 왼쪽, 위쪽이 z)에서의 평면 위치와 방향(rad) */
export interface RosPose {
  readonly x: number;
  readonly y: number;
  readonly yaw: number;
}

/** 토픽 메시지(JSON)를 RosPose 로 바꿉니다. 형식이 맞지 않으면 null. 메시지 타입이 바뀌면 이 구현만 바꿉니다. */
export interface PoseParser {
  parse(message: unknown): RosPose | null;
}
