// FR5 컨트롤러 접속을 맡는 클래스.
//
// 로봇은 한 곳에서만 접속할 수 있다. 접속 주소는 소스에 쓰지 않고 호출하는 쪽이 넘겨 준다
// (CommandLine 이 --ip 옵션이나 환경 변수 FR5_IP 에서 읽는다. CONVENTIONS.md 5.2절).
#pragma once
#include <string>

#include "robot.h"

namespace fr5 {

class RobotSession {
 public:
  explicit RobotSession(std::string ip);
  RobotSession(const RobotSession&) = delete;
  RobotSession& operator=(const RobotSession&) = delete;

  // 컨트롤러에 연결한다. 상태 수신(CNDE, 포트 20005)까지 되어야 true.
  // 실패 원인은 대부분 다른 곳(웹 화면, 티치 펜던트)이 이미 접속해 있는 경우다.
  bool Connect();

  FRRobot& robot() { return robot_; }

  // 연결을 닫고 소멸자 없이 프로세스를 끝낸다.
  // SDK 내부 스레드와 소멸자가 부딪혀 종료 시점에 가끔 세그먼트 오류(exit 139)가 나서 소멸자를 건너뛴다.
  [[noreturn]] void Exit(int exit_code);

 private:
  void Close();

  std::string ip_;
  FRRobot robot_;
};

}  // namespace fr5
