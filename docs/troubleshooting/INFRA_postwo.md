# INFRA 트러블슈팅 — 로봇 접속과 설정 (postwo)

- 작성: postwo, 2026-11-21.
- 범위: `ros/manipulator`, `ros/vision` 의 접속 설정과 코드 구조.

---

## TS-INFRA-01 로봇 IP 가 환경에 없음

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / RESOLVED |
| 증상 | `pose_tool show` 가 "로봇 IP가 없습니다" 로 끝난다. |
| 원인 | **확인됨.** 셸에 `FR5_IP` 환경 변수가 없었다. CONVENTIONS 5.2절에 따라 IP 는 소스에 쓰지 않는다. |
| 해결 | 이전 명령 기록에서 확인한 IP 를 `~/.bashrc` 에 `export FR5_IP=...` 로 추가했다(저장소 밖). 사용자가 해당 IP 가 맞다고 확인했다. |
| 해결 판단 근거 | `pose_tool show` 가 연결되어 관절·TCP 를 읽었다. |

## TS-INFRA-02 하드코딩된 토픽·경로·숫자

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / RESOLVED |
| 증상 | 카메라 토픽, 결과 경로, ROI 크기, 프레임 수, 화면 폭 848 이 소스에 박혀 있었다. 자세 파일 경로, 이동 속도, 그리퍼 번호와 속도도 마찬가지였다. |
| 원인 | **확인됨.** 한 스크립트에 모두 넣고 시작해서 설정과 로직이 섞였다. |
| 해결 | 클래스로 나누고(`fr5_core` 라이브러리, Python 모듈) 설정을 환경 변수로 뺐다. 값 우선순위는 명령줄 옵션 > 환경 변수 > 기본값. 목록은 각 폴더의 `.env.example` 과 `README.md`. |
| 해결 판단 근거 | 같은 합성 데이터에서 예전 계산과 새 계산 결과가 일치했고, 로봇에서 `show`, `save`, `goto`, `gripper_tool info` 가 이전과 같게 동작했다. `live_view.py` 화면은 직접 띄워 보지 못했다. |

## TS-INFRA-03 잘못된 입력이 로봇에 연결한 뒤에 걸러짐

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / RESOLVED |
| 증상 | `gripper_tool info --vel abc` 가 로봇에 연결한 다음에야 오류를 낸다. |
| 원인 | **확인됨.** 리팩터링 후 숫자 옵션을 연결 뒤에 해석했다. |
| 해결 | 옵션 해석을 연결 앞으로 옮겼다. |
| 해결 판단 근거 | 같은 명령이 "연결 시도" 출력 없이 즉시 오류를 내고 종료 코드 2 를 돌려준다. |

## 참고

- 로봇은 한 곳에서만 접속할 수 있다. 웹 화면이 접속 중이면 `pose_tool` 연결이 거부될 수 있다. 이번 작업에서는 웹 화면을 연 채로도 `show` 가 성공했지만, 이 조건은 시험하지 않았다.
- 작업 중 불필요한 `git rm --cached` 를 실행해 인덱스에서 파일이 빠졌고 `git reset` 으로 바로 복구했다. 작업 파일은 영향받지 않았다.

---

# INFRA 트러블슈팅 — PC 2 서버 설정 (postwo)

- 작성: postwo, 2026-11-25. 11-24 작업분은 인수인계 기록을 옮겼다.
- 범위: 저장소 밖 `~/toyfactory_run/` 의 실행 스크립트, PC 2 네트워크, 저장소의 Git 설정.

## TS-INFRA-06 `set -u` 상태에서 ROS `setup.bash` 를 읽으면 스크립트가 바로 종료됨

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / RESOLVED |
| 증상 | 서버 실행 스크립트가 `AMENT_TRACE_SETUP_FILES: unbound variable` 로 종료됐다(11-24). |
| 원인 | **확인됨.** ROS `setup.bash` 가 정의되지 않은 변수를 읽는데 `set -u` 가 켜져 있었다. |
| 해결 | `source` 구간만 `set +u` 로 감쌌다. |
| 해결 판단 근거 | 11-25 같은 스크립트로 엔드포인트(10000)와 rosbridge(9090)가 떠서 포트를 듣는 것을 확인했다. |

## TS-INFRA-07 PC 2 를 재부팅하면 서버가 모두 꺼지고 로그가 사라질 수 있음

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / WORKAROUND |
| 증상 | 11-25 09:44 점검에서 9090·10000 을 듣는 프로세스가 없었다. PC 부팅 시각은 09:38 이었다. |
| 원인 | **확인됨.** 서버를 수동으로 백그라운드 실행했고 부팅 시 자동 실행 설정을 하지 않았다. 전날 로그는 임시 폴더에 두었다. |
| 해결 | `run_endpoint.sh`, `run_rosbridge.sh` 를 다시 실행했다. 로그는 `~/toyfactory_run/logs/` 에 남긴다(실행할 때 출력을 직접 돌려야 한다). |
| 해결 판단 근거 | 두 포트가 듣는 상태이고 대시보드 PC 가 9090 에 연결됐다. |
| 남은 한계 | 자동 실행은 설정하지 않았다. 재부팅하면 다시 띄워야 한다. |

## TS-INFRA-08 방화벽이 꺼져 있어 9090·10000 이 같은 네트워크에 모두 열림

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MAJOR / OPEN |
| 증상 | `/etc/ufw/ufw.conf` 가 `ENABLED=no` 다. `systemctl is-active ufw` 는 `active` 로 나와 켜진 것으로 오해할 수 있다. |
| 원인 | **확인됨.** 출발지 IP 제한 규칙만 저장하고 `ufw enable` 을 하지 않았다. 기본 정책으로 바로 켜면 DDS UDP 가 막힐 수 있어 미뤘다(막히는지는 미확인). |
| 해결 | 미해결. 사내망 UDP 허용 규칙을 먼저 넣고, LIMO·FR5 를 켠 상태에서 방화벽을 켜 통신을 확인한다. |

## TS-INFRA-10 LIMO 를 켰는데 서버 PC 에서 토픽이 하나도 안 보임

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / RESOLVED |
| 증상 | 11-27 LIMO 는 ping 에 응답했지만 PC 2 에서 도메인 0 을 조회하면 LIMO 토픽이 하나도 없었다. |
| 원인 | **확인됨.** LIMO `.bashrc` 에 `ROS_LOCALHOST_ONLY=1` 이 있어 ROS 통신이 LIMO 안에서만 됐다. 도메인 번호는 0 으로 설정과 같았다. |
| 해결 | `ROS_LOCALHOST_ONLY=0` 으로 고정하면 해결된다. 11-27 에는 LIMO 에서 `export ROS_LOCALHOST_ONLY=0` 한 터미널에서 `ros2 launch limo_bringup real_launch.py` 를 실행해 해결했다. 계속 유지하려면 이 `export` 를 LIMO 실행 스크립트에 넣거나 `.bashrc` 값을 `0` 으로 바꾼다. |
| 해결 판단 근거 | PC 2 에서 LIMO 토픽 목록이 보였고, `/camera/color/image_raw/compressed` 를 도메인 0 에서 약 29.8 Hz 로 받았다. |
| 남은 한계 | 영구 고정(실행 스크립트 또는 `.bashrc`)은 아직 적용해 확인하지 않았다. 고정하지 않으면 다시 접속할 때 `1` 로 돌아간다. `0` 이면 같은 네트워크의 다른 PC 도 LIMO 에 명령할 수 있고, `.bashrc` 를 바꾸면 모든 터미널에 적용되므로 팀과 상의한다. |
| 재발 방지 | LIMO 가 안 보이면 도메인보다 먼저 `echo ${ROS_LOCALHOST_ONLY:-0}` 을 확인한다. |

## TS-INFRA-11 실물 D435 영상이 서버 도메인(1)에 안 보임

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / RESOLVED |
| 증상 | 11-27 다른 PC 에서 D435 를 실행 중인데 PC 2 의 도메인 1 에는 카메라 토픽이 없었다. |
| 원인 | **확인됨.** 카메라 PC 가 도메인 87 로 실행 중이었다. PC 2 에서 도메인 87 을 조회하자 카메라 토픽이 보였다. |
| 해결 | 카메라 PC 는 그대로 두고 `~/toyfactory_run/domain_bridge.yaml` 에 `/camera/camera/color/image_raw/compressed`(87) → `/fr5/real/camera/image_raw/compressed`(1) 중계를 추가했다. |
| 해결 판단 근거 | PC 2 도메인 1 에서 20초 수신: 29.3 Hz, 장당 약 301 KB, 약 70 Mbps. 받은 한 장이 손목 카메라 화면인 것을 확인했다. 대시보드 화면 표시는 확인하지 않았다. |
| 남은 한계 | 1920x1080 이라 데이터양이 크고, 팀원이 쓰는 카메라를 구독하게 돼 같은 날 이 항목은 주석 처리했다. 영상이 필요하면 주석을 풀고 `domain_bridge` 를 다시 띄운다. |


---

## TS-INFRA-12 FR5 카메라 내부값(camera_info)이 서버 도메인에 안 옴

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MINOR / RESOLVED |
| 증상 | 서버 도메인(1)에 FR5 손목 카메라 영상은 중계됐지만 `/fr5/real/camera/camera_info` 는 없었다. |
| 원인 | **확인됨.** `~/toyfactory_run/domain_bridge.yaml` 에 camera_info 항목이 없었고, rosbridge 허용 목록에도 없었다. |
| 해결 | `/camera/camera/color/camera_info`(87) → `/fr5/real/camera/camera_info`(1) 중계를 추가하고, rosbridge `topics_glob` 허용 토픽을 5개에서 23개로 늘렸다(11-29, 원본 `.bak_1129*`). |
| 해결 판단 근거 | 도메인 1 에서 camera_info 수신(1280x720), 영상 6.0Hz 유지, rosbridge 매개변수에 토픽 확인. 웹(대시보드)에서의 수신은 확인하지 않았다. |
| 남은 한계 | 허용 목록에 명령 토픽 `/operator_command` 가 포함됐고 방화벽이 꺼져 있어 같은 네트워크에서 발행할 수 있다(TS-INFRA-08). |

## TS-INFRA-13 LIMO 가 online:false 로 보이고 서버 PC 에서 `/cmd_vel` 이 0 Hz (12-02)

| 항목 | 내용 |
| --- | --- |
| 심각도 / 상태 | MAJOR / WORKAROUND (장치를 내려 둔 상태. 재부팅·도커 재시작 시 재발) |
| 증상 | 대시보드에 LIMO `online:false`. LIMO 안에서는 `/cmd_vel` 20 Hz 가 나오는데 서버 PC 에서 `ros2 topic hz /cmd_vel` 이 아무것도 받지 못했다. 양쪽 모두 `ros2 node list` 에서 상대 노드가 안 보였다. ping·UDP 직접 전송·멀티캐스트 탐색 패킷은 양방향으로 도착했다. |
| 원인 | **두 가지다.** (1) **확인됨.** LIMO `.bashrc` 152행 `ROS_LOCALHOST_ONLY=1` 이 `real_launch` 에 그대로 들어가 있었다 (TS-INFRA-10 과 같은 원인, 다시 발생). (2) **확인됨(장치), 이유는 추정.** (1)을 풀어도 서버 PC 는 0 Hz 였다. 서버 PC 의 네트워크 장치를 내려 가며 시험하자 `br-da13b291660d`(careguard 도커 네트워크, `172.18.0.1`)와 `docker0` 를 둘 다 내렸을 때만 19.96 Hz 가 들어왔고, `docker0` 만 내렸을 때는 0 Hz 였다. `docker0` 는 컨테이너가 없고 처음부터 `linkdown` 이라 무관하고, 원인은 `br-da13b291660d` 다. 왜 방해하는지는 확정하지 못했다 (ROS 프로세스가 `172.18.0.1` 같은 주소까지 상대에게 알려 주는 것이 의심됨). 서버 코드(`limo_link.py`, `ros_bridge.py`, `all.launch.py`)에는 통신을 막는 설정이 없다. |
| 해결 | (1) LIMO 에서 `real_launch` 를 끄고(`Ctrl+C` 또는 프로세스 그룹 `kill -TERM -- -<PGID>`), `export ROS_LOCALHOST_ONLY=0 ROS_DOMAIN_ID=0` 후 `ros2 launch limo_bringup real_launch.py` 를 한 벌만 다시 켠다. (2) 서버 PC 에서 `sudo ip link set br-da13b291660d down` (되돌리기: `up`). 컨테이너는 꺼지지 않고 데이터도 그대로이며, 내려 있는 동안 이 PC 에서 1883·5433 접속만 안 된다. 장치 상태가 바뀌기 전에 떠 있던 `main_server`, `limo_state_bridge`, `domain_bridge` 는 다시 띄워야 한다 (PID 로만 종료). |
| 해결 판단 근거 | 서버가 보는 LIMO `online:true`, `age_s 0.22`, `IDLE`, 배터리 11.3 V. LIMO 카메라: 도메인 0 원본 29.5 Hz → 도메인 1 중계본 30.1 Hz → rosbridge(9090) 로 6초간 180장(30장/초, 장당 약 46 KB). 대시보드 화면에서 보이는지는 확인하지 못했다. 그림: `images/infra_limo_visibility_cause.png`, `images/infra_limo_visibility_result.png`. |
| 남은 한계 | 이 PC 를 재부팅하거나 도커를 재시작하면 `br-da13b291660d` 가 다시 올라와 재발한다 (컨테이너 `restart=unless-stopped`). 영구 적용(careguard 네트워크 주소 대역 변경 등)은 다른 프로젝트라 담당자와 상의가 필요해 하지 않았다. LIMO `.bashrc` 의 `ROS_LOCALHOST_ONLY=1` 도 그대로라 켤 때마다 `0` 으로 맞춰야 한다. 원인 (2) 때문에 Fast DDS 설정 파일(`fastdds_lan.xml` 등)을 우회로 시험했으나, LIMO 는 보여도 같은 PC 안 프로세스끼리 서로 못 찾아 `online` 이 안 돼 쓰지 않는다. |
| 재발 방지 | LIMO 가 안 보이면 도메인보다 먼저 LIMO 노드의 **실제** `ROS_LOCALHOST_ONLY` 를 `/proc/<pid>/environ` 으로 본다. 서버 PC 에서 `/cmd_vel` 이 0 Hz 이면 `ip -br addr` 로 도커 브리지(`br-…`)와 `tailscale0` 를 확인한다. |

![limo 가 서버 PC 에 안 보인 이유](images/infra_limo_visibility_cause.png)

![서버 PC 에서 /cmd_vel 수신 시험](images/infra_limo_visibility_result.png)
