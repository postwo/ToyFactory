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
| `Assets/ToyFactory/URDF/limo/` | LIMO URDF (경량화한 AgileX 시각 메시) |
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
없습니다. **아커만 조향 모델**이고, 치수와 링크·관절 이름은 AgileX 공식
`limo_ros2`(humble) 의 `limo_description/urdf/limo_ackerman.xacro` 를 따랐습니다. 나중에
공식 URDF 로 갈아 끼워도 우리 코드가 찾는 이름이 그대로 맞습니다.

| 항목 | 값 |
| --- | --- |
| 본체 | 322 × 200 × 90 mm (바닥에서 55~145 mm) |
| 바퀴 | 지름 90 mm, 폭 45 mm |
| 축간(wheelbase) · 윤거(track) | 200 mm · **140 mm** |
| 조향 | 앞 힌지 2개, **±30°** (`left/right_steering_hinge_wheel`) |
| 뒤축 중심 최소 회전 반경 | 앞바퀴 조향 한계 30° 기준 약 **0.42 m** |
| 적재함 윗면 | 바닥에서 157 mm — 키트박스가 놓이는 면 |
| 앞 카메라 | 앞 155 mm, 높이 155 mm, 20° 아래 (라인과 마커를 함께 봄) |

> 공식 모델을 그대로 쓰고 싶으면 `.xacro` 를 평문 URDF 로 펴야 합니다. Unity URDF
> Importer 는 `.xacro` 를 읽지 못합니다. 우분투 ROS 노트북에서
> `ros2 run xacro xacro limo_ackerman.xacro > limo_ackerman.urdf` 를 돌리면 됩니다.

**메시**: 공식 `.dae` 는 `limo_base.dae` 52 MB, `limo_wheel.dae` 11 MB 로 그대로 쓰기에
너무 큽니다 (FR5 링크 7개를 다 합쳐도 12 MB 입니다). 폴리곤을 줄여서
`URDF/limo/meshes/` 에 넣습니다. 받는 곳·줄이는 법·원점 주의사항은
[`URDF/limo/meshes/README.md`](Packing_MediaPipe/Assets/ToyFactory/URDF/limo/meshes/README.md)
에 있습니다.

> 원본 `.dae` 를 `Assets/` 안에 두지 마세요. Unity 가 `Assets/` 아래 파일을 전부
> 임포트해서, 52 MB COLLADA 하나에 한참 걸리고 `Library/` 가 불어납니다. 줄이기 전
> 원본은 리포 밖에 두고, 줄인 결과만 `meshes/` 에 넣습니다.

### 2. 기본 도형으로 만들기

URDF 를 아직 안 불러왔거나 빠르게 한 대 더 놓고 싶을 때 씁니다. 같은 치수·같은 링크
이름(`base_link`, `front_left_wheel_link`, …, `cargo_link`, `camera_link`)으로 만들어서,
ROS 붙이기가 URDF 로 불러온 로봇과 똑같이 동작합니다. 놓을 위치와 바라보는 방향을
창에서 정할 수 있습니다.

## FR5 키팅 재료

`Assets/ToyFactory/Prefabs/Kitting/`에서 재료 프리팹 10종을 씬으로 끌어다 놓습니다.
루트의 Y=0이 재료 바닥이므로 상판 높이에 배치합니다. 프리팹마다 중력이 적용되는
Rigidbody와 마찰이 있는 볼록 MeshCollider가 있습니다.

- `GraspCenter`는 재료 중앙의 집기 후보 위치입니다.
- `GraspApproach`는 윗면에서 30 mm 위의 접근 후보 위치입니다. 그리퍼 자세는 제어 쪽에서 정합니다.
- 사진에 표기된 치수는 미터 단위로 적용했습니다. 표기되지 않은 두께와 무게는
  실측 뒤 조정할 초기값입니다. 베리·포도의 꼬챙이 구멍은 시각 메시로 표현합니다.
  파지용 볼록 콜라이더를 쓰므로 실제 꼬챙이 삽입 판정에는 별도 충돌 모델이 필요합니다.

빠진 프리팹은 **ToyFactory → 키팅 재료 프리팹 만들기**에서 생성할 수 있습니다.

같은 폴더의 `KitBox.prefab`은 215 × 45 × 45 mm, 바닥·벽·칸막이 두께 3 mm인
5칸 박스입니다. 각 칸의 내부 치수는 39.4 × 39 × 42 mm(가로 × 깊이 × 높이)입니다.
재료 바닥을 놓을 위치는 `Slot_01`~`Slot_05`입니다.
`KitBoxLid.prefab`의 루트를 박스의 `LidSeat`에 맞추면 닫힌 위치가 됩니다.
`HandleGrasp`는 윗면 중앙에 세운 손잡이의 중심입니다. 뚜껑은 가로 양끝이 열린
ㄷ자 단면입니다. 사진에서 추정한 긴 옆판 높이는 25 mm, 손잡이는 100 × 12 × 6 mm입니다.
박스와 긴 옆판 사이에는 한쪽당 0.5 mm의 여유를 뒀습니다.

## LIMO 주행 확인

`LimoDriver`가 `/cmd_vel` (geometry_msgs/Twist)을 받아 **아커만 조향**으로 움직입니다.
`SampleScene`에서는 물리 주행을 사용합니다. 기본 도형으로 만든 LIMO에 적용하려면 편집 모드에서
**ToyFactory → 선택한 LIMO 물리 주행 켜기**를 실행합니다. 재생하면 차체에 Rigidbody,
바퀴 네 개에 WheelCollider가 생깁니다. 앞바퀴는 조향하고 네 바퀴 모두에 토크를 적용합니다.
주행 경로는 상판 콜라이더 위에 배치합니다. 바퀴가 상판에서 벗어나면 중력의 영향을 받습니다.

- `linear.x` → 앞뒤 (m/s, **음수면 후진**), `angular.z` → 좌회전이 + (rad/s)
- 받은 각속도를 자전거 모델로 조향각으로 바꿉니다. `조향각 = atan(각속도 × 축간 / 선속도)`
- **속도가 0 이면 방향이 바뀌지 않습니다.** 아커만은 제자리 회전을 못 합니다
- 안쪽 바퀴가 바깥쪽보다 더 꺾이는 아커만 기하까지 화면에 반영합니다
- `0.5초` 동안 새 명령이 없으면 멈춥니다 (계획안 9장 입력 끊김). Inspector 에서 바꿉니다.
- 물리 모드에서는 정지 명령 또는 입력 끊김 시 네 바퀴에 제동 토크를 적용합니다.

Play 를 누른 뒤 PC 2 에서 이렇게 보내 봅니다.

```bash
ros2 topic pub -r 20 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.3}, angular: {z: 0.4}}"
```

후진 복귀는 `linear.x` 를 음수로 줍니다.

```bash
ros2 topic pub -r 20 /cmd_vel geometry_msgs/msg/Twist "{linear: {x: -0.3}, angular: {z: 0.0}}"
```

**복귀는 돌아서지 않고 후진입니다.** 배송지에서 180° 돌려면 지름 0.7 m 이상이 필요한데
경로가 막다른 길이라, 계획안대로 갈 때 전진·올 때 후진으로 둡니다. 그래서 바닥 라인의
꺾이는 곳은 반경 0.35 m 이상으로 둥글게 그려야 합니다.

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

URDF로 직접 가져온 ArticulationBody 모델은 간이 주행 경로를 사용합니다. 물리 주행은
기본 도형으로 생성한 LIMO 계층에 적용하며, AgileX 시각 메시도 이 계층에 붙일 수 있습니다.
