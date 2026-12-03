// 도구 진입점. 보통 빌드에서는 main 이고, 상주 서버 빌드(FR5_SERVER_BUILD)에서는 <이름>_main 함수가 되어
// tools/fr5_server.cpp 가 같은 도구 코드를 접속 하나로 여러 번 부른다 (도구 동작·출력은 그대로).
// 보통 빌드의 main 은 먼저 명령을 상주 서버로 보낸다 (서버가 없으면 켠다. 2026-12-03 사용자 결정: FR5 접속은 무조건 서버로).
// 서버로 보낸 명령의 출력은 도구가 끝난 뒤 한꺼번에 나온다. FR5_NO_SERVER=1 이면 예전처럼 이 프로세스가 직접 접속한다.
#pragma once

#ifdef FR5_SERVER_BUILD
#define FR5_TOOL_MAIN(name) int name##_main(int argc, char** argv)
#else
#include "server_link.hpp"
#define FR5_TOOL_MAIN(name)                                                        \
  static int name##_body(int argc, char** argv);                                   \
  int main(int argc, char** argv) {                                                \
    int forwarded_code = 0;                                                        \
    if (fr5::server_link::ForwardIfServer(#name, argc, argv, &forwarded_code))     \
      return forwarded_code;                                                       \
    return name##_body(argc, argv);                                                \
  }                                                                                \
  static int name##_body(int argc, char** argv)
#endif
