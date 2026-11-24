# FR5 패킹 정렬

## 접근 목표

`lid_approach`는 공구 좌표계 2번, 작업 좌표계 0번에서 `scan_lid`(`test5`)의 Z를 200 mm 높인 TCP 목표다.

| 목표 | X (mm) | Y (mm) | Z (mm) | Rx (°) | Ry (°) | Rz (°) |
|---|---:|---:|---:|---:|---:|---:|
| `lid_approach` | 671.697 | -559.829 | 390.969 | -178.142 | 10.591 | 152.342 |

실물 도달 가능 여부와 관절값을 확인한 뒤 티칭 자세 파일에 등록한다.

`plan_placement`는 박스 위의 현재 TCP 자세(첫 기준은 `box_approach`)와 최신 정렬 판단을 입력받는다. 보정이 필요하면 높이를 유지한 XY·yaw 목표를 반환한다. 보정 후 새 영상에서 정렬이 확인되면, 보정된 실제 TCP 자세와 티칭한 `lid_seat`의 Z로 수직 하강 목표를 계산한다. 검출이 불안정하거나 안착 Z가 없으면 하강 목표를 반환하지 않는다. 이 함수는 목표 계산용이다.

`packing_logic`는 스티커의 상대 위치 오차를 FR5의 XY·yaw 보정량으로 변환하고, 닫힘 검사 결과를 판정한다. `packing_alignment_preview`는 OpenCV로 컬러 영상을 받아 네 스티커를 추적한다. 실물 이동과 깊이 측정, ROS 발행은 별도 연결이 필요하다.

## Ubuntu에서 미리보기 빌드

C++17 컴파일러, CMake, OpenCV 개발 패키지(Ubuntu의 `libopencv-dev`)가 필요하다. 저장소 루트에서 실행한다.

```sh
cmake -S ros/manipulator/src/packing -B build/packing
cmake --build build/packing
./build/packing/packing_alignment_preview --camera 0
```

박스 왼쪽·오른쪽, 뚜껑 왼쪽·오른쪽 순으로 스티커를 클릭한다. 정상 정렬 자세에서 `R`로 기준을 잡고, `C`로 재설정하거나 `Q`로 종료한다. 보정값이 없으면 픽셀·각도 오차와 `HOLD_CALIBRATION`을 표시한다.

`--calibration XX XY YX YY YAW_GAIN TOL_MM TOL_DEG MAX_MM MAX_DEG`에는 최종 카메라 위치에서 실측한 값을 넣는다. 앞의 네 값은 영상 오차에서 **보정 명령**을 계산하는 부호가 포함된 2×2 행렬(mm/px)이다. 허용 오차와 최대 보정량은 실물 끼움 여유에 맞춰 검증한다.

카메라 없이 판정 라이브러리만 빌드하려면 CMake 구성 시 `-DBUILD_PACKING_PREVIEW=OFF`를 추가한다. `assess_closure`는 배치 후 실측한 틈(mm)과 기울기(°)를 입력받는다. 틈 5mm 이하, 절대 기울기 3° 이하에서 `KIT_READY`를 반환한다.
