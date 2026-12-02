# FR5 꼬치 꿰기 MuJoCo 시뮬레이션

FR5 + DH-Robotics PGEA-100-40 그리퍼, 과일 모형 10개, LIMO 위 키트박스, 꼬챙이 2개.
골판지 틀은 작업 장면에서 뺐고 `../shared_models/mujoco/tray.xml` 에 따로 있다.

## 실행 (Python 3.10)

```bash
cd ros/sim/fr5_mujoco
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python view_random.py        # 장면 보기 (키트박스에 과일 5개)
python fr5_env.py 10         # 전문가 정책 성공률 확인
python view_cycle.py         # 전문가가 1번 → 2번 꼬챙이를 채우고 반복하는 모습
python -m pytest tests       # 순환·보상 수식 시험
```

## 파일

| 파일 | 내용 |
|---|---|
| `build_scene.py` | LIMO·키트박스·꼬챙이·과일 배치 치수. 고친 뒤 실행하면 `objects.xml`, `scene.xml`, `kit_cells.json` 갱신 |
| `make_pieces.py` | 과일 메쉬·텍스처 생성. 실행 후 `build_scene.py` 도 실행 |
| `fr5_gripper.xml` | FR5 + 그리퍼 |
| `fr5_env.py` | 강화학습 환경과 전문가 정책 |
| `env_rules.yaml` / `env_rules.py` | 추가 보상 값, 키트 눕힘 확률 |
| `rewards.py`, `kit_cycle.py` | 추가 보상 수식, 키트·꼬챙이 순환 |
| `export_shared.py` | `../shared_models/` (다른 프로젝트용 모형) 생성 |

## 주의

- **학습 모델은 저장소에 없다.** 이전 모델은 꼬챙이 1개·예전 높이용이라 다시 학습해야 한다.
- **학습 환경은 LIMO 위 키트박스에서 집는다** (`layout="kit"`). 10종 중 무작위 5개가 담긴다. 1번 꼬챙이에 5개를 다 꽂으면 남은 5개로 채워 2번에 꽂고(1번은 그대로), 끝나면 모두 비우고 반복한다 (`kit_cycle.py`). 과일은 절반 확률로 눕혀(구멍이 칸 길이 방향) 담긴다 (`env_rules.yaml` 의 `kit.lie_prob`).
- **작업 배치**는 `layout.yaml` (`real_1201` = 2026-12-01 실물, `legacy`). `env_rules.yaml` 의 `cell` 을 바꾸면 `python3 build_scene.py` 를 다시 실행한다.
- **보상**: 단계별 보상 + 파지·삽입 사건의 상벌 (`env_rules.yaml` 의 `events`, 계산은 `rewards.py`).

## 학습 순서

```bash
python3 collect_demos.py 400     # 전문가 시연 → demos.npz
python3 bc_pretrain.py           # 모방학습 → fr5_bc.zip
python3 train_ppo.py 1000000     # PPO 미세조정 → fr5_skewer_ppo.zip
```
병렬 수 기본값은 `env_rules.yaml` 의 `training`. 메모리가 모자라 PC 가 멈추지 않게
`systemd-run --user --scope -p MemoryMax=6G -p MemorySwapMax=0 python3 …` 로 감싸 실행하는 것을 권한다.
- **추가 보상** (`rewards.py`, 값은 `env_rules.yaml`): 파지가 과일 중심에 가까울수록 가점, 누운 과일은 구멍이 수직에 가까울수록 가점(삽입 보상도 선 만큼만), 막대를 세게 누르면 감점. 보상이 바뀌어 예전 모델과 점수를 비교할 수 없다.
- **무작위화** (`KIT_RAND`): 새 키트마다 LIMO·키트박스 ±5cm·±5도, 칸 안 과일 ±2mm, 꼬챙이 ±1cm. `randomize=False` 로 끈다.
- **꼬챙이:** 간격 17.8cm(2026-11-28 실물 삽입 자세의 TCP 거리). 키트마다 받침 바닥을 축으로 0~3° 무작위 기울기(`SKEWER_TILT`, `skewer_tilt=0` 으로 끔). 관측은 44개(막대 방향 2개 추가)라 이전 모델·데모는 쓸 수 없다.
- **접촉:** 키트박스·LIMO·다른 과일·다른 꼬챙이에 닿은 스텝마다 −15, 한 번이라도 닿고 성공하면 성공 보너스 절반, 10N 을 넘으면 실패. 시연 수집은 닿은 에피소드를 버린다.
- **정책의 입력은 좌표 값이고 카메라 영상이 아니다.** 손목 카메라(`wrist`)는 화면 확인용이며, 렌즈 값은 `ros/vision/handeye.json` 을 따른다.
- **추정값(실측 필요):** 그리퍼 몸체 치수와 손가락 모양, 틀 높이 3cm·두께 5mm, 틀과 키트박스의 로봇 기준 위치, 키트박스 칸 폭·칸막이 높이·바닥판 두께, 손잡이 지름, 꼬챙이 기울기 범위.
