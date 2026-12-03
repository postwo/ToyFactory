#include "robot_session.hpp"

#include <cerrno>
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <thread>

#include "server_link.hpp"

namespace fr5 {

namespace {
FRRobot* g_shared = nullptr;
bool g_server_process = false;
}  // namespace

void RobotSession::UseShared(FRRobot* robot) { g_shared = robot; }
void RobotSession::MarkServerProcess() { g_server_process = true; }

RobotSession::RobotSession(std::string ip) : ip_(std::move(ip)), shared_(g_shared) {
  if (!shared_) robot_ = std::make_unique<FRRobot>();
}

bool RobotSession::Connect() {
  if (shared_) return true;  // 서버가 이미 접속해 있다
  if (ip_.empty()) {
    std::cerr << "[오류] 로봇 IP가 없습니다. --ip <주소> 또는 환경 변수 FR5_IP 로 알려 주세요.\n";
    return false;
  }
  if (!g_server_process && !borrowed_) {
    std::string err;
    const char* who = program_invocation_short_name ? program_invocation_short_name : "fr5_tool";
    if (!server_link::Borrow(who, &borrowed_, &err)) {
      std::cerr << "[오류] fr5_server 가 접속을 넘겨주지 않았습니다: " << err << "\n";
      return false;
    }
  }
  std::cout << "연결 시도: " << ip_ << std::endl;
  errno_t ret = robot_->RPC(ip_.c_str());
  int com = -1;
  if (ret == 0) robot_->GetSDKComState(&com);
  // 서버가 방금 내려놓은 접속이 컨트롤러에서 풀리는 데 시간이 걸릴 수 있다 → 넘겨받았을 때만 몇 번 더.
  for (int attempt = 1; borrowed_ && (ret != 0 || com != 0) && attempt <= 5; ++attempt) {
    std::cerr << "[연결] 넘겨받은 접속이 아직 안 맺어짐 → 3 초 뒤 다시 (" << attempt << "/5)\n";
    robot_->CloseRPC();
    std::this_thread::sleep_for(std::chrono::seconds(3));
    com = -1;
    ret = robot_->RPC(ip_.c_str());
    if (ret == 0) robot_->GetSDKComState(&com);
  }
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
  if (borrowed_) {
    borrowed_ = false;
    server_link::GiveBack();
  }
}

void RobotSession::Disconnect() {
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
