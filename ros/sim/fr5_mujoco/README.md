# FR5 꼬치 꿰기 MuJoCo 시뮬레이션

FR5 + DH-Robotics PGEA-100-40 그리퍼, 과일 모형 10개, 골판지 틀, 키트박스, 꼬챙이 2개.

## 실행 (Python 3.10)

```bash
cd ros/sim/fr5_mujoco
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python view_random.py        # 장면 보기 (과일 5개는 키트박스, 5개는 틀 안에 무작위)
python fr5_env.py 10         # 전문가 정책 성공률 확인
```

## 파일

| 파일 | 내용 |
|---|---|
| `build_scene.py` | 틀·키트박스·꼬챙이·과일 배치 치수. 고친 뒤 실행하면 `objects.xml`, `scene.xml`, `kit_cells.json` 갱신 |
| `make_pieces.py` | 과일 메쉬·텍스처 생성. 실행 후 `build_scene.py` 도 실행 |
| `fr5_gripper.xml` | FR5 + 그리퍼 |
| `fr5_env.py` | 강화학습 환경과 전문가 정책 |
| `export_shared.py` | `../shared_models/` (다른 프로젝트용 모형) 생성 |

## 주의

- **학습 모델은 저장소에 없다.** 이전 모델은 꼬챙이 1개·예전 높이용이라 다시 학습해야 한다.
- **키트박스에서 집는 동작은 아직 없다.** 학습 환경은 골판지 틀에서 집는다.
- **추정값(실측 필요):** 그리퍼 몸체 치수와 손가락 모양, 틀 높이 3cm·두께 5mm, 틀과 키트박스의 로봇 기준 위치, 키트박스 칸 폭·칸막이 높이·바닥판 두께, 꼬챙이 간격 14cm·손잡이 지름.
