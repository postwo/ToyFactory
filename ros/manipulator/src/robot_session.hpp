// FR5 컨트롤러 접속을 맡는 클래스.
//
// 로봇은 한 곳에서만 접속할 수 있다. 접속 주소는 소스에 쓰지 않고 호출하는 쪽이 넘겨 준다
// (CommandLine 이 --ip 옵션이나 환경 변수 FR5_IP 에서 읽는다. CONVENTIONS.md 5.2절).
#pragma once
#include <memory>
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
  // 상주 서버(fr5_server)가 접속해 있으면 먼저 접속을 넘겨받고(server_link::Borrow), Exit 때 돌려준다 (2026-12-03).
  // 그래서 서버에 없는 도구(skewer_tool 등)도 코드 수정 없이 서버가 켜진 채 쓸 수 있다.
  bool Connect();

  FRRobot& robot() { return shared_ ? *shared_ : *robot_; }

  // 연결을 닫고 소멸자 없이 프로세스를 끝낸다.
  // SDK 내부 스레드와 소멸자가 부딪혀 종료 시점에 가끔 세그먼트 오류(exit 139)가 나서 소멸자를 건너뛴다.
  // 공유 접속(UseShared) 중에는 프로세스를 끝내지 않고 ToolExit 를 던진다 (fr5_server 가 받아 종료 코드로 돌려준다).
  [[noreturn]] void Exit(int exit_code);

  // ---- 상주 서버(tools/fr5_server.cpp) 용 ----
  // 서버가 맺어 둔 접속을 등록하면, 그 뒤 만드는 RobotSession 은 새로 접속하지 않고 그 접속을 쓴다
  // (SDK 의 RPC 접속이 한 번에 약 4 초라 도구를 부를 때마다 접속하면 느리다. 2026-11-29). nullptr 이면 해제.
  static void UseShared(FRRobot* robot);
  // 끊긴 접속을 다시 맺는다 (서버가 명령 사이에 통신 상태가 나쁘면 부른다).
  bool Reconnect();
  // 접속을 닫는다 (서버가 다른 도구에 접속을 넘겨줄 때). 다시 맺으려면 Connect.
  void Disconnect();
  // 서버 프로세스 자신은 접속을 넘겨받지 않는다 (자기에게 빌리려다 멈추지 않게). 서버 main 이 맨 앞에서 부른다.
  static void MarkServerProcess();

 private:
  void Close();

  std::string ip_;
  std::unique_ptr<FRRobot> robot_;   // 공유 접속을 쓸 때는 만들지 않는다
  FRRobot* shared_ = nullptr;
  bool borrowed_ = false;   // 서버에게서 접속을 넘겨받았다 (Close 때 돌려준다)
};

// 공유 접속 중 RobotSession::Exit 가 던지는 값 (종료 코드).
struct ToolExit {
  int code;
};

}  // namespace fr5
