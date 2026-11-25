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

`packing_reference.json` 에 스티커 4개의 px·HSV, 기준 상대 자세, 스티커 간격, 그리고 **기준을 잡은 TCP** 를 저장한다. 다시 켜면 자동으로 불러오므로 스티커를 다시 클릭하지 않는다. 경로는 `--reference-file`(미리보기는 `--reference`) 또는 환경 변수 `FR5_PACKING_REFERENCE` 로 바꾼다.

기준 px 는 **그 TCP 에서만** 뜻이 있다. 그래서 `packing_tool descend` 는 현재 TCP 가 기준 TCP 에서 `--reference-tol-mm`(기본 10 mm) 보다 멀면 거부한다.

로봇을 연결한 채 기준을 잡는다. 미리보기(`packing_alignment_preview`)로 잡은 기준에는 TCP 가 없어서 하강이 거부한다.

```sh
./build/packing_tool reference
```

박스 왼쪽·오른쪽, 뚜껑 왼쪽·오른쪽 순으로 스티커를 클릭하고, 뚜껑이 바르게 끼워진 자세에서 `R` 을 누른다. `C` 로 다시 찍고, `Q` 로 저장 없이 끝낸다.

## 하강 · 촬영 · 밀림 판정

`packing_tool descend` 가 세 가지를 한 흐름으로 돌린다. 한 단계 내려갈 때마다 촬영하고 판정한다.

**밀림 감시의 원리**: 카메라가 손목에 달려 뚜껑과 같이 내려가므로, 뚜껑이 제대로 눌리고 있으면 **뚜껑 스티커는 화면에서 같은 px 에 머문다.** px 가 움직이면 뚜껑이 박스 벽에 걸린 것이므로 정지한다. 판정은 **px 만으로** 하므로 카메라-플랜지 변환이나 자코비안이 필요 없다. **스티커를 놓쳐도 정지한다** — 안 보이는 뚜껑은 끼워지는 중이 아니다(검출 실패를 안전쪽으로 처리).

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
| `LID_HELD` | 뚜껑이 화면에서 고정돼 있다. 다음 단계로 내려간다 |
| `STOP_LID_SLIP` | 뚜껑 이동이 `--slip-px` 를 넘었다. 뚜껑이 걸렸다 |
| `STOP_LID_LOST` | 뚜껑 스티커를 놓쳤다 |
| `SEATED` | 안착 높이에 닿았다. 다음은 뎁스로 틈·기울기를 재는 패킹 확인 |

정지하면 되돌리는 것은 사람이 한다: `./build/nudge_tool box-step-up --vel=5 --confirm-motion`.

안착 높이는 `lid_seat` 자세의 Z 를 쓴다(`--seat-pose`, 또는 `--seat-z` 로 직접). 한 단계는 `--step`(기본 10 mm, 최대 10 mm), 속도는 `--vel` 1~5 %, 단계 수는 `--max-steps`(기본 40)로 제한한다. 한 단계 뒤 `--settle-ms`(기본 300 ms) 동안 떨림이 잦아들기를 기다리고 촬영한다. `--show` 를 붙이면 하강 중 카메라 화면을 띄운다.

`--slip-px` 는 **실측해서 넣는다.** 기본값 4 px 은 자리를 잡아 둔 값이고 검증한 값이 아니다. 미리보기를 띄워 뚜껑이 제대로 눌리는 동안의 `lid travel` 을 읽고, 그 떨림보다 큰 값으로 잡는다. 정지했을 때 출력하는 "최대 N px" 도 같은 용도로 쓴다.

판정은 **한 단계에 한 프레임**으로 한다. 한 프레임만 넘어도 멈추므로(안전쪽), 임계값이 떨림보다 낮으면 헛정지가 난다. 떨림이 잦아들 시간은 `--settle-ms` 로 준다.

`box_approach` 의 수직 하강 경로 판단(기준 자세에서 XY 10 mm, 높이 2 mm, 각도 2° 안)은 `check_on_approach_path` 한 곳에 있고, 손으로 내리는 `nudge_tool box-step-*` 과 이 하강이 같은 범위를 쓴다.

**아직 하지 않은 것**: XY 자동 보정. `AlignmentGate` 는 px 오차를 mm 보정량으로 바꾸지만, 그 변환 행렬(`--calibration`)을 최종 카메라 위치에서 실측하지 않았다. 그래서 지금 XY 정렬은 미리보기를 보며 `nudge_tool box-step-xy` 로 사람이 맞춘다. `box_approach` 자코비안 실측은 XY 자동 보정을 할 때 꺼낸다.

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
| `packing_logic` | 정렬 판단(`AlignmentGate`), 하강 단계 계산(`plan_descent_step`), 경로 확인(`check_on_approach_path`), 밀림 감시(`SlipMonitor`), 닫힘 판정(`assess_closure`), 기준 파일 읽고 쓰기 | 없음 |
| `packing_tracker` | 스티커 4개 추적. 미리보기와 `packing_tool` 이 같이 쓴다 | OpenCV |
| `packing_alignment_preview` | 기준 확인, 정렬 오차·보정량·뚜껑 이동 px 표시 | OpenCV |
| `packing_tool` | 기준 저장(`reference`), 하강·촬영·판정(`descend`) | OpenCV + Fairino SDK |

깊이 측정과 ROS 발행은 별도 연결이 필요하다.

## Ubuntu에서 빌드

### 로봇까지 (`packing_tool`, `nudge_tool`)

`ros/manipulator` 의 기존 SDK 빌드가 패킹 도구까지 함께 만든다. OpenCV 개발 패키지(`libopencv-dev`)가 필요하다.

```sh
cmake -S ros/manipulator -B build -DFAIRINO_SDK_DIR=<libfairino 폴더>
cmake --build build
```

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

카메라 없이 판정 라이브러리만 빌드하려면 CMake 구성 시 `-DBUILD_PACKING_PREVIEW=OFF`를 추가한다. `assess_closure`는 배치 후 실측한 틈(mm)과 기울기(°)를 입력받는다. 틈 5mm 이하, 절대 기울기 3° 이하에서 `KIT_READY`를 반환한다.
