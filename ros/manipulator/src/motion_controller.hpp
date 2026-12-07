// 로봇 팔의 상태 읽기와 관절 이동을 맡는 클래스.
#pragma once
#include "robot.h"
#include "taught_pose.hpp"

namespace fr5 {

class MotionController {
 public:
  // 저장된 자세와 도구의 TCP 좌표는 공구 좌표계 번호 하나를 기준으로 찍혀 있다 (이 장비는 2번, 그리퍼 끝).
  // 컨트롤러에 다른 번호가 적용돼 있으면 같은 좌표라도 실제 손가락 끝이 다른 곳이라 바닥·틀에 부딪힐 수 있다.
  // 기대하는 번호는 환경 변수 FR5_TOOL 로 바꿀 수 있다 (기본 2).
  explicit MotionController(FRRobot& robot);

  // 컨트롤러에 적용된 공구 좌표계가 기대하는 번호와 같은지 본다. 다르면 이유를 알리고 false.
  // 이동·역운동학 확인·자세 저장은 이 검사를 먼저 하고, 통과하지 못하면 아무것도 하지 않는다.
  bool RequireExpectedTool();
  int expected_tool() const { return expected_tool_; }

  // 지금 관절 각도와 TCP 위치·자세를 읽는다 (이름은 비워 둔다).
  bool ReadCurrent(TaughtPose& out);

  // 모드, 운동 상태, 고장 코드를 출력한다. 이동이 거부될 때 원인을 찾는 데 쓴다.
  void PrintState();

  // 컨트롤러를 자동 모드로 바꾼다 (수동 모드에서는 SDK 이동 명령이 거부될 수 있다).
  bool SwitchToAutoMode();

  // 목표 자세로 관절 이동하고 도착할 때까지 기다린다.
  // 컨트롤러에 적용된 공구·작업 좌표계 번호를 그대로 쓰고, 남아 있는 오류는 먼저 지운다.
  bool MoveTo(const TaughtPose& target, int vel_percent);

  // 자동 모드의 전체 속도 배율 [%]. 이동 명령의 속도 값에 이 배율이 곱해져 실제 속도가 정해진다.
  bool GetGlobalSpeed(double& percent);
  bool SetGlobalSpeed(int percent);

  // 현재 관절을 기준으로 목표 TCP 에 역운동학 해가 있는지 본다 (움직이지 않는다).
  bool HasIkSolution(const DescPose& target_tcp);

  // 현재 관절에 가장 가까운 역운동학 해를 구한다 (움직이지 않는다). 해가 없으면 false.
  // out.tcp 에는 target_tcp, out.joints 에는 그 해가 들어간다. 관절 이동(MoveTo)에 그대로 넘길 수 있다.
  bool SolveIkNearCurrent(const DescPose& target_tcp, TaughtPose& out);

  // TCP 를 목표 위치·자세(작업 좌표계 기준)로 직선 이동한다. 작은 보정 이동용이다.
  // 현재 관절에서 역운동학 해가 없으면 움직이지 않는다.
  bool MoveLinearTo(const DescPose& target_tcp, int vel_percent);

 private:
  FRRobot& robot_;
  int expected_tool_ = 2;
};

}  // namespace fr5
