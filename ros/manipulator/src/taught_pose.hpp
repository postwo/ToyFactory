// 티칭한 자세 하나: 이름, 관절 각도 6개, TCP 위치·자세.
//
// CSV 한 줄 형식: name,j1,j2,j3,j4,j5,j6,x,y,z,rx,ry,rz   (각도 deg, 위치 mm)
#pragma once
#include <string>

#include "robot.h"

namespace fr5 {

struct TaughtPose {
  std::string name;
  JointPos joints;
  DescPose tcp;

  static const char* CsvHeader();
  std::string ToCsv() const;
  // 실패하면 false (값이 모자라거나 이름이 비어 있을 때).
  static bool FromCsv(const std::string& line, TaughtPose& out);

  // 사람이 읽는 형태로 출력한다.
  void Print() const;
};

}  // namespace fr5
