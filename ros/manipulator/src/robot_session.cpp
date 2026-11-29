#include "robot_session.hpp"

#include <chrono>
#include <cstdlib>
#include <iostream>
#include <thread>

namespace fr5 {

namespace {
FRRobot* g_shared = nullptr;
}  // namespace

void RobotSession::UseShared(FRRobot* robot) { g_shared = robot; }

RobotSession::RobotSession(std::string ip) : ip_(std::move(ip)), shared_(g_shared) {
  if (!shared_) robot_ = std::make_unique<FRRobot>();
}

bool RobotSession::Connect() {
  if (shared_) return true;  // 서버가 이미 접속해 있다
  if (ip_.empty()) {
    std::cerr << "[오류] 로봇 IP가 없습니다. --ip <주소> 또는 환경 변수 FR5_IP 로 알려 주세요.\n";
    return false;
  }
  std::cout << "연결 시도: " << ip_ << std::endl;
  errno_t ret = robot_->RPC(ip_.c_str());
  int com = -1;
  if (ret == 0) robot_->GetSDKComState(&com);
  if (ret != 0 || com != 0) {
    std::cerr << "[오류] 로봇 연결 실패 (RPC=" << ret << ", 통신 상태=" << com << ").\n"
              << "  - 다른 곳(웹 화면, 티치 펜던트, 다른 PC)이 접속 중인지 확인하세요.\n"
              << "  - 핑이 되어도 상태 수신 포트(20005)가 막히면 실패합니다.\n";
    Close();
    return false;
  }
  return true;
}

void RobotSession::Close() {
  if (shared_) return;
  robot_->CloseRPC();
  std::this_thread::sleep_for(std::chrono::milliseconds(500));
}

bool RobotSession::Reconnect() {
  if (shared_) return false;
  std::cerr << "[연결] 통신이 끊겨 다시 접속합니다.\n";
  robot_->CloseRPC();
  std::this_thread::sleep_for(std::chrono::milliseconds(500));
  return Connect();
}

void RobotSession::Exit(int exit_code) {
  if (shared_) throw ToolExit{exit_code};
  Close();
  std::cout.flush();
  std::cerr.flush();
  std::_Exit(exit_code);
}

}  // namespace fr5
