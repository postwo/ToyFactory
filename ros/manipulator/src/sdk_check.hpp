// SDK 반환 코드 검사 도우미.
#pragma once
#include <iostream>

#include "robot.h"

namespace fr5 {

// SDK가 0이 아닌 값을 돌려주면 메시지를 찍고 false.
inline bool Check(const char* name, errno_t ret) {
  if (ret != 0) {
    std::cerr << "[오류] " << name << " 실패: 반환 코드 " << ret << std::endl;
    return false;
  }
  return true;
}

}  // namespace fr5
