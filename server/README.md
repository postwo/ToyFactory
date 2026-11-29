# 멀티 로봇 중앙 서버

카드 주문 → 키팅 → 패킹 → LIMO 배달 → 꼬치 꽂기 전체 흐름을 PC 2대가 나눠 처리한다.
**현재 진행: 3단계 + 4단계(AI 서버) + 6단계(상태 머신, mock) + 9단계 일부(카메라 서버: 색 검출) + 7단계 일부(LIMO ↔ 메인 서버 연동)**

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

시험이 불합격하면 `analysis/` 가 로그 요약으로 프롬프트를 만들어 AI 서버에 보낸다.
로그는 두 종류다: LIMO rosbag(`runs/<실행>/bagfiles/`)과 FR5 실행 로그(`runs/<실행>/fr5_log/`, 지금은 키팅만).
AI 서버는 로그가 있는 PC 에서 돌고, Ollama 는 다른 PC 를 HTTP 로 부른다.

```
analysis/ (로그 → 요약 → 프롬프트) ──POST /analyze──▶ AI 서버
   1) Ollama(qwen3.5:9b) 1차 분석. JSON 스키마로 형식 강제, 실패하면 2번 재시도
   2) 넘김 조건이면 같은 프롬프트를 claude -p 로 2차 분석
   3) 둘 다 못 쓰면 규칙 기반 대체 (요약의 anomalies·원인 코드, 없으면 UNKNOWN)
```

- **넘김 조건**: Ollama 실패(연결·시간 초과·형식)나 건너뜀, 1순위 원인 UNKNOWN, 근거 부족, 확신도 0.6 미만, 같은 시나리오가 같은 원인으로 2회 연속 실패.
- **Claude Code**: 프롬프트만 표준 입력으로 받는다. 도구·MCP·설정 파일 없이 빈 임시 폴더에서 돌아 파일을 읽지 않는다. `ANTHROPIC_API_KEY` 를 지우고 실행해 구독으로만 쓴다.
- **호출 한도**: 같은 시나리오를 다시 넘기기까지 기다릴 시간 `claude_code.scenario_cooldown_s` (지금 0 = 제한 없음, 예전 기본값 1800 = 30분). 한도가 있을 때는 실패한 호출도 한 번으로 센다. 기록은 `server/logs/ai_server_state.json` 에 남아 재시작해도 지킨다 (git 제외).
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

분석 실행 (다른 셸). 분석 코드는 전용 venv `analysis/.venv` 를 쓴다 (`analysis/requirements.txt`: numpy·opencv·requests).
대시보드 "다시 분석" 과 `fr5_run end` 의 자동 분석 백그라운드 작업도 이 venv 로 돈다 (설정 `analysis.worker_python`).
LIMO rosbag 은 아직 ROS 가 필요해 ROS 를 source 한 시스템 파이썬으로 돌린다 (나중에 순수 파이썬 `rosbags` 로 바꿀 예정).

```bash
python3 -m venv analysis/.venv && analysis/.venv/bin/pip install -r analysis/requirements.txt   # PC 마다 한 번
export GLR_AI_TOKEN=<같은 토큰>          # GLR_AI_URL 기본값 http://127.0.0.1:8001
env -u PYTHONPATH analysis/.venv/bin/python -m analysis.analyze runs/<실행 폴더> [시나리오 ID]   # FR5
python3 -m analysis.analyze runs/<실행 폴더> [시나리오 ID]   # LIMO (ROS source 한 셸). 시나리오 ID 를 빼면 폴더 이름의 S3 등
```

- 실행 폴더에 `fr5_log/` 가 있으면 FR5 로그로 보고 `prompts/fr5_cause.md` 를 쓴다. 시나리오는 `meta.json` 의 값에
  `/fr5` 를 붙인다(예: `S2/fr5`). LIMO 와 넘김 기록(최근 원인, 호출 한도)이 섞이지 않게 하려는 것이다.
- FR5 로그 형식과 가짜 로그: `analysis/fake_fr5_log.py`. 가짜 실행으로 흐름을 시험하려면
  `python3 -m analysis.fake_fr5_log runs` 후 `python3 -m analysis.analyze runs/fr5_sample_02`.
- `analysis/` 시험: `env -u PYTHONPATH -u AMENT_PREFIX_PATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 analysis/.venv/bin/python -m pytest analysis/tests`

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

AI 서버 항목은 `/status` 에 자리만 있고 5단계에서 채운다. 

### 카메라 서버 (9단계 일부: 색 검출 + 깊이, 실제 D435 로 확인)

PC1 에서 영상을 처리하고 **결과만** 발행한다(원본 영상은 밖으로 나가지 않는다). 로봇(FR5·LIMO) 쪽에서는 영상 연산을 하지 않는다.

```
realsense2_camera ──(제어 도메인)──▶ camera_server ──/perception/*──▶ control, main_server
   컬러 1920x1080 + 정렬 깊이 848x480        최신 프레임만 처리: 색 검출 → 깊이 → 'TCP 기준 상대 위치'
```

- **D435 노드는 제어 도메인에서 실행해야 한다**(실제 1, mock 11). 다른 도메인이면 카메라 서버가 `/health` 에 "카메라 프레임이 안 들어옴"(DEGRADED)을 낸다.
  `ROS_DOMAIN_ID=11 ros2 launch realsense2_camera rs_launch.py rgb_camera.color_profile:=1920,1080,30 depth_module.depth_profile:=848,480,30 align_depth.enable:=true`
  카메라를 켠 뒤 같은 도메인에서 `ROS_DOMAIN_ID=11 ros/vision/camera_exposure.sh fix` 로 노출을 고정한다(자동이면 색이 변해 검출이 흔들린다).
- 실행: `ROS_DOMAIN_ID=11 ros2 run glr_camera_server camera_server_node` (보정 파일은 환경 변수 `GLR_HANDEYE` 또는 `-p handeye_json:=<경로>`, 없으면 소스 트리의 `ros/vision/handeye.json`).
- 발행: `/perception/detections` — 과일마다 클래스, 신뢰도, **'물체 − TCP' 상대 위치 [m](카메라 축)**, 구멍이 위를 향하는지(`hole_visible`)와 구멍 중심 위치(`hole_position`, 구멍 둘레 깊이로 윗면 높이를 잡음). 보정 파일이 없으면 카메라 원점 기준(`tcp_relative=false`).
- 구조: 수신 콜백은 최신 프레임만 저장하고, 별도 스레드가 처리하고 발행한다(오래된 프레임은 버림, 처리 최대 `max_hz` 10). 영상은 `process_width`(848)로 줄여 처리한다(색 범위가 폭 848 기준).
- 지표: Health 의 `rate_hz`=인식 FPS, `latency_ms`=프레임 수신 → 발행 지연. 실제 D435 에서 FPS 약 6.5~9.5, 지연 약 50~57 ms. GPU 지표는 YOLO 를 붙일 때(GPU 를 쓰지 않는 색 검출에는 의미가 없다).
- 디버그 영상: `ros2 param set /camera_server debug_image true` → `/perception/debug_image/compressed`(약 5 Hz, jpeg 한 장 약 10 KB). 끄면 멈춘다.
- 코드: `color_detector.py`(색 검출·구멍 판별, `ros/vision` 도구와 **같은 구현 한 벌**), `geometry.py`(픽셀+깊이→3D, TCP 상대), `frames.py`(cv_bridge 없는 영상 변환, 최신 프레임), `pipeline.py`. 시험: `test/test_camera_server.py`(9개, 합성 영상).
- **YOLO + 색 검증(10종, 카메라 서버에 연결됨):** 가중치를 찾으면(`yolo_model` 파라미터 → 환경 변수 `GLR_YOLO_MODEL` → `ros/vision/runs/fruit10_v2/weights/best.pt`) YOLO 로 종류를 판별하고 박스 안 색(Lab)으로 확인한다. 못 찾거나 못 켜면 예전 색 검출로 계속 돈다(`/health` detail 에 `yolo + color check` 또는 `color detector`). 과일 이름은 **영어 ID 10종**(`strawberry, watermelon, blueberry, dragonfruit, lemon, grape, orange, pineapple, kiwi, starfruit`)이고 `system.yaml` 의 `workflow.fruits`, 주문 API, `Detection.class_name` 이 모두 이걸 쓴다(변환표 `color_detector.FRUIT_ID`).
  - 실행: ultralytics·CUDA torch 가 `~/venvs/yolo` 에만 있으니 그 파이썬으로 실행한다: `source /opt/ros/humble/setup.bash && ROS_DOMAIN_ID=11 ~/venvs/yolo/bin/python -m glr_camera_server.camera_server_node`. (`ros2 run` 은 시스템 파이썬이라 YOLO 를 못 켜고 색 검출로 돈다.) 이 방식은 이 PC 에서 확인했고, `ros2 launch` 에서 쓰려면 launch 파일 수정이 필요하다(아직 안 함).
  - 최종 종류는 `Detection.class_name`. `yolo_class`(YOLO 가 말한 종류), `color_class`(색으로 본 종류), `color_status` 도 같이 나온다: `ok`(일치) | `warn`(YOLO 신뢰도 0.8 이상인데 색이 다름, YOLO 유지) | `corrected`(YOLO 신뢰도 낮고 색이 뚜렷해 색 종류로 바꿈) | `uncertain`(둘이 갈리고 색도 모호, **제어는 이 과일을 쓰지 않는다**). 색 검출 경로·mock 에서는 빈 문자열이다. `/perception/latest` 의 각 검출에도 들어간다.
  - 구멍 위치와 3D 위치는 박스 가운데 깊이와 박스 안 어두운 곳으로 구한다. 처리 시간은 워밍업 뒤 프레임당 약 17 ms, 노드 전체로는 약 7 Hz, 지연 약 58 ms(실제 D435, 과일 5개).
  - 한계: ① 기준 색은 11-24 사진(클래스당 4~5개)에서 잰 것이다. 모습이 둘로 갈리는 과일(블루베리 꼭지/하늘색, 분홍딸기 꼭지/몸통, 수박)은 기준 색을 2개 둔다(`fit_prototypes`). 그 덕에 하늘색 블루베리의 `warn`(색은 포도)이 사라졌다(실제 카메라에서 확인). 다만 leave-one-out 으로는 효과를 못 보인다(하늘색 표본이 2장뿐), 분홍딸기는 표본이 4장이라 기준이 불안하다. ② `Detection.msg` 에 필드가 늘었으니 `glr_interfaces` 를 다시 빌드하고 받는 쪽도 같은 버전이어야 한다. ③ 색 기준 재측정: `ros/vision/measure_fruit_colors.py`.
- **아직 없는 것:** ① YOLO(종류 판별) — 학습 데이터·가중치가 없다. 지금은 색만으로 과일을 구분한다. ② `box_pose`, `lid_state`, `card_order` — 방식이 정해지지 않았다(계획 1-7, 1-8, 1-15). 그래서 실제 모드에서는 이 셋이 발행되지 않고, 상태 머신의 `detect_box` 는 stale 로 실패한다. ③ 구멍 축(`has_hole_axis`) — TCP 자세가 필요해 제어 쪽에서 구한다. ④ 색 범위는 갈색 골판지 바닥에서 맞춘 값이다. 흰 바닥·흰 박스 안에서는 다시 맞춰야 한다(1-12). 특히 하양은 갈색 바닥의 볼록 껍질을 기준으로 찾아서 골판지가 없으면 오검출할 수 있다.

### 카메라 인식 연동 (중앙 서버 쪽, mock 으로 확인)

영상 처리는 카메라 서버(PC1)에서만 한다. 중앙 서버는 **결과만** 받아 캐시에 두고, 오래된 결과는 쓰지 않는다.

- 구독(제어 도메인): `/perception/detections`(과일 목록: 클래스, 신뢰도, **카메라 기준 상대 위치 [m]**, 구멍 축), `/perception/box_pose`, `/perception/lid_state`, `/perception/card_order`.
- 오래됨 판정은 메시지 stamp 가 아니라 **받은 시각**으로 한다(PC 간 시계가 어긋나도 안전). 기준은 `safety.perception_max_age_s`(0.3 s). 카드 순서만 `workflow.card_order_max_age_s`(30 s).
- `GET /perception/latest`: 스트림별 최신 값, 나이(`age_s`), `stale` 여부, 추론 FPS. `/status` 의 `perception` 에는 요약이 나온다.
- 상태 머신은 `workflow.needs_perception` 에 적은 스킬(detect_box, scan, pick, reinspect, insert_skewer)을 시작하기 전에 그 인식이 신선한지 보고, 아니면 `perception_wait_s`(2 s) 동안 새 결과를 기다린 뒤 `perception_stale` 로 실패시킨다(재시도·일시정지 정책을 따른다). 단계 로그의 `camera_fps` 는 실제 수신 FPS 다.
- `POST /orders` 에 `{"source": "card"}` 만 주면 최신 카드 인식 결과로 주문을 만든다(없거나 오래되면 409, 알 수 없는 과일이면 422). 카드 신뢰도는 주문 로그에 남는다.
- 인식만 끊기고 heartbeat 는 살아 있는 경우는 서버 다운(degraded)이 아니라 **인식 stale** 로만 나타난다.
- mock 카메라 서버(`--ros-args -p mock:=true`)가 가짜 인식을 낸다(검출 10 Hz, 실제 카메라는 쓰지 않는다). `ros2 param set /camera_server mock_publish false` 로 인식만 멈추고, `mock_lid`(OPEN/CLOSED), `mock_card_order`(+ `mock_card_other_fruits`, `mock_card_id`, `mock_card_skewer`) 로 값을 바꾼다. `CardOrder.fruits` 는 인덱스 0 = 막대기 쪽 재료이고 0 부터 꽂는다 (필드 설명은 `glr_interfaces/msg/CardOrder.msg`).
- **아직 없는 것:** 카메라 기준 상대 위치를 로봇 좌표로 바꾸는 일(그 시점의 TCP 자세 필요)은 이 서버가 하지 않는다. 스킬을 실행하는 제어(8단계)와 카메라 서버(9단계)의 몫이다. 디버그 영상 토픽 켜고 끄기, GPU 지표는 9단계.

### 주문 상태 머신 (6단계, mock 으로 확인)

하나의 주문 = 하나의 작업. 새 계획(M1)에 맞춰 **LIMO 도착부터** 시작한다. 키팅(카드 인식, 과일 담기, 뚜껑 닫기) 단계는 나중에 앞에 붙인다.

```
wait_arrival → detect_box → open_lid → [과일마다 scan → pick → reinspect → insert_skewer] → (close_lid) → release
```

- `release`: FR5 가 `start` 로 빠짐 → 인터록(`fr5_clear`) 해제 → LIMO 복귀 → 출발선 도착까지 대기 → 완료.
- 인터록: LIMO 가 정지 완료(`DOCKED`)를 보고하기 전에는 FR5 가 박스에 접근하지 않고, FR5 가 빠졌다고 보고(`fr5_clear`)하기 전에는 LIMO 가 출발하지 않는다. 작업 중에는 `fr5_clear` 가 false 다.
- 단계마다 `system.yaml` 의 `workflow.steps` 로 타임아웃·재시도·실패 정책(`pause` 사람 호출 / `abort` 중단)을 둔다. 값은 임시(`TODO`).
- 일시정지(`POST /orders/{id}/pause`)는 단계 경계에서 멈춘다. **비상 정지·카메라/제어 서버 끊김·LIMO 끊김(도착·복귀 단계)은 실행 중인 스킬을 즉시 취소**하고 일시정지하며, 재개하면 **같은 단계부터** 다시 한다. 서버가 돌아오기 전·비상 정지 중에는 재개를 거부한다(409/423).
- 스킬 실행은 `skills.SkillRunner`(입력: 스킬 이름·대상, 출력: 성공/실패·오차)로 분리했다. 지금은 mock 만 있고, 실제 제어(8단계)나 RL 정책으로 같은 인터페이스에 끼운다. 실제 모드에서는 주문 시작이 501 이다.
- 단계 결과는 주문마다 `server/logs/orders/<주문ID>.jsonl` 에 남는다(성공/실패, 오차 mm, 재시도, 소요 시간, 카메라 FPS, 사유, 실패 영상 경로(아직 null)). 이벤트: `order_created/started/paused/resumed/order_finished`.

| 경로 | 설명 |
|---|---|
| `POST /orders` `{"fruits": ["orange","blue"], "source": "card"}` | 주문 생성 (카드 인식 결과 또는 수동). 과일 이름은 `workflow.fruits` 안에서 |
| `GET /orders`, `GET /orders/{id}`, `GET /orders/{id}/log` | 목록, 상태, 단계 로그 |
| `POST /orders/{id}/start` · `/resume` | 시작·재개 (비상 정지·잠금 중에는 423, 서버 끊김이면 409) |
| `POST /orders/{id}/pause` · `/abort` | 일시정지·중단 (잠금 중에도 허용). 중단하면 `fr5_clear` 는 그대로(FR5 위치를 모르므로 LIMO 를 보내지 않는다) |
| `POST /mock/fail_next/{skill}?count=1&reason=..` | **mock 에서만.** 그 스킬이 앞으로 count 번 실패하게 한다 |

mock 으로 한 바퀴: 주문을 만들고 시작한 뒤, `/interlock/fr5_clear` 를 true 로 하고 `/limo/goto/skewer` 로 LIMO 를 보내면(가짜 LIMO 가 약 2초 뒤 도착) 주문이 이어서 진행해 LIMO 복귀까지 끝난다. 시험: `test/test_state_machine.py`(16개).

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
- [x] 6. 주문 상태 머신, 인터록, 단계 정책, 일시정지·재개, 서버 끊김 자동 일시정지, 단계 로그 (mock 으로 확인, 실제 스킬은 8단계)
- [~] 9. 카메라 서버: 색 검출·깊이·TCP 상대 위치·구멍·FPS/지연·디버그 영상 완료(실제 D435 확인). YOLO, 박스·뚜껑·카드 인식은 아직
- [ ] 5, 7(나머지), 8, 9(나머지), 10 (PC1↔PC2, LIMO, FR5, 카메라, 통합)
