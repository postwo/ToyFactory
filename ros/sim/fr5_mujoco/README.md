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
```

## 파일

| 파일 | 내용 |
|---|---|
| `build_scene.py` | LIMO·키트박스·꼬챙이·과일 배치 치수. 고친 뒤 실행하면 `objects.xml`, `scene.xml`, `kit_cells.json` 갱신 |
| `make_pieces.py` | 과일 메쉬·텍스처 생성. 실행 후 `build_scene.py` 도 실행 |
| `fr5_gripper.xml` | FR5 + 그리퍼 |
| `fr5_env.py` | 강화학습 환경과 전문가 정책 |
| `export_shared.py` | `../shared_models/` (다른 프로젝트용 모형) 생성 |

## 주의

- **학습 모델은 저장소에 없다.** 이전 모델은 꼬챙이 1개·예전 높이용이라 다시 학습해야 한다.
- **학습 환경은 LIMO 위 키트박스에서 집는다** (`layout="kit"`). 5개를 다 쓰면 새 5개를 채우고 다음 꼬챙이로 넘어간다. 과일은 세워져(구멍이 위) 담긴다.
- **무작위화** (`KIT_RAND`): 새 키트마다 LIMO·키트박스 ±5cm·±5도, 칸 안 과일 ±2mm, 꼬챙이 ±1cm. `randomize=False` 로 끈다.
- **꼬챙이:** 간격 17.8cm(2026-11-28 실물 삽입 자세의 TCP 거리). 키트마다 받침 바닥을 축으로 0~3° 무작위 기울기(`SKEWER_TILT`, `skewer_tilt=0` 으로 끔). 관측은 44개(막대 방향 2개 추가)라 이전 모델·데모는 쓸 수 없다.
- **접촉:** 키트박스·LIMO·다른 과일·다른 꼬챙이에 닿은 스텝마다 −15, 한 번이라도 닿고 성공하면 성공 보너스 절반, 10N 을 넘으면 실패. 시연 수집은 닿은 에피소드를 버린다.
- **정책의 입력은 좌표 값이고 카메라 영상이 아니다.** 손목 카메라(`wrist`)는 화면 확인용이며, 렌즈 값은 `ros/vision/handeye.json` 을 따른다.
- **추정값(실측 필요):** 그리퍼 몸체 치수와 손가락 모양, 틀 높이 3cm·두께 5mm, 틀과 키트박스의 로봇 기준 위치, 키트박스 칸 폭·칸막이 높이·바닥판 두께, 손잡이 지름, 꼬챙이 기울기 범위.
