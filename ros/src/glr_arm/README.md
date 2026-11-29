# glr_arm: FR5 MoveIt 2 과일 집기

방식 A: **MoveIt 은 경로 계획만** 하고, 실행은 `ros/manipulator` 의 C++ SDK 코드가 한다.
**지금은 계획까지만 있다. 로봇에 연결하거나 움직이는 코드는 없다.**

## 실행

제조사 패키지(`fairino_description`)가 든 워크스페이스를 먼저 source 한다.

```bash
source /opt/ros/humble/setup.bash
source ~/fairino_course/ros2_ws/install/setup.bash
source <이 패키지를 빌드한 ws>/install/setup.bash
export ROS_DOMAIN_ID=42 ROS_LOCALHOST_ONLY=1          # 실물 토픽과 섞이지 않게
ros2 launch glr_arm plan.launch.py fruit:=all rviz:=true
```

`fruit` 은 `all` 또는 `config/cell.yaml` 의 `fruit_names` 중 하나. 궤적은 `out_dir`(기본 `./plans`)에 `<과일>.csv` 로 남는다
(관절 [deg], TCP [mm], 구간 `to_above`·`descend`·`lift`).

## 확인한 것 (2026-11-29)

- URDF 의 TCP 가 실물 저장 자세 20개와 평균 0.10 mm, 최대 0.18 mm 로 일치
- 과일 5개 계획 성공, 장애물을 일부러 겹치면 계획 실패

## 실물을 움직이기 전에 남은 것

- `cell.yaml` 의 '추정' 값 실측: 테이블 윗면 높이, LIMO 적재면 높이·범위, 꼬챙이 윗끝 높이
- 과일 위치: 손목 카메라 좌표(11~14 mm 오차 가능)라서 집기 자세를 다시 가르쳐야 한다
- 손가락 끝 길이 확인: 모델(플랜지→끝 146 mm)대로면 집는 높이에서 손가락 끝 z 가 100.5 mm 인데, 카메라가 낸 과일 윗면은 87~99 mm 다
- 키트박스 칸막이·벽은 충돌 모델에 없다
- 손가락은 완전히 연 상태로만 모델링했고, 든 과일은 모델에 없다
- 궤적을 SDK 로 실행하는 도구
