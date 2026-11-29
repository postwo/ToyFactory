// 삽입 순서가 바깥세상과 만나는 창구. 실물(fr5_ports)과 시험용 가짜(test)가 같은 순서를 쓴다.
#pragma once
#include <optional>
#include <string>

#include "alignment.hpp"

namespace insert {

struct Tcp {  // 작업 좌표계 0 기준 [mm, deg]
  double x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0;
  Tcp At(double new_x, double new_y, double new_z) const {
    Tcp out = *this;
    out.x = new_x;
    out.y = new_y;
    out.z = new_z;
    return out;
  }
  Tcp AtZ(double new_z) const { return At(x, y, new_z); }
  Tcp Turned(double deg) const {
    Tcp out = *this;
    out.rz += deg;
    while (out.rz > 180) out.rz -= 360;
    while (out.rz <= -180) out.rz += 360;
    return out;
  }
};

// 실패와 컨트롤러 고장은 std::runtime_error 로 알린다. 던진 뒤에는 더 움직이지 않는다.
class IArm {
 public:
  virtual ~IArm() = default;
  virtual Tcp Current() = 0;
  virtual void Line(const Tcp& target, int vel_percent) = 0;
  // 관절 이동. 경로 중간의 TCP 높이가 min_z 아래로 내려가면 움직이지 않는다.
  virtual void Joint(const Tcp& target, const std::string& reference_pose, double min_z, int vel_percent) = 0;
};

class IGripper {
 public:
  virtual ~IGripper() = default;
  virtual void Open() = 0;
  virtual bool Close() = 0;    // 물체를 잡았으면 true
  virtual bool Holding() = 0;  // 지금도 잡고 있는가
};

class ICamera {
 public:
  virtual ~ICamera() = default;
  // 지금 장면을 '막대를 건드리기 전' 기준으로 삼는다.
  virtual void MarkReference() = 0;
  // near 가 있으면 그 둘레에서 구멍을 찾는다. 막대를 못 찾으면 std::runtime_error.
  virtual Observation Observe(const std::optional<Pixel>& near) = 0;
};

class IOperator {
 public:
  virtual ~IOperator() = default;
  virtual bool Confirm(const std::string& question) = 0;
  virtual void Report(const std::string& message) = 0;
};

}  // namespace insert
