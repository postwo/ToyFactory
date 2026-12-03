# fr5_bridge — FR5 실물 관절값·그리퍼를 Unity 로 보내기 (Python)

실물 FR5 의 관절값과 그리퍼 위치를 ROS 2 로 발행한다.
Unity 의 `Fr5JointStateSubscriber`·`Fr5GripperSubscriber` 가 이 값을 받아 FR5 모델을 같은 자세로 둔다.
**읽기 전용**이다. 로봇에 이동 명령을 보내지 않는다.

FR5 는 한 곳에서만 접속을 받고, 그 접속은 상주 서버 `fr5_server`(`ros/manipulator`)가 계속 쥔다
(docs/troubleshooting/KITTING_dev-learning1.md TS-KIT-39). 그래서 브리지는 로봇에 직접 붙지 않고,
**서버가 따로 도는 스레드로 흘려보내는 실시간 상태를 받는다** (2026-12-03). 키팅으로 팔이 움직이는 동안에도 끊기지 않는다.

```
FR5 ══접속 1개══ fr5_server ──<소켓>.state (20 Hz)── fr5_joint_bridge.py ──/fr5/joint_states── ros_tcp_endpoint ──TCP 10000── Unity
                     └── <소켓> (명령) ── 키팅·도구
```

- **브리지는 서버를 켜지 않는다.** 서버가 꺼져 있으면 기다렸다가, 키팅이나 `fr5_client.py start` 가 켜면 붙는다.
- 다른 도구(`skewer_tool` 등)가 접속을 빌려 가는 동안은 서버가 꺼져 있어 값이 오지 않는다.
  Unity 는 마지막 자세에 멈추고 끊김 경고를 띄우며, 서버가 다시 켜지면 저절로 이어진다.
- 브리지는 **서버와 같은 PC, 같은 사용자**로 실행한다 (로컬 소켓 `/tmp/fr5_server_<uid>.sock.state`).

| 파일 | 역할 |
| --- | --- |
| `fr5_joint_bridge.py` | 관절값 `/fr5/joint_states`(rad, `j1`~`j6`)와 그리퍼 `/fr5/gripper_position`(%, 100 열림) 발행 |
| `server_source.py` | `fr5_server` 의 상태 소켓에 붙어 최신 값을 들고 있음 (끊기면 다시 붙음) |
| `readers.py`, `channel.py`, `settings.py` | 값 해석(서버 상태·SDK 응답), 실패 처리, 설정 읽기 |
| `bridge.yaml` | 토픽 이름과 발행 주기 |
| `service/` | 터미널을 닫아도 계속 도는 systemd 서비스 |
| `tests/` | `python3 -m unittest discover -s tests` (ROS·로봇 없이 실행) |
| `.env.example` | 읽는 곳(`FR5_BRIDGE_SOURCE`), ROS 경로, endpoint 주소 예시 |

## 준비 (최초 1회)

ROS-TCP-Endpoint 를 빌드한다.

```bash
mkdir -p ~/unity_ws/src && cd ~/unity_ws/src
git clone -b main-ros2 https://github.com/Unity-Technologies/ROS-TCP-Endpoint.git
cd ~/unity_ws && source /opt/ros/humble/setup.bash && colcon build
```

`fr5_server` 를 상태 발행이 들어간 코드로 다시 빌드한다 (`ros/manipulator` 에서 `cmake --build build`).
돌고 있던 서버는 옛 실행 파일이므로 `python3 ros/vision/kitting/fr5_client.py stop` 으로 내린다 (다음 명령이 새 서버를 켠다).

```bash
cp .env.example .env     # 기본(server)이면 고칠 것이 없다. sdk 로 읽을 때만 FR5_IP, FR5_SDK_DIR 를 채운다
```

## 실행

```bash
# 터미널 1: 엔드포인트
source /opt/ros/humble/setup.bash && source ~/unity_ws/install/setup.bash
ros2 run ros_tcp_endpoint default_server_endpoint --ros-args -p ROS_IP:=0.0.0.0

# 터미널 2: 브리지 (서버가 꺼져 있으면 "상태 소켓을 기다립니다" 를 띄우고 기다린다)
source /opt/ros/humble/setup.bash
set -a; source .env; set +a
python3 fr5_joint_bridge.py                      # 토픽·주기는 bridge.yaml

# 서버가 아직 없으면: 키팅을 시작하거나 직접 켠다 (ros/manipulator/.env 를 불러온 셸)
python3 ros/vision/kitting/fr5_client.py start
ros2 topic hz /fr5/joint_states                  # 약 20 Hz
```

서버의 상태 발행 주기는 서버 쪽 `FR5_STATE_HZ`(기본 20)다. 브리지의 `bridge.yaml` 주기는 그 값을 다시 보내는 주기다.

### 로봇에 직접 접속하기 (`FR5_BRIDGE_SOURCE=sdk`)

`fr5_server` 를 쓰지 않을 때만 쓴다 (예: `FR5_NO_SERVER=1` 로 도구를 시험할 때). `.env` 에 `FR5_IP`, `FR5_SDK_DIR` 를 채운다.
SDK 의 `.so` 가 Python 3.10 용이므로 ROS 2 Humble 의 시스템 `python3` 로 실행한다.
**서버가 켜져 있으면 접속이 부딪힌다** (FR5 는 한 곳에서만 접속을 받는다).

## 터미널을 닫아도 계속 실행하기

`.env` 를 채운 뒤 한 번만 설치한다. 로그아웃·재부팅 뒤에도 다시 뜬다.
이미 손으로 띄운 endpoint 가 있으면 먼저 끈다 (포트가 겹친다).

```bash
bash service/install.sh                          # endpoint 와 bridge 둘 다 (골라서: install.sh bridge)
journalctl --user -u toyfactory-fr5@bridge -f    # 로그
systemctl --user stop toyfactory-fr5@bridge      # 잠시 멈춤
systemctl --user start toyfactory-fr5@bridge
systemctl --user disable --now toyfactory-fr5@bridge toyfactory-fr5@endpoint   # 해제
```

기본(server)에서는 브리지가 로봇에 접속하지 않으므로 키팅·도구·웹 화면과 부딪히지 않는다.
`FR5_BRIDGE_SOURCE=sdk` 로 서비스를 돌릴 때만, 다른 도구를 쓰기 전에 bridge 를 멈추고 끝난 뒤 다시 켠다.

## 그리퍼 확인

로봇 없이 Unity 손가락만 확인할 때는 Play 중에 값을 직접 보낸다.

```bash
ros2 topic pub --once /fr5/gripper_position std_msgs/msg/Float32 "{data: 0.0}"     # 닫힘
ros2 topic pub --once /fr5/gripper_position std_msgs/msg/Float32 "{data: 100.0}"   # 열림
```

## Unity 쪽

1. **Robotics → ROS Settings** 에서 Protocol 을 `ROS2`, IP 를 엔드포인트 PC 주소, 포트를 `10000` 으로 둔다.
2. **ToyFactory → URDF 로봇 세우기** 를 실행한다 (뿌리 고정, 드라이브 설정, 키보드 조작기 끄기).
   `ToyFactory` 씬의 FR5 는 이미 설정돼 있다. 관절의 `Match Anchors` 는 켜지 않는다 (0도 기준이 바뀐다).
3. FR5 루트 오브젝트에 **Add Component → ToyFactory → FR5 Joint State Subscriber** 를 붙인다.
4. Play. Console 에 관절을 못 찾았다는 오류가 없고, 실물 자세를 따라가면 된다.

## 확인

- 키팅(또는 `pose_tool goto`) 중에 Unity 모델이 멈추지 않고 따라가는지 본다 (서버 상태 발행이 이동 명령과 따로 돈다).
- 빌려 가는 도구(`skewer_tool check` 등)를 실행하면 Unity Console 에 끊김 경고가 뜨고, 도구가 끝나 서버가 다시 켜지면 이어지는지 본다.
- 그리퍼를 열고 닫아 `/fr5/gripper_position` 이 100(열림)~0(닫힘)으로 나오는지 본다. 서버는 실시간 상태의 `gripper_position` 을 보낸다
  (예전 브리지는 `GetGripperCurPosition`). 둘이 다르면 알려 달라.
- 티치 펜던트로 한 관절씩 조금 움직여 Unity 모델이 같은 방향으로 도는지 본다.
- HOME 자세(`0, -90, 90, -90, -90, 0`)에서 실물과 모양이 같은지 본다.
- 어긋나는 관절은 컴포넌트의 `Signs`(방향)와 `Offsets Deg`(영점)로 맞춘다.
