#pragma once

// 패킹 진행 상태를 ROS 2 로 내보낸다.
//
//   glr_interfaces/PackingStatus  → /packing_status   로봇이 판단에 쓴다 (상태 머신)
//   std_msgs/String (JSON)        → /packing/report   사람이 화면으로 본다 (Unity·대시보드)
//
// **두 갈래로 나눈 이유**: Unity 는 커스텀 메시지를 받지 못한다. 생성된 C# 메시지가 한 개도 없고
// (unity/.../Assets 아래 RosMessages 0개), 지금 구독하는 것은 전부 표준 메시지다. 그래서 로봇이
// 쓰는 값은 커스텀 메시지로, 화면에 띄우는 값은 JSON 을 std_msgs/String 에 실어 보낸다 —
// /twin/metrics 가 같은 이유로 쓰는 방식이다.
//
// ROS 없이 빌드하면(rclcpp 를 못 찾으면) 아무것도 하지 않는 껍데기가 된다. 카메라와 SDK 만 있는
// PC 에서 packing_tool 을 그대로 쓸 수 있어야 하기 때문이다.

#include <memory>

#include "packing_report.hpp"

namespace fr5 {

class PackingPublisher {
 public:
  // enabled 가 false 이거나 ROS 없이 빌드했으면 발행하지 않는다.
  explicit PackingPublisher(bool enabled);
  ~PackingPublisher();

  PackingPublisher(const PackingPublisher&) = delete;
  PackingPublisher& operator=(const PackingPublisher&) = delete;

  // 실제로 발행하는 상태인가 (화면에 알려 줄 때 쓴다).
  bool active() const;

  void Publish(const packing::Report& report);

  // 그리퍼 열림(%, 100 열림). fr5_joint_bridge.py 와 같은 토픽으로 한 번 보낸다.
  void PublishGripper(float percent);

 private:
  struct Impl;
  std::unique_ptr<Impl> impl_;
};

}  // namespace fr5
