// FR5 컨트롤러 연결 공통 함수 (읽기 전용 도구들이 같이 쓴다).
// IP는 --ip 또는 환경 변수 FR5_IP 로 받는다. CONVENTIONS.md 5.2절에 따라 주소를 소스에 쓰지 않는다.
#pragma once
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <chrono>
#include <string>
#include <thread>

#include "robot.h"

namespace fr5 {

inline std::string ParseIp(int argc, char** argv) {
  const char* env = std::getenv("FR5_IP");
  std::string ip = env ? env : "";
  for (int i = 1; i + 1 < argc; ++i)
    if (std::strcmp(argv[i], "--ip") == 0) ip = argv[i + 1];
  return ip;
}

inline int ParseInt(int argc, char** argv, const char* flag, int def) {
  for (int i = 1; i + 1 < argc; ++i)
    if (std::strcmp(argv[i], flag) == 0) return std::atoi(argv[i + 1]);
  return def;
}

inline double ParseDouble(int argc, char** argv, const char* flag, double def) {
  for (int i = 1; i + 1 < argc; ++i)
    if (std::strcmp(argv[i], flag) == 0) return std::atof(argv[i + 1]);
  return def;
}

// 연결을 닫는다. SDK 내부 스레드와 소멸자가 부딪혀 종료 시점에 가끔 세그먼트 오류(exit 139)가 난다
// (약 6번에 1번, 출력과 연결 종료는 이미 끝난 뒤). 닫은 뒤 대기를 넣어도 사라지지 않아서
// 아래 Exit()로 소멸자를 건너뛰고 바로 끝낸다.
inline void Close(FRRobot& robot) {
  robot.CloseRPC();
  std::this_thread::sleep_for(std::chrono::milliseconds(500));
}

// 컨트롤러에 연결한다. 성공하면 true. 상태 수신(CNDE, 포트 20005)까지 되어야 true.
// 실패 원인은 대부분 다른 사람이 이미 접속해 있는 경우다 (로봇은 한 명만 접속 가능).
inline bool Connect(FRRobot& robot, const std::string& ip) {
  if (ip.empty()) {
    std::cerr << "[오류] 로봇 IP가 없습니다. --ip <주소> 또는 환경 변수 FR5_IP 로 알려 주세요.\n";
    return false;
  }
  std::cout << "연결 시도: " << ip << std::endl;
  errno_t ret = robot.RPC(ip.c_str());
  int com = -1;
  if (ret == 0) robot.GetSDKComState(&com);
  if (ret != 0 || com != 0) {
    std::cerr << "[오류] 로봇 연결 실패 (RPC=" << ret << ", 통신 상태=" << com << ").\n"
              << "  - 다른 사람(웹 화면, 티치 펜던트, 다른 PC)이 접속 중인지 확인하세요.\n"
              << "  - 핑이 되어도 상태 수신 포트(20005)가 막히면 실패합니다.\n";
    Close(robot);
    return false;
  }
  return true;
}

// 연결을 닫고 소멸자 없이 프로세스를 끝낸다.
[[noreturn]] inline void Exit(FRRobot& robot, int rc) {
  Close(robot);
  std::cout.flush();
  std::cerr.flush();
  std::_Exit(rc);
}

// SDK가 0이 아닌 값을 돌려주면 메시지를 찍고 false.
inline bool Ok(const char* name, errno_t ret) {
  if (ret != 0) {
    std::cerr << "[오류] " << name << " 실패: 반환 코드 " << ret << std::endl;
    return false;
  }
  return true;
}

}  // namespace fr5
