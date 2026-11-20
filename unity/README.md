# Unity 시뮬레이션 (PC 1)

Unity 6 (6000.6.0f1) · URP 프로젝트입니다. 실물 없이 주행·인식·매니퓰레이터·상태 머신을
검증하고, Unity가 발행하는 토픽 이름을 실물과 똑같이 맞춥니다 (계획안 7장).

프로젝트 폴더: `Packing_MediaPipe/`

| 경로 | 내용 |
| --- | --- |
| `Assets/ToyFactory/Scripts/` | 런타임 C# — ROS 토픽 상수, LIMO 주행·카메라 발행 |
| `Assets/ToyFactory/Editor/` | 에디터 도구 — 테이블 만들기, LIMO 들여오기, URDF 진단·복구 |
| `Assets/ToyFactory/URDF/fr5/` | FR5 매니퓰레이터 URDF (SolidWorks 내보내기 + STL) |
| `Assets/ToyFactory/URDF/limo/` | LIMO URDF (실측 치수를 기본 도형으로 옮긴 모델) |
| `Assets/ToyFactory/Textures/Markers/` | ArUco 마커 텍스처 (ID 1·2·4) |
| `Assets/Scenes/SampleScene.unity` | 작업대·FR5·주행 라인을 배치한 기본 씬 |

`Library/`, `Temp/`, `Logs/`, `UserSettings/`, `*.csproj`, `*.sln` 은 git 제외입니다
(CONVENTIONS 5.1). 에셋을 추가·이동할 때는 `.meta` 파일을 반드시 같이 커밋합니다.

## 처음 한 번: ROS 연결 설정

1. **Robotics → ROS Settings** 를 엽니다.
2. `Protocol` 을 **ROS2** 로 바꿉니다. (`ROS2` 스크립팅 심볼이 추가되고, 메시지의
   `std_msgs/Header` 가 ROS 2 모양으로 컴파일됩니다. 기본값은 ROS1 입니다.)
3. `ROS IP Address` 를 ROS-TCP-Endpoint 가 도는 **PC 2 주소**로, 포트는 기본값
   `10000` 으로 둡니다. 주소는 소스에 적지 않고 이 설정에만 둡니다 (CONVENTIONS 5.2).
4. PC 2 에서 엔드포인트를 띄웁니다.

   ```bash
   ros2 run ros_tcp_endpoint default_server_endpoint --ros-args -p ROS_IP:=0.0.0.0
   ```

씬에 `ROSConnection` 오브젝트가 없으면 실행할 때 자동으로 만들어집니다.

## LIMO 들여오기

메뉴 **ToyFactory → LIMO 들여오기** 창에서 두 가지 길 중 하나를 씁니다.

### 1. URDF 로 들여오기 (계획안이 정한 길)

1. Project 창에서 `Assets/ToyFactory/URDF/limo/limo.urdf` 를 오른쪽 클릭 →
   **Import Robot from Selected URDF file**.
2. Import 창에서 축은 `Y axis` 로 둡니다 (Unity 기본).
3. 씬에 생긴 `limo` 로봇을 고른 뒤, LIMO 들여오기 창의 **선택한 LIMO 에 ROS 붙이기** 를 누릅니다.

URDF 는 메시 없이 박스·원기둥만 쓰므로 STL·DAE 를 따로 넣거나 재질을 다시 이어 줄 일이
없습니다. 치수는 실측값입니다.

| 항목 | 값 |
| --- | --- |
| 본체 | 322 × 200 × 90 mm (바닥에서 55~145 mm) |
| 바퀴 | 지름 90 mm, 폭 45 mm, 축간 200 mm, 좌우 175 mm |
| 적재함 윗면 | 바닥에서 157 mm — 키트박스가 놓이는 면 |
| 앞 카메라 | 앞 155 mm, 높이 155 mm, 20° 아래 (라인과 마커를 함께 봄) |

### 2. 기본 도형으로 만들기

URDF 를 아직 안 불러왔거나 빠르게 한 대 더 놓고 싶을 때 씁니다. 같은 치수·같은 링크
이름(`base_link`, `front_left_wheel_link`, …, `cargo_link`, `camera_link`)으로 만들어서,
ROS 붙이기가 URDF 로 불러온 로봇과 똑같이 동작합니다. 놓을 위치와 바라보는 방향을
창에서 정할 수 있습니다.

## LIMO 주행 확인

`LimoDriver` 가 `/cmd_vel` (geometry_msgs/Twist) 을 받아 움직입니다. 계획안 7장대로
처음에는 바퀴 물리 없이 속도만 적용하고, 바퀴는 보기용으로만 굴립니다.

- `linear.x` → 앞뒤 (m/s), `angular.z` → 좌회전이 + (rad/s)
- `0.5초` 동안 새 명령이 없으면 멈춥니다 (계획안 9장 입력 끊김). Inspector 에서 바꿉니다.
- 뿌리에 `ArticulationBody` 가 있으면 `TeleportRoot` 로 옮겨 물리와 싸우지 않습니다.

Play 를 누른 뒤 PC 2 에서 이렇게 보내 봅니다.

```bash
ros2 topic pub -r 20 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.3}, angular: {z: 0.0}}"
```

## LIMO 카메라 발행

`camera_link` 의 `LimoCameraPublisher` 가 `/limo/camera/image_raw/compressed`
(sensor_msgs/CompressedImage, jpeg) 를 640×480 · 15 fps 로 발행합니다. 해상도·주기·JPEG
품질은 Inspector 에서 바꿉니다. 실물에서는 카메라 드라이버의 토픽을 launch 에서 이 이름으로
리맵해 양쪽이 같은 이름을 쓰게 합니다 (CONVENTIONS 6.3).

```bash
ros2 topic hz /limo/camera/image_raw/compressed
```
