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
PYTHONNOUSERSITE=1 python3 detect_fruits.py scan_top       # 화면 속 위치만 찾아 results/scan_top_fruits.png 로 표시
```

보정값은 `handeye.json` 이다 (카메라가 손목에 붙은 방식: 회전 `R_tc`, 위치 `t_c`, 해상도별 카메라 내부값). **카메라를 손목에서 건드렸거나 나사를 풀었다면 다시 구한다.** 틀어졌는지는 `scan_top` 에서 찍은 흰 책상면의 기울기로 확인한다 (정상 약 1°, 틀어지면 10° 이상으로 보인다).

보정을 다시 구하는 순서:

1. 팔을 `scan_top` 에 두고 `calib_motion.py scan_top --confirm-motion` 을 돌린다. 팔이 x, y 로 ±40 mm, z 로 ±30 mm 를 13자리 움직이며 과일 위치를 기록한다 (`nudge_tool` 을 호출한다). 틀과 과일은 움직이지 않게 고정한다.
2. `capture_scan.py base_top` 으로 같은 배치의 사진을 찍는다.
3. 두 과일(하양, 연두 등 밀리지 않는 것)에 손가락 끝을 대 보고 TCP 를 읽는다 (`pose_tool show`). 공이나 가벼운 과일은 밀리니 쓰지 않는다.
4. `fit_handeye.py scan_top --touch white <x> <y> --touch lime <x> <y> --save --ref base_top` 으로 `handeye.json` 을 만든다.
5. 카메라 해상도를 바꿨다면 `update_intrinsics.py` 로 그 해상도의 내부값을 추가한다 (회전과 위치는 해상도와 무관).

기타 도구: `scan_align.py` 는 예전 사진의 윤곽선을 지금 화면에 겹쳐 스캔 자세를 맞추게 해 주고, `corner_teach.py` 는 화면에서 손가락 끝 위치를 보며 `ref_N` 자세를 저장한다.
카메라는 컬러 1920x1080@30, 깊이 848x480@30(정렬)으로 켠다. USB 3.x 포트가 필수다.

```bash
ros2 launch realsense2_camera rs_launch.py rgb_camera.color_profile:=1920,1080,30 depth_module.depth_profile:=848,480,30 align_depth.enable:=true
```
