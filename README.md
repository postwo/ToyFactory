# gesture-logistics-robot

손동작으로 제어하는 물류 로봇 (AgileX LIMO) - MediaPipe, ROS, Unity 시뮬레이션

## 폴더 구조

```
gesture-logistics-robot/
├── README.md
├── .gitignore
├── Makefile                      # make check (정적 분석 + 테스트 + 시나리오 판정), make analyze        [예정]
│
├── gesture/                      # 손동작 인식 (PC 3) - MediaPipe + 랜덤 포레스트                     [진행 중]
│   ├── collect_data.py           #   [구판 손동작 명령] 1단계: 손동작 데이터 수집
│   ├── train_model.py            #   [구판 손동작 명령] 2단계: 분류기 학습 (회차 단위 교차 검증)
│   ├── realtime_test.py          #   [구판 손동작 명령] 3단계: 실시간 확인
│   ├── collect_kit_data.py       #   [적재 감지] 박스 든 손 / 빈손 데이터 수집
│   ├── record_kit_video.py       #   [적재 감지] 손 검출 없이 영상만 녹화
│   ├── extract_kit_video.py      #   [적재 감지] 녹화 영상 → 관절 좌표 CSV
│   ├── train_kit_model.py        #   [적재 감지] 3단계: 학습 (박스 든 손 / 빈손)
│   ├── kit_release_live.py       #   [적재 감지] LIMO 위 화각, 손 놓기 판정 실시간 확인 (--crop, --log, --no-box-check)
│   ├── requirements.txt
│   ├── hand_gesture/             #   패키지 (ROS 노드에서 그대로 import)
│   │   ├── config.py             #     설정값
│   │   ├── labels.py             #     손동작 라벨, 상태 머신 명령
│   │   ├── camera.py             #     웹캠 입력, 재연결
│   │   ├── detector.py           #     MediaPipe 손 랜드마크 검출
│   │   ├── filters.py            #     One Euro 필터 (떨림 제거)
│   │   ├── features.py           #     특징값 (손바닥 좌표계, 관절 각도)
│   │   ├── classifier.py         #     랜덤 포레스트 학습·저장·예측
│   │   ├── confirm.py            #     10프레임 다수결 확정
│   │   ├── pipeline.py           #     프레임 → 명령 전체 과정
│   │   ├── dataset.py            #     수집 데이터 CSV
│   │   ├── collection.py         #     수집 진행 상태
│   │   ├── evaluation.py         #     교차 검증, 하이퍼파라미터 탐색
│   │   ├── visualize.py          #     화면 표시
│   │   ├── errors.py             #     예외
│   │   └── cli.py                #     실행 스크립트 공통
│   ├── kit_transfer/             #   패키지 - 키트박스 적재(전달) 감지
│   │   ├── zones.py              #     웹캠 구역 판정 (키트박스 / LIMO 적재)
│   │   ├── zones.yaml            #     구역 좌표 (화면 비율)
│   │   ├── observations.py       #     추적기 입력 (손, 화면 상태)
│   │   ├── box_presence.py       #     박스 유무 (영상 차이) — 키트박스 구역, LIMO 적재함
│   │   ├── tracker.py            #     전달 추적 상태 머신 → KitEvent
│   │   ├── release.py            #     손 놓기 판정 (굽힘 + 손 높이, 적재함 박스 유무가 거부권) → KitEvent
│   │   ├── release_app.py        #     놓기 판정 실시간 확인 앱
│   │   ├── events.py             #     KitEvent, 취소 사유
│   │   ├── config.py             #     임계값 (0.5초 쥐기, 5초 제한)
│   │   ├── collect.py            #     박스 든 손 / 빈손 수집 앱, 회차별 수집 조건 기록
│   │   ├── recording.py          #     영상 녹화 앱, 영상 → 좌표 추출
│   │   ├── train.py              #     분류기 학습 → models/kit_rf.joblib
│   │   └── tests/                #     합성 테스트 (카메라 없이 실행)
│   ├── tests/                    #   단위 테스트 (웹캠 없이 실행)
│   ├── data/                     #   수집 데이터 (git 제외)
│   └── models/                   #   MediaPipe 모델, 학습한 분류기 (git 제외)
│
├── ros/                          # ROS 패키지 (PC 2, PC 3)                                           [예정]
│   ├── limo_msgs/                #   커스텀 메시지 (HandAction, CargoEvent, LineError, StateEvent ...)
│   ├── limo_state_machine/       #   상태 머신 (C++) - 우선순위 판단, /cmd_vel·/arm_command 발행
│   ├── limo_line_tracer/         #   라인 검출 + PID 조향 (C++)
│   ├── limo_station/             #   ArUco 마커 스테이션 인식, 정지 위치 추정 (C++)
│   ├── limo_gesture/             #   손동작 노드 - gesture/ 패키지를 감싸 /hand_action 발행 (Python)
│   ├── limo_yolo/                #   사람·정지 표지판 감지 (Python)
│   ├── limo_arm/                 #   로봇팔 제어 - MoveIt / 강화학습 정책 (Python)
│   └── limo_bringup/             #   launch 파일, 파라미터 (sim.yaml, real.yaml, zones.yaml)
│
├── unity/                        # Unity 6 시뮬레이션 (PC 1)                                         [진행 중]
│   ├── README.md                 #   ROS 연결 설정, 관제 화면·LIMO 들여오기, 로봇 세우기
│   ├── Packing_MediaPipe/        #   Unity 프로젝트 (6000.6.0f1 · URP)
│   │   └── Assets/ToyFactory/
│   │       ├── Scripts/          #     ROS 토픽 상수, LIMO 주행(/cmd_vel), 앞 카메라 발행 (C#)
│   │       ├── Control/          #     중앙 관제 화면 - 상태 용어, 시연 소스, uGUI 패널 (C#)
│   │       ├── Editor/           #     관제 화면·LIMO 올리기, URDF 로봇 세우기, 테이블, 진단
│   │       ├── URDF/fr5/         #     FR5 URDF + STL
│   │       ├── URDF/limo/        #     LIMO URDF (실측 치수를 기본 도형으로 옮긴 모델)
│   │       └── Textures/Markers/ #     ArUco 마커 텍스처 (ID 1·2·4)
│   └── ml-agents/                #   흡착 손 뻗기 강화학습 설정 (PPO), 학습 결과 ONNX         [예정]
│
├── scenarios/                    # 자동 회귀 테스트                                                  [예정]
│   ├── run_scenario.py           #   시나리오 실행 + rosbag 기록
│   ├── evaluate.py               #   정지 지연, 위치 오차, 완주 여부 판정
│   └── fake_publishers/          #   /hand_action, /cargo_event 가짜 퍼블리셔
│
├── analysis/                     # 실패 원인 분석 (rosbag 요약 + 로컬 LLM)                           [예정]
│   ├── bag_reader.py             #   rosbag → 표
│   ├── summarize.py              #   표 → 요약 JSON
│   ├── prompt.py                 #   요약 + 프롬프트 템플릿
│   ├── llm_client.py             #   Ollama 호출
│   ├── validate.py               #   LLM 응답 근거 검사
│   ├── report.py                 #   analysis.json, analysis.md 저장
│   └── prompts/                  #   프롬프트 템플릿 (cause.md)
│
├── dashboard/                    # 중앙 관제 웹 화면 - React + TypeScript + Vite                      [진행 중]
│   ├── src/                      #   app · features(live, llm, scenario) · shared
│   ├── .env.example              #   LLM·브리지 주소 등 설정 예시 (.env는 git 제외)
│   └── package.json              #   npm run dev / build / typecheck
│
└── docs/                         # 계획안, 시스템 구조도, 클래스·시퀀스 다이어그램                   [예정]
```

## PC 구성

| PC | 역할 | 실행하는 것 |
| --- | --- | --- |
| PC 1 | 시뮬레이션·학습·분석 | Unity, ML-Agents, Ollama |
| PC 2 | ROS 제어 | 상태 머신, 라인·마커 인식, MoveIt, rosbag, 시나리오 판정 |
| PC 3 | 인식 | 손동작(`gesture/`), YOLO, 웹캠 |

## 손동작

| 손동작 | 명령 |
| --- | --- |
| 손가락 1~3개 | 목적지 선택 |
| 손 펴기 | 출발 |
| 주먹 | 정지 |

손동작 인식 실행 방법은 [`gesture/README.md`](gesture/README.md)를 참고하세요.
