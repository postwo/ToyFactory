# 트러블슈팅 기록

FR5 MuJoCo 꼬치 꿰기 작업(`ros/sim/fr5_mujoco/`)에서 겪은 문제와 해결 과정이다. 이슈마다 문서 하나이고, 비슷한 문제 몇 건은 한 문서에 묶었다. 이슈 ID(`TS-<영역>-<번호>`)는 바꾸지 않았다.

## 읽는 법

- 문서는 모두 같은 순서다: 0. 한 줄 요약 → 1. 증상 → 2. 원인 → 3. 고침 → 4. 결과 → 5. 남은 한계 → 6. 재발 방지·확인 방법.
- 표시: **확정**(로그나 측정으로 확인) · **추정**(정황으로 본 것) · **미검증**(아직 확인하지 않음).
- 수치는 모두 MuJoCo 시뮬레이션이다. 실물 로봇과 실제 카메라로는 시험하지 못했다.
- 원인은 작성자가 로그와 실험으로 찾은 것이고, 팀원의 검토는 아직 받지 않았다.
- 파일 이름은 영어 소문자, 내용은 한글이다. 그림은 `images/`에 있고 각 문서 안에 넣었다.

## 목록

| 문서 | 이슈 | 한 줄 | 상태 |
|---|---|---|---|
| [ts-rl-01-pc-power-off_postwo.md](ts-rl-01-pc-power-off_postwo.md) | TS-RL-01 | PPO 학습 중 PC 전원이 꺼짐 | 우회 (원인 미확인) |
| [ts-rl-02-ppo-finetune_postwo.md](ts-rl-02-ppo-finetune_postwo.md) | TS-RL-02, 03 | PPO가 정책을 깎고 크리틱이 학습되지 않음, 로그 성공률이 낮아 보임 | 해결 |
| [ts-rl-04-ppo-collapse-and-dagger_postwo.md](ts-rl-04-ppo-collapse-and-dagger_postwo.md) | TS-RL-04, 05 | PPO 95%→0% 붕괴, DAgger가 BC를 나쁘게 함 | 우회 (원인 미확인) |
| [ts-rl-06-gripper-yaw_postwo.md](ts-rl-06-gripper-yaw_postwo.md) | TS-RL-06 | 그리퍼 회전 추가 후 전문가 17/100 | 해결 |
| [ts-rl-07-noise-and-card-chain_postwo.md](ts-rl-07-noise-and-card-chain_postwo.md) | TS-RL-07 | 인식 오차 노이즈 학습, 카드 5개 연속이면 성공률이 5제곱으로 떨어짐 | 진행 중 (PPO는 사용자) |
| [ts-sim-01-release-height_postwo.md](ts-sim-01-release-height_postwo.md) | TS-SIM-01, 02 | 높은 곳에서 놓은 과일이 뚫고 내려감, 그리퍼 판이 막대 끝에 닿음 | 해결, 우회 |
| [ts-sim-03-rod-length-and-grip_postwo.md](ts-sim-03-rod-length-and-grip_postwo.md) | TS-SIM-03, 04 | 막대가 짧음, 막대 끝에서 파지가 미끄러짐 | 해결 |
| [ts-sim-05-07-minor_postwo.md](ts-sim-05-07-minor_postwo.md) | TS-SIM-05, 06, 07 | 렌더링 크기 오류, 불안정 경고, 과일 배치 겹침 | SIM-06만 열림 |
| [ts-sim-08-sim-vs-real_postwo.md](ts-sim-08-sim-vs-real_postwo.md) | TS-SIM-08 | 시뮬레이션이 실물과 다름 | **열림 (MAJOR)** |
| [ts-sim-09-real-size-and-single-skewer_postwo.md](ts-sim-09-real-size-and-single-skewer_postwo.md) | TS-SIM-09 | 실물 크기·반쪽 카드·꼬치 1개 반영, 납작한 과일이 빠짐 | 해결 (두께는 추정) |
| [ts-sim-10-lying-pieces_postwo.md](ts-sim-10-lying-pieces_postwo.md) | TS-SIM-10 | 쓰러져 놓인 과일을 꽂지 못함 (15% → 88%), 접촉이 물렁해 과일이 빠짐 | 해결 (시뮬레이션) |
| [ts-perception-01-card-reader_postwo.md](ts-perception-01-card-reader_postwo.md) | TS-PERCEPTION-01 | 카드 인식이 빗나가고 거절이 많음 | 해결 (합성 영상) |
| [ts-perception-02-front-camera-offset_postwo.md](ts-perception-02-front-camera-offset_postwo.md) | TS-PERCEPTION-02 | 비스듬한 카메라에서 위치가 치우침 | 해결 (시뮬레이션) |
| [ts-perception-03-overhead-pose_postwo.md](ts-perception-03-overhead-pose_postwo.md) | TS-PERCEPTION-03 | 위에서 본 영상으로 방향을 못 구함 | 해결 (시뮬레이션) |
| [ts-perception-04-recognized-values_postwo.md](ts-perception-04-recognized-values_postwo.md) | TS-PERCEPTION-04 | 인식값으로 꿰면 성공률이 낮음 (17/20, 12/20) | **열림 (MAJOR)** |
| [ts-perception-07-lying-pose_postwo.md](ts-perception-07-lying-pose_postwo.md) | TS-PERCEPTION-07 | 쓰러진 과일의 구멍 방향을 위에서 알 수 없음 (별과일·레몬·키위), 다각도 확인 | **부분 해결** (별과일 열림) |
| [ts-perception-05-06-camera-and-cards_postwo.md](ts-perception-05-06-camera-and-cards_postwo.md) | TS-PERCEPTION-05, 06 | 카메라 없음, 카드 그림이 실제와 다름 | **05 열림 (MAJOR)**, 06 열림 |
| [ts-infra-01-05-misc_postwo.md](ts-infra-01-05-misc_postwo.md) | TS-INFRA-01~05 | 서비스 재시작, 백그라운드 오해, scipy, TensorBoard, 이미지 숫자 | INFRA-01만 열림 |

미해결 MAJOR는 TS-SIM-08, TS-PERCEPTION-04, TS-PERCEPTION-05다. TS-PERCEPTION-07(별과일·레몬의 쓰러진 방향)과 TS-RL-07(카드 연속 성공률)도 열려 있다.

## 되풀이된 교훈

1. **요구사항 오해가 여러 번 정정됐다.** 카드 한 장을 "모형 하나"로 이해했다가 "꼬챙이 하나에 과일 5개의 순서"로, 위치를 거의 고정으로 학습했다가 무작위로, 과일 방향을 고정으로 두었다가 전체 각도 무작위와 그리퍼 회전으로, 카드 한 장 꼬치 한 줄에서 실물처럼 두 줄로, 다시 반쪽 카드 한 줄과 꼬치 1개로 바꿨다. 실제 사용 장면(흩어진 과일, 방향 제각각, 카드를 어떻게 보여 주는지)을 먼저 확인하고 시작한다.
2. **시뮬레이션이 실물과 다르다 (TS-SIM-08).** 시뮬레이션 수치는 실물 성능이 아니고, 정답 위치로 잰 수치와 인식값으로 잰 수치는 다르다 (TS-PERCEPTION-04).
3. **실행 설정을 기록한다 (TS-RL-04).** 하이퍼파라미터와 보상 버전을 실행과 함께 저장한다.
4. **"완료" 알림을 그대로 믿지 않는다 (TS-INFRA-02).** 프로세스와 로그를 확인한다.
5. **환경을 바꾸면 전문가 성공률부터 잰다 (TS-RL-06, TS-SIM-09).** 전문가가 못 하면 학습하지 않는다.

작성자: postwo
