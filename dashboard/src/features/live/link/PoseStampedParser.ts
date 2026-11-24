import type { PoseParser, RosPose } from './PoseParser';

type Fields = Readonly<Record<string, unknown>>;

const isFields = (value: unknown): value is Fields => typeof value === 'object' && value !== null;

/** 값이 전부 유한한 숫자일 때만 배열로 돌려줍니다. */
function numbers(source: Fields, keys: readonly string[]): number[] | null {
  const values = keys.map((key) => source[key]);
  return values.every((value) => typeof value === 'number' && Number.isFinite(value)) ? (values as number[]) : null;
}

/** geometry_msgs/PoseStamped 를 읽습니다. 방향은 쿼터니언에서 z 축 회전(yaw)만 꺼냅니다. */
export class PoseStampedParser implements PoseParser {
  parse(message: unknown): RosPose | null {
    if (!isFields(message) || !isFields(message.pose)) return null;
    const { position, orientation } = message.pose;
    if (!isFields(position) || !isFields(orientation)) return null;
    const place = numbers(position, ['x', 'y']);
    const turn = numbers(orientation, ['x', 'y', 'z', 'w']);
    if (!place || !turn) return null;
    const [x, y] = place, [qx, qy, qz, qw] = turn;
    return { x, y, yaw: Math.atan2(2 * (qw * qz + qx * qy), 1 - 2 * (qy * qy + qz * qz)) };
  }
}
