# 협업 컨벤션 (Naming · Code · Git 작업 흐름)

> 이 문서는 팀이 합의한 네이밍·구조·협업 규칙이다. 프로젝트 설계는 「손동작 물류 로봇 최종 계획안」을 따르고, 이 문서는 그 설계를 코드와 리포에 옮길 때의 규칙을 정한다.
> 커밋 메시지·Git 규칙은 [`COMMIT_RULES.md`](./COMMIT_RULES.md)를 본다. 규칙을 바꾸려면 [`COMMIT_RULES.md`](./COMMIT_RULES.md) 6절 절차를 따른다.
> 리포: [`DTRos2/-gesture-logistics-robot`](https://github.com/DTRos2/-gesture-logistics-robot)
> 개발 환경: Unity 6 (6000.6.0f1) · URP · ROS (LIMO 설치 버전에 맞춤) · Python 3.10 · GitHub

---

## 0. 항목 표기

| 표기 | 의미 |
|---|---|
| `[확정]` | 이미 리포에 반영돼 있거나 팀이 결정한 규칙 |
| `[제안]` | 아직 코드에 반영되지 않은 초안. 해당 부분 구현 착수 전에 합의해 `[확정]`으로 올린다 |

---

## 1. 최초 1회 설정 (clone 직후) [확정]

```bash
git clone git@github.com:DTRos2/-gesture-logistics-robot.git gesture-logistics-robot
cd gesture-logistics-robot
git config user.name "<GitHub 아이디>"
git config user.email "<GitHub 계정에 등록된 이메일>"   # 등록 안 된 이메일이면 커밋이 계정과 연결되지 않는다
git lfs install                                          # Unity 텍스처·모델 LFS
git checkout dev
```

- 커밋 규칙 자동 검사(`git config core.hooksPath .githooks`)는 `.githooks/`와 `COMMIT_RULES.md`가 리포에 추가되면 켠다. `[제안]`
- Unity 에디터 버전은 **팀 전원 동일 버전**(6000.6.0f1)을 사용한다. 버전 업은 `chore:` 커밋으로 한 사람이 올리고 공지한다.
- `Edit → Project Settings → Editor` 에서 아래 두 값이 바뀌어 있지 않은지 확인한다.
  - Version Control Mode: **Visible Meta Files**
  - Asset Serialization Mode: **Force Text**
- 손동작 인식(`gesture/`)은 Python 가상환경을 각자 만든다. 절차는 [`gesture/README.md`](./gesture/README.md) 참고.

---

## 2. 공통 표기 원칙 [확정]

| 대상 | 표기 | 예시 |
|---|---|---|
| 패키지·노드·토픽·파라미터 | `snake_case` | `glr_gesture`, `base_speed_mps` |
| Python 모듈·함수·변수 | `snake_case` | `hand_gesture/confirm.py`, `largest_hand()` |
| 상태명·이벤트명·원인 코드 | `UPPER_SNAKE_CASE` | `FOLLOWING`, `CARRY_START`, `HAND_START` |
| C++/C#/Python 클래스 | `PascalCase` | `GestureRecognizer`, `StateMachine`, `LimoDriver` |
| 메시지 타입 | `PascalCase` | `HandAction.msg`, `StateEvent.msg` |
| 브랜치명 | 소문자·숫자·하이픈 | `feature/postwo-gesture-recognition` (3절 참고) |

**한글 금지**: 패키지, 노드, 토픽, 파라미터, 파일명, 브랜치명, 커밋 제목(`type`/`scope`)에 한글을 쓰지 않는다. 한글은 주석과 문서에만 쓴다. (단, 커밋 `subject`는 한글 — [`COMMIT_RULES.md`](./COMMIT_RULES.md) 참고)

---

## 3. 브랜치 구조 [확정]

| 브랜치 | 역할 | 직접 커밋 |
|---|---|---|
| `main` | 완성 지점(계획안 6·9·11단계)마다 합친 배포본 ("완성된 버전 보관소") | ❌ 금지 — `dev`에서 PR로만 머지 |
| `dev` | 팀 통합 브랜치, 매일 작업의 기준 (리포 기본 브랜치) | ❌ 금지 — PR로만 머지 |
| `feature/<이름>-<기능>` | 1인 1기능 작업 공간 | ✅ |
| `fix/`, `docs/`, `chore/` + `<이름>-<내용>` | 버그 수정·문서·설정 작업 ([`COMMIT_RULES.md`](./COMMIT_RULES.md) 1절) | ✅ |

### 3.1 작업 브랜치 이름 규칙

```
<feature|fix|docs|chore>/<이름>-<기능>
```

- 영문 소문자, 숫자, 하이픈(`-`)만 사용한다.
- `<이름>`은 GitHub 아이디를 쓴다.
- 이름만 쓰지 않고 **기능까지** 적는다. 한 사람이 여러 기능을 작업할 수 있기 때문이다.

| ✅ 좋은 예 | ❌ 나쁜 예 |
|---|---|
| `feature/postwo-gesture-recognition` | `feature/postwo` (기능 없음) |
| `feature/postwo-line-tracer` | `feature/Postwo_Line_Tracer` (대문자·언더스코어) |
| `feature/postwo-unity-limo-drive` | `postwo-unity` (`feature/` 접두어 없음) |

---

## 4. 작업 흐름 [확정]

```bash
# 1. dev 최신화 후 브랜치 생성
git checkout dev
git pull origin dev
git checkout -b feature/postwo-gesture-recognition

# 2. 작업 · 짧게 끊어서 자주 커밋
git add <파일>
git commit -m "feat(gesture): 손동작 다수결 확정 추가"

# 3. PR 올리기 전 dev 최신 변경 반영
git pull origin dev
#   (충돌 시 해결 → 테스트/실행해 정상 동작 확인 → 커밋)

# 4. 푸시 후 GitHub에서 dev 대상으로 PR 생성
git push -u origin feature/postwo-gesture-recognition
```

5. PR의 base가 **`dev`**인지 확인한다. (`main`으로 PR을 올리지 않는다)
6. (가능하면) 팀원 1명 이상 리뷰 후 머지한다.
7. 머지된 feature 브랜치는 삭제한다. 기록은 `dev` 히스토리에 남는다.

```bash
git checkout dev
git pull origin dev
git branch -d feature/postwo-gesture-recognition
```

### 4.1 dev → main 릴리스

- 계획안의 완성 지점에 도달하고 **해당 시나리오가 실제로 통과하는 것을 확인한 뒤** `dev` → `main` PR을 올린다.

| 태그 | 완성 지점 | 확인 기준 |
|---|---|---|
| `v0.6.0` | 6단계: 손동작으로 주행하는 기본 프로젝트 | 시나리오 1~7 통과 |
| `v0.9.0` | 9단계: 로봇팔 적재·하역까지 갖춘 Unity 기반 프로젝트 | 시나리오 1~12 통과 |
| `v1.0.0` | 11단계: 강화학습 비교·실물 이식까지 마친 전체 프로젝트 | 실물에서 시나리오 1~12 재검증 |

- 릴리스 시점에 태그를 단다: `git tag v0.6.0 && git push origin v0.6.0`

---

## 5. 파일 관리 [확정]

### 5.1 커밋 대상과 제외 대상

| 구분 | 대상 | 이유 |
|---|---|---|
| 커밋 | 소스 코드, launch·config·파라미터 파일(`sim.yaml`, `real.yaml`, `zones.yaml`) | 실행 재현의 근거 |
| 커밋 | 커스텀 메시지(`glr_msgs`), 프롬프트 템플릿(`analysis/prompts/`) | 인터페이스와 분석 재현의 근거 |
| 커밋 | 시나리오 판정 결과 요약(JSON/CSV), 시험 문서 | 시험 재현의 근거 |
| 커밋 | Unity 에셋과 **짝이 되는 `.meta` 파일** | 끊기면 참조가 깨진다 |
| 커밋 (LFS) | Unity 모델·텍스처·오디오, 강화학습 결과 `*.onnx` | `.gitattributes` 처리 |
| 제외 | `build/`, `install/`, `log/`, `devel/`, `__pycache__/`, `*.pyc`, `.venv/` | 빌드·설치로 재생성되며 충돌을 만든다 |
| 제외 | `Library/`, `Temp/`, `Logs/`, `UserSettings/`, `*.csproj`, `*.sln` | Unity가 재생성하는 로컬 산출물 |
| 제외 | `gesture/data/` (손동작 수집 CSV), `gesture/models/` (`*.task`, `*.joblib`) | PC·카메라마다 다시 수집·학습한다. 모델은 README 명령으로 다운로드 |
| 제외 | `*.bag`, `*.db3`, `*.mcap`, 실행 폴더(`runs/`) | rosbag, 용량이 크고 리포 이력을 무겁게 한다. PC 2에 보관 |
| 제외 | `*.pt` (YOLO 가중치), ML-Agents 학습 중간 결과(`results/`) | 용량이 크고 재현 가능(학습/다운로드)하다 |
| 제외 | `server/logs/ai_server_state.json` | AI 서버 실행 상태(시나리오별 최근 원인, Claude Code 호출 시각). PC마다 다르다 |
| 제외 | `packing_reference.json` (패킹 정렬 기준: 스티커 px·HSV·TCP) | 카메라 위치와 조명마다 다시 잡는다. `packing_tool reference` 로 만든다 |
| 제외 | `.vscode/`, `.idea/` | 개인 환경 설정 |

(위 표는 리포 루트 `.gitignore`/`.gitattributes`와 동일하게 유지한다. 항목을 바꾸면 두 곳을 같이 고친다.)

### 5.2 비밀정보와 환경 설정

| 항목 | 규칙 |
|---|---|
| PC 주소 (Ollama, ROS-TCP-Endpoint, ROS 마스터) | 소스에 IP를 쓰지 않고 launch 파라미터나 환경변수(`OLLAMA_HOST`, `ROS_MASTER_URI`/`ROS_DOMAIN_ID`)로 둔다 |
| 장비별 절대 경로·장치 경로 | 소스에 하드코딩하지 않고 launch 파라미터로 뺀다. 웹캠은 `/dev/v4l/by-id/...`를 파라미터로 |
| 새 설정 추가 시 | `.example` 파일을 함께 갱신하고 README 실행 절차에 반영한다 |

**경로 하드코딩 금지**: PC 1~3과 LIMO의 계정명·경로가 다를 수 있다. 모델 파일 경로, 캘리브레이션 파일 경로, rosbag·실행 폴더 출력 경로처럼 계정 경로가 들어가는 값은 반드시 파라미터로 노출한다.

---

## 6. 네이밍 규칙 (ROS) [제안]

> ROS 코드가 아직 없으므로 이 절은 전체 `[제안]`이다. 해당 패키지/노드를 실제로 만들 때 이 규칙을 따르고, 필요하면 그 시점에 팀 합의로 고쳐 `[확정]`으로 올린다.

### 6.1 패키지

| 규칙 | 내용 |
|---|---|
| 접두 | 프로젝트 고유 ROS 패키지는 `glr_`(gesture-logistics-robot)로 시작한다 |
| `limo_` 금지 | AgileX 공식 패키지(`limo_base`, `limo_bringup`, `limo_description` 등)와 이름이 겹치므로 쓰지 않는다 |
| 분리 기준 | 기능 영역 단위로 나눈다. 노드 하나마다 패키지를 만들지 않는다 |
| 메시지 패키지 | 커스텀 msg/srv는 `glr_msgs` 하나에 모은다 (계획안 부록 A) |

| 패키지 | 역할 | 언어 | 실행 PC |
|---|---|---|---|
| `glr_msgs` | `HandAction`, `CargoEvent`, `LineError`, `StationMarker`, `DetectionArray`, `ArmCommand`, `ArmStatus`, `StateEvent`, `RobotStatus`, `PerceptionStats` | msg | 공통 |
| `glr_state_machine` | 상태 머신. `/cmd_vel`·`/arm_command`를 발행하는 유일한 패키지 | C++ | PC 2 |
| `glr_line_tracer` | 라인 검출, `/line_error` 발행 | C++ | PC 2 |
| `glr_station` | ArUco 스테이션 인식, 정지 위치 추정 | C++ | PC 2 |
| `glr_gesture` | 손동작 노드. `gesture/hand_gesture` 라이브러리를 감싸 `/hand_action`·`/cargo_event` 발행 | Python | PC 3 |
| `glr_perception` | YOLO 사람·정지 표지판 감지 | Python | PC 3 |
| `glr_arm` | 로봇팔 제어 (MoveIt, 강화학습 정책) | Python | PC 2 |
| `glr_bringup` | launch 파일, 파라미터(`sim.yaml`, `real.yaml`, `zones.yaml`) | launch | 공통 |

ROS와 무관한 Python 라이브러리(`gesture/hand_gesture`)는 `glr_` 접두를 붙이지 않는다.

### 6.2 노드

| 접미 | 역할 | 예시 |
|---|---|---|
| `_manager` | 상태를 들고 판단하는 노드 | `state_manager` |
| `_detector` | 인지·판별 | `line_detector`, `station_detector`, `object_detector` |
| `_recognizer` | 사람 입력 인식 | `gesture_recognizer` |
| `_controller` | 하드웨어 직접 제어 | `arm_controller` |
| `_node` | ROS 밖(Unity, Ollama 등)과 연결하는 브리지 | `sim_control_node` |
| 접미 없음 | 고유 역할이 이름에 이미 드러나는 경우 | `scenario_runner`, `fake_hand_publisher` |

### 6.3 토픽·서비스

계획안 부록 A의 토픽 이름을 그대로 쓴다. Unity와 실물이 같은 이름을 써야 나머지 노드를 바꾸지 않아도 되기 때문이다.

| 토픽 | 메시지 | 보내는 쪽 → 받는 쪽 |
|---|---|---|
| `/hand_action` | `HandAction` | 손동작 노드 → 상태 머신 |
| `/cargo_event` | `CargoEvent` | 손동작 노드 → 상태 머신 |
| `/line_error` | `LineError` | 라인 검출 → 상태 머신 |
| `/station` | `StationMarker` | 스테이션 인식 → 상태 머신 |
| `/detections` | `DetectionArray` | YOLO → 상태 머신 |
| `/arm_command` | `ArmCommand` | 상태 머신 → 로봇팔 제어 |
| `/arm_status` | `ArmStatus` | 로봇팔 제어 → 상태 머신 |
| `/state_event` | `StateEvent` | 상태 머신 → rosbag |
| `/robot_status` | `RobotStatus` | 상태 머신 → rosbag |
| `/perception_stats` | `PerceptionStats` | YOLO·손동작 → rosbag |
| `/packing_status` | `PackingStatus` | 패킹 도구 → 상태 머신 |
| `/packing/report` | `std_msgs/String` (JSON) | 패킹 도구 → Unity·대시보드 (보여 주기만 함) |

| 구분 | 규칙 | 예시 |
|---|---|---|
| 새 토픽 | 위 표에 없는 토픽을 만들 때는 `snake_case` 명사로 짓고, 이 표와 계획안 부록 A를 같이 고친다 | |
| 서비스 | 동사로 끝낸다 | `/sim/reset_pose`, `/sim/spawn_person` |
| 시뮬레이션 전용 | `/sim/` 아래에 둔다 (실물에는 없는 기능) | `/sim/set_light` |
| 표준 토픽 | 바꾸지 않는다 | `/cmd_vel`, `/odom`, `/tf`, 카메라 드라이버 토픽 |

외부 패키지(LIMO 베이스, 카메라 드라이버, MoveIt)가 이미 정한 토픽 이름은 그대로 쓴다. 리매핑으로 억지로 바꾸지 않는다.

### 6.4 파라미터·프레임

| 대상 | 규칙 | 예시 |
|---|---|---|
| 파라미터 키 | `snake_case`, 단위를 이름에 포함 | `base_speed_mps`, `stop_sign_wait_sec`, `line_lost_timeout_sec` |
| 임계값 파라미터 | 하드코딩 금지, launch 또는 yaml로 노출. 시뮬레이션과 실물 값은 `sim.yaml`/`real.yaml`로 나눈다 | `yolo_confidence_min`, `gesture_min_prob` |
| TF 프레임 | REP-105 표준 유지 | `map`, `odom`, `base_link` |
| 추가 프레임 | 부착 위치를 이름에 | `camera_link`, `arm_base_link`, `tray_link` |

### 6.5 상태명·식별자

| 대상 | 형식 | 값 |
|---|---|---|
| 상태 머신 상태 | 대문자, 한글로 번역하지 않음 (계획안 5장) | `IDLE, LOADING, FOLLOWING, STOPPED, STOPPED_BY_PERSON, STOP_SIGN_WAIT, ARRIVED, LINE_LOST, SAFE_STOP` |
| 손동작 라벨 | 대문자 (`gesture/hand_gesture/labels.py`) | `STATION_1, STATION_2, STATION_3, OPEN, CLOSED, OTHER, NONE` |
| 손동작 명령 | `HandAction.msg` 상수와 동일 | `NONE, START, STOP, GOTO` |
| 하역 이벤트 | `CargoEvent.msg` 상수와 동일 | `CARRY_START, UNLOADED, CANCELLED` |
| 스테이션 번호 | 정수 1~3, 1번이 창고 | `1, 2, 3` |
| 실패 원인 코드 | 대문자, 목록은 `analysis/`의 YAML에서만 정의 | `LOW_LIGHT, CPU_OVERLOAD, STOP_POSE_OFFSET, UNKNOWN` |
| 적재 요청 식별자 | 문자열 고유 번호 | `request_id` |

---

## 7. 리포 구조 [확정]

리포 최상위는 다음으로 고정한다. 새로운 성격의 산출물이 생기면 최상위를 늘리지 않고 해당 폴더 하위에 한 겹을 둔다. 상세는 [`README.md`](./README.md) 참고.

| 경로 | 내용 | 실행 위치 |
|---|---|---|
| `gesture/` | 손동작 인식 Python 라이브러리(`hand_gesture`)와 수집·학습·확인 스크립트 | PC 3 |
| `ros/` | ROS 패키지 전체 (`glr_*`, 6.1절) | PC 2, PC 3 |
| `unity/` | Unity 6 시뮬레이션 프로젝트, ML-Agents 설정 | PC 1 |
| `scenarios/` | 자동 회귀 테스트 (`run_scenario.py`, `evaluate.py`, 가짜 퍼블리셔) | PC 2 |
| `analysis/` | rosbag 요약, 로컬 LLM(Ollama) 실패 원인 분석 | PC 2 (요약), PC 1 (LLM) |
| `dashboard/` | 중앙 관제 웹 화면 (React + TypeScript + Vite) | 개발 PC |
| `docs/` | 계획안, 구조도, 클래스·시퀀스 다이어그램, 시험 기록, 트러블슈팅 | - |

**최상위 신설 금지**: 새 산출물이 생기면 위 폴더 중 가장 맞는 폴더 하위에 넣는다. 최상위를 늘리면 이 표가 실제 리포와 어긋난다. (예외: `README.md`, `CONVENTIONS.md`, `COMMIT_RULES.md`, `Makefile`, `.gitignore`, `.gitattributes` 같은 루트 파일, 그리고 팀이 승인한 `dashboard/`)

---

## 8. Unity 규칙 [확정]

### 8.1 Unity × Git 기본

- **`.meta` 파일은 반드시 원본 에셋과 같이 커밋한다.** (추가·삭제·이름 변경 모두)
  - 에셋 이동·이름 변경은 **Unity Project 창 안에서** 한다. 탐색기에서 옮기면 `.meta`가 끊겨 참조가 깨진다.
- 커밋 전 Unity에서 **File → Save (Ctrl+S)** 로 씬·프리팹을 저장했는지 확인한다. 저장 안 한 변경은 커밋되지 않는다.
- Console에 **에러가 있는 상태로 PR을 올리지 않는다.**
- Unity가 발행하는 토픽 이름은 실물과 똑같이 맞춘다 (6.3절).

### 8.2 씬(Scene) 충돌 방지

씬 파일(`.unity`)은 Git이 자동 병합하지 못하는 경우가 많다. 아래 우선순위대로 적용한다.

**① 기본: 프리팹 단위로 쪼개기 ★**

- **씬 담당자는 1명**으로 정한다. (`MainScene` 담당: ________)
- 나머지 팀원은 자기 기능을 **프리팹**으로 만들고, 씬에는 인스턴스만 배치한다.

```
MainScene  (씬 담당자만 수정)
├─ Limo.prefab          ← LIMO 주행·카메라
├─ RobotArm.prefab      ← 로봇팔·적재
├─ Warehouse.prefab     ← 창고 작업대·선반·상자
└─ TrackMap.prefab      ← 바닥 라인·ArUco 마커·정지 표지판
```

**② 기능별로 독립적이면: 씬 분리 (Additive)**

```
MainScene (베이스: 바닥 라인·조명, 거의 안 바뀜)
├─ Scene_Warehouse   ← 창고·로봇팔 담당만 수정
├─ Scene_Obstacles   ← 사람·정지 표지판 담당만 수정
└─ Scene_RLTraining  ← 강화학습 전용 (로봇팔+적재함만, 복제해서 동시 학습)
```

```csharp
SceneManager.LoadSceneAsync("Scene_Warehouse", LoadSceneMode.Additive);
```

> 바닥 라인이나 맵이 베이스 씬 하나에 강하게 묶여 있으면 ① 방식을 쓴다.

**③ 어쩔 수 없이 같은 씬을 같이 써야 할 때**

- 작업 시작 전 팀 채널에 공유: **"지금 MainScene 작업 중!"** → 끝나면 **"MainScene 작업 끝, 푸시함"**
- 짧게 작업하고 바로 커밋·머지한다. 오래 들고 있을수록 충돌이 커진다.
- 씬 변경은 **다른 변경과 섞지 않고 단독 커밋**으로 만든다. (충돌 시 되돌리기 쉬움)
- 충돌 나면 UnityYAMLMerge(Smart Merge)로 해결한다. → 8.4 참고

### 8.3 프리팹 수정 규칙 (필수)

씬에 배치된 프리팹 인스턴스를 씬에서 그냥 고치면, 변경 내용이 `.prefab`이 아니라 **`.unity`에 기록**된다. 그러면 프리팹으로 쪼갠 의미가 사라진다.

프리팹을 고칠 때는 아래 둘 중 하나를 **반드시** 따른다.

| 방법 | 방법 설명 | 비고 |
|---|---|---|
| **A. Prefab Mode** ★ | 프리팹을 더블클릭 → 회색 배경 Prefab Mode에서 수정 | 변경이 `.prefab`에 바로 저장됨. 권장 |
| **B. Apply All** | 씬에서 수정 후 Inspector 상단 **Overrides → Apply All** | Apply 안 하면 씬 파일에 오버라이드로 남음 |

> 인스턴스마다 달라야 하는 값(위치·회전 등)만 씬에 오버라이드로 남긴다. 그 외는 모두 프리팹에 반영한다.

### 8.4 Smart Merge 설정 (선택)

로컬 `.git/config`에만 적용되는 설정이다. 경로는 각자 Unity 설치 경로에 맞게 바꾼다. (Unity는 PC 1의 Windows에서 쓴다)

```bash
git config merge.tool unityyamlmerge
git config mergetool.unityyamlmerge.trustExitCode false
git config mergetool.unityyamlmerge.cmd "'C:/Program Files/Unity/Hub/Editor/6000.6.0f1/Editor/Data/Tools/UnityYAMLMerge.exe' merge -p \"\$BASE\" \"\$REMOTE\" \"\$LOCAL\" \"\$MERGED\""
```

충돌 시: `git mergetool`

---

## 9. 기록 규칙 [제안]

### 9.1 시험 ID 체계

- 계획안 7장의 테스트 시나리오는 `S-` + 두 자리 번호로 부른다. 계획안 번호를 그대로 쓴다. 예: 시나리오 8 → `S-08`.
- 손동작 인식처럼 시나리오 표에 없는 단위 시험은 `T-` + 두 자리 일련번호로 붙이고, 한 번 부여한 번호는 재사용하지 않는다.
- 시험 문서와 측정 원본은 파일명을 시험 ID로 시작한다. 예: `S-08` 시험은 `docs/tests/S-08_loading.md`와 `docs/tests/data/S-08_result.json`이 된다.
- 문서·데이터·커밋 scope(`COMMIT_RULES.md` 2절)가 같은 ID로 묶여야 수치의 출처를 되짚을 수 있다.

### 9.2 트러블슈팅 기록

- 이슈는 `docs/troubleshooting/<영역>.md`에 영역별로 나눠 기록한다. 영역은 `GESTURE · LINE · STATION · PERCEPTION · STATE · ARM · RL · SIM · ANALYSIS · INFRA` 로 고정하며, 최상위 신설 없이 이 하위에서만 영역을 늘리거나 줄인다.
- 이슈 ID는 `TS-<영역>-` + 두 자리 일련번호로 붙이고, 종결되어도 번호를 재사용하지 않는다. 예: `TS-GESTURE-01`.
- 심각도는 `BLOCKER / MAJOR / MINOR`, 상태는 `OPEN / INVESTIGATING / RESOLVED / WORKAROUND / WONTFIX`로만 쓴다.
- 종결하려면 원인란에 "확인됨" 또는 "미확인"을 명시하고, 무엇을 관측해 해결로 판단했는지 적는다. "정상 동작 확인"만으로는 종결하지 않는다.
- `BLOCKER`/`MAJOR`가 미해결로 남아 있으면 시험 인수를 진행하지 않는다. 진행해야 한다면 사유를 시험 기록에 남긴다.
- LLM 원인 분석 리포트(`analysis.md`)는 참고 자료다. 트러블슈팅 기록의 원인란에는 사람이 확인한 내용만 적는다.

### 9.3 README 규칙

- 위치: 리포 루트 `README.md`가 전체 안내를 맡는다. 최상위 폴더(7절)마다 실행 방법이 다르면 그 폴더에 README를 하나 둘 수 있다 (예: `gesture/README.md`). 패키지별 README는 만들지 않는다.
- 필수 내용 (루트): 프로젝트 소개, 배송 흐름, 리포 구조, PC 구성, 설치·빌드·실행 방법(PC 1~3 각각), 토픽 목록, 손동작 목록, 시험 결과, 알려진 문제, 팀원 역할.
- 갱신 시점: 완성 지점(4.1절)마다 갱신한다. 실행 절차가 바뀌는 변경은 같은 PR에서 README도 함께 고친다.

---

## 10. 체크리스트

작업 시작 전, 커밋 전에 한 번씩 확인한다.

- [ ] `main` / `dev`에 직접 커밋·푸시하지 않았는가?
- [ ] `dev`에서 작업 브랜치(`feature/fix/docs/chore` + `<이름>-<내용>`)를 새로 따서 작업했는가?
- [ ] PR의 base가 `dev`인가?
- [ ] 패키지·노드·토픽·파일명·브랜치명에 한글이나 대문자를 쓰지 않았는가?
- [ ] 새 ROS 패키지 이름이 `glr_`로 시작하는가? (`limo_` 금지)
- [ ] 경로·IP·임계값을 하드코딩하지 않고 파라미터로 뺐는가?
- [ ] 수집 데이터(`gesture/data/`), 모델 파일, rosbag(`*.bag`, `*.db3`), YOLO 가중치(`*.pt`), `.venv/`가 커밋에 섞이지 않았는가?
- [ ] (gesture) `python -m pytest -q tests`가 통과하는가?
- [ ] (Unity) UI·오브젝트는 가능하면 프리팹으로 만들었는가?
- [ ] (Unity) 프리팹은 Prefab Mode에서 수정했는가? (또는 수정 후 Overrides → Apply All을 눌렀는가?)
- [ ] (Unity) 같은 씬을 건드렸다면 팀 채널에 공유했는가?
- [ ] (Unity) `.meta` 파일이 같이 커밋되었는가?
- [ ] 작업을 짧게 끊어서 커밋했는가?
- [ ] PR 올리기 전 `git pull origin dev`로 최신 변경을 받아왔는가?
