/** 회차 결과 표기: p 합격 · f 불합격 · r 진행 중 */
export type RunMark = 'p' | 'f' | 'r';

export interface Scenario {
  readonly id: string;
  readonly title: string;
  readonly mode: string;
  readonly category: string;
  readonly repeats: number;
  readonly limit: string;
  readonly runs: readonly RunMark[];
  /** 고장 주입 평가: 정해진 횟수 이상 맞히면 합격 */
  readonly fault?: boolean;
}

export interface ScenarioGroup {
  readonly title: string;
  readonly scenarios: readonly Scenario[];
}

const marks = (text: string): RunMark[] => text.split('') as RunMark[];

const sc = (id: string, title: string, mode: string, category: string, repeats: number, limit: string, runs: string): Scenario =>
  ({ id, title, mode, category, repeats, limit, runs: marks(runs), fault: id.startsWith('F') });

export const SCENARIO_GROUPS: readonly ScenarioGroup[] = [
  {
    title: '자동 회귀 · Unity',
    scenarios: [
      sc('S1', '반복 운반 한 사이클', '자동', '운반', 5, '180 s', 'ppppp'),
      sc('S2', '주행 중 주먹 정지와 이어서 주행', '자동', '안전', 3, '120 s', 'ppp'),
      sc('S3', '사람 감지 정지·음성·재출발', '자동', '안전', 3, '120 s', 'pr'),
      sc('S4', '물건 감지 정지·음성·재출발', '자동', '안전', 3, '120 s', 'ppp'),
      sc('S5', '정지 표지판 일시 정지', '자동', '주행', 3, '180 s', 'ppp'),
      sc('S6', '라인 분실', '자동', '예외', 3, '120 s', 'pfp'),
      sc('S7', 'YOLO 노드 종료', '자동', '예외', 3, '90 s', 'ppp'),
      sc('S8', '모드 전환과 수동 조종', '수동', '조종', 3, '40 s', 'ppp'),
      sc('S9', '수동 주행 중 손 내림', '수동', '안전', 3, '30 s', 'ppp'),
      sc('S10', '수동 전진 중 사람 감지', '수동', '안전', 3, '40 s', 'ppp'),
      sc('S11', '실제 로봇팔로 2사이클 반복', '자동', '적재', 3, '360 s', 'ppp'),
      sc('S12', '적재 중 주먹 정지', '자동', '안전', 3, '90 s', 'ppp'),
      sc('S13', '빈 선반으로 반복 운반', '자동', '예외', 3, '60 s', 'ppp'),
      sc('S14', '하역 구역 밖에서 손 펴기', '자동', '하역', 3, '60 s', ''),
      sc('S15', '로봇팔 손 뻗기 RL·MoveIt 비교', '자동', '강화학습', 20, '회차 60 s', ''),
    ],
  },
  {
    title: '웹캠·스피커 · 사람 확인',
    scenarios: [
      sc('M1', '손동작 분류 정확도', '웹캠', '인식', 1, '—', 'p'),
      sc('M2', '하역 동작 인식', '웹캠', '하역', 1, '—', ''),
      sc('M3', '실제 웹캠으로 운반과 수동 조종', '웹캠', '반응', 1, '—', ''),
      sc('M4', '음성 안내 청취', '스피커', '음성', 1, '—', 'p'),
    ],
  },
  {
    title: '고장 주입 · 원인 코드 정답 여부',
    scenarios: [
      sc('F1', '라인 색 기준값 오류 → LINE_THRESHOLD', 'S1', '고장', 5, '—', 'ppfpp'),
      sc('F2', '조명 어둡게 → LOW_LIGHT', 'S1', '고장', 5, '—', 'pfp'),
      sc('F3', '인식 PC 과부하 → CPU_OVERLOAD', 'S3', '고장', 5, '—', ''),
      sc('F4', '속도 과다 → SPEED_TOO_HIGH', 'S1', '고장', 5, '—', ''),
      sc('F5', '정지 위치 어긋남 → STOP_POSE_OFFSET', 'S11', '고장', 5, '—', ''),
      sc('F6', '선반 비움 → NO_OBJECT', 'S11', '고장', 5, '—', ''),
    ],
  },
];
