# 멀티 로봇 중앙 서버

카드 주문 → 키팅 → 패킹 → LIMO 배달 → 꼬치 꽂기 전체 흐름을 PC 2대가 나눠 처리한다.
**현재 진행: 2단계 (메인 서버 ros_bridge: domain 두 개 동시 통신)**

## 구조

| 위치 | 이름 | 실행 PC | 비고 |
|---|---|---|---|
| `ros/src/glr_interfaces` | 공용 msg/action | PC1 | Health, Detection, CardOrder, LidState, BoxPose, ExecuteSkill |
| `ros/src/glr_main_server` | S1 메인 서버 | PC1 | Python(FastAPI+rclpy). 로봇 명령 서버는 한 곳만 켠다 |
| `ros/src/glr_camera_server` | S2 카메라 서버 | PC1 | Python. 영상 처리는 여기서만 |
| `ros/src/glr_control` | 제어 | PC1 | **C++** (로봇 통신은 C++ 규칙). `/emergency_stop` 직접 구독 |
| `ros/src/glr_bringup` | launch·설정 | PC1 | `config/system.yaml`, `config/cyclonedds.xml` |
| `server/ai_server` | S3 AI 서버 | PC2 | 순수 Python, ROS 없음 |
| `server/logs` | 실험·분석 로그 | PC1 | JSON Lines |

## PC1 (ROS2 Humble)

```bash
cd <ws> && colcon build --packages-up-to glr_bringup
source install/setup.bash
# 개발·테스트는 mock (도메인 10/11, 실제 로봇 도메인 0/1 에 연결하지 않음)
ros2 launch glr_bringup pc1_all.launch.py mock:=true
ros2 launch glr_bringup pc1_all.launch.py mock:=true only:=camera   # 서버 단독
ros2 launch glr_bringup pc1_all.launch.py                           # 실제 로봇 (PC1 에서 한 사람만)
# 2단계 시험: 두 도메인 동시 통신·분리 확인 (mock 도메인 10/11)
ros2 run glr_main_server bridge_selftest
# 메인 서버를 두 번 띄우면 서로 감지하고 명령 기능을 잠근다
# 확인
ROS_DOMAIN_ID=11 ros2 topic echo --once /health/control
```

## PC2 (AI 서버)

```bash
cd server/ai_server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GLR_AI_TOKEN=<토큰>       # API 키·토큰은 환경변수로만
uvicorn app.main:app --host 0.0.0.0 --port 8001
curl http://localhost:8001/health
python -m pytest                 # ROS 환경을 source 한 셸이라면 새 셸에서 실행
```

## 포트 (방화벽, 상세는 이후 단계에서 보강)

- PC1: 8000/tcp (메인 서버), DDS 포트 (domain별 UDP 7400+250*domain 근처)
- PC2: 8001/tcp (AI 서버)

## 도메인 규칙

- 실제: LIMO 구간 0, FR5·D435 구간 1. mock: 10, 11. 환경변수 `GLR_MOCK=1`, `GLR_DOMAIN_ROBOT`, `GLR_DOMAIN_CONTROL` 로 바꾼다.
- mock 에서 실제 도메인(0/1)을 지정하면 시작을 거부한다.
- 메인 서버만 두 도메인을 동시에 연다 (rclpy Context 2개, executor·스레드 각각).

## 설정

모든 값은 `ros/src/glr_bringup/config/system.yaml` 과 `server/ai_server/config/ai_server.yaml` 에서 바꾼다.
`TODO` 로 표시된 값(IP, 모델명, 호출 한도)은 확정 후 채운다.

## 단계 현황

- [x] 1. 구조 + interfaces + 서버 골격 + heartbeat + launch
- [x] 2. 메인 서버 ros_bridge (domain 0/1 동시, 중복 실행 감지)
- [ ] 3~10 (FastAPI·/status·비상정지, AI 분석, PC1↔PC2, 상태 머신, LIMO, FR5, 카메라, 통합)
