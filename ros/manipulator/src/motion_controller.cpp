#include "motion_controller.hpp"

#include <chrono>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <thread>

#include "sdk_check.hpp"

namespace fr5 {

MotionController::MotionController(FRRobot& robot) : robot_(robot) {
  if (const char* env = std::getenv("FR5_TOOL")) {
    char* end = nullptr;
    const long v = std::strtol(env, &end, 10);
    if (end != env && *end == '\0' && v >= 0 && v <= 14) expected_tool_ = int(v);
    else std::cerr << "[경고] FR5_TOOL='" << env << "' 는 0~14 정수가 아니라서 무시합니다 (기본 " << expected_tool_ << ").\n";
  }
}

bool MotionController::RequireExpectedTool() {
  ROBOT_STATE_PKG pkg{};
  if (!Check("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return false;
  if (pkg.tool == expected_tool_) return true;
  std::cerr << "[오류] 컨트롤러에 공구 좌표계 " << pkg.tool << "번이 적용돼 있습니다 (기대 " << expected_tool_
            << "번). 저장된 자세와 도구의 좌표는 " << expected_tool_ << "번 기준이라, 이대로 움직이면 손가락 끝이 다른 곳으로 갑니다."
            << " 움직이지 않았습니다.\n"
            << "  - 웹 화면에서 공구 좌표계를 " << expected_tool_ << "번으로 바꾸거나 SDK SetToolCoord 로 적용하세요.\n"
            << "  - 다른 번호를 쓰는 게 맞다면 환경 변수 FR5_TOOL 을 그 번호로 두세요.\n";
  return false;
}

bool MotionController::ReadCurrent(TaughtPose& out) {
  // flag 1: 최신 값을 읽는다 (0이면 블로킹 조회).
  return Check("GetActualJointPosDegree", robot_.GetActualJointPosDegree(1, &out.joints)) &&
         Check("GetActualTCPPose", robot_.GetActualTCPPose(1, &out.tcp));
}

void MotionController::PrintState() {
  ROBOT_STATE_PKG pkg{};
  if (!Check("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return;
  std::cout << "상태: 모드 " << (pkg.robot_mode == 0 ? "자동" : "수동") << ", 운동 상태 " << int(pkg.robot_state)
            << " (1 정지, 2 운행, 3 일시정지, 4 드래그), 고장 코드 " << pkg.main_code << "/" << pkg.sub_code
            << ", 공구 좌표계 " << pkg.tool << (pkg.tool == expected_tool_ ? "" : "  [주의: 기대 " + std::to_string(expected_tool_) + "번과 다름]")
            << "\n";
}

bool MotionController::SwitchToAutoMode() {
  if (!Check("ResetAllError", robot_.ResetAllError()) || !Check("Mode", robot_.Mode(0))) return false;
  std::this_thread::sleep_for(std::chrono::milliseconds(500));
  PrintState();
  return true;
}

bool MotionController::MoveTo(const TaughtPose& target, int vel_percent) {
  if (!RequireExpectedTool()) return false;
  TaughtPose now;
  if (!ReadCurrent(now)) return false;
  std::cout << std::fixed << std::setprecision(2) << "관절 변화량 [deg]: ";
  for (int i = 0; i < 6; ++i) std::cout << std::setw(8) << target.joints.jPos[i] - now.joints.jPos[i];
  std::cout << "\n이동: " << target.name << ", 속도 " << vel_percent << " %" << std::endl;

  ROBOT_STATE_PKG pkg{};
  if (!Check("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return false;
  if (pkg.main_code != 0) {  // 직전 실패로 남은 오류를 지운다 (웹 화면의 '지우기'와 같다).
    std::cout << "남아 있는 오류 " << pkg.main_code << "/" << pkg.sub_code << " 를 지웁니다.\n";
    if (!Check("ResetAllError", robot_.ResetAllError())) return false;
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
  }
  std::cout << "공구 좌표계 " << pkg.tool << ", 작업 좌표계 " << pkg.user << "\n";

  JointPos joints = target.joints;
  DescPose tcp = target.tcp;
  ExaxisPos ext_axis(0, 0, 0, 0);
  DescPose offset;
  // 블로킹(-1): 도착하면 반환한다. 가속도 인자(0)는 SDK에서 아직 쓰지 않는다.
  if (!Check("MoveJ", robot_.MoveJ(&joints, &tcp, pkg.tool, pkg.user, float(vel_percent), 0.0f, 100.0f, &ext_axis,
                                   -1.0f, 0, &offset))) {
    PrintState();
    return false;
  }
  return true;
}

bool MotionController::GetGlobalSpeed(double& percent) {
  ROBOT_STATE_PKG pkg{};
  if (!Check("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return false;
  percent = pkg.speedScaleAuto;
  return true;
}

bool MotionController::SetGlobalSpeed(int percent) { return Check("SetSpeed", robot_.SetSpeed(percent)); }

bool MotionController::HasIkSolution(const DescPose& target_tcp) {
  if (!RequireExpectedTool()) return false;
  TaughtPose now;
  if (!ReadCurrent(now)) return false;
  DescPose target = target_tcp;
  uint8_t has_solution = 0;
  if (!Check("GetInverseKinHasSolution", robot_.GetInverseKinHasSolution(0, &target, &now.joints, &has_solution)))
    return false;
  return has_solution != 0;
}

bool MotionController::MoveLinearTo(const DescPose& target_tcp, int vel_percent) {
  if (!RequireExpectedTool()) return false;
  TaughtPose now;
  if (!ReadCurrent(now)) return false;

  ROBOT_STATE_PKG pkg{};
  if (!Check("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return false;
  if (pkg.main_code != 0) {
    std::cout << "남아 있는 오류 " << pkg.main_code << "/" << pkg.sub_code << " 를 지웁니다.\n";
    if (!Check("ResetAllError", robot_.ResetAllError())) return false;
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
  }

  DescPose target = target_tcp;
  uint8_t has_solution = 0;
  if (!Check("GetInverseKinHasSolution", robot_.GetInverseKinHasSolution(0, &target, &now.joints, &has_solution)))
    return false;
  if (!has_solution) {
    std::cerr << "[오류] 목표 위치에 역운동학 해가 없습니다 (닿지 않는 위치). 움직이지 않았습니다.\n";
    return false;
  }

  ExaxisPos ext_axis(0, 0, 0, 0);
  DescPose offset;
  // 블로킹(-1): 도착하면 반환한다.
  if (!Check("MoveL", robot_.MoveL(&target, pkg.tool, pkg.user, float(vel_percent), 0.0f, 100.0f, -1.0f, 0,
                                   &ext_axis, 0, 0, &offset))) {
    PrintState();
    return false;
  }
  return true;
}

}  // namespace fr5
