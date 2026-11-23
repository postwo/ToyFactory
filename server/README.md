# 멀티 로봇 중앙 서버

카드 주문 → 키팅 → 패킹 → LIMO 배달 → 꼬치 꽂기 전체 흐름을 PC 2대가 나눠 처리한다.
**현재 진행: 3단계 + 4단계 (AI 서버) + 7단계 일부 (LIMO ↔ 메인 서버 연동)**

## 구조

| 위치 | 이름 | 실행 PC | 비고 |
|---|---|---|---|
| `ros/src/glr_interfaces` | 공용 msg/action | PC1 | Health, Detection, CardOrder, LidState, BoxPose, ExecuteSkill |
| `ros/src/glr_main_server` | S1 메인 서버 | PC1 | Python(FastAPI+rclpy). 로봇 명령 서버는 한 곳만 켠다 |
| `ros/src/glr_camera_server` | S2 카메라 서버 | PC1 | Python. 영상 처리는 여기서만 |
| `ros/src/glr_control` | 제어 | PC1 | **C++** (로봇 통신은 C++ 규칙). `/emergency_stop` 직접 구독 |
| `ros/src/glr_bringup` | launch·설정 | PC1 | `config/system.yaml`, `config/cyclonedds.xml` |
| `server/ai_server` | S3 AI 서버 | rosbag 이 있는 PC | 순수 Python, ROS 없음. Ollama 는 다른 PC 를 HTTP 로 부른다 |
| `server/logs` | 실험·분석 로그 | PC1 | JSON Lines |

## PC1 (ROS2 Humble)

메인 서버는 FastAPI 가 필요하다. 처음 한 번 설치한다 (ROS 를 source 한 셸에서).

```bash
pip install -r ros/src/glr_main_server/requirements.txt
```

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

## AI 서버 (4단계, :8001)

시험이 불합격하면 `analysis/` 가 rosbag 요약으로 프롬프트를 만들어 AI 서버에 보낸다.
AI 서버는 rosbag 이 있는 PC 에서 돌고, Ollama 는 다른 PC 를 HTTP 로 부른다.

```
analysis/ (rosbag → 요약 → 프롬프트) ──POST /analyze──▶ AI 서버
   1) Ollama(qwen3.5:9b) 1차 분석. JSON 스키마로 형식 강제, 실패하면 2번 재시도
   2) 넘김 조건이면 같은 프롬프트를 claude -p 로 2차 분석
   3) 둘 다 못 쓰면 규칙 기반 대체 (요약의 anomalies·원인 코드, 없으면 UNKNOWN)
```

- **넘김 조건**: Ollama 실패(연결·시간 초과·형식)나 건너뜀, 1순위 원인 UNKNOWN, 근거 부족, 확신도 0.6 미만, 같은 시나리오가 같은 원인으로 2회 연속 실패.
- **Claude Code**: 프롬프트만 표준 입력으로 받는다. 도구·MCP·설정 파일 없이 빈 임시 폴더에서 돌아 파일을 읽지 않는다. `ANTHROPIC_API_KEY` 를 지우고 실행해 구독으로만 쓴다.
- **호출 한도**: 같은 시나리오는 30분에 한 번만 넘긴다. 실패한 호출도 한 번으로 센다. 기록은 `server/logs/ai_server_state.json` 에 남아 재시작해도 지킨다 (git 제외).
- 분석이 어떻게 실패해도 결과를 돌려주며 시나리오 판정은 바꾸지 않는다. 응답의 `source`(`ollama`·`claude_code`·`rules`), `escalation_reasons`, `attempts` 로 어느 단계가 왜 답했는지 본다.
- LLM 호출은 한 번에 하나씩 처리한다. 대기가 `queue.max_waiting` 을 넘으면 429.

처음 한 번: 이 PC 에 Claude Code 를 설치하고 `claude` 로 구독 계정에 로그인해 둔다.

```bash
cd server/ai_server
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
export GLR_AI_TOKEN=<토큰>              # 토큰은 환경변수로만. 없으면 /analyze 는 503
export OLLAMA_HOST=<ollama_pc_ip>:11434  # Ollama PC 주소
uvicorn app.main:app --host 127.0.0.1 --port 8001
curl localhost:8001/health              # ollama_connected, ollama_model_ready, claude_code_available, queue_length
# 시험 (Ollama·Claude Code 는 가짜로 바꿔 끼운다). ROS 를 source 한 셸이라면 새 셸에서 실행
python -m pytest
```

분석 실행 (다른 셸, ROS source 필요):

```bash
export GLR_AI_TOKEN=<같은 토큰>          # GLR_AI_URL 기본값 http://127.0.0.1:8001
python3 -m analysis.analyze runs/<실행 폴더> [시나리오 ID]   # 시나리오 ID 를 빼면 폴더 이름의 S3·S-08 등을 쓴다
```

| 경로 | 설명 |
|---|---|
| `POST /analyze` | `{"run_id", "scenario", "prompt", "summary"}`. `Authorization: Bearer <GLR_AI_TOKEN>` 필요. 프롬프트 한도 초과 413, 대기 초과 429 |
| `GET /health` | 인증 없음 |

## 포트 (방화벽, 상세는 이후 단계에서 보강)

- PC1: 8000/tcp (메인 서버), DDS 포트 (domain별 UDP 7400+250*domain 근처)
- AI 서버: 8001/tcp. 기본은 `127.0.0.1` 에만 열어 같은 PC 의 `analysis/` 만 부른다

## 메인 서버 API (:8000, 3단계)

| 경로 | 설명 |
|---|---|
| `GET /status` | 서버별 online·주기·지연, 비상 정지, 명령 잠금, degraded 서버 목록 |
| `WS /ws/status` | `/status` 를 0.5초마다 푸시 |
| `POST /emergency_stop` | 두 도메인에 `/emergency_stop`(래치) 발행. 잠금 상태에서도 항상 동작 |
| `POST /reset` | 비상 정지 해제. 중복 메인 서버 잠금은 상대 heartbeat 가 사라졌을 때만 해제 |
| `POST /mock/server_down/{name}`, `/mock/server_up/{name}` | **mock 모드에서만.** camera_server·control 이 죽은 것처럼 시뮬레이션 |

```bash
GLR_MOCK=1 ros2 run glr_main_server main_server_node      # mock (도메인 10/11)
curl localhost:8000/status
curl -XPOST localhost:8000/emergency_stop
# API 단위 시험 (ROS 플러그인 충돌을 피하려고 자동 로드를 끈다)
cd ros/src/glr_main_server && PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=. python -m pytest test
```

AI 서버 항목은 `/status` 에 자리만 있고 5단계에서 채운다. 주문·상태 머신 API 는 6단계.

### LIMO 연동 (LIMO 도메인 0, mock 10)

| 경로 | 설명 |
|---|---|
| `POST /limo/goto/{station}` | `system.yaml` 의 `limo.stations` 로 동작 결정. `skewer`=출발, `kitting`·`wait`=복귀 |
| `POST /limo/stop` | LIMO 를 IDLE 로 정지 (일반 정지) |
| `POST /interlock/fr5_clear` `{"value": true}` | FR5 가 작업 영역에서 빠졌다고 보고. 6단계 상태 머신이 대체하기 전까지 수동·시험용 |

- 출발은 인터록(`fr5_clear`)이 true 이고 LIMO 가 `IDLE` 일 때만, 복귀는 `DOCKED` 일 때만 허용한다. 위반하면 409, 비상 정지·잠금 중이면 423, LIMO 연결이 없으면 503.
- `/status` 의 `servers.limo` 에 `state`, 배터리, 오류 코드, 도착 정지 오차(`arrival`: 마커 기준 좌우 mm, yaw°, 허용 범위 여부)가 나온다.
- LIMO 가 0.5초마다 내는 `/limo_state` 가 heartbeat 를 겸한다. `health.timeout_s` 동안 없으면 offline(degraded)이며 출발·복귀 명령을 거부한다. LIMO 자체는 라인 입력이 끊기면 스스로 정지한다.
- 기존 `limo_state_machine` 의 입력 토픽을 그대로 쓴다: 출발 `/handover_event`(HANDED_OVER), 복귀 `/suction_status`(DONE), 정지 `/start_drive`(false).
- mock: `ros2 launch glr_bringup pc1_all.launch.py mock:=true` 가 가짜 LIMO(`mock_limo_node`, 도메인 10)를 함께 띄운다.

주의: 기존 `limo_state_machine` 은 수정하지 않았다. 이 코드는 `/limo_state` 를 발행하지 않으므로, 실제 LIMO 는 메인 서버에서 계속 offline 으로 보이고 명령도 503 으로 거부된다. 실제 LIMO 연동에는 LIMO 쪽 `/limo_state` 발행(상태·heartbeat)이 필요하다. 그때까지는 mock LIMO 로만 시험한다.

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
- [x] 3. FastAPI 골격, /status, 비상 정지, mock 모드
- [x] 4. AI 서버 (Ollama → Claude Code 넘김 조건, 규칙 기반 대체, 같은 시나리오 30분 1회 한도)
- [x] 7(일부). LIMO 상태 수신·출발/복귀 명령·도착 오차·끊김 감지 (mock 으로 확인, 실제 LIMO 는 미확인)
- [ ] 5~10 (PC1↔PC2, 상태 머신, LIMO, FR5, 카메라, 통합)
