#include "motion_controller.hpp"
#include "motion_pause_robot.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <thread>

#include "run_logger.hpp"
#include "sdk_check.hpp"

namespace fr5 {

namespace {

// 실행 로그용: 마지막으로 실패한 SDK 호출과 반환 코드를 남겨 두고, 메시지는 Check 와 똑같이 찍는다.
struct SdkFailure {
  std::string call;
  int code = 0;
};
thread_local SdkFailure g_sdk_failure;

bool Ck(const char* name, errno_t ret) {
  if (ret != 0) g_sdk_failure = {name, int(ret)};
  return Check(name, ret);
}

// 이동이 끝난 뒤 이만큼 기다렸다가 컨트롤러 고장 코드를 한 번 더 본다 (기록 중일 때만).
// 2026-11-28: 딸기를 칸 바닥까지 내렸을 때 MoveL 은 성공으로 끝났고, 고장 5/1 은 그 뒤에 떠서 기록에 없었다.
constexpr int kFaultCheckDelayMs = 500;

// 도착 확인 기준. 명령이 성공했다고 돌아왔는데 실제 자세가 이만큼 넘게 다르면 기록에 ARRIVAL_MISMATCH 로 남긴다.
constexpr double kArrivalPosMm = 3.0;
constexpr double kArrivalJointDeg = 0.5;

// 이동 한 번의 기록. 시작할 때 만들고, 끝날 때 Finish 를 한 번 부른다 (실행 중이 아니면 아무것도 하지 않는다).
class MoveRecord {
 public:
  MoveRecord(FRRobot& robot, const char* action, int vel_percent)
      : robot_(robot), action_(action), vel_(vel_percent), start_(std::chrono::steady_clock::now()) {
    g_sdk_failure = {};
  }
  ~MoveRecord() {
    if (!finished_) Finish(false, "", JsonLine());
  }
  MoveRecord(const MoveRecord&) = delete;
  MoveRecord& operator=(const MoveRecord&) = delete;

  void SetTarget(const DescPose& tcp) { target_ = tcp; has_target_ = true; }
  void SetPoseName(const std::string& name) { pose_ = name; }
  void SetClearedError(int main_code, int sub_code) { cleared_main_ = main_code; cleared_sub_ = sub_code; }

  // ok: 함수가 돌려줄 값. cause 가 비어 있고 ok 가 false 면 마지막 SDK 실패로 원인을 정한다.
  void Finish(bool ok, std::string cause, JsonLine detail, const DescPose* actual = nullptr) {
    finished_ = true;
    RunLogger& log = RunLogger::Get();
    if (!log.active()) return;
    if (!ok && cause.empty()) cause = g_sdk_failure.code != 0 ? "SDK_ERROR" : "MOVE_REFUSED";
    if (!g_sdk_failure.call.empty())
      detail.Str("sdk_call", g_sdk_failure.call).Int("sdk_code", g_sdk_failure.code);
    if (cleared_main_ != 0) detail.Int("cleared_error", cleared_main_).Int("cleared_sub", cleared_sub_);
    if (!ok) {
      ROBOT_STATE_PKG pkg{};
      if (robot_.GetRobotRealTimeState(&pkg) == 0)
        detail.Int("error_code", pkg.main_code).Int("sub_code", pkg.sub_code).Int("robot_state", pkg.robot_state);
    }
    if (!pose_.empty()) detail.Str("pose", pose_);
    const double dur = std::chrono::duration<double>(std::chrono::steady_clock::now() - start_).count();
    JsonLine e;
    e.Str("action", action_).Num("duration_s", dur);
    if (has_target_) e.Raw("target_tcp", TcpArr(target_));
    if (actual) e.Raw("actual_tcp", TcpArr(*actual));
    e.Int("vel", vel_).Str("result", ok && cause.empty() ? "ok" : "fail");
    if (!cause.empty()) e.Str("cause_code", cause);
    e.Raw("detail", detail.Done());
    log.Event("move", e);
  }

  static std::string TcpArr(const DescPose& p) {
    const double v[6] = {p.tran.x, p.tran.y, p.tran.z, p.rpy.rx, p.rpy.ry, p.rpy.rz};
    return JsonLine::Arr(v, 6);
  }

 private:
  FRRobot& robot_;
  const char* action_;
  int vel_;
  std::chrono::steady_clock::time_point start_;
  DescPose target_{};
  bool has_target_ = false;
  std::string pose_;
  int cleared_main_ = 0, cleared_sub_ = 0;
  bool finished_ = false;
};

// 이동 성공 뒤 잠시 기다려 고장 코드를 본다. 고장이 있으면 detail 에 남기고 원인 코드를 돌려준다 (없으면 빈 문자열).
std::string FaultAfterMove(FRRobot& robot, JsonLine& detail) {
  if (!RunLogger::Get().active()) return "";
  std::this_thread::sleep_for(std::chrono::milliseconds(kFaultCheckDelayMs));
  ROBOT_STATE_PKG pkg{};
  if (robot.GetRobotRealTimeState(&pkg) != 0 || pkg.main_code == 0) return "";
  detail.Int("fault_after_move", pkg.main_code).Int("fault_sub", pkg.sub_code)
      .Raw("tcp_after_fault", JsonLine::Arr(pkg.tl_cur_pos, 6));
  return "FAULT_AFTER_MOVE";
}

double PosErrMm(const DescPose& a, const DescPose& b) {
  return std::sqrt(std::pow(a.tran.x - b.tran.x, 2) + std::pow(a.tran.y - b.tran.y, 2) +
                   std::pow(a.tran.z - b.tran.z, 2));
}

}  // namespace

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
  if (!Ck("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return false;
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
  return Ck("GetActualJointPosDegree", robot_.GetActualJointPosDegree(1, &out.joints)) &&
         Ck("GetActualTCPPose", robot_.GetActualTCPPose(1, &out.tcp));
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
  MoveRecord rec(robot_, "MoveJ", vel_percent);
  rec.SetTarget(target.tcp);
  rec.SetPoseName(target.name);
  if (!RequireExpectedTool()) {
    rec.Finish(false, g_sdk_failure.code != 0 ? "" : "TOOL_FRAME_MISMATCH", JsonLine());
    return false;
  }
  TaughtPose now;
  if (!ReadCurrent(now)) return false;
  std::cout << std::fixed << std::setprecision(2) << "관절 변화량 [deg]: ";
  for (int i = 0; i < 6; ++i) std::cout << std::setw(8) << target.joints.jPos[i] - now.joints.jPos[i];
  std::cout << "\n이동: " << target.name << ", 속도 " << vel_percent << " %" << std::endl;

  ROBOT_STATE_PKG pkg{};
  if (!Ck("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return false;
  if (pkg.main_code != 0) {  // 직전 실패로 남은 오류를 지운다 (웹 화면의 '지우기'와 같다).
    std::cout << "남아 있는 오류 " << pkg.main_code << "/" << pkg.sub_code << " 를 지웁니다.\n";
    rec.SetClearedError(pkg.main_code, pkg.sub_code);
    if (!Ck("ResetAllError", robot_.ResetAllError())) return false;
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
  }
  std::cout << "공구 좌표계 " << pkg.tool << ", 작업 좌표계 " << pkg.user << "\n";

  JointPos joints = target.joints;
  DescPose tcp = target.tcp;
  ExaxisPos ext_axis(0, 0, 0, 0);
  DescPose offset;
  bool moved = false;
  const auto pause = MakeMotionPause(robot_);
  if (pause && !pause->BeforeMove()) {
    std::cerr << "[오류] 작업자 정지 뒤 이어 갈 수 없습니다 (중단 요청이거나 팔이 옮겨짐). 움직이지 않았습니다.\n";
    rec.Finish(false, "OPERATOR_STOP", JsonLine());
    return false;
  }
  {
    RunLogger::Sampler sampler(robot_);
    PauseWatcher watcher(pause.get());
    // 블로킹(-1): 도착하면 반환한다. 가속도 인자(0)는 SDK에서 아직 쓰지 않는다.
    moved = Ck("MoveJ", robot_.MoveJ(&joints, &tcp, pkg.tool, pkg.user, float(vel_percent), 0.0f, 100.0f, &ext_axis,
                                     -1.0f, 0, &offset));
  }
  if (pause) {
    TaughtPose at;
    bool arrived_there = ReadCurrent(at);
    for (int i = 0; arrived_there && i < 6; ++i)
      arrived_there = std::fabs(at.joints.jPos[i] - target.joints.jPos[i]) <= kArrivalJointDeg;
    moved = pause->AfterMove(moved, arrived_there);
    if (pause->stopped() && !moved) {
      std::cerr << "[오류] 작업자 정지로 이동을 끝냈습니다.\n";
      rec.Finish(false, "OPERATOR_STOP", JsonLine());
    }
  }
  if (!moved) {
    PrintState();
    return false;
  }

  // 도착 확인 (기록용). 함수 결과는 바꾸지 않는다.
  TaughtPose arrived;
  JsonLine detail;
  std::string cause;
  const bool read_ok = ReadCurrent(arrived);
  if (read_ok) {
    double max_joint = 0.0;
    for (int i = 0; i < 6; ++i) max_joint = std::max(max_joint, std::fabs(arrived.joints.jPos[i] - target.joints.jPos[i]));
    detail.Num("joint_err_deg", max_joint, 2).Num("pos_err_mm", PosErrMm(arrived.tcp, target.tcp), 2)
        .Raw("actual_joints", JsonLine::Arr(arrived.joints.jPos, 6));
    if (max_joint > kArrivalJointDeg) cause = "ARRIVAL_MISMATCH";
  } else {
    detail.Str("note", "도착 후 자세를 읽지 못함");
  }
  if (cause.empty()) cause = FaultAfterMove(robot_, detail);
  rec.Finish(true, cause, detail, read_ok ? &arrived.tcp : nullptr);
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

bool MotionController::SolveIkNearCurrent(const DescPose& target_tcp, TaughtPose& out) {
  if (!HasIkSolution(target_tcp)) return false;
  TaughtPose now;
  if (!ReadCurrent(now)) return false;
  DescPose target = target_tcp;
  JointPos joints;
  if (!Check("GetInverseKinRef", robot_.GetInverseKinRef(0, &target, &now.joints, &joints))) return false;
  out = now;
  out.tcp = target_tcp;
  out.joints = joints;
  return true;
}

bool MotionController::MoveLinearTo(const DescPose& target_tcp, int vel_percent) {
  MoveRecord rec(robot_, "MoveL", vel_percent);
  rec.SetTarget(target_tcp);
  if (!RequireExpectedTool()) {
    rec.Finish(false, g_sdk_failure.code != 0 ? "" : "TOOL_FRAME_MISMATCH", JsonLine());
    return false;
  }
  TaughtPose now;
  if (!ReadCurrent(now)) return false;

  ROBOT_STATE_PKG pkg{};
  if (!Ck("GetRobotRealTimeState", robot_.GetRobotRealTimeState(&pkg))) return false;
  if (pkg.main_code != 0) {
    std::cout << "남아 있는 오류 " << pkg.main_code << "/" << pkg.sub_code << " 를 지웁니다.\n";
    rec.SetClearedError(pkg.main_code, pkg.sub_code);
    if (!Ck("ResetAllError", robot_.ResetAllError())) return false;
    std::this_thread::sleep_for(std::chrono::milliseconds(500));
  }

  DescPose target = target_tcp;
  uint8_t has_solution = 0;
  if (!Ck("GetInverseKinHasSolution", robot_.GetInverseKinHasSolution(0, &target, &now.joints, &has_solution)))
    return false;
  if (!has_solution) {
    std::cerr << "[오류] 목표 위치에 역운동학 해가 없습니다 (닿지 않는 위치). 움직이지 않았습니다.\n";
    JsonLine detail;
    detail.Raw("start_tcp", MoveRecord::TcpArr(now.tcp)).Raw("start_joints", JsonLine::Arr(now.joints.jPos, 6));
    rec.Finish(false, "IK_NO_SOLUTION", detail, &now.tcp);
    return false;
  }

  ExaxisPos ext_axis(0, 0, 0, 0);
  DescPose offset;
  bool moved = false;
  const auto pause = MakeMotionPause(robot_);
  if (pause && !pause->BeforeMove()) {
    std::cerr << "[오류] 작업자 정지 뒤 이어 갈 수 없습니다 (중단 요청이거나 팔이 옮겨짐). 움직이지 않았습니다.\n";
    rec.Finish(false, "OPERATOR_STOP", JsonLine());
    return false;
  }
  {
    RunLogger::Sampler sampler(robot_);
    PauseWatcher watcher(pause.get());
    // 블로킹(-1): 도착하면 반환한다.
    moved = Ck("MoveL", robot_.MoveL(&target, pkg.tool, pkg.user, float(vel_percent), 0.0f, 100.0f, -1.0f, 0,
                                     &ext_axis, 0, 0, &offset));
  }
  if (pause) {
    TaughtPose at;
    const bool arrived_there = ReadCurrent(at) && PosErrMm(at.tcp, target_tcp) <= kArrivalPosMm;
    moved = pause->AfterMove(moved, arrived_there);
    if (pause->stopped() && !moved) {
      std::cerr << "[오류] 작업자 정지로 이동을 끝냈습니다.\n";
      rec.Finish(false, "OPERATOR_STOP", JsonLine());
    }
  }
  if (!moved) {
    PrintState();
    return false;
  }

  // 도착 확인 (기록용). 함수 결과는 바꾸지 않는다.
  TaughtPose arrived;
  JsonLine detail;
  std::string cause;
  const bool read_ok = ReadCurrent(arrived);
  detail.Raw("start_tcp", MoveRecord::TcpArr(now.tcp));
  if (read_ok) {
    const double err = PosErrMm(arrived.tcp, target_tcp);
    detail.Num("pos_err_mm", err, 2);
    if (err > kArrivalPosMm) cause = "ARRIVAL_MISMATCH";
  } else {
    detail.Str("note", "도착 후 자세를 읽지 못함");
  }
  if (cause.empty()) cause = FaultAfterMove(robot_, detail);
  rec.Finish(true, cause, detail, read_ok ? &arrived.tcp : nullptr);
  return true;
}

}  // namespace fr5
