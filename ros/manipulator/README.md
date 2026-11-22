# manipulator — FR5 실물 제어 도구 (C++)

FR5 로봇 팔을 Fairino C++ SDK(libfairino)로 직접 다루는 도구 모음이다. 로봇과 통신하는 코드는 C++로 작성한다.

## 구조

```
src/                      공통 라이브러리 fr5_core (도구가 공유한다)
  robot_session.*         컨트롤러 접속·종료
  command_line.*          명령줄 옵션 + 환경 변수 해석 (Boost.Program_options)
  taught_pose.*           티칭 자세 한 개 (이름, 관절 6, TCP 6)와 CSV 변환
  pose_store.*            자세 CSV 읽기·쓰기 (로봇 통신 없음)
  motion_controller.*     상태 읽기, 자동 모드 전환, 관절 이동
  gripper_controller.*    그리퍼 점검·활성화·이동
  sdk_check.hpp           SDK 반환 코드 검사
tools/                    얇은 실행 파일 (명령 해석만 한다)
  pose_tool.cpp           자세 저장·이동
  gripper_tool.cpp        그리퍼 제어
```

## 빌드

SDK(`libfairino`: `include/`와 `lib/`가 든 폴더)는 저장소에 넣지 않는다.

```bash
sudo apt install libboost-program-options-dev
cmake -S . -B build -DFAIRINO_SDK_DIR=<libfairino 폴더>
cmake --build build
```

## 설정 (환경 변수 또는 옵션)

값 우선순위는 **명령줄 옵션 > 환경 변수 > 기본값**이다. 전체 목록은 `.env.example` 과 `--help` 를 본다.
IP를 소스에 쓰지 않는다 (CONVENTIONS.md 5.2절).

```bash
cp .env.example .env     # FR5_IP 등을 고친다
set -a; source .env; set +a
```

## 사용

로봇은 한 곳에서만 접속할 수 있다. 웹 화면이 접속 중이면 먼저 닫는다.

```bash
./build/pose_tool show                         # 현재 자세와 컨트롤러 상태 (읽기 전용)
./build/pose_tool save scan_center             # 현재 자세를 이름 붙여 저장
./build/pose_tool list                         # 저장된 자세
./build/pose_tool goto start --confirm-motion  # 저장한 자세로 이동 (속도 FR5_MOTION_VEL, 한도 FR5_MOTION_VEL_MAX)

./build/gripper_tool info
./build/gripper_tool act 1 --confirm-motion    # 안 움직이면 먼저 활성화
./build/gripper_tool move 100 --confirm-motion # 100 % 가 열림
```

- 로봇이 움직이는 명령(`goto`, `act`, `move`, `demo`)은 `--confirm-motion` 이 있어야 실행된다.
- `goto` 는 컨트롤러에 적용된 공구·작업 좌표계 번호를 읽어 그대로 쓴다. 번호가 다르면 컨트롤러가 목표점을 거부한다.
- SDK 이동은 자동 모드에서만 받는다. 수동이면 웹 화면에서 바꾸거나 `--auto-mode` 를 붙인다.
- 자세 파일은 공구 좌표계 기준 TCP 좌표를 담는다. 공구 좌표계를 바꾸면 자세를 다시 저장한다.

### 미세 이동·절대 위치 이동 (`nudge_tool`)

카메라 화면을 보며 자세를 맞추거나, 카메라로 구한 좌표 위로 손가락을 보내 볼 때 쓴다. 작업 좌표계(0) 축 기준이다.

```bash
./build/nudge_tool move --dx=-10 --dy=5 --confirm-motion        # 지금 자리에서 조금 옮김 (한 번에 최대 20 mm, 3도)
./build/nudge_tool to --ax=-615.8 --ay=190 --az=250 --arx=-179.9 --ary=0 --arz=77 --confirm-motion
./build/nudge_tool to --az=30 --min-z=20 --confirm-motion       # 안 준 값은 지금 값 유지
```

- `--confirm-motion` 이 없으면 계획과 역운동학 해 유무만 출력하고 움직이지 않는다 (닿는 위치인지 미리 볼 때 쓴다).
- `move` 는 `--anchor`(기본 `scan_bottom`) 자세 주변 `--box-x/-y/-z` 안에서만 움직인다. `to` 는 `--min-z` 아래로 가지 않고 `--max-travel` 보다 멀리 가지 않는다.
- 음수는 `--dx=-10` 처럼 등호로 붙여 쓴다. `--global-speed` 로 컨트롤러 자동 모드 전체 속도 배율을 바꿀 수 있다 (`--vel-max` 이하만).
- 높은 곳(z 250 mm)에서는 틀 먼 쪽(x -840 mm 근처)이 안 닿는다. 먼저 내려가고 나서 수평 이동한다.
