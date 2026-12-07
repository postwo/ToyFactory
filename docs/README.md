# ToyFactory

카드 한 장의 주문을 받아 **키팅 → 패킹 → 운반 → 뚜껑 열기 → 물품 인식 → 꼬챙이 꿰기**까지 사람 개입 없이 수행하는 키팅·조립 물류 서비스입니다. FR5 매니퓰레이터와 AgileX LIMO, 뎁스 카메라 인식, 관제 대시보드, Unity 디지털트윈으로 구성합니다. (팀 hyuma)

## 작동 흐름

카드 1장에는 꼬챙이 그림이 2개 있고, 그림마다 물품이 5개입니다. 그래서 키팅부터 복귀까지를 2라운드 돌아야 꼬챙이 2개가 완성됩니다. 카드는 시작할 때 한 번만 읽습니다.

| 단계 | 내용 |
| --- | --- |
| 1 시작 | 작업자가 대시보드의 동작 버튼을 누름 |
| 2 카드 인식 | FR5 손목 뎁스 카메라가 카드를 읽어 그림 2개의 물품 5개와 순서를 저장 (그림 1 → 꼬챙이 1, 그림 2 → 꼬챙이 2) |
| 3 키팅 | FR5가 이번 라운드 그림의 물품 5개를 키트박스에 담음 |
| 4 패킹 | 뚜껑을 덮고 뎁스 카메라로 틈 5mm·기울기 4° 이하인지 확인 |
| 5 적재 | FR5가 박스를 LIMO 적재함에 올리고 안전 자세로 물러남 |
| 6 출발·주행 | 적재 완료 2초 뒤 LIMO가 PID 라인 주행으로 배송지로 이동 |
| 7 도착 정지 | ArUco 마커 ID 2 앞에서 정지, 정지 위치 오차 0.05m 이하 |
| 8 뚜껑 열기 | FR5가 뚜껑을 뚜껑 거치 자리에 내려놓음 |
| 9 물품 인식 | 객체 인식(모양)과 색상 인식으로 구분해 저장한 그림 데이터와 대조 |
| 10 꼬챙이 꿰기 | 그림 순서대로 배정된 꼬챙이에 꿰고, 하나 꽂을 때마다 다시 인식 |
| 11 반납·복귀 | 빈 박스에 뚜껑을 덮어 돌려놓으면 2초 뒤 LIMO가 키팅 구역으로 복귀 |
| 12 2라운드·완료 | 그림 2로 3~11을 한 번 더 하고, 꼬챙이 2개가 끝나면 완료 음성 |

**정지 방식**
- **정지·재개**: 평상시 정지 버튼으로 멈추고, 재개를 누르면 중단된 단계부터 이어서 진행합니다.
- **비상정지**: 응급 시 즉시 멈추고, 사람이 해제하면 초기화하여 처음부터 다시 시작합니다.

## 구성

| 폴더 | 내용 |
| --- | --- |
| [`dashboard/`](../dashboard) | 관제 대시보드 (React + TypeScript + Vite). 공정 진행, 이상 표시, 기록·재현, 음성 |
| [`unity/`](../unity/README.md) | Unity 6 디지털트윈 (FR5·LIMO·작업대, ROS 연결, 관제 화면) |
| [`ros/src/`](../ros/src) | ROS 2 패키지. `glr_*`(메인 서버, 카메라 서버, 제어, 카드 읽기, 팔) 와 `limo_*`(상태 머신, 라인 트레이서, 마커 정지) |
| [`ros/manipulator/`](../ros/manipulator/README.md) | FR5 실물 제어 도구 (C++, Fairino SDK), 티칭 자세, 패킹 |
| [`ros/fr5_bridge/`](../ros/fr5_bridge/README.md) | 실물 FR5 관절값·그리퍼를 Unity로 보내는 읽기 전용 브리지 |
| [`ros/vision/`](../ros/vision/README.md) | D435 깊이 측정, 핸드아이 보정, 과일 위치 인식, 카드 읽기 |
| [`ros/sim/`](../ros/sim/fr5_mujoco/README.md) | MuJoCo 시뮬레이션과 공용 모형 (과일 10개, 꼬챙이, 키트박스) |
| [`server/`](../server/README.md) | 멀티 로봇 중앙 서버 설명과 AI 서버(`ai_server`) |
| [`analysis/`](../analysis) | rosbag 요약과 실패 원인 분석 (로컬 LLM) |
| [`gesture/`](../gesture/README.md) | 손동작 인식과 사람이 박스를 올리는 적재 감지. 이전 시나리오용이며 지금 흐름에서는 쓰지 않음 |
| [`tools/`](../tools) | 실물 시험용 보조 스크립트 |
| [`docs/`](.) | 계획안, 시험 시나리오, 요구사항 명세서, 대시보드 명세, 트러블슈팅 |

## 폴더 구조

```
ToyFactory/
├── README.md
├── CONVENTIONS.md · COMMIT_RULES.md   # 코드 컨벤션, 커밋 규칙
│
├── dashboard/                  # 관제 대시보드 (React + TypeScript + Vite)
│   └── src/                    #   app · config · features(live, llm, process, replay, voice) · shared · styles
│
├── unity/                      # Unity 6 디지털트윈
│   └── Packing_MediaPipe/      #   Unity 프로젝트 (6000.6.0f1 · URP)
│       └── Assets/ToyFactory/  #     Scripts · Control · Editor · URDF · Perception · Arm · Twin · Streaming 등
│
├── ros/                        # 로봇 쪽
│   ├── src/                    #   ROS 2 패키지
│   │   ├── glr_interfaces/     #     공용 msg·action
│   │   ├── glr_main_server/    #     메인 서버 (Python, FastAPI + rclpy)
│   │   ├── glr_camera_server/  #     카메라 서버 (영상 처리)
│   │   ├── glr_control/        #     제어 (C++)
│   │   ├── glr_card_reader/    #     카드 읽기
│   │   ├── glr_arm/            #     FR5 MoveIt 2 경로 계획
│   │   ├── glr_bringup/        #     launch·설정
│   │   ├── limo_msgs/          #     LIMO 메시지
│   │   ├── limo_state_machine/ #     LIMO 상태 머신 (C++)
│   │   ├── limo_line_tracer/   #     라인 검출 + PID 조향 (C++)
│   │   ├── limo_station/       #     ArUco 마커 정지 위치 추정 (C++)
│   │   └── limo_bringup/       #     LIMO launch·설정
│   ├── manipulator/            #   FR5 실물 제어 도구 (C++, Fairino SDK)
│   ├── fr5_bridge/             #   실물 FR5 관절값 → Unity (읽기 전용)
│   ├── vision/                 #   D435 깊이·핸드아이 보정·과일 위치 인식
│   └── sim/                    #   MuJoCo 시뮬레이션 (fr5_mujoco, shared_models)
│
├── server/                     # 중앙 서버 설명, AI 서버 (ai_server)
├── analysis/                   # rosbag 요약 + 로컬 LLM 실패 원인 분석
├── gesture/                    # 손동작·적재 감지 (이전 시나리오용)
├── tools/                      # 실물 시험 보조 스크립트
└── docs/                       # 계획안, 시험 시나리오, 요구사항 명세서
    ├── dashboard/              #   대시보드 구현 명세
    ├── troubleshooting/        #   영역별 트러블슈팅
    └── issue/                  #   디버그 기록
```

## 문서

| 문서 | 내용 |
| --- | --- |
| [사용자 요구사항 명세서](.) | 사용자 관점 요구사항 18개와 인수 시험 추적표 (`docs/*사용자요구사항명세서*.docx`) |
| [시스템 요구사항 명세서](.) | 기능·성능·안전·데이터 요구사항 (`docs/*시스템요구사항명세서*.docx`) |
| [시스템 아키텍처 및 소프트웨어 설계서](.) | 구조·노드·인터페이스·상태 머신·안전·배포 설계 (`docs/*시스템아키텍처및소프트웨어설계서*.docx`) |
| [`docs/plan.md`](plan.md) | 최종 계획안. 흡착 매니퓰레이터가 있던 이전 판이라 새 시나리오와 다른 부분이 있음 |
| [`docs/test-scenarios.md`](test-scenarios.md) | 시험 시나리오와 합격 기준. 이전 판 기준 |
| [`docs/dashboard/DASHBOARD_SPEC.md`](dashboard/DASHBOARD_SPEC.md) | 관제 대시보드 구현 명세 |
| [`docs/troubleshooting/`](troubleshooting) | 영역별 트러블슈팅 기록 |
| [`CONVENTIONS.md`](../CONVENTIONS.md) · [`COMMIT_RULES.md`](../COMMIT_RULES.md) | 코드 컨벤션과 커밋 규칙 |

## 실행

각 구성 요소의 자세한 실행 방법은 해당 폴더의 README를 따릅니다.

**대시보드**

```bash
cd dashboard
npm install
npm run dev        # 개발 서버
npm run test       # 단위 테스트
```

**ROS 2 서버** (Humble, mock 모드로 실제 로봇 없이 시험)

```bash
colcon build --packages-up-to glr_bringup
source install/setup.bash
ros2 launch glr_bringup all.launch.py mock:=true
```

**Unity**: `unity/Packing_MediaPipe`를 Unity 6000.6.0f1로 열고, `Robotics → ROS Settings`에서 프로토콜을 ROS2로, 주소를 ROS-TCP-Endpoint가 도는 PC 주소로 설정합니다. 자세한 순서는 [`unity/README.md`](../unity/README.md)를 보세요.

## 협업 규칙

- 브랜치는 `dev`에서 따서 작업하고, 커밋 메시지는 [`COMMIT_RULES.md`](../COMMIT_RULES.md)를 따릅니다.
- 코드 스타일과 제외 대상 파일은 [`CONVENTIONS.md`](../CONVENTIONS.md)를 따릅니다.
