#include "gripper_controller.hpp"
#include "motion_pause_robot.hpp"

#include <chrono>
#include <cstdlib>
#include <iostream>
#include <thread>

#include "run_logger.hpp"
#include "sdk_check.hpp"

namespace fr5 {

namespace {
bool InRange(int v, int lo, int hi) { return v >= lo && v <= hi; }
}  // namespace

void GripperController::PrintConfig() {
  int company = -1, device = -1, ver = -1, bus = -1;
  if (Check("GetGripperConfig", robot_.GetGripperConfig(&company, &device, &ver, &bus)))
    std::cout << "그리퍼 설정       : 제조사 " << company << ", 모델 " << device << ", 버전 " << ver << ", 버스 "
              << bus << "\n";
}

void GripperController::PrintInfo() {
  PrintConfig();
  uint16_t fault = 0, status = 0;
  uint8_t done = 0;
  if (Check("GetGripperMotionDone", robot_.GetGripperMotionDone(&fault, &done)))
    std::cout << "동작 완료 상태    : 오류 " << fault << ", 상태 " << int(done) << "\n";
  if (Check("GetGripperActivateStatus", robot_.GetGripperActivateStatus(&fault, &status)))
    std::cout << "활성화 상태       : 오류 " << fault << ", 상태 " << status << "\n";
  uint8_t pos = 0;
  if (Check("GetGripperCurPosition", robot_.GetGripperCurPosition(&fault, &pos)))
    std::cout << "현재 위치 [%]     : " << int(pos) << " (오류 " << fault << ")\n";
  int8_t speed = 0;
  if (Check("GetGripperCurSpeed", robot_.GetGripperCurSpeed(&fault, &speed)))
    std::cout << "현재 속도 [%]     : " << int(speed) << " (오류 " << fault << ")\n";
  int8_t cur = 0;
  if (Check("GetGripperCurCurrent", robot_.GetGripperCurCurrent(&fault, &cur)))
    std::cout << "현재 전류 [%]     : " << int(cur) << " (오류 " << fault << ")\n";
  int volt = 0, temp = 0;
  if (Check("GetGripperVoltage", robot_.GetGripperVoltage(&fault, &volt)))
    std::cout << "전압              : " << volt << "\n";
  if (Check("GetGripperTemp", robot_.GetGripperTemp(&fault, &temp)))
    std::cout << "온도              : " << temp << "\n";
}

bool GripperController::ApplyConfig(int company, int device) {
  return Check("SetGripperConfig", robot_.SetGripperConfig(company, device, 0, 0));
}

bool GripperController::Activate(int state) {
  if (!Check("ActGripper", robot_.ActGripper(options_.index, uint8_t(state)))) return false;
  std::this_thread::sleep_for(std::chrono::seconds(1));  // 활성화·리셋 동작 대기
  return true;
}

bool GripperController::EnsureActive() {
  uint16_t fault = 0, status = 0;
  if (!Check("GetGripperActivateStatus", robot_.GetGripperActivateStatus(&fault, &status))) return false;
  if (status == 1) return true;
  std::cout << "그리퍼를 활성화합니다.\n";
  return Activate(1);
}

bool GripperController::ReadStatus(int& position, int& done_state) {
  uint16_t fault = 0;
  uint8_t pos = 0, done = 0;
  if (!Check("GetGripperCurPosition", robot_.GetGripperCurPosition(&fault, &pos)) ||
      !Check("GetGripperMotionDone", robot_.GetGripperMotionDone(&fault, &done)))
    return false;
  position = pos;
  done_state = done;
  return true;
}

// 2026-11-26: 블루베리를 잡고 있는데 0% → 실제 75% 로 읽혀 놓친 것으로 잘못 판단한 적이 있다.
// 100 ms 간격으로 같은 값이 두 번 이어 나오면 그 값을 쓰고, 1.5 초 안에 멈추지 않으면 마지막 값을 쓴다.
bool GripperController::ReadSettled(int& position, int& done_state) {
  int last_pos = -1, last_state = -1;
  const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(1500);
  std::this_thread::sleep_for(std::chrono::milliseconds(200));
  while (true) {
    if (!ReadStatus(position, done_state)) return false;
    if ((position == last_pos && done_state == last_state) || std::chrono::steady_clock::now() >= deadline) return true;
    last_pos = position;
    last_state = done_state;
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
  }
}

namespace {

// 그리퍼 동작 한 번을 실행 로그에 남긴다 (실행 중이 아니면 아무것도 하지 않는다).
// 원인 코드: SDK_ERROR(명령·조회 실패), GRIPPER_TIMEOUT(상태 0), GRASP_EMPTY(상태 3: 물체 없이 닫힘·놓침),
//            GRIPPER_POS_MISMATCH(목표 도달이라는데 위치가 목표와 5 % 넘게 다름),
//            GRIPPER_BAD_STATE(그 밖의 상태. 2026-11-28 비활성화된 그리퍼가 상태 15 를 돌려줬는데 ok 로 기록됐었다).
void LogGripper(int target, const GripperOptions& o, double duration_s, int state, int final_pos, int fault,
                const char* sdk_call, int sdk_code) {
  RunLogger& log = RunLogger::Get();
  if (!log.active()) return;
  std::string cause;
  if (sdk_call) cause = "SDK_ERROR";
  else if (state == 0) cause = "GRIPPER_TIMEOUT";
  else if (state == 3) cause = "GRASP_EMPTY";
  else if (state == 1 && final_pos >= 0 && std::abs(final_pos - target) > 5) cause = "GRIPPER_POS_MISMATCH";
  else if (state != 1 && state != 2) cause = "GRIPPER_BAD_STATE";
  JsonLine d;
  d.Int("target_pos", target).Int("final_pos", final_pos).Int("state", state).Int("fault", fault)
      .Int("force", o.force_percent).Int("index", o.index);
  if (sdk_call) d.Str("sdk_call", sdk_call).Int("sdk_code", sdk_code);
  JsonLine e;
  e.Str("action", target >= 50 ? "open" : "close").Num("duration_s", duration_s).Int("vel", o.vel_percent)
      .Str("result", cause.empty() ? "ok" : "fail");
  if (!cause.empty()) e.Str("cause_code", cause);
  e.Raw("detail", d.Done());
  log.Event("gripper", e);
}

}  // namespace

// 비블로킹(1)으로 이동 명령을 보내고 완료될 때까지 조회한다. 목표 도달(1)이나 물체 잡음(2)이면 true.
bool GripperController::MoveAndWait(int position) {
  if (!InRange(position, 0, 100) || !InRange(options_.vel_percent, 1, 100) ||
      !InRange(options_.force_percent, 1, 100)) {
    std::cerr << "[오류] 위치 0~100, 속도·힘 1~100 범위를 지켜 주세요.\n";
    return false;
  }
  const auto started = std::chrono::steady_clock::now();
  auto elapsed = [&] { return std::chrono::duration<double>(std::chrono::steady_clock::now() - started).count(); };
  RunLogger::Sampler sampler(robot_);

  std::cout << "이동: 위치 " << position << "%, 속도 " << options_.vel_percent << "%, 힘 "
            << options_.force_percent << "%, 번호 " << options_.index << std::endl;
  // 그리퍼는 움직이는 중에는 멈추지 않는다. 정지 중이면 새 동작을 시작하지 않고 기다린다.
  const auto pause = MakeMotionPause(robot_);
  if (pause && !pause->BeforeMove()) {
    std::cerr << "[오류] 작업자 정지 뒤 이어 갈 수 없어 그리퍼를 움직이지 않았습니다.\n";
    return false;
  }
  const errno_t move_ret = robot_.MoveGripper(options_.index, position, options_.vel_percent, options_.force_percent,
                                              options_.timeout_ms, 1, 0, 0.0, 0, 0);
  if (!Check("MoveGripper", move_ret)) {
    LogGripper(position, options_, elapsed(), -1, -1, 0, "MoveGripper", int(move_ret));
    return false;
  }

  // 직전 동작의 완료 상태가 남아 있을 수 있어 잠시 기다린 뒤 조회한다.
  std::this_thread::sleep_for(std::chrono::milliseconds(300));
  uint16_t fault = 0;
  uint8_t state = 0;
  const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(options_.timeout_ms);
  while (std::chrono::steady_clock::now() < deadline) {
    const errno_t ret = robot_.GetGripperMotionDone(&fault, &state);
    if (!Check("GetGripperMotionDone", ret)) {
      LogGripper(position, options_, elapsed(), -1, -1, fault, "GetGripperMotionDone", int(ret));
      return false;
    }
    if (state != 0) break;
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
  }
  uint8_t cur = 0;
  uint16_t pos_fault = 0;
  const errno_t pos_ret = robot_.GetGripperCurPosition(&pos_fault, &cur);
  std::cout << "동작 상태         : 오류(참고용) " << fault << ", 상태 " << int(state) << " -> "
            << (state == 1   ? "목표 위치 도달"
                : state == 2 ? "물체 잡음"
                : state == 3 ? "물체 놓침"
                             : "시간 초과")
            << ", 현재 위치 " << int(cur) << "%\n";
  int logged_pos = pos_ret == 0 ? int(cur) : -1;
  // 기록용: 도착(1)이라는데 위치가 목표와 다르면 다시 읽는다. 끝난 직후 첫 조회는 갱신 전 값일 수 있다
  // (2026-11-28: 이미 열린 그리퍼에 열기 → 0.7 초 만에 도착인데 위치 0% 로 읽혀 GRIPPER_POS_MISMATCH 가 6 번 잘못 찍힘).
  // 실행 기록 중일 때만 기다리므로 평소 동작 시간은 그대로다.
  if (RunLogger::Get().active() && state == 1 && (logged_pos < 0 || std::abs(logged_pos - position) > 5)) {
    int settled_pos = 0, settled_state = 0;
    if (ReadSettled(settled_pos, settled_state)) logged_pos = settled_pos;
  }
  LogGripper(position, options_, elapsed(), int(state), logged_pos, fault, nullptr, 0);
  return state == 1 || state == 2;
}

bool GripperController::Demo() {
  const int positions[] = {50, 60, 50, 40, 50};
  std::cout << "데모 시작\n";
  for (int p : positions) {
    if (!MoveAndWait(p)) {
      std::cerr << "[오류] 데모 중단\n";
      return false;
    }
    std::this_thread::sleep_for(std::chrono::seconds(1));
  }
  std::cout << "데모 끝\n";
  return true;
}

}  // namespace fr5
