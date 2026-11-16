import { CAUSE_CODES, type FailedRun } from './types';

/** 시연용 불합격 실행 3건 (runs/ 폴더의 summary.json 과 저장된 응답) */
export const FAILED_RUNS: readonly FailedRun[] = [
  {
    dir: '2026-10-26_101400_s6', scenario: 'S6', repeat: '2회차', failure: 'LINE_LOST 기록 3.6 s (기준 3.0 ± 0.3 s)', streak: 1,
    summary: {
      scenario: 6,
      failures: ['LINE_LOST 기록 시각 3.6s (기준 3.0±0.3s)'],
      events: [
        { id: 11, t: 18.2, from: 'UNLOAD_WAIT', to: 'FOLLOWING', cause: 'UNLOADED' },
        { id: 12, t: 20.1, from: 'FOLLOWING', to: 'FOLLOWING', cause: 'LINE_SEARCH' },
        { id: 13, t: 23.7, from: 'FOLLOWING', to: 'LINE_LOST', cause: 'LINE_LOST' },
      ],
      metrics: { line_fail_ratio: { p50: 0.04, p95: 0.62 }, yolo_latency_ms: { p50: 41, p95: 120 } },
      anomalies: [{ metric: 'line_fail_ratio', from_t: 20.0, to_t: 24.5, max: 0.62 }],
      vs_last_pass: { changed_config: { line_hue_low: [35, 55] } },
      root_cause_options: CAUSE_CODES,
    },
    demo: {
      ms: 3800,
      out: {
        phenomenon: '2→1 구간에서 라인을 놓친 뒤 탐색 회전이 기준보다 0.6초 길어졌습니다.',
        root_causes: [
          { rank: 1, code: 'UNKNOWN', confidence: 0.48, description: '20.0–24.5 s 구간 라인 검출 실패율이 0.62로 올랐지만, 조명 변화 기록이 없어 원인을 하나로 정하기 어렵습니다.', evidence: [12, 13] },
          { rank: 2, code: 'LOW_LIGHT', confidence: 0.31, description: '실패율 상승은 조도 저하와 비슷한 모양입니다.', evidence: [12] },
        ],
        how_to_verify: 'frames/의 실패 직전 사진에서 라인 색이 잡히는지 확인합니다.',
        actions: ['config.yaml의 라인 색 범위를 직전 합격 실행과 비교', '같은 조건으로 S6를 1회 더 실행'],
      },
      claude: {
        ms: 5200, session: '7f3a9c2e-41b8', code: 'LINE_THRESHOLD',
        md: '## 원인\n라인 색 기준값이 바뀌어 탐색 회전 중 라인을 늦게 다시 잡았습니다. 1순위 `LINE_THRESHOLD`, 확신도 0.82.\n## 근거\n- `vs_last_pass.changed_config.line_hue_low`가 35 → 55로 바뀜 (`config.yaml`)\n- 이벤트 #12 이후 `line_fail_ratio`가 0.62까지 상승, 조명 값은 그대로\n- `frames/` 3장 모두 라인이 화면에 있으나 마스크에서 빠짐\n## 해결 방법\n- `line_hue_low`를 직전 합격 값 35로 되돌리고 S6를 3회 다시 실행\n- 바꿀 이유가 있었다면 sim.yaml과 real.yaml을 나눠 두기',
      },
    },
  },
  {
    dir: '2026-10-26_093212_f2', scenario: 'F2', repeat: '3회차', failure: '라인 이탈 2회 (기준 0회)', streak: 1,
    summary: {
      scenario: 1, fault: 'F2 조명 30%',
      failures: ['라인 이탈 2회'],
      events: [
        { id: 7, t: 12.4, from: 'FOLLOWING', to: 'FOLLOWING', cause: 'LINE_SEARCH' },
        { id: 9, t: 31.0, from: 'FOLLOWING', to: 'FOLLOWING', cause: 'LINE_SEARCH' },
      ],
      metrics: { line_fail_ratio: { p50: 0.21, p95: 0.48 } },
      vs_last_pass: { changed_config: {}, light_pct: [100, 30] },
      root_cause_options: CAUSE_CODES,
    },
    demo: {
      ms: 3100,
      chat: '조명 30% 구간에서 라인 검출 실패율 p50이 0.21로, 직전 합격 실행(0.04)의 5배입니다. 설정 파일은 바뀌지 않았으므로 LOW_LIGHT 판단을 유지합니다.',
      out: {
        phenomenon: '주행 내내 라인 검출 실패율이 평소보다 5배 높았고 두 번 라인을 벗어났습니다.',
        root_causes: [
          { rank: 1, code: 'LOW_LIGHT', confidence: 0.82, description: '설정 변화 없이 조명이 100%에서 30%로 낮아졌고, 실패율이 구간 전체에서 고르게 올랐습니다.', evidence: [7, 9] },
        ],
        how_to_verify: '조명을 100%로 되돌려 같은 시나리오를 실행하고 실패율을 비교합니다.',
        actions: ['real.yaml에 저조도 노출 보정값을 따로 두기'],
      },
    },
  },
  {
    dir: '2026-10-26_090105_s11', scenario: 'S11', repeat: '1회차', failure: '2사이클째 적재 실패 · 상자가 적재함 밖', streak: 0, fresh: true,
    summary: {
      scenario: 11,
      failures: ['2사이클 적재 실패'],
      events: [
        { id: 21, t: 88.0, from: 'FOLLOWING', to: 'LOADING', cause: 'ARRIVED_WAREHOUSE' },
        { id: 22, t: 99.6, from: 'LOADING', to: 'IDLE', cause: 'LOAD_FAILED' },
      ],
      metrics: { place_error_m: { p50: 0.012, max: 0.081 } },
      vs_last_pass: { changed_config: {} },
      root_cause_options: CAUSE_CODES,
    },
    demo: {
      ms: 3400,
      chat: '이벤트 #21 직전 /station 값을 보면 첫 도착은 x = 0.012 m, 두 번째 도착은 x = 0.071 m입니다. 두 번째에 7 cm 더 지나쳐 멈췄고, 놓은 위치 오차 8.1 cm와 방향이 같습니다. 1번 마커가 밀렸는지 먼저 확인하세요.',
      out: {
        phenomenon: '두 번째 적재에서 상자가 적재함 가장자리에 놓였습니다.',
        root_causes: [
          { rank: 1, code: 'STOP_POSE_OFFSET', confidence: 0.71, description: '두 번째 도착에서 놓은 위치 오차가 8.1 cm로 첫 번째(1.2 cm)보다 크게 늘었습니다. LIMO 정지 위치가 어긋났을 가능성이 큽니다.', evidence: [21, 22] },
        ],
        how_to_verify: '/station의 x, y를 두 도착 사이에서 비교합니다.',
        actions: ['1번 마커 위치 확인', '정지 위치 오차 기준 0.15 m 안인지 확인'],
      },
    },
  },
];
