# Commit & Branch Rules

> 이 문서는 gesture-logistics-robot 팀이 합의한 Git 작업 규칙이다. 별도의 외부 규정 문서(PDF 등)는 없으며, 이 문서 자체가 원본이다. 규칙을 바꾸려면 6절 변경 절차를 따른다.
> 네이밍·리포 구조는 [`CONVENTIONS.md`](./CONVENTIONS.md), 프로젝트 소개와 폴더 구조는 [`README.md`](./README.md)를 본다.

## 1. 브랜치 전략 [확정]

| 브랜치 | 머지 방향 | 용도 |
|---|---|---|
| `main` | ← `dev` | 동작 확인된 소스만. 완성 지점(4절)에 태그를 붙인다 |
| `dev` | ← `feature/*` 등 | 통합 브랜치이자 리포 기본 브랜치. 평소 작업은 여기로 모인다 |
| `feature/<이름>-<기능>` | → `dev` | 기능 개발 (`feature/postwo-gesture-recognition`) |
| `fix/<이름>-<내용>` | → `dev` | 버그 수정 (`fix/postwo-handedness-swap`) |
| `docs/<이름>-<문서명>` | → `dev` | 문서 작업 (`docs/postwo-collab-rules`) |
| `chore/<이름>-<내용>` | → `dev` | 빌드·설정 변경 (`chore/postwo-gitignore-update`) |

**절대 규칙: `main`과 `dev`에 직접 커밋·푸시하지 않는다.** 항상 `feature/`, `fix/`, `docs/`, `chore/` 중 하나로 브랜치를 만들고, PR로 `dev`에 머지한 뒤 `dev` → `main` PR로만 `main`에 반영한다.

브랜치명 형식: 소문자 + 숫자 + 하이픈. `<이름>`은 GitHub 아이디. 브랜치명 자체에는 한글을 쓰지 않는다.

## 2. 커밋 메시지 [확정]

형식:

```
<type>(<scope>): <subject>
```

- `type`, `scope`는 영문으로 쓴다.
- `scope`는 선택이며 아래 목록 중 하나만 쓴다. 리포 구조(디렉토리/패키지명)와 1:1로 대응한다.
- 시험 기록 커밋은 `scope`에 시험 ID를 넣는다. 계획안 시나리오는 `S-` + 두 자리(예: `S-08`), 그 밖의 단위 시험은 `T-` + 두 자리(예: `T-01`). ([`CONVENTIONS.md`](./CONVENTIONS.md) 9.1절)
- `subject`는 **한글로**, 명령형·서술형으로 간결하게 쓰고 마침표를 붙이지 않는다.

| type | 설명 | 예시 |
|---|---|---|
| `feat` | 새 기능 추가 | `feat(gesture): 10프레임 다수결 확정 추가` |
| `fix` | 버그 수정 | `fix(gesture): 좌우 반전 화면의 왼손·오른손 판정 수정` |
| `docs` | 문서 변경 | `docs: 협업 컨벤션 문서 추가` |
| `test` | 시험 추가·기록 | `test(S-08): 적재 후 3번 정지 위치 오차 결과 기록` |
| `refactor` | 동작 변화 없는 구조 변경 | `refactor(state): 정지 우선순위 판단을 별도 클래스로 분리` |
| `chore` | 빌드·설정·의존성 | `chore: rosbag과 YOLO 가중치 git 제외 처리` |

### scope 목록

| scope | 대상 |
|---|---|
| `gesture` | `gesture/` (손동작 인식 라이브러리, 수집·학습 스크립트), `glr_gesture` |
| `msgs` | `glr_msgs` (커스텀 msg/srv) |
| `state` | `glr_state_machine` (상태 머신) |
| `line` | `glr_line_tracer` (라인 검출·PID) |
| `station` | `glr_station` (ArUco 스테이션 인식) |
| `perception` | `glr_perception` (YOLO 사람·정지 표지판) |
| `arm` | `glr_arm` (로봇팔 MoveIt·RL 정책 실행) |
| `bringup` | `glr_bringup` (launch, `sim.yaml`/`real.yaml`/`zones.yaml`) |
| `unity` | `unity/` (시뮬레이션 씬·C# 스크립트) |
| `rl` | `unity/ml-agents/` (강화학습 설정·학습 결과) |
| `scenarios` | `scenarios/` (자동 회귀 테스트, 가짜 퍼블리셔) |
| `analysis` | `analysis/` (rosbag 요약, Ollama 원인 분석) |
| `dashboard` | `dashboard/` (중앙 관제 웹 화면) |
| `docs` | `docs/` 문서 작업 (이때는 `type`도 보통 `docs`) |

루트 문서(`README.md`, `CONVENTIONS.md`, `COMMIT_RULES.md`)만 고치는 커밋은 scope를 생략한다. (`docs: ...`)

## 3. PR 및 머지 [확정]

| 구간 | 셀프 머지 | 조건 |
|---|---|---|
| `feature/*` 등 → `dev` | 허용 | PR 생성 필수, 테스트·실행 확인, PR 본문에 작업 내용과 확인 방법 기재 |
| `dev` → `main` | 허용 | PR 생성 필수, 해당 완성 지점의 시나리오 통과, 머지 직후 태그 부착 |

- 리뷰 승인을 머지 조건으로 두지 않는다. 대신 모든 머지가 PR을 거치게 해 변경 이력이 남도록 하고, 실행 확인을 승인 대신 조건으로 삼는다.
- 하나의 PR은 하나의 기능 또는 하나의 수정만 담는다.
- 되돌리기: 머지 후 동작이 깨지면 추가 수정보다 revert를 우선한다. `main`이 항상 실행 가능한 상태를 유지하는 것이 최우선이다.

## 4. 완성 지점과 태그 [제안]

계획안 10장의 완성 지점에 맞춘 초안이다. 실제 일정(주차/마감일)이 정해지면 확정하고 `[확정]`으로 바꾼다.

| 시점 | 동결 대상 | 확인 기준 | 태그 |
|---|---|---|---|
| 1차 (2단계 완료) | ROS 토픽 이름, `glr_msgs` 메시지 필드 | PC 1 Unity ↔ PC 2 ROS 토픽 수신 | `v0.2.0` |
| 2차 (6단계) | 상태 머신 상태명·원인 코드, 손동작 라벨 | 시나리오 1~7 통과 | `v0.6.0` |
| 3차 (9단계) | 로봇팔 명령·적재 인터페이스, `zones.yaml` 구역 | 시나리오 1~12 통과 | `v0.9.0` |
| 최종 (11단계) | 전체 (제출본) | 실물에서 시나리오 1~12 재검증 | `v1.0.0` |

동결 이후 변경 시 6절 변경 절차를 따르고, 영향 받는 노드와 시험 ID를 커밋 메시지에 함께 기록한다.

## 5. 강제(Git Hooks) 적용 방법 [제안]

규칙을 강제하는 훅은 아직 리포에 없다. 추가하면 버전 관리되는 `.githooks/`에 두고, **클론 후 한 번** 아래 명령으로 활성화한다.

```bash
git config core.hooksPath .githooks
```

추가할 훅:

- **`commit-msg`**: 커밋 메시지가 `<type>(<scope>): <subject>` 형식과 위 규칙(type 목록, scope 목록, 시험 ID, subject 한글·마침표 금지)을 지키지 않으면 커밋을 거부한다.
- **`pre-commit`**: 현재 브랜치가 `main` 또는 `dev`이면 커밋을 거부하고 작업 브랜치를 만들라고 안내한다. 브랜치명이 `feature/`, `fix/`, `docs/`, `chore/` + `<이름>-<내용>` 형식을 벗어나면 경고한다. `gesture/` 아래 `.py` 파일이 스테이징돼 있으면 `python -m pytest -q gesture/tests`를 돌려 실패하면 커밋을 거부한다.

로컬 훅은 한 브랜치 안의 실수만 잡는다. 서로 다른 브랜치가 각자는 문제없다가 **병합 시점에** 깨지는 경우는 GitHub Actions(`.github/workflows/`)에서 PR마다 `dev`와 합친 상태로 테스트를 돌려 잡는다.

훅 스크립트를 추가·수정하면 변경 사유를 6절 변경 절차에 따라 기록한다.

## 6. 규칙 변경 절차

1. **제안**: 무엇을 어떤 이름으로 바꾸는지, 왜 지금 바꿔야 하는지 한 줄로 적는다. 취향 차이는 사유가 되지 않는다.
2. **확인**: 해당 이름/scope를 쓰는 코드, launch 파일, 메시지 정의, Unity 스크립트, 훅 스크립트를 모두 찾는다. 하나라도 빠지면 실행 시점에 깨진다. 토픽·메시지 이름은 Unity와 실물 양쪽을 확인한다.
3. **반영**: 코드와 계획안 부록 A(토픽·메시지), 이 문서와 `CONVENTIONS.md`를 같은 PR에서 함께 고친다. 문서를 나중에 고치면 반드시 어긋난다.
4. **기록**: 커밋 메시지에 영향 받는 범위와 관련 시험 ID를 적는다.
