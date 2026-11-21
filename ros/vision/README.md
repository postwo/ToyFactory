# vision — D435 깊이 측정 도구 (Python)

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
