# fr5_bridge — FR5 실물 관절값·그리퍼를 Unity 로 보내기 (Python)

실물 FR5 의 관절값을 Fairino Python SDK 로 읽어 ROS 2 `sensor_msgs/JointState` 로 발행한다.
Unity 의 `Fr5JointStateSubscriber` 가 이 값을 받아 FR5 모델을 같은 자세로 둔다.
**읽기 전용**이다. 로봇에 이동 명령을 보내지 않는다.

```
FR5 ──SDK── fr5_joint_bridge.py ──/fr5/joint_states── ros_tcp_endpoint ──TCP 10000── Unity
```

| 파일 | 역할 |
| --- | --- |
| `fr5_joint_bridge.py` | 관절값 `/fr5/joint_states`(rad, `j1`~`j6`)와 그리퍼 `/fr5/gripper_position`(%, 100 열림) 발행 |
| `readers.py`, `channel.py`, `settings.py` | SDK 응답 해석, 실패 처리, 설정 읽기 |
| `bridge.yaml` | 토픽 이름과 발행 주기 |
| `service/` | 터미널을 닫아도 계속 도는 systemd 서비스 |
| `tests/` | `python3 -m unittest discover -s tests` (ROS·로봇 없이 실행) |
| `.env.example` | 로봇 주소, SDK·ROS 경로, endpoint 주소 예시 |

## 준비 (최초 1회)

ROS-TCP-Endpoint 를 빌드한다.

```bash
mkdir -p ~/unity_ws/src && cd ~/unity_ws/src
git clone -b main-ros2 https://github.com/Unity-Technologies/ROS-TCP-Endpoint.git
cd ~/unity_ws && source /opt/ros/humble/setup.bash && colcon build
```

SDK 는 저장소에 넣지 않는다. `FR5_SDK_DIR` 에 `fairino` 패키지가 든 폴더를 지정한다.
SDK 의 `.so` 가 Python 3.10 용이므로 ROS 2 Humble 의 시스템 `python3` 로 실행한다.

```bash
cp .env.example .env     # FR5_IP, FR5_SDK_DIR 를 채운다
```

## 실행

로봇은 한 곳에서만 접속할 수 있다. 웹 화면이나 `pose_tool` 같은 다른 접속은 먼저 닫는다.

```bash
# 터미널 1: 엔드포인트
source /opt/ros/humble/setup.bash && source ~/unity_ws/install/setup.bash
ros2 run ros_tcp_endpoint default_server_endpoint --ros-args -p ROS_IP:=0.0.0.0

# 터미널 2: 브리지
source /opt/ros/humble/setup.bash
set -a; source .env; set +a
python3 fr5_joint_bridge.py                      # 토픽·주기는 bridge.yaml
ros2 topic echo /fr5/joint_states --once         # 값 확인
```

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

**로봇은 한 곳에서만 접속할 수 있다.** 서비스가 켜져 있으면 `ros/manipulator` 도구와 웹 화면이
접속하지 못할 수 있으므로, 그 도구를 쓰기 전에 bridge 를 멈추고 끝난 뒤 다시 켠다.

## 그리퍼 확인

로봇 없이 Unity 손가락만 확인할 때는 Play 중에 값을 직접 보낸다.

```bash
ros2 topic pub --once /fr5/gripper_position std_msgs/msg/Float32 "{data: 0.0}"     # 닫힘
ros2 topic pub --once /fr5/gripper_position std_msgs/msg/Float32 "{data: 100.0}"   # 열림
```

## Unity 쪽

1. **Robotics → ROS Settings** 에서 Protocol 을 `ROS2`, IP 를 엔드포인트 PC 주소, 포트를 `10000` 으로 둔다.
2. **ToyFactory → URDF 로봇 세우기** 를 실행한다 (뿌리 고정, 드라이브 설정, 키보드 조작기 끄기).
   `SampleScene` 의 FR5 는 이미 설정돼 있다. 관절의 `Match Anchors` 는 켜지 않는다 (0도 기준이 바뀐다).
3. FR5 루트 오브젝트에 **Add Component → ToyFactory → FR5 Joint State Subscriber** 를 붙인다.
4. Play. Console 에 관절을 못 찾았다는 오류가 없고, 실물 자세를 따라가면 된다.

## 확인

- 티치 펜던트로 한 관절씩 조금 움직여 Unity 모델이 같은 방향으로 도는지 본다.
- HOME 자세(`0, -90, 90, -90, -90, 0`)에서 실물과 모양이 같은지 본다.
- 어긋나는 관절은 컴포넌트의 `Signs`(방향)와 `Offsets Deg`(영점)로 맞춘다.
