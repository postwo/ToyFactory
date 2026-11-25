# vision — D435 깊이 측정과 과일 위치 변환 도구 (Python)

D435 손목 카메라의 거리별 깊이 품질을 재는 도구다 (계획 v3 1-2 단계). 로봇과 통신하지 않는다.

## 구조

| 파일 | 역할 |
| --- | --- |
| `settings.py` | 토픽, 출력 경로, ROI·프레임 수를 환경 변수에서 읽는 `VisionSettings` |
| `camera_stream.py` | 컬러·깊이 영상을 받는 ROS 2 노드 `CameraStream` |
| `depth_analysis.py` | 거리와 시간·공간 노이즈 계산 (NumPy만 사용, ROS 무관) |
| `noise_log.py` | 측정 결과를 CSV에 이어 붙이는 `NoiseLog` |
| `live_view.py` | 실시간 화면 + 키 조작 (`LiveView`) |
| `depth_noise.py` | 화면 없이 한 번 재는 명령줄 도구 |

## 설정

`.env.example` 을 참고한다. 지정하지 않으면 `settings.py` 의 기본값을 쓴다.

```bash
cp .env.example .env
set -a; source .env; set +a
```

## 실행

카메라 노드(`realsense2_camera`)가 켜져 있어야 한다. `~/.local` 의 NumPy 2.x 가 cv_bridge 와 부딪히므로 `PYTHONNOUSERSITE=1` 로 실행한다.

```bash
PYTHONNOUSERSITE=1 python3 live_view.py          # m 측정, s 화면 저장, q 종료, 클릭으로 ROI 이동
PYTHONNOUSERSITE=1 python3 depth_noise.py --label 45cm --csv results/depth_noise.csv
```

결과는 `results/` 에 저장된다 (git 제외).

## 과일 위치를 로봇 좌표로 바꾸기

카메라가 본 과일 위치(주황, 연두, 하양, 파랑, 빨강)를 로봇 좌표(작업 좌표계 0, mm)로 바꾼다. 스캔 자세 `scan_top`(위쪽 4개)과 `scan_bottom`(파랑)에서 찍는다. 정확도는 스캔 높이에서 5~8 mm 이다. 꼬치 꿰기에는 접근 단계에서 한 번 더 보고 다듬어야 한다.

```bash
PYTHONNOUSERSITE=1 python3 capture_scan.py scan_top        # 팔이 scan_top 에 있을 때 컬러·깊이 저장
PYTHONNOUSERSITE=1 python3 locate_fruits.py scan_top       # 과일별 x, y, z 출력 (results/scan_top_positions.json)
PYTHONNOUSERSITE=1 python3 detect_fruits.py scan_top       # 화면 속 위치와 구멍이 위를 향하는지 찾아 results/scan_top_fruits.png 로 표시
```

구멍이 위를 향한 과일은 구멍 중심도 로봇 좌표로 바꿀 수 있다. 과일 중심에서 집었을 때 구멍이 그리퍼 끝에서 얼마나 떨어져 있는지(`dx`, `dy`)가 나온다. 구멍을 꼬치 축에 맞추려면 TCP 를 이만큼 옮기면 된다(그리퍼 방향이 고정이라 작업 좌표계 x, y 어긋남이 곧 TCP 기준이다). 구멍 안은 깊이가 안 나와서 구멍 둘레 고리의 깊이로 윗면 높이를 잡는다. 빨강은 구멍을 못 찾아 제외한다.

```bash
PYTHONNOUSERSITE=1 python3 locate_holes.py scan_top [사진이름]   # results/<사진이름>_holes.json
```

저장된 사진(`p_top`, `s_top`)으로 확인한 결과, 주황·하양의 구멍 높이가 바닥 + 과일 높이와 맞고(주황 z -38, 하양 z -30), 어긋남은 1~4 mm 였다. 이 값은 같은 사진 안에서 구멍과 과일 중심의 **상대** 차이라서, 카메라 위치 오차(절대 5~8 mm)가 상쇄된다. 다만 실제 구멍 위치(윗면 중심에서 얼마나 떨어졌는지)를 자로 잰 값과 비교한 적은 없다. 실물 치수 측정(계획 1-6) 뒤에 확인해야 한다.

보정값은 `handeye.json` 이다 (카메라가 손목에 붙은 방식: 회전 `R_tc`, 위치 `t_c`, 해상도별 카메라 내부값). **카메라를 손목에서 건드렸거나 나사를 풀었다면 다시 구한다.** 틀어졌는지는 `scan_top` 에서 찍은 흰 책상면의 기울기로 확인한다 (정상 약 1°, 틀어지면 10° 이상으로 보인다).

보정을 다시 구하는 순서:

1. 팔을 `scan_top` 에 두고 `calib_motion.py scan_top --confirm-motion` 을 돌린다. 팔이 x, y 로 ±40 mm, z 로 ±30 mm 를 13자리 움직이며 과일 위치를 기록한다 (`nudge_tool` 을 호출한다). 틀과 과일은 움직이지 않게 고정한다.
2. `capture_scan.py base_top` 으로 같은 배치의 사진을 찍는다.
3. 두 과일(하양, 연두 등 밀리지 않는 것)에 손가락 끝을 대 보고 TCP 를 읽는다 (`pose_tool show`). 공이나 가벼운 과일은 밀리니 쓰지 않는다.
4. `fit_handeye.py scan_top --touch white <x> <y> --touch lime <x> <y> --save --ref base_top` 으로 `handeye.json` 을 만든다.
5. 카메라 해상도를 바꿨다면 `update_intrinsics.py` 로 그 해상도의 내부값을 추가한다 (회전과 위치는 해상도와 무관).

기타 도구: `scan_align.py` 는 예전 사진의 윤곽선을 지금 화면에 겹쳐 스캔 자세를 맞추게 해 주고, `corner_teach.py` 는 화면에서 손가락 끝 위치를 보며 `ref_N` 자세를 저장한다.
**노출 고정**: 자동 노출이면 카메라를 다시 켠 뒤나 장면이 바뀔 때마다 같은 과일이 다른 색으로 찍혀 `detect_fruits.py` 가 못 찾는다(2026-11-23 파랑·빨강을 놓침). 카메라를 켠 뒤 `./camera_exposure.sh fix` 로 노출 60, 이득 64, 화이트밸런스 5400 으로 고정한다(`auto` 로 되돌림, `show` 로 확인). 노출을 바꿔 가며 잰 결과 노출 60 이 자동일 때와 밝기가 같고(평균 114) 포화가 없었다. **이 값은 흰 바닥 장면에서 고른 첫 값이다.** 박스 안 과일이 보이는 장면에서 색 범위(`detect_fruits.py`)와 함께 다시 확인한다. `ros2 param get` 은 자동 모드로 막 바꾼 직후 응답이 늦거나 값이 안 읽히니, 스크립트는 못 읽으면 위 기본값을 쓴다.

카메라는 컬러 1920x1080@30, 깊이 848x480@30(정렬)으로 켠다. USB 3.x 포트가 필수다.

```bash
ros2 launch realsense2_camera rs_launch.py rgb_camera.color_profile:=1920,1080,30 depth_module.depth_profile:=848,480,30 align_depth.enable:=true
```

### 스캔 자세와 구멍 방향

- 스캔 자세는 셋이다. `scan_top`(주황, 하양, 빨강), `scan_bottom`(빨강, 파랑), `scan_far`(틀 먼 쪽 구석의 연두). 손가락이 시야를 가리는 자리는 자세마다 고정이라, 과일이 어느 자세에서 보이는지는 놓인 곳에 따라 달라진다.
- `detect_fruits.py` 는 과일 덩어리 안에서 과일 색이 아닌 채로 둘러싸인 빈 곳을 구멍으로 보고, 구멍이 위를 향하는지 판정한다. 하양이 눕혀져 구멍이 옆을 향하면 위에서 구멍이 안 보인다. 저장된 사진 9장으로 확인했을 때 하양(세움/눕힘), 주황, 파랑은 맞았고, 연두는 옆을 향한 것으로 나왔다. **빨강은 구멍이 어두운 고무 마개 안에 있어 아직 판정하지 않는다.**
- 낮은 높이(손가락 끝이 바닥 위 약 80 mm 이하)에서는 과일이 두 손가락 사이에 보이지만 깊이가 안 나온다(카메라 최소 거리 약 17 cm). 화면 위치와 높이 가정만으로 구한 위치는 가정 높이 1 mm 마다 약 1.4 mm 변해서 스캔 높이 결과보다 나빴다(연두 12.9 mm 대 4.6 mm). 접근 단계 보정에는 쓰지 않는다.

## 카드 인식 (키팅 순서)

`cards/` 는 카드가 40면(20장 × 앞뒤) 중 어느 면인지 알아내고 꼬치 두 줄의 재료 순서를 돌려준다.

| 파일 | 역할 |
| --- | --- |
| `cards/card_orders.json` | 면마다 `first`(번호 옆 꼬치, 사이클 1)와 `second`(다른 꼬치, 사이클 2). 각 줄은 막대기 → 꼬치 끝 순서다 (인덱스 0 = 막대기 쪽, 0 부터 꽂는다. `CardOrder.fruits` 와 같은 규칙). 키트박스 칸에는 순서 없이 넣는다 |
| `cards/refs/card_NN_x.jpg` | 기준 그림 40장 (핸드폰 사진에서 카드만 잘라 정면으로 편 것) |
| `cards/make_refs.py` | `cards/raw/`(핸드폰 원본, git 제외)에서 `refs/` 를 만든다. 확인용 모음은 `refs_preview.jpg` |
| `cards/card_id.py` | SIFT 매칭 + 호모그래피 inlier 수로 면을 고른다. 1등이 적거나 2등과 차이가 작으면 "모름"으로 거절 |

```bash
cd cards
PYTHONNOUSERSITE=1 python3 card_id.py 사진.jpg            # 인식 결과와 두 줄 순서
PYTHONNOUSERSITE=1 python3 card_id.py --selftest          # 가짜 영상으로 인식률 점검 (약 1분)
PYTHONNOUSERSITE=1 python3 make_refs.py                   # 카드를 다시 찍었을 때 기준 그림 다시 만들기
```

- 2026-11-24 시험: 따로 찍은 실물 사진(거꾸로 놓인 10번 카드)은 맞게 인식했다. 가짜 영상 120장 중 105장을 맞혔고, 틀린 것은 0장이며 나머지는 "모름"이었다 (주로 카드가 작거나 흐릴 때).
- 영상 속 카드 세로가 약 300px 이상이어야 한다. D435 컬러 1920x1080 이면 카드와 카메라 거리 약 40cm 이하.
- **D435 로 찍은 카드로는 아직 시험하지 않았다.** `card` 자세에서 찍은 영상으로 확인해야 한다.
