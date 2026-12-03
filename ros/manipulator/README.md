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
  skewer_plan.*           꼬치 꽂기 이동 지점 계산 (로봇 통신 없음)
  skewer_recipe.*         과일별 자세·힘을 config/skewer_recipes.yaml 에서 읽기
  run_logger.*            실행 로그 기록 (이동·그리퍼 결과, 10 Hz 상태 표본)
  sdk_check.hpp           SDK 반환 코드 검사
src/packing/              패킹(뚜껑 덮기) 판정과 스티커 추적 — src/packing/README.md
tools/                    얇은 실행 파일 (명령 해석만 한다)
  pose_tool.cpp           자세 저장·이동
  gripper_tool.cpp        그리퍼 제어
  nudge_tool.cpp          미세 이동·절대 위치 이동, 박스 위 한 단계 하강
  pick_tool.cpp           과일 집기·운반·내려놓기
  packing_tool.cpp        패킹 기준 저장, 하강·촬영·밀림 판정
  skewer_tool.cpp         잡은 과일을 꼬챙이에 넣고 놓기. 집기는 tray_pick_tool 을 실행해 맡긴다 (plan·check 후 단계별 실행)
  fr5_server.cpp          상주 서버: 한 번 접속해 두고 pose/nudge/tray_pick/gripper 도구를 같은 접속으로 실행
```

## 빌드

SDK(`libfairino`: `include/`와 `lib/`가 든 폴더)는 저장소에 넣지 않는다. PC마다 아래 순서로 따로 설치한다.

```bash
sudo apt install libboost-program-options-dev libyaml-cpp-dev libopencv-dev
cmake -S . -B build -DFAIRINO_SDK_DIR=<libfairino 폴더>
cmake --build build
```

OpenCV 가 없는 PC 에서는 `-DBUILD_PACKING_PREVIEW=OFF` 를 더한다. 카메라가 필요한 `packing_tool` 과 `packing_alignment_preview` 가 빠지고 나머지는 그대로 빌드된다.

### SDK 설치 (PC마다 한 번)

SDK를 저장소에 넣지 않는 이유: 컨트롤러 버전에 맞는 SDK를 써야 하고, Python SDK는 그 PC의 Python 버전에 맞춰 빌드한 `.so` 라서 다른 PC에서 쓸 수 없다.

**1. 컨트롤러 버전을 먼저 확인한다.** SDK는 컨트롤러 버전과 같은 번호의 것을 받는다. 2026-11-25 기준 이 셀의 FR5 컨트롤러는 **V3.9.7** 이다 (아래 2의 Python 확인 명령이 `Robot:V3.9.7` 로 출력한다). 컨트롤러를 업데이트하면 SDK도 다시 고른다.

| 컨트롤러 | C++ SDK (`ros/manipulator` 도구) | Python SDK (`ros/fr5_bridge` 등) |
|---|---|---|
| V3.9.7 | [fairino-cpp-sdk `v2.3.7-3.9.7`](https://github.com/FAIR-INNOVATION/fairino-cpp-sdk/releases) | [fairino-python-sdk `v2.2.8_robot_v3.9.8`](https://github.com/FAIR-INNOVATION/fairino-python-sdk/releases) (V3.9.7 컨트롤러에서 동작 확인) |

**2. Python SDK** (venv 안에서 Cython 으로 빌드한다)

```bash
mkdir -p ~/fairino_course/fairino_sdk && cd ~/fairino_course/fairino_sdk
curl -L -o py.zip https://github.com/FAIR-INNOVATION/fairino-python-sdk/archive/refs/tags/v2.2.8_robot_v3.9.8.zip
unzip py.zip && rm py.zip

cd ~/fairino_course
python3 -m venv venv && source venv/bin/activate
python -m pip install --upgrade pip Cython setuptools
cd fairino_sdk/fairino-python-sdk-2.2.8_robot_v3.9.8/linux/fairino
python setup.py build_ext --inplace          # Robot.cpython-310-x86_64-linux-gnu.so 가 생긴다

cd ~/fairino_course
ln -s fairino_sdk/fairino-python-sdk-2.2.8_robot_v3.9.8/linux/fairino fairino
python -c "from fairino import Robot; r = Robot.RPC('192.168.57.2'); print(r.GetSDKVersion()); r.CloseRPC()"
# (0, ['SDK:V2.2.7', 'Robot:V3.9.7'])  ← v2.2.8 태그의 SDK 는 자기 버전을 V2.2.7 로 출력한다
```

- 다른 폴더의 스크립트에서 쓰려면 `fairino` 의 상위 폴더를 `PYTHONPATH` 에 넣는다 (`fr5_joint_bridge.py` 는 `FR5_SDK_DIR` 로 받는다).
- 빌드에 gcc 와 Python 헤더가 필요하다: `sudo apt install build-essential python3-dev`

**3. C++ SDK** (`libfairino`: 압축을 풀고 `include/`, `lib/` 폴더를 만든다)

```bash
cd ~/fairino_course/fairino_sdk
curl -L -o cpp.zip https://github.com/FAIR-INNOVATION/fairino-cpp-sdk/archive/refs/tags/v2.3.7-3.9.7.zip
unzip cpp.zip && rm cpp.zip
S=~/fairino_course/fairino_sdk/fairino-cpp-sdk-2.3.7-3.9.7/linux/libfairino
unzip $S/lib/x86.zip -d $S/lib/x86                 # x86 PC 용. ARM 보드는 arm3399/3568/3588.zip

mkdir -p ~/fairino_course/libfairino && cd ~/fairino_course/libfairino
ln -sfn $S/include include
ln -sfn $S/lib/x86/lib lib                          # libfairino.so.2.3.7 이 들어 있다
```

**4. 도구 빌드와 접속 확인** (로봇은 움직이지 않는다)

```bash
cd <저장소>/ros/manipulator
cmake -S . -B build -DFAIRINO_SDK_DIR=$HOME/fairino_course/libfairino
cmake --build build
cp .env.example .env && sed -i 's/^FR5_IP=$/FR5_IP=192.168.57.2/' .env
set -a; source .env; set +a
./build/pose_tool show       # 관절·TCP·모드·공구 좌표계(2 여야 한다)가 나오면 끝
```

- PC 유선 랜은 로봇과 같은 대역의 고정 IP(예: `192.168.57.11/24`, 게이트웨이 비움)로 둔다. `ip route get 192.168.57.2` 가 그 랜카드로 나와야 한다.

## 설정 (환경 변수 또는 옵션)

값 우선순위는 **명령줄 옵션 > 환경 변수 > 기본값**이다. 전체 목록은 `.env.example` 과 `--help` 를 본다.
IP를 소스에 쓰지 않는다 (CONVENTIONS.md 5.2절).

```bash
cp .env.example .env     # FR5_IP 등을 고친다
set -a; source .env; set +a
```

## 실행 로그 (AI 분석용)

`MotionController`(MoveTo, MoveLinearTo)와 `GripperController`(MoveAndWait)는 **실행 중일 때만**
`runs/<실행>/fr5_log/` 에 기록한다. 실행 중이 아니면 아무것도 쓰지 않으니 도구 동작은 그대로다.
모든 도구가 이 두 클래스로만 움직이므로 도구 코드는 고치지 않아도 기록된다. 형식은 `analysis/fake_fr5_log.py` 맨 위를 본다.

```bash
python3 -m analysis.fr5_run start kitting                        # 저장소 맨 위에서. runs/.fr5_current 가 생긴다
GLR_STEP=grasp GLR_ITEM=lemon build/tray_pick_tool grasp ...      # 단계·재료·칸은 환경 변수로 붙인다 (없으면 move / gripper)
python3 -m analysis.fr5_run note "레몬 무늬면이 정면" --item lemon --fail   # 로봇이 모르는 실패는 사람이 남긴다
python3 -m analysis.fr5_run end done                             # 또는 end fail --cause ... --reason ...
python3 analysis/analyze.py runs/<실행 폴더>                       # Ollama 원인 분석
```

- events.jsonl: 이동·그리퍼 한 번마다 목표/실제 TCP, 속도, 걸린 시간, 결과, 원인 코드.
  원인 코드: `SDK_ERROR`(SDK 반환 코드, 예: -2 통신 끊김), `TOOL_FRAME_MISMATCH`, `IK_NO_SOLUTION`,
  `ARRIVAL_MISMATCH`(명령은 성공인데 도착 자세가 3 mm·0.5° 넘게 다름),
  `FAULT_AFTER_MOVE`(이동은 성공했는데 0.5 초 뒤 컨트롤러 고장 코드가 뜸. 예: 재료가 바닥을 누름),
  `GRIPPER_TIMEOUT`, `GRASP_EMPTY`, `GRIPPER_POS_MISMATCH`(다시 읽은 뒤에도 위치가 다름), `GRIPPER_BAD_STATE`(그 밖의 상태, 예: 비활성화).
- samples.jsonl: 이동·그리퍼 동작 동안 약 10 Hz 의 관절, TCP, 그리퍼 위치, 컨트롤러 오류 코드.
  SDK 가 받아 둔 실시간 상태를 복사해 읽을 뿐이라 컨트롤러에 명령을 더 보내지 않는다.
- 실행 폴더는 `GLR_RUN_DIR`(폴더 직접) 또는 `GLR_RUNS_DIR`(실행 모음 폴더)로 바꿀 수 있다.
- 기록 코드를 받은 뒤에는 다시 빌드해야 기록된다 (`cmake --build build`).

## 상주 서버 (`fr5_server`)

도구를 실행할 때마다 SDK 접속(`RPC`)에 약 4 초가 걸린다 (SDK 안에서 2 초 대기 + 끊을 때 0.5 초 이상).
키팅처럼 도구를 여러 번 부르는 흐름은 `fr5_server` 를 켜 두고 같은 접속으로 부른다.

- `pose_tool`, `nudge_tool`, `tray_pick_tool`, `gripper_tool` 의 소스를 그대로 넣어 빌드한다
  (`FR5_SERVER_BUILD` 에서 각 도구의 `main` 이 `<도구>_main` 이 된다: `src/tool_main.hpp`).
  그래서 동작, 출력, 실행 로그는 도구를 따로 실행할 때와 같다.
- 로컬 소켓 `FR5_SERVER_SOCK` (기본 `/tmp/fr5_server_<uid>.sock`). 요청마다 단계 변수(`GLR_STEP` 등)를 같이 보내고,
  서버는 요청마다 `GLR_*`·`FR5_*` 환경을 켤 때 상태로 되돌린 뒤 요청 값을 얹고, 실행 폴더(`runs/.fr5_current`)를 다시 찾는다.
  그래서 서버를 계속 켜 두어도 실행 기록은 실행마다 따로 생긴다.
- **접속은 무조건 서버로, 끊으라고 할 때까지 유지 (2026-12-03).**
  - 처음 쓰는 쪽이 서버가 없으면 켠다: Python(`ros/vision/kitting/fr5_client.py`)과 터미널의 `pose_tool`·`nudge_tool`·`tray_pick_tool`·`gripper_tool`
    (`src/server_link.cpp`. 터미널 도구의 출력은 서버에서 끝난 뒤 한꺼번에 나온다). 켠 프로그램이 끝나도 서버는 남는다.
  - 상태·켜기·끊기: `python3 ../vision/kitting/fr5_client.py status | start | stop` (`.env` 를 불러온 셸). 서버 기록은 `/tmp/fr5_server_<uid>.log`.
  - 서버를 켜지 못하면 도구가 따로 접속하지 않고 실패한다 (`FR5_SERVER_DOWN` → 키팅 원인 코드 `CONNECT_FAIL`, 움직이기 전에 멈춤).
  - 서버는 접속을 프로세스마다 한 번만 맺는다. 처음 접속 실패·도중 끊김이면 서버가 끝나고, 쓰는 쪽이 새 프로세스로 다시 켠다 (최대 8번).
    (같은 프로세스에서 `CloseRPC` 뒤 다시 접속하면 상태 수신 연결이 남아 SDK 가 멈췄다.)
  - 서버에 없는 도구(`skewer_tool`, `insert_tool`, `servo_tool`, `packing_tool`, `pick_tool`)는 서버가 켜져 있어도 그대로 실행한다.
    `RobotSession::Connect` 가 서버에서 접속을 넘겨받고(서버는 `<소켓>.lent` 를 남기고 끝남), 도구가 끝나면 서버가 다시 켜진다.
    그 도구가 쓰는 동안 키팅 등의 명령은 실행되지 않는다 (`FR5_BUSY`).
  - FR5 웹 화면은 넘겨받을 수 없다: 웹 화면을 쓸 때는 `fr5_client.py stop` 으로 끊는다.
  - 서버 없이 도구가 직접 접속하기(시험·고장 찾기): `FR5_NO_SERVER=1`.
- **상태 발행 (2026-12-03, 디지털 트윈).** 접속해 있는 동안 `<소켓>.state` (기본 `/tmp/fr5_server_<uid>.sock.state`)로
  실시간 상태(관절·TCP·그리퍼)를 한 줄 JSON 으로 계속 보낸다 (기본 20 Hz, `FR5_STATE_HZ`). 형식은 `src/state_stream.hpp`.
  - 명령과 따로 도는 스레드라 이동 명령 중에도 끊기지 않는다. `GetRobotRealTimeState` 로 SDK 가 받아 둔 상태를 복사할 뿐이라
    컨트롤러에 명령을 더 보내지 않는다 (실행 기록 samples 와 같은 방식).
  - 받는 쪽: `ros/fr5_bridge/fr5_joint_bridge.py` → `/fr5/joint_states`, `/fr5/gripper_position` → Unity. 브리지는 서버를 켜지 않는다.
  - 서버가 끝나면(빌려주기 포함) 연결이 닫히고, 받는 쪽은 새 서버가 켜질 때까지 기다린다.
  - 직접 보기: `socat - UNIX-CONNECT:/tmp/fr5_server_$(id -u).sock.state` (Ctrl+C 로 끝).
  - 로봇 없이 하는 시험: `cd build && ctest -R state_stream` (`test/state_stream_test.cpp`).
- 직접 켜기: `./build/fr5_server` (이 폴더에서, `.env` 를 불러온 셸). 이미 켜져 있으면 종료 코드 3 으로 끝난다.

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

### 패킹 하강 (`packing_tool`)

뚜껑을 박스에 눌러 끼우는 하강을 손목 카메라로 감시하며 진행한다. **하강 → 촬영 → 밀림 판정**이 한 흐름이다. 뚜껑이 제대로 눌리고 있으면 뚜껑 스티커가 화면에서 같은 px 에 머물므로, px 가 임계 이상 움직이거나 스티커를 놓치면 멈춘다.

```bash
./build/packing_tool reference                                    # 스티커 4개 클릭 → R 로 px·HSV·TCP 를 기준 파일에 저장
./build/packing_tool descend --slip-px=4 --vel=5                  # 촬영·판정과 첫 단계 계획만 출력
./build/packing_tool descend --slip-px=4 --vel=5 --confirm-motion  # lid_seat 높이까지 한 단계씩 내려감
```

자세한 원리와 옵션, 임계값을 정하는 방법은 [`src/packing/README.md`](src/packing/README.md) 를 본다.

### 집기 (`pick_tool`)

카메라가 구한 과일 중심 좌표(`ros/vision/locate_fruits.py` 출력)로 가서 과일을 집는다. 그리퍼는 수직으로 쓴다.

```bash
./build/pick_tool approach --x=-627.6 --y=-28.5 --confirm-motion   # 과일 위 약 4 cm(hover)까지 가서 멈춤. 그리퍼는 열린 상태
./build/pick_tool grasp    --x=-627.6 --y=-28.5 --confirm-motion   # 내려가 닫고, 잡았는지 확인한 뒤 hover 높이로 올라옴
./build/pick_tool pick     --x=-627.6 --y=-28.5 --confirm-motion   # approach + grasp
./build/pick_tool carry    --confirm-motion                         # 잡은 과일을 꼬치 위(skewer_above)까지 운반하고 멈춤 (놓지 않음)
./build/pick_tool place    --confirm-motion                         # 잡은 과일을 지금 x,y 에 내려놓기: 바닥 2 mm 위까지 내려 천천히 열고, 연 채로 hover 까지 올라옴
```

- `approach` 는 이동 높이를 닿는 한 가장 높게(250, 150, 100 mm) 고른다. 높은 곳에서는 틀 먼 쪽(x -840 mm 근처)이 안 닿는다.
- `approach` 후에 눈으로 과일이 두 손가락 가운데에 있는지 확인하고 `grasp` 를 하는 순서를 권한다. `grasp` 는 hover 자리(x, y 3 mm, z 5 mm 이내, 수직)에서만 내려간다.
- 잡았는지는 닫은 직후 그리퍼 동작 상태가 2(물체 잡음)이고, 15 mm 들어 올린 뒤와 hover 도착 후에도 상태 2 에 위치가 5 % 안으로 같을 때 성공으로 본다 (잡았다가 미끄러져 놓친 경우를 거른다). 못 잡으면 그리퍼를 열고 올라와 실패로 끝낸다.
- 과일마다 잡는 높이와 힘이 다를 수 있다. 주황(틀 모서리 벽에 붙은 원통)은 `--floor-z=-64 --grasp-clear=2 --force=50` 으로 잡혔고 기본값(바닥 -60, 6 mm, 힘 30 %)으로는 놓쳤다.
- **공구 좌표계 확인**: 저장된 자세와 모든 도구의 TCP 좌표는 공구 좌표계 **2번**(그리퍼 끝, z 오프셋 약 162.5 mm) 기준이다. 컨트롤러에 다른 번호가 적용돼 있으면 이동·역운동학 확인·자세 저장(`pose_tool save`)은 아무것도 하지 않고 멈춘다(같은 좌표라도 손가락 끝이 약 145 mm 어긋나 바닥에 부딪힐 수 있다). `pose_tool show` 는 지금 번호를 보여 주고 다르면 경고한다. 기대 번호는 환경 변수 `FR5_TOOL` 로 바꾼다(기본 2). 이 검사가 막았다면 웹 화면에서 공구 좌표계를 2번으로 바꾼다. 막힌 `nudge_tool to` 는 오류 뒤에 "역운동학 해 없음" 이라고 같이 출력하는데, 해가 없다는 뜻이 아니라 확인을 못 했다는 뜻이다.
- 명령 사이에 몇 초 간격을 두고 접속한다. 바로 이어 접속하면 `로봇 연결 실패 (RPC=-2)` 가 일시적으로 날 수 있다.
- 꼬치(저장된 자세 `skewer`) 수평 80 mm 안의 목표와, 꼬치 근처를 낮게 지나가는 경로는 거부한다. 작업 범위 밖 좌표와 속도 한도 초과도 거부한다.
- 바닥 높이는 `FR5_FLOOR_Z`(기본 -60 mm, 손가락 끝을 바닥에 대 보고 잰 값), 집기 전 그리퍼 열림은 `FR5_PICK_OPEN`(기본 70 %)이다.
- `carry` 는 그리퍼가 과일을 잡고 있을 때(상태 2, 위치 20~95 %)만 움직인다. 수직으로 올라간 뒤 수평으로 `skewer_above` 로 간다. 꿰는 동작은 아직 없다. `--auto-mode` 는 수동 모드에서 시작할 때 쓴다.
- `place` 도 과일을 잡고 있을 때만 움직인다. 지금 x, y 바로 아래로 수직으로 내려가므로, 먼저 `nudge_tool` 등으로 놓을 자리 위에 가 있어야 한다. 그리퍼가 수직이 아니거나 꼬치에서 수평 80 mm 안이면 거부한다. 열린 위치가 `--release-open` 보다 5 % 넘게 모자라면 올라오지 않고 멈춘다(과일을 끌고 오지 않게). 놓는 높이(`--place-clear`, 기본 2 mm), 여는 속도(`--release-vel`, 기본 10 %)는 바꿀 수 있다. **실물 시험 전이며, 처음에는 `--vel` 을 낮게 하고 비상 정지 가까이에서 한다.**

## 카메라 보정 삽입 (`insert_tool`)

과일을 집어 1번 꼬챙이에 넣고 놓는다. 손목 D435 가 아니라 **PC 에 꽂은 고정 웹캠**으로 과일 밑구멍과 막대 중심선의
좌우 차이를 재서 로봇 y 를 보정한다. 카메라가 1대라 앞뒤(x)는 보정하지 않고 가르친 삽입 자세를 쓴다.

순서: Pick(확인 후 집기) → Carry → Align(z 195, 닿지 않음) → Insert(z 185·180·176·172, 막대 밀림 감시) → Release(확인 후 열기)

| 파일 | 맡는 일 |
|---|---|
| `src/insert/alignment.*` | 어긋남·밀림 판단과 보정량 (계산만) |
| `src/insert/detector.*` | 화면에서 막대 중심선과 밑구멍 찾기 (OpenCV) |
| `src/insert/recipe.*` | `config/insert_recipes.yaml` 읽기와 높이 순서 검사 |
| `src/insert/insert_task.*` | 단계 순서와 멈춤 조건 |
| `src/insert/ports.hpp`, `fr5_ports.*` | 팔·그리퍼·카메라·사람 창구와 실물 구현 |
| `tools/insert_tool.cpp` | 명령줄 |
| `test/insert_test.cpp` | 로봇 없이 하는 시험 (`cd build && ctest`) |

```bash
./build/insert_tool plan --fruit grape --skewer 1                           # 계획만
./build/insert_tool look --fruit grape --skewer 1                           # 웹캠으로 보기만 (--image 로 사진도 가능)
FR5_IP=<주소> ./build/insert_tool run --fruit grape --skewer 1 --auto-mode --confirm-motion
```

웹캠 초점은 도구가 고정한다. 자동 초점이면 화면 배율이 변해 막대가 밀린 것처럼 보인다(2026-11-29 확인).

`run` 전에: 웹 화면·웹캠 창을 끈다 (`fr5_server` 는 켜져 있어도 된다: 접속을 넘겨받는다). 팔은 과일의 `travel_z` 근처 높이에 있어야 한다. 비상정지에 손을 둔다.

확인 상태(2026-11-29): 같은 순서를 사람이 단계마다 확인하며 한 번 성공(포도). **이 도구 자체는 실물에서 아직 실행하지 않았다.**
시험은 합성 그림·가짜 팔로 했고, 영상 검출은 그날 실제 사진에서 값이 일치했다. 수박의 구멍 검출과 2번 꼬챙이는 미확인.

## servo_tool: 아래보기 웹캠 삽입

잡고 있는 과일을 웹캠(꼬챙이 아래에서 올려다봄)으로 맞추며 넣는다. 설정은 `config/below_view.yaml`, 판단 로직은 `src/insert/below_view.*`.

```bash
python3 ../vision/webcam_view.py                          # 창을 켜 둔다
# 공정 시작 때 한 번 (빈손, 빈 막대): 꼬챙이 위치를 재서 공정이 끝날 때까지 쓴다
./build/pose_tool goto view_rods_1129 --confirm-motion
(cd ../vision && python rod_session.py measure)           # 손목 D435 + 웹캠. ROS 영상 환경이 필요
./build/pose_tool goto <꼬챙이 위 자세> --confirm-motion    # 과일을 잡은 뒤, TCP z 195~235
./build/servo_tool insert --skewer 1 --auto-mode --confirm-motion --log ../vision/results/servo_runs.csv
```

- `plan`·`insert` 는 `rod_session.py` 가 저장한 위치(12시간 이내)가 없으면 거절한다. 공정이 끝나면 `rod_session.py end`.
  막대나 카메라를 건드렸으면 다시 잰다.
- 순서: z 200에서 접촉 높이의 어긋남을 원근 모형으로 계산해 맞추고, 단계마다 3px(약 0.45mm)를 넘을 때만 보정한다. z 175.5 아래에서는 옆으로 움직이지 않는다.
- 멈추는 조건: 화면 가림, 영상 멈춤, 막대 밀림 약 1mm 초과, 파지 변화, 컨트롤러 고장, 보정 6mm 초과.
- **그리퍼는 열지 않는다.** 눈으로 확인한 뒤 따로 연다.
- **가림 검사는 이동 전후에만** 한다. 이동 중 들어온 손은 막지 못한다.
- 로봇 접속은 한 곳만 되지만 `fr5_server` 는 켜져 있어도 된다 (접속을 넘겨받고, 끝나면 서버가 다시 켜진다).
- `--log` 파일에 높이별 측정값과 관절 토크(`GetJointTorques`)가 쌓인다. 성공·실패는 따로 적는다.
- 확인한 것(2026-11-29): 가짜 카메라 시험, 당일 사진에서 구멍 검출·가림 판정. **실물 로봇에서 `insert` 는 아직 실행하지 않았다. 토크 값 읽기도 미확인.**
- 카메라나 막대를 옮기면 `tip`, `jacobian`, `model`, 영역을 다시 재야 한다.
