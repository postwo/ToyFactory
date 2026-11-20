# Unity 시뮬레이션 (PC 1)

Unity 6 (6000.6.0f1) · URP 프로젝트입니다. 실물 없이 주행·인식·매니퓰레이터·상태 머신을
검증하고, Unity가 발행하는 토픽 이름을 실물과 똑같이 맞춥니다 (계획안 7장).

프로젝트 폴더: `Packing_MediaPipe/`

| 경로 | 내용 |
| --- | --- |
| `Assets/ToyFactory/Scripts/` | 런타임 C# — ROS 토픽 상수, LIMO 주행·카메라 발행 |
| `Assets/ToyFactory/Control/` | 중앙 관제 화면 — 상태 용어, 화면 값, 시연 소스, uGUI 패널 |
| `Assets/ToyFactory/Editor/` | 에디터 도구 — 관제 화면·LIMO 들여오기, URDF 로봇 세우기, 테이블 만들기, URDF 진단·복구 |
| `Assets/ToyFactory/URDF/fr5/` | FR5 매니퓰레이터 URDF (SolidWorks 내보내기 + STL) |
| `Assets/ToyFactory/URDF/limo/` | LIMO URDF (실측 치수를 기본 도형으로 옮긴 모델) |
| `Assets/ToyFactory/Textures/Markers/` | ArUco 마커 텍스처 (ID 1·2·4) |
| `Assets/Scenes/SampleScene.unity` | 작업대·FR5·주행 라인을 배치한 기본 씬 |

## 메뉴 한눈에 보기

| 메뉴 | 하는 일 |
| --- | --- |
| **ToyFactory → 관제 화면 올리기** | uGUI Canvas 관제 화면을 씬에 만들고 참조·버튼까지 연결 |
| **ToyFactory → LIMO 들여오기** | LIMO 를 URDF 로 불러오거나 기본 도형으로 만들고 ROS 를 붙임 |
| **ToyFactory → URDF 로봇 세우기** | 뿌리 바닥 고정, 관절 드라이브 설정, 키보드 조작기 끄기 |
| **ToyFactory → 테이블 만들기** | 작업대를 미터 단위로 생성 |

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

## 중앙 관제 화면

메뉴 **ToyFactory → 관제 화면 올리기** 를 누르면 씬에 uGUI Canvas(Screen Space Overlay,
sortingOrder 100)가 생기고, Text·Image·Button 이 배치된 채로 스크립트까지 연결됩니다.
만들어진 것은 보통 GameObject 라서 배치·색·글꼴은 에디터에서 바로 고치면 되고, 버튼
연결도 Inspector 의 On Click () 에 그대로 보입니다.

재생하면 `DemoControlSource` 가 한 사이클을 되풀이하며 채웁니다. 띄우는 값과 출처 토픽은
계획안 7장 '중앙 관제 화면' 표에 있습니다. 화면은 보기 전용이고, 맨 아래 버튼 줄만
시뮬레이션 쪽으로 명령을 보냅니다 (비상정지·재개, 전달 완료·취소, 사람 세우기, 리셋).

값을 대 주는 곳은 `IControlSource` 하나로 갈아 끼웁니다. `limo_msgs`·`cell_msgs` 가
생기면 그 토픽을 구독하는 소스를 만들어 `ControlPanelUgui.SetSource()` 로 넣으면 화면은
그대로 씁니다.

**한글 글꼴**: 프로젝트에 폰트 에셋이 없어서, 재생할 때 OS 한글 글꼴(맑은 고딕 등)을 찾아
붙입니다. 재생 전 에디터 화면에서도 한글을 보려면 관제 화면의 `Font` 칸에 한글 폰트
에셋을 하나 넣으세요.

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

## 재생하면 로봇이 주저앉을 때

URDF 로 막 들여온 로봇은 그대로 재생하면 떨어지거나 팔이 접힙니다. 원인이 둘입니다.

1. 뿌리 `ArticulationBody` 의 **Immovable 이 꺼져 있고** 중력이 켜져 있어서, 로봇이 바닥에
   고정되지 않습니다.
2. 관절 드라이브의 **stiffness·damping 이 0** 이라 관절이 힘을 못 냅니다. URDF Importer 가
   붙이는 `Control.Controller` 의 기본값이 0 이고, 그 값을 그대로 드라이브에 써 넣습니다.

콜라이더가 있어도 떠받치지 못합니다. 콜라이더는 무엇이 무엇에 닿는지만 정하고, 로봇을
들고 있는 것은 **관절 드라이브(모터)** 입니다.

메뉴 **ToyFactory → URDF 로봇 세우기** 에서 한 번에 손봅니다.

| 항목 | 팔 (FR5·흡착) | LIMO |
| --- | --- | --- |
| 뿌리를 바닥에 고정 | 켬 | **끔** (주행해야 합니다) |
| 관절 잡아 주기 | 켬 (stiffness 10000 · damping 100 · force limit 1000) | 필요 없음 |
| 키보드 조작기 끄기 | 켬 | 켬 |

**키보드 조작기**는 Importer 가 붙이는 `Control.Controller` 입니다. 구 Input API
(`Input.GetKeyDown`)를 쓰는데 이 프로젝트는 Active Input Handling 이 Input System
전용이라, 켜 두면 매 프레임 `InvalidOperationException` 이 콘솔에 쌓입니다. URDF 를 다시
들여오면 또 붙으니 그때 한 번 더 누르면 됩니다.

LIMO 는 계획안대로 바퀴 물리 없이 `LimoDriver` 가 본체를 직접 옮기므로 관절 드라이브가
필요 없습니다. 뿌리에 `ArticulationBody` 가 있으면 `TeleportRoot` 로 옮겨 물리와 싸우지
않습니다.
