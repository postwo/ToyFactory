#include "gripper_controller.hpp"

#include <chrono>
#include <iostream>
#include <thread>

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

// 비블로킹(1)으로 이동 명령을 보내고 완료될 때까지 조회한다. 목표 도달(1)이나 물체 잡음(2)이면 true.
bool GripperController::MoveAndWait(int position) {
  if (!InRange(position, 0, 100) || !InRange(options_.vel_percent, 1, 100) ||
      !InRange(options_.force_percent, 1, 100)) {
    std::cerr << "[오류] 위치 0~100, 속도·힘 1~100 범위를 지켜 주세요.\n";
    return false;
  }
  std::cout << "이동: 위치 " << position << "%, 속도 " << options_.vel_percent << "%, 힘 "
            << options_.force_percent << "%, 번호 " << options_.index << std::endl;
  if (!Check("MoveGripper", robot_.MoveGripper(options_.index, position, options_.vel_percent,
                                               options_.force_percent, options_.timeout_ms, 1, 0, 0.0, 0, 0)))
    return false;

  // 직전 동작의 완료 상태가 남아 있을 수 있어 잠시 기다린 뒤 조회한다.
  std::this_thread::sleep_for(std::chrono::milliseconds(300));
  uint16_t fault = 0;
  uint8_t state = 0;
  const auto deadline = std::chrono::steady_clock::now() + std::chrono::milliseconds(options_.timeout_ms);
  while (std::chrono::steady_clock::now() < deadline) {
    if (!Check("GetGripperMotionDone", robot_.GetGripperMotionDone(&fault, &state))) return false;
    if (state != 0) break;
    std::this_thread::sleep_for(std::chrono::milliseconds(100));
  }
  uint8_t cur = 0;
  uint16_t pos_fault = 0;
  robot_.GetGripperCurPosition(&pos_fault, &cur);
  std::cout << "동작 상태         : 오류(참고용) " << fault << ", 상태 " << int(state) << " -> "
            << (state == 1   ? "목표 위치 도달"
                : state == 2 ? "물체 잡음"
                : state == 3 ? "물체 놓침"
                             : "시간 초과")
            << ", 현재 위치 " << int(cur) << "%\n";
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
