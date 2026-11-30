# FR5 패킹 정렬

## 접근 목표

`lid_approach`는 공구 좌표계 2번, 작업 좌표계 0번에서 `scan_lid`(`test5`)의 Z를 200 mm 높인 TCP 목표다.

| 목표 | X (mm) | Y (mm) | Z (mm) | Rx (°) | Ry (°) | Rz (°) |
|---|---:|---:|---:|---:|---:|---:|
| `lid_approach` | 671.697 | -559.829 | 390.969 | -178.142 | 10.591 | 152.342 |

실물 도달 가능 여부와 관절값을 확인한 뒤 티칭 자세 파일에 등록한다.

`plan_placement`는 박스 위의 현재 TCP 자세(첫 기준은 `box_approach`)와 최신 정렬 판단을 입력받는다. 보정이 필요하면 높이를 유지한 XY·yaw 목표를 반환한다. 보정 후 새 영상에서 정렬이 확인되면, 보정된 실제 TCP 자세와 티칭한 `lid_seat`의 Z로 수직 하강 목표를 계산한다. 검출이 불안정하거나 안착 Z가 없으면 하강 목표를 반환하지 않는다. 이 함수는 목표 계산용이다.

## 정렬은 기준 자세 기준의 상대 정렬이다

**절대 좌표(깊이)나 절대 각도로 정렬을 판단하지 않는다.** 손목 D435 가 공구축에서 약 49° 기울어져 있어서, 절대 각도 90° 를 그대로 쓰면 정렬 자세가 아니다. 바르게 끼워지는 자세를 한 번 기준으로 잡고(`R`), 그 기준과의 **차이**로만 판단한다. 같은 방식(zekeep)을 잔차 0.41 mm 로 검증했다.

그래서 기준을 잃으면 판단도 없어진다. 기준은 파일로 남긴다.

## 기준 파일

기준 파일(JSON)에 스티커의 px·HSV, 기준 자세, 스티커 간격, 그리고 **기준을 잡은 TCP** 를 저장한다. 다시 켜면 자동으로 불러오므로 스티커를 다시 클릭하지 않는다. 스티커 개수(`count`)도 함께 저장한다: 고정 카메라는 4개(`packing_reference.json`, `--reference-file`·`FR5_PACKING_REFERENCE`), 손목 카메라는 대상마다 2개(`--lid-reference-file`·`--box-reference-file`, 아래 손목 카메라 표). `count` 가 없는 예전 파일은 4개로 읽는다. 미리보기는 `--reference` 로 바꾼다.

기준 px 는 **그 TCP 에서 본 모습**이다. 그래서 하강 전에 보정 파일(`calibrate`)로 지금 자세가 기준과 정렬됐는지 확인하고, 어긋났으면 `align` 으로 먼저 맞춘다.

로봇을 연결한 채 기준을 잡는다. 미리보기(`packing_alignment_preview`)로 잡은 기준에는 TCP 가 없어서 하강이 거부한다.

```sh
./build/packing_tool reference
```

고정 카메라는 박스 왼쪽·오른쪽, 뚜껑 왼쪽·오른쪽 순으로, 손목 카메라는 `--target` 대상의 왼쪽·오른쪽 순으로 스티커를 클릭하고, 바르게 맞은 자세에서 `R` 을 누른다. `C` 로 다시 찍고, `Q` 로 저장 없이 끝낸다.

## 하강 · 촬영 · 밀림 판정

`packing_tool descend` 가 세 가지를 한 흐름으로 돌린다. 한 단계 내려갈 때마다 촬영하고 판정한다.

무엇을 보고 멈추는지는 카메라 위치에 따라 다르다. 고정 카메라는 [고정 카메라 하강 판정](#고정-카메라-하강-판정), 손목 카메라는 [손목 카메라 하강 판정](#손목-카메라-하강-판정)을 본다. 판정은 **px 만으로** 하므로 카메라-플랜지 변환이나 자코비안이 필요 없다. **스티커를 놓쳐도 정지한다**(검출 실패를 안전쪽으로 처리).

뚜껑을 든 상태로 `box_approach` 에 정지한 뒤 실행한다. 공구 2번·작업 0번이 적용돼 있어야 한다.

```sh
./build/packing_tool descend --slip-px=4 --vel=5
```

`--confirm-motion` 이 없으면 촬영·판정과 첫 단계 계획만 출력하고 움직이지 않는다. 내려가려면 붙인다.

```sh
./build/packing_tool descend --slip-px=4 --vel=5 --confirm-motion
```

단계마다 이렇게 출력한다.

```
1단계  Z 264.3 mm  뚜껑 이동 0.62 px  LID_HELD  (정렬 dX 0.31 dY -0.44 px, 0.12 deg)
        Z 264.307 → 254.307 mm
```

| 판정 | 뜻 |
|---|---|
| `LID_HELD` | 뚜껑이 예상대로 움직인다. 다음 단계로 내려간다 |
| `STOP_LID_*` | 뚜껑이 걸렸거나 스티커를 놓쳤다 (아래 고정 카메라 표) |
| `SEATED` | 안착 높이에 닿았다. 다음은 뎁스로 틈·기울기를 재는 패킹 확인 |

정지하면 되돌리는 것은 사람이 한다: `./build/nudge_tool box-step-up --vel=5 --confirm-motion`.

안착 높이는 `lid_seat` 자세의 Z 를 쓴다(`--seat-pose`, 또는 `--seat-z` 로 직접). 한 단계는 `--step`(기본 10 mm, 최대 10 mm), 속도는 `--vel` 1~5 %, 단계 수는 `--max-steps`(기본 40)로 제한한다. 한 단계 뒤 `--settle-ms`(기본 300 ms) 동안 떨림이 잦아들기를 기다리고 촬영한다. `--show` 를 붙이면 하강 중 카메라 화면을 띄운다.

`--slip-px` 는 고정 카메라에서 보정 파일이 없을 때 시작 위치를 확인하는 데만 쓴다. **실측해서 넣는다.**

판정은 **한 단계에 한 프레임**으로 한다. 한 프레임만 넘어도 멈추므로(안전쪽), 임계값이 떨림보다 낮으면 헛정지가 난다. 떨림이 잦아들 시간은 `--settle-ms` 로 준다.

`box_approach` 의 수직 하강 경로 판단(기준 자세에서 XY 10 mm, 높이 2 mm, 각도 2° 안)은 `check_on_approach_path` 한 곳에 있고, 손으로 내리는 `nudge_tool box-step-*` 과 이 하강이 같은 범위를 쓴다.

## 손목 카메라로 집기부터 안착까지 (현재 방식)

손목 D435 는 한 번에 한쪽만 본다. 집기 전(`lid_approach`)에는 **뚜껑 스티커 2개만**, 뚜껑을 들고 박스 위(`box_approach`)에 가면 뚜껑은 화면 밖이고 **박스 스티커 2개만** 보인다. 그래서 정렬을 두 번에 나눈다.

1. **뚜껑에 맞춰 집는다** (`--target=lid`). 늘 뚜껑의 같은 자리를 집으므로 그리퍼 안 뚜껑 위치가 일정해진다. 고정 카메라에서 박스 위에서 맞추던 "그리퍼가 뚜껑을 물은 위치에 따라 22~26 mm 달라짐"을 집을 때 없앤다.
2. **박스에 맞춰 내려간다** (`--target=box`). 뚜껑은 1에서 일정하게 잡혔으므로 TCP 를 박스에만 맞추면 된다.

`.env` 에 `FR5_PACKING_CAMERA_MOUNT=wrist` 와 D435 컬러 장치 번호(`FR5_PACKING_CAMERA`)를 둔다. 스티커는 뚜껑·박스 각각 좌우 2개 그대로 쓴다. 기준·보정 파일은 대상마다 따로다.

| 대상 | 접근 자세 | 기준 파일 | 보정 파일 |
|---|---|---|---|
| `--target=lid` | `lid_approach` (`--lid-approach-pose`) | `packing_lid_reference.json` | `packing_lid_calibration.txt` |
| `--target=box` | `box_approach` (`--approach-pose`) | `packing_box_reference.json` | `packing_box_calibration.txt` |

D435 를 다른 PC 나 `realsense2_camera` 노드가 맡고 있어 이 PC 의 `/dev/video*` 로 열 수 없으면 ROS 압축 영상을 받는다: `--camera-topic=/camera/camera/color/image_raw/compressed` (또는 `.env` 의 `FR5_PACKING_CAMERA_TOPIC`). 실행한 셸의 `ROS_DOMAIN_ID` 로 받고, 기준 px 가 해상도에 묶이므로 `--width`·`--height`(1280×720)로 줄여서 쓴다. 하강 단계마다 부른 뒤 두 번째로 도착한 영상을 써서 로봇이 멈춘 뒤의 영상으로 판정한다. ROS(rclcpp·sensor_msgs) 없이 빌드하면 이 옵션은 오류를 낸다.

고정 카메라용 `packing_reference.json`·`packing_calibration.txt` 는 그대로 두고 쓰지 않는다 (스티커 4개용이라 손목에서 읽으면 거부한다).

### 보는 자세와 내려가는 자세

손목 카메라는 끼우는 자세(`box_approach`, `lid_approach`)에서 스티커 두 개를 한 화면에 못 본다. 그래서 스티커는 **보는 자세**(`box_scan`, `lid_scan`)에서 보고, 내려가는 것은 **접근 자세**에서 한다.

| 대상 | 보는 자세 | 접근 자세 |
|---|---|---|
| `--target=lid` | `lid_scan` (`--lid-scan-pose`) | `lid_approach` |
| `--target=box` | `box_scan` (`--scan-pose`) | `box_approach` |

- `reference`·`calibrate`·`align` 은 보는 자세에서 한다.
- `align` 은 보는 자세에서 스티커를 기준에 맞춘 뒤, 그때 옮긴 만큼(XY 평행 이동 + rz 회전, 보는 자세를 중심으로)을 접근 자세에 적용한 자리로 **관절 이동**한다(`transfer_alignment`). 대상이 기준 때보다 그만큼 옮겨져 있다는 뜻이기 때문이다. 관절 이동이라 TCP 경로는 직선이 아니다. 한 관절이 `--max-joint-delta`(150°)보다 많이 돌아야 하면 움직이지 않는다.
- 박스는 옮긴 자리를 `packing_box_aligned.txt` 에 남긴다. `descend` 는 그 자리에 그대로 있는지(`--align-tol-mm`·`--align-tol-deg`)와 정렬한 지 `--aligned-max-age-s`(600 초) 안인지로 시작을 확인한다. 접근 자세에서는 박스 스티커 두 개를 카메라로 확인할 수 없기 때문이다.
- `--scan-pose=` 처럼 비우면 예전처럼 접근 자세에서 본다.

> **보는 자세를 쓰면 하강 중에는 토크만 본다.** 뚜껑을 쥐고 `box_approach` 에 오면 쥔 뚜껑이 화면 가운데(x 약 220~880 px)를 가려 박스 스티커가 하나도 보이지 않는다 (2026-11-30 확인. 빈손이면 덮개 위 스티커 하나가 보이지만 바로 그 자리가 가려진다). 그래서 처음부터 `BOX_HIDDEN` 으로 카메라 감시를 끄고 관절 토크로만 판정한다.

### 처음 한 번: 기준과 보정

**접근 자세와 기준은 대상을 같은 자리에 둔 채 잡는다.** 접근 자세를 티칭한 뒤 대상을 건드리지 않고 보는 자세로 가서 기준을 잡는다. `align` 은 "기준 때보다 대상이 얼마나 옮겨졌나"만 재므로, 둘 사이에 대상이 움직이면 그만큼 어긋난다.

```sh
# 뚜껑: 뚜껑을 lid_grasp 로 바르게 집었다 놓은 뒤 lid_approach 를 티칭하고(그대로 수직으로 내려가면 집히는 자리),
./build/pose_tool goto lid_scan --vel=20 --confirm-motion
./build/packing_tool reference --target=lid          # 뚜껑 왼쪽·오른쪽 클릭 → R
./build/packing_tool calibrate --target=lid --vel=5 --confirm-motion

# 박스: 뚜껑을 박스에 실제로 끼운 채 그리퍼를 닫고 수직으로 올라와 box_approach 를 티칭한 뒤,
./build/pose_tool goto box_scan --vel=20 --confirm-motion
./build/packing_tool reference --target=box          # 박스 왼쪽·오른쪽 클릭 → R
./build/packing_tool calibrate --target=box --vel=5 --confirm-motion
```

손목 카메라는 회전을 그대로(1:1) 보므로 `align` 은 손목에서 늘 회전(rz)도 맞춘다 (`--align-rz` 를 따로 줄 필요 없다).

### 매번

```sh
./build/pose_tool goto lid_scan --vel=20 --confirm-motion
./build/gripper_tool move 100 --vel=50 --force=30 --confirm-motion
./build/packing_tool align --target=lid --vel=5 --show --confirm-motion   # lid_scan 에서 맞추고 옮긴 lid_approach 로 간다
./build/nudge_tool to --az=<lid_grasp 의 z> --min-z=-50 --vel=15 --confirm-motion   # align 이 끝에 정확한 명령을 출력한다. to 는 기본으로 z 0 아래로 가지 않는다
./build/gripper_tool move 5 --vel=50 --force=30 --confirm-motion          # "물체 잡음" 확인
./build/nudge_tool to --az=<lid_approach 의 z> --vel=15 --confirm-motion  # 수직 상승
./build/pose_tool goto box_scan --vel=20 --confirm-motion
./build/packing_tool align --target=box --vel=5 --show --confirm-motion   # box_scan 에서 맞추고 옮긴 box_approach 로 간다
./build/packing_tool descend --vel=5 --step=5 --show --confirm-motion
./build/gripper_tool move 100 --vel=50 --force=30 --confirm-motion
```

**뚜껑에 맞춘 뒤 `pose_tool goto lid_grasp` 로 내려가지 않는다.** 티칭한 XY 로 돌아가 정렬이 지워진다. XY·회전을 그대로 두고 높이만 바꾼다(`nudge_tool to --az`).

### 덮은 뒤 확인 (closure)

안착한 뒤 그리퍼를 열고 `box_approach` 높이로 수직으로 올라와서, 컬러에 정렬된 뎁스(`--depth-topic`, 기본 `/camera/camera/aligned_depth_to_color/image_raw`)로 뚜껑 윗면 평면을 맞춘다. **제대로 덮였을 때** 같은 자세에서 잡은 기준 평면과 견주어

- **틈(gap_mm)**: 기준 평면에서 떨어진 거리(중앙값)의 절댓값. 떠 있으면 +, 뚜껑이 빠져 박스 안이 보이면 - 쪽으로 커진다 (출력에 방향을 함께 찍는다).
- **기울기(tilt_deg)**: 두 평면 사이 각도.

를 내고 `assess_closure`(틈 5 mm, 기울기 4° 이하면 `KIT_READY`, 아니면 `RETRY_CLOSURE`, `--closure-retry` 를 주면 `PACK_FAILED`, 못 재면 `HOLD_CLOSURE_CHECK`)로 판정한다. 수평면은 로봇이 XY 로 옮기거나 수직축으로 돌아도 카메라에서 같은 평면으로 보이므로 `align` 이 옮긴 자리에서도 된다. 대신 높이(±2 mm)와 rx·ry(±0.5°)는 기준과 같아야 한다 — 몸이 기울면 그만큼 기울기로 잡힌다.

```sh
# 처음 한 번: 제대로 덮인 상태에서 box_approach 높이로 올라와, 뚜껑 윗면만 드래그로 고른다
./build/packing_tool closure-reference --target=box     # 기준: packing_closure_reference.txt
# 매번: 안착 → 그리퍼 열기 → box_approach 높이로 수직 상승 뒤
./build/packing_tool closure --target=box --ros         # KIT_READY 면 종료 코드 0
```

`--ros` 를 주면 `/packing/report` 로 `{"phase":"CLOSURE","state":"KIT_READY","gap_mm":3.2,"tilt_deg":1.1,...}` 를 보낸다 (안 잰 칸은 null). `descend --ros` 는 하강이 끝나면 `{"phase":"DESCEND","state":"SEATED"}` 도 보낸다. `glr_interfaces` 없이 빌드해도 `/packing/report` 는 나가고, `/packing_status` 만 빠진다. 도구는 보내자마자 끝나므로 구독자가 붙기를 최대 2 초 기다렸다가 끝내고, 늦게 붙은 구독자도 마지막 값을 받도록 `transient_local` 로 보낸다.

### 손목 카메라 하강 판정

손목 카메라로는 하강 중 뚜껑이 안 보인다. 그래서 두 가지를 함께 보고, 하나라도 걸리면 멈춘다.

- **박스 스티커**: 박스는 가만히 있어야 한다. 카메라가 내려가면 박스 좌우 스티커는 화면에서 예상한 만큼 벌어진다. 뚜껑이 벽에 걸려 **박스가 밀리거나 기울면** 이 예상에서 벗어난다. 원근 때문에 내려갈수록 이동이 커지므로 예상은 지난 단계의 이동으로 잡는다(`expect_from_last_step`).
- **관절 토크**: 뚜껑이 걸려 **그리퍼 안에서 밀리면** 박스는 그대로라 카메라로는 안 보인다. 대신 팔이 눌려 관절 토크가 튄다. 단계마다 떨림이 잦아든 뒤 6축 토크를 `--torque-samples`(10)번 읽어 평균 내고, 한 단계 변화와 시작부터의 변화를 본다.

| 판정 | 뜻 | 한도 |
|---|---|---|
| `BOX_HELD` | 박스가 예상대로 보이고 토크도 정상. 다음 단계로 내려간다 | |
| `STOP_BOX_SKEW` · `STOP_BOX_TILT` | 박스 좌우가 다르게 움직이거나 돌았다 (밀림·기울어짐) | `--skew-px`, `--tilt-deg`, `--tilt-total-deg` |
| `STOP_BOX_STALLED` · `STOP_BOX_SLIP` | 박스가 예상보다 덜·더 움직였다 | `--min-follow`, `--max-follow` |
| `STOP_BOX_LOST` | 박스 스티커를 놓쳤다 | |
| `BOX_HIDDEN` | 안착 위 `--blind-mm` 안에서 박스가 가려졌다. 그 뒤로는 토크로만 본다 | `--blind-mm` (기본 0 = 끔) |
| `STOP_TORQUE_STEP` | 한 단계에 관절 토크가 크게 바뀌었다 | `--torque-step-nm` 0.3 |
| `STOP_TORQUE_TOTAL` | 시작부터 관절 토크가 크게 바뀌었다 | `--torque-total-nm` 0.6 |
| `STOP_TORQUE_UNREAD` | 토크를 못 읽었다 | |

**토크 한도와 `--blind-mm` 은 실측해서 넣는다.** 토크 기본값(0.3 / 0.6 N·m)은 2026-11-30 실측에서 정했다: 뚜껑을 쥐고 `box_approach`(z 279.8)에서 `lid_seat`(z 144.8)까지 내려갈 때 한 단계 최대 0.17, 처음부터 최대 0.12 N·m 였다 (공중 구간 0.07 / 0.12). 뚜껑이 가볍게 들어가 끼워지는 구간에서도 거의 늘지 않았다. **걸렸을 때 이 한도에서 멈추는지는 아직 시험하지 않았다.** 단계마다 `[토크 J2 0.41 N·m, 처음부터 1.20 N·m]` 처럼 찍히고, 끝나거나 멈출 때 최대값을 찍는다. 뚜껑 없이(또는 박스 없이 허공에서) 한 번 내려 보고 그 최대값보다 넉넉히 크게, 뚜껑이 끼워지는 마지막 몇 mm 의 마찰도 넘지 않게 잡는다. 박스 스티커가 가려지기 시작하는 높이를 보고 `--blind-mm` 을 그보다 조금 크게 잡는다. 가려지기 시작할 때 스티커 중심이 밀려 `STOP_BOX_SKEW` 가 먼저 날 수 있으니, 그런 높이도 `--blind-mm` 안에 넣는다.

## 고정 카메라로 집기부터 안착까지

`.env` 에 `FR5_PACKING_CAMERA_MOUNT=fixed` 를 두면 이 방식이다. 손목 카메라를 쓰기 전의 방식이고, 리모 앞의 고정 웹캠(ABKO APC930, `.env` 의 `FR5_PACKING_CAMERA`) 한 대로 뚜껑과 박스 스티커 4개를 함께 본다. 카메라는 V4L2·MJPG 1280×720(`.env` 의 `FR5_PACKING_WIDTH`·`HEIGHT`)으로 연다. 기본 백엔드는 2592×1944 로 열려 2.5 fps, 압축 없는 1280×720 은 10 fps 라 MJPG 로 연다(30 fps). 640×480 보다 mm 당 px 가 두 배라 정렬 잡음이 절반이다. px 한도(`FR5_PACKING_SLIP_PX` 16, `FR5_PACKING_SKEW_PX` 8)는 해상도에 비례해 잡는다. 해상도를 바꾸면 기준과 보정 파일은 px 로 저장돼 있으므로 둘 다 다시 잡는다.

```sh
./build/pose_tool goto lid_approach --vel=20 --confirm-motion    # lid_grasp 바로 위 200 mm
./build/gripper_tool move 100 --vel=50 --force=30 --confirm-motion
./build/pose_tool goto lid_grasp --vel=15 --confirm-motion
./build/gripper_tool move 5 --vel=50 --force=30 --confirm-motion   # "물체 잡음" 확인
./build/nudge_tool to --az=160 --vel=15 --confirm-motion           # lid_approach 높이로 수직 상승
./build/pose_tool goto box_approach --vel=20 --confirm-motion
./build/packing_tool align --vel=5 --show --confirm-motion         # XY 보정
./build/packing_tool descend --vel=5 --step=5 --show --confirm-motion
./build/gripper_tool move 100 --vel=50 --force=30 --confirm-motion
./build/nudge_tool to --az=264.3 --vel=15 --confirm-motion
```

### 기준(reference)은 실제로 끼운 자리에서 잡는다

기준은 "이게 맞는 자리"라는 정답이다. 눈대중으로 맞춘 기준은 수 mm·2° 쯤 틀려 그대로 하강 오차가 된다. 뚜껑을 박스에 실제로 끼운 뒤 그리퍼를 닫은 채 `box_approach` 높이로 **수직으로만** 올려 `reference` 의 `R` 을 누른다. `R` 은 15장(`--measure-frames`)의 중앙값을 저장한다. 한 장의 각도는 ±0.3° 흔들린다. 고정 카메라에서는 높이마다 뚜껑과 박스의 화면 관계가 달라지므로 기준·`align` 은 항상 `box_approach` 높이에서 한다.

### XY 보정 (`calibrate`, `align`)

그리퍼는 뚜껑의 긴 방향 위치를 잡아 주지 않아서, 놓인 자리에 따라 박스에 맞는 로봇 위치가 수십 mm 달라진다(실측 22~26 mm). `align` 이 뚜껑·박스 스티커의 상대 위치로 이것을 맞춘다.

- `calibrate`: `box_approach` 에서 X·Y ±8 mm, rz ±1.5° 를 차례로 움직여 정렬 오차(px)의 변화를 재고, px→mm 보정 행렬을 `packing_calibration.txt` 에 저장한다. 카메라를 옮기면 다시 잰다. 1280×720 실측 감도는 Y 2.97 px/mm(화면 좌우), X 1.23 px/mm(카메라 앞뒤), rz 0.42°/° 다.
- `align`: 오차를 재서 보정량만큼 옮기고 다시 잰다. 0.5 mm(`--align-tol-mm`) 안에 들 때까지 최대 5회 반복한다. 범위는 `box_approach` 에서 XY 30 mm, 8°(`--align-max-mm`·`--align-max-deg`)이고, 넘으면 움직이지 않는다.
- **회전은 기본으로 보정하지 않는다.** 고정 카메라는 회전을 0.4배로만 보여서 측정 오차가 보정에서 2.5배가 된다. 회전은 `box_approach` 의 rz 를 쓰고, 카메라로도 보정하려면 `--align-rz` 를 붙인다.

### 고정 카메라 하강 판정

카메라가 고정이라 뚜껑은 화면에서 내려가는 것이 정상이다. 그래서 "뚜껑 양쪽 스티커가 로봇을 따라 예상만큼, 같은 모양으로 내려오는가"를 본다(`FollowMonitor`). 예상 이동은 지금까지의 전체 이동으로 매 단계 다시 구하므로 원근 때문에 비율이 천천히 줄어드는 것을 따라간다.

| 판정 | 뜻 | 한도 |
|---|---|---|
| `STOP_LID_SKEW` | 좌우 스티커가 예상에서 서로 다르게 벗어남 (한쪽이 걸림) | `--skew-px` 4 |
| `STOP_LID_TILT` | 한 단계에 뚜껑 선이 돎 / 처음부터 누적으로 돎 | `--tilt-deg` 1, `--tilt-total-deg` 5 |
| `STOP_LID_STALLED` | 로봇만큼 안 내려옴 또는 들림 | `--min-follow` 0.5 |
| `STOP_LID_SLIP` | 로봇보다 훨씬 많이 내려옴 (빠짐) | `--max-follow` 1.8 |

시작할 때는 보정 파일이 있으면 박스와 정렬됐는지(0.5 mm) 보고, 하강 중에는 시작 자세의 XY 2 mm·0.5° 안에서 수직으로만 내려간다. 판정은 단계 사이에만 하고 단계마다 멈춰 찍는 시간이 대부분이라, 안착 높이 위 30 mm(`--fine-zone-mm`)까지는 10 mm(`--coarse-step`), 그 아래는 `--step` 5 mm 로 내려간다(약 18단계).

### 시연 조건

회전은 보정하지 않으므로 박스 위치와 뚜껑을 놓는 자리·방향을 고정한다(테이프 표시). 박스가 돌아가 있거나 뚜껑이 그리퍼 안에서 1.5° 넘게 돌아간 채 잡히면 박스 입구에서 한쪽이 닿고, 판정이 그때 멈춘다. 이 조건에서 1280×720 으로 연속 성공을 확인했다.

### 스티커

- 뚜껑·박스 각각 좌우 끝에 1~2 cm 의 진한 단색 스티커를 붙인다. 가는 테이프 선은 프레임마다 끊겨 위치가 7 px 씩 튄다.
- 같은 색의 작은 덩어리(스티커 면적의 절반 미만)는 후보에서 뺀다. 뚜껑 좌우는 같은 색이라, 다시 찾을 때는 원래 자리에 확실히 가까운 쪽을 고른다.
- 박스 스티커가 하강 끝(뚜껑이 박스에 들어갈 때)에 가려져도 하강 판정은 뚜껑 스티커만 쓴다.

### 박스가 여러 개일 때

기준·접근 자세·안착 자세는 박스마다 따로 둔다: `--reference-file`, `--approach-pose`, `--seat-pose`, 필요하면 `--calibration-file`.

## 박스 위에서 10 mm 하강 시험 (손으로 한 단계씩)

Ubuntu의 `ros/manipulator`에서 기존 Fairino SDK 빌드 설정으로 `cmake --build build --target nudge_tool`을 실행한다. 뚜껑을 든 상태에서 `box_approach`에 정지한 뒤, 작업 좌표계 0에서 현장 확인한 하강 하한을 `--box-min-z`에 넣는다. 공구 2번과 작업 0번이 적용돼 있어야 한다.

```sh
read -r -p '확인한 하강 하한 Z (mm): ' box_min_z
./build/nudge_tool box-step-down --box-min-z="$box_min_z" --vel=5
```

예상 현재 Z와 다음 목표 Z를 확인한다. 이동할 때만 같은 명령 끝에 `--confirm-motion`을 붙인다. 실행 한 번에 현재 자세의 XY와 회전을 유지하며 Z를 10 mm 내린다. 각 단계에서 정지하므로 다음 실행 전에 뚜껑과 박스 사이의 간격을 확인한다. 이 시험은 저장된 `box_approach`의 수직 경로를 대상으로 한다.

하강 중 위치가 어긋나면 `./build/nudge_tool box-step-up --vel=5 --confirm-motion`으로 한 번에 최대 10 mm씩 접근 높이까지 돌아온다. 그 높이에서 아래처럼 XY 목표를 출력한다. 이동하려면 같은 명령에 `--confirm-motion`을 붙인다.

```sh
./build/nudge_tool box-step-xy --dx=1 --dy=0 --vel=5
./build/nudge_tool box-step-xy --dx=0 --dy=-1 --vel=5
```

XY 보정의 합성 이동량과 기준점에서의 누적 편차는 각각 10 mm 이내다. 보정 뒤 하강을 재개하면 수정된 XY를 유지한다.

## 코드 구성

| 파일 | 역할 | 필요한 것 |
|---|---|---|
| `packing_logic` | 정렬 판단(`AlignmentGate`), 보정 행렬 계산(`correction_from_sensitivity`), 하강 단계 계산(`plan_descent_step`), 경로 확인(`check_on_approach_path`), 하강 감시(`FollowMonitor` 고정: 뚜껑, 손목: 박스 · `TorqueMonitor` 손목 관절 토크 · `SlipMonitor` 고정 시작 위치), 닫힘 판정(`assess_closure`), 기준 파일 읽고 쓰기 | 없음 |
| `packing_tracker` | 스티커 추적: 4개(고정, 뚜껑·박스) 또는 2개(손목, 한쪽). 미리보기와 `packing_tool` 이 같이 쓴다 | OpenCV |
| `packing_alignment_preview` | 기준 확인, 정렬 오차·보정량·뚜껑 이동 px 표시 | OpenCV |
| `packing_tool` | 기준 저장(`reference`), 보정 측정(`calibrate`), XY 보정(`align`), 하강·촬영·판정(`descend`) | OpenCV + Fairino SDK |

깊이 측정과 ROS 발행은 별도 연결이 필요하다.

## Ubuntu에서 빌드

### 로봇까지 (`packing_tool`, `nudge_tool`)

`ros/manipulator` 의 기존 SDK 빌드가 패킹 도구까지 함께 만든다. OpenCV 개발 패키지(`libopencv-dev`)가 필요하다.

```sh
cmake -S ros/manipulator -B build -DFAIRINO_SDK_DIR=<libfairino 폴더>
cmake --build build
```

판정·기준 파일·스티커 2개 추적은 로봇과 카메라 없이 시험한다: `cmake --build build --target packing_test && ./build/packing_test` (또는 `ctest --test-dir build`).

OpenCV 가 없는 PC 에서는 `-DBUILD_PACKING_PREVIEW=OFF` 를 더한다. 카메라가 필요한 `packing_tool` 과 `packing_alignment_preview` 가 빠지고 나머지는 그대로 빌드된다.

### 카메라만 (`packing_alignment_preview`)

SDK 없이 미리보기만 빌드한다. C++17 컴파일러, CMake, OpenCV 개발 패키지가 필요하다. 저장소 루트에서 실행한다.

```sh
cmake -S ros/manipulator/src/packing -B build/packing
cmake --build build/packing
./build/packing/packing_alignment_preview --camera 0
```

기준 파일이 있으면 자동으로 불러오고, 없으면 스티커를 박스 왼쪽·오른쪽, 뚜껑 왼쪽·오른쪽 순으로 클릭한다. 정상 정렬 자세에서 `R` 로 기준을 잡아 파일에 저장하고, `C` 로 화면을 비우거나(파일은 그대로) `Q` 로 종료한다. 보정값이 없으면 픽셀·각도 오차와 `HOLD_CALIBRATION`을 표시한다.

`--calibration XX XY YX YY YAW_GAIN TOL_MM TOL_DEG MAX_MM MAX_DEG`에는 최종 카메라 위치에서 실측한 값을 넣는다. 앞의 네 값은 영상 오차에서 **보정 명령**을 계산하는 부호가 포함된 2×2 행렬(mm/px)이다. 허용 오차와 최대 보정량은 실물 끼움 여유에 맞춰 검증한다.

카메라 없이 판정 라이브러리만 빌드하려면 CMake 구성 시 `-DBUILD_PACKING_PREVIEW=OFF`를 추가한다. `assess_closure`는 배치 후 실측한 틈(mm)과 기울기(°)를 입력받는다. 틈 5mm 이하, 절대 기울기 4° 이하에서 `KIT_READY`를 반환한다.

## ROS 2 로 내보내기

`packing_tool descend --ros` 를 주면 단계마다 진행 상태를 발행한다. 화면에 찍는 것과 같은 값이라 따로 재지 않는다.

| 토픽 | 메시지 | 받는 쪽 |
|---|---|---|
| `/packing_status` | `glr_interfaces/PackingStatus` | 상태 머신 (로봇이 판단에 씀) |
| `/packing/report` | `std_msgs/String` (JSON) | Unity·대시보드 (보여 주기만) |

**두 갈래인 이유**: Unity 는 커스텀 메시지를 받지 못한다. 생성된 C# 메시지가 한 개도 없고 지금 구독하는 것은 전부 표준 메시지다. 그래서 로봇이 쓰는 값은 커스텀 메시지로, 화면에 띄우는 값은 JSON 을 `std_msgs/String` 에 실어 보낸다 — `/twin/metrics` 가 같은 이유로 쓰는 방식이다.

**안 잰 값은 `null`(메시지에서는 NaN) 로 보낸다.** 0 으로 보내면 "틈 0 mm" 처럼 정상으로 보인다. 받는 쪽도 그렇게 읽어야 한다. 특히 Unity 의 `JsonUtility` 는 `null` 을 숫자 칸에 넣지 못하고 0 으로 만들므로, `/packing/report` 를 읽을 때는 손으로 쓴 파서가 필요하다 (`TwinMetricsJson.cs` 가 같은 이유로 손으로 쓰여 있다).

ROS 가 없는 PC 에서는 `rclcpp` 를 못 찾아 발행이 빠진 채로 빌드된다. `--ros` 를 줘도 아무 일도 일어나지 않는다. 빌드할 때 CMake 가 어느 쪽인지 알려 준다.

`CLOSURE` 단계(`gap_mm`, `tilt_deg` → `KIT_READY`)는 **아직 발행하지 않는다.** 틈과 기울기를 재는 부분이 미구현이라 `assess_closure` 를 부르는 곳이 없다. 메시지와 JSON 에는 자리를 만들어 두었으니, 측정이 붙으면 `phase = "CLOSURE"` 로 같은 통로에 실으면 된다.
